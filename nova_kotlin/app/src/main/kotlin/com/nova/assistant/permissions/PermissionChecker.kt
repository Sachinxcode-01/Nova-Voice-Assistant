package com.nova.assistant.permissions

import android.Manifest
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.ContextCompat
import com.nova.assistant.service.NovaAccessibilityService
import com.nova.assistant.service.NovaNotificationService

data class NovaPermissionsSnapshot(
    val microphone: Boolean,
    val camera: Boolean,
    val notifications: Boolean,
    val overlay: Boolean,
    val accessibility: Boolean,
    val notificationListener: Boolean,
    val callLog: Boolean = false,
) {
    val allCoreGranted: Boolean
        get() = microphone && overlay
    val allGranted: Boolean
        get() = microphone && camera && notifications && overlay && accessibility && notificationListener
}

object PermissionChecker {
    fun snapshot(context: Context): NovaPermissionsSnapshot {
        val mic = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED

        val cam = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.CAMERA,
        ) == PackageManager.PERMISSION_GRANTED

        val notif = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }

        val overlay = Settings.canDrawOverlays(context)

        val accComponent = ComponentName(context, NovaAccessibilityService::class.java).flattenToString()
        val accSetting = Settings.Secure.getString(
            context.contentResolver,
            Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
        ).orEmpty()
        val accessibility = accSetting.contains(accComponent) || NovaAccessibilityService.instance != null

        val nlComponent = ComponentName(context, NovaNotificationService::class.java).flattenToString()
        val nlSetting = Settings.Secure.getString(
            context.contentResolver,
            "enabled_notification_listeners",
        ).orEmpty()
        val notifListener = nlSetting.contains(nlComponent) || NovaNotificationService.instance != null

        val callLog = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_CALL_LOG,
        ) == PackageManager.PERMISSION_GRANTED

        return NovaPermissionsSnapshot(
            microphone = mic,
            camera = cam,
            notifications = notif,
            overlay = overlay,
            accessibility = accessibility,
            notificationListener = notifListener,
            callLog = callLog,
        )
    }

    fun overlaySettingsIntent(context: Context): Intent = Intent(
        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
        Uri.parse("package:${context.packageName}"),
    ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    fun accessibilitySettingsIntent(): Intent =
        Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    fun notificationListenerSettingsIntent(): Intent =
        Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    /** Opens App Info so sideloaded APK users can tap ⋮ → "Allow restricted settings" on Android 13+. */
    fun appInfoSettingsIntent(context: Context): Intent = Intent(
        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
        Uri.parse("package:${context.packageName}"),
    ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
}
