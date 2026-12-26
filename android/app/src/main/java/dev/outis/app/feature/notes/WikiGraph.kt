package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.graph.GraphConfig
import dev.outis.app.core.ui.graph.GraphIcons
import dev.outis.app.core.ui.graph.GraphPane
import dev.outis.app.core.ui.graph.GraphQuery
import dev.outis.app.core.ui.graph.GraphSettingsSheet
import dev.outis.app.core.ui.graph.GraphViewsPref
import dev.outis.app.core.ui.graph.LocalLinks
import dev.outis.app.core.ui.graph.LocalLinksPills
import dev.outis.app.core.ui.graph.MapData
import dev.outis.app.core.ui.graph.MapEdge
import dev.outis.app.core.ui.graph.MapNode
import dev.outis.app.core.ui.graph.rememberGraphPrefs
import dev.outis.app.core.ui.graph.rememberGraphState
import dev.outis.app.core.ui.graph.rememberGraphStore
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlin.math.max
import kotlin.math.min

/** The graph filters (static/js/vault/libraryGraph.js `_f` + vault/graph.js `filterGraph` / `localView`). */
data class GraphFilter(
    val orphans: Boolean = true,
    val unresolved: Boolean = true,
    val archived: Boolean = false,
    val internal: Boolean = false,
    val folder: String = "",
    val tag: String = "",
    val focus: String = "",
    val depth: Int = 1,
)

object GraphLogic {
    const val MAX_DEPTH = 4
    const val TOP_FOLDERS = 8
    const val TOP_TAGS = 10

    /** Nodes within [depth] links of [focus], both directions (vault/graph.js `neighbourhood`). */
    fun neighbourhood(g: Graph, focus: String, depth: Int): Graph = local(g, focus, depth, LocalLinks())

    /** Local graph with In / Out / Between (graphQuery.js `localGraph`). */
    fun local(g: Graph, focus: String, depth: Int, links: LocalLinks): Graph {
        val level = GraphQuery.levels(g.edges.map { it.s to it.t }, focus, depth, links)
        return g.copy(nodes = g.nodes.filter { it.id in level }, edges = g.edges.filter { GraphQuery.keepLocalEdge(level, it.s, it.t, links.siblings) })
    }

    /** vault/graph.js `filterGraph`; [hidden] = top folders left out, [keep] passes every filter. */
    fun filter(g: Graph, f: GraphFilter, hidden: Collection<String>, keep: String): Graph {
        val hid = hidden.map { it.lowercase() }.toSet()
        fun top(n: GraphNode) = n.folder.split('/')[0].lowercase()
        var nodes = g.nodes.filter { n ->
            (keep.isNotEmpty() && n.id == keep) || (
                (f.unresolved || n.kind != "unresolved") &&
                    (hid.isEmpty() || top(n) !in hid || n.folder.isEmpty()) &&
                    (f.archived || !n.archived) &&
                    (f.folder.isEmpty() || n.kind == "unresolved" || n.folder == f.folder || n.folder.startsWith(f.folder + "/")) &&
                    (f.tag.isEmpty() || n.tags.any { it == f.tag || it.startsWith(f.tag + "/") }))
        }
        var ids = nodes.map { it.id }.toSet()
        var edges = g.edges.filter { it.s in ids && it.t in ids }
        if (!f.orphans) {
            val linked = edges.flatMap { listOf(it.s, it.t) }.toSet()
            nodes = nodes.filter { it.id in linked || it.id == keep }
            ids = nodes.map { it.id }.toSet()
            edges = edges.filter { it.s in ids && it.t in ids }
        }
        if (f.unresolved && (f.tag.isNotEmpty() || f.folder.isNotEmpty())) {
            val linked = edges.flatMap { listOf(it.s, it.t) }.toSet()
            nodes = nodes.filter { it.kind != "unresolved" || it.id in linked }
        }
        return g.copy(nodes = nodes, edges = edges)
    }

    /** vault/libraryGraph.js `currentView`: the filters, then the focused page's local graph. */
    fun view(g: Graph, f: GraphFilter, links: LocalLinks = LocalLinks()): Graph {
        val hidden = if (f.internal) emptyList() else g.internal
        val sub = filter(g, f.copy(orphans = if (f.focus.isNotEmpty()) true else f.orphans), hidden, f.focus)
        return if (f.focus.isNotEmpty()) local(sub, f.focus, f.depth, links) else sub
    }

    /** The most used values first (vault/libraryGraph.js `_ranked`). */
    fun ranked(values: List<String>): List<Pair<String, Int>> =
        values.groupingBy { it }.eachCount().entries.sortedWith(compareBy({ -it.value }, { it.key })).map { it.key to it.value }

    /** Folder chips: every folder level of the pages (libraryGraph.js `_syncControls`). */
    fun folderChips(nodes: List<GraphNode>): List<Pair<String, Int>> = ranked(nodes.filter { it.kind != "unresolved" && it.folder.isNotEmpty() }.flatMap { n ->
        val parts = n.folder.split('/')
        parts.indices.map { i -> parts.subList(0, i + 1).joinToString("/") }
    })
}

/** The wiki as a map (vault/graph.js `renderGraph` options): groups by top folder, unresolved / entity pages apart. */
object WikiMap {
    private val KIND_GROUPS = mapOf("unresolved" to "~unresolved", "entity" to "~entity")

    fun group(n: MapNode): String = KIND_GROUPS[n.kind] ?: n.folder.split('/')[0].ifEmpty { "~root" }

    fun label(g: String): String = when (g) {
        "~unresolved" -> "No page yet"
        "~entity" -> "Entities"
        "~root" -> "Wiki root"
        else -> g
    }

    fun color(g: String): String? = when (g) {
        "~unresolved" -> "--color-muted"
        "~entity" -> "--accent-warm"
        else -> null
    }

    fun sub(n: MapNode): String = when (n.kind) {
        "unresolved" -> "no page yet"
        "entity" -> "entity"
        else -> n.folder.ifEmpty { "wiki root" }
    }

    /** Dashed = a shared name, dotted = an entity linked to a memory or note. */
    fun data(g: Graph): MapData = MapData(
        g.nodes.map { MapNode(it.id, it.title.ifEmpty { it.id }, it.kind, it.type, it.path, it.folder, it.tags, it.degree, it.created, archived = it.archived) },
        g.edges.map { MapEdge(it.s, it.t, style = if (it.ambiguous) 1 else if (it.linked) 2 else 0) },
    )

    fun config(key: String, focus: String?, compact: Boolean) = GraphConfig(
        key = key, compact = compact, focusId = focus, pinFocus = focus != null,
        groupOf = { group(it) }, groupLabel = { label(it) }, groupColor = { color(it) }, sub = { sub(it) },
    )
}

/** The wiki's link graph (Library's Graph tab on the web, static/js/vault/libraryGraph.js), native. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GraphScreen(ui: NotesUi, focusPath: String? = null) {
    val load = dev.outis.app.core.ui.components.rememberLoad(errorText = { "Couldn't load the graph. ${it.userText()}" }) { ui.api.graph() }
    val data = load.data
    val error = load.error
    var f by remember { mutableStateOf(GraphFilter(internal = ui.prefs.showInternal)) }
    var search by remember { mutableStateOf("") }
    var moreFolders by remember { mutableStateOf(false) }
    var moreTags by remember { mutableStateOf(false) }
    var missing by remember { mutableStateOf<String?>(null) }
    var settings by remember { mutableStateOf(false) }
    val store = rememberGraphStore()
    val holder = rememberGraphPrefs(store, GraphViewsPref.WIKI)
    var links by remember { mutableStateOf(store.localLinks) }
    LaunchedEffect(data) {
        val g = data ?: return@LaunchedEffect
        if (focusPath != null && f.focus.isEmpty()) g.nodes.firstOrNull { it.path == focusPath || it.id == focusPath }?.let { f = f.copy(focus = it.id) }
    }
    val g = data
    val view = remember(g, f, links) { g?.let { GraphLogic.view(it, f, links) } }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(ui.snackbar) },
        topBar = {
            OutisTopBar("Graph", onBack = { ui.back() }, icon = NotesIcons.Graph,
                subtitle = view?.let { "${it.nodes.size} pages" + if (g?.truncated == true) " (best-linked of ${g.total})" else "" }) {
                OutisIconButton(OutisIcons.Refresh, "Reset filters", onClick = { f = GraphFilter(internal = ui.prefs.showInternal); search = "" })
            }
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            when {
                g == null && error != null -> ErrorState(error, onRetry = { load.reload() })
                g == null -> LoadingState()
                else -> {
                    val focused = g.nodes.firstOrNull { it.id == f.focus }
                    SearchField(search, { search = it }, Modifier.padding(horizontal = Space.gutter), placeholder = "Find on map…")
                    val found = remember(g, search) {
                        GraphQuery.find(WikiMap.data(g).nodes.filter { it.kind != "unresolved" }, search)
                    }
                    if (found.isNotEmpty()) PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                        found.forEach { n -> Pill(n.title, variant = PillVariant.Input, onClick = { f = f.copy(focus = n.id); search = "" }) }
                    }
                    if (focused != null) PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                        Pill(focused.title, selected = true, variant = PillVariant.Input, onRemove = { f = f.copy(focus = "") })
                        OutisIconButton(NotesIcons.Minus, "Less depth", onClick = { f = f.copy(depth = max(1, f.depth - 1)) }, enabled = f.depth > 1, size = Dimens.controlSmall, bordered = true)
                        Text("Depth ${f.depth}", style = MaterialTheme.typography.bodySmall)
                        OutisIconButton(OutisIcons.Plus, "More depth", onClick = { f = f.copy(depth = min(GraphLogic.MAX_DEPTH, f.depth + 1)) }, enabled = f.depth < GraphLogic.MAX_DEPTH, size = Dimens.controlSmall, bordered = true)
                        LocalLinksPills(links) { links = it; store.localLinks = it }
                    }
                    PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                        Pill("Orphans", selected = f.orphans, variant = PillVariant.Toggle, onClick = { f = f.copy(orphans = !f.orphans) })
                        Pill("Unresolved", selected = f.unresolved, variant = PillVariant.Toggle, onClick = { f = f.copy(unresolved = !f.unresolved) })
                        Pill("Archived", selected = f.archived, variant = PillVariant.Toggle, onClick = { f = f.copy(archived = !f.archived) })
                        Pill("Internal folders", selected = f.internal, variant = PillVariant.Toggle, onClick = {
                            f = f.copy(internal = !f.internal); ui.prefs.showInternal = f.internal
                        })
                    }
                    val base = GraphLogic.filter(g, f.copy(folder = "", tag = ""), if (f.internal) emptyList() else g.internal, "").nodes
                    val folders = GraphLogic.folderChips(base)
                    val tags = GraphLogic.ranked(base.flatMap { it.tags })
                    if (folders.isNotEmpty()) PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xxs)) {
                        (if (moreFolders) folders else folders.take(GraphLogic.TOP_FOLDERS)).forEach { (name, n) ->
                            Pill(name, icon = NotesIcons.Folder, count = n, selected = f.folder == name, onClick = { f = f.copy(folder = if (f.folder == name) "" else name) })
                        }
                        if (folders.size > GraphLogic.TOP_FOLDERS) Pill(if (moreFolders) "Fewer" else "+${folders.size - GraphLogic.TOP_FOLDERS} more",
                            variant = PillVariant.Add, onClick = { moreFolders = !moreFolders })
                    }
                    if (tags.isNotEmpty()) PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xxs)) {
                        (if (moreTags) tags else tags.take(GraphLogic.TOP_TAGS)).forEach { (name, n) ->
                            Pill("#$name", count = n, selected = f.tag == name, onClick = { f = f.copy(tag = if (f.tag == name) "" else name) })
                        }
                        if (tags.size > GraphLogic.TOP_TAGS) Pill(if (moreTags) "Fewer" else "+${tags.size - GraphLogic.TOP_TAGS} more",
                            variant = PillVariant.Add, onClick = { moreTags = !moreTags })
                    }
                    val v = view!!
                    if (v.nodes.isEmpty()) {
                        Column(Modifier.fillMaxWidth().padding(Space.gutter), horizontalAlignment = Alignment.CenterHorizontally) {
                            EmptyState(if (g.nodes.isEmpty()) "No wiki pages yet." else "No pages match these filters.")
                            GhostButton("Reset filters", { f = GraphFilter(internal = ui.prefs.showInternal) }, small = true)
                        }
                    } else {
                        val mapData = remember(v) { WikiMap.data(v) }
                        val focusId = f.focus.ifEmpty { null }
                        val config = remember(focusId) { WikiMap.config(GraphViewsPref.WIKI, focusId, compact = false) }
                        val state = rememberGraphState(mapData, config, holder.prefs, store)
                        LaunchedEffect(state, search) { state.search(search) }
                        GraphPane(state, holder, Modifier.fillMaxSize().padding(top = Space.xs), onSettings = { settings = true }) { n ->
                            if (n.kind == "tag") f = f.copy(tag = n.title.removePrefix("#"))
                            else if (n.kind == "unresolved" || n.path.isEmpty()) missing = n.title
                            else ui.openPage(n.path)
                        }
                    }
                }
            }
        }
    }
    if (settings) GraphSettingsSheet(holder, ui.api.http, GraphViewsPref.WIKI, hasTags = g?.nodes?.any { it.tags.isNotEmpty() } == true,
        directed = true, onDismiss = { settings = false })
    missing?.let { t ->
        NewPageDialog("Inbox", initial = t, onDismiss = { missing = null }) { title ->
            missing = null
            ui.scope.launch {
                attempt { ui.api.createPage("Inbox", title) }.onSuccess { ui.push(NotesScreen.PageEdit(it.path)) }.onFailure { ui.toast(it.userText()) }
            }
        }
    }
}

/**
 * The page view's local graph (vault/editor.js `_renderLocalGraph`, `outis-vault-graph-depth`): Off / 1 / 2 / 3 links
 * away, In / Out / Between, Map opens the full map around this page (the entities map for an entity page).
 */
@Composable
fun LocalGraph(ui: NotesUi, pageId: String, depth: Int, entityId: String? = null, pagePath: String? = null, onDepth: (Int) -> Unit) {
    var g by remember { mutableStateOf<Graph?>(null) }
    var failed by remember { mutableStateOf(false) }
    val store = rememberGraphStore()
    val holder = rememberGraphPrefs(store, GraphViewsPref.WIKI)
    var links by remember { mutableStateOf(store.localLinks) }
    LaunchedEffect(pageId, depth) {
        if (depth > 0) attempt { ui.api.graph() }.onSuccess { g = it; failed = false }.onFailure { failed = true }
    }
    Column(Modifier.fillMaxWidth()) {
        PillRow(contentPadding = PaddingValues(vertical = Space.xs)) {
            Text("Local graph", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(end = Space.sm))
            listOf(0 to "Off", 1 to "1", 2 to "2", 3 to "3").forEach { (d, l) -> Pill(l, selected = depth == d, onClick = { onDepth(d) }) }
            if (depth > 0) LocalLinksPills(links) { links = it; store.localLinks = it }
            Pill("Map", icon = GraphIcons.Map, onClick = {
                if (entityId != null) ui.ctx.openFeature("entities", "map:$entityId")
                else ui.openGraph(pagePath ?: pageId)
            })
        }
        val full = g
        if (depth > 0 && failed && full == null) Text("Couldn't load the graph.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        if (depth > 0 && full != null) {
            val sub = remember(full, pageId, depth, links) { WikiMap.data(GraphLogic.local(full, pageId, depth, links)) }
            if (sub.nodes.size <= 1) Text("No links yet", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            else {
                val config = remember(pageId) { WikiMap.config("wiki-local", pageId, compact = true) }
                val state = rememberGraphState(sub, config, holder.prefs, store)
                GraphPane(state, holder, Modifier.fillMaxWidth().height(Dimens.row * 6)) { n ->
                    if (n.path.isNotEmpty() && n.id != pageId) ui.openPage(n.path)
                }
            }
        }
    }
}
