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

    data class ReplyCmd(val to: String, val text: String, val simSlot: Int, val inReplyTo: String)
    data class ForwardResult(val acceptedIds: List<Long>, val replies: List<ReplyCmd>)

    /** POST a batch of queued SMS. Returns accepted ids + any auto-reply commands. */
    fun forward(items: List<QueuedSms>): ForwardResult? {
        if (items.isEmpty()) return ForwardResult(emptyList(), emptyList())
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
        val resp = signedPost("/api/sms/", raw) ?: return null
        val replies = mutableListOf<ReplyCmd>()
        runCatching {
            val rs = JSONObject(resp).optJSONArray("replies") ?: JSONArray()
            for (i in 0 until rs.length()) {
                val r = rs.getJSONObject(i)
                replies.add(
                    ReplyCmd(
                        to = r.getString("to"),
                        text = r.getString("text"),
                        simSlot = r.optInt("sim_slot", 0),
                        inReplyTo = r.optString("in_reply_to", "")
                    )
                )
            }
        }
        return ForwardResult(items.map { it.id }, replies)
    }

    /** Log that we sent an auto-reply, so it shows in the dashboard. */
    fun recordSentReply(to: String, text: String, inReplyTo: String, status: String): Boolean {
        val raw = JSONObject()
            .put("to", to).put("text", text)
            .put("in_reply_to", inReplyTo).put("status", status)
            .toString().toByteArray(Charsets.UTF_8)
        return signedPost("/api/sms/sent/", raw) != null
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
