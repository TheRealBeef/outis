package dev.outis.app.feature.today

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted

/** The web's default widget order (src/ui/home_dashboard.py `WIDGETS`), used until the config loads; `capture` is
 *  hidden by default (catalogue `hidden`), so it is left out here. */
internal val DEFAULT_ORDER = listOf("needs_you", "today", "coming_up", "running", "projects", "knowledge_new", "mail", "automations", "recent_chats", "model_hosts", "weather")

internal object TodayIcons {
    val Edit: ImageVector get() = OutisIcons.Edit
    val Up: ImageVector get() = OutisIcons.ArrowUp
    val Down: ImageVector get() = OutisIcons.ArrowDown
    val Mail: ImageVector get() = OutisIcons.Mail
    val Server: ImageVector get() = OutisIcons.Server
    val Weather: ImageVector get() = OutisIcons.Cloud
    val Reset: ImageVector get() = OutisIcons.RotateCcw
}

/**
 * Edit mode as a sheet (ui/boot/homeDashboard.js `_render` editing / `_tools` / `_optsForm`): per widget Move up / down,
 * Show, and its options (size, Rows, Shows, Days ahead, City, Units); Desktop order (phone order set), Reset, Done.
 * Changes save at once to the shared `home_dashboard` pref.
 */
@Composable
internal fun EditSheet(
    vm: TodayViewModel,
    layout: DashLayout,
    catalog: List<WidgetSpec>,
    openId: String?,
    onOpen: (String?) -> Unit,
    onDone: () -> Unit,
) {
    val order = TodayLayout.order(layout, vm.phone)
    OutisSheet(onDismiss = onDone, title = "Edit Today", icon = TodayIcons.Edit, closeButton = true) {
        CardGroup("Widgets", count = order.size) {
            order.forEachIndexed { index, id ->
                val entry = layout.entry(id) ?: return@forEachIndexed
                val spec = catalog.firstOrNull { it.id == id }
                val label = spec?.label ?: id
                ListRow(
                    label,
                    subtitle = if (entry.hidden) "Hidden" else null,
                    selected = openId == id,
                    divider = index < order.size - 1 || openId == id,
                    onClick = { onOpen(if (openId == id) null else id) },
                    trailing = {
                        OutisIconButton(TodayIcons.Up, contentDescription = "Move $label up", onClick = { vm.move(id, -1) }, enabled = index > 0)
                        OutisIconButton(TodayIcons.Down, contentDescription = "Move $label down", onClick = { vm.move(id, 1) }, enabled = index < order.size - 1)
                        OutisSwitch(checked = !entry.hidden, onCheckedChange = { vm.setHidden(id, !it) })
                    },
                )
                if (openId == id && spec != null) {
                    WidgetOptions(vm, entry, spec)
                    if (index < order.size - 1) OutisDivider()
                }
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md),
            horizontalArrangement = Arrangement.spacedBy(Space.sm),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (vm.phone && layout.phone != null) GhostButton("Desktop order", onClick = vm::desktopOrder, small = true)
            GhostButton("Reset", onClick = { vm.reset() }, icon = TodayIcons.Reset, small = true)
            Row(Modifier.weight(1f), horizontalArrangement = Arrangement.End) { PrimaryButton("Done", onClick = onDone, small = true) }
        }
    }
}

@Composable
private fun WidgetOptions(vm: TodayViewModel, entry: WidgetEntry, spec: WidgetSpec) {
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        if (spec.sizes.size > 1) {
            OptLabel("Size (wide screens)")
            val idx = spec.sizes.indexOf(entry.size).coerceAtLeast(0)
            SegmentedTabs(spec.sizes.map { TabItem(if (it == "large") "Large" else "Small") }, idx, onSelect = { vm.setSize(spec.id, spec.sizes[it]) })
        }
        for (o in spec.opts) {
            val label = TodayLayout.OPT_LABELS[o.name] ?: o.name
            val current = (entry.opts[o.name] as? JsonPrimitive)?.contentOrNull.orEmpty()
            when {
                spec.id == HomeCards.TASK_FILTER && o.name == "filter" -> FilterPick(vm, o, spec.id, current)
                else -> when (o.kind) {
                "choice" -> {
                    OptLabel(label)
                    val idx = o.choices.indexOf(current).coerceAtLeast(0)
                    SegmentedTabs(o.choices.map { TabItem(TodayLayout.CHOICE_LABELS[it] ?: it) }, idx, onSelect = { vm.setOpt(spec.id, o, o.choices[it]) })
                }
                "int" -> {
                    val n = current.toIntOrNull() ?: o.min
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("$label: $n", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                        OutisIconButton(TodayIcons.Down, contentDescription = "Fewer $label", onClick = { vm.setOpt(spec.id, o, (n - 1).toString()) }, enabled = n > o.min, bordered = true)
                        OutisIconButton(TodayIcons.Up, contentDescription = "More $label", onClick = { vm.setOpt(spec.id, o, (n + 1).toString()) }, enabled = n < o.max, bordered = true)
                    }
                }
                else -> {
                    var text by remember(spec.id, o.name, current) { mutableStateOf(current) }
                    OutisTextField(
                        text, { text = it.take(o.maxChars) },
                        label = label,
                        placeholder = if (o.name == "city") "e.g. London" else null,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done, keyboardType = KeyboardType.Text),
                        keyboardActions = KeyboardActions(onDone = { vm.setOpt(spec.id, o, text) }),
                        trailing = { GhostButton("Save", onClick = { vm.setOpt(spec.id, o, text) }, small = true, enabled = text.trim() != current) },
                    )
                }
            }
        }
        }
        if (spec.id == "weather") {
            Text("The city goes to Open-Meteo (an outside service) for the forecast. Empty = no lookup.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        if (spec.opts.isEmpty() && spec.sizes.size <= 1) Text("No options.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

@Composable
private fun OptLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(top = Space.xs))
}

/** Saved filter card option: one of the saved filters (Tasks › Filters). */
@Composable
private fun FilterPick(vm: TodayViewModel, o: OptSpec, id: String, current: String) {
    androidx.compose.runtime.LaunchedEffect(Unit) { vm.loadTaskFilters() }
    OptLabel("Filter")
    val list = vm.taskFilters
    when {
        list == null -> Text("Loading the filters…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        list.isEmpty() -> Text("No saved filters yet. Make one in Tasks › Filters.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        else -> list.forEach { (fid, name) ->
            dev.outis.app.core.ui.components.RadioRow(name, current == fid, onClick = { vm.setOpt(id, o, fid) })
        }
    }
}

