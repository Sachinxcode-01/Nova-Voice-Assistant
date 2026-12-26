package com.nova.assistant.cricket

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

enum class MatchStatus(val label: String) {
    LIVE("LIVE"),
    UPCOMING("UPCOMING"),
    RESULT("RESULT"),
}

data class CricketMatch(
    val id: String,
    val title: String,
    val description: String,
    val link: String,
    val pubDate: String,
    val status: MatchStatus,
)

data class CricketNewsItem(
    val title: String,
    val link: String,
    val pubDate: String,
)

data class CricketFeedState(
    val loading: Boolean = false,
    val matches: List<CricketMatch> = emptyList(),
    val news: List<CricketNewsItem> = emptyList(),
    val lastUpdatedMs: Long = 0L,
    val error: String? = null,
) {
    val liveMatches: List<CricketMatch> get() = matches.filter { it.status == MatchStatus.LIVE }
    val upcomingMatches: List<CricketMatch> get() = matches.filter { it.status == MatchStatus.UPCOMING }
    val results: List<CricketMatch> get() = matches.filter { it.status == MatchStatus.RESULT }
}

/**
 * Zero-API-key cricket updates engine pulling live scores, upcoming fixtures,
 * match results (ESPNcricinfo RSS), and breaking cricket news (Google News RSS).
 */
object CricketUpdatesEngine {
    private const val LIVE_RSS_URL = "https://static.cricinfo.com/rss/livescores.xml"
    val quickTeamFilters = listOf("All", "India", "IPL", "RCB", "CSK", "MI", "Australia", "England")

    private val _state = MutableStateFlow(CricketFeedState())
    val state: StateFlow<CricketFeedState> = _state.asStateFlow()

    internal data class RawRssItem(
        val title: String,
        val description: String,
        val link: String,
        val pubDate: String,
    )

    suspend fun refresh(teamFilter: String = ""): CricketFeedState = withContext(Dispatchers.IO) {
        _state.value = _state.value.copy(loading = true, error = null)
        val result = fetchAll(teamFilter)
        _state.value = result
        result
    }

    suspend fun fetchAll(teamFilter: String = "", maxMatches: Int = 20, maxNews: Int = 12): CricketFeedState =
        withContext(Dispatchers.IO) {
            var matchErr: String? = null
            val matches = try {
                val xml = httpGet(LIVE_RSS_URL)
                parseRssItems(xml, maxMatches).map { item ->
                    val status = classifyMatch(item.title, item.description)
                    CricketMatch(
                        id = item.link.ifBlank { item.title },
                        title = item.title,
                        description = item.description.takeIf { it != item.title }.orEmpty(),
                        link = item.link,
                        pubDate = item.pubDate,
                        status = status,
                    )
                }
            } catch (e: Exception) {
                matchErr = e.message ?: "Failed to load cricket scores"
                emptyList()
            }

            val cleanTeam = teamFilter.trim().takeUnless { it.equals("All", ignoreCase = true) }.orEmpty()
            val newsQuery = if (cleanTeam.isNotEmpty()) "cricket $cleanTeam" else "cricket India OR IPL OR ICC"
            val news = try {
                val url = "https://news.google.com/rss/search?q=${URLEncoder.encode(newsQuery, "UTF-8")}&hl=en-IN&gl=IN&ceid=IN:en"
                val xml = httpGet(url)
                parseRssItems(xml, maxNews).map {
                    CricketNewsItem(title = it.title, link = it.link, pubDate = it.pubDate)
                }
            } catch (_: Exception) {
                emptyList()
            }

            CricketFeedState(
                loading = false,
                matches = matches,
                news = news,
                lastUpdatedMs = System.currentTimeMillis(),
                error = if (matches.isEmpty() && news.isEmpty()) matchErr else null,
            )
        }

    fun toJson(
        feed: CricketFeedState,
        category: String = "all",
        teamFilter: String = "",
        limit: Int = 6,
    ): JSONObject {
        val max = limit.coerceIn(1, 15)
        val filteredMatches = filterMatches(feed.matches, teamFilter)
        val selectedMatches = when (category.trim().lowercase()) {
            "live" -> filteredMatches.filter { it.status == MatchStatus.LIVE }
            "upcoming", "schedule", "fixtures" -> filteredMatches.filter { it.status == MatchStatus.UPCOMING }
            "results", "result", "recent" -> filteredMatches.filter { it.status == MatchStatus.RESULT }
            else -> filteredMatches
        }.take(max)

        val matchArr = JSONArray().apply {
            selectedMatches.forEach { m ->
                put(
                    JSONObject()
                        .put("title", m.title)
                        .put("status", m.status.label)
                        .put("description", m.description)
                        .put("link", m.link),
                )
            }
        }
        val newsArr = JSONArray().apply {
            feed.news.take(max).forEach { n ->
                put(JSONObject().put("title", n.title).put("link", n.link))
            }
        }
        val includeNews = category.trim().lowercase() in setOf("all", "news")
        val summaryLines = buildList {
            if (category.trim().lowercase() != "news") {
                selectedMatches.take(4).forEach { add("[${it.status.label}] ${it.title}") }
            }
            if (includeNews && isEmpty()) {
                feed.news.take(4).forEach { add(it.title) }
            }
        }
        return JSONObject()
            .put("ok", selectedMatches.isNotEmpty() || (includeNews && feed.news.isNotEmpty()))
            .put("category", category)
            .put("team_filter", teamFilter.ifBlank { "All" })
            .put("matches", matchArr)
            .apply { if (includeNews) put("news", newsArr) }
            .put(
                "message",
                if (summaryLines.isNotEmpty()) summaryLines.joinToString("\n")
                else "No matching cricket updates right now.",
            )
    }

    internal fun parseRssItems(xml: String, limit: Int): List<RawRssItem> {
        val itemRx = Regex("""<item>(.*?)</item>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
        return itemRx.findAll(xml).mapNotNull { m ->
            val block = m.groupValues[1]
            val title = extractTag(block, "title")
            if (title.isBlank()) return@mapNotNull null
            RawRssItem(
                title = title,
                description = extractTag(block, "description"),
                link = extractTag(block, "link"),
                pubDate = extractTag(block, "pubDate"),
            )
        }.take(limit.coerceAtLeast(1)).toList()
    }

    internal fun classifyMatch(title: String, description: String): MatchStatus {
        val combined = "$title $description".lowercase()
        val hasResultWords = listOf(
            "won by", "beat ", "abandoned", "match drawn", "drawn", "tied",
            "no result", "result:", "stumps", "innings break",
        ).any { combined.contains(it) }
        if (hasResultWords && !combined.contains("stumps") && !combined.contains("innings break")) {
            return MatchStatus.RESULT
        }
        // ESPNcricinfo marks active innings/batters with "*" or live score patterns like "154/3" / "ov)".
        val hasScore = Regex("""\b\d{1,3}/\d{1,2}\b|\b\d{1,3}\s*\*\s*\b|\(\d+(?:\.\d+)?\s*ov""").containsMatchIn(combined)
        if (hasScore || combined.contains("live") || combined.contains("stumps") || combined.contains("innings break") || combined.contains("in progress")) {
            return MatchStatus.LIVE
        }
        return MatchStatus.UPCOMING
    }

    internal fun filterMatches(matches: List<CricketMatch>, teamQuery: String): List<CricketMatch> {
        val q = teamQuery.trim().lowercase()
        if (q.isEmpty() || q == "all") return matches
        return matches.filter {
            it.title.lowercase().contains(q) || it.description.lowercase().contains(q)
        }
    }

    /** Returns updated score lines that differ from the last notified snapshot. */
    internal fun detectScoreChanges(
        previousById: Map<String, String>,
        current: List<CricketMatch>,
    ): List<CricketMatch> = current.filter { m ->
        val prev = previousById[m.id]
        prev != null && prev != m.title && m.status != MatchStatus.UPCOMING
    }

    private fun extractTag(block: String, tag: String): String {
        val rx = Regex(
            """<$tag[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</$tag>""",
            setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL),
        )
        val raw = rx.find(block)?.groupValues?.get(1).orEmpty()
        return raw
            .replace(Regex("<[^>]+>"), " ")
            .replace("&amp;", "&")
            .replace("&#39;", "'")
            .replace("&apos;", "'")
            .replace("&quot;", "\"")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace(Regex("\\s+"), " ")
            .trim()
    }

    private fun httpGet(urlStr: String): String {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 8_000
            readTimeout = 10_000
            setRequestProperty("User-Agent", "Mozilla/5.0 (Android 14; Mobile) NovaAI/2.0")
        }
        try {
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            return body
        } finally {
            conn.disconnect()
        }
    }
}
