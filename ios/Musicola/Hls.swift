import AVFoundation

/// Arranque rápido del audio en el iPhone.
///
/// El reproductor de Apple (el mismo que usa Safari), con el audio de YouTube, recorre TODOS los
/// fragmentos del archivo antes de empezar a sonar. Con HLS, su formato nativo, empieza en cuanto
/// tiene el primer fragmento. Igual que hace el servidor para Safari, aquí se lee el índice
/// ("sidx") que YouTube pone al principio del archivo y se fabrica una lista HLS que apunta
/// directamente a YouTube por rangos de bytes. Todo desde el iPhone: el servidor no interviene.
final class Hls: NSObject, AVAssetResourceLoaderDelegate {
    static let shared = Hls()
    static let scheme = "musicolahls"
    let queue = DispatchQueue(label: "musicola.hls")

    private let lock = NSLock()
    private var lists: [String: (data: Data, at: Date)] = [:]
    private var inflight: [String: Task<URL, Error>] = [:]

    struct HlsError: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    func url(_ id: String) -> URL { URL(string: "\(Self.scheme)://lista/\(id).m3u8")! }

    private func cached(_ id: String) -> Data? {
        lock.lock(); defer { lock.unlock() }
        guard let e = lists[id], Date().timeIntervalSince(e.at) < 4 * 3600 else { return nil }
        return e.data
    }

    func invalidate(_ id: String) {
        lock.lock(); lists[id] = nil; lock.unlock()
    }

    /// Prepara la lista HLS de una canción ya resuelta. Devuelve la dirección para el reproductor.
    @MainActor
    func prepare(_ id: String, _ r: Resolver.Resolved) async throws -> URL {
        if cached(id) != nil { return url(id) }
        if let t = inflight[id] { return try await t.value }
        let t = Task<URL, Error> {
            let data = try await Self.build(r)
            self.lock.lock()
            self.lists[id] = (data, Date())
            if self.lists.count > 100 { self.lists.removeAll() }
            self.lock.unlock()
            return self.url(id)
        }
        inflight[id] = t
        defer { inflight[id] = nil }
        return try await t.value
    }

    private static func build(_ r: Resolver.Resolved) async throws -> Data {
        let end = r.indexEnd.map { max($0, 1023) } ?? 16383
        var req = URLRequest(url: r.url)
        req.setValue("bytes=0-\(end)", forHTTPHeaderField: "Range")
        req.setValue(r.userAgent, forHTTPHeaderField: "User-Agent")
        req.timeoutInterval = 8
        req.httpShouldHandleCookies = false
        let (head, resp) = try await API.session.data(for: req)
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        guard code == 206 || code == 200 else { throw HlsError(message: "índice: YouTube respondió \(code)") }
        guard let (initEnd, segs) = index(head), !segs.isEmpty else { throw HlsError(message: "audio sin índice") }
        let u = r.url.absoluteString
        var lines = [
            "#EXTM3U", "#EXT-X-VERSION:7",
            "#EXT-X-TARGETDURATION:\(Int((segs.map(\.dur).max() ?? 10).rounded(.up)))",
            "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS",
            "#EXT-X-MAP:URI=\"\(u)\",BYTERANGE=\"\(initEnd)@0\"",
        ]
        for s in segs {
            lines += [String(format: "#EXTINF:%.3f,", s.dur), "#EXT-X-BYTERANGE:\(s.len)@\(s.off)", u]
        }
        lines.append("#EXT-X-ENDLIST")
        return Data((lines.joined(separator: "\n") + "\n").utf8)
    }

    struct Seg { let off: Int; let len: Int; let dur: Double }

    /// (fin de la cabecera, fragmentos) a partir del índice sidx; nil si el archivo no lo tiene.
    static func index(_ d: Data) -> (Int, [Seg])? {
        let b = [UInt8](d)
        func be(_ p: Int, _ n: Int) -> UInt64 { b[p..<p + n].reduce(0) { $0 << 8 | UInt64($1) } }
        var i = 0
        while i + 8 <= b.count {
            var size = Int(be(i, 4))
            let typ = String(bytes: b[i + 4..<i + 8], encoding: .ascii) ?? ""
            if size == 1, i + 16 <= b.count { size = Int(be(i + 8, 8)) }
            if size < 8 { return nil }
            if typ == "sidx" {
                guard i + size <= b.count else { return nil }
                let s = i + 8
                let version = b[s]
                let timescale = Double(be(s + 8, 4))
                guard timescale > 0 else { return nil }
                var p: Int
                let first: Int
                if version == 0 { first = Int(be(s + 16, 4)); p = s + 20 } else { first = Int(be(s + 20, 8)); p = s + 28 }
                let count = Int(be(p + 2, 2))
                p += 4
                guard p + count * 12 <= i + size else { return nil }
                var off = i + size + first
                var segs: [Seg] = []
                for _ in 0..<count {
                    let ref = be(p, 4), dur = Double(be(p + 4, 4))
                    p += 12
                    if ref >> 31 != 0 { return nil } // índice de índices: no soportado
                    let len = Int(ref & 0x7FFF_FFFF)
                    segs.append(Seg(off: off, len: len, dur: dur / timescale))
                    off += len
                }
                return (i, segs)
            }
            if typ == "moof" { return nil }
            i += size
        }
        return nil
    }

    // El reproductor pide la lista por "musicolahls://": se la damos desde memoria.
    func resourceLoader(_ loader: AVAssetResourceLoader,
                        shouldWaitForLoadingOfRequestedResource req: AVAssetResourceLoadingRequest) -> Bool {
        guard let u = req.request.url, u.scheme == Self.scheme else { return false }
        let id = u.deletingPathExtension().lastPathComponent
        guard let data = cached(id) else {
            req.finishLoading(with: HlsError(message: "lista caducada"))
            return true
        }
        req.dataRequest?.respond(with: data)
        req.finishLoading()
        return true
    }
}
