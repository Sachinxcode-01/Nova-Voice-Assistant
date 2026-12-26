package com.nova.assistant.ui.profile

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.permissions.PermissionChecker
import com.nova.assistant.safety.HelpMaxManager
import com.nova.assistant.safety.HelpNovaSosService
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.shadcn.ShadcnToggleRow
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.launch

@Composable
fun HelpMaxCard(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var perms by remember { mutableStateOf(HelpMaxManager.permissionStatus(context)) }
    var online by remember { mutableStateOf(HelpMaxManager.isOnline(context)) }
    val geocoderAvailable = remember { HelpMaxManager.hasGeocoder() }
    var cachedAddress by remember { mutableStateOf(HelpMaxManager.readCachedAddress(context)) }
    var trigger by remember(settings.helpMaxTrigger) { mutableStateOf(settings.helpMaxTrigger) }
    var trusted by remember(settings.helpMaxTrustedNumbers) { mutableStateOf(settings.helpMaxTrustedNumbers) }
    var previewText by remember { mutableStateOf("") }
    var testing by remember { mutableStateOf(false) }
    val isTracking by HelpNovaSosService.isTracking.collectAsState()

    val fgPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) {
        perms = HelpMaxManager.permissionStatus(context)
        if (perms.isReady) onShowToast("Help Nova permissions granted")
    }

    val bgLocLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) {
        perms = HelpMaxManager.permissionStatus(context)
        if (perms.backgroundLocation) onShowToast("Background location enabled")
    }

    ShadcnCard {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            ShadcnSectionHeader(
                title = "Help Nova (Lost Phone SOS)",
                description = "When a friend texts your trigger phrase, replies with live location, street address (cached offline), ringer mode, battery health, date/time & calls back.",
                showDivider = true,
                trailing = {
                    ShadcnBadge(
                        text = if (settings.helpMaxEnabled && perms.isReady) "Active"
                        else if (settings.helpMaxEnabled) "Setup"
                        else "Off",
                        tone = if (settings.helpMaxEnabled && perms.isReady) ShadcnTokens.Success
                        else if (settings.helpMaxEnabled) ShadcnTokens.Warning
                        else ShadcnTokens.MutedForeground,
                        filled = settings.helpMaxEnabled,
                    )
                },
            )

            ShadcnToggleRow(
                title = "Enable Help Nova Responder",
                description = "Listens for incoming SMS matching your trigger phrase.",
                checked = settings.helpMaxEnabled,
                onCheckedChange = { enabled ->
                    configStore.update { it.copy(helpMaxEnabled = enabled) }
                    perms = HelpMaxManager.permissionStatus(context)
                },
            )

            ShadcnToggleRow(
                title = "Auto Call Back Sender",
                description = "Places a return call right after sending location & battery SMS.",
                checked = settings.helpMaxAutoCallBack,
                onCheckedChange = { enabled -> configStore.update { it.copy(helpMaxAutoCallBack = enabled) } },
            )

            ShadcnToggleRow(
                title = "Loud Alarm Siren (25s)",
                description = "Rings at max alarm volume even on Silent/Vibrate to find a nearby phone.",
                checked = settings.helpMaxSirenEnabled,
                onCheckedChange = { enabled -> configStore.update { it.copy(helpMaxSirenEnabled = enabled) } },
            )

            ShadcnToggleRow(
                title = "Live Location Tracking (10 min)",
                description = "After the first reply, sends live SMS updates every 2 minutes using GPS/Fused.",
                checked = settings.helpMaxLiveTrackEnabled,
                onCheckedChange = { enabled -> configStore.update { it.copy(helpMaxLiveTrackEnabled = enabled) } },
            )

            if (isTracking) {
                ShadcnButton(
                    text = "Stop Live Location Tracking",
                    variant = ShadcnButtonVariant.Destructive,
                    onClick = { HelpNovaSosService.stopTracking(context) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            ShadcnInput(
                value = trigger,
                onValueChange = { trigger = it },
                label = "Trigger SMS Phrase",
                placeholder = "Help Nova",
                helperText = "Case-insensitive. Default: \"Help Nova\".",
            )

            ShadcnInput(
                value = trusted,
                onValueChange = { trusted = it },
                label = "Trusted Numbers (Optional)",
                placeholder = "+919876543210, +919812345678",
                helperText = "Leave blank to allow any friend's number, or comma-separate trusted numbers.",
            )

            ShadcnButton(
                text = "Save Help Nova Settings",
                icon = Icons.Outlined.Security,
                onClick = {
                    configStore.update {
                        it.copy(
                            helpMaxTrigger = trigger.trim().ifEmpty { NovaConfigStore.DEFAULT_HELP_MAX_TRIGGER },
                            helpMaxTrustedNumbers = trusted.trim(),
                        )
                    }
                    onShowToast("Help Nova settings saved")
                },
                modifier = Modifier.fillMaxWidth(),
            )

            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                ShadcnBadge(
                    text = if (perms.hasSms) "SMS OK" else "SMS Off",
                    tone = if (perms.hasSms) ShadcnTokens.Success else ShadcnTokens.Warning,
                    filled = perms.hasSms,
                )
                ShadcnBadge(
                    text = if (perms.hasLocation) "GPS OK" else "GPS Off",
                    tone = if (perms.hasLocation) ShadcnTokens.Success else ShadcnTokens.Warning,
                    filled = perms.hasLocation,
                )
                ShadcnBadge(
                    text = if (perms.callPhone) "Call OK" else "Call Off",
                    tone = if (perms.callPhone) ShadcnTokens.Success else ShadcnTokens.Warning,
                    filled = perms.callPhone,
                )
                ShadcnBadge(
                    text = if (perms.backgroundLocation) "Bg GPS OK" else "Fg GPS Only",
                    tone = if (perms.backgroundLocation) ShadcnTokens.Success else ShadcnTokens.MutedForeground,
                    filled = perms.backgroundLocation,
                )
                ShadcnBadge(
                    text = if (!geocoderAvailable) "No Geocoder" else if (online) "Address Live" else "Address Offline",
                    tone = if (geocoderAvailable && online) ShadcnTokens.Success else ShadcnTokens.Warning,
                    filled = geocoderAvailable && online,
                )
                if (!cachedAddress.isNullOrBlank()) {
                    ShadcnBadge(
                        text = "Addr Cached",
                        tone = ShadcnTokens.Success,
                        filled = false,
                    )
                }
            }

            if (!perms.isReady) {
                ShadcnButton(
                    text = "Grant SMS, Location & Call Permissions",
                    icon = Icons.Outlined.Phone,
                    variant = ShadcnButtonVariant.Secondary,
                    onClick = {
                        val list = buildList {
                            add(Manifest.permission.RECEIVE_SMS)
                            add(Manifest.permission.SEND_SMS)
                            add(Manifest.permission.ACCESS_FINE_LOCATION)
                            add(Manifest.permission.ACCESS_COARSE_LOCATION)
                            add(Manifest.permission.CALL_PHONE)
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                                add(Manifest.permission.POST_NOTIFICATIONS)
                            }
                        }
                        fgPermLauncher.launch(list.toTypedArray())
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            if (perms.hasLocation && !perms.backgroundLocation) {
                ShadcnButton(
                    text = "Allow Background Location (Live GPS When Locked)",
                    icon = Icons.Outlined.LocationOn,
                    variant = ShadcnButtonVariant.Outline,
                    onClick = {
                        try {
                            bgLocLauncher.launch(Manifest.permission.ACCESS_BACKGROUND_LOCATION)
                        } catch (_: Exception) {
                            context.startActivity(PermissionChecker.appInfoSettingsIntent(context))
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            ShadcnButton(
                text = if (testing) "Checking GPS & Battery..." else "Preview Reply SMS (No Send)",
                variant = ShadcnButtonVariant.Outline,
                enabled = !testing,
                onClick = {
                    testing = true
                    scope.launch {
                        val (report, _, _) = HelpMaxManager.buildSosReport(
                            context,
                            trigger.trim().ifEmpty { NovaConfigStore.DEFAULT_HELP_MAX_TRIGGER },
                        )
                        perms = HelpMaxManager.permissionStatus(context)
                        online = HelpMaxManager.isOnline(context)
                        cachedAddress = HelpMaxManager.readCachedAddress(context)
                        previewText = report
                        testing = false
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            )

            if (previewText.isNotBlank()) {
                Surface(
                    color = ShadcnTokens.Muted,
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Border),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier.padding(10.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Text(
                            text = "SMS Preview",
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = ShadcnTokens.MutedForeground,
                        )
                        Text(
                            text = previewText,
                            fontSize = 11.5.sp,
                            lineHeight = 16.sp,
                            color = ShadcnTokens.Foreground,
                        )
                        if (!cachedAddress.isNullOrBlank()) {
                            Text(
                                text = "Offline fallback cached: $cachedAddress",
                                fontSize = 10.5.sp,
                                color = ShadcnTokens.MutedForeground,
                            )
                        }
                    }
                }
            }
        }
    }
}
