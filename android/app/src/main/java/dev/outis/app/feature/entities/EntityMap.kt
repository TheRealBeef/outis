package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.OutisIconButton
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
import kotlin.math.max
import kotlin.math.min

/** The entities map's filters (static/js/entities/graph.js `f`). */
data class EntityMapFilter(
    val pages: Boolean = true,
    val orphans: Boolean = true,
    val focus: String = "",
    val depth: Int = 1,
    /** Shared-detail links (same phone / email / address / domain). */
    val shared: Boolean = true,
    /** Hide ended relations. */
    val currentOnly: Boolean = false,
)

/** The entities map as data + its view (static/js/entities/graph.js). */
object EntityMapLogic {
    const val MAX_DEPTH = 3
    /** Link style ids = src/constants.py `ENTITY_MAP_EDGE_STYLES`: 0 relation, 1 mention, 2 linked, 3 shared, 4 ended. */
    const val STYLE_SHARED = 3
    const val STYLE_ENDED = 4

    /** Built-in copy of the server spec, for servers that send no `edge_styles`. */
    val EDGE_STYLES = listOf(
        dev.outis.app.core.ui.graph.EdgeStyle(0, "relation"),
        dev.outis.app.core.ui.graph.EdgeStyle(1, "mention", listOf(4f, 3f)),
        dev.outis.app.core.ui.graph.EdgeStyle(2, "linked", listOf(1f, 3f)),
        dev.outis.app.core.ui.graph.EdgeStyle(STYLE_SHARED, "shared", listOf(9f, 4f), arrow = false),
        dev.outis.app.core.ui.graph.EdgeStyle(STYLE_ENDED, "ended", alpha = 0.4f),
    )

    /** The server's looks, else [EDGE_STYLES]. */
    fun edgeStyles(g: EntityGraph): List<dev.outis.app.core.ui.graph.EdgeStyle> = g.edgeStyles.ifEmpty { EDGE_STYLES }
    private val KIND_COLOR = mapOf(
        "person" to "--hl-function", "org" to "--accent-warm", "page" to "--hl-builtin", "group" to "--hl-keyword",
        "place" to "--green", "service" to "--hl-string", "identity" to "--color-accent", "vehicle" to "--red", "device" to "--hl-number",
        "domain" to "--hl-params", "pet" to "--color-blind-orange",
    )

    /** Served relation words ("works at"), not the raw type (graph.js `_relText`). */
    private fun rel(t: String?) = dev.outis.app.core.network.AppSpecs.current.relationText(t)

    /** Map data; link tips name the relation, mention or link (graph.js `edgeTip`). Solid = relation, dashed = mention, dotted = link. */
    fun data(g: EntityGraph): MapData {
        val titles = g.nodes.associate { it.id to it.title.ifEmpty { it.id } }
        return MapData(
            g.nodes.map { MapNode(it.id, it.title.ifEmpty { it.id }, it.kind, it.type, it.path.orEmpty(), it.folder, emptyList(), it.degree, it.created, it.status) },
            g.edges.map { e ->
                val a = titles[e.s].orEmpty()
                val b = titles[e.t].orEmpty()
                val tip = when {
                    e.derived -> "$a and $b: " + e.details.ifEmpty { listOfNotNull(e.label?.ifBlank { null }) }.joinToString(", ").ifEmpty { "shared detail" }
                    e.rel != null -> "$a — ${rel(e.rel)} → $b" + (e.note?.takeIf { it.isNotBlank() }?.let { " ($it)" } ?: "") +
                        EntityHistory.dates(e.since, e.until).ifEmpty { if (e.ended) "ended" else "" }.let { if (it.isEmpty()) "" else " · $it" }
                    e.linked -> "$a linked to $b"
                    else -> "$a mentions $b"
                }
                MapEdge(e.s, e.t, style = edgeStyle(e), tip = tip)
            },
        )
    }

    fun edgeStyle(e: EntityGraphEdge): Int = e.style ?: when {
        e.derived -> STYLE_SHARED
        e.rel != null -> if (e.ended) STYLE_ENDED else 0
        e.linked -> 2
        else -> 1
    }

    /** Shared-detail and current-only filters on links. */
    fun keepEdge(e: MapEdge, f: EntityMapFilter): Boolean =
        (f.shared || e.style != STYLE_SHARED) && (!f.currentOnly || e.style != STYLE_ENDED)

    /** graph.js `currentView`: pages toggle, link filters, orphans (whole map only), then the focused entity's local graph. */
    fun view(d: MapData, f: EntityMapFilter, links: LocalLinks = LocalLinks()): MapData {
        var nodes = d.nodes.filter { f.pages || it.kind != "page" || it.id == f.focus }
        var ids = nodes.map { it.id }.toSet()
        var edges = d.edges.filter { it.s in ids && it.t in ids && keepEdge(it, f) }
        if (!f.orphans && f.focus.isEmpty()) {
            val linked = edges.flatMap { listOf(it.s, it.t) }.toSet()
            nodes = nodes.filter { it.id in linked }
            ids = nodes.map { it.id }.toSet()
            edges = edges.filter { it.s in ids && it.t in ids }
        }
        val sub = MapData(nodes, edges)
        return if (f.focus.isNotEmpty() && f.focus in ids) GraphQuery.local(sub, f.focus, f.depth, links) else sub
    }

    /** "12 of 40 nodes · 30 entities (most linked)". */
    fun count(shown: Int, g: EntityGraph): String {
        val entities = g.nodes.count { it.kind != "page" }
        return "$shown of ${g.total} node${if (g.total == 1) "" else "s"} · $entities entit${if (entities == 1) "y" else "ies"}" +
            if (g.truncated) " (most linked)" else ""
    }

    fun label(g: String) = if (g == "page") "Wiki pages" else EntityKind.of(g)?.label ?: g
    fun color(g: String) = KIND_COLOR[g]

    fun sub(n: MapNode): String = if (n.kind == "page") n.folder.ifEmpty { "wiki page" }
    else (EntityKind.of(n.kind)?.one?.lowercase() ?: n.kind) + if (n.status == "new") ", new" else ""

    fun config(focus: String?, styles: List<dev.outis.app.core.ui.graph.EdgeStyle> = EDGE_STYLES) = GraphConfig(
        key = if (focus != null) "entities-local" else "entities", focusId = focus, pinFocus = focus != null, edgeStyles = styles,
        groupOf = { n -> n.kind }, groupLabel = { label(it) }, groupColor = { color(it) }, sub = { sub(it) },
    )
}

/**
 * The entities map (Entities window "Map" view on the web): entities and the wiki pages that mention or link them,
 * relations as links. Find, focus with depth and In / Out / Between, Wiki pages / Orphans; tap an entity twice to open it.
 */
@Composable
internal fun EntityMapScreen(api: EntitiesApi, http: OutisApi, focus: String?, onBack: () -> Unit, onOpenEntity: (String) -> Unit, onOpenPage: (String) -> Unit) {
    val load = dev.outis.app.core.ui.components.rememberLoad(errorText = { "Couldn't load the map. " + it.userText() }) { api.graph() }
    val data = load.data
    val error = load.error
    var f by remember { mutableStateOf(EntityMapFilter(focus = focus.orEmpty())) }
    var search by remember { mutableStateOf("") }
    var settings by remember { mutableStateOf(false) }
    val store = rememberGraphStore()
    val holder = rememberGraphPrefs(store, GraphViewsPref.ENTITIES)
    var links by remember { mutableStateOf(store.localLinks) }
    val g = data
    val all = remember(g) { g?.let { EntityMapLogic.data(it) } }
    LaunchedEffect(all) { if (all != null && f.focus.isNotEmpty() && all.nodes.none { it.id == f.focus }) f = f.copy(focus = "") }
    val view = remember(all, f, links) { all?.let { EntityMapLogic.view(it, f, links) } }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            OutisTopBar("Entities map", onBack = onBack, icon = GraphIcons.Map,
                subtitle = if (g != null && view != null) EntityMapLogic.count(view.nodes.size, g) else null) {
                OutisIconButton(OutisIcons.Refresh, "Reload the map", onClick = { load.reload() })
            }
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            when {
                all == null && error != null -> ErrorState(error, { load.reload() })
                all == null || view == null -> LoadingState()
                else -> {
                    SearchField(search, { search = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), placeholder = "Find on map…")
                    val found = remember(all, search) { GraphQuery.find(all.nodes, search) { it.kind == "page" } }
                    if (found.isNotEmpty()) PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                        found.forEach { n -> Pill(n.title, variant = PillVariant.Input, onClick = { f = f.copy(focus = n.id); search = "" }) }
                    }
                    val focused = all.nodes.firstOrNull { it.id == f.focus }
                    if (focused != null) PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                        Pill(focused.title, selected = true, variant = PillVariant.Input, onRemove = { f = f.copy(focus = "") })
                        OutisIconButton(GraphIcons.Minus, "Less depth", onClick = { f = f.copy(depth = max(1, f.depth - 1)) }, enabled = f.depth > 1, size = Dimens.controlSmall, bordered = true)
                        Text("Depth ${f.depth}", style = MaterialTheme.typography.bodySmall)
                        OutisIconButton(OutisIcons.Plus, "More depth", onClick = { f = f.copy(depth = min(EntityMapLogic.MAX_DEPTH, f.depth + 1)) },
                            enabled = f.depth < EntityMapLogic.MAX_DEPTH, size = Dimens.controlSmall, bordered = true)
                        LocalLinksPills(links) { links = it; store.localLinks = it }
                    }
                    PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                        Pill("Wiki pages", selected = f.pages, variant = PillVariant.Toggle, onClick = { f = f.copy(pages = !f.pages) })
                        Pill("Orphans", selected = f.orphans, variant = PillVariant.Toggle, onClick = { f = f.copy(orphans = !f.orphans) })
                        Pill("Shared details", selected = f.shared, variant = PillVariant.Toggle, onClick = { f = f.copy(shared = !f.shared) })
                        Pill("Current only", selected = f.currentOnly, onClick = { f = f.copy(currentOnly = true) })
                        Pill("All time", selected = !f.currentOnly, onClick = { f = f.copy(currentOnly = false) })
                    }
                    if (view.nodes.isEmpty()) {
                        val entities = all.nodes.any { it.kind != "page" }
                        Text(if (entities) "Nothing on the map with these filters." else "No entities yet, so nothing to map.",
                            Modifier.padding(Space.gutter), color = MaterialTheme.colorScheme.muted)
                    } else {
                        val focusId = f.focus.ifEmpty { null }
                        val config = remember(focusId, g) { EntityMapLogic.config(focusId, g?.let { EntityMapLogic.edgeStyles(it) } ?: EntityMapLogic.EDGE_STYLES) }
                        val state = rememberGraphState(view, config, holder.prefs, store)
                        LaunchedEffect(state, search) { state.search(search) }
                        GraphPane(state, holder, Modifier.fillMaxSize().padding(top = Space.xs), onSettings = { settings = true }) { n ->
                            if (n.kind == "page") { if (n.path.isNotEmpty()) onOpenPage(n.path) } else onOpenEntity(n.id)
                        }
                    }
                }
            }
        }
    }
    if (settings) GraphSettingsSheet(holder, http, GraphViewsPref.ENTITIES, hasTags = false, directed = true, onDismiss = { settings = false })
}
