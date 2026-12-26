package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put

/** One memory row (`GET /api/memory` `memory[]`, `POST /api/memory/search` `memories[]`). */
data class MemoryLine(val id: String, val kind: String, val text: String)

/** One endpoint of `GET /api/ping` (src/models/routes/models.py `ping`). */
data class PingLine(val name: String, val online: Boolean, val latencyMs: Long?, val models: Int, val error: String?)

/**
 * The server calls behind the slash commands the web answers in the chat (static/js/chat/slashCommands.js);
 * each cites the web handler and the route.
 */
class CommandApi(private val c: AppContainer) {
    private val api: OutisApi get() = c.api

    /** `POST /api/session/{sid}/fork {keep_count}` → `{id, kept}` (`_cmdSessionFork`, src/chat/routes/sessions.py). */
    suspend fun fork(sid: String, keep: Int): Pair<String?, Int> {
        val o = api.postJson("/api/session/$sid/fork", buildJsonObject { put("keep_count", keep) }).jsonElement().obj()
        return o?.str("id") to ((o?.get("kept") as? JsonPrimitive)?.intOrNull ?: 0)
    }

    /** `POST /api/skills/search {query}` → `{skills:[{name, description}]}` (`_cmdSkills` search). */
    suspend fun searchSkills(q: String): List<Pair<String, String>> =
        api.postJson("/api/skills/search", buildJsonObject { put("query", q) }).jsonElement().obj()?.get("skills").arr().mapNotNull { it.obj() }
            .map { "/" + (it.str("name") ?: it.str("id").orEmpty()) to it.str("description").orEmpty() }

    /** `GET /api/skills/{name}/markdown` → `{markdown}` (`_cmdSkills` view). */
    suspend fun skillMarkdown(name: String): String =
        api.get("/api/skills/${enc(name)}/markdown").jsonElement().obj()?.str("markdown").orEmpty()

    /** `GET /api/memory` → `{memory:[{id, kind, text}]}` (`_cmdMemoryList`). */
    suspend fun memories(): List<MemoryLine> = memoryLines(api.get("/api/memory").jsonElement().obj()?.get("memory"))

    /** `POST /api/memory/search` form `query` → `{memories:[...]}` (`_cmdMemorySearch`). */
    suspend fun searchMemories(q: String): List<MemoryLine> =
        memoryLines(api.postMultipart("/api/memory/search", mapOf("query" to q)).jsonElement().obj()?.get("memories"))

    /** `DELETE /api/memory/{id}` (`_cmdMemoryDelete`). */
    suspend fun deleteMemory(id: String) { api.delete("/api/memory/${enc(id)}") }

    private fun memoryLines(el: JsonElement?): List<MemoryLine> = el.arr().mapNotNull { it.obj() }.mapNotNull { m ->
        val id = m.str("id") ?: return@mapNotNull null
        MemoryLine(id, m.str("kind") ?: "fact", m.str("text").orEmpty())
    }

    /** `POST /api/skills/actions/learn {session_id, focus}` → `{draft}` (skills/actions.js:56 `saveAsSkill`, src/skills/routes.py:2252). */
    suspend fun learn(sid: String, focus: String): JsonObject? =
        api.postJson("/api/skills/actions/learn", buildJsonObject { put("session_id", sid); put("focus", focus) }).jsonElement().obj()?.get("draft").obj()

    /** `POST /api/skills/actions/skills {session_id}` → `{skills:[{name, description}]}`: your own skills (skills/actions.js:88 `pickSkill`). */
    suspend fun ownSkills(sid: String): List<Pair<String, String>> =
        api.postJson("/api/skills/actions/skills", buildJsonObject { put("session_id", sid) }).jsonElement().obj()?.get("skills").arr().mapNotNull { it.obj() }
            .mapNotNull { s -> s.str("name")?.let { it to (s.str("description") ?: s.str("title")).orEmpty() } }

    /** `POST /api/skills/actions/refine {session_id, name, focus}` → `{draft}` or `{unchanged}` (skills/actions.js:69 `updateSkill`). */
    suspend fun refine(sid: String, name: String, focus: String): JsonObject =
        api.postJson("/api/skills/actions/refine", buildJsonObject { put("session_id", sid); put("name", name); put("focus", focus) }).jsonElement().obj() ?: JsonObject(emptyMap())

    /** `POST /api/session/{sid}/recap {focus}` → `{draft}` (chat/summaries.js:187 `runRecap`). */
    suspend fun recap(sid: String, focus: String) {
        api.postJson("/api/session/$sid/recap", buildJsonObject { put("focus", focus) })
    }

    /**
     * `/file`: `POST /api/automations/notebook-runs {kind:"file", params:{session_id, chats, focus}}` (sandbox/notebookJobs.js:497
     * `fileChat`, src/automations/routes/automations.py:1563); [chats] = this chat and the chats attached with `~`.
     */
    suspend fun fileChat(sid: String, chats: List<String>, focus: String) {
        api.postJson("/api/automations/notebook-runs", buildJsonObject {
            put("kind", "file")
            put("params", buildJsonObject {
                put("session_id", sid)
                put("chats", buildJsonArray { (listOf(sid) + chats.filter { it != sid }).forEach { add(JsonPrimitive(it)) } })
                put("focus", focus)
            })
        })
    }

    /** `POST /api/automations/housekeeping-runs {action, params}` → run id (data/housekeepingRuns.js:69 `startHousekeeping`, src/automations/routes/automations.py:1641). */
    suspend fun startHousekeeping(action: String, params: Map<String, String>): String? =
        api.postJson("/api/automations/housekeeping-runs", buildJsonObject {
            put("action", action)
            put("params", buildJsonObject { params.forEach { (k, v) -> put(k, v) } })
        }).jsonElement().obj()?.str("run_id")

    /**
     * Start [action] with [params] and follow it (data/housekeepingRuns.js:91-128 `waitForRun`: 1.5 s polls for up to
     * 15 min; a run that is gone 5 times ended with nothing to do = a `skipped` run). Null = still running at the end.
     */
    suspend fun runHousekeeping(action: String, params: Map<String, String>, onProgress: (dev.outis.app.feature.memory.HousekeepingRun) -> Unit = {}): dev.outis.app.feature.memory.HousekeepingRun? {
        val hk = dev.outis.app.feature.memory.HousekeepingApi(api)
        val id = startHousekeeping(action, params) ?: return null
        val poll = dev.outis.app.core.platform.events.JobPoll(1500, dev.outis.app.core.platform.events.JobPoll.RUN_CAP_MS)
        var misses = 0
        while (!poll.expired) {
            poll.pause()
            val r = try { hk.get(id) } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { null }
            if (r == null) {
                if (++misses >= 5) return dev.outis.app.feature.memory.HousekeepingRun(id = id, status = "skipped")
                continue
            }
            if (!r.active) return r
            onProgress(r)
        }
        return null
    }

    /** `GET /api/mcp/servers` → `[{name, status, is_enabled, tool_count, enabled_tool_count}]` (`_cmdMcp`). */
    suspend fun mcpLines(): List<String>? {
        val el = attempt { api.get("/api/mcp/servers").jsonElement() }.getOrElse { return null }
        return (el as? JsonArray).orEmpty().mapNotNull { it.obj() }.map { s ->
            val status = s.str("status") ?: if (s.bool("is_enabled")) "enabled" else "disabled"
            val total = (s["tool_count"] as? JsonPrimitive)?.intOrNull ?: 0
            val enabled = (s["enabled_tool_count"] as? JsonPrimitive)?.intOrNull ?: total
            "${s.str("name") ?: s.str("id") ?: "MCP server"} - $status ($enabled/$total tools)"
        }
    }

    /** `GET /api/ping` → `{endpoints:[{name, status, latency_ms, model_count, error}]}` (`_cmdPing`). */
    suspend fun ping(): List<PingLine> = api.get("/api/ping").jsonElement().obj()?.get("endpoints").arr().mapNotNull { it.obj() }.map { e ->
        PingLine(e.str("name").orEmpty(), e.str("status") == "online", (e["latency_ms"] as? JsonPrimitive)?.longOrNull,
            (e["model_count"] as? JsonPrimitive)?.intOrNull ?: 0, e.str("error"))
    }

    /** `GET /api/model-endpoints` → `[{id, name}]` (`_cmdProbe` resolves a name). */
    suspend fun endpoints(): List<Pair<String, String>> =
        (api.get("/api/model-endpoints").jsonElement() as? JsonArray).orEmpty().mapNotNull { it.obj() }.mapNotNull { e -> e.str("id")?.let { it to e.str("name").orEmpty() } }

    /** `GET /api/probe[?endpoint_id=]` SSE of `probe_start` / `probe_result` / `probe_done` (`_cmdProbe`). */
    fun probe(endpointId: String?) = api.sse("/api/probe", mapOf("endpoint_id" to endpointId))

    /** The chat's raw `/api/sessions` row (name, model, endpoint_url, message_count, total_tokens) for `/usage`. */
    suspend fun sessionRow(sid: String): JsonObject? = (api.get("/api/sessions").jsonElement() as? JsonArray).orEmpty().mapNotNull { it.obj() }.firstOrNull { it.str("id") == sid }

    /** `POST /api/session/{sid}/truncate {before_msg_id, undoable}` → `{undo_token}` (chat/slashCommands.js:1312 `_rewindTo`). */
    suspend fun truncate(sid: String, beforeMsgId: String): String? =
        api.postJson("/api/session/$sid/truncate", buildJsonObject { put("before_msg_id", beforeMsgId); put("undoable", true) }).jsonElement().obj()?.str("undo_token")

    /** `POST /api/session/{sid}/untruncate {token}` (Rewind's Undo). */
    suspend fun untruncate(sid: String, token: String) {
        api.postJson("/api/session/$sid/untruncate", buildJsonObject { put("token", token) })
    }

    /** `POST /api/trash/chats/{sid}`; 409 for a favorite (src/data/routes/trash.py:58-64). */
    suspend fun trashChat(sid: String) { api.postJson("/api/trash/chats/$sid") }

    /** `POST /api/trash/chats/{sid}/restore`. */
    suspend fun restoreChat(sid: String) { api.postJson("/api/trash/chats/$sid/restore") }

    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
}

/** One `/api/probe` SSE data line as a reply line (chat/slashCommands.js:4232-4270); null = not shown. */
fun probeLine(data: JsonObject): String? = when (data.str("type")) {
    "probe_start" -> buildString {
        append("\n").append(data.str("endpoint").orEmpty())
        append(" (").append((data["model_count"] as? JsonPrimitive)?.contentOrNull ?: "0").append(" chat models")
        (data["skipped"] as? JsonPrimitive)?.intOrNull?.takeIf { it > 0 }?.let { append(" + $it non-chat skipped") }
        append(")")
        data.str("error")?.let { append("\n    ").append(it) }
    }
    "probe_result" -> {
        val status = data.str("status")
        val mark = when (status) { "ok" -> "ok     "; "timeout" -> "timeout"; else -> "failed " }
        val latency = (data["latency_ms"] as? JsonPrimitive)?.longOrNull?.let { "${it}ms" } ?: "--"
        "  $mark ${data.str("model").orEmpty().substringAfterLast('/')}  $latency" + (data.str("error")?.let { "  ($it)" } ?: "")
    }
    else -> null
}
