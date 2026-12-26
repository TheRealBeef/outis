package dev.outis.app.core.ui.graph

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.floatOrNull
import kotlinx.serialization.json.put

/** A colour group: nodes matching [query] take theme token [color] (`--hl-function`, ...); first match wins. */
data class GraphGroup(val query: String, val color: String)

/**
 * Display + filter settings of a map; the saved-view part of the web's prefs (graphView.js `VIEW_DEFAULTS`,
 * server check src/settings/graph_views.py `VIEW_KEYS`). [labels] = text fade threshold.
 */
data class GraphPrefs(
    val link: Float = 40f,
    val repel: Float = 260f,
    val center: Float = 0.04f,
    val labels: Float = 5f,
    val nodeSize: Float = 1f,
    val linkWidth: Float = 1f,
    val arrows: Boolean = false,
    val tagNodes: Boolean = false,
    val query: String = "",
    val hidden: List<String> = emptyList(),
    val groups: List<GraphGroup> = emptyList(),
) {
    val forces: Forces get() = Forces(link, repel, center)

    /** Every field in range; unknown group colours dropped (graphView.js `normalisePrefs`). */
    fun normalised(): GraphPrefs {
        val f = forces.normalised()
        return copy(
            link = f.link, repel = f.repel, center = f.center,
            labels = labels.coerceIn(LABELS.start, LABELS.endInclusive),
            nodeSize = nodeSize.coerceIn(NODE_SIZE.start, NODE_SIZE.endInclusive),
            linkWidth = linkWidth.coerceIn(LINK_WIDTH.start, LINK_WIDTH.endInclusive),
            query = query.take(300),
            groups = groups.filter { it.color in GraphTokens.GROUP_TOKENS }.map { it.copy(query = it.query.take(200)) }.take(24),
        )
    }

    companion object {
        val LABELS = 1f..14f
        val NODE_SIZE = 0.4f..3f
        val LINK_WIDTH = 0.2f..4f
    }
}

/** Theme tokens a group may use, in the web's order and names (graphView.js `GROUP_COLORS`, `PALETTE`). */
object GraphTokens {
    val GROUP_COLORS = listOf(
        "--hl-function" to "Blue", "--hl-string" to "Yellow", "--hl-keyword" to "Purple", "--hl-builtin" to "Cyan",
        "--green" to "Green", "--accent-warm" to "Orange", "--red" to "Red", "--warn" to "Amber", "--color-accent" to "Sky",
        "--hl-params" to "Slate",
    )
    val GROUP_TOKENS = GROUP_COLORS.map { it.first }.toSet()
    /** Default group colours, in order (user group colours are skipped). */
    val PALETTE = listOf("--hl-function", "--hl-string", "--hl-keyword", "--hl-builtin", "--green", "--accent-warm",
        "--color-accent", "--warn", "--hl-params")
    const val TAG = "--hl-comment"
    const val MUTED = "--color-muted"

    /** The next unused group colour (graphView.js `group-add`). */
    fun nextColor(groups: List<GraphGroup>): String {
        val used = groups.map { it.color }.toSet()
        return GROUP_COLORS.firstOrNull { it.first !in used }?.first ?: GROUP_COLORS[0].first
    }
}

/** A named saved view of one map. */
data class SavedView(val name: String, val prefs: GraphPrefs)

/**
 * The `graph_views` server pref the web shares (`{wiki|entities: [{name, view}]}`, src/settings/graph_views.py):
 * parse, write, and edit one graph's list while keeping the other's.
 */
object GraphViewsPref {
    const val KEY = "graph_views"
    const val WIKI = "wiki"
    const val ENTITIES = "entities"
    const val NAME_MAX = 60
    const val MAX = 30

    private fun num(o: JsonObject, k: String): Float? = (o[k] as? JsonPrimitive)?.takeIf { !it.isString }?.floatOrNull
    private fun bool(o: JsonObject, k: String): Boolean? = (o[k] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull
    private fun str(o: JsonObject, k: String): String? = (o[k] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull

    /** [base] with the fields [view] carries (a loaded view keeps the rest). */
    fun prefsOf(view: JsonObject?, base: GraphPrefs = GraphPrefs()): GraphPrefs {
        val o = view ?: return base
        return GraphPrefs(
            link = num(o, "link") ?: base.link, repel = num(o, "repel") ?: base.repel, center = num(o, "center") ?: base.center,
            labels = num(o, "labels") ?: base.labels, nodeSize = num(o, "nodeSize") ?: base.nodeSize,
            linkWidth = num(o, "linkWidth") ?: base.linkWidth,
            arrows = bool(o, "arrows") ?: base.arrows, tagNodes = bool(o, "tagNodes") ?: base.tagNodes,
            query = str(o, "query") ?: base.query,
            hidden = (o["hidden"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: base.hidden,
            groups = (o["groups"] as? JsonArray)?.mapNotNull { g ->
                val go = g as? JsonObject ?: return@mapNotNull null
                val q = str(go, "query") ?: return@mapNotNull null
                val c = str(go, "color") ?: return@mapNotNull null
                GraphGroup(q, c)
            } ?: base.groups,
        ).normalised()
    }

    /** The view object the server accepts: exactly its keys, numbers as numbers. */
    fun viewOf(p: GraphPrefs): JsonObject = buildJsonObject {
        put("link", p.link); put("repel", p.repel); put("center", p.center)
        put("labels", p.labels); put("nodeSize", p.nodeSize); put("linkWidth", p.linkWidth)
        put("arrows", p.arrows); put("tagNodes", p.tagNodes); put("query", p.query)
        put("hidden", JsonArray(p.hidden.map { JsonPrimitive(it) }))
        put("groups", JsonArray(p.groups.map { g -> buildJsonObject { put("query", g.query); put("color", g.color) } }))
    }

    /** One graph's saved views from the stored value (null / bad shapes = none). */
    fun views(store: JsonElement?, graph: String): List<SavedView> {
        val list = ((store as? JsonObject)?.get(graph) as? JsonArray) ?: return emptyList()
        return list.mapNotNull { v ->
            val o = v as? JsonObject ?: return@mapNotNull null
            val name = str(o, "name")?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
            SavedView(name, prefsOf(o["view"] as? JsonObject))
        }
    }

    /** The server's name rule: whitespace collapsed, at most [NAME_MAX] characters. */
    fun cleanName(name: String): String = name.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").take(NAME_MAX)

    private fun stored(store: JsonElement?, graph: String, list: List<JsonElement>): JsonObject {
        val base = (store as? JsonObject)?.toMutableMap() ?: mutableMapOf()
        base[graph] = JsonArray(list)
        return JsonObject(base)
    }

    private fun rows(store: JsonElement?, graph: String): List<JsonObject> =
        (((store as? JsonObject)?.get(graph) as? JsonArray) ?: JsonArray(emptyList())).mapNotNull { it as? JsonObject }

    private fun nameOf(o: JsonObject) = str(o, "name").orEmpty()

    /** [store] with view [name] (replacing one of the same name, any case) at the end of [graph]'s list. */
    fun withView(store: JsonElement?, graph: String, name: String, prefs: GraphPrefs): JsonObject {
        val clean = cleanName(name)
        val kept = rows(store, graph).filter { nameOf(it).lowercase() != clean.lowercase() }
        return stored(store, graph, kept + buildJsonObject { put("name", clean); put("view", viewOf(prefs)) })
    }

    /** [store] without view [name] of [graph]. */
    fun withoutView(store: JsonElement?, graph: String, name: String): JsonObject =
        stored(store, graph, rows(store, graph).filter { nameOf(it) != name })

    /** Why saving [name] would fail (blank, too many), else null. */
    fun problem(store: JsonElement?, graph: String, name: String): String? {
        val clean = cleanName(name)
        if (clean.isEmpty()) return "Name the view first."
        val list = views(store, graph)
        if (list.none { it.name.lowercase() == clean.lowercase() } && list.size >= MAX) return "At most $MAX saved views per map."
        return null
    }
}
