package dev.outis.app.core.platform

import dev.outis.app.core.network.jsonElement
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText

/** Server feature flags from `/api/version` `features` (§2.2). */
object ServerFeatures {
    const val NOTIFICATIONS_FEED = "notifications_feed"
    const val SHARE_API = "share_api"
    /** `GET /api/events/stream`: the app's own live connection (notifications, messages, approvals, sessions). */
    const val EVENTS_STREAM = "events_stream"
    /** The phone app is a notification channel on the server (Settings > Notifications); `feed/read`. */
    const val APP_CHANNEL = "app_channel"
    /** `POST /api/approvals/{approval_id}/decide`. */
    const val APPROVAL_DECIDE = "approval_decide"
    /** `POST /api/chat/{chat_id}/reply`: a detached server-run turn. */
    const val CHAT_REPLY = "chat_reply"

    /**
     * Re-read the features through the one cached reader ([dev.outis.app.core.network.OutisApi.serverFeatures])
     * and store them in ShellPrefs for the next cold start; the stored copy when the server is unreachable.
     */
    suspend fun refresh(container: AppContainer): Set<String> =
        container.api.serverFeaturesOrNull(refresh = true)?.also { container.shellPrefs.setServerFeatures(it) }
            ?: container.shellPrefs.featuresNow()
}

/**
 * `GET /api/notifications/feed?after=<id>&limit=` -> `{items, last_id}` (src/notify/routes/notifications.py,
 * src/notify/feed.py). Used when `/api/version` features lists `notifications_feed`.
 */
class FeedApi(private val api: OutisApi) {
    suspend fun feed(after: String?, limit: Int = 50): FeedPage =
        FeedPage.parse(api.get("/api/notifications/feed", mapOf("after" to after, "limit" to limit)).jsonElement())

    companion object {
        /** ShellPrefs key of the feed cursor, shared by the events stream (`after=`) and the 15-minute poll. */
        const val KEY_FEED_LAST = "notify_feed_last_id"
    }
}

/** Feed ids are opaque strings; numeric ones compare as numbers. */
object FeedCursor {
    fun isAfter(id: String, last: String?): Boolean {
        if (last.isNullOrBlank()) return true
        val a = id.toLongOrNull()
        val b = last.toLongOrNull()
        return if (a != null && b != null) a > b else id != last
    }

    /** The later of two cursors (null-safe). */
    fun max(a: String?, b: String?): String? = when {
        a.isNullOrBlank() -> b
        b.isNullOrBlank() -> a
        isAfter(a, b) -> a
        else -> b
    }
}
