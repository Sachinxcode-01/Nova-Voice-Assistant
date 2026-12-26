package com.nova.assistant.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/**
 * shadcn/ui Zinc Dark design tokens adapted for Jetpack Compose.
 */
object ShadcnTokens {
    val Background = Color(0xFF09090B)        // zinc-950
    val Card = Color(0xFF0F0F12)              // crisp elevated flat card
    val Muted = Color(0xFF18181B)             // zinc-900
    val Border = Color(0xFF27272A)            // zinc-800 hairline
    val BorderStrong = Color(0xFF3F3F46)      // zinc-700
    val Foreground = Color(0xFFFAFAFA)        // zinc-50
    val MutedForeground = Color(0xFFA1A1AA)   // zinc-400
    val Primary = Color(0xFFFAFAFA)           // crisp monochrome primary
    val PrimaryForeground = Color(0xFF09090B)
    val Success = Color(0xFF22C55E)           // green-500
    val Warning = Color(0xFFF59E0B)           // amber-500
    val Destructive = Color(0xFFEF4444)       // red-500
}

// Legacy aliases kept so existing imports stay clean and cohesive.
val NovaBackground = ShadcnTokens.Background
val NovaSurface = ShadcnTokens.Card
val NovaSurfaceElevated = ShadcnTokens.Muted
val NovaRed = ShadcnTokens.Destructive
val NovaCyan = Color(0xFF38BDF8)
val NovaEmerald = ShadcnTokens.Success
val NovaAmber = ShadcnTokens.Warning

val NovaTypography = Typography(
    displaySmall = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 30.sp,
        letterSpacing = (-0.8).sp,
        lineHeight = 36.sp,
        color = ShadcnTokens.Foreground,
    ),
    headlineMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 22.sp,
        letterSpacing = (-0.5).sp,
        lineHeight = 28.sp,
        color = ShadcnTokens.Foreground,
    ),
    titleMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Medium,
        fontSize = 15.sp,
        letterSpacing = (-0.1).sp,
        color = ShadcnTokens.Foreground,
    ),
    bodyMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 14.sp,
        lineHeight = 21.sp,
        color = ShadcnTokens.Foreground,
    ),
    bodySmall = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 12.5.sp,
        lineHeight = 18.sp,
        color = ShadcnTokens.MutedForeground,
    ),
    labelLarge = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Medium,
        fontSize = 13.sp,
        letterSpacing = 0.sp,
        color = ShadcnTokens.Foreground,
    ),
    labelSmall = TextStyle(
        fontFamily = FontFamily.Monospace,
        fontWeight = FontWeight.Medium,
        fontSize = 10.5.sp,
        letterSpacing = 0.4.sp,
        color = ShadcnTokens.MutedForeground,
    ),
)

@Composable
fun NovaTheme(
    accent: Color = NovaCyan,
    content: @Composable () -> Unit,
) {
    val scheme = darkColorScheme(
        primary = ShadcnTokens.Primary,
        onPrimary = ShadcnTokens.PrimaryForeground,
        secondary = accent,
        onSecondary = ShadcnTokens.Background,
        background = ShadcnTokens.Background,
        onBackground = ShadcnTokens.Foreground,
        surface = ShadcnTokens.Card,
        onSurface = ShadcnTokens.Foreground,
        surfaceVariant = ShadcnTokens.Muted,
        onSurfaceVariant = ShadcnTokens.MutedForeground,
        outline = ShadcnTokens.Border,
        error = ShadcnTokens.Destructive,
    )
    MaterialTheme(
        colorScheme = scheme,
        typography = NovaTypography,
        content = content,
    )
}
