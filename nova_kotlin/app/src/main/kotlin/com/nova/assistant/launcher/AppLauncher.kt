package com.nova.assistant.launcher

import android.content.Context
import android.content.Intent
import android.net.Uri
import kotlin.math.min

data class LaunchableApp(
    val label: String,
    val packageName: String,
    val normalizedLabel: String,
)

/**
 * Caches installed launchable apps, resolves fuzzy aliases/queries
 * (e.g., "insta" -> Instagram, "gpay" -> Google Pay), and supports ACTION_VIEW deep links.
 */
class AppLauncher(private val context: Context) {
    private val cacheLock = Any()
    private var cachedApps: List<LaunchableApp> = emptyList()

    private val aliases = mapOf(
        "insta" to listOf("instagram"),
        "ig" to listOf("instagram"),
        "gpay" to listOf("google pay", "gpay", "paisa"),
        "wa" to listOf("whatsapp"),
        "wa business" to listOf("whatsapp business"),
        "whatsapp business" to listOf("whatsapp business"),
        "yt" to listOf("youtube"),
        "ytm" to listOf("youtube music"),
        "fb" to listOf("facebook"),
        "tg" to listOf("telegram"),
        "maps" to listOf("google maps", "maps"),
        "paytm" to listOf("paytm"),
        "phonepe" to listOf("phonepe"),
        "chrome" to listOf("chrome"),
        "browser" to listOf("chrome", "browser", "samsung internet"),
        "cam" to listOf("camera"),
        "calc" to listOf("calculator"),
        "settings" to listOf("settings"),
        "spotify" to listOf("spotify"),
        "snap" to listOf("snapchat"),
        "linkedin" to listOf("linkedin"),
        "gallery" to listOf("photos", "gallery"),
        "photos" to listOf("photos", "gallery"),
        "files" to listOf("files", "my files", "file manager"),
        "notes" to listOf("keep", "notes", "samsung notes"),
        "keep" to listOf("keep notes", "keep"),
        "recorder" to listOf("recorder", "voice recorder", "sound recorder"),
        "amazon" to listOf("amazon"),
        "flipkart" to listOf("flipkart"),
        "myntra" to listOf("myntra"),
        "meesho" to listOf("meesho"),
        "jiomart" to listOf("jiomart"),
        "gmail" to listOf("gmail"),
        "mail" to listOf("gmail", "mail"),
        "calendar" to listOf("calendar"),
        "clock" to listOf("clock"),
        "alarm" to listOf("clock"),
        "contacts" to listOf("contacts"),
        "phone" to listOf("phone", "dialer"),
        "dialer" to listOf("phone", "dialer"),
        "messages" to listOf("messages", "sms"),
        "sms" to listOf("messages"),
        "play store" to listOf("play store"),
        "playstore" to listOf("play store"),
        "x" to listOf("twitter", "x"),
    )

    fun refreshCache(): List<LaunchableApp> {
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val resolved = pm.queryIntentActivities(intent, 0)
        val apps = resolved
            .mapNotNull { info ->
                val pkg = info.activityInfo?.packageName ?: return@mapNotNull null
                val label = info.loadLabel(pm)?.toString()?.trim().orEmpty()
                if (label.isEmpty()) null
                else LaunchableApp(label, pkg, normalize(label))
            }
            .distinctBy { it.packageName }
            .sortedBy { it.normalizedLabel }

        synchronized(cacheLock) {
            cachedApps = apps
        }
        return apps
    }

    private fun getApps(): List<LaunchableApp> {
        val current = synchronized(cacheLock) { cachedApps }
        return current.ifEmpty { refreshCache() }
    }

    fun findBestMatch(query: String): LaunchableApp? {
        val norm = normalize(query)
        if (norm.isEmpty()) return null
        val apps = getApps()

        // 1. Expand well-known shorthand aliases (e.g., "insta", "gpay").
        val candidates = buildList {
            add(norm)
            aliases[norm]?.let { addAll(it.map(::normalize)) }
        }

        for (c in candidates) {
            apps.firstOrNull { it.normalizedLabel == c }?.let { return it }
            apps.firstOrNull { it.packageName.lowercase() == c }?.let { return it }
        }
        for (c in candidates) {
            apps.firstOrNull { it.normalizedLabel.startsWith(c) }?.let { return it }
        }
        for (c in candidates) {
            apps.firstOrNull { it.normalizedLabel.contains(c) || it.packageName.lowercase().contains(c) }?.let { return it }
        }

        // 2. Fuzzy Levenshtein similarity fallback (accept distance <= 2 or >= 0.62 similarity).
        val scored = apps.map { app ->
            val sim = similarity(norm, app.normalizedLabel)
            app to sim
        }.maxByOrNull { it.second }

        return if (scored != null && scored.second >= 0.62) scored.first else null
    }

    fun launchApp(query: String): Pair<Boolean, String> {
        val match = findBestMatch(query)
            ?: return false to "No installed app matched '$query'"
        val launchIntent = context.packageManager
            .getLaunchIntentForPackage(match.packageName)
            ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            ?: return false to "App '${match.label}' has no launch intent"

        return try {
            context.startActivity(launchIntent)
            true to "Opened ${match.label} (${match.packageName})"
        } catch (e: Exception) {
            false to "Failed to launch ${match.label}: ${e.message}"
        }
    }

    fun deepLink(uri: String): Pair<Boolean, String> {
        val clean = uri.trim()
        val parsed = try {
            Uri.parse(clean)
        } catch (_: Exception) {
            return false to "Invalid URI: $clean"
        }
        val scheme = parsed.scheme?.lowercase().orEmpty()
        if (scheme.isEmpty()) {
            return false to "URI is missing a scheme: $clean"
        }
        val intent = Intent(Intent.ACTION_VIEW, parsed).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            context.startActivity(intent)
            true to "Opened deep link: $clean"
        } catch (e: Exception) {
            false to "No handler for URI '$clean': ${e.message}"
        }
    }

    private fun normalize(raw: String): String =
        raw.trim().lowercase().replace(Regex("\\s+"), " ")

    private fun similarity(a: String, b: String): Double {
        if (a == b) return 1.0
        val maxLen = maxOf(a.length, b.length)
        if (maxLen == 0) return 0.0
        val dist = levenshtein(a, b)
        return 1.0 - (dist.toDouble() / maxLen.toDouble())
    }

    private fun levenshtein(a: String, b: String): Int {
        val dp = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            var prev = i - 1
            dp[0] = i
            for (j in 1..b.length) {
                val cur = dp[j]
                val cost = if (a[i - 1] == b[j - 1]) 0 else 1
                dp[j] = min(min(dp[j] + 1, dp[j - 1] + 1), prev + cost)
                prev = cur
            }
        }
        return dp[b.length]
    }
}
