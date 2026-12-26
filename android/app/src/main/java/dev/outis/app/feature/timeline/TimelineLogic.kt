package dev.outis.app.feature.timeline

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.RelTime
import java.time.LocalDate
import java.time.ZoneId

/** Timeline display rules (pure; JVM-tested). Kinds / statuses / rels: src/constants.py `TIMELINE_*`. */
object TimelineLogic {
    val KINDS = listOf("event" to "Event", "change" to "Change", "deadline" to "Deadline", "goal" to "Goal")
    val STATUS_KINDS = setOf("deadline", "goal")
    val STATUSES = listOf("open" to "Open", "met" to "Met", "missed" to "Missed", "dropped" to "Dropped")
    val RELS = listOf("at" to "On", "by" to "By", "from" to "From", "until" to "Until")

    /** `YYYY`, `YYYY-Qn`, `YYYY-MM` or `YYYY-MM-DD` (src/timeline/dates.py `_WHEN`). */
    private val WHEN = Regex("""^(\d{4})(?:-[Qq]([1-4])|-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?)?$""")

    /** Rels that take an optional end (a span, "2024 to 2025"): On or in / From. */
    fun spanRel(rel: String): Boolean = rel == "at" || rel == "from"

    fun validWhen(s: String, blankOk: Boolean = false): Boolean {
        val t = s.trim()
        if (t.isEmpty()) return blankOk
        val m = WHEN.matchEntire(t) ?: return false
        val day = m.groupValues[4]
        if (day.isEmpty()) return true
        return attempt { LocalDate.parse(t) }.isSuccess
    }

    /** A memory's date field: [validWhen] with an optional leading `~` (approximate). */
    fun validFuzzy(s: String): Boolean = validWhen(s.trim().removePrefix("~"), blankOk = true)

    data class Group(val title: String, val entries: List<TimelineEntry>)

    /**
     * Open goals and deadlines first (by date), then the rest by year, newest year first (oldest first inside a
     * year). [hideHistory] drops History-derived changes (dated when Outis recorded them, not when they happened).
     */
    fun groups(entries: List<TimelineEntry>, hideHistory: Boolean = false): List<Group> {
        val shown = entries.filter { !(hideHistory && it.basis == "history") }
        val (goals, rest) = shown.partition { it.open }
        val out = mutableListOf<Group>()
        if (goals.isNotEmpty()) out += Group("Goals and deadlines", goals.sortedBy { it.start.orEmpty().ifEmpty { "9999" } })
        rest.groupBy { it.year.ifBlank { "Undated" } }.toSortedMap(compareByDescending { it })
            .forEach { (y, list) -> out += Group(y, list.sortedBy { it.start.orEmpty() }) }
        return out
    }

    fun kindLabel(kind: String): String = KINDS.firstOrNull { it.first == kind }?.second ?: kind.replaceFirstChar { it.uppercase() }

    /** The row title: "Goal: reach profitability", "Goal (met): ...", plain text for events. */
    fun title(e: TimelineEntry): String {
        if (!e.hasStatus) return e.text
        val st = e.status?.takeIf { it != "open" }?.let { " ($it)" }.orEmpty()
        return kindLabel(e.kind) + st + ": " + e.text
    }

    /** "by 2027 · from a chat · unconfirmed". */
    fun subtitle(e: TimelineEntry): String = listOfNotNull(
        e.label.ifBlank { e.whenText }.ifBlank { null },
        if (e.kind == "change" && !e.hasStatus) "change" else null,
        e.sourceLabel?.ifBlank { null }?.let { "from $it" },
        if (e.origin == "derived") "derived" else null,
        if (!e.confirmed) "unconfirmed" else null,
        if (!e.trusted) "untrusted source" else null,
    ).joinToString(" · ")

    /** Where the row opens: (feature key, arg); null = nowhere. */
    fun target(e: TimelineEntry): Pair<String, String>? {
        if (e.link.isNullOrEmpty()) return null
        return when (e.linkStr("type")) {
            "entity" -> e.linkStr("id")?.let { "entities" to it }
            "history" -> e.linkStr("entity")?.let { "entities" to it }
            "memory" -> e.linkStr("id")?.let { "memory" to it }
            "project" -> e.linkStr("id")?.let { "projects" to "$it/overview" }
            "lead" -> e.linkStr("project")?.let { "projects" to "$it/overview" }
            "page" -> e.linkStr("path")?.let { "notes" to it }
            else -> null
        }
    }

    /** Roll-up line: "14 · 2 overdue · next: Call Anna, 18 Nov". */
    fun rollupLine(r: TimelineRollup, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String =
        listOfNotNull(
            "${r.count}",
            if (r.overdue > 0) "${r.overdue} overdue" else null,
            r.next?.let { n -> "next: " + n.title + (dueText(n.due, today, zone)?.let { ", $it" } ?: "") },
        ).joinToString(" · ")

    /** A roll-up item's date: "18 Nov" (all day), "18 Nov, 14:00"; year added outside [today]'s year. */
    fun dueText(due: String?, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String? {
        val d = due?.trim().orEmpty()
        if (d.isEmpty()) return null
        if (d.length == 10) return attempt { DateText.shortDate(LocalDate.parse(d), today) }.getOrNull()
        val t = RelTime.parse(d)?.atZone(zone) ?: return null
        return DateText.shortDate(t.toLocalDate(), today) + ", " + DateText.time(t)
    }

    /** Where a roll-up item opens in Tasks: (feature key, arg). */
    fun rollupTarget(r: TimelineRollup, item: TimelineRollupItem): Pair<String, String> =
        if (r.key == "calendar") "tasks" to "calendar:event:${item.id}" else "tasks" to item.id

    /** Memory "true from / until" -> the entry to write; null when both are blank (clear). */
    fun memoryDraft(from: String, until: String): TimelineDraft? {
        val f = from.trim()
        val u = until.trim()
        if (f.isEmpty() && u.isEmpty()) return null
        val approx = f.startsWith("~") || u.startsWith("~")
        val fw = f.removePrefix("~")
        val uw = u.removePrefix("~")
        return when {
            fw.isNotEmpty() && uw.isNotEmpty() -> TimelineDraft("change", fw, uw, approx, "at")
            fw.isNotEmpty() -> TimelineDraft("change", fw, "", approx, "from")
            else -> TimelineDraft("change", uw, "", approx, "until")
        }
    }

    /** A memory's entry back into ("from", "until") field text (`~` = approximate). */
    fun memoryFields(e: TimelineEntry?): Pair<String, String> {
        if (e == null || e.whenText.isBlank()) return "" to ""
        val a = if (e.approx) "~" else ""
        return when (e.rel ?: "at") {
            "until", "by" -> "" to a + e.whenText
            else -> a + e.whenText to (e.end?.takeIf { it.isNotBlank() }?.let { a + it } ?: "")
        }
    }
}
