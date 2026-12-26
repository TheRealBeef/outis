package dev.outis.app.core.platform.events

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.SseMessage
import dev.outis.app.core.platform.FeedItem
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.longOrNull

/** Events of `GET /api/events/stream`. The type is the SSE `event:` name, or `type` in the JSON data when the
 * event name is the default "message". [feedId] is the SSE `id:` (= the notification feed id) or the data's
 * `id`; it is the dedupe key and the resume cursor. */
sealed interface AppEvent {
    val feedId: String?

    /** `quiet: true`: the owner sat at a focused desktop window when it was made. Lists and live state update; no
     * shade notification, now or on a later replay (NotifyRules.delivery). */
    val quiet: Boolean get() = false

    /** `notification {id, source, kind, title, body, chat_id?, item_id?, url?, created_at}`. */
    data class Notification(val item: FeedItem) : AppEvent {
        override val feedId: String? get() = item.id
        /** A routine row (server `attention`) is never notified either. */
        override val quiet: Boolean get() = item.quiet || item.routine
    }

    /** `message {id, chat_id, message_id, title, preview, source}`: an agent-initiated message in a chat. */
    data class Message(
        override val feedId: String?,
        val chatId: String,
        val messageId: String?,
        val title: String,
        val preview: String,
        val source: String,
        override val quiet: Boolean = false,
    ) : AppEvent

    /** `approval {id, chat_id, approval_id, title, summary, effects:[...], expires_at?}`. */
    data class Approval(
        override val feedId: String?,
        val chatId: String?,
        val approvalId: String,
        val title: String,
        val summary: String,
        val effects: List<String>,
        val expiresAt: String?,
        /** True when built from a feed item (older servers): answered through `/api/chat_stream`. */
        val fromFeed: Boolean = false,
        override val quiet: Boolean = false,
    ) : AppEvent

    /** `ask_user {id, chat_id, question, options?:[...], question_id?}`; [questionId] = the card an answer settles. */
    data class AskUser(
        override val feedId: String?,
        val chatId: String,
        val question: String,
        val options: List<String>,
        val title: String? = null,
        override val quiet: Boolean = false,
        val questionId: String? = null,
    ) : AppEvent

    /**
     * `session {chat_id, running, waiting, state, reason, label}`: live chat-list state (no feed id). [state] /
     * [reason] / [label] are the chat turn's status record words (null [state] from an older server).
     */
    data class Session(
        val chatId: String,
        val running: Boolean,
        val waiting: Boolean,
        val state: String? = null,
        val reason: String = "",
        val label: String = "",
    ) : AppEvent {
        override val feedId: String? get() = null
    }

    /** `project {project_id, what}`: something in that project changed (lead, worker, plan, turn, files, page); no content. */
    data class Project(val projectId: String, val what: String) : AppEvent {
        override val feedId: String? get() = null
    }

    /** `live {area, ids, what}`: something in [area] (wiki, notes, tasks, ...) changed; [ids] = what changed
     * (wiki: page ids and vault paths), null = the whole area; [what] = tables written, null = unknown (older
     * server). No content; open screens reload (LiveRefresh). */
    data class Live(val area: String, val ids: List<String>?, val what: Set<String>? = null) : AppEvent {
        override val feedId: String? get() = null
    }

    /** `ping {t}`: rare; the stream's keepalive is the server's 300 s comment heartbeat (no short pings). */
    data class Ping(val t: Long?) : AppEvent {
        override val feedId: String? get() = null
    }

    /** `settled {ref, ids}`: what these feed entries asked is done (a question answered): drop their notifications. */
    data class Settled(val ids: List<String>) : AppEvent {
        override val feedId: String? get() = null
    }

    data class Unknown(val type: String, override val feedId: String?) : AppEvent

    /** The chat this event belongs to, when any. */
    val chat: String?
        get() = when (this) {
            is Notification -> item.chatId
            is Message -> chatId
            is Approval -> chatId
            is AskUser -> chatId
            is Session -> chatId
            else -> null
        }
}

object AppEvents {
    /** One SSE message -> event; null for an unparseable body. */
    fun parse(msg: SseMessage): AppEvent? {
        val data = attempt { OutisJson.parseToJsonElement(msg.data) }.getOrNull() as? JsonObject
        // A named event wins; the default name "message" defers to a `type` in the data, else it is a `message`.
        val type = msg.event.takeIf { it.isNotBlank() && it != "message" } ?: data?.s("type") ?: "message"
        if (data == null) return null
        return from(type, data, msg.id)
    }

    fun from(type: String, o: JsonObject, sseId: String? = null): AppEvent? {
        val id = sseId?.takeIf { it.isNotBlank() } ?: o.s("id")
        return when (type.lowercase()) {
            "notification" -> FeedItem.from(o)?.let { item -> AppEvent.Notification(if (item.id == null && id != null) item.copy(id = id) else item) }
            "message" -> {
                val chat = o.s("chat_id") ?: return null
                AppEvent.Message(id, chat, o.s("message_id"), o.s("title") ?: "Outis", o.s("preview").orEmpty(), o.s("source") ?: "other",
                    quiet = o.b("quiet"))
            }
            "approval" -> {
                val approval = o.s("approval_id") ?: return null
                AppEvent.Approval(id, o.s("chat_id"), approval, o.s("title") ?: "Approval", o.s("summary").orEmpty(),
                    texts(o["effects"]), o.s("expires_at"), quiet = o.b("quiet"))
            }
            "ask_user" -> {
                val chat = o.s("chat_id") ?: return null
                AppEvent.AskUser(id, chat, o.s("question").orEmpty(), texts(o["options"]), o.s("title"), quiet = o.b("quiet"),
                    questionId = o.s("question_id"))
            }
            "session" -> {
                val chat = o.s("chat_id") ?: return null
                val w = o["waiting"] as? JsonPrimitive
                val waiting = w?.booleanOrNull ?: !w?.contentOrNull.isNullOrBlank()
                AppEvent.Session(chat, o.b("running"), waiting, o.s("state"), o.s("reason").orEmpty(), o.s("label").orEmpty())
            }
            "project" -> AppEvent.Project(o.s("project_id") ?: return null, o.s("what").orEmpty())
            "live" -> AppEvent.Live(o.s("area")?.lowercase() ?: return null, (o["ids"] as? JsonArray)?.let { texts(it) }, (o["what"] as? JsonArray)?.let { texts(it).toSet() })
            "settled" -> AppEvent.Settled(texts(o["ids"]))
            "ping" -> AppEvent.Ping((o["t"] as? JsonPrimitive)?.longOrNull ?: (o["t"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toLong())
            else -> AppEvent.Unknown(type, id)
        }
    }

    /**
     * A feed item (the 15-minute poll, older servers) as an event: an approval with chat + item id becomes
     * [AppEvent.Approval] (`item_id` = the `tool_approval_id`), a question [AppEvent.AskUser], the rest stays a notification.
     */
    fun fromFeed(item: FeedItem): AppEvent = when {
        item.isChatApproval -> AppEvent.Approval(item.id, item.chatId, item.itemId!!, item.title, item.body, emptyList(), null,
            fromFeed = true, quiet = item.quiet)
        (item.kind == "ask_user" || item.kind == "question") && !item.chatId.isNullOrBlank() ->
            AppEvent.AskUser(item.id, item.chatId, item.body.ifBlank { item.title }, emptyList(), item.title, quiet = item.quiet)
        else -> AppEvent.Notification(item)
    }

    /** Effects / options: strings, or objects with a label-like field. */
    fun texts(el: JsonElement?): List<String> = (el as? JsonArray)?.mapNotNull { e ->
        when (e) {
            is JsonPrimitive -> e.contentOrNull
            is JsonObject -> listOf("label", "text", "summary", "words", "describe", "value", "title").firstNotNullOfOrNull { e.s(it) }
            else -> null
        }?.trim()?.takeIf { it.isNotEmpty() }
    }.orEmpty()

    private fun JsonObject.s(key: String): String? = (this[key] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotEmpty() }
    private fun JsonObject.b(key: String): Boolean = (this[key] as? JsonPrimitive)?.let { it.booleanOrNull ?: (it.contentOrNull == "1") } ?: false
}
