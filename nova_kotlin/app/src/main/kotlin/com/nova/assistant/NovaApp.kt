package com.nova.assistant

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.safety.TouchGuardManager

class NovaApp : Application() {
    companion object {
        const val FOREGROUND_CHANNEL_ID = "nova_assistant_fgs"
    }

    override fun onCreate() {
        super.onCreate()
        NovaHistoryStore.init(this)
        OwnerVerificationStore.init(this)
        TouchGuardManager.init(this)
        val channel = NotificationChannel(
            FOREGROUND_CHANNEL_ID,
            "Nova Voice Assistant",
            NotificationManager.IMPORTANCE_LOW,
        ).apply {
            description = "Keeps Nova connected to LiveKit voice and displays the floating orb."
            setShowBadge(false)
        }
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }
}
