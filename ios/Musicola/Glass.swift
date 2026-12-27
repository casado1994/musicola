import Network
import SwiftUI

/// Liquid Glass (iOS 26) para tarjetas y botones. En versiones anteriores, el fondo de siempre.
extension View {
    @ViewBuilder
    func glass<S: Shape, F: ShapeStyle>(_ shape: S, tint: Color? = nil, interactive: Bool = false, fallback: F) -> some View {
        if #available(iOS 26.0, *) {
            glassEffect(Glass.regular.tint(tint).interactive(interactive), in: shape)
        } else {
            background(fallback, in: shape)
        }
    }

    /// Botón redondo de cristal; en versiones anteriores, solo el icono
    func glassCircle(_ size: CGFloat = 44, tint: Color? = nil) -> some View {
        frame(width: size, height: size)
            .contentShape(Circle())
            .glass(Circle(), tint: tint, interactive: true, fallback: Color.clear)
    }
}

/// Fondo del reproductor: la portada desenfocada, para que el cristal tenga algo que refractar
struct ArtBackdrop: View {
    let url: URL?
    var body: some View {
        if #available(iOS 26.0, *) {
            GeometryReader { g in
                AsyncImage(url: url) { img in
                    img.resizable().scaledToFill()
                } placeholder: { Color(red: 0.23, green: 0.11, blue: 0.16) }
                    .frame(width: g.size.width, height: g.size.height)
                    .blur(radius: 70, opaque: true)
                    .saturation(1.4)
                    .overlay(LinearGradient(colors: [.black.opacity(0.35), .black.opacity(0.7)], startPoint: .top, endPoint: .bottom))
                    .clipped()
            }
            .ignoresSafeArea()
        } else {
            LinearGradient(colors: [Color(red: 0.23, green: 0.11, blue: 0.16), bg], startPoint: .top, endPoint: .center)
                .ignoresSafeArea()
        }
    }
}

/// Avisa cuando el iPhone cambia de red (wifi ↔ datos): las direcciones de audio de YouTube
/// solo valen para la conexión con la que se pidieron.
final class NetWatch {
    static let shared = NetWatch()
    private let monitor = NWPathMonitor()
    private var last: String?
    func start(_ onChange: @escaping () -> Void) {
        monitor.pathUpdateHandler = { [weak self] p in
            guard let self, p.status == .satisfied else { return }
            let now = (p.availableInterfaces.first.map { "\($0.type)" } ?? "") + "|" + p.gateways.map { "\($0)" }.sorted().joined()
            if let l = self.last, l != now { onChange() }
            self.last = now
        }
        monitor.start(queue: DispatchQueue(label: "musicola.red"))
    }
}
