package com.nova.assistant.cricket

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import com.nova.assistant.MainActivity
import com.nova.assistant.notifications.NovaSmartReader
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONObject

/**
 * Periodically polls ESPNcricinfo RSS in the background when Live Score Alerts
 * are enabled and notifies only when a score/result actually changes.
 */
class CricketAlertReceiver : BroadcastReceiver() {
    companion object {
        const val ACTION_CHECK = "com.nova.assistant.CRICKET_ALERT_CHECK"
        const val CHANNEL_ID = "nova_cricket_alerts"
        private const val PREFS = "nova_cricket_prefs"
        private const val KEY_ENABLED = "alerts_enabled"
        private const val KEY_TEAM = "fav_team"
        private const val KEY_SPEAK = "speak_alerts"
        private const val KEY_SNAPSHOT = "last_snapshot_json"
        private const val POLL_INTERVAL_MS = 120_000L // 2 minutes
        private const val REQ_CODE = 3401

        fun isEnabled(context: Context): Boolean =
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY_ENABLED, false)

        fun getFavoriteTeam(context: Context): String =
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY_TEAM, "All") ?: "All"

        fun setFavoriteTeam(context: Context, team: String) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putString(KEY_TEAM, team.ifBlank { "All" })
                .apply()
        }

        fun setSpeakAlerts(context: Context, speak: Boolean) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putBoolean(KEY_SPEAK, speak)
                .apply()
        }

        fun isSpeakAlertsEnabled(context: Context): Boolean =
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY_SPEAK, false)

        fun setAlertsEnabled(context: Context, enabled: Boolean) {
            val appCtx = context.applicationContext
            appCtx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putBoolean(KEY_ENABLED, enabled)
                .apply()
            if (enabled) {
                scheduleNext(appCtx, delayMs = 20_000L)
            } else {
                cancel(appCtx)
            }
        }

        private fun scheduleNext(context: Context, delayMs: Long = POLL_INTERVAL_MS) {
            val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            val pi = PendingIntent.getBroadcast(
                context,
                REQ_CODE,
                Intent(context, CricketAlertReceiver::class.java).apply { action = ACTION_CHECK },
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            try {
                am.setAndAllowWhileIdle(
                    AlarmManager.RTC_WAKEUP,
                    System.currentTimeMillis() + delayMs,
                    pi,
                )
            } catch (_: Exception) {
            }
        }

        private fun cancel(context: Context) {
            val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            val pi = PendingIntent.getBroadcast(
                context,
                REQ_CODE,
                Intent(context, CricketAlertReceiver::class.java).apply { action = ACTION_CHECK },
                PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
            ) ?: return
            am.cancel(pi)
            pi.cancel()
        }

        private fun ensureChannel(context: Context) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, "Cricket Live Updates", NotificationManager.IMPORTANCE_HIGH).apply {
                    description = "Alerts when followed live cricket scores or results change."
                    enableVibration(true)
                },
            )
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION_CHECK) return
        val appCtx = context.applicationContext
        if (!isEnabled(appCtx)) return

        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val favTeam = getFavoriteTeam(appCtx)
                val feed = CricketUpdatesEngine.fetchAll(favTeam)
                val filtered = CricketUpdatesEngine.filterMatches(feed.matches, favTeam)
                val prefs = appCtx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                val prevMap = parseSnapshot(prefs.getString(KEY_SNAPSHOT, "{}").orEmpty())
                val changes = CricketUpdatesEngine.detectScoreChanges(prevMap, filtered)

                if (changes.isNotEmpty()) {
                    ensureChannel(appCtx)
                    val nm = appCtx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                    val openPi = PendingIntent.getActivity(
                        appCtx,
                        REQ_CODE + 1,
                        Intent(appCtx, MainActivity::class.java).apply {
                            addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                            putExtra(MainActivity.EXTRA_OPEN_CRICKET, true)
                        },
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                    )
                    val summary = changes.take(3).joinToString("\n") { "[${it.status.label}] ${it.title}" }
                    val notif = NotificationCompat.Builder(appCtx, CHANNEL_ID)
                        .setSmallIcon(android.R.drawable.ic_popup_sync)
                        .setContentTitle("Cricket Score Update")
                        .setContentText(changes.first().title)
                        .setStyle(NotificationCompat.BigTextStyle().bigText(summary))
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                        .setContentIntent(openPi)
                        .build()
                    nm.notify(REQ_CODE + 10, notif)

                    if (isSpeakAlertsEnabled(appCtx)) {
                        NovaSmartReader.speakAnnouncement(appCtx, "Cricket update: ${changes.first().title}")
                    }
                }

                // Persist latest titles so we only alert on actual score/result changes.
                val nextObj = JSONObject()
                filtered.forEach { nextObj.put(it.id, it.title) }
                prefs.edit().putString(KEY_SNAPSHOT, nextObj.toString()).apply()
            } finally {
                if (isEnabled(appCtx)) scheduleNext(appCtx)
                pending.finish()
            }
        }
    }

    private fun parseSnapshot(raw: String): Map<String, String> = try {
        val obj = JSONObject(raw)
        buildMap {
            val keys = obj.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                put(k, obj.optString(k))
            }
        }
    } catch (_: Exception) {
        emptyMap()
    }
}
