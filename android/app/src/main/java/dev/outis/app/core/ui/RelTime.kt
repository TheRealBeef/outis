package dev.outis.app.core.ui

import java.time.Duration
import java.time.Instant
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/**
 * Relative time, one wording app-wide: "just now", "5 min ago", "3 h ago", "yesterday", "2 days ago";
 * future "in 5 min", "in 3 h", "in 2 days"; a week or more away, the date ([DateText.monthDay] this year, else [DateText.date]).
 */
object RelTime {
    /**
     * Server times, one reader app-wide: `...Z`, with an offset (`+02:00`, `+0200`), naive (read as UTC, as the
     * server stores it), a space instead of `T`, or the old `+00:00Z`. Null when blank, date-only or unreadable.
     */
    fun parse(iso: String?): Instant? {
        var s = iso?.trim()?.takeIf { it.length > 10 } ?: return null
        if (s[10] == ' ') s = s.substring(0, 10) + "T" + s.substring(11)
        if (s[10] != 'T') return null
        s = s.replace(OFFSET_Z, "$1:$2").replace(COMPACT_OFFSET, "$1:$2")
        return attempt { OffsetDateTime.parse(s).toInstant() }.getOrNull()
            ?: attempt { Instant.parse(s) }.getOrNull()
            ?: attempt { LocalDateTime.parse(s.removeSuffix("Z")).toInstant(ZoneOffset.UTC) }.getOrNull()
    }

    /** [parse] as epoch millis. */
    fun millis(iso: String?): Long? = parse(iso)?.toEpochMilli()

    private val OFFSET_Z = Regex("([+-]\\d{2}):?(\\d{2})Z$")
    private val COMPACT_OFFSET = Regex("(T.*[+-]\\d{2})(\\d{2})$")

    /** [iso] against [now]; "" when [iso] is blank or unreadable. */
    fun of(iso: String?, now: Instant = Instant.now(), zone: ZoneId = ZoneId.systemDefault()): String =
        parse(iso)?.let { of(it, now, zone) }.orEmpty()

    fun ofMillis(ms: Long, now: Long = System.currentTimeMillis(), zone: ZoneId = ZoneId.systemDefault()): String =
        of(Instant.ofEpochMilli(ms), Instant.ofEpochMilli(now), zone)

    fun of(t: Instant, now: Instant = Instant.now(), zone: ZoneId = ZoneId.systemDefault()): String {
        val d = Duration.between(now, t)
        val future = d.seconds > 0
        val secs = kotlin.math.abs(d.seconds)
        val amount = when {
            secs < 60 -> return if (future) "in under a minute" else "just now"
            secs < 3600 -> "${secs / 60} min"
            secs < 86_400 -> "${secs / 3600} h"
            secs < 7 * 86_400 -> (secs / 86_400).let { if (it == 1L && !future) return "yesterday" else "$it day${if (it == 1L) "" else "s"}" }
            else -> {
                val day = t.atZone(zone)
                return if (day.year == now.atZone(zone).year) DateText.monthDay(day) else DateText.date(day)
            }
        }
        return if (future) "in $amount" else "$amount ago"
    }
}
