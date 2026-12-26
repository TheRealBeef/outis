package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.raised

/**
 * One list row: leading icon, title, subtitle, trailing meta / content, optional chevron and divider.
 * Clickable and long-pressable (long-press gets the haptic; use it for the row's action sheet).
 * Put rows in an [OutisCard] / [CardGroup] (dividers between them) or in [cardItems] for a lazy list.
 *
 * @param icon a monochrome line icon ([dev.outis.app.core.ui.OutisIcons]); [iconTint] defaults to the accent
 *   in a nav list, pass `colorScheme.muted` for a quieter one.
 * @param leading custom leading content instead of [icon] (a checkbox, an avatar, a status dot).
 * @param meta short trailing text (a time, a count) in the muted meta style.
 * @param trailing custom trailing content (a switch, a [Badge], an icon button), after [meta].
 * @param chevron the drill-down arrow.
 * @param selected the accent wash and accent title (current item in a two-pane list).
 * @param danger the title in the error colour (Sign out, Delete rows).
 * @param divider a line under the row, inset to the text when there is an icon.
 * @param subtitleLines max lines of the subtitle.
 * @param struck the title muted and struck through (a Won't do task).
 */
@Composable
fun ListRow(
    title: String,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    icon: ImageVector? = null,
    iconTint: Color = Color.Unspecified,
    leading: (@Composable () -> Unit)? = null,
    meta: String? = null,
    trailing: (@Composable RowScope.() -> Unit)? = null,
    chevron: Boolean = false,
    selected: Boolean = false,
    danger: Boolean = false,
    enabled: Boolean = true,
    divider: Boolean = false,
    subtitleLines: Int = 2,
    onClick: (() -> Unit)? = null,
    onLongClick: (() -> Unit)? = null,
    struck: Boolean = false,
) {
    val c = MaterialTheme.colorScheme
    val titleColor = when {
        !enabled || struck -> c.muted
        danger -> c.error
        selected -> c.accent
        else -> c.onSurface
    }
    Column(modifier.fillMaxWidth()) {
        Row(
            Modifier
                .fillMaxWidth()
                .then(if (selected) Modifier.background(c.accentTint) else Modifier)
                .clickOrLongPress(onClick, onLongClick, enabled)
                .heightIn(min = Dimens.row)
                .padding(horizontal = Space.md, vertical = Space.sm + Space.xxs),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            when {
                leading != null -> { leading(); Spacer(Modifier.width(Space.md)) }
                icon != null -> {
                    val tint = when {
                        danger -> c.error
                        iconTint != Color.Unspecified -> iconTint
                        else -> c.accent
                    }
                    Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(Dimens.icon))
                    Spacer(Modifier.width(Space.md))
                }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                Text(title, style = MaterialTheme.typography.bodyLarge, color = titleColor, maxLines = 2, overflow = TextOverflow.Ellipsis,
                    textDecoration = if (struck) androidx.compose.ui.text.style.TextDecoration.LineThrough else null)
                if (!subtitle.isNullOrBlank()) {
                    Text(subtitle, style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = subtitleLines, overflow = TextOverflow.Ellipsis)
                }
            }
            if (!meta.isNullOrBlank()) {
                Spacer(Modifier.width(Space.sm))
                Text(meta, style = OutisText.meta, color = c.muted, maxLines = 1)
            }
            if (trailing != null) {
                Spacer(Modifier.width(Space.sm))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs), content = trailing)
            }
            if (chevron) {
                Spacer(Modifier.width(Space.xs))
                Icon(OutisIcons.ChevronRight, contentDescription = null, tint = c.muted, modifier = Modifier.size(Dimens.iconSmall + Space.xxs))
            }
        }
        if (divider) OutisDivider(inset = if (icon != null || leading != null) Space.md + Dimens.icon + Space.md else 0.dp)
    }
}

/** The web's switch: accent track when on, a dark thumb; a raised dark track when off. */
@Composable
fun OutisSwitch(checked: Boolean, onCheckedChange: ((Boolean) -> Unit)?, modifier: Modifier = Modifier, enabled: Boolean = true) {
    val c = MaterialTheme.colorScheme
    Switch(
        checked = checked,
        onCheckedChange = onCheckedChange,
        modifier = modifier,
        enabled = enabled,
        colors = SwitchDefaults.colors(
            checkedThumbColor = c.card,
            checkedTrackColor = c.primary,
            checkedBorderColor = c.primary,
            uncheckedThumbColor = c.muted,
            uncheckedTrackColor = c.raised,
            uncheckedBorderColor = c.border,
        ),
    )
}

/** A row with a switch: tap anywhere to toggle (one toggleable node for TalkBack). */
@Composable
fun SwitchRow(
    title: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    divider: Boolean = false,
) {
    ListRow(
        title = title,
        subtitle = subtitle,
        icon = icon,
        enabled = enabled,
        divider = divider,
        subtitleLines = 4,
        modifier = modifier.toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = onCheckedChange),
        trailing = { OutisSwitch(checked = checked, onCheckedChange = null, enabled = enabled) },
    )
}

/** A row with a radio button (one choice of a group). */
@Composable
fun RadioRow(
    title: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    enabled: Boolean = true,
    divider: Boolean = false,
) {
    val c = MaterialTheme.colorScheme
    ListRow(
        title = title,
        subtitle = subtitle,
        enabled = enabled,
        divider = divider,
        subtitleLines = 4,
        modifier = modifier.selectable(selected = selected, enabled = enabled, role = Role.RadioButton, onClick = onClick),
        leading = {
            RadioButton(
                selected = selected, onClick = null, enabled = enabled,
                colors = RadioButtonDefaults.colors(selectedColor = c.primary, unselectedColor = c.border),
            )
        },
    )
}

/** A row with a checkbox. */
@Composable
fun CheckRow(
    title: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    enabled: Boolean = true,
    divider: Boolean = false,
) {
    val c = MaterialTheme.colorScheme
    ListRow(
        title = title,
        subtitle = subtitle,
        enabled = enabled,
        divider = divider,
        modifier = modifier.toggleable(value = checked, enabled = enabled, role = Role.Checkbox, onValueChange = onCheckedChange),
        leading = {
            Checkbox(
                checked = checked, onCheckedChange = null, enabled = enabled,
                colors = CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.card),
            )
        },
    )
}
