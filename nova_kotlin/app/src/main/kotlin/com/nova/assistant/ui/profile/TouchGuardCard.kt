package com.nova.assistant.ui.profile

import android.graphics.Bitmap
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.safety.TouchGuardIncident
import com.nova.assistant.safety.TouchGuardManager
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.shadcn.ShadcnToggleRow
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun TouchGuardCard(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val snap by TouchGuardManager.snapshot.collectAsState()
    val ownerSnap by OwnerVerificationStore.snapshot.collectAsState()
    LaunchedEffect(Unit) { TouchGuardManager.init(context) }

    val armed = settings.touchGuardEnabled || snap.armed
    val hasOwnerPhoto = ownerSnap.ownerProfile?.hasFace == true

    ShadcnCard {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            ShadcnSectionHeader(
                title = "Touch Guard (Intruder Photo)",
                description = "Say \"Nova touch on karo\" to snap anyone else touching your phone.",
                showDivider = true,
                trailing = {
                    ShadcnBadge(
                        text = if (armed) "ARMED" else "OFF",
                        tone = if (armed) ShadcnTokens.Destructive else ShadcnTokens.MutedForeground,
                        filled = armed,
                    )
                },
            )

            if (!hasOwnerPhoto) {
                Surface(
                    color = ShadcnTokens.Warning.copy(alpha = 0.12f),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Warning.copy(alpha = 0.4f)),
                ) {
                    Text(
                        text = "Tip: Enroll your Owner Photo above so Touch Guard skips you and only flags other people.",
                        fontSize = 11.5.sp,
                        color = ShadcnTokens.Warning,
                        modifier = Modifier.padding(10.dp),
                    )
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                ShadcnButton(
                    text = if (armed) "Disarm Guard" else "Arm Touch Guard",
                    icon = Icons.Outlined.Security,
                    variant = if (armed) ShadcnButtonVariant.Destructive else ShadcnButtonVariant.Primary,
                    heightDp = 38,
                    onClick = {
                        if (armed) {
                            val (_, msg) = TouchGuardManager.disarm(context, bypassOwnerCheck = true)
                            onShowToast(msg)
                        } else {
                            onShowToast(TouchGuardManager.arm(context))
                        }
                    },
                    modifier = Modifier.weight(1f),
                )
                ShadcnButton(
                    text = "Test Snap",
                    icon = Icons.Outlined.CameraAlt,
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 38,
                    onClick = {
                        TouchGuardManager.onInteraction(context, source = "manual_test", activePkg = context.packageName, forceCapture = true)
                        onShowToast("Capturing front camera test...")
                    },
                )
            }

            Text(
                text = "Status: ${snap.lastStatus} • Intruders: ${snap.intruderCount}",
                fontSize = 11.5.sp,
                color = ShadcnTokens.MutedForeground,
            )

            Text("Check Cooldown", fontSize = 12.sp, fontWeight = FontWeight.Medium)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(10, 15, 30).forEach { sec ->
                    ShadcnButton(
                        text = "${sec}s",
                        variant = if (settings.touchGuardCooldownSec == sec) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                        heightDp = 32,
                        onClick = { configStore.update { it.copy(touchGuardCooldownSec = sec) } },
                    )
                }
            }

            ShadcnToggleRow(
                title = "Speak Warning Aloud",
                description = "Play chime + voice warning when an unknown user is caught.",
                checked = settings.touchGuardSpeakWarning,
                onCheckedChange = { v -> configStore.update { it.copy(touchGuardSpeakWarning = v) } },
            )
            ShadcnToggleRow(
                title = "Auto-Lock on Intruder",
                description = "Immediately lock screen via Accessibility if non-owner touches phone.",
                checked = settings.touchGuardLockOnIntruder,
                onCheckedChange = { v -> configStore.update { it.copy(touchGuardLockOnIntruder = v) } },
            )
            ShadcnToggleRow(
                title = "Owner Verify to Disarm (Voice)",
                description = "Blocks strangers from turning Touch Guard off via voice.",
                checked = settings.touchGuardRequireOwnerToDisarm,
                onCheckedChange = { v -> configStore.update { it.copy(touchGuardRequireOwnerToDisarm = v) } },
            )

            if (snap.incidents.isNotEmpty()) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Captured Intruder Snapshots (${snap.incidents.size})",
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.Medium,
                    )
                    ShadcnButton(
                        text = "Clear",
                        icon = Icons.Outlined.Delete,
                        variant = ShadcnButtonVariant.Ghost,
                        heightDp = 30,
                        onClick = {
                            TouchGuardManager.clearAllIncidents()
                            onShowToast("Touch Guard log cleared")
                        },
                    )
                }
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    snap.incidents.take(10).forEach { incident ->
                        IncidentThumbnail(incident)
                    }
                }
            }
        }
    }
}

@Composable
private fun IncidentThumbnail(incident: TouchGuardIncident) {
    var bmp by remember(incident.photoPath) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(incident.photoPath) {
        bmp = withContext(Dispatchers.IO) { TouchGuardManager.loadIncidentPhoto(incident.photoPath) }
    }
    val timeLabel = remember(incident.tsMs) {
        SimpleDateFormat("dd MMM HH:mm", Locale.getDefault()).format(Date(incident.tsMs))
    }
    val appLabel = incident.appPackage.substringAfterLast('.').ifBlank { "Screen" }

    Column(
        modifier = Modifier
            .width(104.dp)
            .clip(RoundedCornerShape(10.dp))
            .background(ShadcnTokens.Muted)
            .border(1.dp, ShadcnTokens.Destructive.copy(alpha = 0.45f), RoundedCornerShape(10.dp))
            .padding(6.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .fillMaxWidth()
                .height(86.dp)
                .clip(RoundedCornerShape(7.dp))
                .background(ShadcnTokens.Card),
        ) {
            val loaded = bmp
            if (loaded != null) {
                Image(
                    bitmap = loaded.asImageBitmap(),
                    contentDescription = "Intruder capture",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            } else {
                Icon(Icons.Outlined.CameraAlt, contentDescription = null, tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(20.dp))
            }
        }
        Text(timeLabel, fontSize = 10.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text("$appLabel • ${incident.confidencePct}%", fontSize = 9.5.sp, color = ShadcnTokens.MutedForeground, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}
