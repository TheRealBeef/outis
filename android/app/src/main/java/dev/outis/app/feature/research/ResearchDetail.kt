package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Arrangement
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.saveable.rememberSaveable
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import kotlinx.coroutines.delay
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.launch

// ── One run ─────────────────────────────────────────────────────

@Composable
internal fun RunDetail(ctx: FeatureContext, rapi: ResearchApi, id: String, onBack: () -> Unit, onOpen: (ResearchRoute) -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val snackbar = remember { SnackbarHostState() }
    var detail by remember { mutableStateOf<ResearchDetail?>(null) }
    var running by remember { mutableStateOf(false) }
    var progress by remember { mutableStateOf<ResearchProgress?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var reload by remember { mutableIntStateOf(0) }
    var menu by remember { mutableStateOf(false) }

    LaunchedEffect(id, reload) {
        loading = true
        try {
            detail = rapi.detail(id)
            running = false
            error = null
        } catch (e: ApiException) {
            if (e.status == 404) { running = true; error = null } else error = e.userText()
        } catch (e: Exception) {
            error = e.userText()
        } finally {
            loading = false
        }
    }
    if (running) LiveProgress(rapi, id, onUpdate = { progress = it }, onEnded = { running = false; reload++ })

    fun chat() = scope.launch {
        try { rapi.spinoff(id)?.let { ctx.openChat(it) } } catch (e: Exception) {
            snackbar.showSnackbar("The follow-up chat could not be started: ${e.userText()}")
        }
    }
    val title = detail?.query?.take(60)?.replace("\n", " ") ?: "Research"
    Scaffold(
        topBar = {
            OutisTopBar(title, onBack = onBack) {
                OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { menu = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(
            Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(Space.gutter),
            verticalArrangement = Arrangement.spacedBy(Space.md),
        ) {
            when {
                loading && detail == null -> LoadingState()
                error != null -> ErrorState(error!!, onRetry = { reload++ })
                running -> OutisCard(title = "Running") {
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    Text(progress?.label() ?: "Starting...", Modifier.padding(vertical = Space.sm), style = MaterialTheme.typography.bodyMedium)
                    GhostButton("Cancel research", onClick = { scope.launch { attempt { rapi.cancel(id) }; reload++ } })
                }
                detail != null -> {
                    val d = detail!!
                    OutisCard {
                        Text(d.query, style = MaterialTheme.typography.titleMedium)
                        if (d.status == STOPPED) Badge(stoppedLabel(d.stoppedReason), Modifier.padding(top = Space.sm), tone = BadgeTone.Warn)
                        Text(
                            listOfNotNull(shortEpoch(d.completedAt), "${d.sources.size} sources", d.statsLine.takeIf { it.isNotBlank() }).joinToString(" · "),
                            Modifier.padding(vertical = Space.sm),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.muted,
                        )
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            PrimaryButton("Visual", onClick = { onOpen(ResearchRoute.Report(id, title)) }, small = true)
                            GhostButton("Open in chat", onClick = { chat() }, small = true)
                        }
                    }
                    val text = d.result.orEmpty()
                    OutisCard(title = "Report") {
                        if (text.isBlank()) Text("No report text saved for this research.", color = MaterialTheme.colorScheme.muted) else MarkdownText(text)
                    }
                    val srcs = runSources(d.sources)
                    if (srcs.isNotEmpty()) {
                        CardGroup("Sources", count = srcs.size) {
                            srcs.forEachIndexed { i, (t, u) ->
                                ListRow(t, subtitle = u, divider = i < srcs.lastIndex, onClick = if (u.startsWith("http")) ({ dev.outis.app.openInBrowser(context, u) }) else null)
                            }
                        }
                    }
                }
            }
        }
    }
    if (menu) {
        ActionSheet(title, listOf(
            SheetAction("Visual report") { onOpen(ResearchRoute.Report(id, title)) },
            SheetAction("Open in chat") { chat() },
            SheetAction("Copy report") {
                scope.launch {
                    val ok = attempt { copyReport(context, rapi, id) }.getOrDefault(false)
                    snackbar.showSnackbar(if (ok) "Report copied" else "No report text to copy")
                }
            },
            SheetAction("Delete from disk", danger = true) {
                scope.launch {
                    try {
                        rapi.delete(id)
                        if (snackbar.trashUndo("Research moved to Trash", "research")) rapi.restore(id) else onBack()
                    } catch (e: Exception) { snackbar.showSnackbar("Not deleted: ${e.userText()}") }
                }
            },
        ), onDismiss = { menu = false })
    }
}

// ── One topic (project) ─────────────────────────────────────────

/** The topic page (static/js/research/projectHub.js `_render`): header actions, stage, then the tabs. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun TopicDetail(ctx: FeatureContext, rapi: ResearchApi, id: String, onBack: () -> Unit, onOpen: (ResearchRoute) -> Unit) {
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    val tapi = remember { TopicApi(ctx.container.api) }
    var progress by remember { mutableStateOf<ResearchProgress?>(null) }
    var menu by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var tab by rememberSaveable { mutableStateOf(TopicTab.Output) }
    var newDraftFrom by remember { mutableStateOf<String?>(null) }
    var newDraftOpen by remember { mutableStateOf(false) }
    var rewriteDraft by remember { mutableStateOf<TopicDraft?>(null) }
    var reviseOpen by remember { mutableStateOf(false) }
    var watchOpen by remember { mutableStateOf(false) }
    var watching by remember { mutableStateOf<TopicWatch?>(null) }
    var compare by remember { mutableStateOf<Pair<TopicDraft, TopicDraft>?>(null) }
    val wikiRuns = remember { mutableStateListOf<String>() }

    val projectLoad = rememberLoad(id) { rapi.project(id) }
    LaunchedEffect(id) {
        attempt { dev.outis.app.core.network.SeenApi(ctx.container.api).viewed(dev.outis.app.core.network.Seen.RESEARCH, listOf(id)) }
        watching = attempt { tapi.watches(id).firstOrNull() }.getOrNull()
        attempt { tapi.activeWikiRuns(id) }.getOrNull()?.forEach { if (it !in wikiRuns) wikiRuns.add(it) }
    }
    val p = projectLoad.data
    val runId = p?.runId
    if (p != null && p.live && runId != null) {
        LiveProgress(rapi, runId, onUpdate = { progress = it }, onEnded = { projectLoad.reload() })
    }
    dev.outis.app.core.platform.events.OnLive(dev.outis.app.core.platform.events.LiveRefresh.RESEARCH, keys = { listOf(id) }) { projectLoad.reload() }
    if (p != null && (p.live || p.status == "awaiting_answers")) {
        val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
        LaunchedEffect(p.status, p.phase) {
            while (true) {
                delay(dev.outis.app.core.platform.events.PollPolicy.nextMs(p.live, dev.outis.app.core.platform.events.LiveEvents.streamUp, 5_000, 5_000, 60_000))
                dev.outis.app.core.ui.awaitResumed(lifecycle)
                val fresh = attempt { rapi.project(id) }.getOrNull() ?: continue
                if (fresh.status != p.status || fresh.phase != p.phase || fresh.counts != p.counts) { projectLoad.data = fresh; break }
            }
        }
    }
    fun act(fail: String, block: suspend () -> Unit) = scope.runAction(snackbar, failPrefix = fail) { block(); projectLoad.reload() }

    Scaffold(
        topBar = {
            OutisTopBar(p?.displayTitle ?: "Research", onBack = onBack) {
                if (p != null) OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { menu = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(
            Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(Space.gutter),
            verticalArrangement = Arrangement.spacedBy(Space.md),
        ) {
            when {
                projectLoad.error != null && p == null -> ErrorState(projectLoad.error!!, onRetry = { projectLoad.reload() })
                p == null -> LoadingState()
                else -> {
                    OutisCard {
                        Text(p.displayTitle, style = MaterialTheme.typography.titleMedium)
                        if (p.title.isNotBlank() && p.question.isNotBlank() && p.title != p.question) {
                            Text(p.question, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        }
                        FlowRow(Modifier.padding(vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            Badge(projectStatusLabel(p), tone = when (p.status) {
                                "error" -> BadgeTone.Error
                                "done" -> BadgeTone.Success
                                "awaiting_answers" -> BadgeTone.Warn
                                else -> BadgeTone.Neutral
                            })
                            (FORMAT_LABELS[p.format] ?: p.format).takeIf { it.isNotBlank() }?.let { Badge(it, tone = BadgeTone.Neutral) }
                            if (p.pinned) Badge("Saved", tone = BadgeTone.Accent)
                            if (p.archived) Badge("Archived", tone = BadgeTone.Neutral)
                            if (p.tidiedAt != null) Badge("Tidied: final draft + summary kept", tone = BadgeTone.Neutral)
                        }
                        p.createdAt?.let { Text("Started ${shortIso(it)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                        p.counts?.let { c ->
                            Text(
                                "${c.sourcesIncluded}/${c.sources} sources · ${c.findings} findings · ${c.drafts} drafts" +
                                    (if (c.pendingProposals > 0) " · ${c.pendingProposals} proposals" else ""),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.muted,
                            )
                        }
                        FlowRow(Modifier.padding(top = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton(if (p.pinned) "Saved" else "Save this", small = true, onClick = {
                                act("Not changed") {
                                    rapi.setPinned(p.id, !p.pinned)
                                    snackbar.showSnackbar(if (p.pinned) "Unsaved: this research can be tidied." else "Saved: this research is never tidied.")
                                }
                            })
                            if (!p.live && p.status != "awaiting_answers" && p.question.isNotBlank()) {
                                GhostButton(if (watching != null) "Watching" else "Watch", small = true, onClick = {
                                    val w = watching
                                    if (w != null) scope.launch { snackbar.showSnackbar("Already watched by \"${w.name}\". Change or stop it in Automations.") }
                                    else watchOpen = true
                                })
                            }
                            p.notebookPath?.let { path -> GhostButton("Open in wiki", small = true, onClick = { ctx.openFeature("notes", path) }) }
                            val c = p.counts
                            if (p.notebookPath != null && !p.live && ((c?.findings ?: 0) > 0 || (c?.drafts ?: 0) > 0)) {
                                GhostButton(if (p.wikiFiled != null) "Update wiki" else "Add to wiki", small = true, onClick = {
                                    scope.launch {
                                        try {
                                            val run = tapi.fileToWiki(p.id)
                                            if (run != null) {
                                                if (run !in wikiRuns) wikiRuns.add(run)
                                                snackbar.showSnackbar(if (p.wikiFiled != null) "Updating the wiki with what is new." else "Filing this research into the wiki.")
                                            }
                                        } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                                    }
                                })
                            }
                        }
                    }
                    wikiRuns.toList().forEach { run ->
                        WikiRunCard(ctx, tapi, run, onFinished = { projectLoad.reload() }, onClose = { wikiRuns.remove(run) })
                    }
                    if (p.live) {
                        OutisCard(title = "Running") {
                            LinearProgressIndicator(Modifier.fillMaxWidth())
                            Text(progress?.label() ?: if (p.status == "writing") "Writing the draft…" else "Working…", Modifier.padding(vertical = Space.sm), style = MaterialTheme.typography.bodySmall)
                            GhostButton("Cancel", onClick = { act("Cancel failed") { rapi.cancelProject(p.id) } })
                        }
                    }
                    if (p.status == "error" || p.status == "cancelled") ErrorStage(ctx, p)
                    p.pendingRound?.let { round ->
                        QuestionsCard(round, onSubmit = { answers, skip ->
                            scope.launch {
                                try { rapi.answer(p.id, round.round, answers, skip) }
                                catch (e: ApiException) { if (e.status == 409) snackbar.showSnackbar("These questions were already answered (in chat).") else snackbar.showSnackbar("Not sent: ${e.userText()}") }
                                catch (e: Exception) { snackbar.showSnackbar("Not sent: ${e.userText()}") }
                                projectLoad.reload()
                            }
                        })
                    }
                    val c = p.counts
                    val hideTabs = (p.status == "awaiting_answers" || p.live) && (c?.findings ?: 0) == 0 && (c?.drafts ?: 0) == 0
                    if (!hideTabs) {
                        val tabs = topicTabs(p)
                        val sel = tabs.indexOf(tab).coerceAtLeast(0)
                        UnderlineTabs(tabs.map { TabItem(it.label, count = tabCount(p, it)) }, sel, { tab = tabs[it] }, scrollable = true)
                        Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                            when (tabs[sel]) {
                                TopicTab.Output -> {
                                    OutputSection(ctx, tapi, p, snackbar, onNewDraft = { newDraftFrom = null; newDraftOpen = true }, onRevise = { reviseOpen = true },
                                        onVisual = { d, t -> onOpen(ResearchRoute.DraftReport(d.docId.orEmpty(), t.take(60).replace("\n", " "))) },
                                        onRewrite = { rewriteDraft = it })
                                    p.specText?.takeIf { it.isNotBlank() }?.let { CardGroup("Spec") { Text(it, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall) } }
                                }
                                TopicTab.Proposals -> ProposalsSection(tapi, p.id, snackbar, onChanged = { projectLoad.reload() })
                                TopicTab.Sources -> SourcesSection(ctx, tapi, p.id, snackbar, onChanged = { projectLoad.reload() })
                                TopicTab.Findings -> FindingsSection(rapi, p.id, snackbar)
                                TopicTab.Drafts -> DraftsSection(ctx, p, onNewDraft = { newDraftFrom = it; newDraftOpen = true }, onCompare = { a, b -> compare = a to b })
                                TopicTab.Docs -> DocsSection(ctx, p)
                                TopicTab.Revisions -> RevisionsSection(tapi, p, snackbar, onChanged = { projectLoad.reload() })
                            }
                        }
                    }
                }
            }
        }
    }
    if (menu && p != null) {
        ActionSheet(p.displayTitle, listOf(
            SheetAction(if (p.pinned) "Unsave" else "Save this") { act("Not saved") { rapi.setPinned(p.id, !p.pinned) } },
            SheetAction(if (p.archived) "Restore" else "Archive") { act("Not changed") { rapi.setArchived(p.id, !p.archived) } },
            SheetAction("Move to Trash", danger = true) { confirmDelete = true },
        ), onDismiss = { menu = false })
    }
    if (confirmDelete && p != null) {
        DeleteTopicDialog(p, onDismiss = { confirmDelete = false }) {
            confirmDelete = false
            scope.launch {
                try { rapi.deleteProject(p.id); onBack() } catch (e: Exception) { snackbar.showSnackbar("Not deleted: ${e.userText()}") }
            }
        }
    }
    if (newDraftOpen && p != null) {
        NewDraftSheet(p, newDraftFrom, onDismiss = { newDraftOpen = false }) { overrides, feedback, from, useComments ->
            tapi.newDraft(p.id, overrides, feedback, from, useComments)
            newDraftOpen = false
            projectLoad.reload()
            snackbar.showSnackbar("Writing a new draft…")
        }
    }
    rewriteDraft?.let { d ->
        if (p != null) RewriteSheet(p, d, onDismiss = { rewriteDraft = null }) { overrides ->
            tapi.newDraft(p.id, overrides, "", d.id, true)
            rewriteDraft = null
            projectLoad.reload()
            snackbar.showSnackbar("Writing a new draft…")
        }
    }
    if (reviseOpen && p != null) {
        ReviseSheet(onDismiss = { reviseOpen = false }) { feedback, rounds, cleanup, newDraft ->
            val rev = tapi.revise(p.id, feedback, rounds, cleanup, newDraft)
            reviseOpen = false
            projectLoad.reload()
            snackbar.showSnackbar("Revision ${rev ?: ""} started…".replace("  ", " "))
        }
    }
    if (watchOpen && p != null) {
        WatchSheet(onDismiss = { watchOpen = false }) { freq, time, deliver ->
            val name = tapi.watch(p.id, freq, time, deliver)
            watchOpen = false
            watching = attempt { tapi.watches(p.id).firstOrNull() }.getOrNull() ?: TopicWatch("", name)
            snackbar.showSnackbar("Watching: \"$name\" is in Automations.")
        }
    }
    compare?.let { (a, b) -> CompareDraftsSheet(ctx, a, b, onDismiss = { compare = null }) }
}

/** The topic's Findings tab (projectHub.js:1002-1060): grouped by topic, dropped ones with their reason and Restore. */
@Composable
internal fun FindingsSection(rapi: ResearchApi, projectId: String, snackbar: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val allLoad = rememberLoad(projectId) { rapi.findings(projectId) }
    when {
        allLoad.error != null && allLoad.data == null -> ErrorState("Findings could not be loaded. ${allLoad.error}", onRetry = { allLoad.reload() })
        allLoad.data == null -> LoadingState()
        allLoad.data!!.isEmpty() -> EmptyState("No findings yet.")
        else -> {
            val (groups, dropped) = groupFindings(allLoad.data!!)
            groups.forEach { (topic, items) ->
                CardGroup(topic, count = items.size) {
                    items.forEachIndexed { i, f -> FindingRow(f, divider = i < items.lastIndex, onRestore = null) }
                }
            }
            if (dropped.isNotEmpty()) {
                CardGroup("Dropped by revisions", count = dropped.size) {
                    dropped.forEachIndexed { i, f ->
                        FindingRow(f, divider = i < dropped.lastIndex, onRestore = {
                            scope.launch {
                                try { rapi.restoreFinding(projectId, f.id); snackbar.showSnackbar("Finding restored."); allLoad.reload() }
                                catch (e: Exception) { snackbar.showSnackbar("Not restored: ${e.userText()}") }
                            }
                        })
                    }
                }
            }
        }
    }
}

@Composable
private fun FindingRow(f: ResearchFinding, divider: Boolean, onRestore: (() -> Unit)?) {
    val meta = listOfNotNull(
        if (f.quote.isNotBlank()) (if (f.quoteVerified) "quote found in source" else "quote not verified") else null,
        f.confidence?.let { "confidence ${Math.round(it * 100)}%" },
        if (f.contradicts.isNotEmpty()) "conflicts with ${f.contradicts.size}" else null,
        f.dropReason?.takeIf { f.dropped }?.let { "Dropped: $it" },
    ).joinToString(" · ")
    ListRow(
        title = f.claim,
        subtitle = listOf(f.quote.takeIf { it.isNotBlank() }?.let { "\"$it\"" }, meta.ifBlank { null }).filterNotNull().joinToString("\n"),
        subtitleLines = 6,
        divider = divider,
        trailing = onRestore?.let { r -> { GhostButton("Restore", onClick = r, small = true) } },
    )
}

/** Clarifying questions: answer, Skip all, Continue (resources/manual/Research.md "Clarifying questions"). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun QuestionsCard(round: QuestionRound, onSubmit: (Map<String, String>, Boolean) -> Unit) {
    val answers = remember(round.round) { mutableStateMapOf<String, String>() }
    OutisCard(title = "Questions before the research") {
        Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
            round.questions.forEachIndexed { i, q ->
                if (i > 0) OutisDivider()
                Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    Text(q.text, style = MaterialTheme.typography.bodyMedium)
                    if (q.why.isNotBlank()) Text(q.why, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    if (q.options.isNotEmpty()) {
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            q.options.forEach { o -> Pill(o, selected = answers[q.id] == o, onClick = { answers[q.id] = o }) }
                        }
                    }
                    OutisTextField(
                        value = answers[q.id].orEmpty(),
                        onValueChange = { answers[q.id] = it },
                        modifier = Modifier.fillMaxWidth(),
                        placeholder = q.default.ifBlank { "Your answer" },
                    )
                }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Skip all", onClick = { onSubmit(emptyMap(), true) })
                PrimaryButton("Continue", onClick = { onSubmit(answers.filterValues { it.isNotBlank() }, false) })
            }
        }
    }
}
