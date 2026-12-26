package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.StreamEvent
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.mapNotNull
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

// ── DTOs (shapes: src/research/routes.py, src/research/contract.py) ───

/** One row of `GET /api/research/active` (src/research/routes.py:261-284). */
@Serializable
data class ActiveResearch(
    @SerialName("session_id") val sessionId: String,
    val query: String = "",
    val status: String = "running",
    val progress: JsonObject? = null,
    @SerialName("started_at") val startedAt: Double = 0.0,
    val category: String? = null,
    val mode: String? = null,
    @SerialName("project_id") val projectId: String? = null,
)

@Serializable
data class ActiveList(val active: List<ActiveResearch> = emptyList())

/** One row of `GET /api/research/library` (src/research/routes.py:414-469). */
@Serializable
data class ResearchItem(
    val id: String,
    val query: String = "",
    val category: String = "",
    val mode: String = "research",
    @SerialName("source_count") val sourceCount: Int = 0,
    val status: String = "done",
    @SerialName("stopped_reason") val stoppedReason: String? = null,
    val duration: JsonElement? = null,
    val rounds: JsonElement? = null,
    @SerialName("started_at") val startedAt: Double = 0.0,
    @SerialName("completed_at") val completedAt: Double = 0.0,
    val archived: Boolean = false,
    val thumbnail: String = "",
) {
    val durationText: String get() = (duration as? JsonPrimitive)?.contentOrNull.orEmpty()
    /** Saved report to open: finished, or stopped early with a partial. */
    val hasReport: Boolean get() = status == "done" || status == STOPPED
}

/** Run status: stalled / crashed part-way, partial report saved (src/research/handler.py `_persist_partial`). */
internal const val STOPPED = "stopped"

/** "Stopped early: <reason>" (web jobs.js `stoppedLabel`). */
internal fun stoppedLabel(reason: String?): String =
    reason?.trim()?.takeIf { it.isNotEmpty() }?.let { "Stopped early: $it" } ?: "Stopped early"

@Serializable
data class ResearchLibrary(val research: List<ResearchItem> = emptyList(), val total: Int = 0)

/** `POST /api/research/result-peek/{sid}` (src/research/routes.py:738-779); sources kept loose. */
@Serializable
data class ResearchResult(
    val result: String? = null,
    val sources: List<JsonElement> = emptyList(),
    val category: String? = null,
    val mode: String? = null,
)

/** `GET /api/research/detail/{sid}`: the stored research JSON (src/research/routes.py:471-485); only what the app shows. */
@Serializable
data class ResearchDetail(
    val query: String = "",
    val result: String? = null,
    val status: String? = null,
    @SerialName("stopped_reason") val stoppedReason: String? = null,
    val category: String? = null,
    val sources: List<JsonElement> = emptyList(),
    val stats: Map<String, JsonElement> = emptyMap(),
    @SerialName("completed_at") val completedAt: Double = 0.0,
    val archived: Boolean = false,
    @SerialName("raw_findings") val rawFindings: List<JsonElement> = emptyList(),
) {
    val statsLine: String get() = stats.entries.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() }?.let { "$k: $it" } }.joinToString(" · ")
}

/** One question of a round (src/research/contract.py `Question`). */
@Serializable
data class ResearchQuestion(
    val id: String,
    val text: String = "",
    val why: String = "",
    val options: List<String> = emptyList(),
    val default: String = "",
)

/** src/research/contract.py `QuestionRound`. Pending while [answeredAt] is null and not [skipped]. */
@Serializable
data class QuestionRound(
    val round: Int = 1,
    val questions: List<ResearchQuestion> = emptyList(),
    val answers: Map<String, String> = emptyMap(),
    val skipped: Boolean = false,
    @SerialName("answered_at") val answeredAt: String? = null,
) {
    val pending: Boolean get() = !skipped && answeredAt == null && questions.isNotEmpty()
}

@Serializable
data class ProjectDocRef(
    @SerialName("doc_id") val docId: String,
    val kind: String = "",
    val title: String = "",
    @SerialName("read_only") val readOnly: Boolean = false,
    val archived: Boolean = false,
)

@Serializable
data class ProjectCounts(
    val sources: Int = 0,
    @SerialName("sources_included") val sourcesIncluded: Int = 0,
    val findings: Int = 0,
    val drafts: Int = 0,
    @SerialName("pending_proposals") val pendingProposals: Int = 0,
    val changes: Int = 0,
    @SerialName("open_comments") val openComments: Int = 0,
)

/** A research topic (project): `ProjectSummaryOut` / `ProjectOut` (src/research/contract.py:136-175, src/research/store.py:171-266). */
@Serializable
data class ResearchProject(
    val id: String,
    val title: String = "",
    val question: String = "",
    val status: String = "draft",
    val phase: String? = null,
    val pinned: Boolean = false,
    val archived: Boolean = false,
    val format: String = "",
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
    @SerialName("finished_at") val finishedAt: String? = null,
    @SerialName("spec_text") val specText: String? = null,
    val questions: List<QuestionRound> = emptyList(),
    @SerialName("current_draft_id") val currentDraftId: String? = null,
    val docs: List<ProjectDocRef> = emptyList(),
    val counts: ProjectCounts? = null,
    @SerialName("run_id") val runId: String? = null,
    val error: String? = null,
    val drafts: List<TopicDraft> = emptyList(),
    val spec: JsonObject? = null,
    /** The topic's wiki index page (src/research/store.py:267). */
    @SerialName("notebook_path") val notebookPath: String? = null,
    /** The editable report page in the wiki (src/research/store.py:269). */
    @SerialName("report_path") val reportPath: String? = null,
    /** `{pages, at}` once filed into the wiki (src/research/store.py:275). */
    @SerialName("wiki_filed") val wikiFiled: JsonObject? = null,
    @SerialName("tidied_at") val tidiedAt: String? = null,
) {
    val displayTitle: String get() = title.ifBlank { question }.ifBlank { "Untitled research" }
    /** projectApi.js LIVE_STATUSES. */
    val live: Boolean get() = status == "running" || status == "writing"
    val pendingRound: QuestionRound? get() = questions.lastOrNull { it.pending }
}

/** One row of `GET /api/research/projects/{id}/findings` (src/research/routes.py:1085-1097, src/research/store.py list_findings). */
@Serializable
data class ResearchFinding(
    val id: String,
    val claim: String = "",
    val quote: String = "",
    val topic: String? = null,
    val status: String = "",
    @SerialName("drop_reason") val dropReason: String? = null,
    val confidence: Double? = null,
    @SerialName("quote_verified") val quoteVerified: Boolean = false,
    val contradicts: List<JsonElement> = emptyList(),
) {
    val dropped: Boolean get() = status == "dropped"
}

@Serializable
data class FindingList(val findings: List<ResearchFinding> = emptyList())

/**
 * Findings grouped as the web's Findings tab shows them (projectHub.js:1004-1030): active ones by topic
 * ("General" when none), then the dropped ones that carry a reason.
 */
fun groupFindings(all: List<ResearchFinding>): Pair<List<Pair<String, List<ResearchFinding>>>, List<ResearchFinding>> {
    val active = all.filter { !it.dropped }
    val byTopic = LinkedHashMap<String, MutableList<ResearchFinding>>()
    active.forEach { f -> byTopic.getOrPut(f.topic?.takeIf { it.isNotBlank() } ?: "General") { mutableListOf() }.add(f) }
    return byTopic.map { it.key to it.value.toList() } to all.filter { it.dropped && !it.dropReason.isNullOrBlank() }
}

/**
 * The text "Copy report" puts on the clipboard (panel.js:1852-1866 `_copyResult`): `# query`, the report,
 * then raw findings and a Sources list when present.
 */
fun copyReportText(query: String, result: String, findings: List<JsonElement>, sources: List<JsonElement>): String {
    fun JsonElement.str(k: String) = ((this as? JsonObject)?.get(k) as? JsonPrimitive)?.contentOrNull.orEmpty()
    val sb = StringBuilder("# ").append(query).append("\n\n").append(result)
    if (findings.isNotEmpty()) {
        sb.append("\n\n---\n## Raw Findings\n")
        findings.forEach { f ->
            sb.append("\n### ").append(f.str("title").ifBlank { "Untitled" }).append("\nSource: ").append(f.str("url"))
                .append("\n").append(f.str("summary")).append("\n")
        }
    }
    val srcs = sources.filter { it.str("url").isNotBlank() }
    if (srcs.isNotEmpty()) {
        sb.append("\n\n---\n## Sources\n")
        sb.append(srcs.joinToString("\n") { s -> "- [${s.str("title").ifBlank { s.str("url") }}](${s.str("url")})" })
    }
    return sb.toString()
}

@Serializable
data class ProjectList(val projects: List<ResearchProject> = emptyList(), val total: Int = 0)

/** `GET /api/research/presets` (src/research/routes.py:1189-1193). */
@Serializable
data class ResearchPresets(
    val builtin: Map<String, JsonObject> = emptyMap(),
    val labels: Map<String, String> = emptyMap(),
    val user: Map<String, JsonObject> = emptyMap(),
)

/** `GET /api/model-endpoints` row (admin only; src/models/routes/models.py:2070). */
@Serializable
data class ModelEndpoint(
    val id: String,
    val name: String? = null,
    @SerialName("base_url") val baseUrl: String? = null,
    @SerialName("is_enabled") val isEnabled: Boolean = true,
    @SerialName("model_type") val modelType: String? = null,
    val models: List<String> = emptyList(),
)

data class Choice(val value: String, val label: String)

/** What the New form sends (static/js/research/panel.js:744-760, 896-910). */
data class NewResearch(
    val question: String,
    val maxRounds: Int = 0,
    val category: String = "",
    val searchProvider: String = "",
    val endpointId: String = "",
    val model: String = "",
    val preset: String = "",
    /** The Output spec (projectForm.js `readSpec`); [preset] is used when this is null. */
    val spec: JsonObject? = null,
)

/** Body of `POST /api/research/projects` as the web's _startProject builds it (panel.js:896-910). */
fun NewResearch.toProjectBody(): JsonObject = buildJsonObject {
    put("question", question.trim())
    putJsonObject("spec") {
        spec?.forEach { (k, v) -> put(k, v) }
        if (spec == null && preset.isNotBlank()) put("preset", preset)
        if (maxRounds > 0) put("max_rounds", maxRounds)
        if (searchProvider.isNotBlank()) put("search_provider", searchProvider)
        if (category.isNotBlank()) put("category", category)
    }
    if (endpointId.isNotBlank()) put("endpoint_id", endpointId)
    if (model.isNotBlank()) put("model", model)
}

/** Format choices of the New form (panel.js:424-430). */
val RESEARCH_FORMATS = listOf(
    Choice("", "Auto"), Choice("product", "Product"), Choice("comparison", "Compare"),
    Choice("howto", "How-to"), Choice("factcheck", "Fact-check"),
)

class ResearchApi(private val api: OutisApi) {
    /** `GET /api/research/active` (src/research/routes.py:261). */
    suspend fun active(): List<ActiveResearch> = api.get("/api/research/active").decode<ActiveList>().active

    /** `GET /api/research/library?sort=&search=&limit=` (src/research/routes.py:414). */
    suspend fun library(search: String = "", sort: String = "recent", limit: Int = 50): ResearchLibrary =
        api.get("/api/research/library", mapOf("sort" to sort, "limit" to limit, "search" to search.ifBlank { null })).decode()

    /** `POST /api/research/result-peek/{sid}` (src/research/routes.py:738). */
    suspend fun result(sessionId: String): ResearchResult =
        api.postJson("/api/research/result-peek/$sessionId").decode()

    /** `GET /api/research/detail/{sid}` (src/research/routes.py:471); 404 while a run is not saved yet. */
    suspend fun detail(sessionId: String): ResearchDetail = api.get("/api/research/detail/$sessionId").decode()

    /** `POST /api/research/cancel/{sid}` (src/research/routes.py:319). */
    suspend fun cancel(sessionId: String) { api.postJson("/api/research/cancel/$sessionId") }

    /** `DELETE /api/research/{sid}` → Trash, undo `{source:"research", id}` (src/research/routes.py:505-520). */
    suspend fun delete(sessionId: String) { api.delete("/api/research/$sessionId") }

    /** `POST /api/trash/{source}/{id}/restore` (src/data/routes/trash.py:66). */
    suspend fun restore(sessionId: String) { api.postJson("/api/trash/research/$sessionId/restore") }

    /** `POST /api/research/spinoff/{sid}` → `{session_id, name}`: follow-up chat (src/research/routes.py:781-926, web panel.js:1911-1950). */
    suspend fun spinoff(sessionId: String): String? {
        val o = api.postJson("/api/research/spinoff/$sessionId").jsonElement() as? JsonObject
        return o?.get("session_id")?.jsonPrimitive?.contentOrNull
    }

    /** `GET /api/research/projects?search=&archived=` (src/research/routes.py:1025). */
    suspend fun projects(search: String = "", archived: Boolean = false, pinned: Boolean = false, status: String? = null): ProjectList =
        api.get("/api/research/projects", mapOf("search" to search.ifBlank { null }, "archived" to archived, "limit" to 200,
            "pinned" to (if (pinned) true else null), "status" to status)).decode()

    /** `GET /api/research/projects/{id}` (src/research/routes.py:1037). */
    suspend fun project(id: String): ResearchProject = api.get("/api/research/projects/$id").decode()

    /** `POST /api/research/projects` → `{id, status, questions}` (src/research/routes.py:1003; web panel.js:896). */
    suspend fun createProject(req: NewResearch, title: String? = null): String? {
        val body = req.toProjectBody().let { b -> if (title == null) b else JsonObject(b + ("title" to JsonPrimitive(title))) }
        val o = api.postJson("/api/research/projects", body).jsonElement() as? JsonObject
        return o?.get("id")?.jsonPrimitive?.contentOrNull
    }

    /** `POST /api/research/projects/{id}/answers` `{round, answers}` or `{round, skip:true}` (src/research/routes.py:1058). */
    suspend fun answer(id: String, round: Int, answers: Map<String, String>, skip: Boolean) {
        api.postJson("/api/research/projects/$id/answers", buildJsonObject {
            put("round", round)
            if (skip) put("skip", true) else putJsonObject("answers") { answers.forEach { (k, v) -> put(k, v) } }
        })
    }

    /** `POST .../pin` / `.../archive` `{pinned|archived}` (src/research/routes.py:1167-1181). */
    suspend fun setPinned(id: String, pinned: Boolean) { api.postJson("/api/research/projects/$id/pin", buildJsonObject { put("pinned", pinned) }) }
    suspend fun setArchived(id: String, archived: Boolean) { api.postJson("/api/research/projects/$id/archive", buildJsonObject { put("archived", archived) }) }

    /** `POST /api/research/projects/{id}/cancel` (src/research/routes.py:1052). */
    suspend fun cancelProject(id: String) { api.postJson("/api/research/projects/$id/cancel") }

    /** `DELETE /api/research/projects/{id}`: rows deleted, documents to Trash (src/research/routes.py:1042, src/research/store.py:443). */
    suspend fun deleteProject(id: String) { api.delete("/api/research/projects/$id") }

    /** `GET /api/research/projects/{id}/findings?include_dropped=true` (src/research/routes.py:1085). */
    suspend fun findings(id: String): List<ResearchFinding> =
        api.get("/api/research/projects/$id/findings", mapOf("include_dropped" to true)).decode<FindingList>().findings

    /** `POST /api/research/projects/{id}/findings/{fid}/restore` (src/research/routes.py:1157). */
    suspend fun restoreFinding(id: String, findingId: String) { api.postJson("/api/research/projects/$id/findings/$findingId/restore") }

    /** `GET /api/research/presets` (src/research/routes.py:1189). */
    suspend fun presets(): ResearchPresets = api.get("/api/research/presets").decode()

    /** Search engine choices: `research_search_provider` spec of `GET /api/auth/settings/specs` (panel.js:930-948). */
    suspend fun searchProviders(): List<Choice> {
        val root = api.get("/api/auth/settings/specs").jsonElement() as? JsonObject
        return parseChoices(((root?.get("specs") as? JsonObject)?.get("research_search_provider") as? JsonObject)?.get("choices"))
    }

    /** The current values of settings [keys] (`GET /api/auth/settings`, src/app/routes/auth.py:976; specDefaults.js `loadValues`). */
    suspend fun settingValues(keys: List<String>): Map<String, String?> {
        val all = dev.outis.app.feature.settings.SettingsApi(api).values()
        return keys.associateWith { k -> (all[k] as? JsonPrimitive)?.contentOrNull }
    }

    /** Admin-only endpoint list for Host / Model (panel.js:963-1010); a 403 means "Default" only. */
    suspend fun endpoints(): List<ModelEndpoint> =
        attempt { api.get("/api/model-endpoints").decode<List<ModelEndpoint>>() }
            .getOrDefault(emptyList())
            .filter { it.isEnabled && (it.modelType ?: "llm").lowercase() == "llm" }

    /** Live progress `GET /api/research/stream/{sid}` (src/research/routes.py:680-736); see [ResearchProgress.parse]. */
    fun progress(sessionId: String): Flow<ResearchProgress> = api.stream("/api/research/stream/$sessionId").mapNotNull { ev ->
        when (ev) {
            is StreamEvent.Unknown -> ResearchProgress.parse(ev.raw)
            is StreamEvent.Error -> ResearchProgress(status = "error", final = true, error = ev.message)
            else -> null
        }
    }
}

internal fun parseChoices(el: JsonElement?): List<Choice> {
    val arr = el as? kotlinx.serialization.json.JsonArray ?: return emptyList()
    return arr.mapNotNull { c ->
        val o = c as? JsonObject ?: return@mapNotNull null
        val v = o["value"]?.jsonPrimitive?.contentOrNull ?: return@mapNotNull null
        if (v.isEmpty()) return@mapNotNull null
        Choice(v, o["label"]?.jsonPrimitive?.contentOrNull ?: v)
    }
}
