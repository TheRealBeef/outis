package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.HttpTimeouts
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.SseParser
import dev.outis.app.core.network.jsonOrEmpty
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** Per-message and per-chat actions. Shapes from the web footer (static/js/chat/renderer.js:2761-3000) and the routes cited. */
class ChatActionsApi(private val api: OutisApi) {

    /**
     * `POST /api/session/{sid}/truncate` `{before_msg_id, reason}` → `{status, kept, truncated, undo_token?}`
     * (src/chat/routes/history.py:524). Deletes the given message and everything below it.
     */
    suspend fun truncate(sid: String, beforeMsgId: String, reason: String): JsonObject =
        api.postJson(
            "/api/session/$sid/truncate",
            buildJsonObject {
                put("before_msg_id", beforeMsgId)
                put("reason", reason)
            },
        ).jsonOrEmpty()

    /** `POST /api/session/{sid}/branch` `{message_id}` or `{anchor, users_after}` or `{empty:true}` → `{id, name, kept}` (src/chat/routes/branch.py:34). */
    suspend fun branch(sid: String, messageId: String?, anchor: String, usersAfter: Int): JsonObject =
        api.postJson(
            "/api/session/$sid/branch",
            buildJsonObject {
                if (messageId != null) put("message_id", messageId) else { put("anchor", anchor); put("users_after", usersAfter) }
            },
        ).jsonOrEmpty()

    /** `POST /api/session/{sid}/delete-messages` `{msg_ids}` → `{deleted, undo}` (src/chat/routes/history.py:639). */
    suspend fun deleteMessages(sid: String, ids: List<String>): JsonObject =
        api.postJson("/api/session/$sid/delete-messages", buildJsonObject { put("msg_ids", buildJsonArray { ids.forEach { add(JsonPrimitive(it)) } }) }).jsonOrEmpty()

    /** `POST /api/session/{sid}/restore-messages` `{undo}`; 410 when too late (src/chat/routes/history.py:728). */
    suspend fun restoreMessages(sid: String, token: String): JsonObject =
        api.postJson("/api/session/$sid/restore-messages", buildJsonObject { put("undo", token) }).jsonOrEmpty()

    /**
     * `POST /api/rewrite` `{session_id, original_text, instruction}` → SSE of `{delta}` (thinking chunks skipped), `[DONE]`
     * (src/chat/routes/chat.py:4559; web rewriteWith static/js/chat/index.js:8726). The server overwrites the LAST assistant
     * message, so only the latest answer offers it.
     */
    suspend fun rewrite(sid: String, original: String, instruction: String): String {
        val resp = api.send(
            io.ktor.http.HttpMethod.Post,
            "/api/rewrite",
            buildJsonObject { put("session_id", sid); put("original_text", original); put("instruction", instruction) },
            timeoutMs = HttpTimeouts.LONG_CALL_MS,
        )
        val out = StringBuilder()
        for (m in SseParser.parseAll(resp.bodyAsText())) {
            if (m.data.trim() == "[DONE]") break
            val o = attempt { OutisJson.parseToJsonElement(m.data) as? JsonObject }.getOrNull() ?: continue
            if (m.event == "error" || o.containsKey("error")) throw IllegalStateException((o["error"] as? JsonPrimitive)?.contentOrNull ?: "Rewrite failed")
            if ((o["thinking"] as? JsonPrimitive)?.contentOrNull == "true") continue
            (o["delta"] as? JsonPrimitive)?.contentOrNull?.let(out::append)
        }
        return out.toString()
    }

    /** `POST /api/session/{sid}/merge-last-assistant` `{separator}` after a Continue (src/chat/routes/history.py:935; chat/index.js:5981). */
    suspend fun mergeLastAssistant(sid: String): JsonObject =
        api.postJson("/api/session/$sid/merge-last-assistant", buildJsonObject { put("separator", "\n\n*(continued)*\n\n") }).jsonOrEmpty()

    /** `POST /api/vault/templates` `{title, text}` (src/vault/routes/prompt_templates.py:47). */
    suspend fun saveTemplate(title: String, text: String): JsonObject =
        api.postJson("/api/vault/templates", buildJsonObject { put("title", title); put("text", text) }).jsonOrEmpty()

    /** `GET /api/session/{sid}/prompt-part/{hash}` → `{text, truncated, chars}`; 404 once dropped (src/chat/routes/history.py:1115). */
    suspend fun promptPart(sid: String, hash: String): JsonObject = api.get("/api/session/$sid/prompt-part/$hash").jsonOrEmpty()

    /** `GET /api/session/{sid}/tool-grants` → `{enabled, tools:[{name, label, active}]}` (src/chat/routes/branch.py:79). */
    suspend fun toolGrants(sid: String): JsonObject = api.get("/api/session/$sid/tool-grants").jsonOrEmpty()

    /** `GET /api/session/{sid}/context` → used_tokens, context_length, context_percent, can_compact, ... (src/chat/routes/history.py:1131). */
    suspend fun context(sid: String): JsonObject = api.get("/api/session/$sid/context").jsonOrEmpty()

    /** `POST /api/session/{sid}/compact` (src/chat/routes/sessions.py:1212); 400 below 6 messages. */
    suspend fun compact(sid: String): JsonObject =
        api.send(io.ktor.http.HttpMethod.Post, "/api/session/$sid/compact", timeoutMs = HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** `POST /api/trash/chats/{sid}` and `/restore` (src/data/routes/trash.py:58/66). */
    suspend fun trash(sid: String) { api.postJson("/api/trash/chats/$sid") }
    suspend fun untrash(sid: String) { api.postJson("/api/trash/chats/$sid/restore") }

    /** `POST /api/session/{sid}/tool-grants/remove {name}` → `{removed, undo_token}` (src/chat/routes/branch.py:89; trust/grants.js:41-58). */
    suspend fun removeGrant(sid: String, name: String): JsonObject =
        api.postJson("/api/session/$sid/tool-grants/remove", buildJsonObject { put("name", name) }).jsonOrEmpty()

    /** `POST /api/session/{sid}/tool-grants/restore {undo_token}` → `{restored}`; 409 "Nothing to undo" (src/chat/routes/branch.py:102). */
    suspend fun restoreGrant(sid: String, token: String): JsonObject =
        api.postJson("/api/session/$sid/tool-grants/restore", buildJsonObject { put("undo_token", token) }).jsonOrEmpty()

    /**
     * `POST /api/session/{sid}/save-answer` `{message_id}` or `{text}` → `{page:{title, path, id}}` into the wiki's
     * Knowledge folder (src/chat/routes/branch.py:110-131; web chat/branch.js:60 saveAnswerToNotebook).
     */
    suspend fun saveAnswer(sid: String, messageId: String?, text: String): JsonObject =
        api.postJson(
            "/api/session/$sid/save-answer",
            buildJsonObject { if (messageId != null) put("message_id", messageId) else put("text", text) },
        ).jsonOrEmpty()

    /** `GET /api/session/{sid}/export?fmt=md` (src/chat/routes/sessions.py:1063-1150): the markdown file body. */
    suspend fun exportMarkdown(sid: String): String = api.get("/api/session/$sid/export", mapOf("fmt" to "md")).bodyAsText()

    /** `GET /api/research/chat-jobs/{sid}` → `{jobs}` (src/research/routes.py:674). */
    suspend fun researchJobs(sid: String): JsonObject = api.get("/api/research/chat-jobs/$sid").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/resume {}` → `{ok, resumed}`; 409 `detail` (src/agent/routes/autonomy.py, src/agent/autonomy.py:1172). */
    suspend fun resumeChat(sid: String): JsonObject = api.postJson("/api/autonomy/chat/$sid/resume", buildJsonObject { }).jsonOrEmpty()

    /** `POST /api/personas/switch {session_id, persona:"persona:<id>"}` (src/chat/routes/presets.py; agent/personaChooser.js:229). */
    suspend fun switchPersona(sid: String, personaId: String): JsonObject =
        api.postJson("/api/personas/switch", buildJsonObject { put("session_id", sid); put("persona", "persona:" + personaId.removePrefix("persona:")) }).jsonOrEmpty()
}
