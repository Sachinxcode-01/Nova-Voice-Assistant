package com.nova.assistant.verification

import kotlin.math.abs

enum class LightingCondition(val label: String) {
    GOOD("Good Light"),
    TOO_DARK("Too Dark"),
    OVEREXPOSED("Too Bright"),
}

/**
 * Pure-Kotlin real-time frame evaluator for live Face ID scanning.
 * Tracks temporal stability (requiring consecutive matching frames) and EMA smoothing
 * so single noisy frames or lighting flashes never cause false unlocks.
 */
class FaceMatchEvaluator(
    val matchThreshold: Float = 0.60f,
    val requiredStableFrames: Int = 2,
    private val emaAlpha: Float = 0.45f,
) {
    var smoothedScore: Float = 0f
        private set
    var consecutiveMatches: Int = 0
        private set
    var consecutiveUnknowns: Int = 0
        private set
    var lastMatchedName: String = ""
        private set
    var lastMatchedIsOwner: Boolean = false
        private set

    data class FrameDecision(
        val smoothedScorePct: Int,
        val rawScorePct: Int,
        val stableMatches: Int,
        val requiredFrames: Int,
        val status: ScanStatus,
        val matchedName: String,
    )

    enum class ScanStatus {
        NO_FACE,
        SPOOF_OR_BLUR,
        SCANNING,
        OWNER_CONFIRMED,
        GUEST_CONFIRMED,
        UNKNOWN_CONFIRMED,
    }

    fun reset() {
        smoothedScore = 0f
        consecutiveMatches = 0
        consecutiveUnknowns = 0
        lastMatchedName = ""
        lastMatchedIsOwner = false
    }

    fun onNoFace(): FrameDecision {
        consecutiveMatches = 0
        return FrameDecision(
            smoothedScorePct = (smoothedScore * 100f).toInt().coerceIn(0, 100),
            rawScorePct = 0,
            stableMatches = 0,
            requiredFrames = requiredStableFrames,
            status = ScanStatus.NO_FACE,
            matchedName = "",
        )
    }

    fun pushFrame(
        score: Float,
        matchedName: String,
        isOwner: Boolean,
        livenessPassed: Boolean,
        motionDetected: Boolean = true,
    ): FrameDecision {
        val clamped = score.coerceIn(0f, 1f)
        smoothedScore = if (smoothedScore == 0f) clamped else smoothedScore * (1f - emaAlpha) + clamped * emaAlpha
        val rawPct = (clamped * 100f).toInt()
        val smoothPct = (smoothedScore * 100f).toInt().coerceIn(0, 100)

        if (!livenessPassed) {
            consecutiveMatches = 0
            return FrameDecision(
                smoothedScorePct = smoothPct,
                rawScorePct = rawPct,
                stableMatches = 0,
                requiredFrames = requiredStableFrames,
                status = ScanStatus.SPOOF_OR_BLUR,
                matchedName = "",
            )
        }

        val isMatch = clamped >= matchThreshold && matchedName.isNotBlank()
        if (isMatch && motionDetected) {
            val samePerson = matchedName == lastMatchedName && isOwner == lastMatchedIsOwner
            consecutiveMatches = if (samePerson) consecutiveMatches + 1 else 1
            consecutiveUnknowns = 0
            lastMatchedName = matchedName
            lastMatchedIsOwner = isOwner
            val status = when {
                consecutiveMatches >= requiredStableFrames && isOwner -> ScanStatus.OWNER_CONFIRMED
                consecutiveMatches >= requiredStableFrames -> ScanStatus.GUEST_CONFIRMED
                else -> ScanStatus.SCANNING
            }
            return FrameDecision(
                smoothedScorePct = smoothPct,
                rawScorePct = rawPct,
                stableMatches = consecutiveMatches.coerceAtMost(requiredStableFrames),
                requiredFrames = requiredStableFrames,
                status = status,
                matchedName = matchedName,
            )
        }

        if (!isMatch) {
            consecutiveMatches = 0
            consecutiveUnknowns++
            val status = if (consecutiveUnknowns >= requiredStableFrames + 2) {
                ScanStatus.UNKNOWN_CONFIRMED
            } else {
                ScanStatus.SCANNING
            }
            return FrameDecision(
                smoothedScorePct = smoothPct,
                rawScorePct = rawPct,
                stableMatches = 0,
                requiredFrames = requiredStableFrames,
                status = status,
                matchedName = "",
            )
        }

        // Good match score, waiting for subtle live motion confirmation.
        return FrameDecision(
            smoothedScorePct = smoothPct,
            rawScorePct = rawPct,
            stableMatches = consecutiveMatches,
            requiredFrames = requiredStableFrames,
            status = ScanStatus.SCANNING,
            matchedName = matchedName,
        )
    }

    companion object {
        fun classifyLighting(avgLuminance: Float): LightingCondition = when {
            avgLuminance < 48f -> LightingCondition.TOO_DARK
            avgLuminance > 218f -> LightingCondition.OVEREXPOSED
            else -> LightingCondition.GOOD
        }

        fun motionDelta(prevGray: FloatArray?, currGray: FloatArray): Float {
            if (prevGray == null || prevGray.size != currGray.size || currGray.isEmpty()) return 0f
            var sum = 0f
            for (i in currGray.indices) {
                sum += abs(currGray[i] - prevGray[i])
            }
            return sum / currGray.size
        }
    }
}
