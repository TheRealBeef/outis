package dev.outis.app.feature.wizards

import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** The chat wizard state of one chat (src/settings/wizards.py:548 `public_state`). */
data class ChatWizardState(
    val wizard: String,
    val title: String,
    val steps: List<Pair<String, String>>,
    val index: Int,
    val starterTitle: String? = null,
)

/** The wizard routes (src/settings/routes/wizards.py, prefix `/api/wizards`). */
class WizardApi(private val api: OutisApi) {
    private suspend fun json(path: String, params: Map<String, Any?> = emptyMap()): JsonElement = api.get(path, params).jsonElement()

    /** `GET /api/wizards` (src/settings/routes/wizards.py:29): every definition with Settings > Wizards' hidden flag and defaults. */
    suspend fun list(): List<WizardDef> = WizardParse.list(json("/api/wizards"))

    /** `GET /api/wizards/{id}` (src/settings/routes/wizards.py:63); 404 = no such wizard. */
    suspend fun definition(id: String): WizardDef =
        WizardParse.definition(json("/api/wizards/" + java.net.URLEncoder.encode(id, "UTF-8").replace("+", "%20")))
            ?: throw WizardError("No wizard called \"$id\".")

    /** `GET /api/wizards/state?session_id=` (src/settings/routes/wizards.py:42); null when the chat is in no wizard. */
    suspend fun state(sessionId: String): ChatWizardState? = parseState(json("/api/wizards/state", mapOf("session_id" to sessionId)))

    /**
     * `POST /api/wizards/state {session_id, wizard_id, active: true, starter?, answers?}` (src/settings/routes/wizards.py:47-61),
     * as chatWizard.js:136 `startChatWizard`. Only `runs_in: chat` wizards start (404 otherwise).
     */
    suspend fun start(sessionId: String, wizardId: String, answers: Answers? = null, starter: String? = null): ChatWizardState? =
        parseState(api.postJson("/api/wizards/state", startBody(sessionId, wizardId, answers, starter)).jsonElement())

    /** `POST /api/wizards/state {session_id, active: false}` (chatWizard.js:103 `stopChatWizard`): the chat stays. */
    suspend fun stop(sessionId: String) {
        api.postJson("/api/wizards/state", buildJsonObject { put("session_id", sessionId); put("active", false) })
    }

    companion object {
        fun startBody(sessionId: String, wizardId: String, answers: Answers?, starter: String?): JsonObject = buildJsonObject {
            put("session_id", sessionId)
            put("wizard_id", wizardId)
            put("active", true)
            if (starter != null) put("starter", starter)
            if (!answers.isNullOrEmpty()) put("answers", JsonObject(answers))
        }

        fun parseState(e: JsonElement): ChatWizardState? {
            val o = WizardJson.o(e) ?: return null
            if (!WizardJson.b(o, "active")) return null
            val steps = WizardJson.a(o["steps"]).mapNotNull { s ->
                val so = WizardJson.o(s) ?: return@mapNotNull null
                (WizardJson.s(so, "id") ?: return@mapNotNull null) to (WizardJson.s(so, "label") ?: "")
            }
            return ChatWizardState(
                wizard = WizardJson.s(o, "wizard").orEmpty(),
                title = WizardJson.s(o, "title").orEmpty(),
                steps = steps,
                index = WizardJson.s(o, "index")?.toIntOrNull() ?: 0,
                starterTitle = WizardJson.s(WizardJson.o(o["starter"]), "title")?.takeIf { it.isNotBlank() },
            )
        }
    }
}
