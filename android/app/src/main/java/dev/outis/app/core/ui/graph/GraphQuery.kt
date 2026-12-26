package dev.outis.app.core.ui.graph

/**
 * One map node: the metadata the server sends (no content). Wiki pages, entities, `#tag` nodes, unresolved links.
 * [created] = ISO time for the timelapse (frontmatter `created`, else file time); [group] is set by the renderer.
 */
data class MapNode(
    val id: String,
    val title: String,
    val kind: String = "page",
    val type: String = "",
    val path: String = "",
    val folder: String = "",
    val tags: List<String> = emptyList(),
    val degree: Int = 0,
    val created: String? = null,
    val status: String = "",
    val archived: Boolean = false,
)

/** A link; [style] 0 solid, 1 dashed, 2 dotted; [tip] what tapping it says (blank = links don't tap). */
data class MapEdge(val s: String, val t: String, val style: Int = 0, val tip: String = "")

data class MapData(val nodes: List<MapNode> = emptyList(), val edges: List<MapEdge> = emptyList())

/** One query term: `field:value`, negated by a leading `-`. */
data class QueryTerm(val field: String, val value: String, val neg: Boolean)

/** Which links a local graph follows (static/js/ui/widgets/graphView.js `localLinks`); one way always stays on. */
data class LocalLinks(val incoming: Boolean = true, val outgoing: Boolean = true, val siblings: Boolean = true) {
    fun toggled(which: String): LocalLinks {
        val next = when (which) {
            IN -> copy(incoming = !incoming)
            OUT -> copy(outgoing = !outgoing)
            else -> copy(siblings = !siblings)
        }
        if (next.incoming || next.outgoing) return next
        return if (which == IN) next.copy(outgoing = true) else next.copy(incoming = true)
    }

    companion object {
        const val IN = "incoming"
        const val OUT = "outgoing"
        const val BETWEEN = "siblings"
    }
}

/**
 * The map query (static/js/ui/widgets/graphQuery.js): `path:x` `folder:x` `tag:x` `kind:x` `-term` `"two words"`;
 * bare words match the title; all terms AND. Metadata only, never page text.
 */
object GraphQuery {
    private val FIELDS = setOf("path", "folder", "tag", "kind", "title")
    private val TERM = Regex("""(-?)(?:(\w+):)?(?:"([^"]*)"|(\S+))""")

    /** Terms of [q]; unknown `x:` prefixes stay title words. */
    fun parse(q: String?): List<QueryTerm> {
        val out = ArrayList<QueryTerm>()
        for (m in TERM.findAll(q.orEmpty())) {
            var field = m.groups[2]?.value.orEmpty().lowercase()
            var value = (m.groups[3]?.value ?: m.groups[4]?.value).orEmpty().lowercase()
            if (field.isNotEmpty() && field !in FIELDS) { value = "$field:$value"; field = "" }
            if (value.isEmpty()) continue
            out += QueryTerm(field.ifEmpty { "title" }, value, m.groups[1]?.value == "-")
        }
        return out
    }

    private fun hit(term: QueryTerm, n: MapNode, group: String): Boolean {
        val v = term.value
        return when (term.field) {
            "title" -> n.title.lowercase().contains(v)
            "path", "folder" -> n.path.lowercase().contains(v) || n.folder.lowercase().contains(v)
            "tag" -> {
                val want = v.removePrefix("#")
                n.tags.any { val s = it.lowercase(); s == want || s.startsWith("$want/") }
            }
            "kind" -> listOf(n.kind, n.type, group).any { it.lowercase() == v }
            else -> false
        }
    }

    /** Does [n] pass [terms]? No terms passes everything. */
    fun matches(terms: List<QueryTerm>, n: MapNode, group: String = ""): Boolean = terms.all { hit(it, n, group) != it.neg }

    /** Index of the first group whose (parsed, non-empty) query [n] matches, else -1. */
    fun groupIndex(groups: List<List<QueryTerm>>, n: MapNode, group: String = ""): Int =
        groups.indexOfFirst { it.isNotEmpty() && matches(it, n, group) }

    /**
     * Hop levels around [focus]: [depth] hops following outgoing (s -> t) and / or incoming (t -> s) links.
     * [edges] are (s, t) pairs.
     */
    fun levels(edges: List<Pair<String, String>>, focus: String, depth: Int, links: LocalLinks): Map<String, Int> {
        val out = HashMap<String, MutableList<String>>()
        val inn = HashMap<String, MutableList<String>>()
        for ((s, t) in edges) { out.getOrPut(s) { ArrayList() } += t; inn.getOrPut(t) { ArrayList() } += s }
        val level = linkedMapOf(focus to 0)
        var frontier = listOf(focus)
        for (d in 1..depth) {
            val next = ArrayList<String>()
            for (id in frontier) {
                val near = (if (links.outgoing) out[id].orEmpty() else emptyList()) + (if (links.incoming) inn[id].orEmpty() else emptyList())
                for (n in near) if (n !in level) { level[n] = d; next += n }
            }
            frontier = next
        }
        return level
    }

    /** Whether a link between two nodes of a local graph stays ([siblings] false drops same-hop links). */
    fun keepLocalEdge(level: Map<String, Int>, s: String, t: String, siblings: Boolean): Boolean {
        val a = level[s] ?: return false
        val b = level[t] ?: return false
        return siblings || a != b
    }

    /** Local graph around [focus] (graphQuery.js `localGraph`). */
    fun local(data: MapData, focus: String, depth: Int, links: LocalLinks = LocalLinks()): MapData {
        val level = levels(data.edges.map { it.s to it.t }, focus, depth, links)
        return MapData(data.nodes.filter { it.id in level }, data.edges.filter { keepLocalEdge(level, it.s, it.t, links.siblings) })
    }

    /** Tags as nodes: a `#tag` node per tag, linked to its pages (graphQuery.js `withTagNodes`). */
    fun withTagNodes(data: MapData): MapData {
        val tags = LinkedHashMap<String, MutableList<String>>()
        for (n in data.nodes) for (t in n.tags) tags.getOrPut(t) { ArrayList() } += n.id
        if (tags.isEmpty()) return data
        val nodes = data.nodes.toMutableList()
        val edges = data.edges.toMutableList()
        for ((t, ids) in tags) {
            val id = "tag:$t"
            nodes += MapNode(id, "#$t", kind = "tag", type = "tag", tags = listOf(t), degree = ids.size)
            for (s in ids) edges += MapEdge(s, id, style = 2)
        }
        return MapData(nodes, edges)
    }

    /** Title search ranking (entities/graph.js `matches`): exact, prefix, contains; better linked first. */
    fun find(nodes: List<MapNode>, q: String, limit: Int = 8, demote: (MapNode) -> Boolean = { false }): List<MapNode> {
        val s = q.trim().lowercase()
        if (s.isEmpty()) return emptyList()
        fun score(n: MapNode): Double {
            val t = n.title.lowercase()
            val base = when { t == s -> 0.0; t.startsWith(s) -> 1.0; t.contains(s) -> 2.0; else -> 9.0 }
            return base + if (demote(n)) 0.5 else 0.0
        }
        return nodes.map { score(it) to it }.filter { it.first < 9.0 }
            .sortedWith(compareBy<Pair<Double, MapNode>> { it.first }.thenByDescending { it.second.degree })
            .take(limit).map { it.second }
    }
}
