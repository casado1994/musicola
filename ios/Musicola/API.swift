import Foundation

/// Lo que se pide al servidor de Musicola (lo mismo que usa la web).
enum API {
    static let session: URLSession = {
        let c = URLSessionConfiguration.default
        c.timeoutIntervalForRequest = 20
        c.httpMaximumConnectionsPerHost = 6
        c.urlCache = URLCache(memoryCapacity: 8 << 20, diskCapacity: 50 << 20)
        return URLSession(configuration: c)
    }()

    struct APIError: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    private static func url(_ path: String, _ query: [String: String] = [:]) -> URL {
        var c = URLComponents(url: Config.server.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { c.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) } }
        return c.url!
    }

    private static func get<T: Decodable>(_ path: String, _ query: [String: String] = [:], as: T.Type) async throws -> T {
        let (data, resp) = try await session.data(from: url(path, query))
        if let h = resp as? HTTPURLResponse, h.statusCode != 200 {
            let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
            throw APIError(message: detail ?? "El servidor respondió \(h.statusCode)")
        }
        return try JSONDecoder().decode(T.self, from: data)
    }

    static func search(_ q: String, videos: Bool) async throws -> [Track] {
        try await get("/api/search", ["q": q, "mode": videos ? "videos" : "songs"], as: [Track].self)
    }
    static func suggest(_ q: String) async throws -> [String] {
        try await get("/api/suggest", ["q": q], as: [String].self)
    }
    static func home() async throws -> HomeData {
        try await get("/api/home", as: HomeData.self)
    }
    static func searchPlaylists(_ q: String) async throws -> [YtList] {
        try await get("/api/playlists", ["q": q], as: [YtList].self)
    }
    static func playlist(_ id: String) async throws -> YtPlaylist {
        try await get("/api/playlist/\(id)", as: YtPlaylist.self)
    }
    static func artist(_ q: String) async throws -> ArtistInfo? {
        let (data, _) = try await session.data(from: url("/api/artist", ["q": q]))
        return try? JSONDecoder().decode(ArtistInfo.self, from: data)
    }
    static func artistMix(_ a: ArtistInfo) async throws -> [Track] {
        struct R: Decodable { var tracks: [Track] }
        return try await get("/api/artist/mix", ["id": a.id, "name": a.artist], as: R.self).tracks
    }
    static func radio(_ id: String) async throws -> [Track] {
        try await get("/api/radio/\(id)", as: [Track].self)
    }
    /// Audio servido por el servidor (reserva si YouTube no responde desde el iPhone)
    static func serverStream(_ id: String) -> URL { url("/api/stream/\(id)") }
    static func serverHls(_ id: String) -> URL { url("/api/hls/\(id).m3u8") }
    /// Tiempos de arranque para la página /debug del servidor
    static func debug(_ body: [String: Any]) {
        var req = URLRequest(url: url("/api/debug/client"))
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        session.dataTask(with: req).resume()
    }
    static func shareURL(_ t: Track) -> URL { url("/", ["v": t.id]) }
}
