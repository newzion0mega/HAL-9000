package com.discoveryone.hal9000

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import android.util.Base64
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
import java.security.cert.X509Certificate
import java.util.UUID
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager
import kotlin.math.abs

data class HalReply(
    val ok: Boolean,
    val transcript: String = "",
    val halText: String = "",
    val audioB64: String? = null,
    val error: String? = null
)

object HalApiClient {
    private val sslContext: SSLContext by lazy {
        val trustLocalHal = arrayOf<TrustManager>(object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        })
        SSLContext.getInstance("TLS").apply {
            init(null, trustLocalHal, SecureRandom())
        }
    }

    private val localHostVerifier = HostnameVerifier { _, _ -> true }

    private var activePlayer: MediaPlayer? = null
    private val mainHandler = Handler(Looper.getMainLooper())

    private fun openConn(urlStr: String, method: String, timeoutMs: Int = 60000): HttpURLConnection {
        val conn = URL(urlStr).openConnection() as HttpURLConnection
        if (conn is HttpsURLConnection) {
            conn.sslSocketFactory = sslContext.socketFactory
            conn.hostnameVerifier = localHostVerifier
        }
        conn.requestMethod = method
        conn.connectTimeout = 8000
        conn.readTimeout = timeoutMs
        conn.doInput = true
        return conn
    }

    fun checkHealth(ctx: Context): Boolean {
        return try {
            val conn = openConn("${HalPrefs.getServerUrl(ctx)}/api/health", "GET", 4000)
            val code = conn.responseCode
            conn.disconnect()
            code == 200
        } catch (_: Exception) {
            false
        }
    }

    fun transcribeWav(ctx: Context, wavBytes: ByteArray, transcribeOnly: Boolean = false): HalReply {
        val boundary = "----HAL9000${UUID.randomUUID()}"
        val url = "${HalPrefs.getServerUrl(ctx)}/api/voice/transcribe"
        return try {
            val conn = openConn(url, "POST", 90000)
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")

            val out = ByteArrayOutputStream()
            out.write("--$boundary\r\n".toByteArray())
            out.write("Content-Disposition: form-data; name=\"transcribe_only\"\r\n\r\n".toByteArray())
            out.write((if (transcribeOnly) "true" else "false").toByteArray())
            out.write("\r\n".toByteArray())

            out.write("--$boundary\r\n".toByteArray())
            out.write("Content-Disposition: form-data; name=\"file\"; filename=\"android_ptt.wav\"\r\n".toByteArray())
            out.write("Content-Type: audio/wav\r\n\r\n".toByteArray())
            out.write(wavBytes)
            out.write("\r\n--$boundary--\r\n".toByteArray())

            conn.outputStream.use { it.write(out.toByteArray()) }

            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.bufferedReader()?.readText().orEmpty()
            conn.disconnect()

            if (code !in 200..299) {
                return HalReply(ok = false, error = "HTTP $code: $body")
            }

            val json = JSONObject(body)
            val ok = json.optBoolean("ok", false)
            val transcript = json.optString("transcript", "")
            val replyObj = json.optJSONObject("reply")
            val msgObj = replyObj?.optJSONObject("message")
            val audioObj = replyObj?.optJSONObject("audio")
            val halText = msgObj?.optString("text", "") ?: ""
            val audioB64 = audioObj?.optString("audio_b64", "")?.ifBlank { null }
            val err = json.optString("error", "").ifBlank { null }
            HalReply(ok = ok, transcript = transcript, halText = halText, audioB64 = audioB64, error = err)
        } catch (e: Exception) {
            HalReply(ok = false, error = e.message ?: "Network error")
        }
    }

    fun sendChat(
        ctx: Context,
        text: String,
        includeVision: String? = null,
        clientImageB64: String? = null
    ): HalReply {
        val url = "${HalPrefs.getServerUrl(ctx)}/api/chat"
        return try {
            val conn = openConn(url, "POST", 90000)
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json")

            val payload = JSONObject().apply {
                put("text", text)
                put("speak", true)
                if (includeVision != null) put("include_vision", includeVision)
                if (clientImageB64 != null) put("client_image_b64", clientImageB64)
            }
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use {
                it.write(payload.toString())
            }

            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.bufferedReader()?.readText().orEmpty()
            conn.disconnect()

            if (code !in 200..299) {
                return HalReply(ok = false, error = "HTTP $code")
            }

            val json = JSONObject(body)
            val msgObj = json.optJSONObject("message")
            val audioObj = json.optJSONObject("audio")
            HalReply(
                ok = true,
                transcript = text,
                halText = msgObj?.optString("text", "") ?: "",
                audioB64 = audioObj?.optString("audio_b64", "")?.ifBlank { null }
            )
        } catch (e: Exception) {
            HalReply(ok = false, error = e.message ?: "Network error")
        }
    }

    fun postDeviceTelemetry(ctx: Context, clientId: String, data: JSONObject) {
        try {
            val conn = openConn("${HalPrefs.getServerUrl(ctx)}/api/device-telemetry", "POST", 4000)
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json")
            val body = JSONObject().apply {
                put("client_id", clientId)
                put("data", data)
            }
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body.toString()) }
            conn.responseCode
            conn.disconnect()
        } catch (_: Exception) {
            // Silent telemetry best-effort
        }
    }

    fun stopSpeaking() {
        mainHandler.post {
            try {
                activePlayer?.stop()
                activePlayer?.release()
            } catch (_: Exception) {}
            activePlayer = null
        }
    }

    fun playBase64Wav(
        ctx: Context,
        audioB64: String,
        onAmplitude: (Float) -> Unit,
        onComplete: () -> Unit
    ) {
        try {
            val wavBytes = Base64.decode(audioB64, Base64.DEFAULT)
            val tmp = File(ctx.cacheDir, "hal_reply.wav")
            tmp.writeBytes(wavBytes)

            // Precompute lightweight amplitude envelope at ~20 Hz so the red eye pulses accurately with speech!
            val envelope = computeWavEnvelope(wavBytes)

            mainHandler.post {
                stopSpeaking()
                val mp = MediaPlayer().apply {
                    setAudioAttributes(
                        AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build()
                    )
                    setDataSource(tmp.absolutePath)
                    prepare()
                }
                activePlayer = mp

                val tick = object : Runnable {
                    override fun run() {
                        val player = activePlayer ?: return
                        if (!player.isPlaying) return
                        val idx = (player.currentPosition / 50).coerceIn(0, (envelope.size - 1).coerceAtLeast(0))
                        onAmplitude(if (envelope.isNotEmpty()) envelope[idx] else 0.4f)
                        mainHandler.postDelayed(this, 50)
                    }
                }

                mp.setOnCompletionListener {
                    onAmplitude(0f)
                    try { it.release() } catch (_: Exception) {}
                    if (activePlayer === it) activePlayer = null
                    onComplete()
                }
                mp.setOnErrorListener { p, _, _ ->
                    onAmplitude(0f)
                    try { p.release() } catch (_: Exception) {}
                    if (activePlayer === p) activePlayer = null
                    onComplete()
                    true
                }
                mp.start()
                mainHandler.post(tick)
            }
        } catch (_: Exception) {
            mainHandler.post {
                onAmplitude(0f)
                onComplete()
            }
        }
    }

    private fun computeWavEnvelope(wav: ByteArray): FloatArray {
        if (wav.size <= 44) return floatArrayOf(0.4f)
        val sampleRate = ((wav[24].toInt() and 0xFF) or
            ((wav[25].toInt() and 0xFF) shl 8) or
            ((wav[26].toInt() and 0xFF) shl 16) or
            ((wav[27].toInt() and 0xFF) shl 24)).coerceIn(8000, 48000)
        val samplesPerStep = (sampleRate / 20).coerceAtLeast(100) // 50 ms bins
        val totalSamples = (wav.size - 44) / 2
        val bins = ((totalSamples + samplesPerStep - 1) / samplesPerStep).coerceAtLeast(1)
        val out = FloatArray(bins)
        for (b in 0 until bins) {
            var peak = 0
            val start = b * samplesPerStep
            val end = minOf(totalSamples, start + samplesPerStep)
            var s = start
            while (s < end) {
                val off = 44 + s * 2
                val v = (wav[off].toInt() and 0xFF) or (wav[off + 1].toInt() shl 8)
                val a = abs(v)
                if (a > peak) peak = a
                s += 4
            }
            out[b] = (peak / 24000f).coerceIn(0f, 1f)
        }
        return out
    }
}
