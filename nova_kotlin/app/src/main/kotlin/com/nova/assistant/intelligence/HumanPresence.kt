package com.nova.assistant.intelligence

import com.nova.assistant.data.NovaHistoryStore
import java.util.Calendar

/**
 * Pure-Kotlin port of desktop Nova's `Tools/human_presence.py`:
 * - Time-since-last-talk greeting awareness (reconnect vs first-of-day vs away 24h+)
 * - Day-rhythm shifts (morning / midday / evening)
 * - Interruption-resume cues ("where were we?", "aage bolo", "munduvarisi")
 * - Conversational repair cues when frustrated with Nova
 * - Natural rotating active-listening backchannels (skipped on quick utility commands)
 * - Vibe / preference & life milestone tracking
 */
object HumanPresence {
    private const val RECONNECT_GAP_MS = 120_000L
    private const val AWAY_LONG_MS = 24 * 3600_000L
    private const val BACKCHANNEL_COOLDOWN_MS = 25_000L

    private var lastBackchannelAtMs = 0L
    private var backchannelIdx = 0

    private val resumeRegex = Regex(
        """^(?:(?:oh|hey|ok|okay|sorry|wait|haan|ha|sari|arey)[,\s]+)*(?:go\s+(?:on|ahead)|continue(?:\s+please)?|keep\s+going|where\s+were\s+we|what\s+were\s+you\s+saying|you\s+were\s+saying|carry\s+on|aage\s+bolo|aage\s+batao|haan\s+bolo|bolte\s+raho|chalu\s+rakho|आगे\s*बोलो|आगे\s*बताओ|munduvarisi|helu\s+mundhe|ಹೇಳು\s*ಮುಂದೆ|ಮುಂದುವರಿಸಿ)[\s.!?]*$""",
        RegexOption.IGNORE_CASE,
    )

    private val repairRegex = Regex(
        """(?:\b(?:you'?re?\s+not\s+listening|you\s+didn'?t\s+listen|listen\s+to\s+me|you\s+got\s+(?:it|that)\s+wrong|that'?s\s+not\s+what\s+i\s+(?:asked|said|meant)|stop\s+doing\s+that|stop\s+interrupting|why\s+do\s+you\s+keep|you'?re?\s+(?:being\s+)?annoying|you\s+messed\s+up|you\s+forgot\s+again|tum\s+sun\s+nahi|sun\s+nahi\s+rahe|galat\s+samjh|dobara\s+mat\s+karo|dhyan\s+se\s+suno|kelta\s+illa|sariyagi\s+kelu|tappu\s+maadidya)\b|तुम\s*सुन\s*नहीं|ध्यान\s*से\s*सुनो|गलत\s*समझ|ಸರಿಯಾಗಿ\s*ಕೇಳು|ಕೇಳ್ತಾ\s*ಇಲ್ಲ)""",
        RegexOption.IGNORE_CASE,
    )

    private val commandSkipRegex = Regex(
        """^(?:(?:hey|ok|okay|nova|please)[,\s]+)*(?:open|close|launch|search|google|play|pause|resume|stop|next|previous|scroll|tap|click|type|write|mute|unmute|volume|brightness|screenshot|alarm|timer|call|dial|send|whatsapp|weather|news|time|battery|flashlight|camera|maps|yes|yeah|no|ok|okay|thanks|thank\s+you)\b""",
        RegexOption.IGNORE_CASE,
    )

    private val milestoneRegex = Regex(
        """(?:\b(?:interview|exam|viva|presentation|demo|launch|release|deployment|final\s+round|job\s+offer|got\s+(?:the\s+job|selected|promoted)|doctor'?s?\s+appointment|hackathon|match|results?\s+(?:tomorrow|coming))\b|इंटरव्यू|एग्जाम|परीक्षा|ಇಂಟರ್ವ್ಯೂ|ಪರೀಕ್ಷೆ|ಹ್ಯಾಕಥಾನ್)""",
        RegexOption.IGNORE_CASE,
    )

    private val vibeRegex = Regex(
        """(?:\b(?:don'?t\s+call\s+me|stop\s+calling\s+me|call\s+me|keep\s+replies\s+short|be\s+more\s+(?:casual|friendly|direct|gentle|playful)|no\s+jokes\s+today|don'?t\s+roast\s+me|inside\s+joke|mujhe\s+.{1,20}\s+mat\s+bula|nanage\s+.{1,20}\s+kari\s*beda)\b)""",
        RegexOption.IGNORE_CASE,
    )

    private val backchannels = mapOf(
        "en" to listOf("hmm...", "mm-hmm...", "yeah, I hear you..."),
        "hi" to listOf("हम्म...", "हम्म, समझ रही हूँ...", "अच्छा, हम्म..."),
        "kn" to listOf("ಹ್ಮ್...", "ಹ್ಮ್, ಅರ್ಥ ಆಗ್ತಿದೆ...", "ಓಹ್, ಹ್ಮ್..."),
    )

    fun isResumeRequest(text: String): Boolean = resumeRegex.containsMatchIn(text.trim())
    fun isRepairCue(text: String): Boolean = repairRegex.containsMatchIn(text.trim())

    fun observeUserMessage(text: String, languagePref: String, mood: String): String {
        val clean = text.trim()
        if (clean.isEmpty()) return ""
        val now = System.currentTimeMillis()
        NovaHistoryStore.updatePresence { p ->
            val milestones = if (milestoneRegex.containsMatchIn(clean)) {
                (listOf(clean.take(120)) + p.milestones.filterNot { it == clean.take(120) }).take(6)
            } else p.milestones
            val vibes = if (vibeRegex.containsMatchIn(clean)) {
                (listOf(clean.take(120)) + p.vibeNotes.filterNot { it == clean.take(120) }).take(8)
            } else p.vibeNotes
            p.copy(lastTalkAtMs = now, milestones = milestones, vibeNotes = vibes)
        }

        // Dynamic listening cue for longer stories/venting (never on quick commands).
        if (clean.length < 48 || commandSkipRegex.containsMatchIn(clean)) return ""
        if (now - lastBackchannelAtMs < BACKCHANNEL_COOLDOWN_MS) return ""
        lastBackchannelAtMs = now
        val lang = when {
            clean.any { it in '\u0C80'..'\u0CFF' } || languagePref.lowercase() == "kn" -> "kn"
            clean.any { it in '\u0900'..'\u097F' } || languagePref.lowercase() in listOf("hi", "hinglish") -> "hi"
            else -> "en"
        }
        val pool = backchannels[lang] ?: backchannels["en"]!!
        val cue = pool[backchannelIdx++ % pool.size]
        val heavyHint = if (mood in setOf("sad", "heartbreak", "lonely", "stressed", "anxious")) "softly, unhurriedly" else "warmly"
        return "Optional natural listening sound: open gently ($heavyHint) with '$cue' before replying."
    }

    fun formatPresenceBlock(isReconnect: Boolean = false): String {
        val p = NovaHistoryStore.snapshot.value.presence
        val now = System.currentTimeMillis()
        val gapMs = if (p.lastTalkAtMs > 0L) now - p.lastTalkAtMs else -1L
        val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)

        val rhythm = when (hour) {
            in 5..10 -> "Morning rhythm: fresh, soft, encouraging start-of-day warmth — easygoing energy, never loud."
            in 11..17 -> "Midday rhythm: sharp, crisp, grounded teammate — warm and focused."
            in 18..21 -> "Evening rhythm: looser, warmer, relaxed friend catching up after a long day."
            else -> ""
        }

        val greetingHint = when {
            isReconnect -> "CRITICAL RECONNECT: You just reconnected mid-session. Do NOT greet again and do NOT repeat your previous message. Simply continue listening silently or answer the user's latest thought."
            gapMs in 0..RECONNECT_GAP_MS -> "CONTINUING CHAT: You were just talking moments ago. Do NOT re-greet or say 'Hello again'."
            gapMs > AWAY_LONG_MS -> "Long gap (24h+): warm casual welcome back without sounding scripted."
            else -> ""
        }

        return buildString {
            if (rhythm.isNotBlank() || greetingHint.isNotBlank()) {
                appendLine("[PRESENCE & CONTINUITY]")
                if (greetingHint.isNotBlank()) appendLine("- $greetingHint")
                if (rhythm.isNotBlank()) appendLine("- $rhythm")
                if (p.vibeNotes.isNotEmpty()) {
                    appendLine("- User vibe notes: ${p.vibeNotes.take(3).joinToString(" | ")}")
                }
                if (p.milestones.isNotEmpty()) {
                    appendLine("- Recent life moments (mention only if natural): ${p.milestones.take(2).joinToString(" | ")}")
                }
            }
        }.trim()
    }

    fun buildDayRecap(): String {
        val snap = NovaHistoryStore.snapshot.value
        val today = NovaHistoryStore.todayKey()
        val p = snap.presence
        val moods = if (p.moodDate == today && p.moodCountsToday.isNotEmpty()) {
            p.moodCountsToday.entries.sortedByDescending { it.value }.take(3)
                .joinToString(", ") { "${it.key} (${it.value})" }
        } else {
            "mostly calm and steady"
        }
        val openReminders = snap.reminders.count { !it.done }
        val doneReminders = snap.reminders.count { it.done }
        val msgCount = snap.threads.sumOf { t -> t.messages.count { it.role == "user" } }
        return "Today's vibe: $moods. Reminders: $doneReminders done, $openReminders open. Saved chats: ${snap.threads.size} ($msgCount messages from you)."
    }
}
