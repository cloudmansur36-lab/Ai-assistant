package ai.robinx.core.theme

import android.app.Activity
import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat

/** RobinX brand palette: deep navy with a cyan/indigo accent. */
val RobinxNavy = Color(0xFF0B1220)
val RobinxSurface = Color(0xFF131C2B)
val RobinxSurfaceHigh = Color(0xFF1B2739)
val RobinxIndigo = Color(0xFF6C8CFF)
val RobinxCyan = Color(0xFF25D6B2)
val RobinxAmber = Color(0xFFFFB74D)
val RobinxRed = Color(0xFFFF6B6B)
val RobinxTextDark = Color(0xFFE9EFFA)
val RobinxTextLight = Color(0xFF0D1524)

private val DarkColors = darkColorScheme(
    primary = RobinxIndigo,
    onPrimary = Color(0xFF07101E),
    secondary = RobinxCyan,
    onSecondary = Color(0xFF04120F),
    tertiary = RobinxAmber,
    background = RobinxNavy,
    onBackground = RobinxTextDark,
    surface = RobinxSurface,
    onSurface = RobinxTextDark,
    surfaceVariant = RobinxSurfaceHigh,
    onSurfaceVariant = Color(0xFFA9BBD1),
    error = RobinxRed,
)

private val LightColors = lightColorScheme(
    primary = Color(0xFF3355D8),
    onPrimary = Color.White,
    secondary = Color(0xFF00897B),
    background = Color(0xFFF7F9FC),
    onBackground = RobinxTextLight,
    surface = Color.White,
    onSurface = RobinxTextLight,
    surfaceVariant = Color(0xFFE8EEF7),
    onSurfaceVariant = Color(0xFF43546B),
    error = Color(0xFFB3261E),
)

@Composable
fun RobinXTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    dynamicColor: Boolean = false,
    content: @Composable () -> Unit,
) {
    val context = LocalContext.current
    val colors = when {
        dynamicColor && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S ->
            if (darkTheme) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        darkTheme -> DarkColors
        else -> LightColors
    }

    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            WindowCompat.getInsetsController(window, view).isAppearanceLightStatusBars = !darkTheme
        }
    }

    MaterialTheme(colorScheme = colors, typography = RobinXTypography, content = content)
}
