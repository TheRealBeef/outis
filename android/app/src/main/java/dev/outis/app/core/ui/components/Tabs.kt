package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.accentFill
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.muted

/** One option of [SegmentedTabs] / [UnderlineTabs]. An icon-only segment (empty [label]) needs [description]. */
data class TabItem(val label: String, val icon: ImageVector? = null, val count: Int? = null, val description: String? = null)

/**
 * A segmented control: options side by side in one bordered box, the picked one on the accent wash
 * (the web's text / checklist toggle, Day / Week / Month). Equal widths when [fill]; for 2-4 short options.
 * Each segment is `selectable` with Role.Tab, so tests and TalkBack see the selection.
 */
@Composable
fun SegmentedTabs(
    items: List<TabItem>,
    selected: Int,
    onSelect: (Int) -> Unit,
    modifier: Modifier = Modifier,
    fill: Boolean = true,
) {
    val c = MaterialTheme.colorScheme
    Row(
        modifier
            .then(if (fill) Modifier.fillMaxWidth() else Modifier)
            .height(IntrinsicSize.Min)
            .clip(OutisShapes.control)
            .border(Borders.width, c.border, OutisShapes.control)
            .padding(Space.xxs + 1.dp)
            .selectableGroup(),
    ) {
        items.forEachIndexed { i, item ->
            val on = i == selected
            Row(
                Modifier
                    .then(if (fill) Modifier.weight(1f) else Modifier)
                    .heightIn(min = Dimens.controlSmall)
                    .clip(androidx.compose.foundation.shape.RoundedCornerShape(6.dp))
                    .then(if (on) Modifier.background(c.accentFill).border(Borders.width, c.accentBorder, androidx.compose.foundation.shape.RoundedCornerShape(6.dp)) else Modifier)
                    .selectable(selected = on, role = Role.Tab, onClick = { onSelect(i) })
                    .padding(horizontal = Space.md),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.Center,
            ) {
                if (item.icon != null) {
                    Icon(item.icon, contentDescription = if (item.label.isEmpty()) item.description else null, tint = if (on) c.accent else c.muted, modifier = Modifier.size(Dimens.iconSmall))
                    if (item.label.isNotEmpty()) Spacer(Modifier.width(Space.xs + Space.xxs))
                }
                if (item.label.isNotEmpty()) {
                    Text(item.label, style = MaterialTheme.typography.bodySmall, color = if (on) c.onSurface else c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                if (item.count != null) {
                    Spacer(Modifier.width(Space.xs + Space.xxs))
                    CountBadge(item.count, accent = on)
                }
            }
        }
    }
}

/**
 * Underlined tabs (the web's project tabs "Main document | Files 0 | Chats 0"): the picked tab in the
 * accent colour with a 2 dp accent underline, a border line under the whole row. Scrolls when
 * [scrollable] (many tabs); otherwise equal widths.
 */
@Composable
fun UnderlineTabs(
    items: List<TabItem>,
    selected: Int,
    onSelect: (Int) -> Unit,
    modifier: Modifier = Modifier,
    scrollable: Boolean = false,
) {
    val c = MaterialTheme.colorScheme
    Column(modifier.fillMaxWidth()) {
        Row(
            Modifier.fillMaxWidth()
                .then(if (scrollable) Modifier.horizontalScroll(rememberScrollState()) else Modifier)
                .padding(horizontal = if (scrollable) Space.sm else 0.dp)
                .selectableGroup(),
        ) {
            items.forEachIndexed { i, item ->
                val on = i == selected
                Column(
                    (if (scrollable) Modifier.width(IntrinsicSize.Max) else Modifier.weight(1f))
                        .selectable(selected = on, role = Role.Tab, onClick = { onSelect(i) }),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Row(
                        Modifier.heightIn(min = 44.dp).padding(horizontal = Space.md),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        if (item.icon != null) {
                            Icon(item.icon, contentDescription = null, tint = if (on) c.accent else c.muted, modifier = Modifier.size(Dimens.iconSmall))
                            Spacer(Modifier.width(Space.xs + Space.xxs))
                        }
                        Text(item.label, style = MaterialTheme.typography.bodyMedium, color = if (on) c.accent else c.onSurface, maxLines = 1)
                        if (item.count != null) {
                            Spacer(Modifier.width(Space.xs))
                            Text(item.count.toString(), style = MaterialTheme.typography.bodySmall, color = c.muted)
                        }
                    }
                    Box(
                        Modifier.fillMaxWidth().height(2.dp)
                            .background(if (on) c.accent else androidx.compose.ui.graphics.Color.Transparent),
                    )
                }
            }
        }
        Box(Modifier.fillMaxWidth().height(Borders.width).background(c.border))
    }
}
