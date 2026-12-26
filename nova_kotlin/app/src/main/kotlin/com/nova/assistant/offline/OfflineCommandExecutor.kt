package com.nova.assistant.offline

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.os.BatteryManager
import android.provider.AlarmClock
import com.nova.assistant.actions.AndroidActionsController
import com.nova.assistant.actions.ExtendedDeviceController
import com.nova.assistant.apps.whatsapp.WhatsAppController
import com.nova.assistant.camera.CameraControlHelper
import com.nova.assistant.cricket.CricketUpdatesEngine
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.launcher.AppLauncher
import com.nova.assistant.reminders.ReminderScheduler
import com.nova.assistant.routines.NovaRoutineRunner
import com.nova.assistant.tools.WebIntelligenceTools

/**
 * Zero-internet, zero-API-quota offline command fallback.
 * Executes essential Android commands instantaneously when offline or without API keys.
 */
object OfflineCommandExecutor {

    suspend fun tryExecute(context: Context, rawInput: String): String? {
        val text = rawInput.trim()
        val low = text.lowercase()
        if (low.isEmpty()) return null

        val appCtx = context.applicationContext
        val actions = AndroidActionsController(appCtx)
        val ext = ExtendedDeviceController(appCtx)
        val launcher = AppLauncher(appCtx)

        // Flashlight / Torch
        if (low.contains("flashlight") || low.contains("torch")) {
            val turnOn = when {
                low.contains("off") || low.contains("band") -> false
                low.contains("on") || low.contains("chalu") -> true
                else -> null
            }
            val (ok, nowOn) = CameraControlHelper.setTorch(appCtx, turnOn)
            return if (ok) "Flashlight turned ${if (nowOn) "ON" else "OFF"} (offline)." else "Could not toggle flashlight."
        }

        // Lock screen
        if (low == "lock" || low.contains("lock screen") || low.contains("lock phone")) {
            val (_, msg) = ext.systemToggle("lock_screen")
            return "$msg (offline)."
        }

        // Battery
        if (low == "battery" || low.contains("battery status") || low.contains("battery level")) {
            val bm = appCtx.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
            val pct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
            return "Battery is at $pct%${if (bm.isCharging) " (charging)" else ""} (offline)."
        }

        // Time / Date
        if (low == "time" || low.contains("what time") || low == "date" || low.contains("today's date")) {
            val dt = WebIntelligenceTools.getDateTime()
            return "${dt.optString("date")} • ${dt.optString("time")} (offline)."
        }

        // Volume
        if (low.startsWith("volume")) {
            val num = Regex("""(\d{1,3})""").find(low)?.groupValues?.get(1)?.toIntOrNull()
            return if (num != null) {
                val am = appCtx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
                val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
                am.setStreamVolume(AudioManager.STREAM_MUSIC, (num.coerceIn(0, 100) / 100.0 * max).toInt(), 0)
                "Volume set to ${num.coerceIn(0, 100)}% (offline)."
            } else {
                val action = when {
                    low.contains("mute") -> "mute"
                    low.contains("down") || low.contains("low") -> "voldown"
                    else -> "volup"
                }
                actions.mediaControl(action).second + " (offline)."
            }
        }

        // Brightness
        if (low.startsWith("brightness")) {
            val num = Regex("""(\d{1,3})""").find(low)?.groupValues?.get(1)?.toIntOrNull()
            if (num != null) return actions.setBrightness(num).second + " (offline)."
        }

        // Quick connectivity / settings panels
        for ((kw, target) in listOf(
            "hotspot" to "hotspot",
            "wi-fi" to "wifi",
            "wifi" to "wifi",
            "bluetooth" to "bluetooth",
            "battery saver" to "battery_saver",
            "mobile data" to "data",
            "airplane" to "airplane",
        )) {
            if (low == kw || low.contains("turn on $kw") || low.contains("turn off $kw") || low.contains("open $kw") || low.contains("toggle $kw")) {
                return ext.systemToggle(target).second + " (offline)."
            }
        }

        // Alarm HH:MM
        Regex("""set\s+alarm\s+(?:for\s+)?(\d{1,2}):(\d{2})""").find(low)?.let { m ->
            val h = m.groupValues[1].toIntOrNull() ?: return@let
            val min = m.groupValues[2].toIntOrNull() ?: return@let
            val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
                putExtra(AlarmClock.EXTRA_HOUR, h.coerceIn(0, 23))
                putExtra(AlarmClock.EXTRA_MINUTES, min.coerceIn(0, 59))
                putExtra(AlarmClock.EXTRA_MESSAGE, "Nova Alarm")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            appCtx.startActivity(intent)
            return "Alarm set for %02d:%02d (offline).".format(h, min)
        }

        // Quick Notes
        Regex("""^(?:note|save\s+note)[:\s]+(.+)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            val body = m.groupValues[1].trim()
            val n = NovaHistoryStore.addNote("", body)
            return "Saved note '${n.title}' (offline)."
        }

        // Quick Reminders (with real AlarmManager notification!)
        Regex("""^(?:remind\s+me(?:\s+to)?|reminder)[:\s]+(.+)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            val body = m.groupValues[1].trim()
            val triggerAt = ReminderScheduler.parseTriggerAtMs(body)
            val rem = NovaHistoryStore.addReminder(body, "scheduled")
            ReminderScheduler.schedule(appCtx, rem.id, rem.text, triggerAt)
            return "Reminder saved & scheduled: '${rem.text}' (offline)."
        }

        // Self-explanation: "what can you do", "how does <feature> work", "explain <feature>"
        if (low.contains("what can you do") || low == "features" || low == "how nova works" || low == "feature guide") {
            return NovaFeatureCatalog.formatOverview()
        }
        Regex("""^(?:how\s+(?:does|do)\s+(.+?)\s+work\??|explain\s+(?:the\s+)?(.+?)(?:\s+feature)?)$""")
            .find(low)?.let { m ->
                val topic = (m.groupValues[1].ifBlank { m.groupValues[2] }).trim()
                val match = NovaFeatureCatalog.findBestMatch(topic)
                if (match != null) return NovaFeatureCatalog.formatSpeechExplanation(match)
            }

        // Live Cricket Updates (zero API key RSS)
        if (low.contains("cricket")) {
            val cat = when {
                low.contains("news") || low.contains("headline") -> "news"
                low.contains("upcoming") || low.contains("schedule") || low.contains("fixture") -> "upcoming"
                low.contains("result") -> "results"
                low.contains("live") -> "live"
                else -> "all"
            }
            val feed = CricketUpdatesEngine.refresh()
            return CricketUpdatesEngine.toJson(feed, category = cat, limit = 5).optString("message")
        }

        // Routines
        Regex("""^(?:run\s+)?(?:routine\s+)?(morning|good morning|focus|focus mode|sleep|sleep mode|battery rescue)$""")
            .find(low)?.let { m ->
                val res = NovaRoutineRunner.run(appCtx, m.groupValues[1])
                return res.optString("message", res.optString("error"))
            }

        // WhatsApp quick commands (video call, voice call, open, search, send)
        val wa = WhatsAppController(appCtx)
        val waVideoTarget =
            Regex("""^whatsapp\s+video\s+call\s+(.+)$""", RegexOption.IGNORE_CASE).find(text)?.groupValues?.get(1)
                ?: Regex("""^video\s+call\s+(.+?)\s+(?:on|via|using)\s+whatsapp$""", RegexOption.IGNORE_CASE).find(text)?.groupValues?.get(1)
        if (!waVideoTarget.isNullOrBlank()) {
            val target = waVideoTarget.trim()
            val resolved = actions.resolveContactPhone(target)?.second
            return wa.placeCall(target, resolvedPhone = resolved, isVideo = true).second + " (offline)."
        }
        val waVoiceTarget =
            Regex("""^whatsapp\s+(?:voice\s+|audio\s+)?call\s+(.+)$""", RegexOption.IGNORE_CASE).find(text)?.groupValues?.get(1)
                ?: Regex("""^(?:voice\s+|audio\s+)?call\s+(.+?)\s+(?:on|via|using)\s+whatsapp$""", RegexOption.IGNORE_CASE).find(text)?.groupValues?.get(1)
        if (!waVoiceTarget.isNullOrBlank()) {
            val target = waVoiceTarget.trim()
            val resolved = actions.resolveContactPhone(target)?.second
            return wa.placeCall(target, resolvedPhone = resolved, isVideo = false).second + " (offline)."
        }
        Regex("""^search\s+(.+?)\s+(?:on|in)\s+whatsapp$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            return wa.searchContact(m.groupValues[1], openFirstResult = false).second + " (offline)."
        }
        Regex("""^(?:whatsapp|message\s+on\s+whatsapp)\s+([^\s]+)\s+(.+)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            val target = m.groupValues[1]
            val msg = m.groupValues[2]
            val resolved = actions.resolveContactPhone(target)?.second
            return wa.sendMessage(target, resolved, msg, autoSend = true).second + " (offline)."
        }
        if (low == "open whatsapp" || low == "whatsapp") {
            return wa.openHome().second + " (offline)."
        }

        // Open <app>
        Regex("""^open\s+(.+)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            val target = m.groupValues[1].trim()
            val (ok, msg) = launcher.launchApp(target)
            if (ok) return "$msg (offline)."
        }

        return null
    }
}
