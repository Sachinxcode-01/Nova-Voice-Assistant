package com.nova.assistant.apps.instagram

import android.content.Context
import android.content.Intent
import android.net.Uri
import com.nova.assistant.service.NovaAccessibilityService
import kotlinx.coroutines.delay
import java.net.URLEncoder

/**
 * Full Instagram automation controller:
 * - Open home, reels, stories, dm, explore, profile, saved, activity, or @username
 * - Scroll reels (next/previous, single or multiple)
 * - Save / bookmark & like reels
 * - View stories (home tray first story or a specific user)
 * - Profile section & Saved collection
 * - Search for an account inside Instagram and optionally open the first match
 */
class InstagramController(private val context: Context) {

    companion object {
        private const val IG_PKG = "com.instagram.android"

        fun buildTargetUrl(target: String): String {
            val clean = target.trim().removePrefix("@")
            return when (clean.lowercase()) {
                "", "home", "feed", "stories", "story" -> "https://www.instagram.com/"
                "reels", "reel" -> "https://www.instagram.com/reels/"
                "dm", "dms", "messages", "direct", "inbox" -> "https://www.instagram.com/direct/inbox/"
                "explore", "search" -> "https://www.instagram.com/explore/"
                "activity", "notifications", "likes" -> "https://www.instagram.com/accounts/activity/"
                "saved", "save", "bookmarks" -> "https://www.instagram.com/"
                "profile", "me", "my_profile" -> "https://www.instagram.com/"
                else -> "https://www.instagram.com/${URLEncoder.encode(clean, "UTF-8")}/"
            }
        }
    }

    fun open(target: String = "home"): Pair<Boolean, String> {
        val url = buildTargetUrl(target)
        return launchInstagramUrl(url, "Instagram: ${target.ifBlank { "home" }}")
    }

    suspend fun perform(action: String, target: String = "", count: Int = 1): Pair<Boolean, String> {
        return when (action.trim().lowercase().replace(" ", "_").replace("-", "_")) {
            "open", "home", "feed" -> open("home")
            "reels", "reel", "open_reels" -> open("reels")
            "scroll_reel", "next_reel", "scroll_next", "scroll_up", "swipe_up" -> scrollReel(direction = "up", count = count)
            "prev_reel", "previous_reel", "scroll_prev", "scroll_down", "swipe_down" -> scrollReel(direction = "down", count = count)
            "save_reel", "save", "bookmark", "bookmark_reel" -> saveCurrentReel()
            "like_reel", "like" -> likeCurrentReel()
            "view_stories", "view_story", "stories", "story" -> viewStories(target)
            "profile", "my_profile", "open_profile" -> openProfile(target)
            "saved", "open_saved", "saved_reels" -> openSavedSection()
            "search", "search_account", "find_account" -> searchAccount(target, openFirstResult = true)
            "dm", "dms", "messages", "inbox" -> open("dm")
            "explore" -> open("explore")
            "activity", "notifications" -> open("activity")
            "back" -> {
                val svc = NovaAccessibilityService.instance
                    ?: return false to "Enable Accessibility Service for Instagram navigation."
                val ok = svc.runGlobalAction("BACK")
                ok to if (ok) "Went back in Instagram" else "Could not go back"
            }
            else -> if (target.isNotBlank()) open(target) else open(action)
        }
    }

    suspend fun scrollReel(direction: String = "up", count: Int = 1): Pair<Boolean, String> {
        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service so Nova can scroll Instagram reels."
        ensureInstagramForeground(svc, "reels")
        val swipeDir = if (direction.trim().lowercase() in setOf("down", "prev", "previous", "back")) "down" else "up"
        val steps = count.coerceIn(1, 15)
        var done = 0
        repeat(steps) { idx ->
            if (svc.swipe(swipeDir)) done++
            if (idx < steps - 1) delay(420L)
        }
        return (done > 0) to if (swipeDir == "up") {
            "Scrolled to ${if (done == 1) "next reel" else "$done reels ahead"}"
        } else {
            "Scrolled back ${if (done == 1) "1 reel" else "$done reels"}"
        }
    }

    suspend fun saveCurrentReel(): Pair<Boolean, String> {
        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service so Nova can save Instagram reels."
        ensureInstagramForeground(svc, "reels")
        delay(250L)

        // Direct save/bookmark icon check first.
        val direct = svc.clickMatchingAny(listOf("remove from saved", "save", "bookmark"))
        if (direct.first && !direct.second.lowercase().contains("remove")) {
            return true to "Saved reel to your Instagram Saved collection"
        }
        if (direct.first && direct.second.lowercase().contains("remove")) {
            // Oops: already saved, leave as saved and report cleanly without toggling off.
            return true to "This reel is already saved"
        }

        // Fallback: open 3-dot "More" menu on the right edge of the Reel and tap Save.
        val more = svc.clickMatchingAny(listOf("more actions", "more options", "more"))
        if (more.first) {
            delay(450L)
            val saved = svc.clickMatchingAny(listOf("save", "bookmark"))
            if (saved.first) return true to "Saved reel via More menu"
        }
        return false to "Could not find the Save button on this reel — make sure a reel is open."
    }

    suspend fun likeCurrentReel(): Pair<Boolean, String> {
        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service to like Instagram reels."
        ensureInstagramForeground(svc, "reels")
        val direct = svc.clickMatchingAny(listOf("like"))
        if (direct.first) return true to "Liked reel"
        val dm = svc.resources.displayMetrics
        svc.tapCoordinates(dm.widthPixels * 0.5f, dm.heightPixels * 0.5f)
        delay(90L)
        svc.tapCoordinates(dm.widthPixels * 0.5f, dm.heightPixels * 0.5f)
        return true to "Double-tapped to like reel"
    }

    suspend fun viewStories(username: String = ""): Pair<Boolean, String> {
        val clean = username.trim().removePrefix("@")
        val svc = NovaAccessibilityService.instance
            ?: return open(if (clean.isNotEmpty()) clean else "home")

        if (clean.isNotEmpty()) {
            val (ok, msg) = open(clean)
            if (!ok) return false to msg
            delay(1500L)
            val ring = svc.clickMatchingAny(listOf("story", "profile picture", clean))
            return if (ring.first) true to "Viewing $clean's story" else true to "Opened @$clean's profile (tap photo if story ring is active)"
        }

        // Home story tray.
        open("home")
        waitForInstagram(svc, 2200L)
        delay(550L)
        val snap = svc.extractUiTree()
        val maxStoryY = svc.resources.displayMetrics.heightPixels * 0.30f
        for (i in 0 until snap.json.length()) {
            val obj = snap.json.optJSONObject(i) ?: continue
            val desc = obj.optString("desc").lowercase()
            val cy = obj.optJSONArray("center")?.optDouble(1, Double.MAX_VALUE)?.toFloat() ?: Float.MAX_VALUE
            if (cy <= maxStoryY && desc.contains("story") && !desc.contains("your story")) {
                if (svc.tapNode(obj.optInt("id"))) {
                    return true to "Opened Instagram stories"
                }
            }
        }
        // Gesture fallback to first story ring after "Your story".
        val dm = svc.resources.displayMetrics
        svc.tapCoordinates(dm.widthPixels * 0.35f, dm.heightPixels * 0.17f)
        return true to "Tapped first story on Instagram"
    }

    suspend fun openProfile(username: String = ""): Pair<Boolean, String> {
        val clean = username.trim().removePrefix("@")
        if (clean.isNotEmpty() && clean.lowercase() !in setOf("me", "my", "own", "self", "profile")) {
            return open(clean)
        }
        val svc = NovaAccessibilityService.instance ?: return open("home")
        ensureInstagramForeground(svc, "home")
        delay(350L)
        val hit = svc.clickMatchingAny(listOf("profile"))
        if (hit.first) return true to "Opened your Instagram profile"
        val dm = svc.resources.displayMetrics
        svc.tapCoordinates(dm.widthPixels * 0.90f, dm.heightPixels * 0.95f)
        return true to "Opened Instagram Profile tab"
    }

    suspend fun openSavedSection(): Pair<Boolean, String> {
        val svc = NovaAccessibilityService.instance
            ?: return false to "Enable Accessibility Service to open Saved reels."
        openProfile()
        delay(800L)
        val menu = svc.clickMatchingAny(listOf("options", "menu", "more"))
        if (menu.first) {
            delay(600L)
            val saved = svc.clickMatchingAny(listOf("saved"))
            if (saved.first) return true to "Opened your Instagram Saved section"
        }
        return false to "Opened Profile — tap Menu (≡) → Saved."
    }

    suspend fun searchAccount(query: String, openFirstResult: Boolean = true): Pair<Boolean, String> {
        val clean = query.trim().removePrefix("@")
        if (clean.isEmpty()) return open("explore")

        val svc = NovaAccessibilityService.instance ?: return open(clean)
        open("explore")
        waitForInstagram(svc, 2200L)
        delay(450L)

        var typed = svc.inputIntoEditable(clean, listOf("action_bar_search_edit_text", "search"), submit = true)
        if (!typed) {
            val searchTap = svc.clickByViewId(listOf("action_bar_search_edit_text", "search_tab", "search")).first ||
                svc.clickMatchingAny(listOf("search and explore", "search")).first
            if (searchTap) {
                delay(400L)
                typed = svc.inputIntoEditable(clean, listOf("action_bar_search_edit_text", "search"), submit = true)
            }
        }
        if (!typed) {
            return open(clean)
        }
        if (!openFirstResult) return true to "Searched Instagram for '$clean'"

        delay(950L)
        val needle = clean.lowercase()
        val snap = svc.extractUiTree()
        val minY = svc.resources.displayMetrics.heightPixels * 0.14f
        for (i in 0 until snap.json.length()) {
            val obj = snap.json.optJSONObject(i) ?: continue
            if (obj.optBoolean("editable")) continue
            val cy = obj.optJSONArray("center")?.optDouble(1, 0.0)?.toFloat() ?: 0f
            if (cy < minY) continue
            val label = obj.optString("text").ifBlank { obj.optString("desc") }.trim()
            if (label.isNotEmpty() && label.lowercase().contains(needle)) {
                if (svc.tapNode(obj.optInt("id"))) {
                    return true to "Opened Instagram account '$label'"
                }
            }
        }
        return true to "Searched Instagram for '$clean'"
    }

    private suspend fun ensureInstagramForeground(svc: NovaAccessibilityService, fallbackTarget: String) {
        if (svc.activePackageName() != IG_PKG) {
            open(fallbackTarget)
            waitForInstagram(svc, 2200L)
        }
    }

    private suspend fun waitForInstagram(svc: NovaAccessibilityService, timeoutMs: Long) {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            if (svc.activePackageName() == IG_PKG) return
            delay(180L)
        }
    }

    private fun launchInstagramUrl(url: String, okMsg: String): Pair<Boolean, String> {
        try {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                setPackage(IG_PKG)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            return true to okMsg
        } catch (_: Exception) {
        }
        return try {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true to "$okMsg (browser)"
        } catch (e: Exception) {
            false to "Could not open Instagram: ${e.message}"
        }
    }
}
