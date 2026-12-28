package com.nova.assistant.actions

import android.Manifest
import android.app.AlarmManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.AlarmClock
import android.provider.CallLog
import androidx.core.content.ContextCompat
import com.nova.assistant.data.NovaHistoryStore
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.CopyOnWriteArrayList

data class TrackedAlarm(
    val hour: Int,
    val minute: Int,
    val label: String,
    val enabled: Boolean = true,
    val createdAtMs: Long = System.currentTimeMillis(),
)

/**
 * Call Logs reader & Alarm List / Status controller.
 * - Reads device call logs (incoming, outgoing, missed, rejected) when READ_CALL_LOG is granted.
 * - Reads next scheduled system alarm via AlarmManager.nextAlarmClock, tracks alarms set via Nova,
 *   and opens/dismisses/snoozes alarms through standard Android AlarmClock intents.
 */
class CallAlarmController(private val context: Context) {

    companion object {
        private val trackedAlarms = CopyOnWriteArrayList<TrackedAlarm>()

        fun recordAlarm(hour: Int, minute: Int, label: String) {
            val h = hour.coerceIn(0, 23)
            val m = minute.coerceIn(0, 59)
            trackedAlarms.removeAll { it.hour == h && it.minute == m }
            trackedAlarms.add(TrackedAlarm(h, m, label.ifBlank { "Nova Alarm" }))
            while (trackedAlarms.size > 20) trackedAlarms.removeAt(0)
        }

        fun formatCallType(type: Int): String = when (type) {
            CallLog.Calls.INCOMING_TYPE -> "incoming"
            CallLog.Calls.OUTGOING_TYPE -> "outgoing"
            CallLog.Calls.MISSED_TYPE -> "missed"
            CallLog.Calls.REJECTED_TYPE -> "rejected"
            CallLog.Calls.BLOCKED_TYPE -> "blocked"
            CallLog.Calls.VOICEMAIL_TYPE -> "voicemail"
            else -> "other"
        }

        fun matchesCallFilter(typeLabel: String, filter: String): Boolean {
            val f = filter.trim().lowercase()
            return f.isEmpty() || f == "all" || typeLabel == f
        }

        fun formatDuration(seconds: Long): String = when {
            seconds <= 0L -> "0s"
            seconds < 60L -> "${seconds}s"
            else -> "${seconds / 60}m ${seconds % 60}s"
        }

        fun formatAlarmTime(hour: Int, minute: Int): String {
            val ampm = if (hour >= 12) "PM" else "AM"
            val h12 = when {
                hour == 0 -> 12
                hour > 12 -> hour - 12
                else -> hour
            }
            return "%d:%02d %s".format(Locale.US, h12, minute, ampm)
        }

        fun normalizeCallFilter(raw: String): String = when (raw.trim().lowercase()) {
            "missed", "miss" -> "missed"
            "incoming", "received", "in" -> "incoming"
            "outgoing", "dialed", "out" -> "outgoing"
            "rejected", "declined" -> "rejected"
            "blocked" -> "blocked"
            else -> "all"
        }
    }

    fun getCallLogs(limit: Int = 15, filter: String = "all", query: String = ""): JSONObject {
        val granted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_CALL_LOG,
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) {
            return JSONObject()
                .put("ok", false)
                .put("permission_missing", "READ_CALL_LOG")
                .put("error", "Call log permission not granted. Allow 'Call logs' in App Info → Permissions.")
        }

        val typeFilter = normalizeCallFilter(filter)
        val needle = query.trim().lowercase()
        val maxItems = limit.coerceIn(1, 50)
        val items = JSONArray()
        val timeFmt = SimpleDateFormat("dd MMM, hh:mm a", Locale.getDefault())
        val projection = arrayOf(
            CallLog.Calls.CACHED_NAME,
            CallLog.Calls.NUMBER,
            CallLog.Calls.TYPE,
            CallLog.Calls.DATE,
            CallLog.Calls.DURATION,
        )
        return try {
            var missedCount = 0
            context.contentResolver.query(
                CallLog.Calls.CONTENT_URI,
                projection,
                null,
                null,
                "${CallLog.Calls.DATE} DESC",
            )?.use { c ->
                while (c.moveToNext() && items.length() < maxItems) {
                    val name = c.getString(0).orEmpty()
                    val number = c.getString(1).orEmpty()
                    val type = formatCallType(c.getInt(2))
                    val dateMs = c.getLong(3)
                    val durationSec = c.getLong(4)
                    if (!matchesCallFilter(type, typeFilter)) continue
                    if (needle.isNotEmpty() &&
                        !name.lowercase().contains(needle) &&
                        !number.lowercase().contains(needle)
                    ) {
                        continue
                    }
                    if (type == "missed") missedCount++
                    items.put(
                        JSONObject()
                            .put("name", name.ifBlank { number })
                            .put("number", number)
                            .put("type", type)
                            .put("time", timeFmt.format(Date(dateMs)))
                            .put("duration", formatDuration(durationSec))
                            .put("duration_sec", durationSec),
                    )
                }
            }
            val summary = if (items.length() == 0) {
                "No $typeFilter calls found${if (needle.isNotEmpty()) " matching '$query'" else ""}."
            } else {
                val top = items.optJSONObject(0)
                "Found ${items.length()} $typeFilter call(s)${if (missedCount > 0) " ($missedCount missed)" else ""}. Latest: ${top.optString("type")} from ${top.optString("name")} at ${top.optString("time")}."
            }
            JSONObject()
                .put("ok", true)
                .put("filter", typeFilter)
                .put("count", items.length())
                .put("calls", items)
                .put("message", summary)
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", "Could not read call logs: ${e.message}")
        }
    }

    fun getAlarmListStatus(openClockApp: Boolean = false): JSONObject {
        val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val next = try {
            am.nextAlarmClock
        } catch (_: Exception) {
            null
        }
        val fmt = SimpleDateFormat("EEE, dd MMM, hh:mm a", Locale.getDefault())
        val nextLabel = next?.triggerTime?.let { fmt.format(Date(it)) }.orEmpty()
        val nextPkg = next?.showIntent?.creatorPackage.orEmpty()

        val trackedArr = JSONArray()
        trackedAlarms.sortedWith(compareBy({ it.hour }, { it.minute })).forEach { a ->
            trackedArr.put(
                JSONObject()
                    .put("time", formatAlarmTime(a.hour, a.minute))
                    .put("hour", a.hour)
                    .put("minute", a.minute)
                    .put("label", a.label)
                    .put("enabled", a.enabled),
            )
        }
        val openReminders = NovaHistoryStore.listReminders(includeDone = false)
        val reminderArr = JSONArray()
        openReminders.take(10).forEach { r ->
            reminderArr.put(JSONObject().put("text", r.text).put("time", r.timeLabel))
        }

        val opened = if (openClockApp) showAlarms().first else false
        val msg = buildString {
            if (nextLabel.isNotBlank()) {
                append("Next active alarm: $nextLabel.")
            } else {
                append("No active system alarm scheduled.")
            }
            if (trackedAlarms.isNotEmpty()) {
                append(" Tracked via Nova: ${trackedAlarms.size} alarm(s).")
            }
            if (openReminders.isNotEmpty()) {
                append(" Open reminders: ${openReminders.size}.")
            }
            if (opened) append(" Opened Clock alarms list.")
        }
        return JSONObject()
            .put("ok", true)
            .put("has_active_alarm", next != null)
            .put("next_alarm_time", nextLabel)
            .put("next_alarm_epoch_ms", next?.triggerTime ?: 0L)
            .put("next_alarm_app", nextPkg)
            .put("nova_alarms", trackedArr)
            .put("open_reminders_count", openReminders.size)
            .put("open_reminders", reminderArr)
            .put("opened_clock_app", opened)
            .put("message", msg)
    }

    fun showAlarms(): Pair<Boolean, String> = try {
        context.startActivity(Intent(AlarmClock.ACTION_SHOW_ALARMS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true to "Opened Alarms list"
    } catch (e: Exception) {
        false to "Could not open Alarms list: ${e.message}"
    }

    fun showTimers(): Pair<Boolean, String> = try {
        context.startActivity(Intent(AlarmClock.ACTION_SHOW_TIMERS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true to "Opened Timers list"
    } catch (e: Exception) {
        false to "Could not open Timers list: ${e.message}"
    }

    fun dismissAlarm(label: String = ""): Pair<Boolean, String> = try {
        val intent = Intent(AlarmClock.ACTION_DISMISS_ALARM).apply {
            putExtra(
                AlarmClock.EXTRA_ALARM_SEARCH_MODE,
                if (label.isNotBlank()) AlarmClock.ALARM_SEARCH_MODE_LABEL else AlarmClock.ALARM_SEARCH_MODE_NEXT,
            )
            if (label.isNotBlank()) putExtra(AlarmClock.EXTRA_MESSAGE, label.trim())
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
        true to if (label.isNotBlank()) "Dismissed alarm '$label'" else "Dismissed next alarm"
    } catch (e: Exception) {
        false to "Could not dismiss alarm: ${e.message}"
    }

    fun snoozeAlarm(): Pair<Boolean, String> = try {
        context.startActivity(Intent(AlarmClock.ACTION_SNOOZE_ALARM).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true to "Snoozed ringing alarm"
    } catch (e: Exception) {
        false to "Could not snooze alarm: ${e.message}"
    }
}
