package com.nova.assistant

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.nova.assistant.data.kNovaThemes
import com.nova.assistant.livekit.NovaLiveKitManager
import com.nova.assistant.notifications.NovaSmartReader
import com.nova.assistant.permissions.PermissionChecker
import com.nova.assistant.ui.auth.LoginGateScreen
import com.nova.assistant.ui.main.MainScreen
import com.nova.assistant.ui.onboarding.OnboardingScreen
import com.nova.assistant.ui.splash.SplashScreen
import com.nova.assistant.ui.theme.NovaBackground
import com.nova.assistant.ui.theme.NovaTheme
import com.nova.assistant.voice.NovaVoiceRuntime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

private enum class AppRoute { SPLASH, LOGIN, ONBOARDING, MAIN }

class MainActivity : ComponentActivity() {
    companion object {
        const val EXTRA_AUTO_START_VOICE = "com.nova.assistant.AUTO_START_VOICE"
        const val EXTRA_OPEN_ROUTINES = "com.nova.assistant.OPEN_ROUTINES"
        const val EXTRA_OPEN_CRICKET = "com.nova.assistant.OPEN_CRICKET"
    }

    private lateinit var liveKitManager: NovaLiveKitManager
    private var pendingAutoStartVoice by mutableStateOf(false)
    private var pendingOpenRoutines by mutableStateOf(false)
    private var pendingOpenCricket by mutableStateOf(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        pendingAutoStartVoice = intent?.getBooleanExtra(EXTRA_AUTO_START_VOICE, false) == true
        pendingOpenRoutines = intent?.getBooleanExtra(EXTRA_OPEN_ROUTINES, false) == true
        pendingOpenCricket = intent?.getBooleanExtra(EXTRA_OPEN_CRICKET, false) == true
        // Consume one-shot launch extras so Activity recreation never directly restarts voice.
        intent?.removeExtra(EXTRA_AUTO_START_VOICE)
        intent?.removeExtra(EXTRA_OPEN_ROUTINES)
        intent?.removeExtra(EXTRA_OPEN_CRICKET)

        NovaVoiceRuntime.ensureInit(applicationContext)
        liveKitManager = NovaLiveKitManager(applicationContext)
        val configStore = NovaVoiceRuntime.configStore
        val geminiLiveEngine = NovaVoiceRuntime.geminiLiveEngine
        val aiClient = NovaVoiceRuntime.aiClient

        setContent {
            val settings by configStore.settings.collectAsState()
            val accent = Color(kNovaThemes.firstOrNull { it.id == settings.themeId }?.hex ?: 0xFF3EE6FF)

            NovaTheme(accent = accent) {
                var permissions by remember { mutableStateOf(PermissionChecker.snapshot(this)) }
                var route by remember { mutableStateOf(AppRoute.SPLASH) }
                val lifecycleOwner = LocalLifecycleOwner.current

                LaunchedEffect(route, pendingAutoStartVoice, permissions.microphone, settings.googleApiKey) {
                    if (route == AppRoute.MAIN && pendingAutoStartVoice) {
                        pendingAutoStartVoice = false
                        if (permissions.microphone && settings.googleApiKey.isNotBlank() && !geminiLiveEngine.isRunning()) {
                            geminiLiveEngine.start(settings = settings, liveModel = settings.liveModel)
                        }
                    }
                }

                // Google sign-in is mandatory: if the session ends or is cleared, return to the login gate.
                LaunchedEffect(settings.isGoogleSignedIn, route) {
                    if (!settings.isGoogleSignedIn && (route == AppRoute.MAIN || route == AppRoute.ONBOARDING)) {
                        route = AppRoute.LOGIN
                    }
                }

                // Keep shared wake-word listener synced with route, Settings toggle & permission state.
                LaunchedEffect(route, settings.wakeWordEnabled, permissions.microphone, settings.googleApiKey) {
                    NovaVoiceRuntime.setMainState(
                        inForeground = lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED),
                        onMainRoute = route == AppRoute.MAIN,
                    )
                }

                // Update foreground state cleanly; background wake stays active when the floating orb runs.
                DisposableEffect(lifecycleOwner, route) {
                    val observer = LifecycleEventObserver { _, event ->
                        when (event) {
                            Lifecycle.Event.ON_RESUME -> {
                                permissions = PermissionChecker.snapshot(this@MainActivity)
                                NovaVoiceRuntime.setMainState(inForeground = true, onMainRoute = route == AppRoute.MAIN)
                            }
                            Lifecycle.Event.ON_PAUSE -> {
                                NovaVoiceRuntime.setMainState(inForeground = false, onMainRoute = route == AppRoute.MAIN)
                            }
                            else -> Unit
                        }
                    }
                    lifecycleOwner.lifecycle.addObserver(observer)
                    onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
                }

                Surface(modifier = Modifier.fillMaxSize(), color = NovaBackground) {
                    AnimatedContent(
                        targetState = route,
                        transitionSpec = {
                            (fadeIn(tween(420)) + scaleIn(initialScale = 0.97f, animationSpec = tween(420))) togetherWith
                                fadeOut(tween(260))
                        },
                        label = "appRouteTransition",
                    ) { current ->
                        when (current) {
                            AppRoute.SPLASH -> SplashScreen(
                                assistantName = settings.assistantName,
                                accent = accent,
                                edition = settings.orbEdition,
                                onFinished = {
                                    permissions = PermissionChecker.snapshot(this@MainActivity)
                                    route = when {
                                        !settings.isGoogleSignedIn -> AppRoute.LOGIN
                                        permissions.allCoreGranted -> AppRoute.MAIN
                                        else -> AppRoute.ONBOARDING
                                    }
                                },
                            )
                            AppRoute.LOGIN -> LoginGateScreen(
                                configStore = configStore,
                                settings = settings,
                                accent = accent,
                                onSignedIn = {
                                    permissions = PermissionChecker.snapshot(this@MainActivity)
                                    route = if (permissions.allCoreGranted) AppRoute.MAIN else AppRoute.ONBOARDING
                                },
                            )
                            AppRoute.ONBOARDING -> OnboardingScreen(
                                configStore = configStore,
                                settings = settings,
                                permissions = permissions,
                                accent = accent,
                                onRefreshPermissions = {
                                    permissions = PermissionChecker.snapshot(this@MainActivity)
                                },
                                onContinue = {
                                    route = if (settings.isGoogleSignedIn) AppRoute.MAIN else AppRoute.LOGIN
                                },
                            )
                            AppRoute.MAIN -> MainScreen(
                                configStore = configStore,
                                geminiLiveEngine = geminiLiveEngine,
                                liveKitManager = liveKitManager,
                                aiClient = aiClient,
                                openRoutinesOnStart = pendingOpenRoutines,
                                onRoutinesRequestConsumed = { pendingOpenRoutines = false },
                                openCricketOnStart = pendingOpenCricket,
                                onCricketRequestConsumed = { pendingOpenCricket = false },
                                onOpenPermissions = { route = AppRoute.ONBOARDING },
                            )
                        }
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra(EXTRA_AUTO_START_VOICE, false)) {
            pendingAutoStartVoice = true
            intent.removeExtra(EXTRA_AUTO_START_VOICE)
        }
        if (intent.getBooleanExtra(EXTRA_OPEN_ROUTINES, false)) {
            pendingOpenRoutines = true
            intent.removeExtra(EXTRA_OPEN_ROUTINES)
        }
        if (intent.getBooleanExtra(EXTRA_OPEN_CRICKET, false)) {
            pendingOpenCricket = true
            intent.removeExtra(EXTRA_OPEN_CRICKET)
        }
    }

    override fun onDestroy() {
        NovaVoiceRuntime.setMainState(inForeground = false, onMainRoute = false)
        if (!NovaVoiceRuntime.isOverlayRunning) {
            NovaVoiceRuntime.wakeWordListener.stop()
            NovaVoiceRuntime.geminiLiveEngine.stop()
        }
        NovaSmartReader.shutdown()
        CoroutineScope(Dispatchers.IO).launch { liveKitManager.disconnect() }
        super.onDestroy()
    }
}
