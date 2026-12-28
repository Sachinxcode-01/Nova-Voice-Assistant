package com.nova.assistant.offline

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.os.BatteryManager
import android.provider.AlarmClock
import com.nova.assistant.actions.AndroidActionsController
import com.nova.assistant.actions.CallAlarmController
import com.nova.assistant.actions.ExtendedDeviceController
import com.nova.assistant.actions.GalleryController
import com.nova.assistant.apps.instagram.InstagramController
import com.nova.assistant.apps.whatsapp.WhatsAppController
import com.nova.assistant.camera.CameraControlHelper
import com.nova.assistant.cricket.CricketUpdatesEngine
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.launcher.AppLauncher
import com.nova.assistant.reminders.ReminderScheduler
import com.nova.assistant.routines.NovaRoutineRunner
import com.nova.assistant.safety.TouchGuardCommand
import com.nova.assistant.safety.TouchGuardManager
import com.nova.assistant.tools.WebIntelligenceTools

/**
 * Zero-internet, zero-API-quota offline command fallback.
 * Executes essential Android commands instantaneously when offline or without API keys.
 */
object OfflineCommandExecutor {

    private val freeTextPrefixRegex = Regex(
        """^(?:remind\s+me|reminder|note|save\s+note|whatsapp|message\s+on\s+whatsapp|send\s+whatsapp|add\s+to\s+cart)\b""",
        RegexOption.IGNORE_CASE,
    )

    private val compoundSplitRegex = Regex("""\s+(?:and\s+then|then|and)\s+|\s*;\s*""", RegexOption.IGNORE_CASE)

    /** Splits compound commands like "volume 80 and flashlight on" while preserving free-text commands. */
    fun splitCompoundCommands(raw: String): List<String> {
        val clean = raw.trim()
        if (clean.isEmpty() || freeTextPrefixRegex.containsMatchIn(clean)) return listOf(clean)
        val parts = compoundSplitRegex.split(clean).map { it.trim() }.filter { it.isNotEmpty() }
        return if (parts.size in 2..6) parts else listOf(clean)
    }

    suspend fun tryExecute(context: Context, rawInput: String): String? {
        val parts = splitCompoundCommands(rawInput)
        if (parts.size > 1) {
            val replies = mutableListOf<String>()
            for (part in parts) {
                val r = tryExecuteSingle(context, part) ?: return null
                replies.add(r)
            }
            return replies.joinToString(" | ")
        }
        return tryExecuteSingle(context, rawInput)
    }

    private suspend fun tryExecuteSingle(context: Context, rawInput: String): String? {
        val text = rawInput.trim()
        val low = text.lowercase()
        if (low.isEmpty()) return null

        val appCtx = context.applicationContext
        val actions = AndroidActionsController(appCtx)
        val ext = ExtendedDeviceController(appCtx)
        val callAlarm = CallAlarmController(appCtx)
        val instagram = InstagramController(appCtx)
        val gallery = GalleryController(appCtx)
        val launcher = AppLauncher(appCtx)

        // Touch Guard ("nova touch on karo", "touch guard off", "touch guard status")
        TouchGuardManager.parseCommand(text)?.let { cmd ->
            return when (cmd) {
                TouchGuardCommand.ON -> TouchGuardManager.arm(appCtx) + " (offline)."
                TouchGuardCommand.OFF -> TouchGuardManager.disarm(appCtx).second + " (offline)."
                TouchGuardCommand.STATUS -> TouchGuardManager.statusSummary() + " (offline)."
            }
        }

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
            CallAlarmController.recordAlarm(h, min, "Nova Alarm")
            return "Alarm set for %02d:%02d (offline).".format(h, min)
        }

        // Call logs & Alarm list status
        if (low.contains("call log") || low.contains("call history") || low.contains("recent calls") || low.contains("missed calls")) {
            val filter = when {
                low.contains("missed") -> "missed"
                low.contains("incoming") -> "incoming"
                low.contains("outgoing") -> "outgoing"
                low.contains("rejected") -> "rejected"
                else -> "all"
            }
            val res = callAlarm.getCallLogs(limit = 10, filter = filter)
            return res.optString("message", res.optString("error")) + " (offline)."
        }
        if (low.contains("alarm list") || low.contains("alarm status") || low.contains("show alarms") || low.contains("list alarms") || low.contains("my alarms") || low.contains("next alarm")) {
            val res = callAlarm.getAlarmListStatus(openClockApp = low.contains("open") || low.contains("show"))
            return res.optString("message") + " (offline)."
        }
        if (low == "snooze alarm" || low == "snooze") return callAlarm.snoozeAlarm().second + " (offline)."
        if (low == "dismiss alarm") return callAlarm.dismissAlarm().second + " (offline)."

        // Instagram fast controls
        when {
            low in setOf("next reel", "scroll reel", "scroll reels") -> return instagram.scrollReel("up", 1).second + " (offline)."
            low in setOf("previous reel", "prev reel") -> return instagram.scrollReel("down", 1).second + " (offline)."
            low in setOf("save reel", "bookmark reel", "save this reel") -> return instagram.saveCurrentReel().second + " (offline)."
            low in setOf("like reel", "like this reel") -> return instagram.likeCurrentReel().second + " (offline)."
            low in setOf("view stories", "open stories", "instagram stories", "show stories") -> return instagram.viewStories().second + " (offline)."
            low in setOf("instagram profile", "my instagram profile", "open instagram profile") -> return instagram.openProfile().second + " (offline)."
            low in setOf("saved reels", "instagram saved", "open saved reels") -> return instagram.openSavedSection().second + " (offline)."
        }
        Regex("""^search\s+(.+?)\s+(?:on|in)\s+(?:instagram|insta)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            return instagram.searchAccount(m.groupValues[1], openFirstResult = true).second + " (offline)."
        }

        // Gallery fast controls
        when {
            low in setOf("open gallery", "gallery", "open photos") -> return gallery.openGallery().second + " (offline)."
            low in setOf("latest photo", "last photo", "recent photo") -> return gallery.perform("latest", kind = "images").optString("message") + " (offline)."
            low in setOf("latest video", "last video", "recent video") -> return gallery.perform("videos").optString("message") + " (offline)."
            low in setOf("screenshots", "latest screenshot", "show screenshots") -> return gallery.perform("screenshots").optString("message") + " (offline)."
            low in setOf("gallery albums", "open albums", "photo albums") -> return gallery.perform("albums").optString("message") + " (offline)."
            low in setOf("next photo", "next image") -> return gallery.perform("next").optString("message") + " (offline)."
            low in setOf("previous photo", "prev photo", "previous image") -> return gallery.perform("prev").optString("message") + " (offline)."
        }

        // Spotify fast controls
        when {
            low in setOf("spotify liked", "liked songs", "open liked songs") -> return ext.spotifyControl("liked").second + " (offline)."
            low in setOf("spotify library", "open spotify library") -> return ext.spotifyControl("library").second + " (offline)."
            low in setOf("spotify playlists", "my playlists") -> return ext.spotifyControl("playlists").second + " (offline)."
            low in setOf("spotify podcasts", "open podcasts") -> return ext.spotifyControl("podcasts").second + " (offline)."
            low in setOf("spotify shuffle", "shuffle spotify") -> return ext.spotifyControl("shuffle").second + " (offline)."
            low in setOf("spotify repeat", "repeat song") -> return ext.spotifyControl("repeat").second + " (offline)."
            low in setOf("like song", "save song", "spotify like") -> return ext.spotifyControl("like").second + " (offline)."
            low in setOf("spotify queue", "open queue") -> return ext.spotifyControl("queue").second + " (offline)."
        }
        Regex("""^(?:play|search)\s+(.+?)\s+(?:on|in)\s+spotify$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            val act = if (low.startsWith("play")) "play" else "search"
            return ext.spotifyControl(act, m.groupValues[1].trim()).second + " (offline)."
        }

        // Flipkart & Amazon fast shopping shortcuts (search, cart, orders, wishlist, deals)
        Regex("""^search\s+(.+?)\s+on\s+(flipkart|flipcard|amazon|jiomart|meesho|myntra)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            return ext.shopSearch(m.groupValues[2], m.groupValues[1].trim()).second + " (offline)."
        }
        Regex("""^(?:open\s+)?(flipkart|flipcard|amazon|jiomart|meesho|myntra)\s+(cart|orders|wishlist|deals|account)$""", RegexOption.IGNORE_CASE).find(text)?.let { m ->
            return ext.shopOpenSection(m.groupValues[1], m.groupValues[2]).second + " (offline)."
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
