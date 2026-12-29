package dev.outis.app.feature.chat.list

import dev.outis.app.core.ui.attempt
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.dangerTint
import dev.outis.app.core.ui.muted
import java.time.OffsetDateTime
import kotlinx.coroutines.launch

/** What the list asks its host to do. */
class ChatListActions(
    val onOpen: (String) -> Unit,
    val onNew: () -> Unit,
    val onNobody: () -> Unit,
    /** Opens the Projects screen at a project (null = the list). */
    val onOpenProject: ((String?) -> Unit)? = null,
)

private sealed interface RowDialog {
    data class Rename(val row: ChatRow) : RowDialog
    data class Folder(val row: ChatRow) : RowDialog
    data class Tags(val row: ChatRow) : RowDialog
    data class Project(val row: ChatRow) : RowDialog
    data class NewProject(val row: ChatRow) : RowDialog
    data class RenameFolder(val name: String) : RowDialog
    data class DeleteFolder(val name: String, val count: Int, val staying: Int) : RowDialog
    data class ConfirmArchive(val ids: Set<String>) : RowDialog
    data object NewFolder : RowDialog
    data object Rearrange : RowDialog
}

enum class RowAction(val label: String) {
    RENAME("Rename"), FOLDER("Move to folder"), PROJECT("Move to project"), TAGS("Tags"), PIN("Favourite"), BRANCH("Branch (copy chat)"),
    COPY("Copy chat"), EXPORT("Export as Markdown"), SELECT("Select"), ARCHIVE("Archive"), DELETE("Move to Trash"),
}

/**
 * The chat list (design §4.1), like the web's Chats window: chats in no project and no automation (those live in
 * Projects and Automations; search finds them), in bordered cards under Favorites / date headers (or folders),
 * running / waiting / new as badges; search, one tag filter, sort, swipe and long-press actions, a bulk bar.
 * Archived chats open Library > Archive at Chats.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatListView(vm: ChatListViewModel, state: ChatListUiState, selectedId: String?, actions: ChatListActions, modifier: Modifier = Modifier) {
    state.manage?.let { m ->
        ManageChatsView(vm, state, m, actions, modifier)
        return
    }
    state.run?.let { dev.outis.app.feature.memory.RunResultSheet(it, onDismiss = vm::closeRun, onUndoRun = vm::undoRun, onUndoStep = vm::undoRunStep) }
    androidx.compose.runtime.LaunchedEffect(Unit) { vm.loadNeeds() }
    var sheetFor by remember { mutableStateOf<ChatRow?>(null) }
    var folderMenu by remember { mutableStateOf<String?>(null) }
    var dialog by remember { mutableStateOf<RowDialog?>(null) }
    var options by remember { mutableStateOf(false) }
    var foldedDates by rememberSaveable { mutableStateOf(setOf<String>()) }
    val ctx = LocalContext.current

    Column(modifier.fillMaxSize()) {
        OutisTopBar(
            title = "Chats",
            icon = OutisIcons.Chat,
            windowInsets = WindowInsets(0),
            actions = {
                actions.onOpenProject?.let { o -> OutisIconButton(ChatListIcons.Project, contentDescription = "Open Projects", onClick = { o(null) }) }
                OutisIconButton(OutisIcons.Plus, contentDescription = "New chat", onClick = actions.onNew)
                OutisIconButton(ChatListIcons.Sort, contentDescription = "Chat list options", onClick = { options = true })
            },
        )
        SearchField(state.query, vm::search, Modifier.padding(horizontal = Space.md, vertical = Space.sm), placeholder = "Search chats and everything else")
        state.running?.let { label ->
            Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.xxs)) {
                Text("$label…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                androidx.compose.material3.LinearProgressIndicator(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.primary)
            }
        }
        if (state.tags.isNotEmpty() && state.query.isBlank()) {
            PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Space.md, vertical = Space.xxs)) {
                Pill("All", selected = state.tagFilter.isEmpty(), onClick = vm::clearTags)
                state.tags.forEach { t -> Pill("#$t", selected = t in state.tagFilter, onClick = { vm.toggleTag(t) }) }
            }
        }
        PullToRefreshBox(isRefreshing = state.loading, onRefresh = vm::refresh, modifier = Modifier.weight(1f).fillMaxWidth()) {
            LazyColumn(Modifier.fillMaxSize()) {
                state.error?.let { e -> item(key = "error") { ErrorState(e, onRetry = vm::refresh) } }
                if (state.query.isNotBlank()) {
                    searchResults(state, actions.onOpen)
                } else {
                    chatSections(state, selectedId, vm, actions.onOpen, foldedDates, onFold = { l -> foldedDates = if (l in foldedDates) foldedDates - l else foldedDates + l },
                        onLong = { sheetFor = it }, onFolderMenu = { folderMenu = it })
                    if (state.visible.isEmpty() && !state.loading && state.error == null) {
                        item(key = "empty") {
                            if (state.tagFilter.isNotEmpty()) {
                                EmptyState("No chats tagged #${state.tagFilterOne}", actionLabel = "Show all", onAction = vm::clearTags)
                            } else {
                                EmptyState("No chats yet", body = if (state.rows.isEmpty()) "Start one with New chat." else "Project and automation chats are in Projects and Automations.", icon = OutisIcons.Chat)
                            }
                        }
                    }
                    item(key = "bottom") { Spacer(Modifier.size(Space.xl)) }
                }
            }
        }
        if (state.selecting) {
            BulkBar(
                count = state.selection.size,
                onSelectAll = vm::selectAll,
                onCancel = vm::clearSelection,
            ) {
                GhostButton("Archive", small = true, icon = ChatListIcons.Archive, onClick = {
                    if (state.selection.size > 1) dialog = RowDialog.ConfirmArchive(state.selection) else vm.archive(state.selection)
                })
                DangerButton("Move to Trash", small = true, icon = ChatListIcons.Trash, onClick = { vm.trash(state.selection) })
            }
        }
    }

    sheetFor?.let { row ->
        RowSheet(row, inProject = state.projects.any { row.id in it.chatIds } || !row.projectId.isNullOrBlank(), onDismiss = { sheetFor = null }) { a ->
            sheetFor = null
            when (a) {
                RowAction.RENAME -> dialog = RowDialog.Rename(row)
                RowAction.FOLDER -> dialog = RowDialog.Folder(row)
                RowAction.PROJECT -> dialog = RowDialog.Project(row)
                RowAction.TAGS -> dialog = RowDialog.Tags(row)
                RowAction.PIN -> vm.togglePin(row)
                RowAction.BRANCH -> vm.branch(row.id, actions.onOpen)
                RowAction.COPY -> vm.copyText(row.id, markdown = false) { copyToClipboard(ctx, row.name, it); vm.notice("Chat copied") }
                RowAction.EXPORT -> vm.copyText(row.id, markdown = true) { shareText(ctx, row.name, it) }
                RowAction.SELECT -> vm.toggleSelect(row.id)
                RowAction.ARCHIVE -> vm.archive(setOf(row.id))
                RowAction.DELETE -> vm.trash(setOf(row.id))
            }
        }
    }
    folderMenu?.let { name ->
        val count = state.plain.count { it.folder == name }
        val staying = state.rows.count { it.folder == name } - count
        OutisSheet(onDismiss = { folderMenu = null }, title = name, icon = ChatListIcons.Folder) {
            CardGroup(null) {
                ListRow(if (name in state.collapsed) "Expand" else "Collapse", icon = OutisIcons.ChevronDown, divider = true, onClick = { folderMenu = null; vm.toggleCollapsed(name) })
                ListRow("Rename folder", icon = ChatListIcons.Edit, divider = true, onClick = { folderMenu = null; dialog = RowDialog.RenameFolder(name) })
                ListRow("Remove folder (keep chats)", icon = ChatListIcons.Folder, divider = true, onClick = { folderMenu = null; vm.removeFolder(name) })
                ListRow("Delete folder and chats", icon = ChatListIcons.Trash, danger = true, onClick = { folderMenu = null; dialog = RowDialog.DeleteFolder(name, count, staying) })
            }
        }
    }
    if (options) {
        OutisSheet(onDismiss = { options = false }, title = "Chat list", icon = ChatListIcons.Sort) {
            CardGroup("Sort") {
                ChatSort.entries.forEachIndexed { i, s ->
                    RadioRow(s.label, selected = s == state.sort, onClick = { options = false; vm.setSort(s) }, divider = i < ChatSort.entries.lastIndex)
                }
            }
            CardGroup("Tidy") {
                ListRow("AI sort", subtitle = "A Chat Sessions Tidy run: folders, names, archive; each change has its Undo", icon = ChatListIcons.Spark, divider = true,
                    enabled = state.running == null, onClick = { options = false; vm.tidy() })
                ListRow("Rearrange folders", icon = ChatListIcons.Folder, chevron = true, enabled = state.folders.any { it != "Automations" }, onClick = { options = false; dialog = RowDialog.Rearrange })
            }
            CardGroup("Chats") {
                ListRow("Manage chats", subtitle = "Every chat: search, sort, folders, bulk, Tidy, Harvest", icon = ChatListIcons.Select, chevron = true, divider = true, onClick = { options = false; vm.openManage() })
                ListRow("Select", icon = ChatListIcons.Select, divider = true, onClick = {
                    options = false
                    state.visible.firstOrNull()?.let { vm.toggleSelect(it.id) }
                })
                ListRow("New folder", icon = ChatListIcons.Folder, divider = true, onClick = { options = false; dialog = RowDialog.NewFolder })
                ListRow("Archived chats", icon = ChatListIcons.Archive, chevron = true, divider = true, onClick = { options = false; dev.outis.app.feature.shell.FeatureNav.requests.tryEmit("library" to "archive:chats") })
                ListRow("Nobody chat (incognito)", subtitle = "Not saved; deleted when you leave it", icon = ChatListIcons.Nobody, onClick = { options = false; actions.onNobody() })
            }
        }
    }

    when (val d = dialog) {
        null -> Unit
        is RowDialog.Rename -> NameDialog("Rename chat", d.row.name, onDismiss = { dialog = null }) { vm.rename(d.row.id, it); dialog = null }
        RowDialog.NewFolder -> NameDialog("New folder", "", onDismiss = { dialog = null }) { vm.addFolder(it); dialog = null }
        is RowDialog.RenameFolder -> NameDialog("Rename folder", d.name, onDismiss = { dialog = null }) { vm.renameFolder(d.name, it); dialog = null }
        is RowDialog.DeleteFolder -> OutisDialog(
            onDismiss = { dialog = null },
            title = "Delete folder",
            text = { Text("Move the ${d.count} chat${if (d.count == 1) "" else "s"} in \"${d.name}\" to the Trash? Favourites are kept." +
                if (d.staying > 0) " ${d.staying} project or automation chat${if (d.staying == 1) " stays" else "s stay"}." else "") },
            confirmButton = { LinkButton("Delete", danger = true, onClick = { vm.deleteFolder(d.name); dialog = null }) },
            dismissButton = { LinkButton("Cancel", onClick = { dialog = null }) },
        )
        is RowDialog.ConfirmArchive -> OutisDialog(
            onDismiss = { dialog = null },
            title = "Archive",
            text = { Text("Archive ${d.ids.size} chats?") },
            confirmButton = { LinkButton("Archive", onClick = { vm.archive(d.ids); dialog = null }) },
            dismissButton = { LinkButton("Cancel", onClick = { dialog = null }) },
        )
        is RowDialog.Folder -> FolderDialog(d.row, state.folders, onDismiss = { dialog = null }) { vm.moveToFolder(d.row.id, it); dialog = null }
        is RowDialog.Tags -> TagsDialog(d.row, state.tags, onDismiss = { dialog = null }) { vm.setTags(d.row.id, it); dialog = null }
        is RowDialog.Project -> ProjectDialog(
            d.row,
            state.projects,
            onDismiss = { dialog = null },
            onLeave = { vm.leaveProject(d.row.id); dialog = null },
            onPick = { p -> vm.moveToProject(d.row.id, p); dialog = null },
            onNew = { dialog = RowDialog.NewProject(d.row) },
        )
        is RowDialog.NewProject -> dev.outis.app.feature.projects.NewProjectDialog(vm.http, onDismiss = { dialog = null }, sessionId = d.row.id) { pid, name, _ ->
            dialog = null
            vm.projectCreated(name)
            actions.onOpenProject?.invoke(pid)
        }
        RowDialog.Rearrange -> RearrangeSheet(state.folders.filter { it != "Automations" }, onMove = vm::moveFolder, onDismiss = { dialog = null })
    }
}

/** The bulk bar under the list: count, Select all, the actions, Cancel. */
@Composable
private fun BulkBar(count: Int, onSelectAll: () -> Unit, onCancel: () -> Unit, actions: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.card)) {
        OutisDivider()
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("$count selected", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            LinkButton("Select all", onClick = onSelectAll)
            LinkButton("Cancel", onClick = onCancel)
        }
        Row(Modifier.fillMaxWidth().padding(start = Space.md, end = Space.md, bottom = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) { actions() }
    }
}

private fun LazyListScope.searchResults(state: ChatListUiState, onOpen: (String) -> Unit) {
    val hits = state.hits
    val others = state.allHits.groupBy { it.group }
    fun LazyListScope.otherGroups() = others.forEach { (g, list) ->
        item(key = "allh-$g") { SectionHeader(g, count = list.size) }
        cardItems(list.withIndex().toList(), key = { "all-$g-${it.index}" }) { (_, h) ->
            ListRow(h.title, subtitle = h.detail, subtitleLines = 1, divider = true, onClick = {
                when (val l = h.link) {
                    is dev.outis.app.core.platform.DeepLink.Chat -> l.sessionId?.let(onOpen)
                    is dev.outis.app.core.platform.DeepLink.Feature -> dev.outis.app.feature.shell.FeatureNav.requests.tryEmit(l.key to l.arg)
                    else -> dev.outis.app.core.platform.DeepLinkBus.post(l)
                }
            })
        }
    }
    when {
        hits == null || (state.searching && hits.isEmpty()) -> item(key = "searching") { LoadingState(label = "Searching…") }
        hits.isEmpty() && others.isEmpty() -> item(key = "nohits") { EmptyState("Nothing matches.", icon = ChatListIcons.Search) }
        hits.isEmpty() -> otherGroups()
        else -> {
            item(key = "hits-head") { SectionHeader("Results", count = hits.size) }
            cardItems(hits, key = { "hit-" + it.id }) { h ->
                ListRow(
                    h.title,
                    subtitle = listOf(h.snippet, h.detail).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { null },
                    icon = OutisIcons.Chat,
                    divider = true,
                    onClick = { onOpen(h.id) },
                )
            }
            otherGroups()
        }
    }
}

private fun LazyListScope.chatSections(
    state: ChatListUiState,
    selectedId: String?,
    vm: ChatListViewModel,
    onOpen: (String) -> Unit,
    foldedDates: Set<String>,
    onFold: (String) -> Unit,
    onLong: (ChatRow) -> Unit,
    onFolderMenu: (String) -> Unit,
) {
    val rows: LazyListScope.(List<ChatRow>, String) -> Unit = { list, prefix ->
        cardItems(list, key = { prefix + it.id }) { r ->
            val flags = RowFlags.of(state, r, selectedId)
            SwipeRow(onArchive = { vm.archive(setOf(r.id)) }, onDelete = { vm.trash(setOf(r.id)) }) {
                SessionRow(r, flags, vm, onOpen = onOpen, onLong = { onLong(r) })
            }
        }
    }
    val chatsFolded = "\u0000chats" in state.collapsed
    if (state.visible.isEmpty() && state.sort != ChatSort.FOLDER) return
    item(key = "chats-head") {
        CollapsibleSectionHeader("Chats", expanded = !chatsFolded, onToggle = { vm.toggleCollapsed("\u0000chats") }, count = state.visible.size,
            action = { NeedsBadge(state.needs["chats"]) })
    }
    if (chatsFolded) return
    if (state.sort == ChatSort.FOLDER) {
        state.groups.forEach { g ->
            val name = g.name ?: "No folder"
            val folded = name in state.collapsed
            item(key = "folder-$name") {
                CollapsibleSectionHeader(name, expanded = !folded, onToggle = { vm.toggleCollapsed(name) }, count = g.rows.size,
                    action = when {
                        g.name == null -> ({ OutisIconButton(ChatListIcons.Trash, contentDescription = "Move all unsorted chats to the Trash", onClick = vm::trashUnsorted, size = 36.dp) })
                        else -> ({ OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { onFolderMenu(g.name) }, size = 36.dp) })
                    })
            }
            if (!folded) rows(g.rows, "f-$name-")
        }
        return
    }
    ChatListLogic.sections(state.visible, byCreated = state.sort == ChatSort.NEWEST).forEach { sec ->
        val folded = sec.label in foldedDates
        item(key = "sec-${sec.label}") {
            CollapsibleSectionHeader(sec.label, expanded = !folded, onToggle = { onFold(sec.label) }, count = if (folded) sec.rows.size else null)
        }
        if (!folded) rows(sec.rows, "s-${sec.label}-")
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SwipeRow(onArchive: () -> Unit, onDelete: () -> Unit, content: @Composable () -> Unit) {
    val state = rememberSwipeToDismissBoxState()
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    val c = MaterialTheme.colorScheme
    SwipeToDismissBox(
        state = state,
        backgroundContent = {
            val dir = state.dismissDirection
            val delete = dir == SwipeToDismissBoxValue.EndToStart
            Row(
                Modifier.fillMaxSize().background(if (delete) c.dangerTint else c.accentTint).padding(horizontal = Space.lg),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = if (delete) Arrangement.End else Arrangement.Start,
            ) {
                Icon(if (delete) ChatListIcons.Trash else ChatListIcons.Archive, null, tint = if (delete) c.error else c.primary)
                Spacer(Modifier.width(Space.sm))
                Text(if (delete) "Move to Trash" else "Archive", color = if (delete) c.error else c.primary)
            }
        },
        onDismiss = { v ->
            when (v) {
                SwipeToDismissBoxValue.StartToEnd -> onArchive()
                SwipeToDismissBoxValue.EndToStart -> onDelete()
                else -> Unit
            }
            scope.launch { state.snapTo(SwipeToDismissBoxValue.Settled) }
        },
    ) { Column(Modifier.background(c.card)) { content() } }
}

/** A chat row: kind icon (agent / chat, fork), name, meta line, running / waiting / new badges. */
@Composable
private fun SessionRow(
    s: ChatRow,
    flags: RowFlags,
    vm: ChatListViewModel,
    onOpen: (String) -> Unit,
    onLong: () -> Unit,
) {
    val selecting = flags.selecting
    val unread = flags.unread
    val meta = listOfNotNull(
        relativeTime(s.activityAt).ifBlank { null },
        s.model?.substringAfterLast('/')?.takeIf { it.isNotBlank() },
        s.persona?.replaceFirstChar { it.uppercase() },
        s.folder?.takeIf { flags.showFolder },
        s.tags.takeIf { it.isNotEmpty() }?.joinToString(" ") { "#$it" },
    ).joinToString(" · ")
    val c = MaterialTheme.colorScheme
    ListRow(
        s.name,
        subtitle = meta.ifBlank { null },
        subtitleLines = 1,
        icon = if (!selecting) chatIcon(s) else null,
        iconTint = c.muted,
        leading = if (selecting) ({
            Checkbox(checked = flags.checked, onCheckedChange = { vm.toggleSelect(s.id) },
                colors = CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.card))
        }) else null,
        selected = flags.selected,
        divider = true,
        trailing = when {
            s.statusBadge != null -> ({ Badge(s.statusBadge!!, tone = s.status?.let { st -> dev.outis.app.feature.status.StatusText.tone(st.state) } ?: if (s.waiting) BadgeTone.Warn else BadgeTone.Accent) })
            unread -> ({ Badge("New", tone = BadgeTone.Success) })
            s.pinned && !selecting -> ({ OutisIconButton(ChatListIcons.Pin, contentDescription = "Unfavourite", onClick = { vm.togglePin(s) }, selected = true, size = 36.dp) })
            s.pinned -> ({ Icon(ChatListIcons.Pin, contentDescription = "Favourite", tint = c.primary, modifier = Modifier.size(14.dp)) })
            else -> null
        },
        onClick = { if (selecting) vm.toggleSelect(s.id) else onOpen(s.id) },
        onLongClick = onLong,
    )
}

/** The web's row icon: a terminal for agent chats, a speech bubble for chat mode, a branch for forks. */
private fun chatIcon(s: ChatRow): ImageVector = when {
    s.name.startsWith("Fork:") || s.name.startsWith("Branch:") -> ChatListIcons.Branch
    s.mode == "chat" -> OutisIcons.Chat
    else -> ChatListIcons.Agent
}

@Composable
private fun RowSheet(row: ChatRow, inProject: Boolean, onDismiss: () -> Unit, onAction: (RowAction) -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = row.name, icon = OutisIcons.Chat) {
        CardGroup(null) {
            RowAction.entries.forEachIndexed { i, a ->
                val (icon, label) = when (a) {
                    RowAction.RENAME -> ChatListIcons.Edit to a.label
                    RowAction.FOLDER -> ChatListIcons.Folder to a.label
                    RowAction.PROJECT -> ChatListIcons.Project to (if (inProject) "Project…" else a.label)
                    RowAction.TAGS -> ChatListIcons.Tag to a.label
                    RowAction.PIN -> ChatListIcons.Pin to if (row.pinned) "Unfavourite" else "Favourite"
                    RowAction.BRANCH -> ChatListIcons.Branch to a.label
                    RowAction.COPY -> ChatListIcons.Copy to a.label
                    RowAction.EXPORT -> ChatListIcons.Share to a.label
                    RowAction.SELECT -> ChatListIcons.Select to a.label
                    RowAction.ARCHIVE -> ChatListIcons.Archive to a.label
                    RowAction.DELETE -> ChatListIcons.Trash to a.label
                }
                ListRow(
                    label,
                    icon = icon,
                    danger = a == RowAction.DELETE,
                    subtitle = if (a == RowAction.DELETE && row.pinned) "Unfavourite before deleting" else null,
                    enabled = !(a == RowAction.DELETE && row.pinned),
                    divider = i < RowAction.entries.lastIndex,
                    onClick = { onAction(a) },
                )
            }
        }
    }
}

@Composable
private fun FolderDialog(row: ChatRow, folders: List<String>, onDismiss: () -> Unit, onPick: (String?) -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Move to folder",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Column(Modifier.fillMaxWidth().heightIn(max = 280.dp).verticalScroll(rememberScrollState())) {
                    RadioRow("No folder", selected = row.folder == null, onClick = { onPick(null) })
                    folders.filter { it != "Automations" }.forEach { f -> RadioRow(f, selected = row.folder == f, onClick = { onPick(f) }) }
                }
                OutisTextField(name, { name = it }, placeholder = "New folder")
            }
        },
        confirmButton = { LinkButton("Move", onClick = { onPick(name.trim()) }, enabled = name.isNotBlank() && name.trim() != "Automations") },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

/** Move to project (chat/sessions.js `buildProjectSubmenu`): "(Leave project)", the projects, "+ New project". */
@Composable
private fun ProjectDialog(row: ChatRow, projects: List<ProjectRow>, onDismiss: () -> Unit, onLeave: () -> Unit, onPick: (ProjectRow) -> Unit, onNew: () -> Unit) {
    val current = projects.firstOrNull { row.id in it.chatIds }?.id ?: row.projectId
    OutisDialog(
        onDismiss = onDismiss,
        title = "Move to project",
        text = {
            Column(Modifier.fillMaxWidth().heightIn(max = 320.dp).verticalScroll(rememberScrollState())) {
                if (current != null) ListRow("(Leave project)", onClick = onLeave)
                projects.forEach { p -> RadioRow(p.name, selected = p.id == current, onClick = { if (p.id != current) onPick(p) }) }
                if (projects.isEmpty()) Text("No projects yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        },
        confirmButton = { LinkButton("+ New project", onClick = onNew) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun TagsDialog(row: ChatRow, known: List<String>, onDismiss: () -> Unit, onSave: (List<String>) -> Unit) {
    var picked by remember { mutableStateOf(row.tags.toSet()) }
    var extra by rememberSaveable { mutableStateOf("") }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Tags",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    (known + row.tags).distinct().forEach { t ->
                        Pill("#$t", selected = t in picked, variant = dev.outis.app.core.ui.components.PillVariant.Toggle, onClick = { picked = if (t in picked) picked - t else picked + t })
                    }
                }
                OutisTextField(extra, { extra = it }, placeholder = "New tags, comma separated", supportingText = "Tags keep a-z, 0-9, / _ -; at most 12.")
            }
        },
        confirmButton = {
            LinkButton("Save", onClick = {
                val more = extra.split(',').map { it.trim().removePrefix("#") }.filter { it.isNotEmpty() }
                onSave((picked + more).toList())
            })
        },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

fun relativeTime(iso: String?): String = dev.outis.app.core.ui.RelTime.of(iso)

private fun copyToClipboard(ctx: Context, label: String, text: String) {
    val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return
    cm.setPrimaryClip(ClipData.newPlainText(label, text))
}

private fun shareText(ctx: Context, title: String, text: String) {
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/markdown"
        putExtra(Intent.EXTRA_SUBJECT, title)
        putExtra(Intent.EXTRA_TEXT, text)
    }
    attempt { ctx.startActivity(Intent.createChooser(send, "Export chat").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

/** A Needs-you count on a sidebar header (notify/needsYou.js `_setBadge` 'header'); [n] = (count, "Label: N, ..."). */
@Composable
private fun NeedsBadge(n: Pair<Int, String>?) {
    if (n == null || n.first <= 0) return
    Badge(if (n.first > 99) "99+" else n.first.toString(), tone = BadgeTone.Warn, modifier = Modifier.semantics { contentDescription = "Needs you: ${n.second}" })
}

/**
 * Rearrange folders (the web's Sort menu > Rearrange and folder drag handles): up / down buttons on touch;
 * the order is the `chat_folders` server pref.
 */
@Composable
private fun RearrangeSheet(folders: List<String>, onMove: (String, Int) -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Rearrange folders", icon = ChatListIcons.Folder, closeButton = true) {
        if (folders.isEmpty()) Text("No folders yet.", Modifier.padding(Space.gutter), color = MaterialTheme.colorScheme.muted)
        else CardGroup(null, footer = "The order is the folder sort's, on every device.") {
            folders.forEachIndexed { i, f ->
                ListRow(
                    f,
                    icon = ChatListIcons.Folder,
                    divider = i < folders.lastIndex,
                    trailing = {
                        Row {
                            OutisIconButton(ChatListIcons.Up, contentDescription = "Move $f up", enabled = i > 0, onClick = { onMove(f, -1) }, size = 36.dp)
                            OutisIconButton(OutisIcons.ChevronDown, contentDescription = "Move $f down", enabled = i < folders.lastIndex, onClick = { onMove(f, 1) }, size = 36.dp)
                        }
                    },
                )
            }
        }
    }
}

/**
 * Manage chats: the web's Library > Chats tab (documents/library.js `_renderChatsGrid`, `_renderChatsChips`): every chat
 * with search, count, sort Recent / Oldest / Most messages / A-Z, folder chips, Select (Archive / Delete / Select
 * all), Tidy and Harvest one chat.
 */
@Composable
private fun ManageChatsView(vm: ChatListViewModel, state: ChatListUiState, m: ManageState, actions: ChatListActions, modifier: Modifier) {
    val rows = ChatListLogic.manageRows(state.rows, m)
    var sheetFor by remember { mutableStateOf<ChatRow?>(null) }
    var harvestPick by remember { mutableStateOf(false) }
    val ctx = LocalContext.current
    androidx.activity.compose.BackHandler(onBack = vm::closeManage)
    Column(modifier.fillMaxSize()) {
        OutisTopBar(title = "Manage chats", onBack = vm::closeManage, windowInsets = WindowInsets(0), subtitle = "${rows.size} chat${if (rows.size == 1) "" else "s"}") {
            OutisIconButton(ChatListIcons.Spark, contentDescription = "Tidy", enabled = state.running == null, onClick = vm::tidy)
            if (!m.selecting) LinkButton("Select", onClick = { vm.manageSelecting(true) })
        }
        SearchField(m.query, vm::manageQuery, Modifier.padding(horizontal = Space.md, vertical = Space.sm), placeholder = "Search chats, models, #tags")
        state.running?.let { label ->
            Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.xxs)) {
                Text("$label…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                androidx.compose.material3.LinearProgressIndicator(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.primary)
            }
        }
        PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Space.md, vertical = Space.xxs)) {
            listOf("recent" to "Recent", "oldest" to "Oldest", "most-messages" to "Most messages", "alpha" to "A-Z").forEach { (k, l) ->
                Pill(l, selected = m.sort == k, onClick = { vm.manageSort(k) })
            }
        }
        val folders = state.rows.mapNotNull { it.folder }.distinct().sortedWith(String.CASE_INSENSITIVE_ORDER)
        if (folders.isNotEmpty()) PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Space.md, vertical = Space.xxs)) {
            Pill("All", selected = m.folder == null, onClick = { vm.manageFolder(null) })
            folders.forEach { f -> Pill(f, selected = m.folder == f, icon = ChatListIcons.Folder, onClick = { vm.manageFolder(if (m.folder == f) null else f) }) }
        }
        PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(start = Space.md, end = Space.md, top = Space.xxs, bottom = Space.sm)) {
            Pill("Harvest a chat", icon = ChatListIcons.Harvest, enabled = state.running == null, onClick = { harvestPick = true })
        }
        LazyColumn(Modifier.weight(1f).fillMaxWidth()) {
            if (rows.isEmpty()) item(key = "empty") {
                if (m.query.isNotBlank() || m.folder != null) EmptyState("No chats match.", actionLabel = "Clear search", onAction = { vm.manageQuery(""); vm.manageFolder(null) }, icon = ChatListIcons.Search)
                else EmptyState("No chats yet.", actionLabel = "New chat", onAction = { vm.closeManage(); actions.onNew() }, icon = OutisIcons.Chat)
            }
            cardItems(rows, key = { "m-" + it.id }) { r ->
                val c = MaterialTheme.colorScheme
                ListRow(
                    r.name,
                    subtitle = listOfNotNull(relativeTime(r.updatedAt).ifBlank { null }, "${r.messageCount} messages", r.model?.substringAfterLast('/'), r.folder,
                        r.tags.takeIf { it.isNotEmpty() }?.joinToString(" ") { "#$it" }).joinToString(" · "),
                    subtitleLines = 1,
                    icon = if (m.selecting) null else chatIcon(r),
                    iconTint = c.muted,
                    leading = if (m.selecting) ({
                        Checkbox(checked = r.id in m.selection, onCheckedChange = { vm.manageSelect(r.id) },
                            colors = CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.card))
                    }) else null,
                    divider = true,
                    trailing = { if (!m.selecting) OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { sheetFor = r }, size = 36.dp) },
                    onClick = { if (m.selecting) vm.manageSelect(r.id) else { vm.closeManage(); actions.onOpen(r.id) } },
                    onLongClick = { vm.manageSelect(r.id) },
                )
            }
            item(key = "bottom") { Spacer(Modifier.size(Space.xl)) }
        }
        if (m.selecting) {
            BulkBar(m.selection.size, onSelectAll = vm::manageSelectAll, onCancel = { vm.manageSelecting(false) }) {
                GhostButton("Archive", small = true, icon = ChatListIcons.Archive, enabled = m.selection.isNotEmpty(), onClick = { vm.manageArchive(m.selection) })
                DangerButton("Move to Trash", small = true, icon = ChatListIcons.Trash, enabled = m.selection.isNotEmpty(), onClick = { vm.manageTrash(m.selection) })
            }
        }
    }
    sheetFor?.let { r ->
        OutisSheet(onDismiss = { sheetFor = null }, title = r.name, icon = OutisIcons.Chat) {
            CardGroup(null) {
                ListRow("Open", icon = OutisIcons.Chat, divider = true, onClick = { sheetFor = null; vm.closeManage(); actions.onOpen(r.id) })
                ListRow("Copy", icon = ChatListIcons.Copy, divider = true, onClick = { sheetFor = null; vm.copyText(r.id, markdown = false) { copyToClipboard(ctx, r.name, it); vm.notice("Chat copied") } })
                ListRow("Harvest", subtitle = "New memories, entities, skills and wiki pages from it", icon = ChatListIcons.Harvest, divider = true, enabled = state.running == null,
                    onClick = { sheetFor = null; vm.harvest(r) })
                ListRow("Archive", icon = ChatListIcons.Archive, divider = true, onClick = { sheetFor = null; vm.archive(setOf(r.id)) })
                ListRow("Move to Trash", icon = ChatListIcons.Trash, danger = true, enabled = !r.pinned, subtitle = if (r.pinned) "Unfavourite before deleting" else null,
                    onClick = { sheetFor = null; vm.trash(setOf(r.id)) })
            }
        }
    }
    if (harvestPick) {
        var q by rememberSaveable { mutableStateOf("") }
        OutisSheet(onDismiss = { harvestPick = false }, title = "Harvest a chat", icon = ChatListIcons.Archive) {
            Text("What it holds that is new goes to memories, entities, skills and the wiki; the chat itself is only archived when nothing is left in it.",
                Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            SearchField(q, { q = it }, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search chats…")
            val pick = state.rows.filter { q.isBlank() || it.name.contains(q, true) }.take(60)
            CardGroup(null) {
                pick.forEachIndexed { i, r -> ListRow(r.name, subtitle = relativeTime(r.activityAt).ifBlank { null }, divider = i < pick.lastIndex, onClick = { harvestPick = false; vm.harvest(r) }) }
            }
        }
    }
}
