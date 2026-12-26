package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.feature.library.LineDiff
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal fun copyText(context: Context, text: String) {
    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    cm.setPrimaryClip(ClipData.newPlainText("Automation run", text))
}

@Composable
internal fun RunStatusBadge(status: String?) {
    Badge(
        AutomationLogic.runStatusLabel(status).ifEmpty { "Unknown" },
        tone = if (AutomationLogic.isBadRun(status)) BadgeTone.Error else if (status == "success") BadgeTone.Success else BadgeTone.Neutral,
    )
}

/** Which undo the run screen runs (web detail.js:815 `_undoRun`: record, then Prompt, then notebook). */
private sealed interface UndoKind {
    data object Record : UndoKind
    data object Prompt : UndoKind
    data object Notebook : UndoKind
}

/**
 * One run: status, meta, warnings, tool failures, error / output, what it changed (Changes with links and
 * Diff, a built-in's record, a notebook run's wiki pages) and its actions: Undo this run / Retry undo, Retry
 * this run, Run anyway, Open in chat, Visual report, Copy (web static/js/automations/detail.js:760-865).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun RunScreen(api: AutomationsApi, runId: String, nav: AutoNav) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var run by remember { mutableStateOf<AutomationRun?>(null) }
    var owner by remember { mutableStateOf<Automation?>(null) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var key by remember { mutableIntStateOf(0) }
    var changes by remember { mutableStateOf<RunChanges?>(null) }
    var changesError by remember { mutableStateOf<String?>(null) }
    var changesKey by remember { mutableIntStateOf(0) }
    var confirmUndo by remember { mutableStateOf<UndoKind?>(null) }
    var busy by remember { mutableStateOf(false) }
    var diff by remember { mutableStateOf<ChangeItem?>(null) }
    val actions = remember { AutomationActions(api, scope, snackbar) { key++ } }
    var quiet by remember { mutableStateOf(false) }
    var errorsOnly by remember { mutableStateOf(false) }
    val openGroups = remember { mutableStateOf(setOf<Int>()) }
    dev.outis.app.core.platform.events.OnLive("automations", keys = { listOf(runId) }, busy = { confirmUndo != null || busy }) { quiet = true; key++ }
    LaunchedEffect(key) {
        loading = !quiet
        quiet = false
        try {
            val r = api.run(runId)
            run = r
            error = null
            if (r != null) {
                if (!RunLogic.running(r)) attempt { api.markSeen("run:${r.id}") }
                r.automationId?.let { tid -> owner = attempt { api.get(tid) }.getOrNull() }
            }
        } catch (e: Exception) {
            error = e.userText()
        }
        loading = false
    }
    LaunchedEffect(run?.id, run?.status, changesKey) {
        val r = run ?: return@LaunchedEffect
        if (!RunLogic.hasRecordedChanges(r) || RunLogic.running(r)) return@LaunchedEffect
        changesError = null
        try { changes = api.runChanges(r.id) } catch (e: Exception) { changesError = e.userText().ifBlank { "Couldn't load the changes." } }
    }

    fun undo(kind: UndoKind) {
        val r = run ?: return
        busy = true
        scope.launch {
            try {
                when (kind) {
                    UndoKind.Record -> {
                        val out = api.undoHousekeepingRun(r.id)
                        snackbar.showSnackbar(RunLogic.undoneToast(out.jo("run").jo("record").jo("undone")))
                    }
                    UndoKind.Prompt -> {
                        val u = api.undoPromptRun(r.id)
                        changes = null
                        changesKey++
                        snackbar.showSnackbar("Undo: ${RunLogic.undoSummary(u)}.")
                    }
                    UndoKind.Notebook -> {
                        val out = api.undoNotebookRun(r.id)
                        snackbar.showSnackbar(RunLogic.undoneToast(out.jo("run").jo("details").jo("undo"), "page"))
                    }
                }
            } catch (e: Exception) {
                snackbar.showSnackbar(e.userText())
            }
            busy = false
            key++
        }
    }

    /** One journaled change (file move / copy / trash). */
    fun undoChange(undoKey: String) {
        val r = run ?: return
        scope.launch {
            try {
                val line = RunLogic.undoLines(api.undoRunItem(r.id, undoKey)).firstOrNull { it.key == undoKey }
                snackbar.showSnackbar(if (line?.status == "undone") "Change undone." else
                    listOfNotNull(RunLogic.undoWord(line?.status ?: "failed"), line?.message).joinToString(": "))
            } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            changes = null
            changesKey++
        }
    }

    fun undoOne(op: Boolean, n: Int) {
        val r = run ?: return
        scope.launch {
            try {
                if (op) api.undoOrganiseOp(r.id, n) else api.undoHousekeepingStep(r.id, n)
                snackbar.showSnackbar("Change put back.")
            } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            key++
        }
    }

    Scaffold(
        topBar = { OutisTopBar(owner?.name ?: run?.automationName ?: "Run", onBack = { nav.pop() }, accentTitle = false) },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        AutoList(loading, error, run == null, "Run not found.", onRefresh = { key++ }, modifier = Modifier.padding(pad).fillMaxSize()) {
            val r = run!!
            val o = owner
            val running = RunLogic.running(r)
            val text = listOfNotNull(r.error?.takeIf { it.isNotBlank() }, r.result?.takeIf { it.isNotBlank() }).joinToString("\n\n")
            val type = o?.automationType ?: r.automationType ?: "llm"
            val researchSid = if (type == "research") (r.researchId?.takeIf { it.isNotBlank() } ?: o?.sessionId) else null
            val undoKind = when {
                RunLogic.canUndoWholeRecord(r) -> UndoKind.Record
                RunLogic.canUndoPrompt(r, changes) -> UndoKind.Prompt
                RunLogic.canUndoNotebook(r) -> UndoKind.Notebook
                else -> null
            }
            item {
                OutisCard(
                    Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                    title = r.startedAt?.let { AutomationLogic.absTime(it) } ?: "Run",
                    headerAction = { RunStatusBadge(r.status) },
                ) {
                    RunLogic.metaLine(r).takeIf { it.isNotEmpty() }?.let {
                        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                    if (running && !r.waitingReason.isNullOrBlank()) Text(r.waitingReason, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    // Dry run, replay, stored trigger input (untrusted outside text, shown as is)
                    if (r.dryRun) Text("Dry run: read-only tools, nothing was changed or delivered, not counted in health.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    if (!r.replayOf.isNullOrBlank()) Text("Ran again with the input of an earlier run.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    if (r.triggerInput.isNotEmpty()) Fold("Trigger input (${r.triggerInput.size})", r.triggerInput.joinToString("\n\n") { RunLogic.inputLabel(it) + "\n" + it.data.orEmpty() })
                    FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (undoKind != null) GhostButton(RunLogic.undoLabel(r, changes), enabled = !busy, small = true, onClick = {
                            if (undoKind == UndoKind.Record) undo(UndoKind.Record) else confirmUndo = undoKind
                        })
                        if (o != null && AutomationLogic.canRetry(o, r)) PrimaryButton("Retry this run", onClick = { actions.runNow(o) }, small = true)
                        if (o != null && r.status == "running") GhostButton("Stop", onClick = { actions.stop(o) }, small = true)
                        if (o != null && RunLogic.canRerun(o, r)) {
                            GhostButton("Run again with this input", onClick = { actions.rerun(r.id, false) }, small = true)
                            if (type == "llm") GhostButton("Test with this input", onClick = { actions.rerun(r.id, true) }, small = true)
                        }
                        if (o != null && r.status == "queued" && AutomationLogic.canStart(o)) PrimaryButton("Run anyway", onClick = { actions.runNow(o, force = true) }, small = true)
                        val sid = r.sessionId?.takeIf { it.isNotBlank() } ?: o?.sessionId
                        if ((type == "llm" || type == "research") && !sid.isNullOrBlank() && !r.result.isNullOrBlank() && !running) {
                            GhostButton("Open in chat", onClick = { nav.openChat(sid) }, small = true)
                        }
                        if (!researchSid.isNullOrBlank() && !r.result.isNullOrBlank()) {
                            GhostButton("Visual report", onClick = { nav.push(AutoScreen.Web("Visual report", "/api/research/report/${java.net.URLEncoder.encode(researchSid, "UTF-8")}")) }, small = true)
                        }
                        if (text.isNotBlank()) GhostButton("Copy", onClick = {
                            copyText(context, text)
                            scope.launch { snackbar.showSnackbar("Copied") }
                        }, small = true)
                        if (o != null && !running) GhostButton("Adjust", onClick = { actions.adjust(o.id, r.id, nav::openChat) }, small = true)
                        if (o != null) GhostButton("Open automation", onClick = { nav.push(AutoScreen.Detail(o.id)) }, small = true)
                    }
                }
            }
            val shownMsgs = RunMessages.shown(r, type)
            if (shownMsgs != null) {
                item { SectionHeader(if (shownMsgs.messages.size > 1) "Messages" else "Message") }
                item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                        RunMessagesBody(shownMsgs, r.result.orEmpty())
                    }
                }
                if (shownMsgs.thread.isNotEmpty()) {
                    item { SectionHeader("Replies", count = shownMsgs.thread.size) }
                    shownMsgs.thread.forEachIndexed { i, e ->
                        item(key = "thr$i") { OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) { ThreadEntry(e) } }
                    }
                }
                item {
                    ReplyBox(pending = shownMsgs.pending, onSend = { text ->
                        api.reply(r.id, text)
                        quiet = true
                        key++
                    }, onError = { m -> scope.launch { snackbar.showSnackbar(m) } })
                }
            }
            RunLogic.warnings(r).forEach { w ->
                item { Banner(w, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), tone = BannerTone.Warn) }
            }
            val fails = RunLogic.toolFailures(r)
            if (fails.isNotEmpty()) {
                item { SectionHeader("Tool failures", count = fails.size) }
                cardItems(fails) { (tool, err) -> ListRow(tool, subtitle = err.ifBlank { null }, subtitleLines = 6, divider = true) }
            }
            if (!r.error.isNullOrBlank()) {
                item { SectionHeader("Error") }
                item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                        SelectionContainer { Text(r.error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
                    }
                }
            }
            if (shownMsgs == null && !r.result.isNullOrBlank()) {
                item { SectionHeader("Output") }
                item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                        SelectionContainer { Text(r.result, style = MaterialTheme.typography.bodyMedium) }
                    }
                }
            } else if (shownMsgs == null && r.error.isNullOrBlank()) item {
                Text(if (running) "Still running." else "No output.", Modifier.padding(Space.gutter), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
            if (QualityText.canGiveFeedback(r, owner?.automationType)) item(key = "feedback") {
                RunFeedbackCard(api, r, owner?.automationType, snackbar) { quiet = true; key++ }
            }
            val steps = RunLogic.timeline(r)
            if (steps.isNotEmpty()) {
                val nBad = steps.count { it.bad }
                item {
                    SectionHeader("Steps", count = steps.size, action = if (nBad > 0 || errorsOnly) ({
                        LinkButton(if (errorsOnly) "Show all" else "Errors only ($nBad)", onClick = { errorsOnly = !errorsOnly })
                    }) else null)
                }
                val rows = RunLogic.timelineRows(steps, errorsOnly)
                if (rows.isEmpty()) item { Muted("No warnings or errors.") }
                cardItems(rows, key = { "st" + it[0].i }) { group ->
                    if (group.size == 1) StepRow(group[0], onOpen = { ref -> openRefOf(ref, nav) })
                    else {
                        val first = group[0]
                        val open = first.i in openGroups.value
                        Column {
                            ListRow(
                                "${group.size} model calls",
                                subtitle = RunLogic.groupLine(group),
                                meta = "+" + (AutomationLogic.durationText(first.atMs) ?: "0 s") + " · " +
                                    (AutomationLogic.durationText(group.sumOf { it.ms ?: 0L }) ?: ""),
                                danger = group.any { it.bad }, divider = true,
                                modifier = Modifier.padding(start = Space.md * first.depth),
                                onClick = { openGroups.value = if (open) openGroups.value - first.i else openGroups.value + first.i },
                            )
                            if (open) group.forEach { StepRow(it.copy(depth = first.depth + 1), onOpen = { ref -> openRefOf(ref, nav) }) }
                        }
                    }
                }
                RunLogic.timelineDropped(r)?.let { line -> item { Muted("Not listed (step limit): $line") } }
            }
            val pages = RunLogic.notebookPages(r)
            if (pages.isNotEmpty()) {
                item { SectionHeader("Wiki pages", count = pages.size) }
                cardItems(pages) { (change, title, path) ->
                    ListRow(title, meta = change, divider = true, onClick = if (change != "removed" && path.isNotBlank()) ({ nav.openFeature("notes", path) }) else null)
                }
            }
            RunLogic.notebookUndone(r)?.let { line -> item { Muted(line) } }
            val rec = RunLogic.record(r)
            val openRec = RunLogic.canUndoRecord(r)
            val ops = RunLogic.recordOps(rec)
            val allItems = RunLogic.recordItems(rec)
            fun itemRow(it: RecordItem, last: Boolean = true): @Composable () -> Unit = {
                ListRow(
                    "${it.change} ${it.label}".trim(),
                    subtitle = it.was.ifBlank { null },
                    divider = !last,
                    trailing = {
                        if (it.step != null) {
                            if (it.stepUndone) Text("(undone)", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                            else if (openRec) LinkButton("Undo", onClick = { undoOne(false, it.step) })
                        }
                    },
                )
            }
            fun openRef(ref: String) {
                RecordDetail.refTarget(ref)?.let { (key, arg) -> if (key == "chat") nav.openChat(arg) else nav.openFeature(key, arg) }
            }
            RecordDetail.organise(rec)?.let { o ->
                o.stats?.let { line -> item { Muted(line) } }
                o.juryVerdict?.let { v ->
                    item {
                        CardGroup("Review jury") {
                            ListRow(v, subtitle = listOf(o.juryReason, o.jurySerious).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { null }, divider = o.metrics.isNotEmpty())
                            if (o.metrics.isNotEmpty()) {
                                var open by remember { mutableStateOf(false) }
                                ListRow("Metrics before → after", meta = if (open) "Hide" else "Show", onClick = { open = !open }, divider = open)
                                if (open) o.metrics.forEachIndexed { k, l -> ListRow(l, divider = k < o.metrics.lastIndex) }
                            }
                        }
                    }
                }
                o.perspectives?.let { line -> item { SectionHeader("Perspectives") }; item { Muted(line) } }
                o.changeReview?.let { line ->
                    item { SectionHeader("Change review") }
                    item { Muted(line) }
                    if (o.refused.isNotEmpty()) cardItems(o.refused) { l -> ListRow(l, divider = true) }
                }
                if (o.findings.isNotEmpty()) {
                    item { SectionHeader("Findings") }
                    cardItems(o.findings) { f -> ListRow(f, divider = true) }
                }
            }
            if (ops.isNotEmpty()) {
                item { SectionHeader("Changes", count = ops.size) }
                cardItems(ops, key = { "op" + it.n }) { op ->
                    val sub = allItems.filter { it.op == op.n }
                    Column {
                        ListRow(
                            "${op.op} ${op.titles}".trim(),
                            subtitle = RecordDetail.opDetail(rec, op.n) ?: op.reason.ifBlank { null },
                            divider = true,
                            trailing = {
                                if (op.undone) Text("(undone)", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                                else if (openRec) LinkButton("Undo", onClick = { undoOne(true, op.n) })
                            },
                        )
                        sub.forEach { s -> ListRow("${s.change} ${s.label}".trim(), subtitle = s.was.ifBlank { null }, divider = true, modifier = Modifier.padding(start = Space.lg)) }
                    }
                }
            }
            val harvest = ops.isEmpty() && RecordDetail.isHarvest(rec)
            if (harvest) {
                val groups = RecordDetail.harvestGroups(rec)
                if (groups.isNotEmpty()) {
                    item { SectionHeader("Changes from ${groups.size} item${if (groups.size == 1) "" else "s"}", count = allItems.size + (rec.ji("more") ?: 0)) }
                    cardItems(groups, key = { "hv" + it.ref }) { g ->
                        Column {
                            ListRow(g.name.ifBlank { g.ref }, meta = g.kind, divider = true,
                                onClick = RecordDetail.refTarget(g.ref)?.let { { openRef(g.ref) } })
                            g.items.forEach { itemRow(it, last = false)() }
                        }
                    }
                }
                val loose = RecordDetail.harvestLoose(rec)
                if (loose.isNotEmpty()) {
                    item { SectionHeader(if (groups.isNotEmpty()) "Other changes" else "Changes", count = loose.size) }
                    cardItems(loose) { itemRow(it, last = false)() }
                }
                listOf("To try again next run" to RecordDetail.harvestRetry(rec), "Given up until it changes" to RecordDetail.harvestGaveUp(rec)).forEach { (title, rows) ->
                    if (rows.isNotEmpty()) {
                        item { SectionHeader(title, count = rows.size) }
                        cardItems(rows) { p ->
                            ListRow(p.item.ifBlank { p.ref }, subtitle = p.note, meta = p.kind, divider = true,
                                onClick = RecordDetail.refTarget(p.ref)?.let { { openRef(p.ref) } })
                        }
                    }
                }
            }
            val recItems = if (harvest) emptyList() else allItems.filter { ops.isEmpty() || it.op == null }
            if (recItems.isNotEmpty()) {
                item { SectionHeader(if (ops.isEmpty()) "Changes" else "Other changes", count = recItems.size + (rec.ji("more") ?: 0)) }
                cardItems(recItems) { itemRow(it, last = false)() }
            }
            RunLogic.recordNotes(rec).forEach { line -> item { Muted(line) } }
            if (!running && RunLogic.hasRecordedChanges(r)) {
                val c = changes
                item { SectionHeader("Changes", count = c?.let { it.items.size + it.more }) }
                when {
                    changesError != null -> item {
                        Banner(changesError!!, Modifier.padding(horizontal = Space.gutter), tone = BannerTone.Error, actionLabel = "Retry", onAction = { changesKey++ })
                    }
                    c == null -> item { Muted("Loading changes…") }
                    c.items.isEmpty() -> item { Muted("No changes") }
                    else -> cardItems(c.items) { it ->
                        ChangeRow(it, RunLogic.undoneStatus(c, it.undoKey), onOpen = { href -> nav.openLink(href) }, onDiff = { diff = it },
                            onUndo = it.undoKey?.let { k -> { undoChange(k) } })
                    }
                }
                if (c != null && c.more > 0) item { Muted("… and ${c.more} more") }
                c?.undoDone?.let { u ->
                    item { SectionHeader("Undone") }
                    item { Muted(RunLogic.undoSummary(u)) }
                    val lines = RunLogic.undoLines(u)
                    cardItems(lines) { l -> ListRow(l.label, meta = RunLogic.undoWord(l.status), subtitle = l.message, divider = true) }
                }
            } else if (!running && RunLogic.changeCount(r) == 0) {
                item { SectionHeader("Changes") }
                item { Muted("No changes") }
            }
        }
    }
    confirmUndo?.let { kind ->
        val (text, label) = when (kind) {
            UndoKind.Prompt -> RunLogic.undoConfirm(changes?.undoDone != null)
            else -> "Put every wiki page this run changed back the way it was?" to "Undo run"
        }
        ConfirmDialog(label, text, label, danger = true, onDismiss = { confirmUndo = null }) { undo(kind) }
    }
    diff?.let { d -> DiffSheet(d.label, d.diffBefore.orEmpty(), d.diffAfter.orEmpty(), d.diffTruncated) { diff = null } }
}

/** One timeline step: label, meta (model / tokens / counts), detail, "+time · duration"; a source ref opens. */
@Composable
private fun StepRow(s: RunStep, onOpen: (String) -> Unit) {
    val target = s.ref?.let { RecordDetail.refTarget(it) }
    ListRow(
        s.label.ifBlank { s.kind },
        subtitle = listOf(s.meta, s.detail.orEmpty()).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { null },
        meta = RunLogic.stepTime(s) + if (s.kind == "stage" || s.kind == "note") "" else " · ${s.kind}",
        danger = s.bad, divider = true, subtitleLines = 4,
        modifier = Modifier.padding(start = Space.md * s.depth),
        onClick = if (target != null) ({ onOpen(s.ref!!) }) else null,
    )
}

private fun openRefOf(ref: String, nav: AutoNav) {
    RecordDetail.refTarget(ref)?.let { (key, arg) -> if (key == "chat") nav.openChat(arg) else nav.openFeature(key, arg) }
}

/** Sent messages, else "No message sent" with the run's text folded; the model's own notes folded. */
@Composable
private fun RunMessagesBody(m: RunMessages, result: String) {
    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        if (m.messages.isNotEmpty()) {
            m.messages.forEach { MessageText(it.text) }
            m.answer?.let { Fold("Run log (not sent)", it) }
        } else if (m.noMessage) {
            Text("No message sent", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            if (result.isNotBlank()) Fold("Its final text", result)
        }
    }
}

@Composable
private fun Fold(label: String, text: String) {
    var open by remember { mutableStateOf(false) }
    LinkButton(if (open) "Hide ${label.lowercase()}" else label, onClick = { open = !open })
    if (open) SelectionContainer { Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
}

@Composable
private fun ThreadEntry(e: AutoMessage) {
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        val who = if (e.role == "user") "You" else "Automation"
        Text(listOfNotNull(who, e.at?.let { AutomationLogic.absTime(it) }).joinToString(" · "), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        when {
            e.role != "user" && e.status == "pending" -> Text("Answering…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            e.role != "user" && e.status == "failed" -> Text(e.text.ifBlank { "The reply failed." }, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            e.role != "user" && e.noMessage -> { Text("No message sent", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted); Fold("Its final text", e.text) }
            else -> MessageText(e.text)
        }
        e.answer?.let { Fold("Run log", it) }
    }
}

/** Reply to the run's message; the automation answers in the thread. */
@Composable
private fun ReplyBox(pending: Boolean, onSend: suspend (String) -> Unit, onError: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        dev.outis.app.core.ui.components.OutisTextField(
            text, { text = it }, Modifier.fillMaxWidth(), placeholder = if (pending) "Answering your last reply…" else "Reply: ask for more detail…",
            singleLine = false, minLines = 2, maxLines = 6, enabled = !pending && !sending,
        )
        PrimaryButton("Reply", onClick = {
            val t = text.trim()
            if (t.isEmpty()) return@PrimaryButton
            sending = true
            scope.launch {
                try { onSend(t); text = "" } catch (e: Exception) { onError(e.userText()) }
                sending = false
            }
        }, enabled = !pending && text.isNotBlank(), loading = sending, small = true)
    }
}

@Composable
internal fun Muted(text: String) {
    Text(text, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** One change (web detail.js:636 `_changeItemHtml`): verb, label (opens it), flags, detail, more links, Diff. */
@Composable
private fun ChangeRow(it: ChangeItem, undone: String?, onOpen: (String) -> Unit, onDiff: () -> Unit, onUndo: (() -> Unit)?) {
    val flags = buildList {
        if (it.deleted) add("deleted")
        undone?.let { s -> add("(${RunLogic.undoWord(s)})") }
        if (it.uncertain) add("uncertain")
        it.via?.let { v -> add("($v)") }
    }
    val sub = listOfNotNull(
        it.detail?.takeIf { d -> d != it.label },
        it.links.drop(1).takeIf { l -> l.isNotEmpty() }?.joinToString(", ") { l -> if (l.deleted) "${l.label} (deleted)" else l.label },
        it.settings.takeIf { s -> s.isNotEmpty() }?.let { s -> "settings: " + s.joinToString(", ") },
    ).joinToString("\n").ifEmpty { null }
    val href = it.href?.takeIf { h -> h.isNotBlank() && !it.deleted }
    ListRow(
        it.label,
        subtitle = sub,
        subtitleLines = 4,
        leading = { Text(RunLogic.changeWord(it), style = OutisText.meta, fontFamily = FontFamily.Monospace, color = MaterialTheme.colorScheme.muted) },
        meta = flags.joinToString(" ").ifEmpty { null },
        divider = true,
        onClick = href?.let { h -> { onOpen(h) } },
        trailing = {
            if (it.hasDiff) LinkButton(if (it.diffTruncated) "Diff (cut)" else "Diff", onClick = onDiff)
            else if (onUndo != null && undone == null) LinkButton("Undo", onClick = onUndo)
        },
    )
}

/** A line diff in a sheet (the web's ui/widgets/lineDiff.js; LCS from feature/library/LineDiff). */
@Composable
internal fun DiffSheet(label: String, before: String, after: String, truncated: Boolean, onDismiss: () -> Unit) {
    var lines by remember { mutableStateOf<List<LineDiff.Line>?>(null) }
    var tooBig by remember { mutableStateOf(false) }
    LaunchedEffect(before, after) {
        val d = withContext(Dispatchers.Default) { LineDiff.diff(before, after) }
        if (d == null) tooBig = true else lines = d
    }
    OutisSheet(onDismiss = onDismiss, title = "Changes to $label", closeButton = true) {
        if (truncated) Muted("Long text cut.")
        when {
            tooBig -> Muted("Too long to compare here.")
            lines == null -> Muted("Comparing…")
            else -> {
                val (added, removed) = LineDiff.counts(lines!!)
                Muted("+$added  -$removed")
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = Space.gutter).background(MaterialTheme.colorScheme.codeBg, OutisShapes.control)
                        .horizontalScroll(rememberScrollState()).padding(Space.sm),
                ) {
                    lines!!.forEach { l ->
                        val (mark, color) = when (l.op) {
                            LineDiff.Op.ADDED -> "+ " to MaterialTheme.colorScheme.success
                            LineDiff.Op.REMOVED -> "- " to MaterialTheme.colorScheme.error
                            LineDiff.Op.SAME -> "  " to MaterialTheme.colorScheme.muted
                        }
                        Text(mark + l.text, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace, color = color, softWrap = false)
                    }
                }
            }
        }
    }
}

/** Launches [block] and shows its error in [snackbar]. */
internal fun CoroutineScope.tryLaunch(snackbar: SnackbarHostState, block: suspend () -> Unit) = runAction(snackbar) { block() }
