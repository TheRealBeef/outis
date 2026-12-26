package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.AppSpec
import dev.outis.app.core.network.AppSpecs
import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/**
 * One notification: a `GET /api/notifications/feed` item (src/notify/feed.py) or the
 * `notification` event of `/api/events/stream`: `{id, source, kind?, title, body, chat_id?, item_id?, url?, created_at, quiet?}`.
 * `kind` / `action` (`approval` / `ask_user` / `plan` / `card`) picks the channel for
 * `waiting_for_you`; an approval with `chat_id` + `item_id` becomes an [dev.outis.app.core.platform.events.AppEvent.Approval].
 */
data class FeedItem(
    val id: String?,
    val source: String,
    val title: String,
    val body: String,
    val chatId: String?,
    val itemId: String?,
    val url: String?,
    val kind: String?,
    /** `quiet: true`: made while the owner had a focused desktop window: listed, never notified. */
    val quiet: Boolean = false,
    /** `summary`: the short text a notification shows. */
    val summary: String? = null,
    /** `read`: seen elsewhere, or settled (a lead question answered; server notifications.settle): never notified. */
    val read: Boolean = false,
    /** Messages with pictures: the first picture's URL (`data.attachments[0].url`), shown big. */
    val picture: String? = null,
    /** `attention` (src/notify/attention.py): `action` (Needs you), `info` (read-only) or `routine` (listed,
     * never notified, never counted). */
    val attention: String? = null,
    /** `alert`: a failure Needs you lists (source `alerts`) until it is read. */
    val alert: Boolean = false,
) {
    /** A routine success: in the lists, never in the shade. */
    val routine: Boolean get() = attention == ROUTINE

    /** What the shade shows: the server's summary, else the same reading of [body]; the tap opens the full text. */
    val shortText: String get() = summary?.takeIf { it.isNotBlank() } ?: dev.outis.app.core.platform.events.NotifyText.summary(body)

    /** "Allow this time / Deny" can be answered from the notification: a held tool call in a chat. */
    val isChatApproval: Boolean
        get() = !chatId.isNullOrBlank() && !itemId.isNullOrBlank() &&
            (kind == "approval" || kind == "tool_approval")

    /** Stable Android notification id, so the stream and the feed copy of the same item replace each other. */
    val notificationId: Int
        get() = (id ?: "$source|$chatId|$itemId|$title").hashCode()

    /** Notifications of one chat are grouped; others group per source. */
    val group: String get() = if (!chatId.isNullOrBlank()) "chat:$chatId" else "source:$source"

    val channel: NotifyChannel get() = NotifyChannel.forSource(source, kind)

    /** Where a tap goes: the payload's own link, else the chat, else the item's window, else Today. */
    fun link(knownFeatures: Set<String>, serverHosts: Set<String> = emptySet()): DeepLink {
        url?.let { DeepLinks.parse(it, knownFeatures, serverHosts) }?.let { return it }
        if (!chatId.isNullOrBlank()) return DeepLink.Chat(chatId)
        val feature = when (channel) {
            NotifyChannel.REMINDERS -> "tasks"
            NotifyChannel.EMAIL -> "email"
            NotifyChannel.AUTOMATIONS -> "automations"
            else -> when (source) {
                "research_done" -> "research"
                "trust_review" -> "trust"
                "vault" -> "vault"
                else -> null
            }
        }
        if (feature != null && feature in knownFeatures) return DeepLink.Feature(feature, itemId)
        return DeepLink.Feature("today")
    }

    companion object {
        const val ROUTINE = "routine"

        fun parse(json: String): FeedItem? {
            val el = attempt { OutisJson.parseToJsonElement(json) }.getOrNull() as? JsonObject ?: return null
            return from(el)
        }

        fun from(o: JsonObject): FeedItem? {
            val obj = (o["data"] as? JsonObject)?.takeIf { o["title"] == null } ?: o
            val title = obj.s("title")
            val body = obj.s("body") ?: obj.s("message")
            if (title.isNullOrBlank() && body.isNullOrBlank()) return null
            return FeedItem(
                id = obj.s("id"),
                source = obj.s("source")?.lowercase() ?: "other",
                title = title?.takeIf { it.isNotBlank() } ?: "Outis",
                body = body.orEmpty(),
                chatId = obj.s("chat_id") ?: obj.s("session_id"),
                itemId = obj.s("item_id") ?: obj.s("approval_id"),
                url = obj.s("url"),
                kind = (obj.s("kind") ?: obj.s("action"))?.lowercase(),
                quiet = obj.flag("quiet") || o.flag("quiet"),
                summary = obj.s("summary"),
                read = obj.flag("read"),
                picture = pictureOf(o) ?: pictureOf(obj),
                attention = (obj.s("attention") ?: o.s("attention"))?.lowercase(),
                alert = obj.flag("alert"),
            )
        }

        /** `data.attachments[0].url` (or `attachments` at the top). */
        private fun pictureOf(o: JsonObject): String? {
            val pics = ((o["data"] as? JsonObject)?.get("attachments") ?: o["attachments"]) as? kotlinx.serialization.json.JsonArray
            return (pics?.firstOrNull() as? JsonObject)?.s("url")
        }

        private fun JsonObject.s(key: String): String? = (this[key] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotEmpty() }
        private fun JsonObject.flag(key: String): Boolean = (this[key] as? JsonPrimitive)?.contentOrNull == "true"
    }
}

/** `GET /api/notifications/feed?after=&limit=` → `{items, last_id}`. */
data class FeedPage(val items: List<FeedItem>, val lastId: String?) {
    companion object {
        fun parse(el: JsonElement): FeedPage {
            val o = el as? JsonObject ?: return FeedPage(emptyList(), null)
            val items = (o["items"] as? kotlinx.serialization.json.JsonArray)
                ?.mapNotNull { (it as? JsonObject)?.let(FeedItem::from) }.orEmpty()
            val last = (o["last_id"] as? JsonPrimitive)?.contentOrNull
            return FeedPage(items, last)
        }
    }
}

/**
 * One Android notification channel per kind of source (users mute them separately). Ids, labels and
 * importance as the server's `APP_NOTIFY_CHANNELS` (GET /api/app/spec); [AppSpec.FALLBACK] mirrors them.
 */
enum class NotifyChannel(val id: String, val label: String, val description: String, val important: Boolean) {
    SECURITY("security", "Security", "Keys use, system status and Trust triage flags", true),
    TURNS("turns", "Chat turns", "A chat turn finished while the app was closed", false),
    APPROVALS("approvals", "Approvals", "A tool call waits for your OK", true),
    QUESTIONS("questions", "Questions", "The agent asked you something", true),
    PLAN_CHANGES("plan_changes", "Plan changes", "A plan change waits for you", false),
    HELPERS("helpers", "Helpers and continuations", "Helpers, goals and project leads: finished, failed or stopped", false),
    AUTOMATIONS("automations", "Automations", "Automation results and failures", false),
    EMAIL("email", "Email", "New and urgent email", true),
    REMINDERS("reminders", "Task reminders", "Reminders for your tasks", true),
    MESSAGES("messages", "Messages", "Messages Outis sends you", true),
    OTHER("other", "Other", "Research finished, reviews and other notices", false),
    ;

    companion object {
        fun byId(id: String?): NotifyChannel? = entries.firstOrNull { it.id == id }

        /** Server `NOTIFY_SOURCES` key -> channel by the spec's table; `waiting_for_you` by [kind]; older names kept. */
        fun forSource(source: String, kind: String? = null, spec: AppSpec = AppSpecs.current): NotifyChannel {
            val key = source.lowercase()
            if (key == "waiting_for_you") return when (kind) {
                "question", "ask_user" -> QUESTIONS
                "plan", "plan_change" -> PLAN_CHANGES
                else -> APPROVALS
            }
            byId(spec.sourceChannels[key])?.let { return it }
            return when (key) {
                "turns" -> TURNS
                "approval" -> APPROVALS
                "questions", "question", "ask_user" -> QUESTIONS
                "helpers", "helper", "wakeup", "wakeups" -> HELPERS
                "automations", "automation", "morning_brief" -> AUTOMATIONS
                "email" -> EMAIL
                else -> OTHER
            }
        }
    }
}
