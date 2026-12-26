package dev.outis.app.feature.workspace

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.humanSize
import kotlinx.coroutines.launch

/** What takes space below a folder, biggest first (web: workspace/space.js, without the chart). */
@Composable
internal fun SpaceScreen(
    api: WorkspaceApi,
    snack: SnackbarHostState,
    start: String,
    readOnly: Boolean,
    onBack: () -> Unit,
    onOpen: (String) -> Unit,
    onTrash: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var path by rememberSaveable { mutableStateOf(start) }
    var state by remember { mutableStateOf<Load<WsSpace>>(Load.Loading) }
    var round by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var actions by remember { mutableStateOf<WsSpaceNode?>(null) }

    LaunchedEffect(path, round) {
        val fresh = refreshing
        if (!fresh) state = Load.Loading
        state = loadOf { api.space(path, fresh = fresh) }
        refreshing = false
    }
    fun up() { if (path == start || path.isEmpty()) onBack() else path = WorkspacePath.parent(path) }
    BackHandler { up() }

    fun trash(n: WsSpaceNode, sameDisk: Boolean) {
        scope.runAction({ snack.toast(scope, it) }) {
            val ch = api.delete(listOf(n.path))
            round++
            scope.launch {
                val after = if (sameDisk) "The space is freed when the Trash is emptied." else "It is on the app's own disk until the Trash is emptied."
                val r = snack.showSnackbar("${n.name} (${humanSize(n.size)}) moved to the Trash. $after",
                    actionLabel = if (ch.undo.isNotEmpty()) "Undo" else null, duration = SnackbarDuration.Long)
                if (r == SnackbarResult.ActionPerformed) {
                    attempt { api.undo(ch.undo) }.onFailure { snack.toast(scope, it.userText()) }
                    round++
                }
            }
        }
    }

    Scaffold(
        topBar = { OutisTopBar(if (path.isEmpty()) "Space" else "Space: ${WorkspacePath.name(path)}", icon = OutisIcons.HardDrive, onBack = { up() }) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            PillRow {
                WorkspacePath.crumbs(path).forEach { (cp, label) ->
                    Pill(label, selected = cp == path, icon = FileIcons.Folder, onClick = { path = cp })
                }
            }
            LoadBox(state = state, refreshing = refreshing, onRefresh = { refreshing = true; round++ }) { s ->
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.sm)) {
                    item { Summary(s, onTrash) }
                    cardItems(s.tree.children, key = { it.path }) { n ->
                        SpaceRow(
                            title = n.name,
                            detail = listOfNotNull(
                                if (n.unreadable) "not readable" else share(n.size, s.size),
                                if (n.isFolder && !n.unreadable) fileCount(n.files) else null,
                                n.rebuild?.let { if (it.unsure) "build output?" else "can be rebuilt" },
                                if (n.partial) "incomplete" else null,
                            ).joinToString(" · "),
                            size = if (n.unreadable) "?" else humanSize(n.size),
                            part = part(n.size, s.size),
                            kind = n.kind,
                            onClick = { if (n.isFolder && !n.unreadable && !n.hidden) path = n.path else actions = n },
                            onLongClick = { actions = n },
                        )
                    }
                    s.tree.smaller?.let { r ->
                        item { SpaceRow("${r.count} more, each small", fileCount(r.files), humanSize(r.size), part(r.size, s.size), "other") }
                    }
                    s.tree.unlisted?.let { r ->
                        item { SpaceRow("Hidden, linked or private files", fileCount(r.files), humanSize(r.size), part(r.size, s.size), "other") }
                    }
                    if (s.files == 0 && s.tree.children.isEmpty()) item { Note("No files here.") }
                }
            }
        }
    }

    actions?.let { n ->
        OutisSheet(onDismiss = { actions = null }, title = n.name, subtitle = humanSize(n.size)) {
            if (!n.hidden) SheetAction(FileIcons.Folder, "Open in Files") { actions = null; onOpen(if (n.isFolder) n.path else WorkspacePath.parent(n.path)) }
            if (!readOnly && (!n.hidden || n.removable)) SheetAction(FileIcons.Trash, "Move to Trash", danger = true) {
                actions = null
                val t = (state as? Load.Ok)?.value?.trash
                if (t?.copies == true) snack.toast(scope, "Moving ${humanSize(n.size)} to the Trash. The files are copied there first, so a big folder can take minutes.")
                trash(n, t?.sameDisk != false)
            }
        }
    }
}

private fun part(size: Long, total: Long): Float = if (total > 0) (size.toFloat() / total).coerceIn(0f, 1f) else 0f

private fun share(size: Long, total: Long): String {
    val p = part(size, total) * 100
    return if (size > 0 && p < 1f) "<1%" else "${Math.round(p)}%"
}

private fun fileCount(n: Int): String = "$n file${if (n == 1) "" else "s"}"

@Composable
private fun Note(text: String) {
    Text(text, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

@Composable
private fun Summary(s: WsSpace, onTrash: () -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Text(
            "${if (s.partial) "At least " else ""}${humanSize(s.size)} in ${fileCount(s.files)}",
            Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
            style = MaterialTheme.typography.titleMedium,
        )
        s.disk?.let { Note("${humanSize(it.free)} free of ${humanSize(it.total)} on this disk") }
        if (s.partial) Note("Too much to measure in one go, so sizes are incomplete. Open a folder to measure only that one.")
        val left = listOfNotNull(
            s.leftOut.unreadable.takeIf { it > 0 }?.let { "$it folder${if (it == 1) "" else "s"} that could not be read" },
            s.leftOut.denied.takeIf { it > 0 }?.let { "$it private folder${if (it == 1) "" else "s"}" },
            s.leftOut.links.takeIf { it > 0 }?.let { "$it link${if (it == 1) "" else "s"}" },
        )
        if (left.isNotEmpty()) Note("Not counted: ${left.joinToString(", ")}.")
        if (s.trash.items > 0) {
            val kept = if (s.trash.keepDays > 0) ", or ${s.trash.keepDays} day${if (s.trash.keepDays == 1) "" else "s"} after deletion" else ""
            Note("Trash holds ${humanSize(s.trash.size)} in ${s.trash.items} item${if (s.trash.items == 1) "" else "s"}. " +
                (if (s.trash.sameDisk) "The space is freed when the Trash is emptied" else "It sits on the app's own disk until the Trash is emptied") + "$kept.")
            GhostButton("Open Trash", small = true, modifier = Modifier.padding(horizontal = Space.gutter), onClick = onTrash)
        }
    }
}

@Composable
private fun SpaceRow(title: String, detail: String, size: String, part: Float, kind: String, onClick: (() -> Unit)? = null, onLongClick: (() -> Unit)? = null) {
    Column(Modifier.fillMaxWidth()) {
        ListRow(title = title, subtitle = detail, icon = FileIcons.forKind(kind), iconTint = MaterialTheme.colorScheme.muted, meta = size,
            onClick = onClick, onLongClick = onLongClick)
        LinearProgressIndicator(progress = { part }, modifier = Modifier.fillMaxWidth().padding(start = Space.gutter, end = Space.gutter, bottom = Space.xs))
    }
}
