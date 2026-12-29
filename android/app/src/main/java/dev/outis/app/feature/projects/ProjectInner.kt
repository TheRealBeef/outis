package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.feature.timeline.TimelineCard

/** Views inside the project page (web settings.js): settings, one section's editor. */
internal const val INNER_SETTINGS = "settings"
internal const val INNER_GOAL = "goal"

internal val INNER_KEYS = setOf(INNER_SETTINGS, "build", "place", "media", "code")

internal fun innerTitle(key: String): String = when (key) {
    INNER_SETTINGS -> "Project settings"; "build" -> "Parts and money"; "place" -> "People, place and links"
    "media" -> "Photos, measurements and specs"; "code" -> "Code"; else -> "Project"
}

/** Full editor of one section; opened from "Add" it switches the section on. */
@Composable
internal fun SectionInner(p: PageScope, key: String, refreshKey: Int) {
    val api = remember { ProjectSectionsApi(p.ctx.container.api) }
    var ready by remember(key) { mutableStateOf(p.readOnly) }
    LaunchedEffect(key) {
        if (!ready) attempt { val v = api.get(p.pid); if (key !in v.on) api.setOn(p.pid, v.on + key) }.onFailure { p.notify("The section was not switched on: ${it.userText()}") }
        ready = true
    }
    if (ready) LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        item { ProjectSectionsCards(p.ctx, p.pid, p.readOnly, refreshKey, p.notify, only = key) }
        if (key == "place") item { ProjectLinksCard(p.ctx, p.pid, p.readOnly, p.notify) }
    }
}

@Composable
internal fun ProjectSettingsInner(p: PageScope, card: BoardProject?, refreshKey: Int, actions: List<SheetAction>) {
    var editing by remember { mutableStateOf(false) }
    val api = p.ctx.container.api
    val st = p.project.state
    val muted = MaterialTheme.colorScheme.muted
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        if (card != null) item(key = "card") {
            OutisCard(title = "Summary and card", headerAction = if (p.readOnly) null else ({ LinkButton("Edit", { editing = true }) })) {
                Text(card.code?.summary?.tldr.orEmpty().ifEmpty { "No summary yet." }, style = MaterialTheme.typography.bodyMedium)
                Text("Size, priority, target date, waiting on and picture are here too.", style = MaterialTheme.typography.bodySmall, color = muted)
            }
        }
        item(key = "spot") { ProjectSpotCard(api, p.pid, st, p.project.stage, p.readOnly, p.snack, p.notify, p.changed) }
        if (st?.local != true) item(key = "rules") {
            OutisCard(title = "Rules", headerAction = st?.path?.takeIf { it.isNotBlank() }?.let { path -> { LinkButton("Open page", { p.ctx.openFeature("notes", path) }) } }) {
                if (st?.rules.isNullOrBlank()) Text("No rules. Rules here apply to this project's chats only; write them on the page (Open page).", style = MaterialTheme.typography.bodySmall, color = muted)
                else MarkdownText(st!!.rules)
            }
        }
        item(key = "sections") { ProjectSectionsCards(p.ctx, p.pid, p.readOnly, refreshKey, p.notify, only = SECTIONS_BAR, onChanged = p.changed) }
        item(key = "links") { ProjectLinksCard(p.ctx, p.pid, p.readOnly, p.notify) }
        if (!p.project.oneOff && !p.readOnly) item(key = "weekly") { WeeklyReviewCard(api, p.pid, p.readOnly, refreshKey, p.notify, onOpenChat = p.openChat) }
        item(key = "page") {
            CardGroup("This project") { actions.forEach { a -> dev.outis.app.feature.workspace.SheetAction(a.icon ?: OutisIcons.Projects, a.label, danger = a.danger, onClick = a.run) } }
        }
    }
    if (editing && card != null) CardSummarySheet(remember { ProjectCardsApi(api) }, card, onDismiss = { editing = false }) { msg -> editing = false; p.notify(msg); p.changed() }
}

/** Timeline: the whole Log with its editing, then goals, deadlines and events. */
@Composable
internal fun ProjectTimelineTab(p: PageScope, log: PageEntries?, error: String?, recapping: Boolean, onRecap: () -> Unit) {
    val api = p.ctx.container.api
    val scope = rememberCoroutineScope()
    val views = remember { ProjectViewsApi(api) }
    val spot = remember { ProjectSpotApi(api) }
    val targets = rememberMoveTargets(api)
    var at by remember { mutableStateOf<EntryAt?>(null) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.md)) {
        item(key = "head") {
            SectionHeader("Log", count = log?.entries?.size?.takeIf { it > 0 }, action = {
                if (!p.readOnly) LinkButton(if (recapping) "Updating…" else "Update now", onRecap, enabled = !recapping)
                log?.path?.takeIf { it.isNotBlank() }?.let { path -> LinkButton("Open Log", { p.ctx.openFeature("notes", path) }) }
            })
            if (!p.readOnly) Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) {
                QuickAdd("Add an entry (progress, decision, problem…)", LogText.LINE_MAX) { text, done -> scope.runAction(p.notify) { spot.addLog(p.pid, text, null); done(); p.changed() } }
            }
        }
        when {
            log == null && error != null -> item(key = "err") { ErrorState("Couldn't load the Log. $error", p.changed) }
            log == null -> item(key = "load") { EmptyState("Loading the Log…") }
            log.entries.isEmpty() -> item(key = "none") { EmptyState("No entries yet.") }
            else -> log.entries.groupBy { it.day.take(4) }.forEach { (year, rows) ->
                if (year.isNotEmpty()) item(key = "y:$year") { SectionHeader(year) }
                rows.forEachIndexed { i, e -> item(key = "$year:$i:${e.key}") { LogRow(api, e, LogText.meta(e), onMenu = if (p.readOnly) null else ({ at = EntryAt(p.pid, e) })) } }
            }
        }
        item(key = "timeline") { TimelineCard(p.ctx, "project", p.pid, readOnly = p.readOnly, title = "Goals, deadlines and events", without = "log") }
    }
    EntryActions(at, { at = it }, views, targets, scope, p.snack, p.changed, p.openChat)
}


/** Newest log lines and a new entry, for one step of a project review. */
@Composable
internal fun LogBrief(api: dev.outis.app.core.network.OutisApi, pid: String, readOnly: Boolean, refreshKey: Int, notify: (String) -> Unit, onOpenPage: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var log by remember(pid) { mutableStateOf<PageEntries?>(null) }
    var again by remember { mutableStateOf(0) }
    LaunchedEffect(pid, refreshKey, again) { attempt { ProjectPageApi(api).entries(pid) }.onSuccess { log = it } }
    val l = log
    OutisCard(title = "Log", headerAction = l?.path?.takeIf { it.isNotBlank() && l.entries.isNotEmpty() }?.let { path -> { LinkButton("Open Log", { onOpenPage(path) }) } }) {
        if (l != null && l.entries.isEmpty()) Text("No entries yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        l?.entries?.take(5)?.forEach { Text(listOf(LogText.day(it.day), it.text).filter(String::isNotEmpty).joinToString(" · "), style = MaterialTheme.typography.bodySmall) }
        if (!readOnly) QuickAdd("Add an entry (progress, decision, problem…)", LogText.LINE_MAX) { text, done -> scope.runAction(notify) { ProjectSpotApi(api).addLog(pid, text, null); done(); again++ } }
    }
}
