package dev.outis.app.feature.projects

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.feature.chat.render.PicturePager
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.tasks.TasksApi

/** What the cards of the project page need. */
internal class PageScope(
    val ctx: FeatureContext, val pid: String, val project: Project, val page: PageData?, val pageError: String?, val readOnly: Boolean,
    val snack: SnackbarHostState, val notify: (String) -> Unit, val changed: () -> Unit, val openChat: (String) -> Unit, val startGoal: (String) -> Unit,
    val openTab: (Int) -> Unit, val openInner: (String) -> Unit,
)

/** Overview (web overview.js): top, Needs you, next steps, running, latest, then the cards that have something. */
@Composable
internal fun ProjectOverview(p: PageScope, card: BoardProject?, glance: ProjectGlance?, glanceError: String?, onGlanceRetry: () -> Unit,
                             sections: SectionsView?, links: List<NavLink>, code: CodeView?, refreshKey: Int, onMark: (String) -> Unit) {
    val api = p.ctx.container.api
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        item(key = "top") { ProjectGlanceTop(api, p.project, card?.code?.summary?.tldr.orEmpty(), glance, glanceError, p.readOnly, onGlanceRetry, onMark) }
        if (p.page?.needs?.isNotEmpty() == true || p.project.waiting != null && !p.readOnly) item(key = "needs") { NeedsCard(p) }
        if (!p.readOnly) item(key = "pulls") { PullProposalsCard(api, p.pid, p.readOnly, refreshKey, p.snack, p.notify, p.changed) }
        if (p.page == null && p.pageError != null) item(key = "err") {
            OutisCard { Text("Couldn't load the project's work. ${p.pageError}", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall); LinkButton("Retry", p.changed) }
        }
        p.page?.let { d ->
            if (d.next.isNotEmpty() || !p.readOnly) item(key = "next") { NextCard(p, d) }
            if (d.running.isNotEmpty()) item(key = "running") { RunningCard(p, d) }
            if (d.latest.isNotEmpty() || !p.readOnly) item(key = "latest") { LatestCard(p, d) }
        }
        item(key = "goal") { GoalCard(p) }
        glance?.takeIf { it.photos.isNotEmpty() }?.let { g -> item(key = "photos") { PhotosCard(p, g) } }
        sections?.let { v ->
            if (SectionText.hasBuild(v)) item(key = "build") { BuildFacts(p, v) }
            if (SectionText.people(v).isNotEmpty() || links.isNotEmpty() || p.project.nav.tags.isNotEmpty()) item(key = "people") { PeopleFacts(p, v, links) }
            if ("place" in v.on && SectionText.hasPlace(v)) item(key = "place") { PlaceFacts(p, v) }
            if ("media" in v.on && SectionText.hasMedia(v)) item(key = "media") { MediaFacts(p, v) }
            if ("code" in v.on && SectionText.hasCode(code)) item(key = "code") { CodeFacts(p, code!!) }
            val missing = SectionText.missing(v, links, code, glance)
            if (!p.readOnly && missing.isNotEmpty()) item(key = "add") { AddRow(p, missing) }
        }
    }
}

/** What has no card yet. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AddRow(p: PageScope, missing: List<Pair<String, String>>) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs), itemVerticalAlignment = Alignment.CenterVertically) {
        Text("Add:", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        missing.forEach { (label, key) -> GhostButton(label, { p.openInner(key) }, icon = OutisIcons.Plus, small = true) }
    }
}

@Composable
internal fun QuickAdd(hint: String, max: Int, onAdd: (String, () -> Unit) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    fun send() { val t = text.trim(); if (t.isNotEmpty()) onAdd(t) { if (text.trim() == t) text = "" } }
    OutisTextField(text, { text = it.take(max) }, Modifier.fillMaxWidth(), placeholder = hint, keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { send() }),
        trailing = if (text.isBlank()) null else ({ LinkButton("Add", { send() }) }))
}

@Composable
private fun NextCard(p: PageScope, d: PageData) {
    val scope = rememberCoroutineScope()
    val tasks = remember { TasksApi(p.ctx.container.api) }
    val c = MaterialTheme.colorScheme
    OutisCard(title = "Next steps", headerAction = { LinkButton(if (d.counts.tasks > d.next.size) "All ${d.counts.tasks} in Work" else "All in Work", { p.openTab(TAB_WORK) }) }) {
        if (d.next.isEmpty()) Text("No open tasks.", style = MaterialTheme.typography.bodySmall, color = c.muted)
        d.next.forEach { t ->
            key(t.id) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    var ticked by remember { mutableStateOf(false) }
                    Checkbox(ticked, { ticked = true; scope.runAction(p.notify, always = { ticked = false; p.changed() }) {
                        tasks.complete(t.id, true); p.changed()
                        p.snack.undoable("Task done") { tasks.complete(t.id, false) }
                    } }, Modifier.semantics { contentDescription = "Done: ${t.title}" }, enabled = !p.readOnly && !ticked)
                    Text(t.title, Modifier.weight(1f).clickable { p.ctx.openFeature("tasks", t.id) }.padding(vertical = Space.sm), style = MaterialTheme.typography.bodyMedium)
                    PageText.due(t)?.let { (words, look) ->
                        Text(words, Modifier.padding(start = Space.sm), style = MaterialTheme.typography.bodySmall, color = when (look) { 2 -> c.error; 1 -> c.warn; else -> c.muted })
                    }
                }
            }
        }
        if (!p.readOnly) QuickAdd("Add a task…", 300) { text, done ->
            scope.runAction(p.notify) { tasks.create(TasksApi.body("title" to text, "project" to p.pid)); done(); p.changed() }
        }
    }
}

@Composable
private fun RunningCard(p: PageScope, d: PageData) {
    val title = when {
        d.running.all { it.paused } -> "Paused"
        d.running.all { it.paused || it.state == "waiting" } -> "Waiting for you"
        else -> "Running now"
    }
    OutisCard(title = title) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
            d.running.forEach { r ->
                key(r.sessionId) {
                    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f).clickable(onClickLabel = "Open chat") { p.openChat(r.sessionId) }) {
                                if (r.text.isNotEmpty()) Text(r.text, style = MaterialTheme.typography.bodyMedium)
                                Text(PageText.runLine(r), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            }
                            HoldButton(p, r.sessionId, r.paused, r.goal && r.state != "waiting")
                            if (r.busy || r.helpers.any { it.status != "paused" }) StopButton(p, r.sessionId)
                        }
                        r.progress?.takeIf { it.total > 0 }?.let { MiniProgress(it.done, it.total) }
                        r.helpers.forEach { h -> HelperLine(h) { p.ctx.openFeature(DeepLinks.HELPER_WINDOW, "${r.sessionId}/${h.id}") } }
                    }
                }
            }
        }
    }
}

/** Pause or Continue of a chat's own work. */
@Composable
internal fun HoldButton(p: PageScope, sid: String, paused: Boolean, goal: Boolean) {
    if (p.readOnly || !(paused || goal)) return
    val scope = rememberCoroutineScope()
    val api = remember { ProjectPageApi(p.ctx.container.api) }
    var busy by remember(sid) { mutableStateOf(false) }
    fun go(block: suspend () -> Unit) { busy = true; scope.runAction(p.notify, always = { busy = false; p.changed() }) { block() } }
    if (paused) PrimaryButton("Continue", { go { api.goOn(sid); p.notify("Going on") } }, small = true, enabled = !busy)
    else GhostButton("Pause", { go { api.pause(sid); p.notify("Paused: the answer being written still ends, nothing new starts until Continue") } }, small = true, enabled = !busy)
}

/** Ends everything that chat runs, after a question. */
@Composable
private fun StopButton(p: PageScope, sid: String) {
    if (p.readOnly) return
    val scope = rememberCoroutineScope()
    val api = remember { ProjectPageApi(p.ctx.container.api) }
    var ask by remember(sid) { mutableStateOf(false) }
    LinkButton("Stop", { ask = true })
    if (ask) ConfirmDialog("Stop this chat", "Stop everything this chat runs: its answer, helpers and goal? What they did stays.", "Stop", danger = true, onDismiss = { ask = false }) {
        ask = false
        scope.runAction(p.notify, always = p.changed) { api.stop(sid); p.notify("Stopped") }
    }
}

@Composable
internal fun HelperLine(h: PageHelper, onOpen: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClickLabel = "Open the helper", onClick = onOpen).padding(vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        StateDot(if (h.status == "running") "running" else "queued")
        Text(h.label.ifEmpty { h.name }, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
        Text(listOf("helper", PageText.helper(h)).filter { it.isNotEmpty() }.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

@Composable
private fun LatestCard(p: PageScope, d: PageData) {
    val scope = rememberCoroutineScope()
    val views = remember { ProjectViewsApi(p.ctx.container.api) }
    val spot = remember { ProjectSpotApi(p.ctx.container.api) }
    val targets = rememberMoveTargets(p.ctx.container.api)
    var at by remember { mutableStateOf<EntryAt?>(null) }
    val c = MaterialTheme.colorScheme
    OutisCard(title = "Latest", headerAction = { LinkButton("Timeline", { p.openTab(TAB_TIMELINE) }) }) {
        if (d.latest.isEmpty()) Text("Nothing in the Log yet.", style = MaterialTheme.typography.bodySmall, color = c.muted)
        d.latest.forEachIndexed { i, e ->
            key("$i${e.line}") {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    LogMark(e.look)
                    Text((if (e.look in setOf("progress", "note")) "" else LogText.word(e) + ": ") + e.text, Modifier.weight(1f).padding(vertical = Space.xs),
                        style = MaterialTheme.typography.bodyMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
                    Text(LogText.day(e.day), style = MaterialTheme.typography.bodySmall, color = c.muted)
                    if (!p.readOnly) OutisIconButton(OutisIcons.Ellipsis, contentDescription = "Entry actions", onClick = { at = EntryAt(p.pid, e) })
                }
            }
        }
        if (!p.readOnly) QuickAdd("Add an entry (progress, decision, problem…)", LogText.LINE_MAX) { text, done ->
            scope.runAction(p.notify) { spot.addLog(p.pid, text, null); done(); p.changed() }
        }
    }
    EntryActions(at, { at = it }, views, targets, scope, p.snack, p.changed, p.openChat)
}

@Composable
private fun GoalCard(p: PageScope) {
    val text = p.project.state?.goals.orEmpty().trim()
    OutisCard(title = "Goal", headerAction = if (p.readOnly || text.isEmpty()) null else ({ LinkButton("Edit", { p.openInner(INNER_GOAL) }) })) {
        if (text.isEmpty()) Text("No goal written yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) else MarkdownText(text)
        if (!p.readOnly) {
            if (text.isEmpty()) GhostButton("Write the goal", { p.openInner(INNER_GOAL) }, small = true)
            else if (p.project.kind !in RUN_KINDS) LinkButton("Start a chat with this goal", { p.startGoal(text) })
        }
    }
}

@Composable
private fun PhotosCard(p: PageScope, g: ProjectGlance) {
    val api = p.ctx.container.api
    var shown by remember(p.pid) { mutableStateOf<Int?>(null) }
    OutisCard(title = "Photos", headerAction = {
        if (!p.readOnly) LinkButton("Add", { p.openInner("media") })
        LinkButton("All ${g.photosTotal}", { p.ctx.openFeature("gallery", "album:${g.album}") })
    }) {
        LazyRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
            items(g.photos.size, key = { g.photos[it].id }) { i ->
                val x = g.photos[i]
                ProjectPic(api, x.url, x.width, x.height, PicBox.CARD, description = listOf(x.title, LogText.day(x.day)).filter { it.isNotEmpty() }.joinToString(", "), onClick = { shown = i })
            }
        }
    }
    shown?.let { i -> PicturePager(api, GlanceText.pictures(p.project, g), i + if (p.project.picture != null) 1 else 0) { shown = null } }
}

// Cards of the sections, short

object SectionText {
    fun hasBuild(v: SectionsView) = "build" in v.on && (v.build.budget != null || v.build.parts.isNotEmpty() || v.build.purchases.isNotEmpty())
    fun hasPlace(v: SectionsView) = v.place.place != null || v.place.dates.start.isNotEmpty() || v.place.dates.done.isNotEmpty()
    fun people(v: SectionsView) = if ("place" in v.on) v.place.people else emptyList()
    fun hasMedia(v: SectionsView) = v.media.specs.isNotEmpty() || v.media.measurements.isNotEmpty() || v.media.datasheets.isNotEmpty()
    fun hasCode(c: CodeView?) = c != null && (c.code.repo != null || c.code.locations.isNotEmpty() || c.code.notes.isNotEmpty())

    /** (words, inner view) of what has nothing yet. */
    fun missing(v: SectionsView, links: List<NavLink>, code: CodeView?, g: ProjectGlance?): List<Pair<String, String>> {
        val place = "place" in v.on
        val media = "media" in v.on
        val d = v.place.dates
        return listOf(
            Triple("Photos", "media", g?.photos.isNullOrEmpty()), Triple("Parts and money", "build", !hasBuild(v)), Triple("Code", "code", "code" !in v.on || !hasCode(code)),
            Triple("Measurements", "media", !media || v.media.measurements.isEmpty()), Triple("Specs", "media", !media || v.media.specs.isEmpty()),
            Triple("Place", "place", !place || v.place.place == null), Triple("Dates", "place", !place || listOf(d.start, d.target, d.done).all { it.isEmpty() }),
            Triple("People", "place", !place || v.place.people.isEmpty()), Triple("Links", "place", links.isEmpty()),
        ).filter { it.third }.map { it.first to it.second }
    }

    /** Two ISO dates, both set, the wrong way round. */
    fun startAfterTarget(start: String, target: String): Boolean =
        start.trim().length == 10 && target.trim().length == 10 && start.trim() > target.trim()

    fun day(iso: String): String = if (iso.isEmpty()) "" else DateText.isoDate(iso)

    fun names(rows: List<String>, max: Int = 6): String = rows.take(max).joinToString(", ") + if (rows.size > max) " + ${rows.size - max}" else ""

    /** Label and words of Parts and money. */
    fun build(v: SectionsView): List<Pair<String, String>> {
        val t = v.totals
        val cur = v.build.currency
        val due = v.build.purchases.filter { !it.delivered && it.delivery.isNotEmpty() }
        val way = v.build.parts.filter { x -> x.state == "ordered" && due.none { it.order == x.part } }.map { it.part } + due.map { "${it.order}, ${day(it.delivery)}" }
        val have = t.parts["have"] ?: 0
        return listOf("Budget" to when { t.budget != null -> "${ProjectSectionsApi.money(t.spent, "")} of ${ProjectSectionsApi.money(t.budget, cur)}"; t.spent > 0 -> "${ProjectSectionsApi.money(t.spent, cur)} spent"; else -> "" },
            "To order" to names(v.build.parts.filter { it.state == "need" }.map { it.part }), "On the way" to names(way),
            "Have" to if (have > 0) "$have part${if (have == 1) "" else "s"}" else "").filter { it.second.isNotEmpty() }
    }
}

@Composable
private fun FactLine(label: String, words: String, onClick: (() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).padding(vertical = Space.xxs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text(label, Modifier.width(88.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        Text(words, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = if (onClick != null) MaterialTheme.colorScheme.accent else MaterialTheme.colorScheme.onSurface)
    }
}

@Composable
private fun FactCard(p: PageScope, title: String, inner: String, rows: List<Pair<String, String>>) {
    OutisCard(title = title, headerAction = { LinkButton("Open", { p.openInner(inner) }) }) { rows.filter { it.second.isNotBlank() }.forEach { (k, w) -> FactLine(k, w) } }
}

@Composable
private fun BuildFacts(p: PageScope, v: SectionsView) = FactCard(p, "Parts and money", "build", SectionText.build(v))

@Composable
private fun PeopleFacts(p: PageScope, v: SectionsView, links: List<NavLink>) {
    val people = SectionText.people(v)
    val tags = p.project.nav.tags
    OutisCard(title = "People and links", headerAction = { LinkButton("Open", { p.openInner("place") }) }) {
        people.forEach { r -> FactLine(r.role.ifEmpty { "Person" }, r.entity.name, if (r.entity.id.isEmpty()) null else ({ p.ctx.openFeature("entities", r.entity.id) })) }
        links.forEach { l -> FactLine(if (l.kind == "project") "Related" else "Entity", l.name, { p.ctx.openFeature(if (l.kind == "project") "projects" else "entities", l.id) }) }
        if (tags.isNotEmpty()) FactLine("Tags", tags.joinToString(" ") { "#$it" })
    }
}

@Composable
private fun PlaceFacts(p: PageScope, v: SectionsView) = FactCard(p, "Place and dates", "place", listOf("Place" to v.place.place?.name.orEmpty(),
    "Start" to SectionText.day(v.place.dates.start), "Target" to SectionText.day(v.place.dates.target), "Done" to SectionText.day(v.place.dates.done)))

@Composable
private fun MediaFacts(p: PageScope, v: SectionsView) = FactCard(p, "Measurements and specs", "media",
    v.media.measurements.take(5).map { it.name to "${it.value} ${it.unit}".trim() } + listOf("Specs" to v.media.specs, "Datasheets" to v.media.datasheets.size.let { if (it > 0) "$it" else "" }))

@Composable
private fun CodeFacts(p: PageScope, c: CodeView) = FactCard(p, "Code", "code", listOf("Repository" to c.code.repo?.fullName.orEmpty(),
    "Lives on" to SectionText.names(c.code.locations.map { it.machine }.filter { it.isNotBlank() }.distinct()), "Issues" to (c.summary.issues.open?.takeIf { c.summary.issues.enabled }?.let { "$it open" } ?: "")))
