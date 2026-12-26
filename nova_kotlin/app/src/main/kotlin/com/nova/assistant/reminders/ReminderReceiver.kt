package com.nova.assistant.reminders

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import com.nova.assistant.MainActivity
import com.nova.assistant.data.NovaHistoryStore

/**
 * Fires local reminder notifications with Mark Done and Snooze 10m actions.
 */
class ReminderReceiver : BroadcastReceiver() {
    companion object {
        const val CHANNEL_ID = "nova_reminders"
        const val ACTION_FIRE = "com.nova.assistant.REMINDER_FIRE"
        const val ACTION_DONE = "com.nova.assistant.REMINDER_DONE"
        const val ACTION_SNOOZE = "com.nova.assistant.REMINDER_SNOOZE"
        const val EXTRA_ID = "reminder_id"
        const val EXTRA_TEXT = "reminder_text"

        fun ensureChannel(context: Context) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val ch = NotificationChannel(
                CHANNEL_ID,
                "Nova Reminders",
                NotificationManager.IMPORTANCE_HIGH,
            ).apply {
                description = "Scheduled reminders and snooze alerts from Nova AI."
                enableVibration(true)
            }
            nm.createNotificationChannel(ch)
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        NovaHistoryStore.init(context.applicationContext)
        val id = intent.getStringExtra(EXTRA_ID).orEmpty()
        val text = intent.getStringExtra(EXTRA_TEXT).orEmpty().ifBlank { "Nova Reminder" }
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val notifId = id.hashCode()

        when (intent.action) {
            ACTION_DONE -> {
                if (id.isNotEmpty()) NovaHistoryStore.markReminderDone(id)
                nm.cancel(notifId)
            }
            ACTION_SNOOZE -> {
                nm.cancel(notifId)
                if (id.isNotEmpty()) {
                    ReminderScheduler.schedule(
                        context = context.applicationContext,
                        reminderId = id,
                        text = text,
                        triggerAtMs = System.currentTimeMillis() + 10 * 60_000L,
                    )
                }
            }
            else -> {
                ensureChannel(context)
                val openPi = PendingIntent.getActivity(
                    context,
                    notifId,
                    Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
                val donePi = PendingIntent.getBroadcast(
                    context,
                    notifId + 1,
                    Intent(context, ReminderReceiver::class.java).apply {
                        action = ACTION_DONE
                        putExtra(EXTRA_ID, id)
                    },
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
                val snoozePi = PendingIntent.getBroadcast(
                    context,
                    notifId + 2,
                    Intent(context, ReminderReceiver::class.java).apply {
                        action = ACTION_SNOOZE
                        putExtra(EXTRA_ID, id)
                        putExtra(EXTRA_TEXT, text)
                    },
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )

                val notif = NotificationCompat.Builder(context, CHANNEL_ID)
                    .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                    .setContentTitle("Nova Reminder")
                    .setContentText(text)
                    .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                    .setPriority(NotificationCompat.PRIORITY_HIGH)
                    .setAutoCancel(true)
                    .setContentIntent(openPi)
                    .addAction(0, "Mark Done", donePi)
                    .addAction(0, "Snooze 10m", snoozePi)
                    .build()

                nm.notify(notifId, notif)
            }
        }
    }
}
