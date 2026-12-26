package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.rememberLoad
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant

/** Undo window of an Activity delete (web activity.js:55 `UNDO_MS`). */
internal const val ACTIVITY_UNDO_MS = 6000L

/** Activity New head: chat-side endings (`GET /api/activity/log`) and the list's seen cutoff. */
internal data class ActivityHead(val log: ActivityLog, val since: Double?)

/** Activity: every automation's recent runs (web static/js/automations/activity.js; `GET /runs/recent`) merged by
 * time with chat-side endings (`GET /api/activity/log`). Deleted runs hide at once and go after the Undo window
 * ([nav] `appScope` keeps the commit). */
@Composable
internal fun ActivityList(api: AutomationsApi, nav: AutoNav, snackbar: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var now by remember { mutableStateOf(Instant.now()) }
    var limit by rememberSaveable { mutableIntStateOf(40) }
    var filter by rememberSaveable { mutableStateOf(RunLogic.ActivityFilter.ALL) }
    var query by rememberSaveable { mutableStateOf("") }
    var showSkipped by rememberSaveable { mutableStateOf(false) }
    var grouped by rememberSaveable { mutableStateOf(false) }
    var selectMode by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf(setOf<String>()) }
    var collapsed by remember { mutableStateOf(setOf<String>()) }
    var hidden by remember { mutableStateOf(setOf<String>()) }
    var menuFor by remember { mutableStateOf<AutomationRun?>(null) }
    var groupMenu by remember { mutableStateOf<Pair<String, AutomationRun>?>(null) }
    var clearOld by remember { mutableStateOf<Pair<String?, String?>?>(null) }
    var clearKind by remember { mutableStateOf<String?>(null) }
    var automations by remember { mutableStateOf<List<Automation>>(emptyList()) }
    var audit by remember { mutableStateOf<JsonAudit?>(null) }
    val load = rememberLoad(limit, showSkipped) { api.recent(limit, skipped = showSkipped).also { now = Instant.now() } }
    val head = rememberLoad(limit) {
        ActivityHead(api.activityLog(), attempt { api.seen.state(dev.outis.app.core.network.Seen.ACTIVITY).since }.getOrNull())
    }
    val data = load.data
    val reload: () -> Unit = { load.reload(); head.reload(quiet = true) }
    dev.outis.app.core.platform.events.OnLive("automations", "activity", busy = { selectMode }) { load.reload(quiet = true); head.reload(quiet = true) }

    fun deleteLater(ids: List<String>, label: String) {
        val fresh = ids.filterNot { it in hidden }
        if (fresh.isEmpty()) return
        hidden = hidden + fresh
        var undone = false
        val commit: Job = nav.appScope.launch {
            delay(ACTIVITY_UNDO_MS)
            if (undone) return@launch
            try { api.deleteRuns(fresh) } catch (e: Exception) { attempt { snackbar.showSnackbar(e.userText()) } }
            reload()
        }
        scope.launch {
            val r = snackbar.showSnackbar(label, actionLabel = "Undo", duration = SnackbarDuration.Short)
            if (r == SnackbarResult.ActionPerformed && commit.isActive) {
                undone = true
                commit.cancel()
                hidden = hidden - fresh.toSet()
            }
        }
    }

    val runs = data?.runs.orEmpty().filterNot { it.id in hidden }
    val entries = RunLogic.merge(runs, head.data?.log?.events.orEmpty())
    val rows = entries.filter { RunLogic.matches(it, filter, query) }
    val rowRuns = rows.mapNotNull { (it as? RunLogic.Entry.RunRow)?.run }
    val rowEndings = rows.mapNotNull { (it as? RunLogic.Entry.Ending)?.event }
    fun openEnding(ev: ActivityEvent) {
        scope.launch { attempt { api.markSeen(ev.key) }; head.reload(quiet = true) }
        if (ev.href.isNotBlank()) nav.openLink(ev.href) else ev.sessionId?.let(nav::openChat)
    }
    val skipped = data?.skippedCount ?: 0
    val clearable = minOf(data?.skippedClearable ?: skipped, skipped)

    AutoList(
        loading = load.loading,
        error = load.error,
        isEmpty = entries.isEmpty() && skipped == 0,
        emptyText = "No runs yet. Automation runs show up here.",
        onRefresh = reload,
        header = {
            head.data?.let { h ->
                item {
                    dev.outis.app.core.ui.components.NewSinceBar(h.since, h.log.new, onMarkAll = {
                        scope.launch { dev.outis.app.core.ui.components.markAllSeen(api.seen, dev.outis.app.core.network.Seen.ACTIVITY, snackbar, after = reload) }
                    }, modifier = Modifier.padding(top = Space.sm))
                }
            }
            item {
                PillRow(Modifier.padding(top = Space.sm)) {
                    RunLogic.ActivityFilter.entries.forEach { f ->
                        val n = entries.count { RunLogic.matches(it, f, "") }
                        if (f == RunLogic.ActivityFilter.ALL || f == RunLogic.ActivityFilter.OUTPUTS || n > 0 || filter == f) {
                            Pill(f.label, selected = filter == f, count = n, onClick = { filter = f })
                        }
                    }
                }
            }
            item {
                SearchField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search runs…")
            }
            item {
                PillRow {
                    Pill("Skipped", selected = showSkipped, onClick = { showSkipped = !showSkipped })
                    Pill("Group", selected = grouped, onClick = { grouped = !grouped })
                    Pill("Select", selected = selectMode, onClick = { selectMode = !selectMode; selected = emptySet() })
                    Pill("Clear old runs", onClick = {
                        scope.launch { automations = attempt { api.list() }.getOrDefault(automations); clearOld = null to null }
                    })
                    Pill("Audit", onClick = {
                        audit = JsonAudit(loading = true)
                        scope.launch {
                            audit = try {
                                val res = api.audit(fresh = true)
                                JsonAudit(text = res.js("text").orEmpty(), schedule = res.js("schedule").orEmpty())
                            } catch (e: Exception) { JsonAudit(error = e.userText().ifBlank { "The audit failed." }) }
                        }
                    })
                }
            }
            if (selectMode) item {
                val deletable = rowRuns.filter(RunLogic::deletable).map { it.id }
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Checkbox(
                        checked = deletable.isNotEmpty() && selected.size >= deletable.size,
                        onCheckedChange = { on -> selected = if (on) deletable.toSet() else emptySet() },
                        colors = CheckboxDefaults.colors(checkedColor = MaterialTheme.colorScheme.primary, uncheckedColor = MaterialTheme.colorScheme.border, checkmarkColor = MaterialTheme.colorScheme.card),
                    )
                    Text("${selected.size} selected", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                    DangerButton("Move to Trash", enabled = selected.isNotEmpty(), small = true, onClick = {
                        val ids = selected.toList()
                        selectMode = false
                        selected = emptySet()
                        deleteLater(ids, "${ids.size} run${if (ids.size == 1) "" else "s"} deleted")
                    })
                    GhostButton("Cancel", small = true, onClick = { selectMode = false; selected = emptySet() })
                }
            }
            audit?.let { au ->
                item {
                    when {
                        au.loading -> LoadingState(label = "Checking every automation…")
                        au.error != null -> Banner(au.error, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), tone = BannerTone.Error, onDismiss = { audit = null })
                        else -> OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), title = "Automations audit", headerAction = {
                            LinkButton("Copy", onClick = { copyText(context, au.text); scope.launch { snackbar.showSnackbar("Copied") } })
                            LinkButton("Close", onClick = { audit = null })
                        }) {
                            Text("Weekly: ${au.schedule.ifBlank { "off" }} (Settings › Automations)", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            SelectionContainer { Text(au.text, Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace) }
                        }
                    }
                }
            }
        },
    ) {
        if (rows.isEmpty() && entries.isNotEmpty()) item {
            val others = RunLogic.ActivityFilter.entries.filter { it != filter && entries.any { r -> RunLogic.matches(r, it, "") } }
            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                Text(
                    if (query.isNotBlank()) "No runs match the search." else when (filter) {
                        RunLogic.ActivityFilter.ALL -> "No runs."
                        RunLogic.ActivityFilter.NEW -> "No new results."
                        RunLogic.ActivityFilter.OUTPUTS -> "No outputs."
                        RunLogic.ActivityFilter.FAILURES -> "No failed runs."
                        RunLogic.ActivityFilter.NOTIFICATIONS -> "No notification runs."
                        RunLogic.ActivityFilter.BACKGROUND -> "No background job runs."
                        RunLogic.ActivityFilter.CHATS -> "No helper, goal, plan or research endings."
                    } + if (others.isNotEmpty()) " Runs are under ${others.joinToString(", ") { it.label }}." else "",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.muted,
                )
                if (query.isBlank()) others.forEach { f -> LinkButton("Show ${f.label}", onClick = { filter = f }) }
            }
        }
        val onRow: (AutomationRun) -> Unit = { r ->
            if (selectMode) { if (RunLogic.deletable(r)) selected = if (r.id in selected) selected - r.id else selected + r.id }
            else nav.push(AutoScreen.Run(r.id))
        }
        if (grouped) {
            RunLogic.groups(rowRuns).forEach { (gk, runs) ->
                val first = runs.first()
                val bad = runs.count { AutomationLogic.isBadRun(it.status) }
                item(key = "g:$gk") {
                    CollapsibleSectionHeader(
                        first.automationName ?: "Automation",
                        expanded = gk !in collapsed,
                        onToggle = { collapsed = if (gk in collapsed) collapsed - gk else collapsed + gk },
                        count = runs.size,
                        action = {
                            if (bad > 0) Text("$bad failed", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                            dev.outis.app.core.ui.components.OutisIconButton(AutomationsIcons.Kebab, "More actions", onClick = { groupMenu = gk to first })
                        },
                    )
                }
                if (gk !in collapsed) cardItems(runs, key = { "gr:" + it.id }) { r -> ActivityRow(r, now, selectMode, r.id in selected, { onRow(r) }) { menuFor = r } }
            }
            if (rowEndings.isNotEmpty()) {
                item(key = "g:chats") {
                    CollapsibleSectionHeader("Chats", expanded = "chats" !in collapsed, count = rowEndings.size,
                        onToggle = { collapsed = if ("chats" in collapsed) collapsed - "chats" else collapsed + "chats" })
                }
                if ("chats" !in collapsed) cardItems(rowEndings, key = { "ge:" + it.id }) { ev -> EndingRow(ev, now) { openEnding(ev) } }
            }
        } else {
            item { SectionHeader("Recent activity", count = rows.size) }
            cardItems(rows, key = { it.key }) { e ->
                when (e) {
                    is RunLogic.Entry.RunRow -> ActivityRow(e.run, now, selectMode, e.run.id in selected, { onRow(e.run) }) { menuFor = e.run }
                    is RunLogic.Entry.Ending -> EndingRow(e.event, now) { openEnding(e.event) }
                }
            }
        }
        if (data?.hasMore == true && query.isBlank() && limit < 200) item {
            LinkButton("Load more", onClick = { limit = minOf(200, limit + 40) }, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        }
        if (!showSkipped && skipped > 0) item {
            val why = if (clearable > 0) "nothing to do" else "nothing to do; ${if (skipped == 1) "the" else "each"} automation's newest run stays"
            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                Text("$skipped skipped run${if (skipped == 1) "" else "s"} hidden ($why).", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    LinkButton("Show", onClick = { showSkipped = true })
                    if (clearable > 0) LinkButton(if (clearable == skipped) "Clear them" else "Clear $clearable", onClick = { clearKind = "skipped" })
                }
            }
        }
    }

    menuFor?.let { r ->
        ActionSheet(r.automationName ?: "Run", activityActions(r, api, nav, snackbar, scope, context, reload,
            onSelect = { selectMode = true; selected = selected + r.id },
            onDelete = { deleteLater(listOf(r.id), "Run deleted") },
            onClearOld = { scope.launch { automations = attempt { api.list() }.getOrDefault(automations); clearOld = r.automationId to r.automationName } },
            onClearKind = { clearKind = r.status },
        ), onDismiss = { menuFor = null })
    }
    groupMenu?.let { (gk, first) ->
        ActionSheet(first.automationName ?: "Automation", buildList {
            add(SheetAction(if (gk in collapsed) "Expand" else "Collapse") { collapsed = if (gk in collapsed) collapsed - gk else collapsed + gk })
            first.automationId?.let { tid ->
                add(SheetAction("Automation") { nav.push(AutoScreen.Detail(tid)) })
                add(SheetAction("Clear old runs", danger = true) { clearOld = tid to first.automationName })
            }
        }, onDismiss = { groupMenu = null })
    }
    clearOld?.let { (tid, tname) ->
        ClearOldRunsDialog(api, automations, tid, tname, onDismiss = { clearOld = null }) { n, batch, name ->
            scope.runsTrashUndo(api, snackbar, n, listOfNotNull(batch), "$n run${if (n == 1) "" else "s"} of $name moved to the Trash", reload)
        }
    }
    clearKind?.let { status ->
        val what = "every ${status.replace('_', ' ')} run"
        ConfirmDialog("Clear runs", "Move $what to the Trash? Each automation's newest run stays.", "Move to Trash", danger = true, onDismiss = { clearKind = null }) {
            scope.launch {
                try {
                    val out = api.clearRuns(RunLogic.statusKinds(status))
                    val n = out.ji("deleted") ?: 0
                    val ids = out.jos("trashed").mapNotNull { it.js("id") }
                    scope.runsTrashUndo(api, snackbar, n, ids, "$n run${if (n == 1) "" else "s"} moved to the Trash", reload)
                } catch (e: Exception) { snackbar.showSnackbar(e.userText().ifBlank { "Could not clear the runs" }) }
            }
        }
    }
}

internal data class JsonAudit(val loading: Boolean = false, val text: String = "", val schedule: String = "", val error: String? = null)

/** A run's actions (web activity.js:422 `_runActions` + the context menu's Select / Clear entries). */
private fun activityActions(
    r: AutomationRun,
    api: AutomationsApi,
    nav: AutoNav,
    snackbar: SnackbarHostState,
    scope: kotlinx.coroutines.CoroutineScope,
    context: android.content.Context,
    reload: () -> Unit,
    onSelect: () -> Unit,
    onDelete: () -> Unit,
    onClearOld: () -> Unit,
    onClearKind: () -> Unit,
): List<SheetAction> = buildList {
    val running = RunLogic.running(r)
    val result = r.result.orEmpty()
    val tid = r.automationId
    add(SheetAction("Open") { nav.push(AutoScreen.Run(r.id)) })
    if (tid != null) add(SheetAction("Automation") { nav.push(AutoScreen.Detail(tid)) })
    if (RunLogic.canUndoWholeRecord(r)) add(SheetAction("Undo this run") {
        scope.tryLaunch(snackbar) {
            val out = api.undoHousekeepingRun(r.id)
            snackbar.showSnackbar(RunLogic.undoneToast(out.jo("run").jo("record").jo("undone")))
            reload()
        }
    })
    if (tid != null && !running && RunLogic.isBad(r)) {
        add(SheetAction("Retry this run") { scope.tryLaunch(snackbar) { api.runNow(tid); snackbar.showSnackbar("Automation started"); reload() } })
    }
    if ((r.automationType == "llm" || r.automationType == "research") && !r.sessionId.isNullOrBlank() && result.isNotBlank() && !running) {
        add(SheetAction("Open in chat", OutisIcons.Chat) { nav.openChat(r.sessionId) })
    }
    if (!r.researchId.isNullOrBlank() && result.isNotBlank()) add(SheetAction("Visual report") {
        nav.push(AutoScreen.Web("Visual report", "/api/research/report/${java.net.URLEncoder.encode(r.researchId, "UTF-8")}"))
    })
    val text = listOfNotNull(r.error?.takeIf { it.isNotBlank() }, result.takeIf { it.isNotBlank() }).joinToString("\n\n")
    if (text.isNotBlank()) add(SheetAction("Copy") { copyText(context, text); scope.launch { snackbar.showSnackbar("Copied") } })
    if (r.status == "running" && tid != null) add(SheetAction("Stop", OutisIcons.Stop) { scope.tryLaunch(snackbar) { api.stop(tid); reload() } })
    if (r.status == "queued" && tid != null) add(SheetAction("Run anyway") { scope.tryLaunch(snackbar) { api.runNow(tid, force = true); reload() } })
    if (RunLogic.deletable(r)) {
        add(SheetAction("Select") { onSelect() })
        add(SheetAction("Move to Trash", danger = true) { onDelete() })
        if (tid != null) add(SheetAction("Clear old runs of ${r.automationName ?: "this automation"}", danger = true) { onClearOld() })
        r.status?.let { st -> add(SheetAction("Clear all ${AutomationLogic.runStatusLabel(st).lowercase()} runs", danger = true) { onClearKind() }) }
    }
}

@Composable
private fun ActivityRow(r: AutomationRun, now: Instant, selectMode: Boolean, checked: Boolean, onClick: () -> Unit, onMenu: () -> Unit) {
    val at = r.finishedAt ?: r.startedAt
    val preview = if (RunLogic.running(r)) null
    else RunLogic.reasonLine(r) ?: (if (r.details.jb("no_message")) "No message sent" else null)
        ?: r.result?.let { RunLogic.oneLine(it, 160) }?.takeIf { it.isNotEmpty() }
    ListRow(
        title = r.automationName ?: "Automation",
        subtitle = preview,
        meta = if (r.status == "running") "running" else at?.let { AutomationLogic.relTime(it, now) },
        divider = true,
        onClick = onClick,
        onLongClick = onMenu,
        leading = if (selectMode) ({
            Checkbox(
                checked = checked, onCheckedChange = null, enabled = RunLogic.deletable(r),
                colors = CheckboxDefaults.colors(checkedColor = MaterialTheme.colorScheme.primary, uncheckedColor = MaterialTheme.colorScheme.border, checkmarkColor = MaterialTheme.colorScheme.card),
            )
        }) else null,
        trailing = {
            if (r.isNew) Badge("New", tone = BadgeTone.Accent)
            RunStatusBadge(r.status)
            dev.outis.app.core.ui.components.OutisIconButton(AutomationsIcons.Kebab, "More actions", onClick = onMenu)
        },
    )
}

/** A chat-side ending: kind and title, its detail, state words; tap opens where it happened (marked seen). */
@Composable
private fun EndingRow(ev: ActivityEvent, now: Instant, onClick: () -> Unit) {
    val status = RunLogic.endingStatus(ev.state)
    ListRow(
        title = listOf(RunLogic.endingKind(ev.kind), ev.title).filter { it.isNotBlank() }.joinToString(": "),
        subtitle = ev.detail.takeIf { it.isNotBlank() }?.let { RunLogic.oneLine(it, 160) },
        icon = endingIcon(ev.kind),
        iconTint = MaterialTheme.colorScheme.muted,
        meta = dev.outis.app.core.ui.RelTime.of(Instant.ofEpochMilli((ev.at * 1000).toLong()), now),
        divider = true,
        onClick = onClick,
        trailing = {
            if (ev.isNew) Badge("New", tone = BadgeTone.Accent)
            if (ev.label.isNotBlank()) Badge(ev.label, tone = if (AutomationLogic.isBadRun(status)) BadgeTone.Error else if (status == "success") BadgeTone.Success else BadgeTone.Neutral)
        },
    )
}

/** Ending kind icon (web activity.js EVENT_KIND). */
private fun endingIcon(kind: String) = when (kind) {
    "helper" -> OutisIcons.Helper
    "goal" -> OutisIcons.Goal
    "plan" -> OutisIcons.Plan
    "research" -> OutisIcons.Research
    "lead_run" -> OutisIcons.Lead
    "mcp", "issues" -> OutisIcons.ExternalLink
    else -> OutisIcons.Chat
}
