package com.thingbd.smsgateway

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Re-arm the heartbeat + flush after a reboot. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            HeartbeatWorker.schedule(context)
            ForwardWorker.enqueue(context)
        }
    }
}
