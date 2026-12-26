package com.nova.assistant.voice

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import java.io.BufferedInputStream
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.ZipInputStream

sealed class OfflineModelState {
    data object NotInstalled : OfflineModelState()
    data class Downloading(val progress: Float, val status: String) : OfflineModelState()
    data class Ready(val path: String) : OfflineModelState()
    data class Error(val message: String) : OfflineModelState()
}

/**
 * Manages the optional on-device Vosk Indian-English small model (~36 MB)
 * for 100% offline, zero-quota "Hey Nova" wake-word detection.
 */
object OfflineWakeModelManager {
    private const val MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip"
    private const val MODEL_DIR_NAME = "vosk-wake-model"
    private const val TMP_DIR_NAME = "vosk-wake-model-tmp"
    private const val TMP_ZIP_NAME = "vosk-wake-model.zip"

    private val _state = MutableStateFlow<OfflineModelState>(OfflineModelState.NotInstalled)
    val state: StateFlow<OfflineModelState> = _state.asStateFlow()

    fun modelDir(context: Context): File = File(context.applicationContext.filesDir, MODEL_DIR_NAME)

    fun refreshState(context: Context): File? {
        val dir = modelDir(context)
        val valid = isValidModelDir(dir)
        _state.value = if (valid) OfflineModelState.Ready(dir.absolutePath) else OfflineModelState.NotInstalled
        return if (valid) dir else null
    }

    fun getReadyModelPath(context: Context): String? {
        val dir = modelDir(context)
        return if (isValidModelDir(dir)) dir.absolutePath else null
    }

    private fun isValidModelDir(dir: File): Boolean =
        dir.isDirectory && File(dir, "conf").isDirectory && File(dir, "am").isDirectory

    suspend fun downloadModel(context: Context): Result<String> = withContext(Dispatchers.IO) {
        val appCtx = context.applicationContext
        if (_state.value is OfflineModelState.Downloading) {
            return@withContext Result.failure(IllegalStateException("Download already in progress"))
        }
        val zipFile = File(appCtx.cacheDir, TMP_ZIP_NAME)
        val tmpDir = File(appCtx.filesDir, TMP_DIR_NAME)
        val finalDir = modelDir(appCtx)

        try {
            _state.value = OfflineModelState.Downloading(0f, "Connecting...")
            val conn = (URL(MODEL_URL).openConnection() as HttpURLConnection).apply {
                connectTimeout = 15_000
                readTimeout = 30_000
                instanceFollowRedirects = true
            }
            try {
                val code = conn.responseCode
                if (code !in 200..299) {
                    throw IllegalStateException("Download failed (HTTP $code)")
                }
                val total = conn.contentLengthLong.coerceAtLeast(1L)
                var readTotal = 0L
                val buf = ByteArray(16_384)
                BufferedInputStream(conn.inputStream).use { input ->
                    FileOutputStream(zipFile).use { out ->
                        while (true) {
                            val n = input.read(buf)
                            if (n <= 0) break
                            out.write(buf, 0, n)
                            readTotal += n
                            val pct = (readTotal.toFloat() / total.toFloat()).coerceIn(0f, 0.90f)
                            _state.value = OfflineModelState.Downloading(
                                pct,
                                "Downloading ${(readTotal / 1_048_576L).coerceAtLeast(0)} MB...",
                            )
                        }
                    }
                }
            } finally {
                conn.disconnect()
            }

            _state.value = OfflineModelState.Downloading(0.92f, "Unpacking model...")
            if (tmpDir.exists()) tmpDir.deleteRecursively()
            tmpDir.mkdirs()

            val canonicalRoot = tmpDir.canonicalPath + File.separator
            ZipInputStream(BufferedInputStream(zipFile.inputStream())).use { zis ->
                val buf = ByteArray(16_384)
                while (true) {
                    val entry = zis.nextEntry ?: break
                    val outFile = File(tmpDir, entry.name)
                    // Protect against zip-slip path traversal.
                    if (!outFile.canonicalPath.startsWith(canonicalRoot)) {
                        throw SecurityException("Blocked unsafe zip entry: ${entry.name}")
                    }
                    if (entry.isDirectory) {
                        outFile.mkdirs()
                    } else {
                        outFile.parentFile?.mkdirs()
                        FileOutputStream(outFile).use { out ->
                            while (true) {
                                val n = zis.read(buf)
                                if (n <= 0) break
                                out.write(buf, 0, n)
                            }
                        }
                    }
                    zis.closeEntry()
                }
            }

            // Locate the extracted root folder (archives usually nest one top-level folder).
            val extractedRoot = when {
                isValidModelDir(tmpDir) -> tmpDir
                else -> tmpDir.listFiles()?.firstOrNull { isValidModelDir(it) }
                    ?: throw IllegalStateException("Downloaded archive did not contain a valid Vosk model")
            }

            if (finalDir.exists()) finalDir.deleteRecursively()
            val moved = extractedRoot.renameTo(finalDir)
            if (!moved) {
                extractedRoot.copyRecursively(finalDir, overwrite = true)
            }
            tmpDir.deleteRecursively()
            zipFile.delete()

            _state.value = OfflineModelState.Ready(finalDir.absolutePath)
            Result.success(finalDir.absolutePath)
        } catch (e: Exception) {
            tmpDir.deleteRecursively()
            zipFile.delete()
            val msg = e.message ?: "Offline model download failed"
            _state.value = OfflineModelState.Error(msg)
            Result.failure(e)
        }
    }

    fun deleteModel(context: Context) {
        val dir = modelDir(context)
        if (dir.exists()) dir.deleteRecursively()
        _state.value = OfflineModelState.NotInstalled
    }
}
