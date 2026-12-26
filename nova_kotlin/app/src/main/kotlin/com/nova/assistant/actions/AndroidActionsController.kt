package com.nova.assistant.actions

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.provider.ContactsContract
import android.provider.MediaStore
import android.provider.Settings
import android.view.KeyEvent
import androidx.core.content.ContextCompat
import java.net.URLEncoder

/**
 * Rich Android OS action controller for voice & UI automation:
 * Calling, Contacts lookup, WhatsApp (chat/message/media), YouTube,
 * Instagram, Audio/Video players, SMS, Email, Maps, Brightness, Clipboard & Share.
 */
class AndroidActionsController(private val context: Context) {

    // --- Contacts & Calling ---
    fun resolveContactPhone(query: String): Pair<String, String>? {
        val needle = query.trim()
        if (needle.isEmpty()) return null
        val cleaned = needle.replace(Regex("[^0-9+]"), "")
        if (cleaned.length >= 7 && needle.none { it.isLetter() }) {
            return needle to cleaned
        }
        val granted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_CONTACTS,
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) return null

        val projection = arrayOf(
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER,
        )
        val selection = "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ?"
        return try {
            context.contentResolver.query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                projection,
                selection,
                arrayOf("%$needle%"),
                null,
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val name = cursor.getString(0) ?: needle
                    val num = cursor.getString(1)?.replace(Regex("[^0-9+]"), "").orEmpty()
                    if (num.isNotEmpty()) name to num else null
                } else {
                    null
                }
            }
        } catch (_: Exception) {
            null
        }
    }

    fun makeCall(target: String, direct: Boolean = false): Pair<Boolean, String> {
        val resolved = resolveContactPhone(target)
        val number = resolved?.second ?: target.replace(Regex("[^0-9+*#]"), "")
        if (number.isEmpty()) {
            return false to "No phone number found for '$target' (grant Contacts permission or give the number)."
        }
        val canDirect = direct && ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.CALL_PHONE,
        ) == PackageManager.PERMISSION_GRANTED
        val action = if (canDirect) Intent.ACTION_CALL else Intent.ACTION_DIAL
        return try {
            context.startActivity(
                Intent(action, Uri.parse("tel:$number")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
            true to "${if (canDirect) "Calling" else "Opening dialer for"} ${resolved?.first ?: number}"
        } catch (e: Exception) {
            false to "Call failed: ${e.message}"
        }
    }

    // --- WhatsApp (Chat, Message, Media) ---
    fun sendWhatsAppMessage(target: String, message: String): Pair<Boolean, String> {
        val resolved = if (target.isNotBlank()) resolveContactPhone(target) else null
        val wa = com.nova.assistant.apps.whatsapp.WhatsAppController(context)
        val pkg = wa.installedPackage()
        val digits = wa.normalizeWhatsAppNumber(resolved?.second ?: target)
        val encoded = URLEncoder.encode(message, "UTF-8")
        val url = if (digits.isNotEmpty()) {
            "https://api.whatsapp.com/send?phone=$digits&text=$encoded"
        } else {
            "https://api.whatsapp.com/send?text=$encoded"
        }
        return try {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                if (pkg != null) setPackage(pkg)
            }
            context.startActivity(intent)
            true to "Opened WhatsApp message${resolved?.let { " for ${it.first}" }.orEmpty()}"
        } catch (_: Exception) {
            try {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true to "Opened WhatsApp web/chooser"
            } catch (e: Exception) {
                false to "WhatsApp failed: ${e.message}"
            }
        }
    }

    fun sendWhatsAppLatestMedia(caption: String = "", kind: String = "image"): Pair<Boolean, String> {
        val uri = findLatestMediaUri(kind)
            ?: return false to "No recent $kind found to attach (grant media access or open WhatsApp)."
        val mime = if (kind.lowercase() == "video") "video/*" else "image/*"
        return try {
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = mime
                putExtra(Intent.EXTRA_STREAM, uri)
                if (caption.isNotBlank()) putExtra(Intent.EXTRA_TEXT, caption)
                setPackage("com.whatsapp")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(intent)
            true to "Opened WhatsApp with latest $kind attached"
        } catch (e: Exception) {
            false to "WhatsApp media share failed: ${e.message}"
        }
    }

    private fun findLatestMediaUri(kind: String): Uri? {
        val collection = if (kind.lowercase() == "video") {
            MediaStore.Video.Media.EXTERNAL_CONTENT_URI
        } else {
            MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        }
        return try {
            context.contentResolver.query(
                collection,
                arrayOf(MediaStore.MediaColumns._ID),
                null,
                null,
                "${MediaStore.MediaColumns.DATE_ADDED} DESC",
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    Uri.withAppendedPath(collection, cursor.getLong(0).toString())
                } else {
                    null
                }
            }
        } catch (_: Exception) {
            null
        }
    }

    // --- YouTube ---
    fun youtubeSearch(query: String): Pair<Boolean, String> {
        val q = URLEncoder.encode(query.trim(), "UTF-8")
        val url = "https://www.youtube.com/results?search_query=$q"
        return launchWithPreferredPackage(url, "com.google.android.youtube", "YouTube search: $query")
    }

    // --- Instagram ---
    fun instagramOpen(target: String = "home"): Pair<Boolean, String> {
        val clean = target.trim().removePrefix("@")
        val url = when (clean.lowercase()) {
            "", "home", "feed" -> "https://www.instagram.com/"
            "reels", "reel" -> "https://www.instagram.com/reels/"
            "dm", "dms", "messages", "direct" -> "https://www.instagram.com/direct/inbox/"
            "explore", "search" -> "https://www.instagram.com/explore/"
            else -> "https://www.instagram.com/$clean/"
        }
        return launchWithPreferredPackage(url, "com.instagram.android", "Instagram: $target")
    }

    // --- Audio & Video Player Controls ---
    fun mediaControl(action: String): Pair<Boolean, String> {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        when (action.trim().lowercase()) {
            "mute" -> {
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_TOGGLE_MUTE, 0)
                return true to "Toggled mute"
            }
            "volup", "volume_up" -> {
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, 0)
                return true to "Raised volume"
            }
            "voldown", "volume_down" -> {
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, 0)
                return true to "Lowered volume"
            }
        }
        val keyCode = when (action.trim().lowercase()) {
            "play", "pause", "playpause", "play_pause" -> KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
            "next", "skip" -> KeyEvent.KEYCODE_MEDIA_NEXT
            "prev", "previous", "back" -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
            "stop" -> KeyEvent.KEYCODE_MEDIA_STOP
            else -> return false to "Unknown media action: $action"
        }
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, keyCode))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, keyCode))
        return true to "Media action: $action"
    }

    fun playMediaUrl(url: String, kind: String = "video"): Pair<Boolean, String> {
        val mime = if (kind.lowercase() == "audio") "audio/*" else "video/*"
        return try {
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(Uri.parse(url.trim()), mime)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to "Playing $kind URL"
        } catch (e: Exception) {
            false to "No media player handled URL: ${e.message}"
        }
    }

    // --- SMS, Email, Maps, Brightness, Clipboard, Share ---
    fun sendSms(target: String, body: String): Pair<Boolean, String> {
        val number = resolveContactPhone(target)?.second ?: target.trim()
        return try {
            val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$number")).apply {
                putExtra("sms_body", body)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to "Opened SMS composer for $number"
        } catch (e: Exception) {
            false to "SMS failed: ${e.message}"
        }
    }

    fun sendEmail(to: String, subject: String, body: String): Pair<Boolean, String> {
        return try {
            val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:$to")).apply {
                putExtra(Intent.EXTRA_SUBJECT, subject)
                putExtra(Intent.EXTRA_TEXT, body)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to "Opened email composer"
        } catch (e: Exception) {
            false to "Email failed: ${e.message}"
        }
    }

    fun openMaps(destination: String): Pair<Boolean, String> {
        val q = URLEncoder.encode(destination.trim(), "UTF-8")
        val url = "https://www.google.com/maps/dir/?api=1&destination=$q"
        return launchWithPreferredPackage(url, "com.google.android.apps.maps", "Maps: $destination")
    }

    fun setBrightness(percent: Int): Pair<Boolean, String> {
        val clamped = percent.coerceIn(1, 100)
        return if (Settings.System.canWrite(context)) {
            Settings.System.putInt(
                context.contentResolver,
                Settings.System.SCREEN_BRIGHTNESS_MODE,
                Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL,
            )
            Settings.System.putInt(
                context.contentResolver,
                Settings.System.SCREEN_BRIGHTNESS,
                (clamped / 100.0 * 255).toInt(),
            )
            true to "Brightness set to $clamped%"
        } else {
            false to "Grant 'Modify system settings' in Android Settings to change brightness"
        }
    }

    fun getClipboard(): String {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        return cm.primaryClip?.getItemAt(0)?.coerceToText(context)?.toString().orEmpty()
    }

    fun setClipboard(text: String): Boolean {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("Nova AI", text))
        return true
    }

    fun shareText(text: String): Pair<Boolean, String> = try {
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
        }
        context.startActivity(Intent.createChooser(intent, "Share via Nova").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true to "Opened share sheet"
    } catch (e: Exception) {
        false to "Share failed: ${e.message}"
    }

    private fun launchWithPreferredPackage(url: String, pkg: String, okMsg: String): Pair<Boolean, String> {
        return try {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                setPackage(pkg)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to okMsg
        } catch (_: Exception) {
            try {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true to "$okMsg (browser)"
            } catch (e: Exception) {
                false to "Launch failed: ${e.message}"
            }
        }
    }
}
