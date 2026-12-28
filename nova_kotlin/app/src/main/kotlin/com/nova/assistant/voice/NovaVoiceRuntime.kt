package com.nova.assistant.voice

import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.os.PowerManager
import com.nova.assistant.MainActivity
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.permissions.PermissionChecker
import com.nova.assistant.service.NovaForegroundService

/**
 * Process-wide coordinator sharing a single GeminiLiveEngine, WakeWordListener,
 * NovaConfigStore, and NovaAiClient between MainActivity and NovaForegroundService.
 *
 * Keeps "Hey Nova" wake-word listening active over other apps AND on the lock screen
 * when NovaForegroundService is running (using offline Vosk when installed, or cloud
 * verification when a Google API key is configured).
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
                        wakeWordListener.resumeAfterVoiceSession(delayMs = 2_200L)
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
                onWakeDetected = { handleWakeTriggered(ctx) },
            )
            initialized = true
        }
    }

    private fun handleWakeTriggered(ctx: Context) {
        val s = configStore.settings.value
        val pm = ctx.getSystemService(Context.POWER_SERVICE) as? PowerManager
        val km = ctx.getSystemService(Context.KEYGUARD_SERVICE) as? KeyguardManager
        val screenOff = pm?.isInteractive == false
        val locked = km?.isKeyguardLocked == true

        // Wake the screen and surface Nova cleanly over the lock screen when triggered while locked/off.
        if (screenOff || locked) {
            wakeScreenAndLaunchNova(ctx, autoStartVoice = s.googleApiKey.isNotBlank())
        }

        if (s.googleApiKey.isNotBlank() && !geminiLiveEngine.isRunning()) {
            geminiLiveEngine.start(settings = s, liveModel = s.liveModel)
        } else if (s.googleApiKey.isBlank()) {
            // WakeWordListener paused itself before invoking this callback; resume cleanly when no live session starts.
            com.nova.assistant.core.NovaStateHolder.setConnection(false, "Add your Google API key in Settings")
            wakeWordListener.resumeAfterVoiceSession(delayMs = 2_500L)
        }
    }

    @Suppress("DEPRECATION")
    fun wakeScreenAndLaunchNova(ctx: Context, autoStartVoice: Boolean = true) {
        try {
            val pm = ctx.getSystemService(Context.POWER_SERVICE) as? PowerManager
            if (pm != null && !pm.isInteractive) {
                val wl = pm.newWakeLock(
                    PowerManager.SCREEN_BRIGHT_WAKE_LOCK or
                        PowerManager.ACQUIRE_CAUSES_WAKEUP or
                        PowerManager.ON_AFTER_RELEASE,
                    "nova:lock_wake_screen",
                )
                wl.acquire(3_500L)
            }
        } catch (_: Exception) {
        }
        try {
            val intent = Intent(ctx, MainActivity::class.java).apply {
                addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK or
                        Intent.FLAG_ACTIVITY_SINGLE_TOP or
                        Intent.FLAG_ACTIVITY_CLEAR_TOP,
                )
                putExtra(MainActivity.EXTRA_AUTO_START_VOICE, autoStartVoice)
                putExtra(MainActivity.EXTRA_WAKE_FROM_LOCK, true)
            }
            ctx.startActivity(intent)
        } catch (_: Exception) {
        }
    }

    fun hasMicPermission(): Boolean {
        val ctx = appContext ?: return false
        return PermissionChecker.snapshot(ctx).microphone
    }

    private fun hasWakeEngine(): Boolean {
        val ctx = appContext ?: return false
        val hasOffline = !OfflineWakeModelManager.getReadyModelPath(ctx).isNullOrBlank()
        val hasKey = configStore.settings.value.googleApiKey.isNotBlank()
        return hasOffline || hasKey
    }

    fun shouldWakeListenNow(): Boolean {
        if (!initialized) return false
        val s = configStore.settings.value
        val activeSurface = (isMainInForeground && isMainRoute) ||
            (isOverlayRunning && (s.lockScreenWakeEnabled || !isScreenLocked()))
        return activeSurface &&
            s.wakeWordEnabled &&
            hasMicPermission() &&
            hasWakeEngine() &&
            !geminiLiveEngine.isRunning()
    }

    fun isScreenLocked(): Boolean {
        val ctx = appContext ?: return false
        val km = ctx.getSystemService(Context.KEYGUARD_SERVICE) as? KeyguardManager ?: return false
        val pm = ctx.getSystemService(Context.POWER_SERVICE) as? PowerManager
        return km.isKeyguardLocked || (pm?.isInteractive == false)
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
        val s = configStore.settings.value
        val canListen = shouldWakeListenNow()
        wakeWordListener.setForeground(canListen)
        if (canListen) {
            if (!geminiLiveEngine.isRunning()) wakeWordListener.start()
        } else if (!s.wakeWordEnabled || !hasMicPermission() || !hasWakeEngine() || (!isMainInForeground && !isOverlayRunning)) {
            wakeWordListener.stop()
        }
    }

    /** Ensures the foreground service runs when lock-screen wake word or Touch Guard is enabled. */
    fun ensureBackgroundServiceIfNeeded(context: Context) {
        ensureInit(context)
        val s = configStore.settings.value
        if ((s.wakeWordEnabled && s.lockScreenWakeEnabled) || s.touchGuardEnabled) {
            try {
                NovaForegroundService.start(context)
            } catch (_: Exception) {
            }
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
        wakeWordListener.stop()
        if (shouldWakeListenNow()) {
            wakeWordListener.start()
        }
    }
}
