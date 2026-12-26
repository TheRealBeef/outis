package dev.outis.app.core.ui

import android.content.res.Configuration
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerFormatter
import androidx.compose.material3.DatePickerState
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalConfiguration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeFormatterBuilder
import java.time.temporal.ChronoField
import java.time.temporal.TemporalAccessor
import java.util.Locale

/**
 * Display dates and times, one fixed format app-wide (zone = the phone's): 24 h clock, English month and
 * weekday names, day before month. Machine formats (ISO, file names) don't go through here. Date pickers: [EuDatePicker] / [rememberEuDatePickerState].
 *  - [time] "14:05"
 *  - [date] "16 Nov 2026"; [monthDay] "16 Nov"; [numeric] "16/11/2026"; [shortDate] = [monthDay] this year
 *  - [dateTime], [monthDayTime], [weekdayMonthDay] ("Mon, 16 Nov"), [weekdayDateTime]
 */
object DateText {
    /** Fallback locale for anything not named below; month and weekday names come from the fixed tables. */
    val LOCALE: Locale = Locale.UK

    val MONTHS = listOf("January", "February", "March", "April", "May", "June", "July", "August",
        "September", "October", "November", "December")
    val MONTHS_SHORT = MONTHS.map { it.take(3) }
    /** Monday first ([java.time.DayOfWeek] order). */
    val WEEKDAYS = listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    val WEEKDAYS_SHORT = WEEKDAYS.map { it.take(3) }

    private fun names(list: List<String>, first: Long = 1): Map<Long, String> =
        list.mapIndexed { i, n -> (first + i) to n }.toMap()

    /** Fixed English names, whatever the JDK / ICU data ("Sep", never "Sept"). */
    private val TEXT: Map<Char, Pair<ChronoField, Map<Long, String>>> = mapOf(
        'M' to (ChronoField.MONTH_OF_YEAR to names(MONTHS_SHORT)),
        'N' to (ChronoField.MONTH_OF_YEAR to names(MONTHS)),
        'E' to (ChronoField.DAY_OF_WEEK to names(WEEKDAYS_SHORT)),
        'W' to (ChronoField.DAY_OF_WEEK to names(WEEKDAYS)),
    )

    /**
     * A fixed formatter: `MMM` / `MMMM` (short / full month), `EEE` / `EEEE` (short / full weekday) use the
     * tables; the rest is [DateTimeFormatter.ofPattern].
     */
    fun pattern(p: String): DateTimeFormatter {
        val b = DateTimeFormatterBuilder()
        val tok = Regex("MMMM|MMM|EEEE|EEE")
        var at = 0
        for (m in tok.findAll(p)) {
            if (m.range.first > at) b.appendPattern(p.substring(at, m.range.first))
            val key = when (m.value) { "MMM" -> 'M'; "MMMM" -> 'N'; "EEE" -> 'E'; else -> 'W' }
            val (field, map) = TEXT.getValue(key)
            b.appendText(field, map)
            at = m.range.last + 1
        }
        if (at < p.length) b.appendPattern(p.substring(at))
        return b.toFormatter(LOCALE)
    }

    private val TIME = pattern("HH:mm")
    private val DATE = pattern("d MMM yyyy")
    private val MONTH_DAY = pattern("d MMM")
    private val NUMERIC = pattern("dd/MM/yyyy")
    private val WEEKDAY = pattern("EEEE")
    private val WEEKDAY_SHORT = pattern("EEE")

    fun time(t: TemporalAccessor): String = TIME.format(t)

    fun date(d: TemporalAccessor): String = DATE.format(d)

    fun monthDay(d: TemporalAccessor): String = MONTH_DAY.format(d)

    fun numeric(d: TemporalAccessor): String = NUMERIC.format(d)

    /** [monthDay] this year, [date] otherwise. */
    fun shortDate(d: LocalDate, today: LocalDate = LocalDate.now()): String =
        if (d.year == today.year) monthDay(d) else date(d)

    /** "Wednesday". */
    fun weekday(d: TemporalAccessor): String = WEEKDAY.format(d)

    /** "Wed". */
    fun weekdayShort(d: TemporalAccessor): String = WEEKDAY_SHORT.format(d)

    /** "Wednesday, 11 Nov". */
    fun weekdayLongMonthDay(d: TemporalAccessor): String = weekday(d) + ", " + monthDay(d)

    /** "Wed, 11 Nov". */
    fun weekdayMonthDay(d: TemporalAccessor): String = weekdayShort(d) + ", " + monthDay(d)

    fun dateTime(t: TemporalAccessor): String = date(t) + ", " + time(t)

    fun monthDayTime(t: TemporalAccessor): String = monthDay(t) + ", " + time(t)

    fun weekdayDateTime(t: TemporalAccessor): String = weekdayShort(t) + ", " + date(t) + ", " + time(t)

    /** An instant in [zone] as [dateTime]. */
    fun dateTime(t: Instant, zone: ZoneId = ZoneId.systemDefault()): String = dateTime(t.atZone(zone))

    /** An instant in [zone] as [date]. */
    fun date(t: Instant, zone: ZoneId = ZoneId.systemDefault()): String = date(t.atZone(zone))

    /** A server timestamp ([RelTime.parse]) as [dateTime]; [fallback] when it does not parse. */
    fun isoDateTime(iso: String?, fallback: String = iso.orEmpty()): String =
        iso?.let(RelTime::parse)?.let { dateTime(it) } ?: fallback

    /** A server date or timestamp (device zone) as [date]; [fallback] when neither parses. */
    fun isoDate(iso: String?, fallback: String = iso.orEmpty()): String {
        val s = iso?.trim().orEmpty()
        if (s.length == 10) return attempt { date(LocalDate.parse(s)) }.getOrNull() ?: fallback
        return RelTime.parse(s)?.let { date(it) } ?: fallback
    }

    /** Date picker millis (UTC midnight) as a day. */
    fun pickerDay(millis: Long): LocalDate = Instant.ofEpochMilli(millis).atZone(ZoneOffset.UTC).toLocalDate()

    /** A day as date picker millis (UTC midnight). */
    fun pickerMillis(d: LocalDate): Long = d.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()

    /** Locale the date pickers run in: day/month/year typed input, Monday first, whatever the phone's locale. */
    val PICKER_LOCALE: Locale = Locale.UK

    /** Date picker texts: "16 Nov 2026" headline, "November 2026" month title. */
    @OptIn(ExperimentalMaterial3Api::class)
    val pickerFormatter: DatePickerFormatter = object : DatePickerFormatter {
        private val monthYear = pattern("MMMM yyyy")

        override fun formatMonthYear(monthMillis: Long?, locale: Locale): String? =
            monthMillis?.let { monthYear.format(pickerDay(it)) }

        override fun formatDate(dateMillis: Long?, locale: Locale, forContentDescription: Boolean): String? =
            dateMillis?.let { pickerDay(it) }?.let { if (forContentDescription) weekday(it) + ", " + date(it) else date(it) }
    }
}

/** A date picker state in [DateText.PICKER_LOCALE]; [initial] = selected day. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun rememberEuDatePickerState(initial: LocalDate?): DatePickerState =
    remember { DatePickerState(locale = DateText.PICKER_LOCALE, initialSelectedDateMillis = initial?.let(DateText::pickerMillis)) }

/** Material date picker with the app's date style (16/11/2026 input, 16 Nov 2026 headline); [plain] drops title, headline and mode toggle. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EuDatePicker(state: DatePickerState, plain: Boolean = false) {
    val base = LocalConfiguration.current
    val cfg = remember(base) { Configuration(base).apply { setLocale(DateText.PICKER_LOCALE) } }
    CompositionLocalProvider(LocalConfiguration provides cfg) {
        if (plain) DatePicker(state, dateFormatter = DateText.pickerFormatter, title = null, headline = null, showModeToggle = false)
        else DatePicker(state, dateFormatter = DateText.pickerFormatter)
    }
}
