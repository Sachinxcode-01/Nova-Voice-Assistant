package com.nova.assistant.verification

import android.media.MediaPlayer
import java.io.File

/**
 * Minimal MediaPlayer wrapper to play back saved trained owner/user `.wav` voice clips
 * right inside the Profile verification UI.
 */
object VoiceClipPlayer {
    @Volatile
    private var player: MediaPlayer? = null
    @Volatile
    var playingPath: String? = null
        private set

    fun play(path: String, onFinished: () -> Unit = {}) {
        stop()
        val f = File(path)
        if (!f.exists()) {
            onFinished()
            return
        }
        try {
            val mp = MediaPlayer().apply {
                setDataSource(f.absolutePath)
                setOnCompletionListener {
                    stop()
                    onFinished()
                }
                setOnErrorListener { _, _, _ ->
                    stop()
                    onFinished()
                    true
                }
                prepare()
                start()
            }
            player = mp
            playingPath = path
        } catch (_: Exception) {
            stop()
            onFinished()
        }
    }

    fun stop() {
        runCatching { player?.stop() }
        runCatching { player?.release() }
        player = null
        playingPath = null
    }
}
