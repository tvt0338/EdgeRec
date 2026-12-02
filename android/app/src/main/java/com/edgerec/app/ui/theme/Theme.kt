package com.edgerec.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

val OledInk = Color(0xFF07080D)
val SurfaceDark = Color(0xFF10121C)
val SurfaceElevated = Color(0xFF161A28)
val SurfaceHover = Color(0xFF1E2336)
val BorderSubtle = Color(0xFF262B3D)
val CinemaGold = Color(0xFFE8B86D)
val CinemaGoldDeep = Color(0xFFD49A3E)
val CinemaCrimson = Color(0xFFE11D48)
val CinemaEmerald = Color(0xFF22C55E)
val TextPrimary = Color(0xFFF8FAFC)
val TextMuted = Color(0xFF94A3B8)
val TextSubtle = Color(0xFF64748B)

private val Colors = darkColorScheme(
    primary = CinemaGold,
    onPrimary = Color(0xFF14110B),
    primaryContainer = Color(0xFF2B2214),
    onPrimaryContainer = CinemaGold,
    secondary = CinemaCrimson,
    onSecondary = Color.White,
    secondaryContainer = Color(0xFF31101C),
    onSecondaryContainer = Color(0xFFFFD9E1),
    tertiary = CinemaEmerald,
    onTertiary = Color(0xFF041D0D),
    background = OledInk,
    onBackground = TextPrimary,
    surface = SurfaceDark,
    onSurface = TextPrimary,
    surfaceVariant = SurfaceElevated,
    onSurfaceVariant = TextMuted,
    outline = BorderSubtle,
    outlineVariant = Color(0xFF1D2233),
)

private val EdgeRecTypography = Typography(
    headlineLarge = TextStyle(
        fontSize = 26.sp,
        lineHeight = 32.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = (-0.5).sp,
        color = TextPrimary,
    ),
    headlineMedium = TextStyle(
        fontSize = 21.sp,
        lineHeight = 27.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = (-0.3).sp,
        color = TextPrimary,
    ),
    titleLarge = TextStyle(
        fontSize = 18.sp,
        lineHeight = 24.sp,
        fontWeight = FontWeight.SemiBold,
        color = TextPrimary,
    ),
    titleMedium = TextStyle(
        fontSize = 15.sp,
        lineHeight = 20.sp,
        fontWeight = FontWeight.SemiBold,
        color = TextPrimary,
    ),
    bodyMedium = TextStyle(
        fontSize = 14.sp,
        lineHeight = 20.sp,
        fontWeight = FontWeight.Normal,
        color = TextPrimary,
    ),
    bodySmall = TextStyle(
        fontSize = 12.sp,
        lineHeight = 16.sp,
        fontWeight = FontWeight.Normal,
        color = TextMuted,
    ),
    labelMedium = TextStyle(
        fontSize = 12.sp,
        lineHeight = 16.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = 0.2.sp,
        color = TextPrimary,
    ),
    labelSmall = TextStyle(
        fontSize = 11.sp,
        lineHeight = 14.sp,
        fontWeight = FontWeight.Medium,
        letterSpacing = 0.3.sp,
        color = TextMuted,
    ),
)

@Composable
fun EdgeRecTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = Colors,
        typography = EdgeRecTypography,
        content = content,
    )
}
