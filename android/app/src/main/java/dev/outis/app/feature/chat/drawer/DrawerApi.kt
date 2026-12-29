package dev.outis.app.feature.chat.drawer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.feature.chat.ChatEndpoints
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/** Plan, Lookout and Background endpoints used by the chat's right drawer. */
class DrawerApi(private val api: OutisApi) {
    /** Chat-scoped autonomy calls shared with the chat view, composer and Automations. */
    private val endpoints = ChatEndpoints(api)

    // ── Plans (src/plans/routes.py) ─────────────────────────────────

    /** `GET /api/plans?session_id=` → `{plans:[card], current}` (src/plans/routes.py:27; card src/plans/store.py:474). */
    suspend fun plans(sid: String): JsonObject = api.get("/api/plans", mapOf("session_id" to sid)).jsonOrEmpty()

    /** `GET /api/plans/{id}/results` → `{steps:{"<idx>":{items, more, ...}}}` (src/plans/routes.py:209, src/plans/results.py:165). */
    suspend fun planResults(planId: String): JsonObject = api.get("/api/plans/$planId/results").jsonOrEmpty()

    /** `POST /api/plans/{id}/note` → `{plan, page:{id, path}}`: writes the plan's note when it has none (src/plans/routes.py:195). */
    suspend fun planNote(planId: String): JsonObject = api.postJson("/api/plans/$planId/note").jsonOrEmpty()

    // ── Autonomy (src/agent/routes/autonomy.py) ─────────────────────

    /** [ChatEndpoints.autonomyChat]. */
    suspend fun autonomyChat(sid: String): JsonObject = endpoints.autonomyChat(sid)

    /** Background work of every chat as `{needs_you, running, waiting, total}` rows, from `GET /api/status` records ([BackgroundRecords]). */
    suspend fun running(): JsonObject = BackgroundRecords.shape(dev.outis.app.feature.status.StatusApi(api).all())

    /** `POST /api/autonomy/chat/{sid}/stop` → `{helpers, wakeups, run}` (:73). */
    suspend fun stopChat(sid: String): JsonObject = api.postJson("/api/autonomy/chat/$sid/stop").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/goal/pause`: the running turn ends, helpers hold; [resumeChat] goes on. */
    suspend fun pauseGoal(sid: String): JsonObject = api.postJson("/api/autonomy/chat/$sid/goal/pause").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/goal/stop` → `{goal, run}`; 409 when no goal is active (src/agent/routes/autonomy.py). */
    suspend fun stopGoal(sid: String): JsonObject = api.postJson("/api/autonomy/chat/$sid/goal/stop").jsonOrEmpty()

    /** `POST /api/autonomy/stop_all` → `{chats, helpers, wakeups}` (:153). */
    suspend fun stopAll(): JsonObject = api.postJson("/api/autonomy/stop_all").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/plan_continue` → `{ok, wakeup}` (:109). */
    suspend fun planContinue(sid: String): JsonObject = api.postJson("/api/autonomy/chat/$sid/plan_continue").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/plan_auto` `{on}` (:82). */
    suspend fun planAuto(sid: String, on: Boolean): JsonObject =
        api.postJson("/api/autonomy/chat/$sid/plan_auto", buildJsonObject { put("on", on) }).jsonOrEmpty()

    /** [ChatEndpoints.cancelWakeup]. */
    suspend fun cancelWakeup(sid: String, wid: String): JsonObject = endpoints.cancelWakeup(sid, wid)

    /** [ChatEndpoints.restoreWakeup]: Undo of a cancel. */
    suspend fun restoreWakeup(sid: String, wid: String): JsonObject = endpoints.restoreWakeup(sid, wid)

    /** `GET /api/autonomy/helpers/{hid}`: full helper view with `steps`, polled (web: 1.5 s, chat/autonomy.js:35). */
    suspend fun helper(hid: String): JsonObject = api.get("/api/autonomy/helpers/$hid").jsonOrEmpty()

    suspend fun helperStop(hid: String): JsonObject = api.postJson("/api/autonomy/helpers/$hid/stop").jsonOrEmpty()
    /** `POST /api/autonomy/helpers/{hid}/continue` `{text}`: goes on where it was; [text] is read first. */
    suspend fun helperContinue(hid: String, text: String = ""): JsonObject =
        api.postJson("/api/autonomy/helpers/$hid/continue", buildJsonObject { put("text", text) }).jsonOrEmpty()

    /** `GET /api/autonomy/helpers/{hid}/steps?before=` → `{steps}`: the page of steps before step [before]. */
    suspend fun helperSteps(hid: String, before: Int): JsonObject =
        api.get("/api/autonomy/helpers/$hid/steps", mapOf("before" to before.toString())).jsonOrEmpty()

    suspend fun helperRetry(hid: String): JsonObject = api.postJson("/api/autonomy/helpers/$hid/retry").jsonOrEmpty()

    /** `POST /api/autonomy/helpers/{hid}/steer` `{text}` → `{ok, queued}`; 409 once finished (:132). */
    suspend fun helperSteer(hid: String, text: String): JsonObject =
        api.postJson("/api/autonomy/helpers/$hid/steer", buildJsonObject { put("text", text) }).jsonOrEmpty()

    /** `POST /api/autonomy/helpers/{hid}/approval` `{decision:"approve_task"|"deny"}` (:139). */
    suspend fun helperApproval(hid: String, approve: Boolean): JsonObject =
        api.postJson("/api/autonomy/helpers/$hid/approval", buildJsonObject { put("decision", if (approve) "approve_task" else "deny") }).jsonOrEmpty()

    // ── Lookout (src/lookout/routes.py, prefix /api/lookout) ────────

    /** `GET /api/lookout/{sid}` → `{suggestions, queued, muted, running, running_label, view, enabled, ...}` (:352, src/lookout/core.py:2244). */
    suspend fun lookout(sid: String): JsonObject = api.get("/api/lookout/$sid").jsonOrEmpty()

    /** `POST /api/lookout/{sid}/run` `{incognito}`: Review now → `{started, reason?}` (:373). */
    suspend fun lookoutRun(sid: String): JsonObject =
        api.postJson("/api/lookout/$sid/run", buildJsonObject { put("incognito", false) }).jsonOrEmpty()

    /** `POST /api/lookout/{sid}/ask` `{question, incognito}` → `{ok, suggestion}` (:384). */
    suspend fun lookoutAsk(sid: String, q: String): JsonObject =
        api.postJson("/api/lookout/$sid/ask", buildJsonObject { put("question", q); put("incognito", false) }).jsonOrEmpty()

    /** `POST /api/lookout/{sid}/mute` `{muted}` (:452). */
    suspend fun lookoutMute(sid: String, muted: Boolean): JsonObject =
        api.postJson("/api/lookout/$sid/mute", buildJsonObject { put("muted", muted) }).jsonOrEmpty()

    /** `POST /api/lookout/{sid}/suggestions/{id}/dismiss` (:434); Undo is `/restore` (:442). */
    suspend fun lookoutDismiss(sid: String, id: String): JsonObject = api.postJson("/api/lookout/$sid/suggestions/$id/dismiss").jsonOrEmpty()
    suspend fun lookoutRestore(sid: String, id: String): JsonObject = api.postJson("/api/lookout/$sid/suggestions/$id/restore").jsonOrEmpty()

    /** `POST /api/lookout/{sid}/suggestions/{id}/accept` (:401): hint/check/skill/answer queue the note; memory saves. */
    suspend fun lookoutAccept(sid: String, id: String): JsonObject = api.postJson("/api/lookout/$sid/suggestions/$id/accept").jsonOrEmpty()

    /** `POST /api/auth/settings {lookout_mode:"on"}`: the pane's "Turn on" (lookout/pane.js:834 `_turnOn`). */
    suspend fun lookoutTurnOn() { api.postJson("/api/auth/settings", buildJsonObject { put("lookout_mode", "on") }) }

    /** A new chat for "Send to chat... > New chat" (the web's startNewChat; named like a new chat, chat/sessions.js:2801); null when no default model. */
    suspend fun newChat(): String? = attempt {
        val def = api.defaultChat()
        val base = def.model.orEmpty().substringAfterLast('/').ifEmpty { "model" }
        api.createSession(dev.outis.app.core.network.stampedChatName(base), def).id
    }.getOrNull()

    /** `GET /api/sessions` (newest first) for "Send to chat..." (lookout/index.js:191 pickChat). */
    suspend fun chats(): List<dev.outis.app.core.network.SessionSummary> = api.sessions()

    /** `POST /api/lookout/send` `{target_session_id, source:{kind:"chat", id, session_id}}` (:255); [target] defaults to this chat. */
    suspend fun lookoutSend(sid: String, cardId: String, target: String = sid): JsonObject =
        api.postJson(
            "/api/lookout/send",
            buildJsonObject {
                put("target_session_id", target)
                putJsonObject("source") { put("kind", "chat"); put("id", cardId); put("session_id", sid) }
            },
        ).jsonOrEmpty()

    // ── Personas (src/chat/routes/presets.py) ───────────────────────

    /** `GET /api/personas?session_id=` → `{personas, current:"persona:<id>"}` (:93). */
    suspend fun personas(sid: String): JsonObject = api.get("/api/personas", mapOf("session_id" to sid)).jsonOrEmpty()

    /** `POST /api/lookout/{sid}/suggestions/{id}/undo`: a saved lesson (src/lookout/routes.py:421). */
    suspend fun lookoutUndo(sid: String, id: String): JsonObject = api.postJson("/api/lookout/$sid/suggestions/$id/undo").jsonOrEmpty()

    /** `DELETE /api/memory/{id}`: Undo of a Lookout memory save (lookout/index.js:300-334). */
    suspend fun deleteMemory(id: String) { api.delete("/api/memory/$id") }

    /** `POST /api/todos/items {title, due?, content?}` → the item (src/tasks/routes/tasks.py:371): Lookout "Create task". */
    suspend fun createTodo(title: String, due: String?, notes: String?): JsonObject =
        api.postJson("/api/todos/items", buildJsonObject {
            put("title", title)
            if (!due.isNullOrBlank()) put("due", due)
            if (!notes.isNullOrBlank()) put("content", notes)
        }).jsonOrEmpty()

    /** `DELETE /api/todos/items/{id}` (src/tasks/routes/tasks.py:436): Undo of "Create task". */
    suspend fun deleteTodo(id: String) { api.delete("/api/todos/items/$id") }

    /** `POST /api/todos/runs/{id}/undo` (src/tasks/batches.py): every task change of one background run. */
    suspend fun undoTaskRun(id: String): dev.outis.app.feature.tasks.TaskChangeRun =
        api.postJson("/api/todos/runs/$id/undo").decode(dev.outis.app.feature.tasks.TaskChangeRun.serializer())

    /**
     * `POST /api/automations/notebook-runs {kind:"file", params:{session_id, chats:[sid], focus:""}}` (src/automations/routes/automations.py:1563;
     * web sandbox/notebookJobs.js:491 fileChat): Lookout "File chat".
     */
    suspend fun fileChat(sid: String): JsonObject =
        api.postJson("/api/automations/notebook-runs", buildJsonObject {
            put("kind", "file")
            putJsonObject("params") {
                put("session_id", sid)
                put("chats", kotlinx.serialization.json.buildJsonArray { add(JsonPrimitive(sid)) })
                put("focus", "")
            }
        }).jsonOrEmpty()

    /** Continue of a paused chat (`POST /api/autonomy/chat/{sid}/resume`, src/agent/routes/autonomy.py:104). */
    suspend fun resumeChat(sid: String): JsonObject = api.postJson("/api/autonomy/chat/$sid/resume", buildJsonObject { }).jsonOrEmpty()

    /** `POST /api/personas/switch {session_id, persona}` (src/chat/routes/presets.py:346): Lookout "Switch". */
    suspend fun switchPersona(sid: String, personaId: String): JsonObject =
        api.postJson("/api/personas/switch", buildJsonObject { put("session_id", sid); put("persona", "persona:" + personaId.removePrefix("persona:")) }).jsonOrEmpty()

    /** `POST /api/plans/{id}/drop {}` → `{plan}` (src/plans/routes.py:104): Drop from the plan view (plans/view.js:253). */
    suspend fun dropPlan(planId: String): JsonObject = api.postJson("/api/plans/$planId/drop", buildJsonObject { }).jsonOrEmpty()
}

/**
 * The Background tab's rows from status records (pure, JVM-tested): helpers waiting for you (`needs_you`), other
 * live helpers (`running`), wakeups (`waiting`). Row fields as the tab reads them (id, session_id, label / note,
 * status, current, rounds, loop_text, when_text = the record's words, chat = that chat's turn title when live).
 */
object BackgroundRecords {
    private fun helperStatus(state: String): String = when (state) {
        "running", "preparing" -> "running"
        "queued", "paused" -> state
        else -> "waiting"
    }

    fun shape(records: List<dev.outis.app.feature.status.StatusRecord>): JsonObject {
        val chats = records.filter { it.kind == "chat_turn" && it.title.isNotBlank() }.associate { it.id to it.title }
        val live = records.filter { it.isLive() && !it.sessionId.isNullOrBlank() }
        fun row(r: dev.outis.app.feature.status.StatusRecord, fill: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit) = buildJsonObject {
            put("id", r.id)
            put("session_id", r.sessionId)
            chats[r.sessionId]?.let { put("chat", it) }
            fill()
        }
        val helpers = live.filter { it.kind == "helper" }.map { r ->
            r to row(r) {
                if (r.title.isNotBlank()) put("label", r.title)
                put("status", helperStatus(r.state))
                if (r.state in setOf("paused", "waiting_you", "waiting")) put("why", r.text())
                r.steps?.current?.takeIf { it.isNotBlank() }?.let { put("current", it) }
                r.steps?.let { put("rounds", it.n) }
            }
        }
        val waiting = live.filter { it.kind == "wakeup" }.map { r ->
            row(r) {
                put("status", if (r.state == "paused") "paused" else r.state)
                if (r.title.isNotBlank()) put("note", r.title)
                r.detail.takeIf { it.isNotBlank() }?.let { put("loop_text", it) }
                put("when_text", r.text())
                put("kind", "wakeup")
            }
        }
        val needs = helpers.filter { it.first.state == "waiting_you" }.map { it.second }
        val running = helpers.filter { it.first.state != "waiting_you" }.map { it.second }
        return buildJsonObject {
            put("needs_you", JsonArray(needs))
            put("running", JsonArray(running))
            put("waiting", JsonArray(waiting))
            put("total", needs.size + running.size + waiting.size)
        }
    }
}
