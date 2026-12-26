package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.network.userText
import android.content.ClipData
import dev.outis.app.feature.trash.trashUndo
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.repeatOnLifecycle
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
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

// ── New ─────────────────────────────────────────────────────────

@Composable
internal fun NewResearchTab(ctx: FeatureContext, rapi: ResearchApi, snackbar: SnackbarHostState, onStarted: (String) -> Unit, onGuided: () -> Unit) {
    val scope = rememberCoroutineScope()
    val tapi = remember { TopicApi(ctx.container.api) }
    var question by rememberSaveable { mutableStateOf(ResearchDraft.take().orEmpty()) }
    var rounds by rememberSaveable { mutableIntStateOf(0) }
    var category by rememberSaveable { mutableStateOf("") }
    var provider by rememberSaveable { mutableStateOf("") }
    var endpointId by rememberSaveable { mutableStateOf("") }
    var model by rememberSaveable { mutableStateOf("") }
    var starting by remember { mutableStateOf(false) }
    var providers by remember { mutableStateOf<List<Choice>>(emptyList()) }
    var endpoints by remember { mutableStateOf<List<ModelEndpoint>>(emptyList()) }
    val presetLoad = dev.outis.app.core.ui.components.rememberLoad { rapi.presets() }
    val presets = presetLoad.data
    val presetsLoaded = presetLoad.state is dev.outis.app.core.ui.components.Load.Ok
    var defaults by remember { mutableStateOf(SpecDefaults()) }
    var form by remember { mutableStateOf(SpecForm()) }
    var outputOpen by rememberSaveable { mutableStateOf(false) }
    var savingPreset by remember { mutableStateOf(false) }
    var deletingPreset by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        launch { providers = attempt { rapi.searchProviders() }.getOrDefault(emptyList()) }
        launch { endpoints = rapi.endpoints() }
        launch {
            val keys = SpecForm.SETTING_KEYS
            val specs = attempt { tapi.settingChoices(keys.values.toList() + "research_personal_context") }.getOrNull()
            val values = attempt { rapi.settingValues(keys.values.toList()) }.getOrDefault(emptyMap())
            if (specs != null) defaults = SpecDefaults(
                choices = keys.mapValues { (_, key) -> specs[key]?.first.orEmpty() },
                values = keys.mapValues { (_, key) -> values[key] ?: specs[key]?.second },
            )
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Space.gutter),
        verticalArrangement = Arrangement.spacedBy(Space.md),
    ) {
        OutisCard(title = "New research") {
            Text(
                "Searches the web in rounds, reads the sources and writes a report.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted,
            )
            Spacer(Modifier.height(Space.md))
            OutisTextField(
                value = question,
                onValueChange = { question = it },
                modifier = Modifier.fillMaxWidth(),
                label = "Research question",
                placeholder = "What do you want to find out?",
                singleLine = false,
                minLines = 3,
            )
        }
        OutisCard(title = "Options") {
            Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    ChoicePicker("Rounds", listOf("0" to "Auto") + (1..20).map { "$it" to "$it" }, rounds.toString(), { rounds = it.toInt() }, Modifier.weight(1f))
                    ChoicePicker("Format", RESEARCH_FORMATS.map { it.value to it.label }, category, { category = it }, Modifier.weight(1f))
                }
                ChoicePicker("Search engine", listOf("" to "Default") + providers.map { it.value to it.label }, provider, { provider = it })
                if (endpoints.isNotEmpty()) {
                    ChoicePicker("Host", listOf("" to "Default") + endpoints.map { it.id to (it.name ?: it.baseUrl ?: it.id) }, endpointId, {
                        endpointId = it; model = ""
                    })
                    val models = (if (endpointId.isBlank()) endpoints else endpoints.filter { it.id == endpointId }).flatMap { ep -> ep.models.map { m -> m to ep.id } }.distinctBy { it.first }
                    ChoicePicker("Model", listOf("" to "Default") + models.map { it.first to it.first }, model, { m ->
                        model = m
                        if (m.isNotBlank() && endpointId.isBlank()) endpointId = models.firstOrNull { it.first == m }?.second.orEmpty()
                    })
                }
            }
        }
        OutisCard(title = "Output", headerAction = {
            dev.outis.app.core.ui.components.LinkButton(if (outputOpen) "Hide" else "Show", onClick = { outputOpen = !outputOpen })
        }) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                Text(form.summary(defaults.values, defaults.choices), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                val p = presets
                val builtin = p?.builtin?.keys.orEmpty()
                val mine = p?.user?.keys.orEmpty()
                ChoicePicker("Preset", listOf("" to "Custom") + builtin.map { it to (p?.labels?.get(it) ?: it) } + mine.map { it to "$it (mine)" }, form.preset, { name ->
                    val spec = p?.builtin?.get(name) ?: p?.user?.get(name)
                    form = if (name.isBlank() || spec == null) form.copy(preset = name) else SpecForm.from(spec, name)
                })
                if (outputOpen) {
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (presetsLoaded) GhostButton("Save as preset", onClick = { savingPreset = true }, small = true)
                        if (form.preset.isNotBlank() && form.preset in mine) GhostButton("Delete", onClick = { deletingPreset = form.preset }, small = true)
                    }
                    SpecFields(form, defaults) { form = it }
                }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
            PrimaryButton(
                if (starting) "Starting..." else "Start",
                enabled = question.isNotBlank() && !starting,
                loading = starting,
                onClick = {
                    starting = true
                    scope.launch {
                        try {
                            val id = rapi.createProject(NewResearch(question, rounds, category, provider, endpointId, model, spec = form.toJson()))
                            question = ""
                            category = ""
                            if (id != null) onStarted(id)
                        } catch (e: Exception) {
                            snackbar.showSnackbar("Research did not start: ${e.userText()}")
                        } finally {
                            starting = false
                        }
                    }
                },
            )
            GhostButton("New (guided)", onClick = onGuided)
        }
    }
    if (savingPreset) {
        PresetNameDialog(presets?.builtin?.keys.orEmpty(), onDismiss = { savingPreset = false }) { name ->
            savingPreset = false
            scope.launch {
                try {
                    tapi.savePreset(name, form.toJson(includePreset = false))
                    form = form.copy(preset = name)
                    presetLoad.reload()
                    snackbar.showSnackbar("Saved preset \"$name\".")
                } catch (e: Exception) { snackbar.showSnackbar("Preset not saved: ${e.userText()}") }
            }
        }
    }
    deletingPreset?.let { name ->
        OutisDialog(
            onDismiss = { deletingPreset = null },
            title = "Delete preset",
            text = { Text("Delete the preset \"$name\"?") },
            confirmButton = { DangerButton("Delete", small = true, onClick = {
                deletingPreset = null
                scope.launch {
                    try { tapi.deletePreset(name); form = form.copy(preset = ""); presetLoad.reload() }
                    catch (e: Exception) { snackbar.showSnackbar("Preset not deleted: ${e.userText()}") }
                }
            }) },
            dismissButton = { GhostButton("Cancel", onClick = { deletingPreset = null }, small = true) },
        )
    }
}

/**
 * The question the New tab opens with once: "Edit and retry" puts the failed run's question here
 * (the web's `_editJob`, panel.js:1490, fills the form with it).
 */
internal object ResearchDraft {
    @Volatile private var pending: String? = null
    fun put(q: String) { pending = q }
    fun take(): String? = pending.also { pending = null }
}

// ── Topics ──────────────────────────────────────────────────────

/** Topics filter chips (projectHub.js LIST_FILTERS). */
/** Hub filters, value -> label: app spec `research.filters` (src/constants.py RESEARCH_HUB_FILTERS). */
internal val TOPIC_FILTERS: List<Pair<String, String>> get() = dev.outis.app.core.network.AppSpecs.current.researchFilters

/** projectApi.js `tidyCountdown`: "Tidies in 3d" for an unpinned finished topic; "" when it never will. */
internal fun tidyCountdown(p: ResearchProject, nowMs: Long = System.currentTimeMillis(), afterDays: Int = 7): String {
    if (p.pinned || p.archived || p.tidiedAt != null || afterDays <= 0) return ""
    if (p.status != "done" && p.status != "error" && p.status != "cancelled") return ""
    val from = listOfNotNull(p.finishedAt, p.updatedAt, p.createdAt).firstNotNullOfOrNull { dev.outis.app.core.ui.RelTime.millis(it) } ?: return ""
    val left = from + afterDays * 86_400_000L - nowMs
    if (left <= 0) return "Tidy due"
    val days = Math.ceil(left / 86_400_000.0).toInt()
    return if (days <= 1) "Tidies within a day" else "Tidies in ${days}d"
}

@Composable
internal fun TopicsTab(ctx: FeatureContext, rapi: ResearchApi, snackbar: SnackbarHostState, onOpen: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    val runs = remember { dev.outis.app.feature.memory.HousekeepingApi(ctx.container.api) }
    var search by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf("all") }
    var items by remember { mutableStateOf<List<ResearchProject>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var sheetFor by remember { mutableStateOf<ResearchProject?>(null) }
    var confirmDelete by remember { mutableStateOf<ResearchProject?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var tidying by remember { mutableStateOf(false) }
    var tidyRun by remember { mutableStateOf<dev.outis.app.feature.memory.HousekeepingRun?>(null) }

    LaunchedEffect(search, filter, reload) {
        if (search.isNotEmpty()) delay(300)
        loading = true
        try {
            val list = rapi.projects(search, archived = filter == "archived", pinned = filter == "pinned", status = filter.takeIf { it == "awaiting_answers" || it == "done" }).projects
            items = (if (filter == "live") list.filter { it.live } else list)
                .sortedWith(compareByDescending<ResearchProject> { it.pinned }.thenByDescending { it.updatedAt.orEmpty() })
            error = null
        } catch (e: Exception) {
            error = e.userText()
        } finally {
            loading = false
        }
    }
    fun act(fail: String, block: suspend () -> Unit) = scope.runAction(snackbar, failPrefix = fail) { block(); reload++ }
    fun tidy() {
        tidying = true
        scope.launch {
            try {
                val (name, run) = runs.run("research_tidy")
                when {
                    run == null -> snackbar.showSnackbar("$name: still running; see Automations > Activity.")
                    run.nothingChanged -> snackbar.showSnackbar("${run.automationName.ifBlank { name }}: ${if (run.status == "skipped" && !run.result.isNullOrBlank()) run.result else "nothing to change."}")
                    else -> tidyRun = run
                }
                reload++
            } catch (e: Exception) { snackbar.showSnackbar("Tidy failed: ${e.userText()}") }
            tidying = false
        }
    }

    RefreshList(
        loading = loading, error = error, isEmpty = items.isEmpty(),
        emptyText = if (search.isNotBlank()) "No research matches." else "No research yet. Start one from the New tab.",
        onRefresh = { reload++ },
        header = {
            item {
                Row(Modifier.padding(horizontal = Space.gutter).padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                    SearchField(search, { search = it }, Modifier.weight(1f), placeholder = "Search research...")
                    GhostButton("Tidy now", onClick = ::tidy, loading = tidying, enabled = !tidying, small = true)
                }
                PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.sm)) { TOPIC_FILTERS.forEach { (k, l) -> Pill(l, selected = filter == k, onClick = { filter = k }) } }
            }
            item { SectionHeader(TOPIC_FILTERS.first { it.first == filter }.second.let { if (filter == "all") "Topics" else it }, count = items.size.takeIf { it > 0 }) }
        },
    ) {
        cardItems(items, key = { it.id }) { p ->
            ListRow(
                title = p.displayTitle,
                subtitle = listOfNotNull(
                    projectStatusLabel(p),
                    (FORMAT_LABELS[p.format] ?: p.format).takeIf { it.isNotBlank() },
                    p.createdAt?.let(::shortIso),
                    tidyCountdown(p).takeIf { it.isNotBlank() },
                ).joinToString(" · "),
                icon = if (p.pinned) ResearchIcons.Pin else ResearchIcons.Research,
                iconTint = if (p.status == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.accent,
                trailing = { GhostButton(if (p.pinned) "Saved" else "Save this", small = true, onClick = { act("Not saved") { rapi.setPinned(p.id, !p.pinned) } }) },
                onClick = { onOpen(p.id) },
                onLongClick = { sheetFor = p },
            )
        }
    }
    sheetFor?.let { p ->
        ActionSheet(p.displayTitle, listOf(
            SheetAction("Open") { onOpen(p.id) },
            SheetAction(if (p.pinned) "Unsave" else "Save this") { act("Not saved") { rapi.setPinned(p.id, !p.pinned) } },
            SheetAction(if (p.archived) "Unarchive" else "Archive") { act("Not changed") { rapi.setArchived(p.id, !p.archived) } },
            SheetAction("Move to Trash", danger = true) { confirmDelete = p },
        ), onDismiss = { sheetFor = null })
    }
    confirmDelete?.let { p ->
        DeleteTopicDialog(p, onDismiss = { confirmDelete = null }) {
            confirmDelete = null
            act("Not deleted") { rapi.deleteProject(p.id) }
        }
    }
    tidyRun?.let { run ->
        dev.outis.app.feature.memory.RunResultSheet(run, onDismiss = { tidyRun = null },
            onUndoRun = { scope.launch { attempt { runs.undo(run.id) }.getOrNull()?.let { tidyRun = it }; reload++ } },
            onUndoStep = { step -> scope.launch { attempt { runs.undoStep(run.id, step) }.getOrNull()?.let { tidyRun = it }; reload++ } })
    }
}

/** The web confirms a topic delete (projectHub.js:240-244, 652-660): rows are deleted, documents go to the Trash. */
@Composable
internal fun DeleteTopicDialog(p: ResearchProject, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = "Move research to Trash",
        text = { Text("Delete \"${p.displayTitle}\" and its documents? Documents go to the Trash.") },
        confirmButton = { DangerButton("Move to Trash", onClick = onConfirm, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** Status words of a topic: app spec `research.status_labels` / `phase_labels` (the web's projectApi.js tables). */
internal fun projectStatusLabel(p: ResearchProject, spec: dev.outis.app.core.network.AppSpec = dev.outis.app.core.network.AppSpecs.current): String {
    val word = spec.researchStatus[p.status] ?: p.status
    val phase = p.phase?.takeIf { p.status == "running" && it.isNotBlank() }?.let { spec.researchPhases[it] ?: it }
    return if (phase != null) "$word ($phase)" else word
}

internal fun shortIso(iso: String): String =
    dev.outis.app.core.ui.RelTime.parse(iso)?.let { DateText.date(it.atZone(ZoneId.systemDefault())) } ?: iso.take(10)

internal fun shortEpoch(seconds: Double): String? =
    if (seconds <= 0) null
    else DateText.dateTime(Instant.ofEpochMilli((seconds * 1000).toLong()))

// ── Runs ────────────────────────────────────────────────────────

private val RUN_SORTS = listOf("recent" to "Recent", "oldest" to "Oldest", "most-messages" to "Most sources", "alpha" to "A-Z")

/**
 * "Hide from list" (panel.js:1428, jobs.js `_markDismissed`): the web keeps dismissed finished runs in
 * localStorage so they do not come back from the library; the app keeps them on the device the same way.
 */
internal object HiddenRuns {
    private const val PREFS = "outis_research"
    private const val KEY = "dismissed_runs"
    private fun sp(ctx: Context) = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    fun all(ctx: Context): Set<String> = sp(ctx).getStringSet(KEY, emptySet()).orEmpty()
    fun hide(ctx: Context, id: String) { sp(ctx).edit().putStringSet(KEY, all(ctx) + id).apply() }
    fun unhide(ctx: Context, id: String) { sp(ctx).edit().putStringSet(KEY, all(ctx) - id).apply() }
}

/** Copies a run's report as the web's "Copy report" does (panel.js:1449-1456, 1852-1870). */
internal suspend fun copyReport(context: Context, rapi: ResearchApi, id: String): Boolean {
    val d = rapi.detail(id)
    val text = d.result?.takeIf { it.isNotBlank() } ?: return false
    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    cm.setPrimaryClip(ClipData.newPlainText("Research report", copyReportText(d.query, text, d.rawFindings, d.sources)))
    return true
}

@Composable
internal fun RunsTab(ctx: FeatureContext, rapi: ResearchApi, snackbar: SnackbarHostState, onOpen: (ResearchRoute) -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var search by rememberSaveable { mutableStateOf("") }
    var sort by rememberSaveable { mutableStateOf("recent") }
    var active by remember { mutableStateOf<List<ActiveResearch>>(emptyList()) }
    var done by remember { mutableStateOf<List<ResearchItem>>(emptyList()) }
    var failed by remember { mutableStateOf<List<ResearchItem>>(emptyList()) }
    var hidden by remember { mutableStateOf(HiddenRuns.all(context)) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var sheetFor by remember { mutableStateOf<ResearchItem?>(null) }
    var selecting by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<Set<String>>(emptySet()) }

    LaunchedEffect(search, sort, reload) {
        if (search.isNotEmpty()) delay(300)
        loading = true
        try {
            active = rapi.active()
            val all = rapi.library(search, sort).research
            done = all.filter { it.hasReport }
            failed = all.filter { it.status == "error" || it.status == "failed" }
            error = null
        } catch (e: Exception) {
            error = e.userText()
        } finally {
            loading = false
        }
    }

    fun deleteRun(item: ResearchItem) = scope.launch {
        try {
            rapi.delete(item.id)
            hidden = hidden + item.id
            if (snackbar.trashUndo("Research moved to Trash", "research")) {
                rapi.restore(item.id)
                hidden = hidden - item.id
                reload++
            }
        } catch (e: Exception) {
            snackbar.showSnackbar("Not deleted: ${e.userText()}")
        }
    }
    /** Bulk delete (panel.js `_deleteHistoryJobs`): reports to the Trash, one Undo, no confirm. */
    fun deleteMany(ids: Set<String>) = scope.launch {
        val trashed = ids.filter { id -> attempt { rapi.delete(id) }.isSuccess }
        selecting = false; selected = emptySet()
        val failed = ids.size - trashed.size
        if (failed > 0) snackbar.showSnackbar("$failed research ${if (failed == 1) "report" else "reports"} could not be deleted.")
        if (trashed.isEmpty()) return@launch
        hidden = hidden + trashed
        val n = trashed.size
        if (snackbar.trashUndo("$n research ${if (n == 1) "report" else "reports"} moved to Trash", "research")) {
            trashed.forEach { attempt { rapi.restore(it) } }
            hidden = hidden - trashed.toSet()
            reload++
        }
    }
    fun hide(item: ResearchItem) {
        HiddenRuns.hide(context, item.id)
        hidden = hidden + item.id
    }
    fun chat(id: String) = scope.launch {
        try {
            rapi.spinoff(id)?.let { ctx.openChat(it) }
        } catch (e: Exception) {
            snackbar.showSnackbar("The follow-up chat could not be started: ${e.userText()}")
        }
    }
    fun copy(id: String) = scope.launch {
        val ok = attempt { copyReport(context, rapi, id) }.getOrDefault(false)
        snackbar.showSnackbar(if (ok) "Report copied" else "No report text to copy")
    }
    fun retry(item: ResearchItem) = scope.launch {
        try {
            val id = rapi.createProject(NewResearch(item.query))
            if (id != null) onOpen(ResearchRoute.Topic(id))
        } catch (e: Exception) { snackbar.showSnackbar("Research did not start: ${e.userText()}") }
    }

    val shown = done.filter { it.id !in hidden }
    val shownFailed = failed.filter { it.id !in hidden }
    RefreshList(
        loading = loading, error = error, isEmpty = shown.isEmpty() && active.isEmpty() && shownFailed.isEmpty(),
        emptyText = "No research yet.",
        onRefresh = { reload++ },
        header = {
            item {
                Column(Modifier.padding(horizontal = Space.gutter).padding(top = Space.sm)) {
                    SearchField(search, { search = it }, Modifier.fillMaxWidth(), placeholder = "Search runs")
                }
                PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.sm)) { RUN_SORTS.forEach { (v, l) -> Pill(l, selected = sort == v, onClick = { sort = v }) } }
                Row(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                    if (!selecting) { if (done.any { it.id !in hidden }) GhostButton("Select", onClick = { selecting = true }, small = true) }
                    else {
                        val inView = done.filter { it.id !in hidden }.map { it.id }.toSet()
                        GhostButton(if (selected.containsAll(inView) && inView.isNotEmpty()) "None" else "All in view", small = true,
                            onClick = { selected = if (selected.containsAll(inView)) emptySet() else inView })
                        DangerButton("Move to Trash (${selected.size})", onClick = { deleteMany(selected) }, enabled = selected.isNotEmpty(), small = true)
                        GhostButton("Cancel", onClick = { selecting = false; selected = emptySet() }, small = true)
                    }
                }
            }
        },
    ) {
        if (active.isNotEmpty()) {
            item { SectionHeader("Active", count = active.size) }
            cardItems(active, key = { "a-" + it.sessionId }) { a ->
                ActiveRunRow(rapi, a, onOpen = {
                    onOpen(if (a.projectId != null) ResearchRoute.Topic(a.projectId) else ResearchRoute.Run(a.sessionId))
                }, onCancel = {
                    scope.launch {
                        try {
                            if (a.projectId != null) rapi.cancelProject(a.projectId) else rapi.cancel(a.sessionId)
                            reload++
                        } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                    }
                }, onEnded = { reload++ })
            }
        }
        if (shownFailed.isNotEmpty()) {
            item { SectionHeader("Failed", count = shownFailed.size) }
            cardItems(shownFailed, key = { "f-" + it.id }) { r ->
                ListRow(
                    title = r.query.ifBlank { r.id },
                    subtitle = "Failed",
                    danger = true,
                    trailing = {
                        GhostButton("Retry", onClick = { retry(r) }, small = true)
                        GhostButton("Edit", onClick = { ResearchDraft.put(r.query); ResearchTabRequest.request(0) }, small = true)
                    },
                    onLongClick = { sheetFor = r },
                )
            }
        }
        item { SectionHeader("Research", count = shown.size.takeIf { it > 0 }) }
        cardItems(shown, key = { it.id }) { r ->
            if (selecting) {
                dev.outis.app.core.ui.components.CheckRow(
                    title = r.query.ifBlank { r.id },
                    checked = r.id in selected,
                    onCheckedChange = { on -> selected = if (on) selected + r.id else selected - r.id },
                    subtitle = listOfNotNull(shortEpoch(r.completedAt), "${r.sourceCount} sources").joinToString(" · "),
                )
                return@cardItems
            }
            ListRow(
                title = r.query.ifBlank { r.id },
                subtitle = listOfNotNull(
                    if (r.status == STOPPED) stoppedLabel(r.stoppedReason) else null,
                    shortEpoch(r.completedAt),
                    "${r.sourceCount} sources",
                    r.durationText.takeIf { it.isNotBlank() },
                ).joinToString(" · "),
                trailing = {
                    GhostButton("Visual", onClick = { onOpen(ResearchRoute.Report(r.id, r.query.take(60).replace("\n", " "))) }, small = true)
                    GhostButton("Chat", onClick = { chat(r.id) }, small = true)
                },
                onClick = { onOpen(ResearchRoute.Run(r.id)) },
                onLongClick = { sheetFor = r },
            )
        }
    }
    sheetFor?.let { r ->
        val ok = r.hasReport
        ActionSheet(r.query, if (ok) listOf(
            SheetAction("Open") { onOpen(ResearchRoute.Run(r.id)) },
            SheetAction("Visual report") { onOpen(ResearchRoute.Report(r.id, r.query.take(60).replace("\n", " "))) },
            SheetAction("Open in chat") { chat(r.id) },
            SheetAction("Copy report") { copy(r.id) },
            SheetAction("Hide from list") { hide(r) },
            SheetAction("Delete from disk", danger = true) { deleteRun(r) },
        ) else listOf(
            SheetAction("Retry") { retry(r) },
            SheetAction("Edit and retry") { ResearchDraft.put(r.query); ResearchTabRequest.request(0) },
            SheetAction("Hide from list") { hide(r) },
        ), onDismiss = { sheetFor = null })
    }
}

/** Asks the Research home to switch tab (Edit and retry goes to New). */
internal object ResearchTabRequest {
    var pending by mutableStateOf<Int?>(null)
        private set
    fun request(tab: Int) { pending = tab }
    fun consume(): Int? = pending.also { pending = null }
}

/** A running row with its own live stream (the web's _connectStream, jobs.js:394-428). */
@Composable
private fun ActiveRunRow(rapi: ResearchApi, a: ActiveResearch, onOpen: () -> Unit, onCancel: () -> Unit, onEnded: () -> Unit) {
    var progress by remember(a.sessionId) { mutableStateOf(a.progress?.let(ResearchProgress::fromJson)) }
    LiveProgress(rapi, a.sessionId, onUpdate = { progress = it }, onEnded = onEnded)
    Column {
        ListRow(
            title = a.query,
            subtitle = progress?.label() ?: "Starting...",
            trailing = { GhostButton("Cancel", onClick = onCancel, small = true) },
            onClick = onOpen,
        )
        LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = Space.md).padding(bottom = Space.sm))
    }
}

/**
 * Collects `GET /api/research/stream/{sid}` while on screen; [onEnded] once the run is over.
 * A dropped stream retries a few times (the web falls back to polling, jobs.js:430-449).
 */
@Composable
internal fun LiveProgress(rapi: ResearchApi, sessionId: String, onUpdate: (ResearchProgress) -> Unit, onEnded: () -> Unit) {
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(sessionId, lifecycle) {
        var done = false
        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.RESUMED) {
            var tries = 0
            while (!done && tries < 5) {
                var ended = false
                try {
                    rapi.progress(sessionId).collect { p ->
                        onUpdate(p)
                        if (p.ended) ended = true
                    }
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (_: Exception) {
                }
                if (ended) { done = true; onEnded(); break }
                tries++
                delay(3000)
            }
        }
    }
}
