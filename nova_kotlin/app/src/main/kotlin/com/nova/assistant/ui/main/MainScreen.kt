package com.nova.assistant.ui.main

import android.app.Activity
import android.content.Intent
import android.speech.RecognizerIntent
import android.util.Log
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Send
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.automirrored.outlined.HelpOutline
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Layers
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.Stop
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.BuildConfig
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.core.OrbState
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.data.OrbEdition
import com.nova.assistant.data.kNovaThemes
import com.nova.assistant.launcher.AppLauncher
import com.nova.assistant.livekit.LiveKitTokenGenerator
import com.nova.assistant.livekit.NovaLiveKitManager
import com.nova.assistant.offline.OfflineCommandExecutor
import com.nova.assistant.permissions.PermissionChecker
import com.nova.assistant.service.NovaForegroundService
import com.nova.assistant.ui.components.MarkdownMessageView
import com.nova.assistant.ui.components.NovaOrb
import com.nova.assistant.ui.cricket.CricketHubScreen
import com.nova.assistant.ui.guide.FeatureGuideScreen
import com.nova.assistant.ui.history.HistoryScreen
import com.nova.assistant.ui.legal.InfoDocumentScreen
import com.nova.assistant.ui.legal.InfoPageType
import com.nova.assistant.ui.openui.OpenUiCardView
import com.nova.assistant.ui.openui.OpenUiParser
import com.nova.assistant.ui.profile.HelpMaxCard
import com.nova.assistant.ui.profile.RealtimeFaceAuthDialog
import com.nova.assistant.ui.profile.SpeakerVerificationPill
import com.nova.assistant.ui.profile.TouchGuardCard
import com.nova.assistant.ui.profile.UserVerificationCard
import com.nova.assistant.ui.profile.VerifiedPresenceBanner
import com.nova.assistant.ui.routines.RoutinesScreen
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.shadcn.ShadcnSegmentedTabs
import com.nova.assistant.ui.shadcn.ShadcnStatTile
import com.nova.assistant.ui.shadcn.ShadcnToggleRow
import com.nova.assistant.ui.theme.ShadcnTokens
import com.nova.assistant.ui.vision.VisionScreen
import com.nova.assistant.voice.GeminiLiveEngine
import com.nova.assistant.voice.NovaVoiceRuntime
import com.nova.assistant.voice.OfflineModelState
import com.nova.assistant.voice.OfflineWakeModelManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private data class ChatEntry(
    val id: String,
    val isUser: Boolean,
    val rawText: String,
    val meta: String = "",
)

private data class NavTab(
    val label: String,
    val icon: ImageVector,
)

private val kNavTabs = listOf(
    NavTab("Voice", Icons.Outlined.GraphicEq),
    NavTab("Nova AI", Icons.Outlined.AutoAwesome),
    NavTab("Vision", Icons.Outlined.CameraAlt),
    NavTab("Settings", Icons.Outlined.Settings),
)

@Composable
fun MainScreen(
    configStore: NovaConfigStore,
    geminiLiveEngine: GeminiLiveEngine,
    liveKitManager: NovaLiveKitManager,
    aiClient: NovaAiClient,
    openRoutinesOnStart: Boolean = false,
    onRoutinesRequestConsumed: () -> Unit = {},
    openCricketOnStart: Boolean = false,
    onCricketRequestConsumed: () -> Unit = {},
    onOpenPermissions: () -> Unit,
) {
    val settings by configStore.settings.collectAsState()
    val accent = Color(kNovaThemes.firstOrNull { it.id == settings.themeId }?.hex ?: 0xFF38BDF8)
    var selectedTab by remember { mutableIntStateOf(0) }
    var activeInfoPage by remember { mutableStateOf<InfoPageType?>(null) }
    var showHistory by remember { mutableStateOf(false) }
    var showRoutines by remember { mutableStateOf(false) }
    var showGuide by remember { mutableStateOf(false) }
    var showCricket by remember { mutableStateOf(false) }
    var toastMessage by remember { mutableStateOf<String?>(null) }
    val chatEntries = remember { mutableStateListOf<ChatEntry>() }
    var activeChatThreadId by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(openRoutinesOnStart) {
        if (openRoutinesOnStart) {
            showRoutines = true
            onRoutinesRequestConsumed()
        }
    }

    LaunchedEffect(openCricketOnStart) {
        if (openCricketOnStart) {
            showCricket = true
            onCricketRequestConsumed()
        }
    }

    LaunchedEffect(toastMessage) {
        if (toastMessage != null) {
            delay(2400L)
            toastMessage = null
        }
    }

    // Auto-connect to the LiveKit voice room once per session when enabled in Settings.
    var autoConnectAttempted by remember { mutableStateOf(false) }
    val liveUi by NovaStateHolder.state.collectAsState()
    LaunchedEffect(settings.autoConnectLiveKit, settings.backendUrl, settings.backendPin) {
        if (!settings.autoConnectLiveKit) {
            autoConnectAttempted = false
            return@LaunchedEffect
        }
        if (autoConnectAttempted || liveUi.isConnected || geminiLiveEngine.isRunning()) return@LaunchedEffect
        val canConnect = settings.backendUrl.isNotBlank() || LiveKitTokenGenerator.hasBuiltInCredentials()
        if (!canConnect) return@LaunchedEffect
        autoConnectAttempted = true
        val identity = "nova-${settings.ownerName.lowercase().replace(" ", "-")}"
        if (settings.backendUrl.isNotBlank()) {
            LiveKitTokenGenerator.fetchBackendLiveKitToken(
                backendUrl = settings.backendUrl,
                room = settings.customRoomName,
                identity = identity,
                name = settings.ownerName,
                pin = settings.backendPin,
            ).onSuccess { lk ->
                liveKitManager.connect(lk.url, lk.token, enableMic = true)
            }.onFailure { err ->
                toastMessage = err.message ?: "Auto-connect failed"
            }
        } else {
            val token = LiveKitTokenGenerator.generateAccessToken(
                roomName = settings.customRoomName,
                identity = identity,
            )
            liveKitManager.connect(BuildConfig.LIVEKIT_URL, token, enableMic = true)
        }
    }

    if (activeInfoPage != null) {
        InfoDocumentScreen(
            page = activeInfoPage!!,
            onBack = { activeInfoPage = null },
        )
        return
    }

    if (showCricket) {
        CricketHubScreen(
            onBack = { showCricket = false },
            onShowToast = { msg -> toastMessage = msg },
        )
        return
    }

    if (showGuide) {
        FeatureGuideScreen(
            onBack = { showGuide = false },
            onOpenPermissions = {
                showGuide = false
                onOpenPermissions()
            },
            onShowToast = { msg -> toastMessage = msg },
        )
        return
    }

    if (showRoutines) {
        RoutinesScreen(
            settings = settings,
            aiClient = aiClient,
            onBack = { showRoutines = false },
            onShowToast = { msg -> toastMessage = msg },
        )
        return
    }

    if (showHistory) {
        HistoryScreen(
            onBack = { showHistory = false },
            onResumeChat = { thread ->
                chatEntries.clear()
                thread.messages.forEach { m ->
                    chatEntries.add(
                        ChatEntry(
                            id = m.id,
                            isUser = m.role == "user",
                            rawText = m.text,
                            meta = m.meta,
                        ),
                    )
                }
                activeChatThreadId = thread.id
                showHistory = false
                selectedTab = 1
            },
            onShowToast = { msg -> toastMessage = msg },
        )
        return
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ShadcnTokens.Background)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding(),
    ) {
        // Content region (strictly bounded above nav bar — zero overlap on any phone size)
        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
            AnimatedContent(
                targetState = selectedTab,
                transitionSpec = { fadeIn(tween(180)) togetherWith fadeOut(tween(140)) },
                modifier = Modifier.fillMaxSize(),
                label = "mainTabTransition",
            ) { tab ->
                when (tab) {
                    0 -> CleanVoiceHomeTab(
                        settings = settings,
                        accent = accent,
                        geminiLiveEngine = geminiLiveEngine,
                        liveKitManager = liveKitManager,
                        onOpenSettings = { selectedTab = 3 },
                        onOpenPermissions = onOpenPermissions,
                        onOpenHistory = { showHistory = true },
                        onOpenRoutines = { showRoutines = true },
                        onOpenGuide = { showGuide = true },
                    )
                    1 -> NovaAiChatTab(
                        settings = settings,
                        accent = accent,
                        aiClient = aiClient,
                        entries = chatEntries,
                        activeThreadId = activeChatThreadId,
                        onThreadIdChanged = { activeChatThreadId = it },
                        onOpenHistory = { showHistory = true },
                    )
                    2 -> VisionScreen(
                        settings = settings,
                        accent = accent,
                        aiClient = aiClient,
                    )
                    else -> SettingsTab(
                        configStore = configStore,
                        settings = settings,
                        accent = accent,
                        liveKitManager = liveKitManager,
                        aiClient = aiClient,
                        isVoiceRunning = geminiLiveEngine.isRunning(),
                        onOpenPermissions = onOpenPermissions,
                        onOpenHistory = { showHistory = true },
                        onOpenRoutines = { showRoutines = true },
                        onOpenGuide = { showGuide = true },
                        onOpenCricket = { showCricket = true },
                        onOpenInfoPage = { activeInfoPage = it },
                        onShowToast = { msg -> toastMessage = msg },
                    )
                }
            }

            // Animated shadcn/ui Sonner-style toast anchored cleanly above the bottom nav bar
            androidx.compose.animation.AnimatedVisibility(
                visible = toastMessage != null,
                enter = slideInVertically(
                    animationSpec = tween(260),
                    initialOffsetY = { it / 2 },
                ) + fadeIn(tween(220)),
                exit = slideOutVertically(
                    animationSpec = tween(200),
                    targetOffsetY = { it / 2 },
                ) + fadeOut(tween(180)),
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(horizontal = 20.dp, vertical = 14.dp),
            ) {
                Surface(
                    color = ShadcnTokens.Muted,
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Success.copy(alpha = 0.45f)),
                    shadowElevation = 8.dp,
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.CheckCircle,
                            contentDescription = null,
                            tint = ShadcnTokens.Success,
                            modifier = Modifier.size(18.dp),
                        )
                        Text(
                            text = toastMessage.orEmpty(),
                            fontSize = 13.5.sp,
                            fontWeight = FontWeight.Medium,
                            color = ShadcnTokens.Foreground,
                        )
                    }
                }
            }
        }

        // Crisp flat shadcn/ui bottom navigation bar with hairline top divider
        HorizontalDivider(color = ShadcnTokens.Border)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .background(ShadcnTokens.Background)
                .padding(horizontal = 8.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            kNavTabs.forEachIndexed { index, tab ->
                val selected = index == selectedTab
                val fg by animateColorAsState(
                    targetValue = if (selected) ShadcnTokens.Foreground else ShadcnTokens.MutedForeground,
                    label = "navFg",
                )
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(10.dp))
                        .background(if (selected) ShadcnTokens.Muted else Color.Transparent)
                        .clickable(
                            interactionSource = remember { MutableInteractionSource() },
                            indication = null,
                        ) { selectedTab = index }
                        .padding(vertical = 8.dp),
                ) {
                    Icon(tab.icon, contentDescription = tab.label, tint = fg, modifier = Modifier.size(19.dp))
                    Spacer(modifier = Modifier.height(3.dp))
                    Text(
                        text = tab.label,
                        fontSize = 11.sp,
                        fontWeight = if (selected) FontWeight.Medium else FontWeight.Normal,
                        color = fg,
                        maxLines = 1,
                    )
                }
            }
        }
    }
}

@Composable
private fun CleanVoiceHomeTab(
    settings: NovaAppSettings,
    accent: Color,
    geminiLiveEngine: GeminiLiveEngine,
    liveKitManager: NovaLiveKitManager,
    onOpenSettings: () -> Unit,
    onOpenPermissions: () -> Unit,
    onOpenHistory: () -> Unit,
    onOpenRoutines: () -> Unit,
    onOpenGuide: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val ui by NovaStateHolder.state.collectAsState()
    val hasKey = settings.googleApiKey.isNotBlank()
    var showFaceAuth by remember { mutableStateOf(false) }

    fun toggleVoice() {
        when {
            geminiLiveEngine.isRunning() -> geminiLiveEngine.stop()
            liveKitManager.isConnected() -> scope.launch { liveKitManager.disconnect() }
            ui.isConnected -> scope.launch {
                liveKitManager.disconnect()
                geminiLiveEngine.stop()
            }
            !hasKey -> onOpenSettings()
            else -> geminiLiveEngine.start(
                settings = settings,
                liveModel = settings.liveModel,
            )
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.radialGradient(
                    colors = listOf(accent.copy(alpha = if (ui.isConnected) 0.14f else 0.06f), ShadcnTokens.Background),
                    radius = 900f,
                ),
            ),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 24.dp, vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // Minimal flat header
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(
                        modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(if (ui.isConnected) ShadcnTokens.Success else ShadcnTokens.BorderStrong),
                    )
                    Text(
                        text = settings.assistantName,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                    SpeakerVerificationPill(settings = settings, onClick = onOpenSettings)
                    IconButton(onClick = onOpenRoutines) {
                        Icon(Icons.Outlined.PlayArrow, contentDescription = "Routines", tint = ShadcnTokens.MutedForeground)
                    }
                    IconButton(onClick = onOpenGuide) {
                        Icon(Icons.AutoMirrored.Outlined.HelpOutline, contentDescription = "How Nova Works", tint = ShadcnTokens.MutedForeground)
                    }
                    IconButton(onClick = onOpenHistory) {
                        Icon(Icons.Outlined.History, contentDescription = "History", tint = ShadcnTokens.MutedForeground)
                    }
                    IconButton(onClick = onOpenPermissions) {
                        Icon(Icons.Outlined.Shield, contentDescription = "Permissions", tint = ShadcnTokens.MutedForeground)
                    }
                }
            }

            // Live Verified Session Presence Strip (countdown + Lock / 1-tap Face ID)
            VerifiedPresenceBanner(
                settings = settings,
                onOpenFaceAuth = { showFaceAuth = true },
                modifier = Modifier.padding(top = 8.dp),
            )

            // Centerpiece live audio-reactive orb
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .clickable(
                        interactionSource = remember { MutableInteractionSource() },
                        indication = null,
                    ) { toggleVoice() },
            ) {
                NovaOrb(
                    state = ui.orbState,
                    size = 285.dp,
                    edition = settings.orbEdition,
                    accentOverride = accent,
                    audioLevel = ui.audioLevel,
                    dense = true,
                )
            }

            // Live mood feedback chip only when an emotion is active during a voice session
            val moodVisual = when (ui.detectedMood) {
                "excited" -> "Excited" to Color(0xFFFFB020)
                "proud" -> "Proud" to Color(0xFF3DFFA8)
                "happy" -> "Happy" to Color(0xFF4ADE80)
                "playful" -> "Playful" to Color(0xFFF472B6)
                "warm" -> "Warm" to Color(0xFFFB7185)
                "sad", "heartbreak", "lonely" -> "Gentle Care" to Color(0xFF93C5FD)
                "anxious", "stressed" -> "Grounding" to Color(0xFF67E8F9)
                "angry" -> "Steady" to Color(0xFFFCA5A5)
                "confused" -> "Explaining" to Color(0xFFC4B5FD)
                else -> null
            }
            AnimatedVisibility(visible = ui.isConnected && moodVisual != null) {
                moodVisual?.let { (label, tint) ->
                    Surface(
                        color = tint.copy(alpha = 0.12f),
                        shape = RoundedCornerShape(999.dp),
                        border = BorderStroke(1.dp, tint.copy(alpha = 0.35f)),
                        modifier = Modifier.padding(bottom = 10.dp),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(6.dp)
                                    .clip(CircleShape)
                                    .background(tint),
                            )
                            Text(
                                text = label,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Medium,
                                color = tint,
                            )
                        }
                    }
                }
            }

            // Live transcripts only while speaking
            AnimatedVisibility(visible = ui.lastUserTranscript.isNotBlank() || ui.lastTranscript.isNotBlank()) {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 16.dp),
                ) {
                    if (ui.lastUserTranscript.isNotBlank()) {
                        Text(
                            text = ui.lastUserTranscript,
                            fontSize = 13.sp,
                            color = ShadcnTokens.MutedForeground,
                            textAlign = TextAlign.Center,
                            maxLines = 2,
                        )
                    }
                    if (ui.lastTranscript.isNotBlank()) {
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = ui.lastTranscript,
                            fontSize = 15.5.sp,
                            fontWeight = FontWeight.Medium,
                            color = ShadcnTokens.Foreground,
                            textAlign = TextAlign.Center,
                            maxLines = 4,
                        )
                    }
                }
            }

            if (ui.lastUserTranscript.isBlank() && ui.lastTranscript.isBlank()) {
                val msg = ui.connectionMessage.trim()
                val showCustomMsg = msg.isNotBlank() &&
                    msg != "Tap orb to talk" &&
                    msg != "Disconnected" &&
                    msg != "Listening..."
                val isErrorMsg = showCustomMsg && (
                    msg.contains("error", ignoreCase = true) ||
                        msg.contains("fail", ignoreCase = true) ||
                        msg.contains("invalid", ignoreCase = true) ||
                        msg.contains("disconnect", ignoreCase = true) ||
                        msg.contains("permission", ignoreCase = true) ||
                        msg.contains("api key", ignoreCase = true)
                    )
                Text(
                    text = when {
                        !hasKey -> "Add your Google API key in Settings"
                        ui.isConnected && liveKitManager.isConnected() -> "LiveKit room connected — tap End Voice"
                        ui.isConnected -> "Listening — speak anytime"
                        showCustomMsg -> msg
                        settings.wakeWordEnabled -> "Say \"Hey Nova\" or tap the orb"
                        else -> "Tap the orb to start talking"
                    },
                    fontSize = 13.sp,
                    color = when {
                        !hasKey || isErrorMsg -> ShadcnTokens.Warning
                        ui.orbState == OrbState.THINKING -> accent
                        else -> ShadcnTokens.MutedForeground
                    },
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(bottom = 18.dp),
                )
            }

            // Clean dual action bar
            Row(
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(bottom = 8.dp),
            ) {
                val isConnecting = !ui.isConnected && ui.orbState == OrbState.THINKING
                ShadcnButton(
                    text = when {
                        ui.isConnected -> "End Voice"
                        isConnecting -> "Cancel"
                        else -> "Start Voice"
                    },
                    icon = if (ui.isConnected || isConnecting) Icons.Outlined.Stop else Icons.Outlined.Mic,
                    variant = when {
                        ui.isConnected -> ShadcnButtonVariant.Destructive
                        isConnecting -> ShadcnButtonVariant.Outline
                        else -> ShadcnButtonVariant.Primary
                    },
                    heightDp = 48,
                    onClick = { toggleVoice() },
                    modifier = Modifier.width(164.dp),
                )
                ShadcnButton(
                    text = if (ui.isOverlayActive) "Hide Orb" else "Float Orb",
                    icon = Icons.Outlined.Layers,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 48,
                    onClick = {
                        if (ui.isOverlayActive) NovaForegroundService.stop(context)
                        else NovaForegroundService.start(context)
                    },
                )
            }
        }
    }

    if (showFaceAuth) {
        RealtimeFaceAuthDialog(
            settings = settings,
            onDismiss = { showFaceAuth = false },
            onStartVoiceAfterVerify = {
                if (!geminiLiveEngine.isRunning() && hasKey) {
                    scope.launch {
                        if (liveKitManager.isConnected()) liveKitManager.disconnect()
                        geminiLiveEngine.start(settings = settings, liveModel = settings.liveModel)
                    }
                }
            },
        )
    }
}

@Composable
private fun NovaAiChatTab(
    settings: NovaAppSettings,
    accent: Color,
    aiClient: NovaAiClient,
    entries: MutableList<ChatEntry>,
    activeThreadId: String?,
    onThreadIdChanged: (String?) -> Unit,
    onOpenHistory: () -> Unit,
) {
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val launcher = remember { AppLauncher(context.applicationContext) }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    var input by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }

    val dictationLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val spoken = result.data
                ?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
                ?.firstOrNull()
                ?.trim()
                .orEmpty()
            if (spoken.isNotEmpty()) {
                input = if (input.isBlank()) spoken else "$input $spoken"
            }
        }
    }

    fun submit(prompt: String) {
        val clean = prompt.trim()
        if (clean.isEmpty() || busy) return
        val tid = activeThreadId ?: NovaHistoryStore.startThread("chat", clean.take(42)).also(onThreadIdChanged)
        val history = entries
            .filter { it.meta != "Error" }
            .map { (if (it.isUser) "user" else "assistant") to it.rawText }
        entries.add(ChatEntry("u_${System.currentTimeMillis()}", true, clean))
        NovaHistoryStore.appendMessage(tid, "user", clean, sourceFallback = "chat")
        busy = true
        scope.launch {
            // Instant offline device-command fallback when no API key/backend is configured OR as a fast path.
            val hasCloud = settings.backendUrl.isNotBlank() ||
                settings.googleApiKey.isNotBlank() ||
                settings.openRouterApiKey.isNotBlank() ||
                settings.groqApiKey.isNotBlank()
            if (!hasCloud) {
                val localReply = OfflineCommandExecutor.tryExecute(context, clean)
                if (localReply != null) {
                    entries.add(ChatEntry("a_${System.currentTimeMillis()}", false, localReply, "offline"))
                    NovaHistoryStore.appendMessage(tid, "assistant", localReply, meta = "offline", sourceFallback = "chat")
                    busy = false
                    return@launch
                }
            }
            val assistantId = "a_${System.currentTimeMillis()}"
            var assistantIndex = -1
            val acc = StringBuilder()
            aiClient.stream(
                prompt = clean,
                settings = settings,
                history = history,
                onDelta = { chunk ->
                    acc.append(chunk)
                    val snapshot = acc.toString()
                    withContext(Dispatchers.Main) {
                        if (assistantIndex < 0) {
                            entries.add(ChatEntry(assistantId, false, snapshot, "Streaming..."))
                            assistantIndex = entries.lastIndex
                        } else if (assistantIndex < entries.size && entries[assistantIndex].id == assistantId) {
                            entries[assistantIndex] = entries[assistantIndex].copy(rawText = snapshot)
                        }
                    }
                },
            ).fold(
                onSuccess = { reply ->
                    val meta = "${reply.providerUsed} • ${reply.latencyMs}ms"
                    if (assistantIndex in entries.indices && entries[assistantIndex].id == assistantId) {
                        entries[assistantIndex] = ChatEntry(assistantId, false, reply.text, meta)
                    } else {
                        entries.add(ChatEntry(assistantId, false, reply.text, meta))
                    }
                    NovaHistoryStore.appendMessage(tid, "assistant", reply.text, meta = meta, sourceFallback = "chat")
                },
                onFailure = { err ->
                    val localFallback = OfflineCommandExecutor.tryExecute(context, clean)
                    if (localFallback != null) {
                        entries.add(ChatEntry(assistantId, false, localFallback, "offline fallback"))
                        NovaHistoryStore.appendMessage(tid, "assistant", localFallback, meta = "offline fallback", sourceFallback = "chat")
                    } else {
                        entries.add(
                            ChatEntry(
                                id = "e_${System.currentTimeMillis()}",
                                isUser = false,
                                rawText = err.message ?: "Request failed",
                                meta = "Error",
                            ),
                        )
                    }
                },
            )
            busy = false
        }
    }

    LaunchedEffect(entries.size) {
        if (entries.isNotEmpty()) listState.animateScrollToItem(entries.lastIndex)
    }

    Column(modifier = Modifier.fillMaxSize()) {
        // Clean ChatGPT-style top bar
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Nova AI", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                ShadcnBadge(text = settings.geminiModel)
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                IconButton(onClick = onOpenHistory, modifier = Modifier.size(34.dp)) {
                    Icon(Icons.Outlined.History, contentDescription = "History", tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(19.dp))
                }
                ShadcnButton(
                    text = "New",
                    icon = Icons.Outlined.Add,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 34,
                    onClick = {
                        entries.clear()
                        onThreadIdChanged(null)
                    },
                )
            }
        }
        HorizontalDivider(color = ShadcnTokens.Border)

        // Messages area
        LazyColumn(
            state = listState,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            if (entries.isEmpty()) {
                item {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 36.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text("How can I help?", style = MaterialTheme.typography.headlineMedium)
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            "Powered by Gemini, OpenRouter & Groq with interactive cards.",
                            style = MaterialTheme.typography.bodySmall,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(modifier = Modifier.height(22.dp))
                        listOf(
                            "Plan my day as a clean checklist card",
                            "Compare top AI models as metrics",
                            "Give me 5 Android automation ideas",
                        ).forEach { suggestion ->
                            Surface(
                                onClick = { submit(suggestion) },
                                color = ShadcnTokens.Card,
                                shape = RoundedCornerShape(10.dp),
                                border = BorderStroke(1.dp, ShadcnTokens.Border),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(bottom = 8.dp),
                            ) {
                                Text(
                                    text = suggestion,
                                    fontSize = 13.sp,
                                    color = ShadcnTokens.Foreground,
                                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                )
                            }
                        }
                    }
                }
            }

            items(entries, key = { it.id }) { item ->
                val parsed = remember(item.rawText) { OpenUiParser.parse(item.rawText) }
                if (item.isUser) {
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                        Surface(
                            color = ShadcnTokens.Muted,
                            shape = RoundedCornerShape(16.dp),
                            border = BorderStroke(1.dp, ShadcnTokens.Border),
                            modifier = Modifier.padding(start = 48.dp),
                        ) {
                            Text(
                                text = parsed.prose,
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                            )
                        }
                    }
                } else {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .animateContentSize(),
                    ) {
                        if (parsed.prose.isNotBlank()) {
                            MarkdownMessageView(text = parsed.prose)
                        }
                        if (parsed.card != null) {
                            Spacer(modifier = Modifier.height(10.dp))
                            OpenUiCardView(parsed.card, accent) { action, value ->
                                when (action.lowercase()) {
                                    "open_app" -> launcher.launchApp(value)
                                    "deep_link" -> launcher.deepLink(value)
                                    else -> submit(value)
                                }
                            }
                        }
                        Row(
                            modifier = Modifier.padding(top = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            if (item.meta.isNotBlank()) {
                                Text(item.meta, style = MaterialTheme.typography.labelSmall)
                            }
                            Icon(
                                imageVector = Icons.Outlined.ContentCopy,
                                contentDescription = "Copy",
                                tint = ShadcnTokens.MutedForeground,
                                modifier = Modifier
                                    .size(14.dp)
                                    .clickable { clipboard.setText(AnnotatedString(parsed.prose)) },
                            )
                        }
                    }
                }
            }
        }

        if (busy) LinearProgressIndicator(color = ShadcnTokens.Foreground, modifier = Modifier.fillMaxWidth())

        // Clean ChatGPT-style sticky composer
        HorizontalDivider(color = ShadcnTokens.Border)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .background(ShadcnTokens.Background)
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            ShadcnInput(
                value = input,
                onValueChange = { input = it },
                placeholder = "Message ${settings.assistantName}...",
                modifier = Modifier.weight(1f),
            )
            Surface(
                onClick = {
                    val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                        putExtra(RecognizerIntent.EXTRA_LANGUAGE, NovaSystemPrompt.resolveTtsLocaleTag(settings.language))
                        putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak your message to Nova")
                    }
                    try {
                        dictationLauncher.launch(intent)
                    } catch (e: Exception) {
                        Log.w("MainScreen", "Speech dictation launcher unavailable.", e)
                    }
                },
                shape = CircleShape,
                color = ShadcnTokens.Muted,
                border = BorderStroke(1.dp, ShadcnTokens.Border),
                modifier = Modifier.size(40.dp),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(
                        imageVector = Icons.Outlined.Mic,
                        contentDescription = "Dictate message",
                        tint = ShadcnTokens.Foreground,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
            Surface(
                onClick = {
                    val t = input
                    input = ""
                    submit(t)
                },
                shape = CircleShape,
                color = ShadcnTokens.Primary,
                modifier = Modifier.size(42.dp),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Outlined.Send,
                        contentDescription = "Send",
                        tint = ShadcnTokens.PrimaryForeground,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
        }
    }
}

@Composable
private fun SettingsTab(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    accent: Color,
    liveKitManager: NovaLiveKitManager,
    aiClient: NovaAiClient,
    isVoiceRunning: Boolean,
    onOpenPermissions: () -> Unit,
    onOpenHistory: () -> Unit,
    onOpenRoutines: () -> Unit,
    onOpenGuide: () -> Unit,
    onOpenCricket: () -> Unit,
    onOpenInfoPage: (InfoPageType) -> Unit,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val ui by NovaStateHolder.state.collectAsState()
    val perms = remember { PermissionChecker.snapshot(context) }
    var showResetConfirm by remember { mutableStateOf(false) }

    var section by remember { mutableIntStateOf(0) }
    var googleKey by remember(settings.googleApiKey) { mutableStateOf(settings.googleApiKey) }
    var openRouterKey by remember(settings.openRouterApiKey) { mutableStateOf(settings.openRouterApiKey) }
    var groqKey by remember(settings.groqApiKey) { mutableStateOf(settings.groqApiKey) }
    var roomName by remember(settings.customRoomName) { mutableStateOf(settings.customRoomName) }
    var assistantName by remember(settings.assistantName) { mutableStateOf(settings.assistantName) }
    var ownerName by remember(settings.ownerName) { mutableStateOf(settings.ownerName) }
    var city by remember(settings.homeCity) { mutableStateOf(settings.homeCity) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        ShadcnSectionHeader(
            title = "Settings",
            description = "Manage AI models, API keys, appearance & Android controls",
        )

        ShadcnSegmentedTabs(
            items = listOf("General", "Keys", "Look", "System"),
            selectedIndex = section,
            onSelect = { section = it },
        )

        when (section) {
            0 -> {
                UserVerificationCard(
                    configStore = configStore,
                    settings = settings,
                    aiClient = aiClient,
                    isVoiceRunning = isVoiceRunning,
                    onShowToast = onShowToast,
                )
                TouchGuardCard(
                    configStore = configStore,
                    settings = settings,
                    onShowToast = onShowToast,
                )
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        ShadcnSectionHeader(title = "Profile", description = "Personalize how Nova greets and addresses you.", showDivider = true)
                        ShadcnInput(assistantName, { assistantName = it }, label = "Assistant Name", placeholder = "Nova AI")
                        ShadcnInput(ownerName, { ownerName = it }, label = "Your Name", placeholder = "Boss")
                        ShadcnInput(city, { city = it }, label = "Home City", placeholder = "Pune")
                        Text("Default Language", fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                        val langs = listOf("hinglish" to "Hinglish", "kn" to "Kannada", "hi" to "Hindi", "en-IN" to "English")
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            langs.forEach { (code, label) ->
                                ShadcnButton(
                                    text = label,
                                    variant = if (settings.language == code) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                                    heightDp = 34,
                                    onClick = { configStore.update { it.copy(language = code) } },
                                )
                            }
                        }
                        Text("Kannada Style / Dialect", fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            NovaSystemPrompt.kannadaStyleSpecs.forEach { (id, label) ->
                                ShadcnButton(
                                    text = label,
                                    variant = if (settings.kannadaStyle == id) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                                    heightDp = 32,
                                    onClick = {
                                        configStore.update { it.copy(kannadaStyle = id) }
                                        onShowToast("Kannada style: $label")
                                    },
                                )
                            }
                        }
                        Text("Speaking Pace", fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            listOf("slow" to "Slow", "natural" to "Natural", "brisk" to "Brisk").forEach { (id, label) ->
                                ShadcnButton(
                                    text = label,
                                    variant = if (settings.speakingPace == id) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                                    heightDp = 34,
                                    onClick = { configStore.update { it.copy(speakingPace = id) } },
                                )
                            }
                        }
                        ShadcnToggleRow(
                            title = "\"Hey Nova\" Wake Word",
                            description = "Works in foreground and with the floating orb over other apps.",
                            checked = settings.wakeWordEnabled,
                            onCheckedChange = { v ->
                                configStore.update { it.copy(wakeWordEnabled = v) }
                                if (v) NovaVoiceRuntime.ensureBackgroundServiceIfNeeded(context)
                                NovaVoiceRuntime.syncWakeState()
                            },
                        )
                        ShadcnToggleRow(
                            title = "Wake on Lock Screen",
                            description = "Keep \"Hey Nova\" active when screen is locked/off (uses foreground service + WakeLock).",
                            checked = settings.lockScreenWakeEnabled,
                            onCheckedChange = { v ->
                                configStore.update { it.copy(lockScreenWakeEnabled = v) }
                                if (v && settings.wakeWordEnabled) NovaVoiceRuntime.ensureBackgroundServiceIfNeeded(context)
                                NovaVoiceRuntime.syncWakeState()
                            },
                        )
                        val modelState by OfflineWakeModelManager.state.collectAsState()
                        LaunchedEffect(Unit) { OfflineWakeModelManager.refreshState(context) }
                        Surface(
                            color = ShadcnTokens.Muted,
                            shape = RoundedCornerShape(10.dp),
                            border = BorderStroke(1.dp, ShadcnTokens.Border),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                                        Text("Offline Wake Model (Vosk)", fontSize = 12.5.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
                                        val desc = when (val ms = modelState) {
                                            OfflineModelState.NotInstalled -> "Optional ~36 MB download for 100% offline wake word."
                                            is OfflineModelState.Downloading -> ms.status
                                            is OfflineModelState.Ready -> "Installed • 100% offline, zero API quota."
                                            is OfflineModelState.Error -> ms.message
                                        }
                                        Text(desc, fontSize = 11.sp, color = if (modelState is OfflineModelState.Ready) ShadcnTokens.Success else ShadcnTokens.MutedForeground)
                                    }
                                    when (modelState) {
                                        is OfflineModelState.Ready -> ShadcnButton(
                                            text = "Delete",
                                            variant = ShadcnButtonVariant.Outline,
                                            heightDp = 32,
                                            onClick = {
                                                OfflineWakeModelManager.deleteModel(context)
                                                NovaVoiceRuntime.restartWakeWordIfActive()
                                                onShowToast("Offline model removed")
                                            },
                                        )
                                        is OfflineModelState.Downloading -> Unit
                                        else -> ShadcnButton(
                                            text = "Download",
                                            heightDp = 32,
                                            onClick = {
                                                scope.launch {
                                                    OfflineWakeModelManager.downloadModel(context).fold(
                                                        onSuccess = {
                                                            NovaVoiceRuntime.restartWakeWordIfActive()
                                                            onShowToast("Offline wake word ready")
                                                        },
                                                        onFailure = { onShowToast("Download failed") },
                                                    )
                                                }
                                            },
                                        )
                                    }
                                }
                                if (modelState is OfflineModelState.Downloading) {
                                    LinearProgressIndicator(
                                        progress = { (modelState as OfflineModelState.Downloading).progress },
                                        color = ShadcnTokens.Foreground,
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                }
                            }
                        }
                        ShadcnToggleRow(
                            title = "Smart Message Reader",
                            description = "Read incoming WhatsApp, Telegram & SMS alerts aloud.",
                            checked = settings.smartNotifReadEnabled,
                            onCheckedChange = { v -> configStore.update { it.copy(smartNotifReadEnabled = v) } },
                        )
                        ShadcnToggleRow(
                            title = "Headphones Only (Privacy)",
                            description = "Only announce messages when wired or BT audio is connected.",
                            checked = settings.smartNotifHeadphonesOnly,
                            onCheckedChange = { v -> configStore.update { it.copy(smartNotifHeadphonesOnly = v) } },
                        )
                        ShadcnToggleRow(
                            title = "Night Mode (22:00–00:00)",
                            description = "Calmer, softer responses late at night.",
                            checked = settings.nightModeAuto,
                            onCheckedChange = { v -> configStore.update { it.copy(nightModeAuto = v) } },
                        )
                        ShadcnToggleRow(
                            title = "Quiet Check-ins",
                            description = "If you go quiet in live voice, Nova checks in warmly based on mood.",
                            checked = settings.idleCheckInEnabled,
                            onCheckedChange = { v -> configStore.update { it.copy(idleCheckInEnabled = v) } },
                        )
                        Text("Humor & Teasing", fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            listOf("off" to "Off", "subtle" to "Subtle", "balanced" to "Balanced", "playful" to "Playful").forEach { (id, label) ->
                                ShadcnButton(
                                    text = label,
                                    variant = if (settings.banterLevel == id) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                                    heightDp = 34,
                                    onClick = { configStore.update { it.copy(banterLevel = id) } },
                                )
                            }
                        }
                        ShadcnButton(
                            text = "Save Profile",
                            onClick = {
                                configStore.update {
                                    it.copy(assistantName = assistantName, ownerName = ownerName, homeCity = city)
                                }
                                onShowToast("Successfully Saved")
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
            1 -> {
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        ShadcnSectionHeader(
                            title = "AI Providers & API Keys",
                            description = "Encrypted on-device via Android KeyStore (AES-256-GCM).",
                            showDivider = true,
                        )
                        val providers = listOf("gemini", "openrouter", "groq")
                        ShadcnSegmentedTabs(
                            items = listOf("Gemini", "OpenRouter", "Groq"),
                            selectedIndex = providers.indexOf(settings.preferredProvider).coerceAtLeast(0),
                            onSelect = { idx -> configStore.update { it.copy(preferredProvider = providers[idx]) } },
                        )
                        ShadcnInput(googleKey, { googleKey = it }, label = "Google API Key", placeholder = "AIza...", isPassword = true, helperText = "Required for direct Gemini Live Voice & Vision.")
                        ShadcnInput(openRouterKey, { openRouterKey = it }, label = "OpenRouter API Key", placeholder = "sk-or-...", isPassword = true)
                        ShadcnInput(groqKey, { groqKey = it }, label = "Groq API Key", placeholder = "gsk_...", isPassword = true)
                        ShadcnButton(
                            text = "Save Encrypted Keys",
                            icon = Icons.Outlined.Lock,
                            onClick = {
                                configStore.update {
                                    it.copy(googleApiKey = googleKey, openRouterApiKey = openRouterKey, groqApiKey = groqKey)
                                }
                                onShowToast("Successfully Saved")
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }

                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        ShadcnSectionHeader(
                            title = "Voice & Live Model",
                            description = "Locked to LiveKit Leda voice for consistent natural human delivery.",
                            showDivider = true,
                        )
                        ShadcnBadge(text = "Voice: Leda • Locked", tone = ShadcnTokens.Success, filled = true)
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            listOf(
                                "gemini-3.1-flash-live-preview" to "Gemini 3.1 Live",
                                "gemini-2.5-flash-native-audio-preview-12-2025" to "Gemini 2.5 Audio",
                            ).forEach { (id, label) ->
                                ShadcnButton(
                                    text = label,
                                    variant = if (settings.liveModel == id) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                                    heightDp = 34,
                                    onClick = { configStore.update { it.copy(liveModel = id) } },
                                )
                            }
                        }
                    }
                }
            }
            2 -> {
                ShadcnCard {
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        NovaOrb(
                            state = ui.orbState,
                            size = 150.dp,
                            edition = settings.orbEdition,
                            accentOverride = accent,
                            audioLevel = 0.2f,
                            dense = true,
                        )
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            OrbEdition.entries.forEach { ed ->
                                ShadcnButton(
                                    text = ed.label.substringBefore(" "),
                                    variant = if (settings.orbEdition == ed) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                                    heightDp = 34,
                                    onClick = { configStore.update { it.copy(orbEdition = ed) } },
                                )
                            }
                        }
                        HorizontalDivider(color = ShadcnTokens.Border)
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            kNovaThemes.forEach { t ->
                                val selected = t.id == settings.themeId
                                Box(
                                    modifier = Modifier
                                        .size(30.dp)
                                        .clip(CircleShape)
                                        .background(Color(t.hex))
                                        .border(
                                            width = if (selected) 2.5.dp else 0.dp,
                                            color = if (selected) ShadcnTokens.Foreground else Color.Transparent,
                                            shape = CircleShape,
                                        )
                                        .clickable { configStore.update { it.copy(themeId = t.id) } },
                                )
                            }
                        }
                    }
                }
            }
            else -> {
                val ok = settings.backendUrl.isNotBlank() || LiveKitTokenGenerator.hasBuiltInCredentials()
                val storeSnap by NovaHistoryStore.snapshot.collectAsState()
                var backendUrl by remember(settings.backendUrl) { mutableStateOf(settings.backendUrl) }
                var backendPin by remember(settings.backendPin) { mutableStateOf(settings.backendPin) }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ShadcnStatTile("History", "${storeSnap.threads.size}", "Saved Chats", modifier = Modifier.weight(1f))
                    ShadcnStatTile("Memory", "${storeSnap.facts.size}", "${storeSnap.reminders.count { !it.done }} Reminders", modifier = Modifier.weight(1f))
                }
                ShadcnButton(
                    text = "How Nova Works (Feature Guide)",
                    icon = Icons.AutoMirrored.Outlined.HelpOutline,
                    variant = ShadcnButtonVariant.Primary,
                    onClick = onOpenGuide,
                    modifier = Modifier.fillMaxWidth(),
                )
                ShadcnButton(
                    text = "Cricket Updates (Live, Fixtures & News)",
                    icon = Icons.Outlined.AutoAwesome,
                    variant = ShadcnButtonVariant.Secondary,
                    onClick = onOpenCricket,
                    modifier = Modifier.fillMaxWidth(),
                )
                ShadcnButton(
                    text = "Routines Hub (One-Tap & Custom)",
                    icon = Icons.Outlined.PlayArrow,
                    variant = ShadcnButtonVariant.Secondary,
                    onClick = onOpenRoutines,
                    modifier = Modifier.fillMaxWidth(),
                )
                ShadcnButton(
                    text = "History, Notes & Reminders",
                    icon = Icons.Outlined.History,
                    variant = ShadcnButtonVariant.Outline,
                    onClick = onOpenHistory,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ShadcnStatTile("Backend", if (settings.backendUrl.isNotBlank()) "Linked" else "Local", "API / Token", valueColor = if (settings.backendUrl.isNotBlank()) ShadcnTokens.Success else ShadcnTokens.MutedForeground, modifier = Modifier.weight(1f))
                    ShadcnStatTile("Overlay", if (perms.overlay) "Ready" else "Off", "System", valueColor = if (perms.overlay) ShadcnTokens.Success else ShadcnTokens.Warning, modifier = Modifier.weight(1f))
                }
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        ShadcnSectionHeader(
                            title = "Standalone Friends Backend (Optional)",
                            description = "Deploy nova_backend/ to Render/Railway/Docker. No PC agent.py needed.",
                            showDivider = true,
                        )
                        ShadcnInput(backendUrl, { backendUrl = it }, label = "Backend HTTPS URL", placeholder = "https://nova-mobile-backend.onrender.com")
                        ShadcnInput(backendPin, { backendPin = it }, label = "Friends Access PIN", placeholder = "Optional shared PIN", isPassword = true)
                        ShadcnButton(
                            text = "Save Backend",
                            onClick = {
                                configStore.update { it.copy(backendUrl = backendUrl, backendPin = backendPin) }
                                onShowToast("Successfully Saved")
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        ShadcnSectionHeader(
                            title = "LiveKit Room",
                            description = "Uses bundled .env credentials when testing directly.",
                            showDivider = true,
                        )
                        ShadcnInput(roomName, { roomName = it }, label = "Room Name", placeholder = "nova-mobile-room")
                        ShadcnToggleRow(
                            title = "Auto-Connect LiveKit",
                            description = "Join this voice room automatically whenever the app starts.",
                            checked = settings.autoConnectLiveKit,
                            onCheckedChange = { v -> configStore.update { it.copy(autoConnectLiveKit = v) } },
                        )
                        ShadcnButton(
                            text = if (ui.isConnected) "Disconnect LiveKit" else "Connect LiveKit",
                            variant = ShadcnButtonVariant.Outline,
                            enabled = ok,
                            onClick = {
                                scope.launch {
                                    if (ui.isConnected) liveKitManager.disconnect()
                                    else {
                                        configStore.update { it.copy(customRoomName = roomName) }
                                        val identity = "nova-${ownerName.lowercase().replace(" ", "-")}"
                                        if (settings.backendUrl.isNotBlank()) {
                                            val res = LiveKitTokenGenerator.fetchBackendLiveKitToken(
                                                backendUrl = settings.backendUrl,
                                                room = roomName,
                                                identity = identity,
                                                name = ownerName,
                                                pin = settings.backendPin,
                                            )
                                            res.onSuccess { lk ->
                                                liveKitManager.connect(lk.url, lk.token, enableMic = true)
                                            }.onFailure { err ->
                                                onShowToast(err.message ?: "Could not get LiveKit token")
                                            }
                                        } else {
                                            val token = LiveKitTokenGenerator.generateAccessToken(
                                                roomName = roomName,
                                                identity = identity,
                                            )
                                            liveKitManager.connect(BuildConfig.LIVEKIT_URL, token, enableMic = true)
                                        }
                                    }
                                }
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        ShadcnSectionHeader(
                            title = "Android Permissions & Safety",
                            description = "Hold Volume Down for 1.5s anytime to trigger emergency stop.",
                            showDivider = true,
                        )
                        ShadcnButton(
                            text = "Open Permissions Setup",
                            variant = ShadcnButtonVariant.Secondary,
                            onClick = onOpenPermissions,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                HelpMaxCard(
                    configStore = configStore,
                    settings = settings,
                    onShowToast = onShowToast,
                )
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        ShadcnSectionHeader(
                            title = "Help, Legal & About",
                            description = "Privacy policy, terms, voice guide & open-source credits.",
                            showDivider = true,
                        )
                        InfoPageType.entries.forEach { page ->
                            ShadcnButton(
                                text = page.title,
                                variant = ShadcnButtonVariant.Outline,
                                onClick = { onOpenInfoPage(page) },
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                }
                ShadcnCard {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        ShadcnSectionHeader(
                            title = "Data & Privacy Reset",
                            description = "Erase all encrypted API keys, backend URL, PIN & local settings.",
                            showDivider = true,
                        )
                        ShadcnButton(
                            text = "Clear All Local Data",
                            variant = ShadcnButtonVariant.Destructive,
                            onClick = { showResetConfirm = true },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                if (showResetConfirm) {
                    AlertDialog(
                        onDismissRequest = { showResetConfirm = false },
                        containerColor = ShadcnTokens.Card,
                        title = { Text("Clear all local data?", color = ShadcnTokens.Foreground) },
                        text = {
                            Text(
                                "This removes all saved API keys, backend PIN, and custom preferences from this device.",
                                color = ShadcnTokens.MutedForeground,
                            )
                        },
                        confirmButton = {
                            TextButton(
                                onClick = {
                                    configStore.clearAllData()
                                    showResetConfirm = false
                                    onShowToast("Local Data Cleared")
                                },
                            ) {
                                Text("Clear", color = ShadcnTokens.Destructive)
                            }
                        },
                        dismissButton = {
                            TextButton(onClick = { showResetConfirm = false }) {
                                Text("Cancel", color = ShadcnTokens.Foreground)
                            }
                        },
                    )
                }
            }
        }
    }
}
