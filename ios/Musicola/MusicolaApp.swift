import SwiftUI

@main
struct MusicolaApp: App {
    @StateObject private var player = Player.shared
    @Environment(\.scenePhase) private var phase

    init() {
        // Para las capturas automáticas en el simulador: datos de ejemplo
        if ProcessInfo.processInfo.arguments.contains("-demo") { DemoData.load() }
    }

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(player)
                .preferredColorScheme(.dark)
        }
        .onChange(of: phase) { p in if p != .active { player.save() } }
    }
}

/// Datos de ejemplo para comprobar las pantallas en el simulador (solo con -demo)
@MainActor
enum DemoData {
    static func load() {
        let p = Player.shared
        let tracks = [
            Track(id: "k2zjVN1_eY8", title: "Lamento Boliviano", channel: "Enanitos Verdes", duration: 352),
            Track(id: "wnJ6LuUFpMo", title: "Por la Raja de tu Falda", channel: "Estopa", duration: 214),
            Track(id: "kJQP7kiw5Fk", title: "Despacito", channel: "Luis Fonsi", duration: 282),
        ]
        if p.favs.isEmpty { p.favs = tracks }
        if p.queue.isEmpty { p.queue = tracks; p.index = 0; p.duration = 352; p.position = 95 }
        if p.playlists.isEmpty { p.createPlaylist("Para el coche", tracks: tracks) }
        // Prueba de fin de canción (-testend): salta al final y comprueba que empieza la siguiente
        if ProcessInfo.processInfo.arguments.contains("-testend") {
            p.queue = tracks
            p.playIndex(0)
            Task {
                try? await Task.sleep(nanoseconds: 10_000_000_000)
                let d = p.duration
                p.seek(max(d - 4, 0))
                try? await Task.sleep(nanoseconds: 15_000_000_000)
                API.debug(["motor": "app iPhone", "cancion": "prueba fin",
                           "prueba": "duración \(Int(d)) s; ahora suena #\(p.index + 1) «\(p.current?.title ?? "-")» en \(Int(p.position)) s; sonando=\(p.isPlaying)"])
            }
            return
        }
        // Prueba de arranque (-autoplay): suena la primera y a los 15 s salta a la siguiente
        if ProcessInfo.processInfo.arguments.contains("-autoplay") || ProcessInfo.processInfo.arguments.contains("-testhls") {
            p.queue = tracks
            p.playIndex(0)
            if !ProcessInfo.processInfo.arguments.contains("-testhls") { Task { try? await Task.sleep(nanoseconds: 15_000_000_000); p.next() } }
        }
    }
}
