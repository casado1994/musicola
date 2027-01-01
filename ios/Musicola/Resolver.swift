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
        // Igual que el APK (NewPipeExtractor): la app de YouTube de las Apple Vision Pro
        Client(key: "visionos", name: "VISIONOS", id: 101, version: "1.04",
               userAgent: "com.google.visionos.youtube/1.04(RealityDevice17,1; U; CPU visionOS 26_6_0 like Mac OS X; es_ES)",
               extra: ["deviceMake": "Apple", "deviceModel": "RealityDevice17,1", "osName": "visionOS", "osVersion": "26.6.0.23O770"]),
        Client(key: "android_vr", name: "ANDROID_VR", id: 28, version: "1.65.10",
               userAgent: "com.google.android.apps.youtube.vr.oculus/1.65.10 (Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) gzip",
               extra: ["deviceMake": "Oculus", "deviceModel": "Quest 3", "androidSdkVersion": 32, "osName": "Android", "osVersion": "12L"]),
    ]

    struct Resolved { let url: URL; let userAgent: String; let at: Date; let indexEnd: Int?; var seconds: Double? = nil }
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
        let cs = clients
        let t = Task { try await self.fetch(id, cs) }
        inflight[id] = t
        defer { inflight[id] = nil }
        let r = try await t.value
        cache[id] = r
        if cache.count > 200 { cache.removeAll() }
        return r
    }

    func invalidate(_ id: String) { cache[id] = nil }
    /// Al cambiar de red ya no vale ninguna dirección guardada
    func invalidateAll() { cache.removeAll() }

    /// Dirección nueva para una canción cuya dirección ha dejado de servir. Si era reciente, se pide
    /// primero a OTRO cliente de YouTube: al mismo volvería a fallarle.
    func fresh(_ id: String, avoiding ua: String?) async throws -> Resolved {
        var cs = clients
        if let ua, let i = cs.firstIndex(where: { $0.userAgent == ua }) { cs.append(cs.remove(at: i)) }
        let r = try await fetch(id, cs)
        cache[id] = r
        return r
    }

    /// Deja lista la conexión con YouTube y el identificador de visitante antes de que haga falta
    func warmUp() async { if let c = clients.first { _ = await visitorData(c) } }

    private var errors: [String] = []
    private func note(_ e: String) { errors.append(String(e.prefix(120))) }

    /// Se pregunta primero al cliente que funcionó la última vez; si en 1,2 s no ha contestado
    /// (o falla antes), también al otro. Gana la primera respuesta buena.
    private func fetch(_ id: String, _ cs: [Client]) async throws -> Resolved {
        let failed = AsyncStream<Void>.makeStream()
        let r: (Int, Resolved)? = await withTaskGroup(of: (Int, Resolved)?.self) { g in
            for (i, c) in cs.enumerated() {
                g.addTask {
                    if i > 0 {
                        // espera 1,2 s o a que falle el anterior, lo que pase antes
                        await withTaskGroup(of: Void.self) { w in
                            w.addTask { try? await Task.sleep(nanoseconds: 1_200_000_000) }
                            w.addTask { for await _ in failed.stream { break } }
                            await w.next(); w.cancelAll()
                        }
                    }
                    if Task.isCancelled { return nil }
                    do {
                        let (url, idx, secs) = try await Self.request(id, c, visitor: await self.visitorData(c))
                        return (i, Resolved(url: url, userAgent: c.userAgent, at: Date(), indexEnd: idx, seconds: secs))
                    } catch {
                        print("[musicola] \(c.key): \(error.localizedDescription)")
                        await self.note("\(c.key): \(error.localizedDescription)")
                        failed.continuation.yield()
                        return nil
                    }
                }
            }
            for await res in g { if let res { g.cancelAll(); return res } }
            return nil
        }
        failed.continuation.finish()
        guard let (i, res) = r else {
            let why = errors.joined(separator: " | "); errors = []
            throw ResolveError(message: why.isEmpty ? "YouTube no da el audio a este iPhone" : why)
        }
        errors = []
        if i > 0, cs.first?.key == clients.first?.key, let k = clients.firstIndex(where: { $0.key == cs[i].key }) { // el que funciona, primero
            let c = clients.remove(at: k); clients.insert(c, at: 0)
        }
        return res
    }

    // Identificador de visitante de YouTube (como hace NewPipe en el APK): sin él, YouTube suele
    // pedir «demuestra que no eres un bot». Se pide una vez y se reutiliza unas horas.
    // Varias canciones a la vez comparten la misma petición.
    private var visitor: (data: String, at: Date)?
    private var visitorTask: Task<String?, Never>?
    private func visitorData(_ c: Client) async -> String? {
        if let v = visitor, Date().timeIntervalSince(v.at) < 6 * 3600 { return v.data }
        if let t = visitorTask { return await t.value }
        let t = Task { await Self.askVisitor(c) }
        visitorTask = t
        let v = await t.value
        visitorTask = nil
        if let v { visitor = (v, Date()) }
        return v
    }
    private func forgetVisitor() { visitor = nil }
    private static func askVisitor(_ c: Client) async -> String? {
        var client: [String: Any] = ["clientName": c.name, "clientVersion": c.version, "hl": "es", "gl": "ES"]
        c.extra.forEach { client[$0.key] = $0.value }
        var req = URLRequest(url: URL(string: "https://www.youtube.com/youtubei/v1/visitor_id?prettyPrint=false")!)
        req.httpMethod = "POST"
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["context": ["client": client]])
        req.timeoutInterval = 4
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(c.userAgent, forHTTPHeaderField: "User-Agent")
        req.setValue(String(c.id), forHTTPHeaderField: "X-YouTube-Client-Name")
        req.setValue(c.version, forHTTPHeaderField: "X-YouTube-Client-Version")
        req.httpShouldHandleCookies = false
        guard let (data, _) = try? await API.session.data(for: req),
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let v = (json["responseContext"] as? [String: Any])?["visitorData"] as? String, !v.isEmpty else { return nil }
        return v
    }

    private static func request(_ id: String, _ c: Client, visitor vd: String?) async throws -> (URL, Int?, Double?) {
        var client: [String: Any] = ["clientName": c.name, "clientVersion": c.version, "hl": "es", "gl": "ES"]
        c.extra.forEach { client[$0.key] = $0.value }
        if let vd { client["visitorData"] = vd }
        let body: [String: Any] = [
            "context": ["client": client],
            "videoId": id, "contentCheckOk": true, "racyCheckOk": true,
            "playbackContext": ["contentPlaybackContext": ["html5Preference": "HTML5_PREF_WANTS"]],
        ]
        var req = URLRequest(url: URL(string: "https://www.youtube.com/youtubei/v1/player?prettyPrint=false")!)
        req.httpMethod = "POST"
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        req.timeoutInterval = 6
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(c.userAgent, forHTTPHeaderField: "User-Agent")
        req.setValue(String(c.id), forHTTPHeaderField: "X-YouTube-Client-Name")
        req.setValue(c.version, forHTTPHeaderField: "X-YouTube-Client-Version")
        req.setValue("https://www.youtube.com", forHTTPHeaderField: "Origin")
        if let vd { req.setValue(vd, forHTTPHeaderField: "X-Goog-Visitor-Id") }
        req.httpShouldHandleCookies = false
        let (data, resp) = try await API.session.data(for: req)
        guard (resp as? HTTPURLResponse)?.statusCode == 200,
              let json = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw ResolveError(message: "YouTube respondió \((resp as? HTTPURLResponse)?.statusCode ?? 0)")
        }
        let status = json["playabilityStatus"] as? [String: Any]
        if (status?["status"] as? String) != "OK" {
            if (status?["status"] as? String) == "LOGIN_REQUIRED" { await shared.forgetVisitor() } // otro identificador la próxima vez
            throw ResolveError(message: (status?["reason"] as? String) ?? "vídeo no reproducible")
        }
        let formats = ((json["streamingData"] as? [String: Any])?["adaptiveFormats"] as? [[String: Any]]) ?? []
        struct F { let url: String; let mime: String; let bitrate: Int; let isDefault: Bool; let itag: Int; let indexEnd: Int?; let ms: Double? }
        let audio: [F] = formats.compactMap { f in
            guard let mime = f["mimeType"] as? String, mime.hasPrefix("audio/"),
                  let url = f["url"] as? String, !url.isEmpty, (f["isDrc"] as? Bool) != true else { return nil }
            let track = f["audioTrack"] as? [String: Any]
            return F(url: url, mime: mime, bitrate: f["bitrate"] as? Int ?? 0,
                     isDefault: track == nil || (track?["audioIsDefault"] as? Bool ?? false), itag: f["itag"] as? Int ?? 0,
                     indexEnd: ((f["indexRange"] as? [String: Any])?["end"] as? String).flatMap { Int($0) },
                     ms: (f["approxDurationMs"] as? String).flatMap { Double($0) })
        }
        // iPhone: solo AAC (mp4); el opus/webm no lo reproduce AVPlayer
        let pool = audio.filter { $0.isDefault && $0.mime.hasPrefix("audio/mp4") }
        let all = pool.isEmpty ? audio.filter { $0.mime.hasPrefix("audio/mp4") } : pool
        guard let best = all.first(where: { $0.itag == 140 }) ?? all.max(by: { $0.bitrate < $1.bitrate }),
              let u = URL(string: best.url) else {
            throw ResolveError(message: "sin audio compatible")
        }
        return (u, best.indexEnd, best.ms.map { $0 / 1000 })
    }
}
