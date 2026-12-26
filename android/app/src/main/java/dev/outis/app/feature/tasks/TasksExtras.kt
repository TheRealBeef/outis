package dev.outis.app.feature.tasks

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.temporal.ChronoUnit

/** Tasks T16 on Android (web static/js/tasks/attachments.js, templates.js, stats.js; routes
 * src/tasks/routes/extras.py): attachments, duplicate, templates, Stats. Pure logic; screens in
 * TasksExtrasUi.kt. */

/** A linked item: [kind] file (workspace path) | page (wiki path) | email (Message-ID). */
@Serializable
data class TaskAttachment(val id: String = "", val kind: String = "page", val ref: String = "", val title: String = "")

/** A saved task or list template (`GET /api/todos/templates`); counts only, the body stays on the server. */
@Serializable
data class TaskTemplate(
    val id: String,
    val kind: String = "task",
    val name: String = "",
    val title: String = "",
    val subtasks: Int = 0,
    val checklist: Int = 0,
    @SerialName("list_id") val listId: String? = null,
    val priority: String? = null,
    val tags: List<String> = emptyList(),
    val columns: List<String> = emptyList(),
    val tasks: Int = 0,
    @SerialName("list_kind") val listKind: String? = null,
)

/** `GET /api/todos/stats` (src/tasks/stats.py). */
@Serializable
data class TaskStats(
    val days: Int = 365,
    val start: String = "",
    val end: String = "",
    val completed: List<DayCount> = emptyList(),
    val total: Int = 0,
    val today: Int = 0,
    val week: Int = 0,
    @SerialName("wont_do") val wontDo: Int = 0,
    val streak: Streak = Streak(),
    val open: Int = 0,
    val overdue: Int = 0,
    val lists: List<ListStat> = emptyList(),
) {
    @Serializable data class DayCount(val day: String, val count: Int = 0)
    @Serializable data class Streak(val current: Int = 0, val best: Int = 0)
    @Serializable data class ListStat(val id: String, val name: String = "", val color: String? = null, val open: Int = 0,
                                      val overdue: Int = 0, val done: Int = 0, val closed: Boolean = false)
}

object TaskAttachments {
    const val FILE = "file"
    const val PAGE = "page"
    const val EMAIL = "email"
    val KINDS = listOf(PAGE to "Wiki page", FILE to "Workspace file", EMAIL to "Email")

    /** The screen and arg that open an attachment: Notes (page path), Workspace (file path), Email (`email:<Message-ID>`). */
    fun target(a: TaskAttachment): Pair<String, String>? = when (a.kind) {
        PAGE -> "notes" to a.ref
        FILE -> "workspace" to a.ref
        EMAIL -> "email" to "email:${a.ref}"
        else -> null
    }

    fun label(a: TaskAttachment): String = a.title.ifBlank {
        if (a.kind == EMAIL) "Email" else a.ref.substringAfterLast('/').removeSuffix(".md").ifBlank { a.ref }
    }

    /** Search length the picker waits for (attachments.js `_search`: files need a query, emails two letters). */
    fun minQuery(kind: String): Int = when (kind) { FILE -> 1; EMAIL -> 2; else -> 0 }
}

object TaskTemplates {
    /** Second line of a template row (templates.js): what it carries. */
    fun summary(t: TaskTemplate): String {
        fun n(c: Int, w: String) = "$c $w${if (c == 1) "" else "s"}"
        return if (t.kind == "list") listOfNotNull(
            n(t.tasks, "task"), t.columns.takeIf { it.isNotEmpty() }?.let { n(it.size, "section") },
        ).joinToString(" · ")
        else listOfNotNull(
            t.title.takeIf { it.isNotBlank() && it != t.name },
            t.subtasks.takeIf { it > 0 }?.let { n(it, "subtask") },
            t.checklist.takeIf { it > 0 }?.let { n(it, "checklist item") },
            t.priority?.takeIf { it != "none" }?.let { "$it priority" },
            t.tags.takeIf { it.isNotEmpty() }?.joinToString(" ") { "#$it" },
        ).joinToString(" · ")
    }
}

object TaskStatsLogic {
    /** One heatmap cell: [day] null = padding before the first day. */
    data class Cell(val day: LocalDate?, val count: Int, val level: Int)

    /** 0..4 as stats.js `_level`: small maxima count straight, larger ones scale. */
    fun level(n: Int, max: Int): Int = when {
        n <= 0 -> 0
        max <= 4 -> minOf(4, n)
        else -> minOf(4, Math.ceil(n.toDouble() / max * 4).toInt())
    }

    /** Week columns (Monday first) of 7 cells from start to end. */
    fun weeks(s: TaskStats): List<List<Cell>> {
        val start = CalParse.date(s.start) ?: return emptyList()
        val end = CalParse.date(s.end) ?: return emptyList()
        if (end < start) return emptyList()
        val counts = s.completed.associate { it.day to it.count }
        val max = counts.values.maxOrNull() ?: 0
        val lead = start.dayOfWeek.value - DayOfWeek.MONDAY.value
        val cells = MutableList(lead) { Cell(null, 0, 0) }
        val n = ChronoUnit.DAYS.between(start, end).toInt()
        for (i in 0..n) {
            val d = start.plusDays(i.toLong())
            val c = counts[d.toString()] ?: 0
            cells += Cell(d, c, level(c, max))
        }
        while (cells.size % 7 != 0) cells += Cell(null, 0, 0)
        return cells.chunked(7)
    }

    fun days(n: Int): String = "$n day${if (n == 1) "" else "s"}"
}
