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
        "Nova AI is a personal Android voice, vision, and automation assistant created by Sachin K (@Sachinxcode-01). We do not sell your data, show ads, or run third-party analytics trackers.",
    )
    DocSection(
        "2. Data Stored Locally on Your Device",
        "Your Google Gemini, OpenRouter, and Groq API keys, optional backend PIN, profile preferences, chat & voice history, saved memories, notes, reminders, custom routines, Quick Reject reply message, Help Nova trusted numbers & trigger phrase, and optional Owner Verification profiles (voiceprint, face profile & PIN hash) are stored locally on your phone. API keys and backend PIN are encrypted using Android KeyStore (AES-256-GCM).",
    )
    DocSection(
        "3. Data Sent to External AI Providers & On-Device Processing",
        "Voice audio, text prompts, camera photos, and screen captures leave your device only when you actively trigger Live Voice (Gemini 3.8 Live), Nova AI chat, Ask Screen / Vision analysis, or a tool call. Requests go directly to your configured provider (Google Gemini, OpenRouter, Groq) or your optional self-hosted Nova backend.\n\n" +
            "• Emotion Engine runs on-device with zero extra API calls.\n" +
            "• \"Hey Nova\" Wake Word: if the optional ~36 MB Vosk offline model is downloaded, wake detection runs 100% locally with zero internet. Otherwise, short buffered speech snippets are sent to Gemini solely to check for \"Hey Nova\".",
    )
    DocSection(
        "4. Accessibility Service Disclosure",
        "Nova's optional AccessibilityService is used strictly on-demand when you request screen reading, Ask Screen (compact 720p screenshot), UI node extraction, taps, typing, swipes, WhatsApp contact search / auto-send / call icon fallback, global navigation actions, or the 1.5s Volume Down Emergency Stop. It does not secretly record keystrokes, passwords, or background activity.",
    )
    DocSection(
        "5. Permissions Disclosure",
        "• Microphone: live two-way voice, chat dictation, optional \"Hey Nova\" wake word, and optional voice verification.\n" +
            "• Camera: flashlight control, photos/videos you request, and optional face verification (with liveness check).\n" +
            "• Contacts & Phone (READ_CONTACTS, CALL_PHONE, READ_PHONE_STATE, READ_CALL_LOG, ANSWER_PHONE_CALLS): resolving contacts for phone and WhatsApp voice/video calls, announcing incoming callers, Pick/Reject controls, and missed-call reminders.\n" +
            "• SMS (SEND_SMS, RECEIVE_SMS): Reject+SMS quick replies and optional Help Nova lost-phone SOS triggers from trusted contacts.\n" +
            "• Location (Fine/Coarse, optional Background Location): weather updates and replying with coordinates/address during an authorized Help Nova SOS event.\n" +
            "• Notification Listener: reading active alerts (with headphones-only Smart Reader option), tracking incoming call notifications, and inline RemoteInput replies only when asked.\n" +
            "• Overlay (SYSTEM_ALERT_WINDOW): rendering the draggable floating orb and Ask Screen insight card.",
    )
    DocSection(
        "6. Financial, Owner Lock & Safety Protections",
        "SafetyGuardrail pauses sensitive actions—including banking/UPI/wallet apps, payments, checkout/orders, calls, WhatsApp messages/calls, and destructive keywords (delete, uninstall, factory reset)—until you explicitly approve. Optional Owner Lock (voice, face + liveness, PIN) adds an extra gate for protected actions. Hold Volume Down for 1.5s anytime to abort automation immediately.",
    )
    DocSection(
        "7. Deleting Your Data",
        "You can wipe all locally saved API keys, backend URL, PIN, history, memories, notes, reminders, verification profiles, Help Nova settings, and preferences anytime via Settings → System → Clear All Local Data, or by uninstalling the app.",
    )
}

@Composable
private fun TermsContent() {
    DocSection(
        "1. Acceptance of Terms",
        "By installing or using Nova AI, you agree to these Terms & Conditions and acknowledge that you are responsible for complying with the terms of third-party services (Google Gemini, OpenRouter, Groq, LiveKit, Vosk, WhatsApp / WhatsApp Business, YouTube, Instagram, Spotify, Telegram).",
    )
    DocSection(
        "2. Personal & Authorized Use",
        "Nova AI is provided for personal productivity and automation with friends. You must not use it for unauthorized access, spam, harassment, bypassing security controls, or any unlawful activity. Features such as Help Nova SOS, SMS replies, and WhatsApp or phone calling must only be used with authorized devices and contacts.",
    )
    DocSection(
        "3. AI Accuracy, Safety & User Supervision",
        "AI responses and autonomous screen actions can occasionally make mistakes. Always review important messages, phone or WhatsApp voice/video calls, SMS replies, checkout/orders, financial actions, and destructive operations before confirming them. Owner Verification and Help Nova SOS are convenience and assistance tools—not replacements for your Android lock screen or official emergency services.",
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
        "Wake Word, Voice & Emotions",
        "• Say \"Hey Nova\" to activate hands-free (download the optional ~36 MB Vosk model in Settings for 100% offline wake).\n" +
            "• Speak naturally in English, Hindi, Hinglish, or Kannada — barge in anytime.\n" +
            "• \"Set banter mode subtle / balanced / playful / off\"\n" +
            "• \"Turn off quiet check-ins\" / \"Who is speaking?\"",
    )
    DocSection(
        "Calling & Missed Call Assistant",
        "• \"Call Mom\" / \"Dial 9876543210\"\n" +
            "• \"Who is calling?\" / \"Pick up the call\"\n" +
            "• \"Reject and say I'm busy\" / \"Reply to missed call\"\n" +
            "• \"Send SMS to Alex saying I'll be late\"",
    )
    DocSection(
        "WhatsApp (Voice, Video & Chat)",
        "• \"WhatsApp voice call Mom\" / \"Call Mom on WhatsApp\"\n" +
            "• \"WhatsApp video call Rahul\" / \"Video call Rahul on WhatsApp\"\n" +
            "• \"Search Priya on WhatsApp\"\n" +
            "• \"Send WhatsApp message to Rahul: On my way\"\n" +
            "• \"Send my latest photo on WhatsApp\"\n" +
            "• \"Read my latest message\" → \"Reply saying okay\"",
    )
    DocSection(
        "Routines, Notes & Reminders",
        "• \"Run morning routine\" / \"Start focus mode\" / \"Sleep mode\" / \"Battery rescue\"\n" +
            "• \"Remind me to drink water in 30 min\"\n" +
            "• \"Save note buy charger\"\n" +
            "• \"What do you remember about me?\"",
    )
    DocSection(
        "YouTube, Instagram, Media & Offline",
        "• \"Search YouTube for lo-fi coding beats\"\n" +
            "• \"Open Instagram reels\" / \"Open Instagram profile @natgeo\"\n" +
            "• \"Pause music\" / \"Next song\" / \"Mute volume\"\n" +
            "• Offline commands (no internet/key needed): \"flashlight on\", \"battery\", \"volume 40\", \"brightness 50\", \"set alarm for 07:00\"",
    )
    DocSection(
        "Camera, Floating Orb & Screen Vision",
        "• \"Turn on flashlight\" / \"Open selfie camera\"\n" +
            "• \"Analyze what's on my screen\"\n" +
            "• Long-press Floating Orb → Voice, Ask Screen, Routines, Open Nova, or Hide Orb\n" +
            "• Drag orb to bottom × to dismiss\n" +
            "• \"Open GPay\" / \"Open Insta\" / \"Swipe down\" / \"Go home\" / \"Lock screen\"",
    )
    DocSection(
        "Help Nova SOS, Emergency Stop & Troubleshooting",
        "• Help Nova SOS: text your trigger phrase (default \"Help Nova\") from a trusted contact to receive location, battery, ringer status & optional callback.\n" +
            "• Emergency Stop: hold Volume Down for 1.5 seconds to abort any active automation immediately.\n" +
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
            "Standalone real-time voice, vision, and Android automation assistant powered by Gemini 3.8 Live (Leda voice) and Jetpack Compose — featuring 90+ native tools, WhatsApp voice/video calling, Floating Orb overlay, Routines Hub, on-device Emotion Engine, Owner Verification, and Help Nova SOS.",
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
            "• Vosk Offline Speech Recognition (Apache 2.0, optional download)\n" +
            "• OkHttp & Okio (Apache 2.0)\n" +
            "• Syne & Space Grotesk Fonts (SIL Open Font License 1.1)\n" +
            "• FastAPI, Uvicorn & HTTPX in nova_backend/ (MIT / BSD-3)\n" +
            "• Google Gemini API (Google Terms of Service)\n" +
            "• Nova AI licensed under MIT.",
    )
}
