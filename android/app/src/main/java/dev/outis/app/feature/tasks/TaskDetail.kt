package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CloseButton
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.MarkdownText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import kotlin.math.roundToInt

/**
 * The task editor, laid out like TickTick's task sheet: the checkbox and title on top, then rows for date
 * (time, length, last day), reminders, repeat, priority, list, section and tags, then the notes, the
 * checklist, subtasks and TickTick comments (fields as static/js/tasks/detail.js). A bottom sheet on
 * phones, a pane at 840dp+.
 */
@Composable
fun TaskDetailContent(vm: TasksViewModel, state: DetailState, onClose: () -> Unit, onOpen: (String) -> Unit, onOpenEntity: (String) -> Unit = {},
                      onOpenWiki: (String) -> Unit = {}, onOpenFeature: (String, String?) -> Unit = { _, _ -> }) {
    val item = state.item
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding().padding(bottom = Space.xl)) {
        if (item == null) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.End) { CloseButton(onClose) }
            if (state.error != null) ErrorState(state.error, onRetry = { vm.loadDetail(state.id) }) else LoadingState(label = "Loading task")
            return@Column
        }
        androidx.compose.runtime.key(item.id) { DetailFields(vm, item, state, onClose, onOpen, onOpenEntity, onOpenWiki, onOpenFeature) }
    }
}

@Composable
private fun DetailFields(vm: TasksViewModel, item: TodoItem, state: DetailState, onClose: () -> Unit, onOpen: (String) -> Unit, onOpenEntity: (String) -> Unit,
                         onOpenWiki: (String) -> Unit = {}, onOpenFeature: (String, String?) -> Unit = { _, _ -> }) {
    var saveTpl by remember { mutableStateOf(false) }
    if (saveTpl) SaveTemplateDialog(vm, "task", item.id, item.title, onDismiss = { saveTpl = false })
    val zone = ZoneId.systemDefault()
    val c = MaterialTheme.colorScheme
    var title by remember(item.title) { mutableStateOf(item.title) }
    var notes by remember(item.content) { mutableStateOf(item.content) }
    var editNotes by remember { mutableStateOf(item.content.isBlank()) }
    val latest by rememberUpdatedState(item)

    fun saveTitle() {
        val t = title.trim()
        if (t.isNotEmpty() && t != latest.title) {
            vm.localEdit { it.copy(title = t) }
            vm.patch(item.id, TasksApi.body("title" to t))
        }
    }
    fun saveNotes() {
        if (notes != latest.content) {
            vm.localEdit { it.copy(content = notes) }
            vm.patch(item.id, TasksApi.body("content" to notes))
        }
    }
    DisposableEffect(item.id) { onDispose { saveTitle(); saveNotes() } }

    // ── head: checkbox, title, close ────────────────────────────────
    Row(Modifier.fillMaxWidth().padding(start = Space.sm, end = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
        if (!item.isNote) {
            Box(Modifier.size(Dimens.touch), contentAlignment = Alignment.Center) {
                PriorityCheckBox(!item.isOpen, item.priority, item.title) { vm.complete(item, item.isOpen) }
            }
        } else {
            Box(Modifier.size(Dimens.touch), contentAlignment = Alignment.Center) { Icon(TasksIcons.Note, null, tint = c.muted) }
        }
        OutisTextField(
            title, { title = it }, modifier = Modifier.weight(1f).onFocusChanged { if (!it.isFocused) saveTitle() },
            textStyle = MaterialTheme.typography.titleMedium.copy(textDecoration = if (item.isOpen) null else TextDecoration.LineThrough),
            singleLine = false, maxLines = 3, placeholder = "Title",
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { saveTitle() }),
        )
        Spacer(Modifier.width(Space.sm))
        CloseButton(onClose)
    }
    if (item.parentId != null) {
        Row(Modifier.padding(horizontal = Space.gutter)) {
            LinkButton("Parent task", onClick = { onOpen(item.parentId) })
        }
    }
    SyncStateBlock(vm, item)
    item.wiki?.path?.takeIf { it.isNotEmpty() }?.let { path ->
        dev.outis.app.core.ui.components.LinkButton("From the wiki: ${path.removeSuffix(".md")}", { onOpenWiki(path) },
            modifier = Modifier.padding(horizontal = Space.gutter))
    }
    if (state.error != null) ErrorState(state.error, onRetry = { vm.loadDetail(item.id) })

    // ── rows ────────────────────────────────────────────────────────
    CardGroup(null) {
        if (!item.isNote) {
            DateRows(vm, item, zone)
            ReminderRow(vm, item)
            RepeatRow(vm, item)
            PriorityRow(vm, item)
        }
        ListFieldRow(vm, item)
        if (!item.isNote) MirrorRow(vm, item)
        SectionRow(vm, item)
        TagRow(vm, item)
    }
    if (!item.isNote) CardGroup(null) {
        PlanningRows(vm, item, onOpen)
        AttachmentsRow(vm, item, onOpenFeature)
    }
    dev.outis.app.feature.entities.EntityLinksRow(vm.outis, "task", item.id, onOpen = onOpenEntity)
    dev.outis.app.core.ui.ItemTalkBox(vm.outis, "task", item.id, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
        onChanged = { vm.loadDetail(item.id) })

    // ── notes ───────────────────────────────────────────────────────
    SectionHeader(if (item.isNote) "Note" else "Notes", action = {
        LinkButton(if (editNotes) "Done" else "Edit", onClick = { if (editNotes) saveNotes(); editNotes = !editNotes })
    })
    Box(Modifier.padding(horizontal = Space.gutter)) {
        if (editNotes) {
            OutisTextField(notes, { notes = it }, modifier = Modifier.fillMaxWidth().onFocusChanged { if (!it.isFocused) saveNotes() },
                singleLine = false, minLines = if (item.isNote) 8 else 4, placeholder = "Add notes (Markdown)")
        } else {
            OutisCard(onClick = { editNotes = true }) {
                if (notes.isBlank()) Text("No notes", color = c.muted, style = MaterialTheme.typography.bodyMedium) else MarkdownText(notes)
            }
        }
    }

    if (!item.isNote) {
        SectionHeader("Checklist", count = item.checklist.size.takeIf { it > 0 })
        ChecklistEditor(vm, item)
        SectionHeader("Subtasks", count = state.subtasks.size.takeIf { it > 0 })
        SubtaskList(vm, item, state.subtasks, onOpen)
        if (vm.sync?.configured == true) CommentsBlock(vm, item)
    }
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.lg), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        GhostButton("Duplicate", onClick = { vm.duplicate(item, open = true) }, icon = TasksIcons.Copy, small = true)
        if (!item.isNote) OutisIconButton(TasksIcons.Template, "Save as template", onClick = { saveTpl = true })
        if (!item.isNote) GhostButton(if (item.isWontDo) "Reopen" else "Won't do", onClick = { vm.setWontDo(item, !item.isWontDo) },
            icon = TasksIcons.WontDo, small = true)
        Spacer(Modifier.weight(1f))
        DangerButton("Move to Trash", onClick = { vm.delete(item) }, icon = TasksIcons.Trash, small = true)
    }
}

/** TickTick state of this task: synced / waiting / error / conflict (item_dict sync_pending, sync_error, conflict). */
@Composable
private fun SyncStateBlock(vm: TasksViewModel, item: TodoItem) {
    val configured = vm.sync?.configured == true
    val pad = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)
    when {
        item.hasConflict -> {
            val t = TasksFormat.conflictText(item.conflict)
            Banner(
                if (t == null) "TickTick also changed this task. Check the fields, then dismiss." + (conflictFields(item).takeIf { it.isNotEmpty() }?.let { " Fields: " + it.joinToString(", ") } ?: "")
                else if (t.values.isEmpty()) t.head
                else t.head + "\n" + t.valuesTitle + ":\n" + t.values.joinToString("\n") { (k, v) -> "$k: $v" },
                pad, tone = BannerTone.Warn, actionLabel = "Dismiss", onAction = { vm.dismissConflict(item) },
            )
        }
        !item.syncError.isNullOrBlank() -> Banner("Not synced: ${item.syncError}", pad, tone = BannerTone.Error)
        !item.syncPending.isNullOrBlank() && configured -> SyncLine(TasksIcons.Sync, "Waiting to sync to TickTick")
        configured -> SyncLine(TasksIcons.Sync, "Synced with TickTick")
    }
}

private fun conflictFields(item: TodoItem): List<String> {
    val c = item.conflict as? kotlinx.serialization.json.JsonObject ?: return emptyList()
    val f = c["fields"] as? JsonArray ?: return c.keys.filter { it != "kept" && it != "at" }.toList()
    return f.mapNotNull { (it as? JsonPrimitive)?.content }
}

@Composable
private fun SyncLine(icon: androidx.compose.ui.graphics.vector.ImageVector, text: String) {
    Row(Modifier.padding(start = Space.gutter + Space.xs, top = Space.xs), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.muted)
        Spacer(Modifier.width(Space.xs))
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

/** Date (+ time and length) from the date sheet; all-day tasks also get a last day (a span of days). */
@Composable
private fun DateRows(vm: TasksViewModel, item: TodoItem, zone: ZoneId) {
    val date = CalParse.date(if (item.allDay) item.startDay ?: item.day else item.day)
    val start = TasksFormat.localStart(item, zone)
    val due = TasksFormat.localDue(item, zone)
    val span = !item.allDay && start != null && due != null && due.isAfter(start)
    val time: LocalTime? = if (item.allDay) null else (if (span) start else due ?: start)?.toLocalTime()
    val timedDate = if (item.allDay) date else (if (span) start else due ?: start)?.toLocalDate()
    val length = if (span) item.durationMinutes ?: ChronoUnit.MINUTES.between(start, due).toInt() else null
    val first = CalParse.date(item.startDay)
    val last = CalParse.date(item.day)
    val spanDays = if (item.allDay && first != null && last != null && !item.start.isNullOrBlank()) ChronoUnit.DAYS.between(first, last).toInt().coerceAtLeast(0) else 0
    val d = timedDate ?: date
    var sheet by remember { mutableStateOf(false) }
    var lastPick by remember { mutableStateOf(false) }
    val today = LocalDate.now()

    val label = d?.let {
        TasksFormat.dayLabel(it, today) + (time?.let { t -> ", $t" } ?: "") + (length?.let { m -> " · " + TasksFormat.durationLabel(m) } ?: "")
    }
    ListRow(
        "Date", icon = TasksIcons.Calendar, iconTint = if (d != null && TasksFormat.isOverdue(item, today)) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.accent,
        meta = label ?: "None", chevron = true, divider = true, onClick = { sheet = true },
    )
    if (item.allDay && d != null) {
        ListRow(
            "Last day", icon = TasksIcons.Week, iconTint = MaterialTheme.colorScheme.muted,
            meta = if (spanDays > 0) TasksFormat.dayLabel(d.plusDays(spanDays.toLong()), today) + " · ${spanDays + 1} days" else "Same day",
            chevron = true, divider = true, onClick = { lastPick = true },
        )
    }
    if (sheet) {
        WhenSheet(
            initialDate = d ?: today, initialTime = time, initialMinutes = length,
            onDismiss = { sheet = false },
            onClear = if (d != null) ({ sheet = false; vm.patch(item.id, TasksFormat.scheduleBody(null, null, null)) }) else null,
        ) { nd, nt, nm ->
            sheet = false
            vm.patch(item.id, TasksFormat.scheduleBody(nd, nt, nm, spanDays = if (nt == null) spanDays else 0))
        }
    }
    if (lastPick && d != null) {
        DatePick(d.plusDays(spanDays.toLong()), onDismiss = { lastPick = false }) { picked ->
            lastPick = false
            val days = ChronoUnit.DAYS.between(d, picked).toInt()
            if (days < 0) vm.notify(Notice("The last day cannot be before the first day"))
            else vm.patch(item.id, TasksFormat.scheduleBody(d, null, null, spanDays = days))
        }
    }
}

/** Reminders: presets, and a custom one (all-day: a time on the day or the day before; timed: N min / h / days before). */
@Composable
private fun ReminderRow(vm: TasksViewModel, item: TodoItem) {
    var sheet by remember { mutableStateOf(false) }
    val labels = item.reminders.map { TasksFormat.reminderLabel(it, item.allDay) }
    ListRow(
        "Reminders", icon = TasksIcons.Bell, iconTint = MaterialTheme.colorScheme.accent,
        meta = when {
            !item.hasDate -> "Set a date first"
            labels.isEmpty() -> "None"
            labels.size == 1 -> labels.first()
            else -> "${labels.size} reminders"
        },
        chevron = item.hasDate, enabled = item.hasDate, divider = true, onClick = { if (item.hasDate) sheet = true },
    )
    if (sheet) ReminderSheet(vm, item, onDismiss = { sheet = false })
}

@Composable
private fun ReminderSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    val presets = if (item.allDay) TasksFormat.REMINDERS_ALLDAY else TasksFormat.REMINDERS_TIMED
    val labels = item.reminders.map { TasksFormat.reminderLabel(it, item.allDay) }
    var customTime by remember { mutableStateOf(LocalTime.of(9, 0)) }
    var dayBefore by remember { mutableStateOf(false) }
    var timePick by remember { mutableStateOf(false) }
    var amount by remember { mutableStateOf("10") }
    var unit by remember { mutableIntStateOf(0) }
    fun send(list: List<String>) {
        vm.patch(item.id, buildJsonObject {
            put("reminders", JsonArray(list.map { JsonPrimitive(it) }))
            if (item.allDay) put("all_day", true)
        })
    }
    OutisSheet(onDismiss = onDismiss, title = "Reminders", icon = TasksIcons.Bell) {
        if (item.reminders.isNotEmpty()) {
            CardGroup("Set") {
                item.reminders.forEachIndexed { i, _ ->
                    ListRow(labels[i], icon = TasksIcons.Bell, divider = i < item.reminders.size - 1, trailing = {
                        OutisIconButton(OutisIcons.Cross, "Remove reminder ${labels[i]}", onClick = { send(item.reminders.filterIndexed { j, _ -> j != i }) }, size = 32.dp)
                    })
                }
            }
        }
        val free = presets.filter { it.first !in labels }
        if (free.isNotEmpty()) CardGroup("Add") {
            free.forEachIndexed { i, (l, v) ->
                ListRow(l, icon = OutisIcons.Plus, divider = i < free.size - 1, onClick = { send(item.reminders + v) })
            }
        }
        CardGroup("Custom") {
            if (item.allDay) {
                ListRow("Time", icon = TasksIcons.Clock, meta = customTime.toString(), chevron = true, divider = true, onClick = { timePick = true })
                SwitchRow("The day before", dayBefore, { dayBefore = it })
            } else {
                Row(Modifier.padding(Space.md), verticalAlignment = Alignment.CenterVertically) {
                    OutisTextField(amount, { v -> amount = v.filter { it.isDigit() }.take(3) }, placeholder = "10", modifier = Modifier.width(72.dp),
                        keyboardOptions = KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number))
                    Spacer(Modifier.width(Space.sm))
                    SegmentedTabs(listOf(TabItem("min"), TabItem("hours"), TabItem("days")), unit, { unit = it }, Modifier.weight(1f))
                }
                Text("before", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(start = Space.md, bottom = Space.md))
            }
        }
        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.md)) {
            PrimaryButton("Add this reminder", icon = OutisIcons.Plus, small = true, onClick = {
                val v = if (item.allDay) TasksFormat.customReminder(customTime, dayBefore)
                else amount.toIntOrNull()?.takeIf { it > 0 }?.let { n -> "$n" + listOf("m", "h", "d")[unit] + " before" }
                if (v != null) send(item.reminders + v)
            })
        }
    }
    if (timePick) TimePick(customTime, onDismiss = { timePick = false }) { customTime = it; timePick = false }
}

@Composable
private fun RepeatRow(vm: TasksViewModel, item: TodoItem) {
    var sheet by remember { mutableStateOf(false) }
    val label = if (item.repeat.isNullOrBlank()) "None" else TasksFormat.repeatLabel(item.repeat)
    ListRow("Repeat", icon = TasksIcons.Repeat, iconTint = MaterialTheme.colorScheme.accent, meta = label, chevron = true, divider = true, onClick = { sheet = true })
    if (sheet) RepeatSheet(vm, item, onDismiss = { sheet = false })
}

@Composable
private fun RepeatSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    val preset = TasksFormat.repeatPreset(item.repeat)
    var custom by remember { mutableStateOf(if (preset == "custom") item.repeat.orEmpty() else "") }
    OutisSheet(onDismiss = onDismiss, title = "Repeat", icon = TasksIcons.Repeat) {
        CardGroup(null) {
            TasksFormat.REPEAT_PRESETS.forEachIndexed { i, (v, l) ->
                ListRow(l, selected = preset == v, divider = i < TasksFormat.REPEAT_PRESETS.size - 1, onClick = {
                    vm.patch(item.id, TasksApi.body("repeat" to v.ifEmpty { "none" })); onDismiss()
                })
            }
        }
        SectionHeader("Custom")
        Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
            OutisTextField(custom, { custom = it }, placeholder = "every 2 weeks, every mon,fri, RRULE:...", modifier = Modifier.weight(1f),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { if (custom.isNotBlank()) { vm.patch(item.id, TasksApi.body("repeat" to custom.trim())); onDismiss() } }))
            Spacer(Modifier.width(Space.sm))
            PrimaryButton("Set", onClick = { vm.patch(item.id, TasksApi.body("repeat" to custom.trim())); onDismiss() }, enabled = custom.isNotBlank(), small = true)
        }
        if (!item.repeat.isNullOrBlank()) {
            CardGroup("Repeat from") {
                val cur = when (item.repeatFrom) { "0" -> "due"; "1" -> "completion"; else -> "calendar" }
                val opts = listOf("calendar" to "by calendar", "due" to "from due date", "completion" to "from completion")
                opts.forEachIndexed { i, (v, l) ->
                    ListRow(l, selected = cur == v, divider = i < opts.size - 1, onClick = { vm.patch(item.id, TasksApi.body("repeat_from" to v)); onDismiss() })
                }
            }
        }
    }
}

@Composable
private fun PriorityRow(vm: TasksViewModel, item: TodoItem) {
    var menu by remember { mutableStateOf(false) }
    Box {
        ListRow("Priority", icon = TasksIcons.Flag, iconTint = priorityColor(item.priority) ?: MaterialTheme.colorScheme.muted,
            meta = TasksFormat.priorityLabel(item.priority), chevron = true, divider = true, onClick = { menu = true })
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            TasksFormat.PRIORITIES.reversed().forEach { (v, l) ->
                DropdownMenuItem(text = { Text(l) }, leadingIcon = { Icon(TasksIcons.Flag, null, tint = priorityColor(v) ?: MaterialTheme.colorScheme.muted) }, onClick = {
                    menu = false
                    if (v != item.priority) { vm.localEdit { it.copy(priority = v) }; vm.patch(item.id, TasksApi.body("priority" to v)) }
                })
            }
        }
    }
}

@Composable
private fun ListFieldRow(vm: TasksViewModel, item: TodoItem) {
    var menu by remember { mutableStateOf(false) }
    val lists = vm.taskLists(item.isNote)
    val cur = vm.lists.firstOrNull { it.id == item.listId }
    Box {
        ListRow("List", leading = { if (cur != null) ListGlyph(cur) else Icon(TasksIcons.ListIcon, null, Modifier.size(Dimens.icon), tint = MaterialTheme.colorScheme.accent) },
            meta = item.list ?: cur?.name ?: "Inbox", chevron = true, divider = true, onClick = { menu = true })
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            lists.forEach { l ->
                DropdownMenuItem(text = { Text(if (l.isInbox) "Inbox" else l.name) }, leadingIcon = { ListGlyph(l) }, onClick = {
                    menu = false
                    if (l.id != item.listId) vm.patch(item.id, TasksApi.body("list" to l.id), "Moved to ${l.name}")
                })
            }
        }
    }
}

/** A board list's section picker (`column`, src/tasks/routes/tasks.py:40); the phone's stand-in for dragging between lanes. */
@Composable
private fun SectionRow(vm: TasksViewModel, item: TodoItem) {
    val list = vm.lists.firstOrNull { it.id == item.listId } ?: return
    if (list.viewMode != "kanban" || item.isNote) return
    val cols by produceState<List<TodoColumn>>(emptyList(), list.id) { value = attempt { vm.api.columns(list.id) }.getOrDefault(emptyList()) }
    if (cols.isEmpty()) return
    var menu by remember { mutableStateOf(false) }
    Box {
        ListRow("Section", icon = TasksIcons.Board, iconTint = MaterialTheme.colorScheme.accent,
            meta = cols.firstOrNull { it.id == item.columnId }?.name ?: "None", chevron = true, divider = true, onClick = { menu = true })
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("No section") }, onClick = { menu = false; vm.patch(item.id, TasksApi.body("column" to "")) })
            cols.forEach { col ->
                DropdownMenuItem(text = { Text(col.name) }, onClick = { menu = false; if (col.id != item.columnId) vm.patch(item.id, TasksApi.body("column" to col.id)) })
            }
        }
    }
}

@Composable
private fun TagRow(vm: TasksViewModel, item: TodoItem) {
    var sheet by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth()) {
        ListRow("Tags", icon = TasksIcons.Tag, iconTint = MaterialTheme.colorScheme.accent, meta = if (item.tags.isEmpty()) "None" else null,
            onClick = { sheet = true }, trailing = { OutisIconButton(OutisIcons.Plus, "Add tag", onClick = { sheet = true }, size = 32.dp) })
        if (item.tags.isNotEmpty()) {
            FlowRow(Modifier.padding(start = Space.md + Dimens.icon + Space.md, end = Space.md, bottom = Space.md),
                horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                item.tags.forEach { t ->
                    Pill("#$t", variant = PillVariant.Input, onRemove = { vm.patch(item.id, TasksApi.body("tags" to item.tags - t)) })
                }
            }
        }
    }
    if (sheet) TagSheet(vm, item, onDismiss = { sheet = false })
}

@Composable
private fun TagSheet(vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    var text by remember { mutableStateOf("") }
    fun add(t: String) {
        val v = t.trim().removePrefix("#")
        if (v.isNotEmpty() && v !in item.tags) vm.patch(item.id, TasksApi.body("tags" to item.tags + v))
        text = ""
    }
    OutisSheet(onDismiss = onDismiss, title = "Tags", icon = TasksIcons.Tag) {
        Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
            OutisTextField(text, { text = it }, placeholder = "New tag", modifier = Modifier.weight(1f),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { add(text) }))
            Spacer(Modifier.width(Space.sm))
            PrimaryButton("Add", onClick = { add(text) }, enabled = text.isNotBlank(), small = true)
        }
        val known = vm.knownTags()
        if (known.isNotEmpty()) CardGroup("Pick") {
            known.forEachIndexed { i, t ->
                val on = t in item.tags
                ListRow("#$t", icon = TasksIcons.Tag, selected = on, divider = i < known.size - 1, onClick = {
                    vm.patch(item.id, TasksApi.body("tags" to if (on) item.tags - t else item.tags + t))
                })
            }
        }
    }
}

/** Checklist entries: check, rename, remove, reorder by the drag handle (PATCH checklist with sort_order). */
@Composable
private fun ChecklistEditor(vm: TasksViewModel, item: TodoItem) {
    var entries by remember(item.checklist) { mutableStateOf(item.checklist) }
    var dragIndex by remember { mutableIntStateOf(-1) }
    var dragOffset by remember { mutableFloatStateOf(0f) }
    var rowHeight by remember { mutableIntStateOf(1) }
    var adding by remember { mutableStateOf("") }
    val c = MaterialTheme.colorScheme

    if (entries.isNotEmpty()) OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
        entries.forEachIndexed { i, entry ->
            val dragging = i == dragIndex
            var text by remember(entry.id, entry.title) { mutableStateOf(entry.title) }
            Row(
                Modifier.fillMaxWidth().onSizeChanged { rowHeight = it.height.coerceAtLeast(1) }
                    .zIndex(if (dragging) 1f else 0f)
                    .graphicsLayer { translationY = if (dragging) dragOffset else 0f }
                    .background(if (dragging) c.accentTint else androidx.compose.ui.graphics.Color.Transparent)
                    .padding(end = Space.xs),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(TasksIcons.Drag, "Reorder ${entry.title}", Modifier.size(Dimens.touch).padding(Space.md).pointerInput(entries.size) {
                    detectDragGestures(
                        onDragStart = { dragIndex = i; dragOffset = 0f },
                        onDrag = { change, amount -> change.consume(); dragOffset += amount.y },
                        onDragEnd = {
                            val target = (dragIndex + (dragOffset / rowHeight).roundToInt()).coerceIn(0, entries.size - 1)
                            val from = dragIndex
                            dragIndex = -1; dragOffset = 0f
                            if (target != from) {
                                entries = TasksFormat.moved(entries, from, target)
                                vm.setChecklist(item, entries)
                            }
                        },
                        onDragCancel = { dragIndex = -1; dragOffset = 0f },
                    )
                }, tint = c.muted)
                Checkbox(entry.done, onCheckedChange = { vm.checkEntry(item, i, it) },
                    colors = CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.surfaceVariant))
                fun rename() {
                    val v = text.trim()
                    if (v == entry.title) return
                    entries = if (v.isEmpty()) entries.filterIndexed { j, _ -> j != i } else entries.mapIndexed { j, e -> if (j == i) e.copy(title = v) else e }
                    vm.setChecklist(item, entries)
                }
                BasicTextField(
                    text, { text = it }, singleLine = true,
                    textStyle = MaterialTheme.typography.bodyLarge.copy(
                        color = if (entry.done) c.muted else c.onSurface,
                        textDecoration = if (entry.done) TextDecoration.LineThrough else null,
                    ),
                    cursorBrush = SolidColor(c.primary),
                    modifier = Modifier.weight(1f).onFocusChanged { if (!it.isFocused) rename() },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { rename() }),
                )
                OutisIconButton(OutisIcons.Cross, "Remove ${entry.title}", onClick = {
                    entries = entries.filterIndexed { j, _ -> j != i }
                    vm.setChecklist(item, entries)
                }, size = 36.dp)
            }
            if (i < entries.size - 1) OutisDivider()
        }
    }
    Box(Modifier.padding(start = Space.gutter, end = Space.gutter, top = if (entries.isNotEmpty()) Space.sm else 0.dp)) {
            OutisTextField(
                adding, { adding = it }, modifier = Modifier.fillMaxWidth(), placeholder = "Add checklist item", leadingIcon = OutisIcons.Plus,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = {
                    val v = adding.trim()
                    if (v.isNotEmpty()) {
                        entries = entries + ChecklistEntry(title = v)
                        vm.setChecklist(item, entries)
                        adding = ""
                    }
                }),
            )
    }
    LaunchedEffect(item.checklist) { if (dragIndex < 0) entries = item.checklist }
}

@Composable
private fun SubtaskList(vm: TasksViewModel, item: TodoItem, subtasks: List<TodoItem>, onOpen: (String) -> Unit) {
    var adding by remember { mutableStateOf("") }
    val today = LocalDate.now()
    if (subtasks.isNotEmpty()) OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
        subtasks.forEachIndexed { i, s ->
            TaskRow(s, 0, today, showList = false, onClick = { onOpen(s.id) }, onLongClick = { onOpen(s.id) }, onToggle = { vm.complete(s, s.isOpen) })
            if (i < subtasks.size - 1) OutisDivider()
        }
    }
    Box(Modifier.padding(start = Space.gutter, end = Space.gutter, top = if (subtasks.isNotEmpty()) Space.sm else 0.dp)) {
            OutisTextField(
                adding, { adding = it }, modifier = Modifier.fillMaxWidth(), placeholder = "Add subtask", leadingIcon = OutisIcons.Plus,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = {
                    val v = adding.trim()
                    if (v.isNotEmpty()) { vm.addSubtask(item, v); adding = "" }
                }),
            )
    }
}

/** TickTick comments, read live and added through the server (src/tasks/routes/tasks.py:661-690). */
@Composable
private fun CommentsBlock(vm: TasksViewModel, item: TodoItem) {
    LaunchedEffect(item.id) { vm.loadComments(item.id) }
    var text by remember { mutableStateOf("") }
    val st = vm.comments
    SectionHeader("Comments", count = st?.data?.size?.takeIf { it > 0 })
    Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        when {
            st == null || (st.loading && st.data == null) -> LoadingState()
            st.error != null && st.data == null -> Text(st.error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            else -> {
                st.data.orEmpty().forEach { cm ->
                    OutisCard {
                        Text(cm.text, style = MaterialTheme.typography.bodyMedium)
                        val meta = listOfNotNull(cm.author, cm.created?.let { relTime(it) }).joinToString(" · ")
                        if (meta.isNotEmpty()) Text(meta, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutisTextField(text, { if (it.length <= 1024) text = it }, placeholder = "Add a comment", modifier = Modifier.weight(1f), singleLine = false, maxLines = 4)
                    Spacer(Modifier.width(Space.sm))
                    OutisIconButton(OutisIcons.Send, "Send comment", onClick = { if (text.isNotBlank()) { vm.addComment(item.id, text); text = "" } }, enabled = text.isNotBlank())
                }
            }
        }
    }
}
