package com.nova.assistant.ai

import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.intelligence.EmotionEngine
import com.nova.assistant.intelligence.HumanPresence
import com.nova.assistant.intelligence.NightModeManager
import com.nova.assistant.intelligence.RoastManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

data class AiReplyResult(
    val text: String,
    val providerUsed: String,
    val latencyMs: Long,
)

/**
 * Multi-provider assistant client supporting Google Gemini, OpenRouter, and Groq
 * with automatic failover across 404/429/500/503/timeouts, plus optional proxy
 * routing through the standalone deployable nova_backend/.
 */
class NovaAiClient {
    companion object {
        /** Parses one SSE `data: ...` line from Gemini or OpenAI-compatible streams. */
        internal fun parseSseDelta(provider: String, rawLine: String): String? {
            val line = rawLine.trim()
            if (!line.startsWith("data:")) return null
            val payload = line.removePrefix("data:").trim()
            if (payload.isEmpty() || payload == "[DONE]") return null
            return try {
                val json = JSONObject(payload)
                if (provider == "gemini") {
                    val parts = json.optJSONArray("candidates")
                        ?.optJSONObject(0)
                        ?.optJSONObject("content")
                        ?.optJSONArray("parts")
                        ?: return null
                    val sb = StringBuilder()
                    for (i in 0 until parts.length()) {
                        val p = parts.optJSONObject(i) ?: continue
                        if (p.optBoolean("thought", false)) continue
                        sb.append(p.optString("text"))
                    }
                    sb.toString().takeIf { it.isNotEmpty() }
                } else {
                    json.optJSONArray("choices")
                        ?.optJSONObject(0)
                        ?.optJSONObject("delta")
                        ?.optString("content")
                        ?.takeIf { it.isNotEmpty() }
                }
            } catch (_: Exception) {
                null
            }
        }
    }
    private fun systemPrompt(settings: NovaAppSettings, extraHint: String = ""): String = """
${NovaSystemPrompt.buildForSession(settings, isReconnect = false, extraTurnHint = extraHint)}

When a visual card, checklist, metrics, or quick actions genuinely helps clarity, you may append ONE fenced block using ```openui with a compact JSON object:
```openui
{
  "title": "Short card title",
  "components": [
    {"type": "metric", "label": "Label", "value": "Value", "delta": "+5%"},
    {"type": "badge", "label": "Status", "tone": "info|success|warning"},
    {"type": "list", "items": ["Step 1", "Step 2"]},
    {"type": "callout", "title": "Tip", "body": "Details", "tone": "info"},
    {"type": "action", "label": "Open Maps", "action": "deep_link|open_app|prompt", "value": "https://maps.google.com"}
  ]
}
```
Do not force a card on casual human chat.
""".trimIndent()

    suspend fun send(
        prompt: String,
        settings: NovaAppSettings,
        imageBase64: String? = null,
        imageMime: String = "image/jpeg",
        history: List<Pair<String, String>> = emptyList(),
        forcedProvider: String? = null,
    ): Result<AiReplyResult> = withContext(Dispatchers.IO) {
        val start = System.currentTimeMillis()
        val hasImage = !imageBase64.isNullOrBlank()
        val emo = EmotionEngine.analyzeUserUtterance(prompt)
        NovaStateHolder.setDetectedMood(emo.mood)
        val listeningCue = HumanPresence.observeUserMessage(prompt, settings.language, emo.mood)
        val roastCue = RoastManager.observeUserMessage(prompt, settings.banterLevel)
        val nightCue = NightModeManager.parseCommand(prompt)?.let { NightModeManager.applyCommand(it, settings.nightModeAuto) }.orEmpty()
        val turnHint = listOf(listeningCue, roastCue, nightCue).filter { it.isNotBlank() }.joinToString("\n")
        val sysText = systemPrompt(settings, turnHint)

        // 1. Optional standalone backend proxy (for friends APK without local API keys)
        val backendBase = settings.backendUrl.trim().trimEnd('/')
        if (backendBase.isNotEmpty()) {
            try {
                val historyJson = JSONArray()
                for ((role, text) in history.takeLast(14)) {
                    if (text.isBlank()) continue
                    historyJson.put(JSONObject().put("role", role).put("text", text))
                }
                val payload = JSONObject()
                    .put("prompt", prompt)
                    .put("system", sysText)
                    .put("preferred_provider", settings.preferredProvider)
                    .put("pin", settings.backendPin.trim())
                    .put("history", historyJson)
                    .apply {
                        if (!imageBase64.isNullOrBlank()) {
                            put("image_base64", imageBase64)
                            put("image_mime", imageMime)
                        }
                    }
                val authHeaders = buildMap {
                    if (settings.backendPin.isNotBlank()) put("X-Nova-Pin", settings.backendPin.trim())
                    if (settings.backendSessionToken.isNotBlank()) {
                        put("Authorization", "Bearer ${settings.backendSessionToken.trim()}")
                    }
                }
                val raw = postJson(
                    "$backendBase/api/chat",
                    payload.toString(),
                    authHeaders,
                    readTimeoutMs = 45_000,
                )
                val obj = JSONObject(raw)
                return@withContext Result.success(
                    AiReplyResult(
                        text = obj.optString("text", "No response returned."),
                        providerUsed = "${obj.optString("provider", "backend")}/${obj.optString("model", "")}",
                        latencyMs = System.currentTimeMillis() - start,
                    ),
                )
            } catch (e: Exception) {
                // Fall through to local keys if configured.
                if (settings.googleApiKey.isBlank() && settings.openRouterApiKey.isBlank() && settings.groqApiKey.isBlank()) {
                    return@withContext Result.failure(IllegalStateException("Backend error: ${e.message}"))
                }
            }
        }

        val ordered = buildProviderOrder(settings, requireVision = hasImage, forcedProvider = forcedProvider)
        if (ordered.isEmpty()) {
            return@withContext Result.failure(
                IllegalStateException("Add a Google, OpenRouter, or Groq API key (or Backend URL) in Settings → Keys."),
            )
        }

        val errors = mutableListOf<String>()
        for (provider in ordered) {
            try {
                val (reply, label) = when (provider) {
                    "gemini" -> callGemini(prompt, settings, imageBase64, imageMime, history, sysText)
                    "openrouter" -> callOpenAiCompat(
                        endpoint = "https://openrouter.ai/api/v1/chat/completions",
                        apiKey = settings.openRouterApiKey,
                        model = if (hasImage) "google/gemini-2.5-flash" else settings.openRouterModel,
                        prompt = prompt,
                        s = settings,
                        imageBase64 = imageBase64,
                        imageMime = imageMime,
                        history = history,
                        sysText = sysText,
                    ) to "openrouter"
                    "groq" -> callOpenAiCompat(
                        endpoint = "https://api.groq.com/openai/v1/chat/completions",
                        apiKey = settings.groqApiKey,
                        model = if (hasImage) "meta-llama/llama-4-scout-17b-16e-instruct" else settings.groqModel,
                        prompt = prompt,
                        s = settings,
                        imageBase64 = imageBase64,
                        imageMime = imageMime,
                        history = history,
                        sysText = sysText,
                    ) to "groq"
                    else -> error("Unknown provider")
                }
                return@withContext Result.success(
                    AiReplyResult(
                        text = reply,
                        providerUsed = label,
                        latencyMs = System.currentTimeMillis() - start,
                    ),
                )
            } catch (e: Exception) {
                errors.add("$provider: ${e.message}")
            }
        }
        Result.failure(IllegalStateException(errors.joinToString(" | ")))
    }

    private fun buildProviderOrder(
        s: NovaAppSettings,
        requireVision: Boolean = false,
        forcedProvider: String? = null,
    ): List<String> {
        val available = buildMap {
            if (s.googleApiKey.isNotBlank()) put("gemini", true)
            if (s.openRouterApiKey.isNotBlank()) put("openrouter", true)
            if (s.groqApiKey.isNotBlank()) put("groq", true)
        }.keys.toMutableList()
        val first = forcedProvider?.trim()?.lowercase()?.takeIf { it in available }
            ?: s.preferredProvider.takeIf { it in available }
            ?: (if (requireVision && "gemini" in available) "gemini" else null)
        if (first != null) {
            available.remove(first)
            available.add(0, first)
        }
        return available
    }

    private fun callGemini(
        prompt: String,
        s: NovaAppSettings,
        imageBase64: String? = null,
        imageMime: String = "image/jpeg",
        history: List<Pair<String, String>> = emptyList(),
        sysText: String = "",
    ): Pair<String, String> {
        val contents = JSONArray()
        for ((role, text) in history.takeLast(14)) {
            if (text.isBlank()) continue
            contents.put(
                JSONObject()
                    .put("role", if (role == "assistant") "model" else "user")
                    .put("parts", JSONArray().put(JSONObject().put("text", text))),
            )
        }
        val partsArray = JSONArray().put(JSONObject().put("text", prompt))
        if (!imageBase64.isNullOrBlank()) {
            partsArray.put(
                JSONObject().put(
                    "inlineData",
                    JSONObject()
                        .put("mimeType", imageMime)
                        .put("data", imageBase64),
                ),
            )
        }
        contents.put(
            JSONObject()
                .put("role", "user")
                .put("parts", partsArray),
        )
        val body = JSONObject()
            .put(
                "systemInstruction",
                JSONObject().put("parts", JSONArray().put(JSONObject().put("text", sysText.ifBlank { systemPrompt(s) }))),
            )
            .put("contents", contents)

        // Verified working fast models first, with full failover on 404/429/500/503/timeout.
        val candidates = listOf(
            "gemini-3.1-flash-lite",
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
            s.geminiModel.trim().removePrefix("models/"),
            "gemini-3.6-flash",
            "gemini-flash-latest",
        ).filter { it.isNotBlank() && !it.startsWith("gemini-2.") }.distinct()

        var lastError: Exception? = null
        for (modelId in candidates) {
            try {
                val url = "https://generativelanguage.googleapis.com/v1beta/models/$modelId:generateContent?key=${s.googleApiKey}"
                val raw = postJson(url, body.toString(), emptyMap(), readTimeoutMs = 16_000)
                val json = JSONObject(raw)
                val parts = json.optJSONArray("candidates")
                    ?.optJSONObject(0)
                    ?.optJSONObject("content")
                    ?.optJSONArray("parts")
                val sb = StringBuilder()
                if (parts != null) {
                    for (i in 0 until parts.length()) {
                        sb.append(parts.optJSONObject(i)?.optString("text").orEmpty())
                    }
                }
                return sb.toString().trim().ifEmpty { "No response returned." } to modelId
            } catch (e: Exception) {
                lastError = e
                val msg = e.message.orEmpty()
                val retryable = msg.contains("HTTP 404") ||
                    msg.contains("HTTP 429") ||
                    msg.contains("HTTP 500") ||
                    msg.contains("HTTP 503") ||
                    msg.contains("timed out", ignoreCase = true)
                if (!retryable) throw e
            }
        }
        throw lastError ?: IllegalStateException("No Gemini model responded")
    }

    private fun callOpenAiCompat(
        endpoint: String,
        apiKey: String,
        model: String,
        prompt: String,
        s: NovaAppSettings,
        imageBase64: String? = null,
        imageMime: String = "image/jpeg",
        history: List<Pair<String, String>> = emptyList(),
        sysText: String = "",
    ): String {
        val userContent: Any = if (!imageBase64.isNullOrBlank()) {
            JSONArray()
                .put(JSONObject().put("type", "text").put("text", prompt))
                .put(
                    JSONObject()
                        .put("type", "image_url")
                        .put("image_url", JSONObject().put("url", "data:$imageMime;base64,$imageBase64")),
                )
        } else {
            prompt
        }
        val messages = JSONArray().put(JSONObject().put("role", "system").put("content", sysText.ifBlank { systemPrompt(s) }))
        for ((role, text) in history.takeLast(14)) {
            if (text.isBlank()) continue
            messages.put(JSONObject().put("role", if (role == "assistant") "assistant" else "user").put("content", text))
        }
        messages.put(JSONObject().put("role", "user").put("content", userContent))
        val body = JSONObject()
            .put("model", model)
            .put("messages", messages)
        val raw = postJson(
            endpoint,
            body.toString(),
            mapOf("Authorization" to "Bearer $apiKey"),
            readTimeoutMs = 25_000,
        )
        val json = JSONObject(raw)
        return json.optJSONArray("choices")
            ?.optJSONObject(0)
            ?.optJSONObject("message")
            ?.optString("content")
            ?.trim()
            .orEmpty()
            .ifEmpty { "No response returned." }
    }

    /**
     * Streams incremental reply chunks via SSE (Gemini / OpenRouter / Groq) and falls
     * back cleanly to send() when using the backend proxy or if streaming is unavailable.
     */
    suspend fun stream(
        prompt: String,
        settings: NovaAppSettings,
        history: List<Pair<String, String>> = emptyList(),
        onDelta: suspend (String) -> Unit,
    ): Result<AiReplyResult> = withContext(Dispatchers.IO) {
        val start = System.currentTimeMillis()
        val emo = EmotionEngine.analyzeUserUtterance(prompt)
        NovaStateHolder.setDetectedMood(emo.mood)
        val listeningCue = HumanPresence.observeUserMessage(prompt, settings.language, emo.mood)
        val roastCue = RoastManager.observeUserMessage(prompt, settings.banterLevel)
        val nightCue = NightModeManager.parseCommand(prompt)?.let { NightModeManager.applyCommand(it, settings.nightModeAuto) }.orEmpty()
        val turnHint = listOf(listeningCue, roastCue, nightCue).filter { it.isNotBlank() }.joinToString("\n")
        val sysText = systemPrompt(settings, turnHint)

        // Backend proxy stays on standard non-streaming endpoint.
        if (settings.backendUrl.isNotBlank()) {
            val res = send(prompt, settings, history = history)
            res.onSuccess { onDelta(it.text) }
            return@withContext res
        }

        val ordered = buildProviderOrder(settings, requireVision = false)
        if (ordered.isEmpty()) {
            return@withContext send(prompt, settings, history = history)
        }

        for (provider in ordered) {
            try {
                val acc = StringBuilder()
                val label = when (provider) {
                    "gemini" -> streamGemini(prompt, settings, history, sysText) { chunk ->
                        acc.append(chunk)
                        onDelta(chunk)
                    }
                    "openrouter" -> streamOpenAiCompat(
                        endpoint = "https://openrouter.ai/api/v1/chat/completions",
                        apiKey = settings.openRouterApiKey,
                        model = settings.openRouterModel,
                        prompt = prompt,
                        history = history,
                        sysText = sysText,
                        providerLabel = "openrouter",
                    ) { chunk ->
                        acc.append(chunk)
                        onDelta(chunk)
                    }
                    "groq" -> streamOpenAiCompat(
                        endpoint = "https://api.groq.com/openai/v1/chat/completions",
                        apiKey = settings.groqApiKey,
                        model = settings.groqModel,
                        prompt = prompt,
                        history = history,
                        sysText = sysText,
                        providerLabel = "groq",
                    ) { chunk ->
                        acc.append(chunk)
                        onDelta(chunk)
                    }
                    else -> continue
                }
                if (acc.isNotEmpty()) {
                    return@withContext Result.success(
                        AiReplyResult(
                            text = acc.toString().trim(),
                            providerUsed = label,
                            latencyMs = System.currentTimeMillis() - start,
                        ),
                    )
                }
            } catch (_: Exception) {
                continue
            }
        }
        val fallback = send(prompt, settings, history = history)
        fallback.onSuccess { onDelta(it.text) }
        fallback
    }

    private suspend fun streamGemini(
        prompt: String,
        s: NovaAppSettings,
        history: List<Pair<String, String>>,
        sysText: String,
        onChunk: suspend (String) -> Unit,
    ): String {
        val contents = JSONArray()
        for ((role, text) in history.takeLast(14)) {
            if (text.isBlank()) continue
            contents.put(
                JSONObject()
                    .put("role", if (role == "assistant") "model" else "user")
                    .put("parts", JSONArray().put(JSONObject().put("text", text))),
            )
        }
        contents.put(
            JSONObject()
                .put("role", "user")
                .put("parts", JSONArray().put(JSONObject().put("text", prompt))),
        )
        val body = JSONObject()
            .put("systemInstruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", sysText))))
            .put("contents", contents)
            .toString()

        val candidates = listOf(
            "gemini-3.1-flash-lite",
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
            s.geminiModel.trim().removePrefix("models/"),
            "gemini-flash-latest",
        ).filter { it.isNotBlank() && !it.startsWith("gemini-2.") }.distinct()

        for (modelId in candidates) {
            val url = "https://generativelanguage.googleapis.com/v1beta/models/$modelId:streamGenerateContent?alt=sse&key=${s.googleApiKey}"
            val streamed = readSseStream(url, body, emptyMap(), "gemini", onChunk)
            if (streamed) return "$modelId • stream"
        }
        error("No Gemini streaming model responded")
    }

    private suspend fun streamOpenAiCompat(
        endpoint: String,
        apiKey: String,
        model: String,
        prompt: String,
        history: List<Pair<String, String>>,
        sysText: String,
        providerLabel: String,
        onChunk: suspend (String) -> Unit,
    ): String {
        val messages = JSONArray().put(JSONObject().put("role", "system").put("content", sysText))
        for ((role, text) in history.takeLast(14)) {
            if (text.isBlank()) continue
            messages.put(JSONObject().put("role", if (role == "assistant") "assistant" else "user").put("content", text))
        }
        messages.put(JSONObject().put("role", "user").put("content", prompt))
        val body = JSONObject()
            .put("model", model)
            .put("stream", true)
            .put("messages", messages)
            .toString()
        val ok = readSseStream(endpoint, body, mapOf("Authorization" to "Bearer $apiKey"), providerLabel, onChunk)
        if (!ok) error("$providerLabel stream returned empty response")
        return "$providerLabel • stream"
    }

    private suspend fun readSseStream(
        urlStr: String,
        body: String,
        extraHeaders: Map<String, String>,
        provider: String,
        onChunk: suspend (String) -> Unit,
    ): Boolean {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 10_000
            readTimeout = 30_000
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
            extraHeaders.forEach { (k, v) -> setRequestProperty(k, v) }
        }
        var emitted = false
        try {
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
            if (conn.responseCode !in 200..299) return false
            conn.inputStream.bufferedReader(Charsets.UTF_8).use { reader ->
                while (true) {
                    val line = reader.readLine() ?: break
                    val delta = parseSseDelta(provider, line) ?: continue
                    emitted = true
                    onChunk(delta)
                }
            }
            return emitted
        } finally {
            conn.disconnect()
        }
    }

    private fun postJson(
        urlStr: String,
        body: String,
        extraHeaders: Map<String, String>,
        readTimeoutMs: Int = 20_000,
    ): String {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 10_000
            readTimeout = readTimeoutMs
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
            extraHeaders.forEach { (k, v) -> setRequestProperty(k, v) }
        }
        try {
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val responseText = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = try {
                    val json = JSONObject(responseText)
                    val fastApiDetail = json.optString("detail").trim()
                    val errMsg = json.optJSONObject("error")?.optString("message").orEmpty().trim()
                    fastApiDetail.ifBlank { errMsg }.ifBlank { responseText.take(180) }
                } catch (_: Exception) {
                    responseText.take(180)
                }
                throw IllegalStateException("HTTP $code: $detail")
            }
            return responseText
        } finally {
            conn.disconnect()
        }
    }
}
