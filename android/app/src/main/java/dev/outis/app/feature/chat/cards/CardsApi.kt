package dev.outis.app.feature.chat.cards

import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonOrEmpty
import io.ktor.http.HttpMethod
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Thrown on 409 CARD_CHANGED (src/agent/draft_cards/cards.py:1151-1158): reload the card and let the user look again. */
class CardChangedException(message: String) : Exception(message)

/** Card endpoints. Each cites its route. */
class CardsApi(private val api: OutisApi) {

    /** `POST /api/drafts/{id}/resolve` (src/agent/routes/drafts.py:82-113) → updated draft payload. */
    suspend fun resolveDraft(draftId: String, body: JsonObject): JsonObject = try {
        api.postJson("/api/drafts/$draftId/resolve", body).jsonOrEmpty()
    } catch (e: ApiException) {
        if (e.status == 409) throw CardChangedException(e.message ?: "This card changed since you saw it: review it again.") else throw e
    }

    /** `GET /api/drafts/{id}` (src/agent/routes/drafts.py) → payload with `stale`. */
    suspend fun draft(draftId: String): JsonObject = api.get("/api/drafts/$draftId").jsonOrEmpty()

    /** `POST /api/drafts/{id}/undo {session_id}`. */
    suspend fun undoDraft(draftId: String, sid: String): JsonObject =
        api.postJson("/api/drafts/$draftId/undo", buildJsonObject { put("session_id", sid) }).jsonOrEmpty()

    /** `GET /api/plans/{id}` → card (src/plans/routes.py:46). */
    suspend fun plan(planId: String): JsonObject = api.get("/api/plans/$planId").jsonOrEmpty()

    /** `POST /api/plans/{id}/approve {session_id}` → `{plan}` (src/plans/routes.py:70). */
    suspend fun approvePlan(planId: String, sid: String): JsonObject =
        api.postJson("/api/plans/$planId/approve", buildJsonObject { put("session_id", sid) }).jsonOrEmpty()

    /** `POST /api/plans/{id}/drop {}` → `{plan}` (src/plans/routes.py:104). */
    suspend fun dropPlan(planId: String): JsonObject = api.postJson("/api/plans/$planId/drop", buildJsonObject { }).jsonOrEmpty()

    /** `POST /api/plans/{id}/note` → `{plan, page:{id, path}}` (src/plans/routes.py:195). */
    suspend fun planNote(planId: String): JsonObject = api.postJson("/api/plans/$planId/note").jsonOrEmpty()

    /** `POST /api/plans/{id}/change` (src/plans/routes.py:123). */
    suspend fun answerPlanChange(planId: String, body: JsonObject): JsonObject = api.postJson("/api/plans/$planId/change", body).jsonOrEmpty()

    /** `POST /api/plans/{id}/change/undo` (src/plans/routes.py:158). */
    suspend fun undoPlanChange(planId: String): JsonObject = api.postJson("/api/plans/$planId/change/undo", buildJsonObject { }).jsonOrEmpty()

    /** `POST /api/personas/handoff/{sid}/{marker}/undo` → `{persona}` (src/chat/routes/presets.py:370). */
    suspend fun undoHandoff(sid: String, markerId: String): JsonObject = dev.outis.app.feature.chat.ChatEndpoints(api).undoHandoff(sid, markerId)

    /** `GET /api/session/{sid}/outside-content` → `{outside_content, at, sources}` (src/trust/taint.py:225-235). */
    suspend fun outsideContent(sid: String): JsonObject = api.get("/api/session/$sid/outside-content").jsonOrEmpty()

    /** `GET /api/session/{sid}/summaries` → `{draft:{id, content}}` (recap card, static/js/chat/summaries.js:101-197). */
    suspend fun summaries(sid: String): JsonObject = api.get("/api/session/$sid/summaries").jsonOrEmpty()
    suspend fun useSummary(sid: String, id: String): JsonObject = api.postJson("/api/session/$sid/summaries/$id/use").jsonOrEmpty()
    suspend fun dismissSummary(sid: String, id: String): JsonObject = api.postJson("/api/session/$sid/summaries/$id/dismiss").jsonOrEmpty()
    suspend fun editSummary(sid: String, id: String, content: String): JsonObject =
        api.send(HttpMethod.Put, "/api/session/$sid/summaries/$id", buildJsonObject { put("content", content) }).jsonOrEmpty()
}
