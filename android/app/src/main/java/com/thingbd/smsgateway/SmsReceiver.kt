package com.thingbd.smsgateway

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.provider.Telephony
import android.telephony.SmsMessage
import com.thingbd.smsgateway.Prefs.isPaired
import com.thingbd.smsgateway.db.QueueDb
import com.thingbd.smsgateway.db.QueuedSms
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.util.UUID

/** Captures incoming SMS (physical SIM), queues them, and kicks the forwarder. */
class SmsReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return
        if (!context.isPaired()) return

        val msgs = Telephony.Sms.Intents.getMessagesFromIntent(intent) ?: return
        if (msgs.isEmpty()) return

        // Multipart SMS arrive as several SmsMessage parts of one message.
        val sender = msgs[0].displayOriginatingAddress ?: msgs[0].originatingAddress ?: ""
        val body = StringBuilder()
        var tsMillis = System.currentTimeMillis()
        for (m: SmsMessage in msgs) {
            body.append(m.messageBody ?: "")
            tsMillis = m.timestampMillis
        }
        val simSlot = intent.extras?.let { extractSlot(it) } ?: 0

        val queued = QueuedSms(
            clientMsgId = UUID.randomUUID().toString(),
            sender = sender,
            body = body.toString(),
            simSlot = simSlot,
            receivedAt = tsMillis / 1000
        )

        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                QueueDb.get(context).dao().insert(queued)
                ForwardWorker.enqueue(context)
            } finally {
                pending.finish()
            }
        }
    }

    private fun extractSlot(extras: Bundle): Int {
        // Different OEMs use different keys; best-effort.
        for (key in listOf("slot", "simId", "subscription", "phone", "android.telephony.extra.SLOT_INDEX")) {
            if (extras.containsKey(key)) {
                val v = extras.get(key)
                if (v is Int) return v
            }
        }
        return 0
    }
}
