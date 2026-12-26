package dev.outis.app.feature.questions

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.FoldLine
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.notes.NotesIcons
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull


/**
 * A question card: asker line, title, per question its about chip (a page opens), folded excerpt and input;
 * Submit / Dismiss (+ Skip all on an open scoping round). Settled: "You said" rows, Dismissed, Closed: reason.
 */
@Composable
fun QuestionCardView(
    card: QuestionCard,
    onSubmit: (QAnswers) -> Unit,
    onDismiss: (skip: Boolean) -> Unit,
    modifier: Modifier = Modifier,
    busy: Boolean = false,
    error: String? = null,
    openNote: ((String) -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    OutisCard(modifier, selected = card.isOpen, contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.md)) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            QuestionCards.askerLine(card).takeIf { it.isNotBlank() }?.let {
                Text(it, style = MaterialTheme.typography.labelMedium, color = c.muted)
            }
            if (QuestionCards.showTitle(card) || !card.isOpen) {
                Text(card.title, style = MaterialTheme.typography.titleSmall, color = if (card.isOpen) c.onSurface else c.muted)
            }
            if (card.isOpen) {
                OpenForm(card, onSubmit, onDismiss, busy, openNote)
            } else {
                Settled(card)
            }
            error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.error) }
        }
    }
}

@Composable
private fun Settled(card: QuestionCard) {
    val c = MaterialTheme.colorScheme
    val rows = QuestionCards.youSaid(card)
    if (rows.isNotEmpty()) {
        Text("You said", style = MaterialTheme.typography.labelMedium, color = c.muted)
        rows.forEach { r ->
            Column {
                if (rows.size > 1 || r.question != card.title) Text(r.question, style = MaterialTheme.typography.bodySmall, color = c.muted)
                Text(r.answer.ifBlank { "(skipped)" }, style = MaterialTheme.typography.bodyMedium, color = if (r.answer.isBlank()) c.muted else c.onSurface)
            }
        }
        if (QuestionCards.isSent(card)) Text(QuestionCards.SENT_NOTE, style = MaterialTheme.typography.bodySmall, color = c.muted)
    }
    QuestionCards.settledLine(card)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted) }
}

/** One field's answer state. */
private class FieldState(initial: JsonElement?) {
    var value by mutableStateOf(initial)
    var note by mutableStateOf("")
    var noteOpen by mutableStateOf(false)
    var other by mutableStateOf("")
    var error by mutableStateOf<String?>(null)
}

/** The value sent: the "Other" text replaces a single choice / joins a multi. */
private fun valueOf(q: QItem, st: FieldState): JsonElement? {
    val other = st.other.replace(Regex("\\s+"), " ").trim()
    if (q.kind == "single" && other.isNotEmpty()) return JsonPrimitive(other)
    if (q.kind == "multi" && other.isNotEmpty()) return JsonArray(((st.value as? JsonArray) ?: JsonArray(emptyList())) + JsonPrimitive(other))
    return st.value
}

/** Field states per card, app-wide: typed answers outlive reloads and screens until the card settles. */
private object FormDrafts {
    private val all = HashMap<String, Map<String, FieldState>>()

    fun of(card: QuestionCard): Map<String, FieldState> {
        if (card.id.isBlank()) return card.questions.associate { it.id to FieldState(QuestionForm.initial(it)) }
        val have = all[card.id]
        if (have != null && have.keys == card.questions.map { it.id }.toSet()) return have
        return card.questions.associate { it.id to (have?.get(it.id) ?: FieldState(QuestionForm.initial(it))) }.also { all[card.id] = it }
    }

    fun drop(id: String) { all.remove(id) }
}

@Composable
private fun OpenForm(card: QuestionCard, onSubmit: (QAnswers) -> Unit, onDismiss: (Boolean) -> Unit, busy: Boolean, openNote: ((String) -> Unit)?) {
    val questions = card.questions
    if (questions.isEmpty()) return
    val steps = QuestionForm.steps(card.layout, questions.size)
    val reviewNeeded = questions.size > 1
    val states = remember(card.id, questions) { FormDrafts.of(card) }
    var index by rememberSaveable(card.id) { mutableStateOf(0) }
    var reviewing by rememberSaveable(card.id) { mutableStateOf(false) }
    if (index > questions.lastIndex) index = 0

    fun validate(list: List<QItem>): Boolean {
        var first: QItem? = null
        list.forEach { q ->
            val e = QuestionForm.error(q, valueOf(q, states.getValue(q.id)))
            states.getValue(q.id).error = e
            if (e != null && first == null) first = q
        }
        first?.let { if (steps) { index = questions.indexOf(it); reviewing = false } }
        return first == null
    }

    fun submit() {
        onSubmit(questions.associate { q -> q.id to (valueOf(q, states.getValue(q.id)) to states.getValue(q.id).note) })
        FormDrafts.drop(card.id)
    }

    fun advance() {
        if (reviewing) { submit(); return }
        if (steps) {
            if (!validate(listOf(questions[index]))) return
            if (index < questions.size - 1) { index++; return }
        }
        if (!validate(questions)) return
        if (reviewNeeded) reviewing = true else submit()
    }

    val muted = MaterialTheme.colorScheme.muted
    Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
        if (steps) {
            Text(if (reviewing) "Review (${questions.size}/${questions.size})" else "${index + 1}/${questions.size}",
                style = MaterialTheme.typography.labelSmall, color = muted)
        }
        if (reviewing) {
            Text("Check your answers", style = MaterialTheme.typography.titleSmall)
            questions.forEachIndexed { i, q ->
                val st = states.getValue(q.id)
                val v = valueOf(q, st)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Q${i + 1} ${q.question}", style = MaterialTheme.typography.bodySmall, color = muted)
                        Text(if (q.secret && !QuestionForm.isEmpty(v)) "(hidden)" else QuestionForm.answerText(q.kind, q.unit, v), style = MaterialTheme.typography.bodyMedium)
                        st.note.trim().takeIf { it.isNotEmpty() }?.let { Text("Note: $it", style = MaterialTheme.typography.bodySmall, color = muted) }
                    }
                    LinkButton("Edit", onClick = { reviewing = false; index = i })
                }
                if (i < questions.lastIndex) OutisDivider()
            }
        } else {
            questions.forEachIndexed { i, q ->
                if (steps && i != index) return@forEachIndexed
                key(q.id) { QuestionField(q, states.getValue(q.id), number = if (questions.size > 1) i + 1 else null, openNote = openNote) }
            }
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            val last = !steps || index >= questions.size - 1
            PrimaryButton(if (reviewing || (!reviewNeeded && last)) "Submit" else if (last) "Review" else "Next", onClick = ::advance, small = true,
                enabled = !busy, loading = busy)
            if (reviewing || (steps && index > 0)) {
                GhostButton("Back", onClick = {
                    if (reviewing) { reviewing = false; if (steps) index = questions.size - 1 } else index--
                }, small = true)
            }
            GhostButton("Dismiss", onClick = { onDismiss(false) }, small = true, enabled = !busy)
            if (card.scoping) GhostButton("Skip all", onClick = { onDismiss(true) }, small = true, enabled = !busy)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun QuestionField(q: QItem, st: FieldState, number: Int?, openNote: ((String) -> Unit)?) {
    val muted = MaterialTheme.colorScheme.muted
    var excerptOpen by remember(q.id) { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        q.about?.let { a ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text(QuestionForm.aboutWord(a.kind), style = MaterialTheme.typography.labelMedium, color = muted)
                val icon = when (a.kind) { "page" -> NotesIcons.Page; "folder" -> NotesIcons.Folder; "area" -> NotesIcons.Map; else -> NotesIcons.Tag }
                val open = if (a.kind == "page" && a.path.isNotBlank() && openNote != null) ({ openNote(a.path) }) else null
                Pill(a.label.ifBlank { a.path }, icon = icon, onClick = open)
            }
        }
        Text(
            (number?.let { "Q$it " } ?: "") + q.question + if (!q.required) " (optional)" else "",
            style = MaterialTheme.typography.titleSmall,
        )
        if (q.excerpt.isNotBlank()) {
            FoldLine(if (excerptOpen) "Excerpt" else "“${QuestionForm.excerptPreview(q.excerpt)}”", excerptOpen, { excerptOpen = !excerptOpen },
                color = muted, style = MaterialTheme.typography.bodySmall.copy(fontStyle = FontStyle.Italic), maxLines = 1)
            if (excerptOpen) Text(q.excerpt, Modifier.padding(start = Space.md), style = MaterialTheme.typography.bodySmall)
        }
        fun clear() { st.error = null }
        val list = (st.value as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()
        val one = (st.value as? JsonPrimitive)?.contentOrNull
        when (q.kind) {
            "single", "dropdown" -> {
                q.options.forEach { o ->
                    RadioRow(o.label, selected = one == o.label, subtitle = o.description, onClick = { st.value = JsonPrimitive(o.label); st.other = ""; clear() })
                }
                if (q.kind == "single") {
                    OutisTextField(st.other, { st.other = it; if (it.isNotBlank()) st.value = null; clear() }, Modifier.fillMaxWidth(), placeholder = "Other... (type your own answer)")
                }
            }
            "multi", "cards" -> {
                if (q.isMulti) {
                    q.options.forEach { o ->
                        CheckRow(o.label, checked = o.label in list, subtitle = o.description, onCheckedChange = { on ->
                            st.value = JsonArray((if (on) list + o.label else list - o.label).map(::JsonPrimitive)); clear()
                        })
                    }
                    if (q.kind == "multi") OutisTextField(st.other, { st.other = it; clear() }, Modifier.fillMaxWidth(), placeholder = "Other (added to selection)...")
                } else {
                    q.options.forEach { o -> RadioRow(o.label, selected = one == o.label, subtitle = o.description, onClick = { st.value = JsonPrimitive(o.label); clear() }) }
                }
            }
            "yes_no" -> Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                listOf("Yes", "No").forEach { l -> Pill(l, selected = one == l, onClick = { st.value = JsonPrimitive(l); clear() }) }
            }
            "rank" -> list.forEachIndexed { i, label ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("${i + 1}. $label", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                    OutisIconButton(OutisIcons.ChevronDown, "Move down: $label", enabled = i < list.lastIndex, size = dev.outis.app.core.ui.Dimens.controlSmall, onClick = {
                        st.value = JsonArray(list.toMutableList().also { it.add(i + 1, it.removeAt(i)) }.map(::JsonPrimitive))
                    })
                    OutisIconButton(OutisIcons.ChevronUp, "Move up: $label", enabled = i > 0, size = dev.outis.app.core.ui.Dimens.controlSmall, onClick = {
                        st.value = JsonArray(list.toMutableList().also { it.add(i - 1, it.removeAt(i)) }.map(::JsonPrimitive))
                    })
                }
            }
            "number" -> Row(verticalAlignment = Alignment.CenterVertically) {
                var text by remember { mutableStateOf(one.orEmpty()) }
                OutisTextField(text, { t ->
                    text = t
                    st.value = t.trim().toDoubleOrNull()?.let { d -> if (d % 1.0 == 0.0 && !t.contains('.')) JsonPrimitive(d.toLong()) else JsonPrimitive(d) }
                        ?: if (t.isBlank()) null else JsonPrimitive(t)
                    clear()
                }, Modifier.weight(1f), placeholder = q.placeholder, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
                q.unit?.let { Spacer(Modifier.width(Space.sm)); Text(it, style = MaterialTheme.typography.bodySmall, color = muted) }
            }
            "date", "time", "datetime" -> OutisTextField(
                one.orEmpty(), { st.value = if (it.isBlank()) null else JsonPrimitive(it.trim()); clear() }, Modifier.fillMaxWidth(),
                placeholder = when (q.kind) { "date" -> "YYYY-MM-DD"; "time" -> "HH:MM"; else -> "YYYY-MM-DD HH:MM" },
            )
            "schedule" -> ScheduleBuilder(q, st)
            else -> OutisTextField(
                one.orEmpty(), { st.value = if (it.isEmpty()) null else JsonPrimitive(it); clear() }, Modifier.fillMaxWidth(),
                placeholder = q.placeholder ?: "Type your answer", singleLine = q.secret, minLines = if (q.secret) 1 else 2,
                visualTransformation = if (q.secret) PasswordVisualTransformation() else VisualTransformation.None,
            )
        }
        if (q.allowNote) {
            LinkButton(if (st.noteOpen) "Hide details" else "Add details", onClick = { st.noteOpen = !st.noteOpen })
            if (st.noteOpen) OutisTextField(st.note, { st.note = it }, Modifier.fillMaxWidth(), placeholder = "Details for this answer", singleLine = false, minLines = 2)
        }
        st.error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ScheduleBuilder(q: QItem, st: FieldState) {
    var s by remember { mutableStateOf(QuestionForm.parseSchedule((q.default as? JsonPrimitive)?.contentOrNull)) }
    fun set(n: QuestionForm.Sched) {
        s = n
        st.value = QuestionForm.schedulePhrase(n).takeIf { it.isNotEmpty() }?.let(::JsonPrimitive)
        st.error = null
    }
    if (st.value == null && QuestionForm.schedulePhrase(s).isNotEmpty()) st.value = JsonPrimitive(QuestionForm.schedulePhrase(s))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        QuestionForm.PRESETS.forEach { (k, l) -> Pill(l, selected = s.preset == k, onClick = { set(s.copy(preset = k)) }) }
    }
    when (s.preset) {
        "weekly" -> FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            QuestionForm.DAYS.forEach { d -> Pill(d.replaceFirstChar { it.uppercase() }, selected = d in s.days, onClick = { set(s.copy(days = if (d in s.days) s.days - d else s.days + d)) }) }
        }
        "monthly" -> OutisTextField(s.day.toString(), { set(s.copy(day = it.toIntOrNull() ?: 0)) }, label = "Day of month", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
        "hours" -> OutisTextField(s.hours.toString(), { set(s.copy(hours = it.toIntOrNull() ?: 0)) }, label = "Every N hours", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
        "once" -> OutisTextField(s.date, { set(s.copy(date = it.trim())) }, label = "Date", placeholder = "YYYY-MM-DD")
        "custom" -> OutisTextField(s.text, { set(s.copy(text = it)) }, Modifier.fillMaxWidth(), placeholder = "daily 07:30")
    }
    if (s.preset !in setOf("hours", "custom")) OutisTextField(s.time, { set(s.copy(time = it.trim())) }, label = "Time (24h)", placeholder = "HH:MM")
    val phrase = QuestionForm.schedulePhrase(s)
    Text(if (phrase.isNotEmpty()) "Runs: $phrase" else "Pick the details.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

// ── surfaces outside the asking chat: answers go to /api/questions ───

/** How long a stale card shows "Already changed" before it leaves (web decisionRow.js `DECISION_STALE_SHOW_MS`). */
const val QUESTION_STALE_SHOW_MS = 2500L

/**
 * A card that answers through `/api/questions`; [onChanged] gets the settled server card. A card answered or closed
 * elsewhere meanwhile (409 stale) says "Already changed", then [onStale] (the list drops it).
 */
@Composable
fun QuestionCardBox(
    card: QuestionCard,
    api: QuestionsApi,
    onChanged: (QuestionCard) -> Unit,
    modifier: Modifier = Modifier,
    openNote: ((String) -> Unit)? = null,
    toast: (String) -> Unit = {},
    onStale: () -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    var busy by remember(card.id) { mutableStateOf(false) }
    var error by remember(card.id) { mutableStateOf<String?>(null) }
    var local by remember(card) { mutableStateOf(card) }
    fun run(done: String, call: suspend () -> QuestionCard?) {
        if (busy) return
        busy = true
        error = null
        scope.launch {
            try {
                val out = call()
                if (out != null) { local = out; onChanged(out) }
                toast(done)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                if (dev.outis.app.core.network.Decisions.isStale(e)) {
                    error = dev.outis.app.core.network.Decisions.staleText(e)
                    kotlinx.coroutines.delay(QUESTION_STALE_SHOW_MS)
                    onStale()
                } else error = e.userText()
            } finally {
                busy = false
            }
        }
    }
    QuestionCardView(
        local,
        onSubmit = { a -> run("Answer sent") { api.answer(card.id, a) } },
        onDismiss = { skip -> run(if (skip) "Skipped: the lead goes on its assumptions" else "Dismissed") { api.dismiss(card.id, skip) } },
        modifier = modifier, busy = busy, error = error, openNote = openNote,
    )
}

/**
 * A list of cards (project Overview "Waiting on you", the lead chat strip, Needs you): open cards, then
 * unread answers ([showSent]), then settled scoping rounds folded ([showEarlier]).
 */
@Composable
fun QuestionCardList(
    cards: List<QuestionCard>,
    api: QuestionsApi,
    onChanged: (QuestionCard) -> Unit,
    modifier: Modifier = Modifier,
    title: String? = "Waiting on you",
    showSent: Boolean = true,
    showEarlier: Boolean = false,
    openNote: ((String) -> Unit)? = null,
    toast: (String) -> Unit = {},
) {
    val open = QuestionCards.open(cards)
    val sent = if (showSent) QuestionCards.sent(cards) else emptyList()
    val earlier = if (showEarlier) QuestionCards.earlier(cards) else emptyList()
    if (open.isEmpty() && sent.isEmpty() && earlier.isEmpty()) return
    val muted = MaterialTheme.colorScheme.muted
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        if (title != null && open.isNotEmpty()) Text(title, style = MaterialTheme.typography.titleSmall)
        (open + sent).forEach { c -> key(c.id) { QuestionCardBox(c, api, onChanged, openNote = openNote, toast = toast) } }
        if (earlier.isNotEmpty()) {
            Text("Earlier rounds", style = MaterialTheme.typography.titleSmall, color = muted)
            earlier.forEach { c ->
                key(c.id) {
                    var fold by remember { mutableStateOf(false) }
                    FoldLine(QuestionCards.roundSummary(c), fold, { fold = !fold }, color = muted)
                    if (fold) QuestionCardView(c, onSubmit = {}, onDismiss = {})
                }
            }
        }
    }
}

/** Review walk: the cards asked about [page] (source walk), under "To check on this page". */
@Composable
fun PageQuestions(
    cards: List<QuestionCard>,
    page: String,
    api: QuestionsApi,
    onChanged: (QuestionCard) -> Unit,
    openNote: ((String) -> Unit)? = null,
    toast: (String) -> Unit = {},
) {
    val mine = QuestionCards.forPage(cards, page)
    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text("To check on this page", style = MaterialTheme.typography.labelLarge)
        if (QuestionCards.open(mine).isEmpty() && QuestionCards.sent(mine).isEmpty()) {
            Text("No open questions: read it with the lead for anything missing, then Next.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted)
        }
        QuestionCardList(mine, api, onChanged, title = null, openNote = openNote, toast = toast)
    }
}

/** Review tab slot: [page]'s walk cards, read from `/api/questions?project_id=`; re-read on the project's pings. */
@Composable
fun ProjectPageQuestions(
    api: QuestionsApi,
    projectId: String,
    page: String,
    openNote: ((String) -> Unit)? = null,
    toast: (String) -> Unit = {},
) {
    var cards by remember(projectId) { mutableStateOf<List<QuestionCard>>(emptyList()) }
    var reload by remember { mutableStateOf(0) }
    androidx.compose.runtime.LaunchedEffect(projectId, page, reload) {
        dev.outis.app.core.ui.attempt { api.list(projectId = projectId, status = "open,answered") }.getOrNull()?.let { cards = it }
    }
    androidx.compose.runtime.LaunchedEffect(projectId) {
        dev.outis.app.core.platform.events.LiveEvents.projects.collect { e ->
            if (e.projectId == projectId) { kotlinx.coroutines.delay(300); reload++ }
        }
    }
    PageQuestions(cards, page, api, onChanged = { reload++ }, openNote = openNote, toast = toast)
}
