package dev.outis.app.feature.tasks

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters
import java.time.temporal.WeekFields
import java.util.Locale
import kotlin.math.roundToInt

enum class CalView(val label: String) { AGENDA("Agenda"), DAY("Day"), WEEK("Week"), MONTH("Month"), YEAR("Year") }

/** One timed entry's part on one day, minutes from that day's midnight ([endMin] exclusive). */
data class DaySegment(val event: CalEvent, val startMin: Int, val endMin: Int)

/** A segment with its overlap column: [col] of [cols] side-by-side columns. */
data class PlacedSegment(val seg: DaySegment, val col: Int, val cols: Int)

/** Pure calendar maths: overlap columns, snapping, week start, grids. */
object CalendarLayout {
    const val SNAP_MINUTES = 15
    const val DAY_MINUTES = 24 * 60

    /** A point task (no length) is drawn this long so it can be seen and grabbed. */
    const val MIN_DRAWN_MINUTES = 30

    /** Rounds to the nearest [step] minutes, kept inside the day so a block still fits. */
    fun snap(minutes: Float, step: Int = SNAP_MINUTES, lengthMinutes: Int = step): Int {
        val snapped = (minutes / step).roundToInt() * step
        return snapped.coerceIn(0, (DAY_MINUTES - lengthMinutes.coerceAtLeast(step)).coerceAtLeast(0))
    }

    /** Snapped edge of a resize (an end may reach 24:00); keeps at least one step of length. */
    fun snapEdge(minutes: Float, otherEdge: Int, isEnd: Boolean, step: Int = SNAP_MINUTES): Int {
        val snapped = ((minutes / step).roundToInt() * step).coerceIn(0, DAY_MINUTES)
        return if (isEnd) snapped.coerceAtLeast(otherEdge + step) else snapped.coerceAtMost(otherEdge - step)
    }

    fun pxToMinutes(px: Float, hourPx: Float): Float = px / hourPx * 60f
    fun minutesToPx(minutes: Int, hourPx: Float): Float = minutes / 60f * hourPx

    /** Timed [events] clipped to [day]; all-day ones are left out. */
    fun segmentsFor(events: List<CalEvent>, day: LocalDate): List<DaySegment> = events.filter { !it.allDay && it.covers(day) }.map { ev ->
        val dayStart = day.atStartOfDay()
        val s = if (ev.start.toLocalDate().isBefore(day)) 0 else (ChronoUnit.MINUTES.between(dayStart, ev.start)).toInt()
        val rawEnd = if (ev.end.toLocalDate().isAfter(day)) DAY_MINUTES else ChronoUnit.MINUTES.between(dayStart, ev.end).toInt()
        val e = maxOf(rawEnd, s + MIN_DRAWN_MINUTES).coerceAtMost(DAY_MINUTES).let { if (it <= s) (s + 1) else it }
        DaySegment(ev, s.coerceIn(0, DAY_MINUTES - 1), e)
    }

    /**
     * Side-by-side columns for overlapping segments: sorted by start (longer first), each takes the
     * first column that is free; a cluster of overlapping segments shares one column count.
     */
    fun placeOverlaps(segments: List<DaySegment>): List<PlacedSegment> {
        val sorted = segments.sortedWith(compareBy<DaySegment> { it.startMin }.thenByDescending { it.endMin - it.startMin }.thenBy { it.event.uid })
        val out = mutableListOf<PlacedSegment>()
        var cluster = mutableListOf<Pair<DaySegment, Int>>()
        val colEnds = mutableListOf<Int>()
        var clusterEnd = -1
        fun flush() {
            val n = colEnds.size.coerceAtLeast(1)
            cluster.forEach { (seg, col) -> out += PlacedSegment(seg, col, n) }
            cluster = mutableListOf()
            colEnds.clear()
        }
        for (seg in sorted) {
            if (cluster.isNotEmpty() && seg.startMin >= clusterEnd) { flush(); clusterEnd = -1 }
            var col = colEnds.indexOfFirst { it <= seg.startMin }
            if (col < 0) { col = colEnds.size; colEnds += seg.endMin } else colEnds[col] = seg.endMin
            cluster += seg to col
            clusterEnd = maxOf(clusterEnd, seg.endMin)
        }
        if (cluster.isNotEmpty()) flush()
        return out
    }

    /**
     * First day of the week: the server pref `calendar_week_start` when it is set ("mon" / "sun" /
     * "sat", a day name, or 0-6 with 0 = Sunday), else the device locale.
     */
    fun weekStart(pref: String?, locale: Locale = Locale.getDefault()): DayOfWeek {
        val p = pref?.trim()?.lowercase().orEmpty()
        if (p.isNotEmpty()) {
            p.toIntOrNull()?.let { n -> if (n in 0..6) return if (n == 0) DayOfWeek.SUNDAY else DayOfWeek.of(n) }
            DayOfWeek.entries.firstOrNull { d -> d.name.lowercase().startsWith(p.take(3)) && p.length >= 2 }?.let { return it }
        }
        return WeekFields.of(locale).firstDayOfWeek
    }

    fun startOfWeek(date: LocalDate, first: DayOfWeek): LocalDate = date.with(TemporalAdjusters.previousOrSame(first))

    fun weekDays(date: LocalDate, first: DayOfWeek): List<LocalDate> {
        val s = startOfWeek(date, first)
        return (0 until 7).map { s.plusDays(it.toLong()) }
    }

    /** Whole weeks covering [month] (4 to 6 rows of 7). */
    fun monthGrid(month: YearMonth, first: DayOfWeek): List<List<LocalDate>> {
        val start = startOfWeek(month.atDay(1), first)
        val end = month.atEndOfMonth()
        val rows = mutableListOf<List<LocalDate>>()
        var d = start
        while (!d.isAfter(end)) {
            rows += (0 until 7).map { d.plusDays(it.toLong()) }
            d = d.plusWeeks(1)
        }
        return rows
    }

    /** The fetch window [start, end) for a view at [anchor]. */
    fun range(view: CalView, anchor: LocalDate, first: DayOfWeek): Pair<LocalDate, LocalDate> = when (view) {
        CalView.AGENDA -> anchor to anchor.plusDays(AGENDA_DAYS.toLong())
        CalView.DAY -> anchor to anchor.plusDays(1)
        CalView.WEEK -> startOfWeek(anchor, first).let { it to it.plusDays(7) }
        CalView.MONTH -> monthGrid(YearMonth.from(anchor), first).let { it.first().first() to it.last().last().plusDays(1) }
        CalView.YEAR -> LocalDate.of(anchor.year, 1, 1) to LocalDate.of(anchor.year + 1, 1, 1)
    }

    /** Previous / next page of a view. */
    fun step(view: CalView, anchor: LocalDate, forward: Boolean): LocalDate {
        val n = if (forward) 1L else -1L
        return when (view) {
            CalView.AGENDA -> anchor.plusDays(n * AGENDA_DAYS)
            CalView.DAY -> anchor.plusDays(n)
            CalView.WEEK -> anchor.plusWeeks(n)
            CalView.MONTH -> anchor.plusMonths(n)
            CalView.YEAR -> anchor.plusYears(n)
        }
    }

    const val AGENDA_DAYS = 14

    /** Agenda: (day, entries) for each day in [from, to) that has any, all-day first then by start. */
    fun agenda(events: List<CalEvent>, from: LocalDate, to: LocalDate): List<Pair<LocalDate, List<CalEvent>>> {
        val out = mutableListOf<Pair<LocalDate, List<CalEvent>>>()
        var d = from
        while (d.isBefore(to)) {
            val day = d
            val list = events.filter { it.covers(day) }.sortedWith(compareBy<CalEvent>({ !it.allDay }, { it.start }, { it.title }))
            if (list.isNotEmpty()) out += day to list
            d = d.plusDays(1)
        }
        return out
    }

    /** Views offered at a width: Year only at 840dp and wider. */
    /** Every view on every width (the web always offers Year; a phone draws two months a row). */
    @Suppress("UNUSED_PARAMETER")
    /** [events] covering each of [days], in [events] order (one pass per grid, not per cell per frame). */
    fun byDay(events: List<CalEvent>, days: List<LocalDate>): Map<LocalDate, List<CalEvent>> =
        days.associateWith { d -> events.filter { it.covers(d) } }

    fun viewsFor(widthDp: Int): List<CalView> = CalView.entries
}
