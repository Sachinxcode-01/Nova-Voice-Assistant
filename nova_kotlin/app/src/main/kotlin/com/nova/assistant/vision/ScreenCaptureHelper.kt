package com.nova.assistant.vision

import android.accessibilityservice.AccessibilityService
import android.graphics.Bitmap
import android.util.Base64
import android.view.Display
import kotlinx.coroutines.suspendCancellableCoroutine
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors
import kotlin.coroutines.resume
import kotlin.math.min

/**
 * Captures the current screen via AccessibilityService.takeScreenshot() (API 30+),
 * scales to 720p max dimension, and encodes as a compact base64 JPEG for Gemini vision fallback.
 */
object ScreenCaptureHelper {
    private const val MAX_WIDTH = 1280
    private const val MAX_HEIGHT = 720
    private const val JPEG_QUALITY = 76
    private val executor = Executors.newSingleThreadExecutor()

    suspend fun captureBase64Jpeg(service: AccessibilityService): Result<String> =
        suspendCancellableCoroutine { cont ->
            service.takeScreenshot(
                Display.DEFAULT_DISPLAY,
                executor,
                object : AccessibilityService.TakeScreenshotCallback {
                    override fun onSuccess(screenshot: AccessibilityService.ScreenshotResult) {
                        val buffer = screenshot.hardwareBuffer
                        try {
                            val hwBitmap = Bitmap.wrapHardwareBuffer(buffer, screenshot.colorSpace)
                                ?: run {
                                    if (cont.isActive) cont.resume(Result.failure(IllegalStateException("wrapHardwareBuffer returned null")))
                                    return
                                }
                            val swBitmap = hwBitmap.copy(Bitmap.Config.ARGB_8888, false)
                            hwBitmap.recycle()

                            val scaled = scaleTo720p(swBitmap)
                            if (scaled !== swBitmap) swBitmap.recycle()

                            val baos = ByteArrayOutputStream()
                            scaled.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, baos)
                            scaled.recycle()

                            val b64 = Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP)
                            if (cont.isActive) cont.resume(Result.success(b64))
                        } catch (e: Exception) {
                            if (cont.isActive) cont.resume(Result.failure(e))
                        } finally {
                            buffer.close()
                        }
                    }

                    override fun onFailure(errorCode: Int) {
                        if (cont.isActive) {
                            cont.resume(Result.failure(IllegalStateException("takeScreenshot failed with error code $errorCode")))
                        }
                    }
                },
            )
        }

    private fun scaleTo720p(src: Bitmap): Bitmap {
        val ratio = min(
            MAX_WIDTH.toFloat() / src.width.toFloat(),
            MAX_HEIGHT.toFloat() / src.height.toFloat(),
        ).coerceAtMost(1.0f)
        if (ratio >= 0.99f) return src
        val w = (src.width * ratio).toInt().coerceAtLeast(1)
        val h = (src.height * ratio).toInt().coerceAtLeast(1)
        return Bitmap.createScaledBitmap(src, w, h, true)
    }
}
