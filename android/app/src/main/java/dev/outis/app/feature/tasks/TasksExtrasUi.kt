package dev.outis.app.feature.tasks

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted

/** T16 screens: attachments, templates, Stats. */

internal fun attachmentIcon(kind: String) = when (kind) {
    TaskAttachments.FILE -> OutisIcons.Folder
    TaskAttachments.EMAIL -> OutisIcons.Mail
    else -> OutisIcons.FileText
}

/** Attachment chips (open in their screen, x removes with Undo) and + (picker). */
@Composable
internal fun AttachmentsRow(vm: TasksViewModel, item: TodoItem, onOpenFeature: (String, String?) -> Unit) {
    var pick by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth()) {
        ListRow("Attachments", icon = OutisIcons.Link, iconTint = MaterialTheme.colorScheme.primary, meta = if (item.attachments.isEmpty()) "None" else null,
            onClick = { pick = true }, trailing = { OutisIconButton(OutisIcons.Plus, "Attach a page, file or email", onClick = { pick = true }, size = 32.dp) })
        if (item.attachments.isNotEmpty()) {
            FlowRow(Modifier.padding(start = Space.md + Dimens.icon + Space.md, end = Space.md, bottom = Space.md),
                horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                item.attachments.forEach { a ->
                    Pill(TaskAttachments.label(a), variant = PillVariant.Input, icon = attachmentIcon(a.kind),
                        onClick = { TaskAttachments.target(a)?.let { (k, arg) -> onOpenFeature(k, arg) } },
                        onRemove = { vm.detach(item, a) })
                }
            }
        }
    }
    if (pick) AttachPickerSheet(vm, item, onDismiss = { pick = false })
}

@Composable
private fun AttachPickerSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    var kind by remember { mutableStateOf(TaskAttachments.PAGE) }
    var q by remember { mutableStateOf("") }
    var found by remember { mutableStateOf<Result<List<Pair<String, String>>>?>(null) }
    var retry by remember { mutableStateOf(0) }
    LaunchedEffect(kind, q, retry) {
        found = null
        kotlinx.coroutines.delay(250)
        if (q.trim().length < TaskAttachments.minQuery(kind)) { found = Result.success(emptyList()); return@LaunchedEffect }
        found = attempt {
            when (kind) {
                TaskAttachments.FILE -> vm.api.searchFiles(q.trim())
                TaskAttachments.EMAIL -> vm.api.searchEmails(q.trim())
                else -> vm.api.searchPages(q.trim())
            }
        }
    }
    val taken = item.attachments.filter { it.kind == kind }.map { it.ref }.toSet()
    OutisSheet(onDismiss = onDismiss, title = "Attach to task", icon = OutisIcons.Link) {
        PillRow { TaskAttachments.KINDS.forEach { (k, l) -> Pill(l, selected = kind == k, icon = attachmentIcon(k), onClick = { kind = k }) } }
        SearchField(q, { q = it }, placeholder = when (kind) { TaskAttachments.FILE -> "Search workspace files"; TaskAttachments.EMAIL -> "Search email"; else -> "Search wiki pages" },
            modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs))
        val f = found
        when {
            f == null -> LoadingState()
            f.isFailure -> ErrorState(f.exceptionOrNull()!!.userMessage("Couldn't search"), onRetry = { retry++ })
            f.getOrNull().isNullOrEmpty() -> EmptyState(if (q.trim().length < TaskAttachments.minQuery(kind)) "Type to search." else "Nothing matches.")
            else -> OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                val rows = f.getOrNull().orEmpty()
                rows.forEachIndexed { i, (ref, title) ->
                    ListRow(title, subtitle = if (kind == TaskAttachments.EMAIL) null else ref, icon = attachmentIcon(kind), selected = ref in taken,
                        divider = i < rows.size - 1, onClick = {
                            if (ref !in taken) vm.attach(item, kind, ref, title)
                            onDismiss()
                        })
                }
            }
        }
        Spacer(Modifier.height(Space.lg))
    }
}

// ── templates ───────────────────────────────────────────────────

/**
 * Templates (templates.js): tap uses one (a task template adds to the open list, a list template makes a list; Undo
 * either way); the more button renames or deletes (Undo). [kinds] narrows it ("New from template" = task only).
 */
@Composable
internal fun TemplatesSheet(vm: TasksViewModel, kinds: Set<String>, onDismiss: () -> Unit) {
    LaunchedEffect(Unit) { vm.loadTemplates() }
    var menu by remember { mutableStateOf<TaskTemplate?>(null) }
    var rename by remember { mutableStateOf<TaskTemplate?>(null) }
    val st = vm.templates
    OutisSheet(onDismiss = onDismiss, title = if (kinds == setOf("task")) "New from template" else "Templates", icon = TasksIcons.Template) {
        val rows = st?.data?.filter { it.kind in kinds }
        when {
            st == null || (st.loading && st.data == null) -> LoadingState()
            st.data == null && st.error != null -> ErrorState(st.error, onRetry = { vm.loadTemplates() })
            rows.isNullOrEmpty() -> EmptyState("No templates yet.", body = "Save a task or a list as a template from its menu.")
            else -> listOf("task" to "Tasks", "list" to "Lists").filter { it.first in kinds }.forEach { (k, label) ->
                val part = rows.filter { it.kind == k }
                if (part.isNotEmpty()) CardGroup(if (kinds.size > 1) label else null) {
                    part.forEachIndexed { i, t ->
                        ListRow(t.name, subtitle = TaskTemplates.summary(t).ifBlank { null }, icon = if (k == "list") TasksIcons.ListIcon else TasksIcons.Template,
                            divider = i < part.size - 1, onClick = { vm.useTemplate(t); onDismiss() },
                            trailing = { OutisIconButton(TasksIcons.More, "More actions", onClick = { menu = t }, size = 32.dp) })
                    }
                }
            }
        }
        Spacer(Modifier.height(Space.lg))
    }
    menu?.let { t ->
        OutisSheet(onDismiss = { menu = null }, title = t.name, icon = TasksIcons.Template) {
            OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                ListRow(if (t.kind == "list") "Make a list from it" else "Add a task from it", icon = OutisIcons.Plus, divider = true,
                    onClick = { menu = null; vm.useTemplate(t); onDismiss() })
                ListRow("Rename", icon = TasksIcons.Pencil, divider = true, onClick = { menu = null; rename = t })
                ListRow("Delete template", icon = TasksIcons.Trash, danger = true, onClick = { menu = null; vm.deleteTemplate(t) })
            }
            Spacer(Modifier.height(Space.lg))
        }
    }
    rename?.let { t ->
        NameDialog("Rename template", t.name, placeholder = "Template name", onDismiss = { rename = null }) { rename = null; vm.renameTemplate(t, it) }
    }
}

/** Save as template: the name (default = the task title / list name); a taken name shows the server's line. */
@Composable
internal fun SaveTemplateDialog(vm: TasksViewModel, kind: String, id: String, initial: String, onDismiss: () -> Unit) {
    NameDialog("Save as template", initial, placeholder = "Template name", confirm = "Save",
        hint = if (kind == "list") "Keeps the sections and open tasks with their subtasks." else "Keeps subtasks, checklist, tags, priority and list.",
        onDismiss = onDismiss) { name ->
        vm.saveTemplate(kind, id, name) { err -> if (err != null) vm.notify(Notice(err)) }
        onDismiss()
    }
}

// ── Stats ───────────────────────────────────────────────────────

/** Stats view (stats.js): tiles, the year heatmap (weeks as columns, Monday first), per-list counts. */
@Composable
internal fun StatsPane(vm: TasksViewModel, onOpenList: (String) -> Unit) {
    val st = vm.stats
    val s = st.data
    PullToRefreshBox(isRefreshing = st.loading && s != null, onRefresh = { vm.loadStats() }, modifier = Modifier.fillMaxSize()) {
        when {
            s == null && st.loading -> LoadingState(label = "Loading stats")
            s == null -> ErrorState(st.error ?: "Couldn't load the stats", onRetry = { vm.loadStats() })
            else -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
                val tiles = listOf(
                    s.today.toString() to "Completed today", s.week.toString() to "Last 7 days",
                    TaskStatsLogic.days(s.streak.current) to "Current streak", TaskStatsLogic.days(s.streak.best) to "Best streak",
                    s.open.toString() to "Open", s.overdue.toString() to "Overdue",
                )
                Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    tiles.chunked(2).forEach { pair ->
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            pair.forEach { (v, l) ->
                                OutisCard(Modifier.weight(1f)) {
                                    Text(v, style = MaterialTheme.typography.titleLarge, color = if (l == "Overdue" && s.overdue > 0) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
                                    Text(l, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                                }
                            }
                        }
                    }
                }
                SectionHeader("Completed per day", action = { Text("${s.total} in ${s.days} days", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) })
                Heatmap(s)
                if (s.wontDo > 0) Text("Won't do in this time: ${s.wontDo} (not counted as completed).", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                if (s.lists.isEmpty()) CardGroup("Lists") { EmptyState("No tasks yet.") }
                else CardGroup("Lists", footer = "Open · overdue · done in ${s.days} days") {
                    s.lists.forEachIndexed { i, l ->
                        ListRow(l.name + if (l.closed) " (archived)" else "", meta = "${l.open} · ${l.overdue} · ${l.done}",
                            leading = { Box(Modifier.size(10.dp).clip(RoundedCornerShape(5.dp)).background(hexColor(l.color) ?: MaterialTheme.colorScheme.muted)) },
                            divider = i < s.lists.size - 1, onClick = { onOpenList(l.id) })
                    }
                }
            }
        }
    }
}

@Composable
private fun Heatmap(s: TaskStats) {
    val weeks = remember(s) { TaskStatsLogic.weeks(s) }
    val c = MaterialTheme.colorScheme
    val scroll = rememberScrollState()
    LaunchedEffect(weeks.size) { scroll.scrollTo(scroll.maxValue) }
    Row(
        Modifier.fillMaxWidth().horizontalScroll(scroll).padding(horizontal = Space.gutter)
            .semantics { contentDescription = "${s.total} tasks completed from ${CalParse.date(s.start)?.let(DateText::date) ?: s.start} to ${CalParse.date(s.end)?.let(DateText::date) ?: s.end}" },
        horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        weeks.forEach { col ->
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                col.forEach { cell ->
                    val color = when {
                        cell.day == null -> androidx.compose.ui.graphics.Color.Transparent
                        cell.level == 0 -> c.border
                        else -> c.accent.copy(alpha = 0.25f + 0.1875f * cell.level)
                    }
                    Box(Modifier.size(11.dp).clip(RoundedCornerShape(2.dp)).background(color))
                }
            }
        }
    }
    Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        Text("Less", style = OutisText.meta, color = c.muted)
        Spacer(Modifier.width(Space.xs))
        (0..4).forEach { l -> Box(Modifier.size(11.dp).clip(RoundedCornerShape(2.dp)).background(if (l == 0) c.border else c.accent.copy(alpha = 0.25f + 0.1875f * l))) }
        Spacer(Modifier.width(Space.xs))
        Text("More", style = OutisText.meta, color = c.muted)
    }
}
