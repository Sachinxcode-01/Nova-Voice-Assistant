package com.nova.assistant.ui.splash

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.R
import com.nova.assistant.data.OrbEdition
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val DisplayFont = FontFamily(
    Font(R.font.syne_bold, weight = FontWeight.Bold),
)

private val SubtitleFont = FontFamily(
    Font(R.font.space_grotesk_regular, weight = FontWeight.Normal),
)

private val SmoothOutEasing = CubicBezierEasing(0.22f, 1f, 0.36f, 1f)

/**
 * Splash screen featuring only the ambient aura background artwork
 * with staggered kinetic typography positioned cleanly below the ring.
 */
@Composable
fun SplashScreen(
    assistantName: String,
    accent: Color,
    edition: OrbEdition,
    onFinished: () -> Unit,
) {
    val bgReveal = remember { Animatable(0f) }
    val bgScale = remember { Animatable(1.0f) }
    val titleTimeline = remember { Animatable(0f) }
    val subtitleReveal = remember { Animatable(0f) }
    val shimmerSweep = remember { Animatable(-0.6f) }
    val progress = remember { Animatable(0f) }

    LaunchedEffect(Unit) {
        launch {
            bgReveal.animateTo(1f, animationSpec = tween(700, easing = FastOutSlowInEasing))
        }
        launch {
            bgScale.animateTo(1.045f, animationSpec = tween(2200, easing = LinearEasing))
        }
        launch {
            delay(220)
            titleTimeline.animateTo(1f, animationSpec = tween(900, easing = SmoothOutEasing))
        }
        launch {
            delay(620)
            subtitleReveal.animateTo(1f, animationSpec = tween(750, easing = SmoothOutEasing))
        }
        launch {
            delay(760)
            shimmerSweep.animateTo(1.6f, animationSpec = tween(1050, easing = FastOutSlowInEasing))
        }
        launch {
            delay(180)
            progress.animateTo(1f, animationSpec = tween(1850, easing = FastOutSlowInEasing))
        }
        delay(2200)
        onFinished()
    }

    BoxWithConstraints(
        modifier = Modifier
            .fillMaxSize()
            .clipToBounds()
            .background(ShadcnTokens.Background),
    ) {
        // Luminous background ring artwork only (foreground NovaOrb removed)
        Image(
            painter = painterResource(id = R.drawable.nova_splash_bg),
            contentDescription = null,
            contentScale = ContentScale.Crop,
            modifier = Modifier
                .fillMaxSize()
                .graphicsLayer {
                    alpha = 0.35f + bgReveal.value * 0.58f
                    scaleX = bgScale.value
                    scaleY = bgScale.value
                },
        )

        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        0.0f to Color(0x9909090B),
                        0.34f to Color(0x1409090B),
                        0.68f to Color(0x1F09090B),
                        0.86f to Color(0xCC09090B),
                        1.0f to Color(0xF509090B),
                    ),
                ),
        )

        // Position text block just below the ring's outer glow (~69.6% of height)
        val textTopOffset = maxHeight * 0.72f

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Spacer(modifier = Modifier.height(textTopOffset))

            // Staggered per-letter kinetic title with left-to-right cyan-to-violet shimmer wave
            val characters = remember(assistantName) { assistantName.toList() }
            val charSpacing = ((1f - titleTimeline.value) * 6f).dp + 1.2.dp
            Row(
                horizontalArrangement = Arrangement.spacedBy(charSpacing, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val count = characters.size.coerceAtLeast(1)
                val sweepPx = shimmerSweep.value * (count * 120f + 220f)
                characters.forEachIndexed { index, ch ->
                    val start = (index.toFloat() / count) * 0.48f
                    val end = (start + 0.52f).coerceAtMost(1f)
                    val charProgress = ((titleTimeline.value - start) / (end - start)).coerceIn(0f, 1f)
                    val eased = SmoothOutEasing.transform(charProgress)

                    val charOffset = index * 95f
                    val charShimmer = Brush.linearGradient(
                        colors = listOf(
                            ShadcnTokens.Foreground,
                            Color(0xFF7DD3FC), // soft cyan matching background aura
                            Color(0xFFFFFFFF),
                            Color(0xFFC4B5FD), // soft violet matching background aura
                            ShadcnTokens.Foreground,
                        ),
                        start = Offset(x = sweepPx - charOffset - 170f, y = 0f),
                        end = Offset(x = sweepPx - charOffset + 170f, y = 60f),
                    )

                    if (ch == ' ') {
                        Spacer(modifier = Modifier.width(12.dp))
                    } else {
                        Text(
                            text = ch.toString(),
                            style = TextStyle(
                                fontFamily = DisplayFont,
                                fontWeight = FontWeight.Bold,
                                fontSize = 40.sp,
                                lineHeight = 46.sp,
                                brush = charShimmer,
                                shadow = Shadow(
                                    color = Color(0x6638BDF8),
                                    offset = Offset(0f, 4f),
                                    blurRadius = 18f,
                                ),
                            ),
                            modifier = Modifier.graphicsLayer {
                                alpha = eased
                                translationY = (1f - eased) * 26f
                                val s = 0.90f + eased * 0.10f
                                scaleX = s
                                scaleY = s
                            },
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            // Animated subtitle typography with smooth tracking settle and rise
            val subtitleWords = remember { listOf("Voice,", "vision", "&", "Android", "control") }
            val wordSpacing = (4.5f - subtitleReveal.value * 0.5f).dp
            Row(
                horizontalArrangement = Arrangement.spacedBy(wordSpacing, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth(),
            ) {
                subtitleWords.forEachIndexed { index, word ->
                    val start = index * 0.08f
                    val end = (start + 0.62f).coerceAtMost(1f)
                    val wordProgress = ((subtitleReveal.value - start) / (end - start)).coerceIn(0f, 1f)
                    val eased = SmoothOutEasing.transform(wordProgress)

                    Text(
                        text = word,
                        textAlign = TextAlign.Center,
                        maxLines = 1,
                        softWrap = false,
                        style = TextStyle(
                            fontFamily = SubtitleFont,
                            fontWeight = FontWeight.Normal,
                            fontSize = 13.5.sp,
                            letterSpacing = (1.2f - eased * 0.8f).sp,
                            color = Color(0xFFD4D4D8),
                        ),
                        modifier = Modifier.graphicsLayer {
                            alpha = eased
                            translationY = (1f - eased) * 14f
                        },
                    )
                }
            }

            Spacer(modifier = Modifier.weight(1f))

            // Hairline flat progress bar
            Box(
                modifier = Modifier
                    .navigationBarsPadding()
                    .padding(bottom = 44.dp)
                    .width(120.dp)
                    .height(2.dp)
                    .clip(RoundedCornerShape(2.dp))
                    .background(ShadcnTokens.Border),
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(fraction = progress.value)
                        .height(2.dp)
                        .background(
                            Brush.horizontalGradient(
                                colors = listOf(
                                    Color(0xFF38BDF8),
                                    ShadcnTokens.Foreground,
                                    Color(0xFFA78BFA),
                                ),
                            ),
                        ),
                )
            }
        }
    }
}
