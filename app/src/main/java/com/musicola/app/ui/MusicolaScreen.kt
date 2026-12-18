package com.musicola.app.ui

import android.os.SystemClock
import androidx.compose.material.icons.filled.Bedtime
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.runtime.mutableLongStateOf
import com.musicola.app.playback.SleepTimer
import kotlinx.coroutines.delay
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Context
import androidx.compose.foundation.layout.widthIn
import androidx.compose.ui.platform.LocalConfiguration
import android.content.res.Configuration
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.animation.core.tween
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.material.icons.filled.LibraryMusic
import androidx.compose.material.icons.filled.Home
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Badge
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBar
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.material.icons.filled.History
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.LazyRow
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material.icons.filled.Mic
import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PlaylistAdd
import androidx.compose.material.icons.filled.QueueMusic
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ScrollableTabRow
import com.musicola.app.data.Playlist
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.PressInteraction
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.FavoriteBorder
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.QueuePlayNext
import androidx.compose.material.icons.filled.Radio
import androidx.compose.material.icons.filled.Repeat
import androidx.compose.material.icons.filled.RepeatOne
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Shuffle
import androidx.compose.material.icons.filled.SkipNext
import androidx.compose.material.icons.filled.SkipPrevious
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.media3.common.Player
import coil.compose.AsyncImage
import androidx.compose.ui.graphics.Brush
import com.musicola.app.data.Track
import kotlinx.coroutines.delay

private val Accent = Color(0xFFFF4D6D)
private val Bg = Color(0xFF0F0F12)
private val Panel = Color(0xFF18181D)
private val Muted = Color(0xFF8B8B96)

private val Scheme = darkColorScheme(
    primary = Accent, onPrimary = Color.White, background = Bg, surface = Bg,
    surfaceVariant = Panel, onSurface = Color(0xFFECECF1), onSurfaceVariant = Muted,
)

@Composable
fun MusicolaScreen(vm: PlayerViewModel) {
    MaterialTheme(colorScheme = Scheme) {
        Surface(Modifier.fillMaxSize(), color = Bg) {
            var tab by rememberSaveable { mutableIntStateOf(0) }
            // Lista de «Tus listas» que se ha tocado en el Inicio (se abre en la pestaña Listas)
            var openListRequest by remember { mutableStateOf<String?>(null) }
            // Canción para la que se ha pedido "Añadir a una lista…"
            var addTarget by remember { mutableStateOf<Track?>(null) }
            // Reproductor a pantalla completa (se abre al tocar el mini reproductor)
            var showFull by rememberSaveable { mutableStateOf(false) }
            val onAddToList: (Track) -> Unit = { addTarget = it }

            // Barra de progreso: se refresca mientras suena
            LaunchedEffect(vm.isPlaying) {
                while (vm.isPlaying) { vm.tick(); delay(500) }
            }
            // Mensajes breves ("Añadida a la cola"…) que desaparecen solos
            LaunchedEffect(vm.message) {
                val m = vm.message
                if (m != null && !m.startsWith("Error") && !m.startsWith("No se pudo") && m != "Sin resultados.") {
                    delay(1800); if (vm.message == m) vm.consumeMessage()
                }
            }

            val imeOpen = WindowInsets.ime.getBottom(LocalDensity.current) > 0
            Column(Modifier.fillMaxSize().statusBarsPadding().imePadding()) {
                // El buscador solo se ve en «Buscar»; en las demás, el nombre de la app
                if (tab == 1) SearchBar(vm) { tab = 1 }
                else Text("Musicola", color = Accent, fontWeight = FontWeight.Bold, fontSize = 22.sp,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp))
                Box(Modifier.weight(1f)) {
                    when (tab) {
                        0 -> HomeTab(vm, goTo = { tab = it }, openList = { openListRequest = it; tab = 4 })
                        1 -> ResultsList(vm, onAddToList)
                        2 -> QueueList(vm, onAddToList)
                        3 -> FavsList(vm, onAddToList)
                        else -> PlaylistsTab(vm, onAddToList, openListRequest) { openListRequest = null }
                    }
                    vm.message?.let {
                        Text(
                            it, color = Color.White, fontSize = 13.sp,
                            modifier = Modifier.align(Alignment.BottomCenter).padding(12.dp)
                                .clip(RoundedCornerShape(20.dp)).background(Color(0xE6303038))
                                .padding(horizontal = 14.dp, vertical = 8.dp)
                        )
                    }
                }
                if (vm.current != null) MiniPlayer(vm, onAddToList, edge = imeOpen) { showFull = true }
                // Barra de menú (como Spotify); se esconde mientras se escribe
                if (!imeOpen) BottomMenu(tab, vm) { i -> tab = i; vm.prefetchTab(i - 1) }
            }
            AnimatedVisibility(
                visible = showFull && vm.current != null,
                enter = slideInVertically(tween(280)) { it },
                exit = slideOutVertically(tween(240)) { it },
            ) {
                FullPlayer(vm, onAddToList, onClose = { showFull = false },
                    onQueue = { showFull = false; tab = 2; vm.prefetchTab(1) })
            }
            addTarget?.let { t -> AddToPlaylistDialog(vm, t) { addTarget = null } }
            vm.sharedPlaylist?.let { pl -> SharedPlaylistDialog(vm, pl) { tab = 4 } }
            // Al abrir una playlist de YouTube (también desde un enlace compartido) se va a Resultados;
            // al cerrarla, si venía del Inicio, se vuelve al Inicio
            LaunchedEffect(vm.ytOpen) {
                if (vm.ytOpen != null) tab = 1 else if (vm.consumeBackToHome()) tab = 0
            }
        }
    }
}

@Composable
private fun SearchBar(vm: PlayerViewModel, onSearch: () -> Unit) {
    val focus = LocalFocusManager.current
    val context = LocalContext.current
    // Búsqueda por voz: el reconocedor de voz de Android (no hace falta pedir permiso de micrófono)
    val voice = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        val text = r.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()?.trim()
        if (r.resultCode == Activity.RESULT_OK && !text.isNullOrEmpty()) {
            vm.query = text
            focus.clearFocus(); onSearch(); vm.search()
        }
    }
    val listen = {
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "es-ES")
            putExtra(RecognizerIntent.EXTRA_PROMPT, if (vm.searchPlaylists) "Di qué playlist buscas" else "Di qué quieres escuchar")
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        }
        try { voice.launch(intent) } catch (_: ActivityNotFoundException) {
            android.widget.Toast.makeText(context, "Este móvil no tiene reconocimiento de voz", android.widget.Toast.LENGTH_SHORT).show()
        }
    }
    Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
        var focused by remember { mutableStateOf(false) }
        OutlinedTextField(
            value = vm.query,
            onValueChange = { vm.onQueryChange(it) },
            modifier = Modifier.fillMaxWidth().onFocusChanged {
                focused = it.isFocused
                if (it.isFocused) vm.updateSuggestions() else vm.clearSuggestions()
            },
            placeholder = { Text("Buscar canción, artista…") },
            leadingIcon = { Icon(Icons.Default.Search, null) },
            trailingIcon = {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (vm.query.isNotEmpty()) IconButton(onClick = { vm.onQueryChange("") }) {
                        Icon(Icons.Default.Clear, "Borrar")
                    }
                    IconButton(onClick = listen) { Icon(Icons.Default.Mic, "Buscar con la voz", tint = Accent) }
                }
            },
            singleLine = true,
            shape = RoundedCornerShape(28.dp),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = {
                focus.clearFocus(); onSearch(); vm.search()
            }),
            colors = OutlinedTextFieldDefaults.colors(
                unfocusedContainerColor = Panel, focusedContainerColor = Panel,
                unfocusedBorderColor = Color(0xFF2A2A31),
            ),
        )
        if (focused && vm.suggestions.isNotEmpty()) {
            Column(Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(14.dp)).background(Panel).padding(vertical = 4.dp)) {
                if (vm.query.isBlank()) Text("Búsquedas recientes", color = Muted, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 14.dp, vertical = 4.dp))
                vm.suggestions.forEach { (text, recent) ->
                    Row(
                        Modifier.fillMaxWidth().clickable { focus.clearFocus(); onSearch(); vm.chooseSuggestion(text) }
                            .padding(start = 14.dp, end = 4.dp, top = 2.dp, bottom = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(if (recent) Icons.Default.History else Icons.Default.Search, null, tint = Muted, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(10.dp))
                        Text(text, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(vertical = 8.dp))
                        if (recent) IconButton(onClick = { vm.forgetSearch(text) }, modifier = Modifier.size(32.dp)) {
                            Icon(Icons.Default.Close, "Quitar de recientes", tint = Muted, modifier = Modifier.size(16.dp))
                        }
                    }
                }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
            FilterChip(selected = vm.onlySongs && !vm.searchPlaylists, onClick = { vm.chooseOnlySongs(true) }, label = { Text("Canciones") })
            FilterChip(selected = !vm.onlySongs && !vm.searchPlaylists, onClick = { vm.chooseOnlySongs(false) }, label = { Text("Vídeos") })
            FilterChip(selected = vm.searchPlaylists, onClick = { vm.choosePlaylists() }, label = { Text("Playlists") })
        }
    }
}

@Composable
private fun ResultsList(vm: PlayerViewModel, onAddToList: (Track) -> Unit) {
    vm.ytOpen?.let { YtPlaylistDetail(vm, it, onAddToList); return }
    if (vm.searchPlaylists) { YtListsResults(vm); return }
    if (vm.loading) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = Accent) }
        return
    }
    if (vm.results.isEmpty()) {
        Hint("Busca algo para empezar 🎵")
        return
    }
    LazyColumn(contentPadding = PaddingValues(8.dp)) {
        vm.artistCard?.let { card -> item(key = "mix") { ArtistMixCard(card) { vm.playArtistMix() } } }
        itemsIndexed(vm.results, key = { i, t -> "r$i${t.id}" }) { _, t ->
            TrackRow(t, playing = vm.current?.id == t.id, onClick = { vm.playNow(t) }, onPress = { vm.prefetchOne(t) }) {
                FavAction(vm, t)
                TrackMenu(vm, t, onAddToList)
            }
        }
    }
}

/** Barra de menú de abajo: Inicio, Buscar, Cola, Favoritos y Listas. */
@Composable
private fun BottomMenu(tab: Int, vm: PlayerViewModel, onSelect: (Int) -> Unit) {
    val items = listOf(
        Triple("Inicio", Icons.Default.Home, null),
        Triple("Buscar", Icons.Default.Search, null),
        Triple("Cola", Icons.Default.QueueMusic, vm.queue.size.takeIf { it > 0 }),
        Triple("Favoritos", Icons.Default.Favorite, null),
        Triple("Listas", Icons.Default.LibraryMusic, vm.playlists.size.takeIf { it > 0 }),
    )
    NavigationBar(containerColor = Panel, tonalElevation = 0.dp) {
        items.forEachIndexed { i, (label, icon, count) ->
            NavigationBarItem(
                selected = tab == i,
                onClick = { onSelect(i) },
                icon = {
                    if (count != null) BadgedBox(badge = { Badge(containerColor = Accent, contentColor = Color.Black) { Text("$count") } }) { Icon(icon, label) }
                    else Icon(icon, label)
                },
                label = { Text(label, fontSize = 11.sp, maxLines = 1) },
                colors = NavigationBarItemDefaults.colors(
                    selectedIconColor = Accent, selectedTextColor = MaterialTheme.colorScheme.onSurface,
                    indicatorColor = Accent.copy(alpha = 0.15f), unselectedIconColor = Muted, unselectedTextColor = Muted,
                ),
            )
        }
    }
}

/** Inicio: seguir escuchando, radio de tus favoritas, tus mixes, éxitos y novedades, tus listas. */
@Composable
private fun HomeTab(vm: PlayerViewModel, goTo: (Int) -> Unit, openList: (String) -> Unit) {
    LaunchedEffect(Unit) { vm.refreshHome() }
    val cur = vm.current
    LazyColumn(contentPadding = PaddingValues(bottom = 16.dp)) {
        if (cur != null) item(key = "cont") {
            Text("SEGUIR ESCUCHANDO", color = Muted, fontSize = 12.sp, modifier = Modifier.padding(start = 16.dp, top = 12.dp))
            HomeCard(
                image = cur.thumb, icon = null, title = cur.title,
                sub = cur.artist + if (vm.queue.size > 1) " · ${vm.currentIndex + 1} de ${vm.queue.size} en la cola" else "",
                gradient = false, action = if (vm.isPlaying) Icons.Default.Pause else Icons.Default.PlayArrow,
                onAction = { vm.togglePlay() }, onClick = { goTo(2) },
            )
        }
        if (vm.favs.isNotEmpty()) item(key = "favradio") {
            HomeCard(image = null, icon = Icons.Default.Radio, title = "Radio de tus favoritas",
                sub = "Canciones parecidas a las que te gustan", gradient = true, action = Icons.Default.PlayArrow,
                onAction = { vm.favRadio() }, onClick = { vm.favRadio() })
        }
        if (vm.homeArtists.isNotEmpty()) item(key = "mixes") {
            HomeTitle("Tus mixes")
            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                items(vm.homeArtists, key = { "a" + it.name }) { a ->
                    val info = vm.artistInfo[a.name.lowercase()]
                    HomeTile(image = info?.thumb?.ifBlank { null } ?: a.thumb, round = true,
                        title = "Mix de ${info?.name ?: a.name}", sub = "Sus canciones") { vm.playMixFor(a.name) }
                }
            }
        }
        vm.homeShelves.forEachIndexed { si, sh ->
            item(key = "sh$si") {
                HomeTitle(sh.title.ifBlank { "Para ti" })
                LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    items(sh.items, key = { "s$si" + it.id }) { l ->
                        HomeTile(image = l.thumb, round = false, title = l.title, sub = l.author,
                            onPress = { vm.preloadYtList(l) }) { vm.openYtFromHome(l) }
                    }
                }
            }
        }
        if (vm.homeLoading && vm.homeShelves.isEmpty()) item(key = "loading") {
            Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = Accent, strokeWidth = 2.dp, modifier = Modifier.size(24.dp))
            }
        }
        if (vm.playlists.isNotEmpty()) item(key = "mine") {
            HomeTitle("Tus listas")
            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                items(vm.playlists, key = { "p" + it.id }) { p ->
                    HomeTile(image = p.tracks.firstOrNull()?.thumb, round = false, title = p.name,
                        sub = "${p.tracks.size} canciones") { openList(p.id) }
                }
            }
        }
        if (cur == null && vm.favs.isEmpty() && vm.homeArtists.isEmpty() && vm.homeShelves.isEmpty() && !vm.homeLoading) item(key = "empty") {
            Box(Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
                Text("Busca una canción o un artista para empezar 🎵\nLo que escuches irá llenando esta pantalla.", color = Muted)
            }
        }
    }
}

@Composable
private fun HomeTitle(text: String) {
    Text(text, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, modifier = Modifier.padding(start = 16.dp, top = 18.dp, bottom = 8.dp))
}

@Composable
private fun HomeCard(
    image: String?, icon: ImageVector?, title: String, sub: String, gradient: Boolean,
    action: ImageVector, onAction: () -> Unit, onClick: () -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp).clip(RoundedCornerShape(14.dp))
            .background(if (gradient) Brush.horizontalGradient(listOf(Accent.copy(alpha = 0.28f), Panel)) else Brush.horizontalGradient(listOf(Panel, Panel)))
            .clickable(onClick = onClick).padding(10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(56.dp).clip(RoundedCornerShape(8.dp)).background(Bg), contentAlignment = Alignment.Center) {
            if (image != null) AsyncImage(model = image, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            else if (icon != null) Icon(icon, null, tint = Accent, modifier = Modifier.size(28.dp))
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(sub, color = Muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Box(Modifier.size(44.dp).clip(CircleShape).background(Accent).clickable(onClick = onAction), contentAlignment = Alignment.Center) {
            Icon(action, null, tint = Color.Black)
        }
    }
}

@Composable
private fun HomeTile(image: String?, round: Boolean, title: String, sub: String, onPress: () -> Unit = {}, onClick: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val currentOnPress by rememberUpdatedState(onPress)
    LaunchedEffect(interaction) {
        interaction.interactions.collect { if (it is PressInteraction.Press) currentOnPress() }
    }
    Column(
        Modifier.width(132.dp).clip(RoundedCornerShape(10.dp))
            .clickable(interactionSource = interaction, indication = LocalIndication.current, onClick = onClick),
        horizontalAlignment = if (round) Alignment.CenterHorizontally else Alignment.Start,
    ) {
        val shape = if (round) CircleShape else RoundedCornerShape(10.dp)
        Box(Modifier.size(132.dp).clip(shape).background(Panel), contentAlignment = Alignment.Center) {
            if (!image.isNullOrBlank()) AsyncImage(model = image, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            else Icon(if (round) Icons.Default.Radio else Icons.Default.QueueMusic, null, tint = Muted, modifier = Modifier.size(40.dp))
        }
        Text(title, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 6.dp))
        if (sub.isNotBlank()) Text(sub, color = Muted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Resultados del modo «Playlists»: listas de YouTube. */
@Composable
private fun YtListsResults(vm: PlayerViewModel) {
    if (vm.loading) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = Accent) }
        return
    }
    if (vm.ytLists.isEmpty()) {
        Hint("Busca playlists de YouTube por nombre, artista o estilo 🎶")
        return
    }
    LazyColumn(contentPadding = PaddingValues(8.dp)) {
        itemsIndexed(vm.ytLists, key = { _, l -> "y${l.id}" }) { _, l ->
            val interaction = remember { MutableInteractionSource() }
            LaunchedEffect(interaction) {
                interaction.interactions.collect { if (it is PressInteraction.Press) vm.preloadYtList(l) }
            }
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                    .clickable(interactionSource = interaction, indication = LocalIndication.current) { vm.openYtList(l) }
                    .padding(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.size(width = 72.dp, height = 48.dp).clip(RoundedCornerShape(6.dp)).background(Panel), contentAlignment = Alignment.Center) {
                    if (l.thumb.isNotBlank()) AsyncImage(model = l.thumb, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                    else Icon(Icons.Default.QueueMusic, null, tint = Muted)
                }
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(l.title, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(listOfNotNull(l.author.takeIf { it.isNotBlank() }, l.count?.let { "$it vídeos" }).joinToString(" · "),
                        color = Muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                if (vm.ytLoading == l.id) CircularProgressIndicator(color = Accent, strokeWidth = 2.dp, modifier = Modifier.size(22.dp).padding(2.dp))
                else SmallAction(Icons.Default.PlayArrow, "Reproducir") { vm.openYtList(l, play = true) }
            }
        }
    }
}

/** Una playlist de YouTube abierta: sus canciones, con Reproducir, Aleatorio y Guardar. */
@Composable
private fun YtPlaylistDetail(vm: PlayerViewModel, l: com.musicola.app.data.DirectYouTube.YtPlaylist, onAddToList: (Track) -> Unit) {
    var saving by remember { mutableStateOf(false) }
    BackHandler { vm.closeYtList() }
    if (saving) NameDialog("Guardar en mis listas", l.title.ifBlank { "Playlist de YouTube" }.take(80), "Guardar", { saving = false }) {
        vm.saveYtList(it); saving = false
    }
    Column {
        Row(Modifier.fillMaxWidth().padding(start = 4.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { vm.closeYtList() }) { Icon(Icons.Default.ArrowBack, "Volver") }
            Column(Modifier.weight(1f)) {
                Text(l.title.ifBlank { "Playlist de YouTube" }, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(listOfNotNull(l.author.takeIf { it.isNotBlank() }, "${l.tracks.size} canciones").joinToString(" · "),
                    color = Muted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            SmallAction(Icons.Default.Shuffle, "Aleatorio") { vm.playYtList(shuffled = true) }
            SmallAction(Icons.Default.PlayArrow, "Reproducir todo") { vm.playYtList() }
            SmallAction(Icons.Default.PlaylistAdd, "Guardar en mis listas") { saving = true }
        }
        LazyColumn(contentPadding = PaddingValues(horizontal = 8.dp)) {
            itemsIndexed(l.tracks, key = { i, t -> "yt$i${t.id}" }) { i, t ->
                TrackRow(t, playing = vm.current?.id == t.id, onClick = { vm.playYtList(i) }, onPress = { vm.prefetchOne(t) }) {
                    FavAction(vm, t)
                    TrackMenu(vm, t, onAddToList)
                }
            }
        }
    }
}

/** «Mix de <artista>»: aparece encima de los resultados cuando lo buscado es un artista. */
@Composable
private fun ArtistMixCard(card: PlayerViewModel.ArtistCard, onPlay: () -> Unit) {
    val mix = card.artist
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(Brush.horizontalGradient(listOf(Accent.copy(alpha = 0.25f), Panel)))
            .clickable(onClick = onPlay).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(56.dp).clip(CircleShape).background(Bg), contentAlignment = Alignment.Center) {
            if (mix.thumb.isNotBlank()) AsyncImage(model = mix.thumb, contentDescription = null,
                contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            else Icon(Icons.Default.Radio, null, tint = Muted)
        }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text("Mix de ${mix.name}", fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(card.count?.let { "$it canciones" } ?: "Sus canciones", color = Muted, fontSize = 13.sp)
        }
        Box(Modifier.size(44.dp).clip(CircleShape).background(Accent), contentAlignment = Alignment.Center) {
            Icon(Icons.Default.PlayArrow, "Reproducir el mix", tint = Color.Black)
        }
    }
}

@Composable
private fun QueueList(vm: PlayerViewModel, onAddToList: (Track) -> Unit) {
    if (vm.queue.isEmpty()) { Hint("La cola está vacía"); return }
    Column {
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), horizontalArrangement = Arrangement.End) {
            TextButton(onClick = { vm.clearQueue() }) { Text("Vaciar cola", color = Muted) }
        }
        LazyColumn(contentPadding = PaddingValues(horizontal = 8.dp)) {
            itemsIndexed(vm.queue, key = { i, t -> "q$i${t.id}" }) { i, t ->
                TrackRow(t, playing = i == vm.currentIndex, onClick = { vm.playAt(i) }, onPress = { vm.prefetchOne(t) }) {
                    SmallAction(Icons.Default.KeyboardArrowUp, "Subir") { vm.moveUp(i) }
                    SmallAction(Icons.Default.Close, "Quitar") { vm.removeAt(i) }
                    TrackMenu(vm, t, onAddToList, inQueue = true)
                }
            }
        }
    }
}

@Composable
private fun FavsList(vm: PlayerViewModel, onAddToList: (Track) -> Unit) {
    if (vm.favs.isEmpty()) { Hint("Aún no tienes favoritos. Pulsa ♡ en cualquier canción."); return }
    Column {
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), horizontalArrangement = Arrangement.End) {
            TextButton(onClick = { vm.playList(vm.favs.shuffled(), 0) }) { Text("Aleatorio", color = Accent) }
            TextButton(onClick = { vm.playList(vm.favs, 0) }) { Text("Reproducir todo", color = Accent) }
        }
        LazyColumn(contentPadding = PaddingValues(horizontal = 8.dp)) {
            itemsIndexed(vm.favs, key = { _, t -> "f${t.id}" }) { i, t ->
                TrackRow(t, playing = vm.current?.id == t.id, onClick = { vm.playList(vm.favs, i) }, onPress = { vm.prefetchOne(t) }) {
                    FavAction(vm, t)
                    TrackMenu(vm, t, onAddToList)
                }
            }
        }
    }
}

@Composable
private fun TrackRow(
    t: Track,
    playing: Boolean,
    onClick: () -> Unit,
    onPress: () -> Unit = {},
    actions: @Composable () -> Unit,
) {
    // Al tocar (antes de levantar el dedo) se empieza a preparar la canción
    val interaction = remember { MutableInteractionSource() }
    val currentOnPress by rememberUpdatedState(onPress)
    LaunchedEffect(interaction) {
        interaction.interactions.collect { if (it is PressInteraction.Press) currentOnPress() }
    }
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
            .background(if (playing) Color(0xFF2A1820) else Color.Transparent)
            .clickable(interactionSource = interaction, indication = LocalIndication.current, onClick = onClick)
            .padding(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        AsyncImage(
            model = t.thumb, contentDescription = null, contentScale = ContentScale.Crop,
            modifier = Modifier.size(48.dp).clip(RoundedCornerShape(6.dp)).background(Panel),
        )
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(t.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                color = if (playing) Accent else MaterialTheme.colorScheme.onSurface)
            Text(
                listOfNotNull(t.artist.takeIf { it.isNotBlank() }, t.duration.takeIf { it > 0 }?.let { fmt(it * 1000) })
                    .joinToString(" · "),
                maxLines = 1, overflow = TextOverflow.Ellipsis, color = Muted, fontSize = 13.sp,
            )
        }
        actions()
    }
}

@Composable
private fun SmallAction(icon: ImageVector, desc: String, onClick: () -> Unit) {
    IconButton(onClick = onClick, modifier = Modifier.size(36.dp)) {
        Icon(icon, desc, tint = Muted, modifier = Modifier.size(21.dp))
    }
}

@Composable
private fun FavAction(vm: PlayerViewModel, t: Track) {
    val fav = vm.isFav(t.id)
    IconButton(onClick = { vm.toggleFav(t) }, modifier = Modifier.size(36.dp)) {
        Icon(if (fav) Icons.Default.Favorite else Icons.Default.FavoriteBorder, "Favorito",
            tint = if (fav) Accent else Muted, modifier = Modifier.size(22.dp))
    }
}

@Composable
private fun Hint(text: String) {
    Box(Modifier.fillMaxSize().padding(32.dp), contentAlignment = Alignment.Center) {
        Text(text, color = Muted)
    }
}

@Composable
private fun MiniPlayer(vm: PlayerViewModel, onAddToList: (Track) -> Unit, edge: Boolean = false, onOpen: () -> Unit) {
    val t = vm.current ?: return
    var dragX by remember { mutableFloatStateOf(0f) }
    Box(
        // Con la barra de menú debajo, el margen del sistema lo pone la barra
        Modifier.fillMaxWidth().background(Bg).then(if (edge) Modifier.navigationBarsPadding() else Modifier)
            .padding(start = 8.dp, end = 8.dp, top = 6.dp, bottom = 2.dp)
    ) {
        Box(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Panel)
                .clickable(onClick = onOpen)
                // Deslizar a los lados cambia de canción; hacia arriba abre el reproductor
                .pointerInput(t.id) {
                    detectDragGestures(
                        onDragStart = { dragX = 0f },
                        onDrag = { change, amount -> change.consume(); dragX += amount.x; if (amount.y < -18) onOpen() },
                        onDragEnd = {
                            if (dragX < -120) vm.next() else if (dragX > 120) vm.previous()
                            dragX = 0f
                        },
                    )
                }
        ) {
            Row(Modifier.padding(start = 6.dp, top = 6.dp, bottom = 8.dp, end = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                AsyncImage(
                    model = t.thumb, contentDescription = null, contentScale = ContentScale.Crop,
                    modifier = Modifier.size(42.dp).clip(RoundedCornerShape(6.dp)),
                )
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(t.title, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(t.artist, color = Muted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                // Añadir a una lista, al lado del corazón
                IconButton(onClick = { onAddToList(t) }, modifier = Modifier.size(40.dp)) {
                    Icon(Icons.Default.PlaylistAdd, "Añadir a una lista", tint = Muted, modifier = Modifier.size(22.dp))
                }
                FavAction(vm, t)
                Box(Modifier.size(44.dp).clip(CircleShape).clickable { vm.togglePlay() }, contentAlignment = Alignment.Center) {
                    if (vm.isBuffering && !vm.isPlaying) CircularProgressIndicator(color = Color.White, strokeWidth = 2.dp, modifier = Modifier.size(22.dp))
                    else Icon(if (vm.isPlaying) Icons.Default.Pause else Icons.Default.PlayArrow, "Reproducir / pausa", modifier = Modifier.size(30.dp))
                }
            }
            // Progreso fino, abajo
            val frac = if (vm.duration > 0) (vm.position.toFloat() / vm.duration).coerceIn(0f, 1f) else 0f
            Box(Modifier.align(Alignment.BottomStart).padding(horizontal = 8.dp).fillMaxWidth().height(2.dp)
                .clip(RoundedCornerShape(1.dp)).background(Color.White.copy(alpha = 0.12f))) {
                Box(Modifier.fillMaxWidth(frac).fillMaxHeight().background(Color.White))
            }
        }
    }
}

/** Reproductor a pantalla completa, como el de Spotify. */
/** Botón del temporizador de suspensión con su menú de opciones */
@Composable
private fun SleepAction() {
    var open by remember { mutableStateOf(false) }
    // Refresca la cuenta atrás cada segundo mientras está activa
    var now by remember { mutableLongStateOf(0L) }
    LaunchedEffect(SleepTimer.endsAt) {
        while (SleepTimer.endsAt > 0) { now = SystemClock.elapsedRealtime(); delay(1000) }
    }
    val left = if (SleepTimer.endsAt > 0) (SleepTimer.endsAt - (if (now == 0L) SystemClock.elapsedRealtime() else now)).coerceAtLeast(0) else 0L
    Box {
        Column(horizontalAlignment = Alignment.CenterHorizontally,
            modifier = Modifier.clip(CircleShape).clickable { open = true }.padding(horizontal = 6.dp, vertical = 4.dp)) {
            Icon(Icons.Default.Bedtime, "Temporizador de suspensión", tint = if (SleepTimer.active) Accent else Muted)
            if (SleepTimer.endsAt > 0) Text(fmt(left), color = Accent, fontSize = 10.sp, maxLines = 1)
            else if (SleepTimer.atEndOfTrack) Text("fin", color = Accent, fontSize = 10.sp, maxLines = 1)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }, containerColor = Panel) {
            Text("Temporizador de suspensión", color = Muted, fontSize = 12.sp,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
            listOf(5 to "5 minutos", 15 to "15 minutos", 30 to "30 minutos", 60 to "1 hora").forEach { (m, label) ->
                DropdownMenuItem(text = { Text(label) }, onClick = { SleepTimer.start(m); open = false })
            }
            DropdownMenuItem(text = { Text("Fin del episodio") }, onClick = { SleepTimer.startEndOfTrack(); open = false })
            if (SleepTimer.active) {
                DropdownMenuItem(text = { Text("Desactivar", color = Accent) }, onClick = { SleepTimer.cancel(); open = false })
            }
        }
    }
}

@Composable
private fun FullPlayer(vm: PlayerViewModel, onAddToList: (Track) -> Unit, onClose: () -> Unit, onQueue: () -> Unit) {
    val t = vm.current ?: return
    val context = LocalContext.current
    var dragging by remember { mutableStateOf(false) }
    var dragValue by remember { mutableFloatStateOf(0f) }
    var pullDown by remember { mutableFloatStateOf(0f) }
    BackHandler(onBack = onClose)

    Box(
        Modifier.fillMaxSize()
            .graphicsLayer { translationY = pullDown }
            .background(Brush.verticalGradient(0f to Color(0xFF3A1D2A), 0.7f to Bg))
            // Deslizar hacia abajo lo cierra
            .pointerInput(Unit) {
                detectVerticalDragGestures(
                    onDragEnd = { if (pullDown > 220f) onClose(); pullDown = 0f },
                    onDragCancel = { pullDown = 0f },
                ) { change, amount -> change.consume(); pullDown = (pullDown + amount).coerceAtLeast(0f) }
            }
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { }
    ) {
        Column(
            Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 24.dp, vertical = 8.dp)
        ) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onClose) { Icon(Icons.Default.KeyboardArrowDown, "Cerrar", Modifier.size(32.dp)) }
                Text("SONANDO AHORA", color = Muted, fontSize = 12.sp, letterSpacing = 1.sp,
                    textAlign = TextAlign.Center, maxLines = 1, modifier = Modifier.weight(1f))
                IconButton(onClick = onQueue) { Icon(Icons.Default.QueueMusic, "Ver la cola", tint = Muted) }
            }
            val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
            val art: @Composable (Modifier) -> Unit = { m ->
                AsyncImage(
                    model = t.thumb, contentDescription = null, contentScale = ContentScale.Crop,
                    modifier = m.aspectRatio(1f).clip(RoundedCornerShape(10.dp)).background(Panel),
                )
            }
            val info: @Composable () -> Unit = {
                Column {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(t.title, fontWeight = FontWeight.Bold, fontSize = 22.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(t.artist, color = Muted, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        // Temporizador de suspensión, a la izquierda de compartir
                        SleepAction()
                        // Compartir, al lado del corazón
                        IconButton(onClick = { shareTrack(context, t) }) { Icon(Icons.Default.Share, "Compartir canción", tint = Muted) }
                        FavAction(vm, t)
                    }
                    Spacer(Modifier.height(12.dp))
                    val dur = vm.duration.coerceAtLeast(1L)
                    Slider(
                        value = if (dragging) dragValue else (vm.position.toFloat() / dur).coerceIn(0f, 1f),
                        onValueChange = { dragging = true; dragValue = it },
                        onValueChangeFinished = { vm.seekTo((dragValue * dur).toLong()); dragging = false },
                        colors = SliderDefaults.colors(thumbColor = Color.White, activeTrackColor = Color.White,
                            inactiveTrackColor = Color.White.copy(alpha = 0.2f)),
                        modifier = Modifier.height(28.dp),
                    )
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(fmt(if (dragging) (dragValue * dur).toLong() else vm.position), color = Muted, fontSize = 12.sp)
                        Text(fmt(vm.duration), color = Muted, fontSize = 12.sp)
                    }
                    Spacer(Modifier.height(8.dp))
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = vm::toggleShuffle) {
                            Icon(Icons.Default.Shuffle, "Aleatorio", tint = if (vm.shuffle) Accent else Muted)
                        }
                        IconButton(onClick = vm::previous, modifier = Modifier.size(56.dp)) { Icon(Icons.Default.SkipPrevious, "Anterior", Modifier.size(40.dp)) }
                        Box(
                            Modifier.size(68.dp).clip(CircleShape).background(Color.White).clickable { vm.togglePlay() },
                            contentAlignment = Alignment.Center,
                        ) {
                            if (vm.isBuffering && !vm.isPlaying) CircularProgressIndicator(color = Bg, strokeWidth = 2.dp, modifier = Modifier.size(28.dp))
                            else Icon(if (vm.isPlaying) Icons.Default.Pause else Icons.Default.PlayArrow, "Reproducir", tint = Bg, modifier = Modifier.size(38.dp))
                        }
                        IconButton(onClick = vm::next, modifier = Modifier.size(56.dp)) { Icon(Icons.Default.SkipNext, "Siguiente", Modifier.size(40.dp)) }
                        IconButton(onClick = vm::cycleRepeat) {
                            Icon(
                                if (vm.repeatMode == Player.REPEAT_MODE_ONE) Icons.Default.RepeatOne else Icons.Default.Repeat,
                                "Repetir", tint = if (vm.repeatMode != Player.REPEAT_MODE_OFF) Accent else Muted,
                            )
                        }
                        IconButton(onClick = vm::toggleRadio) {
                            Icon(Icons.Default.Radio, "Modo radio", tint = if (vm.radio) Accent else Muted)
                        }
                    }
                }
            }
            if (landscape) {
                // Horizontal (tablet, móvil girado): portada a la izquierda, controles a la derecha
                Row(
                    Modifier.weight(1f).fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(40.dp, Alignment.CenterHorizontally),
                ) {
                    Box(Modifier.fillMaxHeight().padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
                        art(Modifier.fillMaxHeight())
                    }
                    Box(Modifier.widthIn(min = 280.dp, max = 460.dp).weight(1f, fill = false)) { info() }
                }
            } else {
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    art(Modifier.fillMaxWidth())
                }
                info()
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

/** Menú ⋮ de cada canción con todas las acciones (así las filas no se llenan de botones). */
@Composable
private fun TrackMenu(vm: PlayerViewModel, t: Track, onAddToList: (Track) -> Unit, inQueue: Boolean = false) {
    val context = LocalContext.current
    var open by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { open = true }, modifier = Modifier.size(36.dp)) {
            Icon(Icons.Default.MoreVert, "Más opciones", tint = Muted, modifier = Modifier.size(21.dp))
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            val entries = buildList<Triple<String, ImageVector, () -> Unit>> {
                add(Triple("Iniciar radio", Icons.Default.Radio) { vm.startRadio(t) })
                if (!inQueue) {
                    add(Triple("Reproducir después", Icons.Default.QueuePlayNext) { vm.playNext(t) })
                    add(Triple("Añadir a la cola", Icons.Default.Add) { vm.addToQueue(t) })
                }
                add(Triple("Añadir a una lista…", Icons.Default.PlaylistAdd) { onAddToList(t) })
                add(Triple("Compartir", Icons.Default.Share) { shareTrack(context, t) })
            }
            entries.forEach { (label, icon, action) ->
                DropdownMenuItem(
                    text = { Text(label) },
                    leadingIcon = { Icon(icon, null, tint = Muted) },
                    onClick = { open = false; action() },
                )
            }
        }
    }
}

/** Diálogo para escribir un nombre (nueva lista o renombrar). */
@Composable
private fun NameDialog(title: String, initial: String, confirm: String, onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    var name by remember { mutableStateOf(initial) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Panel,
        title = { Text(title) },
        text = {
            OutlinedTextField(
                value = name, onValueChange = { name = it }, singleLine = true,
                placeholder = { Text("Nombre de la lista") },
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { if (name.isNotBlank()) onConfirm(name) }),
            )
        },
        confirmButton = {
            TextButton(onClick = { onConfirm(name) }, enabled = name.isNotBlank()) { Text(confirm, color = Accent) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar", color = Muted) } },
    )
}

/** "Añadir a una lista…": elegir una lista existente o crear una nueva con la canción. */
@Composable
private fun AddToPlaylistDialog(vm: PlayerViewModel, t: Track, onDismiss: () -> Unit) {
    var creating by remember { mutableStateOf(vm.playlists.isEmpty()) }
    if (creating) {
        NameDialog("Nueva lista", "", "Crear y añadir", onDismiss) { vm.createPlaylist(it, t); onDismiss() }
        return
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Panel,
        title = { Text("Añadir a una lista") },
        text = {
            LazyColumn(Modifier.height(320.dp)) {
                item {
                    Row(
                        Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable { creating = true }.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(Icons.Default.Add, null, tint = Accent)
                        Spacer(Modifier.width(12.dp))
                        Text("Nueva lista…", color = Accent)
                    }
                }
                itemsIndexed(vm.playlists, key = { _, pl -> pl.id }) { _, pl ->
                    Row(
                        Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp))
                            .clickable { vm.addToPlaylist(pl.id, t); onDismiss() }.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(Icons.Default.QueueMusic, null, tint = Muted)
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(pl.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text("${pl.tracks.size} canciones", color = Muted, fontSize = 12.sp)
                        }
                        if (pl.tracks.any { it.id == t.id }) Icon(Icons.Default.Check, "Ya está", tint = Accent)
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Cerrar", color = Muted) } },
    )
}

/** Pestaña "Listas": índice de listas o detalle de una lista. */
@Composable
private fun PlaylistsTab(vm: PlayerViewModel, onAddToList: (Track) -> Unit, request: String? = null, onRequestUsed: () -> Unit = {}) {
    var openId by rememberSaveable { mutableStateOf<String?>(null) }
    LaunchedEffect(request) { if (request != null) { openId = request; onRequestUsed() } }
    var creating by remember { mutableStateOf(false) }
    val pl = vm.playlists.find { it.id == openId }

    if (creating) {
        NameDialog("Nueva lista", "", "Crear", { creating = false }) { name ->
            openId = vm.createPlaylist(name).id; creating = false
        }
    }
    if (pl != null) {
        PlaylistDetail(vm, pl, onBack = { openId = null }, onAddToList)
        return
    }
    Column {
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), horizontalArrangement = Arrangement.End) {
            TextButton(onClick = { creating = true }) {
                Icon(Icons.Default.Add, null, tint = Accent); Spacer(Modifier.width(4.dp)); Text("Nueva lista", color = Accent)
            }
        }
        if (vm.playlists.isEmpty()) {
            Hint("Aún no tienes listas. Crea una aquí o usa ⋮ → «Añadir a una lista…» en cualquier canción.")
            return
        }
        LazyColumn(contentPadding = PaddingValues(horizontal = 8.dp)) {
            itemsIndexed(vm.playlists, key = { _, p -> p.id }) { _, p ->
                Row(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable { openId = p.id }.padding(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(Modifier.size(48.dp).clip(RoundedCornerShape(6.dp)).background(Panel), contentAlignment = Alignment.Center) {
                        val cover = p.tracks.firstOrNull()?.thumb
                        if (cover != null) AsyncImage(model = cover, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                        else Icon(Icons.Default.QueueMusic, null, tint = Muted)
                    }
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(p.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text("${p.tracks.size} canciones", color = Muted, fontSize = 13.sp)
                    }
                    SmallAction(Icons.Default.PlayArrow, "Reproducir") { vm.playPlaylist(p) }
                }
            }
        }
    }
}

@Composable
private fun PlaylistDetail(vm: PlayerViewModel, pl: Playlist, onBack: () -> Unit, onAddToList: (Track) -> Unit) {
    var renaming by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    val context = LocalContext.current
    BackHandler(onBack = onBack)

    if (renaming) NameDialog("Renombrar lista", pl.name, "Guardar", { renaming = false }) { vm.renamePlaylist(pl.id, it); renaming = false }
    if (confirmDelete) AlertDialog(
        onDismissRequest = { confirmDelete = false },
        containerColor = Panel,
        title = { Text("¿Eliminar «${pl.name}»?") },
        text = { Text("Se borra la lista, no las canciones de tus favoritos.", color = Muted) },
        confirmButton = { TextButton(onClick = { confirmDelete = false; vm.deletePlaylist(pl.id); onBack() }) { Text("Eliminar", color = Accent) } },
        dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancelar", color = Muted) } },
    )

    Column {
        Row(Modifier.fillMaxWidth().padding(start = 4.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Volver") }
            Column(Modifier.weight(1f)) {
                Text(pl.name, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text("${pl.tracks.size} canciones", color = Muted, fontSize = 12.sp)
            }
            SmallAction(Icons.Default.Shuffle, "Aleatorio") { vm.playPlaylist(pl, shuffled = true) }
            SmallAction(Icons.Default.PlayArrow, "Reproducir todo") { vm.playPlaylist(pl) }
            SmallAction(Icons.Default.Share, "Compartir lista") { sharePlaylist(context, vm, pl) }
            Box {
                SmallAction(Icons.Default.MoreVert, "Opciones de la lista") { menu = true }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Renombrar") }, leadingIcon = { Icon(Icons.Default.Edit, null, tint = Muted) },
                        onClick = { menu = false; renaming = true })
                    DropdownMenuItem(text = { Text("Eliminar lista") }, leadingIcon = { Icon(Icons.Default.Delete, null, tint = Muted) },
                        onClick = { menu = false; confirmDelete = true })
                }
            }
        }
        if (pl.tracks.isEmpty()) {
            Hint("Lista vacía. Añade canciones con ⋮ → «Añadir a una lista…».")
            return
        }
        LazyColumn(contentPadding = PaddingValues(horizontal = 8.dp)) {
            itemsIndexed(pl.tracks, key = { i, t -> "pl$i${t.id}" }) { i, t ->
                TrackRow(t, playing = vm.current?.id == t.id, onClick = { vm.playPlaylist(pl, i) }, onPress = { vm.prefetchOne(t) }) {
                    SmallAction(Icons.Default.KeyboardArrowUp, "Subir") { vm.movePlaylistTrackUp(pl.id, i) }
                    SmallAction(Icons.Default.Close, "Quitar de la lista") { vm.removeFromPlaylist(pl.id, i) }
                    TrackMenu(vm, t, onAddToList)
                }
            }
        }
    }
}

/** Comparte una lista como enlace (el mismo formato que la web: se abre en la web o en el APK). */
private fun sharePlaylist(context: Context, vm: PlayerViewModel, pl: Playlist) {
    if (pl.tracks.isEmpty()) return
    val n = pl.tracks.size
    val text = "Lista «${pl.name}» · $n ${if (n == 1) "canción" else "canciones"}\n${vm.sharePlaylistLink(pl)}"
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_SUBJECT, pl.name)
        putExtra(Intent.EXTRA_TEXT, text)
    }
    context.startActivity(Intent.createChooser(send, "Compartir lista"))
}

/** Ventana al abrir un enlace de lista compartida: reproducir o guardar. */
@Composable
private fun SharedPlaylistDialog(vm: PlayerViewModel, pl: Playlist, onSaved: () -> Unit) {
    val n = pl.tracks.size
    AlertDialog(
        onDismissRequest = { vm.dismissSharedPlaylist() },
        containerColor = Panel,
        title = { Text("Lista compartida") },
        text = {
            Column {
                Text("«${pl.name}» · $n ${if (n == 1) "canción" else "canciones"}", color = Muted, fontSize = 13.sp,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.height(8.dp))
                pl.tracks.take(5).forEach { t ->
                    Column(Modifier.padding(vertical = 5.dp)) {
                        Text(t.title, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(t.artist, color = Muted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                if (n > 5) Text("y ${n - 5} más…", color = Muted, fontSize = 12.sp, modifier = Modifier.padding(top = 4.dp))
            }
        },
        confirmButton = {
            TextButton(onClick = { vm.saveSharedPlaylist(); onSaved() }) { Text("Guardar lista", color = Accent) }
        },
        dismissButton = {
            Row {
                TextButton(onClick = { vm.dismissSharedPlaylist() }) { Text("Cerrar", color = Muted) }
                TextButton(onClick = { vm.playSharedPlaylist() }) { Text("Reproducir") }
            }
        },
    )
}

/**
 * Abre el menú de compartir de Android con la canción. Se comparte el enlace de YouTube,
 * que funciona para cualquiera; quien tenga Musicola puede abrirlo con "Compartir → Musicola".
 */
private fun shareTrack(context: Context, t: Track) {
    val text = buildString {
        append(t.title)
        if (t.artist.isNotBlank()) append(" – ").append(t.artist)
        append("\nhttps://youtu.be/").append(t.id)
    }
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_SUBJECT, t.title)
        putExtra(Intent.EXTRA_TEXT, text)
    }
    context.startActivity(Intent.createChooser(send, "Compartir canción").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

private fun fmt(ms: Long): String {
    val s = (ms / 1000).coerceAtLeast(0)
    val h = s / 3600; val m = (s % 3600) / 60; val sec = s % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, sec) else "%d:%02d".format(m, sec)
}
