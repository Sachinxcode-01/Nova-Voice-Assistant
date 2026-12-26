package com.nova.assistant.safety

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * Foreground location service for Help Nova:
 * - Acquires a real high-accuracy live GPS/Fused fix (no 10s broadcast timeout)
 * - Sends the initial SOS SMS, optional siren, and optional callback
 * - Optionally sends 5 live follow-up SMS updates every 2 minutes (10 min total)
 */
class HelpNovaSosService : Service() {
    companion object {
        private const val TAG = "HelpMax"
        private const val CHANNEL_ID = "nova_help_max_sos"
        private const val NOTIF_ID = 2401
        private const val LIVE_UPDATES_COUNT = 5
        private const val LIVE_INTERVAL_MS = 120_000L

        const val ACTION_TRIGGER = "com.nova.assistant.HELP_NOVA_TRIGGER"
        const val ACTION_STOP_TRACK = "com.nova.assistant.HELP_NOVA_STOP_TRACK"
        private const val EXTRA_SENDER = "sender"

        private val _isTracking = MutableStateFlow(false)
        val isTracking: StateFlow<Boolean> = _isTracking.asStateFlow()

        fun startSos(context: Context, sender: String): Boolean {
            val intent = Intent(context, HelpNovaSosService::class.java).apply {
                action = ACTION_TRIGGER
                putExtra(EXTRA_SENDER, sender)
            }
            return try {
                ContextCompat.startForegroundService(context, intent)
                true
            } catch (e: Exception) {
                Log.w(TAG, "Foreground SOS start failed: ${e.message}")
                false
            }
        }

        fun stopTracking(context: Context) {
            runCatching {
                context.startService(
                    Intent(context, HelpNovaSosService::class.java).apply { action = ACTION_STOP_TRACK },
                )
            }
        }
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var activeJob: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP_TRACK) {
            Log.i(TAG, "Live tracking stopped by user")
            activeJob?.cancel()
            _isTracking.value = false
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }

        val sender = intent?.getStringExtra(EXTRA_SENDER)?.trim().orEmpty()
        if (sender.isEmpty()) {
            stopSelf()
            return START_NOT_STICKY
        }

        val cfg = HelpMaxManager.readConfig(this)
        if (!cfg.enabled || !HelpMaxManager.isSenderTrusted(sender, cfg.trustedNumbersRaw)) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (!HelpMaxManager.shouldProcessNow(sender)) {
            Log.i(TAG, "Ignored duplicate trigger within cooldown")
            stopSelf()
            return START_NOT_STICKY
        }

        ensureChannel()
        val notif = buildNotification(sender, "Acquiring live GPS location...", sirenActive = false, tracking = cfg.liveTrackEnabled)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
            } else {
                startForeground(NOTIF_ID, notif)
            }
        } catch (e: Exception) {
            Log.w(TAG, "startForeground failed: ${e.message}")
            stopSelf()
            return START_NOT_STICKY
        }

        activeJob?.cancel()
        activeJob = scope.launch {
            try {
                // Step 1: Immediate accurate live fix (up to 10s, exits early once <=25m).
                val (report, battery, location) = HelpMaxManager.buildSosReport(this@HelpNovaSosService, cfg.triggerPhrase, timeoutMs = 10_000L)
                val smsSent = HelpMaxManager.sendSmsReply(this@HelpNovaSosService, sender, report)
                val sirenStarted = if (cfg.sirenEnabled) HelpMaxManager.startSiren(this@HelpNovaSosService) else false
                val calledBack = if (cfg.autoCallBack) HelpMaxManager.callBackSender(this@HelpNovaSosService, sender) else false

                val statusLine = buildList {
                    add(if (smsSent) "SMS sent" else "SMS failed")
                    if (calledBack) add("Calling back")
                    if (sirenStarted) add("Alarm ringing")
                    if (cfg.liveTrackEnabled) add("Live track ON")
                    add("Battery ${battery.percent}%")
                }.joinToString(" • ")

                updateNotification(
                    sender = sender,
                    text = statusLine + (location?.let { "\n${it.mapsUrl}" }.orEmpty()),
                    sirenActive = sirenStarted,
                    tracking = cfg.liveTrackEnabled,
                )

                // Step 2: Optional ongoing live SMS updates every 2 min for 10 min.
                if (cfg.liveTrackEnabled && smsSent) {
                    _isTracking.value = true
                    for (idx in 1..LIVE_UPDATES_COUNT) {
                        delay(LIVE_INTERVAL_MS)
                        val liveCfg = HelpMaxManager.readConfig(this@HelpNovaSosService)
                        if (!liveCfg.enabled || !liveCfg.liveTrackEnabled) break
                        val (liveReport, liveBat, liveLoc) = HelpMaxManager.buildSosReport(
                            context = this@HelpNovaSosService,
                            triggerPhrase = liveCfg.triggerPhrase,
                            timeoutMs = 10_000L,
                            headerOverride = "${liveCfg.triggerPhrase.trim().uppercase()} LIVE UPDATE ($idx/$LIVE_UPDATES_COUNT)",
                        )
                        HelpMaxManager.sendSmsReply(this@HelpNovaSosService, sender, liveReport)
                        updateNotification(
                            sender = sender,
                            text = "Live update $idx/$LIVE_UPDATES_COUNT sent • Battery ${liveBat.percent}%" +
                                (liveLoc?.let { "\n${it.mapsUrl}" }.orEmpty()),
                            sirenActive = false,
                            tracking = idx < LIVE_UPDATES_COUNT,
                        )
                    }
                }
            } finally {
                _isTracking.value = false
                stopForeground(STOP_FOREGROUND_DETACH)
                stopSelf()
            }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        _isTracking.value = false
        activeJob?.cancel()
        scope.cancel()
        super.onDestroy()
    }

    private fun ensureChannel() {
        val nm = getSystemService(NotificationManager::class.java) ?: return
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "Help Nova SOS Alerts", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Alerts when someone sends your lost-phone Help Nova trigger SMS."
            },
        )
    }

    private fun updateNotification(sender: String, text: String, sirenActive: Boolean, tracking: Boolean) {
        val nm = getSystemService(NotificationManager::class.java) ?: return
        nm.notify(NOTIF_ID, buildNotification(sender, text, sirenActive, tracking))
    }

    private fun buildNotification(sender: String, text: String, sirenActive: Boolean, tracking: Boolean) =
        run {
            val target = HelpMaxManager.normalizePhone(sender)
            val callIntent = Intent(
                if (HelpMaxManager.permissionStatus(this).callPhone) Intent.ACTION_CALL else Intent.ACTION_DIAL,
                Uri.parse("tel:$target"),
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            val callPending = PendingIntent.getActivity(
                this,
                NOTIF_ID + 1,
                callIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )

            val builder = NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setContentTitle("Help Nova triggered by $sender")
                .setContentText(text.substringBefore('\n'))
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setOngoing(tracking)
                .setContentIntent(callPending)
                .addAction(0, "Call Back", callPending)

            if (sirenActive) {
                val stopSiren = PendingIntent.getBroadcast(
                    this,
                    NOTIF_ID + 2,
                    Intent(this, HelpNovaStopSirenReceiver::class.java),
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
                builder.addAction(0, "Stop Alarm", stopSiren)
            }
            if (tracking) {
                val stopTrack = PendingIntent.getService(
                    this,
                    NOTIF_ID + 3,
                    Intent(this, HelpNovaSosService::class.java).apply { action = ACTION_STOP_TRACK },
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
                builder.addAction(0, "Stop Live Track", stopTrack)
            }
            builder.build()
        }
}
