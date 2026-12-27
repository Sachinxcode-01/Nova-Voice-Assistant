package com.nova.assistant.notifications

import android.content.Context
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.speech.tts.TextToSpeech
import android.util.Log
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.service.NovaNotificationItem
import java.util.Locale

/**
 * Smart Notification Reader & hands-free reply tracker.
 * Uses Android's built-in TextToSpeech (zero API calls) and defaults to
 * headphones/Bluetooth only so private messages aren't read aloud in public.
 */
object NovaSmartReader {
    private val messagingPackages = setOf(
        "com.whatsapp",
        "com.whatsapp.w4b",
        "org.telegram.messenger",
        "com.google.android.apps.messaging",
        "com.samsung.android.messaging",
        "com.instagram.android",
        "com.snapchat.android",
    )

    @Volatile
    var latestReplyable: NovaNotificationItem? = null
        private set

    @Volatile
    private var tts: TextToSpeech? = null
    @Volatile
    private var ttsReady = false
    @Volatile
    private var lastReadKey: String = ""
    @Volatile
    private var lastReadAtMs: Long = 0L

    fun onNotificationPosted(context: Context, item: NovaNotificationItem) {
        if (item.packageName !in messagingPackages) return
        if (item.canReply) {
            latestReplyable = item
        }
        val settings = NovaConfigStore(context.applicationContext).settings.value
        if (!settings.smartNotifReadEnabled) return

        val now = System.currentTimeMillis()
        if (item.key == lastReadKey && now - lastReadAtMs < 5_000L) return
        if (settings.smartNotifHeadphonesOnly && !hasHeadsetOrBt(context)) return

        lastReadKey = item.key
        lastReadAtMs = now

        val shortText = item.text.replace(Regex("\\s+"), " ").take(120)
        val appLabel = when (item.packageName) {
            "com.whatsapp", "com.whatsapp.w4b" -> "WhatsApp"
            "org.telegram.messenger" -> "Telegram"
            "com.instagram.android" -> "Instagram"
            "com.snapchat.android" -> "Snapchat"
            else -> "Message"
        }
        val announcement = "$appLabel from ${item.title}: $shortText"
        speak(context.applicationContext, announcement)
    }

    private fun hasHeadsetOrBt(context: Context): Boolean {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        return try {
            am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { d ->
                d.type == AudioDeviceInfo.TYPE_WIRED_HEADSET ||
                    d.type == AudioDeviceInfo.TYPE_WIRED_HEADPHONES ||
                    d.type == AudioDeviceInfo.TYPE_USB_HEADSET ||
                    d.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ||
                    d.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                    d.type == AudioDeviceInfo.TYPE_BLE_HEADSET
            }
        } catch (_: Exception) {
            false
        }
    }

    /** Public TTS helper used by call announcements and missed-call reminders. */
    fun speakAnnouncement(context: Context, text: String) {
        speak(context.applicationContext, text)
    }

    private fun applyTtsLocale(engine: TextToSpeech, context: Context) {
        val lang = try {
            NovaConfigStore(context.applicationContext).settings.value.language
        } catch (_: Exception) {
            "en-IN"
        }
        val tag = NovaSystemPrompt.resolveTtsLocaleTag(lang)
        val target = Locale.forLanguageTag(tag)
        val res = try {
            engine.setLanguage(target)
        } catch (_: Exception) {
            TextToSpeech.LANG_NOT_SUPPORTED
        }
        if (res == TextToSpeech.LANG_MISSING_DATA || res == TextToSpeech.LANG_NOT_SUPPORTED) {
            engine.language = Locale.forLanguageTag("en-IN")
        }
    }

    private fun speak(context: Context, text: String) {
        val existing = tts
        if (existing != null && ttsReady) {
            applyTtsLocale(existing, context)
            existing.speak(text, TextToSpeech.QUEUE_ADD, null, "nova_notif_${System.currentTimeMillis()}")
            return
        }
        try {
            tts = TextToSpeech(context) { status ->
                if (status == TextToSpeech.SUCCESS) {
                    tts?.let { applyTtsLocale(it, context) }
                    tts?.setSpeechRate(0.92f)
                    ttsReady = true
                    tts?.speak(text, TextToSpeech.QUEUE_ADD, null, "nova_notif_${System.currentTimeMillis()}")
                }
            }
        } catch (e: Exception) {
            Log.w("NovaSmartReader", "TextToSpeech init failed.", e)
        }
    }

    fun shutdown() {
        try {
            tts?.stop()
            tts?.shutdown()
        } catch (e: Exception) {
            Log.w("NovaSmartReader", "TextToSpeech shutdown failed.", e)
        }
        tts = null
        ttsReady = false
    }
}
