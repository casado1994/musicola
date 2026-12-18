package com.musicola.app.playback

import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer

/**
 * Temporizador de suspensión. Vive junto al reproductor del servicio, así que sigue contando
 * aunque se cierre la pantalla de la app. Al terminar, pausa la música.
 */
object SleepTimer {
    private val handler = Handler(Looper.getMainLooper())
    private var player: ExoPlayer? = null

    /** Momento (reloj del sistema) en que se pausará; 0 si no hay cuenta atrás */
    var endsAt by mutableLongStateOf(0L)
        private set
    /** Pausar al acabar la canción que suena */
    var atEndOfTrack by mutableStateOf(false)
        private set

    val active: Boolean get() = endsAt > 0 || atEndOfTrack

    /** Milisegundos que quedan (0 si no hay cuenta atrás) */
    fun remaining(): Long = if (endsAt > 0) (endsAt - SystemClock.elapsedRealtime()).coerceAtLeast(0) else 0

    private val fire = Runnable {
        player?.pause()
        endsAt = 0
    }

    private val endListener = object : Player.Listener {
        override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
            // ExoPlayer pausa él solo al final de la canción: ahí acaba el temporizador
            if (!playWhenReady && reason == Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM && atEndOfTrack) {
                cancel()
            }
        }
    }

    fun attach(p: ExoPlayer) {
        player = p
        p.addListener(endListener)
    }

    fun detach() {
        player?.removeListener(endListener)
        cancel()
        player = null
    }

    fun start(minutes: Int) {
        cancel()
        endsAt = SystemClock.elapsedRealtime() + minutes * 60_000L
        handler.postDelayed(fire, minutes * 60_000L)
    }

    fun startEndOfTrack() {
        cancel()
        atEndOfTrack = true
        player?.pauseAtEndOfMediaItems = true
    }

    fun cancel() {
        handler.removeCallbacks(fire)
        endsAt = 0
        if (atEndOfTrack) {
            atEndOfTrack = false
            player?.pauseAtEndOfMediaItems = false
        }
    }
}
