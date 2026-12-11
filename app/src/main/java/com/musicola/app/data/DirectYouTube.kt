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
    private data class Artist(val id: String, val name: String, val thumb: String)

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

    private fun findArtist(q: String): Artist? {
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

    /** Si la búsqueda es un artista, sus canciones (en orden aleatorio); si no, null. */
    @Throws(IOException::class)
    fun artistMix(q: String): ArtistMix? {
        val a = findArtist(q) ?: return null
        var tracks = artistSongs(a)
        if (tracks.size < 10) tracks = dedupe(tracks + byArtist(runCatching { searchSongs(a.name) }.getOrDefault(emptyList()), a.name))
        tracks = byArtist(dedupe(tracks), a.name)
        return if (tracks.size >= 3) ArtistMix(a.name, a.thumb, tracks.shuffled()) else null
    }
}
