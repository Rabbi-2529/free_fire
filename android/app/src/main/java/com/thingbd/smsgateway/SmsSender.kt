package com.thingbd.smsgateway

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.telephony.SmsManager
import android.telephony.SubscriptionManager
import androidx.core.content.ContextCompat

/** Sends the auto-reply SMS back to the carrier short code (e.g. FF100 → 4003). */
object SmsSender {

    @SuppressLint("MissingPermission")
    fun send(ctx: Context, to: String, text: String, simSlot: Int): Boolean {
        if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.SEND_SMS)
            != PackageManager.PERMISSION_GRANTED) return false
        return try {
            val sm = managerForSlot(ctx, simSlot)
            // Long messages are split into parts.
            val parts = sm.divideMessage(text)
            if (parts.size <= 1) {
                sm.sendTextMessage(to, null, text, null, null)
            } else {
                sm.sendMultipartTextMessage(to, null, parts, null, null)
            }
            true
        } catch (e: Exception) {
            false
        }
    }

    @SuppressLint("MissingPermission")
    private fun managerForSlot(ctx: Context, simSlot: Int): SmsManager {
        // Try to send from the SIM slot that received the original message.
        if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.READ_PHONE_STATE)
            == PackageManager.PERMISSION_GRANTED) {
            try {
                val subs = ContextCompat.getSystemService(ctx, SubscriptionManager::class.java)
                val info = subs?.getActiveSubscriptionInfoForSimSlotIndex(simSlot)
                if (info != null) {
                    val subId = info.subscriptionId
                    return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                        ctx.getSystemService(SmsManager::class.java).createForSubscriptionId(subId)
                    } else {
                        @Suppress("DEPRECATION")
                        SmsManager.getSmsManagerForSubscriptionId(subId)
                    }
                }
            } catch (_: Exception) { /* fall through to default */ }
        }
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            ctx.getSystemService(SmsManager::class.java)
        } else {
            @Suppress("DEPRECATION")
            SmsManager.getDefault()
        }
    }
}
