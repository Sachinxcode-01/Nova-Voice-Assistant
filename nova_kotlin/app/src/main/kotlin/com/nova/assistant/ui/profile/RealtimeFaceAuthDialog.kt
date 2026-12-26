package com.nova.assistant.ui.profile

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.os.Handler
import android.os.HandlerThread
import android.view.Surface
import android.view.TextureView
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material.icons.outlined.Key
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.Warning
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.data.SpeakerIdentity
import com.nova.assistant.safety.OwnerSecurityManager
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.theme.ShadcnTokens
import com.nova.assistant.verification.FaceMatchEvaluator
import com.nova.assistant.verification.LightingCondition
import com.nova.assistant.verification.NormalizedFaceBox
import com.nova.assistant.verification.OwnerFaceDetector
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

private enum class AuthPhase { SCANNING, VERIFIED_OWNER, VERIFIED_GUEST, FAILED, PIN_UNLOCK }

/**
 * Compact live verified session strip for Voice Home and Profile.
 * Displays real-time session countdown, lock button, or 1-tap Live Face ID launch.
 */
@Composable
fun VerifiedPresenceBanner(
    settings: NovaAppSettings,
    onOpenFaceAuth: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val snap by OwnerVerificationStore.snapshot.collectAsState()
    if (!settings.userVerificationEnabled || !snap.hasAnyEnrollment) return

    var nowMs by remember { mutableStateOf(System.currentTimeMillis()) }
    LaunchedEffect(snap.state.sessionExpiresAtMs, snap.lockoutUntilMs, snap.state.identity, settings.oneTimeVerifyMode) {
        OwnerVerificationStore.setSessionTtlMinutes(if (settings.oneTimeVerifyMode) 0 else settings.verifySessionTtlMin)
        while (isActive) {
            nowMs = System.currentTimeMillis()
            if (!settings.oneTimeVerifyMode) OwnerVerificationStore.refreshIfExpired(nowMs)
            delay(1_000L)
        }
    }

    val isOwnerActive = snap.state.isSessionActive(nowMs) ||
        (settings.oneTimeVerifyMode && snap.oneTimeOwnerVerified && snap.state.isOwnerVerified)
    val remaining = snap.state.remainingSec(nowMs)
    val tone = when {
        snap.isLockedOut -> ShadcnTokens.Destructive
        isOwnerActive -> ShadcnTokens.Success
        snap.state.identity == SpeakerIdentity.KNOWN_USER -> Color(0xFF38BDF8)
        else -> ShadcnTokens.Warning
    }

    val statusText = when {
        snap.isLockedOut -> "Locked • ${snap.lockoutRemainingSec}s"
        isOwnerActive && settings.oneTimeVerifyMode -> "${snap.state.displayName.ifBlank { settings.ownerName }} • Verified (Update anytime)"
        isOwnerActive && remaining >= 0 -> "${snap.state.displayName.ifBlank { settings.ownerName }} • ${formatMmSs(remaining)}"
        isOwnerActive -> "${snap.state.displayName.ifBlank { settings.ownerName }} • Verified"
        snap.state.identity == SpeakerIdentity.KNOWN_USER -> "Guest: ${snap.state.displayName}"
        snap.state.method == "expired" -> "Session expired — Verify"
        snap.state.method == "manual_lock" -> "Owner locked — Verify"
        else -> "Verify owner with Face ID"
    }

    Surface(
        color = tone.copy(alpha = 0.10f),
        shape = RoundedCornerShape(999.dp),
        border = BorderStroke(1.dp, tone.copy(alpha = 0.35f)),
        modifier = modifier
            .fillMaxWidth()
            .clickable { onOpenFaceAuth() },
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Box(
                modifier = Modifier
                    .size(7.dp)
                    .clip(CircleShape)
                    .background(tone),
            )
            Icon(
                imageVector = if (isOwnerActive) Icons.Outlined.VerifiedUser else Icons.Outlined.Face,
                contentDescription = null,
                tint = tone,
                modifier = Modifier.size(15.dp),
            )
            Text(
                text = statusText,
                fontSize = 11.5.sp,
                fontWeight = FontWeight.Medium,
                color = ShadcnTokens.Foreground,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (isOwnerActive) {
                Text(
                    text = "Lock",
                    fontSize = 11.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = tone,
                    modifier = Modifier
                        .clip(RoundedCornerShape(999.dp))
                        .background(tone.copy(alpha = 0.14f))
                        .clickable { OwnerVerificationStore.lockNow() }
                        .padding(horizontal = 10.dp, vertical = 3.dp),
                )
            } else {
                Text(
                    text = "Face ID",
                    fontSize = 11.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = tone,
                    modifier = Modifier
                        .clip(RoundedCornerShape(999.dp))
                        .background(tone.copy(alpha = 0.14f))
                        .clickable { onOpenFaceAuth() }
                        .padding(horizontal = 10.dp, vertical = 3.dp),
                )
            }
        }
    }
}

/**
 * Real-time live Camera2 Face ID authentication modal with:
 *  - Live front-camera TextureView preview + dynamic face-tracking brackets
 *  - Animated scan sweep line + real-time Lighting, Liveness, Match% & Stability HUD
 *  - Multi-frame motion liveness + 2-frame temporal confirmation
 *  - Modern Post-Verification Dashboard (unlocked capabilities, live timer, Start Voice, Lock Now)
 *  - Unknown fallback with Retry + Owner PIN unlock
 */
@Composable
fun RealtimeFaceAuthDialog(
    settings: NovaAppSettings,
    onDismiss: () -> Unit,
    onStartVoiceAfterVerify: (() -> Unit)? = null,
    onVerifiedToast: (String) -> Unit = {},
) {
    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val snap by OwnerVerificationStore.snapshot.collectAsState()

    var hasCamPerm by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED,
        )
    }
    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasCamPerm = granted
    }
    LaunchedEffect(Unit) {
        if (!hasCamPerm) permLauncher.launch(Manifest.permission.CAMERA)
        OwnerVerificationStore.setSessionTtlMinutes(if (settings.oneTimeVerifyMode) 0 else settings.verifySessionTtlMin)
    }

    var phase by remember { mutableStateOf(AuthPhase.SCANNING) }
    var scanHint by remember { mutableStateOf("Look straight at the camera") }
    var matchPct by remember { mutableIntStateOf(0) }
    var livenessPct by remember { mutableIntStateOf(0) }
    var stableFrames by remember { mutableIntStateOf(0) }
    var lighting by remember { mutableStateOf(LightingCondition.GOOD) }
    var faceBox by remember { mutableStateOf<NormalizedFaceBox?>(null) }
    var verifiedName by remember { mutableStateOf(settings.ownerName) }
    var verifiedMethod by remember { mutableStateOf("Live Face ID") }
    var cameraError by remember { mutableStateOf<String?>(null) }
    var pinDraft by remember { mutableStateOf("") }
    var pinError by remember { mutableStateOf("") }
    var retryCounter by remember { mutableIntStateOf(0) }
    var verifiedNowTick by remember { mutableStateOf(System.currentTimeMillis()) }

    val ownerPhotoBmp = remember(snap.ownerProfile?.photoPath) {
        OwnerFaceDetector.loadSavedPhoto(snap.ownerProfile?.photoPath.orEmpty())
    }

    val evaluator = remember { FaceMatchEvaluator(matchThreshold = 0.58f, requiredStableFrames = 2) }
    var textureViewRef by remember { mutableStateOf<TextureView?>(null) }

    LaunchedEffect(phase) {
        if (phase == AuthPhase.VERIFIED_OWNER) {
            while (isActive) {
                verifiedNowTick = System.currentTimeMillis()
                delay(1_000L)
            }
        }
    }

    // Live frame analysis loop (runs every 280ms off the main thread while scanning).
    LaunchedEffect(hasCamPerm, phase, retryCounter, textureViewRef) {
        if (!hasCamPerm || phase != AuthPhase.SCANNING) return@LaunchedEffect
        evaluator.reset()
        var prevGray: FloatArray? = null
        var sawMovement = false
        var framesAnalyzed = 0

        // Give camera preview a moment to warm up exposure.
        delay(450L)

        while (isActive && phase == AuthPhase.SCANNING) {
            val tv = textureViewRef
            if (tv != null && tv.isAvailable) {
                val frame = runCatching { tv.getBitmap(360, 480) }.getOrNull()
                if (frame != null) {
                    val outcome = withContext(Dispatchers.Default) {
                        val analysis = OwnerFaceDetector.analyzeLiveFrame(frame)
                        val delta = FaceMatchEvaluator.motionDelta(prevGray, analysis.gray16)
                        prevGray = analysis.gray16
                        // Natural hand/head micro-motion typically registers >= 1.4 avg luminance delta.
                        if (framesAnalyzed >= 1 && delta >= 1.15f) sawMovement = true
                        framesAnalyzed++

                        val matchPair = analysis.signature?.let { OwnerVerificationStore.bestFaceMatch(it) }
                        val bestUser = matchPair?.first
                        val bestScore = matchPair?.second ?: 0f
                        val livenessOk = !settings.livenessCheckEnabled || analysis.liveness.passed
                        val motionOk = !settings.livenessCheckEnabled || sawMovement || framesAnalyzed <= 2
                        val decision = if (analysis.faceBox == null || analysis.signature == null) {
                            evaluator.onNoFace()
                        } else {
                            evaluator.pushFrame(
                                score = bestScore,
                                matchedName = bestUser?.name.orEmpty(),
                                isOwner = bestUser?.isOwner == true,
                                livenessPassed = livenessOk,
                                motionDetected = motionOk,
                            )
                        }
                        Triple(analysis, decision, bestUser)
                    }

                    val (analysis, decision, bestUser) = outcome
                    faceBox = analysis.faceBox
                    lighting = analysis.lighting
                    livenessPct = analysis.liveness.scorePct
                    matchPct = decision.smoothedScorePct
                    stableFrames = decision.stableMatches

                    when (decision.status) {
                        FaceMatchEvaluator.ScanStatus.NO_FACE -> {
                            scanHint = when (analysis.lighting) {
                                LightingCondition.TOO_DARK -> "Too dark — face a light source"
                                LightingCondition.OVEREXPOSED -> "Too bright — reduce glare"
                                LightingCondition.GOOD -> "Center your face inside the frame"
                            }
                        }
                        FaceMatchEvaluator.ScanStatus.SPOOF_OR_BLUR -> {
                            scanHint = analysis.liveness.reason
                        }
                        FaceMatchEvaluator.ScanStatus.SCANNING -> {
                            scanHint = if (decision.stableMatches == 1) {
                                "Hold still — confirming (${decision.smoothedScorePct}%)..."
                            } else if (!sawMovement && settings.livenessCheckEnabled) {
                                "Blink or tilt slightly for liveness check"
                            } else {
                                "Scanning face (${decision.smoothedScorePct}%)..."
                            }
                        }
                        FaceMatchEvaluator.ScanStatus.OWNER_CONFIRMED -> {
                            val name = bestUser?.name ?: settings.ownerName
                            OwnerVerificationStore.verifyFace(
                                bitmap = frame,
                                method = "realtime_face",
                                checkLiveness = settings.livenessCheckEnabled,
                            )
                            // Ensure confirmed state reflects evaluator match cleanly.
                            OwnerVerificationStore.recordState(
                                identity = SpeakerIdentity.OWNER,
                                name = name,
                                confidencePct = decision.smoothedScorePct,
                                method = "realtime_face",
                                livenessPct = analysis.liveness.scorePct,
                                livenessPassed = true,
                                livenessNote = "Live multi-frame verified",
                            )
                            verifiedName = name
                            verifiedMethod = "Live Face ID"
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            onVerifiedToast("Owner verified (${decision.smoothedScorePct}%)")
                            phase = AuthPhase.VERIFIED_OWNER
                        }
                        FaceMatchEvaluator.ScanStatus.GUEST_CONFIRMED -> {
                            val name = bestUser?.name ?: "Guest"
                            OwnerVerificationStore.recordState(
                                identity = SpeakerIdentity.KNOWN_USER,
                                name = name,
                                confidencePct = decision.smoothedScorePct,
                                method = "realtime_face",
                                livenessPct = analysis.liveness.scorePct,
                                livenessPassed = true,
                                livenessNote = "Known guest verified",
                            )
                            verifiedName = name
                            verifiedMethod = "Live Face ID"
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            onVerifiedToast("Guest detected: $name")
                            phase = AuthPhase.VERIFIED_GUEST
                        }
                        FaceMatchEvaluator.ScanStatus.UNKNOWN_CONFIRMED -> {
                            OwnerVerificationStore.verifyFace(
                                bitmap = frame,
                                method = "realtime_face",
                                checkLiveness = settings.livenessCheckEnabled,
                            )
                            scanHint = "Face did not match ${settings.ownerName}"
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            phase = AuthPhase.FAILED
                        }
                    }
                    frame.recycle()
                }
            }
            delay(280L)
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            color = ShadcnTokens.Card,
            shape = RoundedCornerShape(20.dp),
            border = BorderStroke(1.dp, ShadcnTokens.BorderStrong),
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        ) {
            AnimatedContent(
                targetState = phase,
                transitionSpec = {
                    (fadeIn(tween(240)) + scaleIn(initialScale = 0.96f, animationSpec = tween(240))) togetherWith
                        fadeOut(tween(180))
                },
                label = "faceAuthPhase",
            ) { current ->
                when (current) {
                    AuthPhase.SCANNING -> ScanningContent(
                        settings = settings,
                        hasCamPerm = hasCamPerm,
                        cameraError = cameraError,
                        scanHint = scanHint,
                        matchPct = matchPct,
                        livenessPct = livenessPct,
                        stableFrames = stableFrames,
                        lighting = lighting,
                        faceBox = faceBox,
                        onTextureReady = { textureViewRef = it },
                        onCameraError = { cameraError = it },
                        onRequestPerm = { permLauncher.launch(Manifest.permission.CAMERA) },
                        onOpenPin = {
                            pinError = ""
                            phase = AuthPhase.PIN_UNLOCK
                        },
                        onClose = onDismiss,
                    )

                    AuthPhase.VERIFIED_OWNER -> VerifiedDashboardContent(
                        name = verifiedName,
                        ownerBitmap = ownerPhotoBmp,
                        matchPct = matchPct.coerceAtLeast(snap.state.confidencePct),
                        livenessPct = livenessPct.coerceAtLeast(snap.state.livenessPct),
                        method = verifiedMethod,
                        remainingSec = snap.state.remainingSec(verifiedNowTick),
                        onStartVoice = onStartVoiceAfterVerify?.let { fn ->
                            {
                                onDismiss()
                                fn()
                            }
                        },
                        onLockNow = {
                            OwnerVerificationStore.lockNow()
                            onDismiss()
                        },
                        onDone = onDismiss,
                    )

                    AuthPhase.VERIFIED_GUEST -> GuestVerifiedContent(
                        name = verifiedName,
                        matchPct = matchPct.coerceAtLeast(snap.state.confidencePct),
                        onRetryOwner = {
                            retryCounter++
                            phase = AuthPhase.SCANNING
                        },
                        onOpenPin = {
                            pinError = ""
                            phase = AuthPhase.PIN_UNLOCK
                        },
                        onClose = onDismiss,
                    )

                    AuthPhase.FAILED -> FailedContent(
                        hint = scanHint,
                        hasPin = settings.ownerPinHash.isNotBlank(),
                        isLockedOut = snap.isLockedOut,
                        lockoutSec = snap.lockoutRemainingSec,
                        onRetry = {
                            retryCounter++
                            matchPct = 0
                            stableFrames = 0
                            scanHint = "Look straight at the camera"
                            phase = AuthPhase.SCANNING
                        },
                        onOpenPin = {
                            pinError = ""
                            phase = AuthPhase.PIN_UNLOCK
                        },
                        onClose = onDismiss,
                    )

                    AuthPhase.PIN_UNLOCK -> PinUnlockContent(
                        pin = pinDraft,
                        error = pinError,
                        onPinChange = { s ->
                            pinDraft = s.filter { it.isDigit() }.take(6)
                            pinError = ""
                        },
                        onSubmit = {
                            if (OwnerSecurityManager.verifyPin(pinDraft, settings.ownerPinHash)) {
                                val ownerName = snap.ownerProfile?.name ?: settings.ownerName
                                OwnerVerificationStore.unlockWithPin(ownerName)
                                verifiedName = ownerName
                                verifiedMethod = "Owner PIN"
                                matchPct = 100
                                livenessPct = 100
                                pinDraft = ""
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                onVerifiedToast("Unlocked with PIN")
                                phase = AuthPhase.VERIFIED_OWNER
                            } else {
                                pinError = "Incorrect PIN. Try again."
                            }
                        },
                        onBack = {
                            pinDraft = ""
                            phase = AuthPhase.SCANNING
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun ScanningContent(
    settings: NovaAppSettings,
    hasCamPerm: Boolean,
    cameraError: String?,
    scanHint: String,
    matchPct: Int,
    livenessPct: Int,
    stableFrames: Int,
    lighting: LightingCondition,
    faceBox: NormalizedFaceBox?,
    onTextureReady: (TextureView) -> Unit,
    onCameraError: (String?) -> Unit,
    onRequestPerm: () -> Unit,
    onOpenPin: () -> Unit,
    onClose: () -> Unit,
) {
    val context = LocalContext.current
    val inf = rememberInfiniteTransition(label = "scanSweep")
    val sweep by inf.animateFloat(
        initialValue = 0.08f,
        targetValue = 0.92f,
        animationSpec = infiniteRepeatable(tween(1700, easing = LinearEasing), RepeatMode.Reverse),
        label = "sweepY",
    )
    val animatedMatch by animateFloatAsState(targetValue = matchPct / 100f, label = "matchGauge")
    val ringColor = when {
        matchPct >= 58 -> ShadcnTokens.Success
        lighting != LightingCondition.GOOD -> ShadcnTokens.Warning
        else -> Color(0xFF38BDF8)
    }

    Column(
        modifier = Modifier.padding(18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column {
                Text("Live Face ID", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                Text("Verifying ${settings.ownerName}", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
            }
            IconButton(onClick = onClose) {
                Icon(Icons.Outlined.Close, contentDescription = "Close", tint = ShadcnTokens.MutedForeground)
            }
        }

        // Live Camera2 Viewfinder
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .fillMaxWidth()
                .height(310.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(Color.Black)
                .border(1.5.dp, ringColor.copy(alpha = 0.65f), RoundedCornerShape(18.dp)),
        ) {
            if (!hasCamPerm) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Icon(Icons.Outlined.Face, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(48.dp))
                    Text("Camera permission needed for live Face ID", fontSize = 12.5.sp, color = ShadcnTokens.MutedForeground, textAlign = TextAlign.Center)
                    ShadcnButton(text = "Grant Camera", onClick = onRequestPerm, heightDp = 38)
                }
            } else if (cameraError != null) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(16.dp)) {
                    Icon(Icons.Outlined.Warning, contentDescription = null, tint = ShadcnTokens.Warning, modifier = Modifier.size(40.dp))
                    Text(cameraError, fontSize = 12.sp, color = ShadcnTokens.MutedForeground, textAlign = TextAlign.Center)
                }
            } else {
                LiveFrontCameraPreview(
                    context = context,
                    onTextureReady = onTextureReady,
                    onError = onCameraError,
                    modifier = Modifier.fillMaxSize(),
                )

                // Dark vignette + Face tracking brackets + Animated radar sweep
                Canvas(modifier = Modifier.fillMaxSize()) {
                    val boxRect = if (faceBox != null) {
                        val l = faceBox.left * size.width
                        val t = faceBox.top * size.height
                        val w = (faceBox.right - faceBox.left) * size.width
                        val h = (faceBox.bottom - faceBox.top) * size.height
                        Offset(l, t) to Size(w, h)
                    } else {
                        val w = size.width * 0.56f
                        val h = size.height * 0.68f
                        Offset((size.width - w) / 2f, (size.height - h) / 2f) to Size(w, h)
                    }

                    val (tl, bSize) = boxRect
                    val corner = 24.dp.toPx()
                    val stroke = 3.dp.toPx()

                    // Corner brackets hugging face
                    val x0 = tl.x
                    val y0 = tl.y
                    val x1 = tl.x + bSize.width
                    val y1 = tl.y + bSize.height
                    // TL
                    drawLine(ringColor, Offset(x0, y0), Offset(x0 + corner, y0), stroke, StrokeCap.Round)
                    drawLine(ringColor, Offset(x0, y0), Offset(x0, y0 + corner), stroke, StrokeCap.Round)
                    // TR
                    drawLine(ringColor, Offset(x1, y0), Offset(x1 - corner, y0), stroke, StrokeCap.Round)
                    drawLine(ringColor, Offset(x1, y0), Offset(x1, y0 + corner), stroke, StrokeCap.Round)
                    // BL
                    drawLine(ringColor, Offset(x0, y1), Offset(x0 + corner, y1), stroke, StrokeCap.Round)
                    drawLine(ringColor, Offset(x0, y1), Offset(x0, y1 - corner), stroke, StrokeCap.Round)
                    // BR
                    drawLine(ringColor, Offset(x1, y1), Offset(x1 - corner, y1), stroke, StrokeCap.Round)
                    drawLine(ringColor, Offset(x1, y1), Offset(x1, y1 - corner), stroke, StrokeCap.Round)

                    // Smooth vertical radar scan line
                    val sy = y0 + bSize.height * sweep
                    drawLine(
                        brush = Brush.horizontalGradient(
                            listOf(Color.Transparent, ringColor.copy(alpha = 0.9f), Color.Transparent),
                            startX = x0,
                            endX = x1,
                        ),
                        start = Offset(x0 + 4f, sy),
                        end = Offset(x1 - 4f, sy),
                        strokeWidth = 2.5.dp.toPx(),
                    )
                }

                // Bottom overlay lighting pill
                Row(
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .padding(10.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    ShadcnBadge(
                        text = lighting.label,
                        tone = if (lighting == LightingCondition.GOOD) ShadcnTokens.Success else ShadcnTokens.Warning,
                        filled = true,
                    )
                    ShadcnBadge(
                        text = if (faceBox != null) "Face Locked" else "Finding Face",
                        tone = if (faceBox != null) ShadcnTokens.Success else Color(0xFF38BDF8),
                        filled = true,
                    )
                }
            }
        }

        // Live Hint + Telemetry Gauges
        Text(
            text = scanHint,
            fontSize = 13.sp,
            fontWeight = FontWeight.Medium,
            color = ShadcnTokens.Foreground,
            textAlign = TextAlign.Center,
        )

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("Match", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                    Text("$matchPct%", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = ringColor)
                }
                LinearProgressIndicator(
                    progress = { animatedMatch },
                    color = ringColor,
                    trackColor = ShadcnTokens.Muted,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(6.dp)
                        .clip(RoundedCornerShape(99.dp)),
                )
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("Liveness", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                    Text("$livenessPct%", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                }
                LinearProgressIndicator(
                    progress = { livenessPct / 100f },
                    color = if (livenessPct >= 35) ShadcnTokens.Success else ShadcnTokens.Warning,
                    trackColor = ShadcnTokens.Muted,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(6.dp)
                        .clip(RoundedCornerShape(99.dp)),
                )
            }
        }

        // Stability dots (2-frame confirmation)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Lock Check", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
            repeat(2) { idx ->
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(if (idx < stableFrames) ShadcnTokens.Success else ShadcnTokens.BorderStrong),
                )
            }
        }

        if (settings.ownerPinHash.isNotBlank()) {
            TextButton(onClick = onOpenPin) {
                Icon(Icons.Outlined.Key, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(15.dp))
                Spacer(modifier = Modifier.width(6.dp))
                Text("Use Owner PIN instead", fontSize = 12.sp, color = ShadcnTokens.Foreground)
            }
        }
    }
}

@Composable
private fun VerifiedDashboardContent(
    name: String,
    ownerBitmap: Bitmap?,
    matchPct: Int,
    livenessPct: Int,
    method: String,
    remainingSec: Int,
    onStartVoice: (() -> Unit)?,
    onLockNow: () -> Unit,
    onDone: () -> Unit,
) {
    Column(
        modifier = Modifier.padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(contentAlignment = Alignment.Center) {
            Canvas(modifier = Modifier.size(120.dp)) {
                drawCircle(
                    color = ShadcnTokens.Success.copy(alpha = 0.22f),
                    radius = size.minDimension / 2f,
                )
                drawCircle(
                    color = ShadcnTokens.Success,
                    radius = size.minDimension / 2f - 4.dp.toPx(),
                    style = Stroke(width = 3.dp.toPx()),
                )
            }
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(96.dp)
                    .clip(CircleShape)
                    .background(ShadcnTokens.Muted),
            ) {
                if (ownerBitmap != null) {
                    Image(
                        bitmap = ownerBitmap.asImageBitmap(),
                        contentDescription = name,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                    )
                } else {
                    Icon(Icons.Outlined.Person, contentDescription = null, tint = ShadcnTokens.Success, modifier = Modifier.size(44.dp))
                }
            }
            Surface(
                shape = CircleShape,
                color = ShadcnTokens.Success,
                border = BorderStroke(2.dp, ShadcnTokens.Card),
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .size(32.dp),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(Icons.Outlined.CheckCircle, contentDescription = null, tint = ShadcnTokens.Background, modifier = Modifier.size(18.dp))
                }
            }
        }

        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("Identity Verified", fontSize = 19.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Success)
            Text("Welcome back, $name", fontSize = 14.sp, color = ShadcnTokens.Foreground)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 4.dp)) {
                ShadcnBadge(text = method, tone = ShadcnTokens.Success, filled = true)
                ShadcnBadge(text = "Match $matchPct%")
                ShadcnBadge(text = "Live $livenessPct%")
            }
        }

        // Unlocked capabilities summary
        Surface(
            color = ShadcnTokens.Muted,
            shape = RoundedCornerShape(12.dp),
            border = BorderStroke(1.dp, ShadcnTokens.Border),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("Unlocked Access", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
                    Text(
                        text = if (remainingSec >= 0) "Auto-lock ${formatMmSs(remainingSec)}" else "One-time verified • Update anytime",
                        fontSize = 11.sp,
                        color = ShadcnTokens.Success,
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    listOf("Memories", "Notes", "Calls", "WhatsApp", "Orders").forEach { cap ->
                        ShadcnBadge(text = "$cap ✓", tone = ShadcnTokens.Success, filled = false)
                    }
                }
            }
        }

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (onStartVoice != null) {
                ShadcnButton(
                    text = "Start Voice",
                    icon = Icons.Outlined.Mic,
                    onClick = onStartVoice,
                    modifier = Modifier.weight(1.2f),
                )
            }
            ShadcnButton(
                text = "Done",
                variant = if (onStartVoice != null) ShadcnButtonVariant.Outline else ShadcnButtonVariant.Primary,
                onClick = onDone,
                modifier = Modifier.weight(1f),
            )
        }
        TextButton(onClick = onLockNow) {
            Icon(Icons.Outlined.Lock, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(14.dp))
            Spacer(modifier = Modifier.width(6.dp))
            Text("Lock Session Now", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
        }
    }
}

@Composable
private fun GuestVerifiedContent(
    name: String,
    matchPct: Int,
    onRetryOwner: () -> Unit,
    onOpenPin: () -> Unit,
    onClose: () -> Unit,
) {
    Column(
        modifier = Modifier.padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Icon(Icons.Outlined.VerifiedUser, contentDescription = null, tint = Color(0xFF38BDF8), modifier = Modifier.size(48.dp))
        Text("Guest Mode Active", fontSize = 18.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
        Text("Recognized $name ($matchPct%). Owner's private memories, notes & sensitive actions remain protected.", fontSize = 12.5.sp, color = ShadcnTokens.MutedForeground, textAlign = TextAlign.Center)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ShadcnButton(text = "Continue", onClick = onClose, modifier = Modifier.weight(1f))
            ShadcnButton(text = "Retry", icon = Icons.Outlined.Refresh, variant = ShadcnButtonVariant.Outline, onClick = onRetryOwner, modifier = Modifier.weight(1f))
        }
        TextButton(onClick = onOpenPin) {
            Text("Unlock Owner with PIN", fontSize = 12.sp, color = ShadcnTokens.Foreground)
        }
    }
}

@Composable
private fun FailedContent(
    hint: String,
    hasPin: Boolean,
    isLockedOut: Boolean,
    lockoutSec: Int,
    onRetry: () -> Unit,
    onOpenPin: () -> Unit,
    onClose: () -> Unit,
) {
    Column(
        modifier = Modifier.padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Icon(Icons.Outlined.Warning, contentDescription = null, tint = ShadcnTokens.Destructive, modifier = Modifier.size(48.dp))
        Text(
            text = if (isLockedOut) "Security Lockout (${lockoutSec}s)" else "Not Verified",
            fontSize = 18.sp,
            fontWeight = FontWeight.SemiBold,
            color = ShadcnTokens.Destructive,
        )
        Text(hint, fontSize = 12.5.sp, color = ShadcnTokens.MutedForeground, textAlign = TextAlign.Center)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ShadcnButton(text = "Try Again", icon = Icons.Outlined.Refresh, onClick = onRetry, modifier = Modifier.weight(1f))
            if (hasPin) {
                ShadcnButton(text = "Use PIN", icon = Icons.Outlined.Key, variant = ShadcnButtonVariant.Secondary, onClick = onOpenPin, modifier = Modifier.weight(1f))
            }
        }
        TextButton(onClick = onClose) { Text("Close", color = ShadcnTokens.MutedForeground) }
    }
}

@Composable
private fun PinUnlockContent(
    pin: String,
    error: String,
    onPinChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onBack: () -> Unit,
) {
    Column(
        modifier = Modifier.padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Icon(Icons.Outlined.Lock, contentDescription = null, tint = ShadcnTokens.Foreground, modifier = Modifier.size(40.dp))
        Text("Enter Owner PIN", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
        ShadcnInput(
            value = pin,
            onValueChange = onPinChange,
            placeholder = "4–6 digit PIN",
            isPassword = true,
            modifier = Modifier.fillMaxWidth(),
        )
        if (error.isNotBlank()) {
            Text(error, fontSize = 12.sp, color = ShadcnTokens.Destructive)
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ShadcnButton(text = "Back", variant = ShadcnButtonVariant.Outline, onClick = onBack, modifier = Modifier.weight(1f))
            ShadcnButton(text = "Unlock", icon = Icons.Outlined.Key, onClick = onSubmit, modifier = Modifier.weight(1f))
        }
    }
}

/** Lightweight zero-dependency Camera2 front-camera TextureView preview. */
@SuppressLint("MissingPermission")
@Composable
private fun LiveFrontCameraPreview(
    context: Context,
    onTextureReady: (TextureView) -> Unit,
    onError: (String?) -> Unit,
    modifier: Modifier = Modifier,
) {
    val controller = remember { LiveCameraHolder(context.applicationContext, onError) }

    DisposableEffect(Unit) {
        onDispose { controller.stop() }
    }

    AndroidView(
        factory = { ctx ->
            TextureView(ctx).apply {
                surfaceTextureListener = object : TextureView.SurfaceTextureListener {
                    override fun onSurfaceTextureAvailable(surface: SurfaceTexture, width: Int, height: Int) {
                        controller.start(this@apply, surface, width, height)
                        onTextureReady(this@apply)
                    }

                    override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) {
                        controller.configureTransform(this@apply, width, height)
                    }

                    override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
                        controller.stop()
                        return true
                    }

                    override fun onSurfaceTextureUpdated(surface: SurfaceTexture) = Unit
                }
            }
        },
        modifier = modifier,
    )
}

private class LiveCameraHolder(
    private val context: Context,
    private val onError: (String?) -> Unit,
) {
    private var cameraDevice: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var bgThread: HandlerThread? = null
    private var bgHandler: Handler? = null

    @SuppressLint("MissingPermission")
    fun start(tv: TextureView, texture: SurfaceTexture, width: Int, height: Int) {
        stop()
        val thread = HandlerThread("nova-live-face-cam").apply { start() }
        bgThread = thread
        val handler = Handler(thread.looper)
        bgHandler = handler

        try {
            val cm = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
            val cameraId = cm.cameraIdList.firstOrNull { id ->
                cm.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING) ==
                    CameraCharacteristics.LENS_FACING_FRONT
            } ?: cm.cameraIdList.firstOrNull()
                ?: run {
                    onError("No camera found on this device.")
                    return
                }

            texture.setDefaultBufferSize(640, 480)
            configureTransform(tv, width, height)
            val surface = Surface(texture)

            cm.openCamera(
                cameraId,
                object : CameraDevice.StateCallback() {
                    override fun onOpened(cam: CameraDevice) {
                        cameraDevice = cam
                        try {
                            val req = cam.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
                                addTarget(surface)
                                set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
                                set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON)
                                set(CaptureRequest.CONTROL_AWB_MODE, CaptureRequest.CONTROL_AWB_MODE_AUTO)
                            }
                            @Suppress("DEPRECATION")
                            cam.createCaptureSession(
                                listOf(surface),
                                object : CameraCaptureSession.StateCallback() {
                                    override fun onConfigured(s: CameraCaptureSession) {
                                        session = s
                                        runCatching { s.setRepeatingRequest(req.build(), null, handler) }
                                        onError(null)
                                    }

                                    override fun onConfigureFailed(s: CameraCaptureSession) {
                                        onError("Could not start camera preview.")
                                    }
                                },
                                handler,
                            )
                        } catch (e: Exception) {
                            onError("Camera start error: ${e.message}")
                        }
                    }

                    override fun onDisconnected(cam: CameraDevice) {
                        cam.close()
                        cameraDevice = null
                    }

                    override fun onError(cam: CameraDevice, error: Int) {
                        cam.close()
                        cameraDevice = null
                        onError("Camera error ($error)")
                    }
                },
                handler,
            )
        } catch (e: Exception) {
            onError("Camera unavailable: ${e.message}")
        }
    }

    fun configureTransform(tv: TextureView, viewW: Int, viewH: Int) {
        if (viewW == 0 || viewH == 0) return
        // Center-crop scale for crisp full-bleed portrait viewfinder.
        val m = Matrix()
        val bufAspect = 480f / 640f
        val viewAspect = viewW.toFloat() / viewH.toFloat()
        val scaleX: Float
        val scaleY: Float
        if (viewAspect > bufAspect) {
            scaleX = 1f
            scaleY = viewAspect / bufAspect
        } else {
            scaleX = bufAspect / viewAspect
            scaleY = 1f
        }
        m.setScale(scaleX, scaleY, viewW / 2f, viewH / 2f)
        tv.setTransform(m)
    }

    fun stop() {
        runCatching { session?.close() }
        session = null
        runCatching { cameraDevice?.close() }
        cameraDevice = null
        runCatching { bgThread?.quitSafely() }
        bgThread = null
        bgHandler = null
    }
}

private fun formatMmSs(totalSec: Int): String {
    val s = totalSec.coerceAtLeast(0)
    return "%d:%02d".format(s / 60, s % 60)
}
