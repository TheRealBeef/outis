package dev.outis.app.feature.automations

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/** One payload field a trigger filter may test (`GET /meta/events` `fields`, src/automations/triggers.py `EVENTS`). */
data class EventField(val name: String, val label: String, val isList: Boolean = false, val choices: List<String> = emptyList(),
    val isNumber: Boolean = false)

/** One trigger event: description, filter fields, calendar / dated offset (+ its max minutes), expectation (event_missing). */
data class TriggerEvent(val name: String, val description: String = "", val fields: List<EventField> = emptyList(), val offset: Boolean = false,
    val offsetMax: Int? = null, val expect: Boolean = false, val folder: Boolean = false)

/** One filter condition (web automations/triggerFields.js); [values] for one_of, else [value]. */
data class Condition(val field: String, val op: String = "contains", val value: String = "", val values: List<String> = emptyList())

/** Structured trigger filter, time window and calendar offset (src/automations/triggers.py). */
object TriggerLogic {
    val OPS = listOf("equals" to "is", "not_equals" to "is not", "contains" to "contains", "starts_with" to "starts with",
        "one_of" to "is one of", "regex" to "matches regex", "at_least" to "is at least", "at_most" to "is at most")
    /** AUTOMATION_FILTER_NUMBER_OPS; number fields take only these, text fields the rest. */
    val NUMBER_OPS = setOf("equals", "not_equals", "at_least", "at_most")
    /** Folder watch events (trigger_folder). */
    val FOLDER_EVENTS = setOf("file_added", "file_changed")
    const val SETTLE_DEFAULT = 30
    const val SETTLE_MAX = 3600
    const val FOLDERS_MAX = 5
    val CALENDAR_EVENTS = setOf("todo_starts", "todo_ends", "entity_date", "note_follow_up")
    /** Dated triggers (entity facts, note follow-ups); offsets shown in days. */
    val DATE_EVENTS = setOf("entity_date", "note_follow_up")
    const val EXPECT_EVENT = "event_missing"
    const val OFFSET_MAX = 10080
    const val DATE_OFFSET_MAX = 400 * 1440
    const val EXPECT_HOURS_MAX = 2160
    /** Offset units: (key, label, minutes). */
    val UNITS = listOf(Triple("m", "minutes", 1), Triple("h", "hours", 60), Triple("d", "days", 1440))
    val EXPECT_EVERY = listOf("day" to "each day", "week" to "each week", "month" to "each month", "hours" to "within N hours of the last one")
    private val ANCHORS = mapOf("todo_starts" to "a calendar event or dated task starts", "todo_ends" to "a calendar event or dated task ends",
        "entity_date" to "an entity's dated fact falls due", "note_follow_up" to "a wiki page's follow-up date comes")
    private val WEEKDAYS = listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    private val OFFSET_TEXT = Regex("""^\s*([-+]?\d+)\s*([mhdMHD]?)\s*$""")
    private val CLOCK = Regex("""^([01]?\d|2[0-3]):([0-5]\d)$""")

    fun parseEvents(rows: List<JsonObject>): List<TriggerEvent> = rows.map { e ->
        TriggerEvent(
            name = e.js("name").orEmpty(),
            description = e.js("description").orEmpty(),
            fields = e.jos("fields").map { f ->
                EventField(f.js("name").orEmpty(), f.js("label") ?: f.js("name").orEmpty(), f.js("type") == "list", f.jstrs("choices"),
                    isNumber = f.js("type") == "number")
            },
            offset = e.jb("offset"),
            offsetMax = e.ji("offset_max"),
            expect = e.jb("expect"),
            folder = e.jb("folder"),
        )
    }

    /** The tests a field offers (number fields: is / is not / at least / at most). */
    fun opsFor(field: EventField?): List<Pair<String, String>> =
        OPS.filter { (v, _) -> if (field?.isNumber == true) v in NUMBER_OPS else v != "at_least" && v != "at_most" }

    /** Watched folders `{folders, settle_seconds, recursive}`; throws [FormError]. */
    fun folderJson(folders: String, settle: String, recursive: Boolean): JsonElement {
        val list = folders.lines().map { it.trim() }.filter { it.isNotEmpty() }
        if (list.isEmpty()) throw FormError("Name at least one folder to watch.", "folder")
        if (list.size > FOLDERS_MAX) throw FormError("Watch at most $FOLDERS_MAX folders.", "folder")
        val n = settle.trim().ifEmpty { "0" }.toIntOrNull()
        if (n == null || n < 0 || n > SETTLE_MAX) throw FormError("Settle time must be a whole number of seconds from 0 to $SETTLE_MAX.", "folder")
        return buildJsonObject {
            put("folders", buildJsonArray { list.forEach { add(JsonPrimitive(it)) } })
            put("settle_seconds", n)
            put("recursive", recursive)
        }
    }

    /** "Shared/Inbox (and subfolders), after 30 s without change" ('' for none). */
    fun describeFolder(cfg: JsonObject?): String {
        val folders = cfg.jstrs("folders")
        if (folders.isEmpty()) return ""
        return folders.joinToString(", ") + (if (cfg.jb("recursive")) " (and subfolders)" else "") +
            ", after ${cfg.ji("settle_seconds") ?: SETTLE_DEFAULT} s without change"
    }

    /** Max offset minutes of an event (todo_* a week, dated events 400 days). */
    fun offsetMax(event: String?): Int = if (event in DATE_EVENTS) DATE_OFFSET_MAX else OFFSET_MAX

    /** Signed minutes of a stored or starter offset: "-30", "-30d", "2h"; null when unreadable. */
    fun parseOffset(text: String?): Int? {
        val m = OFFSET_TEXT.matchEntire(text ?: return null) ?: return null
        val per = when (m.groupValues[2].lowercase()) { "h" -> 60; "d" -> 1440; else -> 1 }
        return m.groupValues[1].toIntOrNull()?.times(per)
    }

    /** The unit an offset is shown in (days / hours for dated events when they divide evenly). */
    fun unitFor(event: String?, minutes: Int): String {
        val a = kotlin.math.abs(minutes)
        if (event !in DATE_EVENTS) return "m"
        return when { a == 0 || a % 1440 == 0 -> "d"; a % 60 == 0 -> "h"; else -> "m" }
    }

    /** Events an expectation may watch (plain events: no offset, not event_missing). */
    fun watchable(events: List<TriggerEvent>): List<TriggerEvent> = events.filter { !it.offset && !it.expect && it.name != EXPECT_EVENT }

    /** event_missing expectation JSON; throws [FormError]. */
    fun expectJson(watch: String, every: String, at: String, day: String, hours: String): JsonElement {
        if (watch.isBlank()) throw FormError("Pick the expected event.", "expect")
        if (every !in EXPECT_EVERY.map { it.first }) throw FormError("Pick how often the event is expected.", "expect")
        return buildJsonObject {
            put("watch", watch)
            put("every", every)
            if (every == "hours") {
                val n = hours.trim().toIntOrNull()
                if (n == null || n < 1 || n > EXPECT_HOURS_MAX) throw FormError("Hours must be a whole number from 1 to $EXPECT_HOURS_MAX.", "expect")
                put("hours", n)
            } else {
                put("at", normClock(at) ?: throw FormError("The time is HH:MM (24h).", "expect"))
                val d = day.trim().toIntOrNull()
                if (every == "week") {
                    if (d == null || d !in 0..6) throw FormError("Weekday is 0 (Monday) to 6 (Sunday).", "expect")
                    put("day", d)
                }
                if (every == "month") {
                    if (d == null || d !in 1..31) throw FormError("Day of month is 1 to 31.", "expect")
                    put("day", d)
                }
            }
        }
    }

    /** "Expects Email received by 09:00 on day 28 of each month" (web util.js `expectSentence`). */
    fun describeExpect(expect: JsonObject?, label: (String) -> String = FormLogic::eventLabel): String {
        val watch = expect.js("watch") ?: return ""
        val what = label(watch)
        if (expect.js("every") == "hours") return "Expects $what at least every ${expect.ji("hours")} h"
        val day = expect.ji("day") ?: 0
        val when_ = when (expect.js("every")) {
            "week" -> "each ${WEEKDAYS[((day % 7) + 7) % 7]}"
            "month" -> "on day $day of each month"
            else -> "each day"
        }
        return "Expects $what by ${expect.js("at") ?: "09:00"} $when_"
    }

    fun conditionsOf(filter: JsonObject?): List<Condition> = filter.jos("conditions").map { c ->
        val v = c["value"]
        Condition(
            field = c.js("field").orEmpty(),
            op = c.js("op") ?: "equals",
            value = (v as? JsonPrimitive)?.contentOrNull.orEmpty(),
            values = (v as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
        )
    }

    /** `{match, conditions}` or null; throws [FormError] on an empty value. */
    fun filterJson(match: String, conds: List<Condition>): JsonElement? {
        if (conds.isEmpty()) return null
        return buildJsonObject {
            put("match", if (match == "any") "any" else "all")
            put("conditions", buildJsonArray {
                conds.forEach { c ->
                    add(buildJsonObject {
                        put("field", c.field)
                        put("op", c.op)
                        if (c.op == "one_of") {
                            val vals = c.values.map { it.trim() }.filter { it.isNotEmpty() }
                            if (vals.isEmpty()) throw FormError("Add at least one value to the \"is one of\" condition.", "conditions")
                            put("value", buildJsonArray { vals.forEach { add(JsonPrimitive(it)) } })
                        } else {
                            val v = c.value.trim()
                            if (v.isEmpty()) throw FormError("Fill in the value of each condition, or remove it.", "conditions")
                            if ((c.op == "at_least" || c.op == "at_most") && v.toDoubleOrNull() == null) {
                                throw FormError("The value of \"${OPS.toMap()[c.op]}\" must be a number.", "conditions")
                            }
                            put("value", if (c.op == "regex") c.value else v)
                        }
                    })
                }
            })
        }
    }

    /** `{from, to, days}` or null when off; throws [FormError]. */
    fun windowJson(on: Boolean, from: String, to: String, days: Set<Int>): JsonElement? {
        if (!on) return null
        val f = normClock(from) ?: throw FormError("Window times are HH:MM (24h).", "window")
        val t = normClock(to) ?: throw FormError("Window times are HH:MM (24h).", "window")
        if (f == t) throw FormError("The window needs different start and end times.", "window")
        if (days.isEmpty()) throw FormError("Pick at least one day for the window.", "window")
        return buildJsonObject {
            put("from", f)
            put("to", t)
            put("days", buildJsonArray { days.sorted().forEach { add(JsonPrimitive(it)) } })
        }
    }

    /** Signed minutes (negative = before) of an amount in [unit] (m / h / d); throws [FormError]. */
    fun offsetMinutes(minutes: String, before: Boolean, unit: String = "m", event: String? = null): Int {
        val per = UNITS.firstOrNull { it.first == unit }?.third ?: 1
        val max = offsetMax(event)
        val n = minutes.trim().toIntOrNull()?.times(per)
        if (n == null || n < 0 || n > max) {
            throw FormError(if (max >= 2 * 1440) "The offset is at most ${max / 1440} days." else "Minutes must be a whole number from 0 to $max (a week).", "offset")
        }
        return if (before) -n else n
    }

    fun normClock(v: String): String? = CLOCK.matchEntire(v.trim())?.let { m -> "${m.groupValues[1].padStart(2, '0')}:${m.groupValues[2]}" }

    fun windowDays(win: JsonObject?): Set<Int> =
        (win?.get("days") as? JsonArray)?.mapNotNull { it.jsonPrimitive.intOrNull }?.toSet()?.takeIf { it.isNotEmpty() } ?: (0..6).toSet()

    /** "sender contains "x" and tags is "y"" ('' for none). */
    fun describeConditions(filter: JsonObject?, fields: List<EventField> = emptyList()): String {
        val conds = conditionsOf(filter)
        if (conds.isEmpty()) return ""
        val ops = OPS.toMap()
        val joiner = if (filter.js("match") == "any") " or " else " and "
        return conds.joinToString(joiner) { c ->
            val label = (fields.firstOrNull { it.name == c.field }?.label ?: c.field).lowercase()
            val v = if (c.op == "one_of") c.values.joinToString(", ") { "“$it”" }
                else if (c.op == "at_least" || c.op == "at_most" || fields.firstOrNull { it.name == c.field }?.isNumber == true) c.value
                else "“${c.value}”"
            "$label ${ops[c.op] ?: c.op} $v"
        }
    }

    fun describeWindow(win: JsonObject?): String {
        val from = win.js("from") ?: return ""
        val days = windowDays(win)
        val when_ = when {
            days.size == 7 -> "every day"
            days == setOf(0, 1, 2, 3, 4) -> "weekdays"
            else -> days.sorted().joinToString(", ") { ScheduleText.DAY_LABELS[it] }
        }
        return "only between $from and ${win.js("to").orEmpty()}, $when_"
    }

    /** Server triggers.describe_offset: "30 days before an entity's dated fact falls due". */
    fun describeOffset(event: String?, offset: Int?): String {
        val anchor = ANCHORS[event ?: ""] ?: return ""
        val n = offset ?: 0
        if (n == 0) return "When $anchor"
        val a = kotlin.math.abs(n)
        val date = event in DATE_EVENTS
        val span = when {
            date && a % 1440 == 0 -> "${a / 1440} day${if (a == 1440) "" else "s"}"
            date && a % 60 == 0 -> "${a / 60} h"
            else -> "$a min"
        }
        return "$span ${if (n < 0) "before" else "after"} $anchor"
    }
}
