package com.nova.assistant.auth

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.credentials.ClearCredentialStateRequest
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.ClearCredentialException
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.GetCredentialUnsupportedException
import androidx.credentials.exceptions.NoCredentialException
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.google.android.libraries.identity.googleid.GoogleIdTokenParsingException
import com.nova.assistant.BuildConfig
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
import java.util.Base64

data class GoogleIdTokenClaims(
    val subject: String,
    val email: String,
    val displayName: String,
    val photoUrl: String,
    val emailVerified: Boolean,
    val nonce: String,
    val expiresAtEpochSec: Long,
)

data class GoogleUserSession(
    val subject: String,
    val email: String,
    val displayName: String,
    val photoUrl: String,
    val idToken: String,
    val signedInAtMs: Long,
)

data class BackendAuthSession(
    val token: String,
    val expiresAtMs: Long,
)

data class BackendLiveKitSession(
    val url: String,
    val room: String,
    val identity: String,
    val token: String,
)

/**
 * Handles Sign in with Google via Android Credential Manager and Google ID tokens.
 * No Firebase or google-services.json required — only a Google Cloud Web OAuth Client ID.
 */
object GoogleAuthManager {
    private const val MAX_AVATAR_BYTES = 512 * 1024
    private const val CLIENT_ID_SUFFIX = ".apps.googleusercontent.com"

    fun validateClientId(raw: String): String? {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return null
        if (!trimmed.endsWith(CLIENT_ID_SUFFIX) || trimmed.length <= CLIENT_ID_SUFFIX.length) return null
        if (trimmed.any { it.isWhitespace() }) return null
        return trimmed
    }

    fun resolveEffectiveClientId(settings: NovaAppSettings): String =
        settings.googleWebClientId.trim().ifBlank { BuildConfig.GOOGLE_WEB_CLIENT_ID.trim() }

    fun isSafeAvatarUrl(raw: String): Boolean {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return false
        return trimmed.startsWith("https://", ignoreCase = true)
    }

    fun generateNonce(): String {
        val bytes = ByteArray(24)
        SecureRandom().nextBytes(bytes)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
    }

    internal fun findActivity(context: Context): Activity? {
        var current: Context? = context
        while (current is ContextWrapper) {
            if (current is Activity) return current
            current = current.baseContext
        }
        return null
    }

    /** Preserves Play Services diagnostic text when a cancellation masks a config error (e.g. 28444). */
    internal fun formatCancellationMessage(rawMessage: String?): String {
        val detail = rawMessage?.trim().orEmpty()
        if (detail.isEmpty() || detail.equals("activity is cancelled by the user.", ignoreCase = true) ||
            detail.equals("activity is cancelled by the user", ignoreCase = true)
        ) {
            return "Google sign-in cancelled. If the sheet closed on its own, verify the Android OAuth SHA-1 and OAuth consent screen in Google Cloud Console."
        }
        return "Google sign-in cancelled: ${detail.take(180)}"
    }

    /**
     * Decodes claims from a Google ID token JWT payload for local validation & UI display.
     * shortcut: client-side JWT claim decode only (no signature verification); verify idToken server-side when adding backend auth.
     */
    fun parseIdTokenClaims(
        idToken: String,
        expectedNonce: String? = null,
        nowEpochSec: Long = System.currentTimeMillis() / 1000L,
    ): Result<GoogleIdTokenClaims> {
        val parts = idToken.trim().split('.')
        if (parts.size != 3 || parts.any { it.isBlank() }) {
            return Result.failure(IllegalArgumentException("Invalid Google ID token format."))
        }
        val payloadJson = runCatching {
            val decoded = Base64.getUrlDecoder().decode(parts[1])
            JSONObject(String(decoded, Charsets.UTF_8))
        }.getOrElse {
            return Result.failure(IllegalArgumentException("Could not decode Google ID token."))
        }

        val sub = payloadJson.optString("sub").trim()
        if (sub.isEmpty()) {
            return Result.failure(IllegalArgumentException("Google ID token missing subject."))
        }

        val exp = payloadJson.optLong("exp", 0L)
        if (exp > 0L && exp < nowEpochSec) {
            return Result.failure(IllegalStateException("Google ID token has expired. Please sign in again."))
        }

        val tokenNonce = payloadJson.optString("nonce").trim()
        if (!expectedNonce.isNullOrBlank() && tokenNonce != expectedNonce.trim()) {
            return Result.failure(SecurityException("Sign-in verification failed. Please try again."))
        }

        val picture = payloadJson.optString("picture").trim()
        return Result.success(
            GoogleIdTokenClaims(
                subject = sub,
                email = payloadJson.optString("email").trim(),
                displayName = payloadJson.optString("name").trim(),
                photoUrl = if (isSafeAvatarUrl(picture)) picture else "",
                emailVerified = payloadJson.optBoolean("email_verified", false),
                nonce = tokenNonce,
                expiresAtEpochSec = exp,
            ),
        )
    }

    suspend fun signIn(
        activityContext: Context,
        rawWebClientId: String,
        useAlternateSheet: Boolean = false,
    ): Result<GoogleUserSession> {
        val clientId = validateClientId(rawWebClientId)
            ?: return Result.failure(
                IllegalArgumentException(
                    "Set a valid Google Web OAuth Client ID ending in $CLIENT_ID_SUFFIX.",
                ),
            )

        val hostContext: Context = findActivity(activityContext) ?: activityContext
        val credentialManager = CredentialManager.create(hostContext)
        val primary = executeCredentialSignIn(
            credentialManager = credentialManager,
            hostContext = hostContext,
            clientId = clientId,
            useGoogleIdOption = useAlternateSheet,
        )
        if (primary.session != null || useAlternateSheet || !primary.canFallback) {
            return primary.toResult()
        }
        return executeCredentialSignIn(
            credentialManager = credentialManager,
            hostContext = hostContext,
            clientId = clientId,
            useGoogleIdOption = true,
        ).toResult()
    }

    private data class CredentialAttempt(
        val session: GoogleUserSession? = null,
        val error: Throwable? = null,
        val canFallback: Boolean = false,
    ) {
        fun toResult(): Result<GoogleUserSession> =
            if (session != null) Result.success(session)
            else Result.failure(error ?: IllegalStateException("Google sign-in failed."))
    }

    private suspend fun executeCredentialSignIn(
        credentialManager: CredentialManager,
        hostContext: Context,
        clientId: String,
        useGoogleIdOption: Boolean,
    ): CredentialAttempt {
        val nonce = generateNonce()
        val option = if (useGoogleIdOption) {
            GetGoogleIdOption.Builder()
                .setServerClientId(clientId)
                .setFilterByAuthorizedAccounts(false)
                .setAutoSelectEnabled(false)
                .setNonce(nonce)
                .build()
        } else {
            GetSignInWithGoogleOption.Builder(clientId)
                .setNonce(nonce)
                .build()
        }
        val request = GetCredentialRequest.Builder()
            .addCredentialOption(option)
            .build()

        return try {
            val response = credentialManager.getCredential(
                context = hostContext,
                request = request,
            )
            val credential = response.credential
            if (credential !is CustomCredential ||
                credential.type != GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
            ) {
                return CredentialAttempt(
                    error = IllegalStateException("Unsupported credential returned by Google."),
                )
            }

            val googleCred = GoogleIdTokenCredential.createFrom(credential.data)
            val claims = parseIdTokenClaims(
                idToken = googleCred.idToken,
                expectedNonce = nonce,
            ).getOrElse { return CredentialAttempt(error = it) }

            val email = claims.email.ifBlank { googleCred.id.trim() }
            if (email.isBlank()) {
                return CredentialAttempt(
                    error = IllegalStateException("Google account did not return an email address."),
                )
            }
            val displayName = googleCred.displayName?.trim().orEmpty()
                .ifBlank { claims.displayName }
                .ifBlank { email.substringBefore('@') }
            val photoUrl = googleCred.profilePictureUri?.toString().orEmpty()
                .takeIf { isSafeAvatarUrl(it) }
                ?: claims.photoUrl

            CredentialAttempt(
                session = GoogleUserSession(
                    subject = claims.subject,
                    email = email,
                    displayName = displayName,
                    photoUrl = photoUrl,
                    idToken = googleCred.idToken,
                    signedInAtMs = System.currentTimeMillis(),
                ),
            )
        } catch (e: GetCredentialCancellationException) {
            CredentialAttempt(
                error = IllegalStateException(formatCancellationMessage(e.message)),
                canFallback = false,
            )
        } catch (_: NoCredentialException) {
            CredentialAttempt(
                error = IllegalStateException(
                    "No Google account available. Add a Google account on this device or check OAuth SHA-1 setup.",
                ),
                canFallback = true,
            )
        } catch (_: GetCredentialUnsupportedException) {
            CredentialAttempt(
                error = IllegalStateException("Google Sign-In requires Google Play Services on this device."),
                canFallback = false,
            )
        } catch (_: GoogleIdTokenParsingException) {
            CredentialAttempt(
                error = IllegalStateException("Received an invalid Google ID token."),
                canFallback = false,
            )
        } catch (e: GetCredentialException) {
            val hint = e.message?.take(180)?.takeIf { it.isNotBlank() }
                ?: "Check your Web Client ID and Android OAuth SHA-1 in Google Cloud Console."
            CredentialAttempt(
                error = IllegalStateException("Google sign-in failed (${e.type.substringAfterLast('.')}): $hint"),
                canFallback = true,
            )
        } catch (e: Exception) {
            CredentialAttempt(
                error = IllegalStateException(e.message ?: "Google sign-in failed."),
                canFallback = false,
            )
        }
    }

    suspend fun verifyWithBackend(
        backendUrl: String,
        idToken: String,
    ): Result<BackendAuthSession> = withContext(Dispatchers.IO) {
        val base = backendUrl.trim().trimEnd('/')
        if (base.isEmpty()) {
            return@withContext Result.failure(IllegalArgumentException("Backend URL is not configured."))
        }
        try {
            val body = JSONObject().put("id_token", idToken.trim()).toString()
            val (code, text) = postJson("$base/api/auth/google", body, emptyMap())
            val json = runCatching { JSONObject(text) }.getOrNull()
            if (code == 404) {
                return@withContext Result.failure(
                    IllegalStateException("Backend is missing /api/auth/google. Redeploy nova_backend to Render."),
                )
            }
            if (code !in 200..299) {
                val detail = json?.optString("detail").orEmpty().ifBlank { "HTTP $code" }
                return@withContext Result.failure(IllegalStateException(detail))
            }
            val token = json?.optString("session_token").orEmpty().trim()
            if (token.isEmpty()) {
                return@withContext Result.failure(IllegalStateException("Server did not return a session token."))
            }
            val expiresIn = json?.optLong("expires_in", 0L) ?: 0L
            val expiresAtMs = System.currentTimeMillis() + expiresIn * 1000L
            Result.success(BackendAuthSession(token = token, expiresAtMs = expiresAtMs))
        } catch (e: Exception) {
            Result.failure(IllegalStateException(e.message ?: "Could not reach the Nova backend."))
        }
    }

    /**
     * Exchanges a still-valid Nova session token for a fresh one (sliding session),
     * so long-lived installs keep backend access without re-running Google sign-in.
     */
    suspend fun refreshBackendSession(
        backendUrl: String,
        sessionToken: String,
    ): Result<BackendAuthSession> = withContext(Dispatchers.IO) {
        val base = backendUrl.trim().trimEnd('/')
        if (base.isEmpty()) {
            return@withContext Result.failure(IllegalArgumentException("Backend URL is not configured."))
        }
        if (sessionToken.isBlank()) {
            return@withContext Result.failure(IllegalArgumentException("No session token available to refresh."))
        }
        try {
            val (code, text) = postJson(
                "$base/api/auth/refresh",
                "{}",
                mapOf("Authorization" to "Bearer ${sessionToken.trim()}"),
            )
            val json = runCatching { JSONObject(text) }.getOrNull()
            if (code == 404) {
                return@withContext Result.failure(
                    IllegalStateException("Backend is missing /api/auth/refresh. Redeploy nova_backend to Render."),
                )
            }
            if (code !in 200..299) {
                val detail = json?.optString("detail").orEmpty().ifBlank { "HTTP $code" }
                return@withContext Result.failure(IllegalStateException(detail))
            }
            val token = json?.optString("session_token").orEmpty().trim()
            if (token.isEmpty()) {
                return@withContext Result.failure(IllegalStateException("Server did not return a refreshed session token."))
            }
            val expiresIn = json?.optLong("expires_in", 0L) ?: 0L
            Result.success(
                BackendAuthSession(
                    token = token,
                    expiresAtMs = System.currentTimeMillis() + expiresIn * 1000L,
                ),
            )
        } catch (e: Exception) {
            Result.failure(IllegalStateException(e.message ?: "Could not reach the Nova backend."))
        }
    }

    /**
     * Re-establishes a backend session: first via a sliding refresh, then by re-verifying
     * the stored Google ID token. Used to recover after the backend was unreachable at sign-in.
     */
    suspend fun revalidateBackendSession(
        backendUrl: String,
        sessionToken: String,
        googleIdToken: String,
    ): Result<BackendAuthSession> {
        if (sessionToken.isNotBlank()) {
            val refreshed = refreshBackendSession(backendUrl, sessionToken)
            if (refreshed.isSuccess) return refreshed
        }
        if (googleIdToken.isNotBlank()) {
            return verifyWithBackend(backendUrl, googleIdToken)
        }
        return Result.failure(IllegalStateException("Sign in with Google again to refresh your session."))
    }

    /** Persists only the refreshed backend session, keeping the local Google identity intact. */
    fun persistBackendSession(configStore: NovaConfigStore, backendSession: BackendAuthSession) {
        configStore.update {
            it.copy(
                backendSessionToken = backendSession.token,
                backendSessionExpiresAtMs = backendSession.expiresAtMs,
            )
        }
    }

    suspend fun fetchLiveKitToken(
        backendUrl: String,
        sessionToken: String,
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
        if (sessionToken.isBlank() && cleanPin.isEmpty()) {
            return@withContext Result.failure(IllegalStateException("Sign in with Google or set your Backend Access PIN in Settings → System."))
        }
        try {
            val body = JSONObject()
                .put("room", room)
                .put("identity", identity)
                .put("name", name)
                .put("pin", cleanPin)
                .toString()
            val headers = buildMap {
                if (sessionToken.isNotBlank()) put("Authorization", "Bearer ${sessionToken.trim()}")
                if (cleanPin.isNotEmpty()) put("X-Nova-Pin", cleanPin)
            }
            val (code, text) = postJson("$base/api/livekit/token", body, headers)
            val json = runCatching { JSONObject(text) }.getOrNull()
            if (code == 404) {
                return@withContext Result.failure(
                    IllegalStateException("Backend is missing /api/auth/google. Redeploy nova_backend to Render."),
                )
            }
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
        }
    }

    private fun postJson(
        url: String,
        body: String,
        headers: Map<String, String>,
    ): Pair<Int, String> {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 10_000
            readTimeout = 20_000
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
            headers.forEach { (k, v) -> setRequestProperty(k, v) }
        }
        try {
            conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            return code to text
        } finally {
            conn.disconnect()
        }
    }

    fun persistSession(
        configStore: NovaConfigStore,
        session: GoogleUserSession,
        backendSession: BackendAuthSession? = null,
    ) {
        configStore.update { current ->
            val nextOwnerName = if (current.ownerName.isBlank() || current.ownerName == "Boss") {
                session.displayName
            } else {
                current.ownerName
            }
            current.copy(
                ownerName = nextOwnerName,
                googleAccountEmail = session.email,
                googleAccountName = session.displayName,
                googleAccountPhotoUrl = session.photoUrl,
                googleAccountSub = session.subject,
                googleIdToken = session.idToken,
                googleSignedInAtMs = session.signedInAtMs,
                backendSessionToken = backendSession?.token ?: "",
                backendSessionExpiresAtMs = backendSession?.expiresAtMs ?: 0L,
            )
        }
    }

    suspend fun signOut(context: Context, configStore: NovaConfigStore): Result<Unit> {
        val clearResult = try {
            CredentialManager.create(context).clearCredentialState(ClearCredentialStateRequest())
            Result.success(Unit)
        } catch (e: ClearCredentialException) {
            Result.failure(e)
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            configStore.update {
                it.copy(
                    googleAccountEmail = "",
                    googleAccountName = "",
                    googleAccountPhotoUrl = "",
                    googleAccountSub = "",
                    googleIdToken = "",
                    googleSignedInAtMs = 0L,
                    backendSessionToken = "",
                    backendSessionExpiresAtMs = 0L,
                )
            }
        }
        return clearResult
    }

    suspend fun loadProfileAvatar(url: String): Bitmap? = withContext(Dispatchers.IO) {
        if (!isSafeAvatarUrl(url)) return@withContext null
        var conn: HttpURLConnection? = null
        try {
            conn = (URL(url).openConnection() as HttpURLConnection).apply {
                connectTimeout = 5_000
                readTimeout = 5_000
                instanceFollowRedirects = true
                requestMethod = "GET"
            }
            if (conn.responseCode !in 200..299) return@withContext null
            conn.inputStream.use { stream ->
                val buffer = java.io.ByteArrayOutputStream()
                val chunk = ByteArray(8 * 1024)
                var total = 0
                while (true) {
                    val read = stream.read(chunk)
                    if (read <= 0) break
                    total += read
                    if (total > MAX_AVATAR_BYTES) return@withContext null
                    buffer.write(chunk, 0, read)
                }
                val bytes = buffer.toByteArray()
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            }
        } catch (_: Exception) {
            null
        } finally {
            conn?.disconnect()
        }
    }
}
