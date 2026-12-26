package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.cardItems
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** Settings > Models (settings/admin.js Models tab): one row per endpoint (hosts and cloud APIs); an endpoint's
 * models with filter, on / off, All / None and Refresh. A model opens its Model settings page (name, tools,
 * thinking, output cap, roles, host options). */
@Composable
fun ModelsScreen(container: AppContainer, onBack: () -> Unit, onModel: (ModelKey) -> Unit = {}) {
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    val endpoints = rememberLoad(errorText = ::adminErrorText) { api.endpoints() }
    var open by rememberSaveable { mutableStateOf<String?>(null) }
    val ep = endpoints.data?.firstOrNull { it.id == open }
    if (open != null && ep != null) {
        BackHandler { open = null; endpoints.reload() }
        EndpointModels(api, ep, onModel) { open = null; endpoints.reload() }
        return
    }
    Scaffold(
        topBar = { OutisTopBar("Models", onBack = onBack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            val list = endpoints.data
            when {
                list == null && endpoints.error != null -> item { ErrorState(endpoints.error!!, endpoints::reload) }
                list == null -> item { LoadingState(label = "Loading endpoints") }
                list.isEmpty() -> item { EmptyState("No endpoints.", body = "Add a host or a cloud API on Settings > Hosts.") }
                else -> {
                    item { androidx.compose.foundation.layout.Spacer(Modifier.padding(top = Space.md)) }
                    cardItems(list, key = { it.id }) { e ->
                        ListRow(
                            e.name,
                            subtitle = (if (e.host) "Host" else "API") + " · " + e.statusLabel + if (!e.enabled) " · disabled" else "",
                            chevron = true,
                            onClick = { open = e.id },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun EndpointModels(api: AdminApi, ep: EndpointRow, onModel: (ModelKey) -> Unit, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var refreshing by remember { mutableStateOf(false) }
    val models = rememberLoad(errorText = ::adminErrorText) { api.models(ep.id).first }
    var query by rememberSaveable { mutableStateOf("") }
    val catalog = remember(ep.id) { CatalogState(api, ep.id, scope) }

    fun saveOn(on: Set<String>, all: List<EndpointModel>) {
        val before = models.data
        models.data = all.map { if (it.requiresPinning) it.copy(pinned = it.id in on) else it.copy(hidden = it.id !in on) }
        scope.launch {
            attempt { api.patchModels(ep.id, AdminParse.visibilityBody(all, on)) }.onFailure { models.data = before; snack.showSnackbar(it.userText()) }
        }
    }

    Scaffold(
        topBar = {
            OutisTopBar(ep.name, onBack = onBack, subtitle = "Models") {
                LinkButton("Refresh", enabled = !refreshing, onClick = {
                    refreshing = true
                    scope.launch {
                        attempt { api.models(ep.id, refresh = true) }
                            .onSuccess { (m, warn) -> models.data = m; warn?.let { snack.showSnackbar(it) } }
                            .onFailure { snack.showSnackbar(it.userText()) }
                        refreshing = false
                    }
                })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            SearchField(query, { query = it }, placeholder = "Filter models", modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md))
            val all = models.data
            when {
                all == null && models.error != null -> ErrorState(models.error!!, models::reload)
                all == null -> LoadingState(label = "Loading models")
                all.isEmpty() && !ep.featherless -> EmptyState("No models.", body = "Refresh asks the endpoint again.")
                else -> {
                    val shown = all.filter { query.isBlank() || it.id.contains(query, true) || it.alias.contains(query, true) }
                    val on = all.filter { it.on }.map { it.id }.toSet()
                    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                        item {
                            CardGroup("Shown in pickers", count = on.size, action = {
                                LinkButton("All", onClick = { saveOn(on + shown.map { it.id }, all) })
                                LinkButton("None", onClick = { saveOn(on - shown.map { it.id }.toSet(), all) })
                            }) {}
                        }
                        cardItems(shown, key = { it.id }) { m ->
                            val facts = listOfNotNull(
                                m.alias.takeIf { it.isNotBlank() }?.let { "Name: $it" },
                                AdminParse.TOOL_MODES.firstOrNull { it.first == m.toolMode && m.toolMode.isNotEmpty() }?.second,
                                m.reasoningDefault.takeIf { it.isNotBlank() }?.let { "Thinking: $it" },
                                (if (m.outputCapNone) "Max output: no cap" else m.outputCap.takeIf { it > 0 }?.let { "Max output: $it" }),
                                ModelSettingsLogic.samplingText(m)?.let { "Generation: $it" },
                            )
                            ListRow(
                                m.display,
                                subtitle = facts.joinToString(" · ").ifBlank { null },
                                trailing = { OutisSwitch(m.on, { v -> saveOn(if (v) on + m.id else on - m.id, all) }) },
                                onClick = { onModel(ModelKey(ep.id, m.id)) },
                            )
                        }
                        if (ep.featherless) catalogItems(catalog, on, onToggle = { id, v ->
                            val next = if (v) on + id else on - id
                            val before = models.data
                            scope.launch {
                                attempt { api.patchModels(ep.id, AdminParse.pinnedBody(next)) }
                                    .onSuccess { models.data = attempt { api.models(ep.id).first }.getOrDefault(before) }
                                    .onFailure { snack.showSnackbar(it.userText()) }
                            }
                        })
                    }
                }
            }
        }
    }
}

/**
 * Featherless catalog search (settings/admin.js:757-905): 2+ characters, 250 ms after typing stops, 50 a page with
 * Load more; each result switches the model into the pinned (enabled) list.
 */
private class CatalogState(private val api: AdminApi, private val epId: String, private val scope: kotlinx.coroutines.CoroutineScope) {
    var query by mutableStateOf("")
    var items by mutableStateOf<List<CatalogModel>>(emptyList())
    var hasMore by mutableStateOf(false)
    var loading by mutableStateOf(false)
    var error by mutableStateOf<String?>(null)
    private var page = 1
    private var job: kotlinx.coroutines.Job? = null

    fun type(q: String) {
        query = q
        job?.cancel()
        val clean = q.trim()
        if (clean.length < 2) { items = emptyList(); hasMore = false; error = null; loading = false; return }
        job = scope.launch {
            kotlinx.coroutines.delay(250)
            loading = true
            attempt { api.catalogSearch(epId, clean, 1) }
                .onSuccess { page = 1; items = it.items; hasMore = it.hasMore; error = null }
                .onFailure { if (it !is kotlinx.coroutines.CancellationException) { items = emptyList(); hasMore = false; error = "Search failed: " + it.userText() } }
            loading = false
        }
    }

    fun more() {
        if (loading) return
        val clean = query.trim()
        job = scope.launch {
            loading = true
            attempt { api.catalogSearch(epId, clean, page + 1) }
                .onSuccess { page = it.page; items = items + it.items.filter { n -> items.none { o -> o.id == n.id } }; hasMore = it.hasMore }
                .onFailure { error = "Failed to load more models: " + it.userText() }
            loading = false
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.catalogItems(c: CatalogState, on: Set<String>, onToggle: (String, Boolean) -> Unit) {
    item(key = "catalog-search") {
        CardGroup("Add from the Featherless catalog") {
            SearchField(c.query, c::type, placeholder = "Search models", modifier = Modifier.fillMaxWidth().padding(Space.md))
            when {
                c.query.trim().length < 2 -> ListRow("Type at least 2 characters to search over 20,000+ models.")
                c.loading && c.items.isEmpty() -> LoadingState(label = "Searching")
                c.error != null && c.items.isEmpty() -> ListRow(c.error!!)
                c.items.isEmpty() -> ListRow("No models found matching your search.")
            }
        }
    }
    if (c.items.isNotEmpty()) {
        cardItems(c.items, key = { "catalog:" + it.id }) { m ->
            val facts = listOfNotNull(
                AdminParse.tokenCount(m.contextLength).takeIf { it.isNotEmpty() }?.let { "$it ctx" },
                "gated".takeIf { m.gated },
                "not on your plan".takeIf { !m.onPlan },
            )
            ListRow(m.name, subtitle = (listOf(m.id).filter { it != m.name } + facts).joinToString(" · ").ifBlank { null },
                trailing = { OutisSwitch(m.id in on, { v -> onToggle(m.id, v) }) })
        }
        if (c.hasMore || c.error != null) item(key = "catalog-more") {
            Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm)) {
                c.error?.let { ListRow(it) }
                if (c.hasMore) LinkButton(if (c.loading) "Loading..." else "Load more", enabled = !c.loading, onClick = c::more)
            }
        }
    }
}
