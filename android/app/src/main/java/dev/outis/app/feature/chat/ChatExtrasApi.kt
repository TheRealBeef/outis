package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.HttpTimeouts
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.readRawBytes
import io.ktor.http.HttpMethod
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Endpoints behind the transcript's extra actions (code Run, tool Undo, vision text, images, skills, exports). */
class ChatExtrasApi(private val api: OutisApi) {
    private fun p(s: String) = s.encodeURLPathPart()

    /**
     * `POST /api/shell/exec {code, language: python|bash}` → `{stdout, stderr, exit_code}`; admin only, runs in the
     * agent shell's sandbox (src/sandbox/routes/shell.py:141; web chat/codeRunner.js:324 runServer).
     */
    suspend fun shellExec(code: String, language: String): JsonObject =
        api.send(HttpMethod.Post, "/api/shell/exec", buildJsonObject { put("code", code); put("language", language) }, timeoutMs = HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** `POST /api/bulk-tidy/undo {run_id}` → `{undo:{undone, conflicts, area}, text}` (src/data/routes/bulk_tidy.py:54). */
    suspend fun bulkUndo(runId: String): JsonObject = api.postJson("/api/bulk-tidy/undo", buildJsonObject { put("run_id", runId) }).jsonOrEmpty()

    /** `GET /api/upload/{id}/vision` → `{text}` (src/documents/routes/uploads.py:582); the first call runs the vision model. */
    suspend fun visionText(fileId: String): String =
        api.send(HttpMethod.Get, "/api/upload/${p(fileId)}/vision", timeoutMs = HttpTimeouts.LONG_CALL_MS).jsonOrEmpty().s("text").orEmpty()

    /** `PUT /api/upload/{id}/vision {text}` (src/documents/routes/uploads.py:645): later messages with this image use the edit. */
    suspend fun saveVisionText(fileId: String, text: String) { api.putJson("/api/upload/${p(fileId)}/vision", buildJsonObject { put("text", text) }) }

    /** The raw bytes of an upload (`GET /api/upload/{id}`) for an in-app open. */
    suspend fun uploadBytes(fileId: String): ByteArray = api.get("/api/upload/${p(fileId)}").readRawBytes()

    /** `DELETE /api/gallery/{id}` → `{trash_token}` (src/gallery/routes/gallery.py:1181; chat/renderer.js "Delete image"). */
    suspend fun deleteImage(imageId: String): String? = api.delete("/api/gallery/${p(imageId)}").jsonOrEmpty().s("trash_token")

    /** Undo: `POST /api/trash/wiki_images/{token}/restore` (src/data/routes/trash.py:66). */
    suspend fun restoreImage(token: String) { api.postJson("/api/trash/wiki_images/${p(token)}/restore") }

    /** `POST /api/upload` (`files`, `session_id`) → the new upload id ("Attach image to new prompt", chat/renderer.js:2543). */
    suspend fun uploadImage(sessionId: String?, name: String, mime: String, bytes: ByteArray): String? {
        val r = api.postMultipart(
            "/api/upload",
            fields = if (!sessionId.isNullOrBlank()) mapOf("session_id" to sessionId) else emptyMap(),
            files = listOf(OutisApi.FilePart("files", name, mime, bytes)),
        )
        val o = attempt { r.jsonElement() as? JsonObject }.getOrNull()
        return (o?.get("files") as? kotlinx.serialization.json.JsonArray)?.firstOrNull().obj().s("id")
    }

    /**
     * `POST /api/session/{sid}/edit-message {msg_id, content}` (src/chat/routes/history.py:782; web chat/index.js:8641
     * editAIMessage): replaces an answer's saved text.
     */
    suspend fun editMessage(sid: String, messageId: String, content: String): JsonObject =
        api.postJson("/api/session/${p(sid)}/edit-message", buildJsonObject { put("msg_id", messageId); put("content", content) }).jsonOrEmpty()

    /** `GET /api/session/{sid}/export?fmt=` (src/chat/routes/sessions.py:1063): md, json, txt or html. */
    suspend fun export(sid: String, fmt: String): String = api.get("/api/session/${p(sid)}/export", mapOf("fmt" to fmt)).bodyAsText()

    /** The branch point of a message (static/js/chat/branch.js:34 branchPoint): `message_id`, else `anchor` + `users_after`. */
    private fun kotlinx.serialization.json.JsonObjectBuilder.point(messageId: String?, anchor: String, usersAfter: Int) {
        if (messageId != null) put("message_id", messageId) else { put("anchor", anchor); put("users_after", usersAfter) }
    }

    /** `POST /api/skills/actions/learn {session_id, focus, point}` → `{draft}` (src/skills/routes.py:2251; skills/actions.js:56). */
    suspend fun learnSkill(sid: String, messageId: String?, anchor: String, usersAfter: Int, focus: String = ""): JsonObject =
        api.send(HttpMethod.Post, "/api/skills/actions/learn", buildJsonObject { put("session_id", sid); put("focus", focus); point(messageId, anchor, usersAfter) }, timeoutMs = HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** `POST /api/skills/actions/skills` → `{skills:[{name, description, used, status}]}` (src/skills/routes.py:2263): the "Update which skill?" list. */
    suspend fun skillsForAnswer(sid: String, messageId: String?, anchor: String, usersAfter: Int): JsonObject =
        api.postJson("/api/skills/actions/skills", buildJsonObject { put("session_id", sid); point(messageId, anchor, usersAfter) }).jsonOrEmpty()

    /** `POST /api/skills/actions/refine {session_id, name, focus, point}` → `{draft}` or `{unchanged}` (src/skills/routes.py:2270). */
    suspend fun refineSkill(sid: String, name: String, focus: String, messageId: String?, anchor: String, usersAfter: Int): JsonObject =
        api.send(HttpMethod.Post, "/api/skills/actions/refine", buildJsonObject { put("session_id", sid); put("name", name); put("focus", focus); point(messageId, anchor, usersAfter) }, timeoutMs = HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** `POST /api/session/{sid}/fork {keep_count}` → `{id, name}` (src/chat/routes/history.py:1046; chat/index.js:8103 forkFrom). */
    suspend fun fork(sid: String, keep: Int): JsonObject = api.postJson("/api/session/${p(sid)}/fork", buildJsonObject { put("keep_count", keep) }).jsonOrEmpty()

    /** `POST /api/session/{sid}/truncate {before_msg_id, undoable:true}` → `{undo_token}` (Rewind, chat/slashCommands.js:1312 `_rewindTo`). */
    suspend fun rewind(sid: String, beforeMsgId: String): JsonObject =
        api.postJson("/api/session/${p(sid)}/truncate", buildJsonObject {
            put("before_msg_id", beforeMsgId)
            put("undoable", true)
        }).jsonOrEmpty()

    /** `POST /api/session/{sid}/untruncate {token}`; 409 once the chat moved on (src/chat/routes/history.py:619). */
    suspend fun untruncate(sid: String, token: String) { api.postJson("/api/session/${p(sid)}/untruncate", buildJsonObject { put("token", token) }) }

    /** `POST /api/session/{sid}/recap {focus}` → `{draft}` (src/chat/routes/summaries.py:39; chat/summaries.js runRecap). */
    suspend fun recap(sid: String, focus: String): JsonObject =
        api.send(HttpMethod.Post, "/api/session/${p(sid)}/recap", buildJsonObject { put("focus", focus) }, timeoutMs = HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** `GET /api/session/{sid}/branch-info` → `{branch_of:{session_id, name, exists}}` (src/chat/routes/branch.py:60). */
    suspend fun branchInfo(sid: String): JsonObject? = api.get("/api/session/${p(sid)}/branch-info").jsonOrEmpty()["branch_of"] as? JsonObject

    /** Per-chat switches of the context popup (src/chat/routes/history.py:1221/1256/1295): `memory-extraction`, `skill-injection`, `memory-injection`. */
    suspend fun setChatSwitch(sid: String, which: String, enabled: Boolean) {
        require(which in setOf("memory-extraction", "memory-injection", "skill-injection"))
        api.postJson("/api/session/${p(sid)}/$which", buildJsonObject { put("enabled", enabled) })
    }

    /** `POST /api/session/{sid}/generation-settings {temperature_override}` (src/chat/routes/history.py). */
    suspend fun setGeneration(sid: String, change: GenerationChange): JsonObject =
        api.postJson("/api/session/${p(sid)}/generation-settings", change.body()).jsonOrEmpty()

    /** `POST /api/session/{sid}/branch {empty:true}`: a new chat with this chat's settings and no messages (chat/branch.js:45). */
    suspend fun branchEmpty(sid: String): JsonObject = api.postJson("/api/session/${p(sid)}/branch", buildJsonObject { put("empty", true) }).jsonOrEmpty()
}

/**
 * A message to send once another chat opens: an edit sent with Branch / New chat (chat/index.js:7728) goes to the new
 * chat, whose view model sends it after its history loads.
 */
object PendingChatSends {
    data class Pending(val text: String, val agentMode: Boolean, val attachmentIds: List<String>)

    private val map = java.util.concurrent.ConcurrentHashMap<String, Pending>()
    fun put(sessionId: String, p: Pending) { map[sessionId] = p }
    fun take(sessionId: String): Pending? = map.remove(sessionId)
}
