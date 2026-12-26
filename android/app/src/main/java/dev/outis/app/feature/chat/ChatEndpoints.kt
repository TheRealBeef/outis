package dev.outis.app.feature.chat

import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.json.JsonObject

/**
 * The one client of the chat-scoped endpoints that several screens call (chat view, composer,
 * Automations). Chat rename is [OutisApi.renameSession].
 */
class ChatEndpoints(private val api: OutisApi) {

    private fun p(s: String) = s.encodeURLPathPart()

    /** `GET /api/autonomy/chat/{sid}`: plan_auto, plan_waiting, run_active, helpers, wakeups (src/agent/routes/autonomy.py:68, src/agent/autonomy.py:865). */
    suspend fun autonomyChat(sid: String): JsonObject = api.get("/api/autonomy/chat/${p(sid)}").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/wakeups/{wid}/cancel` → `{cancelled}` (src/agent/routes/autonomy.py:88-94). */
    suspend fun cancelWakeup(sid: String, wid: String): JsonObject =
        api.postJson("/api/autonomy/chat/${p(sid)}/wakeups/${p(wid)}/cancel").jsonOrEmpty()

    /** `POST /api/autonomy/chat/{sid}/wakeups/{wid}/restore`: Undo of a cancel (src/agent/routes/autonomy.py:96-102, src/agent/wakeups.py:622). */
    suspend fun restoreWakeup(sid: String, wid: String): JsonObject =
        api.postJson("/api/autonomy/chat/${p(sid)}/wakeups/${p(wid)}/restore").jsonOrEmpty()

    /** `POST /api/personas/handoff/{sid}/{marker}/undo` → `{persona:{id,name}}` (src/chat/routes/presets.py:370). */
    suspend fun undoHandoff(sid: String, markerId: String): JsonObject =
        api.postJson("/api/personas/handoff/${p(sid)}/${p(markerId)}/undo").jsonOrEmpty()
}
