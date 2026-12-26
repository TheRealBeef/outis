package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.launch

/** A list's glyph: its icon in its colour, else a colour dot (tasks/index.js `_renderNav`). */
@Composable
internal fun ListGlyph(l: TodoList, size: androidx.compose.ui.unit.Dp = Dimens.icon) {
    val color = hexColor(l.color)
    val icon = TasksIcons.listIcon(l.icon)
    when {
        l.isInbox -> Icon(TasksIcons.Inbox, null, Modifier.size(size), tint = MaterialTheme.colorScheme.accent)
        icon != null -> Icon(icon, null, Modifier.size(size), tint = color ?: MaterialTheme.colorScheme.muted)
        l.kind == "note" && color == null -> Icon(TasksIcons.Note, null, Modifier.size(size), tint = MaterialTheme.colorScheme.muted)
        else -> Box(Modifier.size(size), contentAlignment = Alignment.Center) {
            Box(Modifier.size(10.dp).background(color ?: MaterialTheme.colorScheme.muted, CircleShape))
        }
    }
}

internal fun smartIcon(view: String): ImageVector = when (view) {
    "today" -> TasksIcons.Sun
    "tomorrow" -> TasksIcons.Sunrise
    "upcoming" -> TasksIcons.Week
    "inbox" -> TasksIcons.Inbox
    "all" -> TasksIcons.All
    "completed" -> TasksIcons.Done
    TasksWiki.WONT_DO_VIEW -> TasksIcons.WontDo
    "notes" -> TasksIcons.Note
    else -> TasksIcons.ListIcon
}

/** One row of the drawer: icon, label, count on the right; the current one on the accent wash. */
@Composable
private fun NavRow(
    title: String,
    selected: Boolean,
    onClick: () -> Unit,
    icon: ImageVector? = null,
    iconTint: Color = Color.Unspecified,
    leading: (@Composable () -> Unit)? = null,
    count: Int? = null,
    onLongClick: (() -> Unit)? = null,
    trailing: (@Composable androidx.compose.foundation.layout.RowScope.() -> Unit)? = null,
) {
    ListRow(
        title = title, icon = icon, iconTint = iconTint, leading = leading, selected = selected,
        onClick = onClick, onLongClick = onLongClick,
        trailing = when {
            trailing != null -> trailing
            count != null && count > 0 -> ({ Text(count.toString(), style = OutisText.meta, color = MaterialTheme.colorScheme.muted) })
            else -> null
        },
    )
}

/**
 * The lists drawer (TickTick's left drawer): Calendar, the smart lists with counts, Lists (folders fold,
 * long-press a list or folder for its menu, + adds a list), Archived (folded), Tags, Recent changes.
 */
@Composable
fun TaskDrawer(vm: TasksViewModel, onPick: (TaskSel) -> Unit, onNewList: () -> Unit, onListMenu: (TodoList) -> Unit, onFolderMenu: (TodoFolder) -> Unit, onRecentChanges: () -> Unit = {},
               onNewFilter: () -> Unit = {}, onFilterMenu: (TaskFilter) -> Unit = {}, onTemplates: () -> Unit = {}) {
    var collapsed by rememberSaveable { mutableStateOf(setOf<String>()) }
    var showArchived by rememberSaveable { mutableStateOf(false) }
    val sel = vm.sel
    LazyColumn(Modifier.fillMaxSize().statusBarsPadding(), contentPadding = PaddingValues(bottom = Space.xl)) {
        item("title") {
            Row(Modifier.fillMaxWidth().padding(start = Space.gutter, end = Space.sm, top = Space.md), verticalAlignment = Alignment.CenterVertically) {
                Text("Tasks", style = OutisText.screenTitle, color = MaterialTheme.colorScheme.accent, modifier = Modifier.weight(1f))
            }
        }
        item("h-smart") { Spacer(Modifier.height(Space.sm)) }
        val smart = listOf<TaskSel>(TaskSel.Calendar) + TaskSel.SMART + TaskSel.Wiki
        cardItems(smart, key = { "smart:" + it.title }) { s ->
            when (s) {
                TaskSel.Calendar -> NavRow("Calendar", sel == TaskSel.Calendar, { onPick(s) }, icon = TasksIcons.Calendar)
                TaskSel.Wiki -> NavRow("Wiki", sel == TaskSel.Wiki, { onPick(s) }, icon = TasksIcons.Note)
                is TaskSel.Smart -> NavRow(s.title, sel == s, { onPick(s) }, icon = smartIcon(s.view), count = vm.smartCount(s.view))
                else -> {}
            }
        }
        item("h-filters") {
            SectionHeader("Filters", action = { OutisIconButton(OutisIcons.Plus, contentDescription = "New filter", onClick = onNewFilter, size = 36.dp) })
        }
        if (vm.filters.isEmpty()) item("no-filters") {
            Text("No filters yet. + saves one.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                modifier = Modifier.padding(horizontal = Space.gutter + Space.xs))
        }
        cardItems(vm.filters, key = { "flt:" + it.id }) { f ->
            NavRow(f.name, (sel as? TaskSel.FilterSel)?.filter?.id == f.id, { onPick(TaskSel.FilterSel(f)) },
                icon = TasksIcons.Filter, iconTint = MaterialTheme.colorScheme.muted, onLongClick = { onFilterMenu(f) },
                trailing = { OutisIconButton(TasksIcons.More, "More actions", onClick = { onFilterMenu(f) }, size = 32.dp) })
        }
        item("h-lists") {
            SectionHeader("Lists", action = { OutisIconButton(OutisIcons.Plus, contentDescription = "New list", onClick = onNewList, size = 36.dp) })
        }
        vm.navError?.let { err -> item("nav-err") { dev.outis.app.core.ui.components.ErrorState(err, onRetry = { vm.refreshNav() }) } }
        val open = vm.lists.filter { !it.isInbox && !it.closed }
        val folderIds = vm.folders.map { it.id }.toSet()
        val loose = open.filter { it.folderId == null || it.folderId !in folderIds }
        val rows = buildList<Any> {
            addAll(loose)
            vm.folders.forEach { f ->
                add(f)
                if (f.id !in collapsed) addAll(open.filter { it.folderId == f.id }.map { FolderChild(it) })
            }
        }
        if (rows.isEmpty()) item("no-lists") {
            Text("No lists yet. + adds one.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                modifier = Modifier.padding(horizontal = Space.gutter + Space.xs))
        }
        cardItems(rows, key = { r -> when (r) { is TodoList -> "l:" + r.id; is TodoFolder -> "f:" + r.id; is FolderChild -> "fl:" + r.list.id; else -> r.hashCode() } }) { r ->
            when (r) {
                is TodoList -> ListNavRow(vm, r, onPick, onListMenu)
                is FolderChild -> Box(Modifier.padding(start = Space.lg)) { ListNavRow(vm, r.list, onPick, onListMenu) }
                is TodoFolder -> {
                    val isOpen = r.id !in collapsed
                    NavRow(
                        r.name, false,
                        onClick = { collapsed = if (isOpen) collapsed + r.id else collapsed - r.id },
                        icon = TasksIcons.Folder, iconTint = MaterialTheme.colorScheme.muted,
                        onLongClick = { onFolderMenu(r) },
                        trailing = {
                            Icon(if (isOpen) OutisIcons.ChevronDown else OutisIcons.ChevronRight, if (isOpen) "Collapse ${r.name}" else "Expand ${r.name}",
                                Modifier.size(Dimens.iconSmall), tint = MaterialTheme.colorScheme.muted)
                        },
                    )
                }
            }
        }
        val archived = vm.lists.filter { it.closed }
        if (archived.isNotEmpty()) {
            item("h-arch") {
                CollapsibleSectionHeader("Archived", expanded = showArchived, onToggle = { showArchived = !showArchived }, count = archived.size)
            }
            if (showArchived) cardItems(archived, key = { "a:" + it.id }) { l -> ListNavRow(vm, l, onPick, onListMenu) }
        }
        if (vm.tags.isNotEmpty()) {
            item("h-tags") { SectionHeader("Tags") }
            cardItems(vm.tags, key = { "t:" + it.name }) { t ->
                NavRow("#" + (t.label ?: t.name), (sel as? TaskSel.TagSel)?.tag == t.name, { onPick(TaskSel.TagSel(t.name)) },
                    icon = TasksIcons.Tag, iconTint = hexColor(t.color) ?: MaterialTheme.colorScheme.muted, count = vm.tagCount(t))
            }
        }
        item("h-runs") { Spacer(Modifier.height(Space.sm)) }
        cardItems(listOf("stats", "templates", "runs"), key = { it }) { k ->
            when (k) {
                "stats" -> NavRow("Stats", sel == TaskSel.Stats, { onPick(TaskSel.Stats) }, icon = TasksIcons.Stats, iconTint = MaterialTheme.colorScheme.muted)
                "templates" -> NavRow("Templates", false, onTemplates, icon = TasksIcons.Template, iconTint = MaterialTheme.colorScheme.muted)
                else -> NavRow("Recent changes", false, onRecentChanges, icon = TasksIcons.ListIcon, iconTint = MaterialTheme.colorScheme.muted)
            }
        }
    }
}

private data class FolderChild(val list: TodoList)

@Composable
private fun ListNavRow(vm: TasksViewModel, l: TodoList, onPick: (TaskSel) -> Unit, onMenu: (TodoList) -> Unit) {
    NavRow(
        l.name, (vm.sel as? TaskSel.ListSel)?.list?.id == l.id, { onPick(TaskSel.ListSel(l)) },
        leading = { ListGlyph(l) }, count = vm.listCount(l), onLongClick = { onMenu(l) },
        trailing = if (l.localOnly && !l.isInbox) ({
            Icon(TasksIcons.OutisOnly, "Outis only: not synced to TickTick", Modifier.size(Dimens.iconSmall), tint = MaterialTheme.colorScheme.muted)
            vm.listCount(l)?.takeIf { it > 0 }?.let { Text(it.toString(), style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
        }) else null,
    )
}

// ── dialogs ─────────────────────────────────────────────────────

/** New list: name and kind (Tasks / Notes), as tasks/index.js:975-988 `_newList`. */
@Composable
fun NewListDialog(notesView: Boolean, onDismiss: () -> Unit, onCreate: (String, String) -> Unit) {
    var name by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf(if (notesView) 1 else 0) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "New list",
        confirmButton = { PrimaryButton("Create", onClick = { onCreate(name.trim(), if (kind == 1) "note" else "task") }, enabled = name.isNotBlank(), small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                OutisTextField(name, { name = it }, placeholder = "List name", modifier = Modifier.fillMaxWidth())
                SegmentedTabs(listOf(TabItem("Tasks"), TabItem("Notes")), kind, { kind = it })
            }
        },
    )
}

/** Theme colours as list colours: no fixed palette, every theme offers its own (stored as hex, tasks/index.js `color`). */
@Composable
internal fun themeSwatches(): List<Color> {
    val c = MaterialTheme.colorScheme
    return listOf(c.error, c.warn, c.success, c.primary, c.secondary, c.tertiary, c.onSurfaceVariant)
        .distinctBy { it.toArgb() }
}

internal fun Color.toHex(): String = "#%06X".format(toArgb() and 0xFFFFFF)

/** The list menu (tasks/index.js:1057-1128 `_listMenu`), as a sheet. */
@Composable
fun ListMenuSheet(vm: TasksViewModel, l: TodoList, onDismiss: () -> Unit) {
    var page by remember { mutableStateOf("main") }
    var prompt by remember { mutableStateOf<String?>(null) }
    var confirm by remember { mutableStateOf<DeleteInfo?>(null) }
    var unsync by remember { mutableStateOf(false) }
    var saveTpl by remember { mutableStateOf(false) }
    var fromTpl by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    if (saveTpl) { SaveTemplateDialog(vm, "list", l.id, l.name, onDismiss = { saveTpl = false; onDismiss() }); return }
    if (fromTpl) { TemplatesSheet(vm, setOf("task"), onDismiss = { fromTpl = false; onDismiss() }); return }
    OutisSheet(onDismiss = onDismiss, title = l.name, icon = TasksIcons.ListIcon) {
        when (page) {
            "main" -> dev.outis.app.core.ui.components.OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                ListRow("Rename", icon = TasksIcons.Pencil, divider = true, onClick = { prompt = "rename" })
                if (!l.closed && !l.isInbox) {
                    ListRow("Move up", icon = TasksIcons.ArrowUp, divider = true, onClick = { vm.moveList(l, true); onDismiss() })
                    ListRow("Move down", icon = TasksIcons.ArrowDownLine, divider = true, onClick = { vm.moveList(l, false); onDismiss() })
                }
                ListRow("Color", icon = TasksIcons.Palette, divider = true, chevron = true, onClick = { page = "color" })
                ListRow("Icon...", icon = TasksIcons.listIcon("star"), divider = true, chevron = true, onClick = { page = "icon" })
                if (!l.isInbox) ListRow(if (l.closed) "Unarchive" else "Archive", icon = TasksIcons.Archive, divider = true, onClick = {
                    vm.updateList(l, TasksApi.body("closed" to !l.closed), if (l.closed) "Unarchived" else "Archived"); onDismiss()
                })
                if (l.kind != "note") ListRow(if (l.viewMode == "kanban") "Show as list" else "Show as board", icon = TasksIcons.Board, divider = true, onClick = {
                    vm.updateList(l, TasksApi.body("view_mode" to if (l.viewMode == "kanban") "list" else "kanban")); onDismiss()
                })
                if (TasksWiki.syncToggleShown(l, vm.sync)) dev.outis.app.core.ui.components.SwitchRow(
                    "Sync to TickTick", checked = !l.localOnly,
                    onCheckedChange = { on -> if (on) { vm.setListSync(l, true); onDismiss() } else { unsync = true } },
                    icon = TasksIcons.Sync, divider = true,
                )
                if (l.kind != "note" && !l.closed) ListRow("New task from template...", icon = TasksIcons.Template, divider = true, chevron = true, onClick = {
                    if ((vm.sel as? TaskSel.ListSel)?.list?.id != l.id) vm.select(TaskSel.ListSel(l))
                    fromTpl = true
                })
                if (l.kind != "note") ListRow("Save list as template", icon = TasksIcons.Template, divider = true, onClick = { saveTpl = true })
                if (!l.isInbox) ListRow("Move to folder", icon = TasksIcons.Folder, divider = true, chevron = true, onClick = { page = "folder" })
                if (!l.isInbox) ListRow("Move to Trash", icon = TasksIcons.Trash, danger = true, onClick = {
                    scope.launch {
                        attempt { vm.deleteInfo(l) }
                            .onSuccess { confirm = it }
                            .onFailure { vm.notify(Notice(it.userMessage("Could not delete the list"))) }
                    }
                })
            }
            "color" -> Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                    themeSwatches().forEach { sw ->
                        val hex = sw.toHex()
                        val on = l.color?.equals(hex, ignoreCase = true) == true
                        Box(
                            Modifier.size(Dimens.touch).background(sw, CircleShape)
                                .border(if (on) Borders.focused * 2 else Borders.width, if (on) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.border, CircleShape)
                                .clickable { vm.updateList(l, TasksApi.body("color" to hex)); onDismiss() }
                                .semantics { contentDescription = "Colour $hex" },
                        )
                    }
                }
                GhostButton("No colour", onClick = { vm.updateList(l, TasksApi.body("color" to "")); onDismiss() }, small = true)
            }
            "icon" -> Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    TasksIcons.LIST_ICONS.forEach { (name, ic) ->
                        OutisIconButton(ic, contentDescription = name, bordered = true, selected = l.icon == name,
                            onClick = { vm.updateList(l, TasksApi.body("icon" to name)); onDismiss() })
                    }
                }
                GhostButton("No icon (dot)", onClick = { vm.updateList(l, TasksApi.body("icon" to "")); onDismiss() }, small = true)
            }
            "folder" -> dev.outis.app.core.ui.components.OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                vm.folders.forEach { f ->
                    ListRow(f.name, icon = TasksIcons.Folder, divider = true, selected = l.folderId == f.id, enabled = l.folderId != f.id, onClick = {
                        vm.updateList(l, TasksApi.body("folder_id" to f.id), "Moved to ${f.name}"); onDismiss()
                    })
                }
                if (l.folderId != null) ListRow("No folder", icon = OutisIcons.Cross, divider = true, onClick = {
                    vm.updateList(l, TasksApi.body("folder_id" to "")); onDismiss()
                })
                ListRow("New folder...", icon = OutisIcons.Plus, onClick = { prompt = "folder" })
            }
        }
    }
    when (prompt) {
        "rename" -> NameDialog("Rename list", l.name, placeholder = "List name", onDismiss = { prompt = null }) { name ->
            prompt = null
            if (name != l.name) vm.updateList(l, TasksApi.body("name" to name))
            onDismiss()
        }
        "folder" -> NameDialog("New folder", placeholder = "Folder name", confirm = "Create", onDismiss = { prompt = null }) { name ->
            prompt = null
            vm.newFolder(name, moveList = l)
            onDismiss()
        }
    }
    if (unsync) OutisDialog(
        onDismiss = { unsync = false },
        title = "Sync to TickTick",
        text = { Text(TasksWiki.unsyncConfirm(l.name), style = MaterialTheme.typography.bodyMedium) },
        confirmButton = { DangerButton("Remove from TickTick", onClick = { unsync = false; vm.setListSync(l, false); onDismiss() }, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = { unsync = false }, small = true) },
    )
    confirm?.let { info ->
        OutisDialog(
            onDismiss = { confirm = null },
            title = "Move list to Trash",
            text = { Text(TasksFormat.listDeleteText(info), style = MaterialTheme.typography.bodyMedium) },
            confirmButton = { DangerButton("Move to Trash", onClick = { confirm = null; vm.deleteList(l); onDismiss() }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { confirm = null }, small = true) },
        )
    }
}

/** The folder menu (tasks/index.js:1183-1215 `_folderMenu`): Rename, Delete folder (no confirm, Undo). */
@Composable
fun FolderMenuSheet(vm: TasksViewModel, f: TodoFolder, onDismiss: () -> Unit) {
    var rename by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = f.name, icon = TasksIcons.Folder) {
        dev.outis.app.core.ui.components.OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            ListRow("Rename", icon = TasksIcons.Pencil, divider = true, onClick = { rename = true })
            ListRow("Delete folder", icon = TasksIcons.Trash, danger = true, onClick = { vm.deleteFolder(f); onDismiss() })
        }
    }
    if (rename) NameDialog("Rename folder", f.name, placeholder = "Folder name", onDismiss = { rename = false }) { name ->
        rename = false
        if (name != f.name) vm.renameFolder(f, name)
        onDismiss()
    }
}
