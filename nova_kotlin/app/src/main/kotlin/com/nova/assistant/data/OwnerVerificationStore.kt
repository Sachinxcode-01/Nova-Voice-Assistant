package com.nova.assistant.data

import android.content.Context
import android.graphics.Bitmap
import android.util.Log
import com.nova.assistant.verification.FaceEnrollmentResult
import com.nova.assistant.verification.FaceSignature
import com.nova.assistant.verification.OwnerFaceDetector
import com.nova.assistant.verification.OwnerVoiceDetector
import com.nova.assistant.verification.VoiceSampleCapture
import com.nova.assistant.verification.Voiceprint
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

enum class SpeakerIdentity(val label: String) {
    UNENROLLED("Unenrolled"),
    OWNER("Owner Verified"),
    KNOWN_USER("Known User"),
    UNKNOWN("Guest / Unknown"),
}

data class EnrolledUserProfile(
    val id: String = UUID.randomUUID().toString(),
    val name: String,
    val isOwner: Boolean = false,
    val photoPath: String = "",
    val voiceClipPath: String = "",
    val voiceWaveform: List<Float> = emptyList(),
    val faceSignature: FaceSignature? = null,
    val voiceprint: Voiceprint? = null,
    val updatedAtMs: Long = System.currentTimeMillis(),
) {
    val hasPhoto: Boolean get() = photoPath.isNotBlank() && File(photoPath).exists()
    val hasFace: Boolean get() = faceSignature != null
    val hasVoice: Boolean get() = voiceprint != null
    val hasVoiceClip: Boolean get() = voiceClipPath.isNotBlank() && File(voiceClipPath).exists()
    val voiceSamples: Int get() = voiceprint?.sampleCount ?: 0

    fun toJson(): JSONObject = JSONObject()
        .put("id", id)
        .put("name", name)
        .put("isOwner", isOwner)
        .put("photoPath", photoPath)
        .put("voiceClipPath", voiceClipPath)
        .put("voiceWaveform", JSONArray().apply { voiceWaveform.forEach { put(it.toDouble()) } })
        .put("updatedAtMs", updatedAtMs)
        .apply {
            if (faceSignature != null) put("faceSignature", faceSignature.toJson())
            if (voiceprint != null) put("voiceprint", voiceprint.toJson())
        }

    companion object {
        fun fromJson(obj: JSONObject): EnrolledUserProfile {
            val waveArr = obj.optJSONArray("voiceWaveform")
            val wave = if (waveArr != null) {
                List(waveArr.length()) { i -> waveArr.optDouble(i, 0.1).toFloat().coerceIn(0.05f, 1f) }
            } else {
                emptyList()
            }
            return EnrolledUserProfile(
                id = obj.optString("id", UUID.randomUUID().toString()),
                name = obj.optString("name", "User"),
                isOwner = obj.optBoolean("isOwner", false),
                photoPath = obj.optString("photoPath", ""),
                voiceClipPath = obj.optString("voiceClipPath", ""),
                voiceWaveform = wave,
                faceSignature = FaceSignature.fromJson(obj.optJSONObject("faceSignature")),
                voiceprint = Voiceprint.fromJson(obj.optJSONObject("voiceprint")),
                updatedAtMs = obj.optLong("updatedAtMs", 0L),
            )
        }
    }
}

data class VerificationState(
    val identity: SpeakerIdentity = SpeakerIdentity.UNENROLLED,
    val displayName: String = "",
    val confidencePct: Int = 0,
    val livenessPct: Int = 0,
    val livenessPassed: Boolean = true,
    val livenessNote: String = "",
    val method: String = "", // "face" | "realtime_face" | "auto_camera" | "voice" | "ai_vision" | "manual" | "pin"
    val verifiedAtMs: Long = 0L,
    val sessionExpiresAtMs: Long = 0L, // 0 = no expiry
) {
    val isOwnerVerified: Boolean get() = identity == SpeakerIdentity.OWNER
    fun isSessionActive(nowMs: Long = System.currentTimeMillis()): Boolean =
        isOwnerVerified && (sessionExpiresAtMs == 0L || nowMs < sessionExpiresAtMs)
    fun remainingSec(nowMs: Long = System.currentTimeMillis()): Int =
        if (sessionExpiresAtMs <= 0L) -1
        else ((sessionExpiresAtMs - nowMs) / 1000L).toInt().coerceAtLeast(0)
}

data class VerificationAuditEntry(
    val id: String = UUID.randomUUID().toString(),
    val identity: SpeakerIdentity,
    val name: String,
    val method: String,
    val confidencePct: Int,
    val tsMs: Long = System.currentTimeMillis(),
) {
    fun toJson(): JSONObject = JSONObject()
        .put("id", id)
        .put("identity", identity.name)
        .put("name", name)
        .put("method", method)
        .put("confidencePct", confidencePct)
        .put("tsMs", tsMs)

    companion object {
        fun fromJson(obj: JSONObject): VerificationAuditEntry {
            val idEnum = runCatching { SpeakerIdentity.valueOf(obj.optString("identity")) }
                .getOrDefault(SpeakerIdentity.UNKNOWN)
            return VerificationAuditEntry(
                id = obj.optString("id", UUID.randomUUID().toString()),
                identity = idEnum,
                name = obj.optString("name", "Unknown"),
                method = obj.optString("method", "voice"),
                confidencePct = obj.optInt("confidencePct", 0),
                tsMs = obj.optLong("tsMs", 0L),
            )
        }
    }
}

data class OwnerVerificationSnapshot(
    val profiles: List<EnrolledUserProfile> = emptyList(),
    val state: VerificationState = VerificationState(),
    val auditLog: List<VerificationAuditEntry> = emptyList(),
    val lastCapturePath: String = "",
    val lastUnknownPath: String = "",
    val lastUnknownAtMs: Long = 0L,
    val failedAttempts: Int = 0,
    val lockoutUntilMs: Long = 0L,
    val autoCheckRequestedAtMs: Long = 0L,
    val oneTimeOwnerVerified: Boolean = false,
) {
    val ownerProfile: EnrolledUserProfile? get() = profiles.firstOrNull { it.isOwner }
    val guestProfiles: List<EnrolledUserProfile> get() = profiles.filterNot { it.isOwner }
    val hasAnyEnrollment: Boolean get() = profiles.any { it.hasFace || it.hasVoice }
    val hasOwnerFaceAndVoice: Boolean
        get() = ownerProfile?.let { it.hasFace && it.hasVoice } == true
    val isLockedOut: Boolean get() = System.currentTimeMillis() < lockoutUntilMs
    val lockoutRemainingSec: Int
        get() = ((lockoutUntilMs - System.currentTimeMillis()) / 1000L).toInt().coerceAtLeast(0)
}

/**
 * Process-wide persistent store for owner & known-user face photos, trained WAV voice clips,
 * waveform previews, voiceprints, live speaker state, liveness results, intruder snapshots,
 * failed-attempt lockout, and verification audit logs.
 * All biometric data remains strictly on-device under filesDir/owner_verification/.
 */
object OwnerVerificationStore {
    private const val DIR_NAME = "owner_verification"
    private const val FILE_NAME = "owner_verification_v1.json"
    private const val MAX_AUDIT = 16
    private const val MAX_FAILED_ATTEMPTS = 3
    private const val LOCKOUT_DURATION_MS = 60_000L
    private const val FACE_MATCH_THRESHOLD = 0.62f
    private const val VOICE_MATCH_THRESHOLD = 0.66f

    private val lock = Any()
    private var dir: File? = null

    private val _snapshot = MutableStateFlow(OwnerVerificationSnapshot())
    val snapshot: StateFlow<OwnerVerificationSnapshot> = _snapshot.asStateFlow()

    fun init(context: Context) {
        synchronized(lock) {
            if (dir != null) return
            dir = File(context.applicationContext.filesDir, DIR_NAME).apply { mkdirs() }
            _snapshot.value = readFromDisk()
        }
    }

    fun ensureOwnerProfile(ownerName: String): EnrolledUserProfile = synchronized(lock) {
        val clean = ownerName.trim().ifEmpty { "Owner" }
        val existing = _snapshot.value.ownerProfile
        if (existing != null) {
            if (existing.name != clean) {
                val updated = existing.copy(name = clean)
                replaceProfile(updated)
                return updated
            }
            return existing
        }
        val created = EnrolledUserProfile(id = "owner", name = clean, isOwner = true)
        mutate { s -> s.copy(profiles = listOf(created) + s.profiles) }
        created
    }

    fun addUserProfile(name: String): EnrolledUserProfile = synchronized(lock) {
        val clean = name.trim().ifEmpty { "Guest" }
        val user = EnrolledUserProfile(name = clean, isOwner = false)
        mutate { s -> s.copy(profiles = s.profiles + user) }
        user
    }

    fun deleteUserProfile(userId: String) = synchronized(lock) {
        val target = _snapshot.value.profiles.firstOrNull { it.id == userId && !it.isOwner } ?: return
        runCatching { if (target.photoPath.isNotBlank()) File(target.photoPath).delete() }
        runCatching { if (target.voiceClipPath.isNotBlank()) File(target.voiceClipPath).delete() }
        mutate { s -> s.copy(profiles = s.profiles.filterNot { it.id == userId }) }
    }

    fun saveProfilePhoto(
        userId: String,
        bitmap: Bitmap,
        fallbackName: String = "Owner",
        preserveUserCrop: Boolean = false,
    ): FaceEnrollmentResult? {
        val baseDir = synchronized(lock) { dir } ?: return null
        val target = synchronized(lock) {
            _snapshot.value.profiles.firstOrNull { it.id == userId }
                ?: if (userId == "owner") ensureOwnerProfile(fallbackName) else return null
        }
        val destFile = File(baseDir, "${target.id}_${System.currentTimeMillis()}.jpg")
        val oldPath = target.photoPath
        val result = OwnerFaceDetector.enrollAndSave(bitmap, destFile, preserveUserCrop = preserveUserCrop)
        synchronized(lock) {
            val updated = target.copy(
                photoPath = result.savedPhotoPath,
                faceSignature = result.signature,
                updatedAtMs = System.currentTimeMillis(),
            )
            replaceProfile(updated)
            if (target.isOwner) {
                val st = VerificationState(
                    identity = SpeakerIdentity.OWNER,
                    displayName = updated.name,
                    confidencePct = if (result.faceDetected) 100 else 85,
                    livenessPassed = true,
                    method = "photo_saved",
                    verifiedAtMs = System.currentTimeMillis(),
                )
                mutate { s ->
                    s.copy(
                        state = st,
                        failedAttempts = 0,
                        lockoutUntilMs = 0L,
                        auditLog = (listOf(
                            VerificationAuditEntry(
                                identity = st.identity,
                                name = st.displayName,
                                method = if (result.faceDetected) "Face Enrolled" else "Photo Enrolled",
                                confidencePct = st.confidencePct,
                            ),
                        ) + s.auditLog).take(MAX_AUDIT),
                    )
                }
            }
        }
        if (oldPath.isNotBlank() && oldPath != result.savedPhotoPath) {
            runCatching { File(oldPath).delete() }
        }
        return result
    }

    /** Deletes the saved profile photo & face signature for [userId], keeping voiceprint intact. */
    fun deleteProfilePhoto(userId: String): Boolean = synchronized(lock) {
        val target = _snapshot.value.profiles.firstOrNull { it.id == userId } ?: return false
        if (target.photoPath.isNotBlank()) {
            runCatching { File(target.photoPath).delete() }
        }
        val updated = target.copy(
            photoPath = "",
            faceSignature = null,
            updatedAtMs = System.currentTimeMillis(),
        )
        replaceProfile(updated)
        mutate { s ->
            val nextState = if (target.isOwner && !updated.hasVoice) {
                VerificationState(identity = SpeakerIdentity.UNENROLLED, method = "photo_deleted")
            } else {
                s.state
            }
            s.copy(
                state = nextState,
                auditLog = (listOf(
                    VerificationAuditEntry(
                        identity = nextState.identity,
                        name = target.name,
                        method = "Photo Deleted",
                        confidencePct = 0,
                    ),
                ) + s.auditLog).take(MAX_AUDIT),
            )
        }
        true
    }

    /** Saves trained voiceprint AND playable WAV audio clip + waveform preview. */
    fun saveVoiceSampleCapture(
        userId: String,
        capture: VoiceSampleCapture,
        fallbackName: String = "Owner",
    ): EnrolledUserProfile? {
        val baseDir = synchronized(lock) { dir } ?: return null
        val clipFile = File(baseDir, "${userId}_voice_${System.currentTimeMillis()}.wav")
        val oldClip = synchronized(lock) {
            _snapshot.value.profiles.firstOrNull { it.id == userId }?.voiceClipPath.orEmpty()
        }
        val savedPath = runCatching {
            OwnerVoiceDetector.saveWavFile(capture.pcmBytes, clipFile)
        }.getOrDefault("")

        val updated = synchronized(lock) {
            val target = _snapshot.value.profiles.firstOrNull { it.id == userId }
                ?: if (userId == "owner") ensureOwnerProfile(fallbackName) else return null
            val merged = OwnerVoiceDetector.mergeVoiceprint(target.voiceprint, capture.voiceprint)
            val next = target.copy(
                voiceprint = merged,
                voiceClipPath = savedPath.ifBlank { target.voiceClipPath },
                voiceWaveform = capture.waveform,
                updatedAtMs = System.currentTimeMillis(),
            )
            replaceProfile(next)
            recordState(
                identity = if (next.isOwner) SpeakerIdentity.OWNER else SpeakerIdentity.KNOWN_USER,
                name = next.name,
                confidencePct = 100,
                method = "voice_trained",
            )
            next
        }
        if (oldClip.isNotBlank() && oldClip != savedPath && savedPath.isNotBlank()) {
            runCatching { File(oldClip).delete() }
        }
        return updated
    }

    fun clearVoiceprint(userId: String) = synchronized(lock) {
        val target = _snapshot.value.profiles.firstOrNull { it.id == userId } ?: return
        runCatching { if (target.voiceClipPath.isNotBlank()) File(target.voiceClipPath).delete() }
        replaceProfile(
            target.copy(
                voiceprint = null,
                voiceClipPath = "",
                voiceWaveform = emptyList(),
                updatedAtMs = System.currentTimeMillis(),
            ),
        )
    }

    /**
     * Local visual face verification with lightweight liveness/anti-spoof check,
     * last-capture saving, failed-attempt tracking, and intruder alert snapshots.
     */
    fun verifyFace(
        bitmap: Bitmap,
        method: String = "face",
        checkLiveness: Boolean = true,
    ): VerificationState {
        val baseDir = synchronized(lock) { dir }
        val lastCapture = if (baseDir != null) {
            runCatching {
                OwnerFaceDetector.saveThumbnail(bitmap, File(baseDir, "last_capture.jpg"))
            }.getOrDefault("")
        } else ""

        val snap = _snapshot.value
        val enrolled = snap.profiles.filter { it.faceSignature != null }
        if (enrolled.isEmpty()) {
            return VerificationState(identity = SpeakerIdentity.UNENROLLED, method = method)
        }

        val liveness = if (checkLiveness) OwnerFaceDetector.assessLiveness(bitmap) else null
        val probe = OwnerFaceDetector.extractSignature(bitmap)
        var bestUser: EnrolledUserProfile? = null
        var bestScore = 0f
        for (p in enrolled) {
            val score = OwnerFaceDetector.matchScore(probe, p.faceSignature!!)
            if (score > bestScore) {
                bestScore = score
                bestUser = p
            }
        }
        val pct = (bestScore * 100f).toInt().coerceIn(0, 100)
        val liveOk = liveness?.passed ?: true
        val matched = bestUser != null && bestScore >= FACE_MATCH_THRESHOLD && liveOk
        val identity = when {
            matched && bestUser!!.isOwner -> SpeakerIdentity.OWNER
            matched -> SpeakerIdentity.KNOWN_USER
            else -> SpeakerIdentity.UNKNOWN
        }
        val name = when {
            matched -> bestUser!!.name
            !liveOk -> "Spoof/Blurry Frame"
            else -> "Unknown"
        }

        var unknownPath = snap.lastUnknownPath
        var unknownAt = snap.lastUnknownAtMs
        if (identity == SpeakerIdentity.UNKNOWN && baseDir != null) {
            unknownPath = runCatching {
                OwnerFaceDetector.saveThumbnail(bitmap, File(baseDir, "last_unknown.jpg"))
            }.getOrDefault(unknownPath)
            unknownAt = System.currentTimeMillis()
        }

        return synchronized(lock) {
            val st = recordState(
                identity = identity,
                name = name,
                confidencePct = pct,
                method = method,
                livenessPct = liveness?.scorePct ?: 100,
                livenessPassed = liveOk,
                livenessNote = liveness?.reason.orEmpty(),
            )
            mutate { s ->
                val failures = if (identity == SpeakerIdentity.OWNER) 0
                else if (identity == SpeakerIdentity.UNKNOWN) s.failedAttempts + 1
                else s.failedAttempts
                val lockout = if (failures >= MAX_FAILED_ATTEMPTS) {
                    System.currentTimeMillis() + LOCKOUT_DURATION_MS
                } else if (identity == SpeakerIdentity.OWNER) {
                    0L
                } else {
                    s.lockoutUntilMs
                }
                s.copy(
                    lastCapturePath = lastCapture.ifBlank { s.lastCapturePath },
                    lastUnknownPath = unknownPath,
                    lastUnknownAtMs = unknownAt,
                    failedAttempts = failures,
                    lockoutUntilMs = lockout,
                )
            }
            st
        }
    }

    /** Saves session expiry TTL in minutes when verifying owner (0 = one-time / never expire). */
    @Volatile
    var sessionTtlMin: Int = 0

    fun setSessionTtlMinutes(min: Int) {
        sessionTtlMin = min.coerceAtLeast(0)
        // Switching to One-Time (0) clears any active expiry timer immediately.
        if (sessionTtlMin == 0) {
            synchronized(lock) {
                val st = _snapshot.value.state
                if (st.isOwnerVerified && st.sessionExpiresAtMs > 0L) {
                    mutate { s -> s.copy(state = st.copy(sessionExpiresAtMs = 0L)) }
                }
            }
        }
    }

    /** Matches a live camera FaceSignature against all enrolled profiles without mutating state. */
    fun bestFaceMatch(probe: FaceSignature): Pair<EnrolledUserProfile?, Float> {
        val enrolled = _snapshot.value.profiles.filter { it.faceSignature != null }
        var bestUser: EnrolledUserProfile? = null
        var bestScore = 0f
        for (p in enrolled) {
            val s = OwnerFaceDetector.matchScore(probe, p.faceSignature!!)
            if (s > bestScore) {
                bestScore = s
                bestUser = p
            }
        }
        return bestUser to bestScore
    }

    /** Records an instant owner lock so sensitive actions require fresh verification. */
    fun lockNow() = synchronized(lock) {
        val ownerName = _snapshot.value.ownerProfile?.name ?: "Owner"
        val st = VerificationState(
            identity = SpeakerIdentity.UNKNOWN,
            displayName = "Locked",
            confidencePct = 0,
            method = "manual_lock",
            verifiedAtMs = System.currentTimeMillis(),
            sessionExpiresAtMs = 0L,
        )
        mutate { s ->
            s.copy(
                state = st,
                auditLog = (listOf(
                    VerificationAuditEntry(
                        identity = SpeakerIdentity.UNKNOWN,
                        name = ownerName,
                        method = "Locked Manually",
                        confidencePct = 0,
                    ),
                ) + s.auditLog).take(MAX_AUDIT),
            )
        }
    }

    /** Checks session expiry and automatically locks back if TTL has passed. */
    fun refreshIfExpired(nowMs: Long = System.currentTimeMillis()): Boolean = synchronized(lock) {
        val st = _snapshot.value.state
        if (st.isOwnerVerified && st.sessionExpiresAtMs > 0L && nowMs >= st.sessionExpiresAtMs) {
            val locked = st.copy(
                identity = SpeakerIdentity.UNKNOWN,
                displayName = "Session Expired",
                confidencePct = 0,
                method = "expired",
                sessionExpiresAtMs = 0L,
            )
            mutate { s -> s.copy(state = locked) }
            true
        } else {
            false
        }
    }

    /** Fast local voice verification against Owner & all enrolled user voiceprints. */
    fun verifyVoice(probe: Voiceprint, logAudit: Boolean = true): VerificationState {
        val snap = _snapshot.value
        val enrolled = snap.profiles.filter { it.voiceprint != null }
        if (enrolled.isEmpty()) {
            return VerificationState(identity = SpeakerIdentity.UNENROLLED, method = "voice")
        }
        var bestUser: EnrolledUserProfile? = null
        var bestScore = 0f
        for (p in enrolled) {
            val score = OwnerVoiceDetector.matchScore(probe, p.voiceprint!!)
            if (score > bestScore) {
                bestScore = score
                bestUser = p
            }
        }
        val pct = (bestScore * 100f).toInt().coerceIn(0, 100)
        val matched = bestUser != null && bestScore >= VOICE_MATCH_THRESHOLD
        val identity = when {
            matched && bestUser!!.isOwner -> SpeakerIdentity.OWNER
            matched -> SpeakerIdentity.KNOWN_USER
            else -> SpeakerIdentity.UNKNOWN
        }
        val name = if (matched) bestUser!!.name else "Unknown"
        return recordState(identity, name, pct, "voice", logAudit = logAudit)
    }

    fun recordState(
        identity: SpeakerIdentity,
        name: String,
        confidencePct: Int,
        method: String,
        logAudit: Boolean = true,
        livenessPct: Int = 100,
        livenessPassed: Boolean = true,
        livenessNote: String = "",
    ): VerificationState = synchronized(lock) {
        val now = System.currentTimeMillis()
        val expiresAt = if (identity == SpeakerIdentity.OWNER && sessionTtlMin > 0) {
            now + sessionTtlMin * 60_000L
        } else {
            0L
        }
        val st = VerificationState(
            identity = identity,
            displayName = name,
            confidencePct = confidencePct.coerceIn(0, 100),
            livenessPct = livenessPct.coerceIn(0, 100),
            livenessPassed = livenessPassed,
            livenessNote = livenessNote,
            method = method,
            verifiedAtMs = now,
            sessionExpiresAtMs = expiresAt,
        )
        mutate { s ->
            val shouldLog = logAudit && (
                s.auditLog.isEmpty() ||
                    s.auditLog.first().identity != identity ||
                    s.auditLog.first().name != name ||
                    method != "voice" ||
                    System.currentTimeMillis() - s.auditLog.first().tsMs > 20_000L
                )
            val nextFailures = if (identity == SpeakerIdentity.OWNER) 0 else s.failedAttempts
            val nextLockout = if (identity == SpeakerIdentity.OWNER) 0L else s.lockoutUntilMs
            val nextOneTime = s.oneTimeOwnerVerified || (identity == SpeakerIdentity.OWNER && method != "manual_lock")
            s.copy(
                state = st,
                failedAttempts = nextFailures,
                lockoutUntilMs = nextLockout,
                oneTimeOwnerVerified = nextOneTime,
                auditLog = if (shouldLog) {
                    (listOf(
                        VerificationAuditEntry(
                            identity = identity,
                            name = name.ifBlank { identity.label },
                            method = method,
                            confidencePct = st.confidencePct,
                        ),
                    ) + s.auditLog).take(MAX_AUDIT)
                } else {
                    s.auditLog
                },
            )
        }
        st
    }

    fun unlockWithPin(ownerName: String) {
        recordState(
            identity = SpeakerIdentity.OWNER,
            name = ownerName.ifBlank { "Owner" },
            confidencePct = 100,
            method = "pin",
        )
    }

    fun clearAlertSnapshot() = synchronized(lock) {
        val path = _snapshot.value.lastUnknownPath
        if (path.isNotBlank()) runCatching { File(path).delete() }
        mutate { s -> s.copy(lastUnknownPath = "", lastUnknownAtMs = 0L, failedAttempts = 0, lockoutUntilMs = 0L) }
    }

    fun setManualActiveUser(profile: EnrolledUserProfile) {
        recordState(
            identity = if (profile.isOwner) SpeakerIdentity.OWNER else SpeakerIdentity.KNOWN_USER,
            name = profile.name,
            confidencePct = 100,
            method = "manual",
        )
    }

    fun formatPromptBlock(enabled: Boolean, securityLevel: String): String {
        if (!enabled) return ""
        refreshIfExpired()
        val snap = _snapshot.value
        if (!snap.hasAnyEnrollment) {
            return "[SPEAKER VERIFICATION: Not yet enrolled. Mention verification only if asked.]"
        }
        val st = snap.state
        val ownerName = snap.ownerProfile?.name ?: "Owner"
        val strict = securityLevel == "strict"
        val balanced = securityLevel == "balanced" || strict
        val knownList = snap.guestProfiles.joinToString(", ") { it.name }.ifBlank { "none" }
        val lockNote = if (snap.isLockedOut) " SECURITY LOCKOUT ACTIVE (${snap.lockoutRemainingSec}s remaining) — refuse ALL sensitive actions until Owner verifies via PIN or face." else ""
        return when (st.identity) {
            SpeakerIdentity.OWNER ->
                "[SPEAKER VERIFICATION: VERIFIED OWNER ($ownerName, ${st.confidencePct}% via ${st.method}). Full owner access. Known users: $knownList.$lockNote]"
            SpeakerIdentity.KNOWN_USER ->
                "[SPEAKER VERIFICATION: KNOWN GUEST (${st.displayName}, ${st.confidencePct}% via ${st.method}) — NOT the owner ($ownerName). Be respectful and address them as ${st.displayName}.${if (balanced) " Do NOT reveal $ownerName's private memories, notes, or reminders." else ""}${if (strict) " Do NOT run calls, WhatsApp, SMS, or orders without owner unlock." else ""}$lockNote]"
            SpeakerIdentity.UNKNOWN ->
                "[SPEAKER VERIFICATION: UNVERIFIED / UNKNOWN SPEAKER (${st.confidencePct}% via ${st.method}) — NOT verified as owner ($ownerName). Stay polite and careful.${if (balanced) " Protect $ownerName's private notes, memories, and reminders." else ""}${if (strict) " Refuse calls, messages, orders, and sensitive actions until Owner verifies." else ""}$lockNote]"
            SpeakerIdentity.UNENROLLED ->
                "[SPEAKER VERIFICATION: Active — awaiting voice/face verification against owner ($ownerName).$lockNote]"
        }
    }

    fun clearAll() = synchronized(lock) {
        _snapshot.value = OwnerVerificationSnapshot()
        dir?.listFiles()?.forEach { runCatching { it.delete() } }
    }

    private fun replaceProfile(updated: EnrolledUserProfile) {
        mutate { s ->
            val exists = s.profiles.any { it.id == updated.id }
            val next = if (exists) s.profiles.map { if (it.id == updated.id) updated else it }
            else s.profiles + updated
            s.copy(profiles = next)
        }
    }

    private fun mutate(transform: (OwnerVerificationSnapshot) -> OwnerVerificationSnapshot) {
        val next = transform(_snapshot.value)
        _snapshot.value = next
        writeToDisk(next)
    }

    private fun writeToDisk(s: OwnerVerificationSnapshot) {
        val baseDir = dir ?: return
        try {
            val root = JSONObject()
            val profArr = JSONArray()
            s.profiles.forEach { profArr.put(it.toJson()) }
            root.put("profiles", profArr)
            root.put(
                "state",
                JSONObject()
                    .put("identity", s.state.identity.name)
                    .put("displayName", s.state.displayName)
                    .put("confidencePct", s.state.confidencePct)
                    .put("livenessPct", s.state.livenessPct)
                    .put("livenessPassed", s.state.livenessPassed)
                    .put("livenessNote", s.state.livenessNote)
                    .put("method", s.state.method)
                    .put("verifiedAtMs", s.state.verifiedAtMs)
                    .put("sessionExpiresAtMs", s.state.sessionExpiresAtMs),
            )
            val logArr = JSONArray()
            s.auditLog.forEach { logArr.put(it.toJson()) }
            root.put("auditLog", logArr)
            root.put("lastCapturePath", s.lastCapturePath)
            root.put("lastUnknownPath", s.lastUnknownPath)
            root.put("lastUnknownAtMs", s.lastUnknownAtMs)
            root.put("failedAttempts", s.failedAttempts)
            root.put("lockoutUntilMs", s.lockoutUntilMs)
            root.put("oneTimeOwnerVerified", s.oneTimeOwnerVerified)

            val file = File(baseDir, FILE_NAME)
            val tmp = File(baseDir, "$FILE_NAME.tmp")
            tmp.writeText(root.toString(), Charsets.UTF_8)
            tmp.renameTo(file)
        } catch (e: Exception) {
            Log.w("OwnerVerificationStore", "Failed to persist owner verification snapshot.", e)
        }
    }

    private fun readFromDisk(): OwnerVerificationSnapshot {
        val baseDir = dir ?: return OwnerVerificationSnapshot()
        val file = File(baseDir, FILE_NAME)
        if (!file.exists()) return OwnerVerificationSnapshot()
        return try {
            val root = JSONObject(file.readText(Charsets.UTF_8))
            val profiles = mutableListOf<EnrolledUserProfile>()
            root.optJSONArray("profiles")?.let { arr ->
                for (i in 0 until arr.length()) {
                    arr.optJSONObject(i)?.let { profiles.add(EnrolledUserProfile.fromJson(it)) }
                }
            }
            val so = root.optJSONObject("state")
            val state = if (so != null) {
                VerificationState(
                    identity = runCatching { SpeakerIdentity.valueOf(so.optString("identity")) }
                        .getOrDefault(SpeakerIdentity.UNENROLLED),
                    displayName = so.optString("displayName"),
                    confidencePct = so.optInt("confidencePct", 0),
                    livenessPct = so.optInt("livenessPct", 100),
                    livenessPassed = so.optBoolean("livenessPassed", true),
                    livenessNote = so.optString("livenessNote"),
                    method = so.optString("method"),
                    verifiedAtMs = so.optLong("verifiedAtMs", 0L),
                    sessionExpiresAtMs = so.optLong("sessionExpiresAtMs", 0L),
                )
            } else {
                VerificationState()
            }
            val logs = mutableListOf<VerificationAuditEntry>()
            root.optJSONArray("auditLog")?.let { arr ->
                for (i in 0 until arr.length()) {
                    arr.optJSONObject(i)?.let { logs.add(VerificationAuditEntry.fromJson(it)) }
                }
            }
            OwnerVerificationSnapshot(
                profiles = profiles,
                state = state,
                auditLog = logs,
                lastCapturePath = root.optString("lastCapturePath"),
                lastUnknownPath = root.optString("lastUnknownPath"),
                lastUnknownAtMs = root.optLong("lastUnknownAtMs", 0L),
                failedAttempts = root.optInt("failedAttempts", 0),
                lockoutUntilMs = root.optLong("lockoutUntilMs", 0L),
                oneTimeOwnerVerified = root.optBoolean("oneTimeOwnerVerified", false),
            )
        } catch (_: Exception) {
            OwnerVerificationSnapshot()
        }
    }
}
