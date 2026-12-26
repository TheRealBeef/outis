package dev.outis.app.feature.widgets

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/** What the Today and Needs-you widgets show; cached as ("widgets", "today"). */
@Serializable
data class TodayDigest(
    val tasks: List<Line> = emptyList(),
    val events: List<Line> = emptyList(),
    val needsYou: Int = 0,
    val updatedAt: Long = 0,
) {
    @Serializable
    data class Line(val id: String, val title: String, val time: String? = null)

    fun encode(): String = OutisJson.encodeToString(serializer(), this)

    companion object {
        fun decode(json: String?): TodayDigest? = json?.let { attempt { OutisJson.decodeFromString(serializer(), it) }.getOrNull() }

        /**
         * Open tasks from `GET /api/todos/items?view=today` (`{view, items:[{id,title,due,day,all_day,status}]}`,
         * src/tasks/routes/tasks.py:198-212, src/tasks/store.py:92-122).
         */
        fun parseTasks(el: JsonElement, max: Int = 6, zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): List<Line> {
            val items = (el as? JsonObject)?.get("items") as? JsonArray ?: return emptyList()
            return items.mapNotNull { it as? JsonObject }
                .filter { (it["status"] as? JsonPrimitive)?.contentOrNull.let { s -> s == null || s == "open" } }
                .mapNotNull { o ->
                    val id = o.str("id") ?: return@mapNotNull null
                    val allDay = (o["all_day"] as? JsonPrimitive)?.booleanOrNull == true
                    Line(id, o.str("title") ?: "Untitled", if (allDay) null else timeOf(o.str("due"), naiveUtc = true, zone = zone))
                }.take(max)
        }

        /**
         * Events from `GET /api/calendar/events?start=&end=` (`{events:[{uid,summary,dtstart,all_day}]}`,
         * src/tasks/routes/calendar.py:992-1056, 485-500), soonest first, from [nowIso] on.
         */
        fun parseEvents(el: JsonElement, nowIso: String, max: Int = 4): List<Line> {
            val events = (el as? JsonObject)?.get("events") as? JsonArray ?: return emptyList()
            return events.mapNotNull { it as? JsonObject }
                .filter { o -> isUpcoming(o.str("dtend") ?: o.str("dtstart"), nowIso) }
                .sortedBy { it.str("dtstart") ?: "" }
                .mapNotNull { o ->
                    val id = o.str("uid") ?: return@mapNotNull null
                    val allDay = (o["all_day"] as? JsonPrimitive)?.booleanOrNull == true
                    Line(id, o.str("summary")?.takeIf { it.isNotBlank() } ?: "Event", if (allDay) "All day" else timeOf(o.str("dtstart")))
                }.take(max)
        }

        /** Ends now or later (all-day events: today or later). Unparseable times are kept. */
        fun isUpcoming(endIso: String?, nowIso: String): Boolean {
            if (endIso.isNullOrBlank()) return true
            val now = instantOf(nowIso) ?: return true
            if (endIso.length == 10) {
                val day = attempt { java.time.LocalDate.parse(endIso) }.getOrNull() ?: return true
                return !day.isBefore(now.atZone(java.time.ZoneId.systemDefault()).toLocalDate())
            }
            val end = instantOf(endIso) ?: return true
            return !end.isBefore(now)
        }

        /** Naive = UTC for server stamps ([naiveUtc], tasks), else the wall clock (floating calendar events). */
        private fun instantOf(iso: String, naiveUtc: Boolean = false, zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): java.time.Instant? =
            attempt { java.time.OffsetDateTime.parse(iso).toInstant() }.getOrNull()
                ?: attempt { java.time.Instant.parse(iso) }.getOrNull()
                ?: attempt { java.time.LocalDateTime.parse(iso).atZone(if (naiveUtc) java.time.ZoneOffset.UTC else zone).toInstant() }.getOrNull()

        /** "14:30" (24 h, [zone]) from an ISO date-time; null for a bare date. */
        fun timeOf(iso: String?, naiveUtc: Boolean = false, zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): String? {
            if (iso == null || iso.length < 16 || iso[10] != 'T') return null
            return attempt {
                instantOf(iso, naiveUtc, zone)?.let { dev.outis.app.core.ui.DateText.time(it.atZone(zone)) } ?: iso.substring(11, 16)
            }.getOrNull()
        }

        private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull
    }
}
