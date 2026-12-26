package dev.outis.app.feature.tasks

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/** Tasks parity logic (web static/js/tasks/listView.js, board.js GROUPS, taskFilters.js, multiSelect.js,
 * planDay.js, detail.js planning fields). Pure functions; the screens live in TasksPlanningUi.kt. */

/** A saved filter (src/tasks/filters.py `clean`); every part optional, empty = any. */
@Serializable
data class TaskFilter(
    val id: String = "",
    val name: String = "",
    val lists: List<String> = emptyList(),
    val tags: List<String> = emptyList(),
    val priority: List<String> = emptyList(),
    val due: String = "any",
    val sources: List<String> = emptyList(),
    val status: String = "open",
)

/** `POST /api/todos/plan-day` draft (src/tasks/plan_day.py `_parse`); nothing changes until Apply. */
@Serializable
data class PlanDraft(val note: String = "", val plan: List<PlanStep> = emptyList())

@Serializable
data class PlanStep(val id: String, val title: String = "", val time: String = "", val why: String = "")

/** A linkable project (`GET /api/projects`): id and name only. */
data class ProjectChoice(val id: String, val name: String)

object TasksView {
    /** Sort choices (listView.js SORTS); "due" keeps the server order. */
    val SORTS = listOf("due" to "Date", "manual" to "Manual order", "priority" to "Priority", "title" to "Title", "created" to "Newest first")

    /** Group choices: the list view's (listView.js GROUPINGS) plus the board's tag / source / matrix (board.js GROUPS). */
    val GROUPS = listOf(
        "auto" to "Default", "none" to "None", "list" to "List", "priority" to "Priority", "date" to "Date",
        "tag" to "Tag", "source" to "Source", MATRIX to "Eisenhower matrix",
    )
    const val MATRIX = "matrix"

    val DUE_LANES = listOf("overdue" to "Overdue", "today" to "Today", "tomorrow" to "Tomorrow", "week" to "This week",
        "later" to "Later", "none" to "No date")
    internal val PRIORITY_LANES = listOf("high" to "High", "medium" to "Medium", "low" to "Low", "none" to "No priority")
    internal val SOURCE_LANES = listOf("ticktick" to "TickTick", "outis" to "Outis only", "mirrored" to "Mirrored",
        "wiki" to "From the wiki", "timeline" to "Timeline")
    /** Quadrant keys: u/n = urgent or not, i/n = important or not (board.js MATRIX_LANES). */
    val MATRIX_LANES = listOf("ui" to "Urgent and important", "ni" to "Important, not urgent",
        "un" to "Urgent, not important", "nn" to "Neither")
    private val PRIO = mapOf("high" to 0, "medium" to 1, "low" to 2, "none" to 3)

    data class Options(val sort: String = "due", val group: String = "auto") {
        val isDefault: Boolean get() = sort == "due" && group == "auto"
    }

    fun options(sort: String?, group: String?): Options =
        Options(sort?.takeIf { s -> SORTS.any { it.first == s } } ?: "due", group?.takeIf { g -> GROUPS.any { it.first == g } } ?: "auto")

    /** The per-view key options are kept under (listView.js `_listKey`); null = a view without options. */
    fun key(sel: TaskSel): String? = when (sel) {
        is TaskSel.Smart -> "smart:${sel.view}"
        is TaskSel.ListSel -> "list:${sel.list.id}"
        is TaskSel.TagSel -> "tag:${sel.tag}"
        is TaskSel.FilterSel -> "filter:${sel.filter.id}"
        else -> null
    }

    /** overdue | today | tomorrow | week (2-6 days) | later | none, from the viewer-local `day`. */
    fun dueBucket(item: TodoItem, today: LocalDate): String {
        val day = CalParse.date(item.day) ?: return "none"
        if (day < today) return "overdue"
        val delta = ChronoUnit.DAYS.between(today, day)
        return when { delta == 0L -> "today"; delta == 1L -> "tomorrow"; delta < 7 -> "week"; else -> "later" }
    }

    /** Matrix quadrant: urgent = overdue / today / tomorrow, important = high / medium priority. */
    fun quadrant(item: TodoItem, today: LocalDate): String {
        val urgent = dueBucket(item, today) in setOf("overdue", "today", "tomorrow")
        val important = item.priority == "high" || item.priority == "medium"
        return (if (urgent) "u" else "n") + (if (important) "i" else "n")
    }

    /** Moving a task into quadrant [to] (index.js `_dropPatch` matrix): priority high / low, due today / +7; null = already there. */
    fun matrixPatch(item: TodoItem, to: String, today: LocalDate, zone: ZoneId): JsonObject? {
        if (to.length != 2) return null
        val urgentNow = dueBucket(item, today) in setOf("overdue", "today", "tomorrow")
        val importantNow = item.priority == "high" || item.priority == "medium"
        val urgent = to[0] == 'u'
        val important = to[1] == 'i'
        val out = LinkedHashMap<String, kotlinx.serialization.json.JsonElement>()
        if (important && !importantNow) out["priority"] = kotlinx.serialization.json.JsonPrimitive("high")
        if (!important && importantNow) out["priority"] = kotlinx.serialization.json.JsonPrimitive("low")
        if (urgent && !urgentNow) out.putAll(TasksFormat.dueOn(item, today, zone))
        if (!urgent && urgentNow) out.putAll(TasksFormat.dueOn(item, today.plusDays(7), zone))
        return if (out.isEmpty()) null else JsonObject(out)
    }

    /** Pinned first, then [sort]; ties keep the server order (listView.js `sortItems`). */
    fun sortItems(items: List<TodoItem>, sort: String): List<TodoItem> {
        val cmp: Comparator<TodoItem>? = when (sort) {
            "manual" -> compareBy { it.sortOrder }
            "priority" -> compareBy { PRIO[it.priority] ?: 3 }
            "title" -> Comparator { a, b -> String.CASE_INSENSITIVE_ORDER.compare(a.title, b.title) }
            "created" -> Comparator { a, b -> (b.createdAt ?: "").compareTo(a.createdAt ?: "") }
            else -> null
        }
        val pinned = compareByDescending<TodoItem> { it.pinned }
        return items.sortedWith(if (cmp != null) pinned.then(cmp) else pinned)
    }

    data class Group(val key: String, val title: String?, val rows: List<TodoItem>)

    /** Groups for [group]; null = "auto" (the view's own sections). "none" = one untitled group. Empty groups dropped, matrix kept whole. */
    fun groupItems(items: List<TodoItem>, group: String, lists: List<TodoList>, today: LocalDate): List<Group>? {
        fun fixed(defs: List<Pair<String, String>>, keyOf: (TodoItem) -> String, keepEmpty: Boolean = false) =
            defs.map { (k, n) -> Group(k, n, items.filter { keyOf(it) == k }) }.filter { keepEmpty || it.rows.isNotEmpty() }
        return when (group) {
            "auto" -> null
            "none" -> listOf(Group("all", null, items))
            "list" -> {
                val defs = lists.filter { l -> items.any { it.listId == l.id } }.map { it.id to (if (it.isInbox) "Inbox" else it.name) }.toMutableList()
                items.forEach { i -> val k = i.listId ?: ""; if (defs.none { it.first == k }) defs += k to (i.list ?: "List") }
                fixed(defs, { it.listId ?: "" })
            }
            "priority" -> fixed(PRIORITY_LANES, { it.priority.ifBlank { "none" } })
            "date" -> fixed(DUE_LANES, { dueBucket(it, today) })
            "tag" -> {
                fun tagOf(i: TodoItem) = i.tags.sorted().firstOrNull().orEmpty()
                val names = items.map(::tagOf).filter { it.isNotEmpty() }.distinct().sorted()
                fixed(names.map { it to "#$it" } + ("" to "No tag"), ::tagOf)
            }
            "source" -> fixed(SOURCE_LANES, { it.source ?: "ticktick" })
            MATRIX -> fixed(MATRIX_LANES, { quadrant(it, today) }, keepEmpty = true)
            else -> null
        }
    }

    /** "1h30m" (detail.js `estimateText`); "" for none. */
    fun estimateText(minutes: Int?): String {
        if (minutes == null || minutes <= 0) return ""
        val h = minutes / 60
        val m = minutes % 60
        return (if (h > 0) "${h}h" else "") + (if (m > 0) "${m}m" else "")
    }
}

/** Saved filter choices and the one-line summary (taskFilters.js). */
object TaskFilters {
    val DUE = listOf("any" to "Any date", "overdue" to "Overdue", "today" to "Today", "tomorrow" to "Tomorrow",
        "week" to "Next 7 days", "later" to "Later", "none" to "No date")
    val SOURCES = listOf("ticktick" to "TickTick lists", "outis" to "Outis only", "mirrored" to "Mirrored",
        "wiki" to "From the wiki", "timeline" to "Timeline")
    val STATUSES = listOf("open" to "Open", "done" to "Done", "wont_do" to "Won't do")
    /** High first, as the web's PRIORITIES. */
    val PRIORITIES = listOf("high" to "High", "medium" to "Medium", "low" to "Low", "none" to "None")

    fun describe(f: TaskFilter, lists: List<TodoList>): String {
        val parts = mutableListOf<String>()
        if (f.lists.isNotEmpty()) parts += lists.filter { it.id in f.lists }.joinToString(", ") { it.name }.ifBlank { "some lists" }
        if (f.tags.isNotEmpty()) parts += f.tags.joinToString(" ") { "#$it" }
        if (f.priority.isNotEmpty()) parts += f.priority.joinToString(" / ") + " priority"
        if (f.due != "any") parts += DUE.firstOrNull { it.first == f.due }?.second ?: f.due
        if (f.sources.isNotEmpty()) parts += f.sources.joinToString(", ") { s -> SOURCES.firstOrNull { it.first == s }?.second ?: s }
        if (f.status != "open") STATUSES.firstOrNull { it.first == f.status }?.second?.let { parts += it }
        return parts.joinToString(" · ").ifBlank { "Every open task" }
    }

    /** [list] with [value] added, or taken out when present (a checkbox). */
    fun toggle(list: List<String>, value: String): List<String> = if (value in list) list - value else list + value
}

/** Multi-select batch edit (multiSelect.js): ops of `POST /api/todos/items/batch` and the toast line. */
object TasksBatch {
    const val COMPLETE = "complete"
    const val WONT_DO = "wont_do"
    const val TRASH = "trash"
    const val LIST = "list"
    const val PRIORITY = "priority"
    const val TAG = "tag"
    const val DUE = "due"
    const val DUPLICATE = "duplicate"

    private val VERB = mapOf(
        DUPLICATE to "Duplicated",
        COMPLETE to "Completed", WONT_DO to "Marked Won't do:", TRASH to "Moved to the Trash:", LIST to "Moved",
        PRIORITY to "Set the priority of", TAG to "Tagged", DUE to "Rescheduled",
    )

    fun message(op: String, n: Int): String = "${VERB[op] ?: "Changed"} $n task${if (n == 1) "" else "s"}"

    /** Ids from [from] to [to] in [order] added to [picked] (a range pick); an unknown end toggles [to]. */
    fun range(order: List<String>, picked: Set<String>, from: String?, to: String): Set<String> {
        val a = order.indexOf(from ?: to)
        val b = order.indexOf(to)
        if (a < 0 || b < 0) return if (to in picked) picked - to else picked + to
        return picked + order.subList(minOf(a, b), maxOf(a, b) + 1)
    }
}

/** Plan my day: which views offer it (index.js: Today, no search, no entity filter). */
object PlanDay {
    fun offered(sel: TaskSel, query: String, entityFilter: Boolean): Boolean =
        sel is TaskSel.Smart && sel.view == "today" && query.isBlank() && !entityFilter

    /** "Planned N tasks" for the Undo toast. */
    fun applied(n: Int): String = "Planned $n task${if (n == 1) "" else "s"}"
}
