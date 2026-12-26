package dev.outis.app.feature.notes

import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive

/** One lint row: a link on [page] that resolves nowhere; [suggest] = the page it was likely meant to be. */
data class LintLink(val page: String, val link: String, val suggest: String? = null, val kind: String? = null)

/**
 * Lint as the server reports it (src/vault/maintenance.py lint l.69): typos (`broken_links`, each
 * with a suggestion) apart from links to pages not written yet (`unwritten_links`) and planned
 * pages (`planned_links`).
 */
data class LintReport(
    val typos: List<LintLink>,
    val unwritten: List<LintLink>,
    val planned: List<LintLink>,
    val pages: Int,
    /** True when built on the phone from the graph (an older server without `GET /api/vault/lint`). */
    val approximate: Boolean,
)

object Lint {
    /** The server's lint dict ({folder, pages, clipped, findings}). */
    fun parseServer(text: String): LintReport {
        val o = OutisJson.parseToJsonElement(text) as JsonObject
        val f = (o["findings"] as? JsonObject) ?: o
        fun rows(key: String) = (f[key] as? JsonArray).orEmpty().mapNotNull { el ->
            val r = el as? JsonObject ?: return@mapNotNull null
            LintLink(
                page = r["page"]?.jsonPrimitive?.content.orEmpty(),
                link = r["link"]?.jsonPrimitive?.content.orEmpty(),
                suggest = (r["suggest"] as? JsonPrimitive)?.content ?: (r["stub"] as? JsonPrimitive)?.content,
                kind = (r["kind"] as? JsonPrimitive)?.content,
            )
        }
        return LintReport(rows("broken_links"), rows("unwritten_links"), rows("planned_links"),
            o["pages"]?.jsonPrimitive?.intOrNull ?: 0, approximate = false)
    }

    /** `_squash` (src/vault/maintenance.py): case, spacing and punctuation do not count. */
    fun squash(s: String) = s.lowercase().filter { it in 'a'..'z' || it in '0'..'9' }

    /**
     * Phone-side approximation from GET /api/vault/graph: each edge to an `unresolved` node is a
     * link to a missing page; one whose name is a page name up to case / spacing / punctuation or a
     * near spelling (ratio >= 0.85, like NOTEBOOK_LINT_TYPO_SIMILARITY) is a typo, the rest are
     * pages not written yet. Moved-page detection and `planned:` need the server.
     */
    fun fromGraph(graph: Graph, names: List<NamePage>): LintReport {
        val byId = graph.nodes.associateBy { it.id }
        val squashed = LinkedHashMap<String, String>()
        names.filter { !it.path.startsWith("Plans/") }.sortedBy { it.path.count { c -> c == '/' } }.forEach { n ->
            squashed.putIfAbsent(squash(n.title.ifBlank { WikiResolver.stem(n.path) }), n.path)
            n.aliases.forEach { a -> squashed.putIfAbsent(squash(a), n.path) }
        }
        val typos = ArrayList<LintLink>()
        val unwritten = ArrayList<LintLink>()
        val seen = HashSet<Pair<String, String>>()
        for (e in graph.edges) {
            val dst = byId[e.t] ?: continue
            if (dst.kind != "unresolved") continue
            val src = byId[e.s] ?: continue
            if (!seen.add(src.path to dst.title.lowercase())) continue
            val hit = suggest(dst.title, squashed)
            if (hit != null) typos += LintLink(src.path, dst.title, hit, "typo") else unwritten += LintLink(src.path, dst.title)
        }
        return LintReport(typos.sortedBy { it.page }, unwritten.sortedBy { it.page }, emptyList(),
            graph.nodes.count { it.kind == "page" }, approximate = true)
    }

    fun suggest(link: String, squashed: Map<String, String>): String? {
        val bare = link.substringAfterLast('/')
        val sq = squash(bare)
        if (sq.isEmpty()) return null
        squashed[sq]?.let { return it }
        if (sq.length < 4) return null
        return squashed.entries.map { it to ratio(sq, it.key) }.filter { it.second >= 0.85 }.maxByOrNull { it.second }?.first?.value
    }

    /** difflib-like similarity: 2 * matches / total, with matches = LCS length. */
    fun ratio(a: String, b: String): Double {
        if (a.isEmpty() && b.isEmpty()) return 1.0
        if (kotlin.math.abs(a.length - b.length) * 2 > a.length + b.length) return 0.0
        val dp = IntArray(b.length + 1)
        for (i in 1..a.length) {
            var prev = 0
            for (j in 1..b.length) {
                val tmp = dp[j]
                dp[j] = if (a[i - 1] == b[j - 1]) prev + 1 else maxOf(dp[j], dp[j - 1])
                prev = tmp
            }
        }
        return 2.0 * dp[b.length] / (a.length + b.length)
    }

}
