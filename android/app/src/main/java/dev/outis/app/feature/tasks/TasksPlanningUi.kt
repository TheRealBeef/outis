package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.clickOrLongPress
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import java.time.LocalDate
import java.time.LocalTime

/** Tasks parity screens (sort / group, multi-select bar, saved filters, Plan my day, matrix, planning fields). */

// ── sort and group ──────────────────────────────────────────────

@Composable
internal fun ViewOptionsSheet(vm: TasksViewModel, onDismiss: () -> Unit) {
    val cur = vm.options
    OutisSheet(onDismiss = onDismiss, title = "Sort and group", icon = TasksIcons.ViewOptions) {
        SectionHeader("Sort")
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            TasksView.SORTS.forEachIndexed { i, (k, l) ->
                RadioRow(l, cur.sort == k, onClick = { vm.setViewOptions(sort = k) }, divider = i < TasksView.SORTS.size - 1)
            }
        }
        SectionHeader("Group")
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            TasksView.GROUPS.forEachIndexed { i, (k, l) ->
                RadioRow(l, cur.group == k, onClick = { vm.setViewOptions(group = k); onDismiss() },
                    subtitle = when (k) {
                        "auto" -> "This view's own sections"
                        TasksView.MATRIX -> "Urgent (due by tomorrow) against important (high or medium priority)"
                        else -> null
                    },
                    divider = i < TasksView.GROUPS.size - 1)
            }
        }
        Text("Pinned tasks stay on top in every sort.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.md))
    }
}

// ── multi-select ────────────────────────────────────────────────

/** The batch bar in place of quick add while selecting (multiSelect.js bar): count, Complete, Due, Trash, More, Done. */
@Composable
internal fun SelectionBar(vm: TasksViewModel, order: List<String>) {
    var more by remember { mutableStateOf(false) }
    var due by remember { mutableStateOf(false) }
    val n = vm.picked.size
    val on = n > 0
    Column(Modifier.fillMaxWidth()) {
        OutisDivider()
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.xs, vertical = Space.xs).navigationBarsPadding(), verticalAlignment = Alignment.CenterVertically) {
            OutisIconButton(OutisIcons.Cross, "Stop selecting", onClick = { vm.endSelect() })
            Text(if (on) "$n selected" else "Select tasks", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
            OutisIconButton(OutisIcons.Check, "Complete", onClick = { vm.batch(TasksBatch.COMPLETE) }, enabled = on)
            OutisIconButton(TasksIcons.Calendar, "Set the due date", onClick = { due = true }, enabled = on)
            OutisIconButton(TasksIcons.Trash, "Move to Trash", onClick = { vm.batch(TasksBatch.TRASH) }, enabled = on)
            OutisIconButton(TasksIcons.More, "More actions", onClick = { more = true })
        }
    }
    if (due) DatePick(LocalDate.now(), onDismiss = { due = false }) { d -> due = false; vm.batch(TasksBatch.DUE, d.toString()) }
    if (more) BatchMoreSheet(vm, order, onDismiss = { more = false })
}

@Composable
private fun BatchMoreSheet(vm: TasksViewModel, order: List<String>, onDismiss: () -> Unit) {
    var page by remember { mutableStateOf("main") }
    var newTag by remember { mutableStateOf(false) }
    val on = vm.picked.isNotEmpty()
    OutisSheet(onDismiss = onDismiss, title = if (on) "${vm.picked.size} selected" else "Select tasks", icon = TasksIcons.Select) {
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            when (page) {
                "main" -> {
                    ListRow("Select all", icon = TasksIcons.Picked, divider = true, onClick = { vm.pickAll(order); onDismiss() })
                    ListRow("Won't do", icon = TasksIcons.WontDo, enabled = on, divider = true, onClick = { vm.batch(TasksBatch.WONT_DO); onDismiss() })
                    ListRow("Duplicate", icon = TasksIcons.Copy, enabled = on, divider = true, onClick = { vm.batch(TasksBatch.DUPLICATE); onDismiss() })
                    ListRow("Move to list...", icon = TasksIcons.ListIcon, chevron = true, enabled = on, divider = true, onClick = { page = "list" })
                    ListRow("Priority...", icon = TasksIcons.Flag, chevron = true, enabled = on, divider = true, onClick = { page = "priority" })
                    ListRow("Add tag...", icon = TasksIcons.Tag, chevron = true, enabled = on, onClick = { page = "tag" })
                }
                "list" -> vm.taskLists(false).forEachIndexed { i, l ->
                    ListRow(if (l.isInbox) "Inbox" else l.name, leading = { ListGlyph(l) }, divider = i < vm.taskLists(false).size - 1,
                        onClick = { vm.batch(TasksBatch.LIST, l.id); onDismiss() })
                }
                "priority" -> TaskFilters.PRIORITIES.forEachIndexed { i, (v, l) ->
                    ListRow(l, icon = TasksIcons.Flag, iconTint = priorityColor(v) ?: MaterialTheme.colorScheme.muted, divider = i < 3,
                        onClick = { vm.batch(TasksBatch.PRIORITY, v); onDismiss() })
                }
                "tag" -> {
                    vm.knownTags().forEach { t ->
                        ListRow("#$t", icon = TasksIcons.Tag, divider = true, onClick = { vm.batch(TasksBatch.TAG, t); onDismiss() })
                    }
                    ListRow("New tag...", icon = OutisIcons.Plus, onClick = { newTag = true })
                }
            }
        }
        Spacer(Modifier.height(Space.lg))
    }
    if (newTag) NameDialog("Add tag", placeholder = "e.g. errands", confirm = "Add", onDismiss = { newTag = false }) { t ->
        newTag = false
        t.trim().removePrefix("#").takeIf { it.isNotEmpty() }?.let { vm.batch(TasksBatch.TAG, it) }
        onDismiss()
    }
}

// ── saved filters ───────────────────────────────────────────────

/** New / edit filter (taskFilters.js `editFilter`): name, lists, tags, priority, date, source, status. */
@Composable
internal fun FilterEditorSheet(vm: TasksViewModel, filter: TaskFilter?, onDismiss: () -> Unit) {
    var f by remember { mutableStateOf(filter ?: TaskFilter()) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val lists = vm.taskLists(false)
    val tags = vm.knownTags()
    OutisSheet(onDismiss = onDismiss, title = if (filter == null) "New filter" else "Edit filter", icon = TasksIcons.Filter) {
        Column(Modifier.padding(horizontal = Space.gutter)) {
            OutisTextField(f.name, { f = f.copy(name = it.take(60)) }, placeholder = "e.g. Work this week", modifier = Modifier.fillMaxWidth())
        }
        SectionHeader("Lists (none = all)")
        ChecksCard(lists.map { it.id to (if (it.isInbox) "Inbox" else it.name) }, f.lists) { f = f.copy(lists = TaskFilters.toggle(f.lists, it)) }
        SectionHeader("Tags (any of)")
        if (tags.isEmpty()) Hint("No tags yet")
        else ChecksCard(tags.map { it to "#$it" }, f.tags) { f = f.copy(tags = TaskFilters.toggle(f.tags, it)) }
        SectionHeader("Priority")
        ChecksCard(TaskFilters.PRIORITIES, f.priority) { f = f.copy(priority = TaskFilters.toggle(f.priority, it)) }
        SectionHeader("Date")
        ChoicePills(TaskFilters.DUE, f.due) { f = f.copy(due = it) }
        SectionHeader("Source")
        ChecksCard(TaskFilters.SOURCES, f.sources) { f = f.copy(sources = TaskFilters.toggle(f.sources, it)) }
        SectionHeader("Status")
        ChoicePills(TaskFilters.STATUSES, f.status) { f = f.copy(status = it) }
        Text(TaskFilters.describe(f, lists), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(horizontal = Space.gutter)) }
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.End) {
            GhostButton("Cancel", onClick = onDismiss, small = true)
            Spacer(Modifier.width(Space.sm))
            PrimaryButton("Save", loading = saving, small = true, onClick = {
                if (f.name.isBlank()) { error = "Give the filter a name."; return@PrimaryButton }
                saving = true
                vm.saveFilter(f.copy(name = f.name.trim()), filter?.id) { err -> saving = false; if (err == null) onDismiss() else error = err }
            })
        }
    }
}

@Composable
private fun Hint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
}

@Composable
private fun ChecksCard(choices: List<Pair<String, String>>, picked: List<String>, onToggle: (String) -> Unit) {
    OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
        choices.forEachIndexed { i, (v, l) -> CheckRow(l, v in picked, { onToggle(v) }, divider = i < choices.size - 1) }
    }
}

@Composable
private fun ChoicePills(choices: List<Pair<String, String>>, value: String, onPick: (String) -> Unit) {
    FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        choices.forEach { (v, l) -> Pill(l, selected = value == v, onClick = { onPick(v) }) }
    }
}

/** Long-press on a filter in the drawer: Edit, Delete (Undo). */
@Composable
internal fun FilterMenuSheet(vm: TasksViewModel, f: TaskFilter, onEdit: () -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = f.name, subtitle = TaskFilters.describe(f, vm.lists), icon = TasksIcons.Filter) {
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            ListRow("Edit filter", icon = TasksIcons.Pencil, divider = true, onClick = onEdit)
            ListRow("Show on Home", icon = OutisIcons.Today, divider = true, onClick = { vm.showFilterOnHome(f); onDismiss() })
            ListRow("Delete filter", icon = TasksIcons.Trash, danger = true, onClick = { vm.deleteFilter(f); onDismiss() })
        }
        Spacer(Modifier.height(Space.lg))
    }
}

// ── Plan my day ─────────────────────────────────────────────────

/** The draft card (planDay.js): steps with suggested times, Apply (one Undo) or Dismiss; nothing changes until Apply. */
@Composable
internal fun PlanDayCard(vm: TasksViewModel, onOpen: (String) -> Unit) {
    val st = vm.plan ?: return
    val c = MaterialTheme.colorScheme
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), title = if (st.draft == null) "Planning your day..." else "Suggested plan",
        icon = TasksIcons.Plan, contentPadding = PaddingValues(0.dp)) {
        val d = st.draft
        if (d == null) {
            Box(Modifier.fillMaxWidth().padding(Space.md)) { dev.outis.app.core.ui.components.LoadingState() }
            return@OutisCard
        }
        Text("Draft: nothing changes until you apply it.", style = MaterialTheme.typography.bodySmall, color = c.muted,
            modifier = Modifier.padding(horizontal = Space.md))
        if (d.note.isNotBlank()) Text(d.note, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = Space.md, vertical = Space.xs))
        if (d.plan.isEmpty()) Text("Nothing due today or overdue.", style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.padding(Space.md))
        d.plan.forEachIndexed { i, s ->
            ListRow(
                "${i + 1}. ${s.title.ifBlank { "(untitled)" }}",
                subtitle = s.why.takeIf { it.isNotBlank() },
                meta = planClock(s.time),
                divider = i < d.plan.size - 1,
                onClick = { onOpen(s.id) },
            )
        }
        Row(Modifier.fillMaxWidth().padding(Space.md), horizontalArrangement = Arrangement.End) {
            GhostButton("Dismiss", onClick = { vm.dismissPlan() }, icon = OutisIcons.Cross, small = true)
            if (d.plan.isNotEmpty()) {
                Spacer(Modifier.width(Space.sm))
                PrimaryButton("Apply", onClick = { vm.applyPlan() }, icon = OutisIcons.Check, small = true, loading = st.busy)
            }
        }
    }
}

/** "HH:MM" from the planner shown in the app's 24 h format; "" for none. */
internal fun planClock(hhmm: String): String? =
    attempt { LocalTime.parse(hhmm.padStart(5, '0')) }.getOrNull()?.let { dev.outis.app.core.ui.DateText.time(it) }

// ── Eisenhower matrix ───────────────────────────────────────────

/** The matrix as TickTick's: a 2 x 2 grid of quadrants, each scrolls; long-press a task for Move to quadrant. */
@Composable
internal fun MatrixPane(vm: TasksViewModel, groups: List<TasksView.Group>, today: LocalDate, picking: Boolean, onAction: (TodoItem) -> Unit,
                        modifier: Modifier = Modifier) {
    val byKey = groups.associateBy { it.key }
    Column(modifier.fillMaxSize().padding(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        TasksView.MATRIX_LANES.chunked(2).forEach { row ->
            Row(Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                row.forEach { (key, name) ->
                    val rows = byKey[key]?.rows.orEmpty()
                    OutisCard(Modifier.weight(1f).fillMaxHeight(), title = name, count = rows.size, contentPadding = PaddingValues(0.dp)) {
                        if (rows.isEmpty()) {
                            Text("Nothing here.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(Space.md))
                        }
                        LazyColumn(Modifier.fillMaxSize().semantics { contentDescription = name }) {
                            items(rows, key = { it.id }) { t -> MatrixRow(vm, t, today, picking, onAction) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MatrixRow(vm: TasksViewModel, t: TodoItem, today: LocalDate, picking: Boolean, onAction: (TodoItem) -> Unit) {
    val c = MaterialTheme.colorScheme
    val due = TasksFormat.rowDue(t, today, java.time.ZoneId.systemDefault())
    Row(
        Modifier.fillMaxWidth()
            .clickOrLongPress(
                onClick = { if (picking) vm.togglePick(t.id) else vm.openDetail(t.id) },
                onLongClick = { if (picking) vm.togglePick(t.id) else onAction(t) },
            )
            .padding(horizontal = Space.xs, vertical = Space.xxs),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (picking) Icon(if (t.id in vm.picked) TasksIcons.Picked else TasksIcons.Unpicked, if (t.id in vm.picked) "Selected" else "Not selected",
            Modifier.padding(Space.sm).size(Dimens.iconSmall), tint = if (t.id in vm.picked) MaterialTheme.colorScheme.primary else c.muted)
        else PriorityCheckBox(!t.isOpen, t.priority, t.title) { vm.complete(t) }
        Column(Modifier.weight(1f)) {
            Text(t.title.ifBlank { "(untitled)" }, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (due != null) Text(due, style = OutisText.meta, color = c.muted, maxLines = 1)
        }
    }
}

/** Long-press rows of a task in the matrix view: each other quadrant. */
@Composable
internal fun QuadrantPickRows(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    val today = LocalDate.now()
    val here = TasksView.quadrant(item, today)
    TasksView.MATRIX_LANES.forEachIndexed { i, (k, l) ->
        ListRow(l, icon = TasksIcons.Matrix, selected = k == here, divider = i < TasksView.MATRIX_LANES.size - 1, onClick = {
            if (k != here) vm.moveToQuadrant(item, k, l)
            onDismiss()
        })
    }
}

// ── detail: project, estimate, waiting for (outis_meta) ─────────

/** Outis-only planning rows (detail.js `_planningHtml`): never TickTick fields. */
@Composable
internal fun PlanningRows(vm: TasksViewModel, item: TodoItem, onOpen: (String) -> Unit) {
    var projectMenu by remember { mutableStateOf(false) }
    var estimate by remember { mutableStateOf(false) }
    var waitPick by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.loadProjects() }
    val c = MaterialTheme.colorScheme
    val pj = item.project ?: item.projectId?.let { TaskProjectRef(it, "Project") }
    Box {
        ListRow("Project", icon = TasksIcons.Project, iconTint = c.primary, meta = pj?.name ?: "None", chevron = true, divider = true, onClick = { projectMenu = true })
        DropdownMenu(projectMenu, onDismissRequest = { projectMenu = false }) {
            DropdownMenuItem(text = { Text("No project") }, onClick = {
                projectMenu = false
                if (pj != null) vm.patch(item.id, TasksApi.body("project" to ""), "Project link removed")
            })
            val choices = vm.projects.orEmpty().let { l -> if (pj != null && l.none { it.id == pj.id }) listOf(ProjectChoice(pj.id, pj.name)) + l else l }
            choices.forEach { p ->
                DropdownMenuItem(text = { Text(p.name) }, onClick = {
                    projectMenu = false
                    if (p.id != pj?.id) vm.patch(item.id, TasksApi.body("project" to p.id), "Linked to ${p.name}")
                })
            }
        }
    }
    ListRow("Estimate", icon = TasksIcons.Estimate, iconTint = c.primary, meta = TasksView.estimateText(item.estimateMinutes).ifEmpty { "None" },
        chevron = true, divider = true, onClick = { estimate = true })
    Column(Modifier.fillMaxWidth()) {
        ListRow("Waiting for", icon = TasksIcons.Blocked, iconTint = c.primary, meta = if (item.blockers.isEmpty()) "Nothing" else null,
            onClick = { waitPick = true }, trailing = { OutisIconButton(OutisIcons.Plus, "Wait for another task", onClick = { waitPick = true }, size = 32.dp) })
        if (item.blockers.isNotEmpty()) {
            FlowRow(Modifier.padding(start = Space.md + Dimens.icon + Space.md, end = Space.md, bottom = Space.md),
                horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                item.blockers.forEach { b ->
                    Pill(b.title.ifBlank { "(untitled)" }, variant = PillVariant.Input, icon = if (b.open) TasksIcons.Blocked else OutisIcons.Check,
                        onClick = { onOpen(b.id) },
                        onRemove = { vm.patch(item.id, TasksApi.body("blocked_by" to item.blockedBy - b.id)) })
                }
            }
        }
    }
    if (estimate) NameDialog("Estimate", TasksView.estimateText(item.estimateMinutes), placeholder = "e.g. 45m, 1h30m",
        hint = "Empty clears it.", allowEmpty = true, onDismiss = { estimate = false }) { v ->
        estimate = false
        if (v != TasksView.estimateText(item.estimateMinutes)) vm.patch(item.id, TasksApi.body("estimate" to v.trim()))
    }
    if (waitPick) BlockerPickSheet(vm, item, onDismiss = { waitPick = false })
}

@Composable
private fun BlockerPickSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    var q by remember { mutableStateOf("") }
    val all = vm.blockerChoices(item)
    val shown = all.filter { q.isBlank() || it.title.contains(q.trim(), ignoreCase = true) }.take(40)
    OutisSheet(onDismiss = onDismiss, title = "Wait for...", icon = TasksIcons.Blocked) {
        dev.outis.app.core.ui.components.SearchField(q, { q = it }, placeholder = "Search open tasks in this view",
            modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs))
        if (shown.isEmpty()) dev.outis.app.core.ui.components.EmptyState(if (all.isEmpty()) "No other open tasks in this view." else "No task matches.")
        else OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            shown.forEachIndexed { i, t ->
                ListRow(t.title.ifBlank { "(untitled)" }, subtitle = t.list, divider = i < shown.size - 1, onClick = {
                    vm.patch(item.id, TasksApi.body("blocked_by" to item.blockedBy + t.id), "Waiting for \"${t.title}\"")
                    onDismiss()
                })
            }
        }
        Spacer(Modifier.height(Space.lg))
    }
}

/** Extra row meta for planning data: pinned, estimate, project, blocked. */
@Composable
internal fun PlanningMeta(item: TodoItem) {
    val c = MaterialTheme.colorScheme
    if (item.pinned) Icon(TasksIcons.Pin, "Pinned", Modifier.size(12.dp), tint = c.muted)
    if (item.isBlocked) Icon(TasksIcons.Blocked, "Waiting for another task", Modifier.size(12.dp), tint = c.muted)
    item.estimateMinutes?.takeIf { it > 0 }?.let {
        Text(TasksView.estimateText(it), style = OutisText.meta, color = c.muted, maxLines = 1)
    }
}
