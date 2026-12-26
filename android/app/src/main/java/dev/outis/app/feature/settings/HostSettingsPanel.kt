package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SwitchRow
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive

/** One host's settings inside Settings > Hosts, shown under its card when Settings is tapped (web: the Settings >
 * Hosts side drawer, static/js/models/hostSettings.js): the machine's RAM / GPU (`GET .../profile`
 * `host_memory`, `memory`; control port only), keep awake, idle unload, token, the models it serves (each
 * opening its page in Settings > Models), and one closed Advanced group: runtime, control port, token variable,
 * wake proxy, wake timeout. Server and model options live in Settings > Models. */
@Composable
internal fun HostSettingsPanel(
    api: AdminApi,
    host: HostRow,
    view: HostsView,
    snack: SnackbarHostState,
    onHost: (HostRow) -> Unit,
    onModel: (ModelKey) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val hostId = host.id
    val port = ModelSettingsLogic.controlPort(host)
    var machine by remember { mutableStateOf<ProfileState?>(null) }
    var machineError by remember { mutableStateOf<String?>(null) }
    var machineTick by remember { mutableIntStateOf(0) }
    var wake by remember { mutableStateOf(false) }
    var advanced by remember { mutableStateOf(false) }

    LaunchedEffect(hostId, port, machineTick) {
        machine = null
        machineError = null
        if (port <= 0) return@LaunchedEffect
        val w = wake
        wake = false
        try {
            machine = api.profile(hostId, w)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            machineError = e.userText()
        }
    }

    fun put(key: String, v: JsonElement) = scope.launch {
        attempt { api.hostOption(hostId, key, v) }
            .onSuccess { row -> onHost(row); snack.showSnackbar("Saved") }
            .onFailure { snack.showSnackbar(it.userText()) }
    }

    Column {
        val o = host.options
        fun b(k: String) = (o[k] as? JsonPrimitive)?.content == "true"
        fun s(k: String) = (o[k] as? JsonPrimitive)?.content?.takeIf { it != "null" }.orEmpty()
        if (port > 0) {
            CardGroup("Machine") {
                val m = machine
                when {
                    machineError != null -> ErrorState(machineError!!, onRetry = { machineTick++ }, title = "Could not read the machine.")
                    m == null -> LoadingState(label = "Reading the machine")
                    m is ProfileState.Unsupported -> ListRow(m.message)
                    m is ProfileState.Asleep -> {
                        ListRow(ModelSettingsLogic.ASLEEP_MACHINE_TEXT)
                        ButtonRow { GhostButton("Wake and read", onClick = { wake = true; machineTick++ }, small = true) }
                    }
                    m is ProfileState.Ready -> {
                        ListRow("RAM", subtitle = ModelSettingsLogic.ramText(m.view.hostMemory) ?: "Not reported", divider = true)
                        ListRow("GPU", subtitle = ModelSettingsLogic.lastLine(m.view.memory), subtitleLines = 6)
                    }
                }
            }
        }
        CardGroup("Wake and sleep", footer = "0 = never.") {
            SwitchRow("Keep awake", b("keepalive"), { put("keepalive", JsonPrimitive(it)) })
            Column(Modifier.padding(Space.md)) {
                NumberOption("Unload when idle (minutes)", s("idle_unload_minutes"), 0..1440) { put("idle_unload_minutes", JsonPrimitive(it)) }
            }
        }
        CardGroup("Token", footer = "Stored: " + when (host.tokenSource) { "stored" -> "a token is saved"; "env" -> "from a variable"; else -> "none" }) {
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                TextOption("New token", "", secret = true) { put("api_key", JsonPrimitive(it)) }
                if (host.tokenSource == "stored") GhostButton("Remove token", small = true, onClick = { put("clear_api_key", JsonPrimitive(true)) })
            }
        }
        val models = ModelPickerLogic.hostModels(host)
        CardGroup("Models it serves", count = models.size, footer = "Each opens its page in Settings > Models.") {
            if (models.isEmpty()) ListRow("No models reported.")
            models.forEachIndexed { i, (key, name) ->
                ListRow(
                    name,
                    subtitle = key.model.takeIf { it != name },
                    meta = if (key.model in host.loaded) "loaded" else null,
                    chevron = true,
                    divider = i < models.size - 1,
                    onClick = { onModel(key) },
                )
            }
        }
        CollapsibleSectionHeader("Advanced", advanced, { advanced = !advanced })
        if (advanced) {
            CardGroup("Runtime", footer = "Detect is right almost always.") {
                view.runtimes.forEachIndexed { i, (id, label) ->
                    RadioRow(label, s("runtime").ifEmpty { "auto" } == id, { put("runtime", JsonPrimitive(id)) }, divider = i < view.runtimes.size - 1)
                }
            }
            CardGroup("Connection and wake", footer = "0 = off.") {
                SwitchRow("Wake proxy", b("wake_proxy"), { put("wake_proxy", JsonPrimitive(it)) },
                    subtitle = "behind a proxy that wakes the machine: a slow answer means waking, not down")
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                    NumberOption("Control port", s("control_port"), 0..65535,
                        hint = "the model server's control endpoint on this host's address (behind a wake proxy: the port it forwards to 1238; 0 = none); uses this host's token") {
                        put("control_port", JsonPrimitive(it))
                    }
                    TextOption("Token variable", s("api_key_env"), hint = "Starts with MODEL_HOST_ or ends in _MODEL_TOKEN; a stored token wins") { put("api_key_env", JsonPrimitive(it)) }
                    NumberOption("Wake timeout (seconds)", s("wake_timeout_seconds"), 0..1800, hint = "0 = the usual first-reply wait") { put("wake_timeout_seconds", JsonPrimitive(it)) }
                }
            }
        }
    }
}
