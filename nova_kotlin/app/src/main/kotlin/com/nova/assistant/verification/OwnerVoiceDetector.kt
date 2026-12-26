package com.nova.assistant.verification

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.NoiseSuppressor
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Compact, volume-invariant speaker voiceprint extracted from 16 kHz PCM16 audio.
 * shortcut: uses handcrafted DSP features (pitch, ZCR, spectral centroid, 12-band log filterbank)
 * for instant zero-dependency offline detection; upgrade to an ECAPA-TDNN/TFLite embedding model
 * if high-security biometric authentication is required.
 */
data class Voiceprint(
    val pitchHz: Float,
    val zcr: Float,
    val spectralCentroid: Float,
    val bandEnergies: FloatArray, // 12-dim normalized log-energy vector
    val sampleCount: Int = 1,
) {
    fun toJson(): JSONObject = JSONObject()
        .put("pitchHz", pitchHz.toDouble())
        .put("zcr", zcr.toDouble())
        .put("spectralCentroid", spectralCentroid.toDouble())
        .put("sampleCount", sampleCount)
        .put("bandEnergies", JSONArray().apply { bandEnergies.forEach { put(it.toDouble()) } })

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is Voiceprint) return false
        return pitchHz == other.pitchHz &&
            zcr == other.zcr &&
            spectralCentroid == other.spectralCentroid &&
            sampleCount == other.sampleCount &&
            bandEnergies.contentEquals(other.bandEnergies)
    }

    override fun hashCode(): Int {
        var r = pitchHz.hashCode()
        r = 31 * r + zcr.hashCode()
        r = 31 * r + spectralCentroid.hashCode()
        r = 31 * r + bandEnergies.contentHashCode()
        r = 31 * r + sampleCount
        return r
    }

    companion object {
        const val BAND_COUNT = 12

        fun fromJson(obj: JSONObject?): Voiceprint? {
            if (obj == null) return null
            val arr = obj.optJSONArray("bandEnergies") ?: return null
            if (arr.length() != BAND_COUNT) return null
            val bands = FloatArray(BAND_COUNT) { i -> arr.optDouble(i, 0.0).toFloat() }
            return Voiceprint(
                pitchHz = obj.optDouble("pitchHz", 0.0).toFloat(),
                zcr = obj.optDouble("zcr", 0.0).toFloat(),
                spectralCentroid = obj.optDouble("spectralCentroid", 0.0).toFloat(),
                bandEnergies = bands,
                sampleCount = obj.optInt("sampleCount", 1).coerceAtLeast(1),
            )
        }
    }
}

data class VoiceSampleCapture(
    val voiceprint: Voiceprint,
    val waveform: List<Float>, // 28 normalized bars (0..1) for UI preview
    val pcmBytes: ByteArray,
)

object OwnerVoiceDetector {
    private const val SAMPLE_RATE = 16000
    private const val WAVEFORM_BARS = 28
    private const val FRAME_SIZE = 512 // 32 ms @ 16 kHz (power of 2 for FFT)
    private const val HOP_SIZE = 256   // 16 ms hop
    private const val MIN_PITCH_HZ = 70f
    private const val MAX_PITCH_HZ = 350f
    private const val MIN_VOICED_RMS = 0.018f
    private const val MIN_VOICED_FRAMES = 4

    // Precomputed Hamming window & twiddle factors for fast <0.5ms per-chunk analysis.
    private val hammingWindow = FloatArray(FRAME_SIZE) { n ->
        (0.54 - 0.46 * cos(2.0 * PI * n / (FRAME_SIZE - 1))).toFloat()
    }

    /**
     * Records a clean voice enrollment sample from the microphone and returns the
     * extracted voiceprint plus normalized waveform & raw PCM16 bytes for WAV playback.
     */
    @SuppressLint("MissingPermission")
    suspend fun recordSampleWithAudio(
        durationMs: Long = 3_500L,
        onProgress: (progress: Float, level: Float) -> Unit = { _, _ -> },
    ): Result<VoiceSampleCapture> = withContext(Dispatchers.IO) {
        val minBuf = AudioRecord.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        if (minBuf <= 0) {
            return@withContext Result.failure(IllegalStateException("Microphone unavailable on this device."))
        }

        val rec = try {
            AudioRecord(
                MediaRecorder.AudioSource.MIC,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuf * 2, 6400),
            )
        } catch (_: Exception) {
            return@withContext Result.failure(IllegalStateException("Microphone permission required."))
        }

        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            return@withContext Result.failure(IllegalStateException("Could not initialize microphone."))
        }

        val ns = if (NoiseSuppressor.isAvailable()) {
            runCatching { NoiseSuppressor.create(rec.audioSessionId)?.apply { enabled = true } }.getOrNull()
        } else {
            null
        }

        val totalBytes = ((SAMPLE_RATE * 2L) * durationMs / 1000L).toInt()
        val captured = ByteArray(totalBytes)
        var offset = 0
        val chunk = ByteArray(3200) // 100 ms

        try {
            rec.startRecording()
            val startMs = System.currentTimeMillis()
            while (offset < totalBytes && System.currentTimeMillis() - startMs < durationMs + 700L) {
                val read = rec.read(chunk, 0, minOf(chunk.size, totalBytes - offset))
                if (read > 0) {
                    System.arraycopy(chunk, 0, captured, offset, read)
                    offset += read
                    val rms = computeRms(chunk, read)
                    onProgress((offset.toFloat() / totalBytes).coerceIn(0f, 1f), (rms * 4.5f).coerceIn(0f, 1f))
                }
            }
        } catch (e: Exception) {
            return@withContext Result.failure(IllegalStateException("Recording failed: ${e.message}"))
        } finally {
            runCatching { ns?.release() }
            runCatching { rec.stop() }
            runCatching { rec.release() }
        }

        val actualPcm = if (offset < captured.size) captured.copyOf(offset) else captured
        val vp = extractVoiceprint(actualPcm, SAMPLE_RATE)
            ?: return@withContext Result.failure(
                IllegalStateException("Voice too quiet or short. Speak clearly closer to the mic and try again."),
            )
        Result.success(
            VoiceSampleCapture(
                voiceprint = vp,
                waveform = buildWaveform(actualPcm, WAVEFORM_BARS),
                pcmBytes = actualPcm,
            ),
        )
    }

    suspend fun recordSample(
        durationMs: Long = 3_500L,
        onProgress: (progress: Float, level: Float) -> Unit = { _, _ -> },
    ): Result<Voiceprint> = recordSampleWithAudio(durationMs, onProgress).map { it.voiceprint }

    /** Saves raw 16 kHz mono PCM16 bytes as a standard playable WAV file. */
    fun saveWavFile(pcmBytes: ByteArray, destFile: File, sampleRate: Int = SAMPLE_RATE): String {
        destFile.parentFile?.mkdirs()
        val byteRate = sampleRate * 2
        val dataSize = pcmBytes.size
        val totalDataLen = dataSize + 36
        val header = ByteArray(44)
        header[0] = 'R'.code.toByte(); header[1] = 'I'.code.toByte(); header[2] = 'F'.code.toByte(); header[3] = 'F'.code.toByte()
        writeIntLE(header, 4, totalDataLen)
        header[8] = 'W'.code.toByte(); header[9] = 'A'.code.toByte(); header[10] = 'V'.code.toByte(); header[11] = 'E'.code.toByte()
        header[12] = 'f'.code.toByte(); header[13] = 'm'.code.toByte(); header[14] = 't'.code.toByte(); header[15] = ' '.code.toByte()
        writeIntLE(header, 16, 16) // PCM chunk size
        writeShortLE(header, 20, 1) // AudioFormat PCM
        writeShortLE(header, 22, 1) // Mono
        writeIntLE(header, 24, sampleRate)
        writeIntLE(header, 28, byteRate)
        writeShortLE(header, 32, 2) // Block align
        writeShortLE(header, 34, 16) // Bits per sample
        header[36] = 'd'.code.toByte(); header[37] = 'a'.code.toByte(); header[38] = 't'.code.toByte(); header[39] = 'a'.code.toByte()
        writeIntLE(header, 40, dataSize)
        FileOutputStream(destFile).use { out ->
            out.write(header)
            out.write(pcmBytes)
        }
        return destFile.absolutePath
    }

    private fun buildWaveform(pcmBytes: ByteArray, bars: Int): List<Float> {
        val totalSamples = pcmBytes.size / 2
        if (totalSamples < bars) return List(bars) { 0.1f }
        val step = (totalSamples / bars).coerceAtLeast(1)
        val raw = FloatArray(bars) { b ->
            val start = b * step
            val end = minOf(totalSamples, start + step)
            var sum = 0.0
            for (i in start until end) {
                val lo = pcmBytes[i * 2].toInt() and 0xFF
                val hi = pcmBytes[i * 2 + 1].toInt()
                val s = ((hi shl 8) or lo).toShort() / 32768.0
                sum += s * s
            }
            sqrt(sum / (end - start).coerceAtLeast(1)).toFloat()
        }
        val peak = raw.maxOrNull()?.coerceAtLeast(0.02f) ?: 0.02f
        return raw.map { (it / peak).coerceIn(0.08f, 1f) }
    }

    private fun writeIntLE(buf: ByteArray, offset: Int, v: Int) {
        buf[offset] = (v and 0xFF).toByte()
        buf[offset + 1] = ((v shr 8) and 0xFF).toByte()
        buf[offset + 2] = ((v shr 16) and 0xFF).toByte()
        buf[offset + 3] = ((v shr 24) and 0xFF).toByte()
    }

    private fun writeShortLE(buf: ByteArray, offset: Int, v: Int) {
        buf[offset] = (v and 0xFF).toByte()
        buf[offset + 1] = ((v shr 8) and 0xFF).toByte()
    }

    /**
     * Extracts a voiceprint from raw 16-bit little-endian mono PCM bytes.
     * Returns null when not enough voiced speech frames are present.
     */
    fun extractVoiceprint(pcmBytes: ByteArray, sampleRate: Int = SAMPLE_RATE): Voiceprint? {
        val sampleCount = pcmBytes.size / 2
        if (sampleCount < FRAME_SIZE) return null

        val samples = FloatArray(sampleCount) { i ->
            val lo = pcmBytes[i * 2].toInt() and 0xFF
            val hi = pcmBytes[i * 2 + 1].toInt()
            ((hi shl 8) or lo).toShort() / 32768f
        }

        val bandAccum = FloatArray(Voiceprint.BAND_COUNT)
        val pitches = mutableListOf<Float>()
        var zcrSum = 0f
        var centroidSum = 0f
        var voicedFrames = 0

        val real = FloatArray(FRAME_SIZE)
        val imag = FloatArray(FRAME_SIZE)
        val mag = FloatArray(FRAME_SIZE / 2)

        var pos = 0
        while (pos + FRAME_SIZE <= sampleCount) {
            var energy = 0f
            var zc = 0
            var prev = samples[pos]
            for (i in 0 until FRAME_SIZE) {
                val s = samples[pos + i]
                energy += s * s
                if ((s >= 0f) != (prev >= 0f)) zc++
                prev = s
            }
            val rms = sqrt(energy / FRAME_SIZE)
            if (rms >= MIN_VOICED_RMS) {
                voicedFrames++
                zcrSum += zc.toFloat() / FRAME_SIZE

                val pitch = estimatePitchHz(samples, pos, FRAME_SIZE, sampleRate)
                if (pitch != null) pitches.add(pitch)

                for (i in 0 until FRAME_SIZE) {
                    real[i] = samples[pos + i] * hammingWindow[i]
                    imag[i] = 0f
                }
                fft(real, imag)

                var magSum = 0f
                var weightedSum = 0f
                val half = FRAME_SIZE / 2
                for (k in 1 until half) {
                    val m = sqrt(real[k] * real[k] + imag[k] * imag[k])
                    mag[k] = m
                    magSum += m
                    weightedSum += m * k
                }
                if (magSum > 1e-6f) {
                    centroidSum += (weightedSum / magSum) / half
                }

                // 12 log-spaced frequency bands between ~120 Hz and ~7.6 kHz
                val frameBands = computeLogBands(mag, sampleRate)
                for (b in 0 until Voiceprint.BAND_COUNT) {
                    bandAccum[b] += frameBands[b]
                }
            }
            pos += HOP_SIZE
        }

        if (voicedFrames < MIN_VOICED_FRAMES) return null

        val meanBands = FloatArray(Voiceprint.BAND_COUNT) { b -> bandAccum[b] / voicedFrames }
        val normalizedBands = normalizeVector(meanBands)
        val medianPitch = if (pitches.isNotEmpty()) {
            val sorted = pitches.sorted()
            sorted[sorted.size / 2]
        } else {
            0f
        }

        return Voiceprint(
            pitchHz = medianPitch,
            zcr = zcrSum / voicedFrames,
            spectralCentroid = centroidSum / voicedFrames,
            bandEnergies = normalizedBands,
            sampleCount = 1,
        )
    }

    /** Incrementally folds a new training sample into an existing voiceprint. */
    fun mergeVoiceprint(existing: Voiceprint?, incoming: Voiceprint): Voiceprint {
        if (existing == null) return incoming
        val w1 = existing.sampleCount.toFloat()
        val w2 = incoming.sampleCount.toFloat()
        val total = w1 + w2
        val pitch = when {
            existing.pitchHz <= 0f -> incoming.pitchHz
            incoming.pitchHz <= 0f -> existing.pitchHz
            else -> (existing.pitchHz * w1 + incoming.pitchHz * w2) / total
        }
        val bands = FloatArray(Voiceprint.BAND_COUNT) { i ->
            (existing.bandEnergies[i] * w1 + incoming.bandEnergies[i] * w2) / total
        }
        return Voiceprint(
            pitchHz = pitch,
            zcr = (existing.zcr * w1 + incoming.zcr * w2) / total,
            spectralCentroid = (existing.spectralCentroid * w1 + incoming.spectralCentroid * w2) / total,
            bandEnergies = normalizeVector(bands),
            sampleCount = (existing.sampleCount + incoming.sampleCount).coerceAtMost(20),
        )
    }

    /**
     * Returns a similarity score in 0f..1f comparing live voiceprint against an enrolled one.
     * Combines spectral envelope cosine similarity, fundamental pitch proximity, centroid & ZCR.
     */
    fun matchScore(candidate: Voiceprint, enrolled: Voiceprint): Float {
        val cosine = cosineSimilarity(candidate.bandEnergies, enrolled.bandEnergies)
        // Map typical same-speaker cosine (~0.5..0.98) smoothly into 0..1
        val bandSim = ((cosine + 0.15f) / 1.15f).coerceIn(0f, 1f)

        val pitchSim = if (candidate.pitchHz > 0f && enrolled.pitchHz > 0f) {
            val semitoneDiff = abs(12.0 * ln((candidate.pitchHz / enrolled.pitchHz).toDouble()) / ln(2.0))
            exp(-semitoneDiff * semitoneDiff / 24.0).toFloat()
        } else {
            0.55f
        }

        val centroidDiff = abs(candidate.spectralCentroid - enrolled.spectralCentroid)
        val centroidSim = exp(-(centroidDiff * centroidDiff) / 0.015f)

        val zcrDiff = abs(candidate.zcr - enrolled.zcr)
        val zcrSim = exp(-(zcrDiff * zcrDiff) / 0.008f)

        return (bandSim * 0.50f + pitchSim * 0.30f + centroidSim * 0.12f + zcrSim * 0.08f)
            .coerceIn(0f, 1f)
    }

    private fun estimatePitchHz(samples: FloatArray, offset: Int, len: Int, sampleRate: Int): Float? {
        val minLag = (sampleRate / MAX_PITCH_HZ).toInt().coerceAtLeast(16)
        val maxLag = (sampleRate / MIN_PITCH_HZ).toInt().coerceAtMost(len / 2)
        var bestLag = -1
        var bestCorr = 0f

        var zeroLag = 0f
        for (i in 0 until len - maxLag) {
            val s = samples[offset + i]
            zeroLag += s * s
        }
        if (zeroLag < 1e-5f) return null

        for (lag in minLag..maxLag) {
            var corr = 0f
            var lagEnergy = 0f
            for (i in 0 until len - maxLag) {
                val a = samples[offset + i]
                val b = samples[offset + i + lag]
                corr += a * b
                lagEnergy += b * b
            }
            val norm = sqrt(zeroLag * lagEnergy).coerceAtLeast(1e-6f)
            val r = corr / norm
            if (r > bestCorr) {
                bestCorr = r
                bestLag = lag
            }
        }
        // Require a clear periodic peak so unvoiced fricatives/noise don't skew pitch.
        return if (bestCorr >= 0.42f && bestLag > 0) sampleRate.toFloat() / bestLag else null
    }

    private fun computeLogBands(mag: FloatArray, sampleRate: Int): FloatArray {
        val half = mag.size
        val minFreq = 120.0
        val maxFreq = minOf(sampleRate / 2.0 - 200.0, 7600.0)
        val ratio = maxFreq / minFreq
        val out = FloatArray(Voiceprint.BAND_COUNT)
        for (b in 0 until Voiceprint.BAND_COUNT) {
            val f0 = minFreq * Math.pow(ratio, b.toDouble() / Voiceprint.BAND_COUNT)
            val f1 = minFreq * Math.pow(ratio, (b + 1).toDouble() / Voiceprint.BAND_COUNT)
            val k0 = (f0 * (half * 2) / sampleRate).toInt().coerceIn(1, half - 1)
            val k1 = (f1 * (half * 2) / sampleRate).toInt().coerceIn(k0, half - 1)
            var sum = 0f
            for (k in k0..k1) sum += mag[k]
            val avg = sum / (k1 - k0 + 1)
            out[b] = ln((avg + 1e-4f).toDouble()).toFloat()
        }
        return out
    }

    private fun normalizeVector(v: FloatArray): FloatArray {
        var mean = 0f
        for (x in v) mean += x
        mean /= v.size.coerceAtLeast(1)
        val centered = FloatArray(v.size) { i -> v[i] - mean }
        var normSq = 0f
        for (x in centered) normSq += x * x
        val norm = sqrt(normSq)
        if (norm < 1e-6f) return centered
        return FloatArray(centered.size) { i -> centered[i] / norm }
    }

    private fun cosineSimilarity(a: FloatArray, b: FloatArray): Float {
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
        return if (denom < 1e-6f) 0f else (dot / denom).coerceIn(-1f, 1f)
    }

    private fun fft(real: FloatArray, imag: FloatArray) {
        val n = real.size
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while ((j and bit) != 0) {
                j = j xor bit
                bit = bit shr 1
            }
            j = j xor bit
            if (i < j) {
                val tr = real[i]; real[i] = real[j]; real[j] = tr
                val ti = imag[i]; imag[i] = imag[j]; imag[j] = ti
            }
        }
        var len = 2
        while (len <= n) {
            val ang = -2.0 * PI / len
            val wlenRe = cos(ang).toFloat()
            val wlenIm = sin(ang).toFloat()
            var i = 0
            while (i < n) {
                var wRe = 1f
                var wIm = 0f
                val half = len / 2
                for (k in 0 until half) {
                    val uRe = real[i + k]
                    val uIm = imag[i + k]
                    val vRe = real[i + k + half] * wRe - imag[i + k + half] * wIm
                    val vIm = real[i + k + half] * wIm + imag[i + k + half] * wRe
                    real[i + k] = uRe + vRe
                    imag[i + k] = uIm + vIm
                    real[i + k + half] = uRe - vRe
                    imag[i + k + half] = uIm - vIm
                    val nextRe = wRe * wlenRe - wIm * wlenIm
                    wIm = wRe * wlenIm + wIm * wlenRe
                    wRe = nextRe
                }
                i += len
            }
            len = len shl 1
        }
    }

    private fun computeRms(pcm: ByteArray, length: Int = pcm.size): Float {
        if (length < 2) return 0f
        var sum = 0.0
        val count = length / 2
        var i = 0
        while (i + 1 < length) {
            val s = ((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xFF)).toShort().toDouble()
            sum += s * s
            i += 2
        }
        return (sqrt(sum / count) / 32768.0).toFloat().coerceIn(0f, 1f)
    }

    /**
     * Stateful lightweight stream helper for live voice sessions (Gemini Live).
     * Accumulates ~0.9s of active speech chunks and emits an updated Voiceprint without blocking audio.
     */
    class StreamBuffer(private val targetBytes: Int = 28_800) { // 0.9s @ 16kHz PCM16
        private val buffer = ByteArray(targetBytes)
        private var size = 0

        fun pushSpeechChunk(chunk: ByteArray): Voiceprint? {
            val copy = minOf(chunk.size, targetBytes - size)
            if (copy > 0) {
                System.arraycopy(chunk, 0, buffer, size, copy)
                size += copy
            }
            if (size < targetBytes) return null
            val vp = extractVoiceprint(buffer, SAMPLE_RATE)
            size = 0
            return vp
        }

        fun reset() {
            size = 0
        }
    }
}
