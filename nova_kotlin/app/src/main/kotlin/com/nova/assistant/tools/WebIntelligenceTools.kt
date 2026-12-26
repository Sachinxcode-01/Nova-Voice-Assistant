package com.nova.assistant.tools

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Zero-API-key web intelligence tools matching desktop Nova:
 * weather (Open-Meteo), web search (DuckDuckGo), top news (Google News RSS),
 * live cricket (ESPNcricinfo RSS), shopping deep links, and local date/time.
 */
object WebIntelligenceTools {

    fun getDateTime(): JSONObject {
        val now = Date()
        val dateStr = SimpleDateFormat("EEEE, d MMMM yyyy", Locale.ENGLISH).format(now)
        val timeStr = SimpleDateFormat("h:mm a", Locale.ENGLISH).format(now)
        return JSONObject()
            .put("ok", true)
            .put("date", dateStr)
            .put("time", timeStr)
    }

    suspend fun getWeather(city: String): JSONObject = withContext(Dispatchers.IO) {
        val target = city.trim().ifEmpty { "Pune" }
        try {
            val geoUrl = "https://geocoding-api.open-meteo.com/v1/search?name=${enc(target)}&count=1&language=en&format=json"
            val geoJson = JSONObject(getText(geoUrl))
            val loc = geoJson.optJSONArray("results")?.optJSONObject(0)
                ?: return@withContext JSONObject().put("ok", false).put("error", "City not found: $target")
            val lat = loc.optDouble("latitude")
            val lon = loc.optDouble("longitude")
            val resolvedName = loc.optString("name", target)
            val country = loc.optString("country", "")

            val wxUrl = "https://api.open-meteo.com/v1/forecast?latitude=$lat&longitude=$lon&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min&timezone=auto"
            val wx = JSONObject(getText(wxUrl))
            val cur = wx.optJSONObject("current") ?: JSONObject()
            val daily = wx.optJSONObject("daily")
            val maxT = daily?.optJSONArray("temperature_2m_max")?.optDouble(0)
            val minT = daily?.optJSONArray("temperature_2m_min")?.optDouble(0)
            val code = cur.optInt("weather_code", -1)

            JSONObject()
                .put("ok", true)
                .put("city", if (country.isNotBlank()) "$resolvedName, $country" else resolvedName)
                .put("temperature_c", cur.optDouble("temperature_2m"))
                .put("feels_like_c", cur.optDouble("apparent_temperature"))
                .put("humidity_percent", cur.optInt("relative_humidity_2m"))
                .put("wind_kmh", cur.optDouble("wind_speed_10m"))
                .put("condition", wmoLabel(code))
                .apply {
                    if (maxT != null && !maxT.isNaN()) put("high_c", maxT)
                    if (minT != null && !minT.isNaN()) put("low_c", minT)
                }
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", e.message ?: "Weather lookup failed")
        }
    }

    suspend fun searchWeb(query: String): JSONObject = withContext(Dispatchers.IO) {
        val q = query.trim()
        if (q.isEmpty()) return@withContext JSONObject().put("ok", false).put("error", "Empty query")
        try {
            val url = "https://api.duckduckgo.com/?q=${enc(q)}&format=json&no_html=1&skip_disambig=1"
            val obj = JSONObject(getText(url))
            val abstract = obj.optString("AbstractText").trim()
            val answer = obj.optString("Answer").trim()
            val items = JSONArray()
            obj.optJSONArray("RelatedTopics")?.let { arr ->
                for (i in 0 until arr.length()) {
                    if (items.length() >= 4) break
                    val t = arr.optJSONObject(i) ?: continue
                    val txt = t.optString("Text").trim()
                    if (txt.isNotEmpty()) items.put(txt.take(180))
                }
            }
            if (abstract.isNotEmpty() || answer.isNotEmpty() || items.length() > 0) {
                return@withContext JSONObject()
                    .put("ok", true)
                    .put("query", q)
                    .put("summary", answer.ifBlank { abstract })
                    .put("results", items)
            }
            // Fallback: DuckDuckGo lite HTML snippets
            val html = getText("https://html.duckduckgo.com/html/?q=${enc(q)}")
            val snippetRx = Regex("""class="result__snippet"[^>]*>(.*?)</a>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
            val found = snippetRx.findAll(html).take(4).map { stripTags(it.groupValues[1]).take(200) }.toList()
            JSONObject()
                .put("ok", found.isNotEmpty())
                .put("query", q)
                .put("results", JSONArray(found))
                .apply { if (found.isEmpty()) put("error", "No quick results found for $q") }
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", e.message ?: "Web search failed")
        }
    }

    suspend fun getTopNews(topic: String = "", limit: Int = 5): JSONObject = withContext(Dispatchers.IO) {
        try {
            val cleanTopic = topic.trim()
            val url = if (cleanTopic.isEmpty()) {
                "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
            } else {
                "https://news.google.com/rss/search?q=${enc(cleanTopic)}&hl=en-IN&gl=IN&ceid=IN:en"
            }
            val xml = getText(url)
            val headlines = parseRssTitles(xml, limit.coerceIn(1, 8))
            JSONObject()
                .put("ok", headlines.isNotEmpty())
                .put("topic", cleanTopic.ifEmpty { "India Top Headlines" })
                .put("headlines", JSONArray(headlines))
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", e.message ?: "News fetch failed")
        }
    }

    suspend fun getLiveCricket(limit: Int = 5): JSONObject = withContext(Dispatchers.IO) {
        try {
            val xml = getText("https://static.cricinfo.com/rss/livescores.xml")
            val scores = parseRssTitles(xml, limit.coerceIn(1, 8))
            JSONObject()
                .put("ok", scores.isNotEmpty())
                .put("matches", JSONArray(scores))
                .apply { if (scores.isEmpty()) put("message", "No live matches in RSS feed right now.") }
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", e.message ?: "Cricket feed failed")
        }
    }

    fun buildShoppingUrl(query: String, store: String = "amazon"): String {
        val q = enc(query.trim())
        return when (store.trim().lowercase()) {
            "flipkart" -> "https://www.flipkart.com/search?q=$q"
            "ajio" -> "https://www.ajio.com/search/?text=$q"
            "myntra" -> "https://www.myntra.com/${query.trim().lowercase().replace(Regex("\\s+"), "-")}"
            else -> "https://www.amazon.in/s?k=$q"
        }
    }

    private fun parseRssTitles(xml: String, limit: Int): List<String> {
        val itemRx = Regex("""<item>.*?<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>.*?</item>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
        return itemRx.findAll(xml)
            .map { stripTags(it.groupValues[1]).replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", "\"").trim() }
            .filter { it.isNotBlank() }
            .take(limit)
            .toList()
    }

    private fun stripTags(html: String): String =
        html.replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()

    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8")

    private fun getText(urlStr: String): String {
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

    private fun wmoLabel(code: Int): String = when (code) {
        0 -> "Clear sky"
        1, 2 -> "Partly cloudy"
        3 -> "Overcast"
        45, 48 -> "Foggy"
        51, 53, 55 -> "Light drizzle"
        61, 63, 65 -> "Rain"
        71, 73, 75 -> "Snow"
        80, 81, 82 -> "Rain showers"
        95, 96, 99 -> "Thunderstorm"
        else -> "Variable"
    }
}
