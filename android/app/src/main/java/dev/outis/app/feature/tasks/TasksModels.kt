package dev.outis.app.feature.tasks

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeParseException

/**
 * A task as `src/tasks/store.py:92-127` `item_dict` sends it (GET /api/todos/items, /items/{id},
 * /items/{id}/subtasks). `start` / `due` are UTC ISO (`...+00:00`); `day` / `start_day` are the
 * viewer-local dates (the X-TZ-* headers); all-day `start` / `due` are local midnights of the first
 * and last (inclusive) day.
 */
@Serializable
data class TodoItem(
    val id: String,
    @SerialName("list_id") val listId: String? = null,
    val list: String? = null,
    @SerialName("parent_id") val parentId: String? = null,
    @SerialName("column_id") val columnId: String? = null,
    val kind: String? = null,
    val title: String = "",
    val content: String = "",
    val start: String? = null,
    val due: String? = null,
    val day: String? = null,
    @SerialName("start_day") val startDay: String? = null,
    @SerialName("duration_minutes") val durationMinutes: Int? = null,
    @SerialName("all_day") val allDay: Boolean = false,
    val timezone: String? = null,
    val repeat: String? = null,
    @SerialName("repeat_from") val repeatFrom: String? = null,
    val reminders: List<String> = emptyList(),
    val priority: String = "none",
    val tags: List<String> = emptyList(),
    val status: String = "open",
    @SerialName("completed_at") val completedAt: String? = null,
    val checklist: List<ChecklistEntry> = emptyList(),
    @SerialName("sort_order") val sortOrder: Long = 0,
    @SerialName("sync_pending") val syncPending: String? = null,
    @SerialName("sync_error") val syncError: String? = null,
    val conflict: JsonElement? = null,
    /** Scheduled from a wiki line (src/tasks/store.py wiki_ref); ticking either side ticks the other. */
    val wiki: TaskWikiRef? = null,
    /** per-task TickTick mirror (null = follow the list); mirrored = an Outis-only list's task in TickTick. */
    val mirror: Boolean? = null,
    @SerialName("mirror_list") val mirrorList: String? = null,
    val mirrored: Boolean = false,
    @SerialName("in_ticktick") val inTicktick: Boolean = true,
    /** Board / filter source (src/tasks/store.py source_of): wiki | timeline | mirrored | outis | ticktick. */
    val source: String? = null,
    /** Pinned to the top of open views (Outis only, never synced). */
    val pinned: Boolean = false,
    @SerialName("created_at") val createdAt: String? = null,
    /** Outis-only planning data in `outis_meta` (project link, blockers, estimate). */
    @SerialName("project_id") val projectId: String? = null,
    @SerialName("blocked_by") val blockedBy: List<String> = emptyList(),
    @SerialName("estimate_minutes") val estimateMinutes: Int? = null,
    /** `store.annotate`: the blockers' titles and state, the linked project's name. */
    val blockers: List<TaskBlocker> = emptyList(),
    val project: TaskProjectRef? = null,
    /** Linked workspace files, wiki pages, emails (Outis only). */
    val attachments: List<TaskAttachment> = emptyList(),
) {
    /** Waits for an open task. */
    val isBlocked: Boolean get() = blockers.any { it.open }
    val isOpen: Boolean get() = status == "open"
    /** "Won't do" (status -1 on the server). */
    val isWontDo: Boolean get() = status == "abandoned"
    val isNote: Boolean get() = kind == "note"
    val hasDate: Boolean get() = !start.isNullOrBlank() || !due.isNullOrBlank()
    val hasConflict: Boolean get() = conflict != null && conflict !is JsonNull
}

/** One task this task waits for (store.annotate `blockers`). */
@Serializable
data class TaskBlocker(val id: String, val title: String = "", val open: Boolean = true)

@Serializable
data class TaskProjectRef(val id: String, val name: String = "")

@Serializable
data class TaskWikiRef(val path: String = "", val block: String = "")

/** One checklist entry (src/tasks/write.py:108-133 normalises them). */
@Serializable
data class ChecklistEntry(
    val id: String? = null,
    val title: String = "",
    val done: Boolean = false,
    @SerialName("sort_order") val sortOrder: Long = 0,
    @SerialName("start_at") val startAt: String? = null,
    @SerialName("all_day") val allDay: Boolean = false,
)

/** `src/tasks/store.py:130-136` `list_dict` (GET /api/todos/lists). */
@Serializable
data class TodoList(
    val id: String,
    val name: String = "",
    val color: String? = null,
    val icon: String? = null,
    val kind: String = "task",
    @SerialName("folder_id") val folderId: String? = null,
    @SerialName("view_mode") val viewMode: String? = null,
    @SerialName("sort_order") val sortOrder: Long = 0,
    val closed: Boolean = false,
    @SerialName("is_inbox") val isInbox: Boolean = false,
    @SerialName("open_count") val openCount: Int = 0,
    /** Outis-only list, never synced to TickTick (src/tasks/store.py list_dict). */
    @SerialName("local_only") val localOnly: Boolean = false,
)

/** src/tasks/routes/tasks.py:536-543. */
@Serializable
data class TodoFolder(val id: String, val name: String = "", @SerialName("sort_order") val sortOrder: Long = 0)

/** src/tasks/routes/tasks.py:623-639. */
@Serializable
data class TodoTag(
    val name: String,
    val label: String? = null,
    val color: String? = null,
    @SerialName("open_count") val openCount: Int = 0,
)

/** GET /api/integrations/ticktick/status; [reminders] / [remindersAllowed] from GET /api/todos/reminders (TasksApi.syncStatus). */
@Serializable
data class SyncStatus(
    val configured: Boolean = false,
    @SerialName("disconnected_until") val disconnectedUntil: String? = null,
    @SerialName("interval_minutes") val intervalMinutes: Int? = null,
    /** Whether reminders are sent for this user now (src/tasks/reminders.py `reminders_enabled`). */
    val reminders: Boolean = false,
    /** Only the admin / single user may turn reminders on (src/tasks/reminders.py `reminders_allowed`). */
    @SerialName("reminders_allowed") val remindersAllowed: Boolean = false,
    val counts: JsonObject? = null,
    @SerialName("last_error") val lastError: String? = null,
    @SerialName("last_pull_at") val lastPullAt: String? = null,
    @SerialName("last_attempt_at") val lastAttemptAt: String? = null,
)

/**
 * A calendar entry as both feeds send it: dated tasks (`src/tasks/store.py:332-410` `calendar_feed`;
 * all-day `dtend` is the LAST day, inclusive) and subscribed events (`src/tasks/routes/calendar.py:477-508`
 * `_event_to_dict`; all-day `dtend` is exclusive, as in iCalendar; timed ones carry `Z` only when
 * `is_utc`, else they are floating local times).
 */
@Serializable
data class CalEntryDto(
    val uid: String,
    val summary: String = "",
    val dtstart: String = "",
    val dtend: String? = null,
    @SerialName("all_day") val allDay: Boolean = false,
    @SerialName("is_utc") val isUtc: Boolean = false,
    @SerialName("is_todo") val isTodo: Boolean = false,
    @SerialName("todo_id") val todoId: String? = null,
    val done: Boolean = false,
    val priority: String? = null,
    val calendar: String? = null,
    val color: String? = null,
    val list: String? = null,
    @SerialName("list_id") val listId: String? = null,
    val repeat: String? = null,
    val rrule: String? = null,
    @SerialName("is_recurrence") val isRecurrence: Boolean = false,
    @SerialName("duration_minutes") val durationMinutes: Int? = null,
    @SerialName("read_only") val readOnly: Boolean = true,
    val description: String? = null,
    val location: String? = null,
    val source: String? = null,
    /** Subscribed events: the calendar's id (`href` in GET /api/calendar/calendars; src/tasks/routes/calendar.py:503). */
    @SerialName("calendar_href") val calendarHref: String? = null,
)

@Serializable
data class SubscribedCalendar(
    val name: String = "",
    val href: String = "",
    val color: String? = null,
    val source: String? = null,
    @SerialName("read_only") val readOnly: Boolean = true,
)

/**
 * What `POST /api/calendar/quick-parse` read from one line (src/tasks/routes/calendar.py:1338-1523): the
 * cleaned [title] and user-local `start` / `due` (dates for all-day), both "" when the text has no date.
 */
@Serializable
data class ParsedTask(
    val title: String = "",
    val start: String = "",
    val due: String = "",
    @SerialName("all_day") val allDay: Boolean = false,
    val content: String = "",
) {
    val hasDate: Boolean get() = start.isNotBlank() || due.isNotBlank()
}

/** `GET /api/todos/lists/{id}/delete-info` (src/tasks/store.py:257-271): what deleting a list takes with it. */
@Serializable
data class DeleteInfo(
    val id: String = "",
    val name: String = "",
    val tasks: Int = 0,
    val open: Int = 0,
    val done: Int = 0,
    val notes: Int = 0,
    val synced: Boolean = false,
    @SerialName("is_inbox") val isInbox: Boolean = false,
)

/** A kanban section of a list (src/tasks/routes/tasks.py:570-574 `_column_dict`). */
@Serializable
data class TodoColumn(
    val id: String,
    val name: String = "",
    @SerialName("sort_order") val sortOrder: Long = 0,
    /** Already in TickTick, whose API cannot delete sections. */
    val synced: Boolean = false,
    @SerialName("sync_pending") val syncPending: String? = null,
)

/** A TickTick comment (src/integrations/routes/ticktick.py; live from TickTick, not mirrored). */
@Serializable
data class TaskComment(val id: String? = null, val text: String = "", val created: String? = null, val author: String? = null)

/**
 * A calendar entry in local time. [end] is exclusive for timed entries; [lastDay] is the
 * last day it covers (inclusive) for both kinds.
 */
data class CalEvent(
    val uid: String,
    val title: String,
    val start: LocalDateTime,
    val end: LocalDateTime,
    val allDay: Boolean,
    val firstDay: LocalDate,
    val lastDay: LocalDate,
    val todoId: String?,
    val readOnly: Boolean,
    val repeating: Boolean,
    val color: String?,
    val calendar: String?,
    val done: Boolean,
    val priority: String?,
    /** A timed task with only a due (start == end): a point in time. */
    val isPoint: Boolean,
    val raw: CalEntryDto,
) {
    val isTodo: Boolean get() = todoId != null
    val durationMinutes: Long get() = java.time.Duration.between(start, end).toMinutes()
    fun covers(day: LocalDate): Boolean = !day.isBefore(firstDay) && !day.isAfter(lastDay)
}

object CalParse {
    private val OFFSET_RE = Regex("[+-]\\d\\d:?\\d\\d$")
    private val COMPACT_OFFSET_RE = Regex("([+-]\\d\\d)(\\d\\d)$")

    /** A server date-time in local time: offset / `Z` strings move to [zone]; naive ones are floating. */
    fun localDateTime(value: String?, zone: ZoneId): LocalDateTime? {
        val s = value?.trim().orEmpty()
        if (s.isEmpty()) return null
        return try {
            if (s.length < 10) return null
            if (s.length == 10) return LocalDate.parse(s).atStartOfDay()
            if (s.endsWith("Z") || OFFSET_RE.containsMatchIn(s.substring(10))) {
                OffsetDateTime.parse(s.replace(COMPACT_OFFSET_RE, "$1:$2"))
                    .atZoneSameInstant(zone).toLocalDateTime().withNano(0)
            } else {
                LocalDateTime.parse(s).withNano(0)
            }
        } catch (_: DateTimeParseException) {
            null
        }
    }

    fun date(value: String?): LocalDate? = try {
        value?.takeIf { it.length >= 10 }?.let { LocalDate.parse(it.substring(0, 10)) }
    } catch (_: DateTimeParseException) {
        null
    }

    /** Normalises one feed entry; null when its dates cannot be read. */
    fun event(dto: CalEntryDto, zone: ZoneId): CalEvent? {
        val repeating = dto.isRecurrence || !dto.repeat.isNullOrBlank() || !dto.rrule.isNullOrBlank()
        val todoId = if (dto.isTodo) dto.todoId ?: dto.uid.removePrefix("todo:").substringBefore("::") else null
        if (dto.allDay) {
            val first = date(dto.dtstart) ?: return null
            val endRaw = date(dto.dtend) ?: first
            val last = (if (dto.isTodo) endRaw else endRaw.minusDays(1)).let { if (it.isBefore(first)) first else it }
            return CalEvent(
                dto.uid, dto.summary, first.atStartOfDay(), last.plusDays(1).atStartOfDay(), true, first, last,
                todoId, !dto.isTodo, repeating, dto.color, dto.calendar, dto.done,
                dto.priority, false, dto,
            )
        }
        val start = localDateTime(dto.dtstart, zone) ?: return null
        val endParsed = localDateTime(dto.dtend, zone)
        val point = endParsed == null || !endParsed.isAfter(start)
        val end = if (point) start else endParsed!!
        val last = if (point) start.toLocalDate() else end.minusNanos(1).toLocalDate()
        return CalEvent(
            dto.uid, dto.summary, start, end, false, start.toLocalDate(), last, todoId, !dto.isTodo,
            repeating, dto.color, dto.calendar, dto.done, dto.priority, point, dto,
        )
    }
}

/** What `ctx.arg` asks the Tasks tab to open (see [TasksNav]). */
sealed interface TasksArg {
    data class Task(val id: String) : TasksArg
    data class Calendar(val date: LocalDate?) : TasksArg
    /** One calendar event's sheet: arg `calendar:event:<uid>` ([dev.outis.app.core.platform.DeepLinks.eventArg]). */
    data class Event(val uid: String) : TasksArg
    /** Arg `new:<title>`: the quick-add bar prefilled ([TasksNav.quickAddArg]). */
    data class QuickAdd(val title: String) : TasksArg
    /** Arg `runs`: Recent changes (background jobs' task changes, Undo per run). */
    data object RecentChanges : TasksArg
    /** Arg `view:<key>` (a widget's header: `smart:today`, `list:<id>`, `filter:<id>`) or `matrix` (All as the
     * matrix). */
    data class View(val key: String, val group: String? = null) : TasksArg

    companion object {
        const val RECENT_CHANGES = "runs"
        const val MATRIX = "matrix"

        fun viewArg(key: String): String = "view:$key"

        /** `"<todo id>"`, `"calendar"`, `"calendar:<yyyy-mm-dd>"`, `"calendar:event:<uid>"` or `"runs"`; null for nothing / blank. */
        fun parse(arg: String?): TasksArg? {
            val a = arg?.trim().orEmpty()
            if (a.isEmpty()) return null
            if (a == "calendar") return Calendar(null)
            if (a == RECENT_CHANGES) return RecentChanges
            if (a == MATRIX) return View("smart:all", TasksView.MATRIX)
            if (a.startsWith("view:")) return a.removePrefix("view:").trim().takeIf { it.contains(':') }?.let { View(it) }
            if (a.startsWith("calendar:event:")) {
                val uid = a.removePrefix("calendar:event:").trim()
                return if (uid.isEmpty()) Calendar(null) else Event(uid)
            }
            if (a.startsWith("new:")) return QuickAdd(a.removePrefix("new:").trim())
            if (a.startsWith("calendar:")) return Calendar(CalParse.date(a.removePrefix("calendar:")))
            return Task(a.removePrefix("todo-").removePrefix("#todo-"))
        }
    }
}

/** A string field from a loose JSON object (prefs). */
internal fun JsonObject.stringOrNull(key: String): String? = (this[key] as? JsonPrimitive)?.contentOrNull
