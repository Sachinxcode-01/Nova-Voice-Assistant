package com.nova.assistant.actions

import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.provider.Settings
import com.nova.assistant.camera.CameraControlHelper
import com.nova.assistant.service.NovaAccessibilityService
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder

/**
 * Extended end-to-end Android automation controller for:
 * Spotify, Snapchat, YouTube, Gallery, LinkedIn, Notes apps, Telegram,
 * Screen/Audio Recorder controls, Hotspot/Wi-Fi/Mobile Data/Bluetooth/System toggles,
 * all Settings panels, Lock Screen, Quick Share, File Manager, Camera capture,
 * and Flipkart/Amazon/JioMart/Meesho/Myntra shopping + cart + orders.
 */
class ExtendedDeviceController(private val context: Context) {
    private val actions = AndroidActionsController(context)

    // --- Spotify (all features) ---
    suspend fun spotifyControl(action: String, query: String = ""): Pair<Boolean, String> {
        val cleanAct = action.trim().lowercase().replace(" ", "_").replace("-", "_")
        val cleanQ = query.trim()

        // Direct spotify: URI playback (track/album/playlist/artist).
        if (cleanQ.startsWith("spotify:") || cleanAct == "play_uri") {
            val uri = cleanQ.ifBlank { "spotify:home" }
            return launchPreferred(uri, "com.spotify.music", "https://open.spotify.com/", "Spotify: $uri")
        }

        // Direct Spotify sections.
        when (cleanAct) {
            "open", "home", "" -> if (cleanQ.isEmpty()) {
                return launchPackageOrFallback("com.spotify.music", "https://open.spotify.com/", "Spotify")
            }
            "library", "your_library" -> return launchPreferred("spotify:collection", "com.spotify.music", "https://open.spotify.com/collection", "Spotify Library")
            "liked", "liked_songs", "favorites", "favourites" -> return launchPreferred("spotify:collection:tracks", "com.spotify.music", "https://open.spotify.com/collection/tracks", "Spotify Liked Songs")
            "playlists", "playlist" -> if (cleanQ.isEmpty()) {
                return launchPreferred("spotify:collection:playlists", "com.spotify.music", "https://open.spotify.com/collection/playlists", "Spotify Playlists")
            }
            "podcasts", "podcast", "shows" -> return launchPreferred("spotify:collection:podcasts", "com.spotify.music", "https://open.spotify.com/genre/podcasts-web", "Spotify Podcasts")
            "albums", "album" -> if (cleanQ.isEmpty()) {
                return launchPreferred("spotify:collection:albums", "com.spotify.music", "https://open.spotify.com/collection/albums", "Spotify Albums")
            }
            "artists", "artist" -> if (cleanQ.isEmpty()) {
                return launchPreferred("spotify:collection:artists", "com.spotify.music", "https://open.spotify.com/collection/artists", "Spotify Artists")
            }
            "like", "save", "add_to_liked", "heart" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return false to "Enable Accessibility Service to like songs on Spotify."
                val hit = svc.clickMatchingAny(listOf("add to liked songs", "add to your library", "save", "like", "heart"))
                return hit.first to if (hit.first) "Liked song on Spotify (${hit.second})" else "Open Now Playing in Spotify so Nova can tap Like."
            }
            "shuffle" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return false to "Enable Accessibility Service to toggle Shuffle on Spotify."
                val hit = svc.clickMatchingAny(listOf("shuffle"))
                return hit.first to if (hit.first) "Toggled Shuffle on Spotify" else "Shuffle button not visible — open Now Playing."
            }
            "repeat", "loop" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return false to "Enable Accessibility Service to toggle Repeat on Spotify."
                val hit = svc.clickMatchingAny(listOf("repeat"))
                return hit.first to if (hit.first) "Toggled Repeat on Spotify" else "Repeat button not visible — open Now Playing."
            }
            "queue", "open_queue" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return false to "Enable Accessibility Service to open Spotify Queue."
                val hit = svc.clickMatchingAny(listOf("queue", "open queue"))
                return hit.first to if (hit.first) "Opened Spotify Queue" else "Queue button not visible — open Now Playing."
            }
            "now_playing", "player", "expand" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return launchPackageOrFallback("com.spotify.music", "https://open.spotify.com/", "Spotify")
                val hit = svc.clickMatchingAny(listOf("now playing", "open player"))
                return if (hit.first) true to "Opened Now Playing" else {
                    val dm = svc.resources.displayMetrics
                    svc.tapCoordinates(dm.widthPixels * 0.4f, dm.heightPixels * 0.86f)
                    true to "Opened Spotify Now Playing bar"
                }
            }
            "lyrics" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return false to "Enable Accessibility Service to open Spotify lyrics."
                svc.swipe("up")
                delay(350L)
                val hit = svc.clickMatchingAny(listOf("lyrics", "show lyrics"))
                return true to if (hit.first) "Opened Spotify lyrics" else "Scrolled for Spotify lyrics"
            }
            "seek_forward", "forward" -> return actions.mediaControl("next")
            "seek_back", "rewind", "back" -> return actions.mediaControl("prev")
        }

        // Search or Play by query (song / artist / playlist / podcast).
        if (cleanQ.isNotEmpty() || cleanAct == "search" || cleanAct == "play_song") {
            val uri = "spotify:search:${enc(cleanQ)}"
            val web = "https://open.spotify.com/search/${enc(cleanQ)}"
            val launched = launchPreferred(uri, "com.spotify.music", web, "Spotify search: $cleanQ")
            if (launched.first && cleanAct in setOf("play", "play_song", "play_query", "play_music")) {
                val svc = NovaAccessibilityService.instance
                if (svc != null && cleanQ.isNotEmpty()) {
                    delay(1700L)
                    val playBtn = svc.clickMatchingAny(listOf("play $cleanQ", "play"))
                    if (playBtn.first) return true to "Playing '$cleanQ' on Spotify"
                    val firstWord = cleanQ.split(' ').firstOrNull { it.length >= 3 }.orEmpty()
                    if (firstWord.isNotEmpty()) {
                        val hit = svc.clickMatchingAny(listOf(cleanQ, firstWord))
                        if (hit.first) return true to "Opened & playing '${hit.second}' on Spotify"
                    }
                }
            }
            return launched
        }

        return actions.mediaControl(cleanAct)
    }

    // --- Snapchat ---
    fun snapchatOpen(target: String = "camera"): Pair<Boolean, String> {
        val clean = target.trim().removePrefix("@").lowercase()
        val url = when (clean) {
            "", "home", "camera" -> "https://www.snapchat.com/"
            "chat", "chats", "messages" -> "https://www.snapchat.com/"
            "stories", "story" -> "https://www.snapchat.com/discover"
            "spotlight" -> "https://www.snapchat.com/spotlight"
            "map", "snapmap" -> "https://map.snapchat.com/"
            else -> "https://www.snapchat.com/add/$clean"
        }
        return launchPreferred(url, "com.snapchat.android", url, "Snapchat: ${target.ifBlank { "camera" }}")
    }

    // --- YouTube ---
    fun youtubeOpen(target: String = "home"): Pair<Boolean, String> {
        val clean = target.trim()
        val url = when (clean.lowercase()) {
            "", "home" -> "https://www.youtube.com/"
            "shorts", "short" -> "https://www.youtube.com/shorts"
            "subscriptions", "subs" -> "https://www.youtube.com/feed/subscriptions"
            "history" -> "https://www.youtube.com/feed/history"
            "library", "you" -> "https://www.youtube.com/feed/you"
            else -> if (clean.startsWith("http")) clean else "https://www.youtube.com/results?search_query=${enc(clean)}"
        }
        return launchPreferred(url, "com.google.android.youtube", url, "YouTube: ${clean.ifBlank { "home" }}")
    }

    // --- Gallery ---
    fun openGallery(): Pair<Boolean, String> = GalleryController(context).openGallery()

    // --- LinkedIn ---
    fun linkedinOpen(target: String = "home"): Pair<Boolean, String> {
        val clean = target.trim().removePrefix("@")
        val url = when (clean.lowercase()) {
            "", "home", "feed" -> "https://www.linkedin.com/feed/"
            "jobs", "job" -> "https://www.linkedin.com/jobs/"
            "messages", "messaging", "dm" -> "https://www.linkedin.com/messaging/"
            "notifications", "notifs" -> "https://www.linkedin.com/notifications/"
            "network", "connections" -> "https://www.linkedin.com/mynetwork/"
            else -> if (clean.contains(" ")) {
                "https://www.linkedin.com/search/results/all/?keywords=${enc(clean)}"
            } else {
                "https://www.linkedin.com/in/$clean/"
            }
        }
        return launchPreferred(url, "com.linkedin.android", url, "LinkedIn: ${target.ifBlank { "feed" }}")
    }

    // --- Notes App ---
    fun openNotesApp(): Pair<Boolean, String> {
        val pkgs = listOf(
            "com.google.android.keep",
            "com.samsung.android.app.notes",
            "com.miui.notes",
            "com.oneplus.note",
            "com.coloros.note",
        )
        for (pkg in pkgs) {
            context.packageManager.getLaunchIntentForPackage(pkg)?.let { intent ->
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                try {
                    context.startActivity(intent)
                    return true to "Opened Notes app"
                } catch (_: Exception) {
                }
            }
        }
        return false to "No external Notes app installed (your note is still saved in Nova Notes)."
    }

    // --- Telegram ---
    fun telegramOpen(target: String = ""): Pair<Boolean, String> {
        val clean = target.trim().removePrefix("@")
        val url = if (clean.isEmpty()) "https://t.me/" else "https://t.me/$clean"
        return launchPreferred(url, "org.telegram.messenger", url, "Telegram: ${target.ifBlank { "home" }}")
    }

    fun telegramSendMessage(message: String, target: String = ""): Pair<Boolean, String> {
        val cleanTarget = target.trim().removePrefix("@")
        val encoded = enc(message)
        val uri = if (cleanTarget.isNotEmpty()) {
            "https://t.me/$cleanTarget"
        } else {
            "https://t.me/share/url?url=&text=$encoded"
        }
        return if (cleanTarget.isEmpty()) {
            launchPreferred(uri, "org.telegram.messenger", uri, "Telegram message composer opened")
        } else {
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_TEXT, message)
                setPackage("org.telegram.messenger")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            try {
                context.startActivity(intent)
                true to "Opened Telegram share for $cleanTarget"
            } catch (_: Exception) {
                launchPreferred(uri, "org.telegram.messenger", uri, "Opened Telegram chat @$cleanTarget")
            }
        }
    }

    // --- Screen Recorder & Recording Control ---
    suspend fun screenRecorderControl(action: String = "start"): Pair<Boolean, String> {
        val act = action.trim().lowercase()
        val svc = NovaAccessibilityService.instance
        if (svc == null) {
            return false to "Enable Accessibility Service so Nova can tap your phone's Screen Recorder control."
        }
        return when (act) {
            "stop", "end" -> {
                val hit = svc.clickMatchingAny(listOf("stop recording", "tap to stop", "stop"))
                if (hit.first) return true to "Stopped recording (${hit.second})"
                svc.runGlobalAction("NOTIFICATIONS")
                delay(450L)
                val notifHit = svc.clickMatchingAny(listOf("stop recording", "tap to stop", "screen recorder", "stop"))
                if (notifHit.first) true to "Stopped screen recording"
                else false to "Opened notification shade — tap Stop on the active recording banner."
            }
            "pause" -> {
                val hit = svc.clickMatchingAny(listOf("pause recording", "pause"))
                if (hit.first) true to "Paused recording"
                else false to "Could not find a Pause control on screen."
            }
            "resume" -> {
                val hit = svc.clickMatchingAny(listOf("resume recording", "resume"))
                if (hit.first) true to "Resumed recording"
                else false to "Could not find a Resume control on screen."
            }
            else -> {
                val tile = svc.clickQuickSettingsTile(
                    listOf("screen record", "screen recorder", "record screen", "screen capture"),
                )
                if (tile.first) {
                    delay(500L)
                    // Confirm popup "Start" / "Start recording" if shown.
                    svc.clickMatchingAny(listOf("start recording", "start now", "start"))
                    true to "Screen recorder triggered (${tile.second})"
                } else {
                    false to "Opened Quick Settings — tap your Screen Record tile to start."
                }
            }
        }
    }

    fun openAudioRecorder(): Pair<Boolean, String> {
        return try {
            context.startActivity(Intent(MediaStore.Audio.Media.RECORD_SOUND_ACTION).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true to "Opened voice recorder"
        } catch (_: Exception) {
            val pkgs = listOf(
                "com.google.android.apps.recorder",
                "com.sec.android.app.voicenote",
                "com.android.soundrecorder",
                "com.miui.soundrecorder",
            )
            for (pkg in pkgs) {
                context.packageManager.getLaunchIntentForPackage(pkg)?.let { intent ->
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    try {
                        context.startActivity(intent)
                        return true to "Opened audio recorder"
                    } catch (_: Exception) {
                    }
                }
            }
            false to "No voice recorder app found."
        }
    }

    // --- Connectivity & System Toggles ---
    suspend fun systemToggle(target: String, turnOn: Boolean? = null): Pair<Boolean, String> {
        val svc = NovaAccessibilityService.instance
        return when (target.trim().lowercase().replace(" ", "_")) {
            "torch", "flashlight", "flash" -> {
                val (ok, onNow) = CameraControlHelper.setTorch(context, turnOn)
                ok to if (ok) "Flashlight turned ${if (onNow) "ON" else "OFF"}" else "Could not toggle flashlight"
            }
            "lock_screen", "lock" -> {
                val ok = svc?.runGlobalAction("LOCK_SCREEN") == true
                ok to if (ok) "Screen locked" else "Enable Accessibility Service to lock the screen."
            }
            "wifi", "wi-fi" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("wi-fi", "wifi"))
                    if (res.first) return true to "Toggled Wi-Fi tile"
                }
                openSettingsPanel("wifi")
            }
            "hotspot", "tethering", "mobile_hotspot" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("hotspot", "mobile hotspot", "personal hotspot", "tethering"))
                    if (res.first) return true to "Toggled Hotspot tile"
                }
                openSettingsPanel("hotspot")
            }
            "data", "mobile_data", "internet", "cellular" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("mobile data", "cellular", "internet"))
                    if (res.first) return true to "Toggled Mobile Data / Internet tile"
                }
                openSettingsPanel("internet")
            }
            "bluetooth", "bt" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("bluetooth"))
                    if (res.first) return true to "Toggled Bluetooth tile"
                }
                openSettingsPanel("bluetooth")
            }
            "battery_saver", "power_saver", "power_saving" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("battery saver", "power saving", "power saver"))
                    if (res.first) return true to "Toggled Battery Saver tile"
                }
                openSettingsPanel("battery_saver")
            }
            "airplane", "airplane_mode", "flight_mode" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("airplane", "flight mode"))
                    if (res.first) return true to "Toggled Airplane Mode tile"
                }
                openSettingsPanel("airplane")
            }
            "location", "gps" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("location", "gps"))
                    if (res.first) return true to "Toggled Location tile"
                }
                openSettingsPanel("location")
            }
            "auto_rotate", "rotation", "rotate" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("auto-rotate", "auto rotate", "rotation"))
                    if (res.first) return true to "Toggled Auto-Rotate tile"
                }
                openSettingsPanel("display")
            }
            "dnd", "do_not_disturb" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("do not disturb", "dnd"))
                    if (res.first) return true to "Toggled Do Not Disturb tile"
                }
                openSettingsPanel("sound")
            }
            "nfc" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("nfc"))
                    if (res.first) return true to "Toggled NFC tile"
                }
                openSettingsPanel("nfc")
            }
            "dark_mode", "dark_theme" -> {
                if (svc != null) {
                    val res = svc.clickQuickSettingsTile(listOf("dark theme", "dark mode"))
                    if (res.first) return true to "Toggled Dark Mode tile"
                }
                openSettingsPanel("display")
            }
            "quick_share", "nearby_share" -> quickShare("", false)
            else -> openSettingsPanel(target)
        }
    }

    // --- All Settings Panels ---
    fun openSettingsPanel(panel: String): Pair<Boolean, String> {
        val key = panel.trim().lowercase().replace(" ", "_")
        val intent = when (key) {
            "wifi", "wi-fi" -> Intent(Settings.Panel.ACTION_WIFI)
            "internet", "data", "mobile_data", "cellular" -> Intent(Settings.Panel.ACTION_INTERNET_CONNECTIVITY)
            "volume" -> Intent(Settings.Panel.ACTION_VOLUME)
            "nfc" -> if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) Intent(Settings.Panel.ACTION_NFC) else Intent(Settings.ACTION_NFC_SETTINGS)
            "hotspot", "tethering", "mobile_hotspot" -> Intent().setClassName("com.android.settings", "com.android.settings.TetherSettings")
            "bluetooth", "bt" -> Intent(Settings.ACTION_BLUETOOTH_SETTINGS)
            "airplane", "flight_mode" -> Intent(Settings.ACTION_AIRPLANE_MODE_SETTINGS)
            "display", "brightness" -> Intent(Settings.ACTION_DISPLAY_SETTINGS)
            "sound" -> Intent(Settings.ACTION_SOUND_SETTINGS)
            "battery" -> Intent(Intent.ACTION_POWER_USAGE_SUMMARY)
            "battery_saver", "power_saver" -> Intent(Settings.ACTION_BATTERY_SAVER_SETTINGS)
            "location", "gps" -> Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
            "security" -> Intent(Settings.ACTION_SECURITY_SETTINGS)
            "lock_screen" -> Intent(Settings.ACTION_SECURITY_SETTINGS)
            "storage" -> Intent(Settings.ACTION_INTERNAL_STORAGE_SETTINGS)
            "privacy" -> Intent(Settings.ACTION_PRIVACY_SETTINGS)
            "apps" -> Intent(Settings.ACTION_APPLICATION_SETTINGS)
            "accessibility" -> Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)
            "notifications", "notification" -> Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
            "date_time", "date" -> Intent(Settings.ACTION_DATE_SETTINGS)
            "developer" -> Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)
            "language" -> Intent(Settings.ACTION_LOCALE_SETTINGS)
            "keyboard" -> Intent(Settings.ACTION_INPUT_METHOD_SETTINGS)
            "cast" -> Intent(Settings.ACTION_CAST_SETTINGS)
            "quick_share", "nearby_share" -> Intent(Settings.ACTION_WIRELESS_SETTINGS)
            else -> Intent(Settings.ACTION_SETTINGS)
        }
        return try {
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
            true to "Opened ${key.ifBlank { "settings" }} panel"
        } catch (_: Exception) {
            try {
                context.startActivity(Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true to "Opened Settings (device did not expose direct '$key' panel)"
            } catch (e: Exception) {
                false to "Could not open settings: ${e.message}"
            }
        }
    }

    // --- Quick Share ---
    suspend fun quickShare(text: String = "", shareLatestImage: Boolean = false): Pair<Boolean, String> {
        return try {
            if (text.isNotBlank()) {
                val send = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_TEXT, text)
                }
                context.startActivity(Intent.createChooser(send, "Quick Share").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true to "Opened share sheet (pick Quick Share)"
            } else if (shareLatestImage) {
                val files = listRecentMediaFiles(1, "images", "")
                val uriStr = files.optJSONObject(0)?.optString("uri").orEmpty()
                if (uriStr.isNotBlank()) {
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "image/*"
                        putExtra(Intent.EXTRA_STREAM, Uri.parse(uriStr))
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }
                    context.startActivity(Intent.createChooser(send, "Quick Share Photo").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    true to "Opened Quick Share with latest photo"
                } else {
                    openSettingsPanel("quick_share")
                }
            } else {
                val svc = NovaAccessibilityService.instance
                if (svc != null) {
                    val hit = svc.clickQuickSettingsTile(listOf("quick share", "nearby share"))
                    if (hit.first) return true to "Opened Quick Share"
                }
                openSettingsPanel("quick_share")
            }
        } catch (e: Exception) {
            false to "Quick Share failed: ${e.message}"
        }
    }

    // --- File Manager ---
    fun openFileManager(section: String = "open"): Pair<Boolean, String> {
        val sec = section.trim().lowercase()
        if (sec == "downloads" || sec == "download") {
            return try {
                context.startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true to "Opened Downloads"
            } catch (_: Exception) {
                openFileManager("open")
            }
        }
        val pkgs = listOf(
            "com.google.android.apps.nbu.files",
            "com.sec.android.app.myfiles",
            "com.mi.android.globalFileexplorer",
            "com.oneplus.filemanager",
            "com.coloros.filemanager",
            "com.android.documentsui",
        )
        for (pkg in pkgs) {
            context.packageManager.getLaunchIntentForPackage(pkg)?.let { intent ->
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                try {
                    context.startActivity(intent)
                    return true to "Opened File Manager"
                } catch (_: Exception) {
                }
            }
        }
        return try {
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = "*/*"
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to "Opened system file browser"
        } catch (e: Exception) {
            false to "No file manager found: ${e.message}"
        }
    }

    fun listRecentMediaFiles(limit: Int = 10, kind: String = "all", query: String = ""): JSONArray {
        val out = JSONArray()
        val collections = when (kind.lowercase()) {
            "images", "image", "photos" -> listOf(MediaStore.Images.Media.EXTERNAL_CONTENT_URI to "image")
            "videos", "video" -> listOf(MediaStore.Video.Media.EXTERNAL_CONTENT_URI to "video")
            "audio", "music" -> listOf(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI to "audio")
            else -> listOf(
                MediaStore.Files.getContentUri("external") to "file",
            )
        }
        val q = query.trim().lowercase()
        for ((uri, typeLabel) in collections) {
            try {
                val projection = arrayOf(
                    MediaStore.MediaColumns._ID,
                    MediaStore.MediaColumns.DISPLAY_NAME,
                    MediaStore.MediaColumns.SIZE,
                )
                context.contentResolver.query(
                    uri,
                    projection,
                    null,
                    null,
                    "${MediaStore.MediaColumns.DATE_ADDED} DESC",
                )?.use { c ->
                    while (c.moveToNext() && out.length() < limit.coerceIn(1, 25)) {
                        val id = c.getLong(0)
                        val name = c.getString(1).orEmpty()
                        val size = c.getLong(2)
                        if (q.isNotEmpty() && !name.lowercase().contains(q)) continue
                        if (name.isBlank()) continue
                        out.put(
                            JSONObject()
                                .put("name", name)
                                .put("type", typeLabel)
                                .put("size_kb", size / 1024L)
                                .put("uri", Uri.withAppendedPath(uri, id.toString()).toString()),
                        )
                    }
                }
            } catch (_: Exception) {
            }
        }
        return out
    }

    // --- Camera Photo Capture & Video Recording ---
    suspend fun takePhoto(front: Boolean = false, autoShutter: Boolean = true): Pair<Boolean, String> {
        val intent = Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (front) {
                putExtra("android.intent.extras.CAMERA_FACING", 1)
                putExtra("android.intent.extras.LENS_FACING_FRONT", 1)
                putExtra("android.intent.extra.USE_FRONT_CAMERA", true)
            }
        }
        val launched = try {
            context.startActivity(intent)
            true
        } catch (_: Exception) {
            CameraControlHelper.openCamera(context, front).first
        }
        if (!launched) return false to "Could not launch Camera"
        if (autoShutter) {
            val svc = NovaAccessibilityService.instance
            if (svc != null) {
                delay(1400L)
                val shutter = svc.clickMatchingAny(listOf("take photo", "shutter", "capture", "take picture"))
                if (shutter.first) return true to "Clicked photo (${shutter.second})"
            }
        }
        return true to "Opened ${if (front) "front" else "rear"} camera — ready to capture."
    }

    fun recordVideo(front: Boolean = false): Pair<Boolean, String> {
        val intent = Intent(MediaStore.INTENT_ACTION_VIDEO_CAMERA).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (front) putExtra("android.intent.extras.CAMERA_FACING", 1)
        }
        return try {
            context.startActivity(intent)
            true to "Opened video camera"
        } catch (e: Exception) {
            false to "Could not open video camera: ${e.message}"
        }
    }

    // --- E-Commerce Suite (Flipkart, Amazon, JioMart, Meesho, Myntra) ---
    internal data class StoreSpec(
        val pkg: String,
        val searchFmt: String,
        val cartUrl: String,
        val ordersUrl: String,
        val wishlistUrl: String,
        val dealsUrl: String,
        val accountUrl: String,
        val label: String,
    )

    internal fun storeSpec(store: String): StoreSpec = when (store.trim().lowercase().replace(" ", "")) {
        "flipkart", "fk", "flipcard" -> StoreSpec(
            pkg = "com.flipkart.android",
            searchFmt = "https://www.flipkart.com/search?q=%s",
            cartUrl = "https://www.flipkart.com/viewcart",
            ordersUrl = "https://www.flipkart.com/account/orders",
            wishlistUrl = "https://www.flipkart.com/wishlist",
            dealsUrl = "https://www.flipkart.com/offers-store",
            accountUrl = "https://www.flipkart.com/account",
            label = "Flipkart",
        )
        "jio", "jiomart", "jio_mart" -> StoreSpec(
            pkg = "com.jpl.jiomart",
            searchFmt = "https://www.jiomart.com/search/%s",
            cartUrl = "https://www.jiomart.com/checkout/cart",
            ordersUrl = "https://www.jiomart.com/customer/orderhistory",
            wishlistUrl = "https://www.jiomart.com/customer/wishlist",
            dealsUrl = "https://www.jiomart.com/sections/offers",
            accountUrl = "https://www.jiomart.com/customer/account",
            label = "JioMart",
        )
        "meesho" -> StoreSpec(
            pkg = "com.meesho.supply",
            searchFmt = "https://www.meesho.com/search?q=%s",
            cartUrl = "https://www.meesho.com/cart",
            ordersUrl = "https://www.meesho.com/orders",
            wishlistUrl = "https://www.meesho.com/wishlist",
            dealsUrl = "https://www.meesho.com/",
            accountUrl = "https://www.meesho.com/account",
            label = "Meesho",
        )
        "myntra" -> StoreSpec(
            pkg = "com.myntra.android",
            searchFmt = "https://www.myntra.com/%s",
            cartUrl = "https://www.myntra.com/checkout/cart",
            ordersUrl = "https://www.myntra.com/my/orders",
            wishlistUrl = "https://www.myntra.com/wishlist",
            dealsUrl = "https://www.myntra.com/offers",
            accountUrl = "https://www.myntra.com/my/profile",
            label = "Myntra",
        )
        else -> StoreSpec(
            pkg = "in.amazon.mShop.android.shopping",
            searchFmt = "https://www.amazon.in/s?k=%s",
            cartUrl = "https://www.amazon.in/gp/cart/view.html",
            ordersUrl = "https://www.amazon.in/gp/css/order-history",
            wishlistUrl = "https://www.amazon.in/hz/wishlist/ls",
            dealsUrl = "https://www.amazon.in/deals",
            accountUrl = "https://www.amazon.in/gp/css/homepage.html",
            label = "Amazon",
        )
    }

    fun shopSearch(store: String, query: String): Pair<Boolean, String> {
        val spec = storeSpec(store)
        val clean = query.trim()
        val encoded = if (spec.label == "Myntra") {
            URLEncoder.encode(clean.lowercase().replace(Regex("\\s+"), "-"), "UTF-8")
        } else {
            enc(clean)
        }
        val url = spec.searchFmt.format(encoded)
        return launchPreferred(url, spec.pkg, url, "${spec.label} search: $clean")
    }

    fun shopOpenCart(store: String): Pair<Boolean, String> {
        val spec = storeSpec(store)
        return launchPreferred(spec.cartUrl, spec.pkg, spec.cartUrl, "Opened ${spec.label} Cart")
    }

    fun shopOpenOrders(store: String): Pair<Boolean, String> {
        val spec = storeSpec(store)
        return launchPreferred(spec.ordersUrl, spec.pkg, spec.ordersUrl, "Opened ${spec.label} Orders")
    }

    fun shopOpenSection(store: String, section: String): Pair<Boolean, String> {
        val spec = storeSpec(store)
        val (url, label) = when (section.trim().lowercase().replace(" ", "_")) {
            "wishlist", "saved", "favorites" -> spec.wishlistUrl to "Wishlist"
            "deals", "offers", "sale" -> spec.dealsUrl to "Deals & Offers"
            "account", "profile" -> spec.accountUrl to "Account"
            "cart", "bag" -> spec.cartUrl to "Cart"
            "orders", "track", "track_order", "order_history" -> spec.ordersUrl to "Orders"
            else -> spec.accountUrl to section.ifBlank { "Home" }
        }
        return launchPreferred(url, spec.pkg, url, "Opened ${spec.label} $label")
    }

    fun shopCompareSearch(query: String): JSONObject {
        val clean = query.trim()
        val amazonUrl = storeSpec("amazon").searchFmt.format(enc(clean))
        val flipkartUrl = storeSpec("flipkart").searchFmt.format(enc(clean))
        val launched = shopSearch("amazon", clean)
        return JSONObject()
            .put("ok", launched.first)
            .put("query", clean)
            .put("amazon_url", amazonUrl)
            .put("flipkart_url", flipkartUrl)
            .put("message", "Opened Amazon search for '$clean' and prepared Flipkart comparison link.")
    }

    suspend fun shopAddToCartAssist(store: String, query: String = ""): Pair<Boolean, String> {
        val spec = storeSpec(store)
        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service to tap 'Add to Cart' automatically."
        val cleanQ = query.trim()
        if (cleanQ.isNotBlank()) {
            shopSearch(store, cleanQ)
            waitForPackage(svc, spec.pkg, 2600L)
            delay(1400L)
        }

        // Direct Add-to-Cart button check (works on both product page & search cards).
        val addKeywords = listOf("add to cart", "add to bag", "add item", "add")
        val added = svc.clickMatchingAny(addKeywords)
        if (added.first) return true to "Added '$cleanQ' to ${spec.label} cart (${added.second})"

        // Open first matching product card if still on search results.
        if (cleanQ.isNotBlank()) {
            val words = cleanQ.split(' ').filter { it.length >= 3 }
            if (words.isNotEmpty()) {
                val item = svc.clickMatchingAny(words)
                if (item.first) {
                    delay(1700L)
                    val tryTop = svc.clickMatchingAny(addKeywords)
                    if (tryTop.first) return true to "Added '${item.second}' to ${spec.label} cart"
                    // Many product pages place "Add to Cart" one swipe below the fold.
                    svc.swipe("up")
                    delay(650L)
                    val tryScrolled = svc.clickMatchingAny(addKeywords)
                    if (tryScrolled.first) return true to "Added '${item.second}' to ${spec.label} cart"
                    return true to "Opened '${item.second}' on ${spec.label} — select variant/size, then say 'add to cart'."
                }
            }
        }
        // Final scroll check on an already-open product page.
        svc.swipe("up")
        delay(550L)
        val lastTry = svc.clickMatchingAny(addKeywords)
        if (lastTry.first) return true to "Tapped '${lastTry.second}' in ${spec.label}"
        return false to "Opened ${spec.label} — pick your exact item/size, then say 'add to cart'."
    }

    /** Searches multiple products sequentially and attempts to add each one to the cart. */
    suspend fun shopBatchAddToCart(store: String, queries: List<String>): JSONObject {
        val spec = storeSpec(store)
        val cleanItems = queries.map { it.trim() }.filter { it.isNotEmpty() }.take(8)
        if (cleanItems.isEmpty()) {
            return JSONObject().put("ok", false).put("error", "Provide at least one product name.")
        }
        val results = JSONArray()
        var addedCount = 0
        for (item in cleanItems) {
            val (ok, msg) = shopAddToCartAssist(store, item)
            if (ok) addedCount++
            results.put(JSONObject().put("query", item).put("ok", ok).put("message", msg))
            delay(500L)
        }
        return JSONObject()
            .put("ok", addedCount > 0)
            .put("store", spec.label)
            .put("requested", cleanItems.size)
            .put("processed", addedCount)
            .put("items", results)
            .put("message", "Processed $addedCount/${cleanItems.size} item(s) on ${spec.label}.")
    }

    suspend fun shopProceedToOrderClick(store: String, openCartFirst: Boolean = true): Pair<Boolean, String> {
        val spec = storeSpec(store)
        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service to proceed to checkout."
        val checkoutKeywords = listOf("proceed to buy", "proceed to checkout", "place order", "checkout", "continue", "buy now")
        val direct = svc.clickMatchingAny(checkoutKeywords)
        if (direct.first) return true to "Tapped '${direct.second}' in ${spec.label}"
        if (openCartFirst) {
            shopOpenCart(store)
            waitForPackage(svc, spec.pkg, 2400L)
            delay(1300L)
            val afterCart = svc.clickMatchingAny(checkoutKeywords)
            if (afterCart.first) return true to "Opened ${spec.label} cart and tapped '${afterCart.second}'"
            svc.swipe("up")
            delay(500L)
            val afterScroll = svc.clickMatchingAny(checkoutKeywords)
            if (afterScroll.first) return true to "Opened ${spec.label} cart and tapped '${afterScroll.second}'"
        }
        return false to "No checkout button visible — open your ${spec.label} cart to review items first."
    }

    private suspend fun waitForPackage(svc: NovaAccessibilityService, pkg: String, timeoutMs: Long) {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            if (svc.activePackageName() == pkg) return
            delay(180L)
        }
    }

    // --- Helpers ---
    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8")

    private fun launchPackageOrFallback(pkg: String, webUrl: String, label: String): Pair<Boolean, String> {
        context.packageManager.getLaunchIntentForPackage(pkg)?.let { intent ->
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            return try {
                context.startActivity(intent)
                true to "Opened $label"
            } catch (_: Exception) {
                launchPreferred(webUrl, pkg, webUrl, label)
            }
        }
        return launchPreferred(webUrl, pkg, webUrl, label)
    }

    private fun launchPreferred(primaryUri: String, pkg: String, webFallback: String, okMsg: String): Pair<Boolean, String> {
        try {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(primaryUri)).apply {
                setPackage(pkg)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            return true to okMsg
        } catch (_: Exception) {
        }
        return try {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(webFallback)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true to "$okMsg (browser)"
        } catch (e: Exception) {
            false to "Could not launch $okMsg: ${e.message}"
        }
    }
}
