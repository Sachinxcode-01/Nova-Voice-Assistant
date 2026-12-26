package com.nova.assistant.livekit

import android.util.Base64
import com.nova.assistant.BuildConfig
import org.json.JSONObject
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Generates a short-lived HS256 LiveKit Access Token locally from the fixed
 * .env credentials injected into BuildConfig at build time.
 *
 * For public distribution APKs, prefer replacing this with a backend token endpoint
 * so LIVEKIT_API_SECRET is never packaged inside the APK.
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

    private fun base64Url(bytes: ByteArray): String =
        Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)
}
