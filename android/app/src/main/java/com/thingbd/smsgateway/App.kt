package com.thingbd.smsgateway

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        HeartbeatWorker.schedule(this)
    }
}
