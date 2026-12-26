package com.nova.assistant.ui.legal

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.BuildConfig
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.theme.ShadcnTokens

enum class InfoPageType(val title: String) {
    PRIVACY("Privacy Policy"),
    TERMS("Terms & Conditions"),
    HELP("Voice Commands & Help"),
    ABOUT("About & Licenses"),
}

@Composable
fun InfoDocumentScreen(
    page: InfoPageType,
    onBack: () -> Unit,
) {
    val context = LocalContext.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ShadcnTokens.Background)
            .statusBarsPadding()
            .navigationBarsPadding(),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(
                    imageVector = Icons.AutoMirrored.Outlined.ArrowBack,
                    contentDescription = "Back",
                    tint = ShadcnTokens.Foreground,
                )
            }
            Text(
                text = page.title,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            ShadcnBadge(
                text = if (page == InfoPageType.ABOUT) "v${BuildConfig.VERSION_NAME}" else "Dec 2026",
                modifier = Modifier.padding(end = 10.dp),
            )
        }
        HorizontalDivider(color = ShadcnTokens.Border)

        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            when (page) {
                InfoPageType.PRIVACY -> PrivacyContent()
                InfoPageType.TERMS -> TermsContent()
                InfoPageType.HELP -> HelpContent()
                InfoPageType.ABOUT -> AboutContent(
                    onOpenUrl = { url ->
                        try {
                            context.startActivity(
                                Intent(Intent.ACTION_VIEW, Uri.parse(url))
                                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                            )
                        } catch (_: Exception) {
                        }
                    },
                )
            }
            Spacer(modifier = Modifier.height(12.dp))
        }
    }
}

@Composable
private fun DocSection(title: String, body: String) {
    ShadcnCard(contentPadding = PaddingValues(14.dp)) {
        Text(title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
        Spacer(modifier = Modifier.height(6.dp))
        Text(body, fontSize = 12.5.sp, lineHeight = 19.sp, color = ShadcnTokens.MutedForeground)
    }
}

@Composable
private fun PrivacyContent() {
    DocSection(
        "1. Overview",
        "Nova AI is a personal Android voice, vision, and automation assistant. We do not sell your data, show ads, or run third-party analytics trackers.",
    )
    DocSection(
        "2. Data Stored Locally on Your Device",
        "Your Google Gemini, OpenRouter, and Groq API keys, optional backend PIN, profile preferences, and appearance settings are stored locally on your phone. API keys are encrypted using Android KeyStore (AES-256-GCM).",
    )
    DocSection(
        "3. Data Sent to External AI Providers",
        "Voice audio, text prompts, camera photos, and screen captures leave your device only when you actively trigger Voice, Nova AI chat, Vision analysis, or a tool call. Requests are sent directly to your configured provider (Google Gemini, OpenRouter, Groq) or your optional self-hosted Nova backend.",
    )
    DocSection(
        "4. Accessibility Service Disclosure",
        "Nova's optional AccessibilityService is used strictly on-demand when you request screen reading, UI node extraction, taps, typing, swipes, or global navigation actions. It does not secretly record keystrokes, passwords, or background activity.",
    )
    DocSection(
        "5. Microphone, Camera, Contacts & Notifications",
        "• Microphone: live two-way voice only while a session is active.\n" +
            "• Camera: flashlight control and photos/frames you choose to capture.\n" +
            "• Contacts & Phone: resolving contact names to dial or message when requested.\n" +
            "• Notification Listener: reading active alerts and sending inline RemoteInput replies only when asked.",
    )
    DocSection(
        "6. Financial & Safety Protections",
        "SafetyGuardrail pauses taps and text inputs inside detected banking/UPI/wallet apps or matching sensitive keywords (pay, send money, transfer, delete, uninstall, factory reset) until you explicitly approve. Hold Volume Down for 1.5s to abort automation immediately.",
    )
    DocSection(
        "7. Deleting Your Data",
        "You can wipe all locally saved API keys, backend URL, PIN, and preferences anytime via Settings → System → Clear All Local Data, or by uninstalling the app.",
    )
}

@Composable
private fun TermsContent() {
    DocSection(
        "1. Acceptance of Terms",
        "By installing or using Nova AI, you agree to these Terms & Conditions and acknowledge that you are responsible for complying with the terms of third-party services (Google Gemini, OpenRouter, Groq, LiveKit, WhatsApp, YouTube, Instagram).",
    )
    DocSection(
        "2. Personal & Authorized Use",
        "Nova AI is provided for personal productivity and automation with friends. You must not use it for unauthorized access, spam, harassment, bypassing security controls, or any unlawful activity.",
    )
    DocSection(
        "3. AI Accuracy & User Supervision",
        "AI responses and autonomous screen actions can occasionally make mistakes. Always review important messages, phone calls, financial actions, and destructive operations before confirming them.",
    )
    DocSection(
        "4. API Keys & Usage Costs",
        "When supplying your own API keys, you are responsible for keeping them secure and monitoring usage quotas or billing with each respective provider.",
    )
    DocSection(
        "5. No Warranty & Liability",
        "Nova AI is provided \"as is\" without warranties of any kind. The developer is not liable for unintended actions, data loss, third-party service outages, or charges resulting from app usage.",
    )
    DocSection(
        "6. Updates & Termination",
        "These terms may be updated in future releases. You may stop using the app at any time by clearing local data and uninstalling it.",
    )
}

@Composable
private fun HelpContent() {
    DocSection(
        "Calling & Contacts",
        "• \"Call Mom\"\n• \"Dial 9876543210\"\n• \"Send SMS to Alex saying I'll be late\"",
    )
    DocSection(
        "WhatsApp",
        "• \"Send WhatsApp message to Rahul: On my way\"\n• \"Send my latest photo on WhatsApp\"\n• \"Read my notifications\" → \"Reply saying okay\"",
    )
    DocSection(
        "YouTube, Instagram & Media",
        "• \"Search YouTube for lo-fi coding beats\"\n• \"Open Instagram reels\"\n• \"Open Instagram profile @natgeo\"\n• \"Pause music\" / \"Next song\" / \"Mute volume\"",
    )
    DocSection(
        "Camera, Screen & Controls",
        "• \"Turn on flashlight\" / \"Open selfie camera\"\n• \"Analyze what's on my screen\"\n• \"Open GPay\" / \"Open Insta\"\n• \"Set alarm for 7 AM\" / \"Start 5 minute timer\"\n• \"Swipe down\" / \"Go home\" / \"Lock screen\"",
    )
    DocSection(
        "Emergency Stop & Troubleshooting",
        "• Hold Volume Down for 1.5 seconds to immediately stop any active automation.\n" +
            "• On Android 13+, if Accessibility or Notification Listener is greyed out: App Info → ⋮ → Allow restricted settings.\n" +
            "• Voice not responding? Confirm your Google API key is saved in Settings → Keys.",
    )
}

@Composable
private fun AboutContent(
    onOpenUrl: (String) -> Unit,
) {
    DocSection(
        "Nova AI for Android",
        "Version ${BuildConfig.VERSION_NAME} (Build ${BuildConfig.VERSION_CODE})\n" +
            "Developer & Owner: Sachin K (@Sachinxcode-01)\n" +
            "Standalone real-time voice, vision, and Android automation assistant powered by Gemini Live (Leda voice) and Jetpack Compose.",
    )
    ShadcnCard(contentPadding = PaddingValues(14.dp)) {
        Text("Source & Support", fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
        Spacer(modifier = Modifier.height(8.dp))
        ShadcnButton(
            text = "Open GitHub Repository",
            icon = Icons.AutoMirrored.Outlined.OpenInNew,
            variant = ShadcnButtonVariant.Outline,
            onClick = { onOpenUrl("https://github.com/Sachinxcode-01/nova-android") },
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(8.dp))
        ShadcnButton(
            text = "Report a Bug / Request Feature",
            icon = Icons.AutoMirrored.Outlined.OpenInNew,
            variant = ShadcnButtonVariant.Secondary,
            onClick = { onOpenUrl("https://github.com/Sachinxcode-01/nova-android/issues") },
            modifier = Modifier.fillMaxWidth(),
        )
    }
    DocSection(
        "Open-Source Credits & Licenses",
        "• Kotlin & Jetpack Compose (Apache 2.0)\n" +
            "• AndroidX Core / Activity / Lifecycle (Apache 2.0)\n" +
            "• LiveKit Android SDK (Apache 2.0)\n" +
            "• OkHttp & Okio (Apache 2.0)\n" +
            "• FastAPI, Uvicorn & HTTPX in nova_backend/ (MIT / BSD-3)\n" +
            "• Google Gemini API (Google Terms of Service)\n" +
            "• Nova AI licensed under MIT.",
    )
}
