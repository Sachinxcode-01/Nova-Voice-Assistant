package com.nova.assistant.voice

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.util.Base64
import android.util.Log
import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.core.OrbState
import com.nova.assistant.core.ToolCallLog
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.intelligence.EmotionEngine
import com.nova.assistant.intelligence.HumanPresence
import com.nova.assistant.intelligence.NightModeManager
import com.nova.assistant.intelligence.RoastManager
import com.nova.assistant.tools.NovaToolExecutor
import com.nova.assistant.verification.OwnerVoiceDetector
import com.nova.assistant.verification.SilentCameraVerifier
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.math.sqrt

/**
 * Direct standalone Gemini Live API WebSocket voice engine for Android.
 *
 * Anti-self-talk & anti-repetition engineering:
 * - Engages AudioManager.MODE_IN_COMMUNICATION + AudioTrack USAGE_VOICE_COMMUNICATION
 *   so Android hardware AcousticEchoCanceler uses speaker playback as its exact reference.
 * - Tracks actual queued AudioTrack playback end timestamp (24kHz PCM16 mono = 48 bytes/ms)
 *   plus a post-playback acoustic decay window so speaker tail never re-triggers the mic.
 * - Requires sustained 2-frame barge-in RMS on speakerphone (lower threshold on headset/BT).
 * - Rejects echoed transcripts matching Nova's own last spoken reply.
 * - Tunes Gemini Live automaticActivityDetection (START_SENSITIVITY_LOW, silenceDurationMs 700).
 * - Persists every completed voice turn in NovaHistoryStore and injects recent context on reconnect.
 */
class GeminiLiveEngine(
    context: Context,
    private val onSessionStateChanged: ((active: Boolean) -> Unit)? = null,
    private val settingsProvider: (() -> NovaAppSettings)? = null,
) {
    private val appContext = context.applicationContext
    private val audioManager = appContext.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val toolExecutor = NovaToolExecutor(appContext)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val toolUiMutex = Mutex()

    private val client = OkHttpClient.Builder()
        .pingInterval(20, TimeUnit.SECONDS)
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    @Volatile
    private var webSocket: WebSocket? = null
    @Volatile
    private var running = false
    @Volatile
    private var userStopped = false
    @Volatile
    private var setupComplete = false
    @Volatile
    private var speaking = false
    @Volatile
    private var playbackEndAtMs = 0L
    @Volatile
    private var activeThreadId: String? = null
    @Volatile
    private var lastAssistantSpokenNorm: String = ""
    @Volatile
    private var lastAssistantSpokenRaw: String = ""
    @Volatile
    private var prevAudioMode: Int = AudioManager.MODE_NORMAL
    @Volatile
    private var audioModeActive = false
    private val audioModeLock = Any()
    @Volatile
    private var userSpokeSinceLastTurn = false
    @Volatile
    private var consecutiveAutoTurns = 0
    @Volatile
    private var allowNextAutoTurn = false
    @Volatile
    private var lastUserActivityAtMs = 0L
    @Volatile
    private var lastIdleCheckInAtMs = 0L
    @Volatile
    private var idleCheckInCount = 0
    @Volatile
    private var quietCheckInPaused = false
    @Volatile
    private var lastLiveContextSig = ""
    @Volatile
    private var turnRmsSum = 0.0
    @Volatile
    private var turnRmsCount = 0
    @Volatile
    private var turnSpeechStartMs = 0L
    private var idleWatchdogJob: Job? = null
    private var setupWatchdogJob: Job? = null
    private val recentUserLines = ArrayDeque<String>()

    private val quietPauseRegex = Regex(
        """^(?:(?:no|hey|ok|okay|nova|please)[,\s]+)*(?:stop(?:\s+(?:it|now|please|that))?|shut\s+up|be\s+quiet|quiet\s+please|ruko|ruk\s+jao|chup|bas|band\s+karo|sumne\s+iru)[\s.!?,]*$""",
        RegexOption.IGNORE_CASE,
    )

    companion object {
        private const val TAG = "GeminiLive"
        private const val IDLE_FIRST_MS = 45_000L
        private const val IDLE_REPEAT_MS = 90_000L
        private const val IDLE_NIGHT_FIRST_MS = 90_000L
        private const val IDLE_MAX_NORMAL = 2
        private const val IDLE_MAX_NIGHT = 1
        private const val IDLE_POLL_MS = 2_000L

        /** Ordered valid Gemini Live API models (automatically skips bogus/legacy IDs). */
        internal fun candidateLiveModels(requested: String): List<String> {
            val cleaned = requested.trim().removePrefix("models/")
            val validRequested = cleaned.takeIf { it.isNotBlank() && it != "gemini-3.8-live" }
            return listOfNotNull(
                validRequested,
                "gemini-3.1-flash-live-preview",
                "gemini-2.5-flash-native-audio-preview-12-2025",
                "gemini-2.5-flash-native-audio-preview-09-2025",
            ).distinct()
        }
    }

    private var lastSettings: NovaAppSettings? = null
    private var lastLiveModel: String = "gemini-3.1-flash-live-preview"
    private var reconnectAttempts = 0
    private var liveModelIndex = 0
    private var currentModelList: List<String> = listOf("gemini-3.1-flash-live-preview")

    private var audioRecord: AudioRecord? = null
    private var aec: AcousticEchoCanceler? = null
    private var ns: NoiseSuppressor? = null
    private var audioTrack: AudioTrack? = null

    private val userCaptionBuf = StringBuilder()
    private val assistantCaptionBuf = StringBuilder()
    private val bufLock = Any()

    fun isRunning(): Boolean = running

    fun start(
        settings: NovaAppSettings,
        liveModel: String = "gemini-3.1-flash-live-preview",
        initialThreadId: String? = null,
    ) {
        stop(resetUserFlag = false, notifyCallback = false)
        userStopped = false
        lastSettings = settings
        currentModelList = candidateLiveModels(liveModel)
        liveModelIndex = 0
        lastLiveModel = currentModelList.first()
        reconnectAttempts = 0
        consecutiveAutoTurns = 0
        userSpokeSinceLastTurn = false
        allowNextAutoTurn = false
        lastUserActivityAtMs = 0L
        lastIdleCheckInAtMs = 0L
        idleCheckInCount = 0
        quietCheckInPaused = false
        lastLiveContextSig = ""
        resetTurnAcousticCounters()
        synchronized(bufLock) { recentUserLines.clear() }
        activeThreadId = initialThreadId ?: NovaHistoryStore.startThread("voice", "Voice Chat")
        running = true
        NovaStateHolder.clearCaptions()
        NovaStateHolder.setConnection(false, "Connecting...")
        NovaStateHolder.setOrbState(OrbState.THINKING)
        Log.i(TAG, "Starting Gemini Live session with candidates=$currentModelList")
        onSessionStateChanged?.invoke(true)
        // Run AudioManager IPC off the caller/main thread so tapping Orb never freezes the UI.
        scope.launch {
            enterCommunicationAudioMode()
            if (running && !userStopped) {
                connectInternal(settings, lastLiveModel, isReconnect = false)
            }
        }
    }

    private fun connectInternal(
        settings: NovaAppSettings,
        liveModel: String,
        isReconnect: Boolean,
    ) {
        val apiKey = settings.googleApiKey.trim()
        if (apiKey.isEmpty()) {
            Log.w(TAG, "Cannot start: Google API key is empty")
            NovaStateHolder.setConnection(false, "Add your Google API key in Settings")
            leaveCommunicationAudioMode()
            onSessionStateChanged?.invoke(false)
            return
        }

        NovaStateHolder.clearCaptions()
        NovaStateHolder.setConnection(false, if (isReconnect) "Reconnecting..." else "Connecting...")
        NovaStateHolder.setOrbState(OrbState.THINKING)
        running = true
        setupComplete = false
        Log.i(TAG, "Connecting model=$liveModel reconnect=$isReconnect")

        val url =
            "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=$apiKey"
        val request = Request.Builder().url(url).build()

        webSocket = client.newWebSocket(
            request,
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    if (webSocket !== this@GeminiLiveEngine.webSocket) return
                    reconnectAttempts = 0
                    val setupJson = try {
                        buildSetupPayload(settings, liveModel, isReconnect).toString()
                    } catch (e: Exception) {
                        Log.e(TAG, "Failed building setup payload", e)
                        stop()
                        NovaStateHolder.setConnection(false, "Setup error: ${e.message?.take(60)}")
                        return
                    }
                    Log.i(TAG, "WebSocket opened HTTP ${response.code}, sending setup (${setupJson.length} chars) for $liveModel")
                    val sent = webSocket.send(setupJson)
                    Log.i(TAG, "Setup frame queued=$sent")
                    scheduleSetupWatchdog(webSocket, settings, liveModel)
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    handleServerMessage(text)
                }

                // Gemini Live API sends JSON server frames as BINARY WebSocket frames.
                override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                    handleServerMessage(bytes.utf8())
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    if (!running || userStopped || webSocket !== this@GeminiLiveEngine.webSocket) return
                    flushPendingTurnBuffers()
                    val saved = lastSettings
                    val detail = listOfNotNull(
                        response?.code?.let { "HTTP $it" },
                        t.message?.take(80),
                    ).joinToString(": ").ifBlank { "Network error" }
                    Log.e(TAG, "WebSocket failure ($detail)", t)
                    if (saved != null && reconnectAttempts < 2) {
                        reconnectAttempts++
                        idleWatchdogJob?.cancel()
                        stopMic()
                        stopAudioTrack()
                        NovaStateHolder.setConnection(false, "Reconnecting ($detail)...")
                        thread(name = "nova-reconnect", isDaemon = true) {
                            Thread.sleep(1500)
                            if (!userStopped) {
                                connectInternal(saved, lastLiveModel, isReconnect = true)
                            }
                        }
                    } else {
                        stop()
                        NovaStateHolder.setConnection(false, "Voice error: $detail")
                    }
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    if (!running || webSocket !== this@GeminiLiveEngine.webSocket) return
                    Log.w(TAG, "WebSocket closed code=$code setupComplete=$setupComplete model=$lastLiveModel reason=$reason")
                    val saved = lastSettings
                    // If Google rejects the model (1008/1003/1007) before setupComplete, fail over to the next valid live model.
                    if (!setupComplete && !userStopped && saved != null && liveModelIndex + 1 < currentModelList.size) {
                        liveModelIndex++
                        lastLiveModel = currentModelList[liveModelIndex]
                        NovaStateHolder.setConnection(false, "Trying $lastLiveModel...")
                        thread(name = "nova-model-fallback", isDaemon = true) {
                            Thread.sleep(250)
                            if (!userStopped) {
                                connectInternal(saved, lastLiveModel, isReconnect = false)
                            }
                        }
                        return
                    }
                    stop()
                    val msg = if (reason.isNotBlank()) "Disconnected ($code): ${reason.take(90)}"
                    else "Tap orb to talk"
                    NovaStateHolder.setConnection(false, msg)
                }
            },
        )
    }

    fun stop(resetUserFlag: Boolean = true, notifyCallback: Boolean = true) {
        if (resetUserFlag) userStopped = true
        flushPendingTurnBuffers()
        running = false
        setupComplete = false
        speaking = false
        allowNextAutoTurn = false
        playbackEndAtMs = 0L
        idleWatchdogJob?.cancel()
        idleWatchdogJob = null
        setupWatchdogJob?.cancel()
        setupWatchdogJob = null
        resetTurnAcousticCounters()
        stopMic()
        stopAudioTrack()
        if (resetUserFlag) {
            scope.launch { leaveCommunicationAudioMode() }
        }
        try {
            webSocket?.close(1000, "User stopped")
        } catch (_: Exception) {
        }
        webSocket = null
        NovaStateHolder.setMicEnabled(false)
        NovaStateHolder.setDetectedMood("neutral")
        NovaStateHolder.setConnection(false, "Tap orb to talk")
        NovaStateHolder.setOrbState(OrbState.IDLE)
        if (notifyCallback) onSessionStateChanged?.invoke(false)
    }

    fun sendText(text: String) {
        val clean = text.trim()
        if (clean.isEmpty() || !setupComplete) return
        val now = System.currentTimeMillis()
        userSpokeSinceLastTurn = true
        consecutiveAutoTurns = 0
        allowNextAutoTurn = false
        markUserActivity(now, clean)
        observeUserTurnIntelligence(clean)
        activeThreadId?.let { NovaHistoryStore.appendMessage(it, "user", clean, sourceFallback = "voice") }
        val msg = JSONObject().put(
            "realtimeInput",
            JSONObject().put("text", clean),
        )
        webSocket?.send(msg.toString())
    }

    private fun buildSetupPayload(
        settings: NovaAppSettings,
        model: String,
        isReconnect: Boolean,
    ): JSONObject {
        val fullPrompt = NovaSystemPrompt.buildForSession(settings, isReconnect = isReconnect)
        val modelPath = if (model.startsWith("models/")) model else "models/$model"

        return JSONObject().put(
            "setup",
            JSONObject()
                .put("model", modelPath)
                .put(
                    "generationConfig",
                    JSONObject()
                        .put("responseModalities", JSONArray().put("AUDIO"))
                        .put(
                            "speechConfig",
                            JSONObject().put(
                                "voiceConfig",
                                JSONObject().put(
                                    "prebuiltVoiceConfig",
                                    JSONObject().put("voiceName", NovaSystemPrompt.LOCKED_VOICE),
                                ),
                            ),
                        ),
                )
                .put(
                    "realtimeInputConfig",
                    JSONObject().put(
                        "automaticActivityDetection",
                        JSONObject()
                            .put("disabled", false)
                            .put("startOfSpeechSensitivity", "START_SENSITIVITY_LOW")
                            .put("endOfSpeechSensitivity", "END_SENSITIVITY_HIGH")
                            .put("prefixPaddingMs", 80)
                            .put("silenceDurationMs", 450),
                    ),
                )
                .put("inputAudioTranscription", JSONObject())
                .put("outputAudioTranscription", JSONObject())
                .put(
                    "systemInstruction",
                    JSONObject().put(
                        "parts",
                        JSONArray().put(JSONObject().put("text", fullPrompt)),
                    ),
                )
                .put(
                    "tools",
                    JSONArray().put(
                        JSONObject().put("functionDeclarations", buildToolDeclarations()),
                    ),
                ),
        )
    }

    private fun scheduleSetupWatchdog(ws: WebSocket, settings: NovaAppSettings, model: String) {
        setupWatchdogJob?.cancel()
        setupWatchdogJob = scope.launch {
            delay(10_000L)
            if (!running || userStopped || setupComplete || ws !== webSocket) return@launch
            Log.w(TAG, "Timed out waiting for setupComplete on model=$model")
            if (liveModelIndex + 1 < currentModelList.size) {
                liveModelIndex++
                lastLiveModel = currentModelList[liveModelIndex]
                try { ws.close(1000, "Setup timeout fallback") } catch (_: Exception) {}
                NovaStateHolder.setConnection(false, "Trying $lastLiveModel...")
                NovaStateHolder.setOrbState(OrbState.THINKING)
                connectInternal(settings, lastLiveModel, isReconnect = false)
            } else {
                stop()
                NovaStateHolder.setConnection(false, "Voice timeout: no response from Gemini Live")
            }
        }
    }

    private fun handleServerMessage(raw: String) {
        if (!setupComplete) {
            Log.i(TAG, "Pre-setup frame (${raw.length} chars): ${raw.take(220)}")
        }
        val json = try {
            JSONObject(raw)
        } catch (_: Exception) {
            Log.w(TAG, "Non-JSON server frame: ${raw.take(120)}")
            return
        }

        json.optJSONObject("error")?.let { errObj ->
            val msg = errObj.optString("message").ifBlank { "Live API error" }.take(110)
            Log.e(TAG, "Server error: $msg")
            stop()
            NovaStateHolder.setConnection(false, msg)
            return
        }

        if (json.has("setupComplete")) {
            setupWatchdogJob?.cancel()
            setupWatchdogJob = null
            setupComplete = true
            speaking = false
            playbackEndAtMs = 0L
            Log.i(TAG, "Setup complete for model=$lastLiveModel")
            NovaStateHolder.setConnection(true, "Listening...")
            NovaStateHolder.setMicEnabled(true)
            NovaStateHolder.setOrbState(OrbState.LISTENING)
            startMicCapture()
            startIdleWatchdog()
            val cfg = lastSettings
            if (
                cfg != null &&
                cfg.userVerificationEnabled &&
                cfg.autoCameraOnStartEnabled &&
                OwnerVerificationStore.snapshot.value.profiles.any { it.hasFace }
            ) {
                triggerAutoCameraFaceCheck(cfg.livenessCheckEnabled, "auto_camera_start")
            }
            return
        }

        json.optJSONObject("toolCall")?.let { toolCall ->
            handleToolCalls(toolCall)
            return
        }

        val sc = json.optJSONObject("serverContent") ?: return

        if (sc.optBoolean("interrupted", false)) {
            speaking = false
            playbackEndAtMs = 0L
            flushAudioTrack()
            flushPendingTurnBuffers()
            NovaStateHolder.setOrbState(OrbState.LISTENING)
        }

        sc.optJSONObject("inputTranscription")?.optString("text")?.takeIf { it.isNotEmpty() }?.let { chunk ->
            synchronized(bufLock) {
                appendIncremental(userCaptionBuf, chunk)
                val liveUser = userCaptionBuf.toString().trim()
                if (!looksLikeOwnEcho(liveUser)) {
                    userSpokeSinceLastTurn = true
                    consecutiveAutoTurns = 0
                    allowNextAutoTurn = false
                    lastUserActivityAtMs = System.currentTimeMillis()
                    idleCheckInCount = 0
                    lastIdleCheckInAtMs = 0L
                    NovaStateHolder.setUserTranscript(liveUser)
                }
            }
        }

        sc.optJSONObject("outputTranscription")?.optString("text")?.takeIf { it.isNotEmpty() }?.let { chunk ->
            synchronized(bufLock) {
                appendIncremental(assistantCaptionBuf, chunk)
                val cleaned = NovaSystemPrompt.sanitizeSpokenText(assistantCaptionBuf.toString())
                NovaStateHolder.setTranscript(cleaned)
            }
        }

        val parts = sc.optJSONObject("modelTurn")?.optJSONArray("parts")
        if (parts != null) {
            val shouldDropLoop = !userSpokeSinceLastTurn && !allowNextAutoTurn && consecutiveAutoTurns >= 1
            for (i in 0 until parts.length()) {
                val inline = parts.optJSONObject(i)?.optJSONObject("inlineData") ?: continue
                val mime = inline.optString("mimeType")
                val b64 = inline.optString("data")
                if (mime.contains("audio/pcm") && b64.isNotEmpty()) {
                    if (shouldDropLoop) continue
                    val pcm = Base64.decode(b64, Base64.DEFAULT)
                    speaking = true
                    val now = System.currentTimeMillis()
                    // 24 kHz PCM16 mono = 48 bytes per millisecond.
                    val chunkDurationMs = (pcm.size / 48L).coerceAtLeast(10L)
                    playbackEndAtMs = maxOf(playbackEndAtMs, now) + chunkDurationMs
                    NovaStateHolder.setOrbState(OrbState.LISTENING)
                    NovaStateHolder.setAudioLevel(computeRms(pcm) * 3.4f)
                    playPcm24k(pcm)
                }
            }
        }

        if (sc.optBoolean("turnComplete", false)) {
            val wasIntentionalAuto = allowNextAutoTurn
            speaking = false
            allowNextAutoTurn = false
            if (wasIntentionalAuto) {
                lastIdleCheckInAtMs = System.currentTimeMillis()
            } else if (!userSpokeSinceLastTurn) {
                consecutiveAutoTurns++
            } else {
                consecutiveAutoTurns = 0
            }
            userSpokeSinceLastTurn = false
            flushPendingTurnBuffers()
            NovaStateHolder.setAudioLevel(0.05f)
            if (running) {
                NovaStateHolder.setOrbState(OrbState.LISTENING)
            }
        }
    }

    private fun flushPendingTurnBuffers() {
        val (userText, assistantText) = synchronized(bufLock) {
            val u = userCaptionBuf.toString().trim()
            val a = NovaSystemPrompt.sanitizeSpokenText(assistantCaptionBuf.toString()).trim()
            userCaptionBuf.clear()
            assistantCaptionBuf.clear()
            u to a
        }

        val tid = activeThreadId ?: return
        if (userText.length >= 2 && !looksLikeOwnEcho(userText)) {
            markUserActivity(System.currentTimeMillis(), userText)
            observeUserTurnIntelligence(userText)
            NovaHistoryStore.appendMessage(tid, "user", userText, sourceFallback = "voice")
        }

        val normA = normalizeWords(assistantText)
        if (assistantText.length >= 2 && normA != lastAssistantSpokenNorm) {
            lastAssistantSpokenNorm = normA
            lastAssistantSpokenRaw = assistantText
            NovaHistoryStore.appendMessage(tid, "assistant", assistantText, meta = "Leda", sourceFallback = "voice")
        }
    }

    private fun markUserActivity(nowMs: Long, text: String) {
        lastUserActivityAtMs = nowMs
        idleCheckInCount = 0
        lastIdleCheckInAtMs = 0L
        quietCheckInPaused = quietPauseRegex.containsMatchIn(text.trim())
        synchronized(bufLock) {
            recentUserLines.addLast(text.take(180))
            while (recentUserLines.size > 3) recentUserLines.removeFirst()
        }
    }

    private fun resetTurnAcousticCounters() {
        turnRmsSum = 0.0
        turnRmsCount = 0
        turnSpeechStartMs = 0L
    }

    private fun currentSettings(): NovaAppSettings? = settingsProvider?.invoke() ?: lastSettings

    private fun observeUserTurnIntelligence(text: String) {
        val settings = currentSettings() ?: return
        val now = System.currentTimeMillis()
        // Consume local mic acoustic stats (avg RMS + turn duration) with zero allocations.
        val avgRms = if (turnRmsCount > 0) (turnRmsSum / turnRmsCount).toFloat() else 0f
        val durationSec = if (turnSpeechStartMs > 0L) ((now - turnSpeechStartMs) / 1000f).coerceAtLeast(0f) else 0f
        resetTurnAcousticCounters()
        if (avgRms > 0f || durationSec >= 7f) {
            EmotionEngine.observeAcoustic(avgRms, durationSec, now)
        }

        val emo = EmotionEngine.analyzeUserUtterance(text, now)
        NovaStateHolder.setDetectedMood(emo.mood)
        val listeningCue = HumanPresence.observeUserMessage(text, settings.language, emo.mood)
        val roastCue = RoastManager.observeUserMessage(text, settings.banterLevel, now)
        val nightCue = NightModeManager.parseCommand(text)?.let { cmd ->
            NightModeManager.applyCommand(cmd, settings.nightModeAuto)
        }.orEmpty()
        val extraHint = listOf(listeningCue, roastCue, nightCue).filter { it.isNotBlank() }.joinToString("\n")
        val nightActive = NightModeManager.isActive(settings.nightModeAuto)
        val sig = "${emo.signature()}|$nightActive|${settings.banterLevel}"
        if (sig != lastLiveContextSig || extraHint.isNotBlank()) {
            lastLiveContextSig = sig
            sendSilentLiveContext(NovaSystemPrompt.buildLiveContextUpdate(settings, extraHint))
        }
    }

    /** Injects mood/banter/acoustic steering mid-session without interrupting or forcing a reply. */
    private fun sendSilentLiveContext(contextText: String) {
        val ws = webSocket ?: return
        if (!setupComplete || contextText.isBlank()) return
        val payload = JSONObject().put(
            "clientContent",
            JSONObject()
                .put(
                    "turns",
                    JSONArray().put(
                        JSONObject()
                            .put("role", "user")
                            .put("parts", JSONArray().put(JSONObject().put("text", contextText))),
                    ),
                )
                .put("turnComplete", false),
        )
        ws.send(payload.toString())
    }

    /** Gently asks a mood- and context-matched check-in when the user goes quiet during live voice. */
    private fun startIdleWatchdog() {
        idleWatchdogJob?.cancel()
        idleWatchdogJob = scope.launch {
            while (isActive && running && setupComplete) {
                delay(IDLE_POLL_MS)
                val settings = currentSettings() ?: continue
                if (!settings.idleCheckInEnabled || quietCheckInPaused) continue
                if (speaking || allowNextAutoTurn) continue
                val lastUser = lastUserActivityAtMs
                if (lastUser <= 0L) continue
                val now = System.currentTimeMillis()
                if (now < playbackEndAtMs + 1_500L) continue

                val nightActive = NightModeManager.isActive(settings.nightModeAuto)
                val maxChecks = if (nightActive) IDLE_MAX_NIGHT else IDLE_MAX_NORMAL
                if (idleCheckInCount >= maxChecks) continue
                val firstWait = if (nightActive) IDLE_NIGHT_FIRST_MS else IDLE_FIRST_MS
                if (now - lastUser < firstWait) continue
                if (lastIdleCheckInAtMs > 0L && now - lastIdleCheckInAtMs < IDLE_REPEAT_MS) continue

                val quietSec = (now - maxOf(lastUser, lastIdleCheckInAtMs)) / 1000L
                val recentCopy = synchronized(bufLock) { recentUserLines.toList() }
                val prompt = NovaSystemPrompt.buildQuietCheckInPrompt(
                    settings = settings,
                    quietSeconds = quietSec,
                    recentUserLines = recentCopy,
                    lastAssistantLine = lastAssistantSpokenRaw,
                )
                idleCheckInCount++
                lastIdleCheckInAtMs = now
                allowNextAutoTurn = true
                val payload = JSONObject().put(
                    "clientContent",
                    JSONObject()
                        .put(
                            "turns",
                            JSONArray().put(
                                JSONObject()
                                    .put("role", "user")
                                    .put("parts", JSONArray().put(JSONObject().put("text", prompt))),
                            ),
                        )
                        .put("turnComplete", true),
                )
                webSocket?.send(payload.toString())
            }
        }
    }

    private fun appendIncremental(buf: StringBuilder, chunk: String) {
        val cur = buf.toString()
        if (chunk == cur || cur.endsWith(chunk)) return
        // Avoid duplicating a cumulative transcript frame if the API sends the full sentence so far.
        if (cur.isNotEmpty() && chunk.startsWith(cur)) {
            buf.clear()
            buf.append(chunk)
        } else {
            buf.append(chunk)
        }
    }

    /** Detects acoustic echo when speaker audio leaks back into inputTranscription. */
    private fun looksLikeOwnEcho(userCandidate: String): Boolean {
        val uNorm = normalizeWords(userCandidate)
        val aNorm = lastAssistantSpokenNorm
        if (uNorm.isEmpty() || aNorm.isEmpty()) return false
        val inRecentWindow = speaking || System.currentTimeMillis() < playbackEndAtMs + 2500L
        if (!inRecentWindow) return false
        if (uNorm == aNorm || (uNorm.length >= 12 && aNorm.contains(uNorm))) return true
        val uTokens = uNorm.split(' ').filter { it.length >= 2 }.toSet()
        val aTokens = aNorm.split(' ').filter { it.length >= 2 }.toSet()
        if (uTokens.size < 3 || aTokens.isEmpty()) return false
        val overlap = uTokens.count { it in aTokens }.toFloat() / uTokens.size.toFloat()
        return overlap >= 0.72f
    }

    private fun normalizeWords(s: String): String =
        s.lowercase().replace(Regex("[^\\p{L}\\p{N}]+"), " ").trim()

    private fun handleToolCalls(toolCall: JSONObject) {
        val calls = toolCall.optJSONArray("functionCalls") ?: return
        scope.launch {
            NovaStateHolder.setOrbState(OrbState.EXECUTING)
            val responses = JSONArray()
            val jobs = (0 until calls.length()).mapNotNull { i -> calls.optJSONObject(i) }

            // Execute independent tools concurrently for instant multi-task speed; serialize UI tools.
            val results = coroutineScope {
                jobs.map { call ->
                    async {
                        val id = call.optString("id")
                        val name = call.optString("name")
                        val args = call.optJSONObject("args") ?: JSONObject()

                        val res = if (NovaToolExecutor.isUiTool(name)) {
                            toolUiMutex.withLock { toolExecutor.execute(id, name, args) }
                        } else {
                            toolExecutor.execute(id, name, args)
                        }
                        Triple(id, name, args to res)
                    }
                }.awaitAll()
            }

            for ((id, name, pair) in results) {
                val (args, res) = pair
                NovaStateHolder.pushToolLog(
                    ToolCallLog(
                        id = id,
                        name = name,
                        argsSummary = args.toString(),
                        resultSummary = res.optJSONObject("result")?.toString() ?: res.toString(),
                        ok = res.optBoolean("ok", false),
                    ),
                )

                val resultObj = res.optJSONObject("result") ?: JSONObject()
                val imgB64 = resultObj.optString("image_base64")
                if (imgB64.isNotEmpty()) {
                    sendImageFrame(imgB64)
                    resultObj.remove("image_base64")
                    resultObj.put("screenshot_sent", true)
                }

                responses.put(
                    JSONObject()
                        .put("id", id)
                        .put("name", name)
                        .put("response", JSONObject().put("output", resultObj)),
                )
            }

            webSocket?.send(
                JSONObject()
                    .put("toolResponse", JSONObject().put("functionResponses", responses))
                    .toString(),
            )
            if (running) NovaStateHolder.setOrbState(OrbState.LISTENING)
        }
    }

    private fun sendImageFrame(b64Jpeg: String) {
        val payload = JSONObject().put(
            "realtimeInput",
            JSONObject().put(
                "video",
                JSONObject()
                    .put("data", b64Jpeg)
                    .put("mimeType", "image/jpeg"),
            ),
        )
        webSocket?.send(payload.toString())
    }

    private fun enterCommunicationAudioMode() {
        synchronized(audioModeLock) {
            if (!running || userStopped) return
            try {
                if (!audioModeActive) {
                    prevAudioMode = audioManager.mode
                    audioModeActive = true
                }
                audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
                // Route Leda audio to the main LOUDSPEAKER (not quiet call earpiece) when no headset/BT is connected.
                if (!hasHeadsetOrBtOutput()) {
                    if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.S) {
                        val speaker = audioManager.availableCommunicationDevices
                            .firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                        if (speaker != null) {
                            audioManager.setCommunicationDevice(speaker)
                        }
                    } else {
                        @Suppress("DEPRECATION")
                        audioManager.isSpeakerphoneOn = true
                    }
                }
                // Gently ensure call stream isn't stuck at whisper level.
                val maxCall = audioManager.getStreamMaxVolume(AudioManager.STREAM_VOICE_CALL).coerceAtLeast(1)
                val curCall = audioManager.getStreamVolume(AudioManager.STREAM_VOICE_CALL)
                val minComfortable = (maxCall * 0.80).toInt().coerceAtLeast(1)
                if (curCall < minComfortable) {
                    audioManager.setStreamVolume(AudioManager.STREAM_VOICE_CALL, minComfortable, 0)
                }
            } catch (_: Exception) {
            }
        }
    }

    private fun leaveCommunicationAudioMode() {
        synchronized(audioModeLock) {
            if (running && !userStopped) return
            try {
                if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.S) {
                    audioManager.clearCommunicationDevice()
                } else {
                    @Suppress("DEPRECATION")
                    audioManager.isSpeakerphoneOn = false
                }
                if (audioModeActive) {
                    audioManager.mode = prevAudioMode
                    audioModeActive = false
                }
            } catch (_: Exception) {
            }
        }
    }

    private fun hasHeadsetOrBtOutput(): Boolean {
        return try {
            audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { d ->
                d.type == AudioDeviceInfo.TYPE_WIRED_HEADSET ||
                    d.type == AudioDeviceInfo.TYPE_WIRED_HEADPHONES ||
                    d.type == AudioDeviceInfo.TYPE_USB_HEADSET ||
                    d.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ||
                    d.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                    d.type == AudioDeviceInfo.TYPE_BLE_HEADSET
            }
        } catch (_: Exception) {
            false
        }
    }

    @SuppressLint("MissingPermission")
    private fun startMicCapture() {
        stopMic()
        val sr = 16000
        val minBuf = AudioRecord.getMinBufferSize(
            sr,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        if (minBuf <= 0) {
            NovaStateHolder.setConnection(false, "Mic unavailable")
            return
        }
        val rec = try {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                sr,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuf * 2, 6400),
            )
        } catch (_: Exception) {
            NovaStateHolder.setConnection(false, "Mic permission needed")
            return
        }
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            NovaStateHolder.setConnection(false, "Mic init failed")
            return
        }

        if (AcousticEchoCanceler.isAvailable()) {
            aec = AcousticEchoCanceler.create(rec.audioSessionId)?.apply { enabled = true }
        }
        if (NoiseSuppressor.isAvailable()) {
            ns = NoiseSuppressor.create(rec.audioSessionId)?.apply { enabled = true }
        }

        rec.startRecording()
        audioRecord = rec

        thread(name = "nova-gemini-mic", isDaemon = true) {
            val buf = ByteArray(3200) // 100ms chunks
            val voiceBuffer = OwnerVoiceDetector.StreamBuffer()
            var bargeFrames = 0
            while (running && setupComplete) {
                val read = rec.read(buf, 0, buf.size)
                if (read > 0) {
                    val chunk = buf.copyOf(read)
                    val rms = computeRms(chunk)
                    val now = System.currentTimeMillis()
                    val onHeadset = hasHeadsetOrBtOutput()

                    // Strict echo guard: cover full AudioTrack queued duration + speaker acoustic tail.
                    val inEchoWindow = speaking || now < playbackEndAtMs + (if (onHeadset) 180L else 550L)
                    if (inEchoWindow) {
                        val bargeThreshold = if (onHeadset) 0.055f else 0.16f
                        if (rms >= bargeThreshold) {
                            bargeFrames++
                        } else {
                            bargeFrames = 0
                        }
                        if (bargeFrames < 2) {
                            continue
                        }
                        // Real sustained human barge-in detected — flush Nova's playback immediately.
                        speaking = false
                        playbackEndAtMs = 0L
                        flushAudioTrack()
                        userSpokeSinceLastTurn = true
                        consecutiveAutoTurns = 0
                    } else {
                        bargeFrames = 0
                        if (rms >= 0.025f) {
                            userSpokeSinceLastTurn = true
                            consecutiveAutoTurns = 0
                            allowNextAutoTurn = false
                            if (turnSpeechStartMs == 0L) turnSpeechStartMs = now
                            turnRmsSum += rms
                            turnRmsCount++
                        }
                        // Fast non-blocking speaker detection on active user speech only.
                        // In One-Time Verify mode, skip repeated re-verification once the owner is already verified.
                        val cfg = lastSettings
                        val curSnap = OwnerVerificationStore.snapshot.value
                        val skipBecauseOneTimeDone = cfg != null &&
                            cfg.oneTimeVerifyMode &&
                            curSnap.oneTimeOwnerVerified &&
                            curSnap.state.isOwnerVerified
                        if (
                            cfg != null &&
                            cfg.userVerificationEnabled &&
                            cfg.autoVoiceDetectEnabled &&
                            !skipBecauseOneTimeDone &&
                            rms >= 0.032f &&
                            curSnap.profiles.any { it.hasVoice }
                        ) {
                            voiceBuffer.pushSpeechChunk(chunk)?.let { vp ->
                                scope.launch {
                                    val st = OwnerVerificationStore.verifyVoice(vp)
                                    // If a non-owner/unknown voice speaks, automatically verify face via front camera.
                                    if (
                                        !st.isOwnerVerified &&
                                        cfg.autoCameraVerifyEnabled &&
                                        OwnerVerificationStore.snapshot.value.profiles.any { it.hasFace }
                                    ) {
                                        triggerAutoCameraFaceCheck(cfg.livenessCheckEnabled, "auto_camera")
                                    }
                                }
                            }
                        }
                        NovaStateHolder.setAudioLevel(rms * 4.2f)
                    }

                    val payload = JSONObject().put(
                        "realtimeInput",
                        JSONObject().put(
                            "audio",
                            JSONObject()
                                .put("data", Base64.encodeToString(chunk, Base64.NO_WRAP))
                                .put("mimeType", "audio/pcm;rate=16000"),
                        ),
                    )
                    webSocket?.send(payload.toString())
                }
            }
        }
    }

    private fun triggerAutoCameraFaceCheck(checkLiveness: Boolean, method: String) {
        if (!SilentCameraVerifier.canRunAutoCheck(appContext)) return
        scope.launch {
            SilentCameraVerifier.captureFrontFrame(appContext).onSuccess { bmp ->
                OwnerVerificationStore.verifyFace(bmp, method = method, checkLiveness = checkLiveness)
                bmp.recycle()
            }
        }
    }

    private fun stopMic() {
        try {
            aec?.release()
            ns?.release()
        } catch (_: Exception) {
        }
        aec = null
        ns = null
        try {
            audioRecord?.stop()
            audioRecord?.release()
        } catch (_: Exception) {
        }
        audioRecord = null
    }

    private fun ensureAudioTrack(): AudioTrack {
        audioTrack?.takeIf { it.state == AudioTrack.STATE_INITIALIZED }?.let {
            if (it.playState != AudioTrack.PLAYSTATE_PLAYING) it.play()
            return it
        }
        val sr = 24000
        val minBuf = AudioTrack.getMinBufferSize(
            sr,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        val track = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    // USAGE_VOICE_COMMUNICATION links playback directly into Android's hardware AEC reference.
                    .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build(),
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(sr)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                    .build(),
            )
            .setBufferSizeInBytes(maxOf(minBuf * 2, 16000))
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        track.play()
        audioTrack = track
        return track
    }

    private fun playPcm24k(pcm: ByteArray) {
        try {
            // Clean soft-limited gain boost so Leda sounds full, warm, and present (not quiet/earpiece-thin).
            val gain = if (hasHeadsetOrBtOutput()) 1.25f else 1.70f
            val boosted = applySoftGainPcm16(pcm, gain)
            ensureAudioTrack().write(boosted, 0, boosted.size)
        } catch (_: Exception) {
        }
    }

    private fun applySoftGainPcm16(pcm: ByteArray, gain: Float): ByteArray {
        val out = ByteArray(pcm.size)
        var i = 0
        while (i + 1 < pcm.size) {
            val sample = ((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xFF)).toShort().toFloat()
            val scaled = sample * gain
            // Smooth soft-knee limiter prevents harsh clipping/crackling on loud syllables.
            val limited = when {
                scaled > 28000f -> 28000f + (scaled - 28000f) / (1f + (scaled - 28000f) / 10000f)
                scaled < -28000f -> -28000f + (scaled + 28000f) / (1f - (scaled + 28000f) / 10000f)
                else -> scaled
            }.toInt().coerceIn(-32768, 32767)
            out[i] = (limited and 0xFF).toByte()
            out[i + 1] = ((limited shr 8) and 0xFF).toByte()
            i += 2
        }
        return out
    }

    private fun flushAudioTrack() {
        try {
            audioTrack?.pause()
            audioTrack?.flush()
            audioTrack?.play()
        } catch (_: Exception) {
        }
    }

    private fun stopAudioTrack() {
        try {
            audioTrack?.pause()
            audioTrack?.flush()
            audioTrack?.stop()
            audioTrack?.release()
        } catch (_: Exception) {
        }
        audioTrack = null
    }

    private fun computeRms(pcm: ByteArray): Float {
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

    private fun buildToolDeclarations(): JSONArray = JSONArray().apply {
        put(decl("open_app", "Open an installed Android app (supports fuzzy aliases like insta, gpay, wa).", obj("name" to str("App name")), listOf("name")))
        put(decl("deep_link", "Open a URL, tel:, mailto:, or app deep link.", obj("uri" to str("URI to open")), listOf("uri")))
        put(decl("make_call", "Call a contact by name or phone number.", obj("target" to str("Contact name or number"), "direct" to boolParam("true to dial directly if permitted")), listOf("target")))
        put(decl("get_call_status", "Check who is currently calling or the last missed caller."))
        put(decl("get_call_logs", "Read recent phone call logs (all, missed, incoming, outgoing, rejected), optionally filtered by contact name/number.", obj("limit" to intParam("Max calls (1-50)"), "filter" to str("all, missed, incoming, outgoing, or rejected"), "query" to str("Optional name or number filter"))))
        put(decl("get_alarms_status", "Check next active system alarm, alarms set via Nova, and open reminders count; optionally open the Clock alarms list.", obj("open_clock_app" to boolParam("true to also open the Clock app alarms list"))))
        put(decl("show_alarms", "Open the Android Clock alarms list."))
        put(decl("show_timers", "Open the Android Clock timers list."))
        put(decl("dismiss_alarm", "Dismiss the next or labeled alarm.", obj("label" to str("Optional alarm label"))))
        put(decl("snooze_alarm", "Snooze the currently ringing alarm."))
        put(decl("answer_call", "Pick up / answer the currently ringing incoming call."))
        put(decl("reject_call", "Reject the ringing call, optionally sending a quick SMS/message reply.", obj("reply_message" to str("Optional message to send after rejecting"))))
        put(decl("call_action", "Control an active phone call: speaker on/off/toggle, mute/unmute, record, open dialpad, press DTMF digit, or end call.", obj("action" to str("speaker_on, speaker_off, speaker_toggle, mute, unmute, mute_toggle, record, dialpad, press_digit, end_call"), "digit" to str("Optional digit 0-9, *, # for press_digit")), listOf("action")))
        put(decl("reply_call_with_message", "Send an SMS or inline reply message to the incoming or last missed caller.", obj("message" to str("Message text to send")), listOf("message")))
        put(decl("explain_nova_feature", "Explain how any of Nova's own features work, step-by-step process, permissions, and examples.", obj("feature" to str("Feature name or question, e.g. 'Hey Nova', 'missed call', 'Help Nova', 'floating orb', or empty for overview"))))
        put(decl("whatsapp_open", "Open WhatsApp home or search & open a contact chat.", obj("target" to str("Optional contact name"))))
        put(decl("whatsapp_search", "Search contacts or chats inside WhatsApp using Accessibility.", obj("query" to str("Contact name or keyword"), "open_chat" to boolParam("true to open the first matching chat")), listOf("query")))
        put(decl("whatsapp_voice_call", "Place a WhatsApp voice (audio) call to a contact name or phone number.", obj("target" to str("Contact name or phone number")), listOf("target")))
        put(decl("whatsapp_video_call", "Place a WhatsApp video call to a contact name or phone number.", obj("target" to str("Contact name or phone number")), listOf("target")))
        put(decl("send_whatsapp_message", "Search contact or normalize number, fill message, and automatically send on WhatsApp.", obj("target" to str("Contact name or phone number"), "message" to str("Message text"), "auto_send" to boolParam("true to tap Send automatically")), listOf("message")))
        put(decl("send_whatsapp_media", "Attach the latest photo or video and open WhatsApp to send.", obj("kind" to str("image or video"), "caption" to str("Optional caption"))))
        put(decl("youtube_search", "Search and open videos or songs on YouTube.", obj("query" to str("Video or song query")), listOf("query")))
        put(decl("instagram_open", "Open Instagram home, reels, stories, dm, explore, profile, saved, activity, or a username profile.", obj("target" to str("home, reels, stories, dm, explore, profile, saved, activity, or username"))))
        put(decl("instagram_control", "Full Instagram controller: scroll reels (up/down with count), save/bookmark reel, like reel, view stories, open profile, open saved reels, search account, dm, explore, back.", obj("action" to str("open, reels, scroll_reel, prev_reel, save_reel, like_reel, view_stories, profile, saved, search_account, dm, explore, activity, back"), "target" to str("Optional @username or search query"), "count" to intParam("Optional number of reels to scroll (1-15)")), listOf("action")))
        put(decl("gallery_control", "Full Gallery / Photos controller: open, albums, videos, screenshots, latest, search, list, next, prev, favorite, share, delete (requires confirmation).", obj("action" to str("open, albums, videos, screenshots, latest, search, list, next, prev, favorite, share, delete"), "query" to str("Optional filename or album filter"), "kind" to str("all, images, or videos"), "limit" to intParam("Max items (1-30)")), listOf("action")))
        put(decl("media_control", "Control audio/video players (Spotify, YouTube Music, VLC, etc.).", obj("action" to str("play, pause, playpause, next, prev, stop, mute, volup, voldown")), listOf("action")))
        put(decl("play_media_url", "Play an audio or video stream/URL in a media player.", obj("url" to str("Media URL"), "kind" to str("audio or video")), listOf("url")))
        put(decl("send_sms", "Compose an SMS to a contact or number.", obj("target" to str("Contact name or number"), "body" to str("SMS body")), listOf("target", "body")))
        put(decl("send_email", "Compose an email.", obj("to" to str("Recipient email"), "subject" to str("Subject"), "body" to str("Body")), listOf("to")))
        put(decl("open_maps", "Open Google Maps directions to a place.", obj("destination" to str("Place or address")), listOf("destination")))
        put(decl("set_brightness", "Set screen brightness percentage (1-100).", obj("percent" to intParam("1-100")), listOf("percent")))
        put(decl("get_clipboard", "Read current Android clipboard text."))
        put(decl("set_clipboard", "Copy text to Android clipboard.", obj("text" to str("Text to copy")), listOf("text")))
        put(decl("share_text", "Open Android share sheet for text.", obj("text" to str("Text to share")), listOf("text")))
        put(decl("get_battery", "Get phone battery percentage and charging status."))
        put(decl("get_device_status", "Get battery, volume, network, night mode, reminders, and memory count."))
        put(decl("open_settings_panel", "Open Android settings screen: wifi, bluetooth, display, sound, battery, accessibility, notifications, apps.", obj("panel" to str("Settings panel name")), listOf("panel")))
        put(decl("create_calendar_event", "Open Calendar app to save an event.", obj("title" to str("Event title"), "description" to str("Notes"), "location" to str("Location")), listOf("title")))
        put(decl("set_volume", "Set media volume (0-100).", obj("percent" to intParam("Volume 0-100")), listOf("percent")))
        put(decl("toggle_flashlight", "Turn flashlight ON or OFF.", obj("on" to boolParam("true for ON, false for OFF"))))
        put(decl("open_camera", "Open the rear or front camera app.", obj("front" to boolParam("true for selfie camera"))))
        put(decl("set_alarm", "Set an alarm.", obj("hour" to intParam("0-23"), "minute" to intParam("0-59"), "message" to str("Label")), listOf("hour", "minute")))
        put(decl("set_timer", "Start a countdown timer.", obj("seconds" to intParam("Duration in seconds"), "message" to str("Label")), listOf("seconds")))
        put(decl("get_notifications", "Read active phone notifications.", obj("limit" to intParam("Max items"))))
        put(decl("reply_notification", "Reply to a notification key using RemoteInput.", obj("key" to str("Notification key"), "reply_text" to str("Message text")), listOf("key", "reply_text")))
        put(decl("get_weather", "Get live weather for any city (defaults to user's home city).", obj("city" to str("City name"))))
        put(decl("search_web", "Search the live web for facts, answers, or info.", obj("query" to str("Search query")), listOf("query")))
        put(decl("get_top_news", "Get top India news headlines or news on a topic.", obj("topic" to str("Optional topic"), "limit" to intParam("Max headlines"))))
        put(decl("get_live_cricket", "Get all cricket updates: live scores, upcoming fixtures, recent results, and news (optionally filtered by team).", obj("category" to str("all, live, upcoming, results, or news"), "team" to str("Optional team filter like India, IPL, RCB, CSK, MI"), "limit" to intParam("Max items"))))
        put(decl("search_shopping", "Open shopping search on Amazon.in, Flipkart, AJIO, or Myntra.", obj("query" to str("Product query"), "store" to str("amazon, flipkart, ajio, or myntra")), listOf("query")))
        put(decl("get_datetime", "Get current local date, day of week, and time."))
        put(decl("morning_brief", "Full daily briefing: date, weather, top 3 news, battery, and open reminders."))
        put(decl("remember_fact", "Save an important personal fact or preference about the user.", obj("fact" to str("Fact to remember")), listOf("fact")))
        put(decl("recall_memories", "List saved facts about the user."))
        put(decl("forget_memory", "Remove a saved memory matching a keyword.", obj("query" to str("Keyword")), listOf("query")))
        put(decl("add_reminder", "Save a reminder in Nova and schedule a real Android notification.", obj("text" to str("Reminder text"), "time" to str("Time label like 'in 10 min', '7:30 pm', or 'tomorrow 9 am'")), listOf("text")))
        put(decl("list_reminders", "List open reminders.", obj("include_done" to boolParam("Include completed reminders"))))
        put(decl("complete_reminder", "Mark a reminder done by keyword.", obj("query" to str("Keyword or ID")), listOf("query")))
        put(decl("run_routine", "Run a daily routine: morning, focus, sleep, or battery_rescue.", obj("name" to str("morning, focus, sleep, or battery_rescue")), listOf("name")))
        put(decl("read_latest_message", "Read the latest replyable WhatsApp/Telegram/SMS notification."))
        put(decl("reply_latest_message", "Reply to the latest incoming message notification via RemoteInput.", obj("reply_text" to str("Reply text")), listOf("reply_text")))
        put(decl("set_night_mode", "Control Night Mode: on, off, auto, or status.", obj("mode" to str("on, off, auto, or status")), listOf("mode")))
        put(decl("manage_roast_friend", "Manage friend roast profiles: profile, opt_out, opt_in, log_roast, add_moment.", obj("action" to str("Action"), "friend" to str("Friend name"), "note" to str("Optional roast angle or moment")), listOf("action", "friend")))
        put(decl("get_day_recap", "Get a gentle summary of today's mood, chats, and reminders."))
        put(decl("set_speaking_pace", "Change Nova's speaking pace: slow, natural, or brisk.", obj("pace" to str("slow, natural, or brisk")), listOf("pace")))
        put(decl("set_language_style", "Switch Nova's default language (hinglish, kn, hi, en-IN) and/or Kannada dialect style (auto, bengaluru, mysuru, uttara, coastal, kundapura, kanglish, formal, janapada).", obj("language" to str("Optional: hinglish, kn, hi, or en-IN"), "kannada_style" to str("Optional: auto, bengaluru, mysuru, uttara, coastal, kundapura, kanglish, formal, or janapada"))))
        put(decl("set_banter_mode", "Switch Nova's humor, teasing, and roasting style: off, subtle, balanced, or playful.", obj("level" to str("off, subtle, balanced, or playful")), listOf("level")))
        put(decl("set_quiet_check_ins", "Enable or disable warm emotional check-ins when the user goes quiet during live voice.", obj("enabled" to boolParam("true to enable, false to disable")), listOf("enabled")))
        put(decl("get_ui_tree", "Inspect the current screen's interactive UI nodes."))
        put(decl("capture_screen", "Capture a 720p screenshot of the current screen for visual understanding."))
        put(decl("analyze_screen", "Capture and analyze the current screen using Vision AI (supports gemini, openrouter, or groq).", obj("prompt" to str("Question about the screen"), "provider" to str("Optional: auto, gemini, openrouter, or groq"))))
        put(decl("spotify_control", "Full Spotify controller: open, home, library, liked, playlists, podcasts, albums, artists, search, play (searches & taps play), pause, playpause, next, prev, stop, mute, volup, voldown, like/save song, shuffle, repeat, queue, now_playing, lyrics, or play_uri.", obj("action" to str("Action name"), "query" to str("Optional song, artist, playlist, podcast, or spotify: URI"))))
        put(decl("snapchat_open", "Open Snapchat camera, chat, stories, spotlight, map, or a username.", obj("target" to str("camera, chat, stories, spotlight, map, or username"))))
        put(decl("youtube_open", "Open YouTube home, shorts, subscriptions, history, library, or search.", obj("target" to str("home, shorts, subscriptions, history, library, or query"))))
        put(decl("open_gallery", "Open Photos / Gallery app."))
        put(decl("linkedin_open", "Open LinkedIn feed, jobs, messages, notifications, network, search, or profile.", obj("target" to str("home, jobs, messages, notifications, network, query, or slug"))))
        put(decl("telegram_open", "Open Telegram home or a username chat.", obj("target" to str("Optional @username"))))
        put(decl("telegram_send_message", "Share/send a message on Telegram.", obj("message" to str("Message text"), "target" to str("Optional @username")), listOf("message")))
        put(decl("notes_add", "Save a note in Nova Notes.", obj("title" to str("Note title"), "body" to str("Note content")), listOf("body")))
        put(decl("notes_list", "List or search saved notes.", obj("query" to str("Optional search keyword"), "limit" to intParam("Max notes"))))
        put(decl("notes_delete", "Delete a saved note by keyword or ID.", obj("query" to str("Keyword or ID")), listOf("query")))
        put(decl("open_notes_app", "Open Google Keep / Samsung / MIUI Notes app."))
        put(decl("screen_recorder_control", "Control Android screen recording: start, stop, pause, or resume.", obj("action" to str("start, stop, pause, or resume")), listOf("action")))
        put(decl("open_audio_recorder", "Open Android voice/audio recorder."))
        put(decl("system_toggle", "Toggle system controls: hotspot, wifi, data, bluetooth, battery_saver, airplane, location, auto_rotate, dnd, nfc, dark_mode, torch, lock_screen, quick_share.", obj("target" to str("Control name"), "on" to boolParam("Optional explicit state")), listOf("target")))
        put(decl("quick_share", "Open Quick Share / Nearby Share (text or latest photo).", obj("text" to str("Optional text"), "latest_photo" to boolParam("true to share latest photo"))))
        put(decl("open_file_manager", "Open File Manager or Downloads folder.", obj("section" to str("open or downloads"))))
        put(decl("list_files", "List/search recent files, photos, videos, or audio on the phone.", obj("kind" to str("all, images, videos, or audio"), "query" to str("Optional filename filter"), "limit" to intParam("Max items"))))
        put(decl("take_photo", "Open camera and optionally click a photo automatically.", obj("front" to boolParam("true for selfie"), "auto_shutter" to boolParam("true to tap shutter automatically"))))
        put(decl("record_video", "Open video camera to record video.", obj("front" to boolParam("true for selfie"))))
        put(decl("shop_search", "Search products on Flipkart, Amazon, JioMart, Meesho, or Myntra.", obj("store" to str("flipkart, amazon, jiomart, meesho, or myntra"), "query" to str("Product name")), listOf("store", "query")))
        put(decl("shop_add_to_cart", "Search product and attempt to tap Add to Cart / Add to Bag.", obj("store" to str("flipkart, amazon, jiomart, meesho, or myntra"), "query" to str("Product query")), listOf("store")))
        put(decl("shop_open_cart", "Open shopping cart on Flipkart, Amazon, JioMart, Meesho, or Myntra.", obj("store" to str("Store name")), listOf("store")))
        put(decl("shop_open_orders", "Open order history on Flipkart, Amazon, JioMart, Meesho, or Myntra.", obj("store" to str("Store name")), listOf("store")))
        put(decl("shop_open_section", "Open wishlist, deals, account, cart, or orders on Flipkart, Amazon, JioMart, Meesho, or Myntra.", obj("store" to str("Store name"), "section" to str("wishlist, deals, account, cart, or orders")), listOf("store", "section")))
        put(decl("shop_compare_search", "Search a product on Amazon and generate a Flipkart comparison link.", obj("query" to str("Product query")), listOf("query")))
        put(decl("shop_batch_add_to_cart", "Search multiple products sequentially on Flipkart, Amazon, etc. and attempt to add each to cart.", obj("store" to str("flipkart, amazon, jiomart, meesho, or myntra"), "query" to str("Comma-separated product list")), listOf("store", "query")))
        put(decl("shop_proceed_to_order", "Open cart and tap Proceed to Buy / Checkout / Place Order (ALWAYS requires SafetyGuardrail confirmation).", obj("store" to str("Store name")), listOf("store")))
        put(
            decl(
                "run_multi_task",
                "Execute multiple Nova tools in one fast call (independent tasks run in parallel; UI tasks stay serialized).",
                obj(
                    "tasks" to JSONObject()
                        .put("type", "ARRAY")
                        .put("description", "List of {tool, args} objects")
                        .put(
                            "items",
                            JSONObject()
                                .put("type", "OBJECT")
                                .put(
                                    "properties",
                                    obj(
                                        "tool" to str("Tool name to execute"),
                                        "args" to JSONObject().put("type", "OBJECT").put("description", "Optional tool arguments"),
                                    ),
                                )
                                .put("required", JSONArray().put("tool")),
                        ),
                    "parallel" to boolParam("true to run independent tasks concurrently (default true)"),
                ),
                listOf("tasks"),
            ),
        )
        put(decl("tap_element", "Tap an interactive UI node by its integer ID from get_ui_tree.", obj("id" to intParam("Node ID")), listOf("id")))
        put(decl("type_text", "Input text into an editable node by ID.", obj("id" to intParam("Node ID"), "text" to str("Text to type"), "submit" to boolParam("Press Enter after typing")), listOf("id", "text")))
        put(decl("swipe_screen", "Swipe the screen up, down, left, or right.", obj("direction" to str("up, down, left, or right")), listOf("direction")))
        put(decl("global_action", "Run BACK, HOME, RECENTS, NOTIFICATIONS, LOCK_SCREEN, or SCREENSHOT.", obj("action" to str("Action name")), listOf("action")))
        put(decl("confirm_action", "Confirm a pending SafetyGuardrail action after explicit user approval."))
        put(decl("deny_action", "Deny a pending SafetyGuardrail action."))
        put(decl("check_speaker_status", "Check whether the current speaker is verified as the owner, a known user/guest, or unknown."))
        put(decl("touch_guard_control", "Turn Touch Guard intruder photo protection on/off/status/test/clear (e.g. 'nova touch on karo', 'touch guard band karo').", obj("action" to str("on, off, status, test, or clear")), listOf("action")))
    }

    private fun decl(
        name: String,
        desc: String,
        properties: JSONObject? = null,
        required: List<String>? = null,
    ): JSONObject = JSONObject()
        .put("name", name)
        .put("description", desc)
        .apply {
            if (properties != null) {
                val params = JSONObject()
                    .put("type", "OBJECT")
                    .put("properties", properties)
                if (!required.isNullOrEmpty()) {
                    params.put("required", JSONArray(required))
                }
                put("parameters", params)
            }
        }

    private fun obj(vararg pairs: Pair<String, JSONObject>): JSONObject =
        JSONObject().apply { pairs.forEach { (k, v) -> put(k, v) } }

    private fun str(desc: String) = JSONObject().put("type", "STRING").put("description", desc)
    private fun intParam(desc: String) = JSONObject().put("type", "INTEGER").put("description", desc)
    private fun boolParam(desc: String) = JSONObject().put("type", "BOOLEAN").put("description", desc)
}
