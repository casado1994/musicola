import AVFoundation
import Combine
import MediaPlayer
import UIKit

/// Todo el estado de Musicola: cola, reproducción, favoritos, listas e historial.
@MainActor
final class Player: ObservableObject {
    static let shared = Player()

    // Cola y reproducción
    @Published var queue: [Track] = [] { didSet { scheduleSave() } }
    @Published var index: Int = 0 { didSet { scheduleSave() } }
    @Published var isPlaying = false
    @Published var isLoading = false
    /// Posición y duración van aparte: cambian cada medio segundo y no deben redibujar toda la app
    final class Clock: ObservableObject {
        @Published var position: Double = 0
        @Published var duration: Double = 0
        /// 1 mientras suena de verdad, 0 en pausa o cargando
        @Published var rate: Double = 0
        /// Cuándo se tomó `position`: la barra avanza sola desde ahí, fotograma a fotograma
        var stamp = Date()
        /// Posición en este instante (como hace la pantalla de bloqueo)
        func now(_ at: Date = Date()) -> Double {
            let p = position + at.timeIntervalSince(stamp) * rate
            return duration > 0 ? min(max(p, 0), duration) : max(p, 0)
        }
    }
    let clock = Clock()
    var position: Double {
        get { clock.position }
        set {
            clock.stamp = Date()
            if abs(clock.position - newValue) > 0.01 { clock.position = newValue }
        }
    }
    /// Mientras el reproductor hace un salto, no se hace caso a las posiciones viejas que aún da
    private var seeking = false
    var duration: Double {
        get { clock.duration }
        set { if clock.duration != newValue { clock.duration = newValue } }
    }
    @Published var shuffle = false { didSet { scheduleSave(); shuffleNext = nil; if !restoring, isPlaying { prefetchNext() } } }
    @Published var repeatMode = 0 { didSet { scheduleSave() } } // 0 no, 1 toda la cola, 2 la canción
    @Published var radio = true { didSet { scheduleSave() } }

    // Biblioteca
    @Published var favs: [Track] = [] { didSet { scheduleSave() } }
    @Published var playlists: [Playlist] = [] { didSet { scheduleSave() } }
    @Published var searches: [String] = [] { didSet { scheduleSave() } }
    @Published var artistInfo: [String: ArtistInfo] = [:] { didSet { scheduleSave() } }
    struct ArtistStat: Codable { var name: String; var n: Int; var last: Date; var thumb: String? }
    @Published var artistStats: [String: ArtistStat] = [:] { didSet { scheduleSave() } }

    // Avisos breves en pantalla
    @Published var toast: String?

    var current: Track? { queue.indices.contains(index) ? queue[index] : nil }

    private let player = AVPlayer()
    private var timeObserver: Any?
    private var itemObservers: [NSKeyValueObservation] = []
    private var endObserver: NSObjectProtocol?
    private var loadToken = UUID()
    /// Carga a la que pertenece lo que el reproductor tiene puesto. Al cambiar de canción, hasta que
    /// entra la nueva, el reproductor sigue dando el minuto de la ANTERIOR: no hay que hacerle caso.
    private var itemToken: UUID?
    private var itemIsCurrent: Bool { itemToken == loadToken }
    private var played: [String] = []
    private var radioLoading = false
    private var saveTask: Task<Void, Never>?
    private var restoring = true

    private init() {
        load()
        restoring = false
        player.automaticallyWaitsToMinimizeStalling = true
        timeObserver = player.addPeriodicTimeObserver(forInterval: CMTime(seconds: 0.5, preferredTimescale: 600), queue: .main) { [weak self] t in
            MainActor.assumeIsolated {
                guard let self else { return }
                if self.testHls, self.position > 75, !self.testPassed, let c = self.current { // prueba automática
                    self.testPassed = true
                    API.debug(["cancion": String(c.title.prefix(40)), "motor": "app iPhone", "prueba": "pasa del minuto: \(Int(self.position)) s"])
                }
                // El tiempo es el que da el reproductor, sin correcciones.
                if let item = self.player.currentItem, self.itemIsCurrent, item.status == .readyToPlay {
                    let d = item.duration.seconds
                    if d.isFinite, d > 0 {
                        self.duration = d
                        self.checkCoherent(item, d)
                    }
                    if !self.seeking, t.seconds.isFinite { self.position = t.seconds }
                }
                self.syncRate()
                self.syncNowPlayingIfNeeded()
                // Cerca del final, se confirma que la siguiente está lista
                if self.duration > 30, self.duration - self.position < 25, self.nearEnd != self.loadToken {
                    self.nearEnd = self.loadToken
                    self.prefetchNext()
                }
            }
        }
        setupSession()
        setupRemote()
        startWatchdog()
        NetWatch.shared.start(onChange: {
            API.session.flush {}
            Hls.shared.networkChanged()
            Task { @MainActor in
                await Resolver.shared.invalidateAll()
                let p = Player.shared
                p.iphoneBlockedUntil = .distantPast
                p.resolveFails = []
                p.attempt = p.attempt.filter { $0.key == p.current?.id }
            }
        }, onOnline: {
            Task { @MainActor in
                let p = Player.shared
                guard p.waitingNetwork, let t = p.current else { return }
                p.waitingNetwork = false
                p.load(t, autoplay: !p.userPaused, at: p.position)
            }
        })
        NotificationCenter.default.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: nil) { _ in
            Task { await Resolver.shared.warmUp() }
        }
        // «Seguir escuchando» lista para sonar al momento, por donde iba
        if let c = current { prepare(c.id, at: position) } else { Task { await Resolver.shared.warmUp() } }
    }

    // MARK: - Sesión de audio, pantalla de bloqueo y CarPlay «Reproduciendo»

    private func setupSession() {
        let s = AVAudioSession.sharedInstance()
        try? s.setCategory(.playback, mode: .default, policy: .longFormAudio)
        NotificationCenter.default.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { [weak self] n in
            guard let info = n.userInfo, let raw = info[AVAudioSessionInterruptionTypeKey] as? UInt,
                  let type = AVAudioSession.InterruptionType(rawValue: raw) else { return }
            MainActor.assumeIsolated {
                if type == .ended, let o = info[AVAudioSessionInterruptionOptionKey] as? UInt,
                   AVAudioSession.InterruptionOptions(rawValue: o).contains(.shouldResume) {
                    if let self, !self.userPaused { self.play() }
                }
            }
        }
    }

    private func setupRemote() {
        let c = MPRemoteCommandCenter.shared()
        // Mandos de la pantalla de bloqueo, auriculares y CarPlay. Pueden llegar por cualquier
        // hilo: se pasan siempre al principal (antes podía cerrarse la app).
        func onMain(_ f: @escaping @MainActor () -> Void) {
            if Thread.isMainThread { MainActor.assumeIsolated { f() } } else { DispatchQueue.main.async { f() } }
        }
        c.playCommand.addTarget { [weak self] _ in onMain { self?.play() }; return .success }
        c.pauseCommand.addTarget { [weak self] _ in onMain { self?.pause() }; return .success }
        c.togglePlayPauseCommand.addTarget { [weak self] _ in onMain { self?.togglePlay() }; return .success }
        c.nextTrackCommand.addTarget { [weak self] _ in onMain { self?.next() }; return .success }
        c.previousTrackCommand.addTarget { [weak self] _ in onMain { self?.previous() }; return .success }
        c.changePlaybackPositionCommand.addTarget { [weak self] e in
            if let e = e as? MPChangePlaybackPositionCommandEvent {
                let t = e.positionTime
                onMain { self?.seek(t) }
            }
            return .success
        }
        c.likeCommand.isEnabled = true
        c.likeCommand.localizedTitle = "Favorita"
        c.likeCommand.addTarget { [weak self] _ in
            onMain { if let t = self?.current { self?.toggleFav(t) } }
            return .success
        }
    }

    private var artworkFor: String?
    private var artwork: MPMediaItemArtwork?

    /// Lo último que se dio a la pantalla de bloqueo (posición, ritmo, duración, cuándo): ella
    /// cuenta sola a partir de ahí, así que se corrige si se separa de lo real.
    private var np: (pos: Double, rate: Double, dur: Double, at: Date) = (0, 0, 0, .distantPast)
    private var rateNow: Double { player.timeControlStatus == .playing && itemIsCurrent ? 1.0 : 0.0 }

    private func syncNowPlayingIfNeeded() {
        guard current != nil else { return }
        let expected = np.pos + Date().timeIntervalSince(np.at) * np.rate
        let d = duration > 0 ? duration : (current?.duration ?? 0)
        if abs(expected - position) > 1.5 || abs(d - np.dur) > 0.5 || rateNow != np.rate {
            updateNowPlaying()
        }
    }

    func updateNowPlaying() {
        guard let t = current else {
            MPNowPlayingInfoCenter.default().nowPlayingInfo = nil
            return
        }
        var info: [String: Any] = [
            MPMediaItemPropertyTitle: t.title,
            MPMediaItemPropertyArtist: t.channel,
            MPNowPlayingInfoPropertyElapsedPlaybackTime: position,
            // solo avanza cuando de verdad suena (no mientras carga)
            MPNowPlayingInfoPropertyPlaybackRate: rateNow,
            MPNowPlayingInfoPropertyDefaultPlaybackRate: 1.0,
            MPNowPlayingInfoPropertyMediaType: MPNowPlayingInfoMediaType.audio.rawValue,
        ]
        let d = duration > 0 ? duration : (t.duration ?? 0)
        if d > 0 { info[MPMediaItemPropertyPlaybackDuration] = d }
        np = (position, rateNow, d, Date())
        if artworkFor == t.id, let a = artwork { info[MPMediaItemPropertyArtwork] = a }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info
        MPNowPlayingInfoCenter.default().playbackState = isPlaying ? .playing : .paused
        if artworkFor != t.id, let url = t.bigThumbURL {
            artworkFor = t.id
            artwork = nil
            Task {
                guard let (data, _) = try? await API.session.data(from: url), let img = UIImage(data: data) else { return }
                let square = Self.squared(img)
                await MainActor.run {
                    guard self.current?.id == t.id else { return }
                    self.artwork = MPMediaItemArtwork(boundsSize: square.size) { _ in square }
                    self.updateNowPlaying()
                }
            }
        }
    }

    /// Las portadas de YouTube son 4:3 con franjas: se recorta el centro cuadrado
    nonisolated static func squared(_ img: UIImage) -> UIImage {
        let s = min(img.size.width, img.size.height * 0.75)
        let rect = CGRect(x: (img.size.width - s) / 2, y: (img.size.height - s) / 2, width: s, height: s)
        guard let cg = img.cgImage?.cropping(to: CGRect(x: rect.minX * img.scale, y: rect.minY * img.scale,
                                                         width: rect.width * img.scale, height: rect.height * img.scale)) else { return img }
        return UIImage(cgImage: cg, scale: img.scale, orientation: img.imageOrientation)
    }

    // MARK: - Reproducción

    func play(_ tracks: [Track], at i: Int = 0, shuffled: Bool = false) {
        guard !tracks.isEmpty else { return }
        var list = tracks
        var start = i
        if shuffled { list.shuffle(); start = 0 }
        queue = list
        playIndex(start)
    }

    /// Tocar una canción suelta (resultado de búsqueda): suena ya y, con la radio, le siguen parecidas
    func playNow(_ t: Track) {
        queue = [t]
        playIndex(0)
    }

    func playIndex(_ i: Int, autoplay: Bool = true) {
        guard queue.indices.contains(i) else { return }
        itemToken = nil // lo que tiene puesto el reproductor ya no es la canción actual
        clock.rate = 0
        shuffleNext = nil
        index = i
        let t = queue[i]
        position = 0
        duration = t.duration ?? 0
        if autoplay {
            noteListen(t)
            load(t, autoplay: true)
        } else {
            player.replaceCurrentItem(with: nil)
        }
        updateNowPlaying()
        extendRadioIfNeeded()
        // las siguientes se preparan en cuanto esta suena (ver observe), para no quitarle conexión
    }

    /// De dónde sale el audio, por orden de preferencia. Si una forma falla o no arranca en
    /// unos segundos, se pasa a la siguiente.
    enum Source: Int, CaseIterable {
        case hls          // lista HLS hecha en el iPhone apuntando a YouTube (arranque inmediato)
        case direct       // el archivo de YouTube tal cual (el iPhone lo recorre antes de sonar)
        case serverHls    // el servidor de Musicola, en HLS
        case server       // el servidor, archivo normal
        var name: String { ["iphone-hls", "iphone-directo", "servidor-hls", "servidor"][rawValue] }
    }
    private var attempt: [String: Source] = [:]
    private var hlsRetried = Set<String>()
    private weak var endedItem: AVPlayerItem?
    private var testPassed = false
    private var iphoneBlockedUntil = Date.distantPast // YouTube no da audio a este iPhone: al servidor directamente
    private let testHls = ProcessInfo.processInfo.arguments.contains("-testhls")
    private struct Timing { var id: String; var start: Date; var resolve: Int?; var index: Int?; var source: Source; var reported = false }
    private var timing: Timing?

    private func load(_ t: Track, autoplay: Bool, at: Double = 0, from: Source? = nil) {
        let token = UUID()
        loadToken = token
        isLoading = true
        if autoplay { userPaused = false }
        wdStuck = 0; wdLast = -1
        suspended = false; pausedAt = nil
        seeking = at > 1 // hasta llegar al punto de partida no se hace caso al reloj del reproductor
        // Que iOS no duerma la app mientras prepara la siguiente (iPhone bloqueado, CarPlay)
        let bg = UIApplication.shared.beginBackgroundTask(withName: "musicola-carga")
        waitingNetwork = false
        clock.rate = 0
        player.pause()
        // Contador a cero (o donde toque) desde el primer momento, no el de la canción anterior
        position = at
        duration = t.duration ?? 0
        Task {
            defer { UIApplication.shared.endBackgroundTask(bg) }
            var source = from ?? attempt[t.id] ?? (Date() < iphoneBlockedUntil ? .serverHls : .hls)
            let start = Date()
            var url = API.serverStream(t.id)
            var headers: [String: String] = [:]
            var resolveMs: Int?, indexMs: Int?
            var hls = false
            if source.rawValue <= Source.direct.rawValue {
                do {
                    // -testhls (solo pruebas): la lista HLS del iPhone, pero con el audio del servidor
                    let r = try await resolved(t.id)
                    resolveFails = []
                    resolveMs = Int(Date().timeIntervalSince(start) * 1000)
                    headers["User-Agent"] = r.userAgent
                    url = r.url
                    if source == .hls {
                        let t1 = Date()
                        do {
                            url = try await Hls.shared.prepare(t.id, r, at: at)
                            hls = true
                            indexMs = Int(Date().timeIntervalSince(t1) * 1000)
                        } catch let e as Hls.Incoherent {
                            // audio con tiempos que no cuadran: mejor el del servidor
                            report(t, extra: ["fallo": "iphone-hls: \(e.detail)"])
                            source = .serverHls
                        } catch {
                            // El archivo directo de YouTube da al reproductor de Apple duraciones al
                            // doble en muchos audios: mejor el servidor de Musicola.
                            print("[musicola] sin HLS (\(error.localizedDescription)): servidor")
                            report(t, extra: ["fallo": "iphone-hls: \(error.localizedDescription)"])
                            source = .serverHls
                        }
                    }
                } catch {
                    print("[musicola] audio desde el iPhone falló (\(error.localizedDescription)); uso el servidor")
                    report(t, extra: ["fallo": "youtube desde el iPhone (\(Int(Date().timeIntervalSince(start) * 1000)) ms): \(error.localizedDescription)"])
                    // Una canción suelta puede fallar (retirada, con edad mínima…). Solo si fallan dos
                    // distintas seguidas se entiende que YouTube no quiere a este iPhone por ahora.
                    if NetWatch.shared.online { resolveFails.insert(t.id) }
                    if resolveFails.count >= 2 { iphoneBlockedUntil = Date().addingTimeInterval(300); resolveFails = [] }
                    source = .serverHls
                }
            }
            if source == .serverHls { url = API.serverHls(t.id) }
            if source == .server { url = API.serverStream(t.id) }
            attempt[t.id] = source
            guard token == loadToken else { return }
            if hls { headers = [:] } // la lista y los trozos los sirve la propia app
            let asset = AVURLAsset(url: url, options: headers.isEmpty ? nil : ["AVURLAssetHTTPHeaderFieldsKey": headers])
            let item = AVPlayerItem(asset: asset)
            item.preferredForwardBufferDuration = 30
            timing = Timing(id: t.id, start: start, resolve: resolveMs, index: indexMs, source: source)
            observe(item, track: t, at: at)
            player.replaceCurrentItem(with: item)
            itemToken = token
            // Vigilante: si la lista HLS del iPhone no suena en 7 s, se prueba la siguiente forma
            if autoplay && source == .hls {
                Task {
                    try? await Task.sleep(nanoseconds: 7_000_000_000)
                    if token == loadToken, !userPaused, player.currentItem === item, timing?.reported != true, NetWatch.shared.online,
                       seeking || player.timeControlStatus == .waitingToPlayAtSpecifiedRate {
                        fallback(t, reason: "no arrancó en 7 s")
                    }
                }
            }
            if at > 1 {
                await player.seek(to: CMTime(seconds: at, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
                guard token == loadToken else { return }
                seeking = false
            }
            guard token == loadToken else { return }
            if autoplay && !userPaused { player.playImmediately(atRate: 1); isPlaying = true }
            updateNowPlaying()
        }
    }

    /// Pasa a la siguiente forma de conseguir el audio de esta canción.
    private func fallback(_ t: Track, reason: String) {
        guard current?.id == t.id else { return }
        let cur = attempt[t.id] ?? .hls
        guard NetWatch.shared.online else {
            // Sin cobertura no es culpa de la canción: se espera y sigue sola donde iba
            waitingNetwork = true
            isLoading = true
            toast = "Sin conexión: seguirá cuando vuelva"
            return
        }
        let dead = cur == .hls ? Hls.shared.failure(t.id) : nil
        report(t, extra: ["fallo": "\(cur.name): \(reason)" + (dead.map { " (\($0))" } ?? "")])
        if cur == .hls && dead == nil && !hlsRetried.contains(t.id) {
            // un segundo intento con el servidor interno recién abierto (iOS puede habérselo cerrado)
            hlsRetried.insert(t.id)
            LocalServer.shared.restart()
            load(t, autoplay: true, at: position, from: .hls)
            return
        }
        if cur == .hls { Hls.shared.invalidate(t.id) }
        if cur == .direct { Task { await Resolver.shared.invalidate(t.id) } }
        // el archivo directo de YouTube se salta: del iPhone se pasa al servidor
        let following: Source? = cur == .hls ? .serverHls : Source(rawValue: cur.rawValue + 1)
        guard let next = following else {
            attempt[t.id] = nil
            isLoading = false
            toast = "No se pudo reproducir «\(t.title)»"
            self.next()
            return
        }
        attempt[t.id] = next
        load(t, autoplay: true, at: position, from: next)
    }

    /// Tiempos de arranque, visibles en la página /debug del servidor (como los de la web).
    private func report(_ t: Track, extra: [String: String] = [:]) {
        var body: [String: Any] = ["cancion": String(t.title.prefix(40)), "motor": "app iPhone"]
        if let tm = timing, tm.id == t.id {
            body["fuente"] = tm.source.name
            body["hasta_sonar_ms"] = Int(Date().timeIntervalSince(tm.start) * 1000)
            if let v = tm.resolve { body["youtube_ms"] = v }
            if let v = tm.index { body["indice_ms"] = v }
        }
        if let n = Hls.shared.rescueNote(t.id) { body["rescates"] = n }
        if let r = resumedAfter { body["reanudada_tras_s"] = r; resumedAfter = nil }
        extra.forEach { body[$0.key] = $0.value }
        API.debug(body)
    }

    private func observe(_ item: AVPlayerItem, track t: Track, at: Double) {
        itemObservers.removeAll()
        if let e = endObserver { NotificationCenter.default.removeObserver(e) }
        itemObservers.append(item.observe(\.status) { [weak self] item, _ in
            Task { @MainActor in
                guard let self, self.player.currentItem === item else { return }
                if item.status == .failed {
                    print("[musicola] fallo: \(item.error?.localizedDescription ?? "?")")
                    self.fallback(t, reason: item.error?.localizedDescription ?? "error")
                }
            }
        })
        itemObservers.append(player.observe(\.timeControlStatus) { [weak self] p, _ in
            Task { @MainActor in
                guard let self else { return }
                let loading = p.timeControlStatus == .waitingToPlayAtSpecifiedRate
                if loading != self.isLoading { self.isLoading = loading }
                if p.timeControlStatus == .playing, var tm = self.timing, !tm.reported, tm.id == self.current?.id {
                    tm.reported = true
                    self.timing = tm
                    if let c = self.current { self.report(c) }
                    self.prefetchNext()
                }
                let playing = p.timeControlStatus != .paused
                if !playing, self.pausedAt == nil, !self.isLoading { self.pausedAt = Date() }
                if playing { self.pausedAt = nil }
                if playing != self.isPlaying { self.isPlaying = playing; self.updateNowPlaying() }
                self.syncRate()
            }
        })
        endObserver = NotificationCenter.default.addObserver(forName: .AVPlayerItemDidPlayToEndTime, object: item, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, self.endedItem !== item else { return } // ya se dio por terminada
                self.endedItem = item
                self.trackEnded()
            }
        }
    }

    /// Si el audio que se está tocando dura claramente distinto de lo que dice YouTube (pasa con
    /// algunos audios servidos al iPhone), la barra y el final de la canción irían mal: esa canción
    /// pasa a sonar desde el servidor de Musicola, cuyo audio sí cuadra.
    private var coherentChecked: AVPlayerItem?
    private func checkCoherent(_ item: AVPlayerItem, _ d: Double) {
        guard coherentChecked !== item, let t = current else { return }
        coherentChecked = item
        let src = attempt[t.id] ?? .hls
        guard src.rawValue <= Source.direct.rawValue, let real = Hls.shared.expected(t.id) ?? t.duration, real > 5 else { return }
        if abs(d / real - 1) > 0.08 {
            report(t, extra: ["fallo": "\(src.name): dura \(Int(d)) s y debería \(Int(real)) s"])
            attempt[t.id] = .serverHls
            load(t, autoplay: isPlaying || !userPaused, at: min(position, real - 1), from: .serverHls)
        }
    }

    private func trackEnded() {
        // Si faltan trozos, el reproductor de Apple da la canción por acabada a mitad: no se salta a
        // la siguiente, se sigue desde el mismo punto.
        if let t = current, (attempt[t.id] ?? .hls) == .hls, let real = Hls.shared.expected(t.id), real - position > 8 {
            endedItem = nil
            fallback(t, reason: "se cortó en \(Int(position)) s de \(Int(real))")
            return
        }
        if repeatMode == 2 {
            endedItem = nil
            seek(0); player.play(); return
        }
        next(auto: true)
    }

    func play() {
        userPaused = false
        if player.currentItem == nil || player.currentItem?.status == .failed, let t = current { load(t, autoplay: true, at: position); return }
        if player.timeControlStatus == .paused, let t = current, sleptWhilePaused {
            resumeAfterSleep(t)
            return
        }
        player.play(); isPlaying = true; updateNowPlaying()
    }
    func pause() {
        userPaused = true; pausedAt = Date()
        player.pause(); isPlaying = false; updateNowPlaying()
    }

    // MARK: - Reanudar tras una pausa larga
    // En pausa, iOS duerme la app a los pocos segundos y le corta las conexiones: el audio cargado
    // queda inservible y al darle al play se quedaba esperando. Si ha pasado, se abre de nuevo el
    // servidor interno y se carga la canción en el mismo punto (los trozos siguen en memoria).
    private var pausedAt: Date?
    private var lastTick = Date()
    private var suspended = false
    private var resumedAfter: Int?

    private var sleptWhilePaused: Bool {
        suspended || Date().timeIntervalSince(lastTick) > 5
            || pausedAt.map { Date().timeIntervalSince($0) > 120 } == true
    }

    private func resumeAfterSleep(_ t: Track) {
        resumedAfter = pausedAt.map { Int(Date().timeIntervalSince($0)) } ?? 0
        LocalServer.shared.restart()
        API.session.flush {} // conexiones nuevas: las de antes de dormir están muertas
        hlsRetried.remove(t.id)
        isPlaying = true
        load(t, autoplay: true, at: position)
    }

    var sourceName: String { current.flatMap { attempt[$0.id]?.name } ?? "-" }
    /// Solo para la prueba automática: deja la app como si iOS la hubiera dormido
    func simulateSleep() { LocalServer.shared.restart(); suspended = true }

    // MARK: - Vigilante de fin de canción
    // En algunos audios la lista de trozos dura más que el sonido: al acabar, el reproductor se
    // queda esperando un trozo que no existe (barra parada, no pasa a la siguiente) o se para sin
    // avisar. Esto pasa sobre todo con el iPhone bloqueado / en CarPlay. Cada segundo se mira:
    private var userPaused = false
    private var wdLast = -1.0
    private var wdStuck = 0
    private var watchdog: Timer?

    private func startWatchdog() {
        watchdog = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.checkStuck() }
        }
        watchdog?.tolerance = 0.3
    }

    private func checkStuck() {
        // Este aviso llega cada segundo; si ha faltado un rato, es que iOS durmió la app
        if Date().timeIntervalSince(lastTick) > 5, player.timeControlStatus == .paused { suspended = true }
        lastTick = Date()
        guard let item = player.currentItem, item !== endedItem, let t = current, !seeking, itemIsCurrent, NetWatch.shared.online else { wdStuck = 0; return }
        let raw = player.currentTime().seconds
        guard raw.isFinite else { return }
        let pos = raw
        let d = item.duration.seconds
        let left = d.isFinite && d > 0 ? d - pos : .infinity
        if player.rate > 0 {
            // quiere sonar pero el tiempo no avanza
            if abs(raw - wdLast) < 0.05 { wdStuck += 1 } else { wdStuck = 0; wdLast = raw }
            if wdStuck >= 3 && left < 20 {
                print("[musicola] atascada al final (\(Int(left)) s): siguiente")
                endedItem = item; wdStuck = 0
                trackEnded()
            } else if wdStuck >= 1, (attempt[t.id] ?? .hls) == .hls, Hls.shared.failure(t.id) != nil {
                wdStuck = 0
                fallback(t, reason: "sin audio en \(Int(pos)) s")
            } else if wdStuck >= 12 && pos > 1 {
                print("[musicola] atascada a mitad: se recarga")
                wdStuck = 0
                fallback(t, reason: "atascada en \(Int(pos)) s")
            }
        } else {
            wdStuck = 0
            // parada sola justo al final, sin aviso de fin y sin que la hayas pausado tú
            if !userPaused && left < 2 && isLoading == false && item.status == .readyToPlay {
                endedItem = item
                trackEnded()
            }
        }
    }
    func togglePlay() { isPlaying ? pause() : play() }

    func seek(_ s: Double) {
        seeking = true
        position = s
        player.seek(to: CMTime(seconds: s, preferredTimescale: 600),
                    toleranceBefore: .zero, toleranceAfter: .zero) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                self.seeking = false
                let t = self.player.currentTime().seconds
                if t.isFinite { self.position = t }
                self.syncRate()
                self.updateNowPlaying()
            }
        }
    }

    /// Ritmo de la barra: avanza solo si de verdad suena
    private func syncRate() {
        let r = (player.timeControlStatus == .playing && !seeking) ? 1.0 : 0.0
        if r != clock.rate { position = clock.now(); clock.rate = r }
    }

    func next(auto: Bool = false) {
        guard !queue.isEmpty else { return }
        if shuffle && queue.count > 1 { playIndex(shufflePick()); return }
        if index + 1 < queue.count { playIndex(index + 1); return }
        if repeatMode == 1 { playIndex(0); return }
        if radio {
            Task {
                await extendRadio()
                if index + 1 < queue.count { playIndex(index + 1) } else if auto { pause() }
            }
            return
        }
        if auto { pause(); seek(0) }
    }

    /// En aleatorio, la siguiente se sortea por adelantado: así se puede tener preparada
    private var shuffleNext: String?
    private func shufflePick() -> Int {
        if let id = shuffleNext, let i = queue.firstIndex(where: { $0.id == id }), i != index { return i }
        let recent = Set(played.suffix(15))
        let candidates = queue.indices.filter { $0 != index && !recent.contains(queue[$0].id) }
        let pick = candidates.randomElement() ?? queue.indices.filter { $0 != index }.randomElement() ?? 0
        shuffleNext = queue[pick].id
        return pick
    }

    func previous() {
        if position > 3 { seek(0); return }
        if index > 0 { playIndex(index - 1) } else { seek(0) }
    }

    // MARK: - Radio (canciones parecidas cuando se acaba la cola)

    private func extendRadioIfNeeded() {
        guard radio, index >= queue.count - 2 else { return }
        Task { await extendRadio() }
    }

    func extendRadio() async {
        guard radio, !radioLoading, let seed = queue.last ?? current else { return }
        radioLoading = true
        defer { radioLoading = false }
        guard let more = try? await API.radio(seed.id) else { return }
        let have = Set(queue.map(\.id)).union(played.suffix(50))
        let add = more.filter { !have.contains($0.id) }
        if !add.isEmpty {
            queue.append(contentsOf: add)
            if timing?.reported == true { prefetchNext() } // las recién añadidas, listas también
        }
    }

    /// Deja preparadas las dos siguientes (dirección e índice) para que empiecen al instante.
    private func prefetchNext() {
        guard !queue.isEmpty else { return }
        if shuffle && queue.count > 1 { prepare(queue[shufflePick()].id); return }
        for t in queue.dropFirst(index + 1).prefix(2) { prepare(t.id) }
        if repeatMode == 1, index == queue.count - 1, index > 0 { prepare(queue[0].id) }
    }

    /// Prepara una canción sin reproducirla (también al pulsar sobre una de la lista).
    func prepare(_ id: String, at: Double = 0) {
        guard (attempt[id] ?? .hls) == .hls, Date() >= iphoneBlockedUntil else { return }
        Task(priority: .utility) {
            if let r = try? await resolved(id) { _ = try? await Hls.shared.prepare(id, r, at: at) }
        }
    }

    private func resolved(_ id: String) async throws -> Resolver.Resolved {
        testHls ? Resolver.Resolved(url: API.serverStream(id), userAgent: "Musicola", at: Date(), indexEnd: nil)
                : try await Resolver.shared.resolve(id)
    }
    private var nearEnd: UUID?
    private var resolveFails = Set<String>()
    private var waitingNetwork = false

    // MARK: - Cola

    func playNext(_ t: Track) {
        if queue.isEmpty { playNow(t); return }
        queue.insert(t, at: min(index + 1, queue.count))
        prepare(t.id)
        toast = "Sonará después: \(t.title)"
    }
    func addToQueue(_ t: Track) {
        if queue.isEmpty { playNow(t); return }
        queue.append(t)
        toast = "Añadida a la cola"
    }
    func removeFromQueue(_ offsets: IndexSet) {
        let cur = current?.id
        queue.remove(atOffsets: offsets)
        if let cur, let i = queue.firstIndex(where: { $0.id == cur }) { index = i }
        else if index >= queue.count { index = max(0, queue.count - 1) }
    }
    func moveInQueue(_ from: IndexSet, _ to: Int) {
        let cur = current?.id
        queue.move(fromOffsets: from, toOffset: to)
        if let cur, let i = queue.firstIndex(where: { $0.id == cur }) { index = i }
    }
    func clearQueue() {
        guard let t = current else { queue = []; return }
        queue = [t]; index = 0
    }

    func startRadio(from t: Track) {
        radio = true
        queue = [t]
        playIndex(0)
        Task { await extendRadio() }
        toast = "📻 Radio de «\(t.title)»"
    }

    func favRadio() {
        guard let f = favs.randomElement() else { return }
        startRadio(from: f)
        toast = "📻 Radio de tus favoritas"
    }

    // MARK: - Favoritos y listas

    func isFav(_ t: Track) -> Bool { favs.contains { $0.id == t.id } }
    func toggleFav(_ t: Track) {
        if let i = favs.firstIndex(where: { $0.id == t.id }) { favs.remove(at: i); toast = "Quitada de favoritos" }
        else { favs.insert(t, at: 0); toast = "❤️ Añadida a favoritos" }
        updateNowPlaying()
    }

    @discardableResult
    func createPlaylist(_ name: String, tracks: [Track] = []) -> Playlist {
        let p = Playlist(id: "p" + String(Int(Date().timeIntervalSince1970 * 1000), radix: 36), name: name, tracks: tracks)
        playlists.insert(p, at: 0)
        return p
    }
    func add(_ t: Track, to pid: String) {
        guard let i = playlists.firstIndex(where: { $0.id == pid }) else { return }
        if playlists[i].tracks.contains(where: { $0.id == t.id }) { toast = "Ya estaba en «\(playlists[i].name)»"; return }
        playlists[i].tracks.append(t)
        toast = "Añadida a «\(playlists[i].name)»"
    }
    func removeTracks(_ offsets: IndexSet, from pid: String) {
        guard let i = playlists.firstIndex(where: { $0.id == pid }) else { return }
        playlists[i].tracks.remove(atOffsets: offsets)
    }
    func moveTracks(_ from: IndexSet, _ to: Int, in pid: String) {
        guard let i = playlists.firstIndex(where: { $0.id == pid }) else { return }
        playlists[i].tracks.move(fromOffsets: from, toOffset: to)
    }
    func rename(_ pid: String, to name: String) {
        guard let i = playlists.firstIndex(where: { $0.id == pid }) else { return }
        playlists[i].name = name
    }
    func deletePlaylist(_ pid: String) { playlists.removeAll { $0.id == pid } }

    // MARK: - Historial: tus artistas y búsquedas recientes

    private func noteListen(_ t: Track) {
        played.append(t.id)
        if played.count > 300 { played.removeFirst(played.count - 300) }
        let name = mainArtist(t.channel)
        guard !name.isEmpty else { return }
        let k = name.lowercased()
        var s = artistStats[k] ?? ArtistStat(name: name, n: 0, last: Date(), thumb: t.thumb)
        s.n += 1; s.last = Date(); s.thumb = t.thumb
        artistStats[k] = s
        if artistStats.count > 300 {
            for (key, _) in artistStats.sorted(by: { $0.value.n < $1.value.n }).prefix(artistStats.count - 300) { artistStats[key] = nil }
        }
    }

    /// Tus artistas más escuchados (lo reciente pesa más; cada favorita suma 2)
    func topArtists(_ n: Int = 8) -> [(name: String, thumb: String?)] {
        var score: [String: (name: String, thumb: String?, v: Double)] = [:]
        for (k, a) in artistStats {
            let days = Date().timeIntervalSince(a.last) / 86400
            score[k] = (a.name, a.thumb, Double(a.n) * pow(0.5, days / 30))
        }
        for f in favs {
            let name = mainArtist(f.channel); if name.isEmpty { continue }
            let k = name.lowercased()
            let cur = score[k] ?? (name, f.thumb, 0)
            score[k] = (cur.name, cur.thumb, cur.v + 2)
        }
        var seen = Set<String>()
        return score.values.filter { $0.v > 0 }.sorted { $0.v > $1.v }.compactMap { a in
            let key = artistInfo[a.name.lowercased()]?.id ?? a.name.lowercased()
            if seen.contains(key) { return nil }
            seen.insert(key)
            return (a.name, a.thumb)
        }.prefix(n).map { $0 }
    }

    func info(for name: String) async -> ArtistInfo? {
        if let a = artistInfo[name.lowercased()] { return a }
        guard let a = try? await API.artist(name) else { return nil }
        artistInfo[name.lowercased()] = a
        return a
    }

    func playMix(_ name: String) {
        toast = "Preparando el mix de \(name)…"
        Task {
            guard let a = await info(for: name) else { toast = "No encuentro a \(name) en YouTube Music"; return }
            await playMix(a)
        }
    }

    func playMix(_ a: ArtistInfo) async {
        guard let tracks = try? await API.artistMix(a), !tracks.isEmpty else {
            toast = "No se pudo preparar el mix de \(a.artist)"; return
        }
        radio = false
        shuffle = false
        play(tracks)
        toast = "Mix de \(a.artist): \(tracks.count) canciones"
    }

    func rememberSearch(_ q: String) {
        let t = q.trimmingCharacters(in: .whitespaces)
        guard t.count >= 2 else { return }
        searches = [t] + searches.filter { $0.lowercased() != t.lowercased() }
        if searches.count > 15 { searches = Array(searches.prefix(15)) }
    }

    // MARK: - Guardar y recuperar

    private struct Saved: Codable {
        var queue: [Track]; var index: Int; var shuffle: Bool; var repeatMode: Int; var radio: Bool
        var favs: [Track]; var playlists: [Playlist]; var searches: [String]
        var artistStats: [String: ArtistStat]; var artistInfo: [String: ArtistInfo]; var position: Double?
    }
    private static let file = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("musicola.json")

    private func scheduleSave() {
        guard !restoring else { return }
        saveTask?.cancel()
        saveTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 600_000_000)
            self?.save()
        }
    }

    func save() {
        let s = Saved(queue: queue, index: index, shuffle: shuffle, repeatMode: repeatMode, radio: radio, favs: favs,
                      playlists: playlists, searches: searches, artistStats: artistStats, artistInfo: artistInfo, position: position)
        guard let data = try? JSONEncoder().encode(s) else { return }
        try? FileManager.default.createDirectory(at: Self.file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? data.write(to: Self.file, options: .atomic)
    }

    private func load() {
        guard let data = try? Data(contentsOf: Self.file), let s = try? JSONDecoder().decode(Saved.self, from: data) else { return }
        queue = s.queue; index = min(s.index, max(0, s.queue.count - 1)); shuffle = s.shuffle; repeatMode = s.repeatMode
        radio = s.radio; favs = s.favs; playlists = s.playlists; searches = s.searches
        artistStats = s.artistStats; artistInfo = s.artistInfo
        position = s.position ?? 0
        duration = current?.duration ?? 0
        if current != nil { updateNowPlaying() }
    }
}
