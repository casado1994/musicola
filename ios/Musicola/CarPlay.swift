import CarPlay
import UIKit

/// CarPlay con menú propio: Inicio (éxitos y tus mixes), Favoritos, Listas y Cola.
/// OJO: iOS solo lo muestra si la app está firmada con el permiso «CarPlay Audio» que Apple
/// concede a cuentas de desarrollador de pago. Sin él, la app aparece igualmente en
/// «Reproduciendo» de CarPlay (con ⏮ ⏯ ⏭) a través de la pantalla de bloqueo.
final class CarPlaySceneDelegate: UIResponder, CPTemplateApplicationSceneDelegate {
    var interface: CPInterfaceController?

    func templateApplicationScene(_ scene: CPTemplateApplicationScene, didConnect controller: CPInterfaceController) {
        interface = controller
        MainActor.assumeIsolated {
            // El menú se pone al momento (si tarda, iOS cierra la app); los éxitos llegan después
            let home = homeTemplate([])
            let tabs = CPTabBarTemplate(templates: [home, favsTemplate(), listsTemplate(), queueTemplate()])
            controller.setRootTemplate(tabs, animated: false, completion: nil)
            Task { @MainActor in
                if let h = try? await API.home() { home.updateSections(self.homeTemplate(h.shelves).sections) }
            }
        }
    }

    func templateApplicationScene(_ scene: CPTemplateApplicationScene, didDisconnectInterfaceController c: CPInterfaceController) {
        interface = nil
    }

    @MainActor private func item(_ t: Track, play: @escaping () -> Void) -> CPListItem {
        let i = CPListItem(text: t.title, detailText: t.channel)
        i.handler = { [weak self] _, done in
            play()
            self?.interface?.pushTemplate(CPNowPlayingTemplate.shared, animated: true, completion: nil)
            done()
        }
        if let url = t.thumbURL {
            Task {
                if let (data, _) = try? await API.session.data(from: url), let img = UIImage(data: data) {
                    await MainActor.run { i.setImage(Player.squared(img)) }
                }
            }
        }
        return i
    }

    @MainActor private func homeTemplate(_ shelves: [HomeShelf]) -> CPListTemplate {
        let p = Player.shared
        var sections: [CPListSection] = []
        if !p.favs.isEmpty {
            let r = CPListItem(text: "Radio de tus favoritas", detailText: "Canciones parecidas a las que te gustan")
            r.handler = { [weak self] _, done in
                p.favRadio(); self?.interface?.pushTemplate(CPNowPlayingTemplate.shared, animated: true, completion: nil); done()
            }
            sections.append(CPListSection(items: [r]))
        }
        let mixes = p.topArtists(8).map { a -> CPListItem in
            let i = CPListItem(text: "Mix de \(a.name)", detailText: "Sus canciones")
            i.handler = { [weak self] _, done in
                p.playMix(a.name); self?.interface?.pushTemplate(CPNowPlayingTemplate.shared, animated: true, completion: nil); done()
            }
            return i
        }
        if !mixes.isEmpty { sections.append(CPListSection(items: mixes, header: "Tus mixes", sectionIndexTitle: nil)) }
        do {
            for sh in shelves.prefix(4) {
                let items = sh.items.prefix(8).map { l -> CPListItem in
                    let i = CPListItem(text: l.title, detailText: l.sub ?? l.author)
                    i.handler = { [weak self] _, done in
                        Task { @MainActor in
                            if let d = try? await API.playlist(l.id), !d.tracks.isEmpty {
                                p.play(d.tracks)
                                self?.interface?.pushTemplate(CPNowPlayingTemplate.shared, animated: true, completion: nil)
                            }
                            done()
                        }
                    }
                    return i
                }
                sections.append(CPListSection(items: items, header: sh.title, sectionIndexTitle: nil))
            }
        }
        let t = CPListTemplate(title: "Inicio", sections: sections)
        t.tabImage = UIImage(systemName: "house.fill")
        return t
    }

    @MainActor private func favsTemplate() -> CPListTemplate {
        let p = Player.shared
        let items = p.favs.enumerated().map { i, t in item(t) { p.play(p.favs, at: i) } }
        let t = CPListTemplate(title: "Favoritos", sections: [CPListSection(items: items)])
        t.tabImage = UIImage(systemName: "heart.fill")
        return t
    }

    @MainActor private func listsTemplate() -> CPListTemplate {
        let p = Player.shared
        let items = p.playlists.map { pl -> CPListItem in
            let i = CPListItem(text: pl.name, detailText: "\(pl.tracks.count) canciones")
            i.handler = { [weak self] _, done in
                p.play(pl.tracks); self?.interface?.pushTemplate(CPNowPlayingTemplate.shared, animated: true, completion: nil); done()
            }
            return i
        }
        let t = CPListTemplate(title: "Listas", sections: [CPListSection(items: items)])
        t.tabImage = UIImage(systemName: "music.note.list")
        return t
    }

    @MainActor private func queueTemplate() -> CPListTemplate {
        let p = Player.shared
        let items = p.queue.enumerated().map { i, t in item(t) { p.playIndex(i) } }
        let t = CPListTemplate(title: "Cola", sections: [CPListSection(items: items)])
        t.tabImage = UIImage(systemName: "list.bullet")
        return t
    }
}
