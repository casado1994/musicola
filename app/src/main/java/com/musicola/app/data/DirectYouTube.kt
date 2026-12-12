package com.musicola.app.data

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

/**
 * Búsqueda y radio con UNA petición directa a YouTube / YouTube Music, igual que la extensión
 * de Chrome (extension/yt.js). Más rápido que el extractor completo de NewPipe, que queda
 * como reserva en [YouTube].
 */
object DirectYouTube {
    private data class Client(val name: String, val id: Int, val version: String)

    private val WEB = Client("WEB", 1, "2.20260708.00.00")
    private val MUSIC = Client("WEB_REMIX", 67, "1.20260707.12.00")
    private const val DESKTOP_UA =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"

    private val http get() = com.musicola.app.data.Net.http // conexiones compartidas y precalentadas

    private val ID_RE = Regex("^[A-Za-z0-9_-]{11}$")
    private val DUR_RE = Regex("^\\d+(:\\d{2}){1,2}$")

    @Throws(IOException::class)
    private fun innertube(host: String, endpoint: String, c: Client, body: JSONObject): JSONObject {
        body.put("context", JSONObject().put("client", JSONObject()
            .put("clientName", c.name).put("clientVersion", c.version).put("hl", "es").put("gl", "ES")))
        val origin = "https://$host"
        val req = Request.Builder()
            .url("$origin/youtubei/v1/$endpoint?prettyPrint=false")
            .post(body.toString().toRequestBody("application/json".toMediaType()))
            .header("User-Agent", DESKTOP_UA)
            .header("X-YouTube-Client-Name", c.id.toString())
            .header("X-YouTube-Client-Version", c.version)
            .header("Origin", origin)
            .header("Referer", "$origin/")
            .build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("YouTube respondió ${r.code}")
            return JSONObject(r.body?.string() ?: throw IOException("Respuesta vacía"))
        }
    }

    // ---------- Utilidades para recorrer las respuestas ----------
    private fun walk(o: Any?, fn: (JSONObject) -> Unit) {
        when (o) {
            is JSONObject -> { fn(o); o.keys().forEach { walk(o.opt(it), fn) } }
            is JSONArray -> for (i in 0 until o.length()) walk(o.opt(i), fn)
        }
    }

    private fun text(x: Any?): String = when (x) {
        is String -> x
        is JSONObject -> x.optString("simpleText").ifBlank { x.optString("content") }.ifBlank {
            val runs = x.optJSONArray("runs") ?: return@ifBlank ""
            (0 until runs.length()).joinToString("") { runs.getJSONObject(it).optString("text") }
        }
        else -> ""
    }

    private fun seconds(s: String?): Long {
        if (s == null || !DUR_RE.matches(s)) return 0
        return s.split(":").fold(0L) { acc, p -> acc * 60 + p.toLong() }
    }

    private fun track(id: String, title: String, artist: String, dur: Long) =
        Track(id, title.ifBlank { "Sin título" }, artist, "https://i.ytimg.com/vi/$id/hqdefault.jpg", dur)

    private fun dedupe(list: List<Track>): List<Track> =
        list.filter { ID_RE.matches(it.id) }.distinctBy { it.id }

    // ---------- Búsqueda ----------
    @Throws(IOException::class)
    fun searchSongs(q: String): List<Track> {
        // Filtro "Canciones" de YouTube Music
        val j = innertube("music.youtube.com", "search", MUSIC,
            JSONObject().put("query", q).put("params", "EgWKAQIIAWoMEA4QChADEAQQCRAF"))
        val out = mutableListOf<Track>()
        walk(j) { o ->
            val r = o.optJSONObject("musicResponsiveListItemRenderer") ?: return@walk
            var id = r.optJSONObject("playlistItemData")?.optString("videoId").orEmpty()
            if (id.isBlank()) walk(r) { x ->
                if (id.isBlank()) x.optJSONObject("watchEndpoint")?.optString("videoId")?.let { if (it.isNotBlank()) id = it }
            }
            if (id.isBlank()) return@walk
            val cols = r.optJSONArray("flexColumns") ?: JSONArray()
            fun col(i: Int): List<String> {
                val runs = cols.optJSONObject(i)?.optJSONObject("musicResponsiveListItemFlexColumnRenderer")
                    ?.optJSONObject("text")?.optJSONArray("runs") ?: return emptyList()
                return (0 until runs.length()).map { runs.getJSONObject(it).optString("text") }
            }
            val title = col(0).joinToString("")
            val sub = col(1).filter { it.isNotBlank() && it.trim() != "•" }
            val dur = sub.lastOrNull { DUR_RE.matches(it) }
            val artist = if (sub.firstOrNull() in setOf("Canción", "Song", "Vídeo", "Video")) sub.getOrNull(1) else sub.firstOrNull()
            out += track(id, title, artist.orEmpty(), seconds(dur))
        }
        return dedupe(out)
    }

    @Throws(IOException::class)
    fun searchVideos(q: String): List<Track> {
        val j = innertube("www.youtube.com", "search", WEB, JSONObject().put("query", q).put("params", "EgIQAQ=="))
        val out = mutableListOf<Track>()
        walk(j) { o ->
            val v = o.optJSONObject("videoRenderer") ?: return@walk
            val id = v.optString("videoId")
            if (id.isNotBlank()) {
                out += track(id, text(v.opt("title")), text(v.opt("ownerText") ?: v.opt("longBylineText")),
                    seconds(text(v.opt("lengthText"))))
            }
        }
        return dedupe(out)
    }

    // ---------- Radio ----------
    private fun panel(j: JSONObject, seed: String): List<Track> {
        val out = mutableListOf<Track>()
        walk(j) { o ->
            val v = o.optJSONObject("playlistPanelVideoRenderer") ?: return@walk
            val id = v.optString("videoId")
            if (id.isBlank() || id == seed) return@walk
            val by = (v.optJSONObject("shortBylineText") ?: v.optJSONObject("longBylineText"))
                ?.optJSONArray("runs")?.optJSONObject(0)?.optString("text").orEmpty()
            out += track(id, text(v.opt("title")), by, seconds(text(v.opt("lengthText"))))
        }
        return dedupe(out)
    }

    @Throws(IOException::class)
    fun radio(id: String): List<Track> {
        try {
            val res = panel(innertube("music.youtube.com", "next", MUSIC,
                JSONObject().put("videoId", id).put("playlistId", "RDAMVM$id").put("isAudioOnly", true)), id)
            if (res.isNotEmpty()) return res
        } catch (_: IOException) { /* se prueba con YouTube normal */ }
        return panel(innertube("www.youtube.com", "next", WEB,
            JSONObject().put("videoId", id).put("playlistId", "RD$id")), id)
    }

    // ---------- Mix de un artista ----------
    // Igual que la web (/api/artist): si la búsqueda es un artista de YouTube Music, sus canciones
    // salen de la lista «Canciones» de su página (o del botón «Aleatorio»).
    data class ArtistMix(val name: String, val thumb: String, val tracks: List<Track>)
    data class Artist(val id: String, val name: String, val thumb: String)

    private const val ARTISTS_FILTER = "EgWKAQIgAWoMEA4QChADEAQQCRAF"

    private fun norm(s: String): String =
        java.text.Normalizer.normalize(s.lowercase(), java.text.Normalizer.Form.NFKD)
            .replace(Regex("\\p{M}+"), "")
            .replace(Regex("[^a-z0-9]+"), " ").trim()

    /** ¿La búsqueda es (casi) el nombre del artista? «bad bunny» ~ «Bad Bunny», «rosalia» ~ «ROSALÍA». */
    private fun sameArtist(query: String, name: String): Boolean {
        val q = norm(query); val n = norm(name)
        if (q.isEmpty() || n.isEmpty()) return false
        if (q == n || q.replace(" ", "") == n.replace(" ", "")) return true
        val qt = q.split(" ").toSet(); val nt = n.split(" ").toSet()
        return qt.containsAll(nt) && (qt - nt).size <= 1 && n.length >= 3
    }

    /** ¿La búsqueda es un artista? Una sola petición (rápida). */
    @Throws(IOException::class)
    fun findArtist(q: String): Artist? {
        val j = innertube("music.youtube.com", "search", MUSIC,
            JSONObject().put("query", q).put("params", ARTISTS_FILTER))
        var found: Artist? = null
        walk(j) { o ->
            if (found != null) return@walk
            val r = o.optJSONObject("musicResponsiveListItemRenderer") ?: return@walk
            val id = r.optJSONObject("navigationEndpoint")?.optJSONObject("browseEndpoint")?.optString("browseId").orEmpty()
            if (!id.startsWith("UC")) return@walk
            val name = text(r.optJSONArray("flexColumns")?.optJSONObject(0)
                ?.optJSONObject("musicResponsiveListItemFlexColumnRenderer")?.opt("text"))
            val thumbs = r.optJSONObject("thumbnail")?.optJSONObject("musicThumbnailRenderer")
                ?.optJSONObject("thumbnail")?.optJSONArray("thumbnails")
            val thumb = thumbs?.optJSONObject(thumbs.length() - 1)?.optString("url").orEmpty()
            found = Artist(id, name, thumb)
        }
        return found?.takeIf { sameArtist(q, it.name) }
    }

    private fun artistSongs(a: Artist): List<Track> {
        val j = innertube("music.youtube.com", "browse", MUSIC, JSONObject().put("browseId", a.id))
        val lists = mutableListOf<String>(); val shuffle = mutableListOf<String>(); val shelf = mutableListOf<Track>()
        walk(j) { o ->
            o.optJSONObject("musicShelfRenderer")?.let { sh ->
                val bid = sh.optJSONObject("bottomEndpoint")?.optJSONObject("browseEndpoint")?.optString("browseId")
                    ?.takeIf { it.isNotBlank() }
                    ?: sh.optJSONObject("title")?.optJSONArray("runs")?.optJSONObject(0)
                        ?.optJSONObject("navigationEndpoint")?.optJSONObject("browseEndpoint")?.optString("browseId").orEmpty()
                if (bid.startsWith("VL")) lists += bid.substring(2)
                walk(sh.opt("contents")) { x ->
                    val r = x.optJSONObject("musicResponsiveListItemRenderer") ?: return@walk
                    val vid = r.optJSONObject("playlistItemData")?.optString("videoId").orEmpty()
                    val title = text(r.optJSONArray("flexColumns")?.optJSONObject(0)
                        ?.optJSONObject("musicResponsiveListItemFlexColumnRenderer")?.opt("text"))
                    if (vid.isNotBlank()) shelf += track(vid, title, a.name, 0)
                }
            }
            o.optJSONObject("watchPlaylistEndpoint")?.optString("playlistId")?.let {
                if (it.isNotBlank() && !it.startsWith("RDEM")) shuffle += it
            }
        }
        for (pid in lists.take(1) + shuffle.take(1)) {
            val t = runCatching {
                panel(innertube("music.youtube.com", "next", MUSIC,
                    JSONObject().put("playlistId", pid).put("isAudioOnly", true)), "")
            }.getOrDefault(emptyList())
            if (t.size >= 5) return t
        }
        return shelf
    }

    private fun byArtist(list: List<Track>, name: String): List<Track> {
        val n = norm(name)
        val mine = list.filter { n.isNotEmpty() && norm(it.artist).contains(n) }
        return if (mine.size >= 5) mine else list
    }

    /** Las canciones del artista (para su mix). Varias peticiones: se piden por detrás. */
    @Throws(IOException::class)
    fun artistTracks(a: Artist): List<Track> {
        var tracks = artistSongs(a)
        if (tracks.size < 10) tracks = dedupe(tracks + byArtist(runCatching { searchSongs(a.name) }.getOrDefault(emptyList()), a.name))
        return byArtist(dedupe(tracks), a.name)
    }

    // ---------- Playlists de YouTube ----------
    // Igual que la web (/api/playlists y /api/playlist/{id}).
    data class YtList(val id: String, val title: String, val author: String, val count: Int?, val thumb: String)
    data class YtPlaylist(val id: String, val title: String, val author: String, val tracks: List<Track>)

    private val PL_RE = Regex("^[A-Za-z0-9_-]{10,64}$")
    private val RADIO_PREFIXES = listOf("RDAO", "RDEM", "RDAMVM", "RDMM", "RDAT", "RDGM")

    private fun thumbOf(sources: JSONArray?): String {
        if (sources == null) return ""
        var best = ""; var w = -1
        for (i in 0 until sources.length()) {
            val o = sources.optJSONObject(i) ?: continue
            val u = o.optString("url"); val ww = o.optInt("width", 0)
            if (u.isNotBlank() && ww > w) { best = u; w = ww }
        }
        return if (best.startsWith("//")) "https:$best" else best
    }

    private fun countOf(s: String?): Int? =
        Regex("(\\d[\\d.,\\s]*)").find(s.orEmpty())?.value?.filter { it.isDigit() }?.toIntOrNull()

    private fun lockupMeta(lv: JSONObject): Pair<String, List<String>> {
        val meta = lv.optJSONObject("metadata")?.optJSONObject("lockupMetadataViewModel") ?: JSONObject()
        val rows = meta.optJSONObject("metadata")?.optJSONObject("contentMetadataViewModel")?.optJSONArray("metadataRows")
        val parts = mutableListOf<String>()
        if (rows != null) for (i in 0 until rows.length()) {
            val ps = rows.optJSONObject(i)?.optJSONArray("metadataParts") ?: continue
            for (k in 0 until ps.length()) text(ps.optJSONObject(k)?.opt("text")).takeIf { it.isNotBlank() }?.let { parts += it }
        }
        return text(meta.opt("title")) to parts
    }

    private fun badgesOf(x: Any?): List<String> {
        val out = mutableListOf<String>()
        walk(x) { o -> o.optJSONObject("thumbnailBadgeViewModel")?.optString("text")?.takeIf { it.isNotBlank() }?.let { out += it } }
        return out
    }

    @Throws(IOException::class)
    fun searchPlaylists(q: String): List<YtList> {
        val j = innertube("www.youtube.com", "search", WEB, JSONObject().put("query", q).put("params", "EgIQAw=="))
        val out = mutableListOf<YtList>()
        walk(j) { o ->
            val lv = o.optJSONObject("lockupViewModel")
            if (lv != null) {
                val type = lv.optString("contentType")
                val id = lv.optString("contentId")
                if (id.isBlank() || !type.contains("PLAYLIST") || type.contains("PODCAST")) return@walk
                val (title, parts) = lockupMeta(lv)
                var srcs: JSONArray? = null
                walk(lv.opt("contentImage")) { x -> if (srcs == null) x.optJSONObject("image")?.optJSONArray("sources")?.let { srcs = it } }
                out += YtList(id, title.ifBlank { "Lista" }, parts.firstOrNull().orEmpty(),
                    badgesOf(lv.opt("contentImage")).firstNotNullOfOrNull { countOf(it) }, thumbOf(srcs))
                return@walk
            }
            val pr = o.optJSONObject("playlistRenderer") ?: return@walk
            val id = pr.optString("playlistId")
            if (id.isBlank()) return@walk
            val thumbs = JSONArray()
            pr.optJSONArray("thumbnails")?.let { a ->
                for (i in 0 until a.length()) a.optJSONObject(i)?.optJSONArray("thumbnails")?.let { t -> for (k in 0 until t.length()) thumbs.put(t.get(k)) }
            }
            out += YtList(id, text(pr.opt("title")).ifBlank { "Lista" },
                text(pr.opt("shortBylineText") ?: pr.opt("longBylineText")),
                countOf(pr.optString("videoCount").ifBlank { text(pr.opt("videoCountText")) }), thumbOf(thumbs))
        }
        return out.filter { PL_RE.matches(it.id) }.distinctBy { it.id }
    }

    private fun plVideos(j: JSONObject): Pair<List<Track>, String?> {
        val tracks = mutableListOf<Track>()
        val tokens = mutableListOf<String>()
        walk(j) { o ->
            o.optJSONObject("playlistVideoRenderer")?.let { v ->
                val id = v.optString("videoId")
                if (id.isNotBlank() && v.optBoolean("isPlayable", true)) {
                    val secs = v.optString("lengthSeconds").toLongOrNull() ?: seconds(text(v.opt("lengthText")))
                    tracks += track(id, text(v.opt("title")), text(v.opt("shortBylineText")), secs)
                }
                return@walk
            }
            o.optJSONObject("lockupViewModel")?.let { lv ->
                val id = lv.optString("contentId")
                if (id.isNotBlank() && lv.optString("contentType").endsWith("VIDEO")) {
                    val (title, parts) = lockupMeta(lv)
                    val dur = badgesOf(lv.opt("contentImage")).map { seconds(it.trim()) }.firstOrNull { it > 0 } ?: 0L
                    if (title.isNotBlank()) tracks += track(id, title, parts.firstOrNull().orEmpty(), dur) // sin título: eliminado o privado
                }
                return@walk
            }
            // La página siguiente: un continuationCommand en cualquier parte
            o.optJSONObject("continuationCommand")?.optString("token")?.takeIf { it.isNotBlank() }?.let { tokens += it }
            o.optJSONObject("nextContinuationData")?.optString("continuation")?.takeIf { it.isNotBlank() }?.let { tokens += it }
        }
        return tracks to tokens.lastOrNull()
    }

    private fun plHeader(j: JSONObject): Pair<String, String> {
        var title = j.optJSONObject("metadata")?.optJSONObject("playlistMetadataRenderer")?.optString("title").orEmpty()
        var author = ""
        val header = j.opt("header")
        walk(header) { o ->
            o.optJSONObject("playlistHeaderRenderer")?.let {
                if (title.isBlank()) title = text(it.opt("title"))
                if (author.isBlank()) author = text(it.opt("ownerText"))
            }
            o.optJSONObject("avatarStackViewModel")?.let { if (author.isBlank()) author = text(it.opt("text")) }
        }
        author = author.removePrefix("de ").removePrefix("by ").removePrefix("De ").removePrefix("By ")
        return title to author
    }

    /** Todas las canciones de una lista de YouTube (página y continuaciones), hasta [limit]. */
    @Throws(IOException::class)
    fun playlist(pid: String, limit: Int = 500): YtPlaylist {
        var title = ""; var author = ""
        val tracks = mutableListOf<Track>()
        // Mezclas automáticas de YouTube Music (radio de artista…): no tienen página de lista
        if (RADIO_PREFIXES.any { pid.startsWith(it) }) {
            runCatching {
                tracks += panel(innertube("music.youtube.com", "next", MUSIC,
                    JSONObject().put("playlistId", pid).put("isAudioOnly", true)), "")
            }
            if (tracks.isNotEmpty()) return YtPlaylist(pid, "", "", dedupe(tracks).take(limit))
        }
        try {
            val j = innertube("www.youtube.com", "browse", WEB, JSONObject().put("browseId", "VL$pid"))
            plHeader(j).let { title = it.first; author = it.second }
            var (page, token) = plVideos(j)
            tracks += page
            var pages = 0
            while (token != null && tracks.size < limit && pages < 10) {
                pages++
                val (more, next) = plVideos(innertube("www.youtube.com", "browse", WEB, JSONObject().put("continuation", token)))
                if (more.isEmpty()) break
                tracks += more; token = next
            }
        } catch (e: IOException) {
            android.util.Log.w("Musicola", "Lista $pid: ${e.message}")
        }
        if (tracks.isEmpty()) {
            // Mixes y listas automáticas (RD…): la cola de «siguiente» de YouTube Music
            tracks += panel(innertube("music.youtube.com", "next", MUSIC,
                JSONObject().put("playlistId", pid).put("isAudioOnly", true)), "")
        }
        return YtPlaylist(pid, title, author, dedupe(tracks).take(limit))
    }

    // ---------- Inicio: éxitos y novedades de YouTube Music (igual que /api/home) ----------
    data class HomeShelf(val title: String, val items: List<YtList>)

    private fun shelfItems(sh: JSONObject): List<YtList> {
        val arr = sh.optJSONArray("contents") ?: sh.optJSONArray("items") ?: return emptyList()
        val out = mutableListOf<YtList>()
        for (i in 0 until arr.length()) {
            val c = arr.optJSONObject(i) ?: continue
            val r = c.optJSONObject("musicTwoRowItemRenderer") ?: c.optJSONObject("musicResponsiveListItemRenderer") ?: continue
            var pid = r.optJSONObject("navigationEndpoint")?.optJSONObject("browseEndpoint")?.optString("browseId").orEmpty()
                .let { if (it.startsWith("VL")) it.substring(2) else "" }
            if (pid.isBlank()) {
                var found = ""
                walk(r) { x ->
                    if (found.isNotBlank()) return@walk
                    x.optJSONObject("watchPlaylistEndpoint")?.optString("playlistId")?.takeIf { it.isNotBlank() }?.let { found = it }
                    x.optJSONObject("watchEndpoint")?.let { w ->
                        if (w.optString("videoId").isBlank()) w.optString("playlistId").takeIf { it.isNotBlank() }?.let { found = it }
                    }
                }
                pid = found
            }
            if (pid.isBlank() || !PL_RE.matches(pid)) continue
            var title = text(r.opt("title"))
            if (title.isBlank()) title = text(r.optJSONArray("flexColumns")?.optJSONObject(0)
                ?.optJSONObject("musicResponsiveListItemFlexColumnRenderer")?.opt("text"))
            val thumbs = JSONArray()
            walk(r.opt("thumbnailRenderer") ?: r.opt("thumbnail")) { x ->
                x.optJSONArray("thumbnails")?.let { t -> for (k in 0 until t.length()) thumbs.put(t.get(k)) }
            }
            out += YtList(pid, title.ifBlank { "Lista" }, text(r.opt("subtitle")), null, thumbOf(thumbs))
        }
        return out.distinctBy { it.id }
    }

    private fun shelves(j: JSONObject): List<HomeShelf> {
        val out = mutableListOf<HomeShelf>()
        walk(j) { o ->
            val sh = o.optJSONObject("musicCarouselShelfRenderer") ?: o.optJSONObject("gridRenderer") ?: return@walk
            val head = sh.optJSONObject("header")
            val title = text((head?.optJSONObject("musicCarouselShelfBasicHeaderRenderer")
                ?: head?.optJSONObject("gridHeaderRenderer"))?.opt("title"))
            val items = shelfItems(sh)
            if (items.size >= 3) out += HomeShelf(title, items.take(15))
        }
        return out
    }

    /**
     * Las estanterías del Inicio: las MISMAS que la web (se piden al servidor de Musicola, /api/home).
     * Solo si el servidor no responde se piden directamente a YouTube Music desde el móvil.
     */
    fun home(): List<HomeShelf> {
        val shared = runCatching {
            val req = Request.Builder().url("${PlaylistLink.WEB}/api/home").header("User-Agent", "Musicola-APK").build()
            http.newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw IOException("servidor ${r.code}")
                val arr = JSONObject(r.body?.string() ?: "{}").optJSONArray("shelves") ?: JSONArray()
                (0 until arr.length()).mapNotNull { i ->
                    val sh = arr.optJSONObject(i) ?: return@mapNotNull null
                    val items = sh.optJSONArray("items") ?: return@mapNotNull null
                    HomeShelf(sh.optString("title"), (0 until items.length()).mapNotNull { k ->
                        val it = items.optJSONObject(k) ?: return@mapNotNull null
                        val id = it.optString("id")
                        if (!PL_RE.matches(id)) null
                        else YtList(id, it.optString("title").ifBlank { "Lista" }, it.optString("sub"), null, it.optString("thumb"))
                    }).takeIf { it.items.isNotEmpty() }
                }
            }
        }.onFailure { android.util.Log.w("Musicola", "Inicio del servidor: ${it.message}") }.getOrNull()
        return if (!shared.isNullOrEmpty()) shared else musicHome()
    }

    /** Estanterías de listas de YouTube Music pedidas desde el móvil (reserva de [home]). */
    fun musicHome(): List<HomeShelf> {
        val all = mutableListOf<HomeShelf>()
        for (bid in listOf("FEmusic_charts", "FEmusic_moods_and_genres", "FEmusic_home")) {
            runCatching {
                val body = JSONObject().put("browseId", bid)
                if (bid == "FEmusic_charts") body.put("formData", JSONObject().put("selectedValues", JSONArray().put("ES")))
                all += shelves(innertube("music.youtube.com", "browse", MUSIC, body))
            }.onFailure { android.util.Log.w("Musicola", "Inicio $bid: ${it.message}") }
        }
        val seen = mutableSetOf<String>()
        val final = mutableListOf<HomeShelf>()
        for (sh in all) {
            val items = sh.items.filter { it.id !in seen }
            if (items.size < 3) continue
            seen += items.map { it.id }
            final += sh.copy(items = items)
        }
        if (final.isEmpty()) {
            runCatching { searchPlaylists("éxitos españa").take(12) }.getOrNull()?.takeIf { it.isNotEmpty() }
                ?.let { final += HomeShelf("Éxitos en España", it) }
        }
        return final.take(6)
    }

    /** Sugerencias mientras escribes (las de YouTube Music). */
    fun suggest(q: String): List<String> {
        val j = innertube("music.youtube.com", "music/get_search_suggestions", MUSIC, JSONObject().put("input", q))
        val out = mutableListOf<String>()
        walk(j) { o ->
            val r = o.optJSONObject("searchSuggestionRenderer") ?: return@walk
            val t = r.optJSONObject("navigationEndpoint")?.optJSONObject("searchEndpoint")?.optString("query")
                ?.takeIf { it.isNotBlank() } ?: text(r.opt("suggestion"))
            if (t.isNotBlank()) out += t.trim()
        }
        return out.distinctBy { it.lowercase() }.take(8)
    }
}
