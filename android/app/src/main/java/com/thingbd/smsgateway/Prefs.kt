package com.thingbd.smsgateway

import android.content.Context

/**
 * Stores the server URL and the secrets received at pairing time.
 * Declared as top-level Context extensions so call sites can use `ctx.serverUrl`.
 */
private const val PREFS_FILE = "sms_gateway_prefs"

private fun Context.prefs() = getSharedPreferences(PREFS_FILE, Context.MODE_PRIVATE)

var Context.serverUrl: String
    get() = prefs().getString("server", "") ?: ""
    set(v) { prefs().edit().putString("server", v.trimEnd('/')).apply() }

// NB: named pairedDeviceId, not deviceId — Context.getDeviceId(): Int exists in
// API 34 and a member would shadow a `deviceId` extension.
var Context.pairedDeviceId: String
    get() = prefs().getString("device_id", "") ?: ""
    set(v) { prefs().edit().putString("device_id", v).apply() }

var Context.apiKey: String
    get() = prefs().getString("api_key", "") ?: ""
    set(v) { prefs().edit().putString("api_key", v).apply() }

var Context.hmacSecret: String
    get() = prefs().getString("hmac_secret", "") ?: ""
    set(v) { prefs().edit().putString("hmac_secret", v).apply() }

var Context.deviceName: String
    get() = prefs().getString("device_name", "") ?: ""
    set(v) { prefs().edit().putString("device_name", v).apply() }

fun Context.isPaired(): Boolean =
    serverUrl.isNotEmpty() && pairedDeviceId.isNotEmpty() && apiKey.isNotEmpty() && hmacSecret.isNotEmpty()

fun Context.clearPairing() {
    prefs().edit().remove("device_id").remove("api_key")
        .remove("hmac_secret").remove("device_name").apply()
}
