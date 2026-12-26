package dev.outis.app.core.ui.components

import androidx.compose.ui.text.TextStyle
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.muted

/**
 * A section label over a group: uppercase, tracked, muted (the web's "DASHBOARD", "TODAY", "GOALS").
 * Put a [CardGroup] / [OutisCard] or [cardItems] under it.
 *
 * @param count shown after the title in the accent colour.
 * @param action trailing content: a [GhostButton] ("Edit"), an [OutisIconButton] (add).
 * @param gutter left/right padding; the screen gutter by default, 0 inside a padded column.
 */
@Composable
fun SectionHeader(
    title: String,
    modifier: Modifier = Modifier,
    count: Int? = null,
    action: (@Composable RowScope.() -> Unit)? = null,
    gutter: androidx.compose.ui.unit.Dp = Space.gutter,
) {
    Row(
        modifier.fillMaxWidth().heightIn(min = 36.dp)
            .padding(start = gutter + Space.xs, end = gutter, top = Space.lg, bottom = Space.xs + Space.xxs)
            .semantics { heading() },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(title.uppercase(), style = OutisText.section, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (count != null) {
            Spacer(Modifier.width(Space.sm))
            Text(count.toString(), style = OutisText.section, color = MaterialTheme.colorScheme.accent)
        }
        Spacer(Modifier.weight(1f))
        if (action != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs), content = action)
    }
}

/**
 * A [SectionHeader] that folds its group: tap the row to toggle; the chevron turns.
 * The caller keeps [expanded] (rememberSaveable) and shows the group only when it is true.
 */
@Composable
fun CollapsibleSectionHeader(
    title: String,
    expanded: Boolean,
    onToggle: () -> Unit,
    modifier: Modifier = Modifier,
    count: Int? = null,
    action: (@Composable RowScope.() -> Unit)? = null,
    gutter: androidx.compose.ui.unit.Dp = Space.gutter,
) {
    Row(
        modifier.fillMaxWidth().clickable(onClickLabel = if (expanded) "Collapse" else "Expand", onClick = onToggle)
            .heightIn(min = 40.dp)
            .padding(start = gutter, end = gutter, top = Space.md, bottom = Space.xs)
            .semantics { heading() },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            OutisIcons.ChevronDown,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.muted,
            modifier = Modifier.size(Dimens.iconSmall).rotate(if (expanded) 0f else -90f),
        )
        Spacer(Modifier.width(Space.xs))
        Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically) {
            Text(title.uppercase(), Modifier.weight(1f, fill = false), style = OutisText.section, color = MaterialTheme.colorScheme.muted,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (count != null) {
                Spacer(Modifier.width(Space.sm))
                Text(count.toString(), style = OutisText.section, color = MaterialTheme.colorScheme.accent)
            }
        }
        if (action != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs), content = action)
    }
}

/**
 * An inline fold inside a card ("3 done"): a turning chevron and the label; tap toggles.
 * [CollapsibleSectionHeader] is the section-level form.
 */
@Composable
fun FoldLine(
    text: String,
    expanded: Boolean,
    onToggle: () -> Unit,
    modifier: Modifier = Modifier,
    color: Color = MaterialTheme.colorScheme.primary,
    style: TextStyle = MaterialTheme.typography.bodySmall,
    maxLines: Int = Int.MAX_VALUE,
    fill: Boolean = true,
) {
    Row(
        modifier.then(if (fill) Modifier.fillMaxWidth() else Modifier)
            .clickable(onClickLabel = if (expanded) "Collapse" else "Expand", onClick = onToggle).padding(vertical = Space.xs),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        FoldChevron(expanded, color)
        Spacer(Modifier.width(Space.xs))
        Text(text, style = style, color = color, maxLines = maxLines, overflow = TextOverflow.Ellipsis)
    }
}

/** The turning chevron of a fold (down open, right closed), for custom fold headers. */
@Composable
fun FoldChevron(expanded: Boolean, tint: Color = MaterialTheme.colorScheme.muted) {
    Icon(OutisIcons.ChevronDown, contentDescription = null, tint = tint, modifier = Modifier.size(Dimens.iconSmall).rotate(if (expanded) 0f else -90f))
}

/**
 * The screen top bar: back button, an optional accent icon and the title (accent coloured, as the
 * web's panel titles), optional subtitle, trailing [actions], and a border line underneath.
 * It pads for the status bar itself ([windowInsets]); inside a Scaffold `topBar` that is all it needs.
 *
 * @param onBack shows the "Back" button (content description "Back", which tests and TalkBack use).
 * @param accentTitle false for a plain-text title (chat titles, item names).
 * @param leading control before the title (e.g. the button of a drawer that opens from the left).
 */
@Composable
fun OutisTopBar(
    title: String,
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)? = null,
    icon: ImageVector? = null,
    subtitle: String? = null,
    accentTitle: Boolean = true,
    windowInsets: WindowInsets = WindowInsets.statusBars,
    divider: Boolean = true,
    leading: (@Composable () -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    val c = MaterialTheme.colorScheme
    Column(modifier.fillMaxWidth().background(c.background).windowInsetsPadding(windowInsets)) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(start = if (onBack != null || leading != null) Space.xs else Space.gutter, end = Space.xs),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (onBack != null) {
                OutisIconButton(OutisIcons.Back, contentDescription = "Back", onClick = onBack)
                Spacer(Modifier.width(Space.xs))
            }
            if (leading != null) {
                leading()
                Spacer(Modifier.width(Space.xs))
            }
            if (icon != null) {
                Icon(icon, contentDescription = null, tint = c.accent, modifier = Modifier.size(Dimens.icon))
                Spacer(Modifier.width(Space.sm))
            }
            Column(Modifier.weight(1f)) {
                Text(
                    title,
                    style = OutisText.screenTitle,
                    color = if (accentTitle) c.accent else c.onSurface,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.semantics { heading() },
                )
                if (!subtitle.isNullOrBlank()) {
                    Text(subtitle, style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically, content = actions)
        }
        if (divider) OutisDivider()
    }
}

/**
 * A bar of controls under the top bar: search field, filter pills, view toggles (the web's
 * `Search | Calendar | Today | More` row). Scrolls horizontally when [scroll] is true; draws the
 * border line underneath like the web's panel toolbars.
 */
@Composable
fun Toolbar(
    modifier: Modifier = Modifier,
    scroll: Boolean = false,
    divider: Boolean = true,
    background: Color = MaterialTheme.colorScheme.background,
    content: @Composable RowScope.() -> Unit,
) {
    Column(modifier.fillMaxWidth().background(background)) {
        Row(
            Modifier.fillMaxWidth()
                .then(if (scroll) Modifier.horizontalScroll(rememberScrollState()) else Modifier)
                .padding(horizontal = Space.md, vertical = Space.sm),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(Space.sm),
            content = content,
        )
        if (divider) OutisDivider()
    }
}
