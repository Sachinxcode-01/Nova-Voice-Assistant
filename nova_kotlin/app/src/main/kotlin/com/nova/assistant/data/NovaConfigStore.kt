package com.nova.assistant.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.nova.assistant.BuildConfig
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

enum class OrbEdition(val id: String, val label: String, val tagline: String) {
    NEURAL("neural", "Neural Nebula", "3D particle dust cloud & neural synapses"),
    PRISM("prism", "Quantum Prism", "Geodesic lattice & harmonic rings"),
    SINGULARITY("singularity", "Singularity", "Accretion disk & relativistic halo"),
    HEART("heart", "Heart Pulse", "Warm harmonic pulse particle field"),
    AETHER("aether", "Aether Matrix", "Radial spectrum matrix & ring array"),
    SENTINEL("sentinel", "Sentinel Core", "Cybernetic wireframe visor core");

    companion object {
        fun fromId(id: String?): OrbEdition =
            entries.firstOrNull { it.id == id } ?: NEURAL
    }
}

data class NovaThemeSpec(
    val id: String,
    val label: String,
    val hex: Long,
)

val kNovaThemes = listOf(
    NovaThemeSpec("arc", "Arc Cyan", 0xFF3EE6FF),
    NovaThemeSpec("ultron", "Nova Red", 0xFFFF2A1F),
    NovaThemeSpec("neon", "Neon Blue", 0xFF2F9BFF),
    NovaThemeSpec("crimson", "Crimson", 0xFFFF4D5E),
    NovaThemeSpec("gold", "Solar Gold", 0xFFF59E0B),
    NovaThemeSpec("emerald", "Emerald", 0xFF3DFFA8),
    NovaThemeSpec("violet", "Violet", 0xFFB388FF),
    NovaThemeSpec("sapphire", "Sapphire", 0xFF38BDF8),
    NovaThemeSpec("rose", "Heart Rose", 0xFFFF4D8D),
    NovaThemeSpec("aurora", "Aurora Mint", 0xFF00F5D4),
)

data class NovaAppSettings(
    val assistantName: String = BuildConfig.DEFAULT_ASSISTANT_NAME,
    val ownerName: String = "Sachin K",
    val homeCity: String = BuildConfig.DEFAULT_HOME_CITY,
    val language: String = "hinglish",
    val kannadaStyle: String = "auto", // auto | bengaluru | mysuru | uttara | coastal | kundapura | kanglish | formal | janapada
    val orbEdition: OrbEdition = OrbEdition.NEURAL,
    val themeId: String = "arc",
    val preferredProvider: String = "gemini", // gemini | openrouter | groq
    val geminiModel: String = "gemini-3.1-flash-lite",
    val liveModel: String = "gemini-3.8-live",
    val voiceName: String = "Leda",
    val openRouterModel: String = "google/gemini-2.5-flash",
    val groqModel: String = "llama-3.3-70b-versatile",
    val nightModeAuto: Boolean = true,
    val speakingPace: String = "slow", // slow | natural | brisk
    val idleCheckInEnabled: Boolean = true,
    val banterLevel: String = "balanced", // off | subtle | balanced | playful
    val wakeWordEnabled: Boolean = false,
    val smartNotifReadEnabled: Boolean = false,
    val smartNotifHeadphonesOnly: Boolean = true,
    val callAssistantEnabled: Boolean = true,
    val missedCallReminderEnabled: Boolean = true,
    val quickRejectMessage: String = "Busy right now, I'll call you back soon.",
    val userVerificationEnabled: Boolean = true,
    val oneTimeVerifyMode: Boolean = true, // Verify face & voice once; update anytime later
    val autoVoiceDetectEnabled: Boolean = true,
    val autoCameraVerifyEnabled: Boolean = true,
    val autoCameraOnStartEnabled: Boolean = false,
    val livenessCheckEnabled: Boolean = true,
    val strictOwnerMode: Boolean = false,
    val securityLevel: String = "balanced", // relaxed | balanced | strict
    val ownerPinHash: String = "",
    val verifySessionTtlMin: Int = 0, // 0 = never expire (one-time), 5 | 15 | 30 minutes
    val helpMaxEnabled: Boolean = false,
    val helpMaxTrigger: String = "Help Nova",
    val helpMaxTrustedNumbers: String = "",
    val helpMaxAutoCallBack: Boolean = true,
    val helpMaxSirenEnabled: Boolean = false,
    val helpMaxLiveTrackEnabled: Boolean = true,
    val autoConnectLiveKit: Boolean = false,
    val acceptedTerms: Boolean = false,
    val customRoomName: String = "nova-mobile-room",
    val backendUrl: String = BuildConfig.NOVA_BACKEND_URL,
    val backendPin: String = "",
    val googleApiKey: String = "",
    val openRouterApiKey: String = "",
    val groqApiKey: String = "",
    val googleWebClientId: String = BuildConfig.GOOGLE_WEB_CLIENT_ID,
    val googleAccountEmail: String = "",
    val googleAccountName: String = "",
    val googleAccountPhotoUrl: String = "",
    val googleAccountSub: String = "",
    val googleIdToken: String = "",
    val googleSignedInAtMs: Long = 0L,
    val backendSessionToken: String = "",
    val backendSessionExpiresAtMs: Long = 0L,
) {
    /** True when no standalone backend is configured, or a non-expired session token is present. */
    val isBackendSessionValid: Boolean
        get() = backendUrl.isBlank() || (
            backendSessionToken.isNotBlank() && backendSessionExpiresAtMs > System.currentTimeMillis()
        )

    /** True when a backend is configured and the stored session token has expired. */
    val isBackendSessionExpired: Boolean
        get() = backendUrl.isNotBlank() && backendSessionToken.isNotBlank() &&
            backendSessionExpiresAtMs <= System.currentTimeMillis()

    /** True when a backend session should be refreshed soon (within 3 days of expiry). */
    val isBackendSessionStale: Boolean
        get() = backendUrl.isNotBlank() && backendSessionToken.isNotBlank() &&
            backendSessionExpiresAtMs - System.currentTimeMillis() < 3L * 24 * 60 * 60 * 1000

    /**
     * True once a Google account is signed in locally. Backend verification is tracked
     * separately via [isBackendSessionValid] so sign-in never depends on server uptime.
     */
    val isGoogleSignedIn: Boolean
        get() = googleAccountEmail.isNotBlank() && googleAccountSub.isNotBlank()
}

/**
 * Stores user API keys encrypted via Android KeyStore (AES-256-GCM) and
 * UI/assistant preferences in SharedPreferences.
 */
class NovaConfigStore(context: Context) {
    companion object {
        const val PREFS_NAME = "nova_config_v2"
        const val KEY_HELP_MAX_ENABLED = "helpMaxEnabled"
        const val KEY_HELP_MAX_TRIGGER = "helpMaxTrigger"
        const val KEY_HELP_MAX_TRUSTED = "helpMaxTrustedNumbers"
        const val KEY_HELP_MAX_AUTO_CALL = "helpMaxAutoCallBack"
        const val KEY_HELP_MAX_SIREN = "helpMaxSirenEnabled"
        const val KEY_HELP_MAX_LIVE_TRACK = "helpMaxLiveTrackEnabled"
        const val DEFAULT_HELP_MAX_TRIGGER = "Help Nova"
    }

    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val keyAlias = "nova_keystore_aes_v1"

    private val _settings = MutableStateFlow(load())
    val settings: StateFlow<NovaAppSettings> = _settings.asStateFlow()

    val hasBuiltInLiveKit: Boolean
        get() = BuildConfig.LIVEKIT_URL.isNotBlank() &&
            BuildConfig.LIVEKIT_API_KEY.isNotBlank() &&
            BuildConfig.LIVEKIT_API_SECRET.isNotBlank()

    fun update(transform: (NovaAppSettings) -> NovaAppSettings) {
        val next = transform(_settings.value)
        save(next)
        _settings.value = next
    }

    fun clearAllData() {
        prefs.edit().clear().apply()
        NovaHistoryStore.clearAll()
        OwnerVerificationStore.clearAll()
        _settings.value = NovaAppSettings()
    }

    private fun load(): NovaAppSettings = NovaAppSettings(
        assistantName = prefs.getString("assistantName", BuildConfig.DEFAULT_ASSISTANT_NAME)
            ?: BuildConfig.DEFAULT_ASSISTANT_NAME,
        ownerName = prefs.getString("ownerName", BuildConfig.DEFAULT_OWNER_NAME)
            ?: BuildConfig.DEFAULT_OWNER_NAME,
        homeCity = prefs.getString("homeCity", BuildConfig.DEFAULT_HOME_CITY)
            ?: BuildConfig.DEFAULT_HOME_CITY,
        language = prefs.getString("language", "hinglish") ?: "hinglish",
        kannadaStyle = prefs.getString("kannadaStyle", "auto") ?: "auto",
        orbEdition = OrbEdition.fromId(prefs.getString("orbEdition", OrbEdition.NEURAL.id)),
        themeId = prefs.getString("themeId", "arc") ?: "arc",
        preferredProvider = prefs.getString("preferredProvider", "gemini") ?: "gemini",
        geminiModel = (prefs.getString("geminiModel", "gemini-3.1-flash-lite") ?: "gemini-3.1-flash-lite")
            .let { if (it.startsWith("gemini-2.") || it == "gemini-3.6-flash") "gemini-3.1-flash-lite" else it },
        liveModel = (prefs.getString("liveModel", "gemini-3.8-live") ?: "gemini-3.8-live")
            .let { if (it.startsWith("gemini-2.5-")) "gemini-3.8-live" else it },
        voiceName = "Leda",
        openRouterModel = prefs.getString("openRouterModel", "google/gemini-2.5-flash")
            ?: "google/gemini-2.5-flash",
        groqModel = prefs.getString("groqModel", "llama-3.3-70b-versatile")
            ?: "llama-3.3-70b-versatile",
        nightModeAuto = prefs.getBoolean("nightModeAuto", true),
        speakingPace = prefs.getString("speakingPace", "slow") ?: "slow",
        idleCheckInEnabled = prefs.getBoolean("idleCheckInEnabled", true),
        banterLevel = prefs.getString("banterLevel", "balanced") ?: "balanced",
        wakeWordEnabled = prefs.getBoolean("wakeWordEnabled", false),
        smartNotifReadEnabled = prefs.getBoolean("smartNotifReadEnabled", false),
        smartNotifHeadphonesOnly = prefs.getBoolean("smartNotifHeadphonesOnly", true),
        callAssistantEnabled = prefs.getBoolean("callAssistantEnabled", true),
        missedCallReminderEnabled = prefs.getBoolean("missedCallReminderEnabled", true),
        quickRejectMessage = prefs.getString("quickRejectMessage", "Busy right now, I'll call you back soon.")
            ?: "Busy right now, I'll call you back soon.",
        userVerificationEnabled = prefs.getBoolean("userVerificationEnabled", true),
        oneTimeVerifyMode = prefs.getBoolean("oneTimeVerifyMode", true),
        autoVoiceDetectEnabled = prefs.getBoolean("autoVoiceDetectEnabled", true),
        autoCameraVerifyEnabled = prefs.getBoolean("autoCameraVerifyEnabled", true),
        autoCameraOnStartEnabled = prefs.getBoolean("autoCameraOnStartEnabled", false),
        livenessCheckEnabled = prefs.getBoolean("livenessCheckEnabled", true),
        strictOwnerMode = prefs.getBoolean("strictOwnerMode", false),
        securityLevel = prefs.getString("securityLevel", "balanced") ?: "balanced",
        ownerPinHash = prefs.getString("ownerPinHash", "") ?: "",
        verifySessionTtlMin = prefs.getInt("verifySessionTtlMin", 0),
        helpMaxEnabled = prefs.getBoolean(KEY_HELP_MAX_ENABLED, false),
        helpMaxTrigger = prefs.getString(KEY_HELP_MAX_TRIGGER, DEFAULT_HELP_MAX_TRIGGER)
            ?.trim()?.ifEmpty { DEFAULT_HELP_MAX_TRIGGER }
            ?.let { if (it.equals("Help Max", ignoreCase = true)) DEFAULT_HELP_MAX_TRIGGER else it }
            ?: DEFAULT_HELP_MAX_TRIGGER,
        helpMaxTrustedNumbers = prefs.getString(KEY_HELP_MAX_TRUSTED, "") ?: "",
        helpMaxAutoCallBack = prefs.getBoolean(KEY_HELP_MAX_AUTO_CALL, true),
        helpMaxSirenEnabled = prefs.getBoolean(KEY_HELP_MAX_SIREN, false),
        helpMaxLiveTrackEnabled = prefs.getBoolean(KEY_HELP_MAX_LIVE_TRACK, true),
        autoConnectLiveKit = prefs.getBoolean("autoConnectLiveKit", false),
        acceptedTerms = prefs.getBoolean("acceptedTerms", false),
        customRoomName = prefs.getString("customRoomName", "nova-mobile-room") ?: "nova-mobile-room",
        backendUrl = (prefs.getString("backendUrl", null)?.trim()?.ifBlank { BuildConfig.NOVA_BACKEND_URL })
            ?: BuildConfig.NOVA_BACKEND_URL,
        backendPin = decrypt(prefs.getString("enc_backend_pin", "")),
        googleApiKey = decrypt(prefs.getString("enc_google_key", "")),
        openRouterApiKey = decrypt(prefs.getString("enc_openrouter_key", "")),
        groqApiKey = decrypt(prefs.getString("enc_groq_key", "")),
        googleWebClientId = prefs.getString("googleWebClientId", BuildConfig.GOOGLE_WEB_CLIENT_ID)
            ?.ifBlank { BuildConfig.GOOGLE_WEB_CLIENT_ID } ?: BuildConfig.GOOGLE_WEB_CLIENT_ID,
        googleAccountEmail = decrypt(prefs.getString("enc_google_account_email", "")),
        googleAccountName = prefs.getString("googleAccountName", "") ?: "",
        googleAccountPhotoUrl = prefs.getString("googleAccountPhotoUrl", "") ?: "",
        googleAccountSub = decrypt(prefs.getString("enc_google_account_sub", "")),
        googleIdToken = decrypt(prefs.getString("enc_google_id_token", "")),
        googleSignedInAtMs = prefs.getLong("googleSignedInAtMs", 0L),
        backendSessionToken = decrypt(prefs.getString("enc_backend_session_token", "")),
        backendSessionExpiresAtMs = prefs.getLong("backendSessionExpiresAtMs", 0L),
    )

    private fun save(s: NovaAppSettings) {
        prefs.edit()
            .putString("assistantName", s.assistantName.trim().ifEmpty { "Nova AI" })
            .putString("ownerName", s.ownerName.trim().ifEmpty { "Boss" })
            .putString("homeCity", s.homeCity.trim().ifEmpty { "Pune" })
            .putString("language", s.language)
            .putString("kannadaStyle", s.kannadaStyle)
            .putString("orbEdition", s.orbEdition.id)
            .putString("themeId", s.themeId)
            .putString("preferredProvider", s.preferredProvider)
            .putString("geminiModel", s.geminiModel)
            .putString("liveModel", s.liveModel)
            .putString("voiceName", "Leda")
            .putString("openRouterModel", s.openRouterModel)
            .putString("groqModel", s.groqModel)
            .putBoolean("nightModeAuto", s.nightModeAuto)
            .putString("speakingPace", s.speakingPace)
            .putBoolean("idleCheckInEnabled", s.idleCheckInEnabled)
            .putString("banterLevel", s.banterLevel)
            .putBoolean("wakeWordEnabled", s.wakeWordEnabled)
            .putBoolean("smartNotifReadEnabled", s.smartNotifReadEnabled)
            .putBoolean("smartNotifHeadphonesOnly", s.smartNotifHeadphonesOnly)
            .putBoolean("callAssistantEnabled", s.callAssistantEnabled)
            .putBoolean("missedCallReminderEnabled", s.missedCallReminderEnabled)
            .putString("quickRejectMessage", s.quickRejectMessage.trim().ifEmpty { "Busy right now, I'll call you back soon." })
            .putBoolean("userVerificationEnabled", s.userVerificationEnabled)
            .putBoolean("oneTimeVerifyMode", s.oneTimeVerifyMode)
            .putBoolean("autoVoiceDetectEnabled", s.autoVoiceDetectEnabled)
            .putBoolean("autoCameraVerifyEnabled", s.autoCameraVerifyEnabled)
            .putBoolean("autoCameraOnStartEnabled", s.autoCameraOnStartEnabled)
            .putBoolean("livenessCheckEnabled", s.livenessCheckEnabled)
            .putBoolean("strictOwnerMode", s.strictOwnerMode)
            .putString("securityLevel", s.securityLevel)
            .putString("ownerPinHash", s.ownerPinHash)
            .putInt("verifySessionTtlMin", s.verifySessionTtlMin)
            .putBoolean(KEY_HELP_MAX_ENABLED, s.helpMaxEnabled)
            .putString(KEY_HELP_MAX_TRIGGER, s.helpMaxTrigger.trim().ifEmpty { DEFAULT_HELP_MAX_TRIGGER })
            .putString(KEY_HELP_MAX_TRUSTED, s.helpMaxTrustedNumbers.trim())
            .putBoolean(KEY_HELP_MAX_AUTO_CALL, s.helpMaxAutoCallBack)
            .putBoolean(KEY_HELP_MAX_SIREN, s.helpMaxSirenEnabled)
            .putBoolean(KEY_HELP_MAX_LIVE_TRACK, s.helpMaxLiveTrackEnabled)
            .putBoolean("autoConnectLiveKit", s.autoConnectLiveKit)
            .putBoolean("acceptedTerms", s.acceptedTerms)
            .putString("customRoomName", s.customRoomName.trim().ifEmpty { "nova-mobile-room" })
            .putString("backendUrl", s.backendUrl.trim())
            .putString("enc_backend_pin", encrypt(s.backendPin.trim()))
            .putString("enc_google_key", encrypt(s.googleApiKey.trim()))
            .putString("enc_openrouter_key", encrypt(s.openRouterApiKey.trim()))
            .putString("enc_groq_key", encrypt(s.groqApiKey.trim()))
            .putString("googleWebClientId", s.googleWebClientId.trim())
            .putString("enc_google_account_email", encrypt(s.googleAccountEmail.trim()))
            .putString("googleAccountName", s.googleAccountName.trim())
            .putString("googleAccountPhotoUrl", s.googleAccountPhotoUrl.trim())
            .putString("enc_google_account_sub", encrypt(s.googleAccountSub.trim()))
            .putString("enc_google_id_token", encrypt(s.googleIdToken.trim()))
            .putLong("googleSignedInAtMs", s.googleSignedInAtMs)
            .putString("enc_backend_session_token", encrypt(s.backendSessionToken.trim()))
            .putLong("backendSessionExpiresAtMs", s.backendSessionExpiresAtMs)
            .apply()
    }

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = ks.getKey(keyAlias, null)
        if (existing is SecretKey) return existing
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(
                keyAlias,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return gen.generateKey()
    }

    private fun encrypt(plain: String): String {
        if (plain.isEmpty()) return ""
        return try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val iv = cipher.iv
            val enc = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
            Base64.encodeToString(iv + enc, Base64.NO_WRAP)
        } catch (_: Exception) {
            ""
        }
    }

    private fun decrypt(encoded: String?): String {
        if (encoded.isNullOrBlank()) return ""
        return try {
            val blob = Base64.decode(encoded, Base64.NO_WRAP)
            if (blob.size < 13) return ""
            val iv = blob.copyOfRange(0, 12)
            val data = blob.copyOfRange(12, blob.size)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, iv))
            String(cipher.doFinal(data), Charsets.UTF_8)
        } catch (_: Exception) {
            ""
        }
    }
}
