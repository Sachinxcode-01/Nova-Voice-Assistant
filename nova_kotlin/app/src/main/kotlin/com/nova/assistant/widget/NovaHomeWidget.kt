package com.nova.assistant.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import com.nova.assistant.MainActivity
import com.nova.assistant.R

/**
 * Minimal shadcn/ui Zinc Dark home-screen widget ("Ask Nova") for instant one-tap voice launch.
 */
class NovaHomeWidget : AppWidgetProvider() {
    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray,
    ) {
        val voiceIntent = Intent(context, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            putExtra(MainActivity.EXTRA_AUTO_START_VOICE, true)
        }
        val voicePi = PendingIntent.getActivity(
            context,
            801,
            voiceIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        for (appWidgetId in appWidgetIds) {
            val views = RemoteViews(context.packageName, R.layout.nova_widget).apply {
                setOnClickPendingIntent(R.id.nova_widget_root, voicePi)
                setOnClickPendingIntent(R.id.nova_widget_mic_btn, voicePi)
            }
            appWidgetManager.updateAppWidget(appWidgetId, views)
        }
    }
}
