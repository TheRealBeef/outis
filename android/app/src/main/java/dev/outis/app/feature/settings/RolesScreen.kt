package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** models/roles.js EMPTY_LABEL / LOADED_LABEL: what an empty pick means. */
private val EMPTY_LABEL = mapOf(
    "main" to "Not set", "embeddings" to "Built-in embedder", "vision" to "Automatic (a vision model by name)",
    "image" to "Automatic (an image model by name)", "teacher" to "Off",
)
internal const val LOADED_LABEL = "Loaded model (primary host)"
private val LOADED_STATE = mapOf("loaded" to "Loaded", "sleeping" to "Loaded (asleep)", "loading" to "Loading", "startup" to "Startup model")

internal fun primaryAuto(p: PrimaryHost): String = p.automatic?.let { "Automatic ($it)" } ?: "No local host"

internal fun emptyLabel(r: RoleChain): String = if (r.followsLoaded) LOADED_LABEL else EMPTY_LABEL[r.role] ?: "Automatic"

/** "Loaded: inkling-2-mini" for a loaded-model state + id. */
internal fun loadedText(state: String?, model: String?): String =
    "${LOADED_STATE[state] ?: "Loaded"}: ${model.orEmpty().substringAfterLast('/')}"

/** models/roles.js OFF_SWITCH: the Vision / Image picker's Off entry is the role's on-off setting. */
internal object RoleSwitch {
    val KEYS = mapOf("vision" to "vision_enabled", "image" to "image_gen_enabled")
    const val OFF = "__off__"

    /** Vision is on unless set false; Image is off unless set true (src/settings/store.py defaults). */
    fun isOff(role: String, values: Map<String, kotlinx.serialization.json.JsonElement>): Boolean {
        val v = (values[KEYS[role] ?: return false] as? kotlinx.serialization.json.JsonPrimitive)?.content
        return if (role == "image") v != "true" else v == "false"
    }
}

/** models/roles.js `_statusHtml`: the role's effective model in words, and "via ..." when another serves it. */
internal fun roleStatus(r: RoleChain, labels: Map<String, String>, off: Boolean = false): Pair<String, String?> {
    if (off) return "Off" to null
    val eff = r.effective
    if (eff == null || eff.endpointId.isEmpty()) {
        return (if (r.role == "teacher") "Off" else if (r.role == "main") "Not set" else "Nothing available") to r.loaded?.note?.ifBlank { null }
    }
    if (eff.source == "loaded") {
        val where = listOf("on ${eff.endpointName.ifBlank { eff.endpointId }}", eff.note).filter { it.isNotBlank() }.joinToString("; ")
        return loadedText(eff.loadedState, eff.model) to where
    }
    val text = eff.model + (eff.endpointName.takeIf { it.isNotBlank() }?.let { " on $it" } ?: "")
    var via = if (eff.source != r.role && labels.containsKey(eff.source)) "via ${labels[eff.source]}" else null
    val cfg = r.configured
    if (cfg != null && !cfg.usable) via = "${cfg.endpointName.ifBlank { "its host" }} is ${cfg.state}" + (via?.let { ", $it" } ?: "")
    val skipped = r.loaded?.takeIf { !it.usable }?.note?.ifBlank { null }
    if (skipped != null) via = skipped + (via?.let { "; $it" } ?: "")
    return text to via
}

/**
 * Settings > Roles (static/js/models/roles.js): one row per role with its pick (host + model), the live
 * status, fallbacks (add, remove with Undo) and, for Embeddings, the change confirm and Re-index now.
 */
@Composable
fun RolesScreen(container: AppContainer, onBack: () -> Unit, tabRows: TabRows? = null) {
    val advancedOpen = remember { androidx.compose.runtime.mutableStateMapOf<String, Boolean>() }
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val roles = rememberLoad(errorText = ::adminErrorText) { api.roles() }
    val primary = rememberLoad(errorText = ::adminErrorText) { api.primaryHost() }
    var pickingPrimary by remember { mutableStateOf(false) }
    val endpoints = rememberLoad(errorText = ::adminErrorText) { api.endpoints().filter { it.enabled } }
    val settingsApi = remember { SettingsApi(container.api) }
    val values = rememberLoad(errorText = ::adminErrorText) { settingsApi.values() }
    fun off(role: String) = RoleSwitch.isOff(role, values.data.orEmpty())
    var picking by remember { mutableStateOf<Pair<RoleChain, Boolean>?>(null) }
    var embedChange by remember { mutableStateOf<Pair<String, String>?>(null) }
    var reindex by remember { mutableStateOf<ReindexStatus?>(null) }

    val pollLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(reindex?.running) {
        if (reindex == null) reindex = attempt { api.reindexStatus() }.getOrNull()
        val poll = dev.outis.app.core.platform.events.JobPoll(1500)
        while (reindex?.running == true) {
            poll.pause()
            dev.outis.app.core.ui.awaitResumed(pollLifecycle)
            reindex = attempt { api.reindexStatus() }.getOrNull()
        }
    }

    fun save(r: RoleChain, ep: String, model: String, fallbacks: List<Pair<String, String>>? = null, done: String? = "Saved", after: () -> Unit = {}) = scope.launch {
        attempt { api.saveRole(AdminParse.roleBody(r, ep, model, fallbacks)) }
            .onSuccess { roles.data = it; done?.let { d -> snack.showSnackbar(d) }; after() }
            .onFailure { snack.showSnackbar(it.userText()) }
    }

    Scaffold(
        topBar = { OutisTopBar("Roles", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            val list = roles.data
            when {
                list == null && roles.error != null -> item { ErrorState(roles.error!!, roles::reload) }
                list == null -> item { LoadingState(label = "Loading roles") }
                else -> {
                    val labels = list.associate { it.role to it.label }
                    primary.data?.let { ph ->
                        item(key = "primary") {
                            CardGroup("Primary host") {
                                ListRow(
                                    if (ph.picked) ph.name else primaryAuto(ph),
                                    subtitle = (if (ph.id.isEmpty()) "Unset roles use their older chain" else if (ph.loadedModel != null) loadedText(ph.loadedState, ph.loadedModel) else "Nothing known loaded") +
                                        "\nRoles left on \"$LOADED_LABEL\" use the model loaded here, so background work never swaps models.",
                                    subtitleLines = 4,
                                    chevron = true,
                                    onClick = { pickingPrimary = true },
                                )
                            }
                        }
                    }
                    items(list, key = { it.role }) { r ->
                        val isOff = off(r.role)
                        val (status, via) = roleStatus(r, labels, isOff)
                        CardGroup(r.label, action = {
                            Badge(status, tone = if (isOff || r.effective == null || r.effective.endpointId.isEmpty()) BadgeTone.Neutral else if (via != null && r.configured != null) BadgeTone.Warn else BadgeTone.Success)
                        }) {
                            ListRow(
                                if (isOff) "Off" else r.configured?.let { it.model + " on " + it.endpointName.ifBlank { it.endpointId } } ?: emptyLabel(r),
                                subtitle = listOfNotNull(via, r.help.takeIf { it.isNotBlank() }).joinToString("\n").ifBlank { null },
                                subtitleLines = 4,
                                chevron = true,
                                divider = r.hasFallbacks || r.role == "embeddings",
                                onClick = { picking = r to false },
                            )
                            if (r.hasFallbacks) {
                                SectionHeader("Fallbacks", gutter = Space.md)
                                PillRow(contentPadding = PaddingValues(start = Space.md, end = Space.md, top = Space.xs, bottom = Space.md)) {
                                    r.fallbacks.forEachIndexed { i, (ep, m) ->
                                        val name = endpoints.data?.firstOrNull { it.id == ep }?.name ?: ep
                                        Pill("${i + 1}. $m on $name", onRemove = {
                                            val before = r.fallbacks
                                            val cfg = r.configured
                                            save(r, cfg?.endpointId.orEmpty(), cfg?.model.orEmpty(), before.filterIndexed { j, _ -> j != i }, done = null) {
                                                scope.launch {
                                                    snack.undoable("Fallback removed") {
                                                        val now = roles.data?.firstOrNull { it.role == r.role } ?: r
                                                        save(now, cfg?.endpointId.orEmpty(), cfg?.model.orEmpty(), before, done = "Restored")
                                                    }
                                                }
                                            }
                                        })
                                    }
                                    Pill("Add", variant = PillVariant.Add, onClick = { picking = r to true })
                                }
                            }
                            if (r.role == "embeddings") {
                                val rx = reindex
                                rx?.takeIf { it.state != null }?.let { s ->
                                    Text(
                                        "Vectors: " + (if (s.running) "re-indexing" else s.state) + " · " +
                                            s.steps.joinToString(", ") { "${it.second} ${it.third}".trim() },
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.padding(horizontal = Space.md, vertical = Space.sm),
                                    )
                                }
                                ButtonRow {
                                    GhostButton("Re-index now", small = true, enabled = rx?.running != true, loading = rx?.running == true, onClick = {
                                        scope.launch {
                                            attempt { api.reindex("manual") }.onFailure { snack.showSnackbar(it.userText()) }
                                            reindex = attempt { api.reindexStatus() }.getOrNull()
                                        }
                                    })
                                }
                            }
                        }
                    }
                    tabRows?.let { t ->
                        val skip = t.keys.filter { t.vm.specs[it]?.kind == FieldKind.ROLE }.toSet() + SettingsNav.FALLBACKS + RoleSwitch.KEYS.values
                        nativeTabRows(t, advancedOpen, skip)
                    }
                }
            }
        }
    }

    picking?.let { (r, fallback) ->
        RolePicker(
            r, endpoints.data.orEmpty(), allowEmpty = !fallback,
            off = if (!fallback && RoleSwitch.KEYS.containsKey(r.role)) off(r.role) else null,
            onDismiss = { picking = null },
        ) { ep, model ->
            picking = null
            val switchKey = RoleSwitch.KEYS[r.role]
            if (!fallback && switchKey != null) {
                val on = ep != RoleSwitch.OFF
                if (off(r.role) == on) scope.launch {
                    attempt { settingsApi.save(switchKey, kotlinx.serialization.json.JsonPrimitive(on)) }
                        .onSuccess { values.data = it; if (!on) snack.showSnackbar("Saved") }
                        .onFailure { snack.showSnackbar(it.userText()) }
                }
                if (!on) return@RolePicker
            }
            when {
                fallback -> save(r, r.configured?.endpointId.orEmpty(), r.configured?.model.orEmpty(), r.fallbacks + (ep to model))
                r.role == "embeddings" && (ep != r.configured?.endpointId || model != r.configured?.model) -> embedChange = ep to model
                else -> save(r, ep, model, r.fallbacks.takeIf { r.hasFallbacks })
            }
        }
    }
    if (pickingPrimary) primary.data?.let { ph ->
        OutisSheet(onDismiss = { pickingPrimary = false }, title = "Primary host", subtitle = "Whose loaded model unset roles use", closeButton = true) {
            CardGroup(null) {
                val all = listOf("" to primaryAuto(ph)) + ph.choices
                all.forEachIndexed { i, (id, name) ->
                    RadioRow(name, if (id.isEmpty()) !ph.picked else ph.picked && ph.id == id, {
                        pickingPrimary = false
                        scope.launch {
                            attempt { settingsApi.save("primary_model_host", kotlinx.serialization.json.JsonPrimitive(id)) }
                                .onSuccess { values.data = it; primary.reload(); roles.reload(); snack.showSnackbar("Saved") }
                                .onFailure { snack.showSnackbar(it.userText()) }
                        }
                    }, divider = i < all.size - 1)
                }
            }
        }
    }
    embedChange?.let { (ep, model) ->
        val r = roles.data?.firstOrNull { it.role == "embeddings" }
        ConfirmDialog(
            "Change the embeddings model",
            "Saved memories, notes and documents are searched by their vectors. A new embeddings model needs them all made again (a re-index); search is weaker until it finishes.",
            "Change and re-index", danger = false, onDismiss = { embedChange = null },
        ) {
            if (r != null) save(r, ep, model) {
                scope.launch {
                    attempt { api.reindex("embeddings") }
                    reindex = attempt { api.reindexStatus() }.getOrNull()
                }
            }
        }
    }
}

@Composable
private fun RolePicker(r: RoleChain, endpoints: List<EndpointRow>, allowEmpty: Boolean, off: Boolean? = null, onDismiss: () -> Unit, onPick: (String, String) -> Unit) {
    var q by remember { mutableStateOf("") }
    val isOff = off == true
    OutisSheet(onDismiss = onDismiss, title = r.label, subtitle = if (allowEmpty) "Host and model" else "Add a fallback", closeButton = true) {
        SearchField(q, { q = it }, placeholder = "Filter models", modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        if (allowEmpty) CardGroup(null) {
            if (off != null) RadioRow("Off", isOff, { onPick(RoleSwitch.OFF, "") }, divider = true)
            RadioRow(emptyLabel(r), !isOff && r.configured == null, { onPick("", "") })
        }
        endpoints.forEach { e ->
            val ms = e.models.filter { q.isBlank() || it.contains(q, true) }
            if (ms.isEmpty()) return@forEach
            CardGroup(e.name + (if (e.host) "" else " (API)") + if (e.offline) " (offline)" else "") {
                ms.forEachIndexed { i, m ->
                    RadioRow(m, !isOff && r.configured?.endpointId == e.id && r.configured.model == m, { onPick(e.id, m) }, divider = i < ms.size - 1)
                }
            }
        }
        if (endpoints.isEmpty()) LinkButton("No endpoints with models: add one on Hosts", onClick = onDismiss)
    }
}
