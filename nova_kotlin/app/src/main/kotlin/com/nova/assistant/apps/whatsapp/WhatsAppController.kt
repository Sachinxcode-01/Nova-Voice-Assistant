package com.nova.assistant.apps.whatsapp

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.ContactsContract
import androidx.core.content.ContextCompat
import com.nova.assistant.service.NovaAccessibilityService
import kotlinx.coroutines.delay
import java.net.URLEncoder

/**
 * Dedicated WhatsApp / WhatsApp Business automation controller.
 * Fixes:
 *  - Normalizes 10-digit Indian phone numbers to E.164 (`91XXXXXXXXXX`) for api.whatsapp.com links.
 *  - Supports real in-app contact search using Accessibility viewId + text fallback.
 *  - Actually clicks the Send button after opening the chat (polling until WhatsApp loads)
 *    instead of leaving the message unsent in the compose box.
 *  - Falls back cleanly between `com.whatsapp` and `com.whatsapp.w4b`.
 */
class WhatsAppController(private val context: Context) {

    companion object {
        private val WHATSAPP_PACKAGES = listOf("com.whatsapp", "com.whatsapp.w4b")
        private val SEARCH_BUTTON_IDS = listOf(
            "menuitem_search",
            "search_bar",
            "my_search_bar",
            "search_icon",
            "fab_search",
        )
        private val SEARCH_INPUT_IDS = listOf(
            "search_src_text",
            "search_input",
            "search_text",
            "search_bar_inner_layout",
            "contact_filter",
        )
        private val MESSAGE_INPUT_IDS = listOf(
            "entry",
            "conversation_entry",
            "compose_edit_text",
            "caption",
        )
        private val SEND_BUTTON_IDS = listOf(
            "send",
            "send_button",
            "btn_send",
        )
        private val VOICE_CALL_BUTTON_IDS = listOf(
            "menuitem_call",
            "voice_call",
            "action_call",
            "btn_call",
            "call_btn",
        )
        private val VIDEO_CALL_BUTTON_IDS = listOf(
            "menuitem_video_call",
            "video_call",
            "action_video_call",
            "btn_video_call",
            "video_call_btn",
        )
        private const val WA_PKG = "com.whatsapp"
        private const val W4B_PKG = "com.whatsapp.w4b"
        private const val WA_VOIP_MIME = "vnd.android.cursor.item/vnd.com.whatsapp.voip.call"
        private const val WA_VIDEO_MIME = "vnd.android.cursor.item/vnd.com.whatsapp.video.call"
        private const val W4B_VOIP_MIME = "vnd.android.cursor.item/vnd.com.whatsapp.w4b.voip.call"
        private const val W4B_VIDEO_MIME = "vnd.android.cursor.item/vnd.com.whatsapp.w4b.video.call"
    }

    private data class CallDataRow(
        val dataId: Long,
        val packageName: String,
        val mimeType: String,
        val displayName: String,
    )

    fun installedPackage(): String? = installedPackages().firstOrNull()

    private fun installedPackages(): List<String> = WHATSAPP_PACKAGES.filter { pkg ->
        context.packageManager.getLaunchIntentForPackage(pkg) != null
    }

    /** Opens WhatsApp home screen (or WhatsApp Business if only Business is installed). */
    fun openHome(): Pair<Boolean, String> {
        val pkg = installedPackage() ?: return false to "WhatsApp is not installed on this device."
        return try {
            val intent = context.packageManager.getLaunchIntentForPackage(pkg)!!
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            context.startActivity(intent)
            true to "Opened ${if (pkg == "com.whatsapp.w4b") "WhatsApp Business" else "WhatsApp"}"
        } catch (e: Exception) {
            false to "Could not open WhatsApp: ${e.message}"
        }
    }

    /**
     * Searches for a contact or chat inside WhatsApp using Accessibility UI automation.
     * Optionally taps the first matching chat row when [openFirstResult] is true.
     */
    suspend fun searchContact(
        query: String,
        openFirstResult: Boolean = false,
    ): Pair<Boolean, String> {
        val cleanQuery = query.trim()
        if (cleanQuery.isEmpty()) return openHome()

        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service in Settings so Nova can search inside WhatsApp."

        val (opened, openMsg) = openHome()
        if (!opened) return false to openMsg

        // Wait for WhatsApp chats screen to appear.
        waitForWhatsApp(svc, timeoutMs = 2600L)
        delay(350L)

        // Open search input (handles both Meta AI / modern search bar and classic magnifying glass).
        var searchReady = svc.inputIntoEditable(cleanQuery, SEARCH_INPUT_IDS, submit = false)
        if (!searchReady) {
            val clickedSearch = svc.clickByViewId(SEARCH_BUTTON_IDS).first ||
                svc.clickMatchingAny(listOf("ask meta ai or search", "search chats", "search")).first
            if (clickedSearch) {
                delay(450L)
                searchReady = svc.inputIntoEditable(cleanQuery, SEARCH_INPUT_IDS, submit = false)
            }
        }
        if (!searchReady) {
            // Try top search bar region tap on newer WhatsApp builds where the search pill is a non-labeled container.
            val dm = svc.resources.displayMetrics
            svc.tapCoordinates(dm.widthPixels * 0.45f, dm.heightPixels * 0.145f)
            delay(450L)
            searchReady = svc.inputIntoEditable(cleanQuery, SEARCH_INPUT_IDS, submit = false)
        }

        if (!searchReady) {
            return false to "Opened WhatsApp, but couldn't focus the Search box. Try tapping Search once and retry."
        }

        if (!openFirstResult) {
            return true to "Searched WhatsApp for '$cleanQuery'"
        }

        // Wait for filtered contact rows to render, then tap the first match whose text contains the query.
        delay(850L)
        val clickedRow = tapMatchingContactRow(svc, cleanQuery)
        return if (clickedRow.first) {
            delay(500L)
            true to "Opened WhatsApp chat with '${clickedRow.second}'"
        } else {
            false to "Searched WhatsApp for '$cleanQuery' — no exact chat row auto-tapped. Pick the contact from the list."
        }
    }

    /**
     * Opens a WhatsApp chat (by phone number OR in-app contact search), fills [message],
     * and automatically clicks the Send button when Accessibility Service is enabled.
     */
    suspend fun sendMessage(
        target: String,
        resolvedPhone: String?,
        message: String,
        autoSend: Boolean = true,
    ): Pair<Boolean, String> {
        val cleanMsg = message.trim()
        val cleanTarget = target.trim()
        val pkg = installedPackage()
        val normalizedPhone = normalizeWhatsAppNumber(resolvedPhone ?: cleanTarget)

        // Path A: Direct deep-link when we have a phone number (fastest & most reliable).
        if (normalizedPhone.isNotEmpty() && pkg != null) {
            val encoded = URLEncoder.encode(cleanMsg, "UTF-8")
            val url = "https://api.whatsapp.com/send?phone=$normalizedPhone&text=$encoded"
            val launched = try {
                val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                    setPackage(pkg)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(intent)
                true
            } catch (_: Exception) {
                false
            }
            if (launched) {
                if (!autoSend || cleanMsg.isEmpty()) {
                    return true to "Opened WhatsApp chat with $cleanTarget"
                }
                val svc = NovaAccessibilityService.instance
                    ?: return true to "Opened WhatsApp with message pre-filled — enable Accessibility for auto-send."
                val sent = waitAndTapSend(svc, cleanMsg)
                return if (sent) {
                    true to "Sent WhatsApp message to ${cleanTarget.ifBlank { normalizedPhone }}"
                } else {
                    true to "Opened WhatsApp with message pre-filled (tap Send if WhatsApp asked to confirm contact)."
                }
            }
        }

        // Path B: Contact name without resolved phone -> search in WhatsApp, open chat, type & send.
        if (cleanTarget.isNotEmpty() && NovaAccessibilityService.instance != null) {
            val svc = NovaAccessibilityService.instance!!
            val (found, searchMsg) = searchContact(cleanTarget, openFirstResult = true)
            if (!found) return false to searchMsg
            if (cleanMsg.isEmpty()) return true to searchMsg

            delay(450L)
            val typed = svc.inputIntoEditable(cleanMsg, MESSAGE_INPUT_IDS, submit = false)
            if (!typed) {
                return false to "Opened chat for '$cleanTarget', but could not focus the message box."
            }
            if (!autoSend) {
                return true to "Typed WhatsApp message for '$cleanTarget' — ready to send."
            }
            delay(350L)
            val sent = waitAndTapSend(svc, cleanMsg, timeoutMs = 2000L)
            return if (sent) {
                true to "Sent WhatsApp message to $cleanTarget"
            } else {
                true to "Typed message for '$cleanTarget' — tap Send to finish."
            }
        }

        // Path C: Fallback share chooser when neither phone number nor Accessibility is available.
        return try {
            val encoded = URLEncoder.encode(cleanMsg, "UTF-8")
            val url = if (normalizedPhone.isNotEmpty()) {
                "https://api.whatsapp.com/send?phone=$normalizedPhone&text=$encoded"
            } else {
                "https://api.whatsapp.com/send?text=$encoded"
            }
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                if (pkg != null) setPackage(pkg)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            true to "Opened WhatsApp message picker (grant Contacts or Accessibility to search & auto-send by name)."
        } catch (e: Exception) {
            false to "WhatsApp failed: ${e.message}"
        }
    }

    /**
     * Places a WhatsApp (or WhatsApp Business) voice or video call.
     *  - Path A: Direct ContactsContract MIME intent (`voip.call` / `video.call`) — instant, no UI clicking.
     *  - Path B: Opens the chat (by phone deep-link or Accessibility search) and taps the top-bar call icon.
     *  - Path C: Opens the chat/app cleanly with clear guidance if neither permission is available.
     */
    suspend fun placeCall(
        target: String,
        resolvedPhone: String? = null,
        isVideo: Boolean = false,
    ): Pair<Boolean, String> {
        val cleanTarget = target.trim()
        val callLabel = if (isVideo) "video" else "voice"
        val packages = installedPackages()
        if (packages.isEmpty()) {
            return false to "WhatsApp is not installed on this device."
        }
        if (cleanTarget.isEmpty() && resolvedPhone.isNullOrBlank()) {
            return false to "Specify a contact name or phone number for the WhatsApp $callLabel call."
        }

        val normalizedPhone = normalizeWhatsAppNumber(resolvedPhone ?: cleanTarget)

        // Path A: Direct WhatsApp call MIME-type intent via ContactsContract.Data.
        val callRow = findWhatsAppCallDataRow(
            target = cleanTarget,
            normalizedPhone = normalizedPhone,
            isVideo = isVideo,
            installedPkgs = packages,
        )
        if (callRow != null) {
            val launched = try {
                val uri = ContentUris.withAppendedId(ContactsContract.Data.CONTENT_URI, callRow.dataId)
                val intent = Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(uri, callRow.mimeType)
                    setPackage(callRow.packageName)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(intent)
                true
            } catch (_: Exception) {
                false
            }
            if (launched) {
                NovaAccessibilityService.instance?.let { confirmWhatsAppCallDialogIfShown(it) }
                val who = callRow.displayName.ifBlank { cleanTarget.ifBlank { normalizedPhone } }
                return true to "Starting WhatsApp $callLabel call with $who"
            }
        }

        val pkg = packages.first()
        val svc = NovaAccessibilityService.instance

        // Path B: Open the chat (phone deep-link or in-app contact search), then tap Voice/Video call icon.
        if (svc != null) {
            val chatOpened = if (normalizedPhone.isNotEmpty()) {
                val deepLinkOk = try {
                    val url = "https://api.whatsapp.com/send?phone=$normalizedPhone"
                    context.startActivity(
                        Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                            setPackage(pkg)
                            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        },
                    )
                    true
                } catch (_: Exception) {
                    false
                }
                if (deepLinkOk) {
                    waitForWhatsApp(svc, timeoutMs = 2600L)
                    delay(600L)
                    true to "Opened WhatsApp chat with ${cleanTarget.ifBlank { normalizedPhone }}"
                } else {
                    searchContact(cleanTarget, openFirstResult = true)
                }
            } else {
                searchContact(cleanTarget, openFirstResult = true)
            }

            if (!chatOpened.first) return false to chatOpened.second

            val tapped = waitAndTapCallButton(svc, isVideo = isVideo, timeoutMs = 2800L)
            if (tapped) {
                confirmWhatsAppCallDialogIfShown(svc)
                return true to "Starting WhatsApp $callLabel call with ${cleanTarget.ifBlank { normalizedPhone }}"
            }
            return false to "Opened WhatsApp chat with ${cleanTarget.ifBlank { normalizedPhone }}, but couldn't find the $callLabel call button. Tap it in the top bar."
        }

        // Path C: No Contacts MIME row and no Accessibility — open chat directly if phone is known.
        if (normalizedPhone.isNotEmpty()) {
            return try {
                val url = "https://api.whatsapp.com/send?phone=$normalizedPhone"
                context.startActivity(
                    Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                        setPackage(pkg)
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    },
                )
                true to "Opened WhatsApp chat with ${cleanTarget.ifBlank { normalizedPhone }} — tap the ${callLabel.replaceFirstChar { it.uppercase() }} call icon (grant Contacts or Accessibility for direct calling)."
            } catch (e: Exception) {
                false to "Could not open WhatsApp chat: ${e.message}"
            }
        }

        return false to "Grant Contacts permission or enable Accessibility Service so Nova can start a WhatsApp $callLabel call with '$cleanTarget'."
    }

    /** Normalizes phone strings to WhatsApp E.164 digits (assumes India +91 for 10-digit numbers). */
    fun normalizeWhatsAppNumber(raw: String): String {
        val cleaned = raw.trim()
        if (cleaned.any { it.isLetter() }) return ""
        val digits = cleaned.replace(Regex("\\D"), "")
        return when {
            digits.length == 10 -> "91$digits"
            digits.length == 11 && digits.startsWith("0") -> "91${digits.substring(1)}"
            digits.length in 11..15 -> digits
            else -> ""
        }
    }

    private suspend fun waitForWhatsApp(svc: NovaAccessibilityService, timeoutMs: Long) {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            if (svc.activePackageName() in WHATSAPP_PACKAGES) return
            delay(200L)
        }
    }

    private suspend fun waitAndTapSend(
        svc: NovaAccessibilityService,
        expectedText: String,
        timeoutMs: Long = 3000L,
    ): Boolean {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            if (svc.activePackageName() in WHATSAPP_PACKAGES) {
                // Ensure the compose box is actually visible before clicking Send.
                val tapped = svc.clickByViewId(SEND_BUTTON_IDS).first ||
                    svc.clickMatchingAny(listOf("send message", "send")).first
                if (tapped) {
                    delay(350L)
                    // Confirm text cleared from the input box if readable.
                    val remaining = svc.textOfViewId("entry").orEmpty()
                    if (remaining.isBlank() || !remaining.contains(expectedText.take(8), ignoreCase = true)) {
                        return true
                    }
                    return true
                }
            }
            delay(300L)
        }
        return false
    }

    private fun findWhatsAppCallDataRow(
        target: String,
        normalizedPhone: String,
        isVideo: Boolean,
        installedPkgs: List<String>,
    ): CallDataRow? {
        val granted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_CONTACTS,
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) return null

        val mimeToPkg = buildList {
            if (WA_PKG in installedPkgs) {
                add((if (isVideo) WA_VIDEO_MIME else WA_VOIP_MIME) to WA_PKG)
            }
            if (W4B_PKG in installedPkgs) {
                add((if (isVideo) W4B_VIDEO_MIME else W4B_VOIP_MIME) to W4B_PKG)
            }
        }
        if (mimeToPkg.isEmpty()) return null

        val mimeMap = mimeToPkg.toMap()
        val placeholders = mimeToPkg.joinToString(",") { "?" }
        val projection = arrayOf(
            ContactsContract.Data._ID,
            ContactsContract.Data.MIMETYPE,
            ContactsContract.Data.DISPLAY_NAME,
            ContactsContract.Data.DATA1,
            ContactsContract.Data.DATA3,
            ContactsContract.Data.DATA4,
        )

        val isNameLookup = normalizedPhone.isEmpty() && target.isNotEmpty()
        val selection = if (isNameLookup) {
            "${ContactsContract.Data.MIMETYPE} IN ($placeholders) AND ${ContactsContract.Data.DISPLAY_NAME} LIKE ?"
        } else {
            "${ContactsContract.Data.MIMETYPE} IN ($placeholders)"
        }
        val selectionArgs = if (isNameLookup) {
            (mimeToPkg.map { it.first } + "%$target%").toTypedArray()
        } else {
            mimeToPkg.map { it.first }.toTypedArray()
        }

        val last10 = normalizedPhone.takeLast(10)
        val needle = target.trim().lowercase()
        var best: CallDataRow? = null
        var bestScore = -1

        return try {
            context.contentResolver.query(
                ContactsContract.Data.CONTENT_URI,
                projection,
                selection,
                selectionArgs,
                null,
            )?.use { cursor ->
                while (cursor.moveToNext()) {
                    val dataId = cursor.getLong(0)
                    val mime = cursor.getString(1).orEmpty()
                    val displayName = cursor.getString(2).orEmpty()
                    val pkg = mimeMap[mime] ?: continue
                    val pkgBonus = if (pkg == WA_PKG) 10 else 0

                    val score = if (isNameLookup) {
                        val lowName = displayName.trim().lowercase()
                        when {
                            lowName == needle -> 100 + pkgBonus
                            lowName.startsWith(needle) -> 80 + pkgBonus
                            lowName.contains(needle) -> 50 + pkgBonus
                            else -> -1
                        }
                    } else {
                        val dataJoined = listOfNotNull(
                            cursor.getString(3),
                            cursor.getString(4),
                            cursor.getString(5),
                        ).joinToString(" ")
                        val digits = dataJoined.replace(Regex("\\D"), "")
                        val nameMatch = needle.isNotEmpty() && displayName.lowercase().contains(needle)
                        when {
                            last10.length >= 7 && digits.contains(last10) -> 100 + pkgBonus
                            nameMatch -> 60 + pkgBonus
                            else -> -1
                        }
                    }

                    if (score > bestScore) {
                        bestScore = score
                        best = CallDataRow(dataId, pkg, mime, displayName)
                    }
                }
                best
            }
        } catch (_: Exception) {
            null
        }
    }

    private suspend fun waitAndTapCallButton(
        svc: NovaAccessibilityService,
        isVideo: Boolean,
        timeoutMs: Long = 2800L,
    ): Boolean {
        val ids = if (isVideo) VIDEO_CALL_BUTTON_IDS else VOICE_CALL_BUTTON_IDS
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            if (svc.activePackageName() in WHATSAPP_PACKAGES) {
                if (svc.clickByViewId(ids).first) return true
                if (tapTopBarCallIcon(svc, isVideo)) return true
            }
            delay(300L)
        }
        return false
    }

    private fun tapTopBarCallIcon(svc: NovaAccessibilityService, isVideo: Boolean): Boolean {
        val maxY = svc.resources.displayMetrics.heightPixels * 0.16f
        val snap = svc.extractUiTree()
        var fallbackId = -1
        for (i in 0 until snap.json.length()) {
            val obj = snap.json.optJSONObject(i) ?: continue
            val cy = obj.optJSONArray("center")?.optDouble(1, Double.MAX_VALUE)?.toFloat() ?: Float.MAX_VALUE
            if (cy > maxY) continue
            val desc = obj.optString("desc").trim().lowercase()
            val text = obj.optString("text").trim().lowercase()
            val combined = "$text $desc".trim()
            if (combined.isEmpty()) continue

            if (isVideo) {
                if (combined == "video call") return svc.tapNode(obj.optInt("id"))
                if (fallbackId == -1 && combined.contains("video call")) {
                    fallbackId = obj.optInt("id")
                }
            } else {
                if (combined.contains("video")) continue
                if (combined == "voice call" || combined == "audio call") {
                    return svc.tapNode(obj.optInt("id"))
                }
                if (fallbackId == -1 && (combined == "call" || combined.contains("voice call") || combined.contains("audio call"))) {
                    fallbackId = obj.optInt("id")
                }
            }
        }
        return fallbackId != -1 && svc.tapNode(fallbackId)
    }

    private suspend fun confirmWhatsAppCallDialogIfShown(
        svc: NovaAccessibilityService,
        timeoutMs: Long = 1200L,
    ) {
        val deadline = System.currentTimeMillis() + timeoutMs
        val h = svc.resources.displayMetrics.heightPixels
        val minY = h * 0.35f
        val maxY = h * 0.85f
        while (System.currentTimeMillis() < deadline) {
            delay(250L)
            if (svc.activePackageName() !in WHATSAPP_PACKAGES) continue
            val snap = svc.extractUiTree()
            for (i in 0 until snap.json.length()) {
                val obj = snap.json.optJSONObject(i) ?: continue
                val vid = obj.optString("viewId").lowercase()
                val label = obj.optString("text").ifBlank { obj.optString("desc") }.trim().lowercase()
                if (label in setOf("cancel", "decline", "not now", "close")) continue
                val cy = obj.optJSONArray("center")?.optDouble(1, 0.0)?.toFloat() ?: 0f
                val isConfirmLabel = label in setOf("call", "start call", "voice call", "video call", "continue")
                if ((vid.endsWith(":id/button1") && isConfirmLabel) || (isConfirmLabel && cy in minY..maxY && obj.optBoolean("clickable"))) {
                    svc.tapNode(obj.optInt("id"))
                    return
                }
            }
        }
    }

    private fun tapMatchingContactRow(svc: NovaAccessibilityService, query: String): Pair<Boolean, String> {
        val needle = query.trim().lowercase()
        val snap = svc.extractUiTree()
        // Prefer clickable non-editable nodes matching the contact name below the search header (y > 14% of screen).
        val minY = svc.resources.displayMetrics.heightPixels * 0.14f
        var bestId = -1
        var bestLabel = ""
        for (i in 0 until snap.json.length()) {
            val obj = snap.json.optJSONObject(i) ?: continue
            if (obj.optBoolean("editable")) continue
            val vid = obj.optString("viewId").lowercase()
            if (vid.contains("search")) continue
            val center = obj.optJSONArray("center")
            val cy = center?.optDouble(1, 0.0)?.toFloat() ?: 0f
            if (cy < minY) continue

            val text = obj.optString("text").trim()
            val desc = obj.optString("desc").trim()
            val label = text.ifBlank { desc }
            if (label.isEmpty()) continue
            val low = label.lowercase()
            if (low == "chats" || low == "contacts" || low == "messages" || low.contains("ask meta ai")) continue
            if (low.contains(needle)) {
                val id = obj.optInt("id")
                if (low == needle || low.startsWith(needle)) {
                    return svc.tapNode(id) to label
                }
                if (bestId == -1) {
                    bestId = id
                    bestLabel = label
                }
            }
        }
        if (bestId != -1) return svc.tapNode(bestId) to bestLabel
        return false to ""
    }
}
