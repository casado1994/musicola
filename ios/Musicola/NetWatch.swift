import Foundation
import Network

/// Estado de la conexión del iPhone. Sirve para no dar por rota una canción cuando lo que falta es
/// cobertura, y para pedir direcciones nuevas al pasar de wifi a datos (las de YouTube solo valen
/// para la conexión con la que se pidieron).
final class NetWatch {
    static let shared = NetWatch()
    private let monitor = NWPathMonitor()
    private let lock = NSLock()
    private var last: String?
    private var up = true

    var online: Bool { lock.withLock { up } }

    func start(onChange: @escaping () -> Void, onOnline: @escaping () -> Void) {
        monitor.pathUpdateHandler = { [weak self] p in
            guard let self else { return }
            let ok = p.status == .satisfied
            let sig = (p.availableInterfaces.first.map { "\($0.type)" } ?? "") + "|" + p.gateways.map { "\($0)" }.sorted().joined()
            let (changed, back): (Bool, Bool) = self.lock.withLock {
                let back = ok && !self.up
                let changed = ok && self.last != nil && self.last != sig
                self.up = ok
                if ok { self.last = sig }
                return (changed, back)
            }
            if changed { onChange() }
            if back { onOnline() }
        }
        monitor.start(queue: DispatchQueue(label: "musicola.red"))
    }

    /// Espera a que haya conexión (como mucho `max` segundos)
    func waitOnline(max: Double = 90) async {
        let t0 = Date()
        while !online, !Task.isCancelled, Date().timeIntervalSince(t0) < max { try? await Task.sleep(nanoseconds: 300_000_000) }
    }
}

private enum RaceEvent<T: Sendable>: Sendable { case ok(Int, T), fail(Int, String), tick(Int) }

/// Lanza la primera opción; si falla, o si tarda más de `stagger` segundos, lanza también la
/// siguiente. Se queda con la primera que salga bien y cancela el resto.
func firstGood<T: Sendable>(stagger: Double, _ ops: [@Sendable () async throws -> T]) async throws -> (Int, T, [String]) {
    var errors: [String] = []
    let won: (Int, T)? = await withTaskGroup(of: RaceEvent<T>.self) { g in
        var launched = 0, failed = 0
        func launch() {
            let i = launched; launched += 1
            let op = ops[i]
            g.addTask { do { return .ok(i, try await op()) } catch { return .fail(i, error.localizedDescription) } }
            if launched < ops.count {
                let k = launched
                g.addTask { try? await Task.sleep(nanoseconds: UInt64(stagger * 1e9)); return .tick(k) }
            }
        }
        launch()
        for await ev in g {
            switch ev {
            case .ok(let i, let v): g.cancelAll(); return (i, v)
            case .fail(_, let e):
                errors.append(e); failed += 1
                if Task.isCancelled { g.cancelAll(); return nil }
                if launched < ops.count { launch() } else if failed == ops.count { g.cancelAll(); return nil }
            case .tick(let k):
                if k == launched, launched < ops.count, !Task.isCancelled { launch() }
            }
        }
        return nil
    }
    guard let (i, v) = won else { throw Hls.HlsError(message: errors.joined(separator: " | ")) }
    return (i, v, errors)
}
