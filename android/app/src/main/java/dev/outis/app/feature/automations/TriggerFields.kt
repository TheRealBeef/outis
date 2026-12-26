package dev.outis.app.feature.automations

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted


@Composable
private fun TriggerHelp(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** Amount + unit + before / after for calendar and dated events (web triggerFields.js `mountOffset`). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CalendarOffsetFields(s: FormState, update: ((FormState) -> FormState) -> Unit) {
    if (s.event !in TriggerLogic.CALENDAR_EVENTS) return
    val edge = when (s.event) { "todo_starts" -> "it starts"; "todo_ends" -> "it ends"; else -> "the date" }
    val dated = s.event in TriggerLogic.DATE_EVENTS
    val per = TriggerLogic.UNITS.firstOrNull { it.first == s.offsetUnit }?.third ?: 1
    val max = TriggerLogic.offsetMax(s.event)
    OutisTextField(s.offsetMinutes, { v -> update { it.copy(offsetMinutes = v.filter(Char::isDigit).take(6)) } }, Modifier.fillMaxWidth(),
        label = if (dated || s.offsetUnit != "m") "Amount" else "Minutes", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        errorText = s.offsetMinutes.toIntOrNull().let { if (it == null || it * per > max) "0 to ${max / per}" else null })
    if (dated || s.offsetUnit != "m") {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            TriggerLogic.UNITS.forEach { (key, label, _) -> Pill(label, selected = s.offsetUnit == key, onClick = { update { it.copy(offsetUnit = key) } }) }
        }
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        Pill("before $edge", selected = s.offsetBefore, onClick = { update { it.copy(offsetBefore = true) } })
        Pill("after $edge", selected = !s.offsetBefore, onClick = { update { it.copy(offsetBefore = false) } })
    }
    TriggerHelp(when (s.event) {
        "entity_date" -> "Facts with a date on an entity, and birthdays. Yearly dates recur; a changed date moves the run, a removed one cancels it. A date counts from 09:00."
        "note_follow_up" -> "Wiki pages with a follow-up date. A date alone counts from 09:00; after the run, clear or move the date."
        else -> "Calendar events and dated tasks from Tasks (synced with TickTick). Moving or deleting one moves or cancels its run."
    })
}

/** event_missing: the expected event and when it is due (web triggerFields.js `mountExpect`). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ExpectFields(s: FormState, events: List<TriggerEvent>, update: ((FormState) -> FormState) -> Unit) {
    if (s.event != TriggerLogic.EXPECT_EVENT) return
    val watchable = TriggerLogic.watchable(events)
    ChoiceField("Expected event", watchable.map { it.name to FormLogic.eventLabel(it.name) }, s.expectWatch,
        { v -> update { it.copy(expectWatch = v, conditions = if (v == it.expectWatch) it.conditions else emptyList()) } },
        Modifier.fillMaxWidth(), placeholder = "Pick an event")
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        TriggerLogic.EXPECT_EVERY.forEach { (key, label) -> Pill(label, selected = s.expectEvery == key, onClick = { update { it.copy(expectEvery = key) } }) }
    }
    if (s.expectEvery == "hours") {
        OutisTextField(s.expectHours, { v -> update { it.copy(expectHours = v.filter(Char::isDigit).take(4)) } }, Modifier.fillMaxWidth(),
            label = "Hours", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
    } else {
        if (s.expectEvery == "week" || s.expectEvery == "month") {
            OutisTextField(s.expectDay, { v -> update { it.copy(expectDay = v.filter(Char::isDigit).take(2)) } }, Modifier.fillMaxWidth(),
                label = if (s.expectEvery == "week") "Weekday (0 = Mon)" else "Day of month", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
        }
        OutisTextField(s.expectAt, { v -> update { it.copy(expectAt = v.take(5)) } }, Modifier.fillMaxWidth(), label = "Time (24h)", placeholder = "HH:MM",
            errorText = if (TriggerLogic.normClock(s.expectAt) == null) "HH:MM" else null)
    }
    TriggerHelp("Runs once for each period the expected event (matching the conditions below) did not arrive. Day 31 = the month's last day. " +
        "A period that began before you saved this is not checked.")
}

/** "Only when" conditions over the picked event's fields. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ConditionFields(s: FormState, fields: List<EventField>, update: ((FormState) -> FormState) -> Unit) {
    if (fields.isEmpty()) return
    fun set(i: Int, c: Condition) = update { st -> st.copy(conditions = st.conditions.toMutableList().also { it[i] = c }) }
    Text("Only when", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
    if (s.conditions.size > 1) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            Pill("all conditions hold", selected = s.filterMatch != "any", onClick = { update { it.copy(filterMatch = "all") } })
            Pill("any condition holds", selected = s.filterMatch == "any", onClick = { update { it.copy(filterMatch = "any") } })
        }
    }
    s.conditions.forEachIndexed { i, c ->
        val field = fields.firstOrNull { it.name == c.field } ?: fields.first()
        OutisCard(contentPadding = PaddingValues(Space.sm)) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                ChoiceField("Field", fields.map { it.name to it.label }, field.name, { v ->
                    val ops = TriggerLogic.opsFor(fields.firstOrNull { it.name == v }).map { it.first }
                    set(i, c.copy(field = v, op = if (c.op in ops) c.op else "equals", value = "", values = emptyList()))
                }, Modifier.fillMaxWidth())
                ChoiceField("Test", TriggerLogic.opsFor(field), c.op, { v -> set(i, c.copy(op = v)) }, Modifier.fillMaxWidth())
                ConditionValue(field, c) { set(i, it) }
                GhostButton("Remove", onClick = { update { st -> st.copy(conditions = st.conditions.filterIndexed { j, _ -> j != i }) } }, small = true)
            }
        }
    }
    GhostButton("Add condition", onClick = { update { it.copy(conditions = it.conditions + Condition(fields.first().name)) } }, small = true)
    TriggerHelp((if (s.conditions.isEmpty()) "No conditions: every event counts. " else "") +
        "Not case sensitive. Other events neither count toward a run nor reach it.")
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ConditionValue(field: EventField, c: Condition, onChange: (Condition) -> Unit) {
    when {
        c.op == "one_of" && field.choices.isNotEmpty() -> FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            field.choices.forEach { v ->
                Pill(v, variant = PillVariant.Toggle, selected = v in c.values,
                    onClick = { onChange(c.copy(values = if (v in c.values) c.values - v else c.values + v)) })
            }
        }
        c.op == "one_of" -> {
            var pending by remember(c.field) { mutableStateOf("") }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                c.values.forEach { v -> Pill(v, variant = PillVariant.Input, onRemove = { onChange(c.copy(values = c.values - v)) }) }
            }
            OutisTextField(pending, { pending = it }, Modifier.fillMaxWidth(), label = "Value", placeholder = "Add a value")
            GhostButton("Add value", onClick = {
                val v = pending.trim()
                if (v.isNotEmpty() && v !in c.values) onChange(c.copy(values = c.values + v))
                pending = ""
            }, small = true, enabled = pending.isNotBlank())
        }
        field.choices.isNotEmpty() && (c.op == "equals" || c.op == "not_equals") ->
            ChoiceField("Value", field.choices.map { it to it }, c.value, { v -> onChange(c.copy(value = v)) }, Modifier.fillMaxWidth(), placeholder = "Pick a value")
        field.isNumber -> OutisTextField(c.value, { v -> onChange(c.copy(value = v.filter { it.isDigit() || it == '.' || it == '-' }.take(20))) },
            Modifier.fillMaxWidth(), label = "Value", placeholder = "Number", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
        else -> OutisTextField(c.value, { v -> onChange(c.copy(value = v.take(200))) }, Modifier.fillMaxWidth(), label = "Value",
            placeholder = if (c.op == "regex") "e.g. ^invoice" else "Value")
    }
}

/** Watched folders of file_added / file_changed (web triggerFields.js `mountFolder`). */
@Composable
internal fun FolderFields(s: FormState, update: ((FormState) -> FormState) -> Unit) {
    if (s.event !in TriggerLogic.FOLDER_EVENTS) return
    OutisTextField(s.folders, { v -> update { it.copy(folders = v.take(2000)) } }, Modifier.fillMaxWidth(),
        label = "Watched folders (one per line)", placeholder = "Shared/Inbox", singleLine = false)
    OutisTextField(s.settleSeconds, { v -> update { it.copy(settleSeconds = v.filter(Char::isDigit).take(4)) } }, Modifier.fillMaxWidth(),
        label = "Settle (seconds)", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("Include subfolders", s.folderRecursive, { v -> update { it.copy(folderRecursive = v) } })
    }
    TriggerHelp("Workspace folders (e.g. Shared/Inbox) or a configured mount. A file counts once it has stopped changing for the settle time; " +
        "each version fires once, also across restarts. Files already there when the watch starts are left alone (Run now handles them).")
}

/** "Only start between set hours" for event and webhook triggers. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun WindowFields(s: FormState, update: ((FormState) -> FormState) -> Unit) {
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("Only start between set hours", s.windowOn, { v -> update { it.copy(windowOn = v) } },
            subtitle = "Outside the window triggers wait and run together when it opens.")
    }
    if (!s.windowOn) return
    OutisTextField(s.windowFrom, { v -> update { it.copy(windowFrom = v.take(5)) } }, Modifier.fillMaxWidth(), label = "From (24h)", placeholder = "HH:MM",
        errorText = if (TriggerLogic.normClock(s.windowFrom) == null) "HH:MM" else null)
    OutisTextField(s.windowTo, { v -> update { it.copy(windowTo = v.take(5)) } }, Modifier.fillMaxWidth(), label = "To (24h)", placeholder = "HH:MM",
        errorText = if (TriggerLogic.normClock(s.windowTo) == null) "HH:MM" else null)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        ScheduleText.DAY_LABELS.forEachIndexed { i, d ->
            Pill(d, selected = i in s.windowDays, onClick = {
                update { it.copy(windowDays = if (i in it.windowDays) it.windowDays - i else it.windowDays + i) }
            })
        }
    }
    TriggerHelp("In the automation time zone; \"To\" before \"From\" runs overnight.")
}
