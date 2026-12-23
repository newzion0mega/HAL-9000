package com.discoveryone.hal9000

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.PixelFormat
import android.hardware.camera2.CameraManager
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.BatteryManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Base64
import android.util.DisplayMetrics
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.Toast
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import kotlin.math.abs

class HalOverlayService : Service() {

    companion object {
        const val ACTION_START = "com.discoveryone.hal9000.OVERLAY_START"
        const val ACTION_STOP = "com.discoveryone.hal9000.OVERLAY_STOP"
        const val ACTION_SET_PROJECTION = "com.discoveryone.hal9000.SET_PROJECTION"
        const val ACTION_SEND_IMAGE = "com.discoveryone.hal9000.SEND_IMAGE"
        const val EXTRA_RESULT_CODE = "result_code"
        const val EXTRA_RESULT_DATA = "result_data"
        const val EXTRA_IMAGE_B64 = "image_b64"
        const val EXTRA_IMAGE_PROMPT = "image_prompt"
        const val EXTRA_VISION_KIND = "vision_kind"
        const val EXTRA_CAPTURE_NOW = "capture_now"

        private const val CHANNEL_ID = "hal9000_overlay"
        private const val NOTIF_ID = 9000

        @Volatile
        var isRunning: Boolean = false
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var wm: WindowManager
    private var rootLayout: LinearLayout? = null
    private var halView: HalPanelView? = null
    private var layoutParams: WindowManager.LayoutParams? = null
    private val recorder = HalVoiceRecorder()

    private var mediaProjection: MediaProjection? = null
    private var telemetryRunnable: Runnable? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        createNotificationChannel()
        startAsForeground(hasProjection = false)
        attachOverlayWindow()
        startTelemetryLoop()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_SET_PROJECTION -> {
                val resCode = intent.getIntExtra(EXTRA_RESULT_CODE, Activity.RESULT_CANCELED)
                @Suppress("DEPRECATION")
                val resData: Intent? = intent.getParcelableExtra(EXTRA_RESULT_DATA)
                if (resCode == Activity.RESULT_OK && resData != null) {
                    startAsForeground(hasProjection = true)
                    val mpm = getSystemService(MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
                    mediaProjection?.stop()
                    mediaProjection = mpm.getMediaProjection(resCode, resData)
                    if (intent.getBooleanExtra(EXTRA_CAPTURE_NOW, true)) {
                        mainHandler.postDelayed({ captureLiveScreenAndSend() }, 320L)
                    }
                }
            }
            ACTION_SEND_IMAGE -> {
                val b64 = intent.getStringExtra(EXTRA_IMAGE_B64)
                val prompt = intent.getStringExtra(EXTRA_IMAGE_PROMPT) ?: "HAL, look at this image and describe what you see."
                val kind = intent.getStringExtra(EXTRA_VISION_KIND) ?: "webcam"
                if (!b64.isNullOrBlank()) {
                    sendVisionPrompt(prompt, kind, b64)
                }
            }
        }
        return START_STICKY
    }

    private fun createNotificationChannel() {
        val nm = getSystemService(NotificationManager::class.java)
        val ch = NotificationChannel(
            CHANNEL_ID,
            "HAL 9000 Floating Interface",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Keeps HAL 9000 floating rectangular overlay & voice active"
        }
        nm.createNotificationChannel(ch)
    }

    private fun startAsForeground(hasProjection: Boolean) {
        val openIntent = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val stopIntent = PendingIntent.getService(
            this, 1, Intent(this, HalOverlayService::class.java).apply { action = ACTION_STOP },
            PendingIntent.FLAG_IMMUTABLE
        )
        val notif = Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("HAL 9000 Active")
            .setContentText("Tap HAL's red eye anytime to speak")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(openIntent)
            .addAction(Notification.Action.Builder(null, "Close Overlay", stopIntent).build())
            .setOngoing(true)
            .build()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            var fgsType = ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            if (hasProjection) {
                fgsType = fgsType or ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
            }
            startForeground(NOTIF_ID, notif, fgsType)
        } else {
            startForeground(NOTIF_ID, notif)
        }
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun attachOverlayWindow() {
        val panelW = dp(136)
        val panelH = dp(278)

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.argb(235, 7, 8, 10))
            setPadding(dp(3), dp(3), dp(3), dp(3))
        }

        val hal = HalPanelView(this).apply {
            layoutParams = LinearLayout.LayoutParams(panelW, panelH)
        }
        halView = hal
        container.addView(hal)

        // Sleek 4-button micro-bar under the rectangular HAL panel (zero video player controls!)
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(panelW, dp(30)).apply {
                topMargin = dp(3)
            }
        }

        fun makeMiniBtn(label: String, bgHex: String, onClick: () -> Unit): Button {
            return Button(this).apply {
                text = label
                textSize = 9.5f
                setTextColor(Color.WHITE)
                setBackgroundColor(Color.parseColor(bgHex))
                setPadding(0, 0, 0, 0)
                minWidth = 0
                minimumWidth = 0
                minHeight = 0
                minimumHeight = 0
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                    marginEnd = dp(2)
                }
                setOnClickListener { onClick() }
            }
        }

        bar.addView(makeMiniBtn("CAM", "#144D31") {
            val i = Intent(this, CaptureBridgeActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                putExtra(CaptureBridgeActivity.EXTRA_MODE, CaptureBridgeActivity.MODE_CAMERA)
            }
            startActivity(i)
        })
        bar.addView(makeMiniBtn("SCR", "#1A3A5C") {
            if (mediaProjection != null) {
                captureLiveScreenAndSend()
            } else {
                val i = Intent(this, CaptureBridgeActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    putExtra(CaptureBridgeActivity.EXTRA_MODE, CaptureBridgeActivity.MODE_SCREEN)
                }
                startActivity(i)
            }
        })
        bar.addView(makeMiniBtn("APP", "#1E5AA8") {
            val i = Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
            }
            startActivity(i)
        })
        bar.addView(makeMiniBtn("✕", "#7A1216") {
            stopSelf()
        })

        container.addView(bar)

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = dp(18)
            y = dp(90)
        }

        // Smooth drag-to-move + direct tap-on-red-eye to start/stop PTT!
        var downRawX = 0f
        var downRawY = 0f
        var startX = 0
        var startY = 0
        var moved = false
        val slop = dp(10).toFloat()

        hal.setOnTouchListener { _, ev ->
            when (ev.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downRawX = ev.rawX
                    downRawY = ev.rawY
                    startX = params.x
                    startY = params.y
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = ev.rawX - downRawX
                    val dy = ev.rawY - downRawY
                    if (abs(dx) > slop || abs(dy) > slop) moved = true
                    if (moved) {
                        params.x = (startX + dx).toInt()
                        params.y = (startY + dy).toInt()
                        wm.updateViewLayout(container, params)
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        onEyeTapped()
                    }
                    true
                }
                else -> false
            }
        }

        rootLayout = container
        layoutParams = params
        wm.addView(container, params)
    }

    private fun onEyeTapped() {
        // Stop any current speech playback first so HAL doesn't talk over you
        HalApiClient.stopSpeaking()

        if (recorder.isRecording()) {
            recorder.stopEarly()
            return
        }

        halView?.setHalState(HalVisualState.LISTENING, "● LISTENING...")
        recorder.startRecording(
            onRms = { rms -> halView?.setRms(rms) },
            onFinished = { wavBytes ->
                if (wavBytes == null) {
                    mainHandler.post { halView?.setHalState(HalVisualState.IDLE, "NO SPEECH HEARD") }
                    return@startRecording
                }
                mainHandler.post { halView?.setHalState(HalVisualState.THINKING, "THINKING...") }
                scope.launch {
                    val reply = HalApiClient.transcribeWav(this@HalOverlayService, wavBytes, transcribeOnly = false)
                    handleHalReply(reply)
                }
            }
        )
    }

    private fun sendVisionPrompt(prompt: String, kind: String, imageB64: String) {
        mainHandler.post { halView?.setHalState(HalVisualState.THINKING, "ANALYZING...") }
        scope.launch {
            val reply = HalApiClient.sendChat(
                this@HalOverlayService,
                text = prompt,
                includeVision = kind,
                clientImageB64 = imageB64
            )
            handleHalReply(reply)
        }
    }

    private fun handleHalReply(reply: HalReply) {
        if (!reply.ok) {
            mainHandler.post {
                halView?.setHalState(HalVisualState.ERROR, "SERVER ERROR")
                Toast.makeText(this, "HAL error: ${reply.error ?: "Check server URL"}", Toast.LENGTH_SHORT).show()
            }
            return
        }
        val audio = reply.audioB64
        if (!audio.isNullOrBlank()) {
            mainHandler.post { halView?.setHalState(HalVisualState.SPEAKING, "HAL SPEAKING") }
            HalApiClient.playBase64Wav(
                this,
                audio,
                onAmplitude = { amp -> halView?.setRms(amp) },
                onComplete = { halView?.setHalState(HalVisualState.IDLE, null) }
            )
        } else {
            mainHandler.post {
                halView?.setHalState(HalVisualState.IDLE, null)
                if (reply.halText.isNotBlank()) {
                    Toast.makeText(this, reply.halText, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun captureLiveScreenAndSend() {
        val proj = mediaProjection ?: return
        // Briefly hide HAL overlay for 120ms so HAL sees the clean underlying screen!
        mainHandler.post { rootLayout?.visibility = View.INVISIBLE }
        mainHandler.postDelayed({
            try {
                val dm = DisplayMetrics()
                @Suppress("DEPRECATION")
                wm.defaultDisplay.getRealMetrics(dm)
                val w = (dm.widthPixels / 2).coerceAtLeast(360)
                val h = (dm.heightPixels / 2).coerceAtLeast(640)
                val reader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 2)
                var vdisp: VirtualDisplay? = null

                reader.setOnImageAvailableListener({ r ->
                    val img = r.acquireLatestImage() ?: return@setOnImageAvailableListener
                    try {
                        val plane = img.planes[0]
                        val buf = plane.buffer
                        val pixelStride = plane.pixelStride
                        val rowStride = plane.rowStride
                        val rowPadding = rowStride - pixelStride * w
                        val bmp = Bitmap.createBitmap(w + rowPadding / pixelStride, h, Bitmap.Config.ARGB_8888)
                        bmp.copyPixelsFromBuffer(buf)
                        val cropped = Bitmap.createBitmap(bmp, 0, 0, w, h)
                        bmp.recycle()

                        val baos = ByteArrayOutputStream()
                        cropped.compress(Bitmap.CompressFormat.JPEG, 80, baos)
                        cropped.recycle()
                        val b64 = Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP)

                        mainHandler.post { rootLayout?.visibility = View.VISIBLE }
                        sendVisionPrompt(
                            "HAL, look at what is currently on my phone screen and concisely tell me what you see.",
                            "screen",
                            b64
                        )
                    } catch (e: Exception) {
                        mainHandler.post {
                            rootLayout?.visibility = View.VISIBLE
                            Toast.makeText(this, "Screen capture failed: ${e.message}", Toast.LENGTH_SHORT).show()
                        }
                    } finally {
                        img.close()
                        try { vdisp?.release() } catch (_: Exception) {}
                        try { reader.close() } catch (_: Exception) {}
                    }
                }, mainHandler)

                vdisp = proj.createVirtualDisplay(
                    "HALScreenCapture",
                    w, h, dm.densityDpi,
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                    reader.surface, null, mainHandler
                )
            } catch (e: Exception) {
                mainHandler.post {
                    rootLayout?.visibility = View.VISIBLE
                    Toast.makeText(this, "Screen capture error: ${e.message}", Toast.LENGTH_SHORT).show()
                }
            }
        }, 120L)
    }

    private fun startTelemetryLoop() {
        val r = object : Runnable {
            override fun run() {
                scope.launch {
                    val bm = getSystemService(Context.BATTERY_SERVICE) as BatteryManager
                    val battPct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
                    val charging = bm.isCharging
                    val camMgr = getSystemService(Context.CAMERA_SERVICE) as CameraManager
                    val cams = JSONArray()
                    try {
                        camMgr.cameraIdList.forEachIndexed { idx, id ->
                            cams.put(JSONObject().put("id", id).put("label", "Android Camera $idx"))
                        }
                    } catch (_: Exception) {}

                    val payload = JSONObject().apply {
                        put("device_name", "${Build.MANUFACTURER} ${Build.MODEL}")
                        put("platform", "Android ${Build.VERSION.RELEASE} (Native APK)")
                        put("is_mobile", true)
                        put("secure_context", true)
                        put("cameras", cams)
                        put("mics", JSONArray().put(JSONObject().put("id", "android-mic").put("label", "Android Mic")))
                        put("mic_permission", "granted")
                        put("pip_active", true)
                        put("screen_share_live", mediaProjection != null)
                        put("battery", JSONObject().put("level_pct", battPct).put("charging", charging))
                    }
                    HalApiClient.postDeviceTelemetry(this@HalOverlayService, "APK-${Build.MODEL}", payload)
                }
                mainHandler.postDelayed(this, 8000L)
            }
        }
        telemetryRunnable = r
        mainHandler.post(r)
    }

    override fun onDestroy() {
        isRunning = false
        telemetryRunnable?.let { mainHandler.removeCallbacks(it) }
        recorder.stopEarly()
        HalApiClient.stopSpeaking()
        mediaProjection?.stop()
        mediaProjection = null
        rootLayout?.let {
            try { wm.removeView(it) } catch (_: Exception) {}
        }
        rootLayout = null
        scope.cancel()
        super.onDestroy()
    }
}
