package com.thingbd.smsgateway

import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** Mirrors the server's signature scheme (devices/auth.py). */
object Crypto {
    private fun sha256Hex(bytes: ByteArray): String {
        val md = MessageDigest.getInstance("SHA-256")
        return md.digest(bytes).joinToString("") { "%02x".format(it) }
    }

    fun signature(hmacSecret: String, deviceId: String, timestamp: String, rawBody: ByteArray): String {
        val bodyHash = sha256Hex(rawBody)
        val message = "$deviceId\n$timestamp\n$bodyHash".toByteArray(Charsets.UTF_8)
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(hmacSecret.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        return mac.doFinal(message).joinToString("") { "%02x".format(it) }
    }
}
