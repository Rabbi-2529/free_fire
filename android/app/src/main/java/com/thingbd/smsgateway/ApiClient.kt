package com.thingbd.smsgateway

import android.content.Context
import com.thingbd.smsgateway.Prefs.apiKey
import com.thingbd.smsgateway.Prefs.deviceId
import com.thingbd.smsgateway.Prefs.hmacSecret
import com.thingbd.smsgateway.Prefs.serverUrl
import com.thingbd.smsgateway.db.QueuedSms
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class ApiClient(private val ctx: Context) {

    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    private val JSON = "application/json; charset=utf-8".toMediaType()

    data class PairResult(val ok: Boolean, val error: String? = null)

    /** One-time pairing exchange. */
    fun pair(server: String, code: String, modelName: String, sim: String): PairResult {
        return try {
            val payload = JSONObject()
                .put("pairing_code", code)
                .put("model_name", modelName)
                .put("sim_number", sim)
                .toString()
            val req = Request.Builder()
                .url("${server.trimEnd('/')}/api/pair/")
                .post(payload.toByteArray().toRequestBody(JSON))
                .build()
            http.newCall(req).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val msg = runCatching { JSONObject(text).optString("detail") }.getOrNull()
                    return PairResult(false, msg ?: "HTTP ${resp.code}")
                }
                val j = JSONObject(text)
                with(ctx) {
                    serverUrl = server
                    deviceId = j.getString("device_id")
                    apiKey = j.getString("api_key")
                    hmacSecret = j.getString("hmac_secret")
                }
                PairResult(true)
            }
        } catch (e: Exception) {
            PairResult(false, e.message ?: "Network error")
        }
    }

    /** POST a batch of queued SMS. Returns the ids the server accepted (stored or duplicate). */
    fun forward(items: List<QueuedSms>): List<Long>? {
        if (items.isEmpty()) return emptyList()
        val arr = JSONArray()
        items.forEach {
            arr.put(
                JSONObject()
                    .put("client_msg_id", it.clientMsgId)
                    .put("sender", it.sender)
                    .put("body", it.body)
                    .put("sim_slot", it.simSlot)
                    .put("received_at", it.receivedAt)
            )
        }
        val raw = JSONObject().put("messages", arr).toString().toByteArray(Charsets.UTF_8)
        return signedPost("/api/sms/", raw)?.let { items.map { q -> q.id } }
    }

    fun ping(): Boolean = signedPost("/api/ping/", "{}".toByteArray()) != null

    private fun signedPost(path: String, raw: ByteArray): String? {
        val server = ctx.serverUrl
        val devId = ctx.deviceId
        if (server.isEmpty() || devId.isEmpty()) return null
        val ts = (System.currentTimeMillis() / 1000).toString()
        val sig = Crypto.signature(ctx.hmacSecret, devId, ts, raw)
        return try {
            val req = Request.Builder()
                .url("${server.trimEnd('/')}$path")
                .addHeader("X-Device-Id", devId)
                .addHeader("X-Api-Key", ctx.apiKey)
                .addHeader("X-Timestamp", ts)
                .addHeader("X-Signature", sig)
                .post(raw.toRequestBody(JSON))
                .build()
            http.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) resp.body?.string().orEmpty() else null
            }
        } catch (e: Exception) {
            null
        }
    }
}
