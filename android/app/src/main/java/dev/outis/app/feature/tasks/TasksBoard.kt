package dev.outis.app.feature.tasks

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.ZoneId

/** The board for any task view (web static/js/tasks/board.js `boardLanes`, index.js `_dropPatch` / `_addInLane`,
 * projectTasks.js). Lanes by section / status / priority / date / list / tag / source / matrix; a drop sets that
 * lane's field, a move inside a lane writes the lane order (`POST /api/todos/items/order`, synced sort_order).
 * Pure functions; the board itself is TasksBoardUi.kt. */
object TaskBoard {
    const val SECTION = "section"
    const val STATUS = "status"
    const val PRIORITY = "priority"
    const val DUE = "due"
    const val LIST = "list"
    const val TAG = "tag"
    const val SOURCE = "source"
    const val MATRIX = TasksView.MATRIX
    const val OPEN = "open"
    const val DONE = "done"
    const val WONT_DO = "wont_do"
    /** The folding Done lane of a list board (board.js DONE_LANE): kind and key. */
    const val DONE_LANE = "__done"

    /** "Group by" choices (board.js GROUPS); Section only on one list. */
    val GROUPS = listOf(
        SECTION to "Section", STATUS to "Status", PRIORITY to "Priority", DUE to "Date", LIST to "List",
        TAG to "Tag", SOURCE to "Source", MATRIX to "Eisenhower matrix",
    )

    /** A project's Tasks board (projectTasks.js PROJECT_GROUPS); Section only when its tasks share one list with sections. */
    val PROJECT_GROUPS = listOf(STATUS to "By status", SECTION to "By section", LIST to "By list", PRIORITY to "By priority", DUE to "By date")

    /** Smart views without a board (index.js NO_BOARD_VIEWS). */
    private val NO_BOARD_VIEWS = setOf("completed", "wont_do", "notes")

    /**
     * One lane: [key] is the field value a drop sets ("" = none / No section); [drop] false = a derived lane
     * (Source, Overdue) that takes no drops from other lanes; [column] the section of a Section lane.
     */
    data class Lane(
        val key: String,
        val name: String,
        val kind: String,
        val rows: List<TodoItem>,
        val addable: Boolean = false,
        val drop: Boolean = true,
        val column: TodoColumn? = null,
    )

    /** A finished drag: [ids] the target lane's top-level ids in their new order (empty for a closing lane). */
    data class Drop(val id: String, val from: String, val to: String, val kind: String, val ids: List<String>)

    fun offered(sel: TaskSel): Boolean = when (sel) {
        is TaskSel.Smart -> sel.view !in NO_BOARD_VIEWS
        is TaskSel.ListSel -> sel.list.kind != "note"
        is TaskSel.TagSel, is TaskSel.FilterSel -> true
        else -> false
    }

    /** The saved Group by, or the default: a list by its sections, other views by list (index.js `_groupMode`). */
    fun mode(saved: String?, isList: Boolean): String =
        saved?.takeIf { s -> GROUPS.any { it.first == s } && (s != SECTION || isList) } ?: if (isList) SECTION else LIST

    /** A project board's Group by: Section only with a shared list that has sections; default Status. */
    fun projectMode(saved: String?, shared: String?, hasColumns: Boolean): String {
        val s = saved?.takeIf { v -> PROJECT_GROUPS.any { it.first == v } } ?: STATUS
        return if (s == SECTION && (shared == null || !hasColumns)) STATUS else s
    }

    /** The one list every open task shares, or null (projectTasks.js `sharedList`). */
    fun sharedList(items: List<TodoItem>): String? =
        items.filter { it.isOpen }.map { it.listId }.distinct().singleOrNull()

    private fun sorted(rows: List<TodoItem>) = rows.sortedBy { it.sortOrder }

    /**
     * Lanes for [mode] (board.js `boardLanes`); [items] the open tasks of the view (top level), [closed] done and
     * Won't do tasks (Status lanes), [done] the list's latest completed tasks: a last folding Done lane on Section /
     * List boards (null = none). Rows in each lane by sort_order.
     */
    fun lanes(
        mode: String,
        items: List<TodoItem>,
        columns: List<TodoColumn>,
        lists: List<TodoList>,
        closed: List<TodoItem>,
        today: LocalDate,
        done: List<TodoItem>? = null,
    ): List<Lane> {
        val out = baseLanes(mode, items, columns, lists, closed, today)
        return if (done != null && (mode == SECTION || mode == LIST)) out + Lane(DONE_LANE, "Done", DONE_LANE, done) else out
    }

    private fun baseLanes(
        mode: String,
        items: List<TodoItem>,
        columns: List<TodoColumn>,
        lists: List<TodoList>,
        closed: List<TodoItem>,
        today: LocalDate,
    ): List<Lane> {
        fun fixed(defs: List<Pair<String, String>>, keyOf: (TodoItem) -> String, keepEmpty: Boolean = true,
                  drop: (String) -> Boolean = { true }, add: (String) -> Boolean = { true }) =
            defs.map { (k, n) -> Lane(k, n, mode, sorted(items.filter { keyOf(it) == k }), addable = add(k), drop = drop(k)) }
                .filter { keepEmpty || it.rows.isNotEmpty() }
        return when (mode) {
            SECTION -> {
                val cols = columns.sortedBy { it.sortOrder }
                val known = cols.map { it.id }.toSet()
                fun laneOf(i: TodoItem) = i.columnId?.takeIf { it in known }.orEmpty()
                val loose = items.filter { laneOf(it).isEmpty() }
                val out = mutableListOf<Lane>()
                if (loose.isNotEmpty() || cols.isEmpty()) out += Lane("", "No section", SECTION, sorted(loose), addable = true)
                cols.forEach { c -> out += Lane(c.id, c.name, SECTION, sorted(items.filter { laneOf(it) == c.id }), addable = true, column = c) }
                out
            }
            STATUS -> listOf(
                Lane(OPEN, "To do", STATUS, sorted(items.filter { it.isOpen }), addable = true),
                Lane(WONT_DO, "Won't do", STATUS, closed.filter { it.isWontDo }),
                Lane(DONE, "Done", STATUS, closed.filter { it.status == "done" }),
            )
            PRIORITY -> fixed(TasksView.PRIORITY_LANES, { it.priority.ifBlank { "none" } })
            DUE -> fixed(TasksView.DUE_LANES, { TasksView.dueBucket(it, today) }, drop = { it != "overdue" }, add = { it != "overdue" })
            TAG -> {
                fun tagOf(i: TodoItem) = i.tags.sorted().firstOrNull().orEmpty()
                val names = items.map(::tagOf).filter { it.isNotEmpty() }.distinct().sorted()
                (names.map { t -> Lane(t, "#$t", TAG, sorted(items.filter { tagOf(it) == t }), addable = true) } +
                    Lane("", "No tag", TAG, sorted(items.filter { tagOf(it).isEmpty() }), addable = true))
                    .filter { it.key.isNotEmpty() || it.rows.isNotEmpty() || names.isEmpty() }
            }
            SOURCE -> fixed(TasksView.SOURCE_LANES, { it.source ?: "ticktick" }, keepEmpty = false, drop = { false }, add = { false })
            MATRIX -> fixed(TasksView.MATRIX_LANES, { TasksView.quadrant(it, today) }, add = { false })
            else -> {
                val byList = LinkedHashMap<String, MutableList<TodoItem>>()
                items.forEach { byList.getOrPut(it.listId.orEmpty()) { mutableListOf() } += it }
                val out = mutableListOf<Lane>()
                lists.filter { it.id in byList }.forEach { l ->
                    out += Lane(l.id, if (l.isInbox) "Inbox" else l.name, LIST, sorted(byList.remove(l.id)!!), addable = !l.closed)
                }
                byList.forEach { (id, rows) -> out += Lane(id, rows.first().list ?: "List", LIST, sorted(rows)) }
                out
            }
        }
    }

    /** Lanes a task can be dragged out of: not the Won't do / Done lanes (board.js pointerdown). */
    fun canDrag(lane: Lane): Boolean = !(lane.kind == STATUS && lane.key != OPEN) && lane.kind != DONE_LANE

    /** A drop into this lane closes the task (no order). */
    fun closing(lane: Lane): Boolean = (lane.kind == STATUS && lane.key != OPEN) || lane.kind == DONE_LANE

    /** A derived lane takes drops only from itself (an order change). */
    fun canDrop(from: Lane, to: Lane): Boolean = to.drop || to.key == from.key

    /** The day a date lane sets (index.js `_bucketDay`); null = No date / Overdue. */
    fun bucketDay(key: String, today: LocalDate): LocalDate? = when (key) {
        "today" -> today
        "tomorrow" -> today.plusDays(1)
        "week" -> today.plusDays(2)
        "later" -> today.plusDays(7)
        else -> null
    }

    /**
     * Insert index of a drop at height [y]: before the first row of [rowIds] (lane order, dragged one left out)
     * whose middle is below [y]; rows with no known middle (scrolled away) are skipped; after the last seen one
     * otherwise.
     */
    fun dropIndex(rowIds: List<String>, mids: Map<String, Float>, y: Float): Int {
        var last = -1
        rowIds.forEachIndexed { i, id ->
            val m = mids[id] ?: return@forEachIndexed
            if (y < m) return i
            last = i
        }
        return if (last >= 0) last + 1 else rowIds.size
    }

    /** [rowIds] with [id] placed at [index] (any earlier place of it removed). */
    fun place(rowIds: List<String>, id: String, index: Int): List<String> {
        val rest = rowIds.filter { it != id }.toMutableList()
        rest.add(index.coerceIn(0, rest.size), id)
        return rest
    }

    /** The drop of [id] from [from] into [to] at [index] (counted without the dragged one); null = nothing moved. */
    fun drop(id: String, from: Lane, to: Lane, index: Int): Drop? {
        val closing = closing(to)
        val ids = if (closing) emptyList() else place(to.rows.map { it.id }, id, index)
        if (from.key == to.key && from.rows.map { it.id } == ids) return null
        if (closing && from.key == to.key) return null
        return Drop(id, from.key, to.key, to.kind, ids)
    }

    /** What a drop into lane [to] changes (index.js `_dropPatch`); null = only the order. */
    fun dropPatch(item: TodoItem, from: String, to: String, kind: String, today: LocalDate, zone: ZoneId): JsonObject? {
        if (from == to) return null
        return when (kind) {
            LIST -> buildJsonObject { put("list", to) }
            SECTION -> buildJsonObject { put("column", to) }
            PRIORITY -> buildJsonObject { put("priority", to) }
            DUE -> if (to == "none") TasksFormat.CLEAR_DATE else bucketDay(to, today)?.let { TasksFormat.dueOn(item, it, zone) }
            TAG -> {
                val tags = item.tags.filter { it != from }
                buildJsonObject { put("tags", JsonArray((if (to.isNotEmpty() && to !in tags) tags + to else tags).map(::JsonPrimitive))) }
            }
            MATRIX -> TasksView.matrixPatch(item, to, today, zone)
            else -> null
        }
    }

    /** The old values of every field [patch] sets: the drop's Undo. */
    fun undoPatch(item: TodoItem, patch: JsonObject): JsonObject = buildJsonObject {
        if ("list" in patch) put("list", item.listId.orEmpty())
        if ("column" in patch) put("column", item.columnId.orEmpty())
        if ("priority" in patch) put("priority", item.priority.ifBlank { "none" })
        if ("tags" in patch) put("tags", JsonArray(item.tags.map(::JsonPrimitive)))
        if (patch.keys.any { it == "start" || it == "due" || it == "all_day" }) TasksFormat.scheduleOf(item).forEach { (k, v) -> put(k, v) }
    }

    /** [items] as they look after [drop] (before the reload): lane order and the plain fields [patch] sets. */
    fun applyLocal(items: List<TodoItem>, drop: Drop, patch: JsonObject?): List<TodoItem> {
        val rank = drop.ids.withIndex().associate { (i, id) -> id to (i + 1).toLong() }
        fun str(k: String) = (patch?.get(k) as? JsonPrimitive)?.contentOrNull
        return items.map { i ->
            var out = i
            rank[i.id]?.let { out = out.copy(sortOrder = it) }
            if (i.id == drop.id && patch != null) {
                str("list")?.let { out = out.copy(listId = it) }
                if ("column" in patch) out = out.copy(columnId = str("column")?.ifEmpty { null })
                str("priority")?.let { out = out.copy(priority = it) }
                (patch["tags"] as? JsonArray)?.let { a -> out = out.copy(tags = a.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }) }
            }
            out
        }
    }

    /**
     * A new task from a lane's "Add task" (index.js `_addInLane`): the lane's field, the open list, Today /
     * Tomorrow dates and the tag of a tag view; [project] links it (a project's Tasks tab).
     */
    fun addBody(title: String, mode: String, lane: Lane, listId: String?, view: String?, tag: String?, today: LocalDate,
                project: String? = null): JsonObject = buildJsonObject {
        put("title", title.trim())
        val key = lane.key
        when (mode) {
            SECTION -> { listId?.let { put("list", it) }; if (key.isNotEmpty()) put("column", key) }
            LIST -> if (key.isNotEmpty()) put("list", key) else listId?.let { put("list", it) }
            else -> listId?.let { put("list", it) }
        }
        var due: String? = when (view) { "today" -> today.toString(); "tomorrow" -> today.plusDays(1).toString(); else -> null }
        val tags = mutableListOf<String>()
        if (!tag.isNullOrBlank()) tags += tag
        when (mode) {
            PRIORITY -> if (key != "none") put("priority", key)
            DUE -> due = bucketDay(key, today)?.toString()
            TAG -> if (key.isNotEmpty() && key !in tags) tags += key
        }
        due?.let { put("due", it) }
        if (tags.isNotEmpty()) put("tags", JsonArray(tags.map(::JsonPrimitive)))
        project?.let { put("project", it) }
    }
}
