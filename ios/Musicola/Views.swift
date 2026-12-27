import SwiftUI

let accent = Color(red: 1.0, green: 0.30, blue: 0.43)
let panel = Color(white: 0.11)
let bg = Color(red: 0.06, green: 0.06, blue: 0.07)

enum Tab: Int, CaseIterable {
    case home, search, queue, favs, lists
    var label: String { ["Inicio", "Buscar", "Cola", "Favoritos", "Listas"][rawValue] }
    var icon: String { ["house.fill", "magnifyingglass", "list.bullet", "heart.fill", "music.note.list"][rawValue] }
}

// MARK: - Raíz: secciones, mini reproductor y barra de menú

struct ContentView: View {
    @EnvironmentObject var p: Player
    @State private var tab: Tab = Self.initialTab()
    @State private var showFull = false
    @State private var addTarget: Track?
    @State private var homePath = NavigationPath()

    static func initialTab() -> Tab {
        // Para las capturas automáticas: -tab search
        if let i = ProcessInfo.processInfo.arguments.firstIndex(of: "-tab"),
           i + 1 < ProcessInfo.processInfo.arguments.count {
            switch ProcessInfo.processInfo.arguments[i + 1] {
            case "search": return .search
            case "queue": return .queue
            case "favs": return .favs
            case "lists": return .lists
            default: return .home
            }
        }
        return .home
    }

    @ViewBuilder private func screen(_ t: Tab) -> some View {
        switch t {
        case .home: NavigationStack(path: $homePath) { HomeView(tab: $tab) }
        case .search: NavigationStack { SearchView() }
        case .queue: NavigationStack { QueueView() }
        case .favs: NavigationStack { FavoritesView() }
        case .lists: NavigationStack { ListsView() }
        }
    }

    @ViewBuilder private var layout: some View {
        if #available(iOS 26.0, *) {
            // iOS 26: la barra de menú del sistema, en Liquid Glass, con el mini reproductor
            // flotando encima en su propia cápsula de cristal.
            TabView(selection: $tab) {
                ForEach(Tab.allCases, id: \.self) { t in
                    screen(t)
                        .tabItem { Label(t.label, systemImage: t.icon) }
                        .badge(t == .queue ? p.queue.count : t == .lists ? p.playlists.count : 0)
                        .tag(t)
                }
            }
            .modifier(GlassMini(show: p.current != nil) {
                MiniPlayer(glass: true, onOpen: { showFull = true }, onAdd: { addTarget = $0 })
                    .environmentObject(p)
            })
        } else {
            ZStack {
                bg.ignoresSafeArea()
                screen(tab)
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                VStack(spacing: 0) {
                    if p.current != nil {
                        MiniPlayer(onOpen: { showFull = true }, onAdd: { addTarget = $0 })
                            .padding(.horizontal, 8).padding(.top, 4)
                    }
                    MenuBar(tab: $tab)
                }
                .background(.ultraThinMaterial)
            }
        }
    }

    var body: some View {
        layout
        .fullScreenCover(isPresented: $showFull) {
            FullPlayerView(onClose: { showFull = false }, onQueue: { showFull = false; tab = .queue })
                .environmentObject(p)
        }
        .sheet(item: $addTarget) { t in AddToListSheet(track: t).environmentObject(p) }
        .overlay(alignment: .bottom) { ToastView().padding(.bottom, 150) }
        .tint(accent)
        .environment(\.addToList, { addTarget = $0 })
        .onAppear {
            if ProcessInfo.processInfo.arguments.contains("-full"), p.current != nil { showFull = true }
            if ProcessInfo.processInfo.arguments.contains("-openlist"), let pl = p.playlists.first { homePath.append(pl) }
        }
    }
}

/// Mini reproductor como accesorio de la barra de cristal (iOS 26)
@available(iOS 26.0, *)
struct GlassMini<Mini: View>: ViewModifier {
    let show: Bool
    @ViewBuilder let mini: () -> Mini
    func body(content: Content) -> some View {
        if #available(iOS 26.1, *) {
            content.tabViewBottomAccessory(isEnabled: show) { mini() }
        } else {
            content.tabViewBottomAccessory {
                if show { mini() } else { Text("Nada sonando").font(.subheadline).foregroundStyle(.secondary) }
            }
        }
    }
}

struct MenuBar: View {
    @Binding var tab: Tab
    @EnvironmentObject var p: Player
    var body: some View {
        HStack(spacing: 0) {
            ForEach(Tab.allCases, id: \.self) { t in
                Button { tab = t } label: {
                    VStack(spacing: 3) {
                        ZStack(alignment: .topTrailing) {
                            Image(systemName: t.icon).font(.system(size: 20))
                            let n = t == .queue ? p.queue.count : t == .lists ? p.playlists.count : 0
                            if n > 0 {
                                Text("\(n)").font(.system(size: 9, weight: .bold)).foregroundStyle(.black)
                                    .padding(.horizontal, 4).padding(.vertical, 1)
                                    .background(accent, in: Capsule()).offset(x: 12, y: -6)
                            }
                        }
                        Text(t.label).font(.system(size: 10))
                    }
                    .frame(maxWidth: .infinity).padding(.vertical, 6)
                    .foregroundStyle(tab == t ? accent : .secondary)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.top, 2)
    }
}

struct ToastView: View {
    @EnvironmentObject var p: Player
    var body: some View {
        if let msg = p.toast {
            Text(msg).font(.subheadline).padding(.horizontal, 14).padding(.vertical, 9)
                .glass(Capsule(), fallback: Color(white: 0.2))
                .transition(.opacity)
                .task(id: msg) {
                    try? await Task.sleep(nanoseconds: 2_500_000_000)
                    if p.toast == msg { withAnimation { p.toast = nil } }
                }
        }
    }
}

// Acción «Añadir a una lista» disponible en toda la app
private struct AddToListKey: EnvironmentKey { static let defaultValue: (Track) -> Void = { _ in } }
extension EnvironmentValues {
    var addToList: (Track) -> Void {
        get { self[AddToListKey.self] }
        set { self[AddToListKey.self] = newValue }
    }
}

// MARK: - Piezas comunes

struct Thumb: View {
    let url: URL?
    var size: CGFloat = 48
    var round = false
    var body: some View {
        AsyncImage(url: url) { img in img.resizable().scaledToFill() } placeholder: { panel }
            .frame(width: size, height: size)
            .clipShape(round ? AnyShape(Circle()) : AnyShape(RoundedRectangle(cornerRadius: size > 100 ? 10 : 6)))
    }
}

struct TrackRow: View {
    @EnvironmentObject var p: Player
    @Environment(\.addToList) var addToList
    let track: Track
    var playing = false
    var onTap: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            Thumb(url: track.thumbURL, size: 48)
            VStack(alignment: .leading, spacing: 2) {
                Text(track.title).lineLimit(1).foregroundStyle(playing ? accent : .primary)
                Text(track.channel + (track.duration.map { " · " + fmtTime($0) } ?? ""))
                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer(minLength: 4)
            Button { p.toggleFav(track) } label: {
                Image(systemName: p.isFav(track) ? "heart.fill" : "heart").foregroundStyle(p.isFav(track) ? accent : .secondary)
            }.buttonStyle(.plain)
            Menu {
                TrackMenu(track: track)
            } label: {
                Image(systemName: "ellipsis").foregroundStyle(.secondary).frame(width: 30, height: 30)
            }
        }
        .contentShape(Rectangle())
        .onTapGesture(perform: onTap)
        .contextMenu { TrackMenu(track: track) }
    }
}

struct TrackMenu: View {
    @EnvironmentObject var p: Player
    @Environment(\.addToList) var addToList
    let track: Track
    var body: some View {
        Button { p.playNext(track) } label: { Label("Reproducir después", systemImage: "text.insert") }
        Button { p.addToQueue(track) } label: { Label("Añadir a la cola", systemImage: "text.append") }
        Button { addToList(track) } label: { Label("Añadir a una lista…", systemImage: "music.note.list") }
        Button { p.startRadio(from: track) } label: { Label("Radio de esta canción", systemImage: "dot.radiowaves.left.and.right") }
        Button { p.toggleFav(track) } label: {
            Label(p.isFav(track) ? "Quitar de favoritos" : "Añadir a favoritos", systemImage: p.isFav(track) ? "heart.slash" : "heart")
        }
        ShareLink(item: API.shareURL(track), subject: Text(track.title), message: Text("\(track.title) — \(track.channel)")) {
            Label("Compartir", systemImage: "square.and.arrow.up")
        }
    }
}

struct SectionTitle: View {
    let text: String
    var body: some View {
        Text(text).font(.title3.bold()).frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 16).padding(.top, 18)
    }
}

struct Tile: View {
    let image: URL?
    let title: String
    let sub: String
    var round = false
    var body: some View {
        VStack(alignment: round ? .center : .leading, spacing: 4) {
            Thumb(url: image, size: 132, round: round)
            Text(title).font(.subheadline).lineLimit(1)
            if !sub.isEmpty { Text(sub).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
        }
        .frame(width: 132)
    }
}

// MARK: - Inicio

@MainActor
final class HomeModel: ObservableObject {
    static let shared = HomeModel()
    @Published var shelves: [HomeShelf] = []
    @Published var loading = false
    private var at = Date.distantPast
    func load() async {
        guard !loading, shelves.isEmpty || Date().timeIntervalSince(at) > 3600 else { return }
        loading = true
        if let d = try? await API.home() { shelves = d.shelves; at = Date() }
        loading = false
    }
}

struct HomeView: View {
    @EnvironmentObject var p: Player
    @StateObject private var home = HomeModel.shared
    @Binding var tab: Tab

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                if let t = p.current {
                    Text("SEGUIR ESCUCHANDO").font(.caption).foregroundStyle(.secondary).padding(.horizontal, 16).padding(.top, 8)
                    HomeCard(image: t.thumbURL, icon: nil, title: t.title,
                             sub: t.channel + (p.queue.count > 1 ? " · \(p.index + 1) de \(p.queue.count) en la cola" : ""),
                             gradient: false, action: p.isPlaying ? "pause.fill" : "play.fill",
                             onAction: { p.togglePlay() }, onTap: { tab = .queue })
                }
                if !p.favs.isEmpty {
                    HomeCard(image: nil, icon: "dot.radiowaves.left.and.right", title: "Radio de tus favoritas",
                             sub: "Canciones parecidas a las que te gustan", gradient: true, action: "play.fill",
                             onAction: { p.favRadio() }, onTap: { p.favRadio() })
                }
                let arts = p.topArtists(8)
                if !arts.isEmpty {
                    SectionTitle(text: "Tus mixes")
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 12) {
                            ForEach(arts, id: \.name) { a in
                                let info = p.artistInfo[a.name.lowercased()]
                                Button { p.playMix(a.name) } label: {
                                    Tile(image: URL(string: info?.thumb ?? a.thumb ?? ""), title: "Mix de \(info?.artist ?? a.name)",
                                         sub: "Sus canciones", round: true)
                                }.buttonStyle(.plain)
                                .task { _ = await p.info(for: a.name) }
                            }
                        }.padding(.horizontal, 16)
                    }
                }
                ForEach(home.shelves) { sh in
                    SectionTitle(text: sh.title.isEmpty ? "Para ti" : sh.title)
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 12) {
                            ForEach(sh.items) { l in
                                NavigationLink(value: l) {
                                    Tile(image: URL(string: l.thumb ?? ""), title: l.title, sub: l.sub ?? l.author ?? "")
                                }.buttonStyle(.plain)
                            }
                        }.padding(.horizontal, 16)
                    }
                }
                if home.loading && home.shelves.isEmpty {
                    ProgressView().frame(maxWidth: .infinity).padding(30)
                }
                if !p.playlists.isEmpty {
                    SectionTitle(text: "Tus listas")
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 12) {
                            ForEach(p.playlists) { pl in
                                NavigationLink(value: pl) {
                                    Tile(image: pl.tracks.first?.thumbURL, title: pl.name, sub: "\(pl.tracks.count) canciones")
                                }.buttonStyle(.plain)
                            }
                        }.padding(.horizontal, 16)
                    }
                }
                if p.current == nil && p.favs.isEmpty && home.shelves.isEmpty && !home.loading {
                    Text("Busca una canción o un artista para empezar 🎵\nLo que escuches irá llenando esta pantalla.")
                        .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: .infinity).padding(40)
                }
            }
            .padding(.bottom, 20)
        }
        .background(LinearGradient(colors: [accent.opacity(0.16), .clear], startPoint: .top, endPoint: .center).ignoresSafeArea())
        // Sin título: la pantalla empieza directamente por el contenido
        .toolbar(.hidden, for: .navigationBar)
        .modifier(StatusBarShade())
        .navigationDestination(for: YtList.self) { YtPlaylistView(list: $0) }
        .navigationDestination(for: Playlist.self) { PlaylistView(pid: $0.id) }
        .task { await home.load() }
        .refreshable { await home.load() }
    }
}

/// Para que la hora se lea al desplazar el inicio: en iOS 26, el difuminado del sistema
struct StatusBarShade: ViewModifier {
    func body(content: Content) -> some View {
        if #available(iOS 26.0, *) {
            content.safeAreaBar(edge: .top, spacing: 0) { Color.clear.frame(height: 1) }
        } else {
            content.safeAreaInset(edge: .top, spacing: 0) { Color.clear.frame(height: 4).background(.black.opacity(0.8)) }
        }
    }
}

struct HomeCard: View {
    let image: URL?
    let icon: String?
    let title: String
    let sub: String
    let gradient: Bool
    let action: String
    let onAction: () -> Void
    let onTap: () -> Void
    var body: some View {
        HStack(spacing: 12) {
            if let image { Thumb(url: image, size: 56) }
            else if let icon {
                Image(systemName: icon).font(.title2).foregroundStyle(accent).frame(width: 56, height: 56)
                    .background(Color.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(title).fontWeight(.semibold).lineLimit(1)
                Text(sub).font(.footnote).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer()
            Button(action: onAction) {
                Image(systemName: action).font(.title3).foregroundStyle(.white).frame(width: 44, height: 44)
                    .glass(Circle(), tint: accent, interactive: true, fallback: accent)
            }.buttonStyle(.plain)
        }
        .padding(10)
        .contentShape(Rectangle())
        .glass(RoundedRectangle(cornerRadius: 22), tint: gradient ? accent.opacity(0.22) : nil,
               fallback: gradient ? AnyShapeStyle(LinearGradient(colors: [accent.opacity(0.28), panel], startPoint: .leading, endPoint: .trailing))
                                  : AnyShapeStyle(panel))
        .padding(.horizontal, 16).padding(.top, 10)
        .onTapGesture(perform: onTap)
    }
}

// MARK: - Buscar

enum SearchMode: String, CaseIterable { case songs = "Canciones", videos = "Vídeos", lists = "Playlists" }

struct SearchView: View {
    @EnvironmentObject var p: Player
    @State private var query = ProcessInfo.processInfo.arguments.firstIndex(of: "-q").flatMap {
        $0 + 1 < ProcessInfo.processInfo.arguments.count ? ProcessInfo.processInfo.arguments[$0 + 1] : nil } ?? ""
    @State private var mode: SearchMode = .songs
    @State private var results: [Track] = []
    @State private var lists: [YtList] = []
    @State private var artist: ArtistInfo?
    @State private var loading = false
    @State private var error: String?
    @State private var suggestions: [String] = []
    @FocusState private var focused: Bool
    @State private var searched = ""

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField("Canción, artista o playlist", text: $query)
                    .focused($focused).submitLabel(.search).autocorrectionDisabled()
                    .onSubmit { run(query) }
                if !query.isEmpty {
                    Button { query = ""; artist = nil; suggestions = [] } label: {
                        Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                    }.buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 14).padding(.vertical, 12).glass(Capsule(), interactive: true, fallback: panel).padding(.horizontal, 16).padding(.top, 8)
            Picker("", selection: $mode) {
                ForEach(SearchMode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
            }
            .pickerStyle(.segmented).padding(.horizontal, 16).padding(.vertical, 8)
            .onChange(of: mode) { _ in if !searched.isEmpty { run(searched) } }

            if focused && !suggestionRows.isEmpty {
                List {
                    if query.isEmpty { Text("Búsquedas recientes").font(.caption).foregroundStyle(.secondary) }
                    ForEach(suggestionRows, id: \.0) { (text, recent) in
                        HStack {
                            Image(systemName: recent ? "clock.arrow.circlepath" : "magnifyingglass").foregroundStyle(.secondary)
                            Text(text).lineLimit(1)
                            Spacer()
                        }
                        .contentShape(Rectangle())
                        .onTapGesture { query = text; run(text) }
                        .swipeActions {
                            if recent { Button(role: .destructive) { p.searches.removeAll { $0 == text } } label: { Label("Quitar", systemImage: "trash") } }
                        }
                    }
                }
                .listStyle(.plain)
            } else {
                resultsList
            }
        }
        .navigationTitle("Buscar")
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(for: YtList.self) { YtPlaylistView(list: $0) }
        .task(id: query) {
            let q = query.trimmingCharacters(in: .whitespaces)
            guard q.count >= 2 else { suggestions = []; return }
            try? await Task.sleep(nanoseconds: 250_000_000)
            if Task.isCancelled { return }
            suggestions = (try? await API.suggest(q)) ?? []
        }
        .onAppear {
            if !query.isEmpty && searched.isEmpty { run(query) } else if results.isEmpty && lists.isEmpty { focused = true }
        }
    }

    private var suggestionRows: [(String, Bool)] {
        let q = query.trimmingCharacters(in: .whitespaces).lowercased()
        let rec = p.searches.filter { q.isEmpty || $0.lowercased().contains(q) }.prefix(q.isEmpty ? 8 : 3)
        let rest = suggestions.filter { s in !rec.contains { $0.lowercased() == s.lowercased() } }.prefix(8 - rec.count)
        return rec.map { ($0, true) } + rest.map { ($0, false) }
    }

    @ViewBuilder private var resultsList: some View {
        if loading && results.isEmpty && lists.isEmpty {
            ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if let error {
            Text(error).foregroundStyle(.secondary).padding().frame(maxHeight: .infinity)
        } else if mode == .lists {
            List(lists) { l in
                NavigationLink(value: l) {
                    HStack(spacing: 12) {
                        AsyncImage(url: URL(string: l.thumb ?? "")) { $0.resizable().scaledToFill() } placeholder: { panel }
                            .frame(width: 72, height: 48).clipShape(RoundedRectangle(cornerRadius: 6))
                        VStack(alignment: .leading) {
                            Text(l.title).lineLimit(2)
                            Text(l.subtitle).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                    }
                }
            }.listStyle(.plain)
        } else if results.isEmpty && searched.isEmpty {
            Text("Busca una canción o un artista 🎵").foregroundStyle(.secondary).frame(maxHeight: .infinity)
        } else {
            List {
                if let a = artist {
                    ArtistMixCard(artist: a).listRowSeparator(.hidden)
                }
                ForEach(Array(results.enumerated()), id: \.offset) { i, t in
                    TrackRow(track: t, playing: p.current?.id == t.id) { p.playNow(t) }
                }
            }.listStyle(.plain)
        }
    }

    private func run(_ q0: String) {
        let q = q0.trimmingCharacters(in: .whitespaces)
        guard !q.isEmpty else { return }
        focused = false
        searched = q
        p.rememberSearch(q)
        loading = true
        error = nil
        Task {
            do {
                if mode == .lists {
                    lists = try await API.searchPlaylists(q)
                    artist = nil
                    if lists.isEmpty { error = "No se encontraron playlists." }
                } else {
                    async let a = (mode == .songs) ? (try? await API.artist(q)) : nil
                    results = try await API.search(q, videos: mode == .videos)
                    results.prefix(2).forEach { p.prepare($0.id) } // las primeras, listas para sonar
                    artist = await a
                    if results.isEmpty { error = "Sin resultados." }
                }
            } catch {
                self.error = "Error: \(error.localizedDescription)"
            }
            loading = false
        }
    }
}

struct ArtistMixCard: View {
    @EnvironmentObject var p: Player
    let artist: ArtistInfo
    @State private var preparing = false
    var body: some View {
        HStack(spacing: 12) {
            Thumb(url: URL(string: artist.thumb ?? ""), size: 56, round: true)
            VStack(alignment: .leading, spacing: 2) {
                Text("Mix de \(artist.artist)").fontWeight(.semibold)
                Text(artist.count.map { "\($0) canciones" } ?? "Sus canciones").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Button {
                preparing = true
                Task { await p.playMix(artist); preparing = false }
            } label: {
                Group { if preparing { ProgressView().tint(.white) } else { Image(systemName: "play.fill") } }
                    .foregroundStyle(.white).frame(width: 44, height: 44)
                    .glass(Circle(), tint: accent, interactive: true, fallback: accent)
            }.buttonStyle(.plain)
        }
        .padding(10)
        .glass(RoundedRectangle(cornerRadius: 22), tint: accent.opacity(0.22),
               fallback: LinearGradient(colors: [accent.opacity(0.3), panel], startPoint: .leading, endPoint: .trailing))
    }
}

// MARK: - Playlist de YouTube

struct YtPlaylistView: View {
    @EnvironmentObject var p: Player
    let list: YtList
    @State private var data: YtPlaylist?
    @State private var error: String?

    var body: some View {
        Group {
            if let d = data {
                List {
                    ListHeader(image: URL(string: list.thumb ?? "") ?? d.tracks.first?.thumbURL, title: title,
                               subtitle: [d.author ?? list.author, "\(d.tracks.count) canciones"].compactMap { $0 }.joined(separator: " · "),
                               onPlay: { p.play(d.tracks) }, onShuffle: { p.play(d.tracks, shuffled: true) },
                               onSave: {
                                   p.createPlaylist(title, tracks: d.tracks)
                                   p.toast = "Lista «\(title)» guardada en Listas"
                               })
                    ForEach(Array(d.tracks.enumerated()), id: \.offset) { i, t in
                        TrackRow(track: t, playing: p.current?.id == t.id) { p.play(d.tracks, at: i) }
                    }
                }.listStyle(.plain)
            } else if let error {
                Text(error).foregroundStyle(.secondary).padding()
            } else {
                ProgressView()
            }
        }
        .navigationTitle("")
        .toolbar(.visible, for: .navigationBar)
        .navigationBarTitleDisplayMode(.inline)
        .task {
            guard data == nil else { return }
            do { data = try await API.playlist(list.id) } catch { self.error = "No se pudo abrir: \(error.localizedDescription)" }
        }
    }

    var title: String { (data?.title?.isEmpty == false ? data?.title : nil) ?? list.title }
}

// MARK: - Cola

struct QueueView: View {
    @EnvironmentObject var p: Player
    var body: some View {
        List {
            Toggle(isOn: $p.radio) { Label("Modo radio: seguir con parecidas", systemImage: "dot.radiowaves.left.and.right") }
                .tint(accent)
            ForEach(Array(p.queue.enumerated()), id: \.offset) { i, t in
                TrackRow(track: t, playing: i == p.index) { p.playIndex(i) }
            }
            .onDelete { p.removeFromQueue($0) }
            .onMove { p.moveInQueue($0, $1) }
        }
        .listStyle(.plain)
        .overlay { if p.queue.isEmpty { Text("La cola está vacía").foregroundStyle(.secondary) } }
        .navigationTitle("Cola")
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                if p.queue.count > 1 { Button("Vaciar") { p.clearQueue() } }
            }
        }
    }
}

// MARK: - Favoritos

struct FavoritesView: View {
    @EnvironmentObject var p: Player
    var body: some View {
        List {
            if !p.favs.isEmpty {
                PlayButtons(onPlay: { p.play(p.favs) }, onShuffle: { p.play(p.favs, shuffled: true) })
                    .listRowSeparator(.hidden)
            }
            ForEach(Array(p.favs.enumerated()), id: \.offset) { i, t in
                TrackRow(track: t, playing: p.current?.id == t.id) { p.play(p.favs, at: i) }
            }
            .onDelete { p.favs.remove(atOffsets: $0) }
            .onMove { p.favs.move(fromOffsets: $0, toOffset: $1) }
        }
        .listStyle(.plain)
        .overlay { if p.favs.isEmpty { Text("Toca ♡ en una canción para guardarla aquí").foregroundStyle(.secondary) } }
        .navigationTitle("Favoritos")
        .toolbar { if !p.favs.isEmpty { EditButton() } }
    }
}

// MARK: - Listas

struct ListsView: View {
    @EnvironmentObject var p: Player
    @State private var creating = false
    @State private var name = ""
    var body: some View {
        List {
            ForEach(p.playlists) { pl in
                NavigationLink(value: pl) {
                    HStack(spacing: 12) {
                        Thumb(url: pl.tracks.first?.thumbURL, size: 52)
                        VStack(alignment: .leading) {
                            Text(pl.name).lineLimit(1)
                            Text("\(pl.tracks.count) canciones").font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            }
            .onDelete { idx in idx.map { p.playlists[$0].id }.forEach(p.deletePlaylist) }
        }
        .listStyle(.plain)
        .overlay { if p.playlists.isEmpty { Text("Crea una lista con +").foregroundStyle(.secondary) } }
        .navigationTitle("Listas")
        .navigationDestination(for: Playlist.self) { PlaylistView(pid: $0.id) }
        .toolbar { Button { name = ""; creating = true } label: { Image(systemName: "plus") } }
        .alert("Nueva lista", isPresented: $creating) {
            TextField("Nombre", text: $name)
            Button("Crear") { if !name.trimmingCharacters(in: .whitespaces).isEmpty { p.createPlaylist(name) } }
            Button("Cancelar", role: .cancel) {}
        }
    }
}

struct PlaylistView: View {
    @EnvironmentObject var p: Player
    @Environment(\.dismiss) var dismiss
    let pid: String
    @State private var renaming = false
    @State private var name = ""

    var body: some View {
        let pl = p.playlists.first { $0.id == pid }
        List {
            if let pl, !pl.tracks.isEmpty {
                ListHeader(image: pl.tracks.first?.thumbURL, title: pl.name, subtitle: "\(pl.tracks.count) canciones",
                           onPlay: { p.play(pl.tracks) }, onShuffle: { p.play(pl.tracks, shuffled: true) }, onSave: nil)
            }
            if let pl {
                ForEach(Array(pl.tracks.enumerated()), id: \.offset) { i, t in
                    TrackRow(track: t, playing: p.current?.id == t.id) { p.play(pl.tracks, at: i) }
                }
                .onDelete { p.removeTracks($0, from: pid) }
                .onMove { p.moveTracks($0, $1, in: pid) }
            }
        }
        .listStyle(.plain)
        .overlay { if pl?.tracks.isEmpty == true { Text("Lista vacía: añade canciones desde el menú ⋯").foregroundStyle(.secondary) } }
        .navigationTitle("")
        .toolbar(.visible, for: .navigationBar)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) { EditButton() }
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Button { name = pl?.name ?? ""; renaming = true } label: { Label("Renombrar", systemImage: "pencil") }
                    Button(role: .destructive) { p.deletePlaylist(pid); dismiss() } label: { Label("Borrar lista", systemImage: "trash") }
                } label: { Image(systemName: "ellipsis.circle") }
            }
        }
        .alert("Renombrar lista", isPresented: $renaming) {
            TextField("Nombre", text: $name)
            Button("Guardar") { if !name.isEmpty { p.rename(pid, to: name) } }
            Button("Cancelar", role: .cancel) {}
        }
    }
}

struct AddToListSheet: View {
    @EnvironmentObject var p: Player
    @Environment(\.dismiss) var dismiss
    let track: Track
    @State private var name = ""
    var body: some View {
        NavigationStack {
            List {
                Section {
                    HStack {
                        TextField("Nueva lista", text: $name)
                        Button("Crear") {
                            let n = name.trimmingCharacters(in: .whitespaces)
                            guard !n.isEmpty else { return }
                            p.createPlaylist(n, tracks: [track]); p.toast = "Añadida a «\(n)»"; dismiss()
                        }.disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                }
                Section("Tus listas") {
                    ForEach(p.playlists) { pl in
                        Button { p.add(track, to: pl.id); dismiss() } label: {
                            HStack {
                                Text(pl.name)
                                Spacer()
                                Text("\(pl.tracks.count)").foregroundStyle(.secondary)
                            }
                        }
                    }
                }
            }
            .navigationTitle("Añadir a una lista")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Cerrar") { dismiss() } }
        }
        .presentationDetents([.medium, .large])
    }
}

// MARK: - Cabecera de listas y botones Reproducir / Aleatorio

/// Botones que no se parten ni se descuadran aunque el texto del iPhone esté en tamaño grande.
struct PlayButtons: View {
    let onPlay: () -> Void
    let onShuffle: () -> Void
    var onSave: (() -> Void)? = nil

    var body: some View {
        HStack(spacing: 10) {
            pill("Reproducir", icon: "play.fill", filled: true, action: onPlay)
            pill("Aleatorio", icon: "shuffle", filled: false, action: onShuffle)
            if let onSave {
                Button(action: onSave) {
                    Image(systemName: "plus").font(.system(size: 18, weight: .semibold))
                        .frame(width: 46, height: 46)
                        .foregroundStyle(.primary)
                        .glass(Circle(), interactive: true, fallback: Color.white.opacity(0.1))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Guardar en tus listas")
            }
        }
        .padding(.vertical, 4)
    }

    private func pill(_ text: String, icon: String, filled: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: icon)
                Text(text).lineLimit(1).minimumScaleFactor(0.6)
            }
            .font(.system(size: 16, weight: .semibold))
            .frame(maxWidth: .infinity, minHeight: 46)
            .padding(.horizontal, 8)
            .foregroundStyle(filled ? Color.white : accent)
            .glass(Capsule(), tint: filled ? accent : nil, interactive: true, fallback: filled ? accent : accent.opacity(0.15))
        }
        .buttonStyle(.plain)
    }
}

struct ListHeader: View {
    let image: URL?
    let title: String
    let subtitle: String
    let onPlay: () -> Void
    let onShuffle: () -> Void
    let onSave: (() -> Void)?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .center, spacing: 14) {
                Thumb(url: image, size: 96)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.title3.bold()).lineLimit(3).minimumScaleFactor(0.8)
                    if !subtitle.isEmpty {
                        Text(subtitle).font(.subheadline).foregroundStyle(.secondary).lineLimit(2)
                    }
                }
                Spacer(minLength: 0)
            }
            PlayButtons(onPlay: onPlay, onShuffle: onShuffle, onSave: onSave)
        }
        .padding(.vertical, 6)
        .listRowSeparator(.hidden)
    }
}
