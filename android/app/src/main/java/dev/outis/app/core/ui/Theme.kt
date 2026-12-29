package dev.outis.app.core.ui

import androidx.compose.foundation.isSystemInDarkTheme
import android.app.Activity
import android.os.Build
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.core.view.WindowCompat
import dev.outis.app.R
import dev.outis.app.feature.theme.ThemeRepository
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * Outis palette, the default theme Real Beef as ui/theme/index.js applies it at runtime
 * (static/js/ui/theme/catalog.js "beef": bg #1c2a38, fg #d0e4e1, panel #111a23, border #717981, red #ff7449;
 * first-paint tokens in static/css/00-tokens.css). `--red` is the accent (send button, toggles).
 * `--color-muted` = color-mix(fg 70%, bg).
 *
 * These are the fixed default-theme values. Screens use `MaterialTheme.colorScheme`, which follows
 * the theme picked on the web ([OutisThemeState]).
 */
object OutisPalette {
    val Bg = Color(0xFF1C2A38)
    val Fg = Color(0xFFD0E4E1)
    val Panel = Color(0xFF111A23)
    val Border = Color(0xFF717981)
    val Red = Color(0xFFFF7449)
    val Green = Color(0xFF50FA7B)
    val Warn = Color(0xFFF0AD4E)
    val Error = Color(0xFFFF4444)
    /** `--color-brand-blue` (00-tokens.css): low task priority, notes. */
    val BrandBlue = Color(0xFF3B82F6)
    val CodeBg = Color(0xFF1E2228)
    val Muted = lerp(Bg, Fg, 0.7f)
    /** Text on the accent; dark so it reads on the orange. */
    val OnRed = Color(0xFF1B1D22)
}

val FiraCode = FontFamily(
    Font(R.font.fira_code_regular, FontWeight.Normal),
    Font(R.font.fira_code_semibold, FontWeight.SemiBold),
)

/** Real Beef body face (ui/theme/index.js FONT_MAP `worksans`; @fontsource/work-sans 5.2.8 latin). */
val WorkSans = FontFamily(
    Font(R.font.work_sans_regular, FontWeight.Normal),
    Font(R.font.work_sans_medium, FontWeight.Medium),
    Font(R.font.work_sans_semibold, FontWeight.SemiBold),
    Font(R.font.work_sans_bold, FontWeight.Bold),
)

/** Real Beef heading face (ui/theme/index.js HEADING_FONTS `worksans`, weight 800; @fontsource/figtree 5.2.10 latin). */
val Figtree = FontFamily(
    Font(R.font.figtree_semibold, FontWeight.SemiBold),
    Font(R.font.figtree_bold, FontWeight.Bold),
    Font(R.font.figtree_extrabold, FontWeight.ExtraBold),
)

/**
 * The five base tokens of an Outis theme (`--bg`, `--fg`, `--panel`/`--card`, `--border`, `--red`),
 * as stored in the `theme` pref (`colors`) and the built-ins of static/js/ui/theme/catalog.js `THEMES`.
 */
data class ThemeTokens(
    val bg: Color,
    val fg: Color,
    val panel: Color,
    val border: Color,
    val red: Color,
) {
    /** ui/theme/catalog.js isLightPalette: HSL lightness of bg >= 50%. */
    val isLight: Boolean get() = hslLightness(bg) >= 0.5f

    companion object {
        val Default = ThemeTokens(OutisPalette.Bg, OutisPalette.Fg, OutisPalette.Panel, OutisPalette.Border, OutisPalette.Red)

        /** From `#rrggbb` (or `#rgb`) strings; null when any token does not parse. */
        fun fromHex(bg: String?, fg: String?, panel: String?, border: String?, red: String?): ThemeTokens? {
            val b = parseHex(bg) ?: return null
            val f = parseHex(fg) ?: return null
            val p = parseHex(panel) ?: b
            val bo = parseHex(border) ?: lerp(b, f, 0.4f)
            val r = parseHex(red) ?: return null
            return ThemeTokens(b, f, p, bo, r)
        }
    }
}

fun parseHex(text: String?): Color? {
    val s = text?.trim()?.removePrefix("#") ?: return null
    val full = when (s.length) {
        3 -> s.map { "$it$it" }.joinToString("")
        6 -> s
        8 -> s.substring(0, 6)
        else -> return null
    }
    val v = full.toLongOrNull(16) ?: return null
    return Color(0xFF000000 or v)
}

fun Color.toHex(): String {
    fun c(x: Float) = (x * 255f + 0.5f).toInt().coerceIn(0, 255).toString(16).padStart(2, '0')
    return "#" + c(red) + c(green) + c(blue)
}

private fun hslLightness(c: Color): Float = (maxOf(c.red, c.green, c.blue) + minOf(c.red, c.green, c.blue)) / 2f

/** WCAG contrast ratio (static/js/ui/theme/contrast.js contrastRatio). */
fun contrastRatio(a: Color, b: Color): Float {
    val la = a.luminance()
    val lb = b.luminance()
    return (maxOf(la, lb) + 0.05f) / (minOf(la, lb) + 0.05f)
}

/** ui/theme/catalog.js onAccentColor: bg when it reads at 4.5:1 on the accent, else white or black. */
fun onAccentColor(t: ThemeTokens): Color = when {
    contrastRatio(t.bg, t.red) >= 4.5f -> t.bg
    contrastRatio(Color.White, t.red) >= contrastRatio(Color.Black, t.red) -> Color.White
    else -> Color.Black
}

/** contrast.js mutedColor: fg mixed into bg from 70% up until it reads at 4.5:1 on bg and panel. */
fun mutedColor(t: ThemeTokens): Color {
    val min = if (t.isLight) 5.6f else 4.5f
    var pct = 70
    while (pct <= 100) {
        val c = lerp(t.bg, t.fg, pct / 100f)
        if (contrastRatio(c, t.bg) >= min && contrastRatio(c, t.panel) >= min) return c
        pct += 5
    }
    return t.fg
}

/** Readable text on [bg]: [preferred] when it reads at 4.5:1, else white or black. */
fun readableOn(bg: Color, preferred: Color): Color = when {
    contrastRatio(preferred, bg) >= 4.5f -> preferred
    contrastRatio(Color.White, bg) >= contrastRatio(Color.Black, bg) -> Color.White
    else -> Color.Black
}

/** ui/theme/catalog.js `_darkerLabel`: [base] dark enough for small text on a light [bg], [panel] and its own 18 % tint there. */
fun darkerLabel(base: Color, bg: Color, panel: Color): Color {
    for (step in 0..50) {
        val c = lerp(base, Color.Black, step / 50f)
        if (listOf(bg, panel).all { contrastRatio(c, it) >= 4.6f && contrastRatio(c, lerp(it, c, 0.18f)) >= 4.6f }) return c
    }
    return Color.Black
}

/** A status colour made for dark themes: as is there, [darkerLabel] on light ones. */
fun ColorScheme.label(base: Color): Color = if (isLightScheme) darkerLabel(base, background, surfaceVariant) else base

/**
 * Maps Outis theme tokens to a Material 3 [ColorScheme]: `--red` → primary (accent), `--fg` → text
 * and secondary, `--bg` → background / surface, `--panel` → the lowest surface, `--border` → outline.
 * Dark themes build on [darkColorScheme], light ones on [lightColorScheme].
 */
fun outisColorScheme(t: ThemeTokens): ColorScheme {
    val muted = mutedColor(t)
    val onAccent = onAccentColor(t)
    val primaryContainer = lerp(t.bg, t.red, 0.25f)
    val secondaryContainer = lerp(t.bg, t.fg, 0.18f)
    val error = if (t.isLight) darkerLabel(OutisPalette.Error, t.bg, t.panel) else OutisPalette.Error
    val green = if (t.isLight) darkerLabel(OutisPalette.Green, t.bg, t.panel) else OutisPalette.Green
    return if (t.isLight) {
        lightColorScheme(
                primary = t.red,
                onPrimary = onAccent,
                primaryContainer = primaryContainer,
                onPrimaryContainer = readableOn(primaryContainer, t.fg),
                secondary = t.fg,
                onSecondary = t.bg,
                secondaryContainer = secondaryContainer,
                onSecondaryContainer = readableOn(secondaryContainer, t.fg),
                tertiary = green,
                onTertiary = readableOn(green, t.bg),
                background = t.bg,
                onBackground = t.fg,
                surface = t.bg,
                onSurface = t.fg,
                surfaceVariant = t.panel,
                onSurfaceVariant = muted,
                surfaceContainerLowest = t.panel,
                surfaceContainerLow = lerp(t.bg, t.panel, 0.5f),
                surfaceContainer = lerp(t.bg, t.fg, 0.04f),
                surfaceContainerHigh = lerp(t.bg, t.fg, 0.07f),
                surfaceContainerHighest = lerp(t.bg, t.fg, 0.11f),
                inverseSurface = t.fg,
                inverseOnSurface = t.bg,
                outline = t.border,
                outlineVariant = lerp(t.bg, t.border, 0.6f),
                error = error,
                onError = readableOn(error, Color.White),
            )
    } else {
        darkColorScheme(
            primary = t.red,
            onPrimary = onAccent,
            primaryContainer = primaryContainer,
            onPrimaryContainer = readableOn(primaryContainer, t.fg),
            secondary = t.fg,
            onSecondary = t.bg,
            secondaryContainer = secondaryContainer,
            onSecondaryContainer = readableOn(secondaryContainer, t.fg),
            tertiary = green,
            onTertiary = readableOn(green, t.bg),
            background = t.bg,
            onBackground = t.fg,
            surface = t.bg,
            onSurface = t.fg,
            surfaceVariant = t.panel,
            onSurfaceVariant = muted,
            surfaceContainerLowest = t.panel,
            surfaceContainerLow = lerp(t.bg, t.panel, 0.5f),
            surfaceContainer = lerp(t.bg, t.panel, 0.35f),
            surfaceContainerHigh = lerp(t.bg, t.fg, 0.06f),
            surfaceContainerHighest = lerp(t.bg, t.fg, 0.10f),
            inverseSurface = t.fg,
            inverseOnSurface = t.bg,
            outline = t.border,
            outlineVariant = lerp(t.bg, t.border, 0.6f),
            error = error,
            onError = readableOn(error, Color.White),
        )
    }
}

/** The scheme is a light one (light Outis theme or light Material You). */
val ColorScheme.isLightScheme: Boolean get() = background.luminance() >= 0.4f

/**
 * Code blocks, diffs and math fallbacks: a shade of the theme background (darker on dark themes,
 * slightly toward the text colour on light ones), so code reads on every theme.
 */
val ColorScheme.codeBg: Color
    get() = if (isLightScheme) lerp(background, onBackground, 0.06f) else lerp(background, Color.Black, 0.25f)

/** Warnings (outside content, held tools, plan changes): the Outis amber, darkened on light themes. */
val ColorScheme.warn: Color
    get() = label(OutisPalette.Warn)

/** Success marks and added diff lines: the Outis green, the darker one on light themes (as [outisColorScheme]). */
val ColorScheme.success: Color get() = label(OutisPalette.Green)

/** The web's `--color-brand-blue`. */
val ColorScheme.brandBlue: Color get() = label(OutisPalette.BrandBlue)

/**
 * The app's theme state. [ThemeRepository] (feature/theme) fills it from the server's `theme` pref
 * and the local cache; [OutisTheme] reads it.
 */
object OutisThemeState {
    val tokens = MutableStateFlow(ThemeTokens.Default)
    /** Material You dynamic colour (Android 12+), off by default (DataStore `dynamic_color`). */
    val dynamicColor = MutableStateFlow(false)
    /** Per-device "Follow system": the theme's light / dark variant tracks the phone's dark mode (off = the server theme as is). */
    val followSystem = MutableStateFlow(false)
    /** The tokens the app draws with now ([tokens], or its system-matched variant); system bars follow these. */
    val applied = MutableStateFlow(ThemeTokens.Default)
    /** The theme look's `font` (`worksans` draws Work Sans + Figtree, the rest Fira Code). */
    val font = MutableStateFlow(dev.outis.app.feature.theme.ThemeCatalog.fontOfRecord(null))
}

/** The app theme. The type faces follow the theme's `font` ([OutisFonts]). */
@Composable
fun OutisTheme(content: @Composable () -> Unit) {
    val context = LocalContext.current
    val repo = remember { ThemeRepository.get(context) }
    LaunchedEffect(repo) { repo.start() }
    val serverTokens by OutisThemeState.tokens.collectAsState()
    val dynamic by OutisThemeState.dynamicColor.collectAsState()
    val follow by OutisThemeState.followSystem.collectAsState()
    val font by OutisThemeState.font.collectAsState()
    val fonts = OutisFonts.of(font)
    val record by repo.record.collectAsState()
    val customs by repo.customs.collectAsState()
    val systemDark = isSystemInDarkTheme()
    val tokens = remember(serverTokens, follow, record, customs, systemDark) {
        if (follow) dev.outis.app.feature.theme.ThemeCatalog.forSystem(record, customs, systemDark) else serverTokens
    }
    val scheme = remember(tokens, dynamic) {
        if (dynamic && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            if (tokens.isLight) dynamicLightColorScheme(context) else dynamicDarkColorScheme(context)
        } else {
            outisColorScheme(tokens)
        }
    }
    val view = LocalView.current
    SideEffect { OutisThemeState.applied.value = tokens }
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            val ctl = WindowCompat.getInsetsController(window, view)
            ctl.isAppearanceLightStatusBars = tokens.isLight
            ctl.isAppearanceLightNavigationBars = tokens.isLight
        }
    }
    androidx.compose.runtime.CompositionLocalProvider(LocalOutisFonts provides fonts) {
        MaterialTheme(colorScheme = scheme, typography = fonts.typography, shapes = OutisMaterialShapes, content = content)
    }
}
