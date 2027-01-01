import AVFoundation
import UIKit

/// Arranque rápido y reproducción completa del audio en el iPhone.
///
/// 1. El reproductor de Apple, con el audio de YouTube, recorre TODO el archivo antes de sonar.
///    Con HLS (su formato nativo) empieza con el primer trozo. Se lee el índice ("sidx") del
///    archivo y se fabrica una lista HLS de trozos de ~10 s.
/// 2. YouTube corta el audio a ~1 MB (un minuto) si se pide como lo pide el reproductor de Apple.
///    El APK lo pide como las apps de YouTube: POST con cuerpo "x\0", número de petición (&rn=) y
///    rango. El reproductor de Apple no sabe hacerlo, así que la app lleva un pequeño servidor
///    local (127.0.0.1) que pide cada trozo a YouTube de esa forma y se lo entrega al reproductor.
/// Todo pasa dentro del iPhone: el servidor de Musicola no interviene.
final class Hls {
    static let shared = Hls()

    struct Seg { let off: Int; let len: Int; let dur: Double }
    private struct Entry {
        var url: URL; var userAgent: String; var initEnd: Int; var segs: [Seg]; var at: Date; var rn = 0; var expected: Double?
        var size: Int?          // tamaño del archivo: para mezclar trozos de otra fuente tiene que ser el mismo
        var stale = false       // cambió la red: hay que pedir otra dirección
        var serverFirst = false // YouTube no entrega esta canción al iPhone: los trozos, del servidor
    }

    private let lock = NSLock()
    private var entries: [String: Entry] = [:]
    private var inflight: [String: Task<Void, Error>] = [:]
    private var chunks: [String: Data] = [:]     // trozos ya bajados (clave "id/off")
    private var chunkOrder: [String] = []
    private var chunkTasks: [String: Task<Data, Error>] = [:]

    struct HlsError: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    // Adelanto: trozos por delante de lo que va pidiendo el reproductor, solo de la canción que suena
    private static let aheadCount = 18           // ~3 minutos: aguanta túneles y zonas sin cobertura
    private var aheadId = "", aheadFrom = 0, aheadGen = 0, aheadRunning = false

    // Para el diagnóstico (/debug)
    private var failures: [String: String] = [:]
    private var rescues: [String: (fresh: Int, server: Int, why: String)] = [:]
    private var downloads: [String: Int] = [:]
    /// Por qué YouTube (y el servidor) han dejado de entregar esta canción; nil si va bien
    func failure(_ id: String) -> String? { lock.withLock { failures[id] } }
    func rescueNote(_ id: String) -> String? {
        lock.withLock { rescues.removeValue(forKey: id).map { "otra dirección \($0.fresh), servidor \($0.server) (\($0.why.prefix(80)))" } }
    }
    func downloadsNote() -> String {
        lock.withLock { downloads.sorted { $0.key < $1.key }.map { "\($0.key) \($0.value)" }.joined(separator: ", ") }
    }

    /// Cambio de red: lo ya bajado sirve; para el resto se piden direcciones nuevas
    func networkChanged() {
        lock.withLock {
            for k in entries.keys { entries[k]?.stale = true; entries[k]?.serverFirst = false }
            failures.removeAll()
        }
    }

    /// Duración real que da YouTube para el audio de esta canción
    func expected(_ id: String) -> Double? { entry(id)?.expected }

    /// El audio trae tiempos que no cuadran entre sí: no se usa desde el iPhone
    struct Incoherent: Error { let detail: String }

    func invalidate(_ id: String) {
        lock.lock(); entries[id] = nil; lock.unlock()
    }

    private func entry(_ id: String) -> Entry? {
        lock.lock(); defer { lock.unlock() }
        guard let e = entries[id], Date().timeIntervalSince(e.at) < 4 * 3600 else { return nil }
        return e
    }

    /// Prepara la canción (índice + primer trozo) y devuelve la dirección de su lista HLS local.
    @MainActor
    func prepare(_ id: String, _ r: Resolver.Resolved, at: Double = 0) async throws -> URL {
        let base = try await LocalServer.shared.base()
        if entry(id) == nil {
            if let t = inflight[id] { try await t.value } else {
                let t = Task { try await self.build(id, r) }
                inflight[id] = t
                defer { inflight[id] = nil }
                try await t.value
            }
        }
        // el trozo por el que se empieza, ya en memoria: así suena al instante
        var start = 0.0
        if let e = entry(id), let first = e.segs.first(where: { start += $0.dur; return start > at }) ?? e.segs.first {
            async let a = try? chunk(id, off: 0, len: e.initEnd)
            async let b = try? chunk(id, off: first.off, len: first.len)
            _ = await (a, b)
        }
        return base.appendingPathComponent("p/\(id).m3u8")
    }

    private func build(_ id: String, _ r: Resolver.Resolved) async throws {
        // En una sola petición, el índice y el primer trozo (~10 s): una ida y vuelta menos
        var r = r
        let end = (r.indexEnd.map { max($0, 1023) } ?? 16383) + 185_000
        let head: Data
        do { head = try await Self.fetch(r.url, rn: 0, from: 0, to: end, ua: r.userAgent) } catch {
            guard Self.isYouTube(r.url), !Task.isCancelled else { throw error }
            r = try await Resolver.shared.fresh(id, avoiding: r.userAgent)
            head = try await Self.fetch(r.url, rn: 0, from: 0, to: end, ua: r.userAgent)
        }
        guard let (initEnd, raw) = Self.index(head), !raw.isEmpty else { throw HlsError(message: "audio sin índice") }
        // Los tiempos del índice, de la cabecera y los que da YouTube deben cuadrar. Si no
        // (algún audio raro), con él la barra y el final de la canción irían mal.
        let segs = raw
        let total = raw.reduce(0) { $0 + $1.dur }
        let header = Self.mdhdSeconds(head.prefix(initEnd))
        for (name, v) in [("youtube", r.seconds), ("cabecera", header)] {
            if let v, v > 5, abs(total / v - 1) > 0.05 {
                throw Incoherent(detail: "índice \(Int(total)) s, \(name) \(Int(v)) s")
            }
        }
        lock.lock()
        entries[id] = Entry(url: r.url, userAgent: r.userAgent, initEnd: initEnd, segs: segs, at: Date(), rn: 1,
                            expected: r.seconds ?? header ?? total, size: Self.size(r.url))
        failures[id] = nil
        if entries.count > 100 { entries.removeAll() }
        lock.unlock()
        // la cabecera ya está bajada
        store("\(id)/0", head.prefix(initEnd))
        if let s = segs.first, head.count >= s.off + s.len { store("\(id)/\(s.off)", head.subdata(in: s.off..<s.off + s.len)) }
    }

    /// Lista HLS (con direcciones relativas al servidor local)
    func playlist(_ id: String) -> Data? {
        guard let e = entry(id) else { return nil }
        var lines = [
            "#EXTM3U", "#EXT-X-VERSION:7",
            "#EXT-X-TARGETDURATION:\(Int((e.segs.map(\.dur).max() ?? 10).rounded(.up)))",
            "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS",
            "#EXT-X-MAP:URI=\"/s/\(id)/0/\(e.initEnd)\"",
        ]
        for s in e.segs {
            lines += [String(format: "#EXTINF:%.3f,", s.dur), "/s/\(id)/\(s.off)/\(s.len)"]
        }
        lines.append("#EXT-X-ENDLIST")
        return Data((lines.joined(separator: "\n") + "\n").utf8)
    }

    /// Trozo que pide el reproductor: se sirve y se van adelantando los siguientes
    func playerChunk(_ id: String, off: Int, len: Int) async throws -> Data {
        if off > 0 { runAhead(id, from: off) }
        return try await chunk(id, off: off, len: len)
    }

    /// Adelanta, de uno en uno, hasta `aheadCount` trozos de la canción que suena. Al cambiar de
    /// canción se abandona la anterior. Las que solo se preparan NO pasan por aquí: de ellas basta el
    /// primer trozo (antes se descargaban enteras, varias a la vez, y competían con la que sonaba).
    private func runAhead(_ id: String, from: Int) {
        let gen: Int? = lock.withLock {
            aheadFrom = from
            if aheadId != id { aheadId = id; aheadGen += 1; aheadRunning = false }
            if aheadRunning { return nil }
            aheadRunning = true
            return aheadGen
        }
        guard let gen else { return }
        Task.detached(priority: .utility) {
            while true {
                let next: Seg? = self.lock.withLock {
                    guard self.aheadGen == gen else { return nil }
                    let s = self.entries[id]?.segs.lazy.filter { $0.off > self.aheadFrom }.prefix(Self.aheadCount)
                        .first { self.chunks["\(id)/\($0.off)"] == nil }
                    if s == nil { self.aheadRunning = false }
                    return s
                }
                guard let n = next else { return }
                do { _ = try await self.chunk(id, off: n.off, len: n.len) } catch {
                    self.lock.withLock { if self.aheadGen == gen { self.aheadRunning = false } }
                    return
                }
            }
        }
    }

    /// Un trozo del audio: de memoria si ya está; si no, se pide a YouTube como el APK.
    func chunk(_ id: String, off: Int, len: Int) async throws -> Data {
        let key = "\(id)/\(off)"
        let task: Task<Data, Error>
        lock.lock()
        if let d = chunks[key], d.count >= len { lock.unlock(); return d.prefix(len) }
        if let t = chunkTasks[key] { task = t } else {
            task = Task { try await self.download(id, off: off, len: len) }
            chunkTasks[key] = task
        }
        lock.unlock()
        defer { lock.lock(); chunkTasks[key] = nil; lock.unlock() }
        let d = try await task.value
        store(key, d)
        return d
    }

    /// Baja un trozo. Primero de YouTube con la dirección que tenemos; si falla o se eterniza, con una
    /// dirección nueva de otro cliente; y si tampoco, ESE MISMO trozo del servidor de Musicola (es el
    /// mismo archivo). El reproductor no se entera: la música no se corta ni vuelve a empezar.
    private func download(_ id: String, off: Int, len: Int) async throws -> Data {
        guard let first = entry(id) else { throw HlsError(message: "canción caducada") }
        await NetWatch.shared.waitOnline()
        if first.stale, let r = try? await Resolver.shared.resolve(id), Self.size(r.url) == first.size {
            lock.withLock { entries[id]?.url = r.url; entries[id]?.userAgent = r.userAgent; entries[id]?.stale = false }
        }
        guard let e = entry(id) else { throw HlsError(message: "canción caducada") }
        let rn: Int = lock.withLock { let n = (entries[id]?.rn ?? 1) + 1; entries[id]?.rn = n; return n }
        let size = e.size, to = off + len - 1
        let broken = Self.testFail && e.segs.count > 3 && off > e.segs[2].off

        let youtube: @Sendable () async throws -> (Data, Resolver.Resolved?) = {
            if broken { throw HlsError(message: "fallo de prueba") }
            let d = try await Self.fetch(e.url, rn: rn, from: off, to: to, ua: e.userAgent)
            guard d.count >= len else { throw HlsError(message: "trozo incompleto (\(d.count) de \(len))") }
            return (d, nil)
        }
        let renewed: @Sendable () async throws -> (Data, Resolver.Resolved?) = {
            if broken || !Self.isYouTube(e.url) { throw HlsError(message: "sin otra dirección") }
            let recent = Date().timeIntervalSince(e.at) < 1800
            let r = try await Resolver.shared.fresh(id, avoiding: recent ? e.userAgent : nil)
            guard Self.size(r.url) == size else { throw HlsError(message: "otro archivo") }
            let d = try await Self.fetch(r.url, rn: rn + 1, from: off, to: to, ua: r.userAgent)
            guard d.count >= len else { throw HlsError(message: "trozo incompleto") }
            return (d, r)
        }
        let server: @Sendable () async throws -> (Data, Resolver.Resolved?) = {
            let (d, total) = try await Self.fetchSized(API.serverStream(id), rn: 0, from: off, to: to, ua: "Musicola")
            guard size == nil || total == size else { throw HlsError(message: "el servidor tiene otro archivo") }
            guard d.count >= len else { throw HlsError(message: "servidor: trozo incompleto") }
            return (d, nil)
        }
        let ops = e.serverFirst ? [server, youtube] : [youtube, renewed, server]
        do {
            let (i, (d, r), errors) = try await firstGood(stagger: off == e.segs.first?.off ? 3 : 6, ops)
            lock.withLock {
                downloads[id, default: 0] += 1
                failures[id] = nil
                guard i > 0 || e.serverFirst else { return }
                var n = rescues[id] ?? (0, 0, "")
                if let w = errors.first { n.why = w }
                if let r {
                    n.fresh += 1
                    entries[id]?.url = r.url; entries[id]?.userAgent = r.userAgent
                } else if i == (e.serverFirst ? 0 : 2) {
                    n.server += 1
                    if n.server >= 2 { entries[id]?.serverFirst = true }
                }
                rescues[id] = n
            }
            return d
        } catch {
            print("[musicola] trozo \(off): \(error.localizedDescription)")
            if NetWatch.shared.online { lock.withLock { failures[id] = error.localizedDescription } }
            throw error
        }
    }
    /// Solo pruebas (-testfail): YouTube deja de entregar el audio a partir del cuarto trozo
    private static let testFail = ProcessInfo.processInfo.arguments.contains("-testfail")

    private func store(_ key: String, _ d: Data) {
        lock.lock(); defer { lock.unlock() }
        if chunks[key] == nil { chunkOrder.append(key) }
        chunks[key] = Data(d)
        while chunkOrder.count > 100 { chunks[chunkOrder.removeFirst()] = nil } // ~16 MB como mucho
    }

    /// Petición a YouTube igual que el APK (YoutubeHttpDataSource de NewPipe)
    static func fetch(_ url: URL, rn: Int, from: Int, to: Int, ua: String) async throws -> Data {
        try await fetchSized(url, rn: rn, from: from, to: to, ua: ua).0
    }
    static func isYouTube(_ u: URL) -> Bool { u.host?.contains("googlevideo") == true }
    /// Tamaño del archivo según la dirección de YouTube (clen)
    static func size(_ u: URL) -> Int? {
        URLComponents(url: u, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "clen" }?.value.flatMap { Int($0) }
    }

    /// Devuelve también el tamaño total del archivo, si lo dice la respuesta
    static func fetchSized(_ url: URL, rn: Int, from: Int, to: Int, ua: String) async throws -> (Data, Int?) {
        var s = url.absoluteString
        if url.host?.contains("googlevideo") == true, !s.contains("&rn=") { s += "&rn=\(rn)" }
        var req = URLRequest(url: URL(string: s)!)
        if url.host?.contains("googlevideo") == true { // las apps de YouTube piden el audio con POST
            req.httpMethod = "POST"
            req.httpBody = Data([0x78, 0])
        }
        req.setValue("bytes=\(from)-\(to)", forHTTPHeaderField: "Range")
        req.setValue(ua, forHTTPHeaderField: "User-Agent")
        req.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        req.timeoutInterval = 12
        req.httpShouldHandleCookies = false
        let (d, resp) = try await API.session.data(for: req)
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        guard code == 206 || code == 200 else { throw HlsError(message: "YouTube respondió \(code)") }
        if code == 200 && from > 0 { // ignoró el rango: se recorta
            guard d.count > from else { throw HlsError(message: "rango ignorado") }
            return (d.subdata(in: from..<min(d.count, to + 1)), d.count)
        }
        let total = (resp as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Range")?.split(separator: "/").last.flatMap { Int($0) }
        return (d, total)
    }

    /// Duración según la cabecera del audio (caja mdhd)
    static func mdhdSeconds(_ d: Data) -> Double? {
        let b = [UInt8](d)
        guard let r = d.range(of: Data("mdhd".utf8)) else { return nil }
        let s = r.upperBound - d.startIndex
        func be(_ p: Int, _ n: Int) -> UInt64 { b[p..<p + n].reduce(0) { $0 << 8 | UInt64($1) } }
        guard s + 32 <= b.count else { return nil }
        let v = b[s]
        let (ts, du): (UInt64, UInt64) = v == 0 ? (be(s + 12, 4), be(s + 16, 4)) : (be(s + 20, 4), be(s + 24, 8))
        return ts > 0 ? Double(du) / Double(ts) : nil
    }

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
}

/// Servidor HTTP mínimo en 127.0.0.1 (solo accesible desde el propio iPhone) que entrega al
/// reproductor la lista HLS y los trozos de audio. Hecho con sockets clásicos (como GCDWebServer):
/// la versión anterior (Network.framework) no aceptaba conexiones en un iPhone real.
final class LocalServer {
    static let shared = LocalServer()
    private let lock = NSLock()
    private var fd: Int32 = -1
    private var port: UInt16 = 0
    private var generation = 0
    private let io = DispatchQueue(label: "musicola.local.io", attributes: .concurrent)

    private init() {
        // Al volver a primer plano iOS puede haber cerrado el socket: se comprueba
        NotificationCenter.default.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: nil) { _ in
            if !LocalServer.shared.alive() { LocalServer.shared.restart() }
        }
    }

    /// Dirección base; arranca (o rearranca) el servidor si hace falta
    func base() async throws -> URL {
        let p: UInt16 = try lock.withLock {
            if fd < 0 || port == 0 { try startLocked() }
            return port
        }
        return URL(string: "http://127.0.0.1:\(p)")!
    }

    /// Cierra y vuelve a abrir (nuevo puerto)
    func restart() {
        lock.withLock {
            if fd >= 0 { generation += 1; Darwin.close(fd); fd = -1; port = 0 }
            try? startLocked()
        }
    }

    /// ¿Sigue aceptando conexiones? (prueba real de conexión)
    func alive() -> Bool {
        let p = lock.withLock { port }
        guard p != 0 else { return false }
        let c = socket(AF_INET, SOCK_STREAM, 0)
        guard c >= 0 else { return false }
        defer { Darwin.close(c) }
        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = p.bigEndian
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        let r = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(c, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
        return r == 0
    }

    struct ServerError: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    private func startLocked() throws {
        let s = socket(AF_INET, SOCK_STREAM, 0)
        guard s >= 0 else { throw ServerError(message: "socket \(errno)") }
        var yes: Int32 = 1
        setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        setsockopt(s, SOL_SOCKET, SO_NOSIGPIPE, &yes, socklen_t(MemoryLayout<Int32>.size))
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0 // el sistema elige uno libre
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        var r = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(s, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
        guard r == 0 else { Darwin.close(s); throw ServerError(message: "bind \(errno)") }
        guard listen(s, 64) == 0 else { Darwin.close(s); throw ServerError(message: "listen \(errno)") }
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        r = withUnsafeMutablePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(s, $0, &len) }
        }
        guard r == 0 else { Darwin.close(s); throw ServerError(message: "getsockname \(errno)") }
        fd = s
        port = UInt16(bigEndian: addr.sin_port)
        print("[musicola] servidor local en el puerto \(port)")
        let gen = generation
        let t = Thread { [weak self] in self?.acceptLoop(s, gen) }
        t.name = "musicola.local.accept"
        t.qualityOfService = .userInitiated
        t.start()
    }

    private func acceptLoop(_ s: Int32, _ gen: Int) {
        while true {
            var p = pollfd(fd: s, events: Int16(POLLIN), revents: 0)
            let r = poll(&p, 1, 1000)
            if lock.withLock({ generation != gen }) { return } // rearrancado: este hilo sobra
            if r == 0 || (r < 0 && errno == EINTR) { continue }
            let bad = r < 0 || (p.revents & Int16(POLLERR | POLLHUP | POLLNVAL)) != 0
            let c = bad ? -1 : accept(s, nil, nil)
            if c < 0 {
                if !bad && (errno == EINTR || errno == EAGAIN) { continue }
                // socket anulado por iOS: se cierra y el próximo uso lo reabre
                lock.withLock { if generation == gen { generation += 1; Darwin.close(s); fd = -1; port = 0 } }
                return
            }
            var yes: Int32 = 1
            setsockopt(c, SOL_SOCKET, SO_NOSIGPIPE, &yes, socklen_t(MemoryLayout<Int32>.size))
            io.async { self.serve(c) }
        }
    }

    private func serve(_ c: Int32) {
        // Leer la petición hasta la línea en blanco
        var buf = [UInt8](repeating: 0, count: 8192)
        var req = Data()
        while req.count < 65536 {
            let n = read(c, &buf, buf.count)
            if n < 0 && errno == EINTR { continue }
            if n <= 0 { Darwin.close(c); return }
            req.append(buf, count: n)
            if req.range(of: Data("\r\n\r\n".utf8)) != nil { break }
        }
        let head = String(decoding: req, as: UTF8.self)
        let sem = DispatchSemaphore(value: 0)
        var out = Data()
        Task.detached(priority: .userInitiated) {
            out = await self.response(head)
            sem.signal()
        }
        sem.wait()
        out.withUnsafeBytes { raw in
            var off = 0
            while off < raw.count {
                let n = write(c, raw.baseAddress! + off, raw.count - off)
                if n < 0 && errno == EINTR { continue }
                if n <= 0 { break }
                off += n
            }
        }
        Darwin.close(c)
    }

    private func response(_ head: String) async -> Data {
        let lines = head.components(separatedBy: "\r\n")
        let parts = (lines.first ?? "").split(separator: " ")
        let method = parts.first.map(String.init) ?? "GET"
        let path = parts.count > 1 ? String(parts[1]) : "/"
        var range: (Int, Int?)?
        for l in lines.dropFirst() where l.lowercased().hasPrefix("range:") {
            let v = l.split(separator: "=").last.map(String.init) ?? ""
            let ab = v.split(separator: "-", omittingEmptySubsequences: false)
            if let a = Int(ab.first?.trimmingCharacters(in: .whitespaces) ?? "") {
                range = (a, ab.count > 1 ? Int(ab[1].trimmingCharacters(in: .whitespaces)) : nil)
            }
        }
        let seg = path.split(separator: "/").map(String.init)
        var body: Data?
        var type = "audio/mp4"
        if seg.count == 2, seg[0] == "p", seg[1].hasSuffix(".m3u8") {
            body = Hls.shared.playlist(String(seg[1].dropLast(5)))
            type = "application/vnd.apple.mpegurl"
        } else if seg.count == 4, seg[0] == "s", let off = Int(seg[2]), let len = Int(seg[3]) {
            body = try? await Hls.shared.playerChunk(seg[1], off: off, len: len)
        }
        guard let full = body else {
            return Data("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".utf8)
        }
        var header: String
        var payload = full
        if let (a, b) = range, a < full.count {
            let end = min(b ?? full.count - 1, full.count - 1)
            payload = full.subdata(in: a..<end + 1)
            header = "HTTP/1.1 206 Partial Content\r\nContent-Range: bytes \(a)-\(end)/\(full.count)\r\n"
        } else {
            header = "HTTP/1.1 200 OK\r\n"
        }
        header += "Content-Type: \(type)\r\nContent-Length: \(payload.count)\r\nAccept-Ranges: bytes\r\n" +
                  "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
        var d = Data(header.utf8)
        if method != "HEAD" { d.append(payload) }
        return d
    }
}
