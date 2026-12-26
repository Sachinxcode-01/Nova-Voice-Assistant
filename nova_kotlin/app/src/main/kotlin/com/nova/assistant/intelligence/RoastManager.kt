package com.nova.assistant.intelligence

import com.nova.assistant.data.NovaHistoryStore

/**
 * Adaptive playful roasting, affectionate teasing, mock-scolding, and room-read
 * safety engine (port of desktop `roast_friend.py` + `banter_calibrator.py`).
 * Zero extra API calls; microsecond pre-compiled regexes.
 */
object RoastManager {
    private const val BACKOFF_COOLDOWN_MS = 5 * 60 * 1000L
    private const val ROAST_COOLDOWN_MS = 45 * 1000L

    private val heavyMoods = setOf("heartbreak", "sad", "lonely", "anxious", "angry", "stressed")

    @Volatile
    private var backoffUntilMs = 0L
    @Volatile
    private var lastRoastAtMs = 0L
    @Volatile
    private var lastReactionStyle: String = "playful_roast"

    private val seriousRegex = Regex(
        """(?:\b(?:died|death|passed\s+away|funeral|grief|hospital|icu|accident|emergency|ambulance|heart\s*attack|cancer|suicid\w*|self[- ]harm|depress\w*|panic\s+attack|break\s*up|broke\s+up|divorce|heartbreak|heartbroken|crying|sobbing|bleeding|udaas|dukhi|ro\s+rah[ai]|guzar\s+gaye|maut|bimar|beemar|aspatal|dil\s+toot|dukkha|bejar|sattu\s*hod\w*|aluth\w*)\b|मौत|अस्पताल|बीमार|दुखी|उदास|रो\s*रहा|रो\s*रही|ಸತ್ತು|ಆಸ್ಪತ್ರೆ|ಅಳುತ್ತಿ|ದುಃಖ|ಅಪಘಾತ)""",
        RegexOption.IGNORE_CASE,
    )

    private val backoffRegex = Regex(
        """(?:\b(?:stop\s+roast\w*|don'?t\s+roast|no\s+more\s+roast\w*|stop\s+joking|no\s+jokes|be\s+serious|not\s+cool|too\s+far|ok(?:ay)?\s+stop|chill\s+bro|focus|bas\s+kar\w*|rehne\s+de|bura\s+lag\w*|mazak\s+nahi|mazaak\s+nahi|serious\s+ho|chhod\s+de|saaku|niruthu|aapu)\b)""",
        RegexOption.IGNORE_CASE,
    )

    private val laughterRegex = Regex(
        """(?:\b(?:haha+|hehe+|hihi+|lol+|lmao+|rofl|good\s+one|nice\s+one|that\s+was\s+funny|cracked\s+me\s+up|hilarious|love\s+that)\b|😂|🤣|😄)""",
        RegexOption.IGNORE_CASE,
    )

    private val boastRegex = Regex(
        """(?:\b(?:i(?:'m|\s+am)\s+(?:a\s+)?(?:pro|best|legend|king|god|genius|expert|unbeatable)|easy\s+win|piece\s+of\s+cake|watch\s+me|i\s+never\s+lose|too\s+good|main\s+(?:pro|best|king)\s+hoon|pakka\s+jeet\w*|naanu\s+pro|naanu\s+king|ez\s+pz|flex\w*|brag\w*)\b|मैं\s+(?:प्रो|बेस्ट|किंग|लीजेंड)|पक्का\s+जीत|ನಾನು\s+ಪ್ರೋ|ನಾನು\s+ಕಿಂಗ್)""",
        RegexOption.IGNORE_CASE,
    )

    private val excuseRegex = Regex(
        """(?:\b(?:i\s+forgot|forgot\s+again|i(?:'m|\s+am)\s+late|running\s+late|overslept|alarm\s+didn'?t|tomorrow\s+for\s+sure|from\s+monday|starting\s+tomorrow|kal\s+se\s+pakka|monday\s+se|bhool\s+gay[ai]|late\s+ho\s+gay[ai]|so\s+gay[ai]|5\s+min(?:ute)?\s+aur|naale\s+inda|maretu\s+hode|not\s+my\s+fault|meri\s+galti\s+nahi)\b|कल\s+से\s+पक्का|भूल\s+गया|भूल\s+गई|लेट\s+हो\s+गया|सो\s+गया)""",
        RegexOption.IGNORE_CASE,
    )

    private val directRoastRegex = Regex(
        """(?:\b(?:roast\s+(?:me|him|her|my\s+friend|\w+)|tease\s+me|mock\s+me|troll\s+me|burn\s+me)\b)""",
        RegexOption.IGNORE_CASE,
    )

    fun resetForTest() {
        backoffUntilMs = 0L
        lastRoastAtMs = 0L
        lastReactionStyle = "playful_roast"
    }

    fun isCoolingDown(nowMs: Long = System.currentTimeMillis()): Boolean = nowMs < backoffUntilMs

    fun observeUserMessage(
        text: String,
        banterLevel: String = "balanced",
        nowMs: Long = System.currentTimeMillis(),
    ): String {
        val clean = text.trim()
        if (clean.isEmpty()) return ""
        if (backoffRegex.containsMatchIn(clean)) {
            backoffUntilMs = nowMs + BACKOFF_COOLDOWN_MS
            return "ROAST BACK-OFF: User asked to ease off or be serious. Drop ALL roasting and teasing immediately; stay warm, respectful, and supportive."
        }
        if (seriousRegex.containsMatchIn(clean)) {
            backoffUntilMs = nowMs + BACKOFF_COOLDOWN_MS
            return "SERIOUS SITUATION: Never joke, tease, or roast here. Respond with sincere empathy and calm care."
        }
        if (banterLevel.lowercase() == "off" || nowMs < backoffUntilMs) return ""
        if (laughterRegex.containsMatchIn(clean)) {
            return "SHARED LAUGH: Match their amused warmth naturally — a quick smiling chuckle in tone or brief witty tag-on without overdoing it."
        }
        if (nowMs - lastRoastAtMs < ROAST_COOLDOWN_MS) return ""

        val trigger = when {
            directRoastRegex.containsMatchIn(clean) -> "direct_roast" to "ONE clever, affectionate, friend-level roast with a relaxed setup and a slight beat before the punchline."
            boastRegex.containsMatchIn(clean) -> "sarcastic_comeback" to "ONE light, cheeky sarcastic comeback poking fun at their flex — amused warmth, never mean."
            excuseRegex.containsMatchIn(clean) -> "mock_scold" to "ONE playful, loving mock-scold (like a close friend who has heard that excuse before), then actually help."
            else -> null
        } ?: return ""

        lastReactionStyle = trigger.first
        lastRoastAtMs = nowMs
        return "PLAYFUL BANTER OPPORTUNITY (${trigger.first}): Deliver ${trigger.second} Never repeat an old angle, never hit real insecurities, back off instantly if asked."
    }

    /** Compact room-read social tone block for session start and live updates. */
    fun formatPromptBlock(
        mood: String = "neutral",
        intensity: String = "mild",
        nightActive: Boolean = false,
        banterLevel: String = "balanced",
        nowMs: Long = System.currentTimeMillis(),
    ): String {
        val m = mood.lowercase()
        val heavy = m in heavyMoods && intensity in setOf("moderate", "strong")
        if (nightActive || heavy || nowMs < backoffUntilMs) {
            return "[SOCIAL TONE]\nSerious, warm, zero sarcasm, zero roasting or teasing right now. Focus on genuine empathy or calm presence."
        }
        val level = banterLevel.lowercase()
        if (level == "off") {
            return "[SOCIAL TONE]\nBanter is off — stay warm, clear, respectful, and straightforward."
        }
        val styleHint = when (level) {
            "subtle" -> "keep humor rare, light, and gently understated (dry wit or warm smile)"
            "playful" -> "enjoy lively affectionate teasing, witty comebacks, and mock-scolds when the vibe fits"
            else -> "use balanced friend-level teasing, quick wit, and light sarcasm only when the moment invites it"
        }
        return "[SOCIAL TONE]\nBanter mode: $level — $styleHint. Read the room first and drop all humor the second the user turns serious."
    }

    fun formatGuidanceFor(name: String? = null): String {
        if (System.currentTimeMillis() < backoffUntilMs) {
            return "Roast cooldown active: stay warm, supportive, zero teasing."
        }
        val profile = name?.let { NovaHistoryStore.getRoastProfile(it) } ?: return ""
        if (profile.optOut) {
            return "Friend '${profile.name}' opted out of roasting — NEVER roast them."
        }
        val avoid = if (profile.recentRoasts.isNotEmpty()) {
            " Avoid repeating these recent roast angles: ${profile.recentRoasts.joinToString("; ")}."
        } else ""
        val ammo = if (profile.moments.isNotEmpty()) {
            " Classic inside moments: ${profile.moments.take(3).joinToString("; ")}."
        } else ""
        return "Roast profile for ${profile.name}:$ammo$avoid"
    }
}
