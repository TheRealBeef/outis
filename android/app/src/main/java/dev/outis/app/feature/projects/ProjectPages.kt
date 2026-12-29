package dev.outis.app.feature.projects

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.style.TextOverflow
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.LoadState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.SheetAction
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.collectLatest
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters


@Serializable
data class TimelineProject(val id: String = "", val name: String = "", val category: String = "", val status: String = "", val topic: String = "",
                           @SerialName("one_off") val oneOff: Boolean = false, val waiting: ProjectWaiting? = null, val entries: List<LogEntry> = emptyList())

@Serializable
data class TimelineView(val start: String = "", val end: String = "", val weeks: Int = 26, val older: Boolean = false, val projects: List<TimelineProject> = emptyList())

@Serializable
data class IdeaTopic(val id: String = "", val name: String = "", val ideas: List<LogEntry> = emptyList(), val projects: List<TopicRef> = emptyList())

@Serializable
data class IdeasView(val topics: List<IdeaTopic> = emptyList(), val unsorted: List<LogEntry> = emptyList(), val sorting: Boolean = false)

@Serializable
data class QuietProject(val id: String = "", val name: String = "", val picture: ProjectPicture? = null, val since: String = "", val progress: ProjectProgress? = null,
                        val waiting: ProjectWaiting? = null, val last: LogEntry? = null)

@Serializable
data class WeeklyView(val since: String = "", @SerialName("done_at") val doneAt: String = "", @SerialName("stale_days") val staleDays: Int = 21,
                      val entries: List<LogEntry> = emptyList(), val quiet: List<QuietProject> = emptyList(), @SerialName("quiet_total") val quietTotal: Int = 0)

@Serializable
data class WeeklyDone(val before: String = "")

internal val PROJECT_PAGES = listOf(Triple("timeline", "Timeline", OutisIcons.CalendarRange), Triple("ideas", "Ideas", OutisIcons.Lightbulb), Triple("weekly", "Weekly review", OutisIcons.ListChecks))

object PagesLogic {
    fun area(p: TimelineProject): String = p.category.ifEmpty { if (p.oneOff) "One-off" else "No area" }
    fun count(n: Int, one: String, many: String = "${one}s"): String = "$n ${if (n == 1) one else many}"

    private val HIDDEN_WORDS = listOf("done", "archived", "one-off")
    private fun kind(p: TimelineProject) = if (p.oneOff) "one-off" else p.status

    /** Shown without All: active, paused, and done with something logged in this time. */
    fun isOpen(p: TimelineProject): Boolean = kind(p) !in HIDDEN_WORDS || (kind(p) == "done" && p.entries.isNotEmpty())

    /** "done" / "archived" beside a row's name. */
    fun statusWord(p: TimelineProject): String = p.status.takeIf { it in HIDDEN_WORDS && !p.oneOff }.orEmpty()

    /** "6 hidden: 1 done, 3 archived, 2 one-off" / "" ([rows]: all of the filters; the journal counts only those with entries). */
    fun hiddenLine(rows: List<TimelineProject>, journal: Boolean): String {
        val out = rows.filter { !isOpen(it) && (!journal || it.entries.isNotEmpty()) }
        if (out.isEmpty()) return ""
        return "${out.size} hidden: " + HIDDEN_WORDS.mapNotNull { k -> out.count { kind(it) == k }.takeIf { it > 0 }?.let { "$it $k" } }.joinToString(", ")
    }

    /** One row per project: the quiet ones, then the others with entries; both newest entry first. */
    fun weekly(v: WeeklyView): Pair<List<Pair<QuietProject, List<LogEntry>>>, List<Pair<TopicRef, List<LogEntry>>>> {
        val by = v.entries.filter { it.project != null }.groupBy { it.project!!.id }
        val quiet = v.quiet.map { it to by[it.id].orEmpty() }
        val still = v.quiet.map { it.id }.toSet()
        return quiet to by.filterKeys { it !in still }.values.map { it.first().project!! to it }
    }

    fun quietLine(q: QuietProject): String = (if (q.progress != null) "Last progress " else "No progress marked; last activity ") + DateText.isoDate(q.since) +
        q.progress?.note.orEmpty().let { if (it.isBlank()) "" else ": $it" } + q.waiting?.let { " · waiting on ${it.text}" }.orEmpty()

    /** Projects of the filters, open or not; a search keeps only the entries it finds, unless the name matches. */
    fun all(v: TimelineView, q: String, area: String): List<TimelineProject> {
        val needle = q.trim()
        return v.projects.filter { it.topic.isEmpty() && (area.isEmpty() || area(it) == area) }.mapNotNull { p ->
            if (p.name.contains(needle, ignoreCase = true)) p
            else p.copy(entries = p.entries.filter { it.text.contains(needle, ignoreCase = true) }).takeIf { it.entries.isNotEmpty() }
        }
    }

    /** (Monday, its entries), newest first. */
    fun journal(rows: List<TimelineProject>): List<Pair<LocalDate, List<Pair<TimelineProject, LogEntry>>>> =
        rows.flatMap { p -> p.entries.map { p to it } }.sortedByDescending { it.second.day }
            .mapNotNull { x -> LogText.date(x.second.day)?.let { it.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)) to x } }
            .groupBy({ it.first }, { it.second }).toList()

    /** Entries per week of the window, oldest first; [look] = only those. */
    fun perWeek(v: TimelineView, entries: List<LogEntry>, look: String? = null): List<Int> {
        val start = LogText.date(v.start) ?: return emptyList()
        val out = MutableList(v.weeks) { 0 }
        entries.forEach { e -> if (look == null || e.look == look) LogText.date(e.day)?.let { d ->
            out[(ChronoUnit.DAYS.between(start, d) / 7).toInt().coerceIn(0, v.weeks - 1)]++ } }
        return out
    }
}

/** What every page needs. */
private class PageCtx(val api: ProjectViewsApi, val scope: CoroutineScope, val snack: SnackbarHostState,
                      val open: (String, Int) -> Unit, val openChat: (String) -> Unit, val review: () -> Unit, val entry: (EntryAt) -> Unit)

@Composable
internal fun ProjectPageScreen(ctx: FeatureContext, page: String, onOpen: (String, Int) -> Unit, onBack: () -> Unit) {
    val api = remember { ProjectViewsApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var at by remember { mutableStateOf<EntryAt?>(null) }
    var reviewing by remember { mutableStateOf(false) }
    val projects = rememberMoveTargets(ctx.container.api)
    var changes by remember { mutableIntStateOf(0) }
    OnResumeAgain { changes++ }
    LaunchedEffect(Unit) { dev.outis.app.core.platform.events.LiveEvents.projects.collectLatest { kotlinx.coroutines.delay(ProjectEvents.DEBOUNCE_MS); changes++ } }
    val life = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(life) {
        dev.outis.app.core.platform.events.pollWhileResumed(30_000, lifecycle = life) {
            if (!dev.outis.app.core.platform.events.LiveEvents.streamUp) changes++
            true
        }
    }
    val openChat: (String) -> Unit = { ctx.openChatFrom(it, "projects", PAGE_ARG + page) }
    val p = remember(onOpen) { PageCtx(api, scope, snack, onOpen, openChat, { reviewing = true }) { at = it } }
    Scaffold(topBar = { OutisTopBar(PROJECT_PAGES.first { it.first == page }.second, onBack = onBack) }, snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background) { pad ->
        Column(Modifier.padding(pad)) {
            when (page) { "ideas" -> IdeasPage(p, changes); "weekly" -> WeeklyPage(p, changes); else -> TimelinePage(p, changes) }
        }
    }
    if (reviewing) ListReviewDialog("projects", ctx.container.api, openProject = { onOpen(it, TAB_REVIEW) },
        toast = { scope.runAction(snack) { snack.showSnackbar(it) } }, onDismiss = { reviewing = false })
    EntryActions(at, { at = it }, api, projects, scope, snack, { changes++ }, openChat, { onOpen(it, TAB_OVERVIEW) })
}

/** Load once, then quietly on every change. */
@Composable
private fun <T> rememberPage(changes: Int, vararg keys: Any?, fetch: suspend () -> T): LoadState<T> {
    val st = rememberLoad(*keys) { fetch() }
    var seen by remember { mutableIntStateOf(changes) }
    LaunchedEffect(changes) { if (changes != seen) { seen = changes; st.nudge() } }
    return st
}

@Composable
private fun Muted(text: String, modifier: Modifier = Modifier) = Text(text, modifier, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)


@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TimelinePage(p: PageCtx, changes: Int) {
    var back by rememberSaveable { mutableIntStateOf(0) }
    var q by rememberSaveable { mutableStateOf("") }
    var area by rememberSaveable { mutableStateOf("") }
    var bars by rememberSaveable { mutableStateOf(false) }
    var opened by rememberSaveable { mutableStateOf(listOf<String>()) }
    val context = androidx.compose.ui.platform.LocalContext.current
    val store = remember { context.getSharedPreferences("project_board_view", android.content.Context.MODE_PRIVATE) }
    var everything by remember { mutableStateOf(store.getBoolean("timeline_all", false)) }
    fun show(all: Boolean) { everything = all; store.edit().putBoolean("timeline_all", all).apply() }
    val load = rememberPage(changes, back) { p.api.timeline(back) }
    SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search projects and entries")
    LoadBox(load.state, load.refreshing, load::refresh) { v ->
        val all = PagesLogic.all(v, q, area)
        val rows = if (everything) all else all.filter(PagesLogic::isOpen)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.lg)) {
            item {
                FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    Pill("Journal", selected = !bars, icon = OutisIcons.FileText, onClick = { bars = false })
                    Pill("By area", selected = bars, icon = OutisIcons.List, onClick = { bars = true })
                    v.projects.filter { it.topic.isEmpty() && (everything || PagesLogic.isOpen(it) || PagesLogic.area(it) == area) }.map(PagesLogic::area).distinct().sorted().let { areas ->
                        if (areas.size > 1) areas.forEach { a -> Pill(a, selected = a == area, onClick = { area = if (a == area) "" else a }) }
                    }
                }
                Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Muted("Show")
                    MenuPill("Active and paused", if (everything) "all" else "", listOf("" to "Active and paused", "all" to "All")) { show(it == "all") }
                }
                val hidden = if (everything) "" else PagesLogic.hiddenLine(all, journal = !bars)
                if (hidden.isNotEmpty()) GhostButton(hidden, { show(true) }, Modifier.padding(horizontal = Space.gutter), icon = OutisIcons.Eye, small = true)
                Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                    OutisIconButton(OutisIcons.ChevronLeft, contentDescription = "Earlier", onClick = { back += v.weeks }, enabled = v.older)
                    Muted("${LogText.day(v.start)} to ${LogText.day(v.end)}")
                    OutisIconButton(OutisIcons.ChevronRight, contentDescription = "Later", onClick = { back = (back - v.weeks).coerceAtLeast(0) }, enabled = back > 0)
                }
            }
            if (rows.isEmpty() || (!bars && rows.all { it.entries.isEmpty() }))
                item { EmptyState(if (q.isNotBlank() || area.isNotEmpty()) "Nothing matches." else "Nothing is logged in this time.") }
            else if (bars) rows.groupBy(PagesLogic::area).toSortedMap().forEach { (a, list) ->
                val open = a in opened || q.isNotBlank()
                item(key = "a-$a") {
                    val entries = list.flatMap { it.entries }
                    CollapsibleSectionHeader(a, open, { opened = if (a in opened) opened - a else opened + a }, count = list.size,
                        action = { WeekBars(PagesLogic.perWeek(v, entries), PagesLogic.perWeek(v, entries, "progress"), share = true) })
                }
                if (open) items(list, key = { it.id }) { x ->
                    Row(Modifier.fillMaxWidth().clickable { p.open(x.id, TAB_OVERVIEW) }.padding(horizontal = Space.gutter, vertical = Space.sm),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        Column(Modifier.weight(1f)) {
                            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                                Text(x.name, Modifier.weight(1f, fill = false), style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                PagesLogic.statusWord(x).takeIf { it.isNotEmpty() }?.let { Muted(it) }
                            }
                            x.waiting?.let { Muted("Waiting on ${it.text}") }
                        }
                        WeekBars(PagesLogic.perWeek(v, x.entries), PagesLogic.perWeek(v, x.entries, "progress"), share = true)
                    }
                }
            } else PagesLogic.journal(rows).forEach { (monday, list) ->
                item(key = "w-$monday") { SectionHeader("Week of ${DateText.shortDate(monday)}") }
                items(list) { (x, e) -> LogRow(p.api.api, e, LogText.meta(e, x.name, x.category)) { p.entry(EntryAt(x.id, e)) } }
            }
        }
    }
}


@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun IdeasPage(p: PageCtx, changes: Int) {
    val load = rememberPage(changes) { p.api.ideas() }
    var adding by remember { mutableStateOf(false) }
    var topicFor by remember { mutableStateOf<LogEntry?>(null) }
    var menu by remember { mutableStateOf<Pair<IdeaTopic?, LogEntry>?>(null) }
    var making by remember { mutableStateOf<Pair<IdeaTopic, LogEntry?>?>(null) }
    fun place(i: LogEntry, topic: TopicRef?, was: String) = p.scope.runAction({ p.snack.showSnackbar(it) }, always = { load.reload(quiet = true) }) {
        p.api.place(i.from, i.key, topic?.let { it.id.ifEmpty { it.name } }.orEmpty())
        load.reload(quiet = true)
        p.snack.undoable(topic?.let { "Added to ${it.name}" } ?: "Taken out of its topic") { p.api.place(i.from, i.key, was) }
    }
    LoadBox(load.state, load.refreshing, load::refresh) { v ->
        val was = { i: LogEntry -> v.topics.firstOrNull { t -> t.ideas.any { it.from == i.from && it.key == i.key } }?.id.orEmpty() }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            item {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    PrimaryButton("New idea", { adding = true }, icon = OutisIcons.Plus, small = true)
                    val bare = v.unsorted.count { it.suggested == null }
                    if (bare > 0 || v.sorting) GhostButton(if (v.sorting) "Sorting…" else "Suggest topics ($bare)", {
                        load.data = v.copy(sorting = true)
                        p.scope.runAction({ load.reload(quiet = true); p.snack.showSnackbar(it) }) { p.api.suggest(); p.snack.showSnackbar("Outis is sorting them; suggestions show here.") }
                    }, icon = OutisIcons.Sparkles, small = true, enabled = !v.sorting)
                }
            }
            if (v.topics.isEmpty() && v.unsorted.isEmpty()) item { EmptyState("No ideas yet. Ideas from your chats and project Logs are collected here and grouped into topics, across projects.") }
            if (v.unsorted.isNotEmpty()) item {
                OutisCard(title = "Not sorted yet", count = v.unsorted.size) {
                    v.unsorted.forEach { i ->
                        Column(Modifier.fillMaxWidth().padding(vertical = Space.xs)) {
                            IdeaRow(i, i.fromName) { menu = null to i }
                            i.suggested?.let { Muted("Suggested topic: ${it.name}") }
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                                i.suggested?.let { s -> GhostButton("Add there", { place(i, s, "") }, icon = OutisIcons.Check, small = true) }
                                GhostButton(if (i.suggested == null) "Choose a topic…" else "Other topic…", { topicFor = i }, small = true)
                            }
                        }
                    }
                }
            }
            items(v.topics, key = { it.id }) { t ->
                OutisCard(title = t.name, icon = OutisIcons.Lightbulb, onClick = { p.open(t.id, TAB_OVERVIEW) }) {
                    Muted("${PagesLogic.count(t.ideas.size, "idea")}, ${PagesLogic.count(t.projects.size, "project")}")
                    if (t.ideas.isEmpty()) Muted("No ideas in it now.")
                    t.ideas.forEach { i -> IdeaRow(i, i.fromName.takeIf { i.from != t.id }.orEmpty()) { menu = t to i } }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        GhostButton("Make a project", { making = t to null }, icon = OutisIcons.Projects, small = true)
                        GhostButton("Write it up", { p.open(t.id, TAB_STORY) }, icon = OutisIcons.FileText, small = true)
                    }
                }
            }
        }
        topicFor?.let { i -> PickSheet("Which topic?", v.topics.map { TopicRef(it.id, it.name) }, { topicFor = null }, fresh = "New topic") { t -> topicFor = null; place(i, t, was(i)) } }
        menu?.let { (t, i) ->
            OutisSheet({ menu = null }, title = i.text) {
                if (t != null && i.from != t.id && i.line.isNotEmpty()) {
                    SheetAction(OutisIcons.FolderInput, "Other topic…") { menu = null; topicFor = i }
                    SheetAction(OutisIcons.X, "Out of this topic") { menu = null; place(i, null, t.id) }
                }
                if (i.line.isNotEmpty()) SheetAction(OutisIcons.Edit, "Fix…") { menu = null; p.entry(EntryAt(i.from, i, "fix")) }
                if (t != null) SheetAction(OutisIcons.Projects, "Make a project from it…") { menu = null; making = t to i }
                if (i.fromName.isNotEmpty() && i.from != t?.id) SheetAction(OutisIcons.OpenExternal, "Open ${i.fromName}") { menu = null; p.open(i.from, TAB_OVERVIEW) }
                if (i.chat.isNotEmpty()) SheetAction(OutisIcons.MessageSquare, "Open its chat") { menu = null; p.openChat(i.chat) }
            }
        }
    }
    if (adding) NameDialog("New idea", confirm = "Add", maxLength = LogText.LINE_MAX, minLines = 3, onDismiss = { adding = false }) { text ->
        adding = false
        p.scope.runAction({ p.snack.showSnackbar(it) }, always = { load.reload(quiet = true) }) { p.api.addIdea(text) }
    }
    making?.let { (t, i) ->
        NameDialog("New project", confirm = "Make it", text = if (i != null) "The idea goes into its notes; the topic keeps it." else "The ideas of ${t.name} go into its notes; the topic keeps them.", onDismiss = { making = null }) { name ->
            making = null
            p.scope.runAction({ p.snack.showSnackbar(it) }) { p.open(p.api.makeProject(t.id, name, i?.key).id, TAB_OVERVIEW) }
        }
    }
}

@Composable
private fun IdeaRow(i: LogEntry, where: String, onMenu: () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(i.text, style = MaterialTheme.typography.bodyMedium)
            Muted(LogText.meta(i, where))
        }
        OutisIconButton(OutisIcons.Ellipsis, contentDescription = "Idea actions", onClick = onMenu)
    }
}


/** One project of the review: picture, name, [text], its entries behind the count, then [tail]. */
@Composable
private fun ReviewRow(p: PageCtx, id: String, name: String, picture: ProjectPicture?, entries: List<LogEntry>, open: Boolean, onToggle: () -> Unit,
                      tail: @Composable () -> Unit = {}, text: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(vertical = Space.xs)) {
        Row(Modifier.fillMaxWidth().then(if (entries.isNotEmpty()) Modifier.clickable(onClickLabel = if (open) "Hide its entries" else "Show its entries", onClick = onToggle) else Modifier)
            .padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Box(Modifier.padding(top = Space.sm).size(PicBox.ROW), contentAlignment = Alignment.Center) {
                if (picture != null) ProjectPic(p.api.api, picture.url, picture.width, picture.height, PicBox.ROW)
                else Box(Modifier.size(PicBox.ROW.height).clip(OutisShapes.control).background(MaterialTheme.colorScheme.surfaceVariant), contentAlignment = Alignment.Center) {
                    Text(ProjectCardsLogic.initials(name), Modifier.clearAndSetSemantics { }, style = MaterialTheme.typography.labelMedium)
                }
            }
            Column(Modifier.weight(1f)) {
                LinkButton(name, { p.open(id, TAB_OVERVIEW) })
                text()
                if (entries.isNotEmpty()) GhostButton(PagesLogic.count(entries.size, "entry", "entries"), onToggle, icon = if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, small = true)
                tail()
            }
        }
        if (open) entries.forEach { e -> LogRow(p.api.api, e, LogText.meta(e)) { p.entry(EntryAt(id, e)) } }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun WeeklyPage(p: PageCtx, changes: Int) {
    val load = rememberPage(changes) { p.api.weekly() }
    var opened by rememberSaveable { mutableStateOf(listOf<String>()) }
    fun toggle(id: String) { opened = if (id in opened) opened - id else opened + id }
    fun decide(said: String, set: suspend (Boolean) -> Unit) = p.scope.runAction({ p.snack.showSnackbar(it) }, always = { load.reload(quiet = true) }) {
        set(true)
        load.reload(quiet = true)
        p.snack.undoable(said) { set(false) }
    }
    LoadBox(load.state, load.refreshing, load::refresh) { v ->
        val (quiet, logged) = PagesLogic.weekly(v)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.lg)) {
            item {
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically) {
                    Muted(if (v.doneAt.isEmpty()) "Not done yet" else "Last done ${DateText.isoDate(v.doneAt)}", Modifier.weight(1f))
                    var before by remember { mutableStateOf("") }
                    PrimaryButton("Review done", { decide("Weekly review done") { on -> if (on) before = p.api.weeklyDone().before else p.api.weeklyDone(before) } }, icon = OutisIcons.Check, small = true)
                }
            }
            item { GhostButton("Review projects one by one", p.review, Modifier.padding(horizontal = Space.gutter), icon = OutisIcons.ClipboardCheck, small = true) }
            item { SectionHeader("Quiet, decide on these", count = v.quietTotal) }
            item { Muted(if (v.quiet.isEmpty()) "No active project has been without progress for ${v.staleDays} days." else (if (v.quietTotal > v.quiet.size) "${v.quiet.size} of ${v.quietTotal}, quiet the longest" else PagesLogic.count(v.quietTotal, "project")) + ". No progress for ${v.staleDays} days or more.", Modifier.padding(horizontal = Space.gutter)) }
            items(quiet, key = { it.first.id }) { (q, entries) ->
                ReviewRow(p, q.id, q.name, q.picture, entries, q.id in opened && entries.isNotEmpty(), { toggle(q.id) }, tail = {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        GhostButton("Keep", { decide("${q.name} stays active") { on -> p.api.keep(q.id, on) } }, small = true)
                        GhostButton("Pause", { decide("${q.name} is paused") { on -> p.api.stage(q.id, if (on) "paused" else "active") } }, small = true)
                        GhostButton("Done", { decide("${q.name} is done") { on -> p.api.stage(q.id, if (on) "done" else "active") } }, small = true)
                    }
                }) {
                    Text(PagesLogic.quietLine(q), style = MaterialTheme.typography.bodySmall)
                    q.last?.let { Muted("Last in the Log, ${LogText.day(it.day)}: ${it.text}") }
                }
            }
            item { SectionHeader("Logged since ${LogText.day(v.since)}") }
            item { Muted(if (v.entries.isEmpty()) "Nothing was logged." else "${PagesLogic.count(v.entries.size, "entry", "entries")} in ${PagesLogic.count(v.entries.distinctBy { it.project?.id }.size, "project")}. Open a project to see them; correct only what is wrong.", Modifier.padding(horizontal = Space.gutter)) }
            items(logged, key = { it.first.id }) { (x, entries) ->
                ReviewRow(p, x.id, x.name, x.picture, entries, x.id in opened, { toggle(x.id) }) {
                    val e = entries.first()
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        LogMark(e.look, Modifier.padding(top = Space.xxs))
                        Text(e.text, style = MaterialTheme.typography.bodySmall, maxLines = 3, overflow = TextOverflow.Ellipsis)
                    }
                    Muted("${LogText.word(e)}, ${LogText.day(e.day)}")
                }
            }
        }
    }
}
