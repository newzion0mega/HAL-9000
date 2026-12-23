package com.discoveryone.hal9000

import android.annotation.SuppressLint
import android.app.Activity
import android.graphics.Color
import android.net.http.SslError
import android.os.Bundle
import android.webkit.PermissionRequest
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout

/**
 * Full Discovery One 12-Screen Telemetry Console, Multi-Chat, MEM Editor & Commands WebView
 * with automatic local HAL HTTPS certificate trust (zero browser SSL warnings).
 */
class ConsoleActivity : Activity() {

    private lateinit var webView: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#07080A"))
        }

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(Color.parseColor("#0D1016"))
            setPadding(16, 12, 16, 12)
        }
        val backBtn = Button(this).apply {
            text = "← BACK TO HAL PANEL"
            setTextColor(Color.WHITE)
            setBackgroundColor(Color.parseColor("#1E5AA8"))
            setOnClickListener { finish() }
        }
        topBar.addView(backBtn)
        root.addView(topBar)

        webView = WebView(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                0,
                1f
            )
            setBackgroundColor(Color.parseColor("#07080A"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW

            webViewClient = object : WebViewClient() {
                @SuppressLint("WebViewClientOnReceivedSslError")
                override fun onReceivedSslError(view: WebView?, handler: SslErrorHandler?, error: SslError?) {
                    // Trust HAL 9000's local self-signed HTTPS certificate seamlessly
                    handler?.proceed()
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onPermissionRequest(request: PermissionRequest?) {
                    request?.grant(request.resources)
                }
            }
        }
        root.addView(webView)
        setContentView(root)

        webView.loadUrl(HalPrefs.getServerUrl(this))
    }

    override fun onDestroy() {
        webView.destroy()
        super.onDestroy()
    }
}
