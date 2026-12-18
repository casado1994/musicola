package com.musicola.app.playback

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.net.Uri
import android.os.Bundle
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaLibraryService.LibraryParams
import androidx.media3.session.MediaLibraryService.MediaLibrarySession
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSession.MediaItemsWithStartPosition
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import com.musicola.app.MainActivity
import com.musicola.app.data.DirectYouTube
import com.musicola.app.data.Playlist
import com.musicola.app.data.Track
import com.musicola.app.data.YouTube
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.async
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.guava.future
import kotlinx.coroutines.launch
import java.util.concurrent.ConcurrentHashMap

/**
 * Servicio de reproducción:
 *  - mantiene la música sonando con la app cerrada (notificación, pantalla de bloqueo, auriculares)
 *  - expone un catálogo navegable para Android Auto: Favoritos, Recientes y búsqueda (también por voz)
 */
@OptIn(UnstableApi::class)
class PlaybackService : MediaLibraryService() {

    private companion object {
        const val ROOT = "root"
        const val FAVS = "favs"
        const val RECENT = "recent"
        const val SEARCH_PREFIX = "search:"
        const val LISTS = "lists"
        const val PL_PREFIX = "pl:"
        const val MIX_PREFIX = "mix:" // «Mix de <artista>» en los resultados de búsqueda
        const val MAX_RECENT = 50
        const val HOME = "home"
        const val MIXES = "mixes"
        const val YTPL_PREFIX = "ytpl:" // playlist de YouTube (éxitos, novedades…)
        const val FAV_RADIO = "radio:favs" // «Radio de tus favoritas»
    }

    private var session: MediaLibrarySession? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val prefs by lazy { getSharedPreferences("musicola", Context.MODE_PRIVATE) }
    private val searchResults = ConcurrentHashMap<String, List<Track>>()
    // Mix de un artista: saber si la búsqueda es un artista es una petición rápida (va a la vez
    // que la búsqueda); sus canciones se cargan por detrás y se esperan solo al pulsar el mix.
    private val artists = ConcurrentHashMap<String, DirectYouTube.Artist>()           // búsqueda -> artista
    private val mixTracks = ConcurrentHashMap<String, kotlinx.coroutines.Deferred<List<Track>>>() // id -> canciones

    private suspend fun findArtist(query: String): DirectYouTube.Artist? =
        artists[query.lowercase()] ?: withContext(Dispatchers.IO) {
            runCatching { DirectYouTube.findArtist(query) }.getOrNull()
        }?.also { artists[query.lowercase()] = it; tracksOf(it) }

    // Orden de la próxima vez que se pulse cada mix, con sus primeras canciones ya precargadas
    private val mixOrders = ConcurrentHashMap<String, List<Track>>()

    private fun prepareOrder(id: String, tracks: List<Track>) {
        if (tracks.isEmpty()) return
        val order = tracks
        mixOrders[id] = order
        scope.launch(AudioCache.dispatcher) { order.take(2).forEach { runCatching { AudioCache.prefetchStart(it.id) } } }
    }

    private fun tracksOf(a: DirectYouTube.Artist): kotlinx.coroutines.Deferred<List<Track>> {
        mixTracks[a.id]?.let { return it }
        return scope.async(Dispatchers.IO) { runCatching { DirectYouTube.artistTracks(a) }.getOrDefault(emptyList()) }
            .also { job ->
                mixTracks[a.id] = job
                scope.launch { prepareOrder(a.id, job.await()) }
            }
    }

    private suspend fun artistMixQueue(query: String): List<MediaItem>? {
        val a = findArtist(query) ?: return null
        val mix = artistMixFor(query) ?: return null
        return mixQueue(mix, a.id)
    }

    private suspend fun artistMixFor(query: String): DirectYouTube.ArtistMix? {
        val a = findArtist(query) ?: return null
        var tracks = tracksOf(a).await()
        if (tracks.isEmpty()) { mixTracks.remove(a.id); tracks = tracksOf(a).await() } // falló: otra vez
        return if (tracks.size >= 3) DirectYouTube.ArtistMix(a.name, a.thumb, tracks) else null
    }

    private fun mixItem(query: String, a: DirectYouTube.Artist) = MediaItem.Builder()
        .setMediaId(MIX_PREFIX + query)
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle("Mix de ${a.name}")
                .setArtist("Sus canciones")
                .apply { if (a.thumb.isNotBlank()) setArtworkUri(Uri.parse(a.thumb)) }
                .setIsBrowsable(false)
                .setIsPlayable(true)
                .setMediaType(MediaMetadata.MEDIA_TYPE_PLAYLIST)
                .build()
        )
        .build()

    /** El mix en el orden ya preparado (otro distinto la próxima vez). El mix es solo del artista: sin radio. */
    private fun mixQueue(mix: DirectYouTube.ArtistMix, id: String? = null): List<MediaItem> {
        prefs.edit().putBoolean("radio", false).apply()
        session?.player?.shuffleModeEnabled = false // el mix suena en orden
        val order = id?.let { mixOrders[it] } ?: mix.tracks
        return order.map { it.toMediaItem() }
    }
    private var radioBusy = false

    // Al activar la radio desde la app, se rellena la cola al momento si hace falta
    private val prefsListener = SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key == "radio") session?.player?.let { maybeExtendRadio(it) }
    }

    override fun onCreate() {
        super.onCreate()

        // Audio: almacén en el móvil + precarga + YouTube (ver AudioCache)
        AudioCache.init(this)

        // Empieza a sonar con 0,5 s de audio cargado (por defecto espera 2,5 s)
        val loadControl = DefaultLoadControl.Builder()
            .setBufferDurationsMs(15_000, 50_000, 500, 1_500)
            .build()

        val player = ExoPlayer.Builder(this)
            .setLoadControl(loadControl)
            .setMediaSourceFactory(DefaultMediaSourceFactory(AudioCache.factory))
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
                    .build(),
                /* handleAudioFocus = */ true
            )
            .setHandleAudioBecomingNoisy(true) // pausa al desconectar los auriculares
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .build()
        SleepTimer.attach(player)

        player.addListener(object : Player.Listener {
            private var retriedId: String? = null

            override fun onIsPlayingChanged(isPlaying: Boolean) {
                if (isPlaying) retriedId = null
            }

            override fun onPlayerError(error: PlaybackException) {
                val id = player.currentMediaItem?.mediaId ?: return
                if (retriedId != id) {
                    // Probablemente la URL ha caducado: se vuelve a pedir una vez
                    retriedId = id
                    StreamResolver.invalidate(id)
                    AudioCache.remove(id) // por si lo guardado en el móvil estaba dañado
                    player.prepare()
                    player.play()
                } else if (player.hasNextMediaItem()) {
                    player.seekToNextMediaItem()
                    player.prepare()
                    player.play()
                }
            }

            override fun onEvents(p: Player, events: Player.Events) {
                if (events.contains(Player.EVENT_MEDIA_ITEM_TRANSITION)) {
                    p.currentMediaItem?.let { addRecent(Track.fromMediaItem(it)) }
                }
                if (events.containsAny(Player.EVENT_TIMELINE_CHANGED, Player.EVENT_MEDIA_ITEM_TRANSITION)) {
                    saveQueue(p)
                }
                if (events.contains(Player.EVENT_MEDIA_ITEM_TRANSITION)) maybeExtendRadio(p)
                if (events.containsAny(Player.EVENT_MEDIA_ITEM_TRANSITION, Player.EVENT_TIMELINE_CHANGED)) {
                    prefetchNext(p)
                }
                if (events.contains(Player.EVENT_PLAYBACK_STATE_CHANGED) && p.playbackState == Player.STATE_ENDED) {
                    maybeExtendRadio(p, force = true)
                }
            }
        })

        val openApp = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        session = MediaLibrarySession.Builder(this, player, LibraryCallback())
            .setSessionActivity(openApp)
            .build()

        prefs.registerOnSharedPreferenceChangeListener(prefsListener)
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaLibrarySession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        val player = session?.player
        // Si no está sonando nada al cerrar la app desde recientes, se para el servicio
        if (player == null || !player.playWhenReady || player.mediaItemCount == 0 ||
            player.playbackState == Player.STATE_ENDED
        ) {
            stopSelf()
        }
    }

    override fun onDestroy() {
        prefs.unregisterOnSharedPreferenceChangeListener(prefsListener)
        SleepTimer.detach()
        scope.cancel()
        session?.run {
            player.release()
            release()
        }
        session = null
        super.onDestroy()
    }

    // ---------------------------------------------------------------- precarga

    /** Prepara en segundo plano el audio de las 5 siguientes canciones, para que empiecen al instante. */
    private fun prefetchNext(p: Player) {
        val start = p.currentMediaItemIndex + 1
        val ids = (start until minOf(start + 5, p.mediaItemCount)) // las 5 siguientes
            .map { p.getMediaItemAt(it).mediaId }
            .filterNot { AudioCache.hasStart(it) }
        if (ids.isEmpty()) return
        // Primeros segundos de audio en el móvil: al pasar de canción suena al instante
        scope.launch(AudioCache.dispatcher) {
            for (id in ids) AudioCache.prefetchStart(id)
        }
    }

    // ---------------------------------------------------------------- modo radio

    /** Si la radio está activada y quedan pocas canciones, añade canciones parecidas a la actual. */
    private fun maybeExtendRadio(p: Player, force: Boolean = false) {
        if (!prefs.getBoolean("radio", false) || radioBusy) return
        val seed = p.currentMediaItem ?: return
        val remaining = p.mediaItemCount - p.currentMediaItemIndex - 1
        if (!force && remaining >= 3) return
        radioBusy = true
        scope.launch {
            try {
                val inQueue = (0 until p.mediaItemCount).map { p.getMediaItemAt(it).mediaId }.toSet()
                val recent = recents().take(30).map { it.id }.toSet()
                val similar = YouTube.radio(seed.mediaId).filter { it.id !in inQueue }
                // Prioriza lo no escuchado últimamente; si no hay nada nuevo, acepta repetir
                val fresh = similar.filter { it.id !in recent }.ifEmpty { similar }.take(10)
                if (fresh.isNotEmpty()) {
                    val wasEnded = p.playbackState == Player.STATE_ENDED
                    p.addMediaItems(fresh.map { it.toMediaItem() })
                    if (wasEnded) {
                        p.seekToNextMediaItem()
                        p.prepare()
                        p.play()
                    }
                }
            } catch (_: Exception) {
                // sin conexión o YouTube no devolvió nada: se reintentará en la siguiente canción
            } finally {
                radioBusy = false
            }
        }
    }

    // ---------------------------------------------------------------- datos

    private fun favs() = Track.listFromJson(prefs.getString("favs", null))
    private fun recents() = Track.listFromJson(prefs.getString("recents", null))

    private fun addRecent(t: Track) {
        com.musicola.app.data.Discover.noteListen(prefs, t) // tus artistas más escuchados
        val list = listOf(t) + recents().filterNot { it.id == t.id }
        prefs.edit().putString("recents", Track.listToJson(list.take(MAX_RECENT))).apply()
    }

    private fun saveQueue(p: Player) {
        val queue = (0 until p.mediaItemCount).map { Track.fromMediaItem(p.getMediaItemAt(it)) }
        prefs.edit()
            .putString("queue", Track.listToJson(queue))
            .putInt("index", p.currentMediaItemIndex.coerceAtLeast(0))
            .apply()
    }

    /** Lista de pistas de una carpeta del catálogo ("favs", "recent" o "search:consulta"). */
    private fun listFor(parent: String): List<Track> = when {
        parent == FAVS -> favs()
        parent == RECENT -> recents()
        parent.startsWith(SEARCH_PREFIX) -> searchResults[parent.removePrefix(SEARCH_PREFIX)].orEmpty()
        parent.startsWith(PL_PREFIX) -> playlists().find { it.id == parent.removePrefix(PL_PREFIX) }?.tracks.orEmpty()
        parent.startsWith(YTPL_PREFIX) -> ytTracks[parent.removePrefix(YTPL_PREFIX)].orEmpty()
        else -> emptyList()
    }

    private fun playlists() = Playlist.listFromJson(prefs.getString("playlists", null))

    // ---- Inicio y Mixes de Android Auto ----
    private val ytTracks = ConcurrentHashMap<String, List<Track>>()
    private val ytTitles = ConcurrentHashMap<String, String>()
    @Volatile private var homeShelves: List<DirectYouTube.HomeShelf> = emptyList()
    @Volatile private var homeAt = 0L

    private suspend fun homeShelves(): List<DirectYouTube.HomeShelf> {
        if (homeShelves.isEmpty() || System.currentTimeMillis() - homeAt > 3_600_000) {
            val got = withContext(Dispatchers.IO) { runCatching { DirectYouTube.home() }.getOrDefault(emptyList()) }
            if (got.isNotEmpty()) { homeShelves = got; homeAt = System.currentTimeMillis() }
        }
        return homeShelves
    }

    private fun simpleItem(id: String, title: String, sub: String?, thumb: String?, playable: Boolean, type: Int) = MediaItem.Builder()
        .setMediaId(id)
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(title)
                .apply { if (sub != null) setArtist(sub) }
                .apply { if (!thumb.isNullOrBlank()) setArtworkUri(Uri.parse(thumb)) }
                .setIsBrowsable(!playable)
                .setIsPlayable(playable)
                .setMediaType(type)
                .build()
        )
        .build()

    private fun favRadioItem() = simpleItem(FAV_RADIO, "Radio de tus favoritas", "Canciones parecidas a las que te gustan",
        null, true, MediaMetadata.MEDIA_TYPE_RADIO_STATION)

    private fun ytFolder(l: DirectYouTube.YtList): MediaItem {
        ytTitles[l.id] = l.title
        return simpleItem(YTPL_PREFIX + l.id, l.title, l.author.ifBlank { null }, l.thumb, false, MediaMetadata.MEDIA_TYPE_PLAYLIST)
    }

    private fun mixByName(name: String, thumb: String?) = simpleItem(MIX_PREFIX + name, "Mix de $name", "Sus canciones",
        thumb, true, MediaMetadata.MEDIA_TYPE_PLAYLIST)

    private suspend fun homeChildren(): List<MediaItem> {
        val out = mutableListOf<MediaItem>()
        if (favs().isNotEmpty()) out += favRadioItem()
        out += folder(RECENT, "Recientes")
        homeShelves().forEach { sh -> sh.items.take(8).forEach { out += ytFolder(it) } }
        return out
    }

    private fun mixesChildren(): List<MediaItem> =
        com.musicola.app.data.Discover.topArtists(prefs, 12).map { a ->
            // Se busca al artista por detrás: al pulsar, su mix ya está en camino
            scope.launch { findArtist(a.name) }
            mixByName(a.name, a.thumb)
        }

    private suspend fun ytChildren(id: String): List<Track> {
        ytTracks[id]?.let { return it }
        val list = withContext(Dispatchers.IO) { runCatching { YouTube.playlist(id).tracks }.getOrDefault(emptyList()) }
        if (list.isNotEmpty()) ytTracks[id] = list
        // Primeros segundos de audio de las 3 primeras: al tocar, suenan al momento
        scope.launch(AudioCache.dispatcher) { list.take(3).forEach { runCatching { AudioCache.prefetchStart(it.id) } } }
        return list
    }

    private suspend fun favRadioQueue(): List<MediaItem> {
        val f = favs().randomOrNull() ?: return emptyList()
        prefs.edit().putBoolean("radio", true).apply() // y la radio sigue sola al acabar
        val more = runCatching { YouTube.radio(f.id) }.getOrDefault(emptyList()).filter { it.id != f.id }
        return (listOf(f) + more).map { it.toMediaItem() }
    }

    // Los elementos del catálogo usan IDs "carpeta|videoId" para saber de qué lista vienen
    private fun splitId(mediaId: String): Pair<String, String>? {
        val sep = mediaId.lastIndexOf('|')
        return if (sep < 0) null else mediaId.substring(0, sep) to mediaId.substring(sep + 1)
    }

    private fun folder(id: String, title: String) = MediaItem.Builder()
        .setMediaId(id)
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(title)
                .setIsBrowsable(true)
                .setIsPlayable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_FOLDER_MIXED)
                .build()
        )
        .build()

    private fun browseItem(parent: String, t: Track): MediaItem {
        val base = t.toMediaItem()
        return base.buildUpon()
            .setMediaId("$parent|${t.id}")
            .setMediaMetadata(
                base.mediaMetadata.buildUpon()
                    .setIsBrowsable(false)
                    .setIsPlayable(true)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
                    .build()
            )
            .build()
    }

    /** Convierte cualquier MediaItem recibido (de la app o de Android Auto) en uno reproducible. */
    private fun toPlayable(item: MediaItem): MediaItem {
        val split = splitId(item.mediaId)
        if (split != null) {
            val (parent, id) = split
            listFor(parent).firstOrNull { it.id == id }?.let { return it.toMediaItem() }
            return item.buildUpon().setMediaId(id).setUri("yt:$id").build()
        }
        return if (item.mediaMetadata.title != null) Track.fromMediaItem(item).toMediaItem()
        else item.buildUpon().setUri("yt:${item.mediaId}").build()
    }

    private fun <T> paginate(items: List<T>, page: Int, pageSize: Int): List<T> {
        if (pageSize <= 0 || pageSize == Int.MAX_VALUE) return if (page == 0) items else emptyList()
        val from = page.toLong() * pageSize
        if (from >= items.size) return emptyList()
        return items.subList(from.toInt(), minOf(items.size.toLong(), from + pageSize).toInt())
    }

    // ---------------------------------------------------------------- Android Auto / sesión

    private inner class LibraryCallback : MediaLibrarySession.Callback {

        override fun onGetLibraryRoot(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            params: LibraryParams?
        ): ListenableFuture<LibraryResult<MediaItem>> {
            val extras = Bundle().apply {
                putBoolean("android.media.browse.SEARCH_SUPPORTED", true) // botón de búsqueda en Auto
                putInt("android.media.browse.CONTENT_STYLE_BROWSABLE_HINT", 1) // carpetas como lista
                putInt("android.media.browse.CONTENT_STYLE_PLAYABLE_HINT", 1)  // canciones como lista
            }
            return Futures.immediateFuture(
                LibraryResult.ofItem(folder(ROOT, "Musicola"), LibraryParams.Builder().setExtras(extras).build())
            )
        }

        override fun onGetChildren(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            parentId: String,
            page: Int,
            pageSize: Int,
            params: LibraryParams?
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> {
            // Android Auto enseña como pestañas como mucho 4 carpetas: Inicio, Mixes, Favoritos y Listas
            // (Recientes va dentro de Inicio)
            when {
                parentId == HOME -> return scope.future {
                    LibraryResult.ofItemList(paginate(homeChildren(), page, pageSize), params)
                }
                parentId.startsWith(YTPL_PREFIX) -> return scope.future {
                    val list = ytChildren(parentId.removePrefix(YTPL_PREFIX))
                    LibraryResult.ofItemList(paginate(list.map { browseItem(parentId, it) }, page, pageSize), params)
                }
            }
            val items = when (parentId) {
                ROOT -> listOf(folder(HOME, "Inicio"), folder(MIXES, "Mixes"), folder(FAVS, "Favoritos"), folder(LISTS, "Listas"))
                MIXES -> mixesChildren()
                LISTS -> playlists().map { folder(PL_PREFIX + it.id, it.name) }
                else -> listFor(parentId).map { browseItem(parentId, it) }
            }
            return Futures.immediateFuture(LibraryResult.ofItemList(paginate(items, page, pageSize), params))
        }

        override fun onGetItem(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            mediaId: String
        ): ListenableFuture<LibraryResult<MediaItem>> {
            val item = when (mediaId) {
                ROOT -> folder(ROOT, "Musicola")
                FAVS -> folder(FAVS, "Favoritos")
                RECENT -> folder(RECENT, "Recientes")
                LISTS -> folder(LISTS, "Listas")
                HOME -> folder(HOME, "Inicio")
                MIXES -> folder(MIXES, "Mixes")
                FAV_RADIO -> favRadioItem()
                else -> if (mediaId.startsWith(MIX_PREFIX))
                    artists[mediaId.removePrefix(MIX_PREFIX).lowercase()]?.let { mixItem(mediaId.removePrefix(MIX_PREFIX), it) }
                        ?: mixByName(mediaId.removePrefix(MIX_PREFIX), null)
                else if (mediaId.startsWith(YTPL_PREFIX) && '|' !in mediaId)
                    simpleItem(mediaId, ytTitles[mediaId.removePrefix(YTPL_PREFIX)] ?: "Lista", null, null, false, MediaMetadata.MEDIA_TYPE_PLAYLIST)
                else if (mediaId.startsWith(PL_PREFIX) && '|' !in mediaId)
                    playlists().find { it.id == mediaId.removePrefix(PL_PREFIX) }?.let { folder(mediaId, it.name) }
                else splitId(mediaId)?.let { (parent, id) ->
                    listFor(parent).firstOrNull { it.id == id }?.let { browseItem(parent, it) }
                }
            }
            return Futures.immediateFuture(
                if (item != null) LibraryResult.ofItem(item, null)
                else LibraryResult.ofError(LibraryResult.RESULT_ERROR_BAD_VALUE)
            )
        }

        override fun onSearch(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            query: String,
            params: LibraryParams?
        ): ListenableFuture<LibraryResult<Void>> {
            scope.launch {
                val mixJob = async { findArtist(query) }
                val results = runCatching { YouTube.search(query, onlySongs = true) }.getOrDefault(emptyList())
                searchResults[query] = results
                val mix = mixJob.await()
                session.notifySearchResultChanged(browser, query, results.size + (if (mix != null) 1 else 0), params)
                // Android Auto: primeros segundos de audio de los 5 primeros y URL del resto
                launch(AudioCache.dispatcher) {
                    for (t in results.take(5)) AudioCache.prefetchStart(t.id)
                    for (t in results.drop(5)) if (!StreamResolver.isCached(t.id)) runCatching { StreamResolver.resolve(t.id) }
                }
            }
            return Futures.immediateFuture(LibraryResult.ofVoid())
        }

        override fun onGetSearchResult(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            query: String,
            page: Int,
            pageSize: Int,
            params: LibraryParams?
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> {
            val parent = SEARCH_PREFIX + query
            val artist = artists[query.lowercase()]
            val items = listOfNotNull(artist?.let { mixItem(query, it) }) + listFor(parent).map { browseItem(parent, it) }
            return Futures.immediateFuture(LibraryResult.ofItemList(paginate(items, page, pageSize), params))
        }

        override fun onAddMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>
        ): ListenableFuture<MutableList<MediaItem>> {
            val query = mediaItems.singleOrNull()?.requestMetadata?.searchQuery
            if (query != null) {
                return scope.future {
                    YouTube.search(query, onlySongs = true).map { it.toMediaItem() }.toMutableList()
                }
            }
            if (mediaItems.singleOrNull()?.mediaId == FAV_RADIO) {
                return scope.future { favRadioQueue().toMutableList() }
            }
            val mixId = mediaItems.singleOrNull()?.mediaId?.takeIf { it.startsWith(MIX_PREFIX) }
            if (mixId != null) {
                return scope.future { artistMixQueue(mixId.removePrefix(MIX_PREFIX)).orEmpty().toMutableList() }
            }
            return Futures.immediateFuture(mediaItems.map { toPlayable(it) }.toMutableList())
        }

        override fun onSetMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>,
            startIndex: Int,
            startPositionMs: Long
        ): ListenableFuture<MediaItemsWithStartPosition> {
            val single = mediaItems.singleOrNull()

            // "Ok Google, pon X en Musicola": busca y reproduce los resultados
            val query = single?.requestMetadata?.searchQuery
            if (query != null) {
                return scope.future {
                    // «Ok Google, pon Bad Bunny en Musicola»: si es un artista, suena su mix
                    val list = artistMixQueue(query) ?: runCatching { YouTube.search(query, onlySongs = true) }
                        .getOrDefault(emptyList()).map { it.toMediaItem() }
                    MediaItemsWithStartPosition(list, if (list.isEmpty()) C.INDEX_UNSET else 0, C.TIME_UNSET)
                }
            }

            // «Radio de tus favoritas» (Inicio de Android Auto)
            if (single?.mediaId == FAV_RADIO) {
                return scope.future {
                    val list = favRadioQueue()
                    MediaItemsWithStartPosition(list, if (list.isEmpty()) C.INDEX_UNSET else 0, C.TIME_UNSET)
                }
            }

            // «Mix de <artista>» pulsado en los resultados de búsqueda o en Mixes
            single?.mediaId?.takeIf { it.startsWith(MIX_PREFIX) }?.let { id ->
                return scope.future {
                    val list = artistMixQueue(id.removePrefix(MIX_PREFIX)).orEmpty()
                    MediaItemsWithStartPosition(list, if (list.isEmpty()) C.INDEX_UNSET else 0, C.TIME_UNSET)
                }
            }

            // Al tocar una canción de una lista en Auto, se carga la lista entera desde esa canción
            single?.let { splitId(it.mediaId) }?.let { (parent, id) ->
                val list = listFor(parent)
                val idx = list.indexOfFirst { it.id == id }
                if (idx >= 0) {
                    return Futures.immediateFuture(
                        MediaItemsWithStartPosition(list.map { it.toMediaItem() }, idx, C.TIME_UNSET)
                    )
                }
            }

            return Futures.immediateFuture(
                MediaItemsWithStartPosition(mediaItems.map { toPlayable(it) }, startIndex, startPositionMs)
            )
        }

        // Al pulsar "play" en Auto sin nada cargado, se recupera la última cola
        override fun onPlaybackResumption(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo
        ): ListenableFuture<MediaItemsWithStartPosition> {
            val queue = Track.listFromJson(prefs.getString("queue", null))
            if (queue.isEmpty()) {
                return Futures.immediateFailedFuture(UnsupportedOperationException("Cola vacía"))
            }
            val idx = prefs.getInt("index", 0).coerceIn(0, queue.lastIndex)
            return Futures.immediateFuture(
                MediaItemsWithStartPosition(queue.map { it.toMediaItem() }, idx, prefs.getLong("pos", 0L))
            )
        }
    }
}
