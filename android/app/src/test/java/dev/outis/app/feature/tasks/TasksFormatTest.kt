package dev.outis.app.feature.tasks

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneId

class TasksFormatTest {
    private val zone = ZoneId.of("Europe/Berlin")
    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.content

    private fun task(
        day: String? = null, start: String? = null, due: String? = null, allDay: Boolean = false,
        startDay: String? = null, repeat: String? = null, status: String = "open",
    ) = TodoItem(id = "t", title = "T", day = day, start = start, due = due, allDay = allDay, startDay = startDay, repeat = repeat, status = status)

    @Test fun dueOnKeepsTimeOrSpan() {
        val d = LocalDate.of(2026, 10, 25)
        val timed = TasksFormat.dueOn(task(day = "2026-10-21", due = "2026-10-21T07:30:00+00:00"), d, zone)
        assertEquals("2026-10-25 09:30", timed.s("due")); assertEquals("false", timed.s("all_day"))
        val plain = TasksFormat.dueOn(task(day = "2026-10-21", due = "2026-10-20T22:00:00+00:00", allDay = true), d, zone)
        assertEquals("2026-10-25", plain.s("due")); assertEquals("true", plain.s("all_day"))
        val span = TasksFormat.dueOn(task(day = "2026-10-21", start = "2026-10-21T13:00:00+00:00", due = "2026-10-21T14:00:00+00:00"), d, zone)
        assertEquals("2026-10-25 15:00", span.s("start")); assertNull(span.s("due"))
    }
}
