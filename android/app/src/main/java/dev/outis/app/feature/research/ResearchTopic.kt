package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.feature.chat.cards.CardChangedException
import dev.outis.app.feature.library.LineDiff
import dev.outis.app.feature.library.LibraryApi
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.mimeFor
import dev.outis.app.feature.workspace.ui.shareFile
import dev.outis.app.openInBrowser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject


/** The topic tabs in the web's order (projectHub.js:363-371); Revisions only when there are changes. */
internal enum class TopicTab(val label: String) { Output("Output"), Proposals("Proposals"), Sources("Sources"), Findings("Findings"), Drafts("Drafts"), Docs("Documents"), Revisions("Revisions") }

internal fun topicTabs(p: ResearchProject): List<TopicTab> = TopicTab.entries.filter { it != TopicTab.Revisions || (p.counts?.changes ?: 0) > 0 }

internal fun tabCount(p: ResearchProject, t: TopicTab): Int? {
    val c = p.counts ?: return null
    return when (t) {
        TopicTab.Proposals -> c.pendingProposals
        TopicTab.Sources -> c.sources
        TopicTab.Findings -> c.findings
        TopicTab.Drafts -> c.drafts.takeIf { it > 0 } ?: p.drafts.size
        TopicTab.Docs -> p.docs.size
        TopicTab.Revisions -> c.changes
        TopicTab.Output -> null
    }?.takeIf { it > 0 }
}

// ── Output ──────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun OutputSection(ctx: FeatureContext, tapi: TopicApi, p: ResearchProject, snackbar: SnackbarHostState, onNewDraft: () -> Unit, onRevise: () -> Unit, onVisual: (TopicDraft, String) -> Unit = { _, _ -> }, onRewrite: (TopicDraft) -> Unit = {}) {
    val cur = TopicLogic.currentDraft(p)
    val openComments = p.counts?.openComments ?: 0
    OutisCard(title = "Output") {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (cur?.docId != null) {
                Text(p.docs.firstOrNull { it.docId == cur.docId }?.title ?: "Draft", style = MaterialTheme.typography.titleSmall)
                Text(
                    (listOf("Draft ${cur.number}", FORMAT_LABELS[cur.format] ?: cur.format, STYLE_LABELS[cur.resolvedStyle] ?: cur.resolvedStyle) + TopicLogic.checkNotes(cur)).filter { it.isNotBlank() }.joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                )
                TopicLogic.choiceLine(cur).takeIf { it.isNotBlank() }?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    PrimaryButton("Open in editor", onClick = { ctx.openFeature("library", cur.docId) }, small = true)
                    GhostButton("Visual report", onClick = { onVisual(cur, p.displayTitle) }, small = true)
                    GhostButton("Rewrite as…", onClick = { onRewrite(cur) }, enabled = !p.live, small = true)
                    WordButton(tapi, cur.docId, p.docs.firstOrNull { it.docId == cur.docId }?.title ?: p.displayTitle, snackbar)
                }
            } else {
                Text(if (p.live) "The draft appears here when it is written." else "No draft yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
            if (openComments > 0) {
                Text("$openComments open comment${if (openComments == 1) "" else "s"} on the draft will be used as feedback for the next draft.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("New draft", onClick = onNewDraft, enabled = !p.live, small = true)
                GhostButton("Research more…", onClick = onRevise, enabled = !p.live, small = true)
            }
        }
    }
}

/** "Word": the draft as .docx to the share sheet (projectHub.js `_downloadDocx`). */
@Composable
internal fun WordButton(tapi: TopicApi, docId: String, title: String, snackbar: SnackbarHostState) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    GhostButton("Word", loading = busy, enabled = !busy, small = true, onClick = {
        busy = true
        scope.launch {
            try {
                val name = TopicLogic.docxName(title)
                val f = tapi.exportDocx(context, docId, name)
                shareFile(context, f, mimeFor(name))
            } catch (e: Exception) { snackbar.showSnackbar("Export failed: ${e.userText()}") }
            busy = false
        }
    })
}

// ── Proposals ───────────────────────────────────────────────────

@Composable
internal fun ProposalsSection(tapi: TopicApi, projectId: String, snackbar: SnackbarHostState, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    var editing by remember { mutableStateOf<Proposal?>(null) }
    var confirmAll by remember { mutableStateOf<Pair<String, List<Proposal>>?>(null) }
    val listLoad = rememberLoad(projectId) { tapi.proposals(projectId) }
    fun resolve(pr: Proposal, decision: String, args: kotlinx.serialization.json.JsonObject? = null) = scope.launch {
        try {
            tapi.resolve(projectId, pr, decision, args)
            listLoad.reload(); onChanged()
        } catch (e: CardChangedException) {
            snackbar.showSnackbar(e.userText("This card changed since you saw it: review it again.")); listLoad.reload()
        } catch (e: Exception) { snackbar.showSnackbar("Not saved: ${e.userText()}") }
    }
    when {
        listLoad.error != null && listLoad.data == null -> ErrorState("Proposals could not be loaded. ${listLoad.error}", onRetry = { listLoad.reload() })
        listLoad.data == null -> LoadingState()
        listLoad.data!!.isEmpty() -> EmptyState("No proposals. Research saves its follow-up tasks (one Undo in Tasks > Recent changes), memories and people itself; only an automation that would send results outward waits here for your Save.")
        else -> {
            Text("Suggested from this research. Each one needs your Save; web content was read, so check them.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            TopicLogic.groupProposals(listLoad.data!!).forEach { (type, items) ->
                val pending = items.filter { it.pending }
                CardGroup(PROPOSAL_TYPE_LABELS[type] ?: type, count = items.size, action = if (pending.size > 1) ({
                    GhostButton("Save all ${pending.size}", onClick = { confirmAll = type to pending }, small = true)
                }) else null) {
                    items.forEachIndexed { i, pr -> ProposalRow(pr, divider = i < items.lastIndex, onSave = { resolve(pr, "save") }, onDiscard = { resolve(pr, "discard") }, onEdit = { editing = pr }) }
                }
            }
        }
    }
    confirmAll?.let { (type, items) ->
        OutisDialog(
            onDismiss = { confirmAll = null },
            title = "Save all",
            text = { Text("Save all ${items.size} ${PROPOSAL_TYPE_LABELS[type] ?: type}?") },
            confirmButton = { PrimaryButton("Save all", small = true, onClick = {
                confirmAll = null
                scope.launch {
                    var failed = 0
                    items.forEach { pr -> attempt { tapi.resolve(projectId, pr, "save") }.onFailure { failed++ } }
                    if (failed > 0) snackbar.showSnackbar("$failed not saved")
                    listLoad.reload(); onChanged()
                }
            }) },
            dismissButton = { GhostButton("Cancel", onClick = { confirmAll = null }, small = true) },
        )
    }
    editing?.let { pr ->
        ProposalEditSheet(pr, onDismiss = { editing = null }) { args -> editing = null; resolve(pr, "save", args) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ProposalRow(pr: Proposal, divider: Boolean, onSave: () -> Unit, onDiscard: () -> Unit, onEdit: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(pr.title.ifBlank { pr.label }, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            Badge(pr.statusLabel, tone = when (pr.status) { "saved" -> BadgeTone.Success; "pending" -> BadgeTone.Warn; else -> BadgeTone.Neutral })
        }
        if (pr.untrusted) Text("Made after reading outside content: check it.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        pr.fields.forEach { (l, v) ->
            Text(l, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
            Text(v, style = MaterialTheme.typography.bodySmall, maxLines = 8)
        }
        if (pr.pending) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Save", onClick = onSave, small = true)
                if (pr.form.isNotEmpty()) GhostButton("Edit", onClick = onEdit, small = true)
                GhostButton("Discard", onClick = onDiscard, small = true)
            }
        }
    }
    if (divider) dev.outis.app.core.ui.components.OutisDivider()
}

/** The card's inline form (agent/draftCard.js `_inlineForm`): only changed fields are sent as `args`. */
@Composable
private fun ProposalEditSheet(pr: Proposal, onDismiss: () -> Unit, onSave: (kotlinx.serialization.json.JsonObject) -> Unit) {
    val values = remember(pr.draftId) { mutableStateMapOf<String, String>().apply { pr.form.forEach { put(it.key, it.value) } } }
    OutisSheet(onDismiss = onDismiss, title = "Edit ${pr.label}", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            pr.form.forEach { f ->
                when (f.kind) {
                    "bool" -> SwitchRow(f.label, values[f.key] == "true", { values[f.key] = it.toString() })
                    "select" -> ChoicePicker(f.label, f.options.map { it to it }, values[f.key].orEmpty(), { values[f.key] = it })
                    else -> OutisTextField(values[f.key].orEmpty(), { values[f.key] = it }, Modifier.fillMaxWidth(), label = f.label,
                        singleLine = f.kind != "long", minLines = if (f.kind == "long") 3 else 1)
                }
            }
            PrimaryButton("Save", onClick = {
                onSave(buildJsonObject {
                    pr.form.forEach { f ->
                        val v = values[f.key].orEmpty()
                        if (v != f.value) {
                            if (f.kind == "bool") put(f.key, JsonPrimitive(v == "true")) else put(f.key, JsonPrimitive(v))
                        }
                    }
                })
            })
        }
    }
}

// ── Sources ─────────────────────────────────────────────────────

@Composable
internal fun SourcesSection(ctx: FeatureContext, tapi: TopicApi, projectId: String, snackbar: SnackbarHostState, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var filter by remember { mutableStateOf("all") }
    var acting by remember { mutableStateOf<TopicSource?>(null) }
    var reclass by remember { mutableStateOf<TopicSource?>(null) }
    val allLoad = rememberLoad(projectId) { tapi.sources(projectId) }
    fun replace(s: TopicSource, n: TopicSource?) { allLoad.data = allLoad.data?.map { if (it.id == s.id) (n ?: it) else it } }
    fun patch(s: TopicSource, override: String?, setOverride: Boolean, cls: String?) = scope.launch {
        try {
            val n = tapi.patchSource(projectId, s.id, override, setOverride, cls)
            if (n != null) replace(s, n) else allLoad.reload()
            snackbar.showSnackbar("Saved. \"New draft\" uses the changed sources.")
        } catch (e: Exception) { snackbar.showSnackbar("Not changed: ${e.userText()}") }
    }
    when {
        allLoad.error != null && allLoad.data == null -> ErrorState("Sources could not be loaded. ${allLoad.error}", onRetry = { allLoad.reload() })
        allLoad.data == null -> LoadingState()
        else -> {
            PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(vertical = Space.xs)) {
                TopicLogic.sourceChips(allLoad.data!!).forEach { (k, l, n) -> Pill(l, selected = filter == k, onClick = { filter = k }, count = n) }
            }
            val shown = TopicLogic.filterSources(allLoad.data!!, filter)
            if (shown.isEmpty()) EmptyState("No sources.")
            else CardGroup(null) {
                shown.forEachIndexed { i, s ->
                    val ov = s.userOverride.orEmpty()
                    ListRow(
                        title = s.displayTitle,
                        subtitle = listOfNotNull(
                            "${SOURCE_CLASS_LABELS[s.sourceClass] ?: s.sourceClass} · score ${s.score}",
                            s.host.takeIf { it.isNotBlank() }, s.topic, s.published?.take(10),
                            "${s.findingCount} finding${if (s.findingCount == 1) "" else "s"}",
                            (if (s.included) "Used" else "Not used") + if (ov.isNotBlank()) " (your choice)" else "",
                            s.revision?.let { "revision $it" },
                            if (s.agentExcluded) "Removed by a revision" + (s.agentReason?.let { ": $it" } ?: "") + if (ov == "include") " (you chose to use it anyway)" else "" else null,
                            s.classReasons.takeIf { it.isNotEmpty() }?.let { "Why ${SOURCE_CLASS_LABELS[s.sourceClass] ?: s.sourceClass}: " + it.joinToString("; ") },
                        ).joinToString(" · "),
                        subtitleLines = 6,
                        trailing = if (s.agentExcluded) ({ GhostButton("Restore", small = true, onClick = {
                            scope.launch {
                                try { tapi.restoreSource(projectId, s.id); snackbar.showSnackbar("Source restored. The next draft uses it again."); allLoad.reload(); onChanged() }
                                catch (e: Exception) { snackbar.showSnackbar("Not restored: ${e.userText()}") }
                            }
                        }) }) else null,
                        divider = i < shown.lastIndex,
                        onClick = { acting = s },
                    )
                }
            }
        }
    }
    acting?.let { s ->
        val ov = s.userOverride.orEmpty()
        ActionSheet(s.displayTitle, listOfNotNull(
            s.url?.takeIf { it.startsWith("http", true) }?.let { u -> SheetAction("Open source") { openInBrowser(context, u) } },
            s.docId?.let { d -> SheetAction("Open document") { ctx.openFeature("library", d) } },
            SheetAction("Use: Auto", if (ov.isEmpty()) dev.outis.app.core.ui.OutisIcons.Check else dev.outis.app.core.ui.OutisIcons.Blank) { patch(s, null, true, null) },
            SheetAction("Use: Always", if (ov == "include") dev.outis.app.core.ui.OutisIcons.Check else dev.outis.app.core.ui.OutisIcons.Blank) { patch(s, "include", true, null) },
            SheetAction("Use: Never", if (ov == "exclude") dev.outis.app.core.ui.OutisIcons.Check else dev.outis.app.core.ui.OutisIcons.Blank) { patch(s, "exclude", true, null) },
            SheetAction("Class: ${SOURCE_CLASS_LABELS[s.sourceClass] ?: s.sourceClass}…") { reclass = s },
        ), onDismiss = { acting = null })
    }
    reclass?.let { s ->
        ActionSheet("Reclassify", SOURCE_CLASS_LABELS.map { (k, l) -> SheetAction(l, if (k == s.sourceClass) dev.outis.app.core.ui.OutisIcons.Check else dev.outis.app.core.ui.OutisIcons.Blank) { patch(s, null, false, k) } }, onDismiss = { reclass = null })
    }
}

// ── Drafts ──────────────────────────────────────────────────────

@Composable
internal fun DraftsSection(ctx: FeatureContext, p: ResearchProject, onNewDraft: (String?) -> Unit, onCompare: (TopicDraft, TopicDraft) -> Unit) {
    val picked = remember(p.id) { mutableStateListOf<String>() }
    val drafts = p.drafts.sortedByDescending { it.number }
    if (drafts.isEmpty()) { EmptyState("No drafts yet."); return }
    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        GhostButton("Compare", enabled = picked.size == 2, small = true, onClick = {
            val a = drafts.first { it.id == picked[0] }; val b = drafts.first { it.id == picked[1] }
            onCompare(a, b)
        })
        GhostButton("New draft", enabled = !p.live, small = true, onClick = { onNewDraft(null) })
    }
    Text("Tick two drafts to compare.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    CardGroup(null) {
        drafts.forEachIndexed { i, d ->
            val canCompare = d.docId != null && d.status == "done"
            CheckRow(
                title = "Draft ${d.number}" + if (d.id == p.currentDraftId) " (current)" else "",
                checked = d.id in picked,
                enabled = canCompare,
                subtitle = listOfNotNull(FORMAT_LABELS[d.format] ?: d.format, d.status, d.createdAt?.let(::shortIso), d.feedback?.takeIf { it.isNotBlank() }).joinToString(" · "),
                divider = false,
                onCheckedChange = { on ->
                    if (on) { picked.add(d.id); while (picked.size > 2) picked.removeAt(0) } else picked.remove(d.id)
                },
            )
            Row(Modifier.padding(start = Space.md, bottom = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                d.docId?.let { id -> GhostButton("Open", onClick = { ctx.openFeature("library", id) }, small = true) }
                if (d.status == "done") GhostButton("New draft from this", onClick = { onNewDraft(d.id) }, enabled = !p.live, small = true)
            }
            if (i < drafts.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
    }
}

/** Draft A -> Draft B: format, words, feedback and a line diff (projectHub.js `_compareDialog`). */
@Composable
internal fun CompareDraftsSheet(ctx: FeatureContext, a0: TopicDraft, b0: TopicDraft, onDismiss: () -> Unit) {
    val (a, b) = listOf(a0, b0).sortedBy { it.number }
    val lib = remember { LibraryApi(ctx.container.api) }
    var state by remember { mutableStateOf<Triple<String, String, List<LineDiff.Line>?>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(a.id, b.id) {
        try {
            val da = lib.get(a.docId!!).content
            val db = lib.get(b.docId!!).content
            state = Triple(da, db, withContext(Dispatchers.Default) { LineDiff.diff(da, db) })
        } catch (e: Exception) { error = "Compare failed: ${e.userText()}" }
    }
    OutisSheet(onDismiss = onDismiss, title = "Draft ${a.number} → Draft ${b.number}", closeButton = true, scrollable = false) {
        when {
            error != null -> ErrorState(error!!, onRetry = null)
            state == null -> LoadingState()
            else -> {
                val (ta, tb, lines) = state!!
                LazyColumn(Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) {
                    item {
                        CardGroup(null) {
                            listOf(
                                Triple("Format", FORMAT_LABELS[a.format] ?: a.format, FORMAT_LABELS[b.format] ?: b.format),
                                Triple("Words", TopicLogic.words(ta).toString(), TopicLogic.words(tb).toString()),
                                Triple("Feedback", a.feedback?.ifBlank { null } ?: "—", b.feedback?.ifBlank { null } ?: "—"),
                            ).forEachIndexed { i, (k, x, y) -> ListRow(k, subtitle = "Draft ${a.number}: $x\nDraft ${b.number}: $y", subtitleLines = 6, divider = i < 2) }
                        }
                    }
                    if (lines == null) item { EmptyState("Too large to compare here.") }
                    else {
                        val (added, removed) = LineDiff.counts(lines)
                        item { Text("+$added  -$removed lines", Modifier.padding(vertical = Space.sm), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted) }
                        items(lines.size) { i ->
                            val l = lines[i]
                            val (prefix, color) = when (l.op) {
                                LineDiff.Op.ADDED -> "+ " to MaterialTheme.colorScheme.success
                                LineDiff.Op.REMOVED -> "- " to MaterialTheme.colorScheme.error
                                LineDiff.Op.SAME -> "  " to MaterialTheme.colorScheme.muted
                            }
                            Text(prefix + l.text, color = color, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
            }
        }
    }
}

// ── Documents ───────────────────────────────────────────────────

@Composable
internal fun DocsSection(ctx: FeatureContext, p: ResearchProject) {
    val active = p.docs.filter { !it.archived }
    val archived = p.docs.filter { it.archived }
    if (p.docs.isEmpty()) { EmptyState("No documents yet."); return }
    Text(
        "Generated documents are read-only (you can still comment on them); " +
            (if (p.reportPath != null) "edit the report in its wiki page." else "edit the report in the wiki once a draft exists.") + " Open comments feed the next draft.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
    )
    @Composable
    fun group(title: String?, docs: List<ProjectDocRef>) = CardGroup(title, count = if (title != null) docs.size else null) {
        docs.forEachIndexed { i, d ->
            ListRow(
                title = d.title.ifBlank { d.kind },
                subtitle = (DOC_KIND_LABELS[d.kind] ?: d.kind) + if (d.readOnly) " · read-only" else "",
                trailing = if (d.readOnly && p.reportPath != null) ({ GhostButton("Edit in wiki", onClick = { ctx.openFeature("notes", p.reportPath) }, small = true) }) else null,
                chevron = !(d.readOnly && p.reportPath != null),
                divider = i < docs.lastIndex,
                onClick = { ctx.openFeature("library", d.docId) },
            )
        }
    }
    group(null, active)
    if (archived.isNotEmpty()) group("Archived by tidy", archived)
}

// ── Revisions ───────────────────────────────────────────────────

@Composable
internal fun RevisionsSection(tapi: TopicApi, p: ResearchProject, snackbar: SnackbarHostState, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    val changesLoad = rememberLoad(p.id) { tapi.changes(p.id) }
    when {
        changesLoad.error != null && changesLoad.data == null -> ErrorState("Revisions could not be loaded. ${changesLoad.error}", onRetry = { changesLoad.reload() })
        changesLoad.data == null -> LoadingState()
        changesLoad.data!!.isEmpty() -> EmptyState("No revisions yet. \"Research more\" on the Output tab starts one.")
        else -> {
            Text("What each \"Research more\" pass changed, and why. Undo puts it back; the generated documents are re-rendered.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            TopicLogic.byRevision(changesLoad.data!!).forEach { (rev, items) ->
                CardGroup("Revision $rev", count = items.size) {
                    items.forEachIndexed { i, c ->
                        ListRow(
                            title = c.text,
                            subtitle = listOfNotNull(c.before.takeIf { it.isNotBlank() }?.let { "Before: $it" }, "Why: ${c.reason.ifBlank { "—" }}", "undone".takeIf { c.reverted }).joinToString("\n"),
                            subtitleLines = 6,
                            enabled = !c.reverted,
                            trailing = if (c.reverted) null else ({ GhostButton("Undo", enabled = !p.live, small = true, onClick = {
                                scope.launch {
                                    try { tapi.revert(p.id, c.id); snackbar.showSnackbar("Undone."); changesLoad.reload(); onChanged() }
                                    catch (e: Exception) { snackbar.showSnackbar("Not undone: ${e.userText()}") }
                                }
                            }) }),
                            divider = i < items.lastIndex,
                        )
                    }
                }
            }
        }
    }
}

// ── Dialogs: New draft, Research more, Watch ────────────────────

/** projectHub.js `_newDraftDialog`: rewrites from the stored findings. */
@Composable
internal fun NewDraftSheet(p: ResearchProject, fromDraftId: String?, onDismiss: () -> Unit, onSubmit: suspend (kotlinx.serialization.json.JsonObject, String, String?, Boolean) -> Unit) {
    val scope = rememberCoroutineScope()
    val spec = p.spec
    var format by remember { mutableStateOf(spec.str("format").orEmpty()) }
    var length by remember { mutableStateOf(spec.str("length").orEmpty()) }
    val styleWas = spec.str("style").orEmpty().ifBlank { "analytical" }
    var style by remember { mutableStateOf(styleWas) }
    var cite by remember { mutableStateOf(spec.str("citation_style").orEmpty()) }
    var tone by remember { mutableStateOf(spec.str("tone").orEmpty()) }
    var audience by remember { mutableStateOf(spec.str("audience").orEmpty()) }
    var feedback by remember { mutableStateOf("") }
    val done = p.drafts.filter { it.status == "done" }
    var from by remember { mutableStateOf(fromDraftId ?: p.currentDraftId.orEmpty()) }
    val openComments = p.counts?.openComments ?: 0
    var useComments by remember { mutableStateOf(openComments > 0) }
    var busy by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    OutisSheet(onDismiss = onDismiss, title = "New draft", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Text("Rewrites from the stored findings (no new web search). Change the shape, add feedback, or both.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            ChoicePicker("Format", FORMAT_LABELS.map { it.key to it.value }, format, { format = it })
            ChoicePicker("Style", STYLE_LABELS.map { it.key to it.value }, style, { style = it }, enabled = format in SpecForm.STYLE_FORMATS)
            val lengths = listOf("short" to "short", "medium" to "medium", "long" to "long", "auto" to "agent decides") + (if (length.startsWith("words:")) listOf(length to "${length.removePrefix("words:")} words") else emptyList())
            ChoicePicker("Length", lengths, length, { length = it })
            ChoicePicker("Citations", listOf("numbered", "inline", "links", "footnotes", "source_list").map { it to it.replace('_', ' ') }, cite, { cite = it })
            OutisTextField(tone, { tone = it.take(200) }, Modifier.fillMaxWidth(), label = "Tone")
            OutisTextField(audience, { audience = it.take(200) }, Modifier.fillMaxWidth(), label = "Audience")
            if (done.size > 1) ChoicePicker("Based on", done.map { it.id to "Draft ${it.number}" }, from, { from = it })
            OutisTextField(feedback, { feedback = it }, Modifier.fillMaxWidth(), label = "Feedback", singleLine = false, minLines = 4,
                placeholder = "What should change? e.g. shorter, lead with the recommendation, drop the history section")
            CheckRow("Include open comments on the draft" + if (openComments > 0) " ($openComments)" else " (none)", useComments, { useComments = it }, enabled = openComments > 0)
            err?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            PrimaryButton("Write draft", loading = busy, enabled = !busy, onClick = {
                busy = true; err = null
                scope.launch {
                    try {
                        val overrides = TopicLogic.draftOverrides(spec, mapOf("format" to format, "length" to length, "citation_style" to cite, "tone" to tone, "audience" to audience) +
                            (if (style != styleWas) mapOf("style" to style) else emptyMap()))
                        onSubmit(overrides, feedback.trim(), from.ifBlank { null }, useComments)
                    } catch (e: Exception) { err = e.userText() }
                    busy = false
                }
            })
        }
    }
}

/** projectHub.js `_rewriteDialog`: the draft again in another format / style / length (a new draft based on it,
 * open comments included); the old one stays in the history. */
@Composable
internal fun RewriteSheet(p: ResearchProject, d: TopicDraft, onDismiss: () -> Unit, onSubmit: suspend (kotlinx.serialization.json.JsonObject) -> Unit) {
    val scope = rememberCoroutineScope()
    var format by remember { mutableStateOf(d.format) }
    var style by remember { mutableStateOf(d.resolvedStyle.ifBlank { d.style }.ifBlank { "auto" }) }
    var length by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    val openComments = p.counts?.openComments ?: 0
    OutisSheet(onDismiss = onDismiss, title = "Rewrite draft ${d.number} as…", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Text("A report's shape comes from how it is written, so another format or style is a new draft from the stored findings (no new web search). Draft ${d.number} stays in the history.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            ChoicePicker("Format", FORMAT_LABELS.map { it.key to it.value }, format, { format = it })
            ChoicePicker("Style", STYLE_LABELS.map { it.key to it.value }, style, { style = it })
            ChoicePicker("Length", listOf("" to "For the format", "short" to "Short", "medium" to "Medium", "long" to "Long", "auto" to "Agent decides"), length, { length = it })
            if (openComments > 0) Text("$openComments open comment${if (openComments == 1) " goes" else "s go"} with it as feedback.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            err?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            PrimaryButton("Write new draft", loading = busy, enabled = !busy, onClick = {
                busy = true; err = null
                scope.launch {
                    try { onSubmit(TopicLogic.rewriteOverrides(format, style, length)) } catch (e: Exception) { err = e.userText() }
                    busy = false
                }
            })
        }
    }
}

/** projectHub.js `_reviseDialog`: "Research more". */
@Composable
internal fun ReviseSheet(onDismiss: () -> Unit, onSubmit: suspend (String, Int, Boolean, Boolean) -> Unit) {
    val scope = rememberCoroutineScope()
    var feedback by remember { mutableStateOf("") }
    var rounds by remember { mutableStateOf(REVISE_DEFAULT_ROUNDS.toString()) }
    var cleanup by remember { mutableStateOf(true) }
    var newDraft by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    OutisSheet(onDismiss = onDismiss, title = "Research more", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Text("Another pass with your feedback: the sources and findings are reviewed against it, then new research rounds run. Anything removed is listed under Revisions and can be restored.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            OutisTextField(feedback, { feedback = it.take(4000); err = null }, Modifier.fillMaxWidth(), label = "Feedback", singleLine = false, minLines = 4,
                placeholder = "e.g. the vendor blogs are not reliable; find real running costs in Poland")
            OutisTextField(rounds, { rounds = it.filter(Char::isDigit).take(3) }, Modifier.fillMaxWidth(), label = "New search rounds",
                supportingText = "0 = only clean up and re-read", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            CheckRow("Allow removing sources and findings", cleanup, { cleanup = it })
            CheckRow("Write a new draft afterwards", newDraft, { newDraft = it })
            err?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            PrimaryButton("Start", loading = busy, enabled = !busy, onClick = {
                if (feedback.isBlank()) { err = "Say what should change or what to research."; return@PrimaryButton }
                busy = true
                scope.launch {
                    try { onSubmit(feedback.trim(), TopicLogic.reviseRounds(rounds), cleanup, newDraft) } catch (e: Exception) { err = e.userText() }
                    busy = false
                }
            })
        }
    }
}

/** projectHub.js `_watchTopic`: a research automation that sends only new findings. */
@Composable
internal fun WatchSheet(onDismiss: () -> Unit, onSubmit: suspend (String, String, String) -> Unit) {
    val scope = rememberCoroutineScope()
    var freq by remember { mutableStateOf("weekly") }
    var time by remember { mutableStateOf("08:00") }
    var deliver by remember { mutableStateOf("session") }
    var busy by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    OutisSheet(onDismiss = onDismiss, title = "Watch this topic", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Text("Runs this research again on a schedule and sends only findings that were not reported before. Nothing new: nothing is sent.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            ChoicePicker("How often", WATCH_FREQ, freq, { freq = it })
            OutisTextField(time, { time = it.take(5); err = null }, Modifier.fillMaxWidth(), label = "At", placeholder = "08:00",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            ChoicePicker("Send new findings to", WATCH_DELIVERY, deliver, { deliver = it })
            err?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            PrimaryButton("Start watching", loading = busy, enabled = !busy, onClick = {
                if (!TopicLogic.validTime(time)) { err = "Enter a time as HH:MM."; return@PrimaryButton }
                busy = true
                scope.launch {
                    try { onSubmit(freq, time.trim(), deliver) } catch (e: Exception) { err = e.userText() }
                    busy = false
                }
            })
        }
    }
}

// ── Add to wiki run card ────────────────────────────────────────

/**
 * A wiki filing run while it runs, then its outcome with Undo (projectHub.js `_trackWikiRun`,
 * sandbox/notebookJobs.js `buildRunCard` / `showRunPopup`). Polls only while on screen.
 */
@Composable
internal fun WikiRunCard(ctx: FeatureContext, tapi: TopicApi, runId: String, onFinished: () -> Unit, onClose: () -> Unit) {
    val scope = rememberCoroutineScope()
    var run by remember(runId) { mutableStateOf<NotebookRun?>(null) }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(runId) {
        var finishedSeen = false
        val poll = dev.outis.app.core.platform.events.JobPoll(2000, dev.outis.app.core.platform.events.JobPoll.RUN_CAP_MS)
        while (true) {
            dev.outis.app.core.ui.awaitResumed(lifecycle)
            attempt { tapi.notebookRun(runId) }.getOrNull()?.let { run = it }
            val r = run
            if (r != null && !r.active) { if (!finishedSeen) { finishedSeen = true; onFinished() }; break }
            if (poll.expired) break
            poll.pause()
        }
    }
    val r = run
    OutisCard(title = if (r == null || r.active) "Adding to the wiki" else r.headline) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            if (r == null || r.active) LinearProgressIndicator(Modifier.fillMaxWidth())
            r?.steps?.takeLast(if (r.active) 6 else 3)?.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
            if (r != null && !r.active) {
                if (r.summary.isNotBlank()) Text(r.summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                r.pages.forEach { (change, title) -> Text("$change: $title", style = MaterialTheme.typography.bodySmall) }
                if (r.notes.isNotBlank()) Text(r.notes, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                r.error?.takeIf { r.status in setOf("error", "aborted", "partial") }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
                if (r.undone) Text("Undone.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (r.undoable) GhostButton("Undo this run", small = true, onClick = {
                        scope.launch { attempt { tapi.undoNotebookRun(runId) }.getOrNull()?.let { run = it }; onFinished() }
                    })
                    GhostButton("Close", small = true, onClick = onClose)
                }
            }
        }
    }
}

/** Shown when a failed topic found no source at all. */
@Composable
internal fun ErrorStage(ctx: FeatureContext, p: ResearchProject) {
    Banner(p.error?.takeIf { it.isNotBlank() } ?: if (p.status == "cancelled") "Cancelled." else "The research failed.", tone = if (p.status == "cancelled") BannerTone.Info else BannerTone.Error)
    if (TopicLogic.noSources(p)) GhostButton("Web search settings", onClick = { ctx.openFeature("settings", "search") }, small = true)
}
