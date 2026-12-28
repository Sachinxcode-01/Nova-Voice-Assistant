package com.nova.assistant.service

import android.animation.ValueAnimator
import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.SharedPreferences
import android.content.pm.ServiceInfo
import android.graphics.PixelFormat
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.provider.Settings
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.WindowInsets
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.OpenInNew
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.Stop
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.app.NotificationCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.setViewTreeLifecycleOwner
import androidx.lifecycle.setViewTreeViewModelStoreOwner
import androidx.savedstate.SavedStateRegistry
import androidx.savedstate.SavedStateRegistryController
import androidx.savedstate.SavedStateRegistryOwner
import androidx.savedstate.setViewTreeSavedStateRegistryOwner
import com.nova.assistant.MainActivity
import com.nova.assistant.NovaApp
import com.nova.assistant.calls.NovaCallTracker
import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.OrbState
import com.nova.assistant.data.OrbEdition
import com.nova.assistant.data.kNovaThemes
import com.nova.assistant.safety.SafetyGuardrail
import com.nova.assistant.safety.TouchGuardManager
import com.nova.assistant.ui.components.NovaOrb
import com.nova.assistant.ui.components.orbColorFor
import com.nova.assistant.voice.NovaVoiceRuntime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlin.math.hypot
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * Persistent foreground service hosting a modern, draggable, edge-snapping
 * glassmorphic floating AI orb with:
 * - Background "Hey Nova" wake-word coordination via NovaVoiceRuntime
 * - Single-tap voice toggle directly over other apps
 * - Long-press quick-action ring (Voice, Ask Screen, Routines, Open App, Hide)
 * - Drag-to-bottom "x" dismiss zone with haptic feedback
 * - Real WindowInsets / display-cutout safe edge clamping
 * - Live screen capture + Gemini Vision floating answer card
 */
class NovaForegroundService :
    Service(),
    LifecycleOwner,
    ViewModelStoreOwner,
    SavedStateRegistryOwner {

    companion object {
        private const val NOTIF_ID = 1001
        private const val PREFS_NAME = "nova_config_v2"
        const val ACTION_START = "com.nova.assistant.START_OVERLAY"
        const val ACTION_STOP = "com.nova.assistant.STOP_OVERLAY"

        fun start(context: Context) {
            val intent = Intent(context, NovaForegroundService::class.java).apply {
                action = ACTION_START
            }
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, NovaForegroundService::class.java))
        }
    }

    private data class OverlayStyle(
        val edition: OrbEdition = OrbEdition.NEURAL,
        val accent: Color = Color(0xFF3EE6FF),
    )

    private data class SafeBounds(
        val minX: Int,
        val maxX: Int,
        val minY: Int,
        val maxY: Int,
        val screenWidth: Int,
        val screenHeight: Int,
        val bottomInset: Int,
    )

    private sealed class ScreenAnswerState {
        data object Hidden : ScreenAnswerState()
        data object Loading : ScreenAnswerState()
        data class Result(val text: String, val isError: Boolean = false) : ScreenAnswerState()
    }

    private val lifecycleRegistry = LifecycleRegistry(this)
    private val savedStateRegistryController = SavedStateRegistryController.create(this)
    private val store = ViewModelStore()
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    override val lifecycle: Lifecycle get() = lifecycleRegistry
    override val savedStateRegistry: SavedStateRegistry get() = savedStateRegistryController.savedStateRegistry
    override val viewModelStore: ViewModelStore get() = store

    private var windowManager: WindowManager? = null
    private var overlayView: ComposeView? = null
    private var dismissView: ComposeView? = null
    private var layoutParams: WindowManager.LayoutParams? = null
    private var snapAnimator: ValueAnimator? = null
    private var prefs: SharedPreferences? = null
    private var partialWakeLock: PowerManager.WakeLock? = null
    private var screenReceiverRegistered = false

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                Intent.ACTION_SCREEN_OFF, Intent.ACTION_SCREEN_ON, Intent.ACTION_USER_PRESENT -> {
                    syncWakeLock()
                    NovaVoiceRuntime.syncWakeState()
                    if (intent.action == Intent.ACTION_SCREEN_ON || intent.action == Intent.ACTION_USER_PRESENT) {
                        context?.let {
                            TouchGuardManager.onInteraction(it, source = intent.action.orEmpty(), activePkg = "")
                        }
                    }
                    updateNotificationText()
                }
            }
        }
    }

    private fun syncWakeLock() {
        val s = NovaVoiceRuntime.configStore.settings.value
        val needLock = (s.wakeWordEnabled && s.lockScreenWakeEnabled) || s.touchGuardEnabled
        if (needLock) {
            try {
                if (partialWakeLock == null) {
                    val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
                    partialWakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "nova:bg_wake_guard").apply {
                        setReferenceCounted(false)
                    }
                }
                if (partialWakeLock?.isHeld == false) {
                    // Timed renewable cap prevents runaway battery drain if service crashes unexpectedly.
                    partialWakeLock?.acquire(4 * 60 * 60 * 1000L)
                }
            } catch (_: Exception) {
            }
        } else {
            releaseWakeLock()
        }
    }

    private fun releaseWakeLock() {
        try {
            if (partialWakeLock?.isHeld == true) partialWakeLock?.release()
        } catch (_: Exception) {
        }
    }

    private fun updateNotificationText() {
        try {
            val nm = getSystemService(android.app.NotificationManager::class.java)
            nm?.notify(NOTIF_ID, buildNotification())
        } catch (_: Exception) {
        }
    }

    private val overlayStyle = MutableStateFlow(OverlayStyle())
    private val menuExpanded = MutableStateFlow(false)
    private val snappedLeft = MutableStateFlow(true)
    private val showDismissTarget = MutableStateFlow(false)
    private val overDismissTarget = MutableStateFlow(false)
    private val screenAnswer = MutableStateFlow<ScreenAnswerState>(ScreenAnswerState.Hidden)

    private val prefsListener = SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key == "orbEdition" || key == "themeId") {
            overlayStyle.value = readOverlayStyle()
        } else if (key == "wakeWordEnabled" || key == "lockScreenWakeEnabled" || key == "touchGuardEnabled") {
            syncWakeLock()
            NovaVoiceRuntime.syncWakeState()
            updateNotificationText()
        }
    }

    override fun onCreate() {
        super.onCreate()
        savedStateRegistryController.performRestore(null)
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_CREATE)
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_START)
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_RESUME)
        windowManager = getSystemService(WINDOW_SERVICE) as WindowManager
        NovaVoiceRuntime.ensureInit(applicationContext)
        TouchGuardManager.init(applicationContext)
        prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).also {
            it.registerOnSharedPreferenceChangeListener(prefsListener)
        }
        overlayStyle.value = readOverlayStyle()
        try {
            val filter = IntentFilter().apply {
                addAction(Intent.ACTION_SCREEN_OFF)
                addAction(Intent.ACTION_SCREEN_ON)
                addAction(Intent.ACTION_USER_PRESENT)
            }
            registerReceiver(screenReceiver, filter)
            screenReceiverRegistered = true
        } catch (_: Exception) {
        }
    }

    private fun readOverlayStyle(): OverlayStyle {
        val sp = prefs ?: return OverlayStyle()
        val edition = OrbEdition.fromId(sp.getString("orbEdition", OrbEdition.NEURAL.id))
        val themeId = sp.getString("themeId", "arc") ?: "arc"
        val hex = kNovaThemes.firstOrNull { it.id == themeId }?.hex ?: 0xFF3EE6FF
        return OverlayStyle(edition = edition, accent = Color(hex))
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }

        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIF_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE,
            )
        } else {
            startForeground(NOTIF_ID, notification)
        }

        syncWakeLock()
        NovaVoiceRuntime.setOverlayRunning(true)
        if (Settings.canDrawOverlays(this)) {
            showOverlayOrb()
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun buildNotification(): Notification {
        val openIntent = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val stopIntent = PendingIntent.getService(
            this,
            1,
            Intent(this, NovaForegroundService::class.java).apply { action = ACTION_STOP },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val s = NovaVoiceRuntime.configStore.settings.value
        val parts = buildList {
            add("Floating orb")
            if (s.wakeWordEnabled && s.lockScreenWakeEnabled) add("Lock-screen Hey Nova")
            else if (s.wakeWordEnabled) add("Hey Nova")
            if (s.touchGuardEnabled) add("Touch Guard ARMED")
        }
        return NotificationCompat.Builder(this, NovaApp.FOREGROUND_CHANNEL_ID)
            .setContentTitle(if (s.touchGuardEnabled) "Nova Assistant • Touch Guard ARMED" else "Nova Assistant Active")
            .setContentText(parts.joinToString(" • "))
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(openIntent)
            .addAction(0, "Stop", stopIntent)
            .setOngoing(true)
            .build()
    }

    private fun computeSafeBounds(viewWidthPx: Int, viewHeightPx: Int): SafeBounds {
        val wm = windowManager
        val density = resources.displayMetrics.density
        val margin = (10 * density).roundToInt()
        if (wm != null) {
            val metrics = wm.currentWindowMetrics
            val insets = metrics.windowInsets.getInsetsIgnoringVisibility(
                WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout(),
            )
            val w = metrics.bounds.width()
            val h = metrics.bounds.height()
            val minX = insets.left + margin
            val maxX = (w - insets.right - viewWidthPx - margin).coerceAtLeast(minX)
            val minY = insets.top + margin
            val maxY = (h - insets.bottom - viewHeightPx - margin).coerceAtLeast(minY)
            return SafeBounds(minX, maxX, minY, maxY, w, h, insets.bottom)
        }
        val dm = resources.displayMetrics
        val minY = (44 * density).roundToInt()
        val maxY = (dm.heightPixels - viewHeightPx - (56 * density).roundToInt()).coerceAtLeast(minY)
        val maxX = (dm.widthPixels - viewWidthPx - margin).coerceAtLeast(margin)
        return SafeBounds(margin, maxX, minY, maxY, dm.widthPixels, dm.heightPixels, (40 * density).roundToInt())
    }

    private fun isInsideDismissZone(params: WindowManager.LayoutParams, viewW: Int, viewH: Int): Boolean {
        val safe = computeSafeBounds(viewW, viewH)
        val density = resources.displayMetrics.density
        val orbCx = params.x + viewW / 2f
        val orbCy = params.y + viewH / 2f
        val targetCx = safe.screenWidth / 2f
        val targetCy = safe.screenHeight - safe.bottomInset - (56f * density)
        return hypot(orbCx - targetCx, orbCy - targetCy) < (78f * density)
    }

    private fun snapToNearestEdge(params: WindowManager.LayoutParams) {
        val view = overlayView ?: return
        val wm = windowManager ?: return
        val density = resources.displayMetrics.density
        val orbWidthPx = if (view.width > 0) view.width else (84 * density).roundToInt()
        val orbHeightPx = if (view.height > 0) view.height else (84 * density).roundToInt()
        val safe = computeSafeBounds(orbWidthPx, orbHeightPx)

        val goLeft = (params.x + orbWidthPx / 2) < (safe.screenWidth / 2)
        snappedLeft.value = goLeft
        val targetX = if (goLeft) safe.minX else safe.maxX
        params.y = params.y.coerceIn(safe.minY, safe.maxY)

        snapAnimator?.cancel()
        snapAnimator = ValueAnimator.ofInt(params.x, targetX).apply {
            duration = 250L
            interpolator = DecelerateInterpolator()
            addUpdateListener { anim ->
                params.x = anim.animatedValue as Int
                overlayView?.let {
                    try {
                        wm.updateViewLayout(it, params)
                    } catch (_: Exception) {
                    }
                }
            }
            start()
        }
    }

    private fun launchMain(openRoutines: Boolean = false) {
        menuExpanded.value = false
        val intent = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            if (openRoutines) putExtra(MainActivity.EXTRA_OPEN_ROUTINES, true)
        }
        startActivity(intent)
    }

    private fun askAboutCurrentScreen() {
        menuExpanded.value = false
        val acc = NovaAccessibilityService.instance
        if (acc == null) {
            screenAnswer.value = ScreenAnswerState.Result(
                "Enable Nova Accessibility Service in Permissions to read your screen.",
                isError = true,
            )
            return
        }
        val settings = NovaVoiceRuntime.configStore.settings.value
        screenAnswer.value = ScreenAnswerState.Loading
        NovaStateHolder.setOrbState(OrbState.THINKING)
        serviceScope.launch {
            val capture = acc.captureScreenshotBase64()
            if (capture.isFailure) {
                screenAnswer.value = ScreenAnswerState.Result(
                    "Could not capture screen: ${capture.exceptionOrNull()?.message ?: "unknown error"}",
                    isError = true,
                )
                if (!NovaVoiceRuntime.geminiLiveEngine.isRunning()) NovaStateHolder.setOrbState(OrbState.IDLE)
                return@launch
            }
            val b64 = capture.getOrThrow()
            NovaVoiceRuntime.aiClient.send(
                prompt = "Briefly summarize what is on this phone screen and highlight the most useful next action or key info in 2-4 concise sentences.",
                settings = settings,
                imageBase64 = b64,
                imageMime = "image/jpeg",
            ).fold(
                onSuccess = { reply ->
                    screenAnswer.value = ScreenAnswerState.Result(reply.text)
                },
                onFailure = { err ->
                    screenAnswer.value = ScreenAnswerState.Result(
                        err.message ?: "Vision request failed",
                        isError = true,
                    )
                },
            )
            if (!NovaVoiceRuntime.geminiLiveEngine.isRunning()) NovaStateHolder.setOrbState(OrbState.IDLE)
        }
    }

    private fun copyToClipboard(text: String) {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("Nova Screen Answer", text))
    }

    private fun ensureDismissOverlay() {
        if (dismissView != null) return
        val dm = resources.displayMetrics
        val density = dm.density
        val safeBottom = computeSafeBounds(0, 0).bottomInset
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
            y = safeBottom + (28 * density).roundToInt()
        }

        val view = ComposeView(this).apply {
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnDetachedFromWindow)
            setViewTreeLifecycleOwner(this@NovaForegroundService)
            setViewTreeViewModelStoreOwner(this@NovaForegroundService)
            setViewTreeSavedStateRegistryOwner(this@NovaForegroundService)
            setContent {
                val visible by showDismissTarget.collectAsState()
                val hot by overDismissTarget.collectAsState()
                val scale by animateFloatAsState(
                    targetValue = if (hot) 1.24f else 1f,
                    animationSpec = spring(dampingRatio = Spring.DampingRatioMediumBouncy),
                    label = "dismissScale",
                )
                AnimatedVisibility(
                    visible = visible,
                    enter = fadeIn(tween(150)) + scaleIn(initialScale = 0.7f, animationSpec = tween(180)),
                    exit = fadeOut(tween(140)) + scaleOut(targetScale = 0.7f, animationSpec = tween(140)),
                ) {
                    Surface(
                        color = if (hot) Color(0xE8EF4444) else Color(0xCC090C14),
                        shape = CircleShape,
                        border = BorderStroke(
                            width = if (hot) 2.dp else 1.2.dp,
                            color = if (hot) Color.White else Color(0x88FFFFFF),
                        ),
                        modifier = Modifier
                            .size(56.dp)
                            .graphicsLayer {
                                scaleX = scale
                                scaleY = scale
                            },
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                imageVector = Icons.Outlined.Close,
                                contentDescription = "Dismiss Orb",
                                tint = Color.White,
                                modifier = Modifier.size(24.dp),
                            )
                        }
                    }
                }
            }
        }
        try {
            windowManager?.addView(view, params)
            dismissView = view
        } catch (_: Exception) {
            dismissView = null
        }
    }

    private fun showOverlayOrb() {
        if (overlayView != null) return
        ensureDismissOverlay()
        val density = resources.displayMetrics.density
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (12 * density).roundToInt()
            y = (280 * density).roundToInt()
        }
        layoutParams = params

        val view = ComposeView(this).apply {
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnDetachedFromWindow)
            setViewTreeLifecycleOwner(this@NovaForegroundService)
            setViewTreeViewModelStoreOwner(this@NovaForegroundService)
            setViewTreeSavedStateRegistryOwner(this@NovaForegroundService)

            setContent {
                val uiState by NovaStateHolder.state.collectAsState()
                val style by overlayStyle.collectAsState()
                val guardrailPrompt by SafetyGuardrail.pending.collectAsState()
                val isMenuOpen by menuExpanded.collectAsState()
                val isLeft by snappedLeft.collectAsState()
                val answer by screenAnswer.collectAsState()
                val activeCall by NovaCallTracker.incomingCall.collectAsState()
                val inCall by NovaCallTracker.inCallState.collectAsState()

                var isDragging by remember { mutableStateOf(false) }
                var isPressed by remember { mutableStateOf(false) }

                val orbScale by animateFloatAsState(
                    targetValue = when {
                        isDragging -> 1.12f
                        isPressed -> 0.92f
                        uiState.orbState != OrbState.IDLE -> 1.04f
                        else -> 1f
                    },
                    animationSpec = spring(
                        dampingRatio = Spring.DampingRatioMediumBouncy,
                        stiffness = Spring.StiffnessMedium,
                    ),
                    label = "floatingOrbScale",
                )
                val ringColor by animateColorAsState(
                    targetValue = orbColorFor(uiState.orbState, style.accent),
                    animationSpec = tween(360),
                    label = "floatingOrbRingColor",
                )

                val orbCluster: @Composable () -> Unit = {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Box(
                            modifier = Modifier
                                .graphicsLayer {
                                    scaleX = orbScale
                                    scaleY = orbScale
                                }
                                .pointerInput(Unit) {
                                    detectDragGestures(
                                        onDragStart = {
                                            snapAnimator?.cancel()
                                            menuExpanded.value = false
                                            isDragging = true
                                            showDismissTarget.value = true
                                            overDismissTarget.value = false
                                        },
                                        onDragEnd = {
                                            val shouldDismiss = overDismissTarget.value
                                            isDragging = false
                                            showDismissTarget.value = false
                                            overDismissTarget.value = false
                                            if (shouldDismiss) {
                                                stopSelf()
                                            } else {
                                                snapToNearestEdge(params)
                                            }
                                        },
                                        onDragCancel = {
                                            isDragging = false
                                            showDismissTarget.value = false
                                            overDismissTarget.value = false
                                            snapToNearestEdge(params)
                                        },
                                        onDrag = { change, dragAmount ->
                                            change.consume()
                                            params.x += dragAmount.x.roundToInt()
                                            params.y += dragAmount.y.roundToInt()
                                            overlayView?.let { v ->
                                                try {
                                                    windowManager?.updateViewLayout(v, params)
                                                } catch (_: Exception) {
                                                }
                                                val inside = isInsideDismissZone(params, v.width, v.height)
                                                if (inside && !overDismissTarget.value) {
                                                    v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                                                }
                                                overDismissTarget.value = inside
                                            }
                                        },
                                    )
                                }
                                .pointerInput(Unit) {
                                    detectTapGestures(
                                        onPress = {
                                            isPressed = true
                                            tryAwaitRelease()
                                            isPressed = false
                                        },
                                        onTap = {
                                            if (isMenuOpen) {
                                                menuExpanded.value = false
                                            } else {
                                                val toggled = NovaVoiceRuntime.toggleVoice()
                                                if (!toggled && !NovaVoiceRuntime.geminiLiveEngine.isRunning()) {
                                                    // If key/mic is missing, open the app so the user can configure it.
                                                    val s = NovaVoiceRuntime.configStore.settings.value
                                                    if (s.googleApiKey.isBlank() || !NovaVoiceRuntime.hasMicPermission()) {
                                                        launchMain()
                                                    }
                                                }
                                            }
                                        },
                                        onLongPress = {
                                            overlayView?.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                                            menuExpanded.value = !menuExpanded.value
                                        },
                                    )
                                },
                            contentAlignment = Alignment.Center,
                        ) {
                            NovaOrb(
                                state = uiState.orbState,
                                size = 76.dp,
                                edition = style.edition,
                                accentOverride = style.accent,
                                audioLevel = uiState.audioLevel,
                                dense = false,
                            )
                        }

                        AnimatedVisibility(
                            visible = uiState.orbState != OrbState.IDLE && !isMenuOpen,
                            enter = fadeIn(tween(220)) + scaleIn(initialScale = 0.85f, animationSpec = tween(220)),
                            exit = fadeOut(tween(180)) + scaleOut(targetScale = 0.85f, animationSpec = tween(180)),
                        ) {
                            FloatingStatePill(
                                state = uiState.orbState,
                                accent = ringColor,
                                audioLevel = uiState.audioLevel,
                            )
                        }
                    }
                }

                val quickMenu: @Composable () -> Unit = {
                    AnimatedVisibility(
                        visible = isMenuOpen,
                        enter = fadeIn(tween(180)) + scaleIn(initialScale = 0.82f, animationSpec = tween(200)),
                        exit = fadeOut(tween(140)) + scaleOut(targetScale = 0.82f, animationSpec = tween(150)),
                    ) {
                        Surface(
                            color = Color(0xEB070A13),
                            shape = RoundedCornerShape(16.dp),
                            border = BorderStroke(1.dp, ringColor.copy(alpha = 0.45f)),
                            shadowElevation = 10.dp,
                        ) {
                            Column(
                                modifier = Modifier.padding(6.dp),
                                verticalArrangement = Arrangement.spacedBy(2.dp),
                            ) {
                                val voiceRunning = uiState.isConnected
                                QuickMenuRow(
                                    icon = if (voiceRunning) Icons.Outlined.Stop else Icons.Outlined.Mic,
                                    label = if (voiceRunning) "Stop Voice" else "Voice",
                                    tint = if (voiceRunning) Color(0xFFFF6B6B) else ringColor,
                                    onClick = {
                                        menuExpanded.value = false
                                        NovaVoiceRuntime.toggleVoice()
                                    },
                                )
                                QuickMenuRow(
                                    icon = Icons.Outlined.Visibility,
                                    label = "Ask Screen",
                                    tint = Color(0xFF93C5FD),
                                    onClick = { askAboutCurrentScreen() },
                                )
                                QuickMenuRow(
                                    icon = Icons.Outlined.PlayArrow,
                                    label = "Routines",
                                    tint = Color(0xFF3DFFA8),
                                    onClick = { launchMain(openRoutines = true) },
                                )
                                QuickMenuRow(
                                    icon = Icons.Outlined.OpenInNew,
                                    label = "Open Nova",
                                    tint = Color.White,
                                    onClick = { launchMain() },
                                )
                                QuickMenuRow(
                                    icon = Icons.Outlined.VisibilityOff,
                                    label = "Hide Orb",
                                    tint = Color(0xFF9CA3AF),
                                    onClick = { stopSelf() },
                                )
                            }
                        }
                    }
                }

                Column(horizontalAlignment = if (isLeft) Alignment.Start else Alignment.End) {
                    if (activeCall != null) {
                        val call = activeCall!!
                        Surface(
                            color = Color(0xF2070B14),
                            shape = RoundedCornerShape(16.dp),
                            border = BorderStroke(1.5.dp, Color(0xFF3DFFA8).copy(alpha = 0.72f)),
                            shadowElevation = 10.dp,
                            modifier = Modifier
                                .padding(bottom = 8.dp)
                                .widthIn(min = 220.dp, max = 280.dp),
                        ) {
                            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Column {
                                    Text(
                                        text = "INCOMING ${call.source.uppercase()} CALL",
                                        color = Color(0xFF3DFFA8),
                                        fontWeight = FontWeight.Bold,
                                        fontSize = 10.sp,
                                    )
                                    Text(
                                        text = call.displayLabel,
                                        color = Color.White,
                                        fontWeight = FontWeight.SemiBold,
                                        fontSize = 13.5.sp,
                                    )
                                    if (call.callerNumber.isNotBlank() && call.callerNumber != call.displayLabel) {
                                        Text(text = call.callerNumber, color = Color(0xFF9CA3AF), fontSize = 11.sp)
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Button(
                                        onClick = { NovaCallTracker.answerCall(applicationContext) },
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = Color(0xFF3DFFA8),
                                            contentColor = Color.Black,
                                        ),
                                        modifier = Modifier.height(34.dp),
                                    ) {
                                        Text("Pick", fontSize = 11.sp, fontWeight = FontWeight.Bold)
                                    }
                                    Button(
                                        onClick = { NovaCallTracker.rejectCall(applicationContext) },
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = Color(0xFFEF4444),
                                            contentColor = Color.White,
                                        ),
                                        modifier = Modifier.height(34.dp),
                                    ) {
                                        Text("Reject", fontSize = 11.sp, fontWeight = FontWeight.Bold)
                                    }
                                    OutlinedButton(
                                        onClick = {
                                            val msg = NovaVoiceRuntime.configStore.settings.value.quickRejectMessage
                                            NovaCallTracker.rejectCall(applicationContext)
                                            NovaCallTracker.replyWithMessage(applicationContext, msg, call)
                                        },
                                        modifier = Modifier.height(34.dp),
                                    ) {
                                        Text("Msg", fontSize = 11.sp, color = Color.White)
                                    }
                                }
                            }
                        }
                    }
                    if (activeCall == null && inCall.active) {
                        Surface(
                            color = Color(0xF2070B14),
                            shape = RoundedCornerShape(16.dp),
                            border = BorderStroke(1.2.dp, ringColor.copy(alpha = 0.65f)),
                            shadowElevation = 10.dp,
                            modifier = Modifier
                                .padding(bottom = 8.dp)
                                .widthIn(min = 230.dp, max = 300.dp),
                        ) {
                            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text(
                                    text = "IN CALL • ${inCall.call?.displayLabel ?: "Active"}",
                                    color = ringColor,
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 10.5.sp,
                                    maxLines = 1,
                                )
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    OutlinedButton(
                                        onClick = { NovaCallTracker.toggleSpeaker(applicationContext) },
                                        modifier = Modifier.height(32.dp),
                                    ) {
                                        Text(
                                            if (inCall.speakerOn) "Spk ON" else "Speaker",
                                            fontSize = 10.sp,
                                            color = if (inCall.speakerOn) Color(0xFF3DFFA8) else Color.White,
                                        )
                                    }
                                    OutlinedButton(
                                        onClick = { NovaCallTracker.toggleMute(applicationContext) },
                                        modifier = Modifier.height(32.dp),
                                    ) {
                                        Text(
                                            if (inCall.muted) "Unmute" else "Mute",
                                            fontSize = 10.sp,
                                            color = if (inCall.muted) Color(0xFFFFC247) else Color.White,
                                        )
                                    }
                                    OutlinedButton(
                                        onClick = { NovaCallTracker.toggleCallRecord(applicationContext) },
                                        modifier = Modifier.height(32.dp),
                                    ) {
                                        Text(
                                            if (inCall.recording) "Stop Rec" else "Record",
                                            fontSize = 10.sp,
                                            color = if (inCall.recording) Color(0xFFFF6B6B) else Color.White,
                                        )
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    OutlinedButton(
                                        onClick = { NovaCallTracker.openDialpad(applicationContext) },
                                        modifier = Modifier.height(32.dp),
                                    ) {
                                        Text("Dialpad", fontSize = 10.sp, color = Color.White)
                                    }
                                    Button(
                                        onClick = { NovaCallTracker.rejectCall(applicationContext) },
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = Color(0xFFEF4444),
                                            contentColor = Color.White,
                                        ),
                                        modifier = Modifier.height(32.dp),
                                    ) {
                                        Text("End Call", fontSize = 10.sp, fontWeight = FontWeight.Bold)
                                    }
                                }
                            }
                        }
                    }
                    if (guardrailPrompt != null) {
                        val prompt = guardrailPrompt!!
                        Surface(
                            color = Color(0xF01C1208),
                            shape = RoundedCornerShape(14.dp),
                            border = BorderStroke(1.5.dp, Color(0xFFFFC247)),
                            modifier = Modifier
                                .padding(bottom = 8.dp)
                                .widthIn(max = 260.dp),
                        ) {
                            Column(modifier = Modifier.padding(10.dp)) {
                                Text(
                                    text = "SAFETY CHECK: ${prompt.action}",
                                    color = Color(0xFFFFC247),
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 11.sp,
                                )
                                Text(
                                    text = prompt.reason,
                                    color = Color.White,
                                    fontSize = 10.5.sp,
                                    modifier = Modifier.padding(top = 3.dp, bottom = 6.dp),
                                )
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedButton(onClick = { SafetyGuardrail.deny() }) {
                                        Text("Deny", fontSize = 10.sp, color = Color(0xFFFF5252))
                                    }
                                    Spacer(modifier = Modifier.width(2.dp))
                                    Button(
                                        onClick = { SafetyGuardrail.confirm() },
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = Color(0xFF3DFFA8),
                                            contentColor = Color.Black,
                                        ),
                                    ) {
                                        Text("Allow", fontSize = 10.sp, fontWeight = FontWeight.Bold)
                                    }
                                }
                            }
                        }
                    }

                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        if (isLeft) {
                            orbCluster()
                            quickMenu()
                        } else {
                            quickMenu()
                            orbCluster()
                        }
                    }

                    // Compact floating card for "Ask About This Screen" results.
                    AnimatedVisibility(
                        visible = answer !is ScreenAnswerState.Hidden,
                        enter = fadeIn(tween(200)) + scaleIn(initialScale = 0.9f, animationSpec = tween(200)),
                        exit = fadeOut(tween(150)) + scaleOut(targetScale = 0.9f, animationSpec = tween(150)),
                    ) {
                        Surface(
                            color = Color(0xF0070A13),
                            shape = RoundedCornerShape(14.dp),
                            border = BorderStroke(
                                1.dp,
                                if (answer is ScreenAnswerState.Result && (answer as ScreenAnswerState.Result).isError) {
                                    Color(0xFFEF4444).copy(alpha = 0.65f)
                                } else {
                                    ringColor.copy(alpha = 0.55f)
                                },
                            ),
                            shadowElevation = 10.dp,
                            modifier = Modifier
                                .padding(top = 8.dp)
                                .widthIn(min = 210.dp, max = 270.dp),
                        ) {
                            Column(modifier = Modifier.padding(12.dp)) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    modifier = Modifier.widthIn(min = 186.dp, max = 246.dp),
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                                    ) {
                                        Icon(
                                            imageVector = Icons.Outlined.AutoAwesome,
                                            contentDescription = null,
                                            tint = ringColor,
                                            modifier = Modifier.size(14.dp),
                                        )
                                        Text(
                                            text = "Screen Insight",
                                            color = Color.White,
                                            fontSize = 11.5.sp,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                    }
                                    Spacer(modifier = Modifier.width(8.dp))
                                    Icon(
                                        imageVector = Icons.Outlined.Close,
                                        contentDescription = "Close",
                                        tint = Color(0xFF9CA3AF),
                                        modifier = Modifier
                                            .size(16.dp)
                                            .clickable { screenAnswer.value = ScreenAnswerState.Hidden },
                                    )
                                }
                                Spacer(modifier = Modifier.height(6.dp))
                                when (val cur = answer) {
                                    ScreenAnswerState.Loading -> {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        ) {
                                            CircularProgressIndicator(
                                                color = ringColor,
                                                strokeWidth = 2.dp,
                                                modifier = Modifier.size(14.dp),
                                            )
                                            Text("Analyzing screen...", color = Color(0xFFD1D5DB), fontSize = 11.5.sp)
                                        }
                                    }
                                    is ScreenAnswerState.Result -> {
                                        Text(
                                            text = cur.text,
                                            color = Color(0xFFF3F4F6),
                                            fontSize = 11.5.sp,
                                            lineHeight = 16.sp,
                                            modifier = Modifier
                                                .height(if (cur.text.length > 220) 110.dp else androidx.compose.ui.unit.Dp.Unspecified)
                                                .verticalScroll(rememberScrollState()),
                                        )
                                        if (!cur.isError) {
                                            Spacer(modifier = Modifier.height(8.dp))
                                            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                                Row(
                                                    verticalAlignment = Alignment.CenterVertically,
                                                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                                                    modifier = Modifier.clickable { copyToClipboard(cur.text) },
                                                ) {
                                                    Icon(Icons.Outlined.ContentCopy, contentDescription = "Copy", tint = ringColor, modifier = Modifier.size(13.dp))
                                                    Text("Copy", color = ringColor, fontSize = 10.5.sp, fontWeight = FontWeight.Medium)
                                                }
                                                Row(
                                                    verticalAlignment = Alignment.CenterVertically,
                                                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                                                    modifier = Modifier.clickable { launchMain() },
                                                ) {
                                                    Icon(Icons.Outlined.OpenInNew, contentDescription = "Open", tint = Color(0xFFD1D5DB), modifier = Modifier.size(13.dp))
                                                    Text("Open Nova", color = Color(0xFFD1D5DB), fontSize = 10.5.sp)
                                                }
                                            }
                                        }
                                    }
                                    ScreenAnswerState.Hidden -> Unit
                                }
                            }
                        }
                    }
                }
            }
        }

        try {
            windowManager?.addView(view, params)
            overlayView = view
            NovaStateHolder.setOverlayActive(true)
        } catch (_: Exception) {
            overlayView = null
            NovaStateHolder.setOverlayActive(false)
        }
    }

    override fun onDestroy() {
        snapAnimator?.cancel()
        snapAnimator = null
        prefs?.unregisterOnSharedPreferenceChangeListener(prefsListener)
        prefs = null
        if (screenReceiverRegistered) {
            try { unregisterReceiver(screenReceiver) } catch (_: Exception) {}
            screenReceiverRegistered = false
        }
        releaseWakeLock()
        NovaVoiceRuntime.setOverlayRunning(false)
        serviceScope.cancel()
        dismissView?.let {
            try {
                windowManager?.removeView(it)
            } catch (_: Exception) {
            }
        }
        dismissView = null
        overlayView?.let {
            try {
                windowManager?.removeView(it)
            } catch (_: Exception) {
            }
        }
        overlayView = null
        NovaStateHolder.setOverlayActive(false)
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_PAUSE)
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_STOP)
        lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_DESTROY)
        store.clear()
        super.onDestroy()
    }
}

@Composable
private fun QuickMenuRow(
    icon: ImageVector,
    label: String,
    tint: Color,
    onClick: () -> Unit,
) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 7.dp),
    ) {
        Icon(icon, contentDescription = label, tint = tint, modifier = Modifier.size(16.dp))
        Text(text = label, color = Color.White, fontSize = 11.5.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun FloatingStatePill(
    state: OrbState,
    accent: Color,
    audioLevel: Float,
) {
    val label = when (state) {
        OrbState.LISTENING -> "Listening"
        OrbState.THINKING -> "Thinking"
        OrbState.EXECUTING -> "Running"
        OrbState.IDLE -> ""
    }
    val eqTransition = rememberInfiniteTransition(label = "floatingPillEq")
    val phase by eqTransition.animateFloat(
        initialValue = 0f,
        targetValue = 6.28318f,
        animationSpec = infiniteRepeatable(
            animation = tween(900, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "floatingPillPhase",
    )

    Surface(
        color = Color(0xD9060913),
        shape = RoundedCornerShape(999.dp),
        border = BorderStroke(1.dp, accent.copy(alpha = 0.55f)),
        shadowElevation = 6.dp,
        modifier = Modifier.padding(top = 2.dp),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            val boost = audioLevel.coerceIn(0f, 1f)
            for (i in 0 until 3) {
                val h = 4f + ((sin(phase + i * 1.4f) * 0.5f + 0.5f) * (5f + boost * 5f))
                Box(
                    modifier = Modifier
                        .width(2.5.dp)
                        .height(h.dp)
                        .clip(CircleShape)
                        .background(accent),
                )
            }
            Spacer(modifier = Modifier.width(3.dp))
            Text(
                text = label,
                color = Color.White,
                fontSize = 10.sp,
                fontWeight = FontWeight.Medium,
            )
        }
    }
}
