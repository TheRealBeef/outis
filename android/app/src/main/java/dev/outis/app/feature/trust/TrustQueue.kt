package dev.outis.app.feature.trust

import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneOffset

/** The web's filter chips, in its order and words (trust/review.js:81-82). */
enum class TrustChip(val wire: String, val label: String) {
    HITS("hits", "Scan hits"),
    CLEAN("clean", "Model: clean, no hits"),
    UNCHECKED("unchecked", "Not checked by model"),
    STALE("stale", "Stale"),
    RECENT("recent", "Last 7 days"),
    OLD("old", "Older than 30 days"),
}

/** The tri-state of "Select all shown" (trust/review.js:493-497). */
enum class SelectAllState { NONE, SOME, ALL }

/** Parses the server's ISO times (`_iso`, src/trust/review.py:114-119) to epoch millis; null when unreadable. */
fun parseTrustTime(iso: String?): Long? {
    if (iso.isNullOrBlank()) return null
    return dev.outis.app.core.ui.RelTime.millis(iso)
}

private const val DAY_MS = 86_400_000.0

/** Pure state of the review list: the view (all / one store / kept), filter chips, search and the ticked rows. */
data class TrustQueue(
    val items: List<TrustItem> = emptyList(),
    /** "all", a store key, or "kept". */
    val view: String = VIEW_ALL,
    val chips: Set<TrustChip> = emptySet(),
    val search: String = "",
    val selected: Set<String> = emptySet(),
) {
    /** Items still in the queue (not kept, snoozed or dismissed). */
    val openItems: List<TrustItem> get() = items.filter { it.queue == null }
    val keptItems: List<TrustItem> get() = items.filter { it.queue != null }

    fun visible(now: Long = System.currentTimeMillis()): List<TrustItem> {
        if (view == VIEW_KEPT) return keptItems.filter(::searchOk)
        return openItems
            .filter { (view == VIEW_ALL || it.store == view) && chipOk(it, now) && searchOk(it) }
            .sortedWith(ORDER)
    }

    /** Open-item counts per store (the kind chips). */
    fun storeCounts(): Map<String, Int> = openItems.groupingBy { it.store }.eachCount()

    /** Counts shown on each filter chip, over the current store view (trust/review.js:436-443). */
    fun chipCounts(now: Long = System.currentTimeMillis()): Map<TrustChip, Int> {
        val base = openItems.filter { view == VIEW_ALL || it.store == view }
        return TrustChip.entries.associateWith { c -> base.count { chipMatch(c, it, now) } }
    }

    fun chosen(now: Long = System.currentTimeMillis()): List<TrustItem> = visible(now).filter { it.itemKey in selected }

    fun selectAllState(now: Long = System.currentTimeMillis()): SelectAllState {
        val shown = visible(now)
        val n = shown.count { it.itemKey in selected }
        return when {
            shown.isEmpty() || n == 0 -> SelectAllState.NONE
            n == shown.size -> SelectAllState.ALL
            else -> SelectAllState.SOME
        }
    }

    fun toggle(key: String): TrustQueue = copy(selected = if (key in selected) selected - key else selected + key)

    fun selectAllShown(on: Boolean, now: Long = System.currentTimeMillis()): TrustQueue {
        val keys = visible(now).map { it.itemKey }.toSet()
        return copy(selected = if (on) selected + keys else selected - keys)
    }

    /** Recent and old are exclusive (trust/review.js:1661). */
    fun toggleChip(c: TrustChip): TrustQueue {
        if (c in chips) return copy(chips = chips - c)
        var next = chips + c
        if (c == TrustChip.RECENT) next = next - TrustChip.OLD
        if (c == TrustChip.OLD) next = next - TrustChip.RECENT
        return copy(chips = next)
    }

    fun withItems(fresh: List<TrustItem>): TrustQueue {
        val keep = fresh.map { it.itemKey }.toSet()
        return copy(items = fresh, selected = selected.filter { it in keep }.toSet())
    }

    /** After an action on [done]: their ticks go. */
    fun unselect(done: List<TrustItem>): TrustQueue = copy(selected = selected - done.map { it.itemKey }.toSet())

    fun searchOk(it: TrustItem): Boolean {
        val q = search.trim().lowercase()
        if (q.isEmpty()) return true
        return listOf(it.title, it.source, it.origin, it.provenance, it.chatName, it.path, it.risk?.why, storeLabel(it.store))
            .any { v -> v != null && v.lowercase().contains(q) }
    }

    fun chipOk(it: TrustItem, now: Long): Boolean = chips.all { c -> chipMatch(c, it, now) }

    companion object {
        const val VIEW_ALL = "all"
        const val VIEW_KEPT = "kept"

        fun storeLabel(store: String): String = TRUST_STORE_LABELS[store] ?: store

        fun hits(it: TrustItem): Boolean = it.risk?.level.let { l -> !l.isNullOrEmpty() && l != "none" }
        fun cleanPass(it: TrustItem): Boolean = it.advice?.clean == true && it.risk?.level == "none"

        private fun ageDays(it: TrustItem, now: Long): Double? = parseTrustTime(it.at)?.let { (now - it) / DAY_MS }

        fun chipMatch(c: TrustChip, it: TrustItem, now: Long): Boolean = when (c) {
            TrustChip.HITS -> hits(it)
            TrustChip.CLEAN -> cleanPass(it)
            TrustChip.UNCHECKED -> it.advice == null
            TrustChip.STALE -> it.stale
            TrustChip.RECENT -> ageDays(it, now)?.let { d -> d <= 7 } == true
            TrustChip.OLD -> ageDays(it, now).let { d -> d == null || d > 30 }
        }

        private val RISK_RANK = mapOf("high" to 0, "medium" to 1, "none" to 3)

        /** Risk first, then score, reach, newest (trust/review.js:214-222). */
        val ORDER: Comparator<TrustItem> = Comparator { a, b ->
            val ka = sortKey(a)
            val kb = sortKey(b)
            for (i in ka.indices) {
                val c = ka[i].compareTo(kb[i])
                if (c != 0) return@Comparator c
            }
            0
        }

        private fun sortKey(it: TrustItem): List<Long> {
            val rank = it.risk?.let { r -> RISK_RANK[r.level] ?: 2 } ?: 2
            return listOf(rank.toLong(), -(it.risk?.score ?: 0).toLong(), -it.reach.toLong(), -(parseTrustTime(it.at) ?: 0L))
        }
    }
}

/** "..." > Group by origin / Group by store / No groups (trust/review.js:1229-1231); origin is the web's default. */
enum class TrustGrouping(val label: String) { ORIGIN("Group by origin"), STORE("Group by store"), NONE("No groups") }

/** One group of the review list (trust/review.js:572-584 `_groups`). */
data class TrustGroup(
    val key: String,
    val kind: String?,
    val value: String?,
    val rule: String?,
    val items: List<TrustItem>,
) {
    val hits: Int get() = items.count { TrustQueue.hits(it) }

    /** "3 items from example.com" (trust/review.js:597-607). */
    val name: String get() = if (kind == "store") TrustQueue.storeLabel(value.orEmpty()) else TrustText.originWords(kind, value)

    /** "Trust this source" is offered for a domain / sender / import group without a rule (trust/review.js:599). */
    val canAddRule: Boolean get() = kind in TRUST_RULE_KINDS && rule == null && !value.isNullOrBlank()
}

/** Pure grouping and folding of the review list. */
object TrustGroups {
    /** A group of this many items or more starts folded (trust/review.js:586 `GROUP_FOLD`). */
    const val FOLD = 5

    fun keyOf(it: TrustItem, mode: TrustGrouping): String =
        if (mode == TrustGrouping.STORE) "store:${it.store}" else "${it.originKind}:${it.origin}"

    /** Whether the list is grouped at all (trust/review.js:737): not in Kept, not for "No groups", not by store inside one store. */
    fun grouped(view: String, mode: TrustGrouping): Boolean =
        view != TrustQueue.VIEW_KEPT && mode != TrustGrouping.NONE && !(mode == TrustGrouping.STORE && view != TrustQueue.VIEW_ALL)

    /** Groups of the (already sorted) shown items: first item's rank first, then bigger groups (trust/review.js:572-584). */
    fun groups(shown: List<TrustItem>, mode: TrustGrouping): List<TrustGroup> {
        val by = LinkedHashMap<String, MutableList<TrustItem>>()
        for (it in shown) by.getOrPut(keyOf(it, mode)) { mutableListOf() }.add(it)
        return by.map { (key, items) ->
            val first = items[0]
            TrustGroup(
                key = key,
                kind = if (mode == TrustGrouping.STORE) "store" else first.originKind,
                value = if (mode == TrustGrouping.STORE) first.store else first.origin,
                rule = first.rule,
                items = items,
            )
        }.sortedWith { a, b ->
            val c = TrustQueue.ORDER.compare(a.items[0], b.items[0])
            if (c != 0) c else b.items.size - a.items.size
        }
    }

    /** Open unless folded by hand; big groups start folded except while a search or chip filters (trust/review.js:589-592). */
    fun isOpen(g: TrustGroup, expanded: Map<String, Boolean>, filtering: Boolean): Boolean =
        expanded[g.key] ?: (g.items.size < FOLD || filtering)
}

/** Words of the model-check banner and confirm (trust/review.js:449-455, 1162-1178). */
object TrustBatchText {
    fun banner(b: TrustBatch): String {
        val tokens = b.budget?.let { " · at most ~${Math.round(it.maxTokens / 1000.0)}k tokens" } ?: ""
        if (b.running) return "Checking with model: ${b.done} of ${b.total}$tokens. Advice only, nothing is marked."
        val parts = mutableListOf("${b.clean} clean", "${b.flagged} flagged")
        if (b.failed > 0) parts.add("${b.failed} not checked")
        return "Model check ${if (b.cancelled) "cancelled" else "done"}: ${parts.joinToString(", ")}${if (b.error.isNotBlank()) " (${b.error})" else ""}."
    }

    fun confirmTitle(n: Int): String = "Check $n item${if (n == 1) "" else "s"} with the model?"

    fun confirmBody(n: Int, asked: Int, budget: TrustBatchBudget?): String =
        "Send $n item${if (n == 1) "" else "s"} to the reviewer model (Settings > Roles, Approval reviewer) one at a time, in the background after chat turns.\n\n" +
            "Budget: up to $n calls, at most about ${budget?.let { Math.round(it.maxTokens / 1000.0).toString() } ?: "?"}k tokens." +
            (if (asked > n) " Only the first $n are checked in one run." else "") +
            " Advice only: nothing is marked trusted. Cancel any time."

    fun staleTitle(n: Int): String = "Dismiss $n stale item${if (n == 1) "" else "s"}?"

    fun staleBody(n: Int): String =
        "These $n items look unused: chats with an old outside-content mark, or pages nothing links to that are older than 30 days. Dismissing takes them out of the queue; they stay untrusted and nothing is deleted."

    fun ruleBody(kind: String?, value: String?): String =
        "Items ${TrustText.originWords(kind, value)} that the scan finds nothing in are marked trusted now and whenever Trust lists new ones. Each shows under \"Trusted by rule\" so you can spot-check it. Items with scan hits and chats stay in the queue. Remove the rule in Trust > Trust rules."

    fun ruleToast(r: TrustRuleAdded): String =
        "Rule added: ${r.marked.size} marked trusted" + (if (r.skipped > 0) ", ${r.skipped} with scan hits left to review" else "")

    /** Size of an upload row: "512 B" / "12 KB" (trust/review.js:622). */
    fun size(bytes: Long?): String = when {
        bytes == null || bytes <= 0 -> ""
        bytes < 1024 -> "$bytes B"
        else -> "${Math.round(bytes / 1024.0)} KB"
    }
}
