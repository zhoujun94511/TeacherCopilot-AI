package com.teachercopilot.core.designsystem

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

// Calibrated to TeacherCopilot Design System (Brand Blue #165DFF / #4C8DFF + AI Amber #D97706 / #FBBF24)
private val TeacherLightColors = lightColorScheme(
    primary = Color(0xFF165DFF),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFE8F0FF),
    onPrimaryContainer = Color(0xFF0E42D2),
    secondary = Color(0xFF525866),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFE8F0FF),
    onSecondaryContainer = Color(0xFF0E42D2),
    tertiary = Color(0xFFD97706),
    onTertiary = Color(0xFFFFFFFF),
    tertiaryContainer = Color(0xFFFFF3E0),
    onTertiaryContainer = Color(0xFF92400E),
    background = Color(0xFFF5F6F7),
    onBackground = Color(0xFF1F2329),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF1F2329),
    surfaceVariant = Color(0xFFF0F1F2),
    onSurfaceVariant = Color(0xFF525866),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFFFFFFF),
    surfaceContainer = Color(0xFFF5F6F7),
    surfaceContainerHigh = Color(0xFFEFF0F1),
    surfaceContainerHighest = Color(0xFFE5E6EB),
    outline = Color(0xFFD0D3D6),
    outlineVariant = Color(0xFFDEE0E3),
    error = Color(0xFFBA1A1A),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD6),
    onErrorContainer = Color(0xFF93000A),
)

private val TeacherDarkColors = darkColorScheme(
    primary = Color(0xFF4C8DFF),
    onPrimary = Color(0xFF001C4D),
    primaryContainer = Color(0xFF1E325C),
    onPrimaryContainer = Color(0xFFBFD4FF),
    secondary = Color(0xFF9AA0A6),
    onSecondary = Color(0xFF141414),
    secondaryContainer = Color(0xFF1E325C),
    onSecondaryContainer = Color(0xFFBFD4FF),
    tertiary = Color(0xFFFBBF24),
    onTertiary = Color(0xFF1F1400),
    tertiaryContainer = Color(0xFF3D2800),
    onTertiaryContainer = Color(0xFFFFE0A3),
    background = Color(0xFF141414),
    onBackground = Color(0xFFEBEBEB),
    surface = Color(0xFF1F1F1F),
    onSurface = Color(0xFFEBEBEB),
    surfaceVariant = Color(0xFF292929),
    onSurfaceVariant = Color(0xFFA3A8B0),
    surfaceContainerLowest = Color(0xFF141414),
    surfaceContainerLow = Color(0xFF1F1F1F),
    surfaceContainer = Color(0xFF262626),
    surfaceContainerHigh = Color(0xFF2E2E2E),
    surfaceContainerHighest = Color(0xFF383838),
    outline = Color(0xFF434343),
    outlineVariant = Color(0xFF2E2E2E),
    error = Color(0xFFFFB4AB),
    onError = Color(0xFF690005),
    errorContainer = Color(0xFF5C1514),
    onErrorContainer = Color(0xFFFFDAD6),
)

@Immutable
data class TeacherSemanticColors(
    val success: Color,
    val successContainer: Color,
    val warning: Color,
    val warningContainer: Color,
    val danger: Color,
    val dangerContainer: Color,
    val info: Color,
    val infoContainer: Color,
    val purple: Color,
    val purpleContainer: Color,
    val heroCardBg: Color,
    val heroCardInk: Color,
    val cardTonalBg: Color,
)

private val LightSemanticColors = TeacherSemanticColors(
    success = Color(0xFF146C2E),
    successContainer = Color(0xFFD3F4D9),
    warning = Color(0xFF8F4B00),
    warningContainer = Color(0xFFFFE2C2),
    danger = Color(0xFFBA1A1A),
    dangerContainer = Color(0xFFFFDAD6),
    info = Color(0xFF0B57D0),
    infoContainer = Color(0xFFD3E3FD),
    purple = Color(0xFF7E22CE),
    purpleContainer = Color(0xFFF3E8FF),
    heroCardBg = Color(0xFF165DFF),
    heroCardInk = Color(0xFFFFFFFF),
    cardTonalBg = Color(0xFFF3F3FC),
)

private val DarkSemanticColors = TeacherSemanticColors(
    success = Color(0xFF80DA95),
    successContainer = Color(0xFF0F5223),
    warning = Color(0xFFFFB779),
    warningContainer = Color(0xFF6D3A00),
    danger = Color(0xFFFFB4AB),
    dangerContainer = Color(0xFF5C1514),
    info = Color(0xFFA8C7FA),
    infoContainer = Color(0xFF0842A0),
    purple = Color(0xFFD8B4FE),
    purpleContainer = Color(0xFF3B0764),
    heroCardBg = Color(0xFF165DFF),
    heroCardInk = Color(0xFFFFFFFF),
    cardTonalBg = Color(0xFF1A1B22),
)

val LocalTeacherSemanticColors = staticCompositionLocalOf { LightSemanticColors }

object TeacherTheme {
    val semantic: TeacherSemanticColors
        @Composable get() = LocalTeacherSemanticColors.current
}

@Composable
fun TeacherCopilotTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    val semantics = if (darkTheme) DarkSemanticColors else LightSemanticColors
    CompositionLocalProvider(LocalTeacherSemanticColors provides semantics) {
        MaterialTheme(
            colorScheme = if (darkTheme) TeacherDarkColors else TeacherLightColors,
            content = content,
        )
    }
}
