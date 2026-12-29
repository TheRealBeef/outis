package dev.outis.app.feature.today

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.network.Decisions
import dev.outis.app.core.network.Seen
import dev.outis.app.core.ui.components.SeenText
import dev.outis.app.feature.tasks.CalendarBus
import dev.outis.app.feature.tasks.Notice
import dev.outis.app.feature.tasks.TasksApi
import dev.outis.app.feature.tasks.TodoItem
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.core.network.SignedOutException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch

/** One card's state: loaded value, or an error line with Retry. */
data class Slice<T>(val value: T? = null, val error: String? = null, val loaded: Boolean = false)

class TodayViewModel(private val api: TodayApi, private val tasksApi: TasksApi) : ViewModel() {
    /** Today's and overdue open tasks, full rows (`GET /api/todos/items?view=today`; TickTick's Today includes overdue). */
    var tasks by mutableStateOf(Slice<List<TodoItem>>())
        private set
    private val _notices = MutableSharedFlow<Notice>(extraBufferCapacity = 8)
    /** Snackbars with an action (Undo). */
    val notices: SharedFlow<Notice> = _notices

    var needs by mutableStateOf(Slice<NeedsYou>())
        private set
    /** Needs you > Answered (answer queue): loaded when that pill is open. */
    var answers by mutableStateOf(Slice<AnswersList>())
        private set
    /** The merged Today rows (`GET /api/home/today`): events and the tasks of the days ahead. */
    var todayRows by mutableStateOf(Slice<List<TodayRow>>())
        private set
    var mail by mutableStateOf(Slice<MailState>())
        private set
    var recent by mutableStateOf(Slice<RecentChats>())
        private set
    var hosts by mutableStateOf(Slice<List<HostStatus>>())
        private set
    var weather by mutableStateOf(Slice<Weather>())
        private set
    var autos by mutableStateOf(Slice<AutoRuns>())
        private set
    var projects by mutableStateOf(Slice<HomeProjects>())
        private set
    var knowledge by mutableStateOf(Slice<List<KnowledgeCount>>())
        private set
    /** Home card `coming_up`: open goals and deadlines (`GET /api/timeline/upcoming`). */
    var comingUp by mutableStateOf(Slice<List<dev.outis.app.feature.timeline.TimelineEntry>>())
        private set

    /** Home card `task_filter` (Saved filter). */
    var taskFilter by mutableStateOf(Slice<HomeFilterCard>())
        private set
    /** Saved task filters (id, name) for the card's filter option; null = not loaded. */
    var taskFilters by mutableStateOf<List<Pair<String, String>>?>(null)
        private set

    fun loadTaskFilters() {
        viewModelScope.launch { attempt { tasksApi.filters() }.onSuccess { l -> taskFilters = l.map { it.id to it.name } } }
    }

    /** Widget catalogue and the shared layout (`/api/home/config`); empty until loaded. */
    var catalog by mutableStateOf<List<WidgetSpec>>(emptyList())
        private set
    var layout by mutableStateOf<DashLayout?>(null)
        private set
    var configError by mutableStateOf<String?>(null)
        private set
    /** Phone width: the layout's own phone order applies (ui/boot/homeDashboard.js `_isPhone`). */
    var phone = true
    var running by mutableStateOf(Slice<Running>())
        private set
    var refreshing by mutableStateOf(false)
        private set
    var message by mutableStateOf<String?>(null)

    private suspend fun <T> load(block: suspend () -> T): Slice<T> = try {
        Slice(block(), null, true)
    } catch (e: CancellationException) {
        throw e
    } catch (e: SignedOutException) {
        throw e
    } catch (e: Exception) {
        Slice(null, e.userText("Could not load"), true)
    }

    /** Reload every card in parallel; each card keeps its last value when its call fails. */
    fun refresh(pull: Boolean = false) {
        if (pull) refreshing = true
        viewModelScope.launch {
            try {
                if (layout == null) loadConfig()
                val lay = layout
                fun shown(id: String) = lay == null || lay.entry(id)?.hidden != true
                fun opts(id: String) = lay?.entry(id)
                coroutineScope {
                    val mailE = opts("mail")
                    val recentE = opts("recent_chats")
                    val todayE = opts("today")
                    val n = async { load { api.needsYou() } }
                    val t = async { load { tasksApi.items("today").filter { !it.isNote } } }
                    val a = async { load { api.today(days = todayE?.int("days", 1) ?: 1, limit = 10) } }
                    val m = async { if (shown("mail")) load { api.mail(mailE?.int("rows", 3) ?: 3, mailE?.countsOnly != true) } else mail }
                    val r = async { if (shown("running")) load { api.running() } else running }
                    val pr = async { if (shown("projects")) load { api.projects(opts("projects")?.int("rows", 5) ?: 5) } else projects }
                    val cu = async { if (shown(HomeCards.COMING_UP)) load { api.comingUp(opts(HomeCards.COMING_UP)?.int("days", dev.outis.app.feature.timeline.ComingUp.DAYS) ?: dev.outis.app.feature.timeline.ComingUp.DAYS) } else comingUp }
                    val kn = async { if (shown("knowledge_new")) load { api.knowledgeNew() } else knowledge }
                    val rc = async { if (shown("recent_chats")) load { api.recentChats(recentE?.int("rows", 5) ?: 5, recentE?.countsOnly == true) } else recent }
                    val h = async { if (shown("model_hosts")) load { api.hosts() } else hosts }
                    val w = async { if (shown("weather")) load { api.weather() } else weather }
                    val tf = async {
                        val fe = opts(HomeCards.TASK_FILTER)
                        when {
                            !shown(HomeCards.TASK_FILTER) -> taskFilter
                            fe?.str("filter", "").isNullOrBlank() -> Slice(HomeFilterCard(false), null, true)
                            else -> load { api.taskFilter(fe?.int("rows", 5) ?: 5) }
                        }
                    }
                    val au = async { if (shown("automations")) load { api.automations(opts("automations")?.int("rows", 5) ?: 5) } else autos }
                    needs = n.await().keep(needs)
                    tasks = t.await().keep(tasks)
                    todayRows = a.await().keep(todayRows)
                    mail = m.await().keep(mail)
                    running = r.await().keep(running)
                    projects = pr.await().keep(projects)
                    knowledge = kn.await().keep(knowledge)
                    comingUp = cu.await().keep(comingUp)
                    recent = rc.await().keep(recent)
                    hosts = h.await().keep(hosts)
                    weather = w.await().keep(weather)
                    autos = au.await().keep(autos)
                    taskFilter = tf.await().keep(taskFilter)
                }
            } catch (_: SignedOutException) {
            } finally {
                refreshing = false
            }
        }
    }

    private suspend fun loadConfig() {
        try {
            val root = api.config()
            catalog = TodayLayout.parseCatalog(root)
            layout = TodayLayout.fit((root as? kotlinx.serialization.json.JsonObject)?.get("layout"), catalog)
            configError = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: SignedOutException) {
            throw e
        } catch (e: Exception) {
            configError = e.userText("Couldn't load the dashboard.")
        }
    }

    /** Apply a layout change at once and store it; a refused save reloads the stored layout. */
    fun change(next: DashLayout?, reload: Boolean = false) {
        if (next == null) return
        layout = next
        viewModelScope.launch {
            val ok = attempt { api.saveLayout(TodayLayout.toJson(next)) }
                .onFailure { message = "Layout not saved: ${it.userText()}"; loadConfig() }.isSuccess
            if (ok && reload) refresh()
        }
    }

    fun move(id: String, delta: Int) = change(layout?.let { TodayLayout.move(it, id, delta, phone) })

    fun setHidden(id: String, hidden: Boolean) = change(layout?.let { TodayLayout.update(it, id) { w -> w.copy(hidden = hidden) } }, reload = !hidden)

    fun setSize(id: String, size: String) = change(layout?.let { TodayLayout.update(it, id) { w -> w.copy(size = size) } })

    fun setOpt(id: String, spec: OptSpec, input: String) {
        val lay = layout ?: return
        val v = TodayLayout.optValue(spec, input)
        if (lay.entry(id)?.opts?.get(spec.name) == v) return
        change(TodayLayout.withOpt(lay, id, spec.name, v), reload = true)
    }

    /** "Desktop order": the phone uses the desktop order again. */
    fun desktopOrder() = change(layout?.copy(phone = null))

    /** Reset (ui/boot/homeDashboard.js:615-628 `_reset`): default layout, toast "Dashboard reset" with Undo. */
    fun reset() {
        val before = layout ?: return
        layout = TodayLayout.defaultLayout(catalog)
        viewModelScope.launch {
            val ok = attempt { api.saveLayout(kotlinx.serialization.json.JsonNull) }
                .onFailure { message = "Not reset: ${it.userText()}"; layout = before }.isSuccess
            if (!ok) return@launch
            refresh()
            _notices.tryEmit(Notice("Dashboard reset", "Undo") { change(before, reload = true) })
        }
    }

    private fun <T> Slice<T>.keep(old: Slice<T>): Slice<T> =
        if (error != null && old.value != null) old.copy(error = error) else this

    /** An opened item / run (seen list [list], id [id]): its New mark goes. */
    /** New in knowledge only (`GET /api/seen`): on the knowledge lists' live / seen pings. */
    fun refreshKnowledge() {
        viewModelScope.launch {
            try { knowledge = load { api.knowledgeNew() }.keep(knowledge) } catch (_: SignedOutException) { /* the shell routes to login */ }
        }
    }

    /** An opened alert (NeedsTarget.Href) is read, so it leaves Needs you. */
    fun readNotification(id: Long) {
        viewModelScope.launch { attempt { api.readNotification(id) }; refresh() }
    }

    fun markSeen(list: String, id: String) {
        if (list == Seen.ACTIVITY) autos.value?.let { autos = autos.copy(value = TodayAutomations.read(it, id.removePrefix("run:"))) }
        viewModelScope.launch { attempt { api.seen.mark(list, listOf(id)) } }
    }

    /** Automations card "Mark all read": the listed unread runs, seen in Activity. */
    fun markAllRead() {
        val ids = autos.value?.items.orEmpty().filter { it.unread }.map { "run:${it.runId}" }
        autos.value?.let { autos = autos.copy(value = TodayAutomations.read(it, null)) }
        viewModelScope.launch {
            attempt { api.seen.mark(Seen.ACTIVITY, ids) }.onFailure { message = "Not marked read: ${it.userText()}" }
            refresh()
        }
    }

    /** Needs you "Mark all read" (seen list `needs_you`), with Undo. */
    fun markAllNeedsSeen() = viewModelScope.launch {
        val res = attempt { api.seen.markAll(Seen.NEEDS_YOU) }.onFailure { message = "Not marked as read: ${it.userText()}" }.getOrNull()
            ?: return@launch
        refresh()
        res.undo?.let { token ->
            _notices.tryEmit(Notice("Marked all read", "Undo") {
                attempt { api.seen.undo(Seen.NEEDS_YOU, token) }.onFailure { message = it.userText("Nothing to undo") }
                refresh()
            })
        }
    }

    /**
     * Decide later: the item leaves Now at once, toast "Back <time>" with Undo (= Bring back); an item that
     * changed or went meanwhile closes ("Already changed").
     */
    fun later(item: NeedsItem) {
        drop(item.key)
        viewModelScope.launch {
            attempt { api.later(item.source, item.id) }
                .onSuccess { until ->
                    _notices.tryEmit(Notice(until?.let(SeenText::back) ?: "Put off", "Undo") {
                        attempt { api.wake(item.source, item.id) }.onFailure { message = "Not brought back: ${it.userText()}" }
                        refresh()
                    })
                }
                .onFailure { message = if (Decisions.isStale(it)) Decisions.staleText(it) else "Not put off: ${it.userText()}" }
            refresh()
        }
    }

    /** Bring back a put-off item now. */
    fun wake(l: NeedsLater) {
        needs.value?.let { n -> needs = needs.copy(value = n.copy(later = n.later.filterNot { it.key == l.key })) }
        viewModelScope.launch {
            attempt { api.wake(l.source, l.id) }.onFailure { message = "Not brought back: ${it.userText()}" }
            refresh()
        }
    }

    /** The row's own button (Continue). */
    fun run(item: NeedsItem, action: NeedsAction) {
        viewModelScope.launch {
            attempt { api.run(action) }.onSuccess { drop(item.key); message = "Going on" }.onFailure { message = it.userText("Not done") }
            refresh()
        }
    }

    /** Per-item Dismiss (closes it); toast Undo when the source restores; a stale item closes too. */
    fun dismiss(item: NeedsItem) {
        drop(item.key)
        viewModelScope.launch {
            attempt { api.dismiss(item.source, item.id) }
                .onSuccess {
                    if (item.restorable) _notices.tryEmit(Notice("Dismissed", "Undo") {
                        attempt { api.restore(item.source, item.id) }.onFailure { message = "Not brought back: ${it.userText()}" }
                        refresh()
                    }) else message = "Dismissed"
                }
                .onFailure { if (!Decisions.isStale(it)) message = "Not dismissed: ${it.userText()}" }
            refresh()
        }
    }

    /** Per-item Apply; toast Undo when the source restores. */
    fun apply(item: NeedsItem) {
        drop(item.key)
        viewModelScope.launch {
            attempt { api.apply(item.source, item.id) }
                .onSuccess {
                    if (item.restorable) _notices.tryEmit(Notice("Applied", "Undo") {
                        attempt { api.restore(item.source, item.id) }.onFailure { message = "Not undone: ${it.userText()}" }
                        refresh()
                    }) else message = "Applied"
                }
                .onFailure { message = if (Decisions.isStale(it)) Decisions.staleText(it) else "Not applied: ${it.userText()}" }
            refresh()
        }
    }

    private fun drop(key: String) {
        needs.value?.let { n -> needs = needs.copy(value = n.without(key)) }
    }

    /**
     * Complete a task in place, toast `Completed "<title>"` with Undo (ui/boot/homeDashboard.js:781-810 `_completeCheck`).
     * The row leaves at once; the cards reload.
     */
    fun complete(id: String, title: String) {
        tasks.value?.let { list -> tasks = tasks.copy(value = list.filterNot { it.id == id }) }
        todayRows.value?.let { list -> todayRows = todayRows.copy(value = list.filterNot { it.isTask && it.id == id }) }
        taskFilter.value?.let { c -> taskFilter = taskFilter.copy(value = c.copy(items = c.items.filterNot { it.id == id })) }
        viewModelScope.launch {
            attempt { tasksApi.complete(id, true) }
                .onSuccess {
                    CalendarBus.changed()
                    _notices.tryEmit(Notice("Completed \"${title.ifBlank { "task" }}\"", "Undo") {
                        attempt { tasksApi.complete(id, false) }.onFailure { message = "The task was not reopened." }
                        CalendarBus.changed()
                        refresh()
                    })
                }
                .onFailure { message = "The task was not completed." }
            refresh()
        }
    }

    /**
     * Answer an entity / item question (option chip or typed text), Skip, Not sure or Decide later; the card leaves
     * at once (web entities/questions.js). Answer queue: the answer is stored ("Sent") and taken in later; a plain
     * option applied at once toasts with Undo. A card whose subject changed or went (409 stale) shows "Already
     * changed" for a moment, then leaves.
     */
    fun answerQuestion(item: NeedsItem, q: EntityQuestion, option: String? = null, text: String? = null, act: String? = null, onError: (String) -> Unit = {}) {
        if (act == "later") { later(item); return }
        viewModelScope.launch {
            attempt { api.sendQuestion(q, option, text, act) }.onSuccess { reply ->
                drop(item.key)
                if (act == null) {
                    val undo = Answers.undoId(reply)
                    if (undo != null) _notices.tryEmit(Notice(Answers.sentText(reply), "Undo") {
                        attempt { api.answerAction(undo, "undo") }.onFailure { message = "Not undone: ${it.userText()}" }
                        refresh()
                    }) else message = Answers.sentText(reply)
                }
            }.onFailure { e ->
                if (Decisions.isStale(e)) {
                    onError(Decisions.staleText(e))
                    kotlinx.coroutines.delay(dev.outis.app.feature.questions.QUESTION_STALE_SHOW_MS)
                    drop(item.key)
                } else onError(e.userText("Not saved"))
            }
            refresh()
        }
    }

    /** Needs you > Answered list. */
    fun loadAnswers() = viewModelScope.launch {
        val got = load { api.answers() }
        answers = if (got.value == null) answers.copy(error = got.error, loaded = true) else got
    }

    /** An Answered row's action (undo, adjust, retry); the list and Needs you reload. */
    fun answerAction(id: String, action: String, text: String? = null) = viewModelScope.launch {
        attempt { api.answerAction(id, action, text) }
            .onSuccess {
                when (action) {
                    "dismiss" -> _notices.tryEmit(Notice("Dismissed", "Undo") {
                        attempt { api.answerAction(id, "reopen") }.onFailure { message = "Not reopened: ${it.userText()}" }
                        loadAnswers()
                        refresh()
                    })
                    else -> message = when (action) { "undo" -> "Undone"; "reopen" -> "Reopened"; else -> "Sent" }
                }
            }
            .onFailure { message = it.userText("Not saved") }
        loadAnswers()
        refresh()
    }

    /** A running row's Stop / Cancel (its record's one action). */
    fun statusAction(rec: dev.outis.app.feature.status.StatusRecord, action: String) = viewModelScope.launch {
        attempt { api.statusAction(rec, action) }
            .onFailure { message = "Not done: ${it.userText()}" }
        refresh()
    }

    /** Continue of a paused chat. */
    fun runPaused(action: NeedsAction) = viewModelScope.launch {
        attempt { api.run(action) }.onFailure { message = "Not continued: ${it.userText()}" }
        refresh()
    }

    /** Quick add card: saves [text] as [kind]; true when saved (snackbar with Open). */
    suspend fun capture(kind: dev.outis.app.feature.widgets.QuickAdd.Kind, text: String, open: (String, String?) -> Unit): Boolean {
        val r = attempt { api.quickAdd(kind, text) }.onFailure { message = it.userText("The ${kind.noun} was not added.") }.getOrNull()
            ?: return false
        val (key, arg) = dev.outis.app.feature.widgets.QuickAdd.openTarget(r)
        _notices.tryEmit(Notice(r.toast, if (r.id != null) "Open" else null) { open(key, arg) })
        if (kind == dev.outis.app.feature.widgets.QuickAdd.Kind.TASK) { CalendarBus.changed(); refresh() }
        return true
    }

    fun stopAll() = viewModelScope.launch {
        attempt { api.stopAll() }
            .onSuccess { message = "Stopped background work" }
            .onFailure { message = "Not stopped: ${it.userText()}" }
        refresh()
    }
}
