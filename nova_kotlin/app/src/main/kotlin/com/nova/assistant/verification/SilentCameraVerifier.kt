package com.nova.assistant.verification

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.Manifest
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Lightweight, zero-dependency Camera2 front-camera single-frame capturer.
 * Used to automatically verify the speaker's face when a non-owner voice is detected
 * (or on session start) without launching a jarring full-screen camera activity.
 */
object SilentCameraVerifier {
    private const val CAPTURE_TIMEOUT_MS = 4_500L
    private const val COOLDOWN_MS = 12_000L

    private val busy = AtomicBoolean(false)
    @Volatile
    private var lastAttemptMs = 0L

    fun canRunAutoCheck(context: Context): Boolean {
        if (busy.get()) return false
        if (System.currentTimeMillis() - lastAttemptMs < COOLDOWN_MS) return false
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.CAMERA,
        ) == PackageManager.PERMISSION_GRANTED
    }

    /**
     * Captures a single upright Bitmap from the front camera (or falls back to rear if absent).
     * Respects [force] to bypass the automatic cooldown window.
     */
    @SuppressLint("MissingPermission")
    suspend fun captureFrontFrame(
        context: Context,
        force: Boolean = false,
    ): Result<Bitmap> {
        val hasPerm = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.CAMERA,
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasPerm) return Result.failure(SecurityException("Camera permission not granted"))

        val now = System.currentTimeMillis()
        if (!force && now - lastAttemptMs < COOLDOWN_MS) {
            return Result.failure(IllegalStateException("Auto camera check cooling down"))
        }
        if (!busy.compareAndSet(false, true)) {
            return Result.failure(IllegalStateException("Camera capture already in progress"))
        }
        lastAttemptMs = now

        val thread = HandlerThread("nova-silent-cam").apply { start() }
        val handler = Handler(thread.looper)
        val result = CompletableDeferred<Result<Bitmap>>()
        var device: CameraDevice? = null
        var reader: ImageReader? = null

        try {
            val cm = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
            val cameraId = cm.cameraIdList.firstOrNull { id ->
                cm.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING) ==
                    CameraCharacteristics.LENS_FACING_FRONT
            } ?: cm.cameraIdList.firstOrNull()
                ?: return Result.failure(IllegalStateException("No camera available"))

            val chars = cm.getCameraCharacteristics(cameraId)
            val sensorOrientation = chars.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 270
            val isFront = chars.get(CameraCharacteristics.LENS_FACING) ==
                CameraCharacteristics.LENS_FACING_FRONT

            reader = ImageReader.newInstance(640, 480, ImageFormat.JPEG, 2)
            reader.setOnImageAvailableListener({ ir ->
                val image = ir.acquireLatestImage() ?: return@setOnImageAvailableListener
                try {
                    val buf = image.planes[0].buffer
                    val bytes = ByteArray(buf.remaining())
                    buf.get(bytes)
                    val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    if (decoded != null && !result.isCompleted) {
                        val upright = rotateAndMirror(decoded, sensorOrientation, isFront)
                        if (upright !== decoded) decoded.recycle()
                        result.complete(Result.success(upright))
                    }
                } catch (e: Exception) {
                    if (!result.isCompleted) result.complete(Result.failure(e))
                } finally {
                    image.close()
                }
            }, handler)

            val surface = reader.surface
            cm.openCamera(
                cameraId,
                object : CameraDevice.StateCallback() {
                    override fun onOpened(cam: CameraDevice) {
                        device = cam
                        try {
                            val req = cam.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE).apply {
                                addTarget(surface)
                                set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
                                set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON)
                                set(CaptureRequest.CONTROL_AWB_MODE, CaptureRequest.CONTROL_AWB_MODE_AUTO)
                            }.build()

                            @Suppress("DEPRECATION")
                            cam.createCaptureSession(
                                listOf(surface),
                                object : CameraCaptureSession.StateCallback() {
                                    override fun onConfigured(session: CameraCaptureSession) {
                                        // Brief settle delay so auto-exposure warms up on front sensors.
                                        handler.postDelayed({
                                            if (result.isCompleted) return@postDelayed
                                            try {
                                                session.capture(req, null, handler)
                                            } catch (e: Exception) {
                                                if (!result.isCompleted) result.complete(Result.failure(e))
                                            }
                                        }, 320L)
                                    }

                                    override fun onConfigureFailed(session: CameraCaptureSession) {
                                        if (!result.isCompleted) {
                                            result.complete(Result.failure(IllegalStateException("Camera session config failed")))
                                        }
                                    }
                                },
                                handler,
                            )
                        } catch (e: Exception) {
                            if (!result.isCompleted) result.complete(Result.failure(e))
                        }
                    }

                    override fun onDisconnected(cam: CameraDevice) {
                        cam.close()
                        if (!result.isCompleted) {
                            result.complete(Result.failure(IllegalStateException("Camera disconnected")))
                        }
                    }

                    override fun onError(cam: CameraDevice, error: Int) {
                        cam.close()
                        if (!result.isCompleted) {
                            result.complete(Result.failure(IllegalStateException("Camera error code $error")))
                        }
                    }
                },
                handler,
            )

            return withTimeoutOrNull(CAPTURE_TIMEOUT_MS) { result.await() }
                ?: Result.failure(IllegalStateException("Camera capture timed out"))
        } catch (e: Exception) {
            return Result.failure(e)
        } finally {
            runCatching { device?.close() }
            runCatching { reader?.close() }
            thread.quitSafely()
            busy.set(false)
        }
    }

    private fun rotateAndMirror(src: Bitmap, sensorOrientation: Int, mirror: Boolean): Bitmap {
        val matrix = Matrix().apply {
            if (sensorOrientation != 0) postRotate(sensorOrientation.toFloat())
            if (mirror) postScale(-1f, 1f)
        }
        return runCatching {
            Bitmap.createBitmap(src, 0, 0, src.width, src.height, matrix, true)
        }.getOrDefault(src)
    }
}
