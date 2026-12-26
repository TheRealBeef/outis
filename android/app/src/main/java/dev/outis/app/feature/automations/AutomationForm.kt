package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.EditDrafts
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** The lists the form loads once (web automations/api.js `_cached` meta lists). */
private data class FormMeta(
    val choices: List<DeliveryChoice> = emptyList(),
    val choicesLoaded: Boolean = false,
    /** MCP send tools (`targets` of output-targets, web util.js `toolDeliveryTargets`): (value, label). */
    val tools: List<Pair<String, String>> = emptyList(),
    val catalog: List<ToolFamily>? = null,
    val actions: List<ActionMeta>? = null,
    val events: List<TriggerEvent> = emptyList(),
    val personas: List<Pair<String, String>>? = null,
    val models: List<ModelChoice>? = null,
    val accounts: List<Pair<String, String>> = emptyList(),
    val automations: List<Automation> = emptyList(),
    val info: JsonObject? = null,
    val presets: JsonObject? = null,
    val specChoices: Map<String, List<Pair<String, String>>> = emptyMap(),
    val specDefaults: Map<String, String> = emptyMap(),
    val triage: String? = null,
    /** Saved task filters (id, name) for "Tasks as input"; null = not loaded. */
    val taskFilters: List<Pair<String, String>>? = null,
)

/** A test run in progress (web form.js:1822-1933). */
private data class TestRun(val automationId: String = "", val finished: Boolean = false, val text: String = "", val status: String? = null, val output: String = "", val error: String = "")

/**
 * The automation form (web static/js/automations/form.js): Draft with AI, Name, Category, Tags, Type (Prompt /
 * Research / Action with its options), Model, Persona, Trigger (schedule phrase with live preview and a
 * builder, event with filters, webhook), Delivery (email, document / wiki), Also save to, Also notify,
 * Needs you, What it can use (families, exact tools, outside tools, memories), change check, research report,
 * Advanced (retries, waits, follow-ups, Then run) and Test run. [seed] is a starter / Duplicate draft.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AutomationFormScreen(api: AutomationsApi, id: String?, seed: AutomationDraft?, nav: AutoNav, draft: DraftEdit? = null) {
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var meta by remember { mutableStateOf(FormMeta()) }
    var form by remember { mutableStateOf<FormState?>(null) }
    var initial by remember { mutableStateOf<FormState?>(null) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var key by remember { mutableIntStateOf(0) }
    var saveError by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var preview by remember { mutableStateOf<SchedulePreview?>(null) }
    var aiText by remember { mutableStateOf("") }
    var aiError by remember { mutableStateOf<String?>(null) }
    var aiBusy by remember { mutableStateOf(false) }
    var seeded by remember { mutableStateOf(seed != null) }
    var deliveryWarnings by remember { mutableStateOf<List<String>>(emptyList()) }
    var askPaused by remember { mutableStateOf<List<ToolFamily>?>(null) }
    // Back keeps unsaved edits here (never saved to the server on Back); reopening offers them again.
    val draftKey = "automation:" + (draft?.draftId?.let { "draft:$it" } ?: id ?: "new:${seed?.hashCode() ?: 0}")
    var restored by remember { mutableStateOf(false) }
    var test by remember { mutableStateOf<TestRun?>(null) }
    var alsoDeliver by remember { mutableStateOf(false) }
    var toolsFor by remember { mutableStateOf<ToolFamily?>(null) }
    var advancedOpen by remember { mutableStateOf(false) }
    var monitorOpen by remember { mutableStateOf(false) }
    var monitorResult by remember { mutableStateOf("") }
    var triage by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(key) {
        loadError = null
        try {
            val target = draft?.targetId ?: id
            val raw = target?.let { api.getRaw(it) }
            val info = attempt { api.formInfo() }.getOrNull()
            val zone = attempt { api.settings().js("automation_timezone") }.getOrNull()?.takeIf { it.isNotBlank() } ?: "UTC"
            val hops = info.jo("defaults").ji("max_hops")
            val seedJson = seed?.let(FormLogic::seedOf)
            val keepDefaults = info.jo("defaults")
            val f = FormLogic.withKeepRuns(when {
                draft != null && raw != null -> FormLogic.draftForm(raw, draft, zone, hops)
                draft != null -> FormLogic.initial(null, FormLogic.seedOfParse(draft.seed), zone, hops)
                else -> FormLogic.initial(raw, seedJson, zone, hops)
            }, keepDefaults)
            form = f
            initial = if (draft != null) FormLogic.withKeepRuns(FormLogic.initial(raw, null, zone, hops), keepDefaults) else f
            when (val r = EditDrafts.restore(draftKey, initial)) {
                is EditDrafts.Restore.Kept -> { form = r.edited; restored = true }
                EditDrafts.Restore.Stale -> launch { snackbar.showSnackbar("It changed elsewhere; your unsaved edits from last time were dropped") }
                EditDrafts.Restore.None -> {}
            }
            advancedOpen = f.retries.isNotEmpty() || f.hops.isNotEmpty() || f.alertAfter.isNotEmpty()
            monitorOpen = f.monitor.url.isNotBlank() || f.monitor.script.isNotBlank()
            meta = meta.copy(info = info)
        } catch (e: Exception) {
            loadError = e.userText()
            return@LaunchedEffect
        }
        launch {
            val t = attempt { api.outputTargets() }.getOrNull()
            meta = meta.copy(choices = t?.choices.orEmpty(), tools = FormLogic.toolDeliveryTargets(t?.targets.orEmpty()), choicesLoaded = true)
        }
        launch { meta = meta.copy(catalog = attempt { api.families() }.getOrNull()) }
        launch { meta = meta.copy(actions = attempt { api.actions() }.getOrNull()) }
        launch { meta = meta.copy(events = attempt { api.events() }.getOrDefault(emptyList())) }
        launch { meta = meta.copy(personas = attempt { api.personas() }.getOrNull()) }
        launch { meta = meta.copy(models = attempt { api.models() }.getOrNull()) }
        launch { meta = meta.copy(automations = attempt { api.list() }.getOrDefault(emptyList())) }
        launch { meta = meta.copy(accounts = attempt { api.emailAccounts() }.getOrDefault(emptyList())) }
        launch { meta = meta.copy(taskFilters = attempt { api.taskFilters() }.getOrNull()) }
        launch {
            val specs = attempt { api.settingsSpecs() }.getOrNull()
            val values = attempt { api.settings() }.getOrNull()
            val choices = FormLogic.SPEC_SETTING_KEYS.mapValues { (_, k) ->
                specs.jo(k).jos("choices").mapNotNull { c -> c.js("value")?.takeIf { it.isNotEmpty() }?.let { it to (c.js("label") ?: it) } }
            }
            val defaults = FormLogic.SPEC_SETTING_KEYS.mapValues { (_, k) -> values.js(k) ?: specs.jo(k).js("default").orEmpty() }
            triage = values.js("urgent_email_prompt")
            meta = meta.copy(presets = attempt { api.researchPresets() }.getOrNull(), specChoices = choices, specDefaults = defaults, triage = triage)
        }
    }
    val f = form
    LaunchedEffect(f?.scheduleText, f?.trigger) {
        val text = f?.scheduleText?.trim().orEmpty()
        if (f == null || f.trigger != "schedule" || text.isEmpty()) { preview = null; return@LaunchedEffect }
        delay(350)
        preview = attempt { api.preview(text) }.getOrNull()
    }
    LaunchedEffect(f?.prompt, f?.delivery, f?.type) {
        if (f == null || f.type != "llm") { deliveryWarnings = emptyList(); return@LaunchedEffect }
        delay(500)
        val kind = when (f.delivery) { "chat" -> f.currentTarget; "tool" -> f.toolPick.ifEmpty { f.currentTarget }; else -> f.delivery }
        attempt { api.familiesFor(f.prompt, kind) }.getOrNull()?.let { r ->
            deliveryWarnings = r.deliveryWarnings
            if (r.families.isNotEmpty()) meta = meta.copy(catalog = r.families)
        }
    }
    DisposableEffect(Unit) {
        onDispose {
            val t = test
            if (t != null && t.automationId.isNotEmpty()) nav.appScope.launch {
                if (!t.finished) attempt { api.stop(t.automationId) }
                attempt { api.deleteForever(t.automationId) }
            }
        }
    }
    val dirty = f != null && initial != null && f != initial
    fun leave() {
        val base = initial
        val edited = form
        if (dirty && base != null && edited != null) EditDrafts.put(draftKey, base, edited) else EditDrafts.clear(draftKey)
        nav.pop()
    }
    BackHandler(enabled = dirty && !saving) { leave() }

    fun update(block: (FormState) -> FormState) { form?.let { form = block(it) } }

    fun payload(skipDelivery: Boolean = false): JsonObject? {
        val s = form ?: return null
        return try {
            FormLogic.payload(
                s, meta.catalog, meta.actions,
                modelsLoaded = meta.models != null, personasLoaded = meta.personas != null,
                deliveryLoaded = meta.choicesLoaded, skipDelivery = skipDelivery,
            )
        } catch (e: FormError) { saveError = e.message; null }
    }

    fun doSave(createPaused: Boolean) {
        val s = form ?: return
        val body = payload() ?: return
        saving = true
        saveError = null
        scope.launch {
            try {
                val ex = s.existing
                val saved = if (ex == null) AutomationsJson.automation(api.createRaw(body)) else AutomationsJson.automation(api.updateRaw(ex.js("id")!!, body))
                if (createPaused) attempt { api.setEnabled(saved.id, false) }.onFailure { snackbar.showSnackbar("Created, but not paused: ${it.userText()}") }
                val rules = triage
                if (s.action == "email_assistant" && rules != null && rules != meta.triage) attempt { api.saveSetting("urgent_email_prompt", rules) }
                EditDrafts.clear(draftKey)
                if (draft != null) attempt { api.markDraftEdited(draft.draftId, saved.id, draft.sessionId) }
                    .onFailure { snackbar.showSnackbar("Saved; the proposal was not updated: ${it.userText()}") }
                if (ex == null) nav.replace(AutoScreen.Detail(saved.id)) else nav.pop()
            } catch (e: Exception) {
                saveError = e.userText()
            }
            saving = false
        }
    }

    fun save() {
        val s = form ?: return
        saveError = null
        if (payload() == null) return
        val missing = if (s.existing == null) FormLogic.needsSetup(s, meta.catalog) else emptyList()
        if (missing.isNotEmpty()) askPaused = missing else doSave(false)
    }

    fun startTest() {
        val s = form ?: return
        saveError = null
        val body = payload(skipDelivery = !alsoDeliver) ?: return
        test = TestRun(text = "Starting a test run…")
        scope.launch {
            val res = try { api.testRun(FormLogic.testBody(body, s.existing, alsoDeliver), alsoDeliver) } catch (e: Exception) {
                test = null; saveError = "Test run failed to start: ${e.userText()}"; return@launch
            }
            val tid = res.js("automation_id") ?: res.jo("automation").js("id").orEmpty()
            if (!res.jb("started")) {
                test = TestRun(tid, finished = true, text = "The test run could not start now (another run may be busy). Try again in a moment.")
                if (tid.isNotEmpty()) attempt { api.deleteForever(tid) }
                return@launch
            }
            test = TestRun(tid, text = "Test run in progress. Nothing is saved; the test is deleted when it ends.")
            val poll = dev.outis.app.core.platform.events.JobPoll(2000, dev.outis.app.core.platform.events.JobPoll.RUN_CAP_MS)
            while (test?.automationId == tid && test?.finished == false) {
                poll.pause()
                val run = attempt { api.runs(tid, 0, 1).runs.firstOrNull() }.getOrNull()
                if (run != null && !RunLogic.running(run)) {
                    test = TestRun(tid, finished = true, status = run.status, output = run.result.orEmpty(), error = run.error.orEmpty(),
                        text = "The test automation was deleted. " + if (s.existing != null) "Save to keep these settings." else "Create the automation to keep it.")
                    attempt { api.deleteForever(tid) }
                    break
                }
                if (poll.expired) {
                    test = TestRun(tid, finished = true, text = "The test run is still going after 15 minutes; it was stopped and deleted.")
                    attempt { api.stop(tid) }; attempt { api.deleteForever(tid) }
                    break
                }
            }
        }
    }

    Scaffold(
        topBar = {
            OutisTopBar(if (id == null) "New automation" else "Edit automation", onBack = { leave() }) {
                PrimaryButton(if (id == null) "Create" else "Save", onClick = ::save, enabled = f != null && !saving, loading = saving, small = true)
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        Column(
            Modifier.fillMaxSize().padding(pad).imePadding().verticalScroll(rememberScrollState()).padding(Space.gutter),
            verticalArrangement = Arrangement.spacedBy(Space.md),
        ) {
            when {
                loadError != null -> { ErrorState(loadError!!, onRetry = { key++ }); return@Column }
                f == null -> { LoadingState(); return@Column }
            }
            val s = f!!
            val ex = s.existing
            if (restored && dirty) Banner(
                "Your unsaved changes from last time are back. Nothing was saved yet.", tone = BannerTone.Info,
                actionLabel = "Discard them", onAction = { form = initial; restored = false; EditDrafts.clear(draftKey) },
            )
            if (ex == null && seed?.source != null) {
                val more = StarterLogic.extrasSummary(seed.extras)
                Banner("From ${seed.source}." + (more?.let { " Also sets: $it." } ?: ""), tone = BannerTone.Info)
            }
            if (ex == null && !seeded) {
                val noModel = meta.info.jo("model")?.let { !it.jb("configured") } == true
                OutisTextField(aiText, { aiText = it }, Modifier.fillMaxWidth(), placeholder = "Describe it — e.g. \"every weekday 7am summarize my unread email\"", singleLine = false, errorText = aiError)
                GhostButton(if (aiBusy) "Drafting…" else "Draft with AI", enabled = !aiBusy && !noModel, small = true, onClick = {
                    if (aiText.isBlank()) return@GhostButton
                    aiBusy = true; aiError = null
                    scope.launch {
                        try {
                            val data = api.parseDraft(aiText.trim())
                            val d = data.jo("draft")
                            if (!data.jb("success") || d == null) throw IllegalStateException(data.js("message") ?: "Could not draft an automation")
                            val next = FormLogic.initial(null, FormLogic.seedOfParse(d), s.zone, meta.info.jo("defaults").ji("max_hops"))
                            form = next
                            seeded = true
                        } catch (e: Exception) { aiError = e.userText() }
                        aiBusy = false
                    }
                })
                if (noModel) Help("Needs a model: set one in Settings › Roles")
            }
            OutisTextField(s.name, { v -> update { it.copy(name = v) } }, Modifier.fillMaxWidth(), label = "Name",
                placeholder = if (ex == null) "Generated from the prompt if blank" else null)
            val catOptions = buildList {
                if (ex == null && s.source.js("category") == null) add("" to "Default (Custom; actions: their own)")
                AutomationLogic.CATEGORIES.forEach { add(it to it) }
            }
            ChoiceField("Category", catOptions, s.category, { v -> update { it.copy(category = v) } }, Modifier.fillMaxWidth(),
                enabled = !ex.jb("is_builtin"), help = if (ex.jb("is_builtin")) "Built-in automations keep their category" else null)
            OutisTextField(s.tagsText, { v -> update { it.copy(tagsText = v) } }, Modifier.fillMaxWidth(), label = "Tags (comma-separated)", placeholder = "e.g. work, weekly")

            FieldLabel("Type")
            SegmentedTabs(FormLogic.TYPES.map { TabItem(it.second) }, FormLogic.TYPES.indexOfFirst { it.first == s.type }.coerceAtLeast(0), { i ->
                update { it.copy(type = FormLogic.TYPES[i].first) }
            })
            TypeOptions(s, meta, triage, { triage = it }, ::update)

            FieldLabel("Trigger")
            SegmentedTabs(FormLogic.TRIGGERS.map { TabItem(it.second) }, FormLogic.TRIGGERS.indexOfFirst { it.first == s.trigger }.coerceAtLeast(0), { i ->
                update { it.copy(trigger = FormLogic.TRIGGERS[i].first) }
            })
            when (s.trigger) {
                "schedule" -> ScheduleFields(s, preview, ::update)
                "event" -> EventFields(s, meta.events, ::update)
                "webhook" -> {
                    Help(
                        (if (!ex.js("webhook_token").isNullOrBlank()) "The webhook URL (with a curl example) is on the automation page."
                        else "A secret webhook URL is created when you save; POST to it to run the automation.") + " " + FormLogic.WEBHOOK_DATA_NOTE,
                    )
                    WindowFields(s, ::update)
                    RunModeFields(s, ::update)
                }
            }

            DeliveryFields(s, meta, ::update)
            OutisCard(contentPadding = PaddingValues(0.dp)) {
                if (FormLogic.notifiesOnFinish(s.type) && s.delivery != "notification") {
                    SwitchRow("Also notify me", s.notify, { v -> update { it.copy(notify = v) } }, subtitle = "A phone notification when a run finishes.", divider = true)
                }
                SwitchRow(
                    "List results in Needs you", s.needsYou, { v -> update { it.copy(needsYou = v) } },
                    subtitle = "Each finished run shows as New under Automations > Activity until you open it.",
                )
            }

            if (s.type == "llm") {
                FamiliesFields(s, meta.catalog, deliveryWarnings, onTools = { toolsFor = it }, update = ::update)
                ChoiceField(
                    "Tasks as input",
                    taskFilterChoices(meta.taskFilters.orEmpty(), meta.taskFilters != null, s.taskFilter, s.taskFilterName),
                    s.taskFilter, { v -> update { it.copy(taskFilter = v) } }, Modifier.fillMaxWidth(),
                )
                Help("Each run gets the current tasks of this saved filter (Tasks › Filters), with their ids.")
                CollapsibleSectionHeader("Only run when something changes", expanded = monitorOpen, onToggle = { monitorOpen = !monitorOpen }, gutter = 0.dp)
                if (monitorOpen) MonitorFields(s, monitorResult, onCheck = {
                    val m = FormLogic.monitorPayload(s.monitor)
                    if (m == null) { monitorResult = if (s.monitor.kind == "script") "Write a script first." else "Enter a URL first."; return@MonitorFields }
                    monitorResult = "Checking…"
                    scope.launch {
                        monitorResult = try {
                            val res = api.monitorTest(m, ex.js("id"))
                            if (!res.jb("ok")) res.js("error") ?: "The check failed."
                            else {
                                val note = when (res.js("changed")) { "true" -> "Changed since the last run.\n"; "false" -> "Same as the last run.\n"; else -> "" }
                                "${note}Value (${res.ji("length") ?: 0} characters${if (res.jb("truncated")) ", first 2000 shown" else ""}):\n${res.js("value")?.ifEmpty { null } ?: "(empty)"}"
                            }
                        } catch (e: Exception) { e.userText() }
                    }
                }, onApprove = { hash ->
                    val tid = ex.js("id") ?: return@MonitorFields
                    scope.launch {
                        try {
                            val res = api.approveScript(tid, hash)
                            res.jo("automation")?.let { t -> update { it.copy(existing = t) } }
                        } catch (e: Exception) { monitorResult = e.userText() }
                    }
                }, update = ::update)
            }
            if (s.type == "research") SpecFields(s, meta, ::update)

            CollapsibleSectionHeader("Advanced", expanded = advancedOpen, onToggle = { advancedOpen = !advancedOpen }, gutter = 0.dp)
            if (advancedOpen) {
                val d = meta.info.jo("defaults")
                val num = KeyboardOptions(keyboardType = KeyboardType.Number)
                OutisTextField(s.retries, { v -> update { it.copy(retries = v) } }, Modifier.fillMaxWidth(), label = "Retries on failure", placeholder = "default (${d.ji("max_retries") ?: 2})", keyboardOptions = num)
                OutisTextField(s.delays, { v -> update { it.copy(delays = v) } }, Modifier.fillMaxWidth(), label = "Wait between retries (min)",
                    placeholder = "default (${(d.js("retry_delays") ?: "5, 15").replace(Regex(",\\s*"), ", ").trim('[', ']')})")
                OutisTextField(s.alertAfter, { v -> update { it.copy(alertAfter = v) } }, Modifier.fillMaxWidth(), label = "Alert after failed runs in a row",
                    placeholder = "default (${ex.jo("alerts").ji("default")?.toString() ?: "by kind"})", keyboardOptions = num)
                OutisTextField(s.hops, { v -> update { it.copy(hops = v) } }, Modifier.fillMaxWidth(), label = "Max follow-up runs it can schedule itself", placeholder = "default (${d.ji("max_hops") ?: 10})", keyboardOptions = num)
                ChoiceField(
                    "Then run",
                    listOf("" to "Nothing") + meta.automations.filter { it.id != ex.js("id") }.map { it.id to (it.name ?: "Automation") },
                    s.thenAutomation, { v -> update { it.copy(thenAutomation = v) } }, Modifier.fillMaxWidth(),
                )
                Help(
                    "Empty fields use the default. Failure alerts wait for that many failed runs in a row (a retried attempt is one run); frequent sync and check jobs wait for a few, the rest tell you at once. A follow-up run is one the automation schedules for itself with notes (to continue later); the limit stops runaway chains." +
                        if (meta.info?.get("retries_enabled")?.let { (it as? JsonPrimitive)?.content } == "false") " Retries are switched off in Settings › Automations." else "",
                )
            }

            FormLogic.needsSetup(s, meta.catalog).takeIf { it.isNotEmpty() }?.let { needs ->
                Banner(
                    "Needs ${needs.joinToString(", ") { it.label }}: ${(needs[0].reason ?: "not connected").trimEnd('.')}. Runs fail until it is set up.",
                    tone = BannerTone.Warn,
                    actionLabel = "Set it up",
                    onAction = { nav.openFeature("settings", if (needs[0].id.startsWith("email")) "email" else if (needs[0].group == "builtin") "tools" else "integrations") },
                )
            }
            saveError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            test?.let { t -> TestPanel(t, onStop = {
                scope.launch { attempt { api.stop(t.automationId) }; attempt { api.deleteForever(t.automationId) } }
                test = TestRun(t.automationId, finished = true, text = "Test run stopped.")
            }) }
            SwitchRow("Also deliver", alsoDeliver, { alsoDeliver = it },
                subtitle = "Off: the test result shows here only. On: it is also sent to the automation's delivery (notification / app / email).")
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Test run", enabled = !saving && test?.finished != false, small = true, onClick = ::startTest)
                PrimaryButton(if (id == null) "Create" else "Save", enabled = !saving, loading = saving, small = true, onClick = ::save)
            }
        }
    }
    toolsFor?.let { fam ->
        val s = form
        if (s != null) OutisSheet(onDismiss = { toolsFor = null }, title = "${fam.label} tools", closeButton = true) {
            val on = fam.id in s.families
            if (!on) Help("Tick ${fam.label} first to pick single tools.")
            fam.allTools.forEachIndexed { i, t ->
                CheckRow(
                    t.label ?: AutomationLogic.toolLabel(t.name),
                    checked = on && FormLogic.toolOn(s, t.name),
                    onCheckedChange = { v -> update { FormLogic.setTool(it, meta.catalog.orEmpty(), t.name, v) } },
                    subtitle = if (t.readOnly) "reads only" else null,
                    enabled = on,
                    divider = i < fam.allTools.lastIndex,
                )
            }
        }
    }
    askPaused?.let { missing ->
        val names = missing.joinToString(", ") { it.label }
        val why = (missing[0].reason ?: "Not connected").trimEnd('.')
        OutisDialog(
            onDismiss = { askPaused = null },
            title = "Not connected",
            text = { Text("It needs $names: ${why.replaceFirstChar { it.lowercase() }}. Its runs fail until that is set up. Create it paused and resume it once the service works?", style = MaterialTheme.typography.bodyMedium) },
            confirmButton = { PrimaryButton("Create paused", small = true, onClick = { askPaused = null; doSave(true) }) },
            dismissButton = {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    GhostButton("Keep editing", small = true, onClick = { askPaused = null })
                    GhostButton("Create active", small = true, onClick = { askPaused = null; doSave(false) })
                }
            },
        )
    }
}

@Composable
private fun FieldLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
}

@Composable
private fun Help(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** Prompt / research question, model, persona; or the action with its options (web form.js:228 `_renderTypeOpts`, 280 `_renderActionExtra`). */
@Composable
private fun TypeOptions(s: FormState, meta: FormMeta, triage: String?, onTriage: (String) -> Unit, update: ((FormState) -> FormState) -> Unit) {
    val info = meta.info.jo("model")
    val defaultLabel = info.js("name")?.takeIf { it.isNotBlank() }?.let { "Default (${it.substringAfterLast('/')})" }
        ?: if (info != null && !info.jb("configured")) "Default (none set up)" else "Default (Automations & jobs model)"
    val noModel = info != null && !info.jb("configured")
    @Composable
    fun ModelField() {
        val models = meta.models.orEmpty()
        val options = listOf("" to defaultLabel) + models.map { it.key to "${it.label} · ${it.group}" } +
            (if (s.modelKey.isNotEmpty() && models.none { it.key == s.modelKey }) listOf(s.modelKey to "${s.modelKey.substringAfter("::")} (endpoint not listed)") else emptyList())
        ChoiceField("Model", options, s.modelKey, { v -> update { it.copy(modelKey = v) } }, Modifier.fillMaxWidth())
        if (noModel && s.modelKey.isEmpty()) Banner("No model is set up for automations, so runs would fail. Pick one here or set the Automations & jobs role in Settings › Roles.", tone = BannerTone.Warn)
    }
    if (s.type == "llm" || s.type == "research") {
        OutisTextField(
            s.prompt, { v -> update { it.copy(prompt = v) } }, Modifier.fillMaxWidth(),
            label = if (s.type == "research") "Research question" else "Prompt",
            placeholder = if (s.type == "research") "What should be researched?" else "What should the AI do?",
            singleLine = false, minLines = 4,
        )
        ModelField()
        if (s.type == "llm") {
            val list = meta.personas.orEmpty()
            val options = listOf("" to "None") + list + (if (s.persona.isNotEmpty() && list.none { it.first == s.persona }) listOf(s.persona to s.persona) else emptyList())
            ChoiceField("Persona", options, s.persona, { v -> update { it.copy(persona = v) } }, Modifier.fillMaxWidth())
        }
        return
    }
    val actions = meta.actions
    if (actions == null) { Help("Loading…"); return }
    val options = actions.map { it.name to FormLogic.actionLabel(it.name) } +
        (if (s.action.isNotEmpty() && actions.none { it.name == s.action }) listOf(s.action to FormLogic.actionLabel(s.action)) else emptyList())
    val am = actions.firstOrNull { it.name == s.action }
    ChoiceField("Action", options, s.action, { v -> update { it.copy(action = v, options = null) } }, Modifier.fillMaxWidth(),
        placeholder = if (actions.isEmpty()) "No actions available" else "Pick an action", help = am?.description)
    if (s.action == "notify") {
        OutisTextField(s.reminder, { v -> update { it.copy(reminder = v) } }, Modifier.fillMaxWidth(), label = "Reminder text", placeholder = "Remind me to call the dentist", singleLine = false, minLines = 2)
        Help("Sent as written to the delivery below. No AI model is used.")
    }
    if (am?.usesModel == true) ModelField()
    if (s.action in FormLogic.COMMAND_ACTIONS) {
        OutisTextField(s.command, { v -> update { it.copy(command = v) } }, Modifier.fillMaxWidth(), label = if (s.action == "ssh_command") "Command" else "Script",
            singleLine = false, minLines = 3, textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace))
    }
    if (am != null && am.options.isNotEmpty()) {
        SectionHeader("Options", gutter = 0.dp)
        val on = s.options ?: am.defaultOptions.toSet()
        OutisCard(contentPadding = PaddingValues(0.dp)) {
            am.options.forEachIndexed { i, (k, label, help) ->
                CheckRow(label, k in on, { v -> update { it.copy(options = if (v) on + k else on - k) } }, subtitle = help.ifBlank { null }, divider = i < am.options.lastIndex)
            }
        }
    }
    if (s.action in FormLogic.EMAIL_ACCOUNT_ACTIONS) {
        val opts = listOf("" to "All accounts") + meta.accounts +
            (if (s.actionAccount.isNotEmpty() && meta.accounts.none { it.first == s.actionAccount }) listOf(s.actionAccount to "${s.actionAccount.take(8)} (not listed)") else emptyList())
        ChoiceField("Email account", opts, s.actionAccount, { v -> update { it.copy(actionAccount = v) } }, Modifier.fillMaxWidth())
    }
    if (s.action == "email_assistant" && triage != null) {
        OutisTextField(triage, onTriage, Modifier.fillMaxWidth(), label = "Email triage rules (shared setting)",
            placeholder = "What counts as urgent? e.g. deadlines, blockers, people waiting.", singleLine = false, minLines = 3)
    }
}

/** The schedule phrase, its preview and the builder (web form.js:964 `_renderBuilder`, 1040 `_runPreview`). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ScheduleFields(s: FormState, preview: SchedulePreview?, update: ((FormState) -> FormState) -> Unit) {
    fun setText(t: String) = update { it.copy(scheduleText = t, scheduleDirty = true) }
    OutisTextField(
        s.scheduleText, { setText(it) }, Modifier.fillMaxWidth(),
        label = "When (times in ${s.zone}, 24-hour clock)",
        placeholder = "every weekday 07:00 · in 2h · tomorrow 9 · cron: 0 7 * * 1-5",
        supportingText = when {
            s.scheduleText.isBlank() -> "Type a schedule or use the builder below."
            preview == null || !preview.ok -> null
            else -> (preview.description ?: "").removeSuffix(" (${s.zone})") +
                (if (preview.nextRuns.isEmpty()) "\nNo upcoming runs." else "\n" + preview.nextRuns.joinToString("\n") { AutomationLogic.localTime(it) })
        },
        errorText = if (s.scheduleText.isNotBlank() && preview != null && !preview.ok) preview.error ?: "Not understood" else null,
    )
    val b = ScheduleText.fromText(s.scheduleText)
    val repeat = b?.repeat ?: Repeat.TYPED
    val cur = b ?: Builder()
    ChoiceField(
        "Repeat",
        Repeat.entries.filter { it != Repeat.TYPED || repeat == Repeat.TYPED }.map { it.name to it.label },
        repeat.name,
        { v ->
            val r = Repeat.valueOf(v)
            if (r != Repeat.TYPED) setText(ScheduleText.toText(ScheduleText.seedFor(r, s.scheduleText, s.zone)))
        },
        Modifier.fillMaxWidth(),
    )
    fun set(nb: Builder) = ScheduleText.toText(nb).takeIf { it.isNotEmpty() }?.let { setText(it) }
    val num = KeyboardOptions(keyboardType = KeyboardType.Number)
    when (repeat) {
        Repeat.ONCE -> OutisTextField(cur.date, { set(cur.copy(date = it.trim())) }, Modifier.fillMaxWidth(), label = "Date", placeholder = "yyyy-mm-dd")
        Repeat.INTERVAL -> {
            OutisTextField(cur.every.toString(), { v -> v.toIntOrNull()?.coerceIn(1, 720)?.let { set(cur.copy(every = it)) } }, Modifier.fillMaxWidth(), label = "Every", keyboardOptions = num)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                Pill("minutes", selected = !cur.unitHours, onClick = { set(cur.copy(unitHours = false)) })
                Pill("hours", selected = cur.unitHours, onClick = { set(cur.copy(unitHours = true)) })
            }
        }
        Repeat.MONTHLY -> OutisTextField(cur.dom.toString(), { v -> v.toIntOrNull()?.coerceIn(1, 31)?.let { set(cur.copy(dom = it)) } }, Modifier.fillMaxWidth(), label = "Day", keyboardOptions = num)
        Repeat.CRON -> OutisTextField(cur.cron, { set(cur.copy(cron = it)) }, Modifier.fillMaxWidth(), label = "Cron", placeholder = "min hour day month weekday")
        Repeat.WEEKLY -> FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            ScheduleText.DAY_LABELS.forEachIndexed { i, d ->
                Pill(d, selected = i in cur.days, onClick = {
                    val days = if (i in cur.days) cur.days - i else cur.days + i
                    if (days.isNotEmpty()) set(cur.copy(days = days))
                })
            }
        }
        else -> Unit
    }
    if (repeat in setOf(Repeat.ONCE, Repeat.DAILY, Repeat.WEEKDAYS, Repeat.WEEKLY, Repeat.MONTHLY)) {
        var timeText by remember(s.scheduleText) { mutableStateOf(cur.time) }
        OutisTextField(timeText, { v ->
            timeText = v
            ScheduleText.normClock(v).takeIf { it.isNotEmpty() }?.let { set(cur.copy(time = it)) }
        }, Modifier.fillMaxWidth(), label = "At (24h)", placeholder = "HH:MM",
            errorText = if (timeText.isNotBlank() && ScheduleText.normClock(timeText).isEmpty()) "HH:MM" else null)
    }
}

/** Event, "Run after every", calendar offset, conditions, time window and what a run gets (web form.js `_renderTrigger`). */
@Composable
private fun EventFields(s: FormState, events: List<TriggerEvent>, update: ((FormState) -> FormState) -> Unit) {
    val options = events.map { it.name to FormLogic.eventLabel(it.name) } +
        (if (s.event.isNotEmpty() && events.none { it.name == s.event }) listOf(s.event to FormLogic.eventLabel(s.event)) else emptyList())
    val meta = events.firstOrNull { it.name == s.event }
    ChoiceField("Event", options, s.event, { v ->
        update { st ->
            val fresh = v != st.event
            st.copy(event = v, conditions = if (fresh) emptyList() else st.conditions,
                triggerCount = if (st.countTouched) st.triggerCount else if (FormLogic.oneEach(v)) "1" else "5").let {
                if (!fresh) it else when (v) {
                    "entity_date" -> it.copy(offsetMinutes = "30", offsetUnit = "d", offsetBefore = true)
                    "note_follow_up" -> it.copy(offsetMinutes = "0", offsetUnit = "d", offsetBefore = false)
                    else -> it.copy(offsetMinutes = "30", offsetUnit = "m", offsetBefore = true)
                }
            }
        }
    }, Modifier.fillMaxWidth(), placeholder = if (events.isEmpty()) "Loading…" else "Pick an event", help = meta?.description)
    OutisTextField(s.triggerCount, { v -> update { it.copy(triggerCount = v.filter(Char::isDigit).take(4), countTouched = true) } }, Modifier.fillMaxWidth(),
        label = "Run after every", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
    CalendarOffsetFields(s, update)
    ExpectFields(s, events, update)
    FolderFields(s, update)
    val condFields = if (s.event == TriggerLogic.EXPECT_EVENT) events.firstOrNull { it.name == s.expectWatch }?.fields.orEmpty() else meta?.fields.orEmpty()
    ConditionFields(s, condFields, update)
    WindowFields(s, update)
    RunModeFields(s, update)
    if (s.event.isNotEmpty()) FormLogic.eventDataNote(s.event, s.type).takeIf { it.isNotEmpty() }?.let { Help(it) }
}

/** Delivery choices with their fields and "Also save to" (web form.js:1086 `_fillOutputs`, 1156, 1303). */
@Composable
private fun DeliveryFields(s: FormState, meta: FormMeta, update: ((FormState) -> FormState) -> Unit) {
    SectionHeader("Delivery", gutter = 0.dp)
    if (!meta.choicesLoaded) { Help("Loading…"); return }
    val builtin = s.existing.jb("is_builtin")
    data class Opt(val value: String, val label: String, val available: Boolean, val why: String?)
    val opts = buildList {
        if (s.delivery == "chat") add(Opt("chat", "Chat \"${s.existing.js("output_chat_name") ?: "the chat it was set up from"}\"", true, null))
        meta.choices.forEach { c ->
            if (builtin && c.value == "session") return@forEach
            val v = if (builtin && c.value == "inbox") "none" else c.value
            val l = if (builtin && c.value == "inbox") "Keep in Automations (run history)" else c.label ?: c.value
            add(Opt(v, l, c.available, if (c.available) null else c.reason ?: "Not available"))
        }
        if (s.delivery == "none" && !builtin) add(Opt("none", "Nowhere (run history only)", true, null))
        if (meta.tools.isNotEmpty() || s.delivery == "tool") add(Opt("tool", "Send the result with an MCP tool", true, null))
    }
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        opts.forEachIndexed { i, o ->
            RadioRow(o.label, selected = s.delivery == o.value, onClick = { update { it.copy(delivery = o.value) } }, subtitle = o.why,
                enabled = o.available || s.delivery == o.value, divider = i < opts.lastIndex)
        }
    }
    FormLogic.OUTPUT_HELP[s.delivery]?.let { Help(it) }
    when (s.delivery) {
        "email" -> {
            val accOpts = listOf("" to "Default sending account") + meta.accounts +
                (if (s.emailAccount.isNotEmpty() && meta.accounts.none { it.first == s.emailAccount }) listOf(s.emailAccount to "${s.emailAccount.take(8)} (not listed)") else emptyList())
            ChoiceField("From", accOpts, s.emailAccount, { v -> update { it.copy(emailAccount = v) } }, Modifier.fillMaxWidth())
            OutisTextField(s.emailTo, { v -> update { it.copy(emailTo = v) } }, Modifier.fillMaxWidth(), label = "To", placeholder = "the sending account itself",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email))
        }
        "doc" -> DocFields(s.docMode, s.docRef, { m -> update { it.copy(docMode = m) } }, { r -> update { it.copy(docRef = r) } })
        "tool" -> {
            val cur = s.toolPick
            val opts = meta.tools + (if (cur.isNotEmpty() && meta.tools.none { it.first == cur }) listOf(cur to "${FormLogic.toolLabel(cur)} (not available now)") else emptyList())
            ChoiceField("Delivery tool", opts, cur, { v -> update { it.copy(toolPick = v) } }, Modifier.fillMaxWidth(), placeholder = "Pick a tool",
                help = "The result is sent with the chosen tool; also kept in the run history.")
        }
    }
    if (s.delivery != "doc") {
        OutisCard(contentPadding = PaddingValues(0.dp)) {
            SwitchRow("Also save to a document or the wiki", s.saveToOn, { v -> update { it.copy(saveToOn = v) } },
                subtitle = "Each answer is also kept in a Library document or a wiki page.")
        }
        if (s.saveToOn) DocFields(s.saveMode, s.saveRef, { m -> update { it.copy(saveMode = m) } }, { r -> update { it.copy(saveRef = r) } })
    }
}

@Composable
private fun DocFields(mode: SaveMode, ref: String, onMode: (SaveMode) -> Unit, onRef: (String) -> Unit) {
    ChoiceField("Save as", SaveMode.entries.map { it.name to it.label }, mode.name, { onMode(SaveMode.valueOf(it)) }, Modifier.fillMaxWidth())
    mode.refLabel?.let { OutisTextField(ref, onRef, Modifier.fillMaxWidth(), label = it, placeholder = mode.placeholder) }
    Help(
        "A missing document or page is created on the first run; new Library documents go to the folder \"Automations\", new wiki pages to the folder you name " +
            "(\"Automations\" when empty). Research documents, entity pages and plans are never written. Quiet runs save nothing.",
    )
}

/** "What it can use" (web form.js:404 `_renderFamilies`, 721 `_drawFamilies`). */
@Composable
private fun FamiliesFields(
    s: FormState,
    catalog: List<ToolFamily>?,
    deliveryWarnings: List<String>,
    onTools: (ToolFamily) -> Unit,
    update: ((FormState) -> FormState) -> Unit,
) {
    SectionHeader("What it can use", gutter = 0.dp)
    Help(
        "Each run sees only these tools (none ticked = it just answers). Open a group to pick single tools." +
            if (s.famLegacy && !s.famTouched) " This automation still picks its tools from the prompt wording; ticking a box fixes the list." else "",
    )
    if (catalog == null) { Help("Loading…"); return }
    if (catalog.isEmpty()) Help("No tools are available.")
    listOf("builtin" to "Built-in", "mcp" to "Services (MCP)", "integration" to "Integrations").forEach { (g, label) ->
        val items = catalog.filter { (it.group ?: "builtin") == g }
        if (items.isEmpty()) return@forEach
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        OutisCard(contentPadding = PaddingValues(0.dp)) {
            items.forEachIndexed { i, fam ->
                val on = fam.id in s.families
                val tools = fam.allTools
                val picked = if (on) tools.count { FormLogic.toolOn(s, it.name) } else 0
                Column {
                    CheckRow(
                        fam.label,
                        checked = on,
                        onCheckedChange = { v -> update { FormLogic.setFamily(it, catalog, fam.id, v) } },
                        subtitle = if (!fam.available) fam.reason ?: "Not available" else fam.description,
                        enabled = fam.available || on,
                    )
                    if (tools.isNotEmpty()) LinkButton(
                        if (on && picked < tools.size) "$picked of ${tools.size} tools" else "${tools.size} tool${if (tools.size == 1) "" else "s"}",
                        onClick = { onTools(fam) },
                        modifier = Modifier.padding(start = Space.xxl + Space.lg, bottom = Space.xs),
                    )
                    if (i < items.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
                }
            }
        }
    }
    val warns = FormLogic.unavailable(s, catalog).map { "${it.label} is selected but unavailable: ${it.reason ?: "not connected"}." } + deliveryWarnings
    warns.forEach { Banner(it, tone = BannerTone.Warn) }
    FieldLabel("If a run asks for another tool by name")
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        RadioRow("Review", s.outside == "review", { update { it.copy(outside = "review") } }, subtitle = "The reviewer or you decide each one; nothing runs unchecked.", divider = true)
        RadioRow("Refuse", s.outside == "refuse", { update { it.copy(outside = "refuse") } }, subtitle = "They are blocked without asking, and the run reports them.")
    }
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("Use relevant memories", s.useMemory, { v -> update { it.copy(useMemory = v) } }, subtitle = "Adds saved memories that match the prompt to each run.", divider = true)
        SwitchRow("Keep past runs in context", s.keepRuns, { v -> update { it.copy(keepRuns = v) } },
            subtitle = "Each run sees the messages of the last runs and your replies, so it can follow up instead of repeating itself.")
    }
    if (s.keepRuns) OutisTextField(s.keepRunsN, { v -> update { it.copy(keepRunsN = v) } }, Modifier.fillMaxWidth(), label = s.keepRunsMax?.let { "How many past runs (1-$it)" } ?: "How many past runs",
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("Gather related knowledge", s.gatherContext, { v -> update { it.copy(gatherContext = v) } },
            subtitle = "Before each run, wiki pages, entities and memories that match its topic are added to its context (kept short). Replaces \"Use relevant memories\" while on.", divider = true)
        SwitchRow("Changes since I last looked", s.sinceViewed, { v -> update { it.copy(sinceViewed = v) } },
            subtitle = "Before each run, what changed on wiki pages, entities, automation results and research reports you opened before, since you last opened each, is added to its context with that date.", divider = true)
        SwitchRow("Run in the overnight window", s.overnight, { v -> update { it.copy(overnight = v) } },
            subtitle = "When it is due, it waits in Automations > Queue and runs while you are away (inside the overnight window, Settings > Automations). Run now still runs at once.", divider = true)
        SwitchRow("Save my replies to a wiki page", s.replyNoteOn, { v -> update { it.copy(replyNoteOn = v) } },
            subtitle = "Each reply you write on one of its runs is added to the page with the date and the question it answered. A missing page is created; \"daily\" = today's daily note.")
    }
    if (s.replyNoteOn) OutisTextField(s.replyNote, { v -> update { it.copy(replyNote = v) } }, Modifier.fillMaxWidth(), label = "Page (e.g. Work log)")
    QualityFields(s, update)
}

/** The change check (web form.js:446 `_renderMonitor`): page or script, mode, Check now, the script's review. */
@Composable
private fun MonitorFields(s: FormState, result: String, onCheck: () -> Unit, onApprove: (String) -> Unit, update: ((FormState) -> FormState) -> Unit) {
    val m = s.monitor
    fun set(nm: MonitorFields) = update { it.copy(monitor = nm) }
    Help(
        "Optional. Before each run a page (or a script's output) is checked; only a change goes on: to the AI, or (below) straight to the delivery with no AI call. " +
            "The first run sets the starting point. Leave it empty to always run.",
    )
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        RadioRow("A web page", m.kind != "script", { set(m.copy(kind = "url")) }, divider = true)
        RadioRow("A script's output", m.kind == "script", { set(m.copy(kind = "script")) })
    }
    if (m.kind == "script") {
        ChoiceField("Language", listOf("python" to "Python", "bash" to "Bash"), m.lang, { set(m.copy(lang = it)) }, Modifier.fillMaxWidth())
        OutisTextField(m.script, { set(m.copy(script = it.take(8000))) }, Modifier.fillMaxWidth(), label = "Script (what it prints is the watched value)",
            singleLine = false, minLines = 5, textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace))
        Help("Runs in the sandbox before each run, with the Shell (sandbox) tools ticked above. The approval reviewer checks it when you save; any edit is checked again.")
        val saved = s.existing.jo("monitor")
        val review = s.existing.jo("monitor_review")
        if (review != null && saved.js("kind") == "script") {
            val same = m.script == saved.js("script").orEmpty() && m.lang == (saved.js("lang") ?: "python")
            when {
                !same -> Help("Edited: the script is reviewed again when you save.")
                review.js("verdict") == "pass" -> Help("Reviewed: the approval reviewer cleared this script.")
                review.js("verdict") == "user" -> Help("Approved by you.")
                else -> {
                    Banner("Waits for your approval" + (review.js("reason")?.trimEnd('.', ' ')?.let { ": $it" } ?: "") + ". Until then runs fail.", tone = BannerTone.Warn)
                    GhostButton("Approve script", small = true, onClick = { onApprove(review.js("hash").orEmpty()) })
                }
            }
        }
    } else {
        OutisTextField(m.url, { set(m.copy(url = it.take(2000))) }, Modifier.fillMaxWidth(), label = "Page URL", placeholder = "https://example.com/status",
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
        OutisTextField(m.selector, { set(m.copy(selector = it.take(300))) }, Modifier.fillMaxWidth(), label = "CSS selector (optional)", placeholder = "e.g. .price or #status")
        OutisTextField(m.jsonPath, { set(m.copy(jsonPath = it.take(300))) }, Modifier.fillMaxWidth(), label = "JSON path (optional, for JSON pages)", placeholder = "e.g. data.items[0].version")
        OutisTextField(m.regex, { set(m.copy(regex = it.take(300))) }, Modifier.fillMaxWidth(), label = "Regex (optional, keeps only the matches)", placeholder = "e.g. v\\d+\\.\\d+")
    }
    FieldLabel("When it changes")
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        RadioRow("Run the AI with the change", m.mode == "model", { set(m.copy(mode = "model")) }, subtitle = "The prompt runs with the old value, the new one and the diff.", divider = true)
        RadioRow("Send the new value as-is", m.mode == "output", { set(m.copy(mode = "output")) },
            subtitle = "No AI call. Empty output sends nothing. A script's first line may be a [[push ...]] line.", divider = true)
        RadioRow("Send only what changed", m.mode == "diff", { set(m.copy(mode = "diff")) }, subtitle = "No AI call; the diff against the last sent value (the whole value the first time).")
    }
    GhostButton("Check now", small = true, onClick = onCheck)
    if (result.isNotEmpty()) Text(result, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
    s.existing.jo("monitor_last").js("checked_at")?.let { Help("Last stored value from ${AutomationLogic.absTime(it)}.") }
}

/** The research report spec (web form.js:543 `_renderSpec`): preset, format, length, synthesis, citations. */
@Composable
private fun SpecFields(s: FormState, meta: FormMeta, update: ((FormState) -> FormState) -> Unit) {
    SectionHeader("Report", gutter = 0.dp)
    Help("How each run writes its report. Default = the preset's value, else Settings › Research & Web. Automations never stop to ask clarifying questions.")
    fun opts(list: List<Pair<String, String>>, value: String, unset: String) =
        listOf("" to unset) + (if (value.isNotEmpty() && list.none { it.first == value }) listOf(value to value.replace('_', ' ')) else emptyList()) + list
    fun defaultLabel(field: String): String {
        val v = meta.specDefaults[field] ?: return "Default"
        if (v == "true" || v == "false") return "Default (${if (v == "true") "on" else "off"})"
        return "Default (${meta.specChoices[field]?.firstOrNull { it.first == v }?.second ?: v})"
    }
    fun set(k: String, v: String) = update { it.copy(spec = if (v.isEmpty()) it.spec - k else it.spec + (k to v)) }
    val p = meta.presets
    val labels = FormLogic.SPEC_BUILTIN_LABELS + p.jo("labels")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.content?.let { k to it } }.orEmpty()
    val builtin = (p.jo("builtin")?.keys ?: FormLogic.SPEC_BUILTIN_LABELS.keys).map { it to (labels[it] ?: it) }
    val user = p.jo("user")?.keys.orEmpty().map { it to it }
    ChoiceField("Preset", opts(builtin + user, s.spec["preset"].orEmpty(), "None"), s.spec["preset"].orEmpty(), { set("preset", it) }, Modifier.fillMaxWidth())
    ChoiceField("Format", opts(meta.specChoices["format"].orEmpty(), s.spec["format"].orEmpty(), defaultLabel("format")), s.spec["format"].orEmpty(), { set("format", it) }, Modifier.fillMaxWidth())
    ChoiceField("Length", opts(FormLogic.SPEC_LENGTHS, s.spec["length"].orEmpty(), "Default"), s.spec["length"].orEmpty(), { set("length", it) }, Modifier.fillMaxWidth())
    ChoiceField("Synthesis", opts(meta.specChoices["depth"].orEmpty(), s.spec["depth"].orEmpty(), defaultLabel("depth")), s.spec["depth"].orEmpty(), { set("depth", it) }, Modifier.fillMaxWidth())
    ChoiceField("Citations", opts(meta.specChoices["citation_style"].orEmpty(), s.spec["citation_style"].orEmpty(), defaultLabel("citation_style")),
        s.spec["citation_style"].orEmpty(), { set("citation_style", it) }, Modifier.fillMaxWidth())
}

@Composable
private fun TestPanel(t: TestRun, onStop: () -> Unit) {
    OutisCard(title = "Test run", headerAction = { if (t.status != null) RunStatusBadge(t.status) }) {
        if (t.error.isNotBlank()) Text(t.error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        if (t.output.isNotBlank()) Text(t.output, Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodyMedium)
        else if (t.finished && t.status != null && t.error.isBlank()) Help("No output.")
        Text(t.text, Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        if (!t.finished && t.automationId.isNotEmpty()) DangerButton("Stop", small = true, onClick = onStop, modifier = Modifier.padding(top = Space.sm))
    }
}
