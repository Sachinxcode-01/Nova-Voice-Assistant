package com.nova.assistant.livekit

import android.util.Base64
import com.nova.assistant.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

data class BackendLiveKitSession(
    val url: String,
    val room: String,
    val identity: String,
    val token: String,
)

/**
 * Generates a short-lived HS256 LiveKit Access Token locally from the fixed
 * .env credentials injected into BuildConfig at build time (debug only), or
 * requests one from the optional standalone nova_backend/ endpoint.
 */
object LiveKitTokenGenerator {
    fun hasBuiltInCredentials(): Boolean =
        BuildConfig.LIVEKIT_URL.isNotBlank() &&
            BuildConfig.LIVEKIT_API_KEY.isNotBlank() &&
            BuildConfig.LIVEKIT_API_SECRET.isNotBlank()

    fun generateAccessToken(
        roomName: String = "nova-mobile-room",
        identity: String = "android-user",
        ttlSeconds: Long = 3600L,
    ): String {
        val apiKey = BuildConfig.LIVEKIT_API_KEY
        val apiSecret = BuildConfig.LIVEKIT_API_SECRET
        require(apiKey.isNotBlank() && apiSecret.isNotBlank()) {
            "LiveKit credentials not bundled from .env"
        }

        val now = System.currentTimeMillis() / 1000L
        val header = JSONObject()
            .put("alg", "HS256")
            .put("typ", "JWT")

        val videoGrant = JSONObject()
            .put("room", roomName)
            .put("roomJoin", true)
            .put("canPublish", true)
            .put("canSubscribe", true)
            .put("canPublishData", true)

        val payload = JSONObject()
            .put("iss", apiKey)
            .put("sub", identity)
            .put("name", "Nova Android")
            .put("nbf", now - 10)
            .put("exp", now + ttlSeconds)
            .put("video", videoGrant)

        val encodedHeader = base64Url(header.toString().toByteArray(Charsets.UTF_8))
        val encodedPayload = base64Url(payload.toString().toByteArray(Charsets.UTF_8))
        val signingInput = "$encodedHeader.$encodedPayload"

        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(apiSecret.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        val signature = base64Url(mac.doFinal(signingInput.toByteArray(Charsets.UTF_8)))
        return "$signingInput.$signature"
    }

    suspend fun fetchBackendLiveKitToken(
        backendUrl: String,
        room: String,
        identity: String,
        name: String,
        pin: String = "",
    ): Result<BackendLiveKitSession> = withContext(Dispatchers.IO) {
        val base = backendUrl.trim().trimEnd('/')
        if (base.isEmpty()) {
            return@withContext Result.failure(IllegalArgumentException("Backend URL is not configured."))
        }
        val cleanPin = pin.trim()
        var conn: HttpURLConnection? = null
        try {
            val body = JSONObject()
                .put("room", room)
                .put("identity", identity)
                .put("name", name)
                .put("pin", cleanPin)
                .toString()
            conn = (URL("$base/api/livekit/token").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 10_000
                readTimeout = 25_000
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
                if (cleanPin.isNotEmpty()) setRequestProperty("X-Nova-Pin", cleanPin)
            }
            conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            val json = runCatching { JSONObject(text) }.getOrNull()
            if (code !in 200..299) {
                val detail = json?.optString("detail").orEmpty().ifBlank { "HTTP $code" }
                return@withContext Result.failure(IllegalStateException(detail))
            }
            val token = json?.optString("token").orEmpty().trim()
            val url = json?.optString("url").orEmpty().trim()
            if (token.isEmpty() || url.isEmpty()) {
                return@withContext Result.failure(IllegalStateException("Server did not return a LiveKit token."))
            }
            Result.success(
                BackendLiveKitSession(
                    url = url,
                    room = json?.optString("room", room) ?: room,
                    identity = json?.optString("identity", identity) ?: identity,
                    token = token,
                ),
            )
        } catch (e: Exception) {
            Result.failure(IllegalStateException(e.message ?: "Could not reach the Nova backend."))
        } finally {
            conn?.disconnect()
        }
    }

    private fun base64Url(bytes: ByteArray): String =
        Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)
}
