package com.musicola.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.schabi.newpipe.extractor.Image
import org.schabi.newpipe.extractor.ServiceList
import org.schabi.newpipe.extractor.playlist.PlaylistInfo
import org.schabi.newpipe.extractor.playlist.PlaylistInfoItem
import org.schabi.newpipe.extractor.search.SearchInfo
import org.schabi.newpipe.extractor.services.youtube.linkHandler.YoutubeSearchQueryHandlerFactory
import org.schabi.newpipe.extractor.stream.StreamInfo
import org.schabi.newpipe.extractor.stream.StreamInfoItem

/** Búsqueda, radio y metadatos de YouTube: vía directa (como la extensión) con NewPipe de reserva. */
object YouTube {
    private val service get() = ServiceList.YouTube

    suspend fun search(query: String, onlySongs: Boolean): List<Track> = withContext(Dispatchers.IO) {
        // Vía rápida, como la extensión: una petición directa a YouTube Music / YouTube
        val direct = runCatching {
            if (onlySongs) DirectYouTube.searchSongs(query).ifEmpty { DirectYouTube.searchVideos(query) }
            else DirectYouTube.searchVideos(query)
        }.onFailure { android.util.Log.w("Musicola", "Búsqueda directa falló: ${it.message}") }.getOrNull()
        if (!direct.isNullOrEmpty()) return@withContext direct

        // Reserva: extractor de NewPipe
        val filter = listOf(
            if (onlySongs) YoutubeSearchQueryHandlerFactory.MUSIC_SONGS
            else YoutubeSearchQueryHandlerFactory.VIDEOS
        )
        val info = SearchInfo.getInfo(service, service.searchQHFactory.fromQuery(query, filter, ""))
        info.relatedItems.filterIsInstance<StreamInfoItem>().mapNotNull { toTrack(it) }
    }

    /**
     * Modo radio: canciones parecidas a [id]. Usa el "Mix" de YouTube Music de ese tema,
     * con el Mix normal y los vídeos relacionados como reserva.
     */
    suspend fun radio(id: String, max: Int = 25): List<Track> = withContext(Dispatchers.IO) {
        // Vía rápida, como la extensión
        val direct = runCatching { DirectYouTube.radio(id) }
            .onFailure { android.util.Log.w("Musicola", "Radio directa falló: ${it.message}") }.getOrNull()
        if (!direct.isNullOrEmpty()) return@withContext direct.take(max)

        // Reserva: extractor de NewPipe
        for (listId in listOf("RDAMVM$id", "RD$id")) {
            val items = runCatching {
                PlaylistInfo.getInfo(service, "https://www.youtube.com/watch?v=$id&list=$listId").relatedItems
            }.getOrNull() ?: continue
            val tracks = items.filterIsInstance<StreamInfoItem>().mapNotNull { toTrack(it) }.filter { it.id != id }
            if (tracks.isNotEmpty()) return@withContext tracks.take(max)
        }
        runCatching {
            StreamInfo.getInfo(service, "https://www.youtube.com/watch?v=$id").relatedItems
                .filterIsInstance<StreamInfoItem>().mapNotNull { toTrack(it) }.filter { it.id != id }
        }.getOrDefault(emptyList()).take(max)
    }

    /** Playlists de YouTube que coinciden con la búsqueda (vía directa; NewPipe de reserva). */
    suspend fun searchPlaylists(query: String): List<DirectYouTube.YtList> = withContext(Dispatchers.IO) {
        val direct = runCatching { DirectYouTube.searchPlaylists(query) }
            .onFailure { android.util.Log.w("Musicola", "Búsqueda de listas directa falló: ${it.message}") }.getOrNull()
        if (!direct.isNullOrEmpty()) return@withContext direct
        val info = SearchInfo.getInfo(service, service.searchQHFactory.fromQuery(query,
            listOf(YoutubeSearchQueryHandlerFactory.PLAYLISTS), ""))
        info.relatedItems.filterIsInstance<PlaylistInfoItem>().mapNotNull { p ->
            val id = Regex("[?&]list=([A-Za-z0-9_-]+)").find(p.url)?.groupValues?.get(1) ?: return@mapNotNull null
            DirectYouTube.YtList(id, p.name ?: "Lista", p.uploaderName ?: "",
                p.streamCount.takeIf { it > 0 }?.toInt(), p.thumbnails?.maxByOrNull { it.width }?.url ?: "")
        }
    }

    private val serverHttp by lazy {
        Net.http.newBuilder().callTimeout(6, java.util.concurrent.TimeUnit.SECONDS).build()
    }

    /**
     * La lista desde el servidor de Musicola: tiene ya preparadas las del Inicio (al pulsar,
     * llegan al momento). null si no responde: entonces se pide directamente a YouTube.
     */
    private fun serverPlaylist(id: String, limit: Int): DirectYouTube.YtPlaylist? = runCatching {
        val req = okhttp3.Request.Builder().url("${PlaylistLink.WEB}/api/playlist/$id?n=$limit")
            .header("User-Agent", "Musicola-APK").build()
        serverHttp.newCall(req).execute().use { r ->
            if (!r.isSuccessful) return@use null
            val o = org.json.JSONObject(r.body?.string() ?: return@use null)
            val arr = o.optJSONArray("tracks") ?: return@use null
            val tracks = (0 until arr.length()).mapNotNull { i ->
                val t = arr.optJSONObject(i) ?: return@mapNotNull null
                val vid = t.optString("id")
                if (vid.length != 11) null
                else Track(vid, t.optString("title"), t.optString("channel"),
                    "https://i.ytimg.com/vi/$vid/hqdefault.jpg", t.optLong("duration", 0))
            }
            if (tracks.isEmpty()) null
            else DirectYouTube.YtPlaylist(id, o.optString("title"), o.optString("author"), tracks)
        }
    }.onFailure { android.util.Log.w("Musicola", "Lista $id del servidor: ${it.message}") }.getOrNull()

    /** Todas las canciones de una playlist de YouTube (servidor de Musicola; directa y NewPipe de reserva). */
    suspend fun playlist(id: String, limit: Int = 500): DirectYouTube.YtPlaylist = withContext(Dispatchers.IO) {
        serverPlaylist(id, limit)?.let { return@withContext it }
        val direct = runCatching { DirectYouTube.playlist(id, limit) }
            .onFailure { android.util.Log.w("Musicola", "Lista directa falló: ${it.message}") }.getOrNull()
        if (direct != null && direct.tracks.isNotEmpty()) {
            // ¿Se quedó justo en páginas enteras de 100? Puede que haya más: NewPipe sabe seguir
            val n = direct.tracks.size
            if (n < 100 || n % 100 != 0 || n >= limit) return@withContext direct
            val full = runCatching { newPipePlaylist(id, limit) }.getOrNull()
            return@withContext if (full != null && full.tracks.size > n)
                direct.copy(tracks = full.tracks) else direct
        }
        newPipePlaylist(id, limit, direct?.title.orEmpty())
    }

    private fun newPipePlaylist(id: String, limit: Int, fallbackTitle: String = ""): DirectYouTube.YtPlaylist {
        val url = "https://www.youtube.com/playlist?list=$id"
        val info = PlaylistInfo.getInfo(service, url)
        val tracks = info.relatedItems.filterIsInstance<StreamInfoItem>().mapNotNull { toTrack(it) }.toMutableList()
        var page = info.nextPage
        var n = 0
        while (page != null && tracks.size < limit && n < 10) {
            n++
            val more = runCatching { PlaylistInfo.getMoreItems(service, url, page) }.getOrNull() ?: break
            tracks += more.items.mapNotNull { toTrack(it) }
            page = if (more.hasNextPage()) more.nextPage else null
        }
        return DirectYouTube.YtPlaylist(id, info.name ?: fallbackTitle, info.uploaderName ?: "",
            tracks.distinctBy { it.id }.take(limit))
    }

    private fun toTrack(item: StreamInfoItem): Track? {
        val id = idFromUrl(item.url) ?: return null
        return Track(
            id = id,
            title = item.name ?: "",
            artist = item.uploaderName ?: "",
            thumb = bestThumb(item.thumbnails, id),
            duration = item.duration.coerceAtLeast(0),
        )
    }

    /** Para "Compartir" desde la app de YouTube: convierte una URL en una pista. */
    suspend fun trackFromUrl(url: String): Track? = withContext(Dispatchers.IO) {
        val id = idFromUrl(url) ?: return@withContext null
        val info = StreamInfo.getInfo(service, "https://www.youtube.com/watch?v=$id")
        Track(id, info.name ?: "", info.uploaderName ?: "", bestThumb(info.thumbnails, id), info.duration)
    }

    fun idFromUrl(url: String): String? =
        runCatching { service.streamLHFactory.fromUrl(url).id }.getOrNull()

    private fun bestThumb(images: List<Image>?, id: String): String =
        images?.maxByOrNull { it.width }?.url ?: "https://i.ytimg.com/vi/$id/hqdefault.jpg"
}
