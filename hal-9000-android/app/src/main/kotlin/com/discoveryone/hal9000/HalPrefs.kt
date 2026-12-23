package com.discoveryone.hal9000

import android.content.Context

object HalPrefs {
    private const val PREF_NAME = "hal9000_prefs"
    private const val KEY_SERVER_URL = "server_url"

    const val DEFAULT_TAILSCALE_URL = "https://your-tailscale-host:9443"
    const val DEFAULT_WIFI_URL = "https://192.168.1.100:9443"

    fun getServerUrl(ctx: Context): String {
        val raw = ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
            .getString(KEY_SERVER_URL, DEFAULT_TAILSCALE_URL)
            ?.trim()
            ?.trimEnd('/')
        return if (raw.isNullOrBlank()) DEFAULT_TAILSCALE_URL else raw
    }

    fun setServerUrl(ctx: Context, url: String) {
        val cleaned = url.trim().trimEnd('/')
        if (cleaned.isNotEmpty()) {
            ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
                .edit()
                .putString(KEY_SERVER_URL, cleaned)
                .apply()
        }
    }
}
