package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.time.temporal.ChronoUnit

/** Labels and request bodies, ported from static/js/tasks/util.js and the calendar gestures in static/js/tasks/calendar.js. */
object TasksFormat {
    private fun hm(t: java.time.temporal.TemporalAccessor) = DateText.time(t)

    val PRIORITIES = listOf("none" to "None", "low" to "Low", "medium" to "Medium", "high" to "High")

    /** [value, label]; values are what the detail pane's Repeat select sends (tasks/util.js:150-158). */
    val REPEAT_PRESETS = listOf(
        "" to "None", "daily" to "Daily", "weekdays" to "Weekdays", "weekly" to "Weekly",
        "monthly" to "Monthly", "yearly" to "Yearly",
    )

    /** [label, value sent] (tasks/util.js:187-193). */
    val REMINDERS_TIMED = listOf(
        "At time" to "at time", "5 min before" to "5m before", "15 min before" to "15m before",
        "30 min before" to "30m before", "1 hour before" to "1h before", "1 day before" to "1d before",
    )
    val REMINDERS_ALLDAY = listOf(
        "09:00 on the day" to "9:00", "09:00 the day before" to "1d before", "09:00 two days before" to "2d before",
    )

    /** Lengths offered for a timed task, minutes. */
    val DURATIONS = listOf(15, 30, 45, 60, 90, 120, 180, 240, 480)

    private val PRESET_RULES = mapOf(
        "RRULE:FREQ=DAILY;INTERVAL=1" to "daily",
        "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,TU,WE,TH,FR" to "weekdays",
        "RRULE:FREQ=WEEKLY;INTERVAL=1" to "weekly",
        "RRULE:FREQ=MONTHLY;INTERVAL=1" to "monthly",
        "RRULE:FREQ=YEARLY;INTERVAL=1" to "yearly",
    )
    private val WD = mapOf("MO" to "Mon", "TU" to "Tue", "WE" to "Wed", "TH" to "Thu", "FR" to "Fri", "SA" to "Sat", "SU" to "Sun")

    fun priorityLabel(p: String?): String = PRIORITIES.firstOrNull { it.first == p }?.second ?: "None"

    fun repeatPreset(rrule: String?): String {
        if (rrule.isNullOrBlank()) return ""
        return PRESET_RULES[rrule.uppercase()] ?: "custom"
    }

    /** "Daily", "Every 2 weeks on Mon, Fri" (tasks/util.js:171-183). */
    fun repeatLabel(rrule: String?): String {
        if (rrule.isNullOrBlank()) return ""
        val preset = repeatPreset(rrule)
        if (preset != "custom") return REPEAT_PRESETS.first { it.first == preset }.second
        val parts = rrule.replace(Regex("^RRULE:", RegexOption.IGNORE_CASE), "").split(";")
            .mapNotNull { p -> p.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0].uppercase() to it[1] } }
            .toMap()
        val n = parts["INTERVAL"]?.toIntOrNull() ?: 1
        val unit = when (parts["FREQ"]?.uppercase()) {
            "DAILY" -> "day"; "WEEKLY" -> "week"; "MONTHLY" -> "month"; "YEARLY" -> "year"; else -> "time"
        }
        var label = if (n > 1) "Every $n ${unit}s" else "Every $unit"
        parts["BYDAY"]?.let { by -> label += " on " + by.split(",").joinToString(", ") { WD[it.uppercase()] ?: it } }
        return label
    }

    /** TickTick `TRIGGER:` value -> a readable label (tasks/util.js:197-217); other values as typed. */
    fun reminderLabel(trigger: String, allDay: Boolean): String {
        val t = trigger.trim()
        val m = Regex("^TRIGGER:(-)?P(?:(\\d+)W)?(?:(\\d+)D)?(?:T(?:(\\d+)H)?(?:(\\d+)M)?(?:(\\d+)S)?)?$", RegexOption.IGNORE_CASE)
            .find(t) ?: return REMINDERS_TIMED.firstOrNull { it.second == t }?.first
            ?: REMINDERS_ALLDAY.firstOrNull { it.second == t }?.first
            ?: t.replace(Regex("^TRIGGER:", RegexOption.IGNORE_CASE), "")
        val g = m.groupValues
        val before = g[1].isNotEmpty()
        fun n(i: Int) = g[i].toIntOrNull() ?: 0
        val minutes = (n(2) * 7 + n(3)) * 1440 + n(4) * 60 + n(5)
        fun hm(x: Int) = "${(x / 60).toString().padStart(2, '0')}:${(x % 60).toString().padStart(2, '0')}"
        if (allDay) {
            if (!before) return "${hm(minutes % 1440)} on the day"
            val days = (minutes + 1439) / 1440
            val at = days * 1440 - minutes
            return "${hm(at)} " + if (days == 1) "the day before" else "$days days before"
        }
        if (minutes == 0) return "At time"
        if (!before) return "$minutes min after"
        if (minutes % 1440 == 0) return "${minutes / 1440} day${if (minutes == 1440) "" else "s"} before"
        if (minutes % 60 == 0) return "${minutes / 60} hour${if (minutes == 60) "" else "s"} before"
        return "$minutes min before"
    }

    /** "1 h 30 min" (tasks/detail.js:40-50). */
    fun durationLabel(minutes: Int?): String {
        if (minutes == null || minutes <= 0) return ""
        val h = minutes / 60
        val m = minutes % 60
        return listOfNotNull(if (h > 0) "$h h" else null, if (m > 0) "$m min" else null).joinToString(" ")
    }

    /** The `duration` field the server reads ("90m"; src/tasks/routes/tasks.py:31). */
    fun durationArg(minutes: Int): String = "${minutes}m"

    fun whenPhrase(date: LocalDate, time: LocalTime?): String =
        if (time == null) date.toString() else "$date ${hm(time)}"

    /** ISO with the zone's offset at that moment, as tasks/calendar.js `_isoAt` (tasks/calendar.js:467-471). */
    fun isoAt(day: LocalDate, minutes: Int, zone: ZoneId): String {
        val ldt = day.atStartOfDay().plusMinutes(minutes.toLong())
        return ldt.atZone(zone).toOffsetDateTime().truncatedTo(ChronoUnit.SECONDS)
            .format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
    }

    // ── row labels ──────────────────────────────────────────────────

    fun localStart(item: TodoItem, zone: ZoneId): LocalDateTime? = CalParse.localDateTime(item.start, zone)
    fun localDue(item: TodoItem, zone: ZoneId): LocalDateTime? = CalParse.localDateTime(item.due, zone)

    /** "Today", "Tomorrow", "Fri", "23 Oct", "23 Oct 2027" for a day relative to [today] (tasks/util.js:96-121). */
    fun dayLabel(day: LocalDate, today: LocalDate): String {
        val diff = ChronoUnit.DAYS.between(today, day)
        return when {
            diff == 0L -> "Today"
            diff == 1L -> "Tomorrow"
            diff == -1L -> "Yesterday"
            diff in 2..6 -> DateText.weekdayShort(day)
            else -> DateText.shortDate(day, today)
        }
    }

    /** A heading for a day group ("Today", "Wednesday, 21 Oct"). */
    fun dayHeading(day: LocalDate, today: LocalDate): String {
        val diff = ChronoUnit.DAYS.between(today, day)
        return when (diff) {
            0L -> "Today"
            1L -> "Tomorrow"
            -1L -> "Yesterday"
            else -> DateText.weekday(day) + ", " + DateText.shortDate(day, today)
        }
    }

    /** The row's date chip: "Today 15:00-16:00", "Tomorrow 09:00", "23 Oct"; null when undated. */
    fun dueLabel(item: TodoItem, today: LocalDate, zone: ZoneId): String? {
        val day = CalParse.date(item.day) ?: return null
        var label = dayLabel(day, today)
        if (!item.allDay) {
            val s = localStart(item, zone)
            val d = localDue(item, zone)
            if (s != null && d != null && d.isAfter(s)) {
                label += " ${hm(s)}-${hm(d)}"
            } else {
                (d ?: s)?.let { label += " ${hm(it)}" }
            }
        } else if (item.startDay != null && item.startDay != item.day) {
            CalParse.date(item.startDay)?.let { first ->
                label = dayLabel(first, today) + " - " + label
            }
        }
        return label
    }

    fun isOverdue(item: TodoItem, today: LocalDate): Boolean {
        val day = CalParse.date(item.day) ?: return false
        return item.isOpen && day.isBefore(today)
    }

    // ── request bodies ──────────────────────────────────────────────

    /**
     * The fields that put [item] back on its current dates (undo of a reschedule, or a duplicate),
     * like tasks/calendar.js `_reviveDraft` (tasks/calendar.js:3713-3720): all-day by its days, timed by its instants.
     */
    fun scheduleOf(item: TodoItem): JsonObject = buildJsonObject {
        val start = if (item.allDay) item.startDay?.takeIf { !item.start.isNullOrBlank() } else item.start
        val due = if (item.allDay) item.day else item.due
        put("start", start ?: "")
        put("due", due ?: "")
        if (item.hasDate) put("all_day", item.allDay)
    }

    /**
     * "Today / Tomorrow / Pick date" on a row (tasks/index.js:834-844 `_dueOn`): a span moves by its start
     * and keeps its length; a task with a time keeps its time on the new day; else all-day.
     */
    fun dueOn(item: TodoItem, day: LocalDate, zone: ZoneId): JsonObject = buildJsonObject {
        val start = localStart(item, zone)
        if (!item.start.isNullOrBlank() && item.repeat.isNullOrBlank()) {
            put("start", whenPhrase(day, if (item.allDay) null else start?.toLocalTime()))
            put("all_day", item.allDay)
            return@buildJsonObject
        }
        val time = if (item.allDay) null else localDue(item, zone)?.toLocalTime()
        if (time != null) {
            put("due", whenPhrase(day, time)); put("all_day", false)
        } else {
            put("due", day.toString()); put("all_day", true)
        }
    }

    val CLEAR_DATE: JsonObject = buildJsonObject { put("start", ""); put("due", "") }

    /**
     * A date (+ optional time and length) from explicit pickers, for quick add and the detail pane:
     * date only = all-day (keeping [spanDays] extra days); a time with a length = a span
     * (`duration`, src/tasks/routes/tasks.py:31); a time alone = a point (`due`).
     */
    fun scheduleBody(date: LocalDate?, time: LocalTime?, durationMinutes: Int?, spanDays: Int = 0, forCreate: Boolean = false): JsonObject =
        buildJsonObject {
            if (date == null) {
                if (!forCreate) { put("start", ""); put("due", "") }
                return@buildJsonObject
            }
            if (time == null) {
                if (spanDays > 0) {
                    put("start", date.toString()); put("due", date.plusDays(spanDays.toLong()).toString())
                } else {
                    if (!forCreate) put("start", "")
                    put("due", date.toString())
                }
                put("all_day", true)
            } else if (durationMinutes != null && durationMinutes > 0) {
                put("start", whenPhrase(date, time)); put("duration", durationArg(durationMinutes)); put("all_day", false)
            } else {
                if (!forCreate) put("start", "")
                put("due", whenPhrase(date, time)); put("all_day", false)
            }
        }

    /** Move an entry to [day] (all-day) or [day] + [minutes], keeping its length (tasks/calendar.js:475-493). Null = no change. */
    fun moveBody(ev: CalEvent, day: LocalDate, minutes: Int?, zone: ZoneId): JsonObject? {
        if (ev.allDay && minutes == null) {
            if (day == ev.firstDay) return null
            val len = ChronoUnit.DAYS.between(ev.firstDay, ev.lastDay)
            return buildJsonObject {
                put("start", day.toString()); put("due", day.plusDays(len).toString()); put("all_day", true)
            }
        }
        if (!ev.allDay && minutes == null) {
            val m = ev.start.hour * 60 + ev.start.minute
            return moveBody(ev, day, m, zone)
        }
        val startMin = minutes!!
        val newStart = isoAt(day, startMin, zone)
        if (!ev.allDay && ev.start == day.atStartOfDay().plusMinutes(startMin.toLong())) return null
        return buildJsonObject {
            when {
                ev.allDay -> { put("start", newStart); put("duration", "1h"); put("all_day", false) }
                ev.isPoint -> { put("start", ""); put("due", newStart); put("all_day", false) }
                else -> {
                    put("start", newStart)
                    put("due", isoAt(day, startMin + ev.durationMinutes.toInt(), zone))
                    put("all_day", false)
                }
            }
        }
    }

    /** Resize a timed entry: new start (top handle) or new end (bottom handle), minutes from [day]'s midnight. */
    fun resizeBody(ev: CalEvent, day: LocalDate, startMinutes: Int?, endMinutes: Int?, zone: ZoneId): JsonObject? {
        if (ev.allDay) return null
        return buildJsonObject {
            if (startMinutes != null) {
                put("start", isoAt(day, startMinutes, zone))
                put("due", isoAt(ev.end.toLocalDate(), ev.end.hour * 60 + ev.end.minute, zone))
            } else if (endMinutes != null) {
                if (ev.isPoint) put("start", isoAt(ev.start.toLocalDate(), ev.start.hour * 60 + ev.start.minute, zone))
                put("due", isoAt(day, endMinutes, zone))
            }
            put("all_day", false)
        }
    }

    /** The body that puts a task back where its calendar entry shows it (tasks/calendar.js:454-459 `_spanBody`). */
    fun spanBody(ev: CalEvent, zone: ZoneId): JsonObject = buildJsonObject {
        if (ev.allDay) {
            put("start", ev.firstDay.toString()); put("due", ev.lastDay.toString()); put("all_day", true)
        } else {
            val s = isoAt(ev.start.toLocalDate(), ev.start.hour * 60 + ev.start.minute, zone)
            if (ev.isPoint) {
                put("start", ""); put("due", s)
            } else {
                put("start", s); put("due", isoAt(ev.end.toLocalDate(), ev.end.hour * 60 + ev.end.minute, zone))
            }
            put("all_day", false)
        }
    }

    /** Drop an Unscheduled task (tasks/calendar.js:3037-3047 `_scheduleAt`). */
    fun scheduleAtBody(day: LocalDate, minutes: Int?, zone: ZoneId, durationMinutes: Int = 60): JsonObject = buildJsonObject {
        if (minutes == null) {
            put("start", day.toString()); put("due", day.toString()); put("all_day", true)
        } else {
            put("start", isoAt(day, minutes, zone)); put("duration", durationArg(durationMinutes)); put("all_day", false)
        }
    }

    /** POST /api/todos/items body that copies [item] (no server duplicate endpoint; ItemBody fields only). */
    fun duplicateBody(item: TodoItem): JsonObject = buildJsonObject {
        put("title", item.title)
        item.listId?.let { put("list", it) }
        if (item.content.isNotEmpty()) put("content", item.content)
        item.kind?.let { put("kind", it) }
        if (item.hasDate) {
            val s = scheduleOf(item)
            (s["start"] as? JsonPrimitive)?.content?.takeIf { it.isNotEmpty() }?.let { put("start", it) }
            (s["due"] as? JsonPrimitive)?.content?.takeIf { it.isNotEmpty() }?.let { put("due", it) }
            put("all_day", item.allDay)
        }
        item.repeat?.takeIf { it.isNotBlank() }?.let { put("repeat", it) }
        if (item.reminders.isNotEmpty()) put("reminders", JsonArray(item.reminders.map { JsonPrimitive(it) }))
        if (item.priority != "none") put("priority", item.priority)
        if (item.tags.isNotEmpty()) put("tags", JsonArray(item.tags.map { JsonPrimitive(it) }))
        if (item.checklist.isNotEmpty()) put("checklist", checklistJson(item.checklist.map { it.copy(id = null) }))
        item.parentId?.let { put("parent", it) }
    }

    fun checklistJson(entries: List<ChecklistEntry>): JsonArray = buildJsonArray {
        entries.forEachIndexed { i, c ->
            add(buildJsonObject {
                c.id?.let { put("id", it) }
                put("title", c.title)
                put("done", c.done)
                put("sort_order", i)
                c.startAt?.let { put("start_at", it) }
                if (c.allDay) put("all_day", true)
            })
        }
    }

    // ── TickTick-style list sections ────────────────────────────────

    /** The date sections of a task list (TickTick: Overdue / Today / Tomorrow / Next 7 days / Later / No date). */
    enum class Section(val label: String) {
        OVERDUE("Overdue"), TODAY("Today"), TOMORROW("Tomorrow"), NEXT7("Next 7 days"), LATER("Later"), NODATE("No date"),
    }

    /** Which [Section] a task is in: its (last) day relative to [today]; a span covering today is Today. */
    fun sectionOf(item: TodoItem, today: LocalDate): Section {
        val day = CalParse.date(item.day) ?: return Section.NODATE
        val first = CalParse.date(item.startDay) ?: day
        return when {
            isOverdue(item, today) -> Section.OVERDUE
            !first.isAfter(today) && !day.isBefore(today) -> Section.TODAY
            day == today.plusDays(1) -> Section.TOMORROW
            day.isBefore(today.plusDays(8)) -> Section.NEXT7
            else -> Section.LATER
        }
    }

    /** Rows grouped into non-empty sections, in section order, keeping each section's row order. */
    fun sections(rows: List<TodoItem>, today: LocalDate): List<Pair<Section, List<TodoItem>>> =
        rows.groupBy { sectionOf(it, today) }.toSortedMap().map { it.key to it.value }

    /**
     * Top-level rows with their subtasks under them (depth 0..[maxDepth], as tasks/index.js `_ordered`); a subtask
     * whose parent is not in [rows] is top-level.
     */
    fun nest(rows: List<TodoItem>, maxDepth: Int = 3): List<Pair<TodoItem, Int>> {
        val ids = rows.map { it.id }.toSet()
        val children = rows.filter { it.parentId != null && it.parentId in ids }.groupBy { it.parentId!! }
        val out = mutableListOf<Pair<TodoItem, Int>>()
        val seen = mutableSetOf<String>()
        fun add(r: TodoItem, depth: Int) {
            if (!seen.add(r.id)) return
            out += r to depth.coerceAtMost(maxDepth)
            children[r.id].orEmpty().forEach { add(it, depth + 1) }
        }
        rows.filter { it.parentId == null || it.parentId !in ids }.forEach { add(it, 0) }
        rows.forEach { if (it.id !in seen) add(it, 0) }
        return out
    }

    /** How the right-hand date of a row is coloured. */
    enum class DueTone { OVERDUE, TODAY, LATER }

    fun dueTone(item: TodoItem, today: LocalDate): DueTone {
        val day = CalParse.date(item.day) ?: return DueTone.LATER
        return when {
            isOverdue(item, today) -> DueTone.OVERDUE
            day == today -> DueTone.TODAY
            else -> DueTone.LATER
        }
    }

    /** The short date on the right of a row: "15:00" today, "Tomorrow", "Fri 09:00", "23 Oct"; null undated. */
    fun rowDue(item: TodoItem, today: LocalDate, zone: ZoneId): String? {
        val day = CalParse.date(item.day) ?: return null
        val time = if (item.allDay) null else (localStart(item, zone)?.takeIf { s -> localDue(item, zone)?.let { it.isAfter(s) } == true } ?: localDue(item, zone) ?: localStart(item, zone))
        val t = time?.let(::hm)
        return when {
            day == today -> t ?: "Today"
            else -> dayLabel(day, today) + (t?.let { " $it" } ?: "")
        }
    }

    // ── quick add (static/js/tasks/quickAdd.js) ─────────────────────

    /** The read-date chip: "Fri 23 Oct", "Fri 23 Oct, 20:00", "Fri 23 Oct to Sun 25 Oct" (quickAdd.js:36-53 `dateLabel`). */
    fun parsedLabel(p: ParsedTask): String {
        val dayFmt = object { fun format(t: java.time.temporal.TemporalAccessor) = DateText.weekdayMonthDay(t) }
        fun fmt(v: String): String {
            if (v.isBlank()) return ""
            if (v.length <= 10) return CalParse.date(v)?.let { dayFmt.format(it) } ?: v
            val dt = attempt { LocalDateTime.parse(v.take(19)) }.getOrNull() ?: return v
            return if (p.allDay) dayFmt.format(dt) else dayFmt.format(dt) + ", " + hm(dt)
        }
        val start = fmt(p.start)
        val due = fmt(p.due)
        if (start.isNotEmpty() && due.isNotEmpty() && start != due) {
            val sameDay = p.start.take(10) == p.due.take(10)
            return if (sameDay && !p.allDay) "$start to " + (attempt { hm(LocalDateTime.parse(p.due.take(19))) }.getOrDefault(due)) else "$start to $due"
        }
        return due.ifEmpty { start }
    }

    /**
     * The date fields of a quick add: a date picked explicitly wins and the text is not read; else what the
     * text gave (shown first as a chip); else the view's default day (Today / Tomorrow, the calendar's day),
     * as tasks/index.js:945-972 `_quickAdd`.
     */
    fun quickAddDates(
        explicitDate: LocalDate?,
        explicitTime: LocalTime?,
        explicitMinutes: Int?,
        parsed: ParsedTask?,
        defaultDate: LocalDate?,
        spanDays: Int = 0,
    ): JsonObject = buildJsonObject {
        when {
            explicitDate != null -> scheduleBody(explicitDate, explicitTime, explicitMinutes, spanDays = if (explicitTime == null) spanDays else 0, forCreate = true).forEach { (k, v) -> put(k, v) }
            parsed != null && parsed.hasDate -> {
                if (parsed.start.isNotBlank()) put("start", parsed.start)
                if (parsed.due.isNotBlank()) put("due", parsed.due)
                put("all_day", parsed.allDay)
            }
            defaultDate != null -> put("due", defaultDate.toString())
        }
        if (parsed != null && parsed.content.isNotBlank()) put("content", parsed.content)
    }

    /** A custom all-day reminder: "9:00" on the day, "9:00 day before" (tasks/detail.js:291-298). */
    fun customReminder(time: LocalTime, dayBefore: Boolean): String {
        val hm = "${time.hour}:${time.minute.toString().padStart(2, '0')}"
        return if (dayBefore) "$hm day before" else hm
    }

    /** The list delete confirmation (tasks/index.js:1132-1147 `confirmListDelete`). */
    fun listDeleteText(info: DeleteInfo): String {
        val what = listOfNotNull(
            "${info.tasks} task" + if (info.tasks == 1) "" else "s",
            if (info.notes > 0) "${info.notes} note" + (if (info.notes == 1) "" else "s") else null,
        ).joinToString(" and ")
        val parts = mutableListOf("Move list \"${info.name}\" and its $what to the Trash?")
        if (info.done > 0) parts += "${info.done} of them ${if (info.done == 1) "is" else "are"} completed."
        parts += if (info.synced) "They are deleted in TickTick too; Undo or the Trash brings them back here." else "Undo or the Trash brings them back."
        return parts.joinToString(" ")
    }

    fun <T> moved(list: List<T>, from: Int, to: Int): List<T> {
        if (from !in list.indices || to !in list.indices || from == to) return list
        val m = list.toMutableList()
        val x = m.removeAt(from)
        m.add(to, x)
        return m
    }

    // ── phase C: board lanes, conflict values, TickTick settings, calendar search ───

    /** One kanban lane: [column] null = "No section" (tasks/index.js:627-646 board render). */
    data class Lane(val column: TodoColumn?, val name: String, val rows: List<TodoItem>)

    /**
     * The board's lanes in section order: "No section" first, shown when it holds tasks or the list has no
     * sections yet; a task whose section is unknown counts as "No section" (tasks/index.js `laneOf`).
     */
    fun boardLanes(rows: List<TodoItem>, columns: List<TodoColumn>): List<Lane> {
        val known = columns.map { it.id }.toSet()
        val loose = rows.filter { it.columnId == null || it.columnId !in known }
        val out = mutableListOf<Lane>()
        if (loose.isNotEmpty() || columns.isEmpty()) out += Lane(null, "No section", loose)
        columns.sortedBy { it.sortOrder }.forEach { c -> out += Lane(c, c.name, rows.filter { it.columnId == c.id }) }
        return out
    }

    /** Field labels of a conflict (tasks/detail.js:11-16 `_FIELD_LABELS`). */
    private val FIELD_LABELS = mapOf(
        "title" to "title", "content" to "notes", "desc" to "description", "start_at" to "start", "due_at" to "due date",
        "all_day" to "all-day", "timezone" to "timezone", "rrule" to "repeat", "repeat_from" to "repeat from",
        "reminders" to "reminders", "priority" to "priority", "tags" to "tags", "status" to "status",
        "completed_at" to "completion", "sort_order" to "order", "checklist" to "checklist", "parent_remote_id" to "parent",
        "column_remote_id" to "section", "list_remote_id" to "list", "kind" to "type",
    )

    /** What a conflict banner says (tasks/detail.js:18-37 `_conflictHtml`); null when nothing to show. */
    data class ConflictText(val head: String, val valuesTitle: String, val values: List<Pair<String, String>>)

    fun conflictText(conflict: kotlinx.serialization.json.JsonElement?): ConflictText? {
        val c = conflict as? JsonObject ?: return null
        val keptLocal = (c["kept"] as? JsonPrimitive)?.content == "local"
        when ((c["deleted"] as? JsonPrimitive)?.content) {
            "local" -> return ConflictText("Changed in TickTick after you deleted it here, so TickTick's version is back.", "", emptyList())
            "ticktick" -> return ConflictText(
                if ((c["list_deleted"] as? JsonPrimitive)?.content == "true") "Its list was deleted in TickTick after your edit here; the task was kept and moved to the Inbox."
                else "Deleted in TickTick after your edit here; your version was kept and sent back to TickTick.",
                "", emptyList(),
            )
        }
        val side = (if (keptLocal) c["ticktick"] else c["local"]) as? JsonObject ?: return null
        if (side.isEmpty()) return null
        fun show(v: kotlinx.serialization.json.JsonElement?): String = when (v) {
            null, kotlinx.serialization.json.JsonNull -> "(empty)"
            is JsonPrimitive -> v.content.ifEmpty { "(empty)" }
            is JsonArray -> v.joinToString(", ") { x ->
                ((x as? JsonObject)?.get("title") as? JsonPrimitive)?.content ?: (x as? JsonPrimitive)?.content ?: x.toString()
            }.ifEmpty { "(empty)" }
            else -> v.toString()
        }
        val labels = side.keys.map { FIELD_LABELS[it] ?: it }
        val head = (if (keptLocal) "TickTick also changed this task; your later edit was kept for" else "TickTick also changed this task later; its values were kept for") +
            ": " + labels.joinToString(", ") + "."
        return ConflictText(head, if (keptLocal) "TickTick's values" else "Your values", side.entries.map { (k, v) -> (FIELD_LABELS[k] ?: k) to show(v) })
    }

    /** Settings > Integrations > TickTick "Sync every" options (static/index.html:2818-2822). */
    val SYNC_INTERVALS = listOf(0 to "Manual only", 1 to "1 min", 2 to "2 min", 5 to "5 min", 10 to "10 min", 15 to "15 min", 30 to "30 min", 60 to "60 min")

    /** The status line of the TickTick card (static/js/settings/ticktick.js `ticktickSummary`). */
    fun syncStatusLine(st: SyncStatus?, until: String?, lastSync: String?): String = when {
        st == null -> "Could not load the sync status."
        !st.configured && until != null -> "Disconnected. Undo disconnect keeps working until $until; then the token is deleted."
        !st.configured -> "Not connected. Tasks work without it; connect to sync them with TickTick both ways."
        else -> {
            val bits = mutableListOf("Connected. Last sync ${lastSync ?: "never"}")
            val counts = st.counts
            val new = (counts?.get("tasks_new") as? JsonPrimitive)?.content?.toIntOrNull()
            if (new != null) bits += "$new new, ${(counts["tasks_updated"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0} updated"
            bits.joinToString(" · ") + (st.lastError?.takeIf { it.isNotBlank() }?.let { " · Error: $it" } ?: "")
        }
    }

    /** The reminders line (cardDefs.js:955-973): [value] is notify_sources.reminders (true / false / "auto"). */
    fun remindersLine(value: String, st: SyncStatus?): String = when {
        st != null && !st.remindersAllowed -> "Only an admin sends reminders (the server's channels)."
        value == "auto" -> if (st?.configured == true) "Automatic: off, TickTick is connected." else "Automatic: on until TickTick is connected."
        value == "true" -> "On (set by you)."
        else -> "Off (set by you)."
    }

    /** Calendar search over the loaded entries: title, description, location (tasks/calendar.js:2334-2342). */
    fun searchEvents(events: List<CalEvent>, q: String): List<CalEvent> {
        val n = q.trim().lowercase()
        if (n.isEmpty()) return emptyList()
        return events.filter { e ->
            e.title.lowercase().contains(n) || e.raw.description.orEmpty().lowercase().contains(n) || e.raw.location.orEmpty().lowercase().contains(n)
        }.distinctBy { it.uid }.sortedBy { it.start }
    }

    /** Week / Day zoom: px per hour bounds and step (tasks/calendar.js:1326-1345 WK_PX_MIN / MAX, `_wkZoomBy` +-12). */
    const val HOUR_MIN = 28
    const val HOUR_MAX = 120
    const val HOUR_DEFAULT = 52
    const val HOUR_STEP = 12
    fun zoom(current: Int, delta: Int): Int = (current + delta).coerceIn(HOUR_MIN, HOUR_MAX)

    /** The quick add's extra fields from the New task form (tasks/calendar.js `_showNewTaskForm`): repeat, a reminder, notes. */
    fun extrasBody(repeat: String, reminder: String?, notes: String): JsonObject = buildJsonObject {
        if (repeat.isNotBlank()) put("repeat", repeat)
        if (!reminder.isNullOrBlank()) put("reminders", buildJsonArray { add(JsonPrimitive(reminder)) })
        if (notes.isNotBlank()) put("content", notes.trim())
    }
}
