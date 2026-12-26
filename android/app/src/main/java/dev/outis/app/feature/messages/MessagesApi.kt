package dev.outis.app.feature.messages

import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decodeText
import dev.outis.app.core.network.parsed
import dev.outis.app.feature.automations.AutomationsApi
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** One reply-thread entry of an automation message (src/automations/messages.py `thread_of`). */
@Serializable
data class MessageThreadEntry(
    val id: String? = null,
    /** `user` or `agent`. */
    val role: String = "agent",
    val text: String = "",
    /** `pending` / `done` / `failed`. */
    val status: String = "done",
    val at: String? = null,
    @SerialName("no_message") val noMessage: Boolean = false,
    val answer: String? = null,
)

/** Messages with pictures: one picture a message carries (src/messages/attachments.py `card`). */
@Serializable
data class MessagePicture(
    /** `gallery` (a Gallery image, [id]), `wiki` or `upload`. */
    val kind: String = "",
    val id: String? = null,
    /** Server-relative (`/api/vault/file?path=...`, `/api/upload/<id>`). */
    val url: String = "",
    val alt: String? = null,
    /** `make_visual:<template>` for a visual. */
    val model: String? = null,
    val animated: Boolean = false,
    val format: String? = null,
    val size: String? = null,
)

/** Questions in messages: a choice of a question (ask_user `options`). */
@Serializable
data class MessageChoice(val label: String = "", val description: String? = null)

/** One checklist entry; [ref] = the id the agent gave (task id, `oi:...`). */
@Serializable
data class MessageCheckEntry(val id: String = "", val label: String = "", val ref: String? = null)

/** One question a message asks (src/messages/questions.py; ask_user kinds + `checklist`). */
@Serializable
data class MessageQuestion(
    val id: String = "",
    val question: String = "",
    val kind: String = "text",
    val options: List<MessageChoice> = emptyList(),
    val required: Boolean = true,
    val multi: Boolean = false,
    val entries: List<MessageCheckEntry> = emptyList(),
)

/** One stored answer row `{id, question, kind, value, note?}` (checklist value: answered entries). */
@Serializable
data class MessageAnswer(
    val id: String = "",
    val question: String = "",
    val kind: String = "",
    val value: kotlinx.serialization.json.JsonElement? = null,
    val note: String? = null,
)

@Serializable
internal data class AnswerResult(val message: UserMessage = UserMessage(), val already: Boolean = false)

/** One message (src/messages/store.py `_dict`); `GET /api/messages/{id}` adds [thread] for automation messages. */
@Serializable
data class UserMessage(
    val id: String = "",
    /** Markdown. */
    val body: String = "",
    /** `automation` or `chat`. */
    @SerialName("source_kind") val sourceKind: String = "",
    /** The automation id or the chat session id. */
    @SerialName("source_id") val sourceId: String? = null,
    @SerialName("source_name") val sourceName: String = "",
    @SerialName("run_id") val runId: String? = null,
    /** ISO UTC (`...Z`). */
    @SerialName("created_at") val createdAt: String? = null,
    val read: Boolean = false,
    val archived: Boolean = false,
    @SerialName("can_reply") val canReply: Boolean = false,
    val thread: List<MessageThreadEntry> = emptyList(),
    /** Pictures sent with it (send_user attach). */
    val attachments: List<MessagePicture> = emptyList(),
    /** Questions it asks, the answers once submitted. */
    val questions: List<MessageQuestion> = emptyList(),
    val answers: List<MessageAnswer> = emptyList(),
    @SerialName("answered_at") val answeredAt: String? = null,
)

/** `GET /api/messages` answer. */
@Serializable
data class MessagePage(
    val messages: List<UserMessage> = emptyList(),
    val more: Boolean = false,
    val unread: Int = 0,
)

@Serializable
internal data class UnreadCount(val unread: Int = 0)

/** Parsers (pure, JVM-tested). */
object MessagesJson {
    fun page(text: String): MessagePage = decodeText(MessagePage.serializer(), text)
    fun message(text: String): UserMessage = decodeText(UserMessage.serializer(), text)
    fun unread(text: String): Int = decodeText(UnreadCount.serializer(), text).unread
    internal fun answered(text: String): AnswerResult = decodeText(AnswerResult.serializer(), text)
}

/** Messages endpoints (src/messages/routes.py). */
class MessagesApi(private val api: OutisApi) {
    private fun id(s: String) = s.encodeURLPathPart()

    /** `GET /api/messages?archived&limit&before` (newest first; [before] = the last id shown). */
    suspend fun list(archived: Boolean, before: String? = null, limit: Int = MessagesLogic.PAGE_SIZE): MessagePage =
        api.get("/api/messages", mapOf("archived" to archived, "limit" to limit, "before" to before)).parsed(MessagesJson::page)

    /** `GET /api/messages/unread`. */
    suspend fun unread(): Int = api.get("/api/messages/unread").parsed(MessagesJson::unread)

    /** `POST /api/messages/read-all`. */
    suspend fun readAll() { api.postJson("/api/messages/read-all") }

    /** `GET /api/messages/{id}` (with the reply thread for automation messages). */
    suspend fun get(messageId: String): UserMessage = api.get("/api/messages/${id(messageId)}").parsed(MessagesJson::message)

    /** `POST /api/messages/{id}/read` (`{read:false}` = mark unread). */
    suspend fun setRead(messageId: String, read: Boolean) {
        api.postJson("/api/messages/${id(messageId)}/read", buildJsonObject { put("read", read) })
    }

    /** `POST /api/messages/{id}/archive` (`{archived:false}` = back to the inbox). */
    suspend fun setArchived(messageId: String, archived: Boolean) {
        api.postJson("/api/messages/${id(messageId)}/archive", buildJsonObject { put("archived", archived) })
    }

    /** `DELETE /api/messages/{id}`: for good (Archive is the soft way). */
    suspend fun delete(messageId: String) { api.delete("/api/messages/${id(messageId)}") }

    /** `POST /api/messages/{id}/answer` with the answer rows; the message as stored after. */
    suspend fun answer(messageId: String, rows: kotlinx.serialization.json.JsonArray): UserMessage =
        api.postJson("/api/messages/${id(messageId)}/answer", buildJsonObject { put("answers", rows) })
            .parsed(MessagesJson::answered).message

    /** Reply to an automation message: the run's reply route (`POST /api/automations/runs/{run_id}/reply`). */
    suspend fun reply(runId: String, text: String) { AutomationsApi(api).reply(runId, text) }
}
