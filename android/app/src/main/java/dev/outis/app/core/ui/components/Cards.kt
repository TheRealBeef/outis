package dev.outis.app.core.ui.components

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Radius
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentFill
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted


/**
 * A bordered card.
 *
 * ```
 * OutisCard(title = "Today", icon = OutisIcons.Today, count = 6, onClick = { open() }) {
 *     ListRow("Buy milk", subtitle = "Inbox", divider = true)
 *     ListRow("Call Anna")
 * }
 * ```
 *
 * @param title optional header row (see [CardHeader]); a divider separates it from [content].
 * @param icon header icon, drawn in the tinted [IconTile].
 * @param count header count, accent coloured on the right (the web dashboard's "6").
 * @param headerAction trailing header content (an icon button, a "Check now" [GhostButton]).
 * @param onClick / [onLongClick] make the whole card clickable (long-press gets the haptic tick).
 * @param selected draws the accent outline and wash (a picked item in a grid).
 * @param contentPadding padding around [content]; rows ([ListRow]) bring their own, so pass 0 dp for a list card.
 */
@Composable
fun OutisCard(
    modifier: Modifier = Modifier,
    title: String? = null,
    icon: ImageVector? = null,
    count: Int? = null,
    headerAction: (@Composable RowScope.() -> Unit)? = null,
    onClick: (() -> Unit)? = null,
    onLongClick: (() -> Unit)? = null,
    selected: Boolean = false,
    contentPadding: PaddingValues = PaddingValues(Space.md),
    content: @Composable ColumnScope.() -> Unit,
) {
    val c = MaterialTheme.colorScheme
    Column(
        modifier
            .fillMaxWidth()
            .clip(OutisShapes.card)
            .background(if (selected) c.accentTint else c.card)
            .border(Borders.width, if (selected) c.accent else c.border, OutisShapes.card)
            .clickOrLongPress(onClick, onLongClick),
    ) {
        if (title != null) {
            CardHeader(title = title, icon = icon, count = count, action = headerAction)
            HorizontalDivider(thickness = Borders.width, color = c.divider)
        }
        Column(Modifier.fillMaxWidth().padding(contentPadding), content = content)
    }
}

/**
 * A card's header row: [IconTile], a semibold title, an accent [count] and trailing [action].
 * Used by [OutisCard]; use it alone at the top of a custom card.
 */
@Composable
fun CardHeader(
    title: String,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    subtitle: String? = null,
    count: Int? = null,
    action: (@Composable RowScope.() -> Unit)? = null,
) {
    Row(
        modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm + Space.xxs),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            IconTile(icon)
            Spacer(Modifier.width(Space.sm + Space.xxs))
        }
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (!subtitle.isNullOrBlank()) {
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
        if (count != null) {
            Text(count.toString(), style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurface)
        }
        if (action != null) {
            Spacer(Modifier.width(Space.xs))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs), content = action)
        }
    }
}

/** The web dashboard's icon square: the accent icon on a faint accent wash. */
@Composable
fun IconTile(icon: ImageVector, modifier: Modifier = Modifier, tint: Color = MaterialTheme.colorScheme.accent, size: Dp = Dimens.tile) {
    Box(
        modifier.size(size).clip(OutisShapes.tile).background(MaterialTheme.colorScheme.accentFill.copy(alpha = 0.55f)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(size * 0.62f))
    }
}

/**
 * A [SectionHeader] over an [OutisCard] holding rows: the grouped-settings / grouped-list pattern.
 * The card has no inner padding, so [ListRow]s (with `divider = true` on all but the last) fill it.
 *
 * ```
 * CardGroup("This device") {
 *     ListRow("App", subtitle = "Server URLs, lock", icon = SettingsIcons.Phone, chevron = true, divider = true, onClick = ...)
 *     ListRow("Account", chevron = true, onClick = ...)
 * }
 * ```
 */
@Composable
fun CardGroup(
    title: String?,
    modifier: Modifier = Modifier,
    count: Int? = null,
    action: (@Composable RowScope.() -> Unit)? = null,
    footer: String? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(modifier.fillMaxWidth()) {
        if (title != null) SectionHeader(title, count = count, action = action)
        else Spacer(Modifier.padding(top = Space.sm))
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp), content = content)
        if (footer != null) {
            Text(
                footer,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted,
                modifier = Modifier.padding(start = Space.gutter + Space.xs, end = Space.gutter, top = Space.xs + Space.xxs),
            )
        }
    }
}

/** A horizontal line in the divider colour: between rows inside a card ([inset] = left indent). */
@Composable
fun OutisDivider(modifier: Modifier = Modifier, inset: Dp = 0.dp) {
    HorizontalDivider(modifier.padding(start = inset), thickness = Borders.width, color = MaterialTheme.colorScheme.divider)
}

/* ------------------------------------------------------- lazy card groups --- A long list in one card (more
   than ~20 rows) must stay lazy: each item draws its own slice of the card. */

/** Where an item sits in a lazily drawn card. */
enum class CardSegment { Only, First, Middle, Last;
    companion object {
        fun of(index: Int, size: Int): CardSegment = when {
            size <= 1 -> Only
            index == 0 -> First
            index == size - 1 -> Last
            else -> Middle
        }
    }
}

/**
 * Draws one slice of a bordered card: the card surface, the side lines, the rounded top on the
 * first slice and the rounded bottom on the last (over the row's own content). Every slice after the first draws its top line,
 * which is the divider between rows. Apply it before padding; the gutter goes outside.
 */
fun Modifier.cardSegment(segment: CardSegment): Modifier = composed {
    val c = MaterialTheme.colorScheme
    val surface = c.card
    val line = c.border
    val divider = c.divider
    val top = if (segment == CardSegment.First || segment == CardSegment.Only) Radius.lg else 0.dp
    val bottom = if (segment == CardSegment.Last || segment == CardSegment.Only) Radius.lg else 0.dp
    val shape = RoundedCornerShape(topStart = top, topEnd = top, bottomStart = bottom, bottomEnd = bottom)
    this
        .drawWithContent {
            val s = Borders.width.toPx()
            val h = s / 2
            val rt = top.toPx()
            val rb = bottom.toPx()
            val fill = RoundRect(
                Rect(0f, 0f, size.width, size.height),
                topLeft = CornerRadius(rt), topRight = CornerRadius(rt),
                bottomLeft = CornerRadius(rb), bottomRight = CornerRadius(rb),
            )
            drawPath(Path().apply { addRoundRect(fill) }, surface)
            drawContent()
            val closed = segment == CardSegment.Last || segment == CardSegment.Only
            val outline = Path().apply {
                if (closed) {
                    addRoundRect(
                        RoundRect(
                            Rect(h, h, size.width - h, size.height - h),
                            topLeft = CornerRadius((rt - h).coerceAtLeast(0f)), topRight = CornerRadius((rt - h).coerceAtLeast(0f)),
                            bottomLeft = CornerRadius((rb - h).coerceAtLeast(0f)), bottomRight = CornerRadius((rb - h).coerceAtLeast(0f)),
                        ),
                    )
                } else {
                    val r = (rt - h).coerceAtLeast(0f)
                    moveTo(h, size.height)
                    lineTo(h, h + r)
                    if (r > 0f) arcTo(Rect(h, h, h + 2 * r, h + 2 * r), 180f, 90f, false)
                    lineTo(size.width - h - r, h)
                    if (r > 0f) arcTo(Rect(size.width - h - 2 * r, h, size.width - h, h + 2 * r), 270f, 90f, false)
                    lineTo(size.width - h, size.height)
                }
            }
            drawPath(outline, line, style = Stroke(width = s))
            if (segment == CardSegment.Middle || segment == CardSegment.Last) {
                drawLine(divider, Offset(s, h), Offset(size.width - s, h), strokeWidth = s)
                drawLine(line, Offset(h, 0f), Offset(h, s), strokeWidth = s)
                drawLine(line, Offset(size.width - h, 0f), Offset(size.width - h, s), strokeWidth = s)
            }
        }
        .clip(shape)
}

/**
 * Lazy rows drawn as one bordered card ([cardSegment]), inset by the screen gutter.
 *
 * ```
 * LazyColumn {
 *     item { SectionHeader("Chats", count = chats.size) }
 *     cardItems(chats, key = { it.id }) { chat -> ListRow(chat.name, subtitle = chat.model, onClick = { open(chat) }) }
 * }
 * ```
 */
fun <T> LazyListScope.cardItems(
    items: List<T>,
    key: ((T) -> Any)? = null,
    contentType: (T) -> Any? = { null },
    gutter: androidx.compose.ui.unit.Dp = Space.gutter,
    itemContent: @Composable (T) -> Unit,
) {
    itemsIndexed(
        items,
        key = key?.let { k -> { _: Int, item: T -> k(item) } },
        contentType = { _, item -> contentType(item) },
    ) { i, item ->
        Box(Modifier.padding(horizontal = gutter).cardSegment(CardSegment.of(i, items.size))) { itemContent(item) }
    }
}

/** Click and/or long-press with the long-press haptic; nothing when both are null. */
@OptIn(ExperimentalFoundationApi::class)
internal fun Modifier.clickOrLongPress(onClick: (() -> Unit)?, onLongClick: (() -> Unit)?, enabled: Boolean = true): Modifier =
    if (onClick == null && onLongClick == null) this
    else composed {
        val haptic = LocalHapticFeedback.current
        combinedClickable(
            enabled = enabled,
            onClick = onClick ?: {},
            onLongClick = onLongClick?.let { lc -> { haptic.performHapticFeedback(HapticFeedbackType.LongPress); lc() } },
        )
    }
