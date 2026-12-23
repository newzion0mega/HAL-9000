package com.discoveryone.hal9000

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

/**
 * Default Home Screen: Movie-Accurate Rectangular HAL 9000 Wall Panel.
 *  - Tap the red eye directly to talk (native PCM WAV -> faster-whisper -> Piper HAL voice).
 *  - Tap POP OUT to launch the true OS floating rectangular HAL overlay AND auto-minimize the app!
 *  - Tap CONSOLE for the full 12-screen Discovery One telemetry, multi-chats, MEM editor & commands.
 */
class MainActivity : Activity() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var halView: HalPanelView
    private lateinit var captionView: TextView
    private lateinit var serverStatusView: TextView
    private val recorder = HalVoiceRecorder()
    private var pendingPopoutAfterPerms = false

    companion object {
        private const val REQ_PERMS = 100
        private const val REQ_OVERLAY = 101
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildUi()
        requestRuntimePermissions()
        refreshServerBadge()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setBackgroundColor(Color.parseColor("#040507"))
            setPadding(dp(14), dp(18), dp(14), dp(16))
        }

        serverStatusView = TextView(this).apply {
            typeface = Typeface.MONOSPACE
            textSize = 11f
            setTextColor(Color.parseColor("#9AA3B2"))
            gravity = Gravity.CENTER
            text = "SERVER: ${HalPrefs.getServerUrl(this@MainActivity)}"
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
        }
        root.addView(serverStatusView)

        // Centered tall rectangular movie HAL 9000 wall panel (1 : 2.05 aspect)
        val panelWrapper = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                0,
                1f
            )
        }

        val maxH = (resources.displayMetrics.heightPixels * 0.62f).toInt()
        val panelW = (maxH * (300f / 620f)).toInt().coerceAtMost((resources.displayMetrics.widthPixels * 0.78f).toInt())
        val panelH = (panelW * (620f / 300f)).toInt()

        halView = HalPanelView(this).apply {
            layoutParams = LinearLayout.LayoutParams(panelW, panelH)
            setOnClickListener { toggleDirectPtt() }
        }
        panelWrapper.addView(halView)
        root.addView(panelWrapper)

        captionView = TextView(this).apply {
            typeface = Typeface.MONOSPACE
            textSize = 12f
            setTextColor(Color.parseColor("#D6E0F0"))
            setBackgroundColor(Color.parseColor("#0F131B"))
            setPadding(dp(12), dp(8), dp(12), dp(8))
            gravity = Gravity.CENTER
            text = "Tap HAL's red eye to speak · Tap POP OUT to float HAL & auto-minimize"
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(10)
                bottomMargin = dp(10)
            }
        }
        root.addView(captionView)

        // Row 1: POP OUT (Auto-Minimize), CONSOLE, SERVER
        val row1 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(46)
            ).apply { bottomMargin = dp(8) }
        }

        fun makeDockBtn(label: String, bgHex: String, onClick: () -> Unit): Button {
            return Button(this).apply {
                text = label
                typeface = Typeface.MONOSPACE
                textSize = 11.5f
                setTextColor(Color.WHITE)
                setBackgroundColor(Color.parseColor(bgHex))
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                    marginEnd = dp(6)
                }
                setOnClickListener { onClick() }
            }
        }

        row1.addView(makeDockBtn("POP OUT", "#1E5AA8") { launchFloatingOverlayAndMinimize() })
        row1.addView(makeDockBtn("CONSOLE", "#1D2636") {
            startActivity(Intent(this, ConsoleActivity::class.java))
        })
        row1.addView(makeDockBtn("SERVER", "#262235") { showServerPickerDialog() })
        root.addView(row1)

        // Row 2: PTT, STOP
        val row2 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(44)
            )
        }
        row2.addView(makeDockBtn("PTT / TALK", "#144D31") { toggleDirectPtt() })
        row2.addView(makeDockBtn("STOP / STAND DOWN", "#8F1116") {
            recorder.stopEarly()
            HalApiClient.stopSpeaking()
            halView.setHalState(HalVisualState.IDLE, null)
            captionView.text = "Standing down."
            if (HalOverlayService.isRunning) {
                startService(Intent(this, HalOverlayService::class.java).apply { action = HalOverlayService.ACTION_STOP })
            }
        })
        root.addView(row2)

        setContentView(root)
    }

    private fun requestRuntimePermissions() {
        val needed = mutableListOf<String>()
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.RECORD_AUDIO)
        }
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.CAMERA)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        if (needed.isNotEmpty()) {
            requestPermissions(needed.toTypedArray(), REQ_PERMS)
        }
    }

    private fun refreshServerBadge() {
        val url = HalPrefs.getServerUrl(this)
        serverStatusView.text = "CHECKING: $url"
        scope.launch {
            val ok = HalApiClient.checkHealth(this@MainActivity)
            runOnUiThread {
                serverStatusView.text = if (ok) "● ONLINE · $url" else "● OFFLINE · $url (Tap SERVER)"
                serverStatusView.setTextColor(
                    Color.parseColor(if (ok) "#47E38C" else "#FF6B6B")
                )
            }
        }
    }

    private fun toggleDirectPtt() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestRuntimePermissions()
            return
        }
        HalApiClient.stopSpeaking()

        if (recorder.isRecording()) {
            recorder.stopEarly()
            return
        }

        halView.setHalState(HalVisualState.LISTENING, "● LISTENING — SPEAK NOW")
        captionView.text = "Listening... speak to HAL (auto-stops when you pause)"

        recorder.startRecording(
            onRms = { rms -> halView.setRms(rms) },
            onFinished = { wav ->
                if (wav == null) {
                    runOnUiThread {
                        halView.setHalState(HalVisualState.IDLE, null)
                        captionView.text = "No speech detected. Tap HAL's red eye to try again."
                    }
                    return@startRecording
                }
                runOnUiThread {
                    halView.setHalState(HalVisualState.THINKING, "TRANSCRIBING...")
                    captionView.text = "Sending voice to HAL 9000..."
                }
                scope.launch {
                    val reply = HalApiClient.transcribeWav(this@MainActivity, wav, transcribeOnly = false)
                    runOnUiThread {
                        if (!reply.ok) {
                            halView.setHalState(HalVisualState.ERROR, "ERROR")
                            captionView.text = "Error: ${reply.error ?: "Unable to reach HAL server"}"
                            return@runOnUiThread
                        }
                        captionView.text = "YOU: ${reply.transcript}\nHAL: ${reply.halText}"
                        val audio = reply.audioB64
                        if (!audio.isNullOrBlank()) {
                            halView.setHalState(HalVisualState.SPEAKING, "HAL SPEAKING")
                            HalApiClient.playBase64Wav(
                                this@MainActivity,
                                audio,
                                onAmplitude = { a -> halView.setRms(a) },
                                onComplete = { halView.setHalState(HalVisualState.IDLE, null) }
                            )
                        } else {
                            halView.setHalState(HalVisualState.IDLE, null)
                        }
                    }
                }
            }
        )
    }

    private fun launchFloatingOverlayAndMinimize() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            pendingPopoutAfterPerms = true
            requestRuntimePermissions()
            return
        }
        if (!Settings.canDrawOverlays(this)) {
            pendingPopoutAfterPerms = true
            Toast.makeText(this, "Enable 'Display over other apps' for HAL 9000", Toast.LENGTH_LONG).show()
            val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
            @Suppress("DEPRECATION")
            startActivityForResult(intent, REQ_OVERLAY)
            return
        }

        val svc = Intent(this, HalOverlayService::class.java).apply {
            action = HalOverlayService.ACTION_START
        }
        startForegroundService(svc)
        // Auto-minimize the app so HAL floats cleanly on top of your home screen / other apps!
        moveTaskToBack(true)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_OVERLAY && Settings.canDrawOverlays(this) && pendingPopoutAfterPerms) {
            pendingPopoutAfterPerms = false
            launchFloatingOverlayAndMinimize()
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_PERMS && pendingPopoutAfterPerms) {
            pendingPopoutAfterPerms = false
            launchFloatingOverlayAndMinimize()
        }
    }

    private fun showServerPickerDialog() {
        val input = EditText(this).apply {
            setText(HalPrefs.getServerUrl(this@MainActivity))
            setSingleLine(true)
        }
        AlertDialog.Builder(this)
            .setTitle("HAL 9000 Server URL")
            .setMessage("Choose Tailscale (works anywhere) or Home Wi-Fi, or enter custom URL:")
            .setView(input)
            .setPositiveButton("SAVE") { _, _ ->
                HalPrefs.setServerUrl(this, input.text.toString())
                refreshServerBadge()
            }
            .setNeutralButton("TAILSCALE") { _, _ ->
                HalPrefs.setServerUrl(this, HalPrefs.DEFAULT_TAILSCALE_URL)
                refreshServerBadge()
            }
            .setNegativeButton("HOME WI-FI") { _, _ ->
                HalPrefs.setServerUrl(this, HalPrefs.DEFAULT_WIFI_URL)
                refreshServerBadge()
            }
            .show()
    }

    override fun onDestroy() {
        recorder.stopEarly()
        scope.cancel()
        super.onDestroy()
    }
}
