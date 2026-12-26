package dev.outis.app.core.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp


/** Spacing scale (`--space-2` .. `--space-6`, plus `--space-1` / `--space-7`). Use these, never raw dp, for gaps and padding. */
object Space {
    /** 2 dp, `--space-1`: icon-to-text nudges. */
    val xxs = 2.dp
    /** 4 dp, `--space-2`: inside a pill, between a title and its subtitle. */
    val xs = 4.dp
    /** 8 dp, `--space-3`: between pills and buttons in a row, card-to-card gap. */
    val sm = 8.dp
    /** 12 dp, `--space-4`: row padding inside a card, card padding. */
    val md = 12.dp
    /** 16 dp, `--space-5`: the screen gutter (left/right of every screen). */
    val lg = 16.dp
    /** 24 dp, `--space-6`: between sections, around empty states. */
    val xl = 24.dp
    /** 32 dp, `--space-7`: top of onboarding screens. */
    val xxl = 32.dp

    /** The horizontal screen gutter. */
    val gutter = lg
}

/** Corner radii (`--radius-*`): inputs and buttons [md], cards [lg], sheets [xl], pills [pill]. */
object Radius {
    val xs = 2.dp
    val sm = 4.dp
    val md = 8.dp
    val lg = 12.dp
    val xl = 18.dp
    val pill = 999.dp
}

/** Shapes built from [Radius]. */
object OutisShapes {
    val badge = RoundedCornerShape(Radius.sm)
    val control = RoundedCornerShape(Radius.md)
    val card = RoundedCornerShape(Radius.lg)
    val sheet = RoundedCornerShape(topStart = Radius.xl, topEnd = Radius.xl)
    val dialog = RoundedCornerShape(Radius.lg)
    val pill = RoundedCornerShape(Radius.pill)
    /** The icon tile in a card header (the web dashboard's tinted square). */
    val tile = RoundedCornerShape(6.dp)
}

/** `--border-width`: every card, input, button and divider line. */
object Borders {
    val width = 1.dp
    /** The selected/focused outline (inputs, the selected segment). */
    val focused = 1.5.dp
}

/** Sizes shared by the components. */
object Dimens {
    /** Buttons and single-line inputs (web: ~36-40 px). */
    val control = 40.dp
    /** A compact button / pill height. */
    val controlSmall = 32.dp
    /** Touch target for icon buttons. */
    val touch = 44.dp
    val icon = 20.dp
    val iconSmall = 16.dp
    /** The tinted icon square in a card header. */
    val tile = 28.dp
    /** One-line list row minimum height. */
    val row = 48.dp
}


/** `--card` / `--panel`: card, sheet-row and bar surfaces (#111 on the default dark theme, white on light). */
val ColorScheme.card: Color get() = surfaceVariant

/** `--border`: card, input and button outlines. */
val ColorScheme.border: Color get() = outline

/** Lines inside a card (row dividers): the border a little softer. */
val ColorScheme.divider: Color get() = lerp(outline, surfaceVariant, 0.35f)

/** `--color-muted`: secondary text, meta, placeholders (>= 4.5:1 on bg and card). */
val ColorScheme.muted: Color get() = onSurfaceVariant

/** The accent (`--red`). */
val ColorScheme.accent: Color get() = primary

/** A faint accent wash: selected rows and segments, the active nav item (web: `color-mix(--red 14%, --panel)`). */
val ColorScheme.accentTint: Color get() = lerp(surfaceVariant, primary, 0.14f)

/** A stronger accent wash: primary buttons, the send button (web: red 25% over the panel). */
val ColorScheme.accentFill: Color get() = lerp(surfaceVariant, primary, 0.25f)

/** The outline of an accent-filled control. */
val ColorScheme.accentBorder: Color get() = lerp(outline, primary, 0.55f)

/** A neutral raised fill (the round close button, unchecked switch track, hover). */
val ColorScheme.raised: Color get() = lerp(surfaceVariant, onSurface, 0.10f)

/** Error wash and outline for danger buttons / error banners. */
val ColorScheme.dangerTint: Color get() = lerp(surfaceVariant, error, 0.14f)
val ColorScheme.dangerBorder: Color get() = lerp(outline, error, 0.6f)


private fun face(family: FontFamily, size: Int, line: Int, weight: FontWeight = FontWeight.Normal, spacing: Double = 0.0) = TextStyle(
    fontFamily = family,
    fontWeight = weight,
    fontSize = size.sp,
    lineHeight = line.sp,
    letterSpacing = spacing.em,
)

private fun fira(size: Int, line: Int, weight: FontWeight = FontWeight.Normal, spacing: Double = 0.0) = face(FiraCode, size, line, weight, spacing)

/**
 * The type of one look: [body] for text and labels, [heading] at [headingWeight] for display, headline,
 * titleLarge and screen titles. Read through [OutisText] and `MaterialTheme.typography`.
 */
class OutisFonts private constructor(val body: FontFamily, val heading: FontFamily, val headingWeight: FontWeight) {
    private fun b(size: Int, line: Int, weight: FontWeight = FontWeight.Normal, spacing: Double = 0.0) = face(body, size, line, weight, spacing)
    private fun h(size: Int, line: Int) = face(heading, size, line, headingWeight)

    /** Material typography at the web's sizes. */
    val typography = Typography(
        displayLarge = h(40, 48),
        displayMedium = h(34, 42),
        displaySmall = h(28, 36),
        headlineLarge = h(26, 34),
        headlineMedium = h(22, 30),
        headlineSmall = h(20, 28),
        titleLarge = h(18, 26),
        titleMedium = b(15, 22, FontWeight.SemiBold),
        titleSmall = b(14, 20, FontWeight.SemiBold),
        bodyLarge = b(15, 22),
        bodyMedium = b(14, 20),
        bodySmall = b(12, 17),
        labelLarge = b(14, 20, FontWeight.SemiBold),
        labelMedium = b(12, 16, FontWeight.SemiBold),
        labelSmall = b(11, 15),
    )
    internal val section = b(12, 16, FontWeight.SemiBold, spacing = 0.08)
    internal val screenTitle = h(18, 24)
    internal val meta = b(12, 16)
    internal val badge = b(11, 14, FontWeight.SemiBold)

    companion object {
        /** Fira Code throughout (`mono`, the Original theme). */
        val Mono = OutisFonts(FiraCode, FiraCode, FontWeight.SemiBold)
        /** Work Sans + Figtree ExtraBold (`worksans`, Real Beef). */
        val WorkSansFigtree = OutisFonts(WorkSans, Figtree, FontWeight.ExtraBold)

        /** The faces for a look's `font` name. */
        fun of(font: String?): OutisFonts = if (font == "worksans") WorkSansFigtree else Mono
    }
}

/** The faces [OutisTheme] provides (Fira Code outside it: previews, tests). */
val LocalOutisFonts = staticCompositionLocalOf { OutisFonts.Mono }

/** Text styles that are not Material roles; they follow the theme's faces. */
object OutisText {
    /** Section headers: uppercase, tracked, semibold, muted (the web's "DASHBOARD", "TODAY" labels). */
    val section: TextStyle @Composable @ReadOnlyComposable get() = LocalOutisFonts.current.section
    /** Screen and sheet titles (the web's panel titles, in the heading face). */
    val screenTitle: TextStyle @Composable @ReadOnlyComposable get() = LocalOutisFonts.current.screenTitle
    /** Meta beside a row: counts, times. */
    val meta: TextStyle @Composable @ReadOnlyComposable get() = LocalOutisFonts.current.meta
    /** Badges and count pills. */
    val badge: TextStyle @Composable @ReadOnlyComposable get() = LocalOutisFonts.current.badge
    /** Code: blocks, inline code, diffs and logs (the web's --text-md), Fira Code in every theme. */
    val code = fira(13, 19)
}

/** Material shapes from [Radius]: dialogs and menus pick these up. */
val OutisMaterialShapes = Shapes(
    extraSmall = RoundedCornerShape(Radius.sm),
    small = RoundedCornerShape(Radius.md),
    medium = RoundedCornerShape(Radius.lg),
    large = RoundedCornerShape(Radius.xl),
    extraLarge = RoundedCornerShape(Radius.xl),
)
