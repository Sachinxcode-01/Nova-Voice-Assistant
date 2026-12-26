package com.nova.assistant.ui.profile

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.Crop
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material.icons.outlined.Key
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.PersonAdd
import androidx.compose.material.icons.outlined.PhotoLibrary
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.Stop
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
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.camera.CameraControlHelper
import com.nova.assistant.data.EnrolledUserProfile
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.data.SpeakerIdentity
import com.nova.assistant.safety.OwnerSecurityManager
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.shadcn.ShadcnSegmentedTabs
import com.nova.assistant.ui.shadcn.ShadcnToggleRow
import com.nova.assistant.ui.theme.ShadcnTokens
import com.nova.assistant.verification.OwnerFaceDetector
import com.nova.assistant.verification.OwnerVoiceDetector
import com.nova.assistant.verification.SilentCameraVerifier
import com.nova.assistant.verification.VoiceClipPlayer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private enum class PhotoAction { NONE, UPLOAD_USER, CAPTURE_USER, VERIFY_LOCAL, VERIFY_AI }

/** Compact owner avatar + live verification pill for the Voice Home header. */
@Composable
fun SpeakerVerificationPill(
    settings: NovaAppSettings,
    onClick: () -> Unit,
) {
    val snap by OwnerVerificationStore.snapshot.collectAsState()
    val ownerPhotoPath = snap.ownerProfile?.photoPath.orEmpty()
    var avatarBmp by remember(ownerPhotoPath) { mutableStateOf<Bitmap?>(null) }

    LaunchedEffect(ownerPhotoPath) {
        avatarBmp = withContext(Dispatchers.IO) { OwnerFaceDetector.loadSavedPhoto(ownerPhotoPath) }
    }

    val tone = when {
        snap.isLockedOut -> ShadcnTokens.Destructive
        snap.state.identity == SpeakerIdentity.OWNER -> ShadcnTokens.Success
        snap.state.identity == SpeakerIdentity.KNOWN_USER -> Color(0xFF38BDF8)
        snap.state.identity == SpeakerIdentity.UNKNOWN -> ShadcnTokens.Warning
        else -> ShadcnTokens.BorderStrong
    }
    val label = when {
        snap.isLockedOut -> "Locked"
        !settings.userVerificationEnabled -> "Profile"
        snap.state.identity == SpeakerIdentity.OWNER -> "Owner"
        snap.state.identity == SpeakerIdentity.KNOWN_USER -> snap.state.displayName.take(10)
        snap.state.identity == SpeakerIdentity.UNKNOWN -> "Guest?"
        else -> "Verify"
    }

    Surface(
        onClick = onClick,
        color = ShadcnTokens.Muted,
        shape = RoundedCornerShape(999.dp),
        border = BorderStroke(1.dp, tone.copy(alpha = 0.55f)),
    ) {
        Row(
            modifier = Modifier.padding(start = 4.dp, end = 10.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(22.dp)
                    .clip(CircleShape)
                    .background(ShadcnTokens.Card)
                    .border(1.dp, tone, CircleShape),
            ) {
                val bmp = avatarBmp
                if (bmp != null) {
                    Image(
                        bitmap = bmp.asImageBitmap(),
                        contentDescription = "Owner",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                    )
                } else {
                    Icon(
                        imageVector = Icons.Outlined.Person,
                        contentDescription = null,
                        tint = ShadcnTokens.MutedForeground,
                        modifier = Modifier.size(13.dp),
                    )
                }
            }
            Text(
                text = label,
                fontSize = 11.sp,
                fontWeight = FontWeight.Medium,
                color = ShadcnTokens.Foreground,
                maxLines = 1,
            )
        }
    }
}

/**
 * Full Owner Photo, Trained Voice Waveform Playback, Auto Camera Verification,
 * Liveness Check, Intruder Alert Snapshot, Security PIN, Lockout & Multi-User Profiles card.
 */
@Composable
fun UserVerificationCard(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    aiClient: NovaAiClient,
    isVoiceRunning: Boolean,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snap by OwnerVerificationStore.snapshot.collectAsState()

    LaunchedEffect(settings.ownerName) {
        OwnerVerificationStore.ensureOwnerProfile(settings.ownerName)
    }

    DisposableEffect(Unit) {
        onDispose { VoiceClipPlayer.stop() }
    }

    val owner = snap.ownerProfile
    var ownerBitmap by remember(owner?.photoPath) { mutableStateOf<Bitmap?>(null) }
    var lastUnknownBmp by remember(snap.lastUnknownPath) { mutableStateOf<Bitmap?>(null) }
    var lastCaptureBmp by remember(snap.lastCapturePath) { mutableStateOf<Bitmap?>(null) }

    LaunchedEffect(owner?.photoPath) {
        ownerBitmap = withContext(Dispatchers.IO) {
            OwnerFaceDetector.loadSavedPhoto(owner?.photoPath.orEmpty())
        }
    }
    LaunchedEffect(snap.lastUnknownPath) {
        lastUnknownBmp = withContext(Dispatchers.IO) {
            OwnerFaceDetector.loadSavedPhoto(snap.lastUnknownPath)
        }
    }
    LaunchedEffect(snap.lastCapturePath) {
        lastCaptureBmp = withContext(Dispatchers.IO) {
            OwnerFaceDetector.loadSavedPhoto(snap.lastCapturePath)
        }
    }

    var targetUserId by remember { mutableStateOf("owner") }
    var pendingPhotoAction by remember { mutableStateOf(PhotoAction.NONE) }
    var cropCandidateBmp by remember { mutableStateOf<Bitmap?>(null) }
    var cropCandidateUserId by remember { mutableStateOf("owner") }
    var managingUser by remember { mutableStateOf<EnrolledUserProfile?>(null) }
    var managingUserBmp by remember { mutableStateOf<Bitmap?>(null) }
    var showRealtimeFaceAuth by remember { mutableStateOf(false) }
    var pendingVoiceUserId by remember { mutableStateOf<String?>(null) }
    var recordingUserId by remember { mutableStateOf<String?>(null) }
    var playingClipPath by remember { mutableStateOf<String?>(null) }
    var recordProgress by remember { mutableFloatStateOf(0f) }
    var recordLevel by remember { mutableFloatStateOf(0f) }
    var verifyingAi by remember { mutableStateOf(false) }
    var autoChecking by remember { mutableStateOf(false) }
    var statusNote by remember { mutableStateOf("") }
    var newGuestName by remember { mutableStateOf("") }
    var showAudit by remember { mutableStateOf(false) }
    var showPinEditor by remember { mutableStateOf(false) }
    var pinInput by remember { mutableStateOf("") }
    var unlockPinInput by remember { mutableStateOf("") }

    val hasAiKey = settings.backendUrl.isNotBlank() ||
        settings.googleApiKey.isNotBlank() ||
        settings.openRouterApiKey.isNotBlank() ||
        settings.groqApiKey.isNotBlank()

    fun toggleClipPlayback(path: String) {
        if (playingClipPath == path) {
            VoiceClipPlayer.stop()
            playingClipPath = null
        } else {
            playingClipPath = path
            VoiceClipPlayer.play(path) {
                if (playingClipPath == path) playingClipPath = null
            }
        }
    }

    fun handleSavedPhoto(bmp: Bitmap, userId: String, preserveUserCrop: Boolean = false) {
        scope.launch {
            statusNote = "Saving photo & scanning face..."
            val res = withContext(Dispatchers.Default) {
                OwnerVerificationStore.saveProfilePhoto(userId, bmp, settings.ownerName, preserveUserCrop = preserveUserCrop)
            }
            if (res == null) {
                statusNote = "Could not save photo."
            } else {
                val msg = if (res.faceDetected) "Photo saved & face trained"
                else "Photo saved (center face for faster matching)"
                statusNote = msg
                onShowToast(msg)
            }
        }
    }

    fun openPhotoManager(user: EnrolledUserProfile) {
        managingUser = user
        managingUserBmp = if (user.isOwner) ownerBitmap else null
        if (!user.isOwner) {
            scope.launch {
                val loaded = withContext(Dispatchers.IO) { OwnerFaceDetector.loadSavedPhoto(user.photoPath) }
                if (managingUser?.id == user.id) managingUserBmp = loaded
            }
        }
    }

    fun openCropForBitmap(bmp: Bitmap, userId: String) {
        cropCandidateUserId = userId
        cropCandidateBmp = bmp
    }

    fun handleDeletePhoto(userId: String, userName: String) {
        val ok = OwnerVerificationStore.deleteProfilePhoto(userId)
        if (ok) {
            if (managingUser?.id == userId) {
                managingUser = null
                managingUserBmp = null
            }
            statusNote = "Deleted $userName's profile photo."
            onShowToast("Photo deleted")
        }
    }

    fun handleVerifyFaceLocal(bmp: Bitmap, method: String = "face") {
        scope.launch {
            val st = withContext(Dispatchers.Default) {
                OwnerVerificationStore.verifyFace(bmp, method = method, checkLiveness = settings.livenessCheckEnabled)
            }
            val msg = when {
                !st.livenessPassed -> "Liveness failed: ${st.livenessNote}"
                st.identity == SpeakerIdentity.OWNER -> "Owner verified (${st.confidencePct}%, live ${st.livenessPct}%)"
                st.identity == SpeakerIdentity.KNOWN_USER -> "${st.displayName} detected (${st.confidencePct}%)"
                st.identity == SpeakerIdentity.UNKNOWN -> "Not owner — guest (${st.confidencePct}%)"
                else -> "Upload an owner photo first"
            }
            statusNote = msg
            onShowToast(msg)
        }
    }

    fun runSilentAutoCameraCheck() {
        if (owner?.hasFace != true) {
            statusNote = "Upload an owner photo first."
            return
        }
        autoChecking = true
        statusNote = "Auto-verifying with front camera..."
        scope.launch {
            val res = SilentCameraVerifier.captureFrontFrame(context, force = true)
            autoChecking = false
            res.fold(
                onSuccess = { bmp ->
                    handleVerifyFaceLocal(bmp, method = "auto_camera")
                },
                onFailure = { err ->
                    statusNote = "Auto camera check failed: ${err.message}"
                },
            )
        }
    }

    fun handleVerifyFaceAi(bmp: Bitmap) {
        val refPath = owner?.photoPath.orEmpty()
        if (refPath.isBlank()) {
            statusNote = "Upload an owner photo first."
            return
        }
        verifyingAi = true
        statusNote = "Checking identity with Vision AI..."
        scope.launch {
            val comboB64 = withContext(Dispatchers.Default) {
                OwnerFaceDetector.buildComparisonBase64(File(refPath), bmp)
            }
            if (comboB64 == null) {
                verifyingAi = false
                statusNote = "Reference photo missing."
                return@launch
            }
            val prompt =
                "Compare the two faces side-by-side. LEFT is the enrolled owner (${settings.ownerName}). " +
                    "RIGHT is the current speaker checking in. Respond ONLY with valid JSON: " +
                    "{\"match\": true_or_false, \"confidence\": 0_to_100, \"reason\": \"short reason\"}."
            aiClient.send(prompt, settings, imageBase64 = comboB64, imageMime = "image/jpeg").fold(
                onSuccess = { reply ->
                    val jsonText = reply.text.substringAfter('{', "").let { if (it.isEmpty()) "" else "{${it.substringBeforeLast('}')}}" }
                    val parsed = runCatching { JSONObject(jsonText) }.getOrNull()
                    val match = parsed?.optBoolean("match", false) ?: reply.text.lowercase().contains("same person")
                    val conf = parsed?.optInt("confidence", if (match) 85 else 30) ?: if (match) 80 else 35
                    val reason = parsed?.optString("reason").orEmpty()
                    val st = OwnerVerificationStore.recordState(
                        identity = if (match) SpeakerIdentity.OWNER else SpeakerIdentity.UNKNOWN,
                        name = if (match) settings.ownerName else "Unknown",
                        confidencePct = conf,
                        method = "ai_vision",
                    )
                    val msg = if (match) "AI verified owner (${st.confidencePct}%)" else "AI: Not owner (${st.confidencePct}%)"
                    statusNote = if (reason.isNotBlank()) "$msg • $reason" else msg
                    onShowToast(msg)
                },
                onFailure = { err ->
                    statusNote = "AI verify failed: ${err.message}"
                },
            )
            verifyingAi = false
        }
    }

    val galleryLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            scope.launch {
                val bmp = withContext(Dispatchers.IO) { CameraControlHelper.decodeUriToBitmap(context, uri) }
                if (bmp != null) {
                    managingUser = null
                    openCropForBitmap(bmp, targetUserId)
                } else {
                    statusNote = "Could not load selected image."
                }
            }
        }
    }

    val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicturePreview()) { bmp ->
        if (bmp != null) {
            when (pendingPhotoAction) {
                PhotoAction.CAPTURE_USER -> {
                    managingUser = null
                    openCropForBitmap(bmp, targetUserId)
                }
                PhotoAction.VERIFY_LOCAL -> handleVerifyFaceLocal(bmp)
                PhotoAction.VERIFY_AI -> handleVerifyFaceAi(bmp)
                else -> Unit
            }
        }
        pendingPhotoAction = PhotoAction.NONE
    }

    val camPermLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) cameraLauncher.launch(null)
        else {
            pendingPhotoAction = PhotoAction.NONE
            statusNote = "Camera permission denied."
        }
    }

    fun startVoiceTraining(userId: String) {
        if (isVoiceRunning) {
            statusNote = "End active Voice session before recording training samples."
            return
        }
        if (recordingUserId != null) return
        VoiceClipPlayer.stop()
        playingClipPath = null
        recordingUserId = userId
        recordProgress = 0f
        recordLevel = 0f
        statusNote = "Speak clearly for 3.5s (e.g. \"Hey Nova, it's me\")..."
        scope.launch {
            val res = OwnerVoiceDetector.recordSampleWithAudio(durationMs = 3_500L) { prog, lvl ->
                recordProgress = prog
                recordLevel = lvl
            }
            recordingUserId = null
            res.fold(
                onSuccess = { capture ->
                    val updated = withContext(Dispatchers.IO) {
                        OwnerVerificationStore.saveVoiceSampleCapture(userId, capture, settings.ownerName)
                    }
                    val n = updated?.voiceSamples ?: 1
                    val msg = "${updated?.name ?: "User"} voice trained ($n sample${if (n == 1) "" else "s"})"
                    statusNote = msg
                    onShowToast(msg)
                },
                onFailure = { err ->
                    statusNote = err.message ?: "Voice training failed."
                },
            )
        }
    }

    val micPermLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val uid = pendingVoiceUserId
        pendingVoiceUserId = null
        if (granted && uid != null) startVoiceTraining(uid)
        else if (!granted) statusNote = "Microphone permission required to train voice."
    }

    fun launchCameraAction(action: PhotoAction, userId: String = "owner") {
        targetUserId = userId
        pendingPhotoAction = action
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (granted) cameraLauncher.launch(null)
        else camPermLauncher.launch(Manifest.permission.CAMERA)
    }

    fun triggerVoiceTrain(userId: String) {
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (granted) startVoiceTraining(userId)
        else {
            pendingVoiceUserId = userId
            micPermLauncher.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    val statusTone = when {
        snap.isLockedOut -> ShadcnTokens.Destructive
        snap.state.identity == SpeakerIdentity.OWNER -> ShadcnTokens.Success
        snap.state.identity == SpeakerIdentity.KNOWN_USER -> Color(0xFF38BDF8)
        snap.state.identity == SpeakerIdentity.UNKNOWN -> ShadcnTokens.Warning
        else -> ShadcnTokens.MutedForeground
    }

    ShadcnCard {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            ShadcnSectionHeader(
                title = "Owner Verification & Security",
                description = "Trained photo, playable voice clip, auto camera check & PIN lock.",
                showDivider = true,
                trailing = {
                    ShadcnBadge(
                        text = if (snap.isLockedOut) {
                            "Locked ${snap.lockoutRemainingSec}s"
                        } else if (snap.state.confidencePct > 0 && snap.state.identity != SpeakerIdentity.UNENROLLED) {
                            "${snap.state.identity.label} • ${snap.state.confidencePct}%"
                        } else {
                            snap.state.identity.label
                        },
                        tone = statusTone,
                        filled = true,
                    )
                },
            )

            // Intruder / Lockout Alert Banner (when unknown speaker captured or lockout active)
            if (snap.isLockedOut || lastUnknownBmp != null) {
                Surface(
                    color = (if (snap.isLockedOut) ShadcnTokens.Destructive else ShadcnTokens.Warning).copy(alpha = 0.12f),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, (if (snap.isLockedOut) ShadcnTokens.Destructive else ShadcnTokens.Warning).copy(alpha = 0.45f)),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        val uBmp = lastUnknownBmp
                        if (uBmp != null) {
                            Image(
                                bitmap = uBmp.asImageBitmap(),
                                contentDescription = "Unknown speaker capture",
                                contentScale = ContentScale.Crop,
                                modifier = Modifier
                                    .size(44.dp)
                                    .clip(RoundedCornerShape(8.dp))
                                    .border(1.dp, ShadcnTokens.Warning, RoundedCornerShape(8.dp)),
                            )
                        } else {
                            Icon(
                                imageVector = Icons.Outlined.Warning,
                                contentDescription = null,
                                tint = ShadcnTokens.Destructive,
                                modifier = Modifier.size(22.dp),
                            )
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = if (snap.isLockedOut) "Security Lockout (${snap.lockoutRemainingSec}s)"
                                else "Unverified Speaker Snapshot (${snap.failedAttempts} fail${if (snap.failedAttempts == 1) "" else "s"})",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = ShadcnTokens.Foreground,
                            )
                            Text(
                                text = if (snap.state.livenessNote.isNotBlank()) snap.state.livenessNote
                                else "Saved locally when an unverified speaker was detected.",
                                fontSize = 10.5.sp,
                                color = ShadcnTokens.MutedForeground,
                                maxLines = 2,
                            )
                        }
                        TextButton(onClick = { OwnerVerificationStore.clearAlertSnapshot() }) {
                            Text("Clear", fontSize = 11.sp, color = ShadcnTokens.Foreground)
                        }
                    }
                }
            }

            // Clearly Visible Hero Owner Profile Photo + Add / Selfie / Crop / Delete / Manage
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(14.dp))
                    .background(ShadcnTokens.Muted.copy(alpha = 0.55f))
                    .border(1.dp, ShadcnTokens.Border, RoundedCornerShape(14.dp))
                    .padding(14.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Box(
                        contentAlignment = Alignment.Center,
                        modifier = Modifier
                            .size(124.dp)
                            .clip(CircleShape)
                            .background(ShadcnTokens.Card)
                            .border(3.dp, statusTone, CircleShape)
                            .clickable {
                                val profile = owner ?: OwnerVerificationStore.ensureOwnerProfile(settings.ownerName)
                                openPhotoManager(profile)
                            },
                    ) {
                        val bmp = ownerBitmap
                        if (bmp != null) {
                            Image(
                                bitmap = bmp.asImageBitmap(),
                                contentDescription = "Owner trained photo",
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.fillMaxSize(),
                            )
                        } else {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Icon(Icons.Outlined.Person, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(44.dp))
                                Text("Add Photo", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                            }
                        }
                    }

                    // Corner Edit/Manage Pencil Badge
                    Surface(
                        onClick = {
                            val profile = owner ?: OwnerVerificationStore.ensureOwnerProfile(settings.ownerName)
                            openPhotoManager(profile)
                        },
                        shape = CircleShape,
                        color = ShadcnTokens.Primary,
                        border = BorderStroke(2.dp, ShadcnTokens.Card),
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .size(34.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                imageVector = if (ownerBitmap != null) Icons.Outlined.Edit else Icons.Outlined.CameraAlt,
                                contentDescription = "Manage photo",
                                tint = ShadcnTokens.PrimaryForeground,
                                modifier = Modifier.size(17.dp),
                            )
                        }
                    }
                }

                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = owner?.name ?: settings.ownerName,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = ShadcnTokens.Foreground,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    val cap = lastCaptureBmp
                    if (cap != null) {
                        Image(
                            bitmap = cap.asImageBitmap(),
                            contentDescription = "Last check",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier
                                .size(24.dp)
                                .clip(RoundedCornerShape(6.dp))
                                .border(1.dp, statusTone.copy(alpha = 0.7f), RoundedCornerShape(6.dp)),
                        )
                    }
                }

                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    ShadcnBadge(
                        text = if (owner?.hasFace == true) {
                            if (owner.faceSignature?.faceDetected == true) "Face Detected ✓" else "Photo Saved"
                        } else "No Photo",
                        tone = if (owner?.hasFace == true) ShadcnTokens.Success else ShadcnTokens.MutedForeground,
                        filled = owner?.hasFace == true,
                    )
                    ShadcnBadge(
                        text = if (owner?.hasVoice == true) "Voice (${owner.voiceSamples})" else "No Voice",
                        tone = if (owner?.hasVoice == true) ShadcnTokens.Success else ShadcnTokens.MutedForeground,
                        filled = owner?.hasVoice == true,
                    )
                }

                // Clear, Always-Visible Photo Controls: Add/Replace, Selfie, Edit/Crop, Delete
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    ShadcnButton(
                        text = if (ownerBitmap != null) "Replace" else "Add Photo",
                        icon = Icons.Outlined.PhotoLibrary,
                        heightDp = 34,
                        onClick = {
                            targetUserId = "owner"
                            galleryLauncher.launch("image/*")
                        },
                    )
                    ShadcnButton(
                        text = "Selfie",
                        icon = Icons.Outlined.CameraAlt,
                        variant = ShadcnButtonVariant.Outline,
                        heightDp = 34,
                        onClick = { launchCameraAction(PhotoAction.CAPTURE_USER, "owner") },
                    )
                    if (ownerBitmap != null) {
                        ShadcnButton(
                            text = "Crop / Edit",
                            icon = Icons.Outlined.Crop,
                            variant = ShadcnButtonVariant.Secondary,
                            heightDp = 34,
                            onClick = { ownerBitmap?.let { openCropForBitmap(it, "owner") } },
                        )
                        ShadcnButton(
                            text = "Delete",
                            icon = Icons.Outlined.Delete,
                            variant = ShadcnButtonVariant.Destructive,
                            heightDp = 34,
                            onClick = {
                                val profile = owner ?: OwnerVerificationStore.ensureOwnerProfile(settings.ownerName)
                                openPhotoManager(profile)
                            },
                        )
                    }
                }
            }

            // Trained Owner Voice Waveform + Playback Preview
            if (owner?.hasVoice == true && owner.voiceWaveform.isNotEmpty()) {
                val clipPath = owner.voiceClipPath
                val isPlaying = playingClipPath == clipPath && clipPath.isNotBlank()
                Surface(
                    color = ShadcnTokens.Muted,
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Border),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Surface(
                            onClick = { if (owner.hasVoiceClip) toggleClipPlayback(clipPath) },
                            shape = CircleShape,
                            color = if (isPlaying) ShadcnTokens.Success else ShadcnTokens.Card,
                            modifier = Modifier.size(32.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    imageVector = if (isPlaying) Icons.Outlined.Stop else Icons.Outlined.PlayArrow,
                                    contentDescription = "Play trained voice",
                                    tint = if (isPlaying) ShadcnTokens.Background else ShadcnTokens.Foreground,
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        }
                        Row(
                            modifier = Modifier
                                .weight(1f)
                                .height(26.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            owner.voiceWaveform.forEach { amp ->
                                Box(
                                    modifier = Modifier
                                        .weight(1f)
                                        .height((4 + (amp * 20)).dp)
                                        .clip(RoundedCornerShape(99.dp))
                                        .background(if (isPlaying) ShadcnTokens.Success else Color(0xFF38BDF8).copy(alpha = 0.85f)),
                                )
                            }
                        }
                        Text(
                            text = if (owner.hasVoiceClip) "3.5s" else "Trained",
                            fontSize = 10.5.sp,
                            color = ShadcnTokens.MutedForeground,
                        )
                    }
                }
            }

            // Live Verified Session Presence Strip
            VerifiedPresenceBanner(
                settings = settings,
                onOpenFaceAuth = { showRealtimeFaceAuth = true },
            )

            // Train Voice & Verification Action Row
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                ShadcnButton(
                    text = "Live Face ID",
                    icon = Icons.Outlined.VerifiedUser,
                    heightDp = 36,
                    enabled = owner?.hasFace == true && !verifyingAi && !autoChecking,
                    onClick = { showRealtimeFaceAuth = true },
                )
                ShadcnButton(
                    text = if (recordingUserId == "owner") "Recording..." else if (owner?.hasVoice == true) "Update Voice" else "Train Voice",
                    icon = Icons.Outlined.Mic,
                    variant = ShadcnButtonVariant.Secondary,
                    heightDp = 36,
                    enabled = recordingUserId == null && !verifyingAi && !autoChecking,
                    onClick = { triggerVoiceTrain("owner") },
                )
                ShadcnButton(
                    text = if (autoChecking) "Scanning..." else "Auto Cam Check",
                    icon = Icons.Outlined.Face,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 36,
                    enabled = owner?.hasFace == true && !autoChecking && !verifyingAi,
                    onClick = { runSilentAutoCameraCheck() },
                )
                ShadcnButton(
                    text = "Verify Selfie",
                    icon = Icons.Outlined.CameraAlt,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 36,
                    enabled = owner?.hasFace == true && !verifyingAi,
                    onClick = { launchCameraAction(PhotoAction.VERIFY_LOCAL, "owner") },
                )
                ShadcnButton(
                    text = if (verifyingAi) "Checking..." else "AI Verify",
                    icon = Icons.Outlined.AutoAwesome,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 36,
                    enabled = owner?.hasPhoto == true && hasAiKey && !verifyingAi,
                    onClick = { launchCameraAction(PhotoAction.VERIFY_AI, "owner") },
                )
            }

            if (recordingUserId != null) {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    LinearProgressIndicator(
                        progress = { recordProgress },
                        color = ShadcnTokens.Success,
                        trackColor = ShadcnTokens.Muted,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(6.dp)
                            .clip(RoundedCornerShape(99.dp)),
                    )
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text("Listening — speak naturally...", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                        Text(
                            if (recordLevel > 0.12f) "Strong voice" else "Speak louder",
                            fontSize = 11.sp,
                            color = if (recordLevel > 0.12f) ShadcnTokens.Success else ShadcnTokens.Warning,
                        )
                    }
                }
            }

            if (verifyingAi || autoChecking) {
                LinearProgressIndicator(color = ShadcnTokens.Foreground, modifier = Modifier.fillMaxWidth())
            }

            if (statusNote.isNotBlank()) {
                Text(text = statusNote, fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
            }

            HorizontalDivider(color = ShadcnTokens.Border)

            // Security Level Selector
            Text("Security Level", fontSize = 12.5.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
            val secLevels = listOf("relaxed", "balanced", "strict")
            ShadcnSegmentedTabs(
                items = listOf("Relaxed", "Balanced", "Strict"),
                selectedIndex = secLevels.indexOf(settings.securityLevel).coerceAtLeast(1),
                onSelect = { idx ->
                    val level = secLevels[idx]
                    configStore.update { it.copy(securityLevel = level, strictOwnerMode = level == "strict") }
                },
            )

            // One-Time Verify Mode Toggle (default ON: verify once, update anytime)
            ShadcnToggleRow(
                title = "One-Time Face & Voice Verify",
                description = "Verify once and stay unlocked — update your photo or voice anytime later.",
                checked = settings.oneTimeVerifyMode,
                onCheckedChange = { v ->
                    OwnerVerificationStore.setSessionTtlMinutes(if (v) 0 else settings.verifySessionTtlMin.takeIf { it > 0 } ?: 15)
                    configStore.update {
                        it.copy(
                            oneTimeVerifyMode = v,
                            verifySessionTtlMin = if (v) 0 else it.verifySessionTtlMin.takeIf { t -> t > 0 } ?: 15,
                        )
                    }
                },
            )

            // Auto-Relock Session Timer (only when One-Time mode is turned off)
            if (!settings.oneTimeVerifyMode) {
                Text("Verified Session Auto-Lock", fontSize = 12.5.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
                val ttlOptions = listOf(5 to "5m", 15 to "15m", 30 to "30m", 0 to "Never")
                ShadcnSegmentedTabs(
                    items = ttlOptions.map { it.second },
                    selectedIndex = ttlOptions.indexOfFirst { it.first == settings.verifySessionTtlMin }.coerceAtLeast(1),
                    onSelect = { idx ->
                        val min = ttlOptions[idx].first
                        OwnerVerificationStore.setSessionTtlMinutes(min)
                        configStore.update { it.copy(verifySessionTtlMin = min, oneTimeVerifyMode = min == 0) }
                    },
                )
            }

            ShadcnToggleRow(
                title = "Auto Camera on Non-Owner",
                description = "Silently verify face with front camera when a guest voice speaks.",
                checked = settings.autoCameraVerifyEnabled,
                onCheckedChange = { v -> configStore.update { it.copy(autoCameraVerifyEnabled = v) } },
            )
            ShadcnToggleRow(
                title = "Auto Verify on Voice Start",
                description = "Check owner's face automatically whenever a voice chat opens.",
                checked = settings.autoCameraOnStartEnabled,
                onCheckedChange = { v -> configStore.update { it.copy(autoCameraOnStartEnabled = v) } },
            )
            ShadcnToggleRow(
                title = "Liveness Anti-Spoof Check",
                description = "Reject dark, flat, or blurry screen-replay frames.",
                checked = settings.livenessCheckEnabled,
                onCheckedChange = { v -> configStore.update { it.copy(livenessCheckEnabled = v) } },
            )
            ShadcnToggleRow(
                title = "Auto Voice Detection",
                description = "Match owner vs guest voice continuously while talking.",
                checked = settings.autoVoiceDetectEnabled,
                onCheckedChange = { v -> configStore.update { it.copy(autoVoiceDetectEnabled = v) } },
            )

            // Owner Security PIN (salted SHA-256)
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Icon(Icons.Outlined.Lock, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(15.dp))
                    Text(
                        text = if (settings.ownerPinHash.isNotBlank()) "Owner PIN Set" else "Owner Security PIN",
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.Medium,
                        color = ShadcnTokens.Foreground,
                    )
                }
                TextButton(onClick = { showPinEditor = !showPinEditor }) {
                    Text(if (showPinEditor) "Close" else if (settings.ownerPinHash.isNotBlank()) "Change" else "Set PIN", fontSize = 11.5.sp, color = ShadcnTokens.Foreground)
                }
            }
            AnimatedVisibility(visible = showPinEditor) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ShadcnInput(
                        value = pinInput,
                        onValueChange = { s -> pinInput = s.filter { it.isDigit() }.take(6) },
                        placeholder = "4–6 digit PIN",
                        isPassword = true,
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnButton(
                        text = "Save",
                        heightDp = 42,
                        onClick = {
                            val hash = OwnerSecurityManager.hashPin(pinInput)
                            if (hash.isEmpty()) {
                                statusNote = "Enter a 4 to 6 digit numeric PIN."
                            } else {
                                configStore.update { it.copy(ownerPinHash = hash) }
                                pinInput = ""
                                showPinEditor = false
                                onShowToast("Owner PIN saved")
                            }
                        },
                    )
                }
            }
            if (settings.ownerPinHash.isNotBlank() && (!snap.state.isOwnerVerified || snap.isLockedOut)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ShadcnInput(
                        value = unlockPinInput,
                        onValueChange = { s -> unlockPinInput = s.filter { it.isDigit() }.take(6) },
                        placeholder = "Enter PIN to unlock owner",
                        isPassword = true,
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnButton(
                        text = "Unlock",
                        icon = Icons.Outlined.Key,
                        heightDp = 42,
                        onClick = {
                            if (OwnerSecurityManager.verifyPin(unlockPinInput, settings.ownerPinHash)) {
                                OwnerVerificationStore.unlockWithPin(owner?.name ?: settings.ownerName)
                                unlockPinInput = ""
                                onShowToast("Unlocked as Owner")
                            } else {
                                statusNote = "Wrong PIN."
                            }
                        },
                    )
                }
            }

            HorizontalDivider(color = ShadcnTokens.Border)

            // Additional Known Users / Guests
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Known Users / Guests (${snap.guestProfiles.size})", fontSize = 13.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
                if (owner?.hasVoice == true) {
                    TextButton(
                        onClick = {
                            VoiceClipPlayer.stop()
                            playingClipPath = null
                            OwnerVerificationStore.clearVoiceprint("owner")
                            statusNote = "Owner voiceprint & clip reset."
                        },
                    ) {
                        Text("Reset Voice", fontSize = 11.5.sp, color = ShadcnTokens.MutedForeground)
                    }
                }
            }

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ShadcnInput(
                    value = newGuestName,
                    onValueChange = { newGuestName = it },
                    placeholder = "Add friend/family name...",
                    modifier = Modifier.weight(1f),
                )
                ShadcnButton(
                    text = "Add",
                    icon = Icons.Outlined.PersonAdd,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 42,
                    onClick = {
                        val clean = newGuestName.trim()
                        if (clean.isNotEmpty()) {
                            OwnerVerificationStore.addUserProfile(clean)
                            newGuestName = ""
                            onShowToast("Added $clean")
                        }
                    },
                )
            }

            snap.guestProfiles.forEach { user ->
                KnownUserRow(
                    user = user,
                    isRecording = recordingUserId == user.id,
                    isPlaying = playingClipPath == user.voiceClipPath && user.voiceClipPath.isNotBlank(),
                    isActive = snap.state.displayName == user.name && snap.state.identity == SpeakerIdentity.KNOWN_USER,
                    onManagePhoto = { openPhotoManager(user) },
                    onPlayVoice = { if (user.hasVoiceClip) toggleClipPlayback(user.voiceClipPath) },
                    onTrainVoice = { triggerVoiceTrain(user.id) },
                    onSelectActive = {
                        OwnerVerificationStore.setManualActiveUser(user)
                        onShowToast("Active speaker: ${user.name}")
                    },
                    onDelete = {
                        if (playingClipPath == user.voiceClipPath) {
                            VoiceClipPlayer.stop()
                            playingClipPath = null
                        }
                        OwnerVerificationStore.deleteUserProfile(user.id)
                        onShowToast("Removed ${user.name}")
                    },
                )
            }

            // Recent Verification Log
            if (snap.auditLog.isNotEmpty()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { showAudit = !showAudit }
                        .padding(vertical = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Icon(Icons.Outlined.Shield, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(14.dp))
                        Text("Recent Checks (${snap.auditLog.size})", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                    }
                    Text(if (showAudit) "Hide" else "Show", fontSize = 11.5.sp, color = ShadcnTokens.Foreground)
                }
                AnimatedVisibility(visible = showAudit) {
                    val fmt = remember { SimpleDateFormat("HH:mm", Locale.getDefault()) }
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        snap.auditLog.take(8).forEach { entry ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(ShadcnTokens.Muted)
                                    .padding(horizontal = 10.dp, vertical = 6.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = "${entry.name} • ${entry.method}",
                                    fontSize = 11.5.sp,
                                    color = ShadcnTokens.Foreground,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                                Text(
                                    text = "${entry.confidencePct}%  ${fmt.format(Date(entry.tsMs))}",
                                    fontSize = 11.sp,
                                    color = when (entry.identity) {
                                        SpeakerIdentity.OWNER -> ShadcnTokens.Success
                                        SpeakerIdentity.UNKNOWN -> ShadcnTokens.Warning
                                        else -> ShadcnTokens.MutedForeground
                                    },
                                )
                            }
                        }
                    }
                }
            }

            if (owner?.hasPhoto == true && !snap.state.isOwnerVerified && settings.ownerPinHash.isBlank()) {
                ShadcnButton(
                    text = "Mark Me As Owner (${owner.name})",
                    icon = Icons.Outlined.VerifiedUser,
                    variant = ShadcnButtonVariant.Ghost,
                    heightDp = 34,
                    onClick = {
                        OwnerVerificationStore.setManualActiveUser(owner)
                        onShowToast("Owner verified manually")
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }

    // Full-Size Profile Photo Viewer & Manager Dialog (Owner or Guest)
    val activeManage = managingUser
    if (activeManage != null) {
        val latest = snap.profiles.firstOrNull { it.id == activeManage.id } ?: activeManage
        val liveBmp = if (latest.isOwner) ownerBitmap else managingUserBmp
        ProfilePhotoManagerDialog(
            profile = latest,
            bitmap = liveBmp,
            statusTone = if (latest.isOwner) statusTone else Color(0xFF38BDF8),
            onDismiss = { managingUser = null },
            onPickGallery = {
                targetUserId = latest.id
                galleryLauncher.launch("image/*")
            },
            onTakeSelfie = {
                managingUser = null
                launchCameraAction(PhotoAction.CAPTURE_USER, latest.id)
            },
            onEditCrop = {
                managingUser = null
                liveBmp?.let { openCropForBitmap(it, latest.id) }
            },
            onDeletePhoto = {
                handleDeletePhoto(latest.id, latest.name)
            },
        )
    }

    // Real-time Camera2 Face ID Scanner + Post-Verification Dashboard
    if (showRealtimeFaceAuth) {
        RealtimeFaceAuthDialog(
            settings = settings,
            onDismiss = { showRealtimeFaceAuth = false },
            onVerifiedToast = onShowToast,
        )
    }

    // Interactive Crop / Zoom / Rotate / Flip Dialog
    val activeCrop = cropCandidateBmp
    if (activeCrop != null) {
        val cropName = snap.profiles.firstOrNull { it.id == cropCandidateUserId }?.name ?: settings.ownerName
        ProfilePhotoEditorDialog(
            sourceBitmap = activeCrop,
            title = "Crop $cropName's Photo",
            onDismiss = { cropCandidateBmp = null },
            onSaveCropped = { cropped ->
                val uid = cropCandidateUserId
                cropCandidateBmp = null
                handleSavedPhoto(cropped, uid, preserveUserCrop = true)
            },
        )
    }
}

@Composable
private fun KnownUserRow(
    user: EnrolledUserProfile,
    isRecording: Boolean,
    isPlaying: Boolean,
    isActive: Boolean,
    onManagePhoto: () -> Unit,
    onPlayVoice: () -> Unit,
    onTrainVoice: () -> Unit,
    onSelectActive: () -> Unit,
    onDelete: () -> Unit,
) {
    var bmp by remember(user.photoPath) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(user.photoPath) {
        bmp = withContext(Dispatchers.IO) { OwnerFaceDetector.loadSavedPhoto(user.photoPath) }
    }

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(ShadcnTokens.Muted)
            .border(1.dp, if (isActive) Color(0xFF38BDF8) else ShadcnTokens.Border, RoundedCornerShape(10.dp))
            .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .size(44.dp)
                .clip(CircleShape)
                .background(ShadcnTokens.Card)
                .border(1.5.dp, if (user.hasFace) ShadcnTokens.Success.copy(alpha = 0.7f) else ShadcnTokens.BorderStrong, CircleShape)
                .clickable(onClick = onManagePhoto),
        ) {
            val loaded = bmp
            if (loaded != null) {
                Image(bitmap = loaded.asImageBitmap(), contentDescription = user.name, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            } else {
                Icon(Icons.Outlined.Person, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(20.dp))
            }
        }

        Column(modifier = Modifier.weight(1f)) {
            Text(user.name, fontSize = 13.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                text = "${if (user.hasFace) "Photo ✓" else "No photo"} • ${if (user.hasVoice) "Voice (${user.voiceSamples})" else "No voice"}",
                fontSize = 10.5.sp,
                color = ShadcnTokens.MutedForeground,
            )
        }

        if (user.hasVoiceClip) {
            IconButton(onClick = onPlayVoice, modifier = Modifier.size(28.dp)) {
                Icon(
                    if (isPlaying) Icons.Outlined.Stop else Icons.Outlined.PlayArrow,
                    contentDescription = "Play voice",
                    tint = if (isPlaying) ShadcnTokens.Success else ShadcnTokens.Foreground,
                    modifier = Modifier.size(16.dp),
                )
            }
        }
        IconButton(onClick = onManagePhoto, modifier = Modifier.size(28.dp)) {
            Icon(
                if (user.hasFace) Icons.Outlined.Edit else Icons.Outlined.PhotoLibrary,
                contentDescription = "Manage photo",
                tint = ShadcnTokens.MutedForeground,
                modifier = Modifier.size(15.dp),
            )
        }
        IconButton(onClick = onTrainVoice, modifier = Modifier.size(28.dp)) {
            Icon(
                Icons.Outlined.Mic,
                contentDescription = "Train Voice",
                tint = if (isRecording) ShadcnTokens.Success else ShadcnTokens.Foreground,
                modifier = Modifier.size(15.dp),
            )
        }
        IconButton(onClick = onSelectActive, modifier = Modifier.size(28.dp)) {
            Icon(
                Icons.Outlined.CheckCircle,
                contentDescription = "Set active",
                tint = if (isActive) Color(0xFF38BDF8) else ShadcnTokens.MutedForeground,
                modifier = Modifier.size(15.dp),
            )
        }
        IconButton(onClick = onDelete, modifier = Modifier.size(28.dp)) {
            Icon(Icons.Outlined.Delete, contentDescription = "Delete", tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(15.dp))
        }
    }
}
