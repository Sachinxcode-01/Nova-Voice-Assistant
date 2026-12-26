package com.nova.assistant.intelligence

import com.nova.assistant.data.NovaHistoryStore
import java.util.Calendar

/**
 * Pure-Kotlin port of desktop Nova's `Tools/night_mode.py`.
 * Auto window: 22:00–00:00 local time, plus voice/text overrides (on/off/auto/status)
 * across English, Hindi/Hinglish, and Kannada.
 */
object NightModeManager {
    private const val START_MIN = 22 * 60 // 10:00 PM
    private const val END_MIN = 0         // 12:00 AM

    private val onRegex = Regex("""(?:\b(?:turn\s+on|enable|start|activate)\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\b|\b(?:night|sleep|quiet)\s*mode\s+(?:on|chalu|shuru|karo|lagao|madu|maadi)\b|(?:रात्रि|नाइट|स्लीप)\s*मोड\s*(?:चालू|ऑन)|(?:ನೈಟ್|ಸ್ಲೀಪ್)\s*ಮೋಡ್\s*(?:ಆನ್|ಚಾಲು))""", RegexOption.IGNORE_CASE)
    private val offRegex = Regex("""(?:\b(?:turn\s+off|disable|stop|exit|deactivate)\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\b|\b(?:night|sleep|quiet)\s*mode\s+(?:off|band|hatao|hatado|aapu|maadi)\b|\b(?:normal|day)\s*mode\b|(?:रात्रि|नाइट|स्लीप)\s*मोड\s*(?:बंद|ऑफ)|(?:ನೈಟ್|ಸ್ಲೀಪ್)\s*ಮೋಡ್\s*(?:ಆಫ್|ಬಂದ್))""", RegexOption.IGNORE_CASE)
    private val autoRegex = Regex("""(?:\b(?:night|sleep|quiet)\s*mode\s+(?:auto|automatic|default|reset)\b|(?:नाइट|रात्रि)\s*मोड\s*(?:ऑटो|रीसेट)|(?:ನೈಟ್)\s*ಮೋಡ್\s*(?:ಆಟೋ|ರೀಸೆಟ್))""", RegexOption.IGNORE_CASE)
    private val statusRegex = Regex("""(?:\b(?:night|sleep|quiet)\s*mode\s+status\b|\bis\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\s+(?:on|active|off)\b)""", RegexOption.IGNORE_CASE)

    fun parseCommand(text: String): String? = when {
        statusRegex.containsMatchIn(text) -> "status"
        autoRegex.containsMatchIn(text) -> "auto"
        offRegex.containsMatchIn(text) -> "off"
        onRegex.containsMatchIn(text) -> "on"
        else -> null
    }

    fun isScheduledWindow(): Boolean {
        val cal = Calendar.getInstance()
        val cur = cal.get(Calendar.HOUR_OF_DAY) * 60 + cal.get(Calendar.MINUTE)
        return cur >= START_MIN || (END_MIN > 0 && cur < END_MIN)
    }

    fun isActive(autoEnabled: Boolean): Boolean {
        val snap = NovaHistoryStore.snapshot.value
        val inWindow = isScheduledWindow()
        // Auto-clear expired manual override after tonight's window ends.
        if (snap.nightOverride != "auto" && snap.nightOverrideSeenWindow && !inWindow) {
            NovaHistoryStore.setNightOverride("auto", false)
            return false
        }
        if (snap.nightOverride != "auto" && inWindow && !snap.nightOverrideSeenWindow) {
            NovaHistoryStore.setNightOverride(snap.nightOverride, true)
        }
        return when (snap.nightOverride) {
            "force_on" -> true
            "force_off" -> false
            else -> autoEnabled && inWindow
        }
    }

    fun applyCommand(cmd: String, autoEnabled: Boolean): String {
        val inWindow = isScheduledWindow()
        return when (cmd.lowercase()) {
            "on" -> {
                NovaHistoryStore.setNightOverride("force_on", inWindow)
                "Night Mode is now ON (softer, calmer voice)."
            }
            "off" -> {
                NovaHistoryStore.setNightOverride("force_off", inWindow)
                "Night Mode is now OFF. Back to normal mode."
            }
            "auto", "reset" -> {
                NovaHistoryStore.setNightOverride("auto", false)
                "Night Mode reset to automatic (10:00 PM to 12:00 AM)."
            }
            else -> {
                val active = isActive(autoEnabled)
                val mode = NovaHistoryStore.snapshot.value.nightOverride
                "Night Mode is ${if (active) "ON" else "OFF"} (mode: $mode, schedule: 10:00 PM–12:00 AM)."
            }
        }
    }

    fun formatPromptBlock(autoEnabled: Boolean): String {
        if (!isActive(autoEnabled)) return ""
        return "[NIGHT MODE ACTIVE]\nSpeak gently, softly, calmly, and unhurriedly — keep replies cozy, brief, and easy to rest to. Avoid loud excitement or nagging."
    }
}
