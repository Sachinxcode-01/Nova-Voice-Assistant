package com.nova.assistant.calls

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.telephony.TelephonyManager
import android.widget.Toast
import androidx.core.app.RemoteInput
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.reminders.ReminderScheduler

/**
 * Handles Telephony PHONE_STATE broadcasts and Call Assistant / Missed Call
 * notification actions (Pick, Reject, Reject+Msg, Reply SMS, Remind 15m).
 */
class NovaCallReceiver : BroadcastReceiver() {
    companion object {
        const val ACTION_ANSWER_CALL = "com.nova.assistant.CALL_ANSWER"
        const val ACTION_REJECT_CALL = "com.nova.assistant.CALL_REJECT"
        const val ACTION_REJECT_WITH_MSG = "com.nova.assistant.CALL_REJECT_MSG"
        const val ACTION_TOGGLE_SPEAKER = "com.nova.assistant.CALL_TOGGLE_SPEAKER"
        const val ACTION_TOGGLE_MUTE = "com.nova.assistant.CALL_TOGGLE_MUTE"
        const val ACTION_TOGGLE_RECORD = "com.nova.assistant.CALL_TOGGLE_RECORD"
        const val ACTION_OPEN_DIALPAD = "com.nova.assistant.CALL_OPEN_DIALPAD"
        const val ACTION_MISSED_REPLY = "com.nova.assistant.MISSED_CALL_REPLY"
        const val ACTION_MISSED_REMIND_15M = "com.nova.assistant.MISSED_CALL_REMIND_15M"

        const val EXTRA_MESSAGE = "extra_message"
        const val EXTRA_CALLER_NAME = "extra_caller_name"
        const val EXTRA_CALLER_NUMBER = "extra_caller_number"
        const val EXTRA_NOTIF_ID = "extra_notif_id"
        const val EXTRA_NOTIF_KEY = "extra_notif_key"
    }

    override fun onReceive(context: Context, intent: Intent) {
        val appCtx = context.applicationContext
        when (intent.action) {
            TelephonyManager.ACTION_PHONE_STATE_CHANGED -> {
                val state = intent.getStringExtra(TelephonyManager.EXTRA_STATE)
                @Suppress("DEPRECATION")
                val number = intent.getStringExtra(TelephonyManager.EXTRA_INCOMING_NUMBER)
                NovaCallTracker.onPhoneStateChanged(appCtx, state, number)
            }
            ACTION_ANSWER_CALL -> {
                val (_, msg) = NovaCallTracker.answerCall(appCtx)
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_REJECT_CALL -> {
                val (_, msg) = NovaCallTracker.rejectCall(appCtx)
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_TOGGLE_SPEAKER -> {
                val (_, msg) = NovaCallTracker.toggleSpeaker(appCtx)
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_TOGGLE_MUTE -> {
                val (_, msg) = NovaCallTracker.toggleMute(appCtx)
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_TOGGLE_RECORD -> {
                val (_, msg) = NovaCallTracker.toggleCallRecord(appCtx)
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_OPEN_DIALPAD -> {
                val (_, msg) = NovaCallTracker.openDialpad(appCtx)
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_REJECT_WITH_MSG -> {
                val info = CallInfo(
                    callerName = intent.getStringExtra(EXTRA_CALLER_NAME).orEmpty(),
                    callerNumber = intent.getStringExtra(EXTRA_CALLER_NUMBER).orEmpty(),
                )
                val quickMsg = intent.getStringExtra(EXTRA_MESSAGE)
                    ?: NovaConfigStore(appCtx).settings.value.quickRejectMessage
                NovaCallTracker.rejectCall(appCtx)
                val (_, replyMsg) = NovaCallTracker.replyWithMessage(appCtx, quickMsg, info)
                Toast.makeText(appCtx, replyMsg, Toast.LENGTH_SHORT).show()
            }
            ACTION_MISSED_REPLY -> {
                val notifId = intent.getIntExtra(EXTRA_NOTIF_ID, 0)
                val remote = RemoteInput.getResultsFromIntent(intent)
                    ?.getCharSequence(NovaCallTracker.KEY_REPLY_TEXT)
                    ?.toString()
                    ?.trim()
                    .orEmpty()
                val body = remote.ifBlank {
                    intent.getStringExtra(EXTRA_MESSAGE)
                        ?: NovaConfigStore(appCtx).settings.value.quickRejectMessage
                }
                val info = CallInfo(
                    callerName = intent.getStringExtra(EXTRA_CALLER_NAME).orEmpty(),
                    callerNumber = intent.getStringExtra(EXTRA_CALLER_NUMBER).orEmpty(),
                    notificationKey = intent.getStringExtra(EXTRA_NOTIF_KEY),
                )
                val (_, msg) = NovaCallTracker.replyWithMessage(appCtx, body, info)
                if (notifId != 0) {
                    val nm = appCtx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                    nm.cancel(notifId)
                }
                Toast.makeText(appCtx, msg, Toast.LENGTH_SHORT).show()
            }
            ACTION_MISSED_REMIND_15M -> {
                val notifId = intent.getIntExtra(EXTRA_NOTIF_ID, 0)
                val name = intent.getStringExtra(EXTRA_CALLER_NAME).orEmpty().ifBlank { "caller" }
                val number = intent.getStringExtra(EXTRA_CALLER_NUMBER).orEmpty()
                val text = if (number.isNotBlank() && number != name) {
                    "Call back $name ($number)"
                } else {
                    "Call back $name"
                }
                NovaHistoryStore.init(appCtx)
                val item = NovaHistoryStore.addReminder(text, "in 15 min")
                ReminderScheduler.schedule(
                    context = appCtx,
                    reminderId = item.id,
                    text = text,
                    triggerAtMs = System.currentTimeMillis() + 15 * 60_000L,
                )
                if (notifId != 0) {
                    val nm = appCtx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                    nm.cancel(notifId)
                }
                Toast.makeText(appCtx, "Reminder set for 15 minutes", Toast.LENGTH_SHORT).show()
            }
        }
    }
}
