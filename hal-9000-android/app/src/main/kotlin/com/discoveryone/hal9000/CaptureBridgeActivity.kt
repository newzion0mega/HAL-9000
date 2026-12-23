package com.discoveryone.hal9000

import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import android.media.projection.MediaProjectionManager
import android.os.Bundle
import android.provider.MediaStore
import android.util.Base64
import java.io.ByteArrayOutputStream

/**
 * Translucent bridge Activity that acquires Android's MediaProjection screen-capture token
 * or snaps a quick camera photo when triggered from the floating HAL overlay.
 */
class CaptureBridgeActivity : Activity() {

    companion object {
        const val EXTRA_MODE = "capture_mode"
        const val MODE_SCREEN = "screen"
        const val MODE_CAMERA = "camera"
        private const val REQ_SCREEN = 901
        private const val REQ_CAMERA = 902
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val mode = intent.getStringExtra(EXTRA_MODE) ?: MODE_SCREEN
        if (mode == MODE_SCREEN) {
            val mpm = getSystemService(MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
            @Suppress("DEPRECATION")
            startActivityForResult(mpm.createScreenCaptureIntent(), REQ_SCREEN)
        } else {
            val camIntent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
            @Suppress("DEPRECATION")
            startActivityForResult(camIntent, REQ_CAMERA)
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_SCREEN && resultCode == RESULT_OK && data != null) {
            val svc = Intent(this, HalOverlayService::class.java).apply {
                action = HalOverlayService.ACTION_SET_PROJECTION
                putExtra(HalOverlayService.EXTRA_RESULT_CODE, resultCode)
                putExtra(HalOverlayService.EXTRA_RESULT_DATA, data)
                putExtra(HalOverlayService.EXTRA_CAPTURE_NOW, true)
            }
            startForegroundService(svc)
        } else if (requestCode == REQ_CAMERA && resultCode == RESULT_OK && data != null) {
            @Suppress("DEPRECATION")
            val bmp = data.extras?.get("data") as? Bitmap
            if (bmp != null) {
                val baos = ByteArrayOutputStream()
                bmp.compress(Bitmap.CompressFormat.JPEG, 85, baos)
                val b64 = Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP)
                val svc = Intent(this, HalOverlayService::class.java).apply {
                    action = HalOverlayService.ACTION_SEND_IMAGE
                    putExtra(HalOverlayService.EXTRA_IMAGE_B64, b64)
                    putExtra(HalOverlayService.EXTRA_VISION_KIND, "webcam")
                    putExtra(HalOverlayService.EXTRA_IMAGE_PROMPT, "HAL, look at this photo from my phone camera and describe what you see.")
                }
                startForegroundService(svc)
            }
        }
        finish()
    }
}
