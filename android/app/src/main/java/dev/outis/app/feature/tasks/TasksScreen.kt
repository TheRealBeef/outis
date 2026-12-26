package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.minTouch
import dev.outis.app.core.ui.brandBlue
import androidx.compose.foundation.Canvas
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.Text
import androidx.compose.material3.TimePicker
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberDrawerState
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.EuDatePicker
import dev.outis.app.core.ui.rememberEuDatePickerState
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.raised
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId

/** Prefill of the quick-add bar (a tap on an empty calendar slot or day). */
data class QuickAddPrefill(val date: LocalDate? = null, val time: LocalTime? = null, val durationMinutes: Int? = null)

/**
 * The Tasks tab, laid out like TickTick's app: the lists drawer (a column at 840dp+), the current view as
 * collapsible date sections of bordered cards, the pinned quick-add bar, and the task detail sheet (a pane
 * at 840dp+).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TasksRoot(ctx: FeatureContext) {
    val vm: TasksViewModel = viewModel { TasksViewModel(ctx.container) }
    val cal: CalendarViewModel = viewModel { CalendarViewModel(vm) }
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val quick = remember { QuickAddState() }

    var actionItem by remember { mutableStateOf<TodoItem?>(null) }
    var scheduleItem by remember { mutableStateOf<TodoItem?>(null) }
    var showSync by remember { mutableStateOf(false) }
    var listMenu by remember { mutableStateOf<TodoList?>(null) }
    var folderMenu by remember { mutableStateOf<TodoFolder?>(null) }
    var newList by remember { mutableStateOf(false) }
    var taskRuns by remember { mutableStateOf(false) }
    var filterEdit by remember { mutableStateOf<TaskFilter?>(null) }
    var filterNew by remember { mutableStateOf(false) }
    var filterMenu by remember { mutableStateOf<TaskFilter?>(null) }
    var templatesSheet by remember { mutableStateOf(false) }

    LaunchedEffect(ctx.arg) {
        when (val a = TasksArg.parse(ctx.arg)) {
            is TasksArg.Task -> vm.openDetail(a.id)
            is TasksArg.Calendar -> {
                vm.select(TaskSel.Calendar)
                cal.goTo(a.date ?: LocalDate.now())
            }
            is TasksArg.Event -> {
                vm.select(TaskSel.Calendar)
                cal.openEvent(a.uid)
            }
            TasksArg.RecentChanges -> { taskRuns = true }
            is TasksArg.View -> vm.openView(a.key, a.group)
            is TasksArg.QuickAdd -> {
                if (vm.sel == TaskSel.Calendar) vm.select(TaskSel.SMART.first())
                quick.setTitle(a.title)
                quick.focusSeq++
            }
            null -> {}
        }
    }
    dev.outis.app.core.platform.events.OnLiveEvents("tasks", "calendar") { pings ->
        if (vm.onLive(pings, vm.sel == TaskSel.Calendar)) cal.load(quiet = true)
    }
    dev.outis.app.core.platform.events.OnLiveEvents("wiki") { if (vm.sel == TaskSel.Wiki) vm.loadWiki(quiet = true) }
    LaunchedEffect(Unit) {
        vm.notices.collect { n ->
            scope.launch {
                val acted = if (n.trashSource != null) snackbar.trashUndo(n.text, n.trashSource, n.action)
                else snackbar.showSnackbar(n.text, actionLabel = n.action, withDismissAction = n.action == null, duration = if (n.action != null) SnackbarDuration.Long else SnackbarDuration.Short) == SnackbarResult.ActionPerformed
                if (acted) n.onAction?.invoke()
            }
        }
    }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val widthDp = maxWidth.value.toInt()
        val wide = widthDp >= 840
        val drawer = rememberDrawerState(DrawerValue.Closed)
        LaunchedEffect(widthDp) { cal.defaultView(widthDp) }

        val content: @Composable () -> Unit = {
            TasksContent(
                vm = vm, cal = cal, quick = quick, widthDp = widthDp, snackbar = snackbar,
                onMenu = if (wide) null else ({ scope.launch { drawer.open() } }),
                onAction = { actionItem = it },
                onSchedule = { scheduleItem = it },
                onSync = { showSync = true },
                onListMenu = { listMenu = it },
                onOpenWiki = { ctx.openFeature("notes", it) },
                onOpenComingUp = { e ->
                    val known = dev.outis.app.feature.shell.Features.all.map { it.key }.toSet()
                    dev.outis.app.feature.timeline.ComingUp.target(e) { href ->
                        (dev.outis.app.core.platform.DeepLinks.parse(href, known) as? dev.outis.app.core.platform.DeepLink.Feature)?.let { it.key to it.arg }
                    }?.let { (k, a) -> ctx.openFeature(k, a) }
                },
            )
        }
        val nav: @Composable () -> Unit = {
            TaskDrawer(
                vm,
                onPick = { s -> vm.select(s); scope.launch { drawer.close() } },
                onNewList = { newList = true },
                onListMenu = { listMenu = it },
                onFolderMenu = { folderMenu = it },
                onRecentChanges = { taskRuns = true; scope.launch { drawer.close() } },
                onNewFilter = { filterNew = true },
                onTemplates = { templatesSheet = true; scope.launch { drawer.close() } },
                onFilterMenu = { filterMenu = it },
            )
        }
        val detail = vm.detail
        val detailAsPane = wide && detail != null && vm.sel != TaskSel.Calendar
        if (wide) {
            Row(Modifier.fillMaxSize()) {
                Box(Modifier.width(280.dp).fillMaxHeight().background(MaterialTheme.colorScheme.background)) { nav() }
                Box(Modifier.width(dev.outis.app.core.ui.Borders.width).fillMaxHeight().background(MaterialTheme.colorScheme.border))
                Box(Modifier.weight(1f).fillMaxHeight()) { content() }
                if (detailAsPane) {
                    Box(Modifier.width(dev.outis.app.core.ui.Borders.width).fillMaxHeight().background(MaterialTheme.colorScheme.border))
                    Box(Modifier.width(400.dp).fillMaxHeight().background(MaterialTheme.colorScheme.background).statusBarsPadding()) {
                        TaskDetailContent(vm, detail!!, onClose = { vm.closeDetail() }, onOpen = { vm.openDetail(it) }, onOpenEntity = { ctx.openFeature("entities", it) },
                        onOpenWiki = { ctx.openFeature("notes", it) }, onOpenFeature = { k, a -> ctx.openFeature(k, a) })
                    }
                }
            }
        } else {
            ModalNavigationDrawer(drawerState = drawer, gesturesEnabled = drawer.isOpen, drawerContent = {
                ModalDrawerSheet(
                    Modifier.width(300.dp),
                    drawerShape = RectangleShape,
                    drawerContainerColor = MaterialTheme.colorScheme.background,
                    drawerTonalElevation = 0.dp,
                    windowInsets = WindowInsets(0),
                ) { nav() }
            }) { content() }
        }
        if (detail != null && !detailAsPane) {
            OutisSheet(onDismiss = { vm.closeDetail() }, scrollable = false) {
                TaskDetailContent(vm, detail, onClose = { vm.closeDetail() }, onOpen = { vm.openDetail(it) }, onOpenEntity = { ctx.openFeature("entities", it) },
                        onOpenWiki = { ctx.openFeature("notes", it) }, onOpenFeature = { k, a -> ctx.openFeature(k, a) })
            }
        }
    }

    actionItem?.let { item ->
        RowActionSheet(vm, item, onDismiss = { actionItem = null }, onSchedule = { actionItem = null; scheduleItem = item })
    }
    scheduleItem?.let { item -> ScheduleSheet(vm, item, onDismiss = { scheduleItem = null }) }
    if (showSync) SyncSheet(vm, onDismiss = { showSync = false })
    listMenu?.let { l -> ListMenuSheet(vm, l, onDismiss = { listMenu = null }) }
    folderMenu?.let { f -> FolderMenuSheet(vm, f, onDismiss = { folderMenu = null }) }
    if (taskRuns) TaskRunsSheet(vm, onDismiss = { taskRuns = false })
    if (templatesSheet) TemplatesSheet(vm, setOf("task", "list"), onDismiss = { templatesSheet = false })
    if (filterNew || filterEdit != null) FilterEditorSheet(vm, filterEdit, onDismiss = { filterNew = false; filterEdit = null })
    filterMenu?.let { f -> FilterMenuSheet(vm, f, onEdit = { filterMenu = null; filterEdit = f }, onDismiss = { filterMenu = null }) }
    if (newList) NewListDialog(vm.isNotesView, onDismiss = { newList = false }) { name, kind -> newList = false; vm.newList(name, kind) }
}

@Composable
private fun TasksContent(
    vm: TasksViewModel,
    cal: CalendarViewModel,
    quick: QuickAddState,
    widthDp: Int,
    snackbar: SnackbarHostState,
    onMenu: (() -> Unit)?,
    onAction: (TodoItem) -> Unit,
    onSchedule: (TodoItem) -> Unit,
    onSync: () -> Unit,
    onListMenu: (TodoList) -> Unit,
    onOpenWiki: (String) -> Unit = {},
    onOpenComingUp: (dev.outis.app.feature.timeline.TimelineEntry) -> Unit = {},
) {
    var searching by remember { mutableStateOf(false) }
    val isCal = vm.sel == TaskSel.Calendar
    Scaffold(
        topBar = {
            Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).statusBarsPadding()) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (onMenu != null) {
                        Spacer(Modifier.width(Space.xs))
                        OutisIconButton(OutisIcons.Menu, contentDescription = "Lists", onClick = onMenu)
                    }
                    OutisTopBar(
                        title = vm.sel.title,
                        modifier = Modifier.weight(1f),
                        windowInsets = WindowInsets(0),
                        divider = false,
                    ) {
                        if (!isCal && vm.sel != TaskSel.Wiki && vm.sel != TaskSel.Stats) {
                            OutisIconButton(if (searching) OutisIcons.Cross else TasksIcons.Search, if (searching) "Close search" else "Search", onClick = {
                                if (searching) vm.search("")
                                searching = !searching
                            })
                        }
                        OutisIconButton(if (isCal) TasksIcons.ListIcon else TasksIcons.Calendar, if (isCal) "Task lists" else "Calendar",
                            onClick = { vm.select(if (isCal) TaskSel.SMART.first() else TaskSel.Calendar) })
                        if (!isCal && vm.sel != TaskSel.Stats) EntityFilterButton(vm)
                        if (!isCal) ViewMenuButton(vm)
                        SyncIconButton(vm, onSync)
                        (vm.sel as? TaskSel.ListSel)?.let { s ->
                            OutisIconButton(TasksIcons.More, "More actions", onClick = { onListMenu(vm.lists.firstOrNull { it.id == s.list.id } ?: s.list) })
                        }
                    }
                }
                if (searching && !isCal) {
                    SearchField(vm.query, { vm.search(it) }, placeholder = "Search tasks",
                        modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs))
                }
                vm.entity?.takeIf { !isCal }?.let { e ->
                    PillRow {
                        Pill(e.second, variant = PillVariant.Input, icon = TasksIcons.Entity, selected = true, onRemove = { vm.setEntityFilter(null) })
                    }
                }
                SyncBanner(vm, onSync)
                OutisDivider()
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
        contentWindowInsets = WindowInsets(0),
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().imePadding()) {
            Box(Modifier.weight(1f).fillMaxWidth()) {
                if (isCal) {
                    CalendarScreen(cal, vm, widthDp, onCreate = { quick.prefill(it) })
                } else if (vm.sel == TaskSel.Stats) {
                    StatsPane(vm, onOpenList = { id -> vm.lists.firstOrNull { it.id == id }?.let { vm.select(TaskSel.ListSel(it)) } })
                } else if (vm.sel == TaskSel.Wiki) {
                    WikiPane(vm, onOpenWiki)
                } else {
                    TaskListPane(vm, onAction, onSchedule, onOpenComingUp, onOpenWiki)
                }
            }
            if (vm.selecting && !isCal && vm.sel != TaskSel.Wiki) {
                SelectionBar(vm, vm.items.data.orEmpty().map { it.id })
            } else if (vm.sel != TaskSel.Wiki && vm.sel != TaskSel.Stats && (!isCal || cal.view != CalView.YEAR)) {
                val today = LocalDate.now()
                QuickAddBar(vm, quick, defaultDate = if (isCal) cal.selectedDay else vm.defaultQuickAddDate(today))
            }
        }
    }
}

@Composable
private fun SyncIconButton(vm: TasksViewModel, onClick: () -> Unit) {
    val s = vm.sync
    val tint = when {
        s == null || !s.configured -> MaterialTheme.colorScheme.muted
        !s.lastError.isNullOrBlank() -> MaterialTheme.colorScheme.error
        else -> MaterialTheme.colorScheme.onSurface
    }
    OutisIconButton(TasksIcons.Sync, contentDescription = "TickTick sync", onClick = onClick, tint = tint)
}

/** List / tag colours come from TickTick: only plain hex is used (tasks/util.js `hexColor`). */
internal fun hexColor(value: String?): Color? {
    val v = value?.trim().orEmpty()
    if (!Regex("^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8}|[0-9a-fA-F]{3})$").matches(v)) return null
    val hex = v.removePrefix("#").let { if (it.length == 3) it.map { c -> "$c$c" }.joinToString("") else it }
    val n = hex.toLong(16)
    return if (hex.length == 6) Color(0xFF000000 or n) else Color(((n and 0xFF) shl 24) or (n shr 8))
}

/** Priority colours as the web (18-todos.css prio-*): high = accent (--red), medium = warn, low = brand blue, none = muted. */
@Composable
internal fun priorityColor(p: String?): Color? = when (p) {
    "high" -> MaterialTheme.colorScheme.accent
    "medium" -> MaterialTheme.colorScheme.warn
    "low" -> MaterialTheme.colorScheme.brandBlue
    else -> null
}

// ── the task list ───────────────────────────────────────────────

/** A section key: a date section, a kanban section, or the folded Completed one. */
private const val COMPLETED_KEY = "completed"

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TaskListPane(vm: TasksViewModel, onAction: (TodoItem) -> Unit, onSchedule: (TodoItem) -> Unit,
                         onOpenComingUp: (dev.outis.app.feature.timeline.TimelineEntry) -> Unit = {},
                         onOpenWiki: (String) -> Unit = {}) {
    val st = vm.items
    val comingUpShown = ComingUpSection.shown(vm.sel, vm.query)
    val coming = rememberComingUp(vm.outis, comingUpShown)
    val data = st.data
    val folded = remember { mutableStateMapOf<String, Boolean>() }
    var sectionMenu by remember { mutableStateOf<TodoColumn?>(null) }
    var addSection by remember { mutableStateOf(false) }
    val viewKey = vm.sel.title
    PullToRefreshBox(isRefreshing = st.loading && data != null, onRefresh = { vm.refresh() }, modifier = Modifier.fillMaxSize()) {
        when {
            data == null && st.loading -> LoadingState(label = "Loading tasks")
            data == null && st.error != null -> ErrorState(st.error, onRetry = { vm.loadItems() })
            else -> {
                val list = data.orEmpty()
                val today = LocalDate.now()
                val opts = vm.options
                val derived = remember(list, today, vm.sel, vm.isNotesView, opts, vm.lists) {
                    val ids = list.map { it.id }.toSet()
                    val top = TasksView.sortItems(list.filter { it.parentId == null || it.parentId !in ids }, opts.sort)
                    val groups = TasksView.groupItems(top, opts.group, vm.lists, today)?.map { RowGroup(it.key, it.title, it.rows) }
                        ?: groupRows(vm, top, today)
                    val childrenOf = list.filter { it.parentId != null && it.parentId in ids }.groupBy { it.parentId!! }
                    fun withChildren(rows: List<TodoItem>): List<TodoItem> {
                        val out = mutableListOf<TodoItem>()
                        fun add(r: TodoItem) { out += r; childrenOf[r.id].orEmpty().forEach(::add) }
                        rows.forEach(::add)
                        return out.distinctBy { it.id }
                    }
                    ListDerived(
                        subCount = list.groupingBy { it.parentId }.eachCount(),
                        top = top,
                        groups = groups,
                        nested = TasksFormat.nest(list).associate { it.first.id to it.second },
                        expanded = groups.associate { it.key to withChildren(it.rows) },
                        withChildren = ::withChildren,
                    )
                }
                val subCount = derived.subCount
                val top = derived.top
                val groups = derived.groups
                val nested = derived.nested
                fun withChildren(rows: List<TodoItem>): List<TodoItem> = derived.withChildren(rows)
                val mixed = vm.sel !is TaskSel.ListSel
                val syncOn = vm.sync?.configured == true
                val own = opts.group == "auto"
                // Board for any view (TasksBoard.kt); it wins over the list's sort / group
                val board = vm.boardOn && vm.query.isBlank()
                val timeline = own && (vm.sel as? TaskSel.ListSel)?.list?.viewMode == "timeline" && vm.query.isBlank()
                val picking = vm.selecting
                val order = derived.expanded.values.flatten().map { it.id }
                if (board) {
                    BoardPane(vm, top, today, subCount, withChildren = { withChildren(it) }, nested = nested, onAction = onAction,
                        onSectionMenu = { sectionMenu = it }, onAddSection = { addSection = true })
                } else if (opts.group == TasksView.MATRIX) {
                    Column(Modifier.fillMaxSize()) {
                        PlanDayCard(vm, onOpen = { vm.openDetail(it) })
                        MatrixPane(vm, groups.map { TasksView.Group(it.key, it.title, it.rows) }, today, picking, onAction, Modifier.weight(1f))
                    }
                } else if (timeline) {
                    TimelinePane(top, today, onOpen = { vm.openDetail(it.id) })
                } else
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                    if (vm.plan != null) item("plan") { PlanDayCard(vm, onOpen = { vm.openDetail(it) }) }
                    if (st.error != null) item("err") { ErrorState(st.error, onRetry = { vm.loadItems() }) }
                    if (top.isEmpty()) item("empty") {
                        EmptyState(
                            if (vm.query.isNotBlank()) "No tasks match." else if (vm.isNotesView) "No notes here." else "No tasks here.",
                            body = if (vm.query.isBlank()) "Add one in the bar below." else null,
                            icon = smartIcon((vm.sel as? TaskSel.Smart)?.view ?: "list"),
                        )
                    }
                    groups.forEach { g ->
                        val key = "$viewKey:${g.key}"
                        val open = folded[key] != true
                        if (g.title != null) item("h:${g.key}") {
                            CollapsibleSectionHeader(
                                g.title, expanded = open, onToggle = { folded[key] = open }, count = g.rows.size,
                                action = g.column?.let { col -> { OutisIconButton(TasksIcons.More, "More actions", onClick = { sectionMenu = col }, size = 32.dp) } },
                            )
                        }
                        if (open) {
                            val rows = derived.expanded[g.key] ?: withChildren(g.rows)
                            cardItems(rows, key = { "${g.key}:" + it.id }) { item ->
                                val row = @Composable {
                                    TaskRow(
                                        item, subCount[item.id] ?: 0, today, showList = mixed, depth = nested[item.id] ?: 0, syncOn = syncOn,
                                        onClick = { if (picking) vm.togglePick(item.id) else vm.openDetail(item.id) },
                                        onLongClick = { if (picking) vm.pickRange(order, item.id) else onAction(item) },
                                        onToggle = { if (item.isWontDo) vm.setWontDo(item, false) else vm.complete(item) }, onOpenWiki = onOpenWiki,
                                        picked = if (picking) item.id in vm.picked else null,
                                    )
                                }
                                if (picking) row() else SwipeRow(item, onComplete = { vm.complete(item) }, onSchedule = { onSchedule(item) }) { row() }
                            }
                        }
                    }
                    if (comingUpShown) comingUpItems(coming, folded, "$viewKey:${ComingUpSection.KEY}", onOpenComingUp)
                    if (vm.hasCompletedSection) {
                        val key = "$viewKey:$COMPLETED_KEY"
                        val open = folded[key] == false
                        val done = vm.completed
                        item("h:done") {
                            CollapsibleSectionHeader("Completed", expanded = open, count = done?.data?.size, onToggle = {
                                folded[key] = open
                                if (!open && vm.completed == null) vm.loadCompleted()
                            })
                        }
                        if (open) {
                            when {
                                done == null || (done.loading && done.data == null) -> item("done-load") { LoadingState() }
                                done.data == null && done.error != null -> item("done-err") { ErrorState(done.error, onRetry = { vm.loadCompleted() }) }
                                done.data.isNullOrEmpty() -> item("done-empty") { dev.outis.app.core.ui.components.CardGroup(null) { EmptyState("No completed tasks.") } }
                                else -> {
                                    cardItems(done.data, key = { "done:" + it.id }) { item ->
                                        TaskRow(item, 0, today, showList = mixed, depth = 0, syncOn = syncOn,
                                            onClick = { vm.openDetail(item.id) }, onLongClick = { onAction(item) }, onToggle = { vm.complete(item, false) }, onOpenWiki = onOpenWiki)
                                    }
                                    if (vm.completedMore) item("done-more") {
                                        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                                            GhostButton("Show more", onClick = { vm.loadCompleted(more = true) }, small = true, loading = done.loading, enabled = !done.loading)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    sectionMenu?.let { col -> SectionMenuSheet(vm, col, onDismiss = { sectionMenu = null }) }
    if (addSection) NameDialog("Add section", placeholder = "Section name", confirm = "Add", onDismiss = { addSection = false }) { addSection = false; vm.addSection(it) }
}

/** Tasks' Coming up section: open goals and deadlines of entities, projects and pages (not tasks), in the dated smart views. */
internal object ComingUpSection {
    const val KEY = "coming_up"
    const val TITLE = "Coming up"
    /** Smart views that show it. */
    val VIEWS = setOf("today", "upcoming", "all")

    fun shown(sel: TaskSel, query: String): Boolean = query.isBlank() && sel is TaskSel.Smart && sel.view in VIEWS
}

private class ComingUpState {
    var entries by mutableStateOf<List<dev.outis.app.feature.timeline.TimelineEntry>?>(null)
    var error by mutableStateOf<String?>(null)
    var reload by androidx.compose.runtime.mutableIntStateOf(0)
}

@Composable
private fun rememberComingUp(api: dev.outis.app.core.network.OutisApi, enabled: Boolean): ComingUpState {
    val st = remember { ComingUpState() }
    LaunchedEffect(enabled, st.reload) {
        if (!enabled) return@LaunchedEffect
        dev.outis.app.core.ui.attempt { dev.outis.app.feature.timeline.TimelineApi(api).upcoming() }
            .onSuccess { st.entries = it; st.error = null }
            .onFailure { st.error = "Couldn't load Coming up. " + it.userMessage("Could not load") }
    }
    dev.outis.app.core.platform.events.OnLive(dev.outis.app.core.platform.events.LiveRefresh.TIMELINE) { if (enabled) st.reload++ }
    return st
}

private fun androidx.compose.foundation.lazy.LazyListScope.comingUpItems(
    st: ComingUpState,
    folded: MutableMap<String, Boolean>,
    key: String,
    onOpen: (dev.outis.app.feature.timeline.TimelineEntry) -> Unit,
) {
    val list = st.entries
    if (list.isNullOrEmpty() && st.error == null) return
    val open = folded[key] != true
    item("h:${ComingUpSection.KEY}") {
        CollapsibleSectionHeader(ComingUpSection.TITLE, expanded = open, onToggle = { folded[key] = open }, count = list?.size)
    }
    if (!open) return
    st.error?.let { err -> item("cu-err") { ErrorState(err, onRetry = { st.reload++ }) } }
    cardItems(list.orEmpty(), key = { "cu:" + it.id + ":" + it.subject?.id }) { e ->
        ListRow(
            dev.outis.app.feature.timeline.TimelineLogic.title(e),
            subtitle = dev.outis.app.feature.timeline.ComingUp.subtitle(e),
            subtitleLines = 1,
            icon = OutisIcons.Milestone,
            iconTint = MaterialTheme.colorScheme.muted,
            trailing = if (e.overdue) ({ Badge("Overdue", tone = BadgeTone.Error) }) else null,
            onClick = { onOpen(e) },
        )
    }
}

private class RowGroup(val key: String, val title: String?, val rows: List<TodoItem>, val column: TodoColumn? = null)

/** Date sections for dated views (a board list draws [BoardPane] instead); Inbox, Notes and Completed views flat. */
/** Per-list derived rows of [TaskListPane]. */
private class ListDerived(
    val subCount: Map<String?, Int>,
    val top: List<TodoItem>,
    val groups: List<RowGroup>,
    val nested: Map<String, Int>,
    val expanded: Map<String, List<TodoItem>>,
    val withChildren: (List<TodoItem>) -> List<TodoItem>,
)

private fun groupRows(vm: TasksViewModel, rows: List<TodoItem>, today: LocalDate): List<RowGroup> {
    val view = (vm.sel as? TaskSel.Smart)?.view
    if (TasksWiki.flatView(view) || vm.isNotesView) return listOf(RowGroup("all", null, rows))
    return TasksFormat.sections(rows, today).map { (s, r) -> RowGroup(s.name, s.label, r) }
}

/** The section menu (tasks/index.js `_laneMenu`): Rename, Move left / right, Delete (Undo; locked once in TickTick). */
@Composable
private fun SectionMenuSheet(vm: TasksViewModel, col: TodoColumn, onDismiss: () -> Unit) {
    var rename by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = col.name, icon = TasksIcons.Board) {
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            ListRow("Rename", icon = TasksIcons.Pencil, divider = true, onClick = { rename = true })
            ListRow("Move up", icon = TasksIcons.ArrowUp, divider = true, onClick = { vm.moveSection(col, true); onDismiss() })
            ListRow("Move down", icon = TasksIcons.ArrowDownLine, divider = true, onClick = { vm.moveSection(col, false); onDismiss() })
            ListRow(
                "Delete section", icon = TasksIcons.Trash, danger = true, enabled = !col.synced,
                subtitle = if (col.synced) "In TickTick already: TickTick cannot delete sections" else null,
                onClick = { if (!col.synced) { vm.deleteSection(col); onDismiss() } },
            )
        }
    }
    if (rename) NameDialog("Rename section", col.name, placeholder = "Section name", onDismiss = { rename = false }) { rename = false; vm.renameSection(col, it); onDismiss() }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SwipeRow(item: TodoItem, onComplete: () -> Unit, onSchedule: () -> Unit, content: @Composable () -> Unit) {
    if (item.isNote) { content(); return }
    val state = rememberSwipeToDismissBoxState()
    val scope = rememberCoroutineScope()
    SwipeToDismissBox(
        state = state,
        backgroundContent = {
            val dir = state.dismissDirection
            val complete = dir == SwipeToDismissBoxValue.StartToEnd
            Row(
                Modifier.fillMaxSize().background(if (complete) MaterialTheme.colorScheme.accentTint else MaterialTheme.colorScheme.raised).padding(horizontal = Space.lg),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = if (complete) Arrangement.Start else Arrangement.End,
            ) {
                if (dir != SwipeToDismissBoxValue.Settled) {
                    Icon(if (complete) OutisIcons.Check else TasksIcons.Calendar, null, tint = MaterialTheme.colorScheme.accent)
                    Spacer(Modifier.width(Space.sm))
                    Text(if (complete) (if (item.isOpen) "Complete" else "Uncomplete") else "Schedule", style = MaterialTheme.typography.bodyMedium)
                }
            }
        },
        onDismiss = { v ->
            when (v) {
                SwipeToDismissBoxValue.StartToEnd -> onComplete()
                SwipeToDismissBoxValue.EndToStart -> onSchedule()
                else -> {}
            }
            scope.launch { state.snapTo(SwipeToDismissBoxValue.Settled) }
        },
    ) { Box(Modifier.background(MaterialTheme.colorScheme.card)) { content() } }
}

/**
 * One task row (TickTick): round priority checkbox, title, and on the right the compact meta TickTick keeps on
 * the title line (repeat / reminder / sync icons, the list name when the view mixes lists, the date: error colour
 * overdue, accent today), with subtask / checklist progress there too (TickTick's "0/2"). A second line only for tags.
 * "Waiting to sync" shows only when [syncOn] (TickTick connected); a row is never tall for nothing.
 * Subtasks indent by [depth].
 */
@Composable
internal fun TaskRow(
    item: TodoItem,
    subtasks: Int,
    today: LocalDate,
    showList: Boolean,
    onClick: () -> Unit,
    onLongClick: (() -> Unit)?,
    onToggle: () -> Unit,
    depth: Int = 0,
    syncOn: Boolean = false,
    onOpenWiki: ((String) -> Unit)? = null,
    /** multi-select; non-null shows a selection box instead of the checkbox. */
    picked: Boolean? = null,
) {
    val zone = ZoneId.systemDefault()
    val done = !item.isOpen
    val c = MaterialTheme.colorScheme
    val due = TasksFormat.rowDue(item, today, zone)
    val dueColor = when (TasksFormat.dueTone(item, today)) {
        TasksFormat.DueTone.OVERDUE -> c.error
        TasksFormat.DueTone.TODAY -> c.accent
        TasksFormat.DueTone.LATER -> c.muted
    }
    val failed = item.hasConflict || !item.syncError.isNullOrBlank()
    val pending = syncOn && !item.syncPending.isNullOrBlank()
    val listName = item.list?.takeIf { showList && it.isNotBlank() }
    val progress = subtasks > 0 || item.checklist.isNotEmpty()
    val wikiPath = item.wiki?.path?.takeIf { it.isNotBlank() }
    val mirrored = syncOn && item.mirrored
    val planning = item.pinned || item.isBlocked || (item.estimateMinutes ?: 0) > 0
    val inline = progress || failed || pending || listName != null || due != null || item.reminders.isNotEmpty() || !item.repeat.isNullOrBlank() || wikiPath != null || mirrored || planning
    val second = item.tags.isNotEmpty()
    Column(Modifier.fillMaxWidth()) {
    ListRow(
        title = item.title.ifBlank { "(untitled)" },
        modifier = Modifier.padding(start = Space.lg * depth),
        onClick = onClick,
        onLongClick = onLongClick,
        struck = item.isWontDo,
        leading = {
            when {
                picked != null -> Icon(if (picked) TasksIcons.Picked else TasksIcons.Unpicked, if (picked) "Selected" else "Not selected",
                    Modifier.size(Dimens.icon), tint = if (picked) c.primary else c.muted)
                item.isNote -> Icon(TasksIcons.Note, null, Modifier.size(Dimens.icon), tint = c.muted)
                else -> PriorityCheckBox(done, item.priority, item.title, onToggle)
            }
        },
        trailing = if (inline) ({
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (planning) PlanningMeta(item)
                if (wikiPath != null) WikiBadge(onOpenWiki?.let { open -> { open(wikiPath) } })
                if (mirrored) MetaIcon(TasksIcons.Mirrored, "Mirrored to TickTick")
                if (subtasks > 0) Meta(TasksIcons.Checklist, "$subtasks subtask" + if (subtasks == 1) "" else "s")
                if (item.checklist.isNotEmpty()) Meta(TasksIcons.Checklist, "${item.checklist.count { it.done }}/${item.checklist.size}")
                if (!item.repeat.isNullOrBlank()) MetaIcon(TasksIcons.Repeat, "Repeats")
                if (item.reminders.isNotEmpty()) MetaIcon(TasksIcons.Bell, "Has reminders")
                if (failed) MetaIcon(OutisIcons.Warning, "Not synced", c.error)
                else if (pending) MetaIcon(TasksIcons.Sync, "Waiting to sync")
                if (listName != null) Text(
                    listName, style = OutisText.meta, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.widthIn(max = Dimens.row * 2),
                )
                if (due != null) Text(due, style = OutisText.meta, color = if (done) c.muted else dueColor, maxLines = 1)
            }
        }) else null,
    )
    if (second) {
        Row(
            Modifier.fillMaxWidth().clickable(onClick = onClick).padding(start = Space.lg * depth + Space.md + Dimens.controlSmall + Space.md, end = Space.md, bottom = Space.sm),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(Space.sm),
        ) {
            item.tags.take(3).forEach { Badge(it, tone = BadgeTone.Neutral) }
            if (item.tags.size > 3) Text("+${item.tags.size - 3}", style = OutisText.meta, color = c.muted)
        }
    }
    }
}

@Composable
internal fun PriorityCheckBox(done: Boolean, priority: String?, title: String, onToggle: () -> Unit) {
    val ring = priorityColor(priority) ?: MaterialTheme.colorScheme.muted
    val tick = MaterialTheme.colorScheme.card
    val label = (if (done) "Uncomplete " else "Complete ") + title
    Box(
        Modifier.clickable(onClickLabel = label, role = Role.Checkbox, onClick = onToggle)
            .semantics { contentDescription = label }
            .minTouch()
            .size(Dimens.controlSmall).clip(CircleShape),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(Dimens.icon)) {
            val w = 1.6.dp.toPx()
            if (done) {
                drawCircle(ring.copy(alpha = 0.6f), radius = size.minDimension / 2)
                val p = androidx.compose.ui.graphics.Path().apply {
                    moveTo(size.width * 0.28f, size.height * 0.52f)
                    lineTo(size.width * 0.44f, size.height * 0.68f)
                    lineTo(size.width * 0.74f, size.height * 0.36f)
                }
                drawPath(p, tick, style = Stroke(width = w * 1.2f, cap = StrokeCap.Round))
            } else {
                drawCircle(ring, radius = size.minDimension / 2 - w / 2, style = Stroke(width = w))
                if (priority != null && priority != "none") drawCircle(ring.copy(alpha = 0.14f), radius = size.minDimension / 2 - w)
            }
        }
    }
}

@Composable
private fun Meta(icon: ImageVector, text: String, color: Color = MaterialTheme.colorScheme.muted) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, Modifier.size(12.dp), tint = color)
        Spacer(Modifier.width(Space.xxs))
        Text(text, style = OutisText.meta, color = color, maxLines = 1)
    }
}

@Composable
private fun MetaIcon(icon: ImageVector, description: String, tint: Color = MaterialTheme.colorScheme.muted) {
    Icon(icon, description, Modifier.size(12.dp), tint = tint)
}

// ── board ───────────────────────────────────────────────────────

/** The board of any view ([TaskBoardView]): lanes by the view's Group by (a list: its sections and "Add section";
 * other views: lists), long-press drag between lanes and inside one, "Add task" per lane. */
@Composable
private fun BoardPane(
    vm: TasksViewModel,
    top: List<TodoItem>,
    today: LocalDate,
    subCount: Map<String?, Int>,
    withChildren: (List<TodoItem>) -> List<TodoItem>,
    nested: Map<String, Int>,
    onAction: (TodoItem) -> Unit,
    onSectionMenu: (TodoColumn) -> Unit,
    onAddSection: () -> Unit,
) {
    val mode = vm.boardMode
    val list = (vm.sel as? TaskSel.ListSel)?.list
    val done = vm.boardDone
    val lanes = remember(top, mode, vm.columns, vm.lists, vm.boardClosed, done, today) {
        TaskBoard.lanes(mode, top, vm.columns, vm.lists, vm.boardClosed, today, done)
    }
    var addIn by remember { mutableStateOf<TaskBoard.Lane?>(null) }
    val picking = vm.selecting
    val syncOn = vm.sync?.configured == true
    TaskBoardView(
        lanes,
        dragEnabled = !picking,
        rowsOf = { l -> withChildren(l.rows).map { it to (nested[it.id] ?: 0) } },
        onDrop = { d, l -> vm.boardDrop(d, l) },
        onLongPress = onAction,
        onAdd = { addIn = it },
        laneAction = { l -> l.column?.let { col -> { OutisIconButton(TasksIcons.More, "More actions", onClick = { onSectionMenu(col) }, size = 32.dp) } } },
        trailing = if (mode == TaskBoard.SECTION && list != null) ({ GhostButton("Add section", onClick = onAddSection, icon = OutisIcons.Plus) }) else null,
    ) { item, depth, _ ->
        TaskRow(item, subCount[item.id] ?: 0, today, showList = list == null && mode != TaskBoard.LIST, depth = depth, syncOn = syncOn,
            onClick = { if (picking) vm.togglePick(item.id) else vm.openDetail(item.id) },
            onLongClick = if (picking) ({ vm.togglePick(item.id) }) else null,
            onToggle = { if (item.isWontDo) vm.setWontDo(item, false) else vm.complete(item) },
            picked = if (picking) item.id in vm.picked else null)
    }
    addIn?.let { lane ->
        NameDialog("Add task to ${lane.name}", placeholder = "Task", confirm = "Add", onDismiss = { addIn = null }) { addIn = null; vm.addInBoardLane(it, lane) }
    }
}

/** "Move to section" in the long-press sheet of a board task. */
@Composable
private fun SectionPickRows(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    ListRow("No section", icon = TasksIcons.Board, selected = item.columnId == null || vm.columns.none { it.id == item.columnId }, divider = vm.columns.isNotEmpty(),
        onClick = { vm.moveToSection(item, null, "No section"); onDismiss() })
    vm.columns.forEachIndexed { i, col ->
        ListRow(col.name, icon = TasksIcons.Board, selected = col.id == item.columnId, divider = i < vm.columns.size - 1,
            onClick = { vm.moveToSection(item, col.id, col.name); onDismiss() })
    }
}

/** "Not connected to TickTick" with Connect and a close that sticks; a sync problem when connected (tasks/index.js:292-318). */
@Composable
private fun SyncBanner(vm: TasksViewModel, onConnect: () -> Unit) {
    val s = vm.sync ?: return
    val pad = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)
    when {
        !s.configured && !vm.bannerHidden -> Banner(
            "Not connected to TickTick: tasks stay in Outis until you connect.", pad, icon = TasksIcons.Sync,
            actionLabel = "Connect TickTick", onAction = onConnect, onDismiss = { vm.hideBanner() },
        )
        s.configured && !s.lastError.isNullOrBlank() -> Banner("Sync problem: ${s.lastError}", pad, tone = BannerTone.Warn, actionLabel = "Details", onAction = onConnect)
    }
}

/** The view menu: Sort and group, Select tasks, Plan my day (Today). */
@Composable
private fun ViewMenuButton(vm: TasksViewModel) {
    if (TasksView.key(vm.sel) == null) return
    var menu by remember { mutableStateOf(false) }
    var sheet by remember { mutableStateOf(false) }
    var groupSheet by remember { mutableStateOf(false) }
    Box {
        OutisIconButton(TasksIcons.ViewOptions, "View options", onClick = { menu = true }, selected = !vm.options.isDefault)
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            if (TaskBoard.offered(vm.sel)) {
                DropdownMenuItem(text = { Text(if (vm.boardOn) "Show as list" else "Show as board") }, leadingIcon = { Icon(TasksIcons.Board, null) },
                    onClick = { menu = false; vm.toggleBoard() })
            }
            if (vm.boardOn) DropdownMenuItem(text = { Text("Group the board by...") }, leadingIcon = { Icon(TasksIcons.Board, null) },
                onClick = { menu = false; groupSheet = true })
            if (!vm.boardOn) DropdownMenuItem(text = { Text("Sort and group...") }, leadingIcon = { Icon(TasksIcons.ViewOptions, null) }, onClick = { menu = false; sheet = true })
            DropdownMenuItem(text = { Text(if (vm.selecting) "Stop selecting" else "Select tasks") }, leadingIcon = { Icon(TasksIcons.Select, null) },
                onClick = { menu = false; if (vm.selecting) vm.endSelect() else vm.startSelect() })
            if (PlanDay.offered(vm.sel, vm.query, vm.entity != null)) {
                DropdownMenuItem(text = { Text("Plan my day") }, leadingIcon = { Icon(TasksIcons.Plan, null) }, enabled = vm.plan?.busy != true,
                    onClick = { menu = false; vm.startPlan() })
            }
        }
    }
    if (sheet) ViewOptionsSheet(vm, onDismiss = { sheet = false })
    if (groupSheet) BoardGroupSheet(vm, onDismiss = { groupSheet = false })
}

/** The web's entity filter button ("Only tasks linked to an entity", tasks/index.js:408-447). */
@Composable
private fun EntityFilterButton(vm: TasksViewModel) {
    var open by remember { mutableStateOf(false) }
    OutisIconButton(TasksIcons.Entity, "Filter by entity", onClick = { open = true }, selected = vm.entity != null)
    if (open) {
        var q by remember { mutableStateOf("") }
        var found by remember { mutableStateOf<List<Pair<String, String>>?>(null) }
        LaunchedEffect(q) {
            kotlinx.coroutines.delay(250)
            found = vm.searchEntities(q)
        }
        OutisSheet(onDismiss = { open = false }, title = "Only tasks linked to...", icon = TasksIcons.Entity, actions = {
            if (vm.entity != null) LinkButton("Show all tasks", onClick = { vm.setEntityFilter(null); open = false })
        }) {
            SearchField(q, { q = it }, placeholder = "Search entities", modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs))
            val f = found
            when {
                f == null -> LoadingState()
                f.isEmpty() -> EmptyState(if (q.isBlank()) "No entities yet." else "No entity matches.")
                else -> OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                    f.take(30).forEachIndexed { i, e ->
                        ListRow(e.second, icon = TasksIcons.Entity, selected = vm.entity?.first == e.first, divider = i < minOf(f.size, 30) - 1,
                            onClick = { vm.setEntityFilter(e); open = false })
                    }
                }
            }
        }
    }
}

// ── sheets ──────────────────────────────────────────────────────

/** Long-press: every row action without a hover (tasks/index.js:864-923 `_rowMenuItems`). */
@Composable
private fun RowActionSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit, onSchedule: () -> Unit) {
    var page by remember { mutableStateOf("main") }
    var newTag by remember { mutableStateOf("") }
    var saveTpl by remember { mutableStateOf(false) }
    if (saveTpl) { SaveTemplateDialog(vm, "task", item.id, item.title, onDismiss = { saveTpl = false; onDismiss() }); return }
    OutisSheet(onDismiss = onDismiss, title = item.title.ifBlank { "(untitled)" }) {
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            when (page) {
                "main" -> {
                    if (!item.isNote) {
                        ListRow(if (item.isOpen) "Complete" else "Uncomplete", icon = if (item.isOpen) OutisIcons.Check else OutisIcons.Back, divider = true,
                            onClick = { vm.complete(item); onDismiss() })
                        ListRow("Schedule...", icon = TasksIcons.Calendar, divider = true, onClick = onSchedule)
                        ListRow(if (item.isWontDo) "Reopen" else "Won't do", icon = if (item.isWontDo) OutisIcons.Back else TasksIcons.WontDo, divider = true,
                            onClick = { vm.setWontDo(item, !item.isWontDo); onDismiss() })
                        ListRow("Priority", icon = TasksIcons.Flag, iconTint = priorityColor(item.priority) ?: MaterialTheme.colorScheme.muted,
                            meta = TasksFormat.priorityLabel(item.priority), chevron = true, divider = true, onClick = { page = "priority" })
                    }
                    val onBoard = (vm.sel as? TaskSel.ListSel)?.list?.let { it.viewMode == "kanban" && it.id == item.listId } == true
                    if (onBoard && !item.isNote) ListRow("Move to section...", icon = TasksIcons.Board,
                        meta = vm.columns.firstOrNull { it.id == item.columnId }?.name ?: "No section", chevron = true, divider = true, onClick = { page = "section" })
                    ListRow("Move to list...", icon = TasksIcons.ListIcon, meta = item.list, chevron = true, divider = true, onClick = { page = "list" })
                    ListRow("Tags...", icon = TasksIcons.Tag, chevron = true, divider = true, onClick = { page = "tags" })
                    if (!item.isNote && (vm.options.group == TasksView.MATRIX || (vm.boardOn && vm.boardMode == TaskBoard.MATRIX))) ListRow("Move to quadrant...", icon = TasksIcons.Matrix,
                        meta = TasksView.MATRIX_LANES.firstOrNull { it.first == TasksView.quadrant(item, java.time.LocalDate.now()) }?.second,
                        chevron = true, divider = true, onClick = { page = "quadrant" })
                    if (item.isOpen) ListRow(if (item.pinned) "Unpin" else "Pin to top", icon = TasksIcons.Pin, divider = true,
                        onClick = { vm.setPinned(item, !item.pinned); onDismiss() })
                    ListRow("Select", icon = TasksIcons.Select, divider = true, onClick = { vm.startSelect(item.id); onDismiss() })
                    ListRow("Duplicate", icon = TasksIcons.Copy, divider = true, onClick = { vm.duplicate(item); onDismiss() })
                    if (!item.isNote) ListRow("Save as template", icon = TasksIcons.Template, divider = true, onClick = { saveTpl = true })
                    ListRow("Move to Trash", icon = TasksIcons.Trash, danger = true, onClick = { vm.delete(item); onDismiss() })
                }
                "priority" -> TasksFormat.PRIORITIES.reversed().forEachIndexed { i, (v, l) ->
                    ListRow(l, icon = TasksIcons.Flag, iconTint = priorityColor(v) ?: MaterialTheme.colorScheme.muted, selected = item.priority == v,
                        divider = i < TasksFormat.PRIORITIES.size - 1, onClick = {
                            if (v != item.priority) vm.patch(item.id, TasksApi.body("priority" to v))
                            onDismiss()
                        })
                }
                "section" -> SectionPickRows(vm, item, onDismiss)
                "quadrant" -> QuadrantPickRows(vm, item, onDismiss)
                "list" -> vm.taskLists(item.isNote).forEach { l ->
                    ListRow(if (l.isInbox) "Inbox" else l.name, leading = { ListGlyph(l) }, selected = l.id == item.listId, divider = true, onClick = {
                        if (l.id != item.listId) vm.patch(item.id, TasksApi.body("list" to l.id), "Moved to ${l.name}")
                        onDismiss()
                    })
                }
                "tags" -> {
                    val has = item.tags.toSet()
                    vm.knownTags().forEach { t ->
                        ListRow("#$t", icon = TasksIcons.Tag, selected = t in has, divider = true, onClick = {
                            vm.patch(item.id, TasksApi.body("tags" to if (t in has) item.tags - t else item.tags + t))
                            onDismiss()
                        })
                    }
                    Row(Modifier.padding(Space.md), verticalAlignment = Alignment.CenterVertically) {
                        OutisTextField(newTag, { newTag = it }, placeholder = "New tag", modifier = Modifier.weight(1f))
                        Spacer(Modifier.width(Space.sm))
                        PrimaryButton("Add", onClick = {
                            val t = newTag.trim().removePrefix("#")
                            if (t.isNotEmpty() && t !in has) vm.patch(item.id, TasksApi.body("tags" to item.tags + t))
                            onDismiss()
                        }, enabled = newTag.isNotBlank(), small = true)
                    }
                }
            }
        }
    }
}

/** Swipe left / "Schedule...": Today, Tomorrow, Next week, a picked date, or Clear date (tasks/index.js:878-883). */
@Composable
private fun ScheduleSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    val zone = ZoneId.systemDefault()
    val today = LocalDate.now()
    var pick by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = "Schedule", icon = TasksIcons.Calendar) {
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            ListRow("Today", icon = TasksIcons.Sun, divider = true, onClick = { vm.schedule(item, TasksFormat.dueOn(item, today, zone), "Due today"); onDismiss() })
            ListRow("Tomorrow", icon = TasksIcons.Sunrise, divider = true, onClick = { vm.schedule(item, TasksFormat.dueOn(item, today.plusDays(1), zone), "Due tomorrow"); onDismiss() })
            ListRow("Next week", icon = TasksIcons.Week, divider = true, onClick = { vm.schedule(item, TasksFormat.dueOn(item, today.plusDays(7), zone), "Due next week"); onDismiss() })
            ListRow("Pick date...", icon = TasksIcons.Calendar, divider = item.hasDate, onClick = { pick = true })
            if (item.hasDate) ListRow("Clear date", icon = OutisIcons.Cross, onClick = { vm.schedule(item, TasksFormat.CLEAR_DATE, "Moved to Unscheduled"); onDismiss() })
        }
    }
    if (pick) {
        DatePick(CalParse.date(item.day) ?: today, onDismiss = { pick = false }) { d ->
            pick = false
            vm.schedule(item, TasksFormat.dueOn(item, d, zone), "Rescheduled")
            onDismiss()
        }
    }
}

/**
 * The date sheet (TickTick's date picker): quick days, the month, then time and length rows.
 * [onPick] gets the day, an optional time and an optional length.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WhenSheet(
    initialDate: LocalDate,
    initialTime: LocalTime?,
    initialMinutes: Int?,
    onDismiss: () -> Unit,
    onClear: (() -> Unit)?,
    title: String = "Date",
    onPick: (LocalDate, LocalTime?, Int?) -> Unit,
) {
    val today = LocalDate.now()
    val state = rememberEuDatePickerState(initialDate)
    var time by remember { mutableStateOf(initialTime) }
    var minutes by remember { mutableStateOf(initialMinutes) }
    var timePick by remember { mutableStateOf(false) }
    var lenMenu by remember { mutableStateOf(false) }
    fun picked(): LocalDate = state.selectedDateMillis?.let(DateText::pickerDay) ?: initialDate
    fun setDay(d: LocalDate) { state.selectedDateMillis = DateText.pickerMillis(d) }
    OutisSheet(onDismiss = onDismiss, title = title, icon = TasksIcons.Calendar, actions = {
        if (onClear != null) LinkButton("Clear", onClick = onClear)
    }) {
        PillRow {
            listOf("Today" to today, "Tomorrow" to today.plusDays(1), "Next week" to today.plusDays(7)).forEach { (l, d) ->
                Pill(l, selected = picked() == d, onClick = { setDay(d) })
            }
        }
        EuDatePicker(state, plain = true)
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            ListRow("Time", icon = TasksIcons.Clock, meta = time?.toString() ?: "None", divider = time != null, onClick = { timePick = true },
                trailing = if (time != null) ({ OutisIconButton(OutisIcons.Cross, "Clear time", onClick = { time = null; minutes = null }, size = 32.dp) }) else null)
            if (time != null) Box {
                ListRow("Length", icon = TasksIcons.Clock, meta = minutes?.let { TasksFormat.durationLabel(it) } ?: "None", chevron = true, onClick = { lenMenu = true })
                DropdownMenu(lenMenu, onDismissRequest = { lenMenu = false }) {
                    DropdownMenuItem(text = { Text("No length") }, onClick = { minutes = null; lenMenu = false })
                    TasksFormat.DURATIONS.forEach { m -> DropdownMenuItem(text = { Text(TasksFormat.durationLabel(m)) }, onClick = { minutes = m; lenMenu = false }) }
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.End) {
            GhostButton("Cancel", onClick = onDismiss, small = true)
            Spacer(Modifier.width(Space.sm))
            PrimaryButton("Done", onClick = { onPick(picked(), time, if (time != null) minutes else null) }, small = true)
        }
    }
    if (timePick) TimePick(time ?: LocalTime.of(9, 0), onDismiss = { timePick = false }) { time = it; timePick = false }
}

/**
 * The TickTick card (static/js/settings/ticktick.js; Settings > Integrations > TickTick and Settings >
 * Tasks on the web): status line, paste the API token (Connect / Replace token), Disconnect with Undo, Undo
 * disconnect while the token waits, Sync every, Sync now, and Task reminders (automatic / on / off, Reset).
 */
@Composable
internal fun SyncSheet(vm: TasksViewModel, onDismiss: () -> Unit) {
    val s = vm.sync
    var token by remember { mutableStateOf("") }
    var intervalMenu by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.loadReminders() }
    val until = s?.disconnectedUntil?.takeIf { s.configured.not() }?.let { iso ->
        CalParse.localDateTime(iso, ZoneId.systemDefault())?.toLocalTime()?.withSecond(0)?.toString()
    }
    OutisSheet(onDismiss = onDismiss, title = "TickTick sync", icon = TasksIcons.Sync) {
        Text(
            TasksFormat.syncStatusLine(s, until, s?.lastPullAt?.let { relTime(it) }),
            style = MaterialTheme.typography.bodySmall,
            color = if (!s?.lastError.isNullOrBlank()) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(start = Space.gutter, end = Space.gutter, top = Space.md, bottom = Space.xs),
        )
        SectionHeader("API token")
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(
                token, { token = it }, placeholder = "Paste your TickTick API token",
                supportingText = "TickTick > Settings > Account > API token. Optional: your tasks and lists sync both ways.",
                visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth(),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                PrimaryButton(if (s?.configured == true) "Replace token" else "Connect", onClick = { vm.connect(token); token = "" },
                    loading = vm.syncBusyCard, small = true)
                if (s?.configured == true) DangerButton("Disconnect", onClick = { vm.disconnect() }, small = true, enabled = !vm.syncBusyCard)
                if (until != null) GhostButton("Undo disconnect", onClick = { vm.reconnect() }, small = true, enabled = !vm.syncBusyCard)
            }
            vm.syncMsg?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        }
        SectionHeader("Sync")
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            val every = s?.intervalMinutes ?: 2
            Box {
                ListRow("Sync every", icon = TasksIcons.Clock, meta = TasksFormat.SYNC_INTERVALS.firstOrNull { it.first == every }?.second ?: "$every min",
                    chevron = true, divider = true, enabled = s != null, onClick = { intervalMenu = true })
                DropdownMenu(intervalMenu, onDismissRequest = { intervalMenu = false }) {
                    TasksFormat.SYNC_INTERVALS.forEach { (m, l) ->
                        DropdownMenuItem(text = { Text(l) }, onClick = { intervalMenu = false; vm.setSyncInterval(m) })
                    }
                }
            }
            ListRow(if (vm.syncing) "Syncing..." else "Sync now", icon = TasksIcons.Sync, enabled = s?.configured == true && !vm.syncing,
                onClick = { vm.syncNow() })
        }
        SectionHeader("Task reminders")
        val value = vm.remindersValue
        val allowed = s?.remindersAllowed == true && vm.notifySaved != null
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            dev.outis.app.core.ui.components.SwitchRow(
                "Task reminders", s?.reminders == true,
                { on -> vm.setReminders(kotlinx.serialization.json.JsonPrimitive(on)) },
                subtitle = TasksFormat.remindersLine(value, s) + " A notification when a task's reminder is due, on the channels picked on Settings > Notifications.",
                enabled = allowed && !vm.syncBusyCard,
                divider = allowed && value != "auto",
            )
            if (allowed && value != "auto") {
                ListRow("Reset to automatic", subtitle = "Reminders on until TickTick is connected, then its apps remind you.", icon = OutisIcons.Back,
                    onClick = { vm.setReminders(kotlinx.serialization.json.JsonPrimitive("auto")) })
            }
        }
        Spacer(Modifier.height(Space.lg))
    }
}

internal fun relTime(iso: String): String {
    val t = CalParse.localDateTime(iso, ZoneId.systemDefault()) ?: return iso
    return dev.outis.app.core.ui.RelTime.of(t.atZone(ZoneId.systemDefault()).toInstant())
}

// ── pickers ─────────────────────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DatePick(initial: LocalDate, onDismiss: () -> Unit, onPick: (LocalDate) -> Unit) {
    val state = rememberEuDatePickerState(initial)
    DatePickerDialog(
        onDismissRequest = onDismiss,
        confirmButton = {
            LinkButton("OK", onClick = {
                state.selectedDateMillis?.let { onPick(DateText.pickerDay(it)) } ?: onDismiss()
            })
        },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    ) { EuDatePicker(state) }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TimePick(initial: LocalTime, onDismiss: () -> Unit, onPick: (LocalTime) -> Unit) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val state = rememberTimePickerState(initial.hour, initial.minute, is24Hour = true)
    OutisDialog(
        onDismiss = onDismiss,
        title = null,
        confirmButton = { LinkButton("OK", onClick = { onPick(LocalTime.of(state.hour, state.minute)) }) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
        text = { TimePicker(state) },
    )
}

internal fun JsonObject.isEmptyBody(): Boolean = isEmpty()
