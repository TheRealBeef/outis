package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.LocalTime

/** The quick-add bar's state (TickTick's pinned "Add task" bar), hoisted so the Calendar can prefill it (a tapped
 * slot) and `new:<title>` args can fill the title. Dates follow static/js/tasks/quickAdd.js: a date picked with
 * the date button wins and the text is not read; otherwise the first Add reads the line
 * (`/api/calendar/quick-parse`) and a found date shows as a removable chip with the cleaned title in the field;
 * Add again saves. Nothing read from the text is saved unseen. Explicit `#tag`, `~List` and `!high` / `!medium`
 * / `!low` tokens become the same removable priority / list / tag chips as soon as they are typed
 * ([QuickTokens]). */
@Stable
class QuickAddState {
    var text by mutableStateOf(TextFieldValue(""))
    var date by mutableStateOf<LocalDate?>(null)
    var time by mutableStateOf<LocalTime?>(null)
    var minutes by mutableStateOf<Int?>(null)
    var priority by mutableStateOf("none")
    var listId by mutableStateOf<String?>(null)
    var tags by mutableStateOf<List<String>>(emptyList())
    /** The New task form's extras (tasks/calendar.js `_showNewTaskForm`): repeat preset, one reminder, notes, extra days. */
    var repeat by mutableStateOf("")
    var reminder by mutableStateOf<String?>(null)
    var notes by mutableStateOf("")
    var spanDays by mutableStateOf(0)
    val hasExtras: Boolean get() = repeat.isNotEmpty() || reminder != null || notes.isNotBlank() || spanDays > 0
    /** What the text gave: null = not read yet; an empty [ParsedTask] = read (or chip removed), no date. */
    var parsed by mutableStateOf<ParsedTask?>(null)
    /** The text could not be read (no model, error): saved as typed. */
    var readFailed by mutableStateOf(false)
    var busy by mutableStateOf(false)
    var focused by mutableStateOf(false)
    /** Bumped to move the focus into the field. */
    var focusSeq by mutableStateOf(0)

    val title: String get() = text.text.trim()

    fun setTitle(t: String) { text = TextFieldValue(t, TextRange(t.length)) }

    fun prefill(p: QuickAddPrefill) {
        date = p.date; time = p.time; minutes = p.durationMinutes
        parsed = null
        focusSeq++
    }

    fun reset() {
        text = TextFieldValue("")
        date = null; time = null; minutes = null
        priority = "none"; tags = emptyList()
        repeat = ""; reminder = null; notes = ""; spanDays = 0
        parsed = null; readFailed = false
    }
}

/**
 * The pinned quick-add bar: the title field and the Add button; while it is in use, icon buttons for date,
 * priority, list and tags and the chips of what is picked (the read date chip is removable).
 *
 * @param defaultDate the view's day when nothing else dates it (Today / Tomorrow, the calendar's day).
 */
@Composable
fun QuickAddBar(
    vm: TasksViewModel,
    state: QuickAddState,
    defaultDate: LocalDate?,
    modifier: Modifier = Modifier,
    onCreated: (() -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    val scope = rememberCoroutineScope()
    val note = vm.isNotesView
    val lists = vm.taskLists(note)
    val focus = remember { FocusRequester() }
    var menu by remember { mutableStateOf<String?>(null) }
    var whenSheet by remember { mutableStateOf(false) }
    var extrasSheet by remember { mutableStateOf(false) }
    var templates by remember { mutableStateOf(false) }
    LaunchedEffect(state.focusSeq) { if (state.focusSeq > 0) attempt { focus.requestFocus() } }

    fun submit() {
        if (state.busy) return
        QuickTokens.take(state.text.text, lists, trailing = true)?.let { state.setTitle(QuickTokens.apply(state, it)); return }
        val text = state.title
        if (text.isEmpty()) return
        scope.launch {
            if (!note && state.date == null && state.parsed == null) {
                state.busy = true
                val p = vm.parseLine(text)
                state.busy = false
                if (p != null && p.hasDate) {
                    state.parsed = p
                    if (p.title.isNotBlank() && state.title == text) state.setTitle(p.title)
                    return@launch
                }
                state.parsed = ParsedTask()
                state.readFailed = p == null
            }
            val parsed = state.parsed
            val dates = if (note) buildJsonObject {} else
                TasksFormat.quickAddDates(state.date, state.time, state.minutes, parsed, defaultDate, state.spanDays)
            val body = buildJsonObject {
                put("title", state.title.ifEmpty { text })
                (state.listId ?: vm.currentListId())?.let { put("list", it) }
                if (note) put("kind", "note")
                if (state.priority != "none") put("priority", state.priority)
                if (state.tags.isNotEmpty()) put("tags", kotlinx.serialization.json.JsonArray(state.tags.map { kotlinx.serialization.json.JsonPrimitive(it) }))
                dates.forEach { (k, v) -> put(k, v) }
                if (!note) TasksFormat.extrasBody(state.repeat, state.reminder, state.notes).forEach { (k, v) -> if (k != "content" || !dates.containsKey("content")) put(k, v) }
            }
            val failedRead = state.readFailed && !dates.containsKey("due") && !dates.containsKey("start")
            state.busy = true
            vm.create(body) { ok ->
                state.busy = false
                if (ok) {
                    state.reset()
                    if (failedRead) vm.notify(Notice("Added without a date: dates could not be read from the text"))
                    onCreated?.invoke()
                }
            }
        }
    }

    val expanded = state.focused || state.title.isNotEmpty() || state.parsed?.hasDate == true || state.date != null
    Column(modifier.fillMaxWidth().background(c.card)) {
        OutisDivider()
        if (expanded) {
            val chips = state.parsed?.hasDate == true || state.date != null || state.priority != "none" || state.tags.isNotEmpty() || state.listId != null || state.hasExtras
            if (chips) PillRow(contentPadding = PaddingValues(start = Space.md, end = Space.md, top = Space.sm)) {
                state.parsed?.takeIf { it.hasDate }?.let { p ->
                    Pill(TasksFormat.parsedLabel(p), variant = PillVariant.Input, icon = TasksIcons.Calendar, selected = true,
                        onRemove = { state.parsed = ParsedTask() })
                }
                state.date?.let { d ->
                    val label = TasksFormat.dayLabel(d, LocalDate.now()) + (state.time?.let { " $it" } ?: "") +
                        (state.minutes?.let { " · " + TasksFormat.durationLabel(it) } ?: "")
                    Pill(label + (if (state.spanDays > 0 && state.time == null) " +${state.spanDays} d" else ""), variant = PillVariant.Input, icon = TasksIcons.Calendar, selected = true,
                        onRemove = { state.date = null; state.time = null; state.minutes = null; state.spanDays = 0 })
                }
                if (state.repeat.isNotEmpty()) Pill(TasksFormat.REPEAT_PRESETS.firstOrNull { it.first == state.repeat }?.second ?: state.repeat,
                    variant = PillVariant.Input, icon = TasksIcons.Repeat, onRemove = { state.repeat = "" })
                state.reminder?.let { r -> Pill(TasksFormat.reminderLabel(r, state.time == null), variant = PillVariant.Input, icon = TasksIcons.Bell, onRemove = { state.reminder = null }) }
                if (state.notes.isNotBlank()) Pill("Notes", variant = PillVariant.Input, icon = TasksIcons.Note, onRemove = { state.notes = "" })
                if (state.priority != "none") {
                    Pill(TasksFormat.priorityLabel(state.priority), variant = PillVariant.Input, icon = TasksIcons.Flag,
                        onRemove = { state.priority = "none" })
                }
                state.listId?.let { id ->
                    Pill(lists.firstOrNull { it.id == id }?.name ?: "List", variant = PillVariant.Input, icon = TasksIcons.ListIcon,
                        onRemove = { state.listId = null })
                }
                state.tags.forEach { t -> Pill("#$t", variant = PillVariant.Input, onRemove = { state.tags = state.tags - t }) }
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(start = Space.md, end = Space.xs, top = Space.sm, bottom = if (expanded) Space.xs else Space.sm),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutisTextField(
                value = state.text,
                onValueChange = {
                    state.text = it
                    if (it.text.isBlank()) { state.parsed = null; state.readFailed = false }
                    if (it.text.lastOrNull()?.isWhitespace() == true) {
                        QuickTokens.take(it.text, lists, trailing = false)?.let { t -> state.setTitle(QuickTokens.apply(state, t)) }
                    }
                },
                placeholder = if (note) "Add note" else "Add task",
                modifier = Modifier.weight(1f).focusRequester(focus).onFocusChanged { state.focused = it.isFocused },
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { submit() }),
            )
            Spacer(Modifier.width(Space.xs))
            if (state.busy) {
                Box(Modifier.padding(horizontal = Space.md)) {
                    CircularProgressIndicator(Modifier.padding(Space.xxs).width(Dimens.icon), strokeWidth = 2.dp, color = c.accent)
                }
            } else {
                OutisIconButton(
                    OutisIcons.Send, contentDescription = if (note) "Add note" else "Add task",
                    onClick = { if (state.title.isEmpty()) state.focusSeq++ else submit() },
                    selected = state.title.isNotEmpty(),
                )
            }
        }
        if (expanded) {
            Row(Modifier.fillMaxWidth().padding(start = Space.xs, end = Space.md, bottom = Space.xs), verticalAlignment = Alignment.CenterVertically) {
                if (!note) {
                    OutisIconButton(TasksIcons.Calendar, contentDescription = "Date", onClick = { whenSheet = true }, selected = state.date != null, size = 40.dp)
                    Box {
                        OutisIconButton(TasksIcons.Flag, contentDescription = "Priority", onClick = { menu = "priority" },
                            tint = priorityColor(state.priority) ?: c.muted, size = 40.dp)
                        DropdownMenu(menu == "priority", onDismissRequest = { menu = null }) {
                            TasksFormat.PRIORITIES.reversed().forEach { (v, l) ->
                                DropdownMenuItem(text = { Text(l) }, onClick = { state.priority = v; menu = null },
                                    leadingIcon = { Icon(TasksIcons.Flag, null, tint = priorityColor(v) ?: c.muted) })
                            }
                        }
                    }
                }
                Box {
                    OutisIconButton(TasksIcons.ListIcon, contentDescription = "List", onClick = { menu = "list" }, selected = state.listId != null, size = 40.dp)
                    DropdownMenu(menu == "list", onDismissRequest = { menu = null }) {
                        lists.forEach { l ->
                            DropdownMenuItem(text = { Text(if (l.isInbox) "Inbox" else l.name) }, onClick = { state.listId = l.id; menu = null },
                                leadingIcon = { ListGlyph(l) })
                        }
                    }
                }
                Box {
                    OutisIconButton(TasksIcons.Tag, contentDescription = "Tags", onClick = { menu = "tags" }, selected = state.tags.isNotEmpty(), size = 40.dp)
                    DropdownMenu(menu == "tags", onDismissRequest = { menu = null }) {
                        val known = vm.knownTags()
                        if (known.isEmpty()) DropdownMenuItem(text = { Text("No tags yet", color = c.muted) }, onClick = { menu = null }, enabled = false)
                        known.forEach { t ->
                            val on = t in state.tags
                            DropdownMenuItem(
                                text = { Text("#$t") },
                                onClick = { state.tags = if (on) state.tags - t else state.tags + t },
                                trailingIcon = { if (on) Icon(OutisIcons.Check, "Selected", tint = c.accent) },
                            )
                        }
                    }
                }
                if (!note) OutisIconButton(TasksIcons.More, contentDescription = "More actions", onClick = { extrasSheet = true }, selected = state.hasExtras, size = 40.dp)
                if (!note) OutisIconButton(TasksIcons.Template, contentDescription = "New from template", onClick = { templates = true }, size = 40.dp)
                Spacer(Modifier.weight(1f))
                if (state.parsed?.hasDate == true) {
                    Text("Add again to save with this date", style = MaterialTheme.typography.labelSmall, color = c.muted)
                }
            }
        }
    }
    if (extrasSheet) QuickAddExtrasSheet(state, onDismiss = { extrasSheet = false })
    if (templates) TemplatesSheet(vm, setOf("task"), onDismiss = { templates = false })
    if (whenSheet) {
        WhenSheet(
            initialDate = state.date ?: defaultDate ?: LocalDate.now(),
            initialTime = state.time,
            initialMinutes = state.minutes,
            onDismiss = { whenSheet = false },
            onClear = if (state.date != null) ({ state.date = null; state.time = null; state.minutes = null; whenSheet = false }) else null,
        ) { d, t, m ->
            state.date = d; state.time = t; state.minutes = m
            state.parsed = null
            whenSheet = false
        }
    }
}

/**
 * The rest of the web's New task form (tasks/calendar.js `_showNewTaskForm`): more days for an all-day date,
 * Repeat, a Reminder and Notes, saved with the quick add.
 */
@Composable
private fun QuickAddExtrasSheet(state: QuickAddState, onDismiss: () -> Unit) {
    val allDay = state.time == null
    dev.outis.app.core.ui.components.OutisSheet(onDismiss = onDismiss, title = "Details", icon = TasksIcons.More) {
        if (state.date != null && allDay) {
            dev.outis.app.core.ui.components.SectionHeader("Days")
            PillRow {
                listOf(0 to "1 day", 1 to "2 days", 2 to "3 days", 4 to "5 days", 6 to "1 week").forEach { (n, l) ->
                    Pill(l, selected = state.spanDays == n, onClick = { state.spanDays = n })
                }
            }
        }
        dev.outis.app.core.ui.components.SectionHeader("Repeat")
        PillRow {
            TasksFormat.REPEAT_PRESETS.forEach { (v, l) -> Pill(l, selected = state.repeat == v, onClick = { state.repeat = v }) }
        }
        dev.outis.app.core.ui.components.SectionHeader("Reminder")
        PillRow {
            Pill("None", selected = state.reminder == null, onClick = { state.reminder = null })
            (if (allDay) TasksFormat.REMINDERS_ALLDAY else TasksFormat.REMINDERS_TIMED).forEach { (l, v) ->
                Pill(l, selected = state.reminder == v, onClick = { state.reminder = v })
            }
        }
        dev.outis.app.core.ui.components.SectionHeader("Notes")
        OutisTextField(state.notes, { state.notes = it }, placeholder = "Notes", singleLine = false,
            modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter))
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.End) {
            dev.outis.app.core.ui.components.PrimaryButton("Done", onClick = onDismiss, small = true)
        }
    }
}
