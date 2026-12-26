package com.nova.assistant.voice

import android.content.Context
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.permissions.PermissionChecker

/**
 * Process-wide coordinator sharing a single GeminiLiveEngine, WakeWordListener,
 * NovaConfigStore, and NovaAiClient between MainActivity and NovaForegroundService.
 *
 * Allows "Hey Nova" wake-word listening and one-tap voice toggle to work seamlessly
 * in the background whenever the floating orb foreground service is active.
 */
object NovaVoiceRuntime {
    @Volatile
    private var initialized = false

    @Volatile
    private var appContext: Context? = null

    @Volatile
    var isMainInForeground: Boolean = false
        private set

    @Volatile
    var isMainRoute: Boolean = false
        private set

    @Volatile
    var isOverlayRunning: Boolean = false
        private set

    lateinit var configStore: NovaConfigStore
        private set

    lateinit var geminiLiveEngine: GeminiLiveEngine
        private set

    lateinit var wakeWordListener: WakeWordListener
        private set

    val aiClient = NovaAiClient()

    fun ensureInit(context: Context) {
        if (initialized) return
        synchronized(this) {
            if (initialized) return
            val ctx = context.applicationContext
            appContext = ctx
            configStore = NovaConfigStore(ctx)
            OfflineWakeModelManager.refreshState(ctx)

            geminiLiveEngine = GeminiLiveEngine(
                context = ctx,
                onSessionStateChanged = { active ->
                    if (active) {
                        wakeWordListener.pauseForVoiceSession()
                    } else if (shouldWakeListenNow()) {
                        wakeWordListener.resumeAfterVoiceSession(delayMs = 3_000L)
                    }
                },
                settingsProvider = { configStore.settings.value },
            )

            wakeWordListener = WakeWordListener(
                context = ctx,
                apiKeyProvider = { configStore.settings.value.googleApiKey },
                modelProvider = { configStore.settings.value.geminiModel },
                offlineModelPathProvider = { OfflineWakeModelManager.getReadyModelPath(ctx) },
                canStartNow = { shouldWakeListenNow() },
                onWakeDetected = {
                    val s = configStore.settings.value
                    if (s.googleApiKey.isNotBlank() && !geminiLiveEngine.isRunning()) {
                        geminiLiveEngine.start(settings = s, liveModel = s.liveModel)
                    }
                },
            )
            initialized = true
        }
    }

    fun hasMicPermission(): Boolean {
        val ctx = appContext ?: return false
        return PermissionChecker.snapshot(ctx).microphone
    }

    fun shouldWakeListenNow(): Boolean {
        if (!initialized) return false
        val s = configStore.settings.value
        val activeSurface = (isMainInForeground && isMainRoute) || isOverlayRunning
        return activeSurface &&
            s.wakeWordEnabled &&
            hasMicPermission() &&
            s.googleApiKey.isNotBlank() &&
            !geminiLiveEngine.isRunning()
    }

    fun setMainState(inForeground: Boolean, onMainRoute: Boolean = isMainRoute) {
        isMainInForeground = inForeground
        isMainRoute = onMainRoute
        syncWakeState()
    }

    fun setOverlayRunning(running: Boolean) {
        isOverlayRunning = running
        syncWakeState()
    }

    fun syncWakeState() {
        if (!initialized) return
        val activeSurface = (isMainInForeground && isMainRoute) || isOverlayRunning
        val s = configStore.settings.value
        wakeWordListener.setForeground(activeSurface)
        if (activeSurface && s.wakeWordEnabled && hasMicPermission() && s.googleApiKey.isNotBlank()) {
            if (!geminiLiveEngine.isRunning()) wakeWordListener.start()
        } else {
            wakeWordListener.stop()
        }
    }

    /** Toggles live voice directly without requiring the user to open MainActivity. */
    fun toggleVoice(): Boolean {
        if (!initialized) return false
        return if (geminiLiveEngine.isRunning()) {
            geminiLiveEngine.stop()
            false
        } else {
            val s = configStore.settings.value
            if (s.googleApiKey.isBlank() || !hasMicPermission()) return false
            geminiLiveEngine.start(settings = s, liveModel = s.liveModel)
            true
        }
    }

    fun restartWakeWordIfActive() {
        if (!initialized) return
        if (shouldWakeListenNow()) {
            wakeWordListener.stop()
            wakeWordListener.start()
        }
    }
}
