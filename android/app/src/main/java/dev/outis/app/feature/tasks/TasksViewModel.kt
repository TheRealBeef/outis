package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.SignedOutException
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.ZoneId

/** A snackbar line, optionally with one action (Undo); [trashSource] set = a delete toast with "Open Trash" (data/trash.js `undoToast`). */
class Notice(val text: String, val action: String? = null, val trashSource: String? = null, val onAction: (suspend () -> Unit)? = null)

/** Loading / error / data for one pane. */
data class Lce<T>(val loading: Boolean = true, val error: String? = null, val data: T? = null)

/** What the middle pane shows. */
sealed interface TaskSel {
    val title: String

    /** A smart list: one of the server's views (src/tasks/store.py:20), labels as the web (tasks/util.js:244-252). */
    data class Smart(val view: String, override val title: String) : TaskSel
    data class ListSel(val list: TodoList) : TaskSel { override val title get() = list.name }
    data class TagSel(val tag: String) : TaskSel { override val title get() = "#$tag" }
    data object Calendar : TaskSel { override val title get() = "Calendar" }
    /** Open to-do lines of wiki pages, read live (GET /api/vault/open-items?type=task). */
    data object Wiki : TaskSel { override val title get() = "Wiki" }
    /** A saved filter (GET /api/todos/items?view=filter&filter_id=). */
    data class FilterSel(val filter: TaskFilter) : TaskSel { override val title get() = filter.name }
    /** Completions heatmap, streaks, per-list counts (GET /api/todos/stats). */
    data object Stats : TaskSel { override val title get() = "Stats" }

    companion object {
        val SMART = listOf(
            Smart("today", "Today"), Smart("tomorrow", "Tomorrow"), Smart("upcoming", "Next 7 days"),
            Smart("inbox", "Inbox"), Smart("all", "All"), Smart("completed", "Completed"), Smart("wont_do", "Won't do"), Smart("notes", "Notes"),
        )
    }
}

/** Selected task's detail pane / sheet. */
data class DetailState(val id: String, val item: TodoItem? = null, val subtasks: List<TodoItem> = emptyList(), val loading: Boolean = true, val error: String? = null)

internal fun Throwable.userMessage(fallback: String): String = when (this) {
    is SignedOutException -> "Signed out"
    is ApiException -> message?.takeIf { it.isNotBlank() } ?: fallback
    else -> if (message.isNullOrBlank()) fallback else "$fallback: network error"
}

class TasksViewModel(container: AppContainer) : ViewModel() {
    val api = TasksApi(container.api)
    /** The raw client, for shared rows that call their own endpoints (the Entities row). */
    val outis = container.api
    private val prefs = container.appContext.getSharedPreferences("tasks", android.content.Context.MODE_PRIVATE)
    private val zone: ZoneId get() = ZoneId.systemDefault()

    var lists by mutableStateOf<List<TodoList>>(emptyList()); private set
    var folders by mutableStateOf<List<TodoFolder>>(emptyList()); private set
    var tags by mutableStateOf<List<TodoTag>>(emptyList()); private set
    var sync by mutableStateOf<SyncStatus?>(null); private set
    var navError by mutableStateOf<String?>(null); private set
    private var smartCounts by mutableStateOf<Map<String, Int>>(emptyMap())

    /** Drawer parts whose last load failed (TasksLoad.STALE_*): counts show blank until a ping reloads them. */
    var stale by mutableStateOf<Set<String>>(emptySet()); private set

    /** Open count shown beside a smart list in the drawer; null = unknown (last load failed). */
    fun smartCount(view: String): Int? =
        if (view == "inbox") lists.firstOrNull { it.isInbox }?.openCount?.takeUnless { TasksLoad.STALE_LISTS in stale }
        else smartCounts[view]?.takeUnless { TasksLoad.STALE_COUNTS in stale }

    fun listCount(l: TodoList): Int? = l.openCount.takeUnless { TasksLoad.STALE_LISTS in stale }
    fun tagCount(t: TodoTag): Int? = t.openCount.takeUnless { TasksLoad.STALE_TAGS in stale }

    /** Our writes, so their own `live` echo is not reloaded twice. */
    private val echo = TasksLoad.WriteEcho()
    private fun now() = android.os.SystemClock.elapsedRealtime()
    private fun noteWrite(vararg ids: String?, what: String = TasksLoad.ITEMS) = echo.note(ids.toList(), what, now())

    var sel by mutableStateOf<TaskSel>(TaskSel.SMART.first()); private set
    var query by mutableStateOf("")
    var items by mutableStateOf(Lce<List<TodoItem>>()); private set
    var detail by mutableStateOf<DetailState?>(null); private set
    var syncing by mutableStateOf(false); private set
    /** The folded "Completed" section of the current view; null until it is first opened. */
    var completed by mutableStateOf<Lce<List<TodoItem>>?>(null); private set
    /** Kanban sections of the open list (board lists only). */
    var columns by mutableStateOf<List<TodoColumn>>(emptyList()); private set
    /** Comments of the open task (TickTick only); error = not available. */
    var comments by mutableStateOf<Lce<List<TaskComment>>?>(null); private set

    private val _notices = MutableSharedFlow<Notice>(extraBufferCapacity = 8)
    val notices: SharedFlow<Notice> = _notices

    private var loadSeq = 0

    /** The entity filter: only tasks linked to it (tasks/index.js:408-430); null = off. */
    var entity by mutableStateOf<Pair<String, String>?>(null); private set
    private var entityIds: Set<String>? = null

    /** The not-connected banner was closed for good (tasks/index.js:320-323 BANNER_KEY, per device here). */
    var bannerHidden by mutableStateOf(prefs.getBoolean(BANNER_KEY, false)); private set
    fun hideBanner() { bannerHidden = true; prefs.edit().putBoolean(BANNER_KEY, true).apply() }

    /** TickTick card busy line / last message (ticktick.js `say`). */
    var syncMsg by mutableStateOf<String?>(null); private set
    var syncBusyCard by mutableStateOf(false); private set
    /** notify_sources as saved (null = this account cannot read the settings); reminders value "auto" / "true" / "false". */
    var notifySaved by mutableStateOf<JsonObject?>(null); private set
    val remindersValue: String get() = (notifySaved?.get("reminders") as? JsonPrimitive)?.content ?: "auto"

    fun notify(n: Notice) { _notices.tryEmit(n) }

    /**
     * Lists, folders, tags, drawer counts and the TickTick state (the left column).
     * [live]: a ping; TickTick status only when connected, reminders kept.
     */
    fun refreshNav(live: Boolean = false, plan: TasksLoad.LivePlan = NAV_ALL) {
        viewModelScope.launch {
            val l = if (plan.lists) async { attempt { api.allLists() } } else null
            val f = if (plan.folders) async { attempt { api.folders() } } else null
            val t = if (plan.tags) async { attempt { api.tags() } } else null
            val old = sync
            val s = when {
                !live -> async { attempt { api.syncStatus() } }
                !plan.sync -> null
                old != null && old.configured -> async { attempt { api.syncStatus(reminders = false).copy(reminders = old.reminders, remindersAllowed = old.remindersAllowed) } }
                else -> null
            }
            val c = if (plan.counts) async { attempt { api.counts() } } else null
            fun <T> mark(key: String, r: Result<T>?, ok: (T) -> Unit) {
                if (r == null) return
                r.onSuccess { ok(it); stale = stale - key }.onFailure { stale = stale + key }
            }
            val lr = l?.await()
            mark(TasksLoad.STALE_LISTS, lr) { lists = it }
            f?.await()?.onSuccess { folders = it }
            mark(TasksLoad.STALE_TAGS, t?.await()) { tags = it }
            s?.await()?.onSuccess { sync = it }
            mark(TasksLoad.STALE_COUNTS, c?.await()) { smartCounts = it }
            if (!live || plan.lists) loadFilters()
            if (lr != null) navError = lr.exceptionOrNull()?.userMessage("Could not load lists")
            (sel as? TaskSel.ListSel)?.let { cur -> lists.firstOrNull { it.id == cur.list.id }?.let { sel = TaskSel.ListSel(it) } }
        }
    }

    fun select(s: TaskSel) {
        sel = s
        endSelect()
        plan = null
        refreshViewOptions()
        completed = null
        completedMore = false
        completedRaw = 0
        columns = emptyList()
        if (s != TaskSel.Calendar) loadItems()
    }

    // ── Wiki view (open to-do lines of wiki pages), Won't do, Outis-only lists ───

    /** The Wiki view's lines; read live, never copied into tasks. */
    var wiki by mutableStateOf(Lce<List<WikiTodo>>()); private set
    private var wikiSeq = 0

    fun loadWiki(quiet: Boolean = false) {
        val seq = ++wikiSeq
        if (!quiet) wiki = wiki.copy(loading = true, error = null)
        viewModelScope.launch {
            val r = attempt { api.wikiTodos() }
            if (seq != wikiSeq) return@launch
            wiki = r.fold({ Lce(false, null, it) }, { Lce(false, it.userMessage("Could not read the wiki to-dos"), wiki.data) })
        }
    }

    /** Tick / untick a wiki line (the page changes); Undo runs the change's undo. */
    fun tickWiki(row: WikiTodo, on: Boolean) = write("Could not change the line") {
        if (on) wiki = wiki.copy(data = wiki.data?.filterNot { it.handle == row.handle })
        val (text, undo) = api.tickWikiLine(row.handle, on)
        loadWiki(quiet = true)
        row.task?.id?.let { afterWrite(it) }
        val label = text ?: if (on) "Ticked" else "Unticked"
        notify(if (undo == null) Notice(label) else Notice(label, "Undo") {
            attempt { api.undoRun(undo) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
            loadWiki(quiet = true)
            afterWrite()
        })
    }

    /** Won't do on / off; Undo flips it back. */
    fun setWontDo(item: TodoItem, on: Boolean) = write("Could not update the task") {
        if (on) items = items.copy(data = items.data?.filterNot { it.id == item.id })
        api.wontDo(item.id, on)
        afterWrite(item.id)
        notify(Notice(if (on) "Won't do \"${item.title}\"" else "Reopened \"${item.title}\"", "Undo") {
            attempt { api.wontDo(item.id, !on) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
            afterWrite(item.id)
        })
    }

    /** Sync to TickTick on / off for one list (off removes its TickTick copy; tasks stay). */
    fun setListSync(l: TodoList, on: Boolean) =
        updateList(l, TasksApi.body("local_only" to !on), if (on) "Syncing \"${l.name}\" to TickTick" else "\"${l.name}\" is Outis only")

    fun search(q: String) {
        query = q
        loadItems()
    }

    fun refresh() {
        refreshNav()
        loadItems()
        detail?.let { loadDetail(it.id) }
    }

    /** One burst of `live` pings: our own write echoes dropped, then only the tables they name reload; true = reload the calendar. */
    fun onLive(pings: List<dev.outis.app.core.platform.events.AppEvent.Live>, calendarOpen: Boolean): Boolean {
        val t = now()
        val plan = TasksLoad.livePlan(pings.filterNot { echo.echo(it, t) }, calendarOpen, stale)
        if (plan.nav) refreshNav(live = true, plan = plan)
        if (plan.items) loadItems(quiet = true)
        else if (plan.columns) (sel as? TaskSel.ListSel)?.list?.takeIf { it.viewMode == "kanban" }?.let { loadColumns(it.id) }
        return plan.calendar
    }

    /** [quiet]: a live ping; no spinner. */
    fun loadItems(quiet: Boolean = false) {
        val s = sel
        if (s == TaskSel.Calendar) return
        if (s == TaskSel.Wiki) { loadWiki(quiet); return }
        if (s == TaskSel.Stats) { loadStats(quiet); return }
        val seq = ++loadSeq
        if (!quiet) items = items.copy(loading = true, error = null)
        viewModelScope.launch {
            val q = query.trim()
            val r = attempt {
                when {
                    s is TaskSel.FilterSel -> api.filterItems(s.filter.id, q)
                    q.isNotEmpty() -> api.items("all", q = q)
                    s is TaskSel.Smart -> api.items(s.view, days = if (s.view == "upcoming") 7 else null)
                    s is TaskSel.ListSel -> api.items("list", listId = s.list.id)
                    s is TaskSel.TagSel -> api.items("all", tag = s.tag)
                    else -> emptyList()
                }
            }
            if (seq != loadSeq) return@launch
            r.onSuccess { l -> if (picked.isNotEmpty()) { val shown = l.map { it.id }.toSet(); picked = picked.filter { it in shown }.toSet() } }
            val ent = entityIds
            val r2 = if (ent != null) r.map { l -> l.filter { it.id in ent } } else r
            if (s is TaskSel.ListSel && s.list.viewMode == "kanban" && q.isEmpty()) loadColumns(s.list.id)
            if (boardNeedsClosed() && q.isEmpty()) loadBoardClosed()
            if (completed != null) loadCompleted(keep = true)
            items = r2.fold({ Lce(false, null, it) }, { Lce(false, it.userMessage("Could not load tasks"), items.data) })
        }
    }

    /** Pick (or clear with null) the entity filter: its task links narrow every view (tasks/index.js:418-430). */
    fun setEntityFilter(e: Pair<String, String>?) {
        viewModelScope.launch {
            if (e == null) { entity = null; entityIds = null; loadItems(); return@launch }
            attempt { api.entityTaskIds(e.first) }
                .onSuccess { entity = e; entityIds = it; loadItems() }
                .onFailure { notify(Notice(it.userMessage("Could not load links"))) }
        }
    }

    suspend fun searchEntities(q: String): List<Pair<String, String>> = attempt { api.searchEntities(q) }.getOrDefault(emptyList())

    // ── TickTick connection (static/js/settings/ticktick.js) ────────

    private fun card(block: suspend () -> Unit) {
        syncBusyCard = true
        viewModelScope.launch {
            try { block() } catch (e: Throwable) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                syncMsg = e.userMessage("Could not reach TickTick")
            }
            attempt { api.syncStatus() }.onSuccess { sync = it }
            syncBusyCard = false
            refresh()
            CalendarBus.changed()
        }
    }

    private fun syncResult(o: JsonObject, ok: String, failed: String): String {
        val sy = o["sync"] as? JsonObject
        return if (sy != null && (sy["ok"] as? JsonPrimitive)?.content == "false") "$failed: ${str(sy, "error") ?: "error"}" else ok
    }

    /** Connect / Replace token: TickTick checks it, then the first pull runs. */
    fun connect(token: String) {
        val t = token.trim()
        if (t.isEmpty()) { syncMsg = "Paste your TickTick API token first."; return }
        syncMsg = "Connecting..."
        card { syncMsg = syncResult(api.setToken(t), "Connected", "Connected, first sync failed") }
    }

    /** Disconnect keeps the token aside a while; the snackbar's Undo reconnects (ticktick.js:83-96). */
    fun disconnect() = card {
        val r = api.setToken("")
        syncMsg = "Disconnected"
        if (str(r, "disconnected_until") != null) notify(Notice("TickTick disconnected", "Undo") { reconnect() })
    }

    fun reconnect() = card { syncMsg = syncResult(api.reconnect(), "Reconnected", "Reconnected, sync failed") }

    fun setSyncInterval(minutes: Int) = card {
        sync = api.setSyncInterval(minutes)
        syncMsg = "Saved"
    }

    fun loadReminders() {
        viewModelScope.launch { notifySaved = api.notifySources() }
    }

    /** Task reminders on / off / "auto" (Reset to automatic), merged into notify_sources (cardDefs.js:975-984). */
    fun setReminders(value: kotlinx.serialization.json.JsonElement) = card {
        val saved = api.notifySources() ?: notifySaved ?: JsonObject(emptyMap())
        api.setReminders(saved, value)
        notifySaved = api.notifySources()
        syncMsg = "Saved"
    }

    // ── board: move between sections ────────────────────────────────

    /** Move a task to a section of its board list ("" = No section): the phone's drag between lanes. */
    fun moveToSection(item: TodoItem, columnId: String?, name: String) = write("Could not move the task") {
        val cid = columnId.orEmpty()
        if ((item.columnId ?: "") == cid) return@write
        items = items.copy(data = items.data?.map { if (it.id == item.id) it.copy(columnId = columnId) else it })
        api.update(item.id, TasksApi.body("column" to cid))
        afterWrite(item.id)
        notify(Notice("Moved to $name", "Undo") {
            attempt { api.update(item.id, TasksApi.body("column" to (item.columnId ?: ""))) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
            afterWrite(item.id)
        })
    }

    /** The list a quick add in the current view lands in (tasks/index.js:945-959): the open list, else Inbox. */
    fun currentListId(): String? = (sel as? TaskSel.ListSel)?.list?.id

    /** The date a quick add defaults to: Today / Tomorrow views date it, as the web (tasks/index.js:963-964). */
    fun defaultQuickAddDate(today: LocalDate): LocalDate? = when ((sel as? TaskSel.Smart)?.view) {
        "today" -> today
        "tomorrow" -> today.plusDays(1)
        else -> null
    }

    val isNotesView: Boolean get() = (sel as? TaskSel.Smart)?.view == "notes" || (sel as? TaskSel.ListSel)?.list?.kind == "note"

    // ── writes ──────────────────────────────────────────────────────

    private fun afterWrite(changedId: String? = null) {
        noteWrite(changedId)
        loadItems()
        refreshNav(live = true)
        val d = detail
        if (d != null && (changedId == null || changedId == d.id || d.subtasks.any { it.id == changedId })) loadDetail(d.id)
        CalendarBus.changed()
    }

    private fun write(fallback: String, block: suspend () -> Unit) {
        viewModelScope.launch {
            try {
                block()
            } catch (e: Throwable) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                notify(Notice(e.userMessage(fallback)))
                afterWrite()
            }
        }
    }

    fun create(body: JsonObject, label: String = "Task added", open: Boolean = false, onDone: (Boolean) -> Unit = {}) {
        viewModelScope.launch {
            val r = attempt { api.create(body) }
            r.onSuccess { id ->
                noteWrite(id)
                notify(Notice(label))
                afterWrite()
                if (open && id != null) openDetail(id)
            }.onFailure { notify(Notice(it.userMessage("Could not add the task"))) }
            onDone(r.isSuccess)
        }
    }

    fun complete(item: TodoItem, done: Boolean = item.isOpen) = write("Could not update the task") {
        if (done) items = items.copy(data = items.data?.filterNot { it.id == item.id })
        api.complete(item.id, done)
        afterWrite(item.id)
        if (done) {
            notify(Notice(if (item.repeat.isNullOrBlank()) "Completed \"${item.title}\"" else "Completed \"${item.title}\"; next date set", "Undo") {
                attempt { api.complete(item.id, false) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
                afterWrite(item.id)
            })
        }
    }

    /** A schedule change with Undo back to the old dates. */
    fun schedule(item: TodoItem, body: JsonObject, label: String) = write("Could not change the task") {
        val undo = TasksFormat.scheduleOf(item)
        api.update(item.id, body)
        afterWrite(item.id)
        notify(Notice(label, "Undo") {
            attempt { api.update(item.id, undo) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
            afterWrite(item.id)
        })
    }

    fun patch(id: String, body: JsonObject, label: String? = null) = write("Could not save the task") {
        api.update(id, body)
        if (label != null) notify(Notice(label))
        afterWrite(id)
    }

    fun delete(item: TodoItem) = write("Could not delete the task") {
        items = items.copy(data = items.data?.filterNot { it.id == item.id })
        if (detail?.id == item.id) closeDetail()
        val (source, uid) = api.delete(item.id)
        noteWrite(item.id)
        afterWrite()
        notify(Notice("Moved \"${item.title}\" to the Trash", "Undo", source) {
            attempt { api.restore(source, uid) }
                .onSuccess { notify(Notice("Restored")) }
                .onFailure { notify(Notice(it.userMessage("Could not restore"))) }
            afterWrite()
        })
    }

    /** Server copy with its subtasks (POST /items/{id}/duplicate); Undo trashes the copy (/runs/{id}/undo). */
    fun duplicate(item: TodoItem, open: Boolean = false) = write("Could not duplicate the task") {
        val (copy, run) = api.duplicateItem(item.id)
        noteWrite(copy)
        afterWrite()
        if (open && copy != null) openDetail(copy)
        notify(if (run == null) Notice("Duplicated") else Notice("Duplicated \"${item.title}\"", "Undo") { undoRun(run) })
    }

    /** Undo of a task change run (duplicate, template, Plan my day). */
    private suspend fun undoRun(run: String) {
        attempt { api.undoTaskRun(run) }.onSuccess { notify(Notice("Put back")) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
        afterWrite()
    }

    fun syncNow() {
        if (syncing) return
        syncing = true
        viewModelScope.launch {
            attempt { api.syncNow() }.onFailure { notify(Notice(it.userMessage("Sync failed"))) }
            syncing = false
            refresh()
            CalendarBus.changed()
        }
    }

    // ── detail ──────────────────────────────────────────────────────

    fun openDetail(id: String) {
        detail = DetailState(id)
        loadDetail(id)
    }

    fun closeDetail() { detail = null }

    fun loadDetail(id: String) {
        viewModelScope.launch {
            val r = attempt { api.item(id) }
            val subs = attempt { api.subtasks(id) }.getOrDefault(emptyList())
            if (detail?.id != id) return@launch
            detail = r.fold(
                { DetailState(id, it, subs, false, null) },
                { DetailState(id, detail?.item, detail?.subtasks ?: emptyList(), false, it.userMessage("Could not load the task")) },
            )
        }
    }

    /** Optimistic local copy so a control shows its new value before the reload lands. */
    fun localEdit(transform: (TodoItem) -> TodoItem) {
        val d = detail ?: return
        val it = d.item ?: return
        detail = d.copy(item = transform(it))
    }

    fun checkEntry(item: TodoItem, index: Int, done: Boolean) = write("Could not update the checklist") {
        val entry = item.checklist.getOrNull(index) ?: return@write
        localEdit { t -> t.copy(checklist = t.checklist.mapIndexed { i, c -> if (i == index) c.copy(done = done) else c }) }
        api.check(item.id, entry.id ?: index.toString(), done)
        afterWrite(item.id)
    }

    fun setChecklist(item: TodoItem, entries: List<ChecklistEntry>) = write("Could not update the checklist") {
        localEdit { it.copy(checklist = entries) }
        api.update(item.id, buildJsonObject { put("checklist", TasksFormat.checklistJson(entries)) })
        afterWrite(item.id)
    }

    fun addSubtask(parent: TodoItem, title: String) = write("Could not add the subtask") {
        noteWrite(api.create(buildJsonObject {
            put("title", title)
            put("parent", parent.id)
            parent.listId?.let { put("list", it) }
        }))
        afterWrite(parent.id)
    }

    fun dismissConflict(item: TodoItem) = write("Could not dismiss") {
        api.dismissConflict(item.id)
        afterWrite(item.id)
    }

    // ── completed section ───────────────────────────────────────────

    /** Whether the current view has a "Completed" section (TickTick folds done tasks under the open ones). */
    val hasCompletedSection: Boolean get() = when (val s = sel) {
        is TaskSel.Smart -> s.view in setOf("today", "inbox", "all")
        is TaskSel.ListSel -> s.list.kind != "note"
        is TaskSel.TagSel -> true
        else -> false

    } && query.isBlank()

    /** Another page of [completed] may follow (Show more). */
    var completedMore by mutableStateOf(false); private set
    /** Server rows behind [completed] (the next page's offset). */
    private var completedRaw = 0
    private var completedSeq = 0

    /**
     * `view=completed`, narrowed to the current list / tag / today / Inbox (src/tasks/store.py:185-245), one page
     * at a time. [keep]: reload the pages already shown; [more]: append the next page.
     */
    fun loadCompleted(keep: Boolean = false, more: Boolean = false) {
        val s = sel
        val today = LocalDate.now()
        val q = TasksLoad.completedQuery(s, lists.firstOrNull { it.isInbox }?.id)
        val req = TasksLoad.completedRequest(completedRaw, keep, more)
        val seq = ++completedSeq
        completed = (completed ?: Lce()).copy(loading = true, error = null)
        viewModelScope.launch {
            val r = attempt {
                if (q == null) emptyList() else api.items("completed", listId = q.listId, tag = q.tag, limit = req.limit, offset = req.offset)
            }
            if (sel != s || seq != completedSeq) return@launch
            r.onSuccess { page ->
                val p = if (q == null) TasksLoad.Paged(emptyList(), 0, false)
                else TasksLoad.completedPaged(completed?.data.orEmpty(), page, req, q, today, zone)
                completedRaw = p.raw
                completedMore = p.more
                completed = Lce(false, null, p.rows)
            }.onFailure { completed = Lce(false, it.userMessage("Could not load completed tasks"), completed?.data) }
        }
    }

    // ── lists, folders (tasks/index.js:975-1215 `_newList`, `_listMenu`, `_folderMenu`) ───

    fun newList(name: String, kind: String) = write("Could not create the list") {
        val created = api.createList(name.trim(), kind)
        noteWrite(created?.id, what = TasksLoad.LISTS)
        refreshNavNow()
        created?.let { c -> select(TaskSel.ListSel(lists.firstOrNull { it.id == c.id } ?: c)) }
    }

    private suspend fun refreshNavNow() {
        attempt { api.allLists() }.onSuccess { lists = it }
        attempt { api.folders() }.onSuccess { folders = it }
        (sel as? TaskSel.ListSel)?.let { cur -> lists.firstOrNull { it.id == cur.list.id }?.let { sel = TaskSel.ListSel(it) } }
    }

    fun updateList(l: TodoList, body: JsonObject, label: String? = null) = write("Could not change the list") {
        api.updateList(l.id, body)
        noteWrite(l.id, what = TasksLoad.LISTS)
        if (label != null) notify(Notice(label))
        refreshNavNow()
        loadItems()
        CalendarBus.changed()
    }

    /** Move up / down in the drawer order (loose lists, then each folder's: tasks/index.js:991-998 `_navListOrder`). */
    fun moveList(l: TodoList, up: Boolean) = write("Could not move the list") {
        val ids = navListOrder()
        val at = ids.indexOf(l.id)
        val to = at + if (up) -1 else 1
        if (at < 0 || to !in ids.indices) return@write
        api.orderLists(TasksFormat.moved(ids, at, to))
        noteWrite(*ids.toTypedArray(), what = TasksLoad.LISTS)
        refreshNavNow()
    }

    fun navListOrder(): List<String> {
        val own = lists.filter { !it.isInbox && !it.closed }
        val folderIds = folders.map { it.id }.toSet()
        val loose = own.filter { it.folderId == null || it.folderId !in folderIds }
        return (loose + folders.flatMap { f -> own.filter { it.folderId == f.id } }).map { it.id }
    }

    suspend fun deleteInfo(l: TodoList): DeleteInfo = api.deleteInfo(l.id)

    /** After the count confirm: the list and its tasks go to the Trash, with Undo (tasks/index.js:1118-1123). */
    fun deleteList(l: TodoList) = write("Could not delete the list") {
        val (source, uid) = api.deleteList(l.id)
        if ((sel as? TaskSel.ListSel)?.list?.id == l.id) select(TaskSel.SMART.first())
        refreshNavNow()
        loadItems()
        CalendarBus.changed()
        notify(Notice("Moved list \"${l.name}\" to the Trash", "Undo", source) {
            attempt { api.restore(source, uid) }.onFailure { notify(Notice(it.userMessage("Could not restore"))) }
            refreshNavNow(); loadItems(); CalendarBus.changed()
        })
    }

    fun newFolder(name: String, moveList: TodoList? = null) = write("Could not create the folder") {
        val id = api.createFolder(name.trim())
        noteWrite(id, what = TasksLoad.FOLDERS)
        if (moveList != null) noteWrite(moveList.id, what = TasksLoad.LISTS)
        if (id != null && moveList != null) api.updateList(moveList.id, TasksApi.body("folder_id" to id))
        refreshNavNow()
    }

    fun renameFolder(f: TodoFolder, name: String) = write("Could not rename the folder") {
        api.renameFolder(f.id, name.trim())
        noteWrite(f.id, what = TasksLoad.FOLDERS)
        refreshNavNow()
    }

    /** No confirm; Undo brings the folder back with its lists (tasks/index.js:1205-1215). */
    fun deleteFolder(f: TodoFolder) = write("Could not delete the folder") {
        val undo = api.deleteFolder(f.id)
        refreshNavNow()
        notify(Notice("Deleted folder \"${f.name}\"", "Undo") {
            attempt { api.restoreFolder(undo) }.onFailure { notify(Notice(it.userMessage("Could not restore the folder"))) }
            refreshNavNow()
        })
    }

    // ── kanban sections (tasks/index.js `_addSection`, `_laneMenu`) ───

    fun loadColumns(listId: String) {
        viewModelScope.launch {
            attempt { api.columns(listId) }.onSuccess { if ((sel as? TaskSel.ListSel)?.list?.id == listId) columns = it }
        }
    }

    private fun boardListId(): String? = (sel as? TaskSel.ListSel)?.list?.id

    fun addSection(name: String) = write("Could not add the section") {
        val id = boardListId() ?: return@write
        api.createColumn(id, name.trim())
        loadColumns(id)
    }

    fun renameSection(c: TodoColumn, name: String) = write("Could not rename the section") {
        api.renameColumn(c.id, name.trim())
        boardListId()?.let { loadColumns(it) }
    }

    fun moveSection(c: TodoColumn, left: Boolean) = write("Could not move the section") {
        val id = boardListId() ?: return@write
        val ids = columns.map { it.id }
        val at = ids.indexOf(c.id)
        val to = at + if (left) -1 else 1
        if (at < 0 || to !in ids.indices) return@write
        api.orderColumns(id, TasksFormat.moved(ids, at, to))
        loadColumns(id)
    }

    /** Undo restores it with its tasks; a section already in TickTick cannot be deleted (server 400). */
    fun deleteSection(c: TodoColumn) = write("Could not delete the section") {
        val undo = api.deleteColumn(c.id)
        boardListId()?.let { loadColumns(it) }
        loadItems()
        notify(Notice("Deleted section \"${c.name}\"", "Undo") {
            attempt { api.restoreColumn(undo) }.onFailure { notify(Notice(it.userMessage("Could not restore the section"))) }
            boardListId()?.let { loadColumns(it) }
            loadItems()
        })
    }

    // ── comments ────────────────────────────────────────────────────

    fun loadComments(id: String) {
        comments = Lce()
        viewModelScope.launch {
            val r = attempt { api.comments(id) }
            if (detail?.id != id) return@launch
            comments = r.fold({ Lce(false, null, it) }, { Lce(false, it.userMessage("Comments need TickTick connected and the task synced"), null) })
        }
    }

    fun addComment(id: String, text: String) = write("Could not add the comment") {
        api.addComment(id, text.trim())
        loadComments(id)
    }

    // ── quick add (static/js/tasks/quickAdd.js) ─────────────────────

    /** Reads dates from one typed line; null when it cannot be read (no model, error, timeout): save as typed. */
    suspend fun parseLine(text: String): ParsedTask? = try {
        kotlinx.coroutines.withTimeout(QUICK_PARSE_TIMEOUT_MS) { api.quickParse(text) }
    } catch (e: kotlinx.coroutines.TimeoutCancellationException) {
        null
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (_: Throwable) {
        null
    }

    fun taskLists(note: Boolean): List<TodoList> = lists.filter { !it.closed && (it.kind == "note") == note }

    fun knownTags(): List<String> = (tags.map { it.name } + (items.data?.flatMap { it.tags } ?: emptyList())).distinct().sorted()

    // ── Tasks parity (sort / group, saved filters, multi-select, pin, Plan my day, planning fields) ───

    private val viewOpts = mutableStateOf(TasksView.Options())
    /** Sort and group of the current view, kept per view on this device (the web keeps them per browser). */
    val options: TasksView.Options get() = viewOpts.value

    fun viewOptions(s: TaskSel = sel): TasksView.Options {
        val key = TasksView.key(s) ?: return TasksView.Options()
        val raw = prefs.getString(VIEW_PREFIX + key, null) ?: return TasksView.Options()
        return TasksView.options(raw.substringBefore('|'), raw.substringAfter('|', ""))
    }

    fun setViewOptions(sort: String? = null, group: String? = null) {
        val key = TasksView.key(sel) ?: return
        val cur = viewOptions()
        val next = TasksView.options(sort ?: cur.sort, group ?: cur.group)
        prefs.edit().apply { if (next.isDefault) remove(VIEW_PREFIX + key) else putString(VIEW_PREFIX + key, "${next.sort}|${next.group}") }.apply()
        viewOpts.value = next
    }

    /** Re-read on a view change (the composable keys on [sel]). */
    fun refreshViewOptions() { viewOpts.value = viewOptions() }

    var filters by mutableStateOf<List<TaskFilter>>(emptyList()); private set

    fun loadFilters() {
        viewModelScope.launch {
            attempt { api.filters() }.onSuccess { fs ->
                filters = fs
                (sel as? TaskSel.FilterSel)?.let { cur ->
                    val fresh = fs.firstOrNull { it.id == cur.filter.id }
                    if (fresh == null) select(TaskSel.SMART.first()) else if (fresh != cur.filter) sel = TaskSel.FilterSel(fresh)
                }
            }
        }
    }

    /** Save a new ([id] null) or edited filter; [onDone] gets the server's error line, null when saved. */
    fun saveFilter(f: TaskFilter, id: String?, onDone: (String?) -> Unit) {
        viewModelScope.launch {
            val r = attempt { api.saveFilter(f, id) }
            r.onSuccess { saved ->
                filters = if (id == null) filters + saved else filters.map { if (it.id == id) saved else it }
                select(TaskSel.FilterSel(saved))
                notify(Notice(if (id == null) "Filter \"${saved.name}\" saved" else "Filter saved"))
            }
            onDone(r.exceptionOrNull()?.userMessage("Not saved"))
        }
    }

    /** "Show on Home": the Home Saved filter card on, showing [f] (the shared dashboard layout). */
    fun showFilterOnHome(f: TaskFilter) = write("Could not change the Home dashboard") {
        dev.outis.app.feature.today.TodayApi(outis).showFilterOnHome(f.id)
        notify(Notice("\"${f.name}\" is on Home"))
    }

    /** Delete with Undo (the route returns the filter; Undo saves it again). */
    fun deleteFilter(f: TaskFilter) = write("Could not delete the filter") {
        val gone = api.deleteFilter(f.id) ?: f
        filters = filters.filterNot { it.id == f.id }
        if ((sel as? TaskSel.FilterSel)?.filter?.id == f.id) select(TaskSel.SMART.first())
        notify(Notice("Deleted filter \"${f.name}\"", "Undo") {
            attempt { api.saveFilter(gone) }.onSuccess { loadFilters() }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
        })
    }

    /** Multi-select: on while choosing; [picked] the chosen ids. */
    var selecting by mutableStateOf(false); private set
    var picked by mutableStateOf<Set<String>>(emptySet()); private set
    private var pickAnchor: String? = null

    fun startSelect(first: String? = null) {
        selecting = true
        picked = setOfNotNull(first)
        pickAnchor = first
    }

    fun endSelect() { selecting = false; picked = emptySet(); pickAnchor = null }

    fun togglePick(id: String) {
        picked = if (id in picked) picked - id else picked + id
        pickAnchor = id
    }

    /** Everything from the last pick to [id] in [order] (long-press while selecting). */
    fun pickRange(order: List<String>, id: String) {
        picked = TasksBatch.range(order, picked, pickAnchor, id)
        pickAnchor = id
    }

    fun pickAll(order: List<String>) { picked = order.toSet() }

    /** One batch op over [picked]; one Undo puts the whole change back (multiSelect.js `run`). */
    fun batch(op: String, value: String? = null) {
        val ids = picked.toList()
        if (ids.isEmpty()) return
        write("Could not change the tasks") {
            val out = api.batch(ids, op, value)
            endSelect()
            noteWrite(*ids.toTypedArray())
            afterWrite()
            val msg = TasksBatch.message(op, out.changed)
            val run = out.runId
            if (run == null) notify(Notice(if (out.changed > 0) msg else "Nothing changed"))
            else notify(Notice(msg, "Undo") {
                val r = if (op == TasksBatch.DUPLICATE) attempt { api.undoTaskRun(run) }.map { } else attempt { api.undoBatch(run) }
                r.onSuccess { notify(Notice("Put back")) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
                noteWrite(*ids.toTypedArray())
                afterWrite()
            })
        }
    }

    /** Pin to the top / unpin (local only, never synced). */
    fun setPinned(item: TodoItem, on: Boolean) = write("Could not pin the task") {
        items = items.copy(data = items.data?.map { if (it.id == item.id) it.copy(pinned = on) else it })
        api.update(item.id, TasksApi.body("pinned" to on))
        afterWrite(item.id)
        notify(Notice(if (on) "Pinned to the top" else "Unpinned"))
    }

    /** Move into a matrix quadrant: priority and due as the web's drop, with Undo of the old values. */
    fun moveToQuadrant(item: TodoItem, quadrant: String, label: String) {
        val patch = TasksView.matrixPatch(item, quadrant, LocalDate.now(), zone) ?: return
        val undo = buildJsonObject {
            if ("priority" in patch) put("priority", item.priority)
            if (patch.keys.any { it != "priority" }) TasksFormat.scheduleOf(item).forEach { (k, v) -> put(k, v) }
        }
        write("Could not move the task") {
            api.update(item.id, patch)
            afterWrite(item.id)
            notify(Notice("Moved to $label", "Undo") {
                attempt { api.update(item.id, undo) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
                afterWrite(item.id)
            })
        }
    }

    // ── board for any view (TasksBoard.kt; web board.js) ────────────

    private var boardViews by mutableStateOf(prefs.getStringSet(BOARD_VIEWS, null).orEmpty().toSet())
    private var boardGroupTick by mutableStateOf(0)

    /** Board on: a list keeps it in view_mode (synced, as the web), other views on this device. */
    val boardOn: Boolean get() {
        val s = sel
        if (!TaskBoard.offered(s)) return false
        return if (s is TaskSel.ListSel) s.list.viewMode == "kanban" else TasksView.key(s) in boardViews
    }

    /** The board's Group by for this view (per view, this device). */
    val boardMode: String get() {
        boardGroupTick
        val key = TasksView.key(sel) ?: return TaskBoard.LIST
        return TaskBoard.mode(prefs.getString(BOARD_GROUP_PREFIX + key, null), sel is TaskSel.ListSel)
    }

    /** Done and Won't do tasks of the view (board grouped by status). */
    var boardClosed by mutableStateOf<List<TodoItem>>(emptyList()); private set

    fun toggleBoard() {
        val s = sel
        if (!TaskBoard.offered(s)) return
        if (s is TaskSel.ListSel) {
            updateList(s.list, TasksApi.body("view_mode" to if (s.list.viewMode == "kanban") "list" else "kanban"))
            return
        }
        val key = TasksView.key(s) ?: return
        boardViews = if (key in boardViews) boardViews - key else boardViews + key
        prefs.edit().putStringSet(BOARD_VIEWS, boardViews).apply()
        endSelect()
        loadItems()
    }

    fun setBoardGroup(mode: String) {
        val key = TasksView.key(sel) ?: return
        prefs.edit().putString(BOARD_GROUP_PREFIX + key, mode).apply()
        boardGroupTick++
        if (boardNeedsClosed()) loadBoardClosed()
    }

    /** Status lanes, or a list board's Done lane (Section / List). */
    private fun boardNeedsClosed(): Boolean = boardOn && (boardMode == TaskBoard.STATUS ||
        (sel is TaskSel.ListSel && (boardMode == TaskBoard.SECTION || boardMode == TaskBoard.LIST)))

    /** A list board's Done lane: its latest completed tasks; null = no Done lane here. */
    val boardDone: List<TodoItem>? get() = if (sel is TaskSel.ListSel && query.isBlank()) boardClosed.filter { it.status == "done" } else null

    private fun loadBoardClosed() {
        val s = sel
        viewModelScope.launch {
            attempt { api.items("completed", listId = (s as? TaskSel.ListSel)?.list?.id, limit = BOARD_CLOSED_MAX) }
                .onSuccess { l -> if (sel == s) boardClosed = l.filterNot { it.isNote } }
        }
    }

    /** A board drop: the lane's field (Undo) and / or the lane order (synced sort_order); Done / Won't do lanes close it. */
    fun boardDrop(drop: TaskBoard.Drop, lane: TaskBoard.Lane) {
        val item = items.data?.firstOrNull { it.id == drop.id } ?: return
        if ((drop.kind == TaskBoard.STATUS && drop.to == TaskBoard.DONE) || drop.kind == TaskBoard.DONE_LANE) { complete(item, true); return }
        if (drop.kind == TaskBoard.STATUS && drop.to == TaskBoard.WONT_DO) { setWontDo(item, true); return }
        val patch = TaskBoard.dropPatch(item, drop.from, drop.to, drop.kind, LocalDate.now(), zone)
        if (patch == null && drop.ids.size < 2) return
        items = items.copy(data = items.data?.let { TaskBoard.applyLocal(it, drop, patch) })
        write("Could not move the task") {
            if (patch != null) api.update(item.id, patch)
            if (drop.ids.size > 1) api.orderItems(drop.ids)
            noteWrite(*drop.ids.toTypedArray())
            afterWrite(item.id)
            if (patch != null) {
                val undo = TaskBoard.undoPatch(item, patch)
                notify(Notice("Moved \"${item.title}\" to ${lane.name}", "Undo") {
                    attempt { api.update(item.id, undo) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
                    afterWrite(item.id)
                })
            }
        }
    }

    /** A lane's "Add task": the lane's field, the open list, the view's date / tag. */
    fun addInBoardLane(title: String, lane: TaskBoard.Lane) {
        val s = sel
        create(TaskBoard.addBody(title, boardMode, lane, currentListId(), (s as? TaskSel.Smart)?.view, (s as? TaskSel.TagSel)?.tag, LocalDate.now()))
    }

    /** Plan my day: null = no card; busy while the planner thinks or Apply runs. */
    data class PlanState(val busy: Boolean = false, val draft: PlanDraft? = null)

    var plan by mutableStateOf<PlanState?>(null); private set

    fun startPlan() {
        if (plan?.busy == true) return
        plan = PlanState(busy = true)
        viewModelScope.launch {
            val r = attempt { api.planDay() }
            if (plan == null) return@launch
            r.onSuccess { plan = PlanState(draft = it) }
                .onFailure { plan = null; notify(Notice(it.userMessage("Could not plan the day"))) }
        }
    }

    fun dismissPlan() { plan = null }

    fun applyPlan() {
        val draft = plan?.draft ?: return
        if (plan?.busy == true) return
        plan = PlanState(busy = true, draft = draft)
        viewModelScope.launch {
            val r = attempt { api.applyPlan(draft.plan) }
            r.onSuccess { (run, n) ->
                plan = null
                afterWrite()
                if (run == null) notify(Notice("The plan changed nothing"))
                else notify(Notice(PlanDay.applied(n), "Undo") {
                    attempt { api.undoTaskRun(run) }.onSuccess { notify(Notice("Put back")) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
                    afterWrite()
                })
            }.onFailure { plan = PlanState(draft = draft); notify(Notice(it.userMessage("Could not apply the plan"))) }
        }
    }

    /** Open a view by its options key (widget links); lists / filters not loaded yet are read first. [group] sets its grouping. */
    fun openView(key: String, group: String? = null) {
        viewModelScope.launch {
            val kind = key.substringBefore(':')
            val id = key.substringAfter(':')
            val target: TaskSel? = when (kind) {
                "smart" -> TaskSel.SMART.firstOrNull { it.view == id }
                "list" -> (lists.firstOrNull { it.id == id } ?: attempt { api.allLists() }.getOrNull()?.also { lists = it }?.firstOrNull { it.id == id })
                    ?.let { TaskSel.ListSel(it) }
                "filter" -> (filters.firstOrNull { it.id == id } ?: attempt { api.filters() }.getOrNull()?.also { filters = it }?.firstOrNull { it.id == id })
                    ?.let { TaskSel.FilterSel(it) }
                "tag" -> TaskSel.TagSel(id)
                else -> null
            }
            if (target == null) { notify(Notice("That view is gone")); return@launch }
            select(target)
            if (group != null) setViewOptions(group = group)
        }
    }

    // ── T16 attachments, templates, Stats ───────────────────────────

    fun attach(item: TodoItem, kind: String, ref: String, title: String) = write("Could not attach it") {
        api.attach(item.id, kind, ref, title)
        afterWrite(item.id)
        notify(Notice("Attached \"$title\""))
    }

    /** Remove with Undo (posts it back). */
    fun detach(item: TodoItem, a: TaskAttachment) = write("Could not remove the attachment") {
        localEdit { it.copy(attachments = it.attachments.filterNot { x -> x.id == a.id }) }
        api.detach(item.id, a.id)
        afterWrite(item.id)
        notify(Notice("Removed \"${TaskAttachments.label(a)}\"", "Undo") {
            attempt { api.attach(item.id, a.kind, a.ref, a.title) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
            afterWrite(item.id)
        })
    }

    var templates by mutableStateOf<Lce<List<TaskTemplate>>?>(null); private set

    fun loadTemplates() {
        templates = (templates ?: Lce()).copy(loading = true, error = null)
        viewModelScope.launch {
            templates = attempt { api.templates() }.fold({ Lce(false, null, it) }, { Lce(false, it.userMessage("Could not load the templates"), templates?.data) })
        }
    }

    /** Save a task ([kind] "task", [id] task id) or list ("list", list id) as a template; [onDone] gets the error line. */
    fun saveTemplate(kind: String, id: String, name: String, onDone: (String?) -> Unit = {}) {
        viewModelScope.launch {
            val r = attempt { api.saveTemplate(kind, id, name.trim().ifBlank { null }) }
            r.onSuccess { notify(Notice("Saved template \"${it.name}\"")); if (templates != null) loadTemplates() }
            onDone(r.exceptionOrNull()?.userMessage("Not saved"))
        }
    }

    fun renameTemplate(t: TaskTemplate, name: String) = write("Could not rename the template") {
        api.renameTemplate(t.id, name.trim())
        loadTemplates()
    }

    fun deleteTemplate(t: TaskTemplate) = write("Could not delete the template") {
        val gone = api.deleteTemplate(t.id)
        templates = templates?.copy(data = templates?.data?.filterNot { it.id == t.id })
        notify(Notice("Deleted template \"${t.name}\"", if (gone != null) "Undo" else null) {
            if (gone != null) attempt { api.restoreTemplate(gone) }.onFailure { notify(Notice(it.userMessage("Could not undo"))) }
            loadTemplates()
        })
    }

    /** A task template adds into the open list (else its own list); a list template makes a list (Undo = Trash). */
    fun useTemplate(t: TaskTemplate) = write("Could not use the template") {
        val out = api.useTemplate(t.id, listId = if (t.kind == "task") currentListId() else null)
        if (out.kind == "list") {
            refreshNavNow()
            val made = out.listId?.let { id -> lists.firstOrNull { it.id == id } }
            if (made != null) select(TaskSel.ListSel(made))
            notify(Notice("Made list \"${made?.name ?: t.name}\"", if (out.listId != null) "Undo" else null) {
                out.listId?.let { id -> attempt { api.deleteList(id) }.onFailure { e -> notify(Notice(e.userMessage("Could not undo"))) } }
                refreshNavNow(); loadItems()
            })
        } else {
            noteWrite(out.id)
            afterWrite()
            out.id?.let { openDetail(it) }
            val run = out.runId
            notify(if (run == null) Notice("Added from \"${t.name}\"") else Notice("Added from \"${t.name}\"", "Undo") { undoRun(run) })
        }
    }

    var stats by mutableStateOf(Lce<TaskStats>()); private set

    fun loadStats(quiet: Boolean = false) {
        if (!quiet) stats = stats.copy(loading = true, error = null)
        viewModelScope.launch {
            stats = attempt { api.stats() }.fold({ Lce(false, null, it) }, { Lce(false, it.userMessage("Couldn't load the stats"), stats.data) })
        }
    }

    /** Projects a task can link to; loaded on the first detail that asks. */
    var projects by mutableStateOf<List<ProjectChoice>?>(null); private set

    fun loadProjects() {
        if (projects != null) return
        projects = emptyList()
        viewModelScope.launch { projects = attempt { api.projects() }.getOrDefault(emptyList()) }
    }

    /** Open tasks to wait for (the loaded view's rows, the task and its blockers left out). */
    fun blockerChoices(item: TodoItem): List<TodoItem> {
        val taken = item.blockedBy.toSet() + item.id
        return items.data.orEmpty().filter { it.id !in taken && it.isOpen && !it.isNote }
    }

    init {
        refreshViewOptions()
        refreshNav()
        loadItems()
    }

    companion object {
        private const val VIEW_PREFIX = "view_opts:"
        private const val BOARD_VIEWS = "board_views"
        private const val BOARD_GROUP_PREFIX = "board_group:"
        /** Board Done / Won't do lanes: the latest closed tasks (index.js DONE_LANE_MAX). */
        private const val BOARD_CLOSED_MAX = 30
        /** The web's PARSE_TIMEOUT_MS (static/js/tasks/quickAdd.js:13). */
        const val QUICK_PARSE_TIMEOUT_MS = 15_000L
        private val NAV_ALL = TasksLoad.LivePlan(lists = true, folders = true, tags = true, counts = true, sync = true)
        private const val BANNER_KEY = "ticktick_banner_hidden"

        fun str(o: JsonObject, k: String): String? = (o[k] as? JsonPrimitive)?.contentOrNull
    }
}

/** Tells the calendar that tasks changed elsewhere (and the other way round). */
object CalendarBus {
    val version = mutableStateOf(0)
    fun changed() { version.value = version.value + 1 }
}
