package dev.outis.app.feature.widgets

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import android.content.Context
import androidx.glance.appwidget.updateAll
import dev.outis.app.AppContainer
import dev.outis.app.core.data.cache.CacheKeys
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.platform.NeedsYouCounts
import io.ktor.client.statement.bodyAsText
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId

/** Fetches the widgets' data into the cache and redraws them (from the background poll and on open). */
object WidgetSync {
    suspend fun refresh(context: Context, c: AppContainer) {
        val old = TodayDigest.decode(c.cache.get(CacheKeys.WIDGETS, "today"))
        val tasks = attempt {
            TodayDigest.parseTasks(c.api.get("/api/todos/items", mapOf("view" to "today")).jsonElement())
        }.getOrNull()
        val zone = ZoneId.systemDefault()
        val now = OffsetDateTime.now(zone)
        val today = LocalDate.now(zone)
        val events = attempt {
            val body = c.api.get("/api/calendar/events", mapOf(
                "start" to today.atStartOfDay(zone).toOffsetDateTime().toString(),
                "end" to today.plusDays(2).atStartOfDay(zone).toOffsetDateTime().toString(),
            )).jsonElement()
            TodayDigest.parseEvents(body, now.toString())
        }.getOrNull()
        val needs = attempt {
            val body = c.api.needsYouBody()
            c.cache.put(CacheKeys.NEEDS_YOU, CacheKeys.ALL, body)
            NeedsYouCounts.parse(OutisJson.parseToJsonElement(body)).total
        }.getOrNull()
        val digest = TodayDigest(
            tasks = tasks ?: old?.tasks.orEmpty(),
            events = events ?: old?.events.orEmpty(),
            needsYou = needs ?: old?.needsYou ?: 0,
            updatedAt = System.currentTimeMillis(),
        )
        c.cache.put(CacheKeys.WIDGETS, "today", digest.encode())
        attempt { TodayWidget().updateAll(context) }
        attempt { NeedsYouWidget().updateAll(context) }
        TaskWidgetData.updateAll(context)
    }
}
