package com.nova.assistant.ui.vision

import android.Manifest
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.AudioManager
import android.os.BatteryManager
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.Image
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.FlashlightOn
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Screenshot
import androidx.compose.material.icons.outlined.TouchApp
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.camera.CameraControlHelper
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.launcher.AppLauncher
import com.nova.assistant.service.NovaAccessibilityService
import com.nova.assistant.service.NovaNotificationService
import com.nova.assistant.ui.openui.OpenUiCardView
import com.nova.assistant.ui.openui.OpenUiParser
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.shadcn.ShadcnStatTile
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.launch

@Composable
fun VisionScreen(
    settings: NovaAppSettings,
    accent: Color,
    aiClient: NovaAiClient,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val launcher = remember { AppLauncher(context.applicationContext) }

    val bm = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
    val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    val batteryPct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY).coerceIn(0, 100)
    val maxVol = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
    val volPct = am.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / maxVol

    var prompt by remember { mutableStateOf("Describe what is visible clearly. Highlight any text, errors, or actions.") }
    var appQuery by remember { mutableStateOf("") }
    var torchOn by remember { mutableStateOf(CameraControlHelper.isTorchOn) }
    var previewBitmap by remember { mutableStateOf<Bitmap?>(null) }
    var analysisRaw by remember { mutableStateOf("") }
    var analysisMeta by remember { mutableStateOf("") }
    var statusText by remember { mutableStateOf("") }
    var uiTreeSummary by remember { mutableStateOf("") }
    var notifs by remember { mutableStateOf(NovaNotificationService.getActiveNotificationsList(6)) }
    var replyDraft by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }

    fun analyzeBase64(b64: String, sourceLabel: String) {
        busy = true
        statusText = "Analyzing $sourceLabel..."
        scope.launch {
            aiClient.send(prompt, settings, imageBase64 = b64, imageMime = "image/jpeg").fold(
                onSuccess = { reply ->
                    analysisRaw = reply.text
                    analysisMeta = "$sourceLabel • ${reply.providerUsed} • ${reply.latencyMs}ms"
                    statusText = "Analysis complete"
                },
                onFailure = { err ->
                    analysisRaw = err.message ?: "Vision analysis failed"
                    analysisMeta = "Error"
                    statusText = "Failed"
                },
            )
            busy = false
        }
    }

    val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicturePreview()) { bmp ->
        if (bmp != null) {
            previewBitmap = bmp
            analyzeBase64(CameraControlHelper.bitmapToBase64Jpeg(bmp), "Camera")
        }
    }

    val camPermLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) cameraLauncher.launch(null) else statusText = "Camera permission denied"
    }

    val galleryLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            val bmp = CameraControlHelper.decodeUriToBitmap(context, uri)
            if (bmp != null) {
                previewBitmap = bmp
                analyzeBase64(CameraControlHelper.bitmapToBase64Jpeg(bmp), "Gallery")
            } else {
                statusText = "Could not load image"
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ShadcnSectionHeader(
            title = "Control & Vision",
            description = "Android dashboard, camera, screen analysis & notifications",
            trailing = {
                ShadcnButton(
                    text = "Refresh",
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 34,
                    icon = Icons.Outlined.Refresh,
                    onClick = { notifs = NovaNotificationService.getActiveNotificationsList(6) },
                )
            },
        )

        // 1. Live Telemetry KPI Row
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ShadcnStatTile(
                label = "Battery",
                value = "$batteryPct%",
                subtext = if (bm.isCharging) "Charging" else "On battery",
                modifier = Modifier.weight(1f),
            )
            ShadcnStatTile(
                label = "Volume",
                value = "$volPct%",
                subtext = "Media",
                modifier = Modifier.weight(1f),
            )
            ShadcnStatTile(
                label = "Screen",
                value = if (NovaAccessibilityService.instance != null) "Ready" else "Off",
                subtext = "Accessibility",
                valueColor = if (NovaAccessibilityService.instance != null) ShadcnTokens.Success else ShadcnTokens.Warning,
                modifier = Modifier.weight(1f),
            )
        }

        // 2. App Launcher Card
        ShadcnCard(contentPadding = PaddingValues(14.dp)) {
            Text("Quick App Launcher", fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
            Spacer(modifier = Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ShadcnInput(
                    value = appQuery,
                    onValueChange = { appQuery = it },
                    placeholder = "insta, gpay, whatsapp, youtube...",
                    modifier = Modifier.weight(1f),
                )
                ShadcnButton(
                    text = "Open",
                    onClick = {
                        val (_, msg) = launcher.launchApp(appQuery)
                        statusText = msg
                    },
                    heightDp = 42,
                )
            }
        }

        // 3. Camera & Vision Card
        ShadcnCard(contentPadding = PaddingValues(14.dp)) {
            Text("Camera & Vision Analysis", fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
            Spacer(modifier = Modifier.height(8.dp))
            ShadcnInput(
                value = prompt,
                onValueChange = { prompt = it },
                placeholder = "What should Nova analyze?",
                singleLine = false,
                minLines = 2,
            )
            Spacer(modifier = Modifier.height(10.dp))
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ShadcnButton(
                    text = "Snap & Analyze",
                    icon = Icons.Outlined.CameraAlt,
                    onClick = { camPermLauncher.launch(Manifest.permission.CAMERA) },
                    modifier = Modifier.weight(1f),
                )
                ShadcnButton(
                    text = "Gallery",
                    variant = ShadcnButtonVariant.Outline,
                    icon = Icons.Outlined.Image,
                    onClick = { galleryLauncher.launch("image/*") },
                    modifier = Modifier.weight(1f),
                )
            }
            Spacer(modifier = Modifier.height(8.dp))
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                ShadcnButton(
                    text = if (torchOn) "Torch ON" else "Torch OFF",
                    variant = if (torchOn) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Secondary,
                    icon = Icons.Outlined.FlashlightOn,
                    heightDp = 36,
                    onClick = {
                        val (ok, now) = CameraControlHelper.setTorch(context)
                        torchOn = now
                        statusText = if (ok) "Flashlight ${if (now) "ON" else "OFF"}" else "Torch unavailable"
                    },
                )
                ShadcnButton(
                    text = "Rear Cam",
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 36,
                    onClick = { statusText = CameraControlHelper.openCamera(context, false).second },
                )
                ShadcnButton(
                    text = "Selfie Cam",
                    variant = ShadcnButtonVariant.Outline,
                    heightDp = 36,
                    onClick = { statusText = CameraControlHelper.openCamera(context, true).second },
                )
            }
        }

        // 4. Screen Control Card
        ShadcnCard(contentPadding = PaddingValues(14.dp)) {
            Text("Screen Control & Capture", fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
            Spacer(modifier = Modifier.height(10.dp))
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ShadcnButton(
                    text = "Analyze Screen",
                    icon = Icons.Outlined.Screenshot,
                    onClick = {
                        val svc = NovaAccessibilityService.instance
                        if (svc == null) {
                            statusText = "Enable Accessibility Service in Settings first."
                            return@ShadcnButton
                        }
                        busy = true
                        scope.launch {
                            svc.captureScreenshotBase64().fold(
                                onSuccess = { b64 ->
                                    val bytes = Base64.decode(b64, Base64.NO_WRAP)
                                    previewBitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                                    analyzeBase64(b64, "Screen")
                                },
                                onFailure = { err ->
                                    busy = false
                                    statusText = err.message ?: "Screenshot failed"
                                },
                            )
                        }
                    },
                    modifier = Modifier.weight(1f),
                )
                ShadcnButton(
                    text = "UI Tree",
                    variant = ShadcnButtonVariant.Outline,
                    icon = Icons.Outlined.TouchApp,
                    onClick = {
                        val svc = NovaAccessibilityService.instance
                        if (svc == null) {
                            statusText = "Enable Accessibility Service first."
                            return@ShadcnButton
                        }
                        val snap = svc.extractUiTree()
                        uiTreeSummary = "${svc.activePackageName()} • ${snap.nodeCount} nodes\n${snap.json.toString().take(800)}"
                    },
                    modifier = Modifier.weight(1f),
                )
            }
            Spacer(modifier = Modifier.height(8.dp))
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                listOf("BACK" to "Back", "HOME" to "Home", "RECENTS" to "Recents", "NOTIFICATIONS" to "Notifs", "LOCK_SCREEN" to "Lock", "SCREENSHOT" to "Shot")
                    .forEach { (action, label) ->
                        ShadcnButton(
                            text = label,
                            variant = ShadcnButtonVariant.Secondary,
                            heightDp = 34,
                            onClick = {
                                val ok = NovaAccessibilityService.instance?.runGlobalAction(action) ?: false
                                statusText = if (ok) "Executed $label" else "Enable Accessibility first"
                            },
                        )
                    }
            }
            Spacer(modifier = Modifier.height(6.dp))
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                listOf("up" to "↑", "down" to "↓", "left" to "←", "right" to "→").forEach { (dir, arrow) ->
                    ShadcnButton(
                        text = "Swipe $arrow",
                        variant = ShadcnButtonVariant.Outline,
                        heightDp = 34,
                        onClick = {
                            val ok = NovaAccessibilityService.instance?.swipe(dir) ?: false
                            statusText = if (ok) "Swiped $dir" else "Enable Accessibility first"
                        },
                    )
                }
            }
        }

        if (busy) LinearProgressIndicator(color = ShadcnTokens.Foreground, modifier = Modifier.fillMaxWidth())
        if (statusText.isNotBlank()) {
            ShadcnBadge(text = statusText, tone = accent, filled = true)
        }

        previewBitmap?.let { bmp ->
            Image(
                bitmap = bmp.asImageBitmap(),
                contentDescription = "Captured preview",
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(200.dp)
                    .clip(RoundedCornerShape(12.dp)),
            )
        }

        if (analysisRaw.isNotBlank()) {
            val parsed = remember(analysisRaw) { OpenUiParser.parse(analysisRaw) }
            ShadcnCard(modifier = Modifier.animateContentSize()) {
                if (analysisMeta.isNotBlank()) {
                    Text(analysisMeta, style = MaterialTheme.typography.labelSmall)
                    HorizontalDivider(color = ShadcnTokens.Border, modifier = Modifier.padding(vertical = 8.dp))
                }
                if (parsed.prose.isNotBlank()) Text(parsed.prose, style = MaterialTheme.typography.bodyMedium)
                if (parsed.card != null) {
                    Spacer(modifier = Modifier.height(10.dp))
                    OpenUiCardView(parsed.card, accent) { action, value ->
                        when (action.lowercase()) {
                            "open_app" -> launcher.launchApp(value)
                            "deep_link" -> launcher.deepLink(value)
                            else -> statusText = value
                        }
                    }
                }
            }
        }

        if (uiTreeSummary.isNotBlank()) {
            ShadcnCard {
                Text("UI Tree Snapshot", fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                Spacer(modifier = Modifier.height(6.dp))
                Text(uiTreeSummary, fontSize = 10.5.sp, color = ShadcnTokens.MutedForeground)
            }
        }

        // 5. Active Notifications
        ShadcnCard(contentPadding = PaddingValues(14.dp)) {
            Text("Active Notifications (${notifs.size})", fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
            Spacer(modifier = Modifier.height(6.dp))
            if (notifs.isEmpty()) {
                Text(
                    if (NovaNotificationService.instance != null) "No active notifications right now."
                    else "Enable Notification Listener in Settings to inspect & reply inline.",
                    fontSize = 12.sp,
                    color = ShadcnTokens.MutedForeground,
                )
            } else {
                notifs.take(4).forEach { n ->
                    HorizontalDivider(color = ShadcnTokens.Border, modifier = Modifier.padding(vertical = 8.dp))
                    Text(n.title.ifBlank { n.packageName }, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                    Text(n.text, fontSize = 12.sp, color = ShadcnTokens.MutedForeground, maxLines = 2)
                    if (n.canReply) {
                        Spacer(modifier = Modifier.height(6.dp))
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            ShadcnInput(
                                value = replyDraft,
                                onValueChange = { replyDraft = it },
                                placeholder = "Reply inline...",
                                modifier = Modifier.weight(1f),
                            )
                            ShadcnButton(
                                text = "Reply",
                                variant = ShadcnButtonVariant.Outline,
                                heightDp = 38,
                                onClick = {
                                    val ok = NovaNotificationService.replyToNotification(n.key, replyDraft)
                                    statusText = if (ok) "Reply sent" else "Reply failed"
                                    if (ok) replyDraft = ""
                                },
                            )
                        }
                    }
                }
            }
        }
    }
}
