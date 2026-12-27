import SwiftUI

/// Mini reproductor (encima del menú): portada, título, añadir a una lista, favorito y play.
/// Tocarlo o deslizarlo hacia arriba abre el reproductor completo; a los lados cambia de canción.
struct MiniPlayer: View {
    @EnvironmentObject var p: Player
    var glass = false // dentro de la cápsula de Liquid Glass (iOS 26): sin fondo propio
    let onOpen: () -> Void
    let onAdd: (Track) -> Void

    var body: some View {
        if let t = p.current {
            ZStack(alignment: .bottom) {
                HStack(spacing: 10) {
                    Thumb(url: t.thumbURL, size: glass ? 34 : 42)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(t.title).font(.subheadline.weight(.semibold)).lineLimit(1)
                        Text(t.channel).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer(minLength: 4)
                    Button { onAdd(t) } label: {
                        Image(systemName: "text.badge.plus").foregroundStyle(.secondary).frame(width: 34, height: 40)
                    }.buttonStyle(.plain)
                    Button { p.toggleFav(t) } label: {
                        Image(systemName: p.isFav(t) ? "heart.fill" : "heart").foregroundStyle(p.isFav(t) ? accent : .secondary)
                            .frame(width: 34, height: 40)
                    }.buttonStyle(.plain)
                    Button { p.togglePlay() } label: {
                        Group {
                            if p.isLoading && !p.isPlaying { ProgressView() }
                            else { Image(systemName: p.isPlaying ? "pause.fill" : "play.fill").font(.title2) }
                        }.frame(width: 44, height: 44)
                    }.buttonStyle(.plain)
                }
                .padding(.leading, glass ? 12 : 6).padding(.trailing, glass ? 6 : 0).padding(.vertical, glass ? 0 : 6)
                .frame(maxHeight: glass ? .infinity : nil)
                ProgressLine().frame(height: 2).padding(.horizontal, glass ? 24 : 8).padding(.bottom, 1)
            }
            .background(glass ? Color.clear : panel, in: RoundedRectangle(cornerRadius: 10))
            .contentShape(Rectangle())
            .onTapGesture(perform: onOpen)
            .gesture(DragGesture(minimumDistance: 20).onEnded { v in
                if abs(v.translation.width) > 60 && abs(v.translation.width) > abs(v.translation.height) {
                    v.translation.width < 0 ? p.next() : p.previous()
                } else if v.translation.height < -30 { onOpen() }
            })
        }
    }
}

/// Reproductor a pantalla completa, como el de Spotify (en horizontal, a dos columnas).
struct FullPlayerView: View {
    @EnvironmentObject var p: Player
    let onClose: () -> Void
    let onQueue: () -> Void
    @Environment(\.verticalSizeClass) var vSize
    @State private var pull: CGFloat = 0
    @State private var addTarget: Track?

    var body: some View {
        ZStack {
            ArtBackdrop(url: p.current?.thumbURL)
            if let t = p.current {
                VStack(spacing: 0) {
                    top
                    if vSize == .compact {
                        HStack(spacing: 32) {
                            art(t)
                            VStack { Spacer(); info(t); Spacer() }.frame(maxWidth: 460)
                        }
                    } else {
                        art(t).frame(maxHeight: .infinity)
                        info(t)
                    }
                }
                .padding(.horizontal, 24).padding(.bottom, 12)
            }
        }
        .offset(y: pull)
        .gesture(DragGesture().onChanged { v in pull = max(0, v.translation.height) }
                    .onEnded { v in if v.translation.height > 140 { onClose() } else { withAnimation { pull = 0 } } })
        .sheet(item: $addTarget) { t in AddToListSheet(track: t).environmentObject(p) }
        .overlay(alignment: .bottom) { ToastView().padding(.bottom, 40) }
    }

    private var top: some View {
        HStack {
            Button(action: onClose) { Image(systemName: "chevron.down").font(.system(size: 19, weight: .semibold)).glassCircle() }
            Spacer()
            Text("SONANDO AHORA").font(.caption).foregroundStyle(.secondary).kerning(1)
            Spacer()
            Button(action: onQueue) { Image(systemName: "list.bullet").font(.system(size: 18, weight: .semibold)).glassCircle() }
        }
        .foregroundStyle(.primary)
        .buttonStyle(.plain)
    }

    private func art(_ t: Track) -> some View {
        Color.clear
            .aspectRatio(1, contentMode: .fit)
            .overlay {
                AsyncImage(url: t.bigThumbURL) { img in img.resizable().scaledToFill() } placeholder: { panel }
            }
            .clipShape(RoundedRectangle(cornerRadius: 18))
            .shadow(color: .black.opacity(0.5), radius: 20, y: 12)
            .padding(.vertical, 12)
    }

    private func info(_ t: Track) -> some View {
        VStack(spacing: 10) {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(t.title).font(.title2.bold()).lineLimit(1)
                    Text(t.channel).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                ShareLink(item: API.shareURL(t)) {
                    Image(systemName: "square.and.arrow.up").font(.system(size: 18, weight: .medium)).foregroundStyle(.white).glassCircle()
                }.buttonStyle(.plain)
                Button { p.toggleFav(t) } label: {
                    Image(systemName: p.isFav(t) ? "heart.fill" : "heart").font(.system(size: 19, weight: .medium))
                        .foregroundStyle(p.isFav(t) ? accent : .white).glassCircle()
                }.buttonStyle(.plain)
            }
            SeekBar()
            HStack {
                Button { p.shuffle.toggle() } label: { Image(systemName: "shuffle").foregroundStyle(p.shuffle ? accent : .secondary) }
                Spacer()
                Button { p.previous() } label: { Image(systemName: "backward.fill").font(.title) }
                Spacer()
                Button { p.togglePlay() } label: {
                    Group {
                        if p.isLoading && !p.isPlaying { ProgressView().tint(.white) }
                        else { Image(systemName: p.isPlaying ? "pause.fill" : "play.fill").font(.system(size: 30)).foregroundStyle(.white) }
                    }
                    .frame(width: 72, height: 72)
                    .contentShape(Circle())
                    .glass(Circle(), interactive: true, fallback: Color.white.opacity(0.18))
                }
                Spacer()
                Button { p.next() } label: { Image(systemName: "forward.fill").font(.title) }
                Spacer()
                Button { p.repeatMode = (p.repeatMode + 1) % 3 } label: {
                    Image(systemName: p.repeatMode == 2 ? "repeat.1" : "repeat").foregroundStyle(p.repeatMode > 0 ? accent : .secondary)
                }
                Spacer()
                Button { p.radio.toggle(); p.toast = p.radio ? "📻 Modo radio activado" : "Modo radio desactivado" } label: {
                    Image(systemName: "dot.radiowaves.left.and.right").foregroundStyle(p.radio ? accent : .secondary)
                }
            }
            .font(.title3)
            .foregroundStyle(.primary)
            .buttonStyle(.plain)
            .padding(.top, 4)
            HStack {
                Spacer()
                Button { addTarget = t } label: { 
                    Label("Añadir a una lista", systemImage: "text.badge.plus").font(.footnote.weight(.medium)).lineLimit(1)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 16).padding(.vertical, 10)
                        .glass(Capsule(), interactive: true, fallback: Color.clear)
                }.buttonStyle(.plain)
                Spacer()
            }
            .padding(.top, 8)
        }
    }
}

// La posición de la canción cambia dos veces por segundo: solo se redibujan estas piezas,
// no toda la app (si no, los menús abiertos parpadean).
struct ProgressLine: View {
    @ObservedObject var clock = Player.shared.clock
    var body: some View {
        // Se dibuja en cada fotograma mientras suena: avanza fluida, como en la pantalla de bloqueo
        TimelineView(.animation(paused: clock.rate == 0)) { tl in
            GeometryReader { g in
                let frac = clock.duration > 0 ? min(1, clock.now(tl.date) / clock.duration) : 0
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.white.opacity(0.12))
                    Capsule().fill(Color.white).frame(width: g.size.width * frac)
                }
            }
        }
    }
}

/// Barra como la de la pantalla de bloqueo de iOS: fina, redondeada y sin bolita; al tocarla
/// se ensancha, se arrastra con el dedo y, debajo, tiempo pasado y tiempo restante (−).
struct SeekBar: View {
    @ObservedObject var clock = Player.shared.clock
    @State private var dragging = false
    @State private var dragValue: Double = 0

    var body: some View {
        let dur = max(clock.duration, 1)
        TimelineView(.animation(paused: clock.rate == 0 || dragging)) { tl in
            let pos = dragging ? dragValue : min(clock.now(tl.date), dur)
            VStack(spacing: 8) {
                GeometryReader { g in
                    let w = g.size.width
                    let frac = CGFloat(min(max(pos / dur, 0), 1))
                    ZStack(alignment: .leading) {
                        Capsule().fill(Color.white.opacity(0.22))
                        Capsule().fill(Color.white.opacity(dragging ? 1 : 0.9))
                            .frame(width: max(w * frac, dragging ? 12 : 7))
                    }
                    .frame(height: dragging ? 12 : 7)
                    .frame(maxHeight: .infinity) // centrada en la zona táctil
                    .contentShape(Rectangle())
                    .gesture(
                        DragGesture(minimumDistance: 0)
                            .onChanged { v in
                                if !dragging {
                                    withAnimation(.spring(response: 0.25, dampingFraction: 0.8)) { dragging = true }
                                    UIImpactFeedbackGenerator(style: .light).impactOccurred()
                                }
                                dragValue = Double(min(max(v.location.x / w, 0), 1)) * dur
                            }
                            .onEnded { _ in
                                Player.shared.seek(dragValue)
                                withAnimation(.spring(response: 0.3, dampingFraction: 0.8)) { dragging = false }
                            }
                    )
                }
                .frame(height: 28)
                HStack {
                    Text(fmtTime(pos))
                    Spacer()
                    Text("-" + fmtTime(max(clock.duration - pos, 0)))
                }
                .font(.caption.weight(.medium))
                .foregroundStyle(dragging ? Color.white : Color.secondary)
                .monospacedDigit()
            }
            .scaleEffect(x: dragging ? 1.03 : 1, y: 1)
        }
    }
}
