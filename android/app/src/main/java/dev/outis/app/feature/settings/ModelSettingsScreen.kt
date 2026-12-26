package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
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
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import android.content.Context
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.Radius
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.foundation.layout.heightIn
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.NameDialog

/** Settings > Models (static/js/models/settings.js), one page at a time. Shown in pickers (the per-endpoint on /
 * off list) on top; a picker (per enabled endpoint: a local host's Server page first, then its shown models;
 * cloud APIs their models) opens a page; with no model asked for, the host's loaded model opens. A model page:
 * its state on the server with Load / Wake / Sleep / Unload / Always start with this, Shown in pickers, Name,
 * Tools, Thinking default, Max output tokens, Parallel slots, Roles, then (a catalogue model of an NInfer host)
 * that model's own server settings: presets (built-in values editable), Vision, Context window, ..., the room
 * estimate (Model / Context / Leftover), Test fit, Apply & restart. A Server page holds only what the whole
 * server shares: status, Start again, auto-fit, Starts with, every model with one state, the router keys (idle
 * timers, models at once), server presets, Chats and the Advanced host options and history. The profile is
 * re-read every `usage.state_poll_ms` (busy / idle); a read never resets a field being edited. Admin only;
 * reached from Settings > Models, a host's settings in Settings > Hosts and the `model_settings` deep link. */
@Composable
fun ModelSettingsScreen(container: AppContainer, initial: String?, onBack: () -> Unit, onRoles: () -> Unit = {}, onShownList: () -> Unit = {}, onHostSettings: ((String) -> Unit)? = null) {
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences(RESTART_PREFS, Context.MODE_PRIVATE) }
    val data = rememberLoad(errorText = ::adminErrorText) { loadModelData(api) }
    var route by rememberSaveable { mutableStateOf(initial) }
    var picking by remember { mutableStateOf(false) }
    var state by remember { mutableStateOf<ProfileState?>(null) }
    var loadError by remember { mutableStateOf<String?>(null) }
    // the user's changes on top of the server's values: a re-read never resets them
    var edits by remember { mutableStateOf<Profile>(emptyMap()) }
    var routerEdits by remember { mutableStateOf<Profile>(emptyMap()) }
    var routerError by remember { mutableStateOf<String?>(null) }
    var room by remember { mutableStateOf<RoomAnswer?>(null) }
    var stale by remember { mutableStateOf(false) }
    var fit by remember { mutableStateOf<Pair<Profile, ProfileMemory>?>(null) }
    var fitError by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf("") }
    var loadTick by remember { mutableIntStateOf(0) }
    var reads by remember { mutableIntStateOf(0) }
    var wakeNext by remember { mutableStateOf(false) }
    var waking by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<MsConfirm?>(null) }
    var historyOpen by remember { mutableStateOf(false) }
    var advancedOpen by rememberSaveable { mutableStateOf(false) }
    var modelAdvancedOpen by rememberSaveable { mutableStateOf(false) }
    var restartAt by remember { mutableStateOf<Long?>(null) }
    var restartSeen by remember { mutableStateOf(false) }
    var saved by remember { mutableStateOf<List<SavedPreset>?>(null) }
    var savedTick by remember { mutableIntStateOf(0) }
    var presetAsk by remember { mutableStateOf<PresetAsk?>(null) }
    var editing by remember { mutableStateOf<PresetEdit?>(null) }
    var pending by remember { mutableStateOf<Map<String, PendingLoad>>(emptyMap()) }
    var rowErrors by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    var roomTick by remember { mutableIntStateOf(0) }

    val d = data.data
    val wanted = route ?: d?.let { ModelSettingsLogic.defaultRoute(it.hosts.hosts) }
    val keep = ModelKey.parse(wanted)?.let { (e, m) -> m?.let { ModelKey(e, it) } }
    val groups = d?.let { ModelPickerLogic.groups(it.endpoints, it.models, it.hosts.hosts, keep) }
    val key = groups?.let { ModelPickerLogic.pick(it, wanted) }
    val pm = groups?.let { ModelPickerLogic.find(it, key) }
    val sg = groups?.let { ModelPickerLogic.server(it, key) }
    LaunchedEffect(key) { if (key != null && key.route != route) route = key.route }
    val usage = d?.hosts?.usage ?: HostUsage()
    val host = (sg?.hostId ?: pm?.hostId)?.let { id -> d?.hosts?.hosts?.firstOrNull { it.id == id } }
    val hostId = if (sg?.hasServerProfile == true || pm?.hasServerProfile == true) host?.id.orEmpty() else ""
    val hostName = host?.name.orEmpty()
    val view = (state as? ProfileState.Ready)?.view
    val pageModel = pm?.key?.model?.takeIf { view != null && ModelSettingsLogic.isCatalogue(view, it) }
    val base: Profile = if (view != null && pageModel != null) ModelSettingsLogic.formBase(view, pageModel) else emptyMap()
    val draft: Profile = base + edits
    val routerBase: Profile = view?.let(ModelSettingsLogic::routerBase).orEmpty()
    val routerDraft: Profile = routerBase + routerEdits
    val restartSeconds = remember(hostId, restartAt) { prefs.getInt(RESTART_KEY + hostId, 0) }.takeIf { it > 0 } ?: usage.restartHintSeconds

    fun replaceHost(row: HostRow) {
        data.data = data.data?.let { v -> v.copy(hosts = v.hosts.copy(hosts = v.hosts.hosts.map { if (it.id == row.id) it.copy(options = row.options) else it })) }
    }
    fun replaceRows(epId: String, rows: List<EndpointModel>) {
        data.data = data.data?.let { v -> v.copy(models = v.models + (epId to rows)) }
    }
    fun saveOption(key: String, value: JsonElement) {
        val id = host?.id ?: return
        scope.launch {
            attempt { api.hostOption(id, key, value) }
                .onSuccess { replaceHost(it); snack.showSnackbar("Saved") }
                .onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    /** One model's PATCH, shown at once and put back when it fails. */
    fun saveModel(body: JsonObject, change: (EndpointModel) -> EndpointModel) {
        val m = pm ?: return
        val before = data.data?.models?.get(m.key.endpointId).orEmpty()
        replaceRows(m.key.endpointId, before.map { if (it.id == m.key.model) change(it) else it })
        scope.launch {
            attempt { api.patchModels(m.key.endpointId, body) }
                .onSuccess { reply ->
                    val rows = data.data?.models?.get(m.key.endpointId).orEmpty()
                    replaceRows(m.key.endpointId, rows.map { if (it.id == m.key.model) AdminParse.savedSampling(it, reply) else it })
                    snack.showSnackbar("Saved")
                }
                .onFailure { replaceRows(m.key.endpointId, before); snack.showSnackbar(it.userText()) }
        }
    }

    fun settle(v: ProfileView) {
        val t = System.currentTimeMillis()
        val next = mutableMapOf<String, PendingLoad>()
        var errs = rowErrors
        pending.forEach { (k, p) ->
            val (o, p2) = ModelSettingsLogic.outcome(p, v, t, usage)
            when (o) {
                PendingOutcome.Busy -> next[k] = p2
                PendingOutcome.Done -> errs = errs - k
                is PendingOutcome.Failed -> errs = errs + (k to o.text)
            }
        }
        pending = next
        rowErrors = errs
        val at = restartAt ?: return
        val ph = v.phase?.phase
        when {
            ph == "failed" -> restartAt = null
            !v.running || v.pending || ph == "starting" || ph == "restoring" || ph == "stopping" || v.phase?.restartPending == true -> restartSeen = true
            restartSeen -> {
                prefs.edit().putInt(RESTART_KEY + hostId, ((t - at) / 1000).toInt().coerceAtLeast(1)).apply()
                restartAt = null
            }
            t - at > RESTART_UNSEEN_POLLS * usage.pollBusyMs -> restartAt = null
        }
    }

    LaunchedEffect(hostId) {
        state = null; loadError = null; pending = emptyMap(); rowErrors = emptyMap(); restartAt = null
        edits = emptyMap(); routerEdits = emptyMap(); editing = null
    }
    LaunchedEffect(hostId, loadTick) {
        if (hostId.isEmpty()) return@LaunchedEffect
        val wake = wakeNext
        wakeNext = false
        waking = wake
        try {
            val s = api.profile(hostId, wake)
            state = s
            loadError = null
            (s as? ProfileState.Ready)?.view?.let(::settle)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (state !is ProfileState.Ready) { loadError = e.userText(); state = null }
        } finally {
            waking = false
            reads++
        }
    }
    LaunchedEffect(reads) {
        val v = view ?: return@LaunchedEffect
        delay(ModelSettingsLogic.pollMs(v, usage, pending.isNotEmpty() || restartAt != null))
        loadTick++
    }
    val ticking = pending.isNotEmpty() || restartAt != null
    LaunchedEffect(ticking) {
        while (ticking) { now = System.currentTimeMillis(); delay(1000) }
    }
    LaunchedEffect(hostId, pageModel) { edits = emptyMap(); editing = null; fit = null; fitError = null }
    LaunchedEffect(hostId, pageModel) { room = null }
    LaunchedEffect(hostId, pageModel, edits, view != null, roomTick) {
        if (view == null) return@LaunchedEffect
        val k = pageModel ?: return@LaunchedEffect
        stale = true
        delay(ModelSettingsLogic.ESTIMATE_DEBOUNCE_MS)
        room = try {
            RoomAnswer(api.roomEstimate(hostId, k, JsonObject(draft)))
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            RoomAnswer(null, e.userText())
        }
        stale = false
    }

    fun edit(next: Profile) { edits = next.filter { (k, v) -> base[k] != v } }
    fun editRouter(next: Profile) { routerEdits = next.filter { (k, v) -> routerBase[k] != v } }
    fun reload(wake: Boolean = false) { wakeNext = wake; loadTick++ }
    fun restarted() { restartAt = System.currentTimeMillis(); restartSeen = false }
    /** POST .../profile with [body]; [onError] shows the server's answer next to the button. */
    fun post(body: JsonObject, onError: (String?) -> Unit, after: () -> Unit = {}) {
        busy = "apply"
        onError(null)
        scope.launch {
            try {
                val s = api.saveProfile(hostId, body)
                if (s.restarting) restarted()
                busy = ""
                after()
                reload()
                snack.showSnackbar(ModelSettingsLogic.savedMessage(s))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                busy = ""
                onError(e.userText())
            }
        }
    }
    /** Starts with: "last_used" or a catalogue key; read at the next start, nothing restarts. */
    fun setStartup(value: String) {
        val v = view ?: return
        scope.launch {
            attempt { api.saveProfile(hostId, ModelSettingsLogic.startupBody(value)) }
                .onSuccess { snack.showSnackbar(ModelSettingsLogic.startupSaved(v, value)) }
                .onFailure { snack.showSnackbar(it.userText().ifEmpty { "Could not change the startup model." }) }
            reload()
        }
    }
    fun act(k: String, a: ModelAction) {
        val v = view ?: return
        if (a == ModelAction.PIN) { setStartup(k); return }
        if (a == ModelAction.UNPIN) { setStartup(ModelSettingsLogic.LAST_USED); return }
        val t = System.currentTimeMillis()
        now = t
        pending = pending + (k to ModelSettingsLogic.pending(v, k, a, usage, t))
        rowErrors = rowErrors - k
        scope.launch {
            try {
                when (a) {
                    ModelAction.SLEEP -> api.sleepModel(hostId, k)
                    ModelAction.UNLOAD -> api.modelAction(hostId, k, "unload")
                    else -> api.modelAction(hostId, k, "load")
                }
                reload()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                pending = pending - k
                rowErrors = rowErrors + (k to e.userText())
            }
        }
    }
    val presetHost = if (host != null && (sg != null || pageModel != null)) host.id else ""
    LaunchedEffect(presetHost, savedTick) {
        if (presetHost.isEmpty()) { saved = null; return@LaunchedEffect }
        saved = try { api.savedPresets(presetHost) } catch (e: CancellationException) { throw e } catch (e: Exception) { emptyList() }
    }
    fun presetAction(label: String, after: () -> Unit = {}, block: suspend () -> Unit) {
        scope.launch {
            attempt { block() }
                .onSuccess { savedTick++; after(); snack.showSnackbar(label) }
                .onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    fun startEdit(e: PresetEdit, values: JsonObject) {
        editing = e
        if (e.router) routerEdits = values.prof() else edit(base + values.prof())
    }
    fun cancelEdit() {
        if (editing?.router == true) routerEdits = emptyMap() else edits = emptyMap()
        editing = null
    }
    fun savePresetEdit() {
        val e = editing ?: return
        val k = pageModel
        presetAction("Saved preset ${e.name}", after = { cancelEdit(); reload() }) {
            when (e) {
                is PresetEdit.Builtin -> api.saveBuiltinPreset(hostId, e.p.id, k ?: return@presetAction,
                    ModelSettingsLogic.presetValues(e.p.profile, draft, base))
                is PresetEdit.Saved -> api.presetValues(presetHost, e.p.id,
                    if (e.router) ModelSettingsLogic.presetValues(e.p.profile, routerDraft, routerBase, router = true)
                    else ModelSettingsLogic.presetValues(e.p.profile, draft, base))
            }
        }
    }
    fun fullSize() {
        busy = "start"
        scope.launch {
            attempt { api.restoreFullSize(hostId) }
                .onSuccess { snack.showSnackbar("Configured size back; the server is starting") }
                .onFailure { snack.showSnackbar(it.userText()) }
            busy = ""
            reload()
        }
    }
    fun startAgain() {
        busy = "start"
        scope.launch {
            attempt { api.startAgain(hostId) }
                .onSuccess { restarted(); snack.showSnackbar("Starting the server again") }
                .onFailure { snack.showSnackbar(it.userText()) }
            busy = ""
            reload()
        }
    }
    fun testFit() {
        val k = pageModel ?: return
        val profile = draft
        busy = "fit"
        fitError = null
        scope.launch {
            try {
                fit = profile to api.fitProfile(hostId, JsonObject(profile + ("model" to JsonPrimitive(k))))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fit = null
                fitError = "Test fit failed: ${e.userText()}"
            }
            busy = ""
        }
    }
    /** Forget fit history of [k] ("" = every model): the estimate relearns; the snackbar's Undo restores it. */
    fun forget(k: String, name: String) {
        val h = hostId
        busy = "forget"
        scope.launch {
            val out = attempt { api.forgetHistory(h, k) }
            busy = ""
            val f = out.getOrElse { snack.showSnackbar(it.userText()); return@launch }
            roomTick++
            reload()
            val msg = ModelSettingsLogic.forgottenText(f.forgotten, k, name)
            val batch = f.batch
            if (batch == null) { snack.showSnackbar(msg); return@launch }
            var back: Int? = null
            if (snack.undoable(msg) { back = api.restoreHistory(h, batch) }) {
                roomTick++
                reload()
                back?.let { snack.showSnackbar("Fit history back ($it record${if (it == 1) "" else "s"})") }
            }
        }
    }
    fun open(k: String) {
        val ep = sg?.endpointId ?: return
        route = ModelKey(ep, k).route
    }

    Scaffold(
        topBar = { OutisTopBar("Models", onBack = onBack, icon = SettingsIcons.Layers) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            when {
                d == null && data.error != null -> item { ErrorState(data.error!!, data::reload) }
                d == null -> item { LoadingState(label = "Loading models") }
                pm == null && sg == null -> {
                    item(key = "shown-list") { ShownListRow(onShownList) }
                    item { EmptyState(ModelPickerLogic.NO_MODELS, body = ModelPickerLogic.NO_MODELS_BODY) }
                }
                pm != null -> {
                    item(key = "shown-list") { ShownListRow(onShownList) }
                    item(key = "picker") {
                        CardGroup("Model") {
                            ListRow(
                                pm.name,
                                subtitle = ModelPickerLogic.whereText(pm) + (if (pm.name != pm.key.model) " · ${pm.key.model}" else ""),
                                chevron = true,
                                onClick = { picking = true },
                            )
                        }
                    }
                    val k = pageModel
                    if (hostId.isNotEmpty()) {
                        val s = state
                        when {
                            loadError != null -> item(key = "srv-error") { ErrorState(loadError!!, onRetry = { reload() }, title = "Could not read the server settings.") }
                            s == null -> item(key = "srv-loading") { LoadingState(label = if (waking) "Waking the machine" else "Reading the server settings") }
                            s is ProfileState.Asleep -> item(key = "asleep") {
                                Banner(ModelSettingsLogic.ASLEEP_TEXT, tone = BannerTone.Warn, actionLabel = "Wake and read", onAction = { reload(wake = true) },
                                    modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                            }
                            s is ProfileState.Ready && k != null -> modelStateItem(s.view, k, usage, pending[k], rowErrors[k], now,
                                restartAt?.let { ModelSettingsLogic.restartingText((now - it) / 1000) }, busy.isEmpty(), ::act)
                            else -> {}
                        }
                    }
                    modelItems(pm, usage, ModelPickerLogic.rolesFor(pm.key, d.hosts.roleSteps, d.hosts.roleLabels), onRoles,
                        onShownList = onShownList, onSave = ::saveModel, hostSlots = host?.slotsTotal,
                        serverLanes = view != null && k != null)
                    if (view != null && k != null) modelProfileItems(
                        view, k, base, draft, room, stale, busy, fit, fitError, editing?.takeIf { !it.router },
                        builtins = ModelSettingsLogic.row(view, k)?.presets ?: view.presets.takeIf { k == ModelSettingsLogic.startupModel(view) }.orEmpty(),
                        savedRows = saved?.let { ModelSettingsLogic.modelPresets(it, k) },
                        advancedOpen = modelAdvancedOpen, onAdvanced = { modelAdvancedOpen = !modelAdvancedOpen },
                        onEdit = ::edit, onReset = { edits = emptyMap() },
                        onFit = { confirm = MsConfirm.Fit }, onApply = { anyway -> confirm = MsConfirm.Apply(anyway) },
                        onBuiltinApply = { confirm = MsConfirm.BuiltinApply(it) },
                        onBuiltinEdit = { startEdit(PresetEdit.Builtin(it), ModelSettingsLogic.presetChanges(it.profile, base, ModelSettingsLogic.MODEL_KEYS)) },
                        onBuiltinReset = { confirm = MsConfirm.BuiltinReset(it) },
                        onSavedApply = { confirm = MsConfirm.SavedApply(it) },
                        onSavedEdit = { startEdit(PresetEdit.Saved(it, router = false), ModelSettingsLogic.presetChanges(it.profile, base, ModelSettingsLogic.MODEL_KEYS)) },
                        onRename = { presetAsk = PresetAsk.Rename(it) }, onDelete = { presetAsk = PresetAsk.Delete(it) },
                        onSaveNew = { presetAsk = PresetAsk.Save(k) },
                        onSaveEdit = ::savePresetEdit, onCancelEdit = ::cancelEdit,
                    )
                    if (view != null && k != null) item(key = "forget") {
                        CardGroup("Fit history", footer = "The memory estimate relearns this model from its next starts.") {
                            ListRow("Forget fit history…", danger = true, enabled = busy.isEmpty(),
                                onClick = { confirm = MsConfirm.Forget(k, pm.name) })
                        }
                    }
                    if (pm.hostId != null) item(key = "to-server") {
                        CardGroup("Server") {
                            ListRow("Server · ${pm.endpointName}", subtitle = ModelPickerLogic.SERVER_ROW, chevron = true,
                                onClick = { route = ModelKey(pm.key.endpointId, "").route })
                        }
                    }
                }
                else -> {
                    val g = sg!!
                    item(key = "shown-list") { ShownListRow(onShownList) }
                    item(key = "picker") {
                        CardGroup("Model") {
                            ListRow("Server · ${g.name}", subtitle = ModelPickerLogic.SERVER_ROW, chevron = true, divider = host != null && onHostSettings != null, onClick = { picking = true })
                            if (host != null && onHostSettings != null) ListRow("Connection…", subtitle = "Address, token, wake and sleep (Settings > Hosts)", chevron = true, onClick = { onHostSettings(host.id) })
                        }
                    }
                    if (host != null && hostId.isEmpty() && g.ninfer) item(key = "no-control") {
                        Banner("$hostName: " + ModelSettingsLogic.NO_CONTROL_PORT, tone = BannerTone.Info,
                            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                    }
                    if (host != null && hostId.isNotEmpty() && ModelPickerLogic.hostOptions(host).contextWindow > 0) item(key = "ctx-warn") {
                        Banner(ModelPickerLogic.contextWarning(ModelPickerLogic.hostOptions(host).contextWindow), tone = BannerTone.Warn,
                            actionLabel = "Clear it", onAction = { saveOption("context_window", JsonPrimitive(0)) },
                            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                    }
                    if (hostId.isNotEmpty()) {
                        item(key = "server-h") { SectionHeader("Server · $hostName") }
                        val s = state
                        when {
                            loadError != null -> item { ErrorState(loadError!!, onRetry = { reload() }, title = "Could not read the server settings.") }
                            s == null -> item { LoadingState(label = if (waking) "Waking the machine" else "Reading the server settings") }
                            s is ProfileState.Unsupported -> item { ErrorState(s.message, onRetry = null) }
                            s is ProfileState.Asleep -> item(key = "asleep") {
                                Banner(ModelSettingsLogic.ASLEEP_TEXT, tone = BannerTone.Warn, actionLabel = "Wake and read", onAction = { reload(wake = true) },
                                    modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                            }
                            s is ProfileState.Ready -> serverItems(
                                s.view, hostName, usage, busy, restartAt?.let { ModelSettingsLogic.restartingText((now - it) / 1000) },
                                pending, rowErrors, now, routerBase, routerDraft, routerError, editing?.takeIf { it.router },
                                onStartAgain = ::startAgain,
                                onFullSize = ::fullSize,
                                onDismissAutofit = { presetAction("Dismissed", after = { reload() }) { api.dismissAutofit(hostId) } },
                                onOpen = ::open, onAct = ::act, onStartup = ::setStartup,
                                onRouterEdit = ::editRouter, onRouterReset = { routerEdits = emptyMap() },
                                onRouterApply = { confirm = MsConfirm.RouterApply },
                                onSaveEdit = ::savePresetEdit, onCancelEdit = ::cancelEdit,
                            )
                        }
                    }
                    if (host != null) savedPresetItems(saved?.let(ModelSettingsLogic::serverPresets), onSave = { presetAsk = PresetAsk.Save(null) },
                        onApply = { confirm = MsConfirm.SavedApply(it) }, onRename = { presetAsk = PresetAsk.Rename(it) },
                        onDelete = { presetAsk = PresetAsk.Delete(it) },
                        onEditValues = if (view != null && routerBase.isNotEmpty()) ({ p ->
                            startEdit(PresetEdit.Saved(p, router = true), ModelSettingsLogic.presetChanges(p.profile, routerBase, ModelSettingsLogic.ROUTER_KEYS))
                        }) else null)
                    if (host != null) hostItems(host, usage, profiled = hostId.isNotEmpty(), ninfer = g.ninfer, ::saveOption)
                    item(key = "adv-h") { CollapsibleSectionHeader("Advanced", advancedOpen, { advancedOpen = !advancedOpen }) }
                    if (advancedOpen) {
                        if (host != null) hostAdvancedItems(host, usage, profiled = hostId.isNotEmpty(), ninfer = g.ninfer, ::saveOption)
                        if (hostId.isNotEmpty() && view != null) historyItems(view, historyOpen) { historyOpen = !historyOpen }
                        if (hostId.isNotEmpty() && view != null) item(key = "forget-all") {
                            CardGroup("Fit history", footer = "The memory estimate relearns every model from its next starts.") {
                                ListRow("Forget all fit history…", danger = true, enabled = busy.isEmpty(),
                                    onClick = { confirm = MsConfirm.Forget("", "") })
                            }
                        }
                    }
                }
            }
        }
    }

    if (picking && groups != null) {
        ModelPickerSheet(groups, key, onDismiss = { picking = false }) { k ->
            picking = false
            if (k != key) route = k.route
        }
    }
    when (val a = presetAsk) {
        null -> {}
        is PresetAsk.Save -> NameDialog("Save preset", label = "Name", placeholder = "e.g. Long context", maxLength = 60,
            text = if (a.model != null) "This model's server settings as in the form, and its parallel slots and output cap."
            else "The whole server's settings (idle timers, models at once) and the host options.",
            onDismiss = { presetAsk = null }) { name ->
            presetAsk = null
            presetAction("Saved preset $name") {
                if (a.model != null) api.savePreset(presetHost, name, JsonObject(draft), model = a.model) else api.savePreset(presetHost, name, null)
            }
        }
        is PresetAsk.Rename -> NameDialog("Rename preset", initial = a.p.name, label = "Name", confirm = "Rename", maxLength = 60,
            onDismiss = { presetAsk = null }) { name ->
            presetAsk = null
            presetAction("Renamed") { api.renamePreset(presetHost, a.p.id, name) }
        }
        is PresetAsk.Delete -> ConfirmDialog("Delete preset ${a.p.name}?", "The settings in use stay as they are.", "Delete", danger = true,
            onDismiss = { presetAsk = null }) {
            presetAction("Deleted") { api.deletePreset(presetHost, a.p.id) }
        }
    }
    val v = view
    val k = pageModel
    val restartWord = if (v?.running == true) "Apply & restart" else "Apply"
    when (val c = confirm) {
        null -> {}
        MsConfirm.Fit -> ConfirmDialog("Test fit?", ModelSettingsLogic.FIT_CONFIRM, "Test fit", danger = false, onDismiss = { confirm = null }) { testFit() }
        is MsConfirm.Forget -> ConfirmDialog(ModelSettingsLogic.forgetTitle(c.key, c.name), ModelSettingsLogic.forgetText(c.key, c.name),
            "Forget", danger = true, onDismiss = { confirm = null }) { forget(c.key, c.name) }
        is MsConfirm.Apply -> if (v != null && k != null) {
            val body = ModelSettingsLogic.applyBody(v, k, draft, base)
            ConfirmDialog(if (v.running) "Apply and restart?" else "Apply?",
                ModelSettingsLogic.applyMessage(body, base, room?.room, v.running, c.anyway, restartSeconds) { ModelSettingsLogic.name(v, it) },
                if (c.anyway) "Apply anyway" else restartWord, danger = c.anyway, onDismiss = { confirm = null }) {
                post(body, { fitError = it }, after = { edits = emptyMap() })
            }
        } else confirm = null
        MsConfirm.RouterApply -> if (v != null) {
            val body = ModelSettingsLogic.changes(routerDraft, routerBase)
            ConfirmDialog(if (v.running) "Apply and restart?" else "Apply?",
                ModelSettingsLogic.describe(body, routerBase) + "\n\n" + ModelSettingsLogic.restartText(v.running, restartSeconds),
                restartWord, onDismiss = { confirm = null }) {
                post(body, { routerError = it }, after = { routerEdits = emptyMap() })
            }
        } else confirm = null
        is MsConfirm.BuiltinApply -> if (v != null && k != null) {
            val diff = ModelSettingsLogic.presetChanges(c.p.profile, base, ModelSettingsLogic.MODEL_KEYS)
            val body = ModelSettingsLogic.applyBody(v, k, base + diff.prof(), base)
            ConfirmDialog("Apply preset ${c.p.name}?",
                if (diff.isEmpty()) ModelSettingsLogic.presetApplyText(diff, base, v.running, restartSeconds)
                else ModelSettingsLogic.applyMessage(body, base, null, v.running, anyway = false, seconds = restartSeconds) { ModelSettingsLogic.name(v, it) },
                if (diff.isEmpty()) "OK" else restartWord, onDismiss = { confirm = null }) {
                if (diff.isNotEmpty()) post(body, { fitError = it }, after = { edits = emptyMap() })
            }
        } else confirm = null
        is MsConfirm.BuiltinReset -> if (k != null) {
            ConfirmDialog("Reset ${c.p.name} to default?", "Its built-in values come back: " +
                ModelSettingsLogic.profileText(c.p.defaultProfile).ifEmpty { "the defaults" } + ". The settings in use stay as they are.",
                "Reset", onDismiss = { confirm = null }) {
                presetAction("Reset ${c.p.name}", after = { reload() }) { api.resetBuiltinPreset(hostId, c.p.id, k) }
            }
        } else confirm = null
        is MsConfirm.SavedApply -> {
            val server = c.p.scope != "model"
            val b = if (server) routerBase else base
            val diff = ModelSettingsLogic.presetChanges(c.p.profile, b, if (server) ModelSettingsLogic.ROUTER_KEYS else null)
            ConfirmDialog("Apply preset ${c.p.name}?", ModelSettingsLogic.presetApplyText(diff, b, v?.running == true, restartSeconds, options = server),
                if (diff.isNotEmpty() && v?.running == true) "Apply & restart" else "Apply", onDismiss = { confirm = null }) {
                presetAction("Applied ${c.p.name}", after = {
                    if (diff.isNotEmpty() && v?.running == true) restarted()
                    data.reload(); reload()
                }) { api.applyPreset(presetHost, c.p.id) }
            }
        }
    }
}

private const val RESTART_PREFS = "outis_model_settings"
private const val RESTART_KEY = "restart_seconds_"
/** A restart never seen in this many fast polls: not measured. */
private const val RESTART_UNSEEN_POLLS = 3

private fun JsonObject.prof(): Profile = mapNotNull { (k, v) -> (v as? JsonPrimitive)?.let { k to it } }.toMap()

/** Endpoints, their models (enabled endpoints, read in parallel; a failing one lists none) and the hosts view. */
private data class ModelData(val endpoints: List<EndpointRow>, val models: Map<String, List<EndpointModel>>, val hosts: HostsView)

private suspend fun loadModelData(api: AdminApi): ModelData = coroutineScope {
    val hosts = async { api.hosts() }
    val endpoints = api.endpoints()
    val models = endpoints.filter { it.enabled }
        .map { e -> async { e.id to attempt { api.models(e.id).first }.getOrDefault(emptyList()) } }
        .awaitAll().toMap()
    ModelData(endpoints, models, hosts.await())
}

/** The model picker: search, then one section per endpoint (static/js/models/picker.js layout). */
@Composable
private fun ModelPickerSheet(groups: List<PickerGroup>, current: ModelKey?, onDismiss: () -> Unit, onPick: (ModelKey) -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    OutisSheet(onDismiss = onDismiss, title = "Model", scrollable = false) {
        SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search models")
        val shown = ModelPickerLogic.filter(groups, q)
        LazyColumn(Modifier.heightIn(max = 560.dp)) {
            shown.forEach { g ->
                item(key = "h-${g.endpointId}") { SectionHeader(g.name + if (g.local) " (local)" else " (cloud)", count = g.models.size) }
                g.serverKey?.let { sk ->
                    item(key = "s-${g.endpointId}") {
                        ListRow("Server", subtitle = ModelPickerLogic.SERVER_ROW, selected = sk == current, divider = true, onClick = { onPick(sk) })
                    }
                }
                cardItems(g.models, key = { "m-${it.key.route}" }) { m ->
                    ListRow(
                        m.name,
                        subtitle = m.key.model.takeIf { it != m.name },
                        meta = if (m.row.on) null else "hidden",
                        selected = m.key == current,
                        divider = true,
                        onClick = { onPick(m.key) },
                    )
                }
            }
            if (shown.isEmpty()) item(key = "empty") { ListRow("No models match.") }
        }
    }
}

private sealed interface MsConfirm {
    data object Fit : MsConfirm
    data class Apply(val anyway: Boolean) : MsConfirm
    data object RouterApply : MsConfirm
    data class BuiltinApply(val p: BuiltinPreset) : MsConfirm
    data class BuiltinReset(val p: BuiltinPreset) : MsConfirm
    data class SavedApply(val p: SavedPreset) : MsConfirm
    /** Forget fit history of [key] ("" = every model). */
    data class Forget(val key: String, val name: String) : MsConfirm
}

private sealed interface PresetAsk {
    /** [model] null = a server preset. */
    data class Save(val model: String?) : PresetAsk
    data class Rename(val p: SavedPreset) : PresetAsk
    data class Delete(val p: SavedPreset) : PresetAsk
}

/** A preset whose values the form holds ("Editing preset <name>"); [router] = the Server page's router keys. */
private sealed interface PresetEdit {
    val name: String
    val router: Boolean
    data class Builtin(val p: BuiltinPreset) : PresetEdit {
        override val name: String get() = p.name
        override val router: Boolean get() = false
    }
    data class Saved(val p: SavedPreset, override val router: Boolean) : PresetEdit {
        override val name: String get() = p.name
    }
}

/** Server page: saved server presets: Apply / Edit values / Rename / Delete per row, Save current. */
private fun androidx.compose.foundation.lazy.LazyListScope.savedPresetItems(
    rows: List<SavedPreset>?,
    onSave: () -> Unit,
    onApply: (SavedPreset) -> Unit,
    onRename: (SavedPreset) -> Unit,
    onDelete: (SavedPreset) -> Unit,
    onEditValues: ((SavedPreset) -> Unit)? = null,
) {
    item(key = "saved-presets") {
        CardGroup("Server presets", count = rows?.size, action = { LinkButton("Save current…", onClick = onSave) },
            footer = "The whole server's settings (idle timers, models at once) and the host options under a name. Each model's page has its own presets.") {
            when {
                rows == null -> ListRow("Loading presets")
                rows.isEmpty() -> ListRow("No server presets yet", subtitle = "Save current… keeps these settings under a name.")
                else -> rows.forEachIndexed { i, p ->
                    PresetRow(p.name, p.summary.ifEmpty { "host options only" }, divider = i < rows.size - 1) {
                        LinkButton("Apply", onClick = { onApply(p) })
                        if (onEditValues != null) LinkButton("Edit", onClick = { onEditValues(p) })
                        LinkButton("Rename", onClick = { onRename(p) })
                        LinkButton("Delete", onClick = { onDelete(p) }, danger = true)
                    }
                }
            }
        }
    }
}

/** A preset row: name and summary, its actions below (room for four on a phone). */
@Composable
private fun PresetRow(title: String, subtitle: String, divider: Boolean, actions: @Composable androidx.compose.foundation.layout.FlowRowScope.() -> Unit) {
    Column {
        ListRow(title, subtitle = subtitle)
        androidx.compose.foundation.layout.FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.sm), content = actions)
        if (divider) androidx.compose.material3.HorizontalDivider(color = MaterialTheme.colorScheme.divider)
    }
}

/** "Editing preset <name>" with Save preset / Cancel. */
@Composable
private fun EditingBar(e: PresetEdit, onSave: () -> Unit, onCancel: () -> Unit) {
    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        Banner("Editing preset ${e.name}: the form holds its values; Save preset keeps them, nothing is applied.", tone = BannerTone.Info)
        androidx.compose.foundation.layout.Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Save preset", onClick = onSave, small = true)
            GhostButton("Cancel", onClick = onCancel, small = true)
        }
    }
}

/** One model's line: its state (or what was just asked, with elapsed seconds), its detail and the valid actions. */
@Composable
private fun ModelStateBlock(
    v: ProfileView, k: String, usage: HostUsage, p: PendingLoad?, err: String?, now: Long, enabled: Boolean,
    title: String, onClick: (() -> Unit)?, divider: Boolean, onAct: (String, ModelAction) -> Unit,
) {
    val line = ModelSettingsLogic.stateLine(v, k, usage)
    val bad = line.bad
    val word = p?.let { ModelSettingsLogic.pendingLine(it, now) } ?: line.word
    val sub = listOfNotNull(
        word.takeIf { title != word },
        ModelSettingsLogic.startBadge(v, k),
        line.detail.takeIf { p == null },
    ).joinToString(" · ")
    Column {
        ListRow(title, subtitle = sub.ifEmpty { null }, danger = bad && p == null,
            chevron = onClick != null, onClick = onClick, subtitleLines = 4)
        if (err != null) Text(err, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
            modifier = Modifier.padding(horizontal = Space.md))
        val acts = ModelSettingsLogic.actions(v, k, pending = p != null)
        if (acts.isNotEmpty()) androidx.compose.foundation.layout.FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.sm)) {
            acts.forEach { a -> LinkButton(a.label, onClick = { onAct(k, a) }, enabled = enabled) }
        }
        if (divider) androidx.compose.material3.HorizontalDivider(color = MaterialTheme.colorScheme.divider)
    }
}

/** A model page's state on the server (NInfer catalogue model). */
private fun androidx.compose.foundation.lazy.LazyListScope.modelStateItem(
    v: ProfileView, k: String, usage: HostUsage, p: PendingLoad?, err: String?, now: Long, restarting: String?, enabled: Boolean,
    onAct: (String, ModelAction) -> Unit,
) {
    item(key = "model-state") {
        CardGroup("On the server") {
            if (restarting != null) Banner(restarting, tone = BannerTone.Warn, modifier = Modifier.padding(Space.md))
            ModelStateBlock(v, k, usage, p, err, now, enabled, title = p?.let { ModelSettingsLogic.pendingLine(it, now) }
                ?: ModelSettingsLogic.stateLine(v, k, usage).word, onClick = null, divider = false, onAct = onAct)
        }
    }
}

/** The Server page: status, the models, the router keys, the last start. */
private fun androidx.compose.foundation.lazy.LazyListScope.serverItems(
    v: ProfileView,
    hostName: String,
    usage: HostUsage,
    busy: String,
    restarting: String?,
    pending: Map<String, PendingLoad>,
    rowErrors: Map<String, String>,
    now: Long,
    routerBase: Profile,
    routerDraft: Profile,
    routerError: String?,
    editing: PresetEdit?,
    onStartAgain: () -> Unit,
    onFullSize: () -> Unit,
    onDismissAutofit: () -> Unit,
    onOpen: (String) -> Unit,
    onAct: (String, ModelAction) -> Unit,
    onStartup: (String) -> Unit,
    onRouterEdit: (Profile) -> Unit,
    onRouterReset: () -> Unit,
    onRouterApply: () -> Unit,
    onSaveEdit: () -> Unit,
    onCancelEdit: () -> Unit,
) {
    val status = ModelSettingsLogic.status(v, hostName, restarting != null)
    item(key = "status") {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Banner(status.text, tone = when (status.state) { "running" -> BannerTone.Success; "failed" -> BannerTone.Error; "restarting" -> BannerTone.Warn; else -> BannerTone.Info })
            if (restarting != null) Banner(restarting, tone = BannerTone.Warn)
            if (ModelSettingsLogic.canStartAgain(v)) {
                PrimaryButton("Start again", onClick = onStartAgain, enabled = busy.isEmpty(), loading = busy == "start", small = true)
            }
            v.autofit?.let { a ->
                Banner(ModelSettingsLogic.autofitText(a), tone = if (a.state == "gave_up") BannerTone.Error else BannerTone.Warn,
                    actionLabel = when (a.state) { "reduced" -> "Try full size again"; "gave_up" -> "Dismiss"; else -> null },
                    onAction = when (a.state) { "reduced" -> onFullSize; "gave_up" -> onDismissAutofit; else -> null })
            }
            if (v.phase?.restartPending == true) Banner(ModelSettingsLogic.RESTART_PENDING_TEXT, tone = BannerTone.Warn)
            if (v.problems.isNotEmpty()) Banner("profile.json on the GPU machine: " + v.problems.joinToString("; "), tone = BannerTone.Error)
        }
    }
    if (ModelSettingsLogic.showStartup(v)) item(key = "startup") {
        val pin = ModelSettingsLogic.startPin(v)
        val opts = ModelSettingsLogic.startupOptions(v)
        CardGroup("Starts with", footer = ModelSettingsLogic.startupText(v) + "; a settings change keeps the loaded model loaded") {
            opts.forEachIndexed { i, (value, label) ->
                RadioRow(label, selected = value == pin, onClick = { if (value != pin) onStartup(value) }, enabled = busy.isEmpty(),
                    divider = i < opts.size - 1)
            }
        }
    }
    val keys = ModelSettingsLogic.catalogueKeys(v)
    if (keys.isNotEmpty()) item(key = "models") {
        CardGroup("Models", count = keys.size, footer = "Open a model for its own settings and presets.") {
            keys.forEachIndexed { i, k ->
                ModelStateBlock(v, k, usage, pending[k], rowErrors[k], now, busy.isEmpty(), title = ModelSettingsLogic.row(v, k)?.alias ?: k,
                    onClick = { onOpen(k) }, divider = i < keys.size - 1, onAct = onAct)
            }
        }
    }
    val fields = ModelSettingsLogic.ROUTER_FIELDS.filter { routerBase[it.key] != null }
    if (fields.isNotEmpty()) {
        if (editing != null) item(key = "router-editing") { EditingBar(editing, onSaveEdit, onCancelEdit) }
        item(key = "router") {
            val changed = ModelSettingsLogic.changedKeys(routerDraft, routerBase).isNotEmpty()
            CardGroup("Whole server", footer = "One value for every model. Applying restarts the server.") {
                ProfileFields(routerBase, routerDraft, v.limits, emptyList(), emptyList(), fields, onRouterEdit, { true })
                if (routerError != null) Text(routerError, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(horizontal = Space.md))
                if (editing == null) ButtonRow {
                    GhostButton("Reset", onClick = onRouterReset, enabled = changed && busy.isEmpty(), small = true)
                    PrimaryButton(if (v.running) "Apply & restart" else "Apply", onClick = onRouterApply, enabled = changed && busy.isEmpty(),
                        loading = busy == "apply", small = true)
                }
            }
        }
    }
    item(key = "last") {
        CardGroup("Last start") {
            ListRow(ModelSettingsLogic.lastLine(v.memory), subtitleLines = 6)
        }
    }
}

/** A model page's server settings: presets, the form, the estimate, Test fit and Apply, its last load. */
private fun androidx.compose.foundation.lazy.LazyListScope.modelProfileItems(
    v: ProfileView,
    k: String,
    base: Profile,
    draft: Profile,
    room: RoomAnswer?,
    stale: Boolean,
    busy: String,
    fit: Pair<Profile, ProfileMemory>?,
    fitError: String?,
    editing: PresetEdit?,
    builtins: List<BuiltinPreset>,
    savedRows: List<SavedPreset>?,
    advancedOpen: Boolean,
    onAdvanced: () -> Unit,
    onEdit: (Profile) -> Unit,
    onReset: () -> Unit,
    onFit: () -> Unit,
    onApply: (Boolean) -> Unit,
    onBuiltinApply: (BuiltinPreset) -> Unit,
    onBuiltinEdit: (BuiltinPreset) -> Unit,
    onBuiltinReset: (BuiltinPreset) -> Unit,
    onSavedApply: (SavedPreset) -> Unit,
    onSavedEdit: (SavedPreset) -> Unit,
    onRename: (SavedPreset) -> Unit,
    onDelete: (SavedPreset) -> Unit,
    onSaveNew: () -> Unit,
    onSaveEdit: () -> Unit,
    onCancelEdit: () -> Unit,
) {
    val limits = ModelSettingsLogic.formLimits(v, k)
    val kv = ModelSettingsLogic.kvDtypes(v, k)
    val inactive = if (k == ModelSettingsLogic.startupModel(v)) v.inactiveKeys else emptyList()
    val offered = ModelSettingsLogic.FIELDS.filter { ModelSettingsLogic.offered(v, k, it.key) }
    val has = { key: String -> (draft[key] != null || base[key] != null) && ModelSettingsLogic.offered(v, k, key) }
    item(key = "model-server-h") { SectionHeader("Server settings · $k") }
    item(key = "model-presets") {
        val rows = savedRows.orEmpty()
        CardGroup("Presets", count = builtins.size + rows.size, action = { LinkButton("Save current…", onClick = onSaveNew) },
            footer = "Apply writes a preset (it restarts the server); Edit fills the form with its values to change them.") {
            if (builtins.isEmpty() && rows.isEmpty()) ListRow(if (savedRows == null) "Loading presets" else "No presets for this model yet")
            builtins.forEachIndexed { i, p ->
                PresetRow(p.name, p.summary.ifEmpty { p.label } + if (p.edited) " · edited" else "", divider = i < builtins.size - 1 || rows.isNotEmpty()) {
                    LinkButton("Apply", onClick = { onBuiltinApply(p) }, enabled = busy.isEmpty())
                    LinkButton("Edit", onClick = { onBuiltinEdit(p) })
                    if (p.edited) LinkButton("Reset to default", onClick = { onBuiltinReset(p) })
                }
            }
            rows.forEachIndexed { i, p ->
                PresetRow(p.name, p.summary.ifEmpty { "this model's overrides only" }, divider = i < rows.size - 1) {
                    LinkButton("Apply", onClick = { onSavedApply(p) }, enabled = busy.isEmpty())
                    LinkButton("Edit", onClick = { onSavedEdit(p) })
                    LinkButton("Rename", onClick = { onRename(p) })
                    LinkButton("Delete", onClick = { onDelete(p) }, danger = true)
                }
            }
        }
    }
    if (editing != null) item(key = "model-editing") { EditingBar(editing, onSaveEdit, onCancelEdit) }
    item(key = "fields") {
        CardGroup("Settings of $k", footer = if (editing == null) "Fields only fill the form; Apply writes them." else null) {
            val vision = ModelSettingsLogic.bool(draft, "vision")
            if (draft["vision"] != null) SwitchRow(
                "Vision (image input)" + if (base["vision"] != draft["vision"]) " · changed" else "", vision,
                { onEdit(draft + ("vision" to JsonPrimitive(it))) },
                subtitle = ModelSettingsLogic.visionHelp(vision), divider = true,
            )
            ProfileFields(base, draft, limits, kv, inactive, offered.filter { !it.advanced }, onEdit, has,
                ModelSettingsLogic.row(v, k)?.family in ModelSettingsLogic.PER_LANE_FAMILIES)
        }
    }
    item(key = "model-adv-h") { CollapsibleSectionHeader("Advanced settings of $k", advancedOpen, onAdvanced) }
    if (advancedOpen) item(key = "adv-fields") {
        CardGroup(null) {
            ProfileFields(base, draft, limits, kv, inactive, offered.filter { it.advanced }, onEdit, has)
        }
    }
    item(key = "meter") {
        val changed = ModelSettingsLogic.changedKeys(draft, base).isNotEmpty()
        val gate = ModelSettingsLogic.gate(room, stale, changed, busy.isNotEmpty())
        val r = room?.room
        CardGroup("GPU memory (estimate)") {
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                when {
                    room == null -> Text(RoomEstimateLogic.headline(null), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.muted)
                    r == null -> Text(room.error ?: "No estimate.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                    else -> RoomEstimateBar(r, stale)
                }
                if (r != null && RoomEstimateLogic.verdict(r) == "wont_fit") Text(ModelSettingsLogic.overText(r),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                r?.hostRam?.takeIf { it.warn }?.let {
                    Text(it.text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
                if (gate.applyHint.isNotEmpty() && changed && editing == null && !gate.showAnyway) Text(gate.applyHint, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                when {
                    busy == "fit" -> Text(ModelSettingsLogic.FIT_RUNNING, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    fitError != null -> Text(fitError, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                    fit != null -> Text(ModelSettingsLogic.fitText(fit.second, fit.first == draft), style = MaterialTheme.typography.bodySmall,
                        color = if (fit.second.fits == true) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.error)
                }
            }
            if (editing == null) ButtonRow {
                GhostButton("Test fit", onClick = onFit, enabled = gate.fit, loading = busy == "fit", small = true)
                GhostButton("Reset", onClick = onReset, enabled = changed && busy.isEmpty(), small = true)
                if (gate.showAnyway) DangerButton("Apply anyway", onClick = { onApply(true) }, enabled = gate.anyway, small = true)
                PrimaryButton(if (v.running) "Apply & restart" else "Apply", onClick = { onApply(false) }, enabled = gate.apply, loading = busy == "apply", small = true)
            }
        }
    }
    val mem = ModelSettingsLogic.row(v, k)?.memory ?: v.memory.takeIf { k == ModelSettingsLogic.startupModel(v) }
    item(key = "last") {
        CardGroup("Last start or load") {
            ListRow(ModelSettingsLogic.lastLine(mem), subtitleLines = 6)
        }
    }
}


/** Max context: a slider in 1024-token steps (the web's range), snapped to the field's step on release. */
@Composable
private fun ContextSlider(draft: Profile, lim: FieldLimit, onSet: (Int) -> Unit) {
    val cur = ModelSettingsLogic.int(draft, "max_context") ?: lim.min
    var pos by remember(cur) { mutableStateOf(cur.toFloat()) }
    val c = MaterialTheme.colorScheme
    Slider(
        value = pos.coerceIn(lim.min.toFloat(), lim.max.toFloat()),
        onValueChange = { pos = it },
        onValueChangeFinished = {
            val stepped = lim.min + ((pos - lim.min) / 1024f).toInt() * 1024
            onSet(ModelSettingsLogic.snap(stepped.toString(), lim, cur))
        },
        valueRange = lim.min.toFloat()..lim.max.toFloat(),
        modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Max context slider" },
        colors = SliderDefaults.colors(thumbColor = c.accent, activeTrackColor = c.accent, inactiveTrackColor = c.divider),
    )
}

/** A number field that snaps and commits on Done or when it loses focus (the web snaps on change). */
@Composable
private fun ProfileNumberField(label: String, value: Int?, help: String, onCommit: (String) -> Unit) {
    val shown = value?.toString().orEmpty()
    var text by remember(shown) { mutableStateOf(shown) }
    var focused by remember { mutableStateOf(false) }
    fun commit() { if (text != shown) onCommit(text) }
    OutisTextField(
        text, { text = it.filter(Char::isDigit).take(9) },
        modifier = Modifier.fillMaxWidth().onFocusChanged { f -> if (focused && !f.isFocused) commit(); focused = f.isFocused },
        label = label, supportingText = help,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { commit() }),
    )
}

/** The model's own settings (`PATCH /api/model-endpoints/{id}/models`), saved at once; cloud and local alike. */
private fun androidx.compose.foundation.lazy.LazyListScope.modelItems(
    m: PickerModel, usage: HostUsage, roles: List<String>, onRoles: () -> Unit,
    onShownList: () -> Unit, onSave: (JsonObject, (EndpointModel) -> EndpointModel) -> Unit, hostSlots: Int? = null,
    serverLanes: Boolean = false,
) {
    val r = m.row
    item(key = "model-main") {
        CardGroup("Settings") {
            ListRow("Shown in pickers", subtitle = if (r.on) "yes: chats and roles can pick it · change in the list" else "no: hidden from the model picker · change in the list",
                chevron = true, divider = true, onClick = onShownList)
            Column(Modifier.padding(Space.md)) {
                TextOption("Name", r.alias, hint = "Shown in the model pickers instead of the id. Empty = the id.") { a ->
                    onSave(JsonObject(mapOf("aliases" to JsonObject(mapOf(r.id to JsonPrimitive(a)))))) { it.copy(alias = a) }
                }
            }
        }
    }
    item(key = "model-tools") {
        CardGroup("Tools") {
            AdminParse.TOOL_MODES.forEachIndexed { i, (v, label) ->
                RadioRow(label, r.toolMode == v, {
                    onSave(JsonObject(mapOf("model_tool_modes" to JsonObject(mapOf(r.id to JsonPrimitive(v)))))) { it.copy(toolMode = v) }
                }, divider = i < AdminParse.TOOL_MODES.size - 1)
            }
        }
    }
    val think = AdminParse.thinkingChoices(r)
    if (think.size > 1) item(key = "model-thinking") {
        CardGroup("Thinking default") {
            think.forEachIndexed { i, (v, label) ->
                RadioRow(label, r.reasoningDefault == v, {
                    onSave(JsonObject(mapOf("reasoning_defaults" to JsonObject(mapOf(r.id to JsonPrimitive(v)))))) { it.copy(reasoningDefault = v) }
                }, divider = i < think.size - 1)
            }
        }
    }
    item(key = "model-cap") {
        CardGroup("Max output tokens", footer = ModelSettingsLogic.outputCapHelp(usage)) {
            SwitchRow("No cap", r.outputCapNone, { on ->
                onSave(ModelSettingsLogic.noCapBody(r.id, on)) { it.copy(outputCapNone = on, outputCap = 0) }
            }, subtitle = ModelSettingsLogic.noCapHelp(r.outputCapNone, m.hostId != null), divider = true)
            if (!r.outputCapNone) Column(Modifier.padding(Space.md)) {
                CapField("Max output tokens", r.outputCap, usage) { cap ->
                    onSave(ModelSettingsLogic.capBody(r.id, cap)) { it.copy(outputCap = cap, outputCapNone = false) }
                }
            }
        }
    }
    if (m.hostId != null && !serverLanes) item(key = "model-slots") {
        CardGroup("Parallel slots", footer = "Requests Outis sends to this model at once. Empty = inherit the server's concurrent requests.",
            action = if (r.parallelSlots > 0) ({ LinkButton("Use server value", onClick = {
                onSave(ModelSettingsLogic.slotsBody(r.id, 0)) { it.copy(parallelSlots = 0) }
            }) }) else null) {
            Column(Modifier.padding(Space.md)) {
                SlotsField(r.parallelSlots, hostSlots, usage) { n ->
                    onSave(ModelSettingsLogic.slotsBody(r.id, n)) { it.copy(parallelSlots = n) }
                }
            }
        }
    }
    if (usage.sampling.isNotEmpty()) item(key = "model-sampling") {
        CardGroup("Generation", footer = "For chats and agent runs with this model. Empty = the server's own value. A temperature chosen in a chat comes first.") {
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                usage.sampling.forEach { s ->
                    SamplingInput(r, s) { v ->
                        onSave(ModelSettingsLogic.samplingBody(r.id, s, v)) {
                            it.copy(sampling = if (v == null) it.sampling - s.field else it.sampling + (s.field to v))
                        }
                    }
                }
            }
        }
    }
    item(key = "model-roles") {
        CardGroup("Roles", count = roles.size, action = { LinkButton("Roles", onClick = onRoles) }) {
            if (roles.isEmpty()) ListRow(ModelPickerLogic.NO_ROLES)
            else PillRow(contentPadding = PaddingValues(Space.md)) { roles.forEach { Pill(it) } }
        }
    }
}

/** The Server page's Chats card (`PATCH /api/model-hosts/{id}/options`), saved at once. */
private fun androidx.compose.foundation.lazy.LazyListScope.hostItems(h: HostRow, usage: HostUsage, profiled: Boolean, ninfer: Boolean, onOption: (String, JsonElement) -> Unit) {
    item(key = "use-cache") {
        val o = ModelPickerLogic.hostOptions(h)
        val on = ModelSettingsLogic.cacheWait(h)
        CardGroup("Chats", footer = "Saved at once · " + ModelPickerLogic.HOST_OPTIONS_FOOTER) {
            SwitchRow("Wait for room instead of dropping a cache", on, { onOption("cache_wait", JsonPrimitive(it)) },
                subtitle = ModelSettingsLogic.cacheHelp(on), divider = true)
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                if (!profiled) NumberOption("Context window (tokens)", o.contextWindow.toString(), 0..10_000_000, hint = "0 = ask the server") { onOption("context_window", JsonPrimitive(it)) }
                CommitNumberField("Longest wait (seconds)", ModelSettingsLogic.cacheWaitSeconds(h, usage),
                    "seconds before the request goes anyway (${usage.waitMin}–${usage.waitMax})", enabled = on) { raw ->
                    ModelSettingsLogic.waitValue(raw, usage)?.let { onOption("cache_wait_max_seconds", JsonPrimitive(it)) }
                }
                if (ninfer) AutoOnOff("Keep earlier thinking", o.preserveThinking, ModelPickerLogic.KEEP_THINKING_HELP) { onOption("preserve_thinking", JsonPrimitive(it)) }
            }
        }
    }
}

/** The Server page's Advanced host options (saved at once). */
private fun androidx.compose.foundation.lazy.LazyListScope.hostAdvancedItems(
    h: HostRow, usage: HostUsage, profiled: Boolean, ninfer: Boolean, onOption: (String, JsonElement) -> Unit,
) {
    item(key = "host-adv") {
        val o = ModelPickerLogic.hostOptions(h)
        CardGroup("Requests", footer = "Saved at once") {
            SwitchRow("No user message straight after a tool result", o.strictRoleOrder, { onOption("strict_role_order", JsonPrimitive(it)) },
                subtitle = "for a Mistral model on an OpenAI-compatible server such as vLLM", divider = true)
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                TextOption("Effort levels the server accepts", o.reasoningLevels, hint = "empty = detect") { onOption("reasoning_levels", JsonPrimitive(it)) }
                AutoOnOff("Thinking on quick tool turns (local Qwen)", o.qwenRouteThinking, ModelPickerLogic.QUICK_TURNS_HELP) { onOption("qwen_route_thinking", JsonPrimitive(it)) }
                if (!ninfer) CommitNumberField("Cache memory for all chats (tokens)", ModelSettingsLogic.kvPool(h), ModelSettingsLogic.KV_POOL_HELP) { raw ->
                    raw.trim().toIntOrNull()?.coerceIn(0, usage.kvPoolMax)?.let { onOption("kv_pool_tokens", JsonPrimitive(it)) }
                }
                if (!profiled) NumberOption("Largest image (tokens)", o.visionMaxTokens.toString(), 0..1_000_000,
                    hint = "a bigger image is shrunk to fit before sending (0 = send as given)") { onOption("vision_max_tokens", JsonPrimitive(it)) }
            }
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.historyItems(v: ProfileView, historyOpen: Boolean, onHistory: () -> Unit) {
    if (v.history.isNotEmpty()) {
        item(key = "history-h") { CollapsibleSectionHeader("History", historyOpen, onHistory, count = v.history.size) }
        if (historyOpen) item(key = "history") {
            OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                val rows = v.history.take(ModelSettingsLogic.HISTORY_SHOWN)
                rows.forEachIndexed { i, h ->
                    val (at, what, result) = ModelSettingsLogic.historyLine(h)
                    ListRow(what, subtitle = result, meta = at, danger = h.fits != true, divider = i < rows.size - 1)
                }
            }
        }
    }
}

/** Profile fields of [fields] against [base] (marked when changed, dimmed when [inactive]): enums as tabs, the context as slider + number, the rest numbers. */
@Composable
private fun ProfileFields(
    base: Profile, draft: Profile, limits: Map<String, FieldLimit>, kvDtypes: List<String>, inactive: List<String>,
    fields: List<ProfileField>, onEdit: (Profile) -> Unit, has: (String) -> Boolean, perLane: Boolean = false,
) {
    Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        fields.filter {
            if (it.kind == ProfileField.Kind.EMBEDDING) has("embedding_q4") || has("embedding_residency")
            else draft[it.key] != null || base[it.key] != null
        }.forEach { f ->
            val lim = limits[f.key]
            val dim = (f.key in inactive && base[f.key] == draft[f.key]) || ModelSettingsLogic.gated(draft, f.key)
            val changed = if (f.kind == ProfileField.Kind.EMBEDDING) ModelSettingsLogic.embeddingChoice(base) != ModelSettingsLogic.embeddingChoice(draft)
                else base[f.key] != draft[f.key]
            val label = f.label + (if (changed) " · changed" else "") + (if (dim) " · not used with these settings" else "")
            Column(Modifier.alpha(if (dim) 0.6f else 1f), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                when (f.kind) {
                    ProfileField.Kind.EMBEDDING -> {
                        val opts = ModelSettingsLogic.embeddingChoices(has)
                        val cur = ModelSettingsLogic.embeddingChoice(draft)
                        Text(label, style = MaterialTheme.typography.bodyMedium)
                        SegmentedTabs(opts.map { TabItem(it.second) }, opts.indexOfFirst { it.first == cur }.coerceAtLeast(0),
                            { i -> onEdit(draft + ModelSettingsLogic.embeddingKeys(opts[i].first, has)) })
                        Text(f.help, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                    ProfileField.Kind.BOOL -> SwitchRow(label, ModelSettingsLogic.bool(draft, f.key), { on -> onEdit(draft + (f.key to JsonPrimitive(on))) },
                        subtitle = f.help)
                    ProfileField.Kind.KV, ProfileField.Kind.ENUM -> {
                        val opts = (if (f.kind == ProfileField.Kind.KV) kvDtypes else lim?.values.orEmpty())
                            .ifEmpty { listOfNotNull(ModelSettingsLogic.word(draft, f.key)) }
                        val cur = ModelSettingsLogic.word(draft, f.key)
                        Text(label, style = MaterialTheme.typography.bodyMedium)
                        if (opts.isNotEmpty()) SegmentedTabs(opts.map { TabItem(it) }, opts.indexOf(cur).coerceAtLeast(0), { i -> onEdit(draft + (f.key to JsonPrimitive(opts[i]))) })
                        Text(f.help, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                    else -> {
                        if (f.kind == ProfileField.Kind.CONTEXT && lim != null && lim.max > lim.min) ContextSlider(draft, lim) { onEdit(draft + (f.key to JsonPrimitive(it))) }
                        ProfileNumberField(label, ModelSettingsLogic.int(draft, f.key), ModelSettingsLogic.help(f, draft, lim, perLane)) { raw ->
                            val n = ModelSettingsLogic.snap(raw, lim, ModelSettingsLogic.int(base, f.key))
                            onEdit(draft + (f.key to JsonPrimitive(n)))
                        }
                    }
                }
                if (f.more.isNotEmpty()) MoreText(f.key, f.more)
            }
        }
    }
}


/** A field's longer text behind More (web: the row's More fold). */
@Composable
private fun MoreText(key: String, text: String) {
    var open by remember(key) { mutableStateOf(false) }
    LinkButton(if (open) "Less" else "More", onClick = { open = !open })
    if (open) Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** Auto / On / Off as tabs with a help line. */
@Composable
private fun AutoOnOff(label: String, value: String, help: String, onPick: (String) -> Unit) {
    val modes = listOf("auto", "on", "off")
    Text(label, style = MaterialTheme.typography.bodyMedium)
    SegmentedTabs(modes.map { TabItem(humanise(it)) }, modes.indexOf(value).coerceAtLeast(0), { onPick(modes[it]) })
    Text(help, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** The bulk on / off list (Settings > Models, Shown in pickers). */
@Composable
private fun ShownListRow(onOpen: () -> Unit) {
    CardGroup("Shown in pickers") {
        ListRow("Shown in pickers", subtitle = ModelPickerLogic.SHOWN_LIST_ROW, chevron = true, onClick = onOpen)
    }
}

/** One model's Max output tokens: empty = Auto; commits on Done or focus loss when valid. */
@Composable
private fun CapField(label: String, cap: Int, usage: HostUsage, onCommit: (Int) -> Unit) {
    val shown = if (cap > 0) cap.toString() else ""
    var text by remember(shown) { mutableStateOf(shown) }
    var focused by remember { mutableStateOf(false) }
    val value = AdminParse.maxOutputValue(text, usage)
    fun commit() { if (text != shown && value != null) onCommit(value) }
    OutisTextField(
        text, { text = it.filter(Char::isDigit).take(7) },
        modifier = Modifier.fillMaxWidth().onFocusChanged { f -> if (focused && !f.isFocused) commit(); focused = f.isFocused },
        label = label, placeholder = "Auto",
        supportingText = if (cap > 0) "fixed: every request to this model" else "Auto",
        errorText = if (value == null) "${usage.outputCapMin} or more, or empty for Auto" else null,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { commit() }),
    )
}

/** One model's Parallel slots: empty = Auto (what the host reports); commits on Done or focus loss when valid. */
@Composable
private fun SlotsField(slots: Int, hostSlots: Int?, usage: HostUsage, onCommit: (Int) -> Unit) {
    val shown = if (slots > 0) slots.toString() else ""
    var text by remember(shown) { mutableStateOf(shown) }
    var focused by remember { mutableStateOf(false) }
    val value = ModelSettingsLogic.slotsValue(text, usage)
    fun commit() { if (text != shown && value != null) onCommit(value) }
    OutisTextField(
        text, { text = it.filter(Char::isDigit).take(3) },
        modifier = Modifier.fillMaxWidth().onFocusChanged { f -> if (focused && !f.isFocused) commit(); focused = f.isFocused },
        label = "Parallel slots", placeholder = "Auto",
        supportingText = ModelSettingsLogic.slotsHelp(slots, hostSlots),
        errorText = if (value == null) "1 to ${usage.modelSlotsMax}, or empty for Auto" else null,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { commit() }),
    )
}

/** One generation setting: empty = the server's own; commits on Done or focus loss when valid. */
@Composable
private fun SamplingInput(m: EndpointModel, s: SamplingField, onCommit: (Double?) -> Unit) {
    val set = m.sampling[s.field]
    val shown = set?.let(ModelSettingsLogic::samplingNumber).orEmpty()
    var text by remember(m.id, shown) { mutableStateOf(shown) }
    var focused by remember { mutableStateOf(false) }
    val value = ModelSettingsLogic.samplingValue(text, s)
    val valid = text.isBlank() || value != null
    fun commit() { if (text.trim() != shown && valid) onCommit(value) }
    Column {
        OutisTextField(
            text, { text = it.take(8) },
            modifier = Modifier.fillMaxWidth().onFocusChanged { f -> if (focused && !f.isFocused) commit(); focused = f.isFocused },
            label = s.label, placeholder = "Server", supportingText = ModelSettingsLogic.samplingHelp(m, s),
            enabled = set != null || s.field !in m.samplingUnused,
            errorText = if (valid) null else "${ModelSettingsLogic.samplingRange(s)}${if (s.whole) ", a whole number" else ""}, or empty",
            keyboardOptions = KeyboardOptions(keyboardType = if (s.min < 0) KeyboardType.Text else KeyboardType.Decimal, imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { commit() }),
        )
        if (set != null) LinkButton("Reset", onClick = { onCommit(null) })
    }
}

/** A whole-number field that commits on Done or focus loss. */
@Composable
private fun CommitNumberField(label: String, value: Int, help: String, enabled: Boolean = true, onCommit: (String) -> Unit) {
    val shown = value.toString()
    var text by remember(shown) { mutableStateOf(shown) }
    var focused by remember { mutableStateOf(false) }
    fun commit() { if (text != shown) onCommit(text) }
    OutisTextField(
        text, { text = it.filter(Char::isDigit).take(9) },
        modifier = Modifier.fillMaxWidth().onFocusChanged { f -> if (focused && !f.isFocused) commit(); focused = f.isFocused },
        label = label, supportingText = help, enabled = enabled,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { commit() }),
    )
}
