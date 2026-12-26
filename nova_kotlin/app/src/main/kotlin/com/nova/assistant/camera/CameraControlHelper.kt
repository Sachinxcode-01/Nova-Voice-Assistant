package com.nova.assistant.camera

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.hardware.camera2.CameraManager
import android.media.ExifInterface
import android.net.Uri
import android.provider.MediaStore
import android.util.Base64
import java.io.ByteArrayOutputStream
import kotlin.math.min

/**
 * Hardware camera controls (torch/flashlight, rear/front camera launch) and
 * 720p base64 JPEG encoding helpers for Gemini/OpenRouter vision analysis.
 */
object CameraControlHelper {
    @Volatile
    var isTorchOn: Boolean = false
        private set

    fun setTorch(context: Context, on: Boolean? = null): Pair<Boolean, Boolean> {
        val target = on ?: !isTorchOn
        return try {
            val cm = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
            val cameraId = cm.cameraIdList.firstOrNull()
                ?: return false to isTorchOn
            cm.setTorchMode(cameraId, target)
            isTorchOn = target
            true to isTorchOn
        } catch (_: Exception) {
            false to isTorchOn
        }
    }

    fun openCamera(context: Context, frontCamera: Boolean = false): Pair<Boolean, String> {
        return try {
            val intent = Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                if (frontCamera) {
                    putExtra("android.intent.extras.CAMERA_FACING", 1)
                    putExtra("android.intent.extras.LENS_FACING_FRONT", 1)
                    putExtra("android.intent.extra.USE_FRONT_CAMERA", true)
                }
            }
            context.startActivity(intent)
            true to if (frontCamera) "Opened front camera" else "Opened camera"
        } catch (e: Exception) {
            false to "Could not open camera: ${e.message}"
        }
    }

    fun bitmapToBase64Jpeg(bitmap: Bitmap, maxDim: Int = 1280, quality: Int = 78): String {
        val ratio = min(
            maxDim.toFloat() / bitmap.width.toFloat(),
            maxDim.toFloat() / bitmap.height.toFloat(),
        ).coerceAtMost(1.0f)
        val target = if (ratio < 0.99f) {
            Bitmap.createScaledBitmap(
                bitmap,
                (bitmap.width * ratio).toInt().coerceAtLeast(1),
                (bitmap.height * ratio).toInt().coerceAtLeast(1),
                true,
            )
        } else {
            bitmap
        }
        val baos = ByteArrayOutputStream()
        target.compress(Bitmap.CompressFormat.JPEG, quality, baos)
        if (target !== bitmap) target.recycle()
        return Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP)
    }

    fun decodeUriToBitmap(context: Context, uri: Uri): Bitmap? {
        return try {
            val raw = context.contentResolver.openInputStream(uri)?.use { input ->
                BitmapFactory.decodeStream(input)
            } ?: return null
            val orientation = runCatching {
                context.contentResolver.openInputStream(uri)?.use { exifStream ->
                    ExifInterface(exifStream).getAttributeInt(
                        ExifInterface.TAG_ORIENTATION,
                        ExifInterface.ORIENTATION_NORMAL,
                    )
                }
            }.getOrNull() ?: ExifInterface.ORIENTATION_NORMAL
            val matrix = Matrix().apply {
                when (orientation) {
                    ExifInterface.ORIENTATION_ROTATE_90 -> postRotate(90f)
                    ExifInterface.ORIENTATION_ROTATE_180 -> postRotate(180f)
                    ExifInterface.ORIENTATION_ROTATE_270 -> postRotate(270f)
                    ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> postScale(-1f, 1f)
                    ExifInterface.ORIENTATION_FLIP_VERTICAL -> postScale(1f, -1f)
                    else -> return raw
                }
            }
            val rotated = Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, matrix, true)
            if (rotated !== raw) raw.recycle()
            rotated
        } catch (_: Exception) {
            null
        }
    }
}
