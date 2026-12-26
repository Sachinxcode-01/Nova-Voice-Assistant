package com.nova.assistant.guide

data class NovaFeatureGuide(
    val id: String,
    val title: String,
    val category: String,
    val tagline: String,
    val howItWorks: String,
    val steps: List<String>,
    val permissions: List<String>,
    val examples: List<String>,
    val keywords: List<String>,
)

/**
 * Single source of truth describing how every real Nova feature works,
 * its step-by-step process, required permissions, and example commands.
 * Used by both the in-app Feature Guide UI and the explain_nova_feature voice/offline tool.
 */
object NovaFeatureCatalog {
    val categories = listOf("All", "Voice", "Calls & Safety", "AI & Vision", "Automation")

    val features: List<NovaFeatureGuide> = listOf(
        NovaFeatureGuide(
            id = "hey_nova_wake",
            title = "\"Hey Nova\" Wake Word",
            category = "Voice",
            tagline = "Silent, real-time activation only when you say \"Hey Nova\"",
            howItWorks = "Instead of restarting Android's one-shot SpeechRecognizer in a noisy loop, Nova keeps a single steady 16 kHz AudioRecord stream open. When the optional offline Vosk model is downloaded, it spots \"hey nova\" locally with zero internet. Otherwise, adaptive VAD buffers your speech and asks Gemini to confirm strictly YES only for \"Hey Nova\".",
            steps = listOf(
                "Enable \"Hey Nova\" Wake Word in Settings → General.",
                "Optionally download the ~36 MB Offline Wake Model (Vosk) for 100% offline detection.",
                "Keep Nova open or launch the Floating Orb so wake listening runs over other apps.",
                "Say \"Hey Nova\" — Nova releases the wake mic cleanly and starts live voice.",
            ),
            permissions = listOf("Microphone (RECORD_AUDIO)", "Internet + Google API key (if offline model is not installed)"),
            examples = listOf("Hey Nova", "Hey Nova, what's the weather?"),
            keywords = listOf("wake", "hey nova", "hotword", "vosk", "offline wake", "listen", "activate"),
        ),
        NovaFeatureGuide(
            id = "gemini_live_voice",
            title = "Real-Time Live Voice",
            category = "Voice",
            tagline = "Two-way conversational voice with echo cancellation & tools",
            howItWorks = "Nova opens a direct WebSocket session to the Gemini Live API using the Leda voice. Audio runs in MODE_IN_COMMUNICATION with hardware AcousticEchoCanceler and NoiseSuppressor so Nova's speaker output does not trigger self-talk. You can interrupt naturally while Nova speaks, and completed turns save automatically to History.",
            steps = listOf(
                "Add your Google API key in Settings → Keys.",
                "Tap the main orb, tap the floating orb, or say \"Hey Nova\".",
                "Speak naturally — Nova streams audio back and executes Android tools when needed.",
                "Tap End Voice or the orb again to close the session cleanly.",
            ),
            permissions = listOf("Microphone (RECORD_AUDIO)", "Internet"),
            examples = listOf("Call Mom", "Set a timer for 10 minutes", "Open YouTube and search lo-fi beats"),
            keywords = listOf("voice", "live", "leda", "gemini live", "talk", "speak", "conversation", "echo"),
        ),
        NovaFeatureGuide(
            id = "floating_orb",
            title = "Floating Orb Overlay",
            category = "Voice",
            tagline = "Modern animated glassmorphic orb usable over any app",
            howItWorks = "A persistent foreground service renders your chosen orb edition and accent color inside a WindowManager overlay. Dragging snaps smoothly to the nearest safe screen edge using real system-bar and display-cutout insets, while background \"Hey Nova\" remains active.",
            steps = listOf(
                "Tap Float Orb on the Voice home screen (requires Overlay permission).",
                "Single-tap the floating orb to toggle live voice without leaving your current app.",
                "Long-press the orb to open the Quick Menu: Voice, Ask Screen, Routines, Open Nova, Hide Orb.",
                "Drag the orb to the bottom \"×\" target to dismiss it with haptic feedback.",
            ),
            permissions = listOf("Display over other apps (SYSTEM_ALERT_WINDOW)", "Microphone"),
            examples = listOf("Tap Float Orb", "Long-press orb → Ask Screen", "Drag to bottom × to close"),
            keywords = listOf("orb", "floating", "overlay", "bubble", "drag", "snap", "quick menu", "dismiss"),
        ),
        NovaFeatureGuide(
            id = "ask_screen_vision",
            title = "Ask About This Screen",
            category = "AI & Vision",
            tagline = "Instant AI summary & help for whatever is on your screen",
            howItWorks = "Nova uses Android AccessibilityService.takeScreenshot() to capture a compact 720p JPEG of your current screen, sends it to Gemini Vision, and displays a dismissible floating Screen Insight card right beside the orb with Copy and Open Nova actions.",
            steps = listOf(
                "Enable Nova Accessibility Service in Permissions.",
                "Open any app or page you want explained.",
                "Long-press the floating orb and tap Ask Screen (or ask by voice during live chat).",
                "Read the summary in the floating card, tap Copy, or dismiss it.",
            ),
            permissions = listOf("Accessibility Service", "Google / OpenRouter / Groq Vision API key"),
            examples = listOf("What is on my screen?", "Summarize this article", "Ask Screen from floating orb"),
            keywords = listOf("screen", "vision", "screenshot", "ask screen", "read screen", "see screen", "analyze"),
        ),
        NovaFeatureGuide(
            id = "call_assistant",
            title = "Incoming Call & Missed Call Reminders",
            category = "Calls & Safety",
            tagline = "Announces callers, Pick/Reject/Msg, and missed-call follow-ups",
            howItWorks = "Nova monitors both Telephony PHONE_STATE broadcasts and CATEGORY_CALL / missed-call notifications (covering SIM and WhatsApp calls). It looks up contact names via ContactsContract, announces who is calling aloud, and shows Pick / Reject / Reject+Msg controls on the notification and floating orb. Unanswered calls create a saved reminder with Call Back, inline SMS reply, and Remind 15m actions.",
            steps = listOf(
                "Open Settings → General → Call Assistant and tap Grant Call & SMS.",
                "Edit your Quick Reject / Missed Call Reply message and tap Save Msg.",
                "When a call rings, tap Pick, Reject, or Msg — or say \"pick up\" / \"reject\" by voice.",
                "If missed, use the reminder notification to Call Back, Reply Msg, or snooze 15 minutes.",
            ),
            permissions = listOf("Phone State", "Call Log (optional)", "Contacts", "Answer Phone Calls", "Send SMS", "Notifications"),
            examples = listOf("Who is calling?", "Pick up the call", "Reject and say I'm busy", "Reply to missed call"),
            keywords = listOf("call", "missed call", "incoming call", "pick", "reject", "answer", "reply sms", "caller"),
        ),
        NovaFeatureGuide(
            id = "help_nova_sos",
            title = "Help Nova (Lost Phone SOS)",
            category = "Calls & Safety",
            tagline = "Emergency SMS trigger returns location, battery & callback",
            howItWorks = "When a trusted contact texts your secret trigger phrase (default: \"Help Max\"), Nova locates the phone (or uses the cached offline street address), checks ringer mode, battery health, and timestamp, replies with the details over SMS, and optionally places a callback.",
            steps = listOf(
                "Open Settings → General → Help Nova (Lost Phone SOS).",
                "Grant SMS, location (including background location if desired), and call permissions.",
                "Set your secret trigger phrase and add trusted phone numbers.",
                "Toggle Help Nova ON — test it anytime using the built-in preview/test controls.",
            ),
            permissions = listOf("SMS", "Location / Background Location", "Phone Call"),
            examples = listOf("Text \"Help Max\" from a trusted contact"),
            keywords = listOf("help max", "help nova", "sos", "lost phone", "emergency", "location", "find phone"),
        ),
        NovaFeatureGuide(
            id = "routines_hub",
            title = "Routines Hub & Custom Routines",
            category = "Automation",
            tagline = "One-tap and voice-triggered multi-step workflows",
            howItWorks = "Built-in routines chain weather, news, reminders, DND, brightness, battery saver, and Spotify commands. Custom routines store your own list of steps in SharedPreferences and execute each line through OfflineCommandExecutor first, then built-in routines, then AI fallback.",
            steps = listOf(
                "Open Routines from the Voice header play button, Settings → System, or the floating orb menu.",
                "Tap Run on Good Morning, Focus Mode, Sleep Mode, or Battery Rescue.",
                "Tap New to create a custom routine with one step per line (e.g. brightness 25, volume 40).",
                "Or trigger built-in routines directly by voice or offline chat.",
            ),
            permissions = listOf("Varies by step (Write Settings for brightness, Notifications/DND, Internet for weather/news)"),
            examples = listOf("Run morning routine", "Start focus mode", "Sleep mode", "Battery rescue"),
            keywords = listOf("routine", "routines", "morning", "focus", "sleep", "battery rescue", "custom", "workflow"),
        ),
        NovaFeatureGuide(
            id = "streaming_chat",
            title = "Streaming Chat, Markdown & Dictation",
            category = "AI & Vision",
            tagline = "Fast token-streaming replies with code blocks and voice input",
            howItWorks = "Nova streams incremental SSE deltas from Gemini (streamGenerateContent?alt=sse), OpenRouter, or Groq directly into the chat bubble. Responses render headings, bullets, bold/italic text, inline code, fenced code blocks with Copy buttons, and OpenUI action cards. When offline, simple commands fall back to OfflineCommandExecutor.",
            steps = listOf(
                "Switch to the Nova AI tab.",
                "Type a message or tap the Mic icon for one-shot speech dictation.",
                "Watch the answer stream live with formatted markdown and copyable code blocks.",
                "Tap New to start a fresh thread or History to resume an older one.",
            ),
            permissions = listOf("Internet (cloud AI)", "Microphone (for dictation)"),
            examples = listOf("Plan my day as a checklist card", "Write a Kotlin coroutine example", "brightness 40"),
            keywords = listOf("chat", "stream", "streaming", "markdown", "code", "dictation", "openui", "nova ai"),
        ),
        NovaFeatureGuide(
            id = "owner_verification",
            title = "Owner Verification (Voice, Face & PIN)",
            category = "Calls & Safety",
            tagline = "Recognizes who is speaking with optional strict owner mode",
            howItWorks = "Nova extracts local voiceprint and face profiles (with optional liveness check) and stores them on-device via OwnerVerificationStore. During live voice, active speech chunks are verified asynchronously in the background without blocking audio.",
            steps = listOf(
                "Open Settings → General → User Verification.",
                "Enroll your voice sample and/or face profile.",
                "Choose a security level (relaxed, balanced, or strict) and optional Owner PIN.",
                "Toggle Strict Owner Mode to guard sensitive actions.",
            ),
            permissions = listOf("Microphone", "Camera (for face enrollment/verification)"),
            examples = listOf("Who is speaking?", "Check speaker status"),
            keywords = listOf("verify", "verification", "owner", "face", "voiceprint", "pin", "liveness", "security"),
        ),
        NovaFeatureGuide(
            id = "smart_notif_reader",
            title = "Smart Notification Reader",
            category = "Automation",
            tagline = "Reads incoming chats aloud and supports hands-free replies",
            howItWorks = "NovaNotificationService captures posted notifications from WhatsApp, Telegram, SMS, Instagram, and Snapchat. When enabled, NovaSmartReader speaks short summaries via Android's built-in TTS (headphones-only by default for privacy) and tracks the latest replyable message for inline RemoteInput replies.",
            steps = listOf(
                "Enable Notification Access in Permissions.",
                "Turn on Smart Message Reader in Settings → General.",
                "Keep Headphones Only enabled if you want private announcements only on wired/BT audio.",
                "Ask Nova to read or reply to your latest message.",
            ),
            permissions = listOf("Notification Listener Access"),
            examples = listOf("Read my latest message", "Reply I'll be there in 10 minutes"),
            keywords = listOf("notification", "notifications", "smart reader", "read message", "whatsapp alert", "tts"),
        ),
        NovaFeatureGuide(
            id = "device_automation",
            title = "Apps, WhatsApp & Safety Guardrails",
            category = "Automation",
            tagline = "Controls apps, settings, and media with emergency stop protection",
            howItWorks = "Nova combines Android intents, fuzzy AppLauncher matching, WhatsAppController, and AccessibilityService gestures to open apps, place calls, send messages, control media, and toggle system controls. High-risk actions pause behind SafetyGuardrail for your explicit Allow/Deny tap, and holding Volume Down for 1.5 seconds aborts automation immediately.",
            steps = listOf(
                "Grant Accessibility Service (for UI tapping/scrolling) and Contacts/Phone if needed.",
                "Ask Nova to open apps, search WhatsApp/YouTube, set alarms, or adjust brightness/volume.",
                "Confirm or deny any Safety Check prompt shown on the overlay.",
                "Hold Volume Down for 1.5 seconds anytime to trigger Emergency Stop.",
            ),
            permissions = listOf("Accessibility Service", "Contacts/Phone (optional)", "Write Settings (brightness)"),
            examples = listOf("Open Instagram reels", "WhatsApp video call Mom", "Turn on flashlight", "Set alarm for 07:00"),
            keywords = listOf("automation", "apps", "whatsapp", "flashlight", "volume", "brightness", "alarm", "guardrail", "emergency stop"),
        ),
        NovaFeatureGuide(
            id = "cricket_updates",
            title = "Cricket Updates & Live Alerts",
            category = "AI & Vision",
            tagline = "Live scores, upcoming fixtures, results, news & score-change alerts",
            howItWorks = "CricketUpdatesEngine pulls live scores, fixtures, and results from ESPNcricinfo RSS plus cricket headlines from Google News RSS with zero API keys. The hub auto-refreshes every 30 seconds while open, filters by favorite team, reads scores aloud via TTS, and can poll in the background every 2 minutes to notify you only when a score changes.",
            steps = listOf(
                "Open Settings → System → Cricket Updates (or ask Nova for cricket scores/news).",
                "Switch between Live, Upcoming, Results, and News tabs and pick a team filter.",
                "Turn on Live Score Alerts (and optionally Speak Alerts Aloud) for background notifications.",
                "Tap any match or headline card to open the full scorecard or article.",
            ),
            permissions = listOf("Internet", "Notifications (for live score alerts)"),
            examples = listOf("Get live cricket scores", "India cricket news", "Upcoming cricket matches"),
            keywords = listOf("cricket", "score", "ipl", "rcb", "csk", "mi", "match", "fixtures", "live score"),
        ),
        NovaFeatureGuide(
            id = "history_notes_reminders",
            title = "History, Notes & Scheduled Reminders",
            category = "Automation",
            tagline = "Persistent memory, notes, and real AlarmManager notifications",
            howItWorks = "NovaHistoryStore persists chat/voice threads, personal facts, notes, and reminders locally. Reminders register real Android AlarmManager wakeups via ReminderScheduler and ReminderReceiver with Mark Done and Snooze 10m notification actions.",
            steps = listOf(
                "Ask Nova to remember a fact, save a note, or set a reminder by time.",
                "Open History from the top bar or Settings → System to view, search, or resume threads.",
                "When a reminder fires, tap Mark Done or Snooze 10m directly from the notification.",
            ),
            permissions = listOf("Notifications (POST_NOTIFICATIONS)", "Exact Alarms (optional, falls back gracefully)"),
            examples = listOf("Remind me to drink water in 30 min", "Save note buy charger", "What do you remember about me?"),
            keywords = listOf("history", "notes", "reminder", "reminders", "memory", "snooze", "alarm manager"),
        ),
        NovaFeatureGuide(
            id = "emotional_presence",
            title = "Emotions, Playful Banter & Quiet Check-ins",
            category = "Voice",
            tagline = "Human-like tone shifts, teasing, empathy & gentle silence follow-ups",
            howItWorks = "EmotionEngine analyzes English, Hindi, Hinglish, Kannada, emojis, and local mic loudness/duration on-device with zero extra API calls. Live mood, acoustic, and banter updates stream silently into Gemini Live mid-session so Leda shifts smoothly between excitement, warmth, comforting care, calm grounding, and playful roasting. When you go quiet after speaking, Nova gently checks in based on the mood (and pauses immediately if you say stop or quiet).",
            steps = listOf(
                "Talk naturally in English, Hindi, Hinglish, or Kannada — Nova adapts tone, pacing, and empathy automatically.",
                "Customize Humor & Teasing (Off, Subtle, Balanced, Playful) or toggle Quiet Check-ins in Settings → General.",
                "Or switch by voice anytime (e.g., \"set banter mode playful\" or \"turn off quiet check-ins\").",
                "Roasting automatically pauses during serious moments, Night Mode, heavy moods, or if you say \"bas kar\" / \"stop roasting\".",
            ),
            permissions = listOf("Microphone (RECORD_AUDIO)", "Internet (Gemini Live voice)"),
            examples = listOf("Roast me bro", "Set banter mode subtle", "Turn off quiet check-ins", "Be honest with me"),
            keywords = listOf("emotion", "emotions", "mood", "feeling", "empathy", "excited", "roast", "roasting", "teasing", "banter", "quiet", "check-in", "silence", "human"),
        ),
    )

    fun search(query: String, category: String = "All"): List<NovaFeatureGuide> {
        val catOk = if (category == "All" || category.isBlank()) features
        else features.filter { it.category.equals(category, ignoreCase = true) }
        val q = query.trim().lowercase()
        if (q.isEmpty()) return catOk
        return catOk.filter { f ->
            f.title.lowercase().contains(q) ||
                f.tagline.lowercase().contains(q) ||
                f.howItWorks.lowercase().contains(q) ||
                f.keywords.any { it.contains(q) } ||
                f.examples.any { it.lowercase().contains(q) }
        }
    }

    /** Matches a natural-language question ("how does missed call work?") to the best real feature guide. */
    fun findBestMatch(rawQuery: String): NovaFeatureGuide? {
        val q = rawQuery.trim().lowercase()
        if (q.isEmpty()) return null
        val tokens = q.replace(Regex("[^a-z0-9\\s]"), " ").split(Regex("\\s+")).filter { it.length >= 2 }

        return features.map { f ->
            var score = 0
            val titleLow = f.title.lowercase()
            if (q.contains(titleLow)) score += 10
            if (f.id.replace("_", " ").let { q.contains(it) }) score += 8
            for (kw in f.keywords) {
                if (q.contains(kw)) score += if (kw.contains(' ')) 6 else 4
            }
            for (tok in tokens) {
                if (tok in setOf("how", "does", "work", "works", "explain", "feature", "tell", "about", "what", "the", "nova", "your")) continue
                if (titleLow.contains(tok)) score += 2
                if (f.tagline.lowercase().contains(tok)) score += 1
                if (f.howItWorks.lowercase().contains(tok)) score += 1
            }
            f to score
        }.filter { it.second > 0 }
            .maxByOrNull { it.second }
            ?.first
    }

    fun formatSpeechExplanation(f: NovaFeatureGuide): String {
        val stepsText = f.steps.mapIndexed { idx, s -> "Step ${idx + 1}: $s" }.joinToString(" ")
        return "${f.title}. ${f.howItWorks} How to use it: $stepsText"
    }

    fun formatOverview(): String {
        val names = features.joinToString(", ") { it.title }
        return "I have ${features.size} built-in features: $names. Open How Nova Works or ask me to explain any feature to learn how it works step by step."
    }
}
