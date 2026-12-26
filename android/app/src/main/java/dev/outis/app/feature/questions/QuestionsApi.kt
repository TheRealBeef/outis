package dev.outis.app.feature.questions

import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonOrEmpty
import io.ktor.http.encodeURLPathPart

/** `/api/questions` (server src/questions/routes.py). Errors 404 / 409 carry the server's words. */
class QuestionsApi(private val api: OutisApi) {
    /** [status]: open | all | a comma list. */
    suspend fun list(sessionId: String? = null, projectId: String? = null, status: String = "open"): List<QuestionCard> =
        QuestionCards.list(api.get("/api/questions", mapOf("session_id" to sessionId, "project_id" to projectId, "status" to status)).jsonOrEmpty())

    suspend fun get(id: String): QuestionCard? = QuestionCards.parse(api.get("/api/questions/${id.encodeURLPathPart()}").jsonOrEmpty())

    suspend fun answer(id: String, answers: QAnswers): QuestionCard? =
        QuestionCards.parse(api.postJson("/api/questions/${id.encodeURLPathPart()}/answer", QuestionCards.answerBody(answers)).jsonOrEmpty())

    suspend fun answerText(id: String, text: String): QuestionCard? =
        QuestionCards.parse(api.postJson("/api/questions/${id.encodeURLPathPart()}/answer", QuestionCards.textBody(text)).jsonOrEmpty())

    suspend fun dismiss(id: String, skip: Boolean = false): QuestionCard? =
        QuestionCards.parse(api.postJson("/api/questions/${id.encodeURLPathPart()}/dismiss", QuestionCards.dismissBody(skip)).jsonOrEmpty())
}
