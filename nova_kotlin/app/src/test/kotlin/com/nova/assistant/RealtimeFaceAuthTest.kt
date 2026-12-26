package com.nova.assistant

import com.nova.assistant.data.SpeakerIdentity
import com.nova.assistant.data.VerificationState
import com.nova.assistant.verification.FaceMatchEvaluator
import com.nova.assistant.verification.LightingCondition
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RealtimeFaceAuthTest {

    @Test
    fun evaluator_requiresConsecutiveMatchingFramesBeforeConfirmingOwner() {
        val eval = FaceMatchEvaluator(matchThreshold = 0.60f, requiredStableFrames = 2)

        val f1 = eval.pushFrame(score = 0.82f, matchedName = "Sachin", isOwner = true, livenessPassed = true, motionDetected = true)
        assertEquals(FaceMatchEvaluator.ScanStatus.SCANNING, f1.status)
        assertEquals(1, f1.stableMatches)

        val f2 = eval.pushFrame(score = 0.86f, matchedName = "Sachin", isOwner = true, livenessPassed = true, motionDetected = true)
        assertEquals(FaceMatchEvaluator.ScanStatus.OWNER_CONFIRMED, f2.status)
        assertEquals(2, f2.stableMatches)
        assertTrue(f2.smoothedScorePct >= 80)
    }

    @Test
    fun evaluator_resetsStreakOnUnknownOrSpoofFrame() {
        val eval = FaceMatchEvaluator(matchThreshold = 0.60f, requiredStableFrames = 2)
        eval.pushFrame(0.80f, "Sachin", isOwner = true, livenessPassed = true, motionDetected = true)
        assertEquals(1, eval.consecutiveMatches)

        val spoof = eval.pushFrame(0.85f, "Sachin", isOwner = true, livenessPassed = false, motionDetected = true)
        assertEquals(FaceMatchEvaluator.ScanStatus.SPOOF_OR_BLUR, spoof.status)
        assertEquals(0, eval.consecutiveMatches)

        val unknown = eval.pushFrame(0.30f, "", isOwner = false, livenessPassed = true, motionDetected = true)
        assertEquals(FaceMatchEvaluator.ScanStatus.SCANNING, unknown.status)
        assertEquals(0, eval.consecutiveMatches)
    }

    @Test
    fun evaluator_confirmsUnknownAfterSustainedMismatch() {
        val eval = FaceMatchEvaluator(matchThreshold = 0.60f, requiredStableFrames = 2)
        repeat(3) {
            val d = eval.pushFrame(0.28f, "", isOwner = false, livenessPassed = true, motionDetected = true)
            assertEquals(FaceMatchEvaluator.ScanStatus.SCANNING, d.status)
        }
        val fourth = eval.pushFrame(0.25f, "", isOwner = false, livenessPassed = true, motionDetected = true)
        assertEquals(FaceMatchEvaluator.ScanStatus.UNKNOWN_CONFIRMED, fourth.status)
    }

    @Test
    fun lightingAndMotionHelpers_classifyAccurately() {
        assertEquals(LightingCondition.TOO_DARK, FaceMatchEvaluator.classifyLighting(30f))
        assertEquals(LightingCondition.GOOD, FaceMatchEvaluator.classifyLighting(128f))
        assertEquals(LightingCondition.OVEREXPOSED, FaceMatchEvaluator.classifyLighting(235f))

        val staticA = floatArrayOf(10f, 20f, 30f, 40f)
        val staticB = floatArrayOf(10f, 20f, 30f, 40f)
        val moved = floatArrayOf(14f, 24f, 34f, 44f)
        assertEquals(0f, FaceMatchEvaluator.motionDelta(staticA, staticB), 0.001f)
        assertEquals(4f, FaceMatchEvaluator.motionDelta(staticA, moved), 0.001f)
    }

    @Test
    fun verificationState_handlesSessionTtlExpiry() {
        val now = 1_000_000L
        val active = VerificationState(
            identity = SpeakerIdentity.OWNER,
            displayName = "Sachin",
            confidencePct = 90,
            verifiedAtMs = now,
            sessionExpiresAtMs = now + 60_000L,
        )
        assertTrue(active.isSessionActive(now + 30_000L))
        assertEquals(30, active.remainingSec(now + 30_000L))
        assertFalse(active.isSessionActive(now + 60_000L))
        assertEquals(0, active.remainingSec(now + 90_000L))

        val neverExpire = active.copy(sessionExpiresAtMs = 0L)
        assertTrue(neverExpire.isSessionActive(now + 999_999_999L))
        assertEquals(-1, neverExpire.remainingSec(now))
    }

    @Test
    fun oneTimeVerifyMode_defaultsOnWithZeroExpiry() {
        val defaults = com.nova.assistant.data.NovaAppSettings()
        assertTrue(defaults.oneTimeVerifyMode)
        assertEquals(0, defaults.verifySessionTtlMin)

        val snap = com.nova.assistant.data.OwnerVerificationSnapshot(oneTimeOwnerVerified = true)
        assertTrue(snap.oneTimeOwnerVerified)
    }
}
