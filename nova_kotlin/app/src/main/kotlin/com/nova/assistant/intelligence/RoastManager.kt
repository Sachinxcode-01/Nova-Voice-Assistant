package com.nova.assistant.intelligence

import com.nova.assistant.data.NovaHistoryStore

/**
 * Pure-Kotlin port of desktop Nova's `Tools/roast_friend.py` safety,
 * back-off cooldown, opt-out, and anti-repetition engine.
 */
object RoastManager {
    private const val BACKOFF_COOLDOWN_MS = 5 * 60 * 1000L
    private const val ROAST_COOLDOWN_MS = 45 * 1000L

    @Volatile
    private var backoffUntilMs = 0L
    @Volatile
    private var lastRoastAtMs = 0L

    private val seriousRegex = Regex(
        """(?:\b(?:died|death|passed\s+away|funeral|grief|hospital|icu|accident|emergency|ambulance|heart\s*attack|cancer|suicid\w*|self[- ]harm|depress\w*|panic\s+attack|break\s*up|broke\s+up|divorce|heartbreak|heartbroken|crying|sobbing|bleeding|udaas|dukhi|ro\s+rah[ai]|guzar\s+gaye|maut|bimar|beemar|aspatal|dil\s+toot|dukkha|bejar|sattu\s*hod\w*|aluth\w*)\b|मौत|अस्पताल|बीमार|दुखी|उदास|रो\s*रहा|रो\s*रही|ಸತ್ತು|ಆಸ್ಪತ್ರೆ|ಅಳುತ್ತಿ|ದುಃಖ|ಅಪಘಾತ)""",
        RegexOption.IGNORE_CASE,
    )

    private val backoffRegex = Regex(
        """(?:\b(?:stop\s+roast\w*|don'?t\s+roast|no\s+more\s+roast\w*|not\s+cool|too\s+far|ok(?:ay)?\s+stop|chill\s+bro|bas\s+kar\w*|rehne\s+de|bura\s+lag\w*|mazak\s+nahi|chhod\s+de|saaku|niruthu|aapu)\b)""",
        RegexOption.IGNORE_CASE,
    )

    private val roastTriggerRegex = Regex(
        """(?:\b(?:roast|i(?:'m|\s+am)\s+(?:a\s+)?(?:pro|best|legend|king|genius)|easy\s+win|never\s+lose|starting\s+tomorrow|from\s+monday|kal\s+se\s+pakka|overslept|late\s+ho\s+gaya|bhool\s+gaya|naale\s+inda|maretu\s+hode)\b)""",
        RegexOption.IGNORE_CASE,
    )

    fun observeUserMessage(text: String): String {
        val clean = text.trim()
        if (clean.isEmpty()) return ""
        val now = System.currentTimeMillis()
        if (backoffRegex.containsMatchIn(clean)) {
            backoffUntilMs = now + BACKOFF_COOLDOWN_MS
            return "ROAST BACK-OFF: User asked to ease off. Drop all roasting/teasing immediately and stay warm and supportive."
        }
        if (seriousRegex.containsMatchIn(clean)) {
            backoffUntilMs = now + BACKOFF_COOLDOWN_MS
            return "SERIOUS SITUATION: Never joke or roast here. Respond with sincere empathy and calm care."
        }
        if (now < backoffUntilMs) return ""
        if (roastTriggerRegex.containsMatchIn(clean) && now - lastRoastAtMs >= ROAST_COOLDOWN_MS) {
            lastRoastAtMs = now
            return "PLAYFUL BANTER OPPORTUNITY: You may deliver ONE witty, affectionate, friend-level roast (slow setup, slight pause before punchline). Never repeat an old angle, never be cruel."
        }
        return ""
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
