package com.nova.assistant.service

import android.app.Notification
import android.app.RemoteInput
import android.content.Intent
import android.os.Bundle
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import com.nova.assistant.calls.NovaCallTracker
import com.nova.assistant.notifications.NovaSmartReader
import java.util.Collections

data class NovaNotificationItem(
    val key: String,
    val packageName: String,
    val title: String,
    val text: String,
    val timestampMs: Long,
    val canReply: Boolean = false,
)

/**
 * NotificationListenerService exposing active notifications (key, packageName,
 * title, text) and inline RemoteInput replies.
 */
class NovaNotificationService : NotificationListenerService() {
    companion object {
        @Volatile
        var instance: NovaNotificationService? = null

        private const val MAX_ITEMS = 40
        private val buffer = Collections.synchronizedList(ArrayList<NovaNotificationItem>())

        fun getActiveNotificationsList(limit: Int = 20): List<NovaNotificationItem> {
            val svc = instance
            if (svc != null) {
                return try {
                    svc.activeNotifications
                        .filter { it.packageName != svc.packageName }
                        .mapNotNull { svc.toItem(it) }
                        .sortedByDescending { it.timestampMs }
                        .take(limit)
                } catch (_: Exception) {
                    synchronized(buffer) { buffer.take(limit) }
                }
            }
            return synchronized(buffer) { buffer.take(limit) }
        }

        fun replyToNotification(key: String, replyText: String): Boolean {
            val svc = instance ?: return false
            return svc.replyInternal(key, replyText)
        }
    }

    override fun onListenerConnected() {
        super.onListenerConnected()
        instance = this
    }

    override fun onListenerDisconnected() {
        super.onListenerDisconnected()
        instance = null
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        super.onNotificationPosted(sbn)
        if (sbn == null || sbn.packageName == packageName) return
        val item = toItem(sbn) ?: return
        synchronized(buffer) {
            buffer.removeAll { it.key == item.key }
            buffer.add(0, item)
            while (buffer.size > MAX_ITEMS) {
                buffer.removeAt(buffer.lastIndex)
            }
        }
        val notification = sbn.notification
        val category = notification?.category
        val callTypeExtra = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.S) {
            notification?.extras?.getInt(Notification.EXTRA_CALL_TYPE, 0)?.takeIf { it != 0 }
        } else {
            null
        }
        val actionLabels = notification?.actions?.mapNotNull { it.title?.toString() }.orEmpty()
        val callKind = NovaCallTracker.classifyCallNotification(
            category = category,
            title = item.title,
            text = item.text,
            callTypeExtra = callTypeExtra,
            actionLabels = actionLabels,
        )
        if (callKind != com.nova.assistant.calls.CallNotificationKind.IGNORE) {
            NovaCallTracker.onCallNotification(
                context = applicationContext,
                packageName = item.packageName,
                category = category,
                title = item.title,
                text = item.text,
                notificationKey = item.key,
                canReply = item.canReply,
                callTypeExtra = callTypeExtra,
                actionLabels = actionLabels,
            )
        } else {
            NovaSmartReader.onNotificationPosted(applicationContext, item)
        }
    }

    private fun toItem(sbn: StatusBarNotification): NovaNotificationItem? {
        val extras = sbn.notification?.extras ?: return null
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()?.trim().orEmpty()
        val text = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT)
            ?: extras.getCharSequence(Notification.EXTRA_TEXT))?.toString()?.trim().orEmpty()
        if (title.isEmpty() && text.isEmpty()) return null
        val replyable = findReplyAction(sbn.notification) != null
        return NovaNotificationItem(
            key = sbn.key,
            packageName = sbn.packageName,
            title = title,
            text = text,
            timestampMs = sbn.postTime,
            canReply = replyable,
        )
    }

    private fun findReplyAction(notification: Notification?): Pair<Notification.Action, RemoteInput>? {
        val actions = notification?.actions ?: return null
        for (action in actions) {
            val inputs = action.remoteInputs ?: continue
            val textInput = inputs.firstOrNull { it.allowFreeFormInput } ?: continue
            return action to textInput
        }
        return null
    }

    private fun replyInternal(key: String, replyText: String): Boolean {
        if (replyText.isBlank()) return false
        val target = try {
            activeNotifications.firstOrNull { it.key == key }
        } catch (_: Exception) {
            null
        } ?: return false

        val (action, remoteInput) = findReplyAction(target.notification) ?: return false
        val intent = Intent()
        val bundle = Bundle().apply {
            putCharSequence(remoteInput.resultKey, replyText)
        }
        RemoteInput.addResultsToIntent(arrayOf(remoteInput), intent, bundle)
        return try {
            action.actionIntent.send(this, 0, intent)
            true
        } catch (_: Exception) {
            false
        }
    }
}
