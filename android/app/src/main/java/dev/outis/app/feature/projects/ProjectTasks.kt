package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import dev.outis.app.core.ui.muted
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import dev.outis.app.core.platform.events.LiveRefresh
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.toast
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.tasks.TaskBoard
import dev.outis.app.feature.tasks.TaskBoardView
import dev.outis.app.feature.tasks.TaskRow
import dev.outis.app.feature.tasks.TasksApi
import dev.outis.app.feature.tasks.TasksIcons
import dev.outis.app.feature.tasks.TodoColumn
import dev.outis.app.feature.tasks.TodoItem
import dev.outis.app.feature.tasks.TodoList
import dev.outis.app.feature.tasks.userMessage
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.ZoneId

/** List / Board and Group by of one project's Tasks tab, kept per project on this device. */
private const val PREFS = "project_tasks"

/** A project's Tasks tab (web static/js/tasks/projectTasks.js): the tasks linked to it (open, then a folded
 * Done), tick to complete, tap to open in Tasks, "Add a task to this project" links the new one. Board: lanes by
 * status (default), section (tasks share one list with sections), list, priority or date; long-press drag
 * between lanes sets the field (Undo), inside one the order. Reloads on `tasks` pings. [footer] goes on after the list;
 * [showLast] > 0 scrolls to the first of its last that many items, once. */
@Composable
internal fun ProjectTasksTab(ctx: FeatureContext, pid: String, readOnly: Boolean, snack: SnackbarHostState, showLast: Int = 0, onShown: () -> Unit = {},
                             footer: androidx.compose.foundation.lazy.LazyListScope.() -> Unit = {}) {
    val api = remember { TasksApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    val prefs = remember { ctx.container.appContext.getSharedPreferences(PREFS, android.content.Context.MODE_PRIVATE) }
    var board by remember(pid) { mutableStateOf(prefs.getBoolean("board:$pid", false)) }
    var group by remember(pid) { mutableStateOf(prefs.getString("group:$pid", null)) }
    var items by remember(pid) { mutableStateOf<List<TodoItem>?>(null) }
    var error by remember(pid) { mutableStateOf<String?>(null) }
    var lists by remember { mutableStateOf<List<TodoList>>(emptyList()) }
    var columns by remember { mutableStateOf<List<TodoColumn>>(emptyList()) }
    var reload by remember { mutableIntStateOf(0) }
    var doneOpen by remember { mutableStateOf(false) }
    var addIn by remember { mutableStateOf<TaskBoard.Lane?>(null) }
    var title by remember { mutableStateOf("") }
    var groupMenu by remember { mutableStateOf(false) }
    val zone = ZoneId.systemDefault()

    LaunchedEffect(pid, board, reload) {
        attempt {
            val got = api.items("all", project = pid)
            val shared = TaskBoard.sharedList(got)
            val ls = if (board) api.lists() else lists
            val cols = if (board && shared != null) attempt { api.columns(shared) }.getOrDefault(emptyList()) else emptyList()
            Triple(got, ls, cols)
        }.onSuccess { (got, ls, cols) -> items = got; lists = ls; columns = cols; error = null }
            .onFailure { error = it.userMessage("Couldn't load the tasks") }
    }
    OnLive(LiveRefresh.TASKS) { reload++ }
    val listState = androidx.compose.foundation.lazy.rememberLazyListState()
    LaunchedEffect(showLast, items != null) {
        if (showLast <= 0 || items == null) return@LaunchedEffect
        board = false
        androidx.compose.runtime.withFrameNanos { }
        val total = androidx.compose.runtime.snapshotFlow { listState.layoutInfo.totalItemsCount }.first { it >= showLast }
        listState.scrollToItem(total - showLast)
        onShown()
    }

    val all = items
    val shared = all?.let { TaskBoard.sharedList(it) }
    val mode = TaskBoard.projectMode(group, shared, columns.isNotEmpty())
    val today = LocalDate.now()

    fun toast(text: String, undo: (suspend () -> Unit)? = null) {
        snack.toast(scope, text, if (undo != null) "Undo" else null) { undo?.invoke(); reload++ }
    }

    fun add(text: String, lane: TaskBoard.Lane? = null) {
        val t = text.trim()
        if (t.isEmpty()) return
        val body = if (lane != null) TaskBoard.addBody(t, mode, lane, shared, null, null, today, project = pid)
        else TasksApi.body("title" to t, "project" to pid, "list" to shared)
        scope.launch {
            attempt { api.create(body) }.onSuccess { reload++ }.onFailure { toast(it.userMessage("Not added")) }
        }
    }

    fun complete(item: TodoItem) {
        scope.launch {
            val r = if (item.isWontDo) attempt { api.wontDo(item.id, false) } else attempt { api.complete(item.id, item.isOpen) }
            r.onFailure { toast(it.userMessage("Not changed")) }
            reload++
        }
    }

    fun onDrop(d: TaskBoard.Drop, lane: TaskBoard.Lane) {
        val item = all?.firstOrNull { it.id == d.id } ?: return
        val patch = if (d.kind == TaskBoard.STATUS) null else TaskBoard.dropPatch(item, d.from, d.to, d.kind, today, zone)
        if (d.kind != TaskBoard.STATUS) items = all.let { TaskBoard.applyLocal(it, d, patch) }
        scope.launch {
            attempt {
                when {
                    d.kind == TaskBoard.STATUS && d.to == TaskBoard.DONE -> api.complete(item.id, true)
                    d.kind == TaskBoard.STATUS && d.to == TaskBoard.WONT_DO -> api.wontDo(item.id, true)
                    patch != null -> api.update(item.id, patch)
                }
                if (d.ids.size > 1) api.orderItems(d.ids)
            }.onSuccess {
                val moved = "Moved \"${item.title}\" to ${lane.name}"
                when {
                    d.kind == TaskBoard.STATUS && d.to == TaskBoard.DONE -> toast(moved) { attempt { api.complete(item.id, false) } }
                    d.kind == TaskBoard.STATUS && d.to == TaskBoard.WONT_DO -> toast(moved) { attempt { api.wontDo(item.id, false) } }
                    patch != null -> { val undo = TaskBoard.undoPatch(item, patch); toast(moved) { attempt { api.update(item.id, undo) } } }
                }
            }.onFailure { toast(it.userMessage("Not moved")) }
            reload++
        }
    }

    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("My tasks", style = MaterialTheme.typography.titleSmall)
            Text(all?.count { it.isOpen }?.takeIf { it > 0 }?.let { "$it left" }.orEmpty(), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            OutisIconButton(if (board) TasksIcons.ListIcon else TasksIcons.Board, if (board) "Show as list" else "Show as board", onClick = {
                board = !board
                prefs.edit().putBoolean("board:$pid", board).apply()
            })
            if (board) Box {
                val choices = TaskBoard.PROJECT_GROUPS.filter { it.first != TaskBoard.SECTION || (shared != null && columns.isNotEmpty()) }
                GhostButton(choices.firstOrNull { it.first == mode }?.second ?: "By status", onClick = { groupMenu = true }, small = true)
                DropdownMenu(groupMenu, onDismissRequest = { groupMenu = false }) {
                    choices.forEach { (k, l) ->
                        DropdownMenuItem(text = { Text(l) }, onClick = {
                            groupMenu = false
                            group = k
                            prefs.edit().putString("group:$pid", k).apply()
                        })
                    }
                }
            }
        }
        if (!readOnly) {
            OutisTextField(
                title, { title = it },
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
                placeholder = "Add a task to this project",
                leadingIcon = OutisIcons.Plus,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { add(title); title = "" }),
            )
        }
        when {
            board && !all.isNullOrEmpty() -> {
                val open = all.filter { it.isOpen }
                val closed = all.filterNot { it.isOpen }
                val lanes = remember(all, mode, columns, lists) { TaskBoard.lanes(mode, open, columns, lists, closed, today) }
                TaskBoardView(
                    lanes,
                    dragEnabled = !readOnly,
                    rowsOf = { l -> l.rows.map { it to 0 } },
                    onDrop = ::onDrop,
                    onLongPress = { ctx.openFeature("tasks", it.id) },
                    modifier = Modifier.weight(1f),
                    onAdd = if (readOnly) null else ({ addIn = it }),
                ) { item, _, _ ->
                    TaskRow(item, 0, today, showList = mode != TaskBoard.LIST, onClick = { ctx.openFeature("tasks", item.id) }, onLongClick = null,
                        onToggle = { if (!readOnly) complete(item) })
                }
            }
            else -> {
                val open = all.orEmpty().filter { it.isOpen }
                val done = all.orEmpty().filterNot { it.isOpen }
                LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = listState, contentPadding = PaddingValues(bottom = Space.xl)) {
                    if (open.isEmpty()) item("empty") {
                        when {
                            all == null && error != null -> ErrorState(error!!, onRetry = { reload++ })
                            all == null -> LoadingState(label = "Loading the tasks")
                            all.isEmpty() -> EmptyState("No tasks linked yet.", body = "Link one from its Project field in Tasks, or add one here.", icon = TasksIcons.Board)
                            else -> EmptyState("No open tasks.")
                        }
                    }
                    cardItems(open, key = { "o:" + it.id }) { item ->
                        TaskRow(item, 0, today, showList = true, onClick = { ctx.openFeature("tasks", item.id) }, onLongClick = null,
                            onToggle = { if (!readOnly) complete(item) })
                    }
                    if (done.isNotEmpty()) {
                        item("h:done") { CollapsibleSectionHeader("Done", expanded = doneOpen, onToggle = { doneOpen = !doneOpen }, count = done.size) }
                        if (doneOpen) cardItems(done, key = { "d:" + it.id }) { item ->
                            TaskRow(item, 0, today, showList = true, onClick = { ctx.openFeature("tasks", item.id) }, onLongClick = null,
                                onToggle = { if (!readOnly) complete(item) })
                        }
                    }
                    footer()
                }
            }
        }
    }
    addIn?.let { lane ->
        NameDialog("Add task to ${lane.name}", placeholder = "Task", confirm = "Add", onDismiss = { addIn = null }) { addIn = null; add(it, lane) }
    }
}
