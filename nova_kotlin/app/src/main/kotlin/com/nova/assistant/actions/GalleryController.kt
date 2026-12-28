package com.nova.assistant.actions

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import com.nova.assistant.service.NovaAccessibilityService
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject

/**
 * Gallery / Photos controller:
 * - Open gallery (home, albums, videos, screenshots, favorites)
 * - List & search recent photos/videos via MediaStore
 * - View latest or matching photo/video
 * - Navigate next/prev item, favorite, share latest, or tap delete (guarded by caller)
 */
class GalleryController(private val context: Context) {

    private val galleryPackages = listOf(
        "com.google.android.apps.photos",
        "com.sec.android.gallery3d",
        "com.miui.gallery",
        "com.oneplus.gallery",
        "com.coloros.gallery3d",
        "com.vivo.gallery",
    )

    fun openGallery(): Pair<Boolean, String> {
        for (pkg in galleryPackages) {
            context.packageManager.getLaunchIntentForPackage(pkg)?.let { intent ->
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                try {
                    context.startActivity(intent)
                    return true to "Opened Gallery"
                } catch (_: Exception) {
                }
            }
        }
        return try {
            val intent = Intent(Intent.ACTION_VIEW).apply {
                type = "image/*"
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to "Opened Photos chooser"
        } catch (e: Exception) {
            false to "No gallery app found: ${e.message}"
        }
    }

    suspend fun perform(action: String, query: String = "", kind: String = "all", limit: Int = 10): JSONObject {
        return when (action.trim().lowercase().replace(" ", "_")) {
            "", "open", "home", "photos" -> {
                val (ok, msg) = openGallery()
                JSONObject().put("ok", ok).put("message", msg)
            }
            "albums", "collections", "library", "folders" -> {
                val (ok, msg) = openGallery()
                val svc = NovaAccessibilityService.instance
                if (ok && svc != null) {
                    delay(700L)
                    svc.clickMatchingAny(listOf("collections", "albums", "library", "folders"))
                }
                JSONObject().put("ok", ok).put("message", if (ok) "Opened Gallery albums" else msg)
            }
            "videos", "video" -> {
                val latest = listMedia("videos", query, limit)
                if (latest.length() > 0 && query.isBlank()) {
                    val uri = latest.optJSONObject(0)?.optString("uri").orEmpty()
                    viewUri(uri, "video/*", "Opened latest video")
                } else {
                    val (ok, msg) = openGallery()
                    JSONObject().put("ok", ok).put("count", latest.length()).put("items", latest).put("message", msg)
                }
            }
            "screenshots", "screenshot" -> {
                val items = listMedia("images", "screenshot", limit)
                if (items.length() > 0) {
                    val uri = items.optJSONObject(0)?.optString("uri").orEmpty()
                    viewUri(uri, "image/*", "Opened latest screenshot").put("items", items)
                } else {
                    JSONObject().put("ok", false).put("message", "No screenshots found.")
                }
            }
            "latest", "view_latest", "recent" -> {
                val effectiveKind = if (kind == "all") "images" else kind
                val items = listMedia(effectiveKind, query, 1)
                val first = items.optJSONObject(0)
                    ?: return JSONObject().put("ok", false).put("message", "No recent $effectiveKind found.")
                val mime = if (first.optString("type") == "video") "video/*" else "image/*"
                viewUri(first.optString("uri"), mime, "Opened ${first.optString("name")}").put("item", first)
            }
            "search", "find" -> {
                val items = listMedia(kind, query, limit)
                if (items.length() > 0) {
                    val first = items.optJSONObject(0)
                    val mime = if (first.optString("type") == "video") "video/*" else "image/*"
                    viewUri(first.optString("uri"), mime, "Found ${items.length()} item(s) — opened ${first.optString("name")}")
                        .put("count", items.length())
                        .put("items", items)
                } else {
                    // Fallback: open Gallery and tap Search.
                    openGallery()
                    NovaAccessibilityService.instance?.let { svc ->
                        delay(700L)
                        if (svc.clickMatchingAny(listOf("search")).first) {
                            delay(350L)
                            svc.inputIntoEditable(query, submit = true)
                        }
                    }
                    JSONObject().put("ok", true).put("count", 0).put("message", "Searched Gallery for '$query'")
                }
            }
            "list" -> {
                val items = listMedia(kind, query, limit)
                JSONObject().put("ok", true).put("count", items.length()).put("items", items)
                    .put("message", "Found ${items.length()} media item(s).")
            }
            "next", "swipe_next" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return JSONObject().put("ok", false).put("error", "Enable Accessibility Service to browse photos.")
                JSONObject().put("ok", svc.swipe("left")).put("message", "Next photo")
            }
            "prev", "previous", "swipe_prev" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return JSONObject().put("ok", false).put("error", "Enable Accessibility Service to browse photos.")
                JSONObject().put("ok", svc.swipe("right")).put("message", "Previous photo")
            }
            "favorite", "favourite", "star", "heart" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return JSONObject().put("ok", false).put("error", "Enable Accessibility Service to favorite photos.")
                val hit = svc.clickMatchingAny(listOf("favorite", "favourite", "add to favourites", "star"))
                JSONObject().put("ok", hit.first).put("message", if (hit.first) "Favorited current item" else "Favorite button not visible.")
            }
            "share", "share_latest" -> {
                val items = listMedia(if (kind == "all") "images" else kind, query, 1)
                val first = items.optJSONObject(0)
                    ?: return JSONObject().put("ok", false).put("message", "No media item found to share.")
                val mime = if (first.optString("type") == "video") "video/*" else "image/*"
                try {
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = mime
                        putExtra(Intent.EXTRA_STREAM, Uri.parse(first.optString("uri")))
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }
                    context.startActivity(Intent.createChooser(send, "Share ${first.optString("name")}").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    JSONObject().put("ok", true).put("message", "Opened share sheet for ${first.optString("name")}")
                } catch (e: Exception) {
                    JSONObject().put("ok", false).put("error", e.message ?: "Share failed")
                }
            }
            "delete" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return JSONObject().put("ok", false).put("error", "Enable Accessibility Service to delete in Gallery.")
                val hit = svc.clickMatchingAny(listOf("delete", "move to trash", "trash"))
                JSONObject().put("ok", hit.first).put("message", if (hit.first) "Tapped '${hit.second}' (confirm in Gallery)" else "Delete button not visible.")
            }
            else -> {
                val (ok, msg) = openGallery()
                JSONObject().put("ok", ok).put("message", msg)
            }
        }
    }

    fun listMedia(kind: String = "all", query: String = "", limit: Int = 10): JSONArray {
        val out = JSONArray()
        val collections = when (kind.lowercase()) {
            "images", "image", "photos", "photo" -> listOf(MediaStore.Images.Media.EXTERNAL_CONTENT_URI to "image")
            "videos", "video" -> listOf(MediaStore.Video.Media.EXTERNAL_CONTENT_URI to "video")
            else -> listOf(
                MediaStore.Images.Media.EXTERNAL_CONTENT_URI to "image",
                MediaStore.Video.Media.EXTERNAL_CONTENT_URI to "video",
            )
        }
        val needle = query.trim().lowercase()
        val maxItems = limit.coerceIn(1, 30)
        for ((uri, label) in collections) {
            try {
                val projection = arrayOf(
                    MediaStore.MediaColumns._ID,
                    MediaStore.MediaColumns.DISPLAY_NAME,
                    MediaStore.MediaColumns.SIZE,
                    MediaStore.MediaColumns.BUCKET_DISPLAY_NAME,
                )
                context.contentResolver.query(
                    uri,
                    projection,
                    null,
                    null,
                    "${MediaStore.MediaColumns.DATE_ADDED} DESC",
                )?.use { c ->
                    while (c.moveToNext() && out.length() < maxItems) {
                        val id = c.getLong(0)
                        val name = c.getString(1).orEmpty()
                        val size = c.getLong(2)
                        val bucket = c.getString(3).orEmpty()
                        if (needle.isNotEmpty() &&
                            !name.lowercase().contains(needle) &&
                            !bucket.lowercase().contains(needle)
                        ) {
                            continue
                        }
                        if (name.isBlank()) continue
                        out.put(
                            JSONObject()
                                .put("name", name)
                                .put("type", label)
                                .put("album", bucket)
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

    private fun viewUri(uriStr: String, mime: String, okMsg: String): JSONObject = try {
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(Uri.parse(uriStr), mime)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(intent)
        JSONObject().put("ok", true).put("message", okMsg).put("uri", uriStr)
    } catch (e: Exception) {
        JSONObject().put("ok", false).put("error", "Could not open media: ${e.message}")
    }
}
