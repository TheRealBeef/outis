package dev.outis.app.core.platform.events

import dev.outis.app.core.network.decode
import android.content.Context
import dev.outis.app.AppContainer
import dev.outis.app.core.platform.FeedApi
import dev.outis.app.core.platform.FeedCursor
import dev.outis.app.core.platform.ServerFeatures
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * The one path from an event (stream, poll or reconnect replay) to a notification: dedupe by feed id
 * ([SeenIds] in ShellPrefs), advance the shared feed cursor, then [NotifyRules.delivery]: nothing for what the user
 * sees already (the chat on screen while the app is open), the shell's snackbar with Open for approvals, questions
 * and plan changes while the app is open on another screen, else a notification; also nothing for any
 * `quiet` event (the owner is at a focused desktop window; it is still marked seen, so a replay never notifies
 * it), notify, and publish live state.
 */
object EventDispatcher {
    const val KEY_MODE = "events_mode"
    private const val KEY_SEEN = "events_seen_ids"
    private val lock = Mutex()

    fun modeFlow(c: AppContainer) = c.shellPrefs.stringFlow(KEY_MODE).map { ConnectionMode.from(it) }
    suspend fun mode(c: AppContainer): ConnectionMode = modeFlow(c).first()
    suspend fun setMode(c: AppContainer, m: ConnectionMode) = c.shellPrefs.putString(KEY_MODE, m.key)

    /** Marks [id] seen; false when it was seen before. */
    suspend fun firstSighting(c: AppContainer, id: String): Boolean = lock.withLock {
        val seen = SeenIds.decode(c.shellPrefs.getString(KEY_SEEN))
        val fresh = seen.add(id)
        c.shellPrefs.putString(KEY_SEEN, seen.encode())
        fresh
    }

    suspend fun advanceCursor(c: AppContainer, id: String?) {
        if (id.isNullOrBlank()) return
        lock.withLock {
            val last = c.shellPrefs.getString(FeedApi.KEY_FEED_LAST)
            if (FeedCursor.isAfter(id, last)) c.shellPrefs.putString(FeedApi.KEY_FEED_LAST, id)
        }
    }

    suspend fun cursor(c: AppContainer): String? = c.shellPrefs.getString(FeedApi.KEY_FEED_LAST)

    /** Handle one event. [features] decide the notification's actions (reply / decide fallbacks). */
    suspend fun handle(context: Context, c: AppContainer, event: AppEvent, features: Set<String>) {
        LiveEvents.publish(event)
        if (event is AppEvent.Settled) { settle(context, c, event.ids); return }
        if (!NotifyRules.notifies(event)) return
        val id = event.feedId
        if (id != null) {
            advanceCursor(c, id)
            if (!firstSighting(c, id)) return
        }
        if (event is AppEvent.Notification && event.item.read) return
        val alertHost = dev.outis.app.feature.shell.ShellToasts.flow.subscriptionCount.value > 0
        when (NotifyRules.delivery(event, VisibleChat.id.value, AppForeground.on.value, alertHost)) {
            Delivery.SEEN -> Unit
            Delivery.IN_APP -> {
                val link = inAppLink(c, event)
                InAppPending.add(InAppPending.Item(event, features, link, System.currentTimeMillis()))
                dev.outis.app.feature.shell.ShellToasts.show(NotifyRules.alertText(event), link)
            }
            Delivery.NOTIFY -> {
                val pic = (event as? AppEvent.Notification)?.item?.picture?.let { NotifyPicture.load(context, c, it) }
                EventNotifier.show(context, c, event, EventCapabilities(features), pic)
            }
        }
    }

    /**
     * The app went to the background: in-app alerts still on screen (or queued) were not seen, so they become
     * notifications ("if we wouldn't see it, notify"). Opened ones were dropped by [InAppPending.opened].
     */
    suspend fun flushUnseenAlerts(context: Context, c: AppContainer) {
        for (it in InAppPending.takeRecent(System.currentTimeMillis())) {
            EventNotifier.show(context, c, it.event, EventCapabilities(it.features))
        }
    }

    /** Settled entries: marked seen (a replay never notifies them) and their shade notification removed. */
    private suspend fun settle(context: Context, c: AppContainer, ids: List<String>) {
        for (id in ids) {
            firstSighting(c, id)
            androidx.core.app.NotificationManagerCompat.from(context).cancel(id.hashCode())
        }
    }

    /** Where the in-app alert's Open goes: the chat, else the item's own link, else Today. */
    private fun inAppLink(c: AppContainer, e: AppEvent): dev.outis.app.core.platform.DeepLink = when (e) {
        is AppEvent.Notification -> e.item.link(c.featureKeys())
        else -> e.chat?.let { dev.outis.app.core.platform.DeepLink.Chat(it) } ?: dev.outis.app.core.platform.DeepLink.Feature("today")
    }

    /** Ids seen so far (Settings diagnostics). */
    suspend fun seenCount(c: AppContainer): Int = SeenIds.decode(c.shellPrefs.getString(KEY_SEEN)).size

    fun capabilities(features: Set<String>) = EventCapabilities(features)

    /** True when the server offers the stream. */
    fun streamOffered(features: Set<String>) = ServerFeatures.EVENTS_STREAM in features
}

/** In-app alerts shown recently, for [EventDispatcher.flushUnseenAlerts]. */
object InAppPending {
    /** The shell's alert stays 10 s (SnackbarDuration.Long); a little slack for a queued one. */
    const val WINDOW_MS = 15_000L

    data class Item(val event: AppEvent, val features: Set<String>, val link: dev.outis.app.core.platform.DeepLink, val at: Long)

    private val items = mutableListOf<Item>()

    @Synchronized fun add(item: Item) {
        items += item
    }

    /** The user tapped Open on the alert for [link]: it was seen. */
    @Synchronized fun opened(link: dev.outis.app.core.platform.DeepLink) {
        items.removeAll { it.link == link }
    }

    /** Alerts younger than [WINDOW_MS] at [now]; clears the list. */
    @Synchronized fun takeRecent(now: Long): List<Item> {
        val out = items.filter { now - it.at <= WINDOW_MS }
        items.clear()
        return out
    }
}
