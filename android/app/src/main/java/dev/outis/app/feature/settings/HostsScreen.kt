package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.LoadState
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.serialization.json.JsonPrimitive

/**
 * Settings > Hosts (static/js/models/hosts.js, settings/admin.js Cloud APIs): host cards with Load / Unload /
 * Switch, Check, Settings (expands the card with the machine and connection: [HostSettingsPanel]), Disable / Enable,
 * Delete; Check now, Scan network, * Add host; the Cloud APIs list with Enable / Disable, Delete, Probe, Clear offline and Add cloud API.
 */
@Composable
fun HostsScreen(container: AppContainer, onBack: () -> Unit, openHost: String? = null, onModelSettings: (ModelKey) -> Unit = {}, tabRows: TabRows? = null) {
    val advancedOpen = remember { androidx.compose.runtime.mutableStateMapOf<String, Boolean>() }
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val hosts = rememberLoad(errorText = ::adminErrorText) { api.hosts() }
    val clouds = rememberLoad(errorText = ::adminErrorText) { api.endpoints().filter { !it.host } }
    var busy by remember { mutableStateOf<String?>(null) }
    var modelFor by remember { mutableStateOf<Pair<HostRow, HostModel>?>(null) }
    var deleting by remember { mutableStateOf<Pair<String, String>?>(null) }
    var deleteDeps by remember { mutableStateOf<List<String>>(emptyList()) }
    var scan by remember { mutableStateOf<List<DiscoveredHost>?>(null) }
    var scanning by remember { mutableStateOf(false) }
    var adding by remember { mutableStateOf<AddKind?>(null) }
    var addUrl by remember { mutableStateOf("") }
    var clearOffline by remember { mutableStateOf(false) }
    var expanded by rememberSaveable { mutableStateOf(openHost) }
    val list = rememberLazyListState()
    var scrolled by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(hosts.data != null) {
        val i = hosts.data?.hosts?.indexOfFirst { it.id == openHost } ?: -1
        if (!scrolled && i >= 0) { scrolled = true; list.scrollToItem(1 + (if (scan != null) 1 else 0) + i) }
    }

    fun reload() { hosts.reload(); clouds.reload() }
    fun askDelete(id: String, name: String) = scope.launch {
        deleteDeps = attempt { api.dependents(id) }.getOrDefault(emptyList())
        deleting = id to name
    }

    Scaffold(
        topBar = {
            OutisTopBar("Hosts", onBack = onBack, icon = SettingsIcons.Server) {
                LinkButton("Check now", onClick = {
                    busy = "all"
                    scope.launch {
                        attempt { api.hosts(refresh = true) }.onSuccess { hosts.data = it }.onFailure { snack.showSnackbar(it.userText()) }
                        busy = null
                    }
                }, enabled = busy == null)
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), state = list, contentPadding = PaddingValues(bottom = Space.xl)) {
            val h = hosts.data
            when {
                h == null && hosts.error != null -> item { ErrorState(hosts.error!!, hosts::reload) }
                h == null -> item { LoadingState(label = "Checking hosts") }
                else -> {
                    item {
                        ButtonRow(gutter = true) {
                            PrimaryButton("Add host", onClick = { addUrl = ""; adding = AddKind.HOST }, small = true)
                            GhostButton("Scan network", loading = scanning, enabled = !scanning, small = true, onClick = {
                                scanning = true
                                scope.launch {
                                    attempt { api.discover() }.onSuccess { scan = it }.onFailure { snack.showSnackbar(it.userText()) }
                                    scanning = false
                                }
                            })
                        }
                    }
                    scan?.let { found ->
                        item(key = "scan") {
                            CardGroup("Found on the network", count = found.size, action = { LinkButton("Hide", onClick = { scan = null }) }) {
                                if (found.isEmpty()) EmptyState("Nothing found.", body = "Model servers on this network answer on their usual ports.")
                                found.forEachIndexed { i, d ->
                                    val added = h.hosts.any { it.baseUrl.trimEnd('/') == d.baseUrl.trimEnd('/') }
                                    ListRow(
                                        d.baseUrl,
                                        subtitle = listOf(d.provider, "${d.models.size} models").filter(String::isNotBlank).joinToString(" · "),
                                        meta = if (added) "added" else null,
                                        trailing = if (added) null else ({ LinkButton("Add…", onClick = { addUrl = d.baseUrl; adding = AddKind.HOST }) }),
                                        divider = i < found.size - 1,
                                    )
                                }
                            }
                        }
                    }
                    if (h.hosts.isEmpty()) item { EmptyState("No hosts yet.", body = "Add a model server on your network (LM Studio, llama.cpp, Ollama, vLLM, ...).") }
                    items(h.hosts, key = { "h:" + it.id }) { host ->
                      Column {
                        HostCard(host, h, busy == host.id, expanded == host.id,
                            onModel = { m -> modelFor = host to m },
                            onCheck = {
                                busy = host.id
                                scope.launch {
                                    attempt { api.checkHost(host.id) }
                                        .onSuccess { r -> hosts.data = h.copy(hosts = h.hosts.map { if (it.id == r.id) r else it }); snack.showSnackbar("Checked") }
                                        .onFailure { snack.showSnackbar(it.userText()) }
                                    busy = null
                                }
                            },
                            onSettings = { expanded = if (expanded == host.id) null else host.id },
                            onToggle = { scope.act(snack, if (host.enabled) "Disabled" else "Enabled", ::reload) { api.setEndpointEnabled(host.id, !host.enabled) } },
                            onDelete = { askDelete(host.id, host.name) },
                        )
                        if (expanded == host.id) HostSettingsPanel(api, host, h, snack,
                            onHost = { row -> hosts.data = hosts.data?.let { d -> d.copy(hosts = d.hosts.map { if (it.id == row.id) row else it }) } },
                            onModel = onModelSettings)
                      }
                    }
                }
            }
            item(key = "cloud") { CloudApis(clouds, api, snack, onAdd = { addUrl = ""; adding = AddKind.CLOUD }, onDelete = { e ->
                if (e.offline) scope.act(snack, "Deleted", clouds::reload) { api.deleteEndpoint(e.id) } else askDelete(e.id, e.name)
            }, onClearOffline = { clearOffline = true }) }
            nativeTabRows(tabRows, advancedOpen)
        }
    }

    modelFor?.let { (host, m) ->
        val loaded = m.loaded || m.id in host.loaded
        val acts = buildList {
            if (loaded) add(SheetAction("Unload") { modelFor = null; hostAct(scope, api, snack, host, "unload", m.id, ::reload) })
            else {
                add(SheetAction("Load") { modelFor = null; hostAct(scope, api, snack, host, "load", m.id, ::reload) })
                add(SheetAction("Switch to") { modelFor = null; hostAct(scope, api, snack, host, "switch", m.id, ::reload) })
            }
        }
        val runtime = h0(hosts.data, host.runtime)
        val allowed = acts.filter {
            when (it.label) { "Unload" -> host.canUnload; "Load" -> host.canLoad; else -> host.canSwitch }
        }
        ActionSheet(m.display ?: m.id, allowed, { modelFor = null }) {
            if (allowed.size < acts.size) Text(
                "$runtime has no API to ${acts.filter { it !in allowed }.joinToString(" or ") { it.label.lowercase() }} a model here.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
            )
        }
    }
    deleting?.let { (id, name) ->
        val deps = if (deleteDeps.isEmpty()) "" else "\n\nThese roles use it and will be unset:\n" + deleteDeps.joinToString("\n") { "- $it" }
        ConfirmDialog("Delete", "Delete \"$name\"?$deps", "Delete", danger = true, onDismiss = { deleting = null }) {
            scope.act(snack, "Deleted", ::reload) { api.deleteEndpoint(id) }
        }
    }
    if (clearOffline) {
        val off = clouds.data.orEmpty().filter { it.offline }
        ConfirmDialog("Clear offline", "Remove ${off.size} offline endpoint${if (off.size == 1) "" else "s"}?", "Remove", danger = true, onDismiss = { clearOffline = false }) {
            scope.act(snack, "Removed ${off.size}", clouds::reload) { off.forEach { api.deleteEndpoint(it.id) } }
        }
    }
    adding?.let { kind ->
        AddEndpointSheet(kind, addUrl, hosts.data?.runtimes.orEmpty(), api, onDismiss = { adding = null }) { msg ->
            adding = null
            scope.launch { snack.showSnackbar(msg) }
            reload()
        }
    }
}

private fun h0(v: HostsView?, runtime: String): String = v?.runtimes?.firstOrNull { it.first == runtime }?.second ?: runtime.ifBlank { "This runtime" }

private fun hostAct(scope: kotlinx.coroutines.CoroutineScope, api: AdminApi, snack: SnackbarHostState, host: HostRow, action: String, model: String, after: () -> Unit) {
    val done = when (action) { "unload" -> "Unloaded $model"; else -> "Loaded $model" }
    scope.act(snack, done, after) { api.hostAction(host.id, action, model) }
}

@Composable
private fun HostCard(
    host: HostRow,
    view: HostsView,
    busy: Boolean,
    expanded: Boolean,
    onModel: (HostModel) -> Unit,
    onCheck: () -> Unit,
    onSettings: () -> Unit,
    onToggle: () -> Unit,
    onDelete: () -> Unit,
) {
    val tone = when (host.state) { "up" -> BadgeTone.Success; "waking" -> BadgeTone.Warn; "down", "error" -> BadgeTone.Error; else -> BadgeTone.Neutral }
    CardGroup(host.name, action = {
        if (!host.enabled) Badge("disabled", tone = BadgeTone.Neutral)
        Badge(host.stateLabel, tone = tone)
    }) {
        val runtime = view.runtimes.firstOrNull { it.first == host.runtime }?.second ?: host.runtime
        val facts = buildList {
            if (runtime.isNotBlank()) add(runtime)
            if (host.roles.isNotEmpty()) add(host.roles.joinToString(", ") { view.roleLabels[it] ?: humanise(it) })
            add(if (host.loaded.isEmpty()) "Nothing loaded" else "Loaded: " + host.loaded.joinToString(", "))
            val ctx = host.contextWindow.takeIf { it > 0 } ?: host.models.firstOrNull { it.loaded }?.contextLength
            ctx?.let { add("Context ${it / 1000}k" + if (host.contextWindow > 0) " (set)" else "") }
            if (host.slotsTotal != null) add("Slots ${host.slotsBusy ?: 0}/${host.slotsTotal}")
        }
        ListRow(host.baseUrl, subtitle = facts.joinToString(" · "), subtitleLines = 4, divider = true)
        (host.problem ?: host.error)?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(Space.md)) }
        host.models.forEach { m ->
            val loaded = m.loaded || m.id in host.loaded
            ListRow(
                m.display ?: m.id,
                subtitle = m.contextLength?.let { "${it / 1000}k ctx" },
                meta = if (loaded) "loaded" else null,
                enabled = host.enabled,
                chevron = true,
                divider = true,
                onClick = { onModel(m) },
            )
        }
        ButtonRow {
            GhostButton("Check", onClick = onCheck, loading = busy, enabled = !busy, small = true)
            GhostButton(if (expanded) "Hide settings" else "Settings", onClick = onSettings, small = true)
            GhostButton(if (host.enabled) "Disable" else "Enable", onClick = onToggle, small = true)
            DangerButton("Delete", onClick = onDelete, small = true)
        }
    }
}

@Composable
private fun CloudApis(
    l: LoadState<List<EndpointRow>>,
    api: AdminApi,
    snack: SnackbarHostState,
    onAdd: () -> Unit,
    onDelete: (EndpointRow) -> Unit,
    onClearOffline: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var probing by remember { mutableStateOf(false) }
    var selecting by remember { mutableStateOf<Set<String>?>(null) }
    var bulkConfirm by remember { mutableStateOf(false) }
    val list = l.data
    CardGroup("Cloud APIs", count = list?.size, action = {
        if (selecting == null) {
            if (!list.isNullOrEmpty()) LinkButton("Select", onClick = { selecting = emptySet() })
            LinkButton("Add", onClick = onAdd)
        } else {
            LinkButton("All", onClick = { selecting = list.orEmpty().map { it.id }.toSet() })
            LinkButton("Delete", enabled = selecting!!.isNotEmpty(), danger = true, onClick = { bulkConfirm = true })
            LinkButton("Cancel", onClick = { selecting = null })
        }
    }) {
        when {
            list == null && l.error != null -> ErrorState(l.error!!, l::reload)
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("No cloud APIs.", body = "Add OpenAI, Anthropic, OpenRouter or any OpenAI-compatible API.")
            selecting != null -> list.forEach { e ->
                val sel = selecting!!
                dev.outis.app.core.ui.components.CheckRow(e.name, e.id in sel, { on -> selecting = if (on) sel + e.id else sel - e.id }, subtitle = e.statusLabel, divider = true)
            }
            else -> list.forEach { e ->
                ListRow(
                    e.name,
                    subtitle = e.baseUrl + (e.fingerprint?.let { " (key $it)" } ?: "") + (e.pingError?.let { "\n$it" } ?: ""),
                    meta = e.statusLabel + if (!e.enabled) " · disabled" else "",
                    subtitleLines = 3,
                    divider = true,
                    trailing = {
                        LinkButton(if (e.enabled) "Disable" else "Enable", onClick = {
                            scope.act(snack, null, l::reload) { api.setEndpointEnabled(e.id, null) }
                        })
                        LinkButton("Delete", onClick = { onDelete(e) }, danger = true)
                    },
                )
            }
        }
        if (bulkConfirm) {
            val n = selecting.orEmpty().size
            ConfirmDialog("Delete", "Delete $n selected endpoint${if (n == 1) "" else "s"}?", "Delete", danger = true, onDismiss = { bulkConfirm = false }) {
                val ids = selecting.orEmpty()
                selecting = null
                scope.act(snack, "Deleted $n", l::reload) { ids.forEach { api.deleteEndpoint(it) } }
            }
        }
        if (!list.isNullOrEmpty() && selecting == null) ButtonRow {
            GhostButton("Probe", loading = probing, enabled = !probing, small = true, onClick = {
                probing = true
                scope.launch {
                    val sem = Semaphore(4)
                    val results = coroutineScope { list.map { e -> async { sem.withPermit { api.probe(e.id) } } }.awaitAll() }
                    val ok = results.count { it }
                    snack.showSnackbar(if (ok == results.size) "Probed ${results.size} endpoints" else "Probed $ok/${results.size} endpoints; ${results.size - ok} failed")
                    probing = false
                    l.reload()
                }
            })
            val off = list.count { it.offline }
            if (off > 0) GhostButton("Clear offline ($off)", onClick = onClearOffline, small = true)
        }
    }
}

enum class AddKind { HOST, CLOUD }

/** finishers.js:90-102 provider base URLs for "Add cloud API". */
private val CLOUD_PROVIDERS = listOf(
    "OpenAI" to "https://api.openai.com/v1",
    "Anthropic" to "https://api.anthropic.com/v1",
    "DeepSeek" to "https://api.deepseek.com/v1",
    "OpenRouter" to "https://openrouter.ai/api/v1",
    "Groq" to "https://api.groq.com/openai/v1",
    "Google Gemini" to "https://generativelanguage.googleapis.com/v1beta/openai",
    "xAI Grok" to "https://api.x.ai/v1",
    "Mistral" to "https://api.mistral.ai/v1",
    "Together AI" to "https://api.together.xyz/v1",
    "Ollama Cloud" to "https://ollama.com/v1",
    "NVIDIA" to "https://integrate.api.nvidia.com/v1",
    "Other" to "",
)

/**
 * Add host / Add cloud API: the fields of the `model_host` and cloud wizards (finishers.js:559-618),
 * as one form: Test, then Add (`POST /api/model-endpoints`, then the runtime option for a host).
 */
@Composable
private fun AddEndpointSheet(kind: AddKind, initialUrl: String, runtimes: List<Pair<String, String>>, api: AdminApi, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var provider by remember { mutableStateOf(CLOUD_PROVIDERS.first()) }
    var url by remember { mutableStateOf(initialUrl) }
    var name by remember { mutableStateOf("") }
    var key by remember { mutableStateOf("") }
    var runtime by remember { mutableStateOf("auto") }
    var image by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<Pair<String, Boolean>?>(null) }
    var working by remember { mutableStateOf(false) }
    val base = if (kind == AddKind.CLOUD && provider.second.isNotEmpty()) provider.second else url.trim()
    OutisSheet(onDismiss = onDismiss, title = if (kind == AddKind.HOST) "Add host" else "Add cloud API", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            if (kind == AddKind.CLOUD) {
                SectionHeader("Provider", gutter = Space.xs)
                CLOUD_PROVIDERS.forEach { p -> RadioRow(p.first, provider == p, { provider = p }) }
            }
            if (kind == AddKind.HOST || provider.second.isEmpty()) {
                OutisTextField(url, { url = it }, label = "Address", placeholder = "http://192.168.1.20:1234/v1", modifier = Modifier.fillMaxWidth(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
            }
            OutisTextField(name, { name = it }, label = "Name", placeholder = if (kind == AddKind.CLOUD) provider.first.takeIf { provider.second.isNotEmpty() } else "Optional", modifier = Modifier.fillMaxWidth())
            OutisTextField(key, { key = it }, label = if (kind == AddKind.HOST) "Token (optional)" else "API key", modifier = Modifier.fillMaxWidth(),
                visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
            if (kind == AddKind.HOST) {
                SectionHeader("Runtime", gutter = Space.xs)
                runtimes.ifEmpty { listOf("auto" to "Detect") }.forEach { (id, label) -> RadioRow(label, runtime == id, { runtime = id }) }
                SwitchRow("Image model host", image, { image = it }, subtitle = "Serves an image model (for the Image role).")
            }
            result?.let { (t, ok) -> Banner(t, tone = if (ok) BannerTone.Success else BannerTone.Error) }
            ButtonRow {
                GhostButton("Test", enabled = base.isNotBlank() && !working, small = true, onClick = {
                    working = true
                    scope.launch {
                        result = attempt {
                            if (kind == AddKind.HOST) api.testHost(base, key, runtime, name).let { it to it.startsWith("Up") }
                            else api.testCloud(base, key)
                        }.getOrElse { it.userText() to false }
                        working = false
                    }
                })
                PrimaryButton("Add", loading = working, enabled = base.isNotBlank() && !working && (kind == AddKind.HOST || key.isNotBlank()), small = true, onClick = {
                    working = true
                    scope.launch {
                        attempt {
                            if (kind == AddKind.HOST) {
                                val id = api.createEndpoint(
                                    mapOf("base_url" to base, "name" to name.trim(), "api_key" to key, "endpoint_kind" to "local",
                                        "model_type" to if (image) "image" else "", "skip_probe" to "false"),
                                )
                                if (id.isNotEmpty() && runtime != "auto") api.hostOption(id, "runtime", JsonPrimitive(runtime))
                            } else {
                                val needsModels = "openrouter.ai" in base || "ollama.com" in base
                                api.createEndpoint(
                                    buildMap {
                                        put("base_url", base); put("api_key", key); put("endpoint_kind", "api"); put("model_refresh_timeout", "30")
                                        put("name", name.trim().ifEmpty { provider.first.takeIf { provider.second.isNotEmpty() } ?: "" })
                                        put("model_refresh_mode", if ("generativelanguage" in base) "" else "auto")
                                        if (needsModels) put("require_models", "true") else put("skip_probe", "false")
                                    },
                                )
                            }
                        }.onSuccess { onDone(if (kind == AddKind.HOST) "Host added" else "Cloud API added") }
                            .onFailure { result = it.userText() to false }
                        working = false
                    }
                })
            }
        }
    }
}
