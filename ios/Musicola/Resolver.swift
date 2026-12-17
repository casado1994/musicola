import Foundation

/// Pide a YouTube la dirección del audio DESDE EL IPHONE (con tu conexión), igual que el APK y la
/// extensión de Chrome: una sola petición al reproductor de YouTube con un cliente que no necesita
/// ejecutar JavaScript. Así no le afectan los bloqueos que YouTube pone al servidor.
/// Datos de los clientes tomados de yt-dlp; si YouTube cambia algo, suele bastar con actualizarlos.
actor Resolver {
    static let shared = Resolver()

    struct Client {
        let key: String, name: String, id: Int, version: String, userAgent: String
        let extra: [String: Any]
    }

    private var clients: [Client] = [
        Client(key: "visionos", name: "VISIONOS", id: 101, version: "1.02",
               userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15",
               extra: ["deviceMake": "Apple", "deviceModel": "RealityDevice17,1", "osName": "visionOS", "osVersion": "26.5.23O471"]),
        Client(key: "android_vr", name: "ANDROID_VR", id: 28, version: "1.65.10",
               userAgent: "com.google.android.apps.youtube.vr.oculus/1.65.10 (Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) gzip",
               extra: ["deviceMake": "Oculus", "deviceModel": "Quest 3", "androidSdkVersion": 32, "osName": "Android", "osVersion": "12L"]),
    ]

    struct Resolved { let url: URL; let userAgent: String; let at: Date }
    private var cache: [String: Resolved] = [:]
    private var inflight: [String: Task<Resolved, Error>] = [:]

    struct ResolveError: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    /// URL del audio (itag 140 = AAC 128 kbps si existe). Guarda el resultado 4 horas.
    func resolve(_ id: String) async throws -> Resolved {
        if let r = cache[id], Date().timeIntervalSince(r.at) < 4 * 3600 { return r }
        if let t = inflight[id] { return try await t.value }
        let t = Task { try await self.fetch(id) }
        inflight[id] = t
        defer { inflight[id] = nil }
        let r = try await t.value
        cache[id] = r
        if cache.count > 200 { cache.removeAll() }
        return r
    }

    func invalidate(_ id: String) { cache[id] = nil }

    private func fetch(_ id: String) async throws -> Resolved {
        var last: Error = ResolveError(message: "sin clientes")
        for (i, c) in clients.enumerated() {
            do {
                let url = try await request(id, c)
                if i > 0 { clients.remove(at: i); clients.insert(c, at: 0) } // el que funciona, primero
                return Resolved(url: url, userAgent: c.userAgent, at: Date())
            } catch {
                last = error
            }
        }
        throw last
    }

    private func request(_ id: String, _ c: Client) async throws -> URL {
        var client: [String: Any] = ["clientName": c.name, "clientVersion": c.version, "hl": "es", "gl": "ES"]
        c.extra.forEach { client[$0.key] = $0.value }
        let body: [String: Any] = [
            "context": ["client": client],
            "videoId": id, "contentCheckOk": true, "racyCheckOk": true,
            "playbackContext": ["contentPlaybackContext": ["html5Preference": "HTML5_PREF_WANTS"]],
        ]
        var req = URLRequest(url: URL(string: "https://www.youtube.com/youtubei/v1/player?prettyPrint=false")!)
        req.httpMethod = "POST"
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        req.timeoutInterval = 12
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(c.userAgent, forHTTPHeaderField: "User-Agent")
        req.setValue(String(c.id), forHTTPHeaderField: "X-YouTube-Client-Name")
        req.setValue(c.version, forHTTPHeaderField: "X-YouTube-Client-Version")
        req.setValue("https://www.youtube.com", forHTTPHeaderField: "Origin")
        req.httpShouldHandleCookies = false
        let (data, resp) = try await API.session.data(for: req)
        guard (resp as? HTTPURLResponse)?.statusCode == 200,
              let json = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw ResolveError(message: "YouTube respondió \((resp as? HTTPURLResponse)?.statusCode ?? 0)")
        }
        let status = json["playabilityStatus"] as? [String: Any]
        if (status?["status"] as? String) != "OK" {
            throw ResolveError(message: (status?["reason"] as? String) ?? "vídeo no reproducible")
        }
        let formats = ((json["streamingData"] as? [String: Any])?["adaptiveFormats"] as? [[String: Any]]) ?? []
        struct F { let url: String; let mime: String; let bitrate: Int; let isDefault: Bool; let itag: Int }
        let audio: [F] = formats.compactMap { f in
            guard let mime = f["mimeType"] as? String, mime.hasPrefix("audio/"),
                  let url = f["url"] as? String, !url.isEmpty, (f["isDrc"] as? Bool) != true else { return nil }
            let track = f["audioTrack"] as? [String: Any]
            return F(url: url, mime: mime, bitrate: f["bitrate"] as? Int ?? 0,
                     isDefault: track == nil || (track?["audioIsDefault"] as? Bool ?? false), itag: f["itag"] as? Int ?? 0)
        }
        // iPhone: solo AAC (mp4); el opus/webm no lo reproduce AVPlayer
        let pool = audio.filter { $0.isDefault && $0.mime.hasPrefix("audio/mp4") }
        let all = pool.isEmpty ? audio.filter { $0.mime.hasPrefix("audio/mp4") } : pool
        guard let best = all.first(where: { $0.itag == 140 }) ?? all.max(by: { $0.bitrate < $1.bitrate }),
              let u = URL(string: best.url) else {
            throw ResolveError(message: "sin audio compatible")
        }
        return u
    }
}
