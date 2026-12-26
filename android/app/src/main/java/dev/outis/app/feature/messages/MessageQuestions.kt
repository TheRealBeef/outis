package dev.outis.app.feature.messages

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.messages.MessagesLogic.EntryAnswer
import kotlinx.coroutines.launch

/** Questions in messages (web messages/questions.js, server src/messages/questions.py): the questions as an
 * answer form (choices as radio / check rows like the wizard's questions, free text, checklist rows: tick =
 * done, Not done / Snooze pills, a date for a snooze, a note) and one Submit; answered = a read-only summary. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun MessageQuestionsView(m: UserMessage, onSubmit: suspend (kotlinx.serialization.json.JsonArray) -> Unit, onError: (String) -> Unit) {
    val c = MaterialTheme.colorScheme
    if (m.answers.isNotEmpty()) {
        CardGroup("Your answers", footer = "Answered. To change something, reply.") {
            MessagesLogic.summaryLines(m.answers).forEach { (q, a) ->
                Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm)) {
                    Text(q, style = MaterialTheme.typography.labelMedium, color = c.muted)
                    Text(a, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
        return
    }
    val values = remember(m.id) { mutableStateMapOf<String, String>() }
    val multi = remember(m.id) { mutableStateMapOf<String, Set<String>>() }
    val checks = remember(m.id) { mutableStateMapOf<String, Map<String, EntryAnswer>>() }
    var sending by remember(m.id) { mutableStateOf(false) }
    var problem by remember(m.id) { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        m.questions.forEachIndexed { i, q ->
            val title = "Q${i + 1} ${q.question}" + if (!q.required || q.kind == "checklist") " (optional)" else ""
            when {
                q.kind == "checklist" -> CardGroup(title) {
                    q.entries.forEachIndexed { n, e ->
                        val a = checks[q.id]?.get(e.id) ?: EntryAnswer()
                        fun set(next: EntryAnswer) { checks[q.id] = (checks[q.id].orEmpty()) + (e.id to next); problem = "" }
                        CheckRow(e.label, a.state == "done", { on -> set(a.copy(state = if (on) "done" else "")) }, divider = false)
                        FlowRow(Modifier.padding(horizontal = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                            Pill("Not done", selected = a.state == "not_done", onClick = { set(a.copy(state = if (a.state == "not_done") "" else "not_done")) })
                            Pill("Snooze", selected = a.state == "snooze", onClick = { set(a.copy(state = if (a.state == "snooze") "" else "snooze")) })
                        }
                        Column(Modifier.padding(horizontal = Space.md, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            if (a.state == "snooze") OutisTextField(a.date, { set(a.copy(date = it)) }, Modifier.fillMaxWidth(),
                                placeholder = "Snooze to (YYYY-MM-DD)", singleLine = true)
                            OutisTextField(a.note, { set(a.copy(note = it)) }, Modifier.fillMaxWidth(), placeholder = "Note (optional)", singleLine = true)
                        }
                        if (n < q.entries.lastIndex) androidx.compose.material3.HorizontalDivider(color = c.outlineVariant)
                    }
                }
                q.kind == "yes_no" -> CardGroup(title) {
                    listOf("Yes", "No").forEachIndexed { n, o -> RadioRow(o, values[q.id] == o, { values[q.id] = o; problem = "" }, divider = n == 0) }
                }
                MessagesLogic.isMulti(q) -> CardGroup(title) {
                    q.options.forEachIndexed { n, o ->
                        val picked = multi[q.id].orEmpty()
                        CheckRow(o.label, o.label in picked, { on -> multi[q.id] = if (on) picked + o.label else picked - o.label; problem = "" },
                            subtitle = o.description, divider = n < q.options.lastIndex)
                    }
                }
                q.options.isNotEmpty() -> CardGroup(title) {
                    q.options.forEachIndexed { n, o ->
                        RadioRow(o.label, values[q.id] == o.label, { values[q.id] = o.label; problem = "" }, subtitle = o.description, divider = n < q.options.lastIndex)
                    }
                }
                else -> Column(Modifier.padding(horizontal = Space.gutter)) {
                    OutisTextField(values[q.id].orEmpty(), { values[q.id] = it; problem = "" }, Modifier.fillMaxWidth(), label = title,
                        placeholder = when (q.kind) { "date" -> "YYYY-MM-DD"; "time" -> "HH:MM"; "number" -> "Number"; else -> "Your answer" },
                        singleLine = q.kind != "text", maxLines = if (q.kind == "text") 5 else 1)
                }
            }
        }
        if (problem.isNotBlank()) Text(problem, color = c.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter))
        Column(Modifier.padding(horizontal = Space.gutter)) {
            PrimaryButton("Submit", onClick = {
                val err = MessagesLogic.formError(m.questions, values, multi, checks)
                if (err.isNotBlank()) { problem = err; return@PrimaryButton }
                sending = true
                scope.launch {
                    try { onSubmit(MessagesLogic.answerRows(m.questions, values, multi, checks)) }
                    catch (e: kotlinx.coroutines.CancellationException) { throw e }
                    catch (e: Exception) { onError(e.userText()) }
                    sending = false
                }
            }, loading = sending, small = true)
        }
    }
}
