package dev.outis.app.feature.wizards

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.ShellToasts
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive

/**
 * Starts wizards from anywhere (the web's `[data-wizard-open]` buttons, `openWizard(id, opts)`,
 * wizardRunner.js:262; `openWizardPicker`, :663). [WizardHost] in the shell shows them.
 */
object Wizards {
    /** [id] "" = the picker of [kind]; [text]: `/wizard automation <text>` goes straight to the chat. */
    data class Request(
        val id: String,
        val answers: Answers = emptyMap(),
        val startAt: String? = null,
        val allowHidden: Boolean = false,
        val kind: String = "create",
        val text: String = "",
        val seq: Long = 0,
    )

    private val counter = java.util.concurrent.atomic.AtomicLong()
    private val _request = MutableStateFlow<Request?>(null)
    val request: StateFlow<Request?> = _request

    private val _hidden = MutableStateFlow<Set<String>>(emptySet())
    /** Wizards hidden in Settings > Wizards (chatWizard.js:175-199): their launchers stay out of menus. */
    val hidden: StateFlow<Set<String>> = _hidden

    fun open(id: String, answers: Answers = emptyMap(), startAt: String? = null, allowHidden: Boolean = false, text: String = "") {
        _request.value = Request(id, answers, startAt, allowHidden, text = text, seq = counter.incrementAndGet())
    }

    fun picker(kind: String = "create") { _request.value = Request("", kind = kind, seq = counter.incrementAndGet()) }

    fun close() { _request.value = null }

    /** `refreshWizardVisibility` (chatWizard.js:180): re-read the hidden set. */
    suspend fun refreshHidden(api: WizardApi) {
        attempt { api.list() }.onSuccess { list -> _hidden.value = list.filter { it.hidden }.map { it.id }.toSet() }
    }

    /** `_WIZARD_ALIASES` / `_SETUP_ALIASES` (chat/slashCommands.js:1227-1235). */
    val CREATE_ALIASES = mapOf(
        "automations" to "automation", "personas" to "persona", "skills" to "skill", "research" to "research_project",
        "projects" to "project", "rule" to "email_rule",
    )
    val SETUP_ALIASES = mapOf(
        "host" to "model_host", "model" to "model_host", "local" to "model_host", "server" to "model_host", "cloud" to "model_host",
        "api" to "model_host", "email" to "email_account", "mail" to "email_account", "account" to "email_account",
        "mcp" to "mcp_server", "tools" to "mcp_server", "tasks" to "ticktick",
    )

    /** What `/wizard [name] [text]` does (chat/slashCommands.js:1245-1271 `_cmdWizard`). */
    sealed interface Slash {
        data object Picker : Slash
        data class Start(val id: String, val text: String) : Slash
        data class Say(val text: String) : Slash
    }

    /** Resolves `/wizard` [arg] against the server's list [all] (pure, for the tests). */
    fun slash(arg: String, all: List<WizardDef>): Slash {
        val words = arg.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }
        val raw = words.firstOrNull()?.lowercase()?.replace('-', '_') ?: return Slash.Picker
        val text = words.drop(1).joinToString(" ").trim()
        if (raw == "project" || raw == "projects") return Slash.Start("project", text)
        fun pick(kind: String, aliases: Map<String, String>): WizardDef? {
            val of = all.filter { it.kind == kind }
            val id = if (of.any { it.id == raw }) raw else aliases[raw].orEmpty()
            return of.firstOrNull { it.id == id }
        }
        val hit = pick("create", CREATE_ALIASES)
        if (hit == null) {
            pick("setup", SETUP_ALIASES)?.let { return Slash.Say("\"${it.title}\" is a set-up step: use /setup $raw") }
            return Slash.Say("Usage: /wizard <name> [what it should do]. Wizards: " + all.filter { it.kind == "create" && !it.hidden }.joinToString(", ") { it.id })
        }
        if (hit.hidden) return Slash.Say("\"${hit.title}\" is hidden. Show it again in Settings > Wizards.")
        return Slash.Start(hit.id, text)
    }
}

/**
 * The shell's wizard layer: the picker, the runner (a full screen over the app, the web's dialog / phone
 * sheet) and what a done screen's Open does. Wizards the app builds as their own screens open those:
 * automation (Automations > New, the starter gallery) and model host (Settings > Hosts, one form).
 */
@Composable
fun WizardHost(container: AppContainer, onOpenChat: (String?) -> Unit, onOpenFeature: (String, String?) -> Unit) {
    val req by Wizards.request.collectAsState()
    val api = remember(container) { WizardApi(container.api) }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var def by remember { mutableStateOf<WizardDef?>(null) }
    var persona by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) { Wizards.refreshHidden(api) }

    fun after(a: WizardAfter) {
        when (a) {
            is WizardAfter.Chat -> onOpenChat(a.sessionId)
            is WizardAfter.Feature -> onOpenFeature(a.key, a.arg)
            is WizardAfter.Persona -> persona = a.id.orEmpty()
        }
    }

    val r = req
    LaunchedEffect(r?.seq) {
        def = null
        val q = r ?: return@LaunchedEffect
        if (q.id.isEmpty()) return@LaunchedEffect
        when (q.id) {
            "automation" -> {
                Wizards.close()
                if (q.text.isNotBlank()) {
                    try {
                        WizardFinishers(container, context).chat("automation", "New automation", q.text, null).after?.let(::after)
                    } catch (e: Exception) {
                        if (e is kotlinx.coroutines.CancellationException) throw e
                        ShellToasts.show(e.userText("Could not start the wizard."))
                    }
                } else {
                    onOpenFeature("automations", null)
                    ShellToasts.show("New > From a template, or With the assistant")
                }
                return@LaunchedEffect
            }
            "model_host" -> { Wizards.close(); onOpenFeature("settings", "hosts"); return@LaunchedEffect }
            "project" -> { Wizards.close(); onOpenFeature("projects", "new"); return@LaunchedEffect }
        }
        try {
            val d = api.definition(q.id)
            when {
                !d.available -> { Wizards.close(); ShellToasts.show(d.unavailableNote ?: "Coming soon.") }
                d.hidden && !q.allowHidden -> { Wizards.close(); ShellToasts.show("\"${d.title}\" is hidden. Show it again in Settings > Wizards.") }
                else -> def = d
            }
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            Wizards.close()
            ShellToasts.show(if ((e as? dev.outis.app.core.network.ApiException)?.status == 404) "No wizard called \"${q.id}\"." else "This could not be opened. " + WizardFinishers.errorText(e))
        }
    }

    if (r != null && r.id.isEmpty()) {
        WizardPicker(api, r.kind, onPick = { Wizards.open(it) }, onDismiss = Wizards::close)
    }
    val d = def
    if (r != null && d != null && d.id == r.id) {
        androidx.compose.runtime.key(r.seq) {
            WizardRunner(container, d, r.answers, r.startAt, onClose = {
                def = null
                Wizards.close()
                if (d.kind == "setup") scope.launch { Wizards.refreshHidden(api) }
            }, onAfter = ::after)
        }
    }
    persona?.let { id ->
        dev.outis.app.feature.chat.composer.PersonaEditorSheet(container, id.ifEmpty { null }, onDismiss = { persona = null })
    }
}

/** `openWizardPicker` (wizardRunner.js:663-703): Set up first, then Create; hidden ones left out. */
@Composable
private fun WizardPicker(api: WizardApi, kind: String, onPick: (String) -> Unit, onDismiss: () -> Unit) {
    var list by remember { mutableStateOf<List<WizardDef>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(tick) {
        error = null
        try { list = api.list() } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            error = "The list could not be loaded. " + WizardFinishers.errorText(e)
        }
    }
    OutisSheet(onDismiss = onDismiss, title = if (kind == "setup") "Set up" else "Wizards", closeButton = true) {
        val all = list
        when {
            error != null -> ErrorState(error!!, onRetry = { tick++ })
            all == null -> LoadingState()
            else -> {
                val wanted = all.filter { !it.hidden && (kind.isEmpty() || it.kind == kind) }
                if (wanted.isEmpty()) EmptyState(if (kind == "setup") "Nothing to set up here." else "No wizards here. Hidden ones come back in Settings > Wizards.")
                listOf("setup" to "Set up", "create" to "Create").forEach { (k, label) ->
                    val items = wanted.filter { it.kind == k }
                    if (items.isNotEmpty()) CardGroup(label) {
                        items.forEachIndexed { i, w ->
                            ListRow(
                                w.title,
                                subtitle = if (w.available) w.description else (w.unavailableNote ?: "Coming soon."),
                                subtitleLines = 3,
                                enabled = w.available,
                                chevron = true,
                                divider = i < items.lastIndex,
                                onClick = { if (w.available) onPick(w.id) else ShellToasts.show(w.unavailableNote ?: "Coming soon.") },
                            )
                        }
                    }
                }
            }
        }
    }
}

/**
 * The wizard runner (wizardRunner.js:262-658 `openWizard`): the step strip, one step at a time (question forms
 * or a custom step), the live preview, the review with an Edit per answer, then the finish; a done screen with
 * Open; a failed finish says why and may offer an action ("Save it turned off", "Remove what was saved").
 * Answers are kept as a draft when it is closed ([WizardDrafts]); closing with answers asks first (Discard).
 */
@Composable
fun WizardRunner(
    container: AppContainer,
    def: WizardDef,
    prefill: Answers,
    startAt: String?,
    onClose: () -> Unit,
    onAfter: (WizardAfter) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val finishers = remember(container) { WizardFinishers(container, context) }
    val answers = remember { mutableStateMapOf<String, JsonElement>() }
    var restored by remember { mutableStateOf(false) }
    var current by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var actions by remember { mutableStateOf<List<WizardAction>>(emptyList()) }
    var partial by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var done by remember { mutableStateOf<WizardOutcome?>(null) }

    fun snapshot(): Answers = answers.toMap()
    fun steps() = WizardEngine.dialogSteps(def, snapshot())
    fun save(step: String?) = WizardDrafts.save(def, snapshot(), step)

    LaunchedEffect(def.id) {
        answers.putAll(prefill)
        var saved: String? = null
        if (prefill.isEmpty()) {
            WizardDrafts.load(def)?.let { d -> answers.putAll(d.answers); restored = true; saved = d.step }
        }
        val list = steps()
        current = when {
            restored -> WizardEngine.restoreStep(def, snapshot(), saved) ?: list.firstOrNull()?.id.orEmpty()
            startAt != null && list.any { it.id == startAt } -> startAt
            else -> list.firstOrNull()?.id.orEmpty()
        }
        if (current.isEmpty()) current = WizardEngine.REVIEW
    }

    fun dirty() = done == null && answers.values.any { !WizardEngine.empty(it) }
    /** Close keeps the answers as a draft (no "Discard?"); reopening the wizard restores them. */
    fun requestClose() { if (dirty()) save(current); onClose() }
    fun showError(e: Throwable) {
        error = (e as? WizardError)?.message ?: WizardFinishers.errorText(e)
        actions = (e as? WizardError)?.actions.orEmpty()
        partial = (e as? WizardError)?.partial == true
    }
    fun ended(out: WizardOutcome) {
        WizardDrafts.clear(def.id)
        error = null; actions = emptyList()
        if (out.message.isEmpty()) {
            onClose()
            out.after?.let(onAfter)
        } else done = out
    }
    fun runFinish() {
        if (busy || partial) return
        busy = true
        error = null; actions = emptyList()
        scope.launch {
            try {
                ended(finishers.finish(def, WizardEngine.liveAnswers(def, snapshot())))
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                showError(e)
            } finally {
                busy = false
            }
        }
    }
    fun goNext(from: String) {
        error = null; actions = emptyList()
        steps().firstOrNull { it.id == from }?.let { st -> answers.putAll(WizardEngine.stepValues(st, snapshot())) }
        restored = false
        val after = steps()
        val next = after.getOrNull(after.indexOfFirst { it.id == from } + 1)
        save(next?.id ?: WizardEngine.REVIEW)
        if (next != null) current = next.id
        else if (def.runsIn == "chat") runFinish()
        else current = WizardEngine.REVIEW
    }
    fun goBack() {
        error = null; actions = emptyList()
        val list = steps()
        if (current == WizardEngine.REVIEW) { current = list.lastOrNull()?.id ?: current; return }
        val i = list.indexOfFirst { it.id == current }
        if (i > 0) current = list[i - 1].id else requestClose()
    }

    Dialog(onDismissRequest = { if (done != null) onClose() else goBack() }, properties = DialogProperties(usePlatformDefaultWidth = false, dismissOnClickOutside = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize().imePadding()) {
                OutisTopBar(def.title, onBack = { if (done != null) onClose() else requestClose() }, subtitle = if (def.kind == "setup") "Set up" else null)
                val a = snapshot()
                val strip = WizardEngine.stripSteps(def, a).map { it.id to it.label }
                val at = when {
                    done != null -> strip.size
                    current == WizardEngine.REVIEW -> strip.indexOfFirst { it.first == WizardEngine.REVIEW }.takeIf { it >= 0 } ?: strip.lastIndex
                    else -> strip.indexOfFirst { it.first == current }.coerceAtLeast(0)
                }
                StepStrip(strip, at, done != null)
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = Space.lg)) {
                    val out = done
                    when {
                        out != null -> DoneBox(out)
                        current.isEmpty() -> LoadingState()
                        current == WizardEngine.REVIEW -> ReviewList(def, a, onEdit = { current = it })
                        else -> {
                            if (restored) Banner(
                                "Your earlier answers are back" + if (WizardEngine.secretIds(def).isNotEmpty()) " (passwords and tokens are asked again)." else ".",
                                Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                                actionLabel = "Start over",
                                onAction = {
                                    answers.clear(); answers.putAll(prefill); restored = false
                                    WizardDrafts.clear(def.id)
                                    current = steps().firstOrNull()?.id ?: WizardEngine.REVIEW
                                },
                            )
                            val step = steps().firstOrNull { it.id == current }
                            when {
                                step == null -> LoadingState()
                                step.mode == "custom" -> EmptyState("This step is not available on the phone.")
                                else -> step.questions.forEach { q ->
                                    QuestionField(q, answers[q.id] ?: WizardEngine.normalizedDefault(q)) { v ->
                                        answers[q.id] = v
                                        save(step.id)
                                    }
                                }
                            }
                        }
                    }
                    if (out == null && current != WizardEngine.REVIEW && current.isNotEmpty()) PreviewCard(def, a)
                }
                error?.let { msg ->
                    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        Banner(msg, tone = BannerTone.Error)
                        actions.forEach { act ->
                            GhostButton(act.label, small = true, enabled = !busy, onClick = {
                                busy = true
                                scope.launch {
                                    try { ended(act.run()) } catch (e: Exception) {
                                        if (e is kotlinx.coroutines.CancellationException) throw e
                                        showError(e)
                                    } finally { busy = false }
                                }
                            })
                        }
                    }
                }
                Foot(
                    def = def, current = current, done = done, busy = busy, partial = partial,
                    canNext = steps().firstOrNull { it.id == current }?.let { WizardEngine.stepComplete(it, WizardEngine.stepValues(it, snapshot())) } ?: true,
                    isFirst = steps().firstOrNull()?.id == current,
                    isLast = steps().lastOrNull()?.id == current,
                    onBack = ::goBack,
                    onCancel = ::requestClose,
                    onNext = { goNext(current) },
                    onFinish = {
                        val missing = WizardEngine.missingStep(def, snapshot())
                        if (missing != null) current = missing else runFinish()
                    },
                    onClose = onClose,
                    onOpen = { out -> onClose(); out.after?.let(onAfter) },
                )
            }
        }
    }
}

/** The progress strip (stepStrip.js): "Step 2 of 5: Sign in" and one pill per step (done, current, to come). */
@Composable
internal fun StepStrip(steps: List<Pair<String, String>>, index: Int, allDone: Boolean = false, title: String? = null) {
    if (steps.isEmpty()) return
    val at = index.coerceIn(0, steps.lastIndex)
    Column(Modifier.fillMaxWidth().padding(top = Space.sm)) {
        Text(
            listOfNotNull(title, if (allDone) "Done" else WizardEngine.where(steps, at)).joinToString(" · "),
            Modifier.padding(horizontal = Space.gutter).semantics { contentDescription = if (allDone) "Wizard done" else WizardEngine.where(steps, at) },
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.muted,
        )
        PillRow {
            steps.forEachIndexed { i, (_, label) ->
                val doneStep = allDone || i < at
                Pill("${i + 1} $label", selected = !allDone && i == at, icon = if (doneStep) OutisIcons.Check else null, enabled = doneStep || i == at)
            }
        }
    }
}

/** One question of a static step (agent/askUserForm.js kinds text / single / cards / dropdown / multi / yes_no). */
@Composable
private fun QuestionField(q: WizardQuestion, value: JsonElement?, onValue: (JsonElement) -> Unit) {
    val label = q.question + if (!q.required) " (optional)" else ""
    when {
        q.kind == "yes_no" -> CardGroup(label) {
            listOf("Yes", "No").forEachIndexed { i, o ->
                RadioRow(o, WizardEngine.text(value) == o, { onValue(JsonPrimitive(o)) }, divider = i == 0)
            }
        }
        q.kind == "multi" || (q.multi && q.options.isNotEmpty()) -> CardGroup(label) {
            val picked = WizardEngine.list(value)
            q.options.forEachIndexed { i, o ->
                CheckRow(o.label, o.label in picked, { on ->
                    val next = if (on) picked + o.label else picked - o.label
                    onValue(answerOf(q.options.map { it.label }.filter { it in next }, multi = true))
                }, subtitle = o.description, divider = i < q.options.lastIndex)
            }
        }
        q.options.isNotEmpty() -> CardGroup(label) {
            q.options.forEachIndexed { i, o ->
                RadioRow(o.label, WizardEngine.text(value) == o.label, { onValue(JsonPrimitive(o.label)) }, subtitle = o.description, divider = i < q.options.lastIndex)
            }
        }
        else -> Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
            OutisTextField(
                (value as? JsonPrimitive)?.content ?: WizardEngine.text(value),
                { onValue(JsonPrimitive(it)) },
                Modifier.fillMaxWidth(),
                label = label,
                placeholder = q.placeholder,
                singleLine = q.secret,
                maxLines = if (q.secret) 1 else 6,
                visualTransformation = if (q.secret) PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
                keyboardOptions = if (q.secret) KeyboardOptions(keyboardType = KeyboardType.Password) else KeyboardOptions.Default,
            )
        }
    }
}

/** The live preview (wizardRunner.js:220-253): what will be made, "Not set" until answered. */
@Composable
private fun PreviewCard(def: WizardDef, answers: Answers) {
    val rows = WizardEngine.previewRows(def, answers)
    if (rows.isEmpty()) return
    CardGroup("Preview: " + (def.previewTitle ?: def.title), footer = if (rows.any { it.second != null }) "Nothing is saved until you finish." else "Fills in as you answer.") {
        rows.forEachIndexed { i, (label, value) -> ListRow(label, subtitle = value ?: "Not set", subtitleLines = 4, divider = i < rows.lastIndex) }
    }
}

/** The review (wizardRunner.js:561-590): every answer of the steps that apply, each with Edit. */
@Composable
private fun ReviewList(def: WizardDef, answers: Answers, onEdit: (String) -> Unit) {
    SectionHeader("Check before it is made")
    val rows = WizardEngine.dialogSteps(def, answers).flatMap { s -> s.questions.map { s to it } }
    CardGroup(null) {
        rows.forEachIndexed { i, (s, q) ->
            ListRow(
                q.question, subtitle = WizardEngine.answerText(q, answers[q.id]), subtitleLines = 6,
                divider = i < rows.lastIndex,
                trailing = { LinkButton("Edit", onClick = { onEdit(s.id) }, modifier = Modifier.semantics { contentDescription = "Edit: ${q.question}" }) },
            )
        }
    }
}

/** The done screen (wizardRunner.js:593-626). */
@Composable
private fun DoneBox(out: WizardOutcome) {
    CardGroup(null, Modifier.padding(top = Space.md)) {
        ListRow(out.title, subtitle = out.message, subtitleLines = 12, icon = OutisIcons.Check)
    }
}

@Composable
private fun Foot(
    def: WizardDef,
    current: String,
    done: WizardOutcome?,
    busy: Boolean,
    partial: Boolean,
    canNext: Boolean,
    isFirst: Boolean,
    isLast: Boolean,
    onBack: () -> Unit,
    onCancel: () -> Unit,
    onNext: () -> Unit,
    onFinish: () -> Unit,
    onClose: () -> Unit,
    onOpen: (WizardOutcome) -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = Space.gutter, vertical = Space.sm),
        horizontalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        when {
            done != null -> {
                GhostButton("Close", onClick = onClose)
                Spacer(Modifier.weight(1f))
                if (done.after != null) PrimaryButton(done.afterLabel ?: "Open", onClick = { onOpen(done) })
            }
            current == WizardEngine.REVIEW -> {
                GhostButton("Back", onClick = onBack)
                Spacer(Modifier.weight(1f))
                PrimaryButton(def.finishLabel ?: "Finish", enabled = !busy && !partial, loading = busy, onClick = onFinish)
            }
            current.isEmpty() -> GhostButton("Cancel", onClick = onCancel)
            else -> {
                if (isFirst) GhostButton("Cancel", onClick = onCancel) else GhostButton("Back", onClick = onBack)
                Spacer(Modifier.weight(1f))
                PrimaryButton(WizardEngine.nextLabel(def, isLast), enabled = canNext && !busy && !partial, loading = busy && isLast, onClick = onNext)
            }
        }
    }
}
