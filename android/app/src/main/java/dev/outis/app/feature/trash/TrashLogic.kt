package dev.outis.app.feature.trash

import java.time.Instant
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.roundToLong

/** The web Trash view's text and filtering (static/js/data/trash.js), kept pure for tests. */
object TrashLogic {
    /** A filter pill: "" = All. */
    data class Chip(val key: String, val label: String, val count: Int)

    /** Items of [filter] ("" = all) whose title or detail contains [query] (data/trash.js:270-274). */
    fun visible(items: List<TrashItem>, filter: String, query: String): List<TrashItem> {
        val q = query.trim().lowercase()
        return items.filter { i ->
            (filter.isEmpty() || i.source == filter) && (q.isEmpty() || "${i.title} ${i.detail}".lowercase().contains(q))
        }
    }

    /** All + every source that has items or is the picked filter, in the server's order (data/trash.js:286-290). */
    fun chips(items: List<TrashItem>, sources: List<TrashSource>, filter: String): List<Chip> {
        val counts = items.groupingBy { it.source }.eachCount()
        val known = sources.map { it.key }.toSet()
        val extra = counts.keys.filter { it !in known }.map { k -> TrashSource(k, items.first { it.source == k }.sourceLabel ?: k) }
        return listOf(Chip("", "All", items.size)) + (sources + extra)
            .filter { (counts[it.key] ?: 0) > 0 || it.key == filter }
            .map { Chip(it.key, it.label.ifBlank { it.key }, counts[it.key] ?: 0) }
    }

    /** The line under the title (data/trash.js:279-281). */
    fun description(keepDays: Int): String =
        if (keepDays > 0) "Everything deleted anywhere in Outis waits here $keepDays days, then is deleted forever. Restore puts one back where it was."
        else "Everything deleted anywhere in Outis waits here until you empty the trash. Restore puts one back where it was."

    fun countLabel(n: Int): String = "$n item${if (n == 1) "" else "s"}"

    private fun parse(iso: String?): Instant? = dev.outis.app.core.ui.RelTime.parse(iso)

    /** When it went to the Trash ([RelTime]); "" when unknown. */
    fun whenText(iso: String?, now: Instant = Instant.now()): String = parse(iso)?.let { dev.outis.app.core.ui.RelTime.of(it, now) }.orEmpty()

    /** "12 days left" / "deleted forever soon"; "" when kept until emptied (data/trash.js:200-206). */
    fun leftText(iso: String?, keepDays: Int, now: Instant = Instant.now()): String {
        if (keepDays <= 0) return ""
        val t = parse(iso) ?: return ""
        val days = max(0.0, ceil(keepDays - (now.toEpochMilli() - t.toEpochMilli()) / 86_400_000.0)).toLong()
        return if (days <= 0) "deleted forever soon" else "$days day${if (days == 1L) "" else "s"} left"
    }

    /** The meta line of a row: detail · when · left (data/trash.js:321). */
    fun meta(i: TrashItem, keepDays: Int, now: Instant = Instant.now()): String =
        listOf(i.detail, whenText(i.deletedAt, now), leftText(i.deletedAt, keepDays, now)).filter { it.isNotBlank() }.joinToString(" · ")

    /** The Empty confirm (data/trash.js:356-361). */
    fun emptyConfirm(n: Int, label: String?): String =
        "Delete $n item${if (n == 1) "" else "s"}${if (!label.isNullOrBlank()) " ($label)" else ""} in the Trash forever? This can't be undone."

    /** The Delete forever confirm (data/trash.js:343). */
    fun purgeConfirm(title: String): String = "Delete \"$title\" forever? This can't be undone."
}
