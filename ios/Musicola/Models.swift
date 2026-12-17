import Foundation

/// Servidor de Musicola: búsquedas, Inicio, playlists, sugerencias, mixes y radio (como la web).
/// El audio se pide a YouTube desde el propio iPhone (Resolver); el servidor es la reserva.
enum Config {
    static let server = URL(string: "https://p01--musicola--bxwqmgr26l5m.code.run")!
}

struct Track: Codable, Identifiable, Hashable {
    var id: String
    var title: String
    var channel: String
    var duration: Double?
    var thumb: String?

    var thumbURL: URL? {
        URL(string: thumb?.isEmpty == false ? thumb! : "https://i.ytimg.com/vi/\(id)/mqdefault.jpg")
    }
    /// Portada grande (reproductor completo, pantalla de bloqueo, CarPlay)
    var bigThumbURL: URL? { URL(string: "https://i.ytimg.com/vi/\(id)/hqdefault.jpg") }

    enum CodingKeys: String, CodingKey { case id, title, channel, duration, thumb }
    init(id: String, title: String, channel: String, duration: Double? = nil, thumb: String? = nil) {
        self.id = id; self.title = title; self.channel = channel; self.duration = duration; self.thumb = thumb
    }
    init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = (try? c.decode(String.self, forKey: .title)) ?? "Sin título"
        channel = (try? c.decode(String.self, forKey: .channel)) ?? ""
        if let v = try? c.decode(Double.self, forKey: .duration) { duration = v }
        else if let s = try? c.decode(String.self, forKey: .duration), let v = Double(s) { duration = v }
        else { duration = nil }
        thumb = try? c.decode(String.self, forKey: .thumb)
    }
}

struct Playlist: Codable, Identifiable, Hashable {
    var id: String
    var name: String
    var tracks: [Track]
}

/// Lista de YouTube (resultado de búsqueda o estantería del Inicio)
struct YtList: Codable, Identifiable, Hashable {
    var id: String
    var title: String
    var author: String?
    var sub: String?
    var count: Int?
    var thumb: String?
    var subtitle: String {
        let a = author ?? sub ?? ""
        if let n = count { return a.isEmpty ? "\(n) vídeos" : "\(a) · \(n) vídeos" }
        return a
    }
}

struct YtPlaylist: Codable, Hashable {
    var id: String?
    var title: String?
    var author: String?
    var tracks: [Track]
}

struct HomeShelf: Codable, Hashable, Identifiable {
    var title: String
    var items: [YtList]
    var id: String { title }
}

struct HomeData: Codable { var shelves: [HomeShelf] }

struct ArtistInfo: Codable, Hashable {
    var id: String
    var artist: String
    var thumb: String?
    var count: Int?
}

func fmtTime(_ s: Double) -> String {
    guard s.isFinite, s >= 0 else { return "0:00" }
    let t = Int(s)
    return t >= 3600 ? String(format: "%d:%02d:%02d", t / 3600, (t % 3600) / 60, t % 60)
                     : String(format: "%d:%02d", t / 60, t % 60)
}

/// Artista principal de un canal ("Estopa - Topic", "Bad Bunny & Jhay Cortez" → "Estopa", "Bad Bunny")
func mainArtist(_ channel: String) -> String {
    var s = channel
    for suf in [" - Topic", "VEVO", " Official", " Oficial"] {
        if s.lowercased().hasSuffix(suf.lowercased()) { s = String(s.dropLast(suf.count)) }
    }
    s = s.trimmingCharacters(in: .whitespaces)
    for sep in [",", " & ", " feat. ", " feat ", " ft. ", " x "] {
        if let r = s.range(of: sep, options: .caseInsensitive) { s = String(s[..<r.lowerBound]) }
    }
    s = s.trimmingCharacters(in: .whitespaces)
    return s.count >= 2 ? s : ""
}
