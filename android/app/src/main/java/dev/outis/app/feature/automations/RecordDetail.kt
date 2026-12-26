package dev.outis.app.feature.automations

import kotlinx.serialization.json.JsonObject
import kotlin.math.roundToInt

/** The Organise part of a run record (web automations/runs.js:237-269 `organiseHtml`, `_reviewHtml`). */
data class OrganiseInfo(
    /** "3 applied · 1 skipped · ~12k tokens". */
    val stats: String?,
    /** Review jury: verdict word, reason, "seriously worse: ..." (empty when none). */
    val juryVerdict: String?,
    val juryReason: String,
    val jurySerious: String,
    val metrics: List<String>,
    /** "Tidy: 2 ops in 1 call · ..." */
    val perspectives: String?,
    /** The per-change model review line, and the changes it refused. */
    val changeReview: String?,
    val refused: List<String>,
    val findings: List<String>,
)

/** Changes of a Harvest record grouped by the item they came from (web runs.js:309-325). */
data class HarvestGroup(val ref: String, val kind: String, val name: String, val items: List<RecordItem>)

/** An item Harvest will try again, or gave up on (`retry` / `gave_up`). */
data class HarvestPending(val ref: String, val kind: String, val item: String, val note: String)

/** What a run record shows beyond its plain changes: Organise and Harvest runs (web automations/runs.js:200-363). */
object RecordDetail {
    private val VERDICT = mapOf("keep" to "kept", "report" to "reported", "undo" to "undone")
    private val REVIEW = linkedMapOf("accept" to "accepted", "reject" to "rejected", "edit" to "edited", "unreviewed" to "not reviewed")
    private val HARVEST_KIND = mapOf("chats" to "chat", "documents" to "document", "notes" to "note", "research" to "research", "email" to "email")

    fun isOrganise(rec: JsonObject?): Boolean = rec.has("organise") || rec.jos("ops").isNotEmpty()

    /** Web runs.js:328 `_isHarvest`. */
    fun isHarvest(rec: JsonObject?): Boolean =
        rec.jos("items").any { it.js("ref") != null } || rec.ja("retry").isNotEmpty() || rec.ja("gave_up").isNotEmpty()

    private fun kTokens(n: Int) = "~${(n / 1000.0).roundToInt()}k tokens"

    fun reviewCounts(rows: List<JsonObject>): String {
        val n = rows.groupingBy { it.js("verdict").orEmpty() }.eachCount()
        return REVIEW.keys.filter { (n[it] ?: 0) > 0 }.joinToString(", ") { "${n[it]} ${REVIEW[it]}" }
    }

    fun organise(rec: JsonObject?): OrganiseInfo? {
        if (rec == null || !isOrganise(rec)) return null
        val o = rec.jo("organise")
        val stats = listOf("applied", "skipped", "dropped", "failed", "clusters", "indexed")
            .mapNotNull { k -> o.ji(k)?.takeIf { it != 0 }?.let { "$it ${if (k == "indexed") "folder indexes" else k}" } }
        val tokens = o.ji("tokens")?.takeIf { it > 0 }
        val statLine = if (stats.isNotEmpty() || tokens != null) {
            (stats + listOfNotNull(tokens?.let(::kTokens))).joinToString(" · ")
        } else null
        val rv = rec.jo("review")
        val verdict = rv.js("verdict")?.let { VERDICT[it] ?: it }
        val serious = rv.jstrs("serious").takeIf { it.isNotEmpty() }?.let { "seriously worse: ${it.joinToString(", ")}" }.orEmpty()
        val lenses = o.jos("lenses").filter { (it.ji("calls") ?: 0) > 0 }
        val persp = lenses.takeIf { it.isNotEmpty() }?.joinToString(" · ") { l ->
            val calls = l.ji("calls") ?: 0
            val ops = l.ji("ops") ?: 0
            val ok = l.ji("ok") ?: calls
            "${l.js("name").orEmpty()}: $ops op${if (ops == 1) "" else "s"} in $calls call${if (calls == 1) "" else "s"}" +
                if (ok < calls) " (${calls - ok} failed)" else ""
        }
        val hr = o.jo("hunk_review")
        var review: String? = null
        var refused = emptyList<String>()
        if (hr != null && ((hr.ji("reviewed") ?: 0) > 0 || (hr.ji("unreviewed") ?: 0) > 0 || hr.js("off") != null)) {
            val bits = listOf("accepted", "rejected", "edited", "unreviewed").mapNotNull { k ->
                hr.ji(k)?.takeIf { it > 0 }?.let { "$it ${if (k == "unreviewed") "not reviewed" else k}" }
            }.toMutableList()
            hr.ji("tokens")?.takeIf { it > 0 }?.let { bits += kTokens(it) }
            hr.js("off")?.let { bits += it }
            review = bits.joinToString(" · ").ifEmpty { "nothing to review" }
            refused = rec.jos("skipped").filter { x -> x.jos("review").any { it.js("verdict") == "reject" } }.take(8).map { x ->
                val why = x.jos("review").firstOrNull { it.js("verdict") == "reject" }.js("reason") ?: x.js("why").orEmpty()
                "${x.js("op").orEmpty()} ${x.js("titles").orEmpty()}".trim() + " — not applied: $why"
            }
        }
        return OrganiseInfo(
            stats = statLine,
            juryVerdict = verdict,
            juryReason = rv.js("reason") ?: rv.js("note") ?: "",
            jurySerious = serious,
            metrics = rv.jstrs("lines"),
            perspectives = persp,
            changeReview = review,
            refused = refused,
            findings = o.jstrs("findings").take(8),
        )
    }

    /** The muted tail of an applied op: reason, who proposed it, untrusted, re-resolved, review (web runs.js:274-277). */
    fun opDetail(rec: JsonObject?, n: Int): String? {
        val op = rec.jos("ops").firstOrNull { it.ji("n") == n } ?: return null
        val names = rec.jo("organise").jos("lenses").associate { (it.js("id") ?: "") to (it.js("name") ?: "") }
        val by = op.jstrs("proposed_by").joinToString(", ") { p -> names[p]?.takeIf { it.isNotBlank() } ?: p.removePrefix("persona:") }
        val parts = listOfNotNull(
            op.js("reason")?.takeIf { it.isNotBlank() },
            by.takeIf { it.isNotBlank() },
            op.js("trust")?.takeIf { it != "trusted" }?.let { "untrusted" },
            op.jstrs("re_resolved").takeIf { it.isNotEmpty() }?.let { "after change ${it.joinToString(", ")}" },
            op.jos("review").takeIf { it.isNotEmpty() }?.let { "review: ${reviewCounts(it)}" },
        )
        val rows = op.jos("review").filter { it.js("verdict") == "reject" || it.js("verdict") == "edit" }
            .map { "review ${REVIEW[it.js("verdict")]}: ${it.js("reason").orEmpty()}" }
        return (listOf(parts.joinToString(" · ")) + rows).filter { it.isNotBlank() }.joinToString("\n").ifBlank { null }
    }

    /** Harvest changes grouped by source item, in the record's order. */
    fun harvestGroups(rec: JsonObject?): List<HarvestGroup> {
        val items = RunLogic.recordItems(rec)
        val raw = rec.jos("items")
        val groups = linkedMapOf<String, HarvestGroup>()
        raw.forEachIndexed { i, it ->
            val ref = it.js("ref") ?: return@forEachIndexed
            val g = groups.getOrPut(ref) {
                HarvestGroup(ref, HARVEST_KIND[it.js("source")] ?: it.js("source") ?: "item", it.js("after").orEmpty().replace(Regex("^[a-z]+: "), ""), emptyList())
            }
            groups[ref] = g.copy(items = g.items + items[i])
        }
        return groups.values.toList()
    }

    /** Record items without a source ref (Harvest's "Other changes"). */
    fun harvestLoose(rec: JsonObject?): List<RecordItem> {
        val items = RunLogic.recordItems(rec)
        return rec.jos("items").mapIndexedNotNull { i, it -> if (it.js("ref") == null) items[i] else null }
    }

    fun harvestRetry(rec: JsonObject?): List<HarvestPending> = rec.jos("retry").map { r ->
        HarvestPending(r.js("ref").orEmpty(), HARVEST_KIND[r.js("source")] ?: r.js("source") ?: "item",
            r.js("item").orEmpty().replace(Regex("^[a-z]+ "), ""), "try ${r.js("try").orEmpty()} of ${r.js("of").orEmpty()}: ${r.js("why").orEmpty()}")
    }

    fun harvestGaveUp(rec: JsonObject?): List<HarvestPending> = rec.jos("gave_up").map { g ->
        HarvestPending(g.js("ref").orEmpty(), HARVEST_KIND[g.js("source")] ?: g.js("source") ?: "item",
            g.js("item").orEmpty().replace(Regex("^[a-z]+ "), ""), g.js("why").orEmpty() + if ((g.ji("tries") ?: 0) > 0) "" else " (refused, not retried)")
    }

    /**
     * Where a source ref opens (web automations/actions.js:279-316 `openSourceRef`): (feature key, arg); `chat` = a chat id.
     * null when the ref is not openable.
     */
    fun refTarget(ref: String): Pair<String, String>? {
        if (!Regex("^(chat|doc|note|research|email):.").containsMatchIn(ref)) return null
        val kind = ref.substringBefore(':')
        val id = ref.substringAfter(':')
        return when (kind) {
            "chat" -> "chat" to id
            "doc" -> "library" to id
            "note" -> "notes" to (if ('/' in id || id.lowercase().endsWith(".md")) id else "$id.md")
            "research" -> "research" to id
            else -> "email" to ref
        }
    }
}
