package com.nova.assistant.ui.components

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.nova.assistant.core.OrbState
import com.nova.assistant.data.OrbEdition
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

fun orbColorFor(state: OrbState, baseAccent: Color? = null): Color = when (state) {
    OrbState.IDLE -> baseAccent ?: Color(0xFF3EE6FF)
    OrbState.LISTENING -> Color(0xFF3EE6FF)
    OrbState.THINKING -> Color(0xFFB388FF)
    OrbState.EXECUTING -> Color(0xFF3DFFA8)
}

private fun secondaryHueFor(state: OrbState, primary: Color): Color = when (state) {
    OrbState.IDLE -> lerp(primary, Color(0xFF8B5CF6), 0.55f)
    OrbState.LISTENING -> Color(0xFF6366F1)
    OrbState.THINKING -> Color(0xFF38BDF8)
    OrbState.EXECUTING -> Color(0xFF00F5D4)
}

private data class Particle3D(
    val x: Float,
    val y: Float,
    val z: Float,
    val jitter: Float,
)

private fun buildFibonacciSphere(count: Int): List<Particle3D> {
    val golden = PI * (3.0 - sqrt(5.0))
    return List(count) { i ->
        val y = 1.0 - (i.toDouble() / (count - 1).coerceAtLeast(1)) * 2.0
        val radius = sqrt((1.0 - y * y).coerceAtLeast(0.0))
        val theta = golden * i
        val jitter = ((i * 73) % 100) / 100f
        Particle3D(
            x = (cos(theta) * radius).toFloat(),
            y = y.toFloat(),
            z = (sin(theta) * radius).toFloat(),
            jitter = jitter,
        )
    }
}

/**
 * Modern volumetric glassmorphic AI orb with swirling aurora plasma lobes,
 * Fresnel rim sweep, audio-reactive pulse waves, and 6 selectable 3D editions.
 */
@Composable
fun NovaOrb(
    state: OrbState,
    size: Dp = 180.dp,
    edition: OrbEdition = OrbEdition.NEURAL,
    accentOverride: Color? = null,
    audioLevel: Float = 0f,
    dense: Boolean = true,
    modifier: Modifier = Modifier,
) {
    val accent by animateColorAsState(
        targetValue = orbColorFor(state, accentOverride),
        animationSpec = tween(durationMillis = 420),
        label = "orbAccent",
    )
    val secondary by animateColorAsState(
        targetValue = secondaryHueFor(state, accent),
        animationSpec = tween(durationMillis = 520),
        label = "orbSecondary",
    )
    val smoothAudio by animateFloatAsState(
        targetValue = audioLevel.coerceIn(0f, 1f),
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioLowBouncy,
            stiffness = Spring.StiffnessMediumLow,
        ),
        label = "orbSmoothAudio",
    )

    val particleCount = if (dense) 560 else 110
    val sphere = remember(particleCount) { buildFibonacciSphere(particleCount) }

    val transition = rememberInfiniteTransition(label = "novaModernOrb")
    val spin by transition.animateFloat(
        initialValue = 0f,
        targetValue = (2f * PI).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(
                durationMillis = when (state) {
                    OrbState.IDLE -> 11000
                    OrbState.LISTENING -> 5000
                    OrbState.THINKING -> 3200
                    OrbState.EXECUTING -> 2400
                },
                easing = LinearEasing,
            ),
            repeatMode = RepeatMode.Restart,
        ),
        label = "orbSpin",
    )
    val pulse by transition.animateFloat(
        initialValue = 0.95f,
        targetValue = 1.05f,
        animationSpec = infiniteRepeatable(
            animation = tween(
                durationMillis = when (state) {
                    OrbState.IDLE -> 2600
                    OrbState.LISTENING -> 900
                    OrbState.THINKING -> 1150
                    OrbState.EXECUTING -> 580
                },
                easing = FastOutSlowInEasing,
            ),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "orbPulse",
    )
    val wave by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(
                durationMillis = when (state) {
                    OrbState.IDLE -> 3600
                    OrbState.LISTENING -> 1400
                    OrbState.THINKING -> 1600
                    OrbState.EXECUTING -> 950
                },
                easing = LinearEasing,
            ),
            repeatMode = RepeatMode.Restart,
        ),
        label = "orbWave",
    )

    Canvas(modifier = modifier.size(size)) {
        val center = Offset(this.size.width / 2f, this.size.height / 2f)
        val liveBoost = smoothAudio
        val baseDim = this.size.minDimension
        val sphereRadius = baseDim * (if (dense) 0.34f else 0.35f) * (pulse + liveBoost * 0.11f)
        val energy = (when (state) {
            OrbState.IDLE -> 0.18f
            OrbState.LISTENING -> 0.44f
            OrbState.THINKING -> 0.52f
            OrbState.EXECUTING -> 0.80f
        } + liveBoost * 0.58f).coerceIn(0f, 1f)

        // 1. Soft atmospheric outer bloom (dual-hue aurora aura)
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(
                    accent.copy(alpha = 0.30f + energy * 0.22f),
                    secondary.copy(alpha = 0.14f + energy * 0.10f),
                    Color.Transparent,
                ),
                center = center,
                radius = sphereRadius * 1.56f,
            ),
            radius = sphereRadius * 1.56f,
            center = center,
        )

        // 2. Expanding state-reactive ripple ring (prominent while active, subtle breathing when idle)
        val rippleAlphaBase = when (state) {
            OrbState.IDLE -> 0.18f
            OrbState.LISTENING -> 0.52f + liveBoost * 0.28f
            OrbState.THINKING -> 0.40f
            OrbState.EXECUTING -> 0.65f
        }
        val rippleR = sphereRadius * (1.02f + wave * (0.42f + liveBoost * 0.16f))
        drawCircle(
            color = accent.copy(alpha = (1f - wave) * rippleAlphaBase),
            radius = rippleR,
            center = center,
            style = Stroke(width = (if (dense) 2.2f else 2.6f) * (1f - wave * 0.45f)),
        )

        // 3. Obsidian glass sphere backdrop + swirling iridescent plasma lobes clipped cleanly inside
        val spherePath = Path().apply {
            addOval(
                androidx.compose.ui.geometry.Rect(
                    left = center.x - sphereRadius,
                    top = center.y - sphereRadius,
                    right = center.x + sphereRadius,
                    bottom = center.y + sphereRadius,
                ),
            )
        }
        drawPath(
            path = spherePath,
            brush = Brush.radialGradient(
                colors = listOf(
                    lerp(Color(0xFF0A1224), accent, 0.22f).copy(alpha = if (dense) 0.88f else 0.96f),
                    Color(0xF5050812),
                ),
                center = Offset(center.x - sphereRadius * 0.25f, center.y - sphereRadius * 0.25f),
                radius = sphereRadius * 1.25f,
            ),
        )

        clipPath(spherePath) {
            // Swirling plasma ribbon lobes (gives the orb a fluid liquid-AI look)
            val lobeDist = sphereRadius * (0.28f + energy * 0.14f)
            val lobe1 = Offset(
                center.x + cos(spin) * lobeDist,
                center.y + sin(spin * 1.15f) * lobeDist,
            )
            val lobe2 = Offset(
                center.x + cos(-spin * 1.3f + 2.1f) * lobeDist * 1.05f,
                center.y + sin(-spin + 2.1f) * lobeDist * 0.9f,
            )
            val lobe3 = Offset(
                center.x + cos(spin * 0.85f + 4.2f) * lobeDist * 0.8f,
                center.y + sin(spin * 1.4f + 4.2f) * lobeDist,
            )

            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(accent.copy(alpha = 0.62f + energy * 0.22f), Color.Transparent),
                    center = lobe1,
                    radius = sphereRadius * 0.95f,
                ),
                radius = sphereRadius * 0.95f,
                center = lobe1,
            )
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(secondary.copy(alpha = 0.56f + energy * 0.20f), Color.Transparent),
                    center = lobe2,
                    radius = sphereRadius * 0.92f,
                ),
                radius = sphereRadius * 0.92f,
                center = lobe2,
            )
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(Color.White.copy(alpha = 0.22f + energy * 0.18f), Color.Transparent),
                    center = lobe3,
                    radius = sphereRadius * 0.62f,
                ),
                radius = sphereRadius * 0.62f,
                center = lobe3,
            )

            // Selected 3D geometric / particle edition rendered seamlessly inside the glass sphere
            when (edition) {
                OrbEdition.NEURAL -> drawNeuralCloud(center, sphereRadius * 0.88f, spin, energy, accent, sphere, dense)
                OrbEdition.PRISM -> drawPrismLattice(center, sphereRadius * 0.86f, spin, energy, accent, sphere)
                OrbEdition.SINGULARITY -> drawSingularity(center, sphereRadius * 0.84f, spin, energy, accent)
                OrbEdition.HEART -> drawHeartField(center, sphereRadius * 0.84f, spin, energy, accent, sphere)
                OrbEdition.AETHER -> drawAetherMatrix(center, sphereRadius * 0.88f, spin, energy, accent)
                OrbEdition.SENTINEL -> drawSentinelCore(center, sphereRadius * 0.86f, spin, energy, accent)
            }

            // Inner luminous core
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(
                        Color.White.copy(alpha = 0.82f),
                        accent.copy(alpha = 0.45f),
                        Color.Transparent,
                    ),
                    center = center,
                    radius = sphereRadius * (0.28f + liveBoost * 0.12f),
                ),
                radius = sphereRadius * (0.28f + liveBoost * 0.12f),
                center = center,
            )

            // Specular liquid glass highlight (top-left crescent)
            drawOval(
                brush = Brush.verticalGradient(
                    colors = listOf(
                        Color.White.copy(alpha = 0.34f),
                        Color.White.copy(alpha = 0.04f),
                        Color.Transparent,
                    ),
                    startY = center.y - sphereRadius * 0.94f,
                    endY = center.y - sphereRadius * 0.25f,
                ),
                topLeft = Offset(center.x - sphereRadius * 0.64f, center.y - sphereRadius * 0.90f),
                size = Size(sphereRadius * 1.12f, sphereRadius * 0.56f),
            )
            // Soft bottom bounce light
            drawOval(
                brush = Brush.verticalGradient(
                    colors = listOf(
                        Color.Transparent,
                        secondary.copy(alpha = 0.22f + energy * 0.12f),
                    ),
                    startY = center.y + sphereRadius * 0.35f,
                    endY = center.y + sphereRadius * 0.98f,
                ),
                topLeft = Offset(center.x - sphereRadius * 0.66f, center.y + sphereRadius * 0.42f),
                size = Size(sphereRadius * 1.32f, sphereRadius * 0.52f),
            )
        }

        // 4. Rotating iridescent Fresnel rim stroke
        val rimDeg = spin * 180f / PI.toFloat()
        rotate(degrees = rimDeg, pivot = center) {
            drawCircle(
                brush = Brush.sweepGradient(
                    colors = listOf(
                        accent.copy(alpha = 0.92f),
                        Color.White.copy(alpha = 0.72f),
                        secondary.copy(alpha = 0.84f),
                        accent.copy(alpha = 0.18f),
                        accent.copy(alpha = 0.92f),
                    ),
                    center = center,
                ),
                radius = sphereRadius,
                center = center,
                style = Stroke(width = if (dense) 2.2f else 2.8f),
            )
        }

        // 5. Orbital state arc when actively thinking / executing / listening
        if (state != OrbState.IDLE) {
            val arcRadius = sphereRadius * 1.14f
            val arcTopLeft = Offset(center.x - arcRadius, center.y - arcRadius)
            val arcSize = Size(arcRadius * 2f, arcRadius * 2f)
            val arcSweep = when (state) {
                OrbState.LISTENING -> 68f + liveBoost * 90f
                OrbState.THINKING -> 96f
                OrbState.EXECUTING -> 124f
                OrbState.IDLE -> 0f
            }
            val arcStroke = Stroke(
                width = if (dense) 2.8f else 3.2f,
                cap = StrokeCap.Round,
            )
            drawArc(
                color = accent.copy(alpha = 0.88f),
                startAngle = rimDeg * 1.5f,
                sweepAngle = arcSweep,
                useCenter = false,
                topLeft = arcTopLeft,
                size = arcSize,
                style = arcStroke,
            )
            drawArc(
                color = secondary.copy(alpha = 0.72f),
                startAngle = rimDeg * 1.5f + 180f,
                sweepAngle = arcSweep * 0.72f,
                useCenter = false,
                topLeft = arcTopLeft,
                size = arcSize,
                style = arcStroke,
            )
        }
    }
}

private fun DrawScope.drawNeuralCloud(
    c: Offset,
    r: Float,
    spin: Float,
    energy: Float,
    accent: Color,
    sphere: List<Particle3D>,
    dense: Boolean,
) {
    val cosY = cos(spin)
    val sinY = sin(spin)
    val tilt = 0.35f * sin(spin * 0.7f)
    val cosX = cos(tilt)
    val sinX = sin(tilt)

    val linkPts = if (dense) ArrayList<Offset>(28) else null
    val step = if (dense) 1 else 2

    for (i in sphere.indices step step) {
        val p = sphere[i]
        val wave = 1f + sin(spin * 3f + p.jitter * 6.28f) * (0.04f + energy * 0.14f)
        val rx = (p.x * cosY + p.z * sinY) * wave
        val rz0 = (-p.x * sinY + p.z * cosY) * wave
        val ry = p.y * wave * cosX - rz0 * sinX
        val rz = p.y * wave * sinX + rz0 * cosX

        val depth = ((rz + 1.2f) / 2.4f).coerceIn(0.08f, 1f)
        val screen = Offset(c.x + rx * r, c.y + ry * r)
        val radius = (if (dense) 0.9f else 1.2f) + depth * (if (dense) 2.1f else 1.6f) + energy * 0.6f

        drawCircle(
            color = if (depth > 0.82f) Color.White.copy(alpha = 0.72f * depth) else accent.copy(alpha = 0.18f + depth * 0.72f),
            radius = radius,
            center = screen,
        )
        if (linkPts != null && i % 22 == 0 && depth > 0.45f) {
            linkPts.add(screen)
        }
    }

    if (linkPts != null) {
        for (i in linkPts.indices) {
            for (j in i + 1 until minOf(linkPts.size, i + 5)) {
                val d = (linkPts[i] - linkPts[j]).getDistance()
                if (d < r * 0.78f) {
                    val alpha = (1f - d / (r * 0.78f)) * (0.28f + energy * 0.35f)
                    drawLine(
                        color = accent.copy(alpha = alpha.coerceIn(0f, 0.7f)),
                        start = linkPts[i],
                        end = linkPts[j],
                        strokeWidth = 1.0f,
                    )
                }
            }
        }
    }

    rotate(degrees = (spin * 180f / PI.toFloat()) * 0.5f, pivot = c) {
        drawOval(
            color = accent.copy(alpha = 0.30f + energy * 0.25f),
            topLeft = Offset(c.x - r * 1.08f, c.y - r * 0.38f),
            size = Size(r * 2.16f, r * 0.76f),
            style = Stroke(width = 1.2f),
        )
    }
}

private fun DrawScope.drawPrismLattice(
    c: Offset,
    r: Float,
    spin: Float,
    energy: Float,
    accent: Color,
    sphere: List<Particle3D>,
) {
    drawNeuralCloud(c, r * 0.78f, spin * 1.2f, energy * 0.7f, accent, sphere, false)
    for (layer in 0..2) {
        val lr = r * (0.58f + layer * 0.20f)
        val rot = spin * (if (layer % 2 == 0) 1f else -1.3f)
        val path = Path()
        for (i in 0..6) {
            val ang = rot + (i * 2f * PI.toFloat() / 6f)
            val pt = Offset(c.x + cos(ang) * lr, c.y + sin(ang) * lr)
            if (i == 0) path.moveTo(pt.x, pt.y) else path.lineTo(pt.x, pt.y)
        }
        drawPath(path, accent.copy(alpha = 0.38f + layer * 0.2f), style = Stroke(width = 1.8f))
    }
}

private fun DrawScope.drawSingularity(
    c: Offset,
    r: Float,
    spin: Float,
    energy: Float,
    accent: Color,
) {
    drawRect(
        brush = Brush.verticalGradient(
            colors = listOf(Color.Transparent, accent.copy(alpha = 0.55f + energy * 0.25f), Color.Transparent),
            startY = c.y - r * 1.2f,
            endY = c.y + r * 1.2f,
        ),
        topLeft = Offset(c.x - r * 0.08f, c.y - r * 1.2f),
        size = Size(r * 0.16f, r * 2.4f),
    )
    rotate(degrees = -14f + sin(spin) * 5f, pivot = c) {
        for (i in 0..4) {
            val w = r * (1.10f + i * 0.16f)
            val h = r * (0.24f + i * 0.04f)
            drawOval(
                color = accent.copy(alpha = (0.78f - i * 0.12f).coerceIn(0.14f, 0.9f)),
                topLeft = Offset(c.x - w / 2f, c.y - h / 2f),
                size = Size(w, h),
                style = Stroke(width = 2.0f),
            )
        }
    }
    drawCircle(color = Color(0xFF030408), radius = r * 0.38f, center = c)
    drawCircle(color = accent, radius = r * 0.40f, center = c, style = Stroke(width = 2.2f))
}

private fun DrawScope.drawHeartField(
    c: Offset,
    r: Float,
    spin: Float,
    energy: Float,
    accent: Color,
    sphere: List<Particle3D>,
) {
    drawNeuralCloud(c, r * 0.68f, spin * 0.6f, energy * 0.45f, accent, sphere, false)
    val beat = 1f + sin(spin * 4f).let { kotlin.math.abs(it).pow(5) } * (0.08f + energy * 0.16f)
    val s = (r * 0.045f) * beat
    val path = Path()
    for (i in 0..100) {
        val t = (i / 100f) * 2f * PI.toFloat()
        val x = 16f * sin(t).pow(3)
        val y = -(13f * cos(t) - 5f * cos(2f * t) - 2f * cos(3f * t) - cos(4f * t))
        val pt = Offset(c.x + x * s, c.y + y * s)
        if (i == 0) path.moveTo(pt.x, pt.y) else path.lineTo(pt.x, pt.y)
    }
    drawPath(path, accent.copy(alpha = 0.24f + energy * 0.18f))
    drawPath(path, accent, style = Stroke(width = 2.4f))
}

private fun DrawScope.drawAetherMatrix(
    c: Offset,
    r: Float,
    spin: Float,
    energy: Float,
    accent: Color,
) {
    val bars = 48
    for (i in 0 until bars) {
        val ang = (i.toFloat() / bars) * 2f * PI.toFloat() + spin * 0.6f
        val wave = (sin(ang * 5f + spin * 4f) * 0.5f + 0.5f) * (0.16f + energy * 0.34f)
        val r1 = r * 0.50f
        val r2 = r * (0.68f + wave)
        drawLine(
            color = accent.copy(alpha = 0.38f + wave),
            start = Offset(c.x + cos(ang) * r1, c.y + sin(ang) * r1),
            end = Offset(c.x + cos(ang) * r2, c.y + sin(ang) * r2),
            strokeWidth = 2.2f,
            cap = StrokeCap.Round,
        )
    }
    drawCircle(color = accent.copy(alpha = 0.65f), radius = r * 0.44f, center = c, style = Stroke(width = 1.6f))
}

private fun DrawScope.drawSentinelCore(
    c: Offset,
    r: Float,
    spin: Float,
    energy: Float,
    accent: Color,
) {
    val head = Path().apply {
        moveTo(c.x, c.y - r * 0.80f)
        lineTo(c.x + r * 0.48f, c.y - r * 0.36f)
        lineTo(c.x + r * 0.42f, c.y + r * 0.24f)
        lineTo(c.x, c.y + r * 0.66f)
        lineTo(c.x - r * 0.42f, c.y + r * 0.24f)
        lineTo(c.x - r * 0.48f, c.y - r * 0.36f)
        close()
    }
    drawPath(head, accent.copy(alpha = 0.88f), style = Stroke(width = 2.2f))
    val visorH = 6f + energy * 12f + sin(spin * 6f) * 2f
    drawRoundRect(
        color = accent,
        topLeft = Offset(c.x - r * 0.34f, c.y - r * 0.16f - visorH / 2f),
        size = Size(r * 0.68f, visorH),
        cornerRadius = CornerRadius(6f, 6f),
    )
}
