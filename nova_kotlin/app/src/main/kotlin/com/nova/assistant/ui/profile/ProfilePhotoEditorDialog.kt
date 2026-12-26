package com.nova.assistant.ui.profile

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color as AndroidColor
import android.graphics.Matrix
import android.graphics.Paint
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas as ComposeCanvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.RotateRight
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Crop
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Flip
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.PhotoLibrary
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.ClipOp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.nova.assistant.data.EnrolledUserProfile
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.theme.ShadcnTokens
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.max
import kotlin.math.min

/**
 * Interactive square/circle profile photo crop, zoom, pan, rotate & flip editor.
 * Renders the exact visible viewport framing into a crisp 512x512 Bitmap on save.
 */
@Composable
fun ProfilePhotoEditorDialog(
    sourceBitmap: Bitmap,
    title: String,
    onDismiss: () -> Unit,
    onSaveCropped: (Bitmap) -> Unit,
) {
    var rotationDeg by remember(sourceBitmap) { mutableIntStateOf(0) }
    var flipH by remember(sourceBitmap) { mutableStateOf(false) }
    var zoom by remember(sourceBitmap) { mutableFloatStateOf(1f) }
    var offsetX by remember(sourceBitmap) { mutableFloatStateOf(0f) }
    var offsetY by remember(sourceBitmap) { mutableFloatStateOf(0f) }
    var viewportPx by remember { mutableStateOf(IntSize(1, 1)) }

    // Apply rotation + flip eagerly so preview math and final bitmap render stay identical.
    val workingBitmap = remember(sourceBitmap, rotationDeg, flipH) {
        if (rotationDeg == 0 && !flipH) sourceBitmap
        else {
            val m = Matrix().apply {
                if (rotationDeg != 0) postRotate(rotationDeg.toFloat())
                if (flipH) postScale(-1f, 1f)
            }
            Bitmap.createBitmap(sourceBitmap, 0, 0, sourceBitmap.width, sourceBitmap.height, m, true)
        }
    }

    fun clampOffsets(nextZoom: Float, x: Float, y: Float): Pair<Float, Float> {
        val side = viewportPx.width.coerceAtLeast(1).toFloat()
        val baseScale = max(side / workingBitmap.width, side / workingBitmap.height)
        val drawW = workingBitmap.width * baseScale * nextZoom
        val drawH = workingBitmap.height * baseScale * nextZoom
        val maxX = max(0f, (drawW - side) / 2f)
        val maxY = max(0f, (drawH - side) / 2f)
        return x.coerceIn(-maxX, maxX) to y.coerceIn(-maxY, maxY)
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            color = ShadcnTokens.Card,
            shape = RoundedCornerShape(16.dp),
            border = BorderStroke(1.dp, ShadcnTokens.Border),
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        ) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column {
                        Text(title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                        Text("Drag to move • Pinch or slide to zoom", fontSize = 11.5.sp, color = ShadcnTokens.MutedForeground)
                    }
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Outlined.Close, contentDescription = "Close", tint = ShadcnTokens.MutedForeground)
                    }
                }

                // Crop Viewport with Circular Mask + Subtle Crosshair Guide
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(280.dp)
                        .clip(RoundedCornerShape(14.dp))
                        .background(Color.Black)
                        .border(1.dp, ShadcnTokens.BorderStrong, RoundedCornerShape(14.dp))
                        .onSizeChanged { viewportPx = it }
                        .pointerInput(workingBitmap) {
                            detectTransformGestures { _, pan, gestureZoom, _ ->
                                val nextZoom = (zoom * gestureZoom).coerceIn(1f, 3.5f)
                                val (cx, cy) = clampOffsets(nextZoom, offsetX + pan.x, offsetY + pan.y)
                                zoom = nextZoom
                                offsetX = cx
                                offsetY = cy
                            }
                        },
                ) {
                    Image(
                        bitmap = workingBitmap.asImageBitmap(),
                        contentDescription = "Crop preview",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .fillMaxSize()
                            .graphicsLayer(
                                scaleX = zoom,
                                scaleY = zoom,
                                translationX = offsetX,
                                translationY = offsetY,
                            ),
                    )
                    // Dark vignette outside circular profile preview + hairline ring
                    ComposeCanvas(modifier = Modifier.fillMaxSize()) {
                        val circle = Path().apply {
                            addOval(Rect(Offset.Zero, size))
                        }
                        clipPath(circle, clipOp = ClipOp.Difference) {
                            drawRect(Color.Black.copy(alpha = 0.58f))
                        }
                        drawCircle(
                            color = Color.White.copy(alpha = 0.78f),
                            radius = min(size.width, size.height) / 2f - 1f,
                            style = Stroke(width = 2.dp.toPx()),
                        )
                        // Subtle center crosshair lines for aligning eyes/face
                        val guideColor = Color.White.copy(alpha = 0.22f)
                        drawLine(guideColor, Offset(size.width / 2f, 18.dp.toPx()), Offset(size.width / 2f, size.height - 18.dp.toPx()), 1.dp.toPx())
                        drawLine(guideColor, Offset(18.dp.toPx(), size.height * 0.42f), Offset(size.width - 18.dp.toPx(), size.height * 0.42f), 1.dp.toPx())
                    }
                }

                // Precision Zoom Slider
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("Zoom", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                    Slider(
                        value = zoom,
                        onValueChange = { z ->
                            val clamped = z.coerceIn(1f, 3.5f)
                            val (cx, cy) = clampOffsets(clamped, offsetX, offsetY)
                            zoom = clamped
                            offsetX = cx
                            offsetY = cy
                        },
                        valueRange = 1f..3.5f,
                        colors = SliderDefaults.colors(
                            thumbColor = ShadcnTokens.Foreground,
                            activeTrackColor = Color(0xFF38BDF8),
                            inactiveTrackColor = ShadcnTokens.Muted,
                        ),
                        modifier = Modifier.weight(1f),
                    )
                    Text("%.1fx".format(zoom), fontSize = 11.5.sp, color = ShadcnTokens.Foreground)
                }

                // Edit Controls: Rotate, Flip, Reset
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    ShadcnButton(
                        text = "Rotate",
                        icon = Icons.AutoMirrored.Outlined.RotateRight,
                        variant = ShadcnButtonVariant.Outline,
                        heightDp = 38,
                        onClick = {
                            rotationDeg = (rotationDeg + 90) % 360
                            offsetX = 0f
                            offsetY = 0f
                            zoom = 1f
                        },
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnButton(
                        text = "Flip",
                        icon = Icons.Outlined.Flip,
                        variant = if (flipH) ShadcnButtonVariant.Secondary else ShadcnButtonVariant.Outline,
                        heightDp = 38,
                        onClick = { flipH = !flipH },
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnButton(
                        text = "Reset",
                        icon = Icons.Outlined.Refresh,
                        variant = ShadcnButtonVariant.Ghost,
                        heightDp = 38,
                        onClick = {
                            rotationDeg = 0
                            flipH = false
                            zoom = 1f
                            offsetX = 0f
                            offsetY = 0f
                        },
                    )
                }

                HorizontalDivider(color = ShadcnTokens.Border)

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    ShadcnButton(
                        text = "Cancel",
                        variant = ShadcnButtonVariant.Outline,
                        onClick = onDismiss,
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnButton(
                        text = "Save Photo",
                        icon = Icons.Outlined.Check,
                        onClick = {
                            val rendered = renderCroppedSquare(
                                src = workingBitmap,
                                viewportSidePx = viewportPx.width.coerceAtLeast(1).toFloat(),
                                zoom = zoom,
                                offsetX = offsetX,
                                offsetY = offsetY,
                                outSize = 512,
                            )
                            onSaveCropped(rendered)
                        },
                        modifier = Modifier.weight(1.3f),
                    )
                }
            }
        }
    }
}

/**
 * Full-size clearly visible Profile Photo Viewer & Manager dialog:
 * Preview full image, Upload/Replace, Take Selfie, Edit/Crop, and Delete with confirm.
 */
@Composable
fun ProfilePhotoManagerDialog(
    profile: EnrolledUserProfile,
    bitmap: Bitmap?,
    statusTone: Color,
    onDismiss: () -> Unit,
    onPickGallery: () -> Unit,
    onTakeSelfie: () -> Unit,
    onEditCrop: () -> Unit,
    onDeletePhoto: () -> Unit,
) {
    var confirmDelete by remember { mutableStateOf(false) }
    val fmt = remember { SimpleDateFormat("dd MMM, HH:mm", Locale.getDefault()) }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            color = ShadcnTokens.Card,
            shape = RoundedCornerShape(16.dp),
            border = BorderStroke(1.dp, ShadcnTokens.Border),
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 18.dp),
        ) {
            Column(
                modifier = Modifier.padding(18.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "${profile.name}'s Photo",
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = ShadcnTokens.Foreground,
                        )
                        Text(
                            text = if (profile.isOwner) "Owner profile & Face ID photo" else "Known user profile photo",
                            fontSize = 11.5.sp,
                            color = ShadcnTokens.MutedForeground,
                        )
                    }
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Outlined.Close, contentDescription = "Close", tint = ShadcnTokens.MutedForeground)
                    }
                }

                // Clearly Visible Large Full-Size Circular Preview
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(216.dp)
                        .clip(CircleShape)
                        .background(ShadcnTokens.Muted)
                        .border(3.dp, statusTone, CircleShape),
                ) {
                    if (bitmap != null) {
                        Image(
                            bitmap = bitmap.asImageBitmap(),
                            contentDescription = "Profile photo preview",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize(),
                        )
                    } else {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Icon(
                                imageVector = Icons.Outlined.Person,
                                contentDescription = null,
                                tint = ShadcnTokens.MutedForeground,
                                modifier = Modifier.size(64.dp),
                            )
                            Spacer(modifier = Modifier.height(6.dp))
                            Text("No photo yet", fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                        }
                    }
                }

                // Status & Metadata Chips
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ShadcnBadge(
                        text = when {
                            bitmap == null -> "No Photo"
                            profile.faceSignature?.faceDetected == true -> "Face Detected ✓"
                            else -> "Photo Saved"
                        },
                        tone = if (bitmap != null) ShadcnTokens.Success else ShadcnTokens.MutedForeground,
                        filled = bitmap != null,
                    )
                    if (bitmap != null) {
                        ShadcnBadge(text = "${bitmap.width}×${bitmap.height}")
                        if (profile.updatedAtMs > 0L) {
                            ShadcnBadge(text = fmt.format(Date(profile.updatedAtMs)))
                        }
                    }
                }

                HorizontalDivider(color = ShadcnTokens.Border)

                // Add / Replace / Selfie
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ShadcnButton(
                        text = if (bitmap != null) "Replace" else "Add Photo",
                        icon = Icons.Outlined.PhotoLibrary,
                        onClick = onPickGallery,
                        modifier = Modifier.weight(1f),
                    )
                    ShadcnButton(
                        text = "Selfie",
                        icon = Icons.Outlined.CameraAlt,
                        variant = ShadcnButtonVariant.Outline,
                        onClick = onTakeSelfie,
                        modifier = Modifier.weight(1f),
                    )
                }

                // Edit / Crop & Delete Controls
                if (bitmap != null) {
                    if (!confirmDelete) {
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            ShadcnButton(
                                text = "Edit / Crop",
                                icon = Icons.Outlined.Crop,
                                variant = ShadcnButtonVariant.Secondary,
                                onClick = onEditCrop,
                                modifier = Modifier.weight(1f),
                            )
                            ShadcnButton(
                                text = "Delete",
                                icon = Icons.Outlined.Delete,
                                variant = ShadcnButtonVariant.Destructive,
                                onClick = { confirmDelete = true },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    } else {
                        Surface(
                            color = ShadcnTokens.Destructive.copy(alpha = 0.12f),
                            shape = RoundedCornerShape(10.dp),
                            border = BorderStroke(1.dp, ShadcnTokens.Destructive.copy(alpha = 0.45f)),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(
                                modifier = Modifier.padding(12.dp),
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Text(
                                    text = "Delete ${profile.name}'s profile photo? (Voice training stays saved.)",
                                    fontSize = 12.sp,
                                    color = ShadcnTokens.Foreground,
                                    textAlign = TextAlign.Center,
                                )
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    TextButton(onClick = { confirmDelete = false }) {
                                        Text("Cancel", color = ShadcnTokens.Foreground)
                                    }
                                    ShadcnButton(
                                        text = "Confirm Delete",
                                        variant = ShadcnButtonVariant.Destructive,
                                        heightDp = 36,
                                        onClick = {
                                            confirmDelete = false
                                            onDeletePhoto()
                                        },
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun renderCroppedSquare(
    src: Bitmap,
    viewportSidePx: Float,
    zoom: Float,
    offsetX: Float,
    offsetY: Float,
    outSize: Int,
): Bitmap {
    val out = Bitmap.createBitmap(outSize, outSize, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(out)
    canvas.drawColor(AndroidColor.BLACK)

    val viewToOut = outSize / viewportSidePx.coerceAtLeast(1f)
    val baseScale = max(viewportSidePx / src.width, viewportSidePx / src.height)
    val totalScale = baseScale * zoom * viewToOut

    val drawW = src.width * totalScale
    val drawH = src.height * totalScale
    val left = (outSize - drawW) / 2f + offsetX * viewToOut
    val top = (outSize - drawH) / 2f + offsetY * viewToOut

    val matrix = Matrix().apply {
        postScale(totalScale, totalScale)
        postTranslate(left, top)
    }
    canvas.drawBitmap(src, matrix, Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG))
    return out
}
