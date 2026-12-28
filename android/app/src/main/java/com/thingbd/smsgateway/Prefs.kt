package com.thingbd.smsgateway

import android.content.Context

/** Stores the server URL and the secrets received at pairing time. */
object Prefs {
    private const val FILE = "sms_gateway_prefs"

    fun get(ctx: Context) = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    var Context.serverUrl: String
        get() = get(this).getString("server", "") ?: ""
        set(v) { get(this).edit().putString("server", v.trimEnd('/')).apply() }

    var Context.deviceId: String
        get() = get(this).getString("device_id", "") ?: ""
        set(v) { get(this).edit().putString("device_id", v).apply() }

    var Context.apiKey: String
        get() = get(this).getString("api_key", "") ?: ""
        set(v) { get(this).edit().putString("api_key", v).apply() }

    var Context.hmacSecret: String
        get() = get(this).getString("hmac_secret", "") ?: ""
        set(v) { get(this).edit().putString("hmac_secret", v).apply() }

    var Context.deviceName: String
        get() = get(this).getString("device_name", "") ?: ""
        set(v) { get(this).edit().putString("device_name", v).apply() }

    fun Context.isPaired(): Boolean =
        serverUrl.isNotEmpty() && deviceId.isNotEmpty() && apiKey.isNotEmpty() && hmacSecret.isNotEmpty()

    fun Context.clearPairing() {
        get(this).edit().remove("device_id").remove("api_key")
            .remove("hmac_secret").remove("device_name").apply()
    }
}
