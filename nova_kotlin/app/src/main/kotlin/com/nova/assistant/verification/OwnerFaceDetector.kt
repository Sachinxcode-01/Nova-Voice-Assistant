package com.nova.assistant.verification

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.PointF
import android.graphics.Rect
import android.media.FaceDetector
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Compact visual face/appearance signature stored locally with an enrolled profile photo.
 * shortcut: uses Android's built-in FaceDetector + illumination-normalized 16x16 crop &
 * 24-dim RGB histogram for instant offline matching with zero new dependencies; use an
 * on-device face embedding model (e.g. MobileFaceNet TFLite) for higher biometric precision.
 */
data class FaceSignature(
    val grayPatch: FloatArray, // 256-dim zero-mean unit-variance patch (16x16)
    val colorHist: FloatArray, // 24-dim L2-normalized RGB histogram (8 bins x 3 channels)
    val faceDetected: Boolean,
) {
    fun toJson(): JSONObject = JSONObject()
        .put("faceDetected", faceDetected)
        .put("grayPatch", JSONArray().apply { grayPatch.forEach { put(it.toDouble()) } })
        .put("colorHist", JSONArray().apply { colorHist.forEach { put(it.toDouble()) } })

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is FaceSignature) return false
        return faceDetected == other.faceDetected &&
            grayPatch.contentEquals(other.grayPatch) &&
            colorHist.contentEquals(other.colorHist)
    }

    override fun hashCode(): Int {
        var r = faceDetected.hashCode()
        r = 31 * r + grayPatch.contentHashCode()
        r = 31 * r + colorHist.contentHashCode()
        return r
    }

    companion object {
        const val PATCH_DIM = 16
        const val PATCH_LEN = PATCH_DIM * PATCH_DIM
        const val HIST_BINS = 8
        const val HIST_LEN = HIST_BINS * 3

        fun fromJson(obj: JSONObject?): FaceSignature? {
            if (obj == null) return null
            val gArr = obj.optJSONArray("grayPatch") ?: return null
            val cArr = obj.optJSONArray("colorHist") ?: return null
            if (gArr.length() != PATCH_LEN || cArr.length() != HIST_LEN) return null
            return FaceSignature(
                grayPatch = FloatArray(PATCH_LEN) { i -> gArr.optDouble(i, 0.0).toFloat() },
                colorHist = FloatArray(HIST_LEN) { i -> cArr.optDouble(i, 0.0).toFloat() },
                faceDetected = obj.optBoolean("faceDetected", false),
            )
        }
    }
}

data class FaceEnrollmentResult(
    val savedPhotoPath: String,
    val signature: FaceSignature,
    val faceDetected: Boolean,
)

/**
 * Lightweight anti-spoof / liveness heuristic result.
 * shortcut: checks edge sharpness (Laplacian variance), dynamic luminance range,
 * and saturation spread to catch obvious blurry/flat photo replays; upgrade to a
 * dedicated passive liveness model or BiometricPrompt Class 3 for strict security.
 */
data class LivenessResult(
    val passed: Boolean,
    val scorePct: Int,
    val reason: String,
)

object OwnerFaceDetector {
    /**
     * Detects the primary face (falling back to a centered portrait crop if needed),
     * saves a crisp 512px JPEG to [destFile], and computes the fast local [FaceSignature].
     * When [preserveUserCrop] is true, the saved image keeps the user's exact framed crop.
     */
    fun enrollAndSave(
        bitmap: Bitmap,
        destFile: File,
        preserveUserCrop: Boolean = false,
    ): FaceEnrollmentResult {
        destFile.parentFile?.mkdirs()
        val crop = extractFaceOrCenterCrop(bitmap)
        val imageToSave = if (preserveUserCrop) scaleMax(bitmap, 512) else scaleMax(crop.first, 512)
        FileOutputStream(destFile).use { out ->
            imageToSave.compress(Bitmap.CompressFormat.JPEG, 92, out)
        }
        val sig = computeSignature(crop.first, crop.second)
        if (imageToSave !== bitmap && imageToSave !== crop.first) imageToSave.recycle()
        if (crop.first !== bitmap) crop.first.recycle()
        return FaceEnrollmentResult(
            savedPhotoPath = destFile.absolutePath,
            signature = sig,
            faceDetected = crop.second,
        )
    }

    fun extractSignature(bitmap: Bitmap): FaceSignature {
        val crop = extractFaceOrCenterCrop(bitmap)
        val sig = computeSignature(crop.first, crop.second)
        if (crop.first !== bitmap) crop.first.recycle()
        return sig
    }

    /**
     * Compares two face signatures with horizontal mirror tolerance (for selfies).
     * Returns similarity score in 0f..1f.
     */
    fun matchScore(candidate: FaceSignature, enrolled: FaceSignature): Float {
        val directGray = cosine(candidate.grayPatch, enrolled.grayPatch)
        val mirroredGray = cosine(mirrorPatch(candidate.grayPatch), enrolled.grayPatch)
        val bestGray = maxOf(directGray, mirroredGray)
        val graySim = ((bestGray + 0.2f) / 1.2f).coerceIn(0f, 1f)
        val colorSim = cosine(candidate.colorHist, enrolled.colorHist).coerceIn(0f, 1f)
        return (graySim * 0.72f + colorSim * 0.28f).coerceIn(0f, 1f)
    }

    /**
     * Builds a single side-by-side comparison JPEG (LEFT: saved owner reference, RIGHT: live check)
     * so existing single-image Vision AI endpoints can verify identity accurately.
     */
    fun buildComparisonBase64(referenceFile: File, probeBitmap: Bitmap): String? {
        if (!referenceFile.exists()) return null
        val refBmp = BitmapFactory.decodeFile(referenceFile.absolutePath) ?: return null
        val probeCrop = extractFaceOrCenterCrop(probeBitmap).first
        val cell = 384
        val refScaled = Bitmap.createScaledBitmap(refBmp, cell, cell, true)
        val probeScaled = Bitmap.createScaledBitmap(probeCrop, cell, cell, true)
        val combo = Bitmap.createBitmap(cell * 2 + 8, cell, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(combo)
        canvas.drawColor(Color.BLACK)
        canvas.drawBitmap(refScaled, 0f, 0f, null)
        canvas.drawBitmap(probeScaled, (cell + 8).toFloat(), 0f, null)
        val baos = ByteArrayOutputStream()
        combo.compress(Bitmap.CompressFormat.JPEG, 82, baos)
        refScaled.recycle()
        probeScaled.recycle()
        if (probeCrop !== probeBitmap) probeCrop.recycle()
        combo.recycle()
        if (refBmp !== probeBitmap) refBmp.recycle()
        return Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP)
    }

    fun loadSavedPhoto(path: String): Bitmap? {
        if (path.isBlank()) return null
        val f = File(path)
        return if (f.exists()) runCatching { BitmapFactory.decodeFile(f.absolutePath) }.getOrNull() else null
    }

    fun saveThumbnail(bitmap: Bitmap, destFile: File, maxDim: Int = 360): String {
        destFile.parentFile?.mkdirs()
        val scaled = scaleMax(bitmap, maxDim)
        FileOutputStream(destFile).use { out ->
            scaled.compress(Bitmap.CompressFormat.JPEG, 82, out)
        }
        if (scaled !== bitmap) scaled.recycle()
        return destFile.absolutePath
    }

    fun assessLiveness(bitmap: Bitmap): LivenessResult {
        val sample = scaleMax(bitmap, 128)
        val w = sample.width
        val h = sample.height
        val pixels = IntArray(w * h)
        sample.getPixels(pixels, 0, w, 0, 0, w, h)
        if (sample !== bitmap) sample.recycle()

        val lums = FloatArray(pixels.size)
        var minLum = 255f
        var maxLum = 0f
        var satSum = 0f
        val hsv = FloatArray(3)
        for (i in pixels.indices) {
            val p = pixels[i]
            val r = (p shr 16) and 0xFF
            val g = (p shr 8) and 0xFF
            val b = p and 0xFF
            val lum = 0.299f * r + 0.587f * g + 0.114f * b
            lums[i] = lum
            if (lum < minLum) minLum = lum
            if (lum > maxLum) maxLum = lum
            Color.RGBToHSV(r, g, b, hsv)
            satSum += hsv[1]
        }

        val dynRange = (maxLum - minLum).coerceIn(0f, 255f)
        val avgSat = satSum / pixels.size.coerceAtLeast(1)

        // Laplacian edge-variance check (blurry screens / flat printed photos score low).
        var lapSum = 0.0
        var lapSq = 0.0
        var count = 0
        for (y in 1 until h - 1) {
            val row = y * w
            for (x in 1 until w - 1) {
                val lap = (-4f * lums[row + x]) +
                    lums[row + x - 1] + lums[row + x + 1] +
                    lums[row - w + x] + lums[row + w + x]
                lapSum += lap
                lapSq += lap * lap
                count++
            }
        }
        val mean = if (count > 0) lapSum / count else 0.0
        val lapVar = if (count > 0) (lapSq / count) - mean * mean else 0.0

        val sharpScore = (lapVar / 260.0).coerceIn(0.0, 1.0).toFloat()
        val rangeScore = (dynRange / 140f).coerceIn(0f, 1f)
        val satScore = if (avgSat in 0.06f..0.72f) 1f else 0.45f
        val total = ((sharpScore * 0.50f + rangeScore * 0.35f + satScore * 0.15f) * 100f).toInt().coerceIn(0, 100)

        return when {
            maxLum < 38f -> LivenessResult(false, total, "Too dark — face lighting insufficient")
            dynRange < 42f -> LivenessResult(false, total, "Flat/low-contrast frame (possible spoof)")
            lapVar < 22.0 -> LivenessResult(false, total, "Blurry/screen-like image")
            else -> LivenessResult(true, total, "Live frame check passed")
        }
    }

    private fun extractFaceOrCenterCrop(src: Bitmap): Pair<Bitmap, Boolean> {
        // Android's FaceDetector requires RGB_565 and an even width.
        val detectInput = scaleMax(src, 480)
        val evenW = (detectInput.width / 2) * 2
        val evenH = (detectInput.height / 2) * 2
        val rgb565 = Bitmap.createBitmap(evenW.coerceAtLeast(2), evenH.coerceAtLeast(2), Bitmap.Config.RGB_565)
        Canvas(rgb565).drawBitmap(
            detectInput,
            Rect(0, 0, detectInput.width, detectInput.height),
            Rect(0, 0, rgb565.width, rgb565.height),
            null,
        )

        val faces = arrayOfNulls<FaceDetector.Face>(1)
        val found = try {
            FaceDetector(rgb565.width, rgb565.height, 1).findFaces(rgb565, faces)
        } catch (_: Exception) {
            0
        }

        val scaleBackX = src.width.toFloat() / rgb565.width.toFloat()
        val scaleBackY = src.height.toFloat() / rgb565.height.toFloat()
        val face = faces.firstOrNull()
        rgb565.recycle()
        if (detectInput !== src) detectInput.recycle()

        if (found > 0 && face != null && face.confidence() >= 0.35f) {
            val mid = PointF()
            face.getMidPoint(mid)
            val eyeDist = face.eyesDistance()
            val halfW = (eyeDist * 1.45f * scaleBackX).toInt()
            val halfH = (eyeDist * 1.75f * scaleBackY).toInt()
            val cx = (mid.x * scaleBackX).toInt()
            val cy = (mid.y * scaleBackY + eyeDist * 0.15f * scaleBackY).toInt()
            val left = (cx - halfW).coerceIn(0, (src.width - 2).coerceAtLeast(0))
            val top = (cy - halfH).coerceIn(0, (src.height - 2).coerceAtLeast(0))
            val right = (cx + halfW).coerceIn(left + 2, src.width)
            val bottom = (cy + halfH).coerceIn(top + 2, src.height)
            return Bitmap.createBitmap(src, left, top, right - left, bottom - top) to true
        }

        // Fallback: crisp centered square portrait crop.
        val side = min(src.width, src.height)
        val left = (src.width - side) / 2
        val top = (src.height - side) / 2
        return Bitmap.createBitmap(src, left, top, side.coerceAtLeast(1), side.coerceAtLeast(1)) to false
    }

    private fun computeSignature(crop: Bitmap, faceDetected: Boolean): FaceSignature {
        val small = Bitmap.createScaledBitmap(crop, FaceSignature.PATCH_DIM, FaceSignature.PATCH_DIM, true)
        val pixels = IntArray(FaceSignature.PATCH_LEN)
        small.getPixels(pixels, 0, FaceSignature.PATCH_DIM, 0, 0, FaceSignature.PATCH_DIM, FaceSignature.PATCH_DIM)
        small.recycle()

        val gray = FloatArray(FaceSignature.PATCH_LEN)
        val hist = FloatArray(FaceSignature.HIST_LEN)
        var mean = 0f
        for (i in pixels.indices) {
            val p = pixels[i]
            val r = (p shr 16) and 0xFF
            val g = (p shr 8) and 0xFF
            val b = p and 0xFF
            val lum = 0.299f * r + 0.587f * g + 0.114f * b
            gray[i] = lum
            mean += lum
            hist[r / 32] += 1f
            hist[FaceSignature.HIST_BINS + g / 32] += 1f
            hist[FaceSignature.HIST_BINS * 2 + b / 32] += 1f
        }
        mean /= FaceSignature.PATCH_LEN
        var varSum = 0f
        for (i in gray.indices) {
            val d = gray[i] - mean
            gray[i] = d
            varSum += d * d
        }
        val std = sqrt(varSum / FaceSignature.PATCH_LEN).coerceAtLeast(1e-5f)
        for (i in gray.indices) gray[i] /= std

        var hNorm = 0f
        for (v in hist) hNorm += v * v
        val hDiv = sqrt(hNorm).coerceAtLeast(1e-5f)
        for (i in hist.indices) hist[i] /= hDiv

        return FaceSignature(grayPatch = gray, colorHist = hist, faceDetected = faceDetected)
    }

    private fun mirrorPatch(patch: FloatArray): FloatArray {
        val d = FaceSignature.PATCH_DIM
        val out = FloatArray(patch.size)
        for (y in 0 until d) {
            for (x in 0 until d) {
                out[y * d + x] = patch[y * d + (d - 1 - x)]
            }
        }
        return out
    }

    private fun scaleMax(src: Bitmap, maxDim: Int): Bitmap {
        val ratio = min(
            maxDim.toFloat() / src.width.toFloat(),
            maxDim.toFloat() / src.height.toFloat(),
        ).coerceAtMost(1f)
        if (ratio >= 0.99f) return src
        return Bitmap.createScaledBitmap(
            src,
            (src.width * ratio).toInt().coerceAtLeast(2),
            (src.height * ratio).toInt().coerceAtLeast(2),
            true,
        )
    }

    private fun cosine(a: FloatArray, b: FloatArray): Float {
        if (a.size != b.size || a.isEmpty()) return 0f
        var dot = 0f
        var na = 0f
        var nb = 0f
        for (i in a.indices) {
            dot += a[i] * b[i]
            na += a[i] * a[i]
            nb += b[i] * b[i]
        }
        val denom = sqrt(na * nb)
        return if (denom < 1e-6f) 0f else dot / denom
    }
}
