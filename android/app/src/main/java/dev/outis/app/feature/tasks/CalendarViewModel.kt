package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.ZoneId

/** The Calendar view's state: dated tasks plus subscribed (read-only) events for the visible range. */
/** The hidden-source key of all tasks in [CalendarViewModel.hiddenCals]. */
const val TASKS_SOURCE = "todos"

class CalendarViewModel(private val tasks: TasksViewModel) : ViewModel() {
    private val api = tasks.api
    val zone: ZoneId get() = ZoneId.systemDefault()

    var view by mutableStateOf(CalView.MONTH); private set
    var anchor by mutableStateOf(LocalDate.now()); private set
    var weekStart by mutableStateOf(CalendarLayout.weekStart(null)); private set
    var events by mutableStateOf<List<CalEvent>>(emptyList()); private set
    var loading by mutableStateOf(true); private set
    var error by mutableStateOf<String?>(null); private set
    var subscribedError by mutableStateOf<String?>(null); private set
    var unscheduled by mutableStateOf(Lce<List<TodoItem>>(loading = false)); private set
    /** The day whose agenda shows under the month grid / week strip, and the quick add's default day. */
    var selectedDay by mutableStateOf(LocalDate.now()); private set
    /** Subscribed calendars (GET /api/calendar/calendars), for filter chips and settings. */
    var calendars by mutableStateOf<List<SubscribedCalendar>>(emptyList()); private set
    /** Hidden sources: a calendar's href, or [TASKS_SOURCE] for all tasks (tasks/calendar.js `_hiddenCals`). */
    var hiddenCals by mutableStateOf<Set<String>>(emptySet()); private set
    /** Hidden task lists (tasks/calendar.js list filters). */
    var hiddenLists by mutableStateOf<Set<String>>(emptySet()); private set
    var calBusy by mutableStateOf(false); private set
    /** Week / Day zoom, dp per hour (tasks/calendar.js `_wkSetZoom`, kept for this screen's life). */
    var hourDp by mutableStateOf(TasksFormat.HOUR_DEFAULT); private set
    private var hourF = TasksFormat.HOUR_DEFAULT.toFloat()
    /** The calendar search (tasks/calendar.js `_searchQuery`): over the loaded tasks and events. */
    var query by mutableStateOf("")
    /** Unscheduled filters (tasks/calendar.js `_unschedFilter`): search, list, tag. */
    var unschedQ by mutableStateOf(""); private set
    var unschedList by mutableStateOf<String?>(null); private set
    var unschedTag by mutableStateOf<String?>(null); private set

    fun zoomBy(deltaDp: Int) { hourDp = TasksFormat.zoom(hourDp, deltaDp); hourF = hourDp.toFloat() }
    fun zoomReset() { hourDp = TasksFormat.HOUR_DEFAULT; hourF = hourDp.toFloat() }
    /** Pinch: multiply the hour height (clamped). */
    fun zoomScale(f: Float) {
        hourF = (hourF * f).coerceIn(TasksFormat.HOUR_MIN.toFloat(), TasksFormat.HOUR_MAX.toFloat())
        hourDp = hourF.toInt()
    }

    fun filterUnscheduled(q: String = unschedQ, list: String? = unschedList, tag: String? = unschedTag) {
        unschedQ = q; unschedList = list; unschedTag = tag
        loadUnscheduled()
    }

    /** The toolbar's Refresh (tasks/calendar.js `#cal-sync` "Refresh from database"): refetch everything shown. */
    fun refresh() {
        loadCalendars()
        load()
        if (unscheduled.data != null) loadUnscheduled()
    }

    /** [events] without the hidden calendars / lists. */
    val visibleEvents: List<CalEvent> by derivedStateOf {
        events.filter { ev ->
            if (ev.isTodo) TASKS_SOURCE !in hiddenCals && (ev.raw.listId == null || ev.raw.listId !in hiddenLists)
            else ev.raw.calendarHref == null || ev.raw.calendarHref !in hiddenCals
        }
    }

    fun toggleCalendar(href: String) { hiddenCals = if (href in hiddenCals) hiddenCals - href else hiddenCals + href }
    fun toggleList(id: String) { hiddenLists = if (id in hiddenLists) hiddenLists - id else hiddenLists + id }
    fun clearFilters() { hiddenCals = emptySet(); hiddenLists = emptySet() }

    fun selectDay(d: LocalDate) {
        selectedDay = d
        if (view == CalView.MONTH && YearMonth.from(d) != YearMonth.from(anchor) || view == CalView.DAY && d != anchor || view == CalView.AGENDA) {
            anchor = d
            load()
        } else if (view == CalView.WEEK && !CalendarLayout.weekDays(anchor, weekStart).contains(d)) {
            anchor = d; load()
        }
    }

    /** One day back / forward (the swipe on the day agenda). */
    fun stepDay(forward: Boolean) = selectDay(selectedDay.plusDays(if (forward) 1 else -1))

    fun notifyError(e: Throwable, fallback: String) = tasks.notify(Notice(e.userMessage(fallback)))

    fun loadCalendars() {
        viewModelScope.launch { attempt { api.calendars() }.onSuccess { calendars = it } }
    }

    private fun calWrite(fallback: String, ok: String?, block: suspend () -> Unit) {
        calBusy = true
        viewModelScope.launch {
            attempt { block() }
                .onSuccess { if (ok != null) tasks.notify(Notice(ok)) }
                .onFailure { tasks.notify(Notice(it.userMessage(fallback))) }
            calBusy = false
            loadCalendars()
            load()
        }
    }

    /** Settings: Sync now (CalDAV pull, tasks/calendar.js `/api/calendar/sync`). */
    fun syncCalendars() = calWrite("Sync failed", "Calendars synced") { api.syncCalendars() }
    fun renameCalendar(cal: SubscribedCalendar, name: String) = calWrite("Could not rename the calendar", null) { api.updateCalendar(cal.href, name = name) }
    fun recolorCalendar(cal: SubscribedCalendar, color: String) = calWrite("Could not change the colour", null) { api.updateCalendar(cal.href, color = color) }
    /** After the web's confirm: the calendar and its events are removed (no Trash). */
    fun removeCalendar(cal: SubscribedCalendar) = calWrite("Could not remove the calendar", "Removed \"${cal.name}\"") { api.deleteCalendar(cal.href) }
    fun importIcs(name: String, bytes: ByteArray) = calWrite("Import failed", "Imported $name") { api.importIcs(name, bytes) }
    suspend fun exportIcs(cal: SubscribedCalendar): ByteArray = api.exportIcs(cal.href)

    /** Settings > Week starts on (pref `calendar_week_start`, "mon" | "sun"). */
    fun chooseWeekStart(day: DayOfWeek) {
        val v = if (day == DayOfWeek.SUNDAY) "sun" else "mon"
        weekStart = day
        load()
        viewModelScope.launch { attempt { api.setWeekStart(v) }.onFailure { tasks.notify(Notice(it.userMessage("Could not save the week start"))) } }
    }

    /** Delete a task from its calendar sheet: to the Trash with Undo (tasks/calendar.js `_deleteTask`). */
    fun delete(ev: CalEvent) {
        val id = ev.todoId ?: return
        events = events.filterNot { it.todoId == id }
        viewModelScope.launch {
            attempt { api.delete(id) }
                .onSuccess { (source, uid) ->
                    tasks.notify(Notice("Moved \"${ev.title}\" to the Trash", "Undo", source) {
                        attempt { api.restore(source, uid) }.onFailure { e -> tasks.notify(Notice(e.userMessage("Could not restore"))) }
                        afterWrite()
                    })
                }
                .onFailure { tasks.notify(Notice(it.userMessage("Could not delete the task"))) }
            afterWrite()
        }
    }

    /** An event a deep link asked for (arg `calendar:event:<uid>`); the screen opens its sheet once. */
    var focusEvent by mutableStateOf<CalEvent?>(null); private set

    private var seq = 0
    private var viewChosen = false
    /** Nothing loads until the Calendar view is first shown ([start]). */
    private var started = false

    /** First Calendar view: calendars, the week-start pref, then the range. */
    fun start() {
        if (started) return
        started = true
        loadCalendars()
        viewModelScope.launch {
            attempt { api.weekStartPref() }.getOrNull()?.let { weekStart = CalendarLayout.weekStart(it) }
            load()
        }
    }

    /** Month (TickTick's grid with dots and the day below) is the phone default; a wide screen starts on Week. */
    fun defaultView(widthDp: Int) {
        if (viewChosen) return
        val v = if (widthDp >= 600) CalView.WEEK else CalView.MONTH
        if (v != view) { view = v; load() }
    }

    fun chooseView(v: CalView) { viewChosen = true; view = v; anchor = selectedDay; load() }
    fun goTo(date: LocalDate, v: CalView? = null) {
        anchor = date
        selectedDay = date
        if (v != null) { viewChosen = true; view = v }
        load()
    }
    fun step(forward: Boolean) {
        anchor = CalendarLayout.step(view, anchor, forward)
        selectedDay = when (view) {
            CalView.MONTH -> YearMonth.from(anchor).let { ym -> ym.atDay(minOf(selectedDay.dayOfMonth, ym.lengthOfMonth())) }
            CalView.WEEK -> selectedDay.plusWeeks(if (forward) 1 else -1)
            else -> anchor
        }
        load()
    }
    fun today() { anchor = LocalDate.now(); selectedDay = anchor; load() }

    val range: Pair<LocalDate, LocalDate> get() = CalendarLayout.range(view, anchor, weekStart)
    val firstDay: DayOfWeek get() = weekStart

    /** [quiet]: a live ping; no spinner. */
    fun load(quiet: Boolean = false) {
        if (!started) return
        val (start, end) = range
        val my = ++seq
        if (!quiet) loading = true
        viewModelScope.launch {
            val t = async { attempt { api.calendarTasks(start, end) } }
            val s = async { attempt { api.subscribedEvents(start, end) } }
            val tr = t.await()
            val sr = s.await()
            if (my != seq) return@launch
            val z = zone
            val list = (tr.getOrNull().orEmpty() + sr.getOrNull().orEmpty()).mapNotNull { CalParse.event(it, z) }
            if (tr.isSuccess || sr.isSuccess) events = list
            error = tr.exceptionOrNull()?.userMessage("Could not load the calendar")
            subscribedError = sr.exceptionOrNull()?.userMessage("Subscribed calendars could not be loaded")
            loading = false
        }
    }

    /** Open one event: fetch it, go to its day, then [focusEvent] opens its sheet. */
    fun openEvent(uid: String) {
        viewModelScope.launch {
            val ev = attempt { api.subscribedEvent(uid) }.getOrNull()?.let { CalParse.event(it, zone) }
                ?: events.firstOrNull { it.uid == uid }
            if (ev == null) {
                error = "That event is no longer in the calendar"
                return@launch
            }
            goTo(ev.firstDay)
            focusEvent = ev
        }
    }

    fun consumeFocus() { focusEvent = null }

    fun loadUnscheduled() {
        unscheduled = unscheduled.copy(loading = true, error = null)
        viewModelScope.launch {
            unscheduled = attempt { api.items("unscheduled", listId = unschedList, q = unschedQ, tag = unschedTag) }.fold(
                { Lce(false, null, it) },
                { Lce(false, it.userMessage("Could not load tasks"), unscheduled.data) },
            )
        }
    }

    private fun refuseRepeating(ev: CalEvent): Boolean {
        if (!ev.repeating) return false
        // Moving one occurrence would re-anchor the whole series (tasks/calendar.js:461-465).
        tasks.notify(Notice("Repeating task: open it to change its schedule"))
        return true
    }

    private fun patchWithUndo(todoId: String, body: JsonObject, label: String, undo: JsonObject) {
        viewModelScope.launch {
            val r = attempt { api.update(todoId, body) }
            r.onFailure { tasks.notify(Notice(it.userMessage("Could not change the task"))) }
            r.onSuccess {
                tasks.notify(Notice(label, "Undo") {
                    attempt { api.update(todoId, undo) }.onFailure { e -> tasks.notify(Notice(e.userMessage("Could not undo"))) }
                    afterWrite()
                })
            }
            afterWrite()
        }
    }

    private fun afterWrite() {
        load()
        if (unscheduled.data != null) loadUnscheduled()
        tasks.loadItems()
    }

    /** Drag-move to [day] (+ [minutes] on a time grid). */
    fun move(ev: CalEvent, day: LocalDate, minutes: Int?) {
        val id = ev.todoId ?: return
        if (ev.readOnly) return
        if (refuseRepeating(ev)) return
        val body = TasksFormat.moveBody(ev, day, minutes, zone) ?: return
        events = events.map { e ->
            if (e.uid != ev.uid) e else if (minutes == null && ev.allDay) {
                val len = java.time.temporal.ChronoUnit.DAYS.between(ev.firstDay, ev.lastDay)
                e.copy(firstDay = day, lastDay = day.plusDays(len), start = day.atStartOfDay(), end = day.plusDays(len + 1).atStartOfDay())
            } else {
                val m = minutes ?: (ev.start.hour * 60 + ev.start.minute)
                val s = day.atStartOfDay().plusMinutes(m.toLong())
                val len = if (ev.allDay) 60L else ev.durationMinutes
                e.copy(start = s, end = s.plusMinutes(len), allDay = false, firstDay = s.toLocalDate(), lastDay = s.plusMinutes(maxOf(len - 1, 0)).toLocalDate())
            }
        }
        patchWithUndo(id, body, "Moved task", TasksFormat.spanBody(ev, zone))
    }

    fun resize(ev: CalEvent, day: LocalDate, startMin: Int?, endMin: Int?) {
        val id = ev.todoId ?: return
        if (ev.readOnly || refuseRepeating(ev)) return
        val body = TasksFormat.resizeBody(ev, day, startMin, endMin, zone) ?: return
        events = events.map { e ->
            if (e.uid != ev.uid) e else {
                val s = if (startMin != null) day.atStartOfDay().plusMinutes(startMin.toLong()) else e.start
                val en = if (endMin != null) day.atStartOfDay().plusMinutes(endMin.toLong()) else e.end
                e.copy(start = s, end = en, isPoint = false)
            }
        }
        patchWithUndo(id, body, "Changed task", TasksFormat.spanBody(ev, zone))
    }

    /** The accessible path: a day, an optional time and a length from pickers (tasks/calendar.js:3376-3392). */
    fun reschedule(ev: CalEvent, day: LocalDate, minutes: Int?, lengthMinutes: Int) {
        val id = ev.todoId ?: return
        if (ev.readOnly || refuseRepeating(ev)) return
        val spanDays = if (ev.allDay) java.time.temporal.ChronoUnit.DAYS.between(ev.firstDay, ev.lastDay).toInt() else 0
        val body = if (minutes == null) {
            TasksApi.body("start" to day.toString(), "due" to day.plusDays(spanDays.toLong()).toString(), "all_day" to true)
        } else {
            TasksFormat.scheduleAtBody(day, minutes, zone, lengthMinutes)
        }
        patchWithUndo(id, body, "Task scheduled", TasksFormat.spanBody(ev, zone))
    }

    /** Drop an Unscheduled task on a day (all-day) or a time slot (1 h). */
    fun scheduleUnscheduled(item: TodoItem, day: LocalDate, minutes: Int?, lengthMinutes: Int = 60) {
        unscheduled = unscheduled.copy(data = unscheduled.data?.filterNot { it.id == item.id })
        patchWithUndo(item.id, TasksFormat.scheduleAtBody(day, minutes, zone, lengthMinutes), "Task scheduled", TasksFormat.CLEAR_DATE)
    }

    /**
     * An all-day task's last day (the touch path for dragging a bar's edge, tasks/calendar.js `.cal-edge`):
     * keeps the first day, sets the span.
     */
    fun setLastDay(ev: CalEvent, last: LocalDate) {
        val id = ev.todoId ?: return
        if (ev.readOnly || refuseRepeating(ev) || !ev.allDay) return
        val end = if (last.isBefore(ev.firstDay)) ev.firstDay else last
        patchWithUndo(id, TasksApi.body("start" to ev.firstDay.toString(), "due" to end.toString(), "all_day" to true), "Changed task", TasksFormat.spanBody(ev, zone))
    }

    fun clearDate(ev: CalEvent) {
        val id = ev.todoId ?: return
        if (ev.readOnly || refuseRepeating(ev)) return
        events = events.filterNot { it.uid == ev.uid }
        patchWithUndo(id, TasksFormat.CLEAR_DATE, "Moved to Unscheduled", TasksFormat.spanBody(ev, zone))
    }

    fun complete(ev: CalEvent) {
        val id = ev.todoId ?: return
        events = events.filterNot { it.todoId == id && !ev.repeating || it.uid == ev.uid }
        viewModelScope.launch {
            attempt { api.complete(id, true) }
                .onSuccess {
                    tasks.notify(Notice("Completed", "Undo") {
                        attempt { api.complete(id, false) }
                        afterWrite()
                    })
                }
                .onFailure { tasks.notify(Notice(it.userMessage("Could not complete the task"))) }
            afterWrite()
        }
    }
}
