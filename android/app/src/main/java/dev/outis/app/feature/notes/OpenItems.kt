package dev.outis.app.feature.notes

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.attemptBlocking
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.QuestionAction
import dev.outis.app.core.ui.components.QuestionCard
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.today.KnowledgeQuestionCards
import dev.outis.app.feature.today.KnowledgeQuestionsState
import dev.outis.app.feature.today.QuestionHome
import dev.outis.app.feature.today.rememberKnowledgeQuestions
import dev.outis.app.feature.today.s
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class OpenItemTask(val id: String = "", val status: String = "open", val due: String? = null)

/** One item (src/vault/open_items_store.py `query` row). */
@Serializable
data class OpenItem(
    val handle: String = "",
    val path: String = "",
    val title: String = "",
    val line: Int = 0,
    val type: String = "task",
    val status: String = "open",
    val form: String = "list",
    val text: String = "",
    val heading: String = "",
    val parent: String = "",
    val depth: Int = 0,
    val due: String? = null,
    val scheduled: String? = null,
    val task: OpenItemTask? = null,
)

@Serializable
data class OpenItemsView(
    val items: List<OpenItem> = emptyList(),
    val total: Int = 0,
    val today: String = "",
    /** Open items per type, whatever the filters. */
    val open: Map<String, Int> = emptyMap(),
    /** The project's page paths (only asked with a project). */
    val pages: List<String> = emptyList(),
)

@Serializable
data class OpenItemChange(val ok: Boolean = false, val text: String = "", val undo: String? = null)

suspend fun NotesApi.openItems(status: String, type: String, project: String, text: String, limit: Int? = null): OpenItemsView =
    http.get("/api/vault/open-items", mapOf("status" to status, "type" to type.ifEmpty { null },
        "project" to project.ifEmpty { null }, "text" to text.trim().ifEmpty { null }, "limit" to limit)).decode(OpenItemsView.serializer())

suspend fun NotesApi.openItemChange(action: String, handle: String, extra: Map<String, String> = emptyMap()): OpenItemChange =
    http.postJson("/api/vault/open-items/$action", buildJsonObject {
        put("handle", handle)
        extra.forEach { (k, v) -> put(k, JsonPrimitive(v)) }
    }).decode(OpenItemChange.serializer())

suspend fun NotesApi.openItemUndo(runId: String) {
    http.postJson("/api/bulk-tidy/undo", buildJsonObject { put("run_id", runId) })
}

/** Pure rules of the view (web vault/openItems.js). */
object OpenItemsText {
    const val QUESTION = "question"
    const val TASK = "task"
    val KINDS = listOf(QUESTION to "Questions", TASK to "Tasks")
    val STATUSES = listOf("open" to "Open", "done" to "Done", "all" to "All")
    val WHENS = listOf("" to "Any date", "overdue" to "Overdue", "week" to "Next 7 days", "dated" to "Dated")

    fun day(i: OpenItem): String = i.due ?: i.scheduled ?: ""

    fun late(i: OpenItem, today: String): Boolean = i.status == "open" && day(i).isNotEmpty() && today.isNotEmpty() && day(i) < today

    /** Date filter on the client, like the web. */
    fun keep(i: OpenItem, whenKey: String, today: String): Boolean {
        val d = day(i)
        return when (whenKey) {
            "overdue" -> d.isNotEmpty() && d < today
            "week" -> d.isNotEmpty() && attempt { d <= java.time.LocalDate.parse(today).plusDays(7).toString() }.getOrDefault(true)
            "dated" -> d.isNotEmpty()
            else -> true
        }
    }

    /** Pages (path, rows) with the earliest date first, then by path; rows by line. */
    fun byPage(items: List<OpenItem>): List<Pair<String, List<OpenItem>>> =
        items.groupBy { it.path }.toList()
            .sortedWith(compareBy({ p -> p.second.map { day(it) }.filter { it.isNotEmpty() }.minOrNull() ?: "9999" }, { it.first }))
            .map { (path, rows) -> path to rows.sortedBy { it.line } }

    fun dateChip(i: OpenItem, today: String): String? = day(i).takeIf { it.isNotEmpty() }?.let { if (late(i, today)) "overdue $it" else it }

    /** Heading › parent task; a heading that repeats the page title is left out. */
    fun context(i: OpenItem): String = listOf(i.heading.takeIf { it != i.title }.orEmpty(), i.parent).filter { it.isNotEmpty() }.joinToString(" › ")

    /** The kind shown first when none was picked: Questions, unless only tasks wait. */
    fun firstKind(questions: Int, tasks: Int): String = if (questions > 0 || tasks == 0) QUESTION else TASK

    /** (row key, item) that stays the same when lines above move; twins on one page are numbered. */
    fun keyed(items: List<OpenItem>): List<Pair<String, OpenItem>> {
        val twins = mutableMapOf<String, Int>()
        return items.map { i ->
            val base = "${i.path}\n${i.text}"
            val n = twins.getOrDefault(base, 0)
            twins[base] = n + 1
            "q-$n-$base" to i
        }
    }

    /** Schedule field: "YYYY-MM-DD" or "YYYY-MM-DD HH:MM"; null = not a date. */
    fun whenOf(text: String): String? {
        val t = text.trim()
        return t.takeIf { Regex("""\d{4}-\d{2}-\d{2}( \d{1,2}:\d{2})?""").matches(it) }
    }
}

val OpenItemsIcon: ImageVector get() = OutisIcons.ListChecks

/** Library > Wiki "Open items" (and a project's items: [project] = its id): Questions (what Outis asks about pages and
 * question lines on them, one after another) and Tasks. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun OpenItemsScreen(ui: NotesUi, project: String = "", top: (@Composable () -> Unit)? = null,
                    questions: KnowledgeQuestionsState = rememberKnowledgeQuestions(ui.ctx.container.api, QuestionHome.Wiki)) {
    var kind by remember { mutableStateOf(ui.prefs.openItemsKind) }
    var view by remember { mutableStateOf<OpenItemsView?>(null) }
    var viewKind by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("open") }
    var whenKey by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var text by remember { mutableStateOf("") }
    var scheduling by remember { mutableStateOf<OpenItem?>(null) }
    var putOff by remember { mutableStateOf(setOf<String>()) }
    val fields = remember { mutableMapOf<String, FocusRequester>() }
    fun field(key: String) = fields.getOrPut(key) { FocusRequester() }
    OnLive("wiki") { reload++ }
    LaunchedEffect(query) { if (query != text) { delay(300); text = query } }
    LaunchedEffect(reload, kind, status, text) {
        val k = kind.ifEmpty { OpenItemsText.QUESTION }
        attempt { ui.api.openItems(if (k == OpenItemsText.TASK) status else "open", k, project, text) }
            .onSuccess { view = it; viewKind = k; error = null }.onFailure { error = it.userText() }
        refreshing = false
    }
    val own = view?.pages.orEmpty().toSet()
    val asked = questions.list.orEmpty().filter { project.isEmpty() || it.link?.s("path") in own }
    val open = view?.open.orEmpty()
    val questionCount = asked.size + (open[OpenItemsText.QUESTION] ?: 0)
    val taskCount = open[OpenItemsText.TASK] ?: 0
    val ready = view != null && (questions.list != null || questions.error != null)
    LaunchedEffect(ready) { if (ready && kind.isEmpty()) kind = OpenItemsText.firstKind(questionCount, taskCount) }

    fun act(action: String, item: OpenItem, extra: Map<String, String> = emptyMap(), onDone: (Boolean) -> Unit = {}) {
        ui.scope.launch {
            attempt { ui.api.openItemChange(action, item.handle, extra) }
                .onSuccess { out ->
                    reload++
                    onDone(true)
                    val run = out.undo
                    if (run == null) ui.toast(out.text)
                    else ui.snackbar.toast(ui.scope, out.text, action = "Undo") {
                        attempt { ui.api.openItemUndo(run) }.onSuccess { reload++ }.onFailure { ui.toast("Could not undo: ${it.userText()}") }
                    }
                }
                .onFailure { onDone(false); ui.toast(it.userText()) }
        }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(ui.snackbar) },
        topBar = { if (top != null) top() else OutisTopBar(if (project.isEmpty()) "Open items" else "Project open items", onBack = { ui.back() }, icon = OpenItemsIcon) },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++; ui.scope.launch { questions.load() } },
            modifier = Modifier.fillMaxSize().padding(pad)) {
            val v = view
            when {
                v == null && error != null -> ErrorState("Open items could not be loaded: $error", onRetry = { reload++ })
                v == null || kind.isEmpty() -> LoadingState()
                else -> {
                    val lines = remember(v, viewKind) { if (viewKind == OpenItemsText.QUESTION) OpenItemsText.keyed(v.items) else emptyList() }
                    val shownAsked = asked.filter { q -> text.isBlank() || listOf(q.name, q.question, q.quote).any { it.contains(text.trim(), ignoreCase = true) } }
                    val now = lines.filter { it.first !in putOff }
                    val later = lines.filter { it.first in putOff }
                    val order = shownAsked.map { "a-" + it.id } + now.sortedBy { it.second.path }.map { it.first } + later.map { it.first }
                    /** The field after [key] (else the one before it) takes the focus; one that is off screen cannot. */
                    fun next(key: String) {
                        val at = order.indexOf(key)
                        val to = order.getOrNull(at + 1) ?: order.getOrNull(at - 1) ?: return
                        attemptBlocking { field(to).requestFocus() }
                    }
                    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = Space.sm, bottom = Space.xxl * 2)) {
                        item(key = "kinds") {
                            SegmentedTabs(
                                OpenItemsText.KINDS.map { (k, label) -> TabItem(label, count = if (k == OpenItemsText.QUESTION) questionCount else taskCount) },
                                selected = OpenItemsText.KINDS.indexOfFirst { it.first == kind },
                                onSelect = { kind = OpenItemsText.KINDS[it].first; ui.prefs.openItemsKind = kind },
                                modifier = Modifier.padding(horizontal = Space.gutter),
                            )
                        }
                        item(key = "bar") {
                            if (kind == OpenItemsText.TASK) FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.gutter),
                                horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                Pick(OpenItemsText.STATUSES, status) { status = it }
                                Pick(OpenItemsText.WHENS, whenKey) { whenKey = it }
                            }
                            OutisTextField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
                                placeholder = "Search", leadingIcon = NotesIcons.Search)
                        }
                        if (viewKind != kind) item(key = "loading") { LoadingState() }
                        else if (kind == OpenItemsText.QUESTION) {
                            if (order.isEmpty()) item(key = "empty") {
                                EmptyState(if (text.isBlank()) "No questions" else "Nothing matches.",
                                    body = if (text.isBlank()) "What Outis asks about your pages, and questions written on them (- [?]), show here." else null)
                            }
                            if (shownAsked.isNotEmpty()) item(key = "asked") {
                                SectionHeader("Outis asks", count = shownAsked.size)
                                KnowledgeQuestionCards(questions, Modifier.fillMaxWidth(), showEmpty = false, toast = ui::toast, rows = shownAsked,
                                    undoable = ui::undoable, fieldModifier = { Modifier.focusRequester(field("a-" + it.id)) }, onTyped = { next("a-" + it.id) })
                            }
                            now.groupBy { it.second.path }.toSortedMap().forEach { (path, rows) ->
                                item(key = "h-$path") {
                                    SectionHeader(rows.first().second.title.ifEmpty { path }, count = rows.size, action = { LinkButton("Open", { ui.openPage(path) }) })
                                }
                                items(rows, key = { it.first }) { (key, i) ->
                                    LineQuestion(i, field(key), later = false, onPutOff = { putOff = putOff + key }, onOpen = null) { answer, done ->
                                        next(key)
                                        act("answer", i, mapOf("answer" to answer), done)
                                    }
                                }
                            }
                            if (later.isNotEmpty()) item(key = "later") { SectionHeader("For later", count = later.size) }
                            items(later, key = { "later-" + it.first }) { (key, i) ->
                                LineQuestion(i, field(key), later = true, onPutOff = { putOff = putOff - key }, onOpen = { ui.openPage(i.path) }) { answer, done ->
                                    next(key)
                                    act("answer", i, mapOf("answer" to answer), done)
                                }
                            }
                            if (lines.size < v.total) item(key = "more") {
                                Text("Showing ${lines.size} of ${v.total} questions on pages; the next ones come up as you answer.",
                                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                                    modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                            }
                        } else {
                            val rows = v.items.filter { OpenItemsText.keep(it, whenKey, v.today) }
                            if (rows.isEmpty()) item(key = "empty") {
                                EmptyState(if (status == "open" && whenKey.isEmpty() && text.isBlank()) "No open tasks" else "Nothing matches.",
                                    body = if (status == "open" && whenKey.isEmpty() && text.isBlank()) "Tasks (- [ ]) written in wiki pages show here." else null)
                            }
                            if (v.items.size < v.total) item(key = "more") {
                                Text("Showing ${rows.size} of ${v.total} tasks", style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                            }
                            OpenItemsText.byPage(rows).forEach { (path, items) ->
                                item(key = "h-$path") {
                                    SectionHeader(items.first().title.ifEmpty { path }, count = items.size,
                                        action = { LinkButton("Open", { ui.openPage(path) }) })
                                }
                                cardItems(items, key = { "i-" + it.handle }) { it ->
                                    ItemRow(it, v.today, onTick = { done -> act(if (done) "tick" else "untick", it) },
                                        onSchedule = { scheduling = it }, onUnschedule = { act("unschedule", it) })
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    scheduling?.let { item ->
        var text by remember(item.handle) { mutableStateOf(OpenItemsText.day(item)) }
        val ok = OpenItemsText.whenOf(text)
        OutisDialog(onDismiss = { scheduling = null }, title = if (item.task != null) "Reschedule" else "Schedule",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text(item.text, style = MaterialTheme.typography.bodyMedium)
                    OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), placeholder = "YYYY-MM-DD or YYYY-MM-DD HH:MM",
                        supportingText = "A Tasks item on that day (synced to TickTick); the line gets the date.")
                }
            },
            confirmButton = { PrimaryButton("Schedule", { ok?.let { act("schedule", item, mapOf("when" to it)) }; scheduling = null }, enabled = ok != null) },
            dismissButton = { GhostButton("Cancel", { scheduling = null }, small = true) })
    }
}

/** A question line of a page: the answer goes onto the page (with Undo); putting it off changes nothing there. */
@Composable
private fun LineQuestion(i: OpenItem, field: FocusRequester, later: Boolean, onPutOff: () -> Unit, onOpen: (() -> Unit)?,
                         onAnswer: (String, (Boolean) -> Unit) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    QuestionCard(
        question = i.text,
        text = text,
        onText = { text = it },
        onOption = {},
        onAnswer = { busy = true; onAnswer(text.trim()) { ok -> busy = false; if (ok) text = "" } },
        modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
        meta = listOf(if (later) i.title.ifEmpty { i.path } else "", OpenItemsText.context(i)).filter { it.isNotEmpty() }.joinToString(" · "),
        onMeta = onOpen,
        actions = listOf(QuestionAction(if (later) "Back to the list" else "Skip for now", onPutOff)),
        busy = busy,
        fieldModifier = Modifier.focusRequester(field),
    )
}

@Composable
private fun Pick(options: List<Pair<String, String>>, value: String, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        LinkButton(options.firstOrNull { it.first == value }?.second ?: options.first().second, { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { (k, label) ->
                DropdownMenuItem(text = { Text(label) }, onClick = { open = false; if (k != value) onPick(k) },
                    trailingIcon = if (k == value) ({ androidx.compose.material3.Icon(OutisIcons.Check, "Current") }) else null)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ItemRow(i: OpenItem, today: String, onTick: (Boolean) -> Unit, onSchedule: () -> Unit, onUnschedule: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val small = MaterialTheme.typography.bodySmall
    Column(Modifier.fillMaxWidth().padding(start = Space.md + Space.md * i.depth.coerceAtMost(4), end = Space.md, top = Space.sm, bottom = Space.sm),
        verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            val done = i.status == "done" || i.status == "cancelled"
            OutisIconButton(if (done) NotesIcons.BoxChecked else NotesIcons.Box, if (done) "Untick: ${i.text}" else "Tick: ${i.text}",
                onClick = { onTick(!done) }, size = Dimens.controlSmall)
            Text(i.text, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            OpenItemsText.dateChip(i, today)?.let { Badge(it, tone = if (OpenItemsText.late(i, today)) BadgeTone.Warn else BadgeTone.Neutral) }
            i.task?.let { Badge("task ${it.status}", tone = BadgeTone.Accent) }
            OpenItemsText.context(i).takeIf { it.isNotEmpty() }?.let { Text(it, style = small, color = c.muted) }
        }
        if (i.status == "open") Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (i.form != "fm") GhostButton(if (i.task != null) "Reschedule" else "Schedule", onSchedule, small = true)
            if (i.task != null) GhostButton("Unschedule", onUnschedule, small = true)
        }
    }
}
