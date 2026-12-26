package com.nova.assistant.ui.onboarding

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.outlined.AccessibilityNew
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.ExpandLess
import androidx.compose.material.icons.outlined.ExpandMore
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.material.icons.outlined.Forum
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.Layers
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.NotificationsActive
import androidx.compose.material.icons.outlined.PhoneInTalk
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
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
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.R
import com.nova.assistant.core.OrbState
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.OrbEdition
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.permissions.NovaPermissionsSnapshot
import com.nova.assistant.permissions.PermissionChecker
import com.nova.assistant.ui.auth.GoogleAccountCard
import com.nova.assistant.ui.components.NovaOrb
import com.nova.assistant.ui.legal.InfoDocumentScreen
import com.nova.assistant.ui.legal.InfoPageType
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnStatTile
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.launch

@Composable
fun OnboardingScreen(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    permissions: NovaPermissionsSnapshot,
    accent: Color,
    onRefreshPermissions: () -> Unit,
    onContinue: () -> Unit,
) {
    val pagerState = rememberPagerState(pageCount = { 5 })
    val scope = rememberCoroutineScope()
    var activeDoc by remember { mutableStateOf<InfoPageType?>(null) }

    if (activeDoc != null) {
        InfoDocumentScreen(
            page = activeDoc!!,
            onBack = { activeDoc = null },
        )
        return
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(ShadcnTokens.Background),
    ) {
        Image(
            painter = painterResource(id = R.drawable.nova_onboarding_bg),
            contentDescription = null,
            contentScale = ContentScale.Crop,
            alpha = 0.45f,
            modifier = Modifier.fillMaxSize(),
        )
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        colors = listOf(
                            Color(0x9909090B),
                            Color(0xBB09090B),
                            Color(0xF509090B),
                        ),
                    ),
                ),
        )

        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding(),
        ) {
            // Flat clean header bar (no overlapping)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 20.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = settings.assistantName,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = ShadcnTokens.Foreground,
                )
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    ShadcnBadge(text = "${pagerState.currentPage + 1} / 5")
                    if (pagerState.currentPage < 3) {
                        ShadcnButton(
                            text = "Skip",
                            variant = ShadcnButtonVariant.Ghost,
                            heightDp = 34,
                            onClick = { scope.launch { pagerState.animateScrollToPage(3) } },
                        )
                    }
                }
            }

            HorizontalDivider(color = ShadcnTokens.Border.copy(alpha = 0.65f))

            // Responsive scrollable pages
            HorizontalPager(
                state = pagerState,
                modifier = Modifier.weight(1f),
            ) { page ->
                when (page) {
                    0 -> WelcomePage(settings = settings, accent = accent)
                    1 -> CapabilitiesPage(assistantName = settings.assistantName, accent = accent)
                    2 -> InteractivePreviewPage(
                        configStore = configStore,
                        settings = settings,
                        accent = accent,
                    )
                    3 -> PermissionsPage(
                        permissions = permissions,
                        onRefreshPermissions = onRefreshPermissions,
                    )
                    else -> FinishPage(
                        configStore = configStore,
                        settings = settings,
                        permissions = permissions,
                        onOpenDoc = { activeDoc = it },
                    )
                }
            }

            // Sticky footer navigation (flat hairline divider, zero overlap)
            HorizontalDivider(color = ShadcnTokens.Border.copy(alpha = 0.65f))
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color(0xE609090B))
                    .padding(horizontal = 20.dp, vertical = 14.dp),
            ) {
                // Progress indicators
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.Center,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    repeat(5) { idx ->
                        val active = idx == pagerState.currentPage
                        val w by animateDpAsState(
                            targetValue = if (active) 24.dp else 6.dp,
                            animationSpec = spring(stiffness = Spring.StiffnessMediumLow),
                            label = "onbDotW",
                        )
                        val c by animateColorAsState(
                            targetValue = if (active) ShadcnTokens.Foreground else ShadcnTokens.BorderStrong,
                            label = "onbDotC",
                        )
                        Box(
                            modifier = Modifier
                                .padding(horizontal = 3.dp)
                                .height(4.dp)
                                .width(w)
                                .clip(RoundedCornerShape(4.dp))
                                .background(c),
                        )
                    }
                }
                Spacer(modifier = Modifier.height(14.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    if (pagerState.currentPage > 0) {
                        ShadcnButton(
                            text = "Back",
                            variant = ShadcnButtonVariant.Outline,
                            onClick = { scope.launch { pagerState.animateScrollToPage(pagerState.currentPage - 1) } },
                            modifier = Modifier.width(96.dp),
                        )
                    }
                    val isLast = pagerState.currentPage == 4
                    val nextEnabled = when (pagerState.currentPage) {
                        3 -> permissions.allCoreGranted
                        4 -> settings.acceptedTerms && settings.isGoogleSignedIn
                        else -> true
                    }
                    ShadcnButton(
                        text = when (pagerState.currentPage) {
                            0 -> "Get Started"
                            3 -> if (permissions.allCoreGranted) "Continue" else "Grant Mic & Overlay"
                            4 -> when {
                                !settings.isGoogleSignedIn -> "Sign in with Google to Launch"
                                !settings.acceptedTerms -> "Accept Terms to Launch"
                                else -> "Launch ${settings.assistantName}"
                            }
                            else -> "Next"
                        },
                        icon = if (nextEnabled) Icons.AutoMirrored.Outlined.ArrowForward else null,
                        enabled = nextEnabled,
                        onClick = {
                            if (isLast) onContinue()
                            else scope.launch { pagerState.animateScrollToPage(pagerState.currentPage + 1) }
                        },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }
    }
}

@Composable
private fun WelcomePage(
    settings: NovaAppSettings,
    accent: Color,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 24.dp, vertical = 20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        NovaOrb(
            state = OrbState.IDLE,
            size = 210.dp,
            edition = settings.orbEdition,
            accentOverride = accent,
            audioLevel = 0.16f,
            dense = true,
        )
        Spacer(modifier = Modifier.height(24.dp))
        ShadcnBadge(text = "Voice, Vision & Android AI Companion", tone = accent, filled = true)
        Spacer(modifier = Modifier.height(14.dp))
        Text(
            text = "Meet ${settings.assistantName}",
            style = MaterialTheme.typography.displaySmall,
            textAlign = TextAlign.Center,
        )
        Spacer(modifier = Modifier.height(10.dp))
        Text(
            text = "Talk naturally in English, Hindi, Hinglish, or Kannada to control apps, make WhatsApp voice & video calls, manage incoming calls, read screens, run routines, and stay safe.",
            style = MaterialTheme.typography.bodyMedium,
            color = ShadcnTokens.MutedForeground,
            textAlign = TextAlign.Center,
        )
        Spacer(modifier = Modifier.height(22.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            ShadcnStatTile(label = "Voice", value = "Leda", subtext = "EN • HI • KN", modifier = Modifier.weight(1f))
            ShadcnStatTile(label = "Tools", value = "90+", subtext = "Native OS", modifier = Modifier.weight(1f))
            ShadcnStatTile(label = "Safety", value = "On", subtext = "Guard • SOS", modifier = Modifier.weight(1f))
        }
    }
}

@Composable
private fun CapabilitiesPage(
    assistantName: String,
    accent: Color,
) {
    val capabilities = listOf(
        Triple(
            Icons.Outlined.GraphicEq,
            "\"Hey Nova\" Wake Word & Live Voice",
            "Steady 16 kHz wake detection (optional ~36 MB offline Vosk model) plus Gemini 3.8 Live audio in the Leda voice with echo cancellation & barge-in.",
        ),
        Triple(
            Icons.Outlined.Call,
            "WhatsApp Voice, Video & Messaging",
            "Places WhatsApp & WhatsApp Business voice and video calls, searches contacts, and auto-sends messages via Contacts or Accessibility.",
        ),
        Triple(
            Icons.Outlined.PhoneInTalk,
            "Call Assistant & Help Nova SOS",
            "Announces callers with Pick, Reject & Reject+SMS, creates missed-call reminders, and replies to trusted SOS texts with location, battery & callback.",
        ),
        Triple(
            Icons.Outlined.CameraAlt,
            "Floating Orb & Ask Screen Vision",
            "Draggable orb over any app with long-press Quick Menu (Voice, Ask Screen, Routines, Hide). Summarizes 720p screenshots with Gemini Vision.",
        ),
        Triple(
            Icons.Outlined.Apps,
            "Apps, Routines & Smart Notifications",
            "90+ tools for apps, YouTube, Spotify, maps, alarms, system toggles, daily & custom routines, and headphones-only notification reading & replies.",
        ),
        Triple(
            Icons.Outlined.Forum,
            "Streaming Chat, Notes & Reminders",
            "Token-streaming chat (Gemini, OpenRouter, Groq) with Markdown, copyable code, OpenUI cards, dictation, offline commands, memory & AlarmManager reminders.",
        ),
        Triple(
            Icons.Outlined.FavoriteBorder,
            "Emotions, Banter & Night Mode",
            "On-device mood detection adapts tone and pacing across English, Hindi, Hinglish & Kannada, with quiet check-ins, optional teasing & calm Night Mode.",
        ),
        Triple(
            Icons.Outlined.Security,
            "Owner Lock, Guardrail & Emergency Stop",
            "Optional voice, face + liveness & PIN verification. Pauses UPI, payments, calls, checkout & deletes; hold Volume Down 1.5s anytime to abort.",
        ),
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Everything $assistantName can do", style = MaterialTheme.typography.headlineMedium)
        Text(
            "${NovaFeatureCatalog.features.size} built-in features designed for live voice, automation, and safety.",
            style = MaterialTheme.typography.bodySmall,
        )
        Spacer(modifier = Modifier.height(4.dp))

        capabilities.forEach { (icon, title, desc) ->
            ShadcnCard(contentPadding = PaddingValues(14.dp)) {
                Row(verticalAlignment = Alignment.Top) {
                    Surface(
                        color = ShadcnTokens.Muted,
                        shape = RoundedCornerShape(8.dp),
                        border = BorderStroke(1.dp, ShadcnTokens.Border),
                        modifier = Modifier.size(36.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(icon, contentDescription = null, tint = accent, modifier = Modifier.size(18.dp))
                        }
                    }
                    Spacer(modifier = Modifier.width(12.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(title, fontSize = 14.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(desc, fontSize = 12.sp, lineHeight = 17.sp, color = ShadcnTokens.MutedForeground)
                    }
                }
            }
        }
    }
}

@Composable
private fun InteractivePreviewPage(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    accent: Color,
) {
    var safetyDemoOpen by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            Text("Personalize your orb", style = MaterialTheme.typography.headlineMedium)
            Text(
                "Tap any style to preview it live before launching.",
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(top = 2.dp),
            )
        }

        ShadcnCard(contentPadding = PaddingValues(vertical = 18.dp, horizontal = 14.dp)) {
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                NovaOrb(
                    state = OrbState.LISTENING,
                    size = 160.dp,
                    edition = settings.orbEdition,
                    accentOverride = accent,
                    audioLevel = 0.25f,
                    dense = true,
                )
                Spacer(modifier = Modifier.height(10.dp))
                Text(settings.orbEdition.label, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                Text(settings.orbEdition.tagline, fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                Spacer(modifier = Modifier.height(14.dp))
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OrbEdition.entries.forEach { ed ->
                        val selected = ed == settings.orbEdition
                        ShadcnButton(
                            text = ed.label.substringBefore(" "),
                            variant = if (selected) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                            heightDp = 36,
                            onClick = { configStore.update { it.copy(orbEdition = ed) } },
                        )
                    }
                }
            }
        }

        ShadcnCard {
            var ownerName by remember(settings.ownerName) { mutableStateOf(settings.ownerName) }
            var homeCity by remember(settings.homeCity) { mutableStateOf(settings.homeCity) }
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Personal details", fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    ShadcnInput(
                        value = ownerName,
                        onValueChange = {
                            ownerName = it
                            configStore.update { s -> s.copy(ownerName = it) }
                        },
                        label = "Your name",
                        placeholder = "Your name",
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnInput(
                        value = homeCity,
                        onValueChange = {
                            homeCity = it
                            configStore.update { s -> s.copy(homeCity = it) }
                        },
                        label = "City",
                        placeholder = "Pune",
                        modifier = Modifier.weight(1f),
                    )
                }
                Text("Default language", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    listOf(
                        "hinglish" to "Hinglish",
                        "en" to "English",
                        "hi" to "Hindi",
                        "kn" to "Kannada",
                    ).forEach { (code, label) ->
                        val selected = settings.language.equals(code, ignoreCase = true)
                        ShadcnButton(
                            text = label,
                            variant = if (selected) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                            heightDp = 34,
                            onClick = { configStore.update { s -> s.copy(language = code) } },
                        )
                    }
                }
            }
        }

        ShadcnCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Safety Guardrail Preview", fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                    Text("Pauses UPI, payments, calls, WhatsApp, checkout & delete.", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                }
                ShadcnButton(
                    text = if (safetyDemoOpen) "Hide" else "Try",
                    variant = ShadcnButtonVariant.Secondary,
                    heightDp = 34,
                    onClick = { safetyDemoOpen = !safetyDemoOpen },
                )
            }
            Text(
                "Tip: Hold Volume Down for 1.5s anytime to abort automation.",
                fontSize = 11.5.sp,
                color = ShadcnTokens.MutedForeground,
                modifier = Modifier.padding(top = 8.dp),
            )
            AnimatedVisibility(visible = safetyDemoOpen) {
                Surface(
                    color = ShadcnTokens.Warning.copy(alpha = 0.10f),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Warning.copy(alpha = 0.45f)),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 12.dp),
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text("Confirmation Required", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Warning)
                        Text(
                            "Detected action: \"Pay ₹500\" inside Google Pay. Execution paused until you tap Allow or say yes.",
                            fontSize = 12.sp,
                            color = ShadcnTokens.Foreground,
                            modifier = Modifier.padding(top = 4.dp, bottom = 10.dp),
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            ShadcnButton(
                                text = "Deny",
                                variant = ShadcnButtonVariant.Outline,
                                heightDp = 34,
                                onClick = { safetyDemoOpen = false },
                                modifier = Modifier.weight(1f),
                            )
                            ShadcnButton(
                                text = "Allow",
                                variant = ShadcnButtonVariant.Primary,
                                heightDp = 34,
                                onClick = { safetyDemoOpen = false },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun PermissionsPage(
    permissions: NovaPermissionsSnapshot,
    onRefreshPermissions: () -> Unit,
) {
    val context = LocalContext.current
    var showRestrictedGuide by remember { mutableStateOf(!permissions.accessibility) }
    var extraPermTick by remember { mutableIntStateOf(0) }
    val callsSmsLocGranted = remember(permissions, extraPermTick) {
        val phone = ContextCompat.checkSelfPermission(context, Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED
        val sms = ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS) == PackageManager.PERMISSION_GRANTED
        val loc = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        phone && sms && loc
    }

    val runtimeLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) {
        extraPermTick++
        onRefreshPermissions()
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Permissions", style = MaterialTheme.typography.headlineMedium)
        Text(
            "Microphone and Overlay are required. Accessibility, Notifications, and Calls/SMS unlock full hands-free control & SOS.",
            style = MaterialTheme.typography.bodySmall,
        )
        Spacer(modifier = Modifier.height(4.dp))

        PermissionShadcnRow(
            icon = Icons.Outlined.Mic,
            title = "Mic, Camera, Contacts & Alerts",
            desc = "Live voice & wake word, vision & face verify, WhatsApp & phone calls, notifications.",
            granted = permissions.microphone && permissions.camera && permissions.notifications,
            actionLabel = "Grant",
            onAction = {
                val perms = buildList {
                    add(Manifest.permission.RECORD_AUDIO)
                    add(Manifest.permission.CAMERA)
                    add(Manifest.permission.READ_CONTACTS)
                    add(Manifest.permission.CALL_PHONE)
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                        add(Manifest.permission.POST_NOTIFICATIONS)
                    }
                }
                runtimeLauncher.launch(perms.toTypedArray())
            },
        )

        PermissionShadcnRow(
            icon = Icons.Outlined.Layers,
            title = "Display Over Other Apps",
            desc = "Floating orb overlay with tap-to-talk, Ask Screen & quick menu.",
            granted = permissions.overlay,
            actionLabel = "Open",
            onAction = { context.startActivity(PermissionChecker.overlaySettingsIntent(context)) },
        )

        PermissionShadcnRow(
            icon = Icons.Outlined.AccessibilityNew,
            title = "Accessibility Service",
            desc = "Screen reading, Ask Screen, WhatsApp auto-send/call fallback & 1.5s Vol-Down stop.",
            granted = permissions.accessibility,
            actionLabel = "Enable",
            onAction = { context.startActivity(PermissionChecker.accessibilitySettingsIntent()) },
            extra = if (!permissions.accessibility) {
                {
                    HorizontalDivider(color = ShadcnTokens.Border, modifier = Modifier.padding(vertical = 10.dp))
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { showRestrictedGuide = !showRestrictedGuide },
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            "Android 13+ Restricted Settings guide",
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            color = ShadcnTokens.Warning,
                        )
                        Icon(
                            imageVector = if (showRestrictedGuide) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore,
                            contentDescription = null,
                            tint = ShadcnTokens.Warning,
                            modifier = Modifier.size(18.dp),
                        )
                    }
                    AnimatedVisibility(
                        visible = showRestrictedGuide,
                        enter = expandVertically() + fadeIn(),
                        exit = shrinkVertically() + fadeOut(),
                    ) {
                        Column(modifier = Modifier.padding(top = 8.dp)) {
                            Text(
                                "1. Tap Open App Info below.\n" +
                                    "2. Tap ⋮ (top right) → Allow restricted settings.\n" +
                                    "3. Return and tap Enable.",
                                fontSize = 11.5.sp,
                                lineHeight = 17.sp,
                                color = ShadcnTokens.MutedForeground,
                            )
                            Spacer(modifier = Modifier.height(8.dp))
                            ShadcnButton(
                                text = "Open App Info",
                                variant = ShadcnButtonVariant.Outline,
                                heightDp = 36,
                                onClick = { context.startActivity(PermissionChecker.appInfoSettingsIntent(context)) },
                            )
                        }
                    }
                }
            } else {
                null
            },
        )

        PermissionShadcnRow(
            icon = Icons.Outlined.NotificationsActive,
            title = "Notification Listener",
            desc = "Smart message reader, call notifications & inline voice replies.",
            granted = permissions.notificationListener,
            actionLabel = "Enable",
            onAction = { context.startActivity(PermissionChecker.notificationListenerSettingsIntent()) },
        )

        PermissionShadcnRow(
            icon = Icons.Outlined.Shield,
            title = "Calls, SMS & Location (Optional)",
            desc = "Incoming/missed call assistant, Reject+SMS & Help Nova lost-phone SOS.",
            granted = callsSmsLocGranted,
            actionLabel = "Allow",
            onAction = {
                val perms = arrayOf(
                    Manifest.permission.READ_PHONE_STATE,
                    Manifest.permission.ANSWER_PHONE_CALLS,
                    Manifest.permission.READ_CALL_LOG,
                    Manifest.permission.SEND_SMS,
                    Manifest.permission.RECEIVE_SMS,
                    Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION,
                )
                runtimeLauncher.launch(perms)
            },
        )
    }
}

@Composable
private fun PermissionShadcnRow(
    icon: ImageVector,
    title: String,
    desc: String,
    granted: Boolean,
    actionLabel: String,
    onAction: () -> Unit,
    extra: (@Composable () -> Unit)? = null,
) {
    ShadcnCard(
        borderColor = if (granted) ShadcnTokens.Success.copy(alpha = 0.45f) else ShadcnTokens.Border,
        contentPadding = PaddingValues(14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Surface(
                color = if (granted) ShadcnTokens.Success.copy(alpha = 0.14f) else ShadcnTokens.Muted,
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.size(36.dp),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(
                        imageVector = if (granted) Icons.Outlined.CheckCircle else icon,
                        contentDescription = null,
                        tint = if (granted) ShadcnTokens.Success else ShadcnTokens.Foreground,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(title, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                Text(desc, fontSize = 11.5.sp, lineHeight = 15.sp, color = ShadcnTokens.MutedForeground)
            }
            Spacer(modifier = Modifier.width(8.dp))
            if (granted) {
                ShadcnBadge(text = "Ready", tone = ShadcnTokens.Success, filled = true)
            } else {
                ShadcnButton(
                    text = actionLabel,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 34,
                    onClick = onAction,
                )
            }
        }
        extra?.invoke()
    }
}

@Composable
private fun FinishPage(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    permissions: NovaPermissionsSnapshot,
    onOpenDoc: (InfoPageType) -> Unit,
) {
    var apiKey by remember(settings.googleApiKey) { mutableStateOf(settings.googleApiKey) }
    val grantedCount = listOf(
        permissions.microphone,
        permissions.camera,
        permissions.notifications,
        permissions.overlay,
        permissions.accessibility,
        permissions.notificationListener,
    ).count { it }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 22.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text("Ready to launch", style = MaterialTheme.typography.headlineMedium)
        Text(
            "Add your Google AI Studio key for Gemini 3.8 Live voice & chat. Offline commands work even without a key.",
            style = MaterialTheme.typography.bodySmall,
        )

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            ShadcnStatTile(label = "Permissions", value = "$grantedCount/6", subtext = "Core & OS", modifier = Modifier.weight(1f))
            ShadcnStatTile(label = "Model", value = "3.8", subtext = "Gemini Live", modifier = Modifier.weight(1f))
            ShadcnStatTile(label = "Features", value = "${NovaFeatureCatalog.features.size}", subtext = "Built-in", modifier = Modifier.weight(1f))
        }

        GoogleAccountCard(
            configStore = configStore,
            settings = settings,
            onShowToast = {},
            compact = false,
        )

        ShadcnCard {
            ShadcnInput(
                value = apiKey,
                onValueChange = {
                    apiKey = it
                    configStore.update { s -> s.copy(googleApiKey = it) }
                },
                label = "Google API Key (Optional now)",
                placeholder = "Paste key from Google AI Studio",
                helperText = "Encrypted on-device with Android KeyStore (AES-256-GCM). Add OpenRouter or Groq keys later in Settings → Keys.",
                isPassword = true,
            )
        }

        ShadcnCard(contentPadding = PaddingValues(14.dp)) {
            Text("Customize later in Settings", fontSize = 13.sp, fontWeight = FontWeight.Medium)
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                "Turn on \"Hey Nova\" Wake Word (or ~36 MB offline Vosk model), Help Nova SOS, User Verification (voice/face/PIN), Smart Message Reader, and Humor/Banter mode anytime.",
                fontSize = 11.5.sp,
                lineHeight = 16.5.sp,
                color = ShadcnTokens.MutedForeground,
            )
        }

        ShadcnCard(contentPadding = PaddingValues(14.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable {
                        configStore.update { it.copy(acceptedTerms = !it.acceptedTerms) }
                    },
            ) {
                Checkbox(
                    checked = settings.acceptedTerms,
                    onCheckedChange = { checked ->
                        configStore.update { it.copy(acceptedTerms = checked) }
                    },
                    colors = CheckboxDefaults.colors(
                        checkedColor = ShadcnTokens.Foreground,
                        checkmarkColor = ShadcnTokens.Background,
                        uncheckedColor = ShadcnTokens.BorderStrong,
                    ),
                )
                Text(
                    text = "I have read and accept the Privacy Policy and Terms & Conditions.",
                    fontSize = 12.5.sp,
                    color = ShadcnTokens.Foreground,
                    modifier = Modifier.weight(1f),
                )
            }
            Spacer(modifier = Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ShadcnButton(
                    text = "Privacy Policy",
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 34,
                    onClick = { onOpenDoc(InfoPageType.PRIVACY) },
                    modifier = Modifier.weight(1f),
                )
                ShadcnButton(
                    text = "Terms",
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 34,
                    onClick = { onOpenDoc(InfoPageType.TERMS) },
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }
}
