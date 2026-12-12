package com.musicola.app.ui

import android.app.Application
import android.content.Context
import android.net.ConnectivityManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import com.musicola.app.data.Playlist
import com.musicola.app.data.PlaylistLink
import com.musicola.app.data.Track
import com.musicola.app.data.YouTube
import com.musicola.app.playback.AudioCache
import com.musicola.app.playback.StreamResolver
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import com.musicola.app.data.DirectYouTube
import com.musicola.app.data.Discover
import kotlinx.coroutines.withTimeoutOrNull

class PlayerViewModel(app: Application) : AndroidViewModel(app) {

    private val prefs = app.getSharedPreferences("musicola", Context.MODE_PRIVATE)
    private var controller: MediaController? = null
    private var searchJob: Job? = null
    private var pendingShare: String? = null

    // ---- Estado observable por la UI ----
    var query by mutableStateOf("")
    var onlySongs by mutableStateOf(prefs.getBoolean("onlySongs", true))
        private set
    var results by mutableStateOf<List<Track>>(emptyList())
        private set
    /** Modo «Playlists»: se buscan listas de YouTube en vez de canciones. */
    var searchPlaylists by mutableStateOf(prefs.getBoolean("searchPlaylists", false))
        private set
    var ytLists by mutableStateOf<List<DirectYouTube.YtList>>(emptyList())
        private set
    var ytOpen by mutableStateOf<DirectYouTube.YtPlaylist?>(null)
        private set
    var ytLoading by mutableStateOf<String?>(null) // id de la lista que se está cargando
        private set
    var loading by mutableStateOf(false)
        private set
    var message by mutableStateOf<String?>(null)
        private set

    var queue by mutableStateOf<List<Track>>(emptyList())
        private set
    var currentIndex by mutableStateOf(-1)
        private set
    var isPlaying by mutableStateOf(false)
        private set
    var isBuffering by mutableStateOf(false)
        private set
    var shuffle by mutableStateOf(false)
        private set
    var repeatMode by mutableStateOf(Player.REPEAT_MODE_OFF)
        private set
    var position by mutableLongStateOf(0L)
        private set
    var duration by mutableLongStateOf(0L)
        private set

    var radio by mutableStateOf(prefs.getBoolean("radio", false))
        private set

    var favs by mutableStateOf(Track.listFromJson(prefs.getString("favs", null)))
        private set

    val current: Track? get() = queue.getOrNull(currentIndex)

    private val listener = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) = sync()
    }

    // ---- Conexión con el servicio ----
    fun attach(c: MediaController) {
        controller = c
        c.addListener(listener)
        if (c.mediaItemCount == 0) {
            // Restaura la última cola (sin reproducir automáticamente)
            val saved = Track.listFromJson(prefs.getString("queue", null))
            if (saved.isNotEmpty()) {
                val idx = prefs.getInt("index", 0).coerceIn(0, saved.lastIndex)
                c.setMediaItems(saved.map { it.toMediaItem() }, idx, prefs.getLong("pos", 0L))
                c.shuffleModeEnabled = prefs.getBoolean("shuffle", false)
                c.repeatMode = prefs.getInt("repeat", Player.REPEAT_MODE_OFF)
            }
        }
        sync()
        pendingShare?.let { pendingShare = null; openShared(it) }
    }

    fun detach() {
        controller?.let { savePosition(it); it.removeListener(listener) }
        controller = null
    }

    private fun sync() {
        val c = controller ?: return
        queue = (0 until c.mediaItemCount).map { Track.fromMediaItem(c.getMediaItemAt(it)) }
        currentIndex = if (c.mediaItemCount == 0) -1 else c.currentMediaItemIndex
        isPlaying = c.isPlaying
        isBuffering = c.playbackState == Player.STATE_BUFFERING
        shuffle = c.shuffleModeEnabled
        repeatMode = c.repeatMode
        tick()
        prefs.edit()
            .putString("queue", Track.listToJson(queue))
            .putInt("index", currentIndex.coerceAtLeast(0))
            .putBoolean("shuffle", shuffle)
            .putInt("repeat", repeatMode)
            .apply()
    }

    /** Lo llama la UI periódicamente para mover la barra de progreso. */
    fun tick() {
        val c = controller ?: return
        position = c.currentPosition.coerceAtLeast(0)
        duration = c.duration.takeIf { it > 0 } ?: ((current?.duration ?: 0L) * 1000L)
    }

    private fun savePosition(c: MediaController) {
        prefs.edit().putLong("pos", c.currentPosition.coerceAtLeast(0)).apply()
    }

    // ---- Búsqueda ----
    private var typingJob: Job? = null

    // ---- Mix de un artista ----
    // Si lo buscado es un artista, el primer resultado es «Mix de <artista>». Saber si es un
    // artista es una petición rápida que va a la vez que la búsqueda; sus canciones se cargan
    // por detrás en cuanto aparece la tarjeta, así al tocarla ya están.
    data class ArtistCard(val artist: DirectYouTube.Artist, val count: Int? = null)

    var artistCard by mutableStateOf<ArtistCard?>(null)
        private set
    private var artistQuery = ""
    private var mixTracks: kotlinx.coroutines.Deferred<List<Track>>? = null
    // El orden de la próxima vez que se pulse el mix: se decide ANTES y sus primeras canciones se
    // precargan, así al pulsar suena al instante (antes se barajaba al pulsar y la primera
    // canción nunca estaba precargada).
    private var mixOrder: List<Track>? = null

    private fun prepareMixOrder(a: DirectYouTube.Artist, tracks: List<Track>) {
        if (tracks.isEmpty() || artistCard?.artist?.id != a.id) return
        val order = tracks
        mixOrder = order
        order.take(2).forEach { prefetchOne(it) }
    }

    private fun showArtist(q: String, a: DirectYouTube.Artist?) {
        artistQuery = q
        if (a == null) { artistCard = null; mixTracks = null; mixOrder = null; return }
        if (artistCard?.artist?.id == a.id) return
        artistCard = ArtistCard(a)
        mixOrder = null
        val job = viewModelScope.async(Dispatchers.IO) { DirectYouTube.artistTracks(a) }
        mixTracks = job
        viewModelScope.launch {
            val list = runCatching { job.await() }.getOrNull() ?: return@launch
            if (artistCard?.artist?.id != a.id) return@launch
            artistCard = ArtistCard(a, list.size)
            prepareMixOrder(a, list)
        }
    }

    fun playArtistMix() {
        val card = artistCard ?: return
        val a = card.artist
        val ready = mixOrder
        if (ready != null) { startMix(a, ready); return }
        // Aún cargando (o falló): se avisa y se espera solo lo que falte
        message = "Preparando el mix de ${a.name}…"
        viewModelScope.launch {
            val list = runCatching {
                val job = mixTracks
                val got = if (job != null) job.await() else emptyList()
                got.ifEmpty { withContext(Dispatchers.IO) { DirectYouTube.artistTracks(a) } }
            }.getOrDefault(emptyList())
            if (list.isEmpty()) { message = "No se pudo preparar el mix de ${a.name}"; return@launch }
            mixTracks = CompletableDeferred(list)
            startMix(a, list)
        }
    }

    private fun startMix(a: DirectYouTube.Artist, order: List<Track>) {
        if (radio) toggleRadio() // el mix es solo del artista
        controller?.shuffleModeEnabled = false // y suena en orden
        playList(order, 0)
        message = "Mix de ${a.name}: ${order.size} canciones"
        // La próxima vez, igual de rápido (canciones ya cargadas: sin volver a YouTube)
        mixOrder = order
    }

    /** Búsqueda mientras escribes (como Spotify): se lanza al dejar de escribir 0,45 s. */
    fun onQueryChange(value: String) {
        query = value
        updateSuggestions()
        typingJob?.cancel()
        // Buscador vacío (o casi): el mix del artista buscado antes deja de mostrarse
        if (value.trim().length < 3) { artistCard = null; artistQuery = ""; return }
        typingJob = viewModelScope.launch {
            delay(450)
            search(typing = true)
        }
    }

    fun search(typing: Boolean = false) {
        val q = query.trim()
        if (q.isEmpty()) return
        if (PlaylistLink.isLink(q)) { // enlace de lista pegado en el buscador
            if (!typing) { query = ""; openShared(q) }
            return
        }
        ytListId(q)?.let { id -> // enlace de una playlist de YouTube
            if (!typing) { query = ""; openYtList(DirectYouTube.YtList(id, "", "", null, "")) }
            return
        }
        if (!typing) { Discover.rememberSearch(prefs, q); suggestions = emptyList() }
        if (searchPlaylists) { searchYtLists(q, typing); return }
        ytOpen = null
        if (!typing) typingJob?.cancel()
        searchJob?.cancel()
        if (!typing && !q.equals(artistQuery, ignoreCase = true)) artistCard = null
        searchJob = viewModelScope.launch {
            message = null
            // ¿Es un artista? A la vez que la búsqueda
            val artistJob = if (q.equals(artistQuery, ignoreCase = true)) null
                else async(Dispatchers.IO) { runCatching { DirectYouTube.findArtist(q) }.getOrNull() }
            if (!typing) results = emptyList() // al escribir, se mantienen los resultados hasta que llegan los nuevos
            loading = results.isEmpty()
            try {
                val found = YouTube.search(q, onlySongs)
                // La tarjeta del mix sale a la vez que los resultados (como mucho 1,2 s más)
                if (artistJob != null) {
                    val a = withTimeoutOrNull(1200) { artistJob.await() }
                    showArtist(q, a)
                    if (a == null) launch { artistJob.await()?.let { if (query.trim() == q) showArtist(q, it) } }
                }
                results = found
                if (results.isEmpty()) message = "Sin resultados."
                prefetchResults(results)
            } catch (e: Exception) {
                message = "Error al buscar: ${e.message ?: e.javaClass.simpleName}"
            } finally {
                loading = false
            }
        }
    }

    private var prefetchJob: Job? = null

    /** ¿Conexión sin límite de datos (Wi-Fi)? Con datos móviles se precarga menos audio. */
    private fun unmetered(): Boolean = runCatching {
        !getApplication<Application>().getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered
    }.getOrDefault(false)

    /**
     * Precarga, como Spotify:
     *  - primeros segundos de AUDIO en el móvil: de todos los resultados con Wi-Fi,
     *    de los 5 primeros con datos móviles (al pulsarlos suenan casi al instante);
     *  - del resto, solo la dirección del audio (apenas gasta datos).
     */
    private fun prefetchResults(list: List<Track>) {
        prefetchJob?.cancel() // una búsqueda nueva sustituye a la anterior
        prefetchJob = prefetchList(list)
    }

    /**
     * 1) La dirección del audio de TODAS, a la vez (lo que más tarda y apenas gasta datos): así
     *    cualquier resultado que toques ya sabe de dónde bajar.
     * 2) Después, el principio del audio en orden, de 3 en 3.
     * Mientras suena algo que acabas de tocar, esto espera (ver [holdBackground]).
     */
    private fun prefetchList(list: List<Track>): Job = viewModelScope.launch(resolveDispatcher) {
        list.filter { !StreamResolver.isCached(it.id) && !AudioCache.hasStart(it.id) }
            .map { t -> async { runCatching { StreamResolver.resolve(t.id) } } }
            .awaitAll()
        val withAudio = if (unmetered()) list.size else 8
        val pending = list.take(withAudio).filter { !AudioCache.hasStart(it.id) }
        for (group in pending.chunked(3)) {
            if (!isActive) break
            waitWhileHeld()
            group.map { t -> async(AudioCache.dispatcher) { AudioCache.prefetchStart(t.id) } }.awaitAll()
        }
    }

    // Lo que tocas va primero: las precargas de fondo se apartan unos segundos
    private val resolveDispatcher = Dispatchers.IO.limitedParallelism(8)
    @Volatile private var heldUntil = 0L
    private fun holdBackground(ms: Long = 4000) { heldUntil = System.currentTimeMillis() + ms }
    private suspend fun waitWhileHeld() { while (System.currentTimeMillis() < heldUntil) delay(150) }

    private var tabJob: Job? = null

    /** Al abrir Cola (1) o Favoritos (2), se preparan sus primeras canciones. */
    fun prefetchTab(tab: Int) {
        val list = when (tab) {
            1 -> queue.drop(currentIndex.coerceAtLeast(0)).take(15)
            2 -> favs.take(15)
            else -> return
        }
        tabJob?.cancel()
        tabJob = prefetchList(list)
    }

    /** Al tocar una canción (antes de levantar el dedo) se empieza a preparar, sin hacer cola. */
    fun prefetchOne(t: Track) {
        holdBackground()
        if (AudioCache.hasStart(t.id)) return
        viewModelScope.launch(Dispatchers.IO) { AudioCache.prefetchStart(t.id) }
    }

    fun chooseOnlySongs(value: Boolean) {
        val same = onlySongs == value && !searchPlaylists
        onlySongs = value
        searchPlaylists = false
        prefs.edit().putBoolean("onlySongs", value).putBoolean("searchPlaylists", false).apply()
        if (same) return
        ytOpen = null; ytLists = emptyList(); results = emptyList()
        if (query.isNotBlank()) search()
    }

    fun choosePlaylists() {
        if (searchPlaylists) return
        searchPlaylists = true
        prefs.edit().putBoolean("searchPlaylists", true).apply()
        ytOpen = null; results = emptyList(); artistCard = null
        if (query.isNotBlank()) search()
    }

    // ---- Playlists de YouTube ----
    private val ytCache = java.util.concurrent.ConcurrentHashMap<String, kotlinx.coroutines.Deferred<DirectYouTube.YtPlaylist>>()

    private fun ytListId(text: String): String? {
        if (Regex("[?&]v=[A-Za-z0-9_-]{11}").containsMatchIn(text) || text.contains("youtu.be/")) return null
        return Regex("[?&]list=([A-Za-z0-9_-]{10,64})").find(text)?.groupValues?.get(1)
    }

    private fun searchYtLists(q: String, typing: Boolean) {
        if (!typing) typingJob?.cancel()
        searchJob?.cancel()
        searchJob = viewModelScope.launch {
            message = null
            artistCard = null
            ytOpen = null
            if (!typing) ytLists = emptyList()
            loading = ytLists.isEmpty()
            try {
                ytLists = YouTube.searchPlaylists(q)
                if (ytLists.isEmpty()) message = "No se encontraron playlists."
            } catch (e: Exception) {
                message = "Error al buscar: ${e.message ?: e.javaClass.simpleName}"
            } finally {
                loading = false
            }
        }
    }

    /** Empieza a cargar la lista (al tocarla, antes de levantar el dedo). */
    fun preloadYtList(l: DirectYouTube.YtList): kotlinx.coroutines.Deferred<DirectYouTube.YtPlaylist> =
        ytCache.getOrPut(l.id) {
            viewModelScope.async(Dispatchers.IO) { YouTube.playlist(l.id) }
        }

    fun openYtList(l: DirectYouTube.YtList, play: Boolean = false) {
        if (ytLoading == l.id) return
        ytLoading = l.id
        viewModelScope.launch {
            try {
                val p = try { preloadYtList(l).await() } catch (e: Exception) { ytCache.remove(l.id); throw e }
                val list = p.copy(title = p.title.ifBlank { l.title }, author = p.author.ifBlank { l.author })
                if (list.tracks.isEmpty()) { ytCache.remove(l.id); message = "La lista está vacía o es privada"; return@launch }
                if (play) {
                    playList(list.tracks, 0)
                    message = "${list.title.ifBlank { "Playlist" }}: ${list.tracks.size} canciones"
                } else {
                    ytOpen = list
                    tabJob?.cancel(); tabJob = prefetchList(list.tracks.take(8))
                }
            } catch (e: Exception) {
                message = "No se pudo abrir la playlist: ${e.message ?: e.javaClass.simpleName}"
            } finally {
                ytLoading = null
            }
        }
    }

    /** ¿La lista abierta vino del Inicio? (al volver, se vuelve al Inicio) */
    var ytFromHome = false
        private set

    fun closeYtList() { ytOpen = null }

    /** Al cerrar una lista abierta desde el Inicio, true una vez (para volver a la pestaña Inicio). */
    fun consumeBackToHome(): Boolean = ytFromHome.also { ytFromHome = false }

    fun openYtFromHome(l: DirectYouTube.YtList) { ytFromHome = true; openYtList(l) }

    fun playYtList(start: Int = 0, shuffled: Boolean = false) {
        val l = ytOpen ?: return
        if (shuffled) playList(l.tracks.shuffled(), 0) else playList(l.tracks, start)
    }

    fun saveYtList(name: String) {
        val l = ytOpen ?: return
        val pl = Playlist(Playlist.newId(), name.trim().ifBlank { l.title.ifBlank { "Playlist de YouTube" } }, l.tracks)
        savePlaylists(playlists + pl)
        message = "Lista «${pl.name}» guardada"
    }

    // ---- Cola y reproducción ----
    private fun ensurePrepared(c: MediaController) {
        if (c.playbackState == Player.STATE_IDLE) c.prepare()
    }

    fun playNow(track: Track) {
        holdBackground()
        val c = controller ?: return
        val existing = queue.indexOfFirst { it.id == track.id }
        val target = if (existing >= 0) existing else {
            val at = if (c.mediaItemCount == 0) 0 else c.currentMediaItemIndex + 1
            c.addMediaItem(at, track.toMediaItem())
            at
        }
        c.seekTo(target, 0)
        ensurePrepared(c)
        c.play()
    }

    fun playList(tracks: List<Track>, start: Int) {
        holdBackground()
        val c = controller ?: return
        c.setMediaItems(tracks.map { it.toMediaItem() }, start, 0)
        c.prepare()
        c.play()
    }

    fun addToQueue(track: Track) {
        controller?.addMediaItem(track.toMediaItem())
        message = "Añadida a la cola"
    }

    fun playNext(track: Track) {
        val c = controller ?: return
        val at = if (c.mediaItemCount == 0) 0 else c.currentMediaItemIndex + 1
        c.addMediaItem(at, track.toMediaItem())
        message = "Sonará a continuación"
    }

    fun removeAt(i: Int) { controller?.removeMediaItem(i) }
    fun moveUp(i: Int) { if (i > 0) controller?.moveMediaItem(i, i - 1) }
    fun playAt(i: Int) {
        holdBackground()
        val c = controller ?: return
        c.seekTo(i, 0); ensurePrepared(c); c.play()
    }
    fun clearQueue() { controller?.clearMediaItems() }

    fun togglePlay() {
        val c = controller ?: return
        if (c.isPlaying) c.pause() else {
            if (c.playbackState == Player.STATE_ENDED) c.seekTo(0)
            ensurePrepared(c); c.play()
        }
    }
    fun next() { controller?.let { it.seekToNext(); ensurePrepared(it) } }
    fun previous() { controller?.let { it.seekToPrevious(); ensurePrepared(it) } }
    fun seekTo(ms: Long) { controller?.seekTo(ms); position = ms }
    fun toggleShuffle() { controller?.let { it.shuffleModeEnabled = !it.shuffleModeEnabled } }
    fun cycleRepeat() {
        controller?.let {
            it.repeatMode = when (it.repeatMode) {
                Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
                Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
                else -> Player.REPEAT_MODE_OFF
            }
        }
    }

    // ---- Modo radio ----
    fun toggleRadio() {
        radio = !radio
        prefs.edit().putBoolean("radio", radio).apply() // el servicio escucha este cambio
        message = if (radio) "📻 Radio activada: al acabar la cola sonarán canciones parecidas" else "Radio desactivada"
    }

    fun startRadio(track: Track) {
        radio = true
        prefs.edit().putBoolean("radio", true).apply()
        playList(listOf(track), 0) // el servicio rellena la cola con canciones parecidas
        message = "📻 Radio de «${track.title}»"
    }

    // ---- Inicio ----
    var homeShelves by mutableStateOf<List<DirectYouTube.HomeShelf>>(emptyList())
        private set
    var homeArtists by mutableStateOf<List<Discover.TopArtist>>(emptyList())
        private set
    var homeLoading by mutableStateOf(false)
        private set
    /** Foto y nombre de YouTube Music de cada artista (se recuerdan). */
    var artistInfo by mutableStateOf<Map<String, DirectYouTube.Artist>>(loadArtistInfo())
        private set
    private var homeAt = 0L

    private fun loadArtistInfo(): Map<String, DirectYouTube.Artist> = runCatching {
        val o = org.json.JSONObject(prefs.getString("artistInfo", null) ?: "{}")
        o.keys().asSequence().mapNotNull { k ->
            o.optJSONObject(k)?.let { a -> k to DirectYouTube.Artist(a.optString("id"), a.optString("name"), a.optString("thumb")) }
        }.toMap()
    }.getOrDefault(emptyMap())

    private fun saveArtistInfo() {
        val o = org.json.JSONObject()
        artistInfo.forEach { (k, a) -> o.put(k, org.json.JSONObject().put("id", a.id).put("name", a.name).put("thumb", a.thumb)) }
        prefs.edit().putString("artistInfo", o.toString()).apply()
    }

    /** Al abrir el Inicio: tus artistas (al momento) y los éxitos (una vez por hora). */
    fun refreshHome() {
        homeArtists = Discover.topArtists(prefs, 10)
            .distinctBy { artistInfo[it.name.lowercase()]?.id ?: it.name.lowercase() }.take(8)
        viewModelScope.launch {
            val missing = homeArtists.filter { it.name.lowercase() !in artistInfo && it.name.lowercase() !in noArtist }
            if (missing.isNotEmpty()) {
                val found = missing.map { a -> async(Dispatchers.IO) { a.name to runCatching { DirectYouTube.findArtist(a.name) }.getOrNull() } }.awaitAll()
                val m = artistInfo.toMutableMap()
                found.forEach { (name, a) -> if (a != null) m[name.lowercase()] = a else noArtist += name.lowercase() }
                artistInfo = m; saveArtistInfo()
                homeArtists = homeArtists.distinctBy { artistInfo[it.name.lowercase()]?.id ?: it.name.lowercase() }
            }
        }
        if (homeLoading || (homeShelves.isNotEmpty() && System.currentTimeMillis() - homeAt < 3_600_000)) return
        homeLoading = true
        viewModelScope.launch {
            val got = withContext(Dispatchers.IO) { runCatching { DirectYouTube.home() }.getOrDefault(emptyList()) }
            if (got.isNotEmpty()) { homeShelves = got; homeAt = System.currentTimeMillis() }
            homeLoading = false
            // Las primeras listas de cada estantería, preparadas por detrás: al pulsar, ya están
            got.flatMap { it.items.take(4) }.forEach { l -> preloadYtList(l); delay(150) }
        }
    }
    private val noArtist = mutableSetOf<String>()

    /** «Mix de <artista>» desde el Inicio. */
    fun playMixFor(name: String) {
        message = "Preparando el mix de $name…"
        viewModelScope.launch {
            val a = artistInfo[name.lowercase()]
                ?: withContext(Dispatchers.IO) { runCatching { DirectYouTube.findArtist(name) }.getOrNull() }
            if (a == null) { message = "No encuentro a $name en YouTube Music"; return@launch }
            val list = withContext(Dispatchers.IO) { runCatching { DirectYouTube.artistTracks(a) }.getOrDefault(emptyList()) }
            if (list.isEmpty()) { message = "No se pudo preparar el mix de ${a.name}"; return@launch }
            startMix(a, list)
        }
    }

    /** «Radio de tus favoritas»: empieza por una favorita al azar y sigue con parecidas. */
    fun favRadio() {
        val f = favs.randomOrNull() ?: return
        startRadio(f)
        message = "📻 Radio de tus favoritas"
    }

    // ---- Sugerencias del buscador ----
    /** Lo que se ve bajo el buscador: (texto, ¿es una búsqueda reciente?) */
    var suggestions by mutableStateOf<List<Pair<String, Boolean>>>(emptyList())
        private set
    private var suggestJob: Job? = null
    private val suggestCache = HashMap<String, List<String>>()

    fun updateSuggestions() {
        val q = query.trim().lowercase()
        suggestJob?.cancel()
        val recents = Discover.searches(prefs).filter { q.isEmpty() || it.lowercase().contains(q) }.take(if (q.isEmpty()) 8 else 3)
        fun show(remote: List<String>) {
            val rest = remote.filter { r -> recents.none { it.equals(r, ignoreCase = true) } }.take(8 - recents.size)
            suggestions = recents.map { it to true } + rest.map { it to false }
        }
        if (q.isEmpty() || q.startsWith("http")) { show(emptyList()); return }
        suggestCache[q]?.let { show(it); return }
        show(emptyList())
        suggestJob = viewModelScope.launch {
            delay(150)
            val list = withContext(Dispatchers.IO) { runCatching { DirectYouTube.suggest(q) }.getOrDefault(emptyList()) }
            suggestCache[q] = list
            if (query.trim().lowercase() == q) show(list)
        }
    }

    fun clearSuggestions() { suggestJob?.cancel(); suggestions = emptyList() }

    fun chooseSuggestion(text: String) {
        query = text
        suggestions = emptyList()
        search()
    }

    fun forgetSearch(text: String) {
        Discover.forgetSearch(prefs, text)
        updateSuggestions()
    }

    // ---- Listas de reproducción ----
    var playlists by mutableStateOf(Playlist.listFromJson(prefs.getString("playlists", null)))
        private set

    private fun savePlaylists(list: List<Playlist>) {
        playlists = list
        // El servicio (Android Auto) lee estas listas de aquí
        prefs.edit().putString("playlists", Playlist.listToJson(list)).apply()
    }

    private fun updatePlaylist(id: String, change: (Playlist) -> Playlist) {
        savePlaylists(playlists.map { if (it.id == id) change(it) else it })
    }

    fun createPlaylist(name: String, first: Track? = null): Playlist {
        val pl = Playlist(Playlist.newId(), name.trim().ifBlank { "Mi lista" }, listOfNotNull(first))
        savePlaylists(playlists + pl)
        message = if (first != null) "Añadida a «${pl.name}»" else "Lista «${pl.name}» creada"
        return pl
    }

    fun addToPlaylist(id: String, t: Track) {
        val pl = playlists.find { it.id == id } ?: return
        if (pl.tracks.any { it.id == t.id }) { message = "Ya está en «${pl.name}»"; return }
        updatePlaylist(id) { it.copy(tracks = it.tracks + t) }
        message = "Añadida a «${pl.name}»"
    }

    fun removeFromPlaylist(id: String, index: Int) =
        updatePlaylist(id) { pl -> pl.copy(tracks = pl.tracks.filterIndexed { i, _ -> i != index }) }

    fun movePlaylistTrackUp(id: String, index: Int) {
        if (index <= 0) return
        updatePlaylist(id) { pl ->
            val l = pl.tracks.toMutableList()
            l.add(index - 1, l.removeAt(index))
            pl.copy(tracks = l)
        }
    }

    fun renamePlaylist(id: String, name: String) {
        if (name.isNotBlank()) updatePlaylist(id) { it.copy(name = name.trim()) }
    }

    fun deletePlaylist(id: String) {
        val pl = playlists.find { it.id == id } ?: return
        savePlaylists(playlists.filterNot { it.id == id })
        message = "Lista «${pl.name}» eliminada"
    }

    fun playPlaylist(pl: Playlist, start: Int = 0, shuffled: Boolean = false) {
        if (pl.tracks.isEmpty()) { message = "La lista está vacía"; return }
        if (shuffled) playList(pl.tracks.shuffled(), 0) else playList(pl.tracks, start)
    }

    // ---- Favoritos ----
    fun isFav(id: String) = favs.any { it.id == id }
    fun toggleFav(track: Track) {
        favs = if (isFav(track.id)) favs.filterNot { it.id == track.id } else listOf(track) + favs
        prefs.edit().putString("favs", Track.listToJson(favs)).apply()
    }

    // ---- Compartir desde YouTube ----
    // ---- Listas compartidas (enlaces #list=…, compatibles con la web) ----
    var sharedPlaylist by mutableStateOf<Playlist?>(null)
        private set

    fun sharePlaylistLink(pl: Playlist): String = PlaylistLink.encode(pl)

    fun dismissSharedPlaylist() { sharedPlaylist = null }

    fun saveSharedPlaylist(): Playlist? {
        val shared = sharedPlaylist ?: return null
        sharedPlaylist = null
        val name = if (playlists.any { it.name == shared.name }) "${shared.name} (compartida)" else shared.name
        val pl = shared.copy(id = Playlist.newId(), name = name)
        savePlaylists(playlists + pl)
        message = "Lista «$name» guardada"
        return pl
    }

    fun playSharedPlaylist() {
        val shared = sharedPlaylist ?: return
        sharedPlaylist = null
        playPlaylist(shared)
    }

    fun openShared(text: String) {
        if (!PlaylistLink.isLink(text)) ytListId(text)?.let { id -> openYtList(DirectYouTube.YtList(id, "", "", null, "")); return }
        if (PlaylistLink.isLink(text)) {
            val pl = PlaylistLink.decode(text)
            when {
                pl == null -> message = "El enlace de la lista no es válido"
                pl.tracks.isEmpty() -> message = "La lista compartida está vacía"
                else -> { sharedPlaylist = pl; pl.tracks.take(3).forEach { prefetchOne(it) } }
            }
            return
        }
        if (controller == null) { pendingShare = text; return }
        val url = Regex("https?://\\S+").find(text)?.value ?: return
        viewModelScope.launch {
            message = "Cargando enlace…"
            try {
                val t = YouTube.trackFromUrl(url)
                if (t != null) { playNow(t); message = null } else message = "Enlace no reconocido"
            } catch (e: Exception) {
                message = "No se pudo abrir el enlace: ${e.message}"
            }
        }
    }

    fun consumeMessage() { message = null }
}
