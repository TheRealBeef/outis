package dev.outis.app.feature.tasks

import java.time.LocalDate
import java.time.ZoneId

/** What the Tasks screen fetches when (pure, JVM-tested). */
object TasksLoad {
    /** Completed rows per request; Show more fetches the next page. */
    const val COMPLETED_PAGE = 50

    /** Server's cap on one `limit` (src/tasks/routes/tasks.py `get_items`). */
    const val SERVER_LIMIT_MAX = 500

    /** `view=completed` narrowing of a view's Completed section; [todayOnly] = filter by completion day here. */
    data class CompletedQuery(val listId: String? = null, val tag: String? = null, val todayOnly: Boolean = false)

    /** Null = no completed rows to fetch (Inbox not loaded yet, or a view without the section). */
    fun completedQuery(sel: TaskSel, inboxId: String?): CompletedQuery? = when (sel) {
        is TaskSel.ListSel -> CompletedQuery(listId = sel.list.id)
        is TaskSel.TagSel -> CompletedQuery(tag = sel.tag)
        is TaskSel.Smart -> when (sel.view) {
            "today" -> CompletedQuery(todayOnly = true)
            "inbox" -> inboxId?.let { CompletedQuery(listId = it) }
            else -> CompletedQuery()
        }
        else -> null
    }

    /** One Completed request: [show] rows at most, plus one probe row that says whether Show more shows. */
    data class PageRequest(val limit: Int, val offset: Int, val append: Boolean, val show: Int)

    /** [raw]: server rows behind the shown section. [keep]: quiet reload of the pages shown; [more]: the next page. */
    fun completedRequest(raw: Int, keep: Boolean, more: Boolean): PageRequest {
        val show = when {
            more -> COMPLETED_PAGE
            keep -> raw.coerceIn(COMPLETED_PAGE, SERVER_LIMIT_MAX - 1)
            else -> COMPLETED_PAGE
        }
        return PageRequest(show + 1, if (more) raw else 0, more, show)
    }

    /** Section after one page: rows shown, server rows behind them, whether another page follows. */
    data class Paged(val rows: List<TodoItem>, val raw: Int, val more: Boolean)

    /** [page] newest first; Today keeps rows completed today only (an older row ends the section). */
    fun completedPaged(shown: List<TodoItem>, page: List<TodoItem>, req: PageRequest, q: CompletedQuery, today: LocalDate, zone: ZoneId): Paged {
        val head = page.take(req.show)
        val isToday = { t: TodoItem -> CalParse.localDateTime(t.completedAt, zone)?.toLocalDate() == today }
        val kept = if (q.todayOnly) head.takeWhile(isToday) else head
        val more = page.size > req.show && (!q.todayOnly || page.all(isToday))
        // rows completed between pages shift the offset: never show one twice (lazy keys must be unique)
        val rows = if (req.append) (shown + kept).distinctBy { it.id } else kept
        return Paged(rows, req.offset + head.size, more)
    }

    /** Task tables a `live` ping names in `what` (src/app/live_events.py TABLE_AREAS). */
    const val ITEMS = "task_items"
    const val LISTS = "task_lists"
    const val FOLDERS = "task_folders"
    const val TAGS = "task_tags"
    const val COLUMNS = "task_columns"
    private val KNOWN = setOf(ITEMS, LISTS, FOLDERS, TAGS, COLUMNS)

    /** Drawer parts whose last load failed: their counts show blank, the next ping retries them. */
    const val STALE_LISTS = "lists"
    const val STALE_TAGS = "tags"
    const val STALE_COUNTS = "counts"

    /** What a burst of pings reloads. [counts] = smart-list counts; [columns] = the open board's sections. */
    data class LivePlan(
        val lists: Boolean = false, val folders: Boolean = false, val tags: Boolean = false, val counts: Boolean = false,
        val sync: Boolean = false, val items: Boolean = false, val columns: Boolean = false, val calendar: Boolean = false,
    ) {
        val nav: Boolean get() = lists || folders || tags || counts || sync
        infix fun or(o: LivePlan) = LivePlan(
            lists || o.lists, folders || o.folders, tags || o.tags, counts || o.counts,
            sync || o.sync, items || o.items, columns || o.columns, calendar || o.calendar,
        )
    }

    fun livePlan(pings: List<dev.outis.app.core.platform.events.AppEvent.Live>, calendarOpen: Boolean, stale: Set<String> = emptySet()): LivePlan {
        var p = pings.fold(LivePlan()) { acc, e -> acc or livePlan(e.area, e.what, calendarOpen) }
        if (pings.isNotEmpty() && stale.isNotEmpty()) {
            p = p or LivePlan(lists = STALE_LISTS in stale, tags = STALE_TAGS in stale, counts = STALE_COUNTS in stale)
        }
        return p
    }

    /** One ping; [what] null / empty / unknown table = reload everything the area feeds. */
    fun livePlan(area: String, what: Set<String>?, calendarOpen: Boolean): LivePlan = when (area) {
        "tasks" -> {
            val w = what?.takeIf { it.isNotEmpty() && it.all { t -> t in KNOWN } }
            if (w == null) LivePlan(true, true, true, true, true, items = !calendarOpen, columns = true, calendar = calendarOpen)
            else {
                val rows = ITEMS in w
                val lists = rows || LISTS in w
                LivePlan(
                    lists = lists, folders = FOLDERS in w, tags = rows || TAGS in w, counts = lists, sync = lists,
                    items = !calendarOpen && (lists || TAGS in w), columns = COLUMNS in w, calendar = calendarOpen && lists,
                )
            }
        }
        "calendar" -> LivePlan(calendar = calendarOpen)
        else -> LivePlan()
    }

    /**
     * Our own writes, so their `live` echo (server ping ~0.3-0.7 s later) does not reload again what
     * `afterWrite` just did. A ping is an echo when every id and table it names was written here within [windowMs].
     */
    class WriteEcho(private val windowMs: Long = ECHO_MS) {
        private class Mark(val ids: Set<String>, val what: Set<String>, val at: Long)
        private val marks = ArrayDeque<Mark>()

        fun note(ids: Collection<String?>, what: String, nowMs: Long) {
            val clean = ids.filterNotNull().filter { it.isNotBlank() }.toSet()
            if (clean.isEmpty()) return
            prune(nowMs)
            marks.addLast(Mark(clean, setOf(what), nowMs))
        }

        fun echo(e: dev.outis.app.core.platform.events.AppEvent.Live, nowMs: Long): Boolean {
            prune(nowMs)
            if (e.area != "tasks" || marks.isEmpty()) return false
            val ids = e.ids?.takeIf { it.isNotEmpty() } ?: return false
            val what = e.what?.takeIf { it.isNotEmpty() } ?: return false
            return ids.all { i -> marks.any { i in it.ids } } && what.all { w -> marks.any { w in it.what } }
        }

        private fun prune(nowMs: Long) {
            while (marks.isNotEmpty() && nowMs - marks.first().at > windowMs) marks.removeFirst()
        }
    }

    /** Echo window: server coalesce (250 ms) + client burst window (400 ms) + a slow network. */
    const val ECHO_MS = 3_000L
}
