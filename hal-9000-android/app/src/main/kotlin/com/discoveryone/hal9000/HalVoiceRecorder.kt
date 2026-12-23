package com.discoveryone.hal9000

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.sqrt

/**
 * Native Android 16kHz PCM WAV voice recorder with real-time RMS VAD auto-stop.
 * Works reliably in BOTH Foreground Activity and Background Overlay Foreground Service!
 */
class HalVoiceRecorder {
    private val recording = AtomicBoolean(false)
    private var workerThread: Thread? = null

    fun isRecording(): Boolean = recording.get()

    fun stopEarly() {
        recording.set(false)
    }

    @SuppressLint("MissingPermission")
    fun startRecording(
        maxDurationMs: Long = 14000L,
        silenceAutoStopMs: Long = 1350L,
        onRms: (Float) -> Unit,
        onFinished: (ByteArray?) -> Unit
    ) {
        if (!recording.compareAndSet(false, true)) return

        workerThread = Thread {
            val sampleRate = 16000
            val channelConfig = AudioFormat.CHANNEL_IN_MONO
            val audioFormat = AudioFormat.ENCODING_PCM_16BIT
            val minBuf = AudioRecord.getMinBufferSize(sampleRate, channelConfig, audioFormat).coerceAtLeast(3200)

            var recorder: AudioRecord? = null
            val pcmOut = ByteArrayOutputStream()
            try {
                recorder = AudioRecord(
                    MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                    sampleRate,
                    channelConfig,
                    audioFormat,
                    minBuf * 2
                )
                if (recorder.state != AudioRecord.STATE_INITIALIZED) {
                    recorder.release()
                    recorder = AudioRecord(
                        MediaRecorder.AudioSource.MIC,
                        sampleRate,
                        channelConfig,
                        audioFormat,
                        minBuf * 2
                    )
                }
                if (recorder.state != AudioRecord.STATE_INITIALIZED) {
                    recording.set(false)
                    onFinished(null)
                    return@Thread
                }

                recorder.startRecording()
                val shortBuf = ShortArray(1024)
                val startedAt = System.currentTimeMillis()
                var heardSpeech = false
                var lastSpeechAt = startedAt
                var noiseFloor = 0.008f

                while (recording.get()) {
                    val read = recorder.read(shortBuf, 0, shortBuf.size)
                    if (read > 0) {
                        var sumSq = 0.0
                        for (i in 0 until read) {
                            val s = shortBuf[i].toInt()
                            pcmOut.write(s and 0xFF)
                            pcmOut.write((s shr 8) and 0xFF)
                            val norm = s / 32768.0
                            sumSq += norm * norm
                        }
                        val rms = sqrt(sumSq / read).toFloat()
                        onRms((rms * 4.5f).coerceIn(0f, 1f))

                        val now = System.currentTimeMillis()
                        val threshold = (noiseFloor * 2.4f).coerceIn(0.015f, 0.08f)
                        if (rms >= threshold) {
                            heardSpeech = true
                            lastSpeechAt = now
                        } else if (!heardSpeech) {
                            noiseFloor = noiseFloor * 0.92f + rms * 0.08f
                        }

                        val elapsed = now - startedAt
                        if (elapsed >= maxDurationMs) break
                        if (heardSpeech && (now - lastSpeechAt) >= silenceAutoStopMs && elapsed > 900L) {
                            break
                        }
                        if (!heardSpeech && elapsed > 6000L) {
                            break
                        }
                    }
                }
            } catch (_: Exception) {
                // Return whatever was captured if valid
            } finally {
                recording.set(false)
                onRms(0f)
                try {
                    recorder?.stop()
                    recorder?.release()
                } catch (_: Exception) {}
            }

            val pcm = pcmOut.toByteArray()
            if (pcm.size < 4000) {
                onFinished(null)
            } else {
                onFinished(wrapPcmAsWav(pcm, 16000))
            }
        }.also { it.start() }
    }

    private fun wrapPcmAsWav(pcm: ByteArray, sampleRate: Int): ByteArray {
        val totalDataLen = pcm.size + 36
        val byteRate = sampleRate * 2
        val header = ByteArray(44)
        header[0] = 'R'.code.toByte(); header[1] = 'I'.code.toByte()
        header[2] = 'F'.code.toByte(); header[3] = 'F'.code.toByte()
        header[4] = (totalDataLen and 0xFF).toByte()
        header[5] = ((totalDataLen shr 8) and 0xFF).toByte()
        header[6] = ((totalDataLen shr 16) and 0xFF).toByte()
        header[7] = ((totalDataLen shr 24) and 0xFF).toByte()
        header[8] = 'W'.code.toByte(); header[9] = 'A'.code.toByte()
        header[10] = 'V'.code.toByte(); header[11] = 'E'.code.toByte()
        header[12] = 'f'.code.toByte(); header[13] = 'm'.code.toByte()
        header[14] = 't'.code.toByte(); header[15] = ' '.code.toByte()
        header[16] = 16; header[17] = 0; header[18] = 0; header[19] = 0
        header[20] = 1; header[21] = 0 // PCM
        header[22] = 1; header[23] = 0 // Mono
        header[24] = (sampleRate and 0xFF).toByte()
        header[25] = ((sampleRate shr 8) and 0xFF).toByte()
        header[26] = ((sampleRate shr 16) and 0xFF).toByte()
        header[27] = ((sampleRate shr 24) and 0xFF).toByte()
        header[28] = (byteRate and 0xFF).toByte()
        header[29] = ((byteRate shr 8) and 0xFF).toByte()
        header[30] = ((byteRate shr 16) and 0xFF).toByte()
        header[31] = ((byteRate shr 24) and 0xFF).toByte()
        header[32] = 2; header[33] = 0 // Block align
        header[34] = 16; header[35] = 0 // 16-bit
        header[36] = 'd'.code.toByte(); header[37] = 'a'.code.toByte()
        header[38] = 't'.code.toByte(); header[39] = 'a'.code.toByte()
        header[40] = (pcm.size and 0xFF).toByte()
        header[41] = ((pcm.size shr 8) and 0xFF).toByte()
        header[42] = ((pcm.size shr 16) and 0xFF).toByte()
        header[43] = ((pcm.size shr 24) and 0xFF).toByte()
        return header + pcm
    }
}
