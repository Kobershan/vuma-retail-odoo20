package com.vumaretail.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val VumaNavy = Color(0xFF0F1E2B)
val VumaNavyLight = Color(0xFF1B3040)
val VumaYellow = Color(0xFFFFDD00)
val VumaGreen = Color(0xFF1F7A54)
val VumaSurface = Color(0xFFF5F6F2)
val VumaSurfaceDark = Color(0xFF0A141D)
val VumaOrange = Color(0xFFC2670B)
val VumaRed = Color(0xFFB3261E)

private val LightColors = lightColorScheme(
    primary = VumaNavy,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFDCE5EB),
    onPrimaryContainer = VumaNavy,
    secondary = VumaGreen,
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFD5EDE1),
    onSecondaryContainer = Color(0xFF0B3B27),
    tertiary = Color(0xFF6B5B00),
    onTertiary = Color.White,
    tertiaryContainer = VumaYellow,
    onTertiaryContainer = VumaNavy,
    error = VumaRed,
    onError = Color.White,
    errorContainer = Color(0xFFF9DEDC),
    onErrorContainer = Color(0xFF410E0B),
    background = VumaSurface,
    onBackground = VumaNavy,
    surface = Color.White,
    onSurface = VumaNavy,
    surfaceVariant = Color(0xFFE8ECE8),
    onSurfaceVariant = Color(0xFF4A5A65),
    outline = Color(0xFF8A99A3),
    outlineVariant = Color(0xFFD6DEDA),
)

private val DarkColors = darkColorScheme(
    primary = VumaYellow,
    onPrimary = VumaNavy,
    primaryContainer = VumaNavyLight,
    onPrimaryContainer = Color.White,
    secondary = Color(0xFF7BD3A7),
    onSecondary = VumaNavy,
    secondaryContainer = Color(0xFF0E4430),
    onSecondaryContainer = Color(0xFFD5F5E4),
    tertiary = VumaYellow,
    onTertiary = VumaNavy,
    tertiaryContainer = Color(0xFF4A4000),
    onTertiaryContainer = Color(0xFFFFF2B0),
    error = Color(0xFFFFB4AB),
    onError = Color(0xFF690005),
    background = VumaSurfaceDark,
    onBackground = Color(0xFFE6EEF2),
    surface = VumaNavy,
    onSurface = Color(0xFFE6EEF2),
    surfaceVariant = VumaNavyLight,
    onSurfaceVariant = Color(0xFFB9C7D0),
    outline = Color(0xFF8494A0),
    outlineVariant = Color(0xFF2C4354),
)

@Composable
fun VumaTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        content = content,
    )
}
