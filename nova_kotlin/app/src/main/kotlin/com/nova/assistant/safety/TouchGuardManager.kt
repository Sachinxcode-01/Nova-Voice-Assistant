package com.nova.assistant.safety

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.AudioManager
import android.media.ToneGenerator
import android.speech.tts.TextToSpeech
import android.util.Log
import androidx.core.app.NotificationCompat
import com.nova.assistant.MainActivity
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.data.SpeakerIdentity
import com.nova.assistant.service.NovaAccessibilityService
import com.nova.assistant.verification.OwnerFaceDetector
import com.nova.assistant.verification.SilentCameraVerifier
import com.nova.assistant.voice.NovaVoiceRuntime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

enum class TouchGuardCommand { ON, OFF, STATUS }

data class TouchGuardIncident(
    val id: String = UUID.randomUUID().toString(),
    val tsMs: Long = System.currentTimeMillis(),
    val appPackage: String = "",
    val source: String = "touch",
    val confidencePct: Int = 0,
    val photoPath: String = "",
    val ownerMatched: Boolean = false,
    val note: String = "",
) {
    fun toJson(): JSONObject = JSONObject()
        .put("id", id)
        .put("tsMs", tsMs)
        .put("appPackage", appPackage)
        .put("source", source)
        .put("confidencePct", confidencePct)
        .put("photoPath", photoPath)
        .put("ownerMatched", ownerMatched)
        .put("note", note)

    companion object {
        fun fromJson(obj: JSONObject): TouchGuardIncident = TouchGuardIncident(
            id = obj.optString("id", UUID.randomUUID().toString()),
            tsMs = obj.optLong("tsMs", 0L),
            appPackage = obj.optString("appPackage"),
            source = obj.optString("source", "touch"),
            confidencePct = obj.optInt("confidencePct", 0),
            photoPath = obj.optString("photoPath"),
            ownerMatched = obj.optBoolean("ownerMatched", false),
            note = obj.optString("note"),
        )
    }
}

data class TouchGuardSnapshot(
    val armed: Boolean = false,
    val lastStatus: String = "Standby",
    val lastCheckedAtMs: Long = 0L,
    val intruderCount: Int = 0,
    val incidents: List<TouchGuardIncident> = emptyList(),
)

/**
 * Advanced owner-protection Touch Guard:
 * - Arm via voice ("nova touch on karo", "touch guard on", etc.) or Settings card.
 * - On any touch/interaction or screen wake across apps (via AccessibilityService / screen receiver),
 *   respects cooldown and captures a front-camera frame using SilentCameraVerifier.
 * - Compares against enrolled Owner Face; if another person is using the phone, saves a local
 *   evidence snapshot (allowBackup=false), raises a high-priority alert notification with thumbnail,
 *   optionally speaks a warning, and optionally locks the screen.
 */
object TouchGuardManager {
    private const val DIR_NAME = "owner_verification"
    private const val LOG_FILE = "touch_guard_log.json"
    private const val CHANNEL_ID = "nova_touch_guard_alerts"
    private const val MAX_INCIDENTS = 25

    const val ACTION_DISARM = "com.nova.assistant.TOUCH_GUARD_DISARM"
    const val ACTION_DISMISS = "com.nova.assistant.TOUCH_GUARD_DISMISS"
    const val EXTRA_NOTIF_ID = "notif_id"

    private val lock = Any()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val captureInFlight = AtomicBoolean(false)
    private val lastTriggerMs = AtomicLong(0L)
    private var baseDir: File? = null
    private var appContext: Context? = null
    private var tts: TextToSpeech? = null
    @Volatile private var initialized = false

    private val _snapshot = MutableStateFlow(TouchGuardSnapshot())
    val snapshot: StateFlow<TouchGuardSnapshot> = _snapshot.asStateFlow()

    /** Pure-Kotlin multilingual parser for Touch Guard voice/offline commands. */
    fun parseCommand(raw: String): TouchGuardCommand? {
        val low = raw.trim().lowercase().replace(Regex("\\s+"), " ")
        if (low.isEmpty()) return null

        val isTouchGuardTopic = low.contains("touch guard") ||
            low.contains("touch lock") ||
            low.contains("intruder guard") ||
            low.contains("nova touch") ||
            low.contains("touch protection") ||
            low.contains("टच गार्ड") ||
            low.contains("नोवा टच") ||
            low.contains("ಟಚ್ ಗಾರ್ಡ್")
        if (!isTouchGuardTopic) return null

        val statusHit = low.contains("status") || low.contains("check") || low.contains("active") || low.contains("is ")
        val offHit = low.contains(" off") || low.endsWith("off") || low.contains("band") ||
            low.contains("disable") || low.contains("stop") || low.contains("deactivate") ||
            low.contains("बंद") || low.contains("ऑफ") || low.contains("ಆಫ್") || low.contains("ನಿಲ್ಲಿಸು")
        val onHit = low.contains(" on") || low.endsWith("on") || low.contains("chalu") ||
            low.contains("enable") || low.contains("start") || low.contains("activate") ||
            low.contains("karo") || low.contains("चालू") || low.contains("ऑन") ||
            low.contains("ಆನ್") || low.contains("ಚಾಲೂ")

        return when {
            offHit -> TouchGuardCommand.OFF
            onHit -> TouchGuardCommand.ON
            statusHit -> TouchGuardCommand.STATUS
            else -> null
        }
    }

    fun shouldTriggerCheck(
        armed: Boolean,
        nowMs: Long,
        lastMs: Long,
        cooldownSec: Int,
    ): Boolean {
        if (!armed) return false
        val cdMs = cooldownSec.coerceIn(5, 120) * 1000L
        return nowMs - lastMs >= cdMs
    }

    fun init(context: Context) {
        if (initialized) return
        synchronized(lock) {
            if (initialized) return
            appContext = context.applicationContext
            if (baseDir == null) {
                baseDir = File(context.applicationContext.filesDir, DIR_NAME).apply { mkdirs() }
            }
            val cfg = NovaConfigStore(context.applicationContext).settings.value
            val loaded = readFromDisk()
            _snapshot.value = loaded.copy(armed = cfg.touchGuardEnabled)
            ensureChannel(context.applicationContext)
            initialized = true
        }
    }

    fun arm(context: Context): String {
        init(context)
        NovaVoiceRuntime.ensureInit(context)
        NovaVoiceRuntime.configStore.update { it.copy(touchGuardEnabled = true) }
        lastTriggerMs.set(System.currentTimeMillis() - 8_000L) // Brief grace window so arming owner isn't snapped immediately
        mutate {
            it.copy(
                armed = true,
                lastStatus = "Armed — watching for non-owner touches",
            )
        }
        NovaVoiceRuntime.ensureBackgroundServiceIfNeeded(context)
        return "Touch Guard ON ho gaya. Agar koi aur phone use karega to photo save hogi aur alert milega."
    }

    fun disarm(context: Context, bypassOwnerCheck: Boolean = false): Pair<Boolean, String> {
        init(context)
        NovaVoiceRuntime.ensureInit(context)
        val cfg = NovaVoiceRuntime.configStore.settings.value
        val ownerSnap = OwnerVerificationStore.snapshot.value
        if (!bypassOwnerCheck && cfg.touchGuardRequireOwnerToDisarm && ownerSnap.ownerProfile?.hasFace == true) {
            val st = ownerSnap.state
            val recentOwner = st.identity == SpeakerIdentity.OWNER &&
                (System.currentTimeMillis() - st.verifiedAtMs) < 120_000L
            if (!recentOwner) {
                onInteraction(context, source = "disarm_attempt", activePkg = context.packageName, forceCapture = true)
                return false to "Owner verification required to turn off Touch Guard. Verify with Face or PIN in Settings."
            }
        }
        NovaVoiceRuntime.configStore.update { it.copy(touchGuardEnabled = false) }
        mutate {
            it.copy(
                armed = false,
                lastStatus = "Disarmed",
            )
        }
        return true to "Touch Guard OFF kar diya."
    }

    fun statusSummary(): String {
        val s = _snapshot.value
        return "Touch Guard is ${if (s.armed) "ARMED" else "OFF"}. Intruders logged: ${s.intruderCount}. Status: ${s.lastStatus}."
    }

    fun onInteraction(
        context: Context,
        source: String,
        activePkg: String,
        forceCapture: Boolean = false,
    ): Boolean {
        val ctx = context.applicationContext
        init(ctx)
        NovaVoiceRuntime.ensureInit(ctx)
        val cfg = NovaVoiceRuntime.configStore.settings.value
        if (!forceCapture && !cfg.touchGuardEnabled) return false
        // Avoid snapping the owner while configuring Nova itself unless explicitly testing/forced.
        if (!forceCapture && activePkg == ctx.packageName && source != Intent.ACTION_USER_PRESENT) return false

        val now = System.currentTimeMillis()
        if (!forceCapture && !shouldTriggerCheck(cfg.touchGuardEnabled, now, lastTriggerMs.get(), cfg.touchGuardCooldownSec)) {
            return false
        }
        if (!captureInFlight.compareAndSet(false, true)) return false
        lastTriggerMs.set(now)

        scope.launch {
            try {
                val res = SilentCameraVerifier.captureFrontFrame(ctx, force = true)
                val bmp = res.getOrNull()
                if (bmp == null) {
                    val reason = res.exceptionOrNull()?.message ?: "Camera unavailable"
                    mutate { it.copy(lastStatus = "Capture skipped: $reason", lastCheckedAtMs = now) }
                    return@launch
                }
                try {
                    processCapturedFrame(ctx, bmp, source, activePkg, cfg.touchGuardSpeakWarning, cfg.touchGuardLockOnIntruder)
                } finally {
                    bmp.recycle()
                }
            } finally {
                captureInFlight.set(false)
            }
        }
        return true
    }

    private fun processCapturedFrame(
        ctx: Context,
        bmp: Bitmap,
        source: String,
        activePkg: String,
        speakWarning: Boolean,
        lockOnIntruder: Boolean,
    ) {
        val now = System.currentTimeMillis()
        val hasOwnerFace = OwnerVerificationStore.snapshot.value.ownerProfile?.hasFace == true
        val dir = synchronized(lock) { baseDir } ?: File(ctx.filesDir, DIR_NAME).apply { mkdirs() }

        if (hasOwnerFace) {
            val st = OwnerVerificationStore.verifyFace(bmp, method = "touch_guard", checkLiveness = false)
            if (st.identity == SpeakerIdentity.OWNER) {
                mutate {
                    it.copy(
                        lastStatus = "Owner verified (${st.confidencePct}%)",
                        lastCheckedAtMs = now,
                    )
                }
                return
            }
            val savedPath = runCatching {
                OwnerFaceDetector.saveThumbnail(bmp, File(dir, "touch_guard_$now.jpg"))
            }.getOrDefault("")
            val incident = TouchGuardIncident(
                tsMs = now,
                appPackage = activePkg.ifBlank { "Lock/Screen" },
                source = source,
                confidencePct = st.confidencePct,
                photoPath = savedPath,
                ownerMatched = false,
                note = "Non-owner detected (${st.confidencePct}% match)",
            )
            recordIncident(incident)
            postIntruderNotification(ctx, incident, bmp)
            if (speakWarning) speakAlert(ctx, "Warning. Unauthorized touch detected. Photo saved.")
            if (lockOnIntruder) NovaAccessibilityService.instance?.runGlobalAction("LOCK_SCREEN")
        } else {
            // No owner photo enrolled yet: still record snapshot so user sees Touch Guard working.
            val savedPath = runCatching {
                OwnerFaceDetector.saveThumbnail(bmp, File(dir, "touch_guard_$now.jpg"))
            }.getOrDefault("")
            val incident = TouchGuardIncident(
                tsMs = now,
                appPackage = activePkg.ifBlank { "Lock/Screen" },
                source = source,
                confidencePct = 0,
                photoPath = savedPath,
                ownerMatched = false,
                note = "Enroll Owner Photo for face matching",
            )
            recordIncident(incident)
            postIntruderNotification(ctx, incident, bmp)
        }
    }

    private fun recordIncident(incident: TouchGuardIncident) = synchronized(lock) {
        val current = _snapshot.value
        val combined = listOf(incident) + current.incidents
        val kept = combined.take(MAX_INCIDENTS)
        val dropped = combined.drop(MAX_INCIDENTS)
        dropped.forEach { old ->
            if (old.photoPath.isNotBlank()) runCatching { File(old.photoPath).delete() }
        }
        val next = current.copy(
            lastStatus = incident.note,
            lastCheckedAtMs = incident.tsMs,
            intruderCount = current.intruderCount + 1,
            incidents = kept,
        )
        _snapshot.value = next
        writeToDisk(next)
    }

    fun clearAllIncidents() = synchronized(lock) {
        _snapshot.value.incidents.forEach { old ->
            if (old.photoPath.isNotBlank()) runCatching { File(old.photoPath).delete() }
        }
        val next = _snapshot.value.copy(intruderCount = 0, incidents = emptyList(), lastStatus = if (_snapshot.value.armed) "Armed — log cleared" else "Standby")
        _snapshot.value = next
        writeToDisk(next)
    }

    fun loadIncidentPhoto(path: String): Bitmap? =
        if (path.isBlank()) null else runCatching { BitmapFactory.decodeFile(path) }.getOrNull()

    private fun ensureChannel(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val ch = NotificationChannel(
            CHANNEL_ID,
            "Touch Guard Intruder Alerts",
            NotificationManager.IMPORTANCE_HIGH,
        ).apply {
            description = "Alerts when someone other than the owner touches your phone while Touch Guard is armed."
        }
        nm.createNotificationChannel(ch)
    }

    private fun postIntruderNotification(ctx: Context, incident: TouchGuardIncident, bmp: Bitmap) {
        try {
            ensureChannel(ctx)
            val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
            val notifId = (incident.tsMs % 100_000).toInt() + 5000
            val openIntent = PendingIntent.getActivity(
                ctx,
                notifId,
                Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val disarmIntent = PendingIntent.getBroadcast(
                ctx,
                notifId + 1,
                Intent(ctx, TouchGuardActionReceiver::class.java).apply {
                    action = ACTION_DISARM
                    putExtra(EXTRA_NOTIF_ID, notifId)
                },
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val dismissIntent = PendingIntent.getBroadcast(
                ctx,
                notifId + 2,
                Intent(ctx, TouchGuardActionReceiver::class.java).apply {
                    action = ACTION_DISMISS
                    putExtra(EXTRA_NOTIF_ID, notifId)
                },
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val appLabel = incident.appPackage.substringAfterLast('.').ifBlank { "Phone" }
            val notif = NotificationCompat.Builder(ctx, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_lock_idle_lock)
                .setContentTitle("Touch Guard Alert — Unknown User")
                .setContentText("${incident.note} • $appLabel")
                .setLargeIcon(bmp)
                .setStyle(NotificationCompat.BigPictureStyle().bigPicture(bmp).bigLargeIcon(null as Bitmap?))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(openIntent)
                .addAction(0, "Dismiss", dismissIntent)
                .addAction(0, "Disarm", disarmIntent)
                .build()
            nm.notify(notifId, notif)
        } catch (e: Exception) {
            Log.w("TouchGuardManager", "Failed to post alert notification", e)
        }
    }

    private fun speakAlert(ctx: Context, message: String) {
        try {
            val tg = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 65)
            tg.startTone(ToneGenerator.TONE_SUP_ERROR, 260)
        } catch (_: Exception) {
        }
        try {
            if (tts == null) {
                tts = TextToSpeech(ctx) { status ->
                    if (status == TextToSpeech.SUCCESS) {
                        tts?.language = Locale("en", "IN")
                        tts?.speak(message, TextToSpeech.QUEUE_FLUSH, null, "tg_alert")
                    }
                }
            } else {
                tts?.speak(message, TextToSpeech.QUEUE_FLUSH, null, "tg_alert")
            }
        } catch (_: Exception) {
        }
    }

    private fun mutate(transform: (TouchGuardSnapshot) -> TouchGuardSnapshot) = synchronized(lock) {
        val next = transform(_snapshot.value)
        _snapshot.value = next
        writeToDisk(next)
    }

    private fun writeToDisk(s: TouchGuardSnapshot) {
        val dir = baseDir ?: return
        try {
            val arr = JSONArray()
            s.incidents.forEach { arr.put(it.toJson()) }
            val root = JSONObject()
                .put("intruderCount", s.intruderCount)
                .put("lastStatus", s.lastStatus)
                .put("lastCheckedAtMs", s.lastCheckedAtMs)
                .put("incidents", arr)
            val file = File(dir, LOG_FILE)
            val tmp = File(dir, "$LOG_FILE.tmp")
            tmp.writeText(root.toString(), Charsets.UTF_8)
            tmp.renameTo(file)
        } catch (e: Exception) {
            Log.w("TouchGuardManager", "Failed saving Touch Guard log", e)
        }
    }

    private fun readFromDisk(): TouchGuardSnapshot {
        val dir = baseDir ?: return TouchGuardSnapshot()
        val file = File(dir, LOG_FILE)
        if (!file.exists()) return TouchGuardSnapshot()
        return try {
            val root = JSONObject(file.readText(Charsets.UTF_8))
            val list = mutableListOf<TouchGuardIncident>()
            root.optJSONArray("incidents")?.let { arr ->
                for (i in 0 until arr.length()) {
                    arr.optJSONObject(i)?.let { list.add(TouchGuardIncident.fromJson(it)) }
                }
            }
            TouchGuardSnapshot(
                intruderCount = root.optInt("intruderCount", list.size),
                lastStatus = root.optString("lastStatus", "Standby"),
                lastCheckedAtMs = root.optLong("lastCheckedAtMs", 0L),
                incidents = list,
            )
        } catch (_: Exception) {
            TouchGuardSnapshot()
        }
    }
}

class TouchGuardActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val notifId = intent.getIntExtra(TouchGuardManager.EXTRA_NOTIF_ID, -1)
        val nm = context.getSystemService(NotificationManager::class.java)
        if (notifId > 0) nm?.cancel(notifId)
        when (intent.action) {
            TouchGuardManager.ACTION_DISARM -> {
                TouchGuardManager.disarm(context, bypassOwnerCheck = true)
            }
        }
    }
}
