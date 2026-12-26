package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import kotlinx.serialization.json.JsonObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Repeat of the schedule builder (web automations/form.js:959 `REPEATS`). */
enum class Repeat(val label: String) {
    ONCE("Once"), INTERVAL("Every N minutes / hours"), DAILY("Daily"), WEEKDAYS("Weekdays"),
    WEEKLY("Weekly"), MONTHLY("Monthly"), CRON("Custom cron"), TYPED("Typed text"),
}

/** Schedule builder state (web util.js `builderFromAutomation` shape). Days: 0 = Mon ... 6 = Sun. */
data class Builder(
    val repeat: Repeat = Repeat.DAILY,
    val time: String = "09:00",
    val date: String = "",
    val every: Int = 30,
    val unitHours: Boolean = false,
    val days: List<Int> = listOf(0),
    val dom: Int = 1,
    val cron: String = "",
)

/**
 * Schedule phrase <-> builder, ported from static/js/automations/util.js:312-443 (`builderToText`,
 * `builderFromAutomation`, `textToBuilder`, `scheduleTextFromAutomation`, `scheduleTextFromDraft`). The server
 * parses the phrase (src/automations/schedule.py).
 */
object ScheduleText {
    val DAY_KEYS = listOf("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    val DAY_LABELS = listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

    private fun pad2(n: Int) = n.toString().padStart(2, '0')

    /** "7:05" -> "07:05"; "" when not a 24-hour clock time. */
    fun normClock(text: String?): String {
        val m = Regex("""^(\d{1,2}):(\d{2})$""").matchEntire(text.orEmpty().trim()) ?: return ""
        val h = m.groupValues[1].toInt()
        val mi = m.groupValues[2].toInt()
        if (h > 23 || mi > 59) return ""
        return "${pad2(h)}:${m.groupValues[2]}"
    }

    fun toText(b: Builder): String {
        val time = normClock(b.time).ifEmpty { "09:00" }
        return when (b.repeat) {
            Repeat.ONCE -> if (b.date.isNotBlank()) "once ${b.date} $time" else ""
            Repeat.INTERVAL -> "every ${maxOf(1, b.every)}${if (b.unitHours) "h" else "m"}"
            Repeat.DAILY -> "daily $time"
            Repeat.WEEKDAYS -> "every weekday $time"
            Repeat.WEEKLY -> {
                val days = b.days.toSortedSet().toList()
                when {
                    days.isEmpty() -> ""
                    days == listOf(0, 1, 2, 3, 4) -> "every weekday $time"
                    else -> "every ${days.joinToString(",") { DAY_KEYS[it] }} $time"
                }
            }
            Repeat.MONTHLY -> "monthly ${b.dom.coerceIn(1, 31)} $time"
            Repeat.CRON -> if (b.cron.isNotBlank()) "cron: ${b.cron.trim()}" else ""
            Repeat.TYPED -> ""
        }
    }

    /** Builder for a phrase in one of the forms [toText] writes; null for anything else ("Typed"). */
    fun fromText(text: String?): Builder? {
        val low = text.orEmpty().trim().lowercase().replace(Regex("\\s+"), " ")
        val base = Builder()
        Regex("""^once (\d{4}-\d{2}-\d{2}) (\d{1,2}:\d{2})$""").matchEntire(low)?.let {
            return base.copy(repeat = Repeat.ONCE, date = it.groupValues[1], time = normClock(it.groupValues[2]).ifEmpty { "09:00" })
        }
        Regex("""^every (\d+) ?(m|h)$""").matchEntire(low)?.let {
            return base.copy(repeat = Repeat.INTERVAL, every = it.groupValues[1].toInt(), unitHours = it.groupValues[2] == "h")
        }
        Regex("""^daily (\d{1,2}:\d{2})$""").matchEntire(low)?.let {
            return base.copy(repeat = Repeat.DAILY, time = normClock(it.groupValues[1]).ifEmpty { "09:00" })
        }
        Regex("""^every weekday (\d{1,2}:\d{2})$""").matchEntire(low)?.let {
            return base.copy(repeat = Repeat.WEEKDAYS, time = normClock(it.groupValues[1]).ifEmpty { "09:00" })
        }
        Regex("""^monthly (\d{1,2}) (\d{1,2}:\d{2})$""").matchEntire(low)?.let {
            return base.copy(repeat = Repeat.MONTHLY, dom = it.groupValues[1].toInt(), time = normClock(it.groupValues[2]).ifEmpty { "09:00" })
        }
        Regex("""^cron:? (.+)$""").matchEntire(low)?.let { return base.copy(repeat = Repeat.CRON, cron = it.groupValues[1]) }
        Regex("""^every ([a-z,]+) (\d{1,2}:\d{2})$""").matchEntire(low)?.let { m ->
            val days = m.groupValues[1].split(',').map { DAY_KEYS.indexOf(it.take(3)) }
            if (days.isNotEmpty() && days.all { it >= 0 }) {
                return base.copy(repeat = Repeat.WEEKLY, days = days, time = normClock(m.groupValues[2]).ifEmpty { "09:00" })
            }
        }
        return null
    }

    private val CRON_DOW = mapOf(0 to 6, 1 to 0, 2 to 1, 3 to 2, 4 to 3, 5 to 4, 6 to 5, 7 to 6)

    /** Builder from an automation's schedule columns (times are wall clock in the automation's zone). */
    fun fromAutomation(t: JsonObject?, zone: String?): Builder {
        var b = Builder()
        if (t == null) return b
        val time = normClock(t.js("scheduled_time")).ifEmpty { "09:00" }
        b = b.copy(time = time)
        when (t.js("schedule")) {
            "daily" -> b = b.copy(repeat = Repeat.DAILY)
            "weekly" -> b = b.copy(repeat = Repeat.WEEKLY, days = listOf((t.ji("scheduled_day") ?: 0).mod(7)))
            "monthly" -> b = b.copy(repeat = Repeat.MONTHLY, dom = (t.ji("scheduled_day") ?: 1).takeIf { it > 0 } ?: 1)
            "once" -> {
                b = b.copy(repeat = Repeat.ONCE)
                t.js("scheduled_date")?.let { iso ->
                    dateTimeInZone(iso, zone)?.let { (d, tm) -> b = b.copy(date = d, time = tm) }
                }
            }
            "cron" -> {
                val expr = t.js("cron_expression").orEmpty().trim()
                b = b.copy(repeat = Repeat.CRON, cron = expr)
                val p = expr.split(Regex("\\s+"))
                if (p.size == 5) {
                    val (mi, h, dom, mon, dow) = p
                    val stepMin = Regex("""^\*/(\d+)$""").matchEntire(mi)
                    when {
                        h == "*" && dom == "*" && mon == "*" && dow == "*" && stepMin != null ->
                            b = b.copy(repeat = Repeat.INTERVAL, every = stepMin.groupValues[1].toInt(), unitHours = false)
                        mi == "*" && h == "*" && dom == "*" && mon == "*" && dow == "*" ->
                            b = b.copy(repeat = Repeat.INTERVAL, every = 1, unitHours = false)
                        mi == "0" && dom == "*" && mon == "*" && dow == "*" && (h == "*" || Regex("""^\*/(\d+)$""").matches(h)) ->
                            b = b.copy(repeat = Repeat.INTERVAL, unitHours = true, every = if (h == "*") 1 else h.drop(2).toInt())
                        Regex("^\\d+$").matches(mi) && Regex("^\\d+$").matches(h) && dom == "*" && mon == "*" -> {
                            b = b.copy(time = "${pad2(h.toInt())}:${pad2(mi.toInt())}")
                            when {
                                dow == "*" -> b = b.copy(repeat = Repeat.DAILY)
                                dow == "1-5" -> b = b.copy(repeat = Repeat.WEEKDAYS)
                                Regex("^[0-7](,[0-7])*$").matches(dow) ->
                                    b = b.copy(repeat = Repeat.WEEKLY, days = dow.split(',').map { CRON_DOW.getValue(it.toInt()) }.toSortedSet().toList())
                            }
                        }
                    }
                }
            }
        }
        return b
    }

    /** "yyyy-mm-dd" and "HH:MM" of an ISO time in [zone] (naive = UTC, as the server stores it). */
    fun dateTimeInZone(iso: String, zone: String?): Pair<String, String>? {
        val z = attempt { ZoneId.of(zone?.takeIf { it.isNotBlank() } ?: "UTC") }.getOrDefault(ZoneId.of("UTC"))
        val instant = dev.outis.app.core.ui.RelTime.parse(iso) ?: return null
        val local = instant.atZone(z)
        return local.format(DateTimeFormatter.ISO_LOCAL_DATE) to local.format(DateTimeFormatter.ofPattern("HH:mm"))
    }

    /** The phrase for an existing automation (seed of the text field); "" for event / webhook triggers. */
    fun fromAutomationText(t: JsonObject?, zone: String?): String {
        if (t == null || (t.js("trigger_type") ?: "schedule") != "schedule" || t.js("schedule").isNullOrBlank()) return ""
        return toText(fromAutomation(t, zone))
    }

    /** The phrase for an AI draft of `POST /api/automations/parse` (local wall clock). */
    fun fromDraft(d: JsonObject?): String {
        if (d == null) return ""
        val time = normClock(d.js("scheduled_time")).ifEmpty { "09:00" }
        return when (d.js("schedule")) {
            "once" -> Regex("""^(\d{4}-\d{2}-\d{2})[T ](\d{1,2}:\d{2})""").find(d.js("scheduled_date").orEmpty())
                ?.let { "once ${it.groupValues[1]} ${normClock(it.groupValues[2]).ifEmpty { time }}" }.orEmpty()
            "weekly" -> "every ${DAY_KEYS[(d.ji("scheduled_day") ?: 0).mod(7)]} $time"
            "monthly" -> "monthly ${(d.ji("scheduled_day") ?: 1).takeIf { it > 0 } ?: 1} $time"
            "cron" -> d.js("cron_expression")?.let { "cron: $it" } ?: "daily $time"
            else -> "daily $time"
        }
    }

    /** Seed for a newly picked repeat, keeping the time (web form.js:999 `_onBuilderChange`). */
    fun seedFor(repeat: Repeat, prevText: String, zone: String?, today: LocalDate = today(zone)): Builder {
        val prev = fromText(prevText) ?: Builder()
        var seed = Builder(repeat = repeat, time = prev.time)
        when (repeat) {
            Repeat.ONCE -> seed = seed.copy(date = today.plusDays(1).toString())
            Repeat.WEEKLY -> seed = seed.copy(
                days = when (prev.repeat) {
                    Repeat.WEEKLY -> prev.days
                    Repeat.WEEKDAYS -> listOf(0, 1, 2, 3, 4)
                    else -> listOf(today.dayOfWeek.value - 1)
                },
            )
            Repeat.CRON -> seed = seed.copy(cron = prev.cron.ifBlank { "0 9 * * *" })
            else -> Unit
        }
        return seed
    }

    fun today(zone: String?): LocalDate =
        LocalDate.now(attempt { ZoneId.of(zone?.takeIf { it.isNotBlank() } ?: "UTC") }.getOrDefault(ZoneId.systemDefault()))
}
