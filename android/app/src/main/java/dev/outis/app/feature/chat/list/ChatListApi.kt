package dev.outis.app.feature.chat.list

import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.jsonElement
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** A search hit from `/api/search/all` (src/search/search_all.py:30-34). */
data class ChatHit(val id: String, val title: String, val snippet: String, val detail: String)

/** A project row (src/projects/store.py:513-527); [lead] = its newest lead run (sidebar roles). */
data class ProjectRow(val id: String, val name: String, val status: String, val chatIds: List<String>, val lastActivity: String?,
                      val lead: ProjectLeadRow? = null)

/** `lead` of a project row (src/agent/lead/views.py `project_roles`): newest run's id / status / chat, [leads] =
 * every active run (none active: the newest only), workers of those runs. */
data class ProjectLeadRow(val runId: String, val status: String, val sessionId: String, val workers: List<LeadWorkerRow>,
                          val leads: List<LeadChatRow> = listOf(LeadChatRow(runId, sessionId, status)))

/** One lead run of a project row (a project may run several leads at once). */
data class LeadChatRow(val runId: String, val sessionId: String, val status: String, val goal: String = "")

data class LeadWorkerRow(val sessionId: String, val label: String, val name: String, val status: String, val step: Int?,
                         val runId: String = "")

/** `lead` JSON of a project row, or null. */
internal fun parseProjectLead(o: JsonObject?): ProjectLeadRow? {
    if (o == null) return null
    val sid = o.s("session_id") ?: return null
    val workers = (o["workers"] as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }.mapNotNull { w ->
        LeadWorkerRow(w.s("session_id") ?: return@mapNotNull null, w.s("label").orEmpty(), w.s("name").orEmpty(),
            w.s("status").orEmpty(), w.s("step")?.toIntOrNull(), w.s("run_id").orEmpty())
    }
    val runId = o.s("run_id").orEmpty()
    val status = o.s("status").orEmpty()
    val leads = (o["leads"] as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }.mapNotNull { l ->
        LeadChatRow(l.s("run_id").orEmpty(), l.s("session_id")?.takeIf { it.isNotBlank() } ?: return@mapNotNull null,
            l.s("status").orEmpty(), l.s("goal").orEmpty())
    }.ifEmpty { listOf(LeadChatRow(runId, sid, status)) }
    return ProjectLeadRow(runId, status, sid, workers, leads)
}

/** The chat list's server calls. All shapes are the server's; file:line cites the route. */
class ChatListApi(private val c: AppContainer) {
    private val api: OutisApi get() = c.api


    /** `GET /api/sessions?active_incognito_id=` — bare array (src/chat/routes/sessions.py:352-494). */
    suspend fun sessions(activeIncognitoId: String? = null): List<ChatRow> {
        return api.get("/api/sessions", mapOf("active_incognito_id" to activeIncognitoId)).parsed { parseChatRows(OutisJson.parseToJsonElement(it)) }
    }

    /**
     * `GET /api/search/all?q=&kinds=chat&limit=` → `{groups:[{kind, items:[{kind,id,title,snippet,detail}]}]}`
     * (src/search/routes/search_all.py:14-22, src/search/search_all.py:64-86); the web's Ctrl+K palette (static/js/search/palette.js:374).
     */
    suspend fun search(q: String, limit: Int = 25): List<ChatHit> {
        val root = api.get("/api/search/all", mapOf("q" to q, "kinds" to "chat", "limit" to limit)).jsonElement() as? JsonObject
        val groups = root?.get("groups") as? JsonArray ?: return emptyList()
        return groups.flatMap { g -> ((g as? JsonObject)?.get("items") as? JsonArray).orEmpty() }
            .mapNotNull { it as? JsonObject }
            .filter { (it.s("kind") ?: "chat") == "chat" }
            .mapNotNull { o -> o.s("id")?.let { ChatHit(it, o.s("title") ?: "Untitled", o.s("snippet").orEmpty(), o.s("detail").orEmpty()) } }
    }

    /** `PATCH /api/session/{sid}` form `name` (src/chat/routes/sessions.py:645-793). */
    suspend fun rename(sid: String, name: String) { api.renameSession(sid, name) }

    /** Same route: `folder=<name>`, or `folder=""` + `clear_folder=true` (static/js/chat/sessions.js:553-558). */
    suspend fun setFolder(sid: String, folder: String?) {
        val f = if (folder.isNullOrBlank()) mapOf("folder" to "", "clear_folder" to "true") else mapOf("folder" to folder)
        api.patchForm("/api/session/$sid", f)
    }

    /** Same route: `tags` = JSON list string, `"[]"` clears (src/chat/routes/sessions.py:730-743). */
    suspend fun setTags(sid: String, tags: List<String>) {
        api.patchForm("/api/session/$sid", mapOf("tags" to JsonArray(tags.map(::JsonPrimitive)).toString()))
    }

    /** `POST /api/session/{sid}/important` form `important` (src/chat/routes/sessions.py:1175-1210). */
    suspend fun setPinned(sid: String, on: Boolean) { api.postMultipart("/api/session/$sid/important", mapOf("important" to on.toString())) }

    /** `POST /api/session/{sid}/archive` / `unarchive` (src/chat/routes/sessions.py:927-998). */
    suspend fun archive(sid: String) { api.postJson("/api/session/$sid/archive") }
    suspend fun unarchive(sid: String) { api.postJson("/api/session/$sid/unarchive") }

    /** `POST /api/trash/chats/{sid}`; 409 for a favorite (src/data/routes/trash.py:58-64, src/data/trash.py:639). */
    suspend fun trash(sid: String) { api.postJson("/api/trash/chats/$sid") }

    /** `POST /api/trash/chats/{sid}/restore` (src/data/routes/trash.py:66-72). */
    suspend fun restore(sid: String) { api.postJson("/api/trash/chats/$sid/restore") }

    /** `POST /api/session/{sid}/branch` `{empty:false}` copies the whole chat → `{id, name}` (src/chat/routes/branch.py:34-58). */
    suspend fun branch(sid: String): String? {
        val o = api.postJson("/api/session/$sid/branch", buildJsonObject { put("anchor", "ai"); put("users_after", 0) }).jsonElement() as? JsonObject
        return o?.s("id")
    }

    /** `GET /api/history/{sid}?text_only=true`, joined "You: …" / "AI: …" as the web's Copy chat does (static/js/chat/sessions.js:1158-1194). */
    suspend fun copyText(sid: String): String {
        val o = api.get("/api/history/$sid", mapOf("text_only" to "true")).jsonElement() as? JsonObject
        val hist = o?.get("history") as? JsonArray ?: return ""
        return hist.mapNotNull { it as? JsonObject }.mapNotNull { m ->
            val who = when (m.s("role")) { "user" -> "You"; "assistant" -> "AI"; else -> return@mapNotNull null }
            val c = (m["content"] as? JsonPrimitive)?.contentOrNull?.trim().orEmpty()
            if (c.isEmpty()) null else "$who: $c"
        }.joinToString("\n\n")
    }

    /** `GET /api/session/{sid}/export?fmt=md` (src/chat/routes/sessions.py:1052-1140) — a markdown file body. */
    suspend fun exportMarkdown(sid: String): String = api.get("/api/session/$sid/export", mapOf("fmt" to "md")).bodyAsText()

    /** `GET /api/projects?status=active` → `{projects:[...]}` (src/projects/routes.py:76-80). */
    suspend fun projects(): List<ProjectRow> {
        val o = api.get("/api/projects", mapOf("status" to "active")).jsonElement() as? JsonObject
        return (o?.get("projects") as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }.mapNotNull { p ->
            val id = p.s("id") ?: return@mapNotNull null
            ProjectRow(
                id = id,
                name = p.s("name") ?: id,
                status = p.s("status") ?: "active",
                chatIds = (p["chat_ids"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                lastActivity = p.s("last_activity"),
                lead = parseProjectLead(p["lead"] as? JsonObject),
            )
        }
    }

    /** `POST /api/projects/{pid}/chats` `{session_id}` (src/projects/routes.py:125-131), as projects/index.js `claimPendingChat`. */
    suspend fun addToProject(pid: String, sid: String) {
        api.postJson("/api/projects/$pid/chats", buildJsonObject { put("session_id", sid) })
    }

    /** `DELETE /api/projects/{pid}/chats/{sid}` (src/projects/routes.py:133-135), as projects/index.js `leaveProject`. */
    suspend fun removeFromProject(pid: String, sid: String) { api.delete("/api/projects/$pid/chats/$sid") }

    /** `GET /api/search/all?q=&limit=` over every kind (the web's sidebar search = Ctrl+K, search/palette.js:374). */
    suspend fun searchAll(q: String, limit: Int = 8): JsonElement = api.get("/api/search/all", mapOf("q" to q, "limit" to limit)).jsonElement()

    /** `DELETE /api/session/{sid}` — purges a finished "Nobody" chat, as the web's incognito cleanup (chat/sessions.js:391-397). */
    suspend fun purgeSession(sid: String) { api.delete("/api/session/$sid") }
}
