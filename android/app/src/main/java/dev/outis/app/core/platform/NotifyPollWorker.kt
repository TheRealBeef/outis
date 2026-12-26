package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dev.outis.app.AppContainer
import dev.outis.app.OutisApp
import dev.outis.app.core.data.cache.CacheKeys
import dev.outis.app.core.network.OutisJson
import dev.outis.app.feature.widgets.WidgetSync
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put
import java.util.concurrent.TimeUnit

/** Per-source Needs-you counts from `GET /api/needs-you` (`{total, sources:[{key,label,count}]}`, src/notify/needs_you.py:78-94). */
data class NeedsYouCounts(val total: Int, val bySource: Map<String, Int>, val labels: Map<String, String>) {
    /** Lines for sources whose count rose since [old] ("Approvals: 2"). Empty when nothing rose. */
    fun risesSince(old: Map<String, Int>): List<String> =
        bySource.filter { (k, v) -> v > (old[k] ?: 0) }.map { (k, v) -> "${labels[k] ?: k}: $v" }

    fun countsJson(): String = buildJsonObject { bySource.forEach { (k, v) -> put(k, v) } }.toString()

    companion object {
        fun parse(el: JsonElement): NeedsYouCounts {
            val o = el as? JsonObject ?: return NeedsYouCounts(0, emptyMap(), emptyMap())
            val counts = LinkedHashMap<String, Int>()
            val labels = HashMap<String, String>()
            (o["sources"] as? JsonArray)?.forEach { s ->
                val so = s as? JsonObject ?: return@forEach
                val key = (so["key"] as? JsonPrimitive)?.contentOrNull ?: return@forEach
                counts[key] = (so["count"] as? JsonPrimitive)?.intOrNull ?: 0
                (so["label"] as? JsonPrimitive)?.contentOrNull?.let { labels[key] = it }
            }
            val total = (o["total"] as? JsonPrimitive)?.intOrNull ?: counts.values.sum()
            return NeedsYouCounts(total, counts, labels)
        }

        fun parseCounts(json: String?): Map<String, Int> {
            val o = json?.let { attempt { OutisJson.parseToJsonElement(it) }.getOrNull() } as? JsonObject ?: return emptyMap()
            return o.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.intOrNull?.let { k to it } }.toMap()
        }
    }
}

/**
 * Background sync every 15 minutes (WorkManager's minimum) and on demand:
 * - watchdog of the events connection (core/platform/events): liveness check, restart when Android allows;
 * - notifications: the server feed when `notifications_feed` is on and the stream is not live (same dedupe as
 *   the stream), else Needs-you counts rising;
 * - caches the chat list and Needs-you for instant open, refreshes widgets and recent-chat shortcuts;
 * - replays the outbox.
 */
class NotifyPollWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val container = (applicationContext as? OutisApp)?.container ?: return Result.failure()
        if (!container.store.current().isSignedIn) return Result.success()
        return try {
            val features = ServerFeatures.refresh(container)
            dev.outis.app.core.platform.events.LiveEvents.wake()
            dev.outis.app.core.platform.events.EventsController.ensure(applicationContext, container)
            val live = dev.outis.app.core.platform.events.LiveEvents.serviceRunning && dev.outis.app.core.platform.events.LiveEvents.streamUp
            // With a live stream the feed has nothing new; otherwise catch up (deduped against the stream).
            if (ServerFeatures.NOTIFICATIONS_FEED in features) { if (!live) pollFeed(container, features) } else pollNeedsYou(container)
            val lastChats = container.shellPrefs.getString(KEY_CHATS_AT)?.toLongOrNull() ?: 0L
            val nowMs = System.currentTimeMillis()
            val fromShell = inputData.getBoolean(KEY_FROM_SHELL, false)
            if (!fromShell && dev.outis.app.core.platform.events.PollPolicy.due(live, nowMs - lastChats, 0, CHATS_LIVE_MS)) {
                attempt { refreshChats(container) }.onSuccess { container.shellPrefs.putString(KEY_CHATS_AT, nowMs.toString()) }
            }
            attempt { WidgetSync.refresh(applicationContext, container) }
            dev.outis.app.core.data.cache.OutboxWorker.kick(applicationContext)
            Result.success()
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.retry()
        }
    }

    private suspend fun pollFeed(c: AppContainer, features: Set<String>) {
        val last = c.shellPrefs.getString(FeedApi.KEY_FEED_LAST)
        val page = FeedApi(c.api).feed(last, limit = if (last == null) 0 else 50)
        if (last != null) {
            page.items.forEach { item ->
                dev.outis.app.core.platform.events.EventDispatcher.handle(applicationContext, c,
                    dev.outis.app.core.platform.events.AppEvents.fromFeed(item), features)
            }
        }
        (page.lastId ?: page.items.lastOrNull()?.id)?.let { c.shellPrefs.putString(FeedApi.KEY_FEED_LAST, it) }
    }

    private suspend fun pollNeedsYou(c: AppContainer) {
        val body = c.api.needsYouBody()
        c.cache.put(CacheKeys.NEEDS_YOU, CacheKeys.ALL, body)
        val counts = NeedsYouCounts.parse(OutisJson.parseToJsonElement(body))
        val oldRaw = c.shellPrefs.getString(KEY_NEEDS_YOU_COUNTS)
        if (oldRaw != null) {
            val rises = counts.risesSince(NeedsYouCounts.parseCounts(oldRaw))
            if (rises.isNotEmpty()) Notifier.showNeedsYou(applicationContext, counts.total, rises)
        }
        c.shellPrefs.putString(KEY_NEEDS_YOU_COUNTS, counts.countsJson())
    }

    private suspend fun refreshChats(c: AppContainer) {
        val body = c.api.get("/api/sessions").bodyAsText()
        c.cache.put(CacheKeys.CHATS, CacheKeys.LIST, body)
        AppShortcuts.updateRecentChats(applicationContext, AppShortcuts.parseRecent(body))
    }

    companion object {
        private const val PERIODIC = "outis-poll"
        private const val ONCE = "outis-poll-now"
        const val KEY_NEEDS_YOU_COUNTS = "needs_you_last_counts"
        private const val KEY_CHATS_AT = "poll_chats_at"
        private const val CHATS_LIVE_MS = 60 * 60_000L

        private val net = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun schedule(context: Context) {
            val req = PeriodicWorkRequestBuilder<NotifyPollWorker>(15, TimeUnit.MINUTES).setConstraints(net).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.KEEP, req)
        }

        private val ranThisProcess = java.util.concurrent.atomic.AtomicBoolean(false)

        /** [runOnce] at most once per process (MainShell recomposes on rotation / activity recreation). */
        fun runOncePerProcess(context: Context) {
            if (ranThisProcess.compareAndSet(false, true)) runOnce(context, fromShell = true)
        }

        private const val KEY_FROM_SHELL = "from_shell"

        fun runOnce(context: Context, fromShell: Boolean = false) {
            val req = OneTimeWorkRequestBuilder<NotifyPollWorker>().setConstraints(net)
                .setInputData(androidx.work.workDataOf(KEY_FROM_SHELL to fromShell)).build()
            WorkManager.getInstance(context).enqueueUniqueWork(ONCE, ExistingWorkPolicy.REPLACE, req)
        }

        fun cancel(context: Context) = WorkManager.getInstance(context).cancelUniqueWork(PERIODIC)
    }
}
