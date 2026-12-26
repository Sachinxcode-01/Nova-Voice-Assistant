package com.nova.assistant.safety

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/**
 * Listens for incoming SMS messages matching the user's Help Max trigger phrase
 * and delegates location lookup, battery health reporting, SMS reply, and callback.
 */
class HelpMaxReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return

        val cfg = HelpMaxManager.readConfig(context)
        if (!cfg.enabled) return

        val messages = Telephony.Sms.Intents.getMessagesFromIntent(intent)
        if (messages.isNullOrEmpty()) return

        // Concatenate multi-part SMS bodies grouped by sender address.
        val bySender = linkedMapOf<String, StringBuilder>()
        for (msg in messages) {
            val sender = msg.displayOriginatingAddress ?: msg.originatingAddress ?: continue
            val body = msg.displayMessageBody ?: msg.messageBody ?: continue
            bySender.getOrPut(sender) { StringBuilder() }.append(body)
        }

        val matches = bySender.entries.filter { (sender, body) ->
            HelpMaxManager.matchesTrigger(body.toString(), cfg.triggerPhrase) &&
                HelpMaxManager.isSenderTrusted(sender, cfg.trustedNumbersRaw)
        }
        if (matches.isEmpty()) return

        val appCtx = context.applicationContext
        val firstMatch = matches.first()
        if (HelpNovaSosService.startSos(appCtx, firstMatch.key)) {
            return
        }

        // Fallback if OEM blocks foreground service launch from broadcast.
        val pendingResult = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                for ((sender, body) in matches) {
                    HelpMaxManager.handleIncomingSms(appCtx, sender, body.toString())
                }
            } finally {
                pendingResult.finish()
            }
        }
    }
}

/** Internal receiver triggered by the "Stop Alarm" notification button. */
class HelpNovaStopSirenReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        HelpMaxManager.stopSiren(context)
    }
}
