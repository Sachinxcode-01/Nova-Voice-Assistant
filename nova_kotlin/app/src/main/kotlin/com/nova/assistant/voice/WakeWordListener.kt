package com.nova.assistant.voice

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.os.Handler
import android.os.Looper
import android.util.Base64
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import java.io.ByteArrayOutputStream
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.math.sqrt

/**
 * Real-time "Hey Nova" wake-word listener using a single steady AudioRecord
 * stream + local adaptive VAD + strict exact-phrase verification.
 *
 * Replaces SpeechRecognizer polling loops that caused continuous mic on/off
 * cycling, start/stop chimes (especially on HyperOS/MIUI), blind gaps, and
 * false activations on loose partial transcripts.
 *
 * shortcut: Cloud wake-word check needs internet + Google API key; upgrade to a
 * bundled offline Vosk/ONNX grammar model for offline wake detection.
 */
class WakeWordListener(
    context: Context,
    private val apiKeyProvider: () -> String = { "" },
    private val modelProvider: () -> String = { "gemini-3.1-flash-lite" },
    private val offlineModelPathProvider: () -> String? = { null },
    private val canStartNow: () -> Boolean = { true },
    private val onWakeDetected: () -> Unit,
) {
    companion object {
        private const val SAMPLE_RATE = 16_000
        private const val FRAME_BYTES = 3_200 // 100 ms at 16 kHz PCM16 mono
        private const val PRE_ROLL_FRAMES = 8 // 800 ms so the soft "H" in "Hey" is kept
        private const val MIN_SPEECH_RMS = 0.022f
        private const val NOISE_FLOOR_MULTIPLIER = 3.0f
        private const val START_TRIGGER_FRAMES = 2 // 200 ms sustained energy
        private const val END_SILENCE_FRAMES = 5 // 500 ms trailing silence
        private const val MIN_UTT_FRAMES = 4 // 400 ms minimum phrase length
        private const val MAX_UTT_FRAMES = 30 // 3.0 s max phrase capture
        private const val POST_WAKE_COOLDOWN_MS = 5_000L
        private const val MIN_VERIFY_GAP_MS = 900L
        private const val HANDOFF_DELAY_MS = 140L
        private const val VOSK_GRAMMAR = """["hey nova", "[unk]"]"""
        private val VOSK_EXACT_REGEX = Regex("""\bhey\s+nova\b""", RegexOption.IGNORE_CASE)

        /** Checks whether a Vosk final/partial JSON payload unambiguously contains "hey nova". */
        internal fun isVoskWakeHit(rawJson: String): Boolean {
            if (rawJson.isBlank()) return false
            val text = try {
                val obj = JSONObject(rawJson)
                obj.optString("text").ifBlank { obj.optString("partial") }
            } catch (_: Exception) {
                return false
            }.trim().lowercase()
            if (text.isEmpty() || text == "[unk]") return false
            return VOSK_EXACT_REGEX.containsMatchIn(text)
        }

        private const val WAKE_PROMPT =
            "Listen carefully to this short audio clip. " +
                "Reply with ONLY YES if the speaker clearly says the wake phrase \"Hey Nova\" " +
                "(or Hindi \"हे नोवा\" or Kannada \"ಹೇ ನೋವಾ\"). " +
                "Reply NO for silence, noise, music, TV/background chatter, or any other phrase " +
                "(including \"hi nova\", \"ok nova\", \"okay nova\", \"hello nova\", \"hey now\", or \"hey no\")."

        /** Pure-Kotlin RMS helper for 16-bit signed little-endian PCM. */
        internal fun computeRms(pcm: ByteArray): Float {
            if (pcm.size < 2) return 0f
            var sum = 0.0
            val samples = pcm.size / 2
            var i = 0
            while (i + 1 < pcm.size) {
                val s = ((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xFF)).toShort().toDouble()
                sum += s * s
                i += 2
            }
            return (sqrt(sum / samples) / 32768.0).toFloat().coerceIn(0f, 1f)
        }

        /** Strict approval parser: only an unambiguous standalone YES triggers activation. */
        internal fun isWakeApproved(rawReply: String): Boolean {
            val clean = rawReply.trim().trim('"', '\'', '*', ' ', '\n', '\r').uppercase().trimEnd('.', '!', ',', ' ')
            return clean == "YES"
        }

        /** Extracts non-thought text parts from a Gemini generateContent JSON response. */
        internal fun extractReplyText(rawJson: String): String {
            val parts = JSONObject(rawJson)
                .optJSONArray("candidates")
                ?.optJSONObject(0)
                ?.optJSONObject("content")
                ?.optJSONArray("parts")
                ?: return ""
            val sb = StringBuilder()
            for (i in 0 until parts.length()) {
                val part = parts.optJSONObject(i) ?: continue
                if (part.optBoolean("thought", false)) continue
                sb.append(part.optString("text"))
            }
            return sb.toString()
        }

        /** Wraps raw PCM16 mono bytes in a standard RIFF/WAVE header. */
        internal fun buildWavBytes(pcm16Mono: ByteArray, sampleRate: Int = SAMPLE_RATE): ByteArray {
            val dataLen = pcm16Mono.size
            val totalLen = 36 + dataLen
            val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
                put("RIFF".toByteArray(Charsets.US_ASCII))
                putInt(totalLen)
                put("WAVE".toByteArray(Charsets.US_ASCII))
                put("fmt ".toByteArray(Charsets.US_ASCII))
                putInt(16) // PCM fmt chunk size
                putShort(1) // PCM audio format
                putShort(1) // mono
                putInt(sampleRate)
                putInt(sampleRate * 2) // byte rate (sampleRate * channels * 2)
                putShort(2) // block align
                putShort(16) // bits per sample
                put("data".toByteArray(Charsets.US_ASCII))
                putInt(dataLen)
            }.array()
            return header + pcm16Mono
        }

        internal fun candidateModels(configuredModel: String): List<String> = listOf(
            "gemini-3.1-flash-lite",
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
            configuredModel.trim().removePrefix("models/"),
            "gemini-flash-latest",
        ).filter { it.isNotBlank() && !it.startsWith("gemini-2.") }.distinct()
    }

    private val appContext = context.applicationContext
    private val mainHandler = Handler(Looper.getMainLooper())
    private val generation = AtomicInteger(0)

    @Volatile
    private var enabled = false
    @Volatile
    private var appInForeground = true
    @Volatile
    private var pausedForSession = false
    @Volatile
    private var captureActive = false
    @Volatile
    private var verifying = false
    @Volatile
    private var lastTriggerMs = 0L
    @Volatile
    private var lastVerifyAtMs = 0L
    @Volatile
    private var lastResumeAllowedAtMs = 0L

    private var restartRunnable: Runnable? = null

    fun isListening(): Boolean = enabled && appInForeground && !pausedForSession && captureActive

    fun start() {
        mainHandler.post {
            enabled = true
            if (pausedForSession || !appInForeground || !canStartNow()) return@post
            if (captureActive || restartRunnable != null) return@post
            startCaptureLoop()
        }
    }

    fun setForeground(inForeground: Boolean) {
        mainHandler.post {
            appInForeground = inForeground
            if (!inForeground) {
                stopCaptureInternal()
            } else if (enabled && !pausedForSession && canStartNow()) {
                scheduleStart(600L)
            }
        }
    }

    fun pauseForVoiceSession() {
        mainHandler.post {
            pausedForSession = true
            stopCaptureInternal()
        }
    }

    fun resumeAfterVoiceSession(delayMs: Long = 3_000L) {
        mainHandler.post {
            pausedForSession = false
            lastResumeAllowedAtMs = System.currentTimeMillis() + delayMs
            if (enabled && appInForeground && canStartNow()) {
                scheduleStart(delayMs)
            }
        }
    }

    fun stop() {
        mainHandler.post {
            enabled = false
            pausedForSession = false
            stopCaptureInternal()
        }
    }

    private fun stopCaptureInternal() {
        generation.incrementAndGet()
        cancelPendingStart()
        captureActive = false
        verifying = false
    }

    private fun hasMicPermission(): Boolean =
        ContextCompat.checkSelfPermission(
            appContext,
            Manifest.permission.RECORD_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED

    private fun scheduleStart(delayMs: Long) {
        cancelPendingStart()
        if (!enabled || !appInForeground || pausedForSession || !canStartNow()) return
        val r = Runnable {
            restartRunnable = null
            startCaptureLoop()
        }
        restartRunnable = r
        mainHandler.postDelayed(r, delayMs.coerceAtLeast(150L))
    }

    private fun cancelPendingStart() {
        restartRunnable?.let { mainHandler.removeCallbacks(it) }
        restartRunnable = null
    }

    @SuppressLint("MissingPermission")
    private fun startCaptureLoop() {
        if (!enabled || !appInForeground || pausedForSession || !canStartNow() || !hasMicPermission()) return
        if (captureActive) return
        val now = System.currentTimeMillis()
        if (now < lastResumeAllowedAtMs) {
            scheduleStart(lastResumeAllowedAtMs - now)
            return
        }

        val myGen = generation.incrementAndGet()
        captureActive = true
        val offlineModelPath = offlineModelPathProvider()?.takeIf { it.isNotBlank() }

        thread(name = "nova-wake-vad", isDaemon = true) {
            // Prefer 100% offline streaming Vosk grammar spotting when the model is installed.
            if (offlineModelPath != null) {
                val usedOffline = runOfflineVoskLoop(offlineModelPath, myGen)
                if (usedOffline) return@thread
            }

            val rec = openAudioRecord()
            if (rec == null) {
                if (generation.get() == myGen) {
                    captureActive = false
                    mainHandler.post { scheduleStart(4_000L) }
                }
                return@thread
            }

            val preRoll = ArrayDeque<ByteArray>(PRE_ROLL_FRAMES)
            val utterance = ByteArrayOutputStream(FRAME_BYTES * MAX_UTT_FRAMES)
            val readBuf = ByteArray(FRAME_BYTES)

            var noiseFloor = 0.008f
            var speechRun = 0
            var silenceRun = 0
            var inSpeech = false
            var uttFrames = 0
            var waitForSilenceReset = false
            val wakeConfirmed = AtomicBoolean(false)

            try {
                rec.startRecording()
                while (
                    generation.get() == myGen &&
                    !wakeConfirmed.get() &&
                    enabled &&
                    appInForeground &&
                    !pausedForSession
                ) {
                    val read = rec.read(readBuf, 0, readBuf.size)
                    if (read <= 0) {
                        if (read == AudioRecord.ERROR_INVALID_OPERATION || read == AudioRecord.ERROR_BAD_VALUE) {
                            break
                        }
                        continue
                    }

                    val frame = readBuf.copyOf(read)
                    val rms = computeRms(frame)
                    val threshold = maxOf(MIN_SPEECH_RMS, noiseFloor * NOISE_FLOOR_MULTIPLIER)
                    val loud = rms >= threshold

                    if (!inSpeech) {
                        if (preRoll.size >= PRE_ROLL_FRAMES) preRoll.removeFirst()
                        preRoll.addLast(frame)

                        if (loud) {
                            if (waitForSilenceReset) continue
                            speechRun++
                            if (speechRun >= START_TRIGGER_FRAMES && !verifying) {
                                val t = System.currentTimeMillis()
                                if (t - lastTriggerMs >= POST_WAKE_COOLDOWN_MS && t - lastVerifyAtMs >= MIN_VERIFY_GAP_MS) {
                                    inSpeech = true
                                    utterance.reset()
                                    for (p in preRoll) utterance.write(p)
                                    uttFrames = preRoll.size
                                    silenceRun = 0
                                }
                            }
                        } else {
                            speechRun = 0
                            waitForSilenceReset = false
                            // Slowly track ambient noise floor during quiet frames only.
                            noiseFloor = (noiseFloor * 0.94f + rms * 0.06f).coerceIn(0.004f, 0.045f)
                        }
                    } else {
                        utterance.write(frame)
                        uttFrames++
                        if (loud) {
                            silenceRun = 0
                        } else {
                            silenceRun++
                        }

                        val hitMax = uttFrames >= (PRE_ROLL_FRAMES + MAX_UTT_FRAMES)
                        val hitEnd = silenceRun >= END_SILENCE_FRAMES
                        if (hitEnd || hitMax) {
                            inSpeech = false
                            speechRun = 0
                            silenceRun = 0
                            if (hitMax && loud) waitForSilenceReset = true

                            val rawPcm = utterance.toByteArray()
                            val activeFrames = uttFrames - PRE_ROLL_FRAMES
                            if (activeFrames >= MIN_UTT_FRAMES && !verifying && generation.get() == myGen) {
                                val apiKey = apiKeyProvider().trim()
                                if (apiKey.isNotEmpty()) {
                                    verifying = true
                                    lastVerifyAtMs = System.currentTimeMillis()
                                    val model = modelProvider()
                                    // Verify off the capture thread so AudioRecord keeps draining with zero stalls.
                                    thread(name = "nova-wake-verify", isDaemon = true) {
                                        val approved = try {
                                            verifyHeyNovaClip(rawPcm, apiKey, model)
                                        } finally {
                                            if (generation.get() == myGen) verifying = false
                                        }
                                        if (approved && generation.get() == myGen && enabled && appInForeground && !pausedForSession) {
                                            val hitAt = System.currentTimeMillis()
                                            if (hitAt - lastTriggerMs >= POST_WAKE_COOLDOWN_MS && wakeConfirmed.compareAndSet(false, true)) {
                                                lastTriggerMs = hitAt
                                                pausedForSession = true
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            } catch (_: Exception) {
                // Capture exited unexpectedly; reschedule cleanly below if still active.
            } finally {
                try {
                    rec.stop()
                } catch (_: Exception) {
                }
                try {
                    rec.release()
                } catch (_: Exception) {
                }
                if (generation.get() == myGen) {
                    captureActive = false
                }
            }

            if (wakeConfirmed.get()) {
                // Wait briefly after releasing AudioRecord so Android/HyperOS frees the mic HAL before Gemini Live opens it.
                mainHandler.postDelayed({
                    if (enabled && appInForeground && canStartNow()) {
                        playWakeChime()
                        onWakeDetected()
                    } else {
                        pausedForSession = false
                        if (enabled && appInForeground && canStartNow()) scheduleStart(1_500L)
                    }
                }, HANDOFF_DELAY_MS)
            } else if (generation.get() == myGen && enabled && appInForeground && !pausedForSession && canStartNow()) {
                mainHandler.post { scheduleStart(2_500L) }
            }
        }
    }

    @SuppressLint("MissingPermission")
    private fun runOfflineVoskLoop(modelPath: String, myGen: Int): Boolean {
        val model = try {
            Model(modelPath)
        } catch (_: Exception) {
            return false
        }
        val recognizer = try {
            Recognizer(model, SAMPLE_RATE.toFloat(), VOSK_GRAMMAR)
        } catch (_: Exception) {
            try { model.close() } catch (_: Exception) {}
            return false
        }
        val rec = openAudioRecord()
        if (rec == null) {
            try { recognizer.close() } catch (_: Exception) {}
            try { model.close() } catch (_: Exception) {}
            if (generation.get() == myGen) {
                captureActive = false
                mainHandler.post { scheduleStart(4_000L) }
            }
            return true
        }

        val readBuf = ByteArray(FRAME_BYTES)
        var wakeConfirmed = false
        try {
            rec.startRecording()
            while (generation.get() == myGen && enabled && appInForeground && !pausedForSession) {
                val read = rec.read(readBuf, 0, readBuf.size)
                if (read <= 0) {
                    if (read == AudioRecord.ERROR_INVALID_OPERATION || read == AudioRecord.ERROR_BAD_VALUE) {
                        break
                    }
                    continue
                }
                val isFinal = recognizer.acceptWaveForm(readBuf, read)
                val payload = if (isFinal) recognizer.result else recognizer.partialResult
                if (isVoskWakeHit(payload)) {
                    val hitAt = System.currentTimeMillis()
                    if (hitAt - lastTriggerMs >= POST_WAKE_COOLDOWN_MS) {
                        lastTriggerMs = hitAt
                        pausedForSession = true
                        wakeConfirmed = true
                        break
                    } else {
                        recognizer.reset()
                    }
                }
            }
        } catch (_: Exception) {
            // Fall through cleanly to cleanup & optional restart.
        } finally {
            try { rec.stop() } catch (_: Exception) {}
            try { rec.release() } catch (_: Exception) {}
            try { recognizer.close() } catch (_: Exception) {}
            try { model.close() } catch (_: Exception) {}
            if (generation.get() == myGen) {
                captureActive = false
            }
        }

        if (wakeConfirmed) {
            mainHandler.postDelayed({
                if (enabled && appInForeground && canStartNow()) {
                    playWakeChime()
                    onWakeDetected()
                } else {
                    pausedForSession = false
                    if (enabled && appInForeground && canStartNow()) scheduleStart(1_500L)
                }
            }, HANDOFF_DELAY_MS)
        } else if (generation.get() == myGen && enabled && appInForeground && !pausedForSession && canStartNow()) {
            mainHandler.post { scheduleStart(2_500L) }
        }
        return true
    }

    @SuppressLint("MissingPermission")
    private fun openAudioRecord(): AudioRecord? {
        val minBuf = AudioRecord.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        if (minBuf <= 0) return null
        val bufSize = maxOf(minBuf * 2, FRAME_BYTES * 3)
        val sources = intArrayOf(
            MediaRecorder.AudioSource.VOICE_RECOGNITION,
            MediaRecorder.AudioSource.MIC,
        )
        for (source in sources) {
            val rec = try {
                AudioRecord(
                    source,
                    SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufSize,
                )
            } catch (_: Exception) {
                null
            }
            if (rec != null && rec.state == AudioRecord.STATE_INITIALIZED) {
                return rec
            }
            try {
                rec?.release()
            } catch (_: Exception) {
            }
        }
        return null
    }

    private fun verifyHeyNovaClip(pcm16Mono: ByteArray, apiKey: String, configuredModel: String): Boolean {
        val wavB64 = Base64.encodeToString(buildWavBytes(pcm16Mono, SAMPLE_RATE), Base64.NO_WRAP)
        val body = JSONObject()
            .put(
                "contents",
                JSONArray().put(
                    JSONObject()
                        .put("role", "user")
                        .put(
                            "parts",
                            JSONArray()
                                .put(JSONObject().put("text", WAKE_PROMPT))
                                .put(
                                    JSONObject().put(
                                        "inlineData",
                                        JSONObject()
                                            .put("mimeType", "audio/wav")
                                            .put("data", wavB64),
                                    ),
                                ),
                        ),
                ),
            )
            .put(
                "generationConfig",
                JSONObject()
                    .put("temperature", 0.0)
                    .put("maxOutputTokens", 16),
            )
            .toString()

        for (modelId in candidateModels(configuredModel)) {
            var conn: HttpURLConnection? = null
            try {
                val url = URL("https://generativelanguage.googleapis.com/v1beta/models/$modelId:generateContent?key=$apiKey")
                conn = (url.openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 4_000
                    readTimeout = 6_000
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json; charset=UTF-8")
                }
                OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
                val code = conn.responseCode
                if (code !in 200..299) {
                    val retryable = code == 404 || code == 429 || code == 500 || code == 503
                    if (!retryable) return false
                    continue
                }
                val raw = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                return isWakeApproved(extractReplyText(raw))
            } catch (_: Exception) {
                continue
            } finally {
                conn?.disconnect()
            }
        }
        return false
    }

    private fun playWakeChime() {
        try {
            val tg = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 40)
            tg.startTone(ToneGenerator.TONE_PROP_BEEP2, 120)
            mainHandler.postDelayed({
                try {
                    tg.release()
                } catch (_: Exception) {
                }
            }, 220L)
        } catch (_: Exception) {
        }
    }
}
