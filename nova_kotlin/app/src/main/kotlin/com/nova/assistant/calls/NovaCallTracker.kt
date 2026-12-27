package com.nova.assistant.calls

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.provider.ContactsContract
import android.telecom.TelecomManager
import android.telephony.SmsManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.RemoteInput
import androidx.core.content.ContextCompat
import com.nova.assistant.MainActivity
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.notifications.NovaSmartReader
import com.nova.assistant.service.NovaAccessibilityService
import com.nova.assistant.service.NovaNotificationService
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

data class CallInfo(
    val callerName: String,
    val callerNumber: String,
    val timestampMs: Long = System.currentTimeMillis(),
    val source: String = "phone", // phone | whatsapp
    val notificationKey: String? = null,
) {
    val displayLabel: String
        get() = callerName.ifBlank { callerNumber.ifBlank { "Unknown caller" } }
}

data class InCallState(
    val active: Boolean = false,
    val call: CallInfo? = null,
    val speakerOn: Boolean = false,
    val muted: Boolean = false,
    val recording: Boolean = false,
)

enum class CallPhase { IDLE, RINGING, OFFHOOK }

enum class CallNotificationKind { INCOMING, ONGOING, OUTGOING, MISSED, IGNORE }

sealed class CallTransitionEvent {
    data class Incoming(val number: String) : CallTransitionEvent()
    data object Answered : CallTransitionEvent()
    data class Missed(val number: String) : CallTransitionEvent()
    data object Ended : CallTransitionEvent()
    data object None : CallTransitionEvent()
}

/**
 * Tracks incoming, active/outgoing, and missed calls (via Telephony broadcasts +
 * strictly filtered call notifications):
 * - Pick / Reject / Reject+Msg ONLY appear for real INCOMING calls (never outgoing/ongoing).
 * - Active call controls (Speaker, Mute, Record, Dialpad, DTMF digits, End) appear once connected.
 */
object NovaCallTracker {
    const val CHANNEL_INCOMING = "nova_incoming_calls"
    const val CHANNEL_ACTIVE = "nova_active_calls"
    const val CHANNEL_MISSED = "nova_missed_calls"
    const val NOTIF_ID_INCOMING = 2101
    const val NOTIF_ID_ACTIVE = 2102
    const val KEY_REPLY_TEXT = "nova_call_reply_text"

    private const val CALL_TYPE_INCOMING = 1
    private const val CALL_TYPE_ONGOING = 2

    private val _incomingCall = MutableStateFlow<CallInfo?>(null)
    val incomingCall: StateFlow<CallInfo?> = _incomingCall.asStateFlow()

    private val _inCallState = MutableStateFlow(InCallState())
    val inCallState: StateFlow<InCallState> = _inCallState.asStateFlow()

    private val _lastMissedCall = MutableStateFlow<CallInfo?>(null)
    val lastMissedCall: StateFlow<CallInfo?> = _lastMissedCall.asStateFlow()

    @Volatile
    private var lastPhase: CallPhase = CallPhase.IDLE
    @Volatile
    private var activeNumber: String = ""
    @Volatile
    private var lastAnnouncedKey: String = ""
    @Volatile
    private var lastAnnouncedAtMs: Long = 0L
    @Volatile
    private var lastMissedKey: String = ""
    @Volatile
    private var lastMissedAtMs: Long = 0L

    private val callTimerRegex = Regex("""^\d{1,2}:\d{2}(:\d{2})?$""")
    private val outgoingKeywords = listOf(
        "dialing", "dialling", "calling", "outgoing", "outgoing call", "calling...",
        "ringing...", "connecting",
    )
    private val ongoingKeywords = listOf(
        "ongoing", "ongoing call", "ongoing voice call", "ongoing video call",
        "call in progress", "return to call", "tap to return", "active call",
        "on hold", "connected",
    )
    private val incomingKeywords = listOf(
        "incoming call", "incoming voice call", "incoming video call", "is calling",
    )
    private val answerActionKeywords = listOf("answer", "accept", "pick up", "pickup")
    private val ongoingActionKeywords = listOf("hang up", "hangup", "end call", "mute", "speaker", "disconnect")

    /** Pure state-machine transition helper (unit tested). */
    internal fun classifyTransition(
        prevPhase: CallPhase,
        newPhase: CallPhase,
        incomingNumber: String,
        activeNumberSoFar: String,
    ): CallTransitionEvent {
        val number = incomingNumber.ifBlank { activeNumberSoFar }
        return when {
            newPhase == CallPhase.RINGING && prevPhase != CallPhase.RINGING ->
                CallTransitionEvent.Incoming(number)
            newPhase == CallPhase.OFFHOOK && prevPhase != CallPhase.OFFHOOK ->
                CallTransitionEvent.Answered
            newPhase == CallPhase.IDLE && prevPhase == CallPhase.RINGING ->
                CallTransitionEvent.Missed(number)
            newPhase == CallPhase.IDLE && prevPhase == CallPhase.OFFHOOK ->
                CallTransitionEvent.Ended
            else -> CallTransitionEvent.None
        }
    }

    /**
     * Strictly distinguishes real INCOMING calls from OUTGOING/ONGOING/MISSED notifications.
     * Android uses Notification.CATEGORY_CALL for outgoing callbacks too, so we never rely on category alone.
     */
    internal fun classifyCallNotification(
        category: String?,
        title: String,
        text: String,
        callTypeExtra: Int? = null,
        actionLabels: List<String> = emptyList(),
        isPhoneRinging: Boolean = false,
    ): CallNotificationKind {
        val tLow = title.trim().lowercase()
        val xLow = text.trim().lowercase()
        val combined = "$tLow $xLow"

        if (category == Notification.CATEGORY_MISSED_CALL ||
            tLow.contains("missed call") ||
            xLow.contains("missed voice call") ||
            xLow.contains("missed video call") ||
            xLow.contains("missed call")
        ) {
            return CallNotificationKind.MISSED
        }

        val actionsLow = actionLabels.map { it.trim().lowercase() }.filter { it.isNotEmpty() }
        val hasAnswerAction = actionsLow.any { label -> answerActionKeywords.any { kw -> label.contains(kw) } }
        val hasOngoingAction = actionsLow.any { label -> ongoingActionKeywords.any { kw -> label.contains(kw) } }

        // Check outgoing/ongoing markers first so outgoing callbacks never trigger Pick/Reject.
        if (callTypeExtra == CALL_TYPE_ONGOING) return CallNotificationKind.ONGOING
        if (callTimerRegex.matches(text.trim())) return CallNotificationKind.ONGOING
        if (!hasAnswerAction) {
            if (outgoingKeywords.any { combined.contains(it) }) return CallNotificationKind.OUTGOING
            if (ongoingKeywords.any { combined.contains(it) }) return CallNotificationKind.ONGOING
            if (hasOngoingAction) return CallNotificationKind.ONGOING
        }

        // Accept as INCOMING only when explicitly confirmed.
        if (callTypeExtra == CALL_TYPE_INCOMING) return CallNotificationKind.INCOMING
        if (incomingKeywords.any { combined.contains(it) }) return CallNotificationKind.INCOMING
        if (hasAnswerAction) return CallNotificationKind.INCOMING
        if (category == Notification.CATEGORY_CALL && isPhoneRinging) return CallNotificationKind.INCOMING

        return CallNotificationKind.IGNORE
    }

    internal fun cleanPhoneNumber(raw: String): String =
        raw.trim().replace(Regex("[^+0-9]"), "")

    internal fun formatIncomingAnnouncement(label: String): String =
        "Incoming call from $label. Do you want to pick up, reject, or reply with a message?"

    internal fun formatMissedAnnouncement(label: String): String =
        "Missed call from $label. You can call back, reply with a message, or snooze a reminder."

    fun onPhoneStateChanged(context: Context, stateStr: String?, rawNumber: String?) {
        val newPhase = when (stateStr) {
            "RINGING" -> CallPhase.RINGING
            "OFFHOOK" -> CallPhase.OFFHOOK
            "IDLE" -> CallPhase.IDLE
            else -> return
        }
        val incoming = cleanPhoneNumber(rawNumber.orEmpty())
        val event = classifyTransition(lastPhase, newPhase, incoming, activeNumber)
        lastPhase = newPhase
        if (incoming.isNotBlank()) activeNumber = incoming

        when (event) {
            is CallTransitionEvent.Incoming -> {
                val resolvedName = resolveCallerName(context, event.number)
                val info = CallInfo(
                    callerName = resolvedName,
                    callerNumber = event.number,
                    source = "phone",
                )
                handleIncoming(context, info)
            }
            CallTransitionEvent.Answered -> {
                val current = _incomingCall.value ?: CallInfo(
                    callerName = resolveCallerName(context, activeNumber),
                    callerNumber = activeNumber,
                    source = "phone",
                )
                _incomingCall.value = null
                cancelIncomingNotification(context)
                enterActiveCall(context, current)
            }
            is CallTransitionEvent.Missed -> {
                val info = _incomingCall.value ?: CallInfo(
                    callerName = resolveCallerName(context, event.number),
                    callerNumber = event.number,
                    source = "phone",
                )
                _incomingCall.value = null
                cancelIncomingNotification(context)
                exitActiveCall(context)
                activeNumber = ""
                handleMissed(context, info)
            }
            CallTransitionEvent.Ended -> {
                _incomingCall.value = null
                cancelIncomingNotification(context)
                exitActiveCall(context)
                activeNumber = ""
            }
            CallTransitionEvent.None -> Unit
        }
    }

    /** Supplement Telephony state with strictly classified call notifications (supports WhatsApp & missing READ_CALL_LOG). */
    fun onCallNotification(
        context: Context,
        packageName: String,
        category: String?,
        title: String,
        text: String,
        notificationKey: String,
        canReply: Boolean,
        callTypeExtra: Int? = null,
        actionLabels: List<String> = emptyList(),
    ) {
        val kind = classifyCallNotification(
            category = category,
            title = title,
            text = text,
            callTypeExtra = callTypeExtra,
            actionLabels = actionLabels,
            isPhoneRinging = lastPhase == CallPhase.RINGING,
        )
        if (kind == CallNotificationKind.IGNORE) return

        val source = if (packageName.contains("whatsapp")) "whatsapp" else "phone"
        val cleanTitle = title.trim()
        val label = if (
            cleanTitle.equals("Missed call", ignoreCase = true) ||
            cleanTitle.equals("Incoming call", ignoreCase = true) ||
            cleanTitle.equals("Outgoing call", ignoreCase = true) ||
            cleanTitle.equals("Ongoing call", ignoreCase = true)
        ) {
            text.trim().ifBlank { cleanTitle }
        } else {
            cleanTitle.ifBlank { text.trim() }
        }
        if (label.isBlank()) return
        val extractedNum = Regex("""(\+?\d[\d\s\-()]{5,}\d)""").find("$title $text")
            ?.groupValues?.get(1)?.let(::cleanPhoneNumber).orEmpty()

        val info = CallInfo(
            callerName = label,
            callerNumber = extractedNum.ifBlank { activeNumber },
            source = source,
            notificationKey = notificationKey.takeIf { canReply },
        )
        when (kind) {
            CallNotificationKind.MISSED -> {
                _incomingCall.value = null
                cancelIncomingNotification(context)
                exitActiveCall(context)
                handleMissed(context, info)
            }
            CallNotificationKind.INCOMING -> {
                // Never pop Pick/Reject if the device is already OFFHOOK on another call.
                if (lastPhase == CallPhase.OFFHOOK && callTypeExtra != CALL_TYPE_INCOMING) {
                    enterActiveCall(context, info)
                    return
                }
                handleIncoming(context, info)
            }
            CallNotificationKind.OUTGOING, CallNotificationKind.ONGOING -> {
                _incomingCall.value = null
                cancelIncomingNotification(context)
                enterActiveCall(context, info)
            }
            CallNotificationKind.IGNORE -> Unit
        }
    }

    private fun handleIncoming(context: Context, info: CallInfo) {
        val now = System.currentTimeMillis()
        val key = "${info.source}:${info.displayLabel.lowercase()}"
        _incomingCall.value = info
        if (key == lastAnnouncedKey && now - lastAnnouncedAtMs < 6_000L) return
        lastAnnouncedKey = key
        lastAnnouncedAtMs = now

        val settings = NovaConfigStore(context.applicationContext).settings.value
        if (!settings.callAssistantEnabled) return

        showIncomingNotification(context, info, settings.quickRejectMessage)
        NovaSmartReader.speakAnnouncement(context, formatIncomingAnnouncement(info.displayLabel))
    }

    private fun handleMissed(context: Context, info: CallInfo) {
        val now = System.currentTimeMillis()
        val key = "${info.source}:${info.displayLabel.lowercase()}"
        if (key == lastMissedKey && now - lastMissedAtMs < 8_000L) return
        lastMissedKey = key
        lastMissedAtMs = now
        _lastMissedCall.value = info

        val settings = NovaConfigStore(context.applicationContext).settings.value
        if (!settings.missedCallReminderEnabled) return

        NovaHistoryStore.init(context.applicationContext)
        NovaHistoryStore.addReminder("Call back ${info.displayLabel}${if (info.callerNumber.isNotBlank()) " (${info.callerNumber})" else ""}", "Missed call")
        showMissedCallNotification(context, info, settings.quickRejectMessage)
        NovaSmartReader.speakAnnouncement(context, formatMissedAnnouncement(info.displayLabel))
    }

    private fun enterActiveCall(context: Context, info: CallInfo) {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
        val speaker = am?.let { isSpeakerActive(it) } ?: false
        val muted = am?.isMicrophoneMute ?: false
        val prev = _inCallState.value
        val next = InCallState(
            active = true,
            call = info.takeIf { it.displayLabel != "Unknown caller" } ?: prev.call ?: info,
            speakerOn = speaker,
            muted = muted,
            recording = if (prev.active) prev.recording else false,
        )
        _inCallState.value = next
        val settings = NovaConfigStore(context.applicationContext).settings.value
        if (settings.callAssistantEnabled) {
            showActiveCallNotification(context, next)
        }
    }

    private fun exitActiveCall(context: Context) {
        if (!_inCallState.value.active) return
        _inCallState.value = InCallState()
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.cancel(NOTIF_ID_ACTIVE)
    }

    fun clearIncomingUi(context: Context) {
        _incomingCall.value = null
        cancelIncomingNotification(context)
    }

    @SuppressLint("MissingPermission")
    fun answerCall(context: Context): Pair<Boolean, String> {
        val info = _incomingCall.value
            ?: return false to "No incoming call is currently ringing"
        val hasPerm = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.ANSWER_PHONE_CALLS,
        ) == PackageManager.PERMISSION_GRANTED
        if (hasPerm && info.source == "phone") {
            val ok = try {
                val tm = context.getSystemService(Context.TELECOM_SERVICE) as TelecomManager
                @Suppress("DEPRECATION")
                tm.acceptRingingCall()
                true
            } catch (_: Exception) {
                false
            }
            if (ok) {
                clearIncomingUi(context)
                enterActiveCall(context, info)
                return true to "Answered call from ${info.displayLabel}"
            }
        }
        // Fallback for VoIP / WhatsApp calls or restricted ROMs via Accessibility.
        val acc = NovaAccessibilityService.instance
        if (acc != null) {
            val res = acc.clickMatchingAny(listOf("Answer", "Accept", "Pick up", "Swipe up to answer"))
            if (res.first) {
                clearIncomingUi(context)
                enterActiveCall(context, info)
                return true to "Answered via screen control"
            }
        }
        return false to "Grant 'Answer Phone Calls' permission or enable Accessibility to pick up calls"
    }

    @SuppressLint("MissingPermission")
    fun rejectCall(context: Context): Pair<Boolean, String> {
        val info = _incomingCall.value ?: _inCallState.value.call
        val hasPerm = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.ANSWER_PHONE_CALLS,
        ) == PackageManager.PERMISSION_GRANTED
        if (hasPerm && (info == null || info.source == "phone")) {
            val ok = try {
                val tm = context.getSystemService(Context.TELECOM_SERVICE) as TelecomManager
                @Suppress("DEPRECATION")
                tm.endCall()
            } catch (_: Exception) {
                false
            }
            if (ok) {
                clearIncomingUi(context)
                exitActiveCall(context)
                return true to "Ended call${info?.let { " with ${it.displayLabel}" }.orEmpty()}"
            }
        }
        val acc = NovaAccessibilityService.instance
        if (acc != null) {
            val res = acc.clickMatchingAny(listOf("Decline", "Reject", "Dismiss", "Hang up", "End call", "End"))
            if (res.first) {
                clearIncomingUi(context)
                exitActiveCall(context)
                return true to "Ended call via screen control"
            }
        }
        return false to "Grant 'Answer Phone Calls' permission or enable Accessibility to reject/end calls"
    }

    // --- Active In-Call Controls (Speaker, Mute, Record, Dialpad, DTMF) ---

    private fun isSpeakerActive(am: AudioManager): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            am.communicationDevice?.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER
        } else {
            @Suppress("DEPRECATION")
            am.isSpeakerphoneOn
        }

    fun toggleSpeaker(context: Context, on: Boolean? = null): Pair<Boolean, String> {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
            ?: return false to "Audio service unavailable"
        val current = isSpeakerActive(am)
        val target = on ?: !current
        var ok = false
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                if (target) {
                    val speaker = am.availableCommunicationDevices.firstOrNull {
                        it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER
                    }
                    if (speaker != null) am.setCommunicationDevice(speaker)
                } else {
                    am.clearCommunicationDevice()
                }
            }
            @Suppress("DEPRECATION")
            am.isSpeakerphoneOn = target
            ok = true
        } catch (e: Exception) {
            Log.w("NovaCallTracker", "Speaker toggle failed; falling back to dialer button.", e)
        }
        // Fallback: tap dialer Speaker button if available.
        if (!ok) {
            val acc = NovaAccessibilityService.instance
            if (acc != null) {
                ok = acc.clickMatchingAny(listOf("Speaker", "Speakerphone", "Hands-free")).first
            }
        }
        if (ok) {
            val next = _inCallState.value.copy(speakerOn = target)
            _inCallState.value = next
            if (next.active) showActiveCallNotification(context, next)
            return true to "Speaker turned ${if (target) "ON" else "OFF"}"
        }
        return false to "Could not toggle speaker (enable Accessibility for dialer fallback)"
    }

    fun toggleMute(context: Context, on: Boolean? = null): Pair<Boolean, String> {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
            ?: return false to "Audio service unavailable"
        val target = on ?: !am.isMicrophoneMute
        var ok = try {
            am.isMicrophoneMute = target
            true
        } catch (_: Exception) {
            false
        }
        if (!ok) {
            val acc = NovaAccessibilityService.instance
            if (acc != null) {
                ok = acc.clickMatchingAny(listOf("Mute", "Unmute")).first
            }
        }
        if (ok) {
            val next = _inCallState.value.copy(muted = target)
            _inCallState.value = next
            if (next.active) showActiveCallNotification(context, next)
            return true to if (target) "Call microphone muted" else "Call microphone unmuted"
        }
        return false to "Could not toggle mute"
    }

    @Suppress("UNUSED_PARAMETER")
    fun toggleCallRecord(context: Context): Pair<Boolean, String> {
        val acc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service so Nova can tap your dialer's Record button (Android blocks direct third-party call recording)."
        val hit = acc.clickMatchingAny(
            listOf("Stop recording", "Record", "Call record", "Start recording", "Rec"),
        )
        return if (hit.first) {
            val nowRec = !hit.second.contains("stop", ignoreCase = true)
            _inCallState.value = _inCallState.value.copy(recording = nowRec)
            true to if (nowRec) "Call recording started" else "Call recording stopped"
        } else {
            false to "No Record button visible on the active call screen (open the dialer call screen or check if your carrier supports call recording)."
        }
    }

    fun openDialpad(context: Context): Pair<Boolean, String> {
        val acc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service to open the in-call dialpad."
        val hit = acc.clickMatchingAny(listOf("Keypad", "Dialpad", "Dial pad", "Numbers"))
        return if (hit.first) {
            true to "Opened in-call dialpad"
        } else {
            // Bring dialer back to foreground if user minimized it.
            val intent = Intent(Intent.ACTION_DIAL).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            runCatching { context.startActivity(intent) }
            false to "Could not find Keypad button — brought Phone app to front."
        }
    }

    @Suppress("UNUSED_PARAMETER")
    fun pressDialpadDigit(context: Context, rawDigit: String): Pair<Boolean, String> {
        val digit = rawDigit.trim().take(1)
        if (digit.isEmpty() || digit !in "0123456789*#") {
            return false to "Invalid dialpad key '$rawDigit' (use 0-9, *, or #)."
        }
        val acc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service to press dialpad keys."
        val hit = acc.clickMatchingAny(listOf(digit))
        return if (hit.first) true to "Pressed $digit on dialpad"
        else false to "Key '$digit' not visible — open the in-call Keypad first."
    }

    fun replyWithMessage(
        context: Context,
        message: String,
        targetInfo: CallInfo? = _incomingCall.value ?: _lastMissedCall.value,
    ): Pair<Boolean, String> {
        val body = message.trim().ifEmpty {
            NovaConfigStore(context.applicationContext).settings.value.quickRejectMessage
        }
        val info = targetInfo ?: return false to "No recent caller found"

        // 1. If there is a replyable call/chat notification (e.g. WhatsApp), reply inline directly.
        info.notificationKey?.let { key ->
            if (NovaNotificationService.replyToNotification(key, body)) {
                return true to "Replied to ${info.displayLabel}"
            }
        }

        // 2. Direct SMS send when SEND_SMS is granted and we have a phone number.
        val number = cleanPhoneNumber(info.callerNumber)
        if (number.isNotBlank()) {
            val hasSms = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.SEND_SMS,
            ) == PackageManager.PERMISSION_GRANTED
            if (hasSms) {
                return try {
                    val smsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                        context.getSystemService(SmsManager::class.java)
                    } else {
                        @Suppress("DEPRECATION")
                        SmsManager.getDefault()
                    }
                    smsManager.sendTextMessage(number, null, body, null, null)
                    true to "SMS sent to ${info.displayLabel}"
                } catch (e: Exception) {
                    false to "Failed to send SMS: ${e.message}"
                }
            }
            // 3. Fallback: open pre-filled SMS composer.
            return try {
                val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$number")).apply {
                    putExtra("sms_body", body)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(intent)
                true to "Opened SMS composer for ${info.displayLabel}"
            } catch (e: Exception) {
                false to "Could not open SMS app: ${e.message}"
            }
        }
        return false to "No phone number available to message ${info.displayLabel}"
    }

    fun resolveCallerName(context: Context, number: String): String {
        val clean = cleanPhoneNumber(number)
        if (clean.isBlank()) return ""
        val hasContacts = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_CONTACTS,
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasContacts) return clean
        return try {
            val uri = Uri.withAppendedPath(
                ContactsContract.PhoneLookup.CONTENT_FILTER_URI,
                Uri.encode(clean),
            )
            context.contentResolver.query(
                uri,
                arrayOf(ContactsContract.PhoneLookup.DISPLAY_NAME),
                null,
                null,
                null,
            )?.use { cursor ->
                if (cursor.moveToFirst()) cursor.getString(0).orEmpty().ifBlank { clean } else clean
            } ?: clean
        } catch (_: Exception) {
            clean
        }
    }

    private fun ensureChannels(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_INCOMING, "Nova Call Assistant", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Shows Pick, Reject, and Reject + Reply controls for incoming calls."
            },
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ACTIVE, "Nova Active Call Controls", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Shows Speaker, Mute, and End controls during an active call."
            },
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_MISSED, "Nova Missed Call Reminders", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Reminds you about missed calls with Call Back and Reply SMS actions."
                enableVibration(true)
            },
        )
    }

    private fun showIncomingNotification(context: Context, info: CallInfo, quickMsg: String) {
        ensureChannels(context)
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val openPi = PendingIntent.getActivity(
            context,
            NOTIF_ID_INCOMING,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val answerPi = actionPi(context, NovaCallReceiver.ACTION_ANSWER_CALL, 2110)
        val rejectPi = actionPi(context, NovaCallReceiver.ACTION_REJECT_CALL, 2111)
        val rejectMsgPi = actionPi(context, NovaCallReceiver.ACTION_REJECT_WITH_MSG, 2112) {
            putExtra(NovaCallReceiver.EXTRA_MESSAGE, quickMsg)
            putExtra(NovaCallReceiver.EXTRA_CALLER_NAME, info.displayLabel)
            putExtra(NovaCallReceiver.EXTRA_CALLER_NUMBER, info.callerNumber)
        }

        val notif = NotificationCompat.Builder(context, CHANNEL_INCOMING)
            .setSmallIcon(android.R.drawable.sym_call_incoming)
            .setContentTitle("Incoming call: ${info.displayLabel}")
            .setContentText("Tap Pick, Reject, or Reject + Message")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setOngoing(true)
            .setContentIntent(openPi)
            .addAction(0, "Pick", answerPi)
            .addAction(0, "Reject", rejectPi)
            .addAction(0, "Reject+Msg", rejectMsgPi)
            .build()
        nm.notify(NOTIF_ID_INCOMING, notif)
    }

    private fun showActiveCallNotification(context: Context, state: InCallState) {
        ensureChannels(context)
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val label = state.call?.displayLabel ?: "Active call"
        val status = buildList {
            if (state.speakerOn) add("Speaker ON")
            if (state.muted) add("Muted")
            if (state.recording) add("Recording")
        }.joinToString(" • ").ifEmpty { "Use controls below or the floating orb for Record & Dialpad" }

        val speakerPi = actionPi(context, NovaCallReceiver.ACTION_TOGGLE_SPEAKER, 2120)
        val mutePi = actionPi(context, NovaCallReceiver.ACTION_TOGGLE_MUTE, 2121)
        val endPi = actionPi(context, NovaCallReceiver.ACTION_REJECT_CALL, 2122)

        val notif = NotificationCompat.Builder(context, CHANNEL_ACTIVE)
            .setSmallIcon(android.R.drawable.ic_menu_call)
            .setContentTitle("In call: $label")
            .setContentText(status)
            .setOngoing(true)
            .addAction(0, if (state.speakerOn) "Speaker Off" else "Speaker", speakerPi)
            .addAction(0, if (state.muted) "Unmute" else "Mute", mutePi)
            .addAction(0, "End", endPi)
            .build()
        nm.notify(NOTIF_ID_ACTIVE, notif)
    }

    private fun cancelIncomingNotification(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.cancel(NOTIF_ID_INCOMING)
    }

    private fun showMissedCallNotification(context: Context, info: CallInfo, defaultMsg: String) {
        ensureChannels(context)
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val notifId = ("missed_${info.displayLabel}_${info.timestampMs}").hashCode()

        val callbackPi = if (info.callerNumber.isNotBlank()) {
            PendingIntent.getActivity(
                context,
                notifId + 1,
                Intent(Intent.ACTION_DIAL, Uri.parse("tel:${cleanPhoneNumber(info.callerNumber)}"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        } else {
            PendingIntent.getActivity(
                context,
                notifId + 1,
                Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        }

        val remoteInput = RemoteInput.Builder(KEY_REPLY_TEXT)
            .setLabel("Reply SMS (or leave blank for quick msg)")
            .build()
        val replyIntent = Intent(context, NovaCallReceiver::class.java).apply {
            action = NovaCallReceiver.ACTION_MISSED_REPLY
            putExtra(NovaCallReceiver.EXTRA_NOTIF_ID, notifId)
            putExtra(NovaCallReceiver.EXTRA_CALLER_NAME, info.displayLabel)
            putExtra(NovaCallReceiver.EXTRA_CALLER_NUMBER, info.callerNumber)
            putExtra(NovaCallReceiver.EXTRA_MESSAGE, defaultMsg)
            info.notificationKey?.let { putExtra(NovaCallReceiver.EXTRA_NOTIF_KEY, it) }
        }
        val replyFlags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
        } else {
            PendingIntent.FLAG_UPDATE_CURRENT
        }
        val replyPi = PendingIntent.getBroadcast(context, notifId + 2, replyIntent, replyFlags)
        val replyAction = NotificationCompat.Action.Builder(0, "Reply Msg", replyPi)
            .addRemoteInput(remoteInput)
            .build()

        val remindPi = actionPi(context, NovaCallReceiver.ACTION_MISSED_REMIND_15M, notifId + 3) {
            putExtra(NovaCallReceiver.EXTRA_NOTIF_ID, notifId)
            putExtra(NovaCallReceiver.EXTRA_CALLER_NAME, info.displayLabel)
            putExtra(NovaCallReceiver.EXTRA_CALLER_NUMBER, info.callerNumber)
        }

        val body = if (info.callerNumber.isNotBlank() && info.callerNumber != info.displayLabel) {
            "${info.displayLabel} (${info.callerNumber}) — call back, reply, or remind in 15m."
        } else {
            "Call back ${info.displayLabel}, reply with a message, or remind in 15m."
        }
        val notif = NotificationCompat.Builder(context, CHANNEL_MISSED)
            .setSmallIcon(android.R.drawable.sym_call_missed)
            .setContentTitle("Missed Call Reminder")
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(callbackPi)
            .addAction(0, "Call Back", callbackPi)
            .addAction(replyAction)
            .addAction(0, "Remind 15m", remindPi)
            .build()
        nm.notify(notifId, notif)
    }

    private fun actionPi(
        context: Context,
        action: String,
        reqCode: Int,
        extras: (Intent.() -> Unit)? = null,
    ): PendingIntent {
        val intent = Intent(context, NovaCallReceiver::class.java).apply {
            this.action = action
            extras?.invoke(this)
        }
        return PendingIntent.getBroadcast(
            context,
            reqCode,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }
}
