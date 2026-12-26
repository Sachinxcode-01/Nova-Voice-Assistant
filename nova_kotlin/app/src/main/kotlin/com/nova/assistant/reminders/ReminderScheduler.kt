package com.nova.assistant.reminders

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import java.util.Calendar

/**
 * Schedules real Android local notifications for Nova reminders using AlarmManager.
 * Upgrades cleanly to exact alarms when permitted, never crashing if restricted.
 */
object ReminderScheduler {

    /**
     * Parses common human time labels ("in 15 min", "in 2 hours", "7:30 pm", "08:00",
     * "tomorrow 9 am") into an epoch millis timestamp. Falls back to +15 min if unparseable.
     */
    fun parseTriggerAtMs(timeLabel: String, defaultDelayMs: Long = 15 * 60_000L): Long {
        val raw = timeLabel.trim().lowercase()
        val now = System.currentTimeMillis()
        if (raw.isEmpty()) return now + defaultDelayMs

        Regex("""in\s+(\d+)\s*(min|minute|minutes|m|hr|hour|hours|h|sec|second|seconds|s)\b""")
            .find(raw)?.let { m ->
                val amount = m.groupValues[1].toLongOrNull() ?: return@let
                val unit = m.groupValues[2]
                val mult = when {
                    unit.startsWith("h") -> 3_600_000L
                    unit.startsWith("s") -> 1_000L
                    else -> 60_000L
                }
                return now + (amount * mult).coerceAtLeast(10_000L)
            }

        Regex("""(\d{1,2})(?::(\d{2}))?\s*(am|pm)?""").find(raw)?.let { m ->
            var hour = m.groupValues[1].toIntOrNull() ?: return@let
            val minute = m.groupValues[2].toIntOrNull() ?: 0
            val ampm = m.groupValues[3]
            if (ampm == "pm" && hour < 12) hour += 12
            if (ampm == "am" && hour == 12) hour = 0
            if (hour !in 0..23 || minute !in 0..59) return@let

            val cal = Calendar.getInstance().apply {
                set(Calendar.HOUR_OF_DAY, hour)
                set(Calendar.MINUTE, minute)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
                if (raw.contains("tomorrow") || timeInMillis <= now + 5_000L) {
                    add(Calendar.DAY_OF_YEAR, 1)
                }
            }
            return cal.timeInMillis
        }

        return now + defaultDelayMs
    }

    fun schedule(
        context: Context,
        reminderId: String,
        text: String,
        triggerAtMs: Long,
    ): Boolean {
        val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, ReminderReceiver::class.java).apply {
            action = ReminderReceiver.ACTION_FIRE
            putExtra(ReminderReceiver.EXTRA_ID, reminderId)
            putExtra(ReminderReceiver.EXTRA_TEXT, text)
        }
        val pi = PendingIntent.getBroadcast(
            context,
            reminderId.hashCode(),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return try {
            val canExact = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || am.canScheduleExactAlarms()
            if (canExact) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMs, pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMs, pi)
            }
            true
        } catch (_: Exception) {
            try {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMs, pi)
                true
            } catch (_: Exception) {
                false
            }
        }
    }

    fun cancel(context: Context, reminderId: String) {
        val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, ReminderReceiver::class.java).apply {
            action = ReminderReceiver.ACTION_FIRE
        }
        val pi = PendingIntent.getBroadcast(
            context,
            reminderId.hashCode(),
            intent,
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        ) ?: return
        am.cancel(pi)
        pi.cancel()
    }
}
