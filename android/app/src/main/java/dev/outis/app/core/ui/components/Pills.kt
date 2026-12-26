package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import dev.outis.app.core.ui.minTouch
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.accentFill
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.raised
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn

/** What a [Pill] does. */
enum class PillVariant {
    /** One of a set of filters (All / Default / tag): selected = accent wash + accent outline. Semantics: selectable. */
    Filter,
    /** An on/off option (Plan, Thinking): same look, toggleable semantics. */
    Toggle,
    /** A value the user put in (an attachment, a recipient, a tag): shows a remove cross when [Pill]'s onRemove is set. */
    Input,
    /** "Add a ..." placeholder pill: dashed outline, muted text (the web's "@ entity" pill). */
    Add,
}

/**
 * The web's pill: fully rounded, 1 dp outline, Fira Code label, optional leading icon and count.
 *
 * ```
 * PillRow { filters.forEach { f -> Pill(f.label, selected = f == current, count = f.count, onClick = { current = f }) } }
 * Pill("Plan", variant = PillVariant.Toggle, selected = plan, onClick = { plan = !plan })
 * Pill("report.pdf", variant = PillVariant.Input, icon = FileIcon, onRemove = { remove() })
 * ```
 *
 * @param onRemove Input pills: shows a cross with content description "Remove <text>".
 * @param leading Replaces [icon] with custom content (an image thumbnail on an upload chip).
 * @param trailing Small controls after the label, before the remove cross (an upload chip's size / trust toggles).
 * @param tint A theme colour for a multi-state pill (the composer's Plan: muted / accent / success): the label
 *   takes it, and when [selected] the fill and outline are washed with it instead of the accent.
 */
@Composable
fun Pill(
    text: String,
    modifier: Modifier = Modifier,
    selected: Boolean = false,
    onClick: (() -> Unit)? = null,
    variant: PillVariant = PillVariant.Filter,
    icon: ImageVector? = null,
    count: Int? = null,
    enabled: Boolean = true,
    onRemove: (() -> Unit)? = null,
    leading: (@Composable () -> Unit)? = null,
    trailing: (@Composable RowScope.() -> Unit)? = null,
    tint: Color? = null,
) {
    val c = MaterialTheme.colorScheme
    val fill = if (!selected) Color.Transparent else tint?.let { androidx.compose.ui.graphics.lerp(c.surfaceVariant, it, 0.25f) } ?: c.accentFill
    val line = if (!selected) c.border else tint?.let { androidx.compose.ui.graphics.lerp(c.outline, it, 0.55f) } ?: c.accentBorder
    val fg = when {
        !enabled -> c.muted.copy(alpha = 0.6f)
        tint != null -> tint
        variant == PillVariant.Add -> c.muted
        else -> c.onSurface
    }
    val interaction = when {
        onClick == null -> Modifier
        variant == PillVariant.Filter -> Modifier.selectable(selected = selected, enabled = enabled, role = Role.Tab, onClick = onClick)
        variant == PillVariant.Toggle -> Modifier.toggleable(value = selected, enabled = enabled, role = Role.Switch) { onClick() }
        else -> Modifier.clickable(enabled = enabled, role = Role.Button, onClick = onClick)
    }
    val outline = if (variant == PillVariant.Add) {
        Modifier.drawBehind {
            val s = Borders.width.toPx()
            drawRoundRect(
                line,
                topLeft = androidx.compose.ui.geometry.Offset(s / 2, s / 2),
                size = androidx.compose.ui.geometry.Size(size.width - s, size.height - s),
                cornerRadius = CornerRadius(size.height / 2),
                style = Stroke(width = s, pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))),
            )
        }
    } else {
        Modifier.border(Borders.width, line, OutisShapes.pill)
    }
    Row(
        modifier
            .heightIn(min = Dimens.controlSmall)
            .clip(OutisShapes.pill)
            .background(fill)
            .then(outline)
            .then(interaction)
            .padding(start = if (leading != null) Space.xxs else if (icon != null) Space.sm + Space.xxs else Space.md, end = if (onRemove != null) Space.xs else Space.md),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (leading != null) {
            leading()
            Spacer(Modifier.width(Space.xs + Space.xxs))
        } else if (icon != null) {
            Icon(icon, contentDescription = null, tint = if (selected) c.primary else fg, modifier = Modifier.size(Dimens.iconSmall))
            Spacer(Modifier.width(Space.xs + Space.xxs))
        }
        Text(text, style = MaterialTheme.typography.bodySmall, color = fg, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (trailing != null) {
            Spacer(Modifier.width(Space.xs))
            trailing()
        }
        if (count != null) {
            Spacer(Modifier.width(Space.xs + Space.xxs))
            CountBadge(count, accent = selected)
        }
        if (onRemove != null) {
            Spacer(Modifier.width(Space.xxs))
            Box(
                Modifier.clickable(role = Role.Button, onClick = onRemove).minTouch().size(28.dp).clip(OutisShapes.pill)
                    .semantics { contentDescription = "Remove $text" },
                contentAlignment = Alignment.Center,
            ) { Icon(OutisIcons.Cross, contentDescription = null, tint = c.muted, modifier = Modifier.size(14.dp)) }
        }
    }
}

/**
 * A horizontally scrolling row of [Pill]s with the screen gutter (filters under a toolbar). An edge that has
 * more pills beyond it fades out, so a pill cut by the screen edge reads as "scroll for more".
 */
@Composable
fun PillRow(modifier: Modifier = Modifier, contentPadding: PaddingValues = PaddingValues(horizontal = Space.gutter, vertical = Space.xs), content: @Composable RowScope.() -> Unit) {
    val scroll = rememberScrollState()
    Row(
        modifier.fillMaxWidth().scrollEdgeFade(scroll).horizontalScroll(scroll).padding(contentPadding),
        horizontalArrangement = Arrangement.spacedBy(Space.sm),
        verticalAlignment = Alignment.CenterVertically,
        content = content,
    )
}

/** Fades the left / right [Space.xl] of a horizontally scrolled viewport while there is more content past that edge. */
fun Modifier.scrollEdgeFade(scroll: ScrollState): Modifier =
    graphicsLayer(compositingStrategy = CompositingStrategy.Offscreen).drawWithContent {
        drawContent()
        val w = Space.xl.toPx().coerceAtMost(size.width / 2)
        if (scroll.canScrollForward) {
            drawRect(
                Brush.horizontalGradient(listOf(Color.Black, Color.Transparent), startX = size.width - w, endX = size.width),
                topLeft = Offset(size.width - w, 0f), size = Size(w, size.height), blendMode = BlendMode.DstIn,
            )
        }
        if (scroll.canScrollBackward) {
            drawRect(
                Brush.horizontalGradient(listOf(Color.Transparent, Color.Black), startX = 0f, endX = w),
                size = Size(w, size.height), blendMode = BlendMode.DstIn,
            )
        }
    }

/** Colour of a [Badge]. */
enum class BadgeTone { Neutral, Accent, Success, Warn, Error }

/**
 * A small status label on a 4 dp radius (the web's "Up · 13 ms", "OpenAI-compatible", "Main" tags):
 * the tone's colour as text on a faint wash of it.
 */
@Composable
fun Badge(text: String, modifier: Modifier = Modifier, tone: BadgeTone = BadgeTone.Accent, icon: ImageVector? = null) {
    val c = MaterialTheme.colorScheme
    val fg = when (tone) {
        BadgeTone.Neutral -> c.muted
        BadgeTone.Accent -> c.primary
        BadgeTone.Success -> c.success
        BadgeTone.Warn -> c.warn
        BadgeTone.Error -> c.error
    }
    val bg = if (tone == BadgeTone.Neutral) c.raised else fg.copy(alpha = 0.16f)
    Row(
        modifier.clip(OutisShapes.badge).background(bg).padding(horizontal = Space.sm - Space.xxs, vertical = Space.xxs),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = null, tint = fg, modifier = Modifier.size(12.dp))
            Spacer(Modifier.width(Space.xs))
        }
        Text(text, style = OutisText.badge, color = fg, maxLines = 1)
    }
}

/**
 * A count in a small rounded pill (the web's "Today 6", "Default 2"). [accent] for unread / needs-you
 * counts; neutral otherwise. Shows "99+" above 99. Nothing for a negative count.
 */
@Composable
fun CountBadge(count: Int, modifier: Modifier = Modifier, accent: Boolean = false) {
    if (count < 0) return
    val c = MaterialTheme.colorScheme
    Box(
        modifier.defaultMinSize(minWidth = 20.dp, minHeight = 18.dp).clip(OutisShapes.pill)
            .background(if (accent) c.primary else c.raised)
            .padding(horizontal = Space.xs + Space.xxs),
        contentAlignment = Alignment.Center,
    ) {
        Text(if (count > 99) "99+" else count.toString(), style = OutisText.badge, color = if (accent) c.onPrimary else c.onSurface)
    }
}
