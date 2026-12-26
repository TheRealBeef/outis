package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import android.content.Context
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.feature.chat.cards.CardResume
import dev.outis.app.feature.chat.cards.CardsApi
import dev.outis.app.feature.workspace.ui.cacheName
import io.ktor.client.statement.bodyAsChannel
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import io.ktor.utils.io.jvm.javaio.copyTo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.io.File

// ── Topic page DTOs (src/research/store.py `_draft_dict` / `_source_dict` / `_change_dict`) ───

/** One draft of a topic (src/research/store.py:181-187). */
@Serializable
data class TopicDraft(
    val id: String,
    val number: Int = 0,
    @SerialName("doc_id") val docId: String? = null,
    val status: String = "",
    val format: String = "",
    val feedback: String? = null,
    @SerialName("parent_draft_id") val parentDraftId: String? = null,
    @SerialName("check_report") val checkReport: JsonObject? = null,
    @SerialName("created_at") val createdAt: String? = null,
    /** The style written in ("" = the format's own shape). */
    @SerialName("resolved_style") val resolvedStyle: String = "",
    /** What the agent picked for "auto" fields and why ({chosen, reason, by}); empty when nothing was auto. */
    @SerialName("agent_choice") val agentChoice: JsonObject? = null,
    /** The style asked for ("auto" = the agent picks); "Rewrite as" starts from the resolved one. */
    val style: String = "",
)

/** One source of a topic (src/research/store.py:190-199). */
@Serializable
data class TopicSource(
    val id: String,
    val kind: String = "",
    val url: String? = null,
    @SerialName("doc_id") val docId: String? = null,
    val title: String? = null,
    @SerialName("source_class") val sourceClass: String = "unknown",
    @SerialName("class_reasons") val classReasons: List<String> = emptyList(),
    val score: Int = 0,
    val included: Boolean = true,
    @SerialName("user_override") val userOverride: String? = null,
    val topic: String? = null,
    val published: String? = null,
    @SerialName("finding_count") val findingCount: Int = 0,
    @SerialName("agent_excluded") val agentExcluded: Boolean = false,
    @SerialName("agent_reason") val agentReason: String? = null,
    val revision: Int? = null,
) {
    /** projectHub.js `_sourceRow`: host without "www.". */
    val host: String get() = url?.takeIf { it.startsWith("http://", true) || it.startsWith("https://", true) }
        ?.substringAfter("://")?.substringBefore('/')?.substringBefore(':')?.removePrefix("www.").orEmpty()
    val displayTitle: String get() = title?.takeIf { it.isNotBlank() } ?: host.ifBlank { url?.takeIf { it.isNotBlank() } ?: if (kind == "library") "Library document" else "Upload" }
}

@Serializable
private data class SourceList(val sources: List<TopicSource> = emptyList())

/** One revision change (src/research/store.py:804-808). */
@Serializable
data class TopicChange(
    val id: Long,
    val change: String = "",
    val reason: String = "",
    val revision: Int? = null,
    val data: JsonObject? = null,
    val label: String = "",
    val reverted: Boolean = false,
) {
    /** projectHub.js `_renderRevisions`: the "Before:" claim of a revised finding. */
    val before: String get() = if (change != "revise_finding") "" else
        ((data?.get("before") as? JsonObject)?.get("claim") as? JsonPrimitive)?.contentOrNull.orEmpty()
    val text: String get() = "${CHANGE_LABELS[change] ?: change}: " + label.ifBlank {
        listOf("title", "claim").firstNotNullOfOrNull { (data?.get(it) as? JsonPrimitive)?.contentOrNull }.orEmpty()
    }
}

@Serializable
private data class ChangeList(val changes: List<TopicChange> = emptyList())

/** A follow-up proposal: a draft card payload (src/agent/draft_cards/cards.py:592 `public_payload`). Fields loose. */
data class Proposal(val raw: JsonObject) {
    private fun s(k: String) = (raw[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
    val draftId: String get() = s("draft_id")
    val digest: String get() = s("args_digest")
    val objectType: String get() = s("object_type").ifBlank { "other" }
    val status: String get() = s("status")
    val title: String get() = s("title").ifBlank { s("label") }
    val label: String get() = s("label")
    val pending: Boolean get() = status == "pending"
    val untrusted: Boolean get() = (raw["untrusted_seen"] as? JsonPrimitive)?.booleanOrNull == true
    /** `fields` rows (label, value) shown as plain text (agent/draftCard.js `_fieldRows`). */
    val fields: List<Pair<String, String>> get() = (raw["fields"] as? JsonArray).orEmpty().mapNotNull { f ->
        val o = f as? JsonObject ?: return@mapNotNull null
        val l = (o["label"] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
        l to ((o["value"] as? JsonPrimitive)?.contentOrNull ?: o["value"]?.toString().orEmpty())
    }
    /** Editable form (agent/draftCard.js `_inlineForm`): key, label, kind (text / long / bool / select), value, options. */
    val form: List<ProposalField> get() = (raw["form"] as? JsonArray).orEmpty().mapNotNull { f ->
        val o = f as? JsonObject ?: return@mapNotNull null
        val key = (o["key"] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
        val v = o["value"]
        ProposalField(
            key, (o["label"] as? JsonPrimitive)?.contentOrNull ?: key, (o["kind"] as? JsonPrimitive)?.contentOrNull ?: "text",
            if (v is JsonPrimitive && v !is JsonNull) v.contentOrNull.orEmpty() else "",
            (o["options"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
        )
    }
    val statusLabel: String get() = DRAFT_STATUS_LABEL[status] ?: status
}

data class ProposalField(val key: String, val label: String, val kind: String, val value: String, val options: List<String>)

/** A research automation watching a topic (projectApi.js `listWatches`). */
data class TopicWatch(val id: String, val name: String)

/** A wiki filing run (`/api/automations/notebook-runs/{id}`, src/automations/notebook_jobs.py). */
data class NotebookRun(val id: String, val status: String, val steps: List<String>, val pages: List<Pair<String, String>>, val notes: String, val error: String?, val undone: Boolean) {
    val active: Boolean get() = status == "queued" || status == "running"
    val undoable: Boolean get() = !active && !undone && pages.isNotEmpty()
    /** sandbox/notebookJobs.js `_popupHeadline` for kind "research". */
    val headline: String get() = when (status) {
        "error" -> "Adding research to the wiki failed"
        "partial" -> "Adding research to the wiki partly done"
        else -> "Adding research to the wiki finished"
    }
    /** sandbox/notebookJobs.js `_popupSummary`: "2 new, 1 changed". */
    val summary: String get() {
        val n = pages.groupingBy { it.first }.eachCount()
        return listOf("created" to "new", "updated" to "changed", "moved" to "moved", "removed" to "removed")
            .filter { (k, _) -> (n[k] ?: 0) > 0 }.joinToString(", ") { (k, w) -> "${n[k]} $w" }
    }

    companion object {
        fun parse(o: JsonObject?): NotebookRun? {
            o ?: return null
            fun s(obj: JsonObject?, k: String) = (obj?.get(k) as? JsonPrimitive)?.contentOrNull
            val d = o["details"] as? JsonObject
            val rep = d?.get("report") as? JsonObject
            return NotebookRun(
                id = s(o, "id").orEmpty(),
                status = s(o, "status").orEmpty(),
                steps = (d?.get("steps") as? JsonArray).orEmpty().mapNotNull { s(it as? JsonObject, "text") },
                pages = (rep?.get("pages") as? JsonArray).orEmpty().mapNotNull { p ->
                    val po = p as? JsonObject ?: return@mapNotNull null
                    s(po, "change").orEmpty() to (s(po, "title") ?: s(po, "path")).orEmpty()
                },
                notes = s(rep, "notes").orEmpty(),
                error = s(o, "error") ?: s(d, "error"),
                undone = d?.get("undo").let { it != null && it !is JsonNull },
            )
        }
    }
}

/** projectHub.js CHANGE_LABELS. */
val CHANGE_LABELS = mapOf("exclude_source" to "Removed source", "drop_finding" to "Dropped finding", "revise_finding" to "Revised finding")

/** projectApi.js SOURCE_CLASS_LABELS (order kept). */
val SOURCE_CLASS_LABELS = linkedMapOf(
    "primary" to "Primary", "academic" to "Academic", "secondary" to "Secondary", "news" to "News",
    "commercial_vendor" to "Vendor", "forum" to "Forum", "ai_slop" to "AI slop", "own_document" to "Own document", "unknown" to "Unknown",
)

/** projectApi.js SOURCE_CLASS_WEIGHTS (mirrors RESEARCH_SOURCE_CLASS_WEIGHTS, src/constants.py). */
val SOURCE_CLASS_WEIGHTS = mapOf(
    "primary" to 90, "academic" to 90, "own_document" to 80, "news" to 70, "secondary" to 60,
    "forum" to 45, "commercial_vendor" to 35, "ai_slop" to 10, "unknown" to 40,
)

/** projectApi.js FORMAT_LABELS. */
val FORMAT_LABELS = linkedMapOf(
    "full_report" to "Full report", "classic" to "Classic report", "literature_review" to "Literature review", "brief" to "Brief", "decision_memo" to "Decision memo", "comparison_table" to "Comparison table",
    "checklist" to "Checklist", "faq" to "FAQ", "digest" to "Digest", "slide_outline" to "Slide outline",
    "auto" to "Agent decides",
)

/** projectApi.js STYLE_LABELS (RESEARCH_STYLES; "auto" = the agent picks after the findings). */
val STYLE_LABELS = linkedMapOf(
    "analytical" to "Analytical", "narrative" to "Narrative", "argument" to "Argument", "comparative" to "Comparative",
    "technical" to "Technical", "briefing" to "Briefing", "auto" to "Agent decides",
)

/** projectApi.js DOC_KIND_LABELS. */
val DOC_KIND_LABELS = mapOf(
    "brief" to "Brief", "sources" to "Sources", "findings" to "Findings", "outline" to "Outline", "log" to "Log",
    "draft" to "Draft", "final" to "Final", "summary" to "Summary",
)

/** projectHub.js PROPOSAL_TYPE_LABELS. */
val PROPOSAL_TYPE_LABELS = mapOf(
    "tasks" to "Tasks", "task" to "Tasks", "skills" to "Skills", "skill" to "Skills", "memories" to "Memories", "memory" to "Memories",
    "automations" to "Automations", "automation" to "Automations", "entities" to "Entities", "entity" to "Entities",
)

/** agent/draftCard.js STATUS_LABEL. */
val DRAFT_STATUS_LABEL = mapOf(
    "pending" to "Not saved", "saving" to "Saving", "saved" to "Saved", "discarded" to "Discarded", "expired" to "Expired", "failed" to "Failed",
)

/** projectHub.js WATCH_FREQ / WATCH_DELIVERY / WATCH_PHRASE. */
val WATCH_FREQ = listOf("daily" to "Every day", "weekly" to "Every Monday", "monthly" to "On the 1st of each month")
val WATCH_DELIVERY = listOf("session" to "Outis (Automations chat)", "app" to "Outis app", "email" to "Email")
private val WATCH_PHRASE = mapOf("daily" to "daily", "weekly" to "every mon", "monthly" to "monthly 1")

/** projectApi.js REVISE_DEFAULT_ROUNDS (no client maximum: the server caps rounds by research_rounds_max). */
const val REVISE_DEFAULT_ROUNDS = 2

/** Pure topic-page logic (unit-tested). */
object TopicLogic {
    /** projectHub.js `_currentDraft`: the current one, else the newest finished. */
    fun currentDraft(p: ResearchProject): TopicDraft? =
        p.drafts.firstOrNull { it.id == p.currentDraftId } ?: p.drafts.filter { it.status == "done" }.maxByOrNull { it.number }

    /** projectApi.js `choiceLine`: "Agent chose: narrative, medium, 4 sections - because ..." ("" for none). */
    fun choiceLine(d: TopicDraft?): String {
        val c = d?.agentChoice ?: return ""
        val chosen = c["chosen"] as? JsonObject ?: return ""
        fun s(k: String) = (chosen[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val parts = listOfNotNull(
            s("format").takeIf { it.isNotBlank() }?.let { FORMAT_LABELS[it] ?: it },
            s("style").takeIf { it.isNotBlank() }?.let { STYLE_LABELS[it] ?: it },
            s("length").takeIf { it.isNotBlank() },
            s("sections").toDoubleOrNull()?.toInt()?.takeIf { it > 0 }?.let { "$it sections" },
        )
        if (parts.isEmpty()) return ""
        val why = (c["reason"] as? JsonPrimitive)?.contentOrNull.orEmpty().trim()
        return "Agent chose: " + parts.joinToString(", ") + if (why.isNotEmpty()) " - because " + why.replaceFirstChar { it.lowercase() } else ""
    }

    /** Output-tab notes from a draft's check report (projectHub.js `_renderOutput`). */
    fun checkNotes(d: TopicDraft?): List<String> {
        val c = d?.checkReport ?: return emptyList()
        val out = mutableListOf<String>()
        (c["unsupported"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt()?.takeIf { it > 0 }?.let { out += "$it claim${if (it == 1) "" else "s"} without a source" }
        (c["words"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt()?.let { out += "$it words" }
        ((c["quality"] as? JsonObject)?.get("notes") as? JsonArray)?.forEach { n ->
            (n as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull?.takeIf { it.isNotBlank() }?.let { out += it }
        }
        return out
    }

    /** Sources-tab filter (projectHub.js `_renderSources`): all, a class, "excluded" or "removed". */
    fun filterSources(all: List<TopicSource>, filter: String): List<TopicSource> = all.filter { s ->
        when (filter) {
            "all" -> true
            "excluded" -> !s.included
            "removed" -> s.agentExcluded
            else -> s.sourceClass == filter
        }
    }

    /** The filter chips: (key, label, count), only non-empty ones, in the web's order. */
    fun sourceChips(all: List<TopicSource>): List<Triple<String, String, Int>> {
        val out = mutableListOf(Triple("all", "All", all.size))
        val counts = all.groupingBy { it.sourceClass }.eachCount()
        SOURCE_CLASS_LABELS.forEach { (k, l) -> counts[k]?.let { out += Triple(k, l, it) } }
        all.count { !it.included }.takeIf { it > 0 }?.let { out += Triple("excluded", "Excluded", it) }
        all.count { it.agentExcluded }.takeIf { it > 0 }?.let { out += Triple("removed", "Removed by revision", it) }
        return out
    }

    /** Revisions newest first (projectHub.js `_renderRevisions`). */
    fun byRevision(changes: List<TopicChange>): List<Pair<Int, List<TopicChange>>> =
        changes.groupBy { it.revision ?: 0 }.entries.sortedByDescending { it.key }.map { it.key to it.value }

    /** Proposals grouped by object type in first-seen order (projectHub.js `_renderProposals`). */
    fun groupProposals(list: List<Proposal>): List<Pair<String, List<Proposal>>> {
        val m = LinkedHashMap<String, MutableList<Proposal>>()
        list.forEach { m.getOrPut(it.objectType) { mutableListOf() }.add(it) }
        return m.map { it.key to it.value.toList() }
    }

    /** New-draft overrides: only the fields that differ from the topic's spec (projectHub.js `_newDraftDialog`). */
    fun draftOverrides(spec: JsonObject?, picked: Map<String, String>): JsonObject = buildJsonObject {
        picked.forEach { (k, v) ->
            val cur = (spec?.get(k) as? JsonPrimitive)?.contentOrNull.orEmpty()
            if (v.trim() != cur) put(k, v.trim())
        }
    }

    /** "Rewrite as" overrides (projectHub.js `_rewriteDialog`): the picked format / style / length, a blank
     * length = the format's own (left out). */
    fun rewriteOverrides(format: String, style: String, length: String): JsonObject = buildJsonObject {
        listOf("format" to format, "style" to style, "length" to length).forEach { (k, v) -> if (v.isNotBlank()) put(k, v.trim()) }
    }

    /** "Research more" rounds like the web (0 or more, default 2; the server caps them by research_rounds_max). */
    fun reviseRounds(text: String): Int = (text.trim().toIntOrNull() ?: REVISE_DEFAULT_ROUNDS).coerceAtLeast(0)

    /** Watch schedule text (projectHub.js `_watchTopic`): "every mon 08:00". */
    fun watchSchedule(freq: String, time: String): String = "${WATCH_PHRASE[freq] ?: "every mon"} ${time.ifBlank { "08:00" }}"

    /** HH:MM check for the Watch "At" field. */
    fun validTime(t: String): Boolean = Regex("^([01]\\d|2[0-3]):[0-5]\\d$").matches(t.trim())

    /** Word count of a document text (projectHub.js `_compareDialog`). */
    fun words(t: String): Int = t.split(Regex("\\s+")).count { it.isNotEmpty() }

    /** Draft file name for a Word export (projectHub.js `_downloadDocx`). */
    fun docxName(title: String): String = title.ifBlank { "research" }.replace(Regex("[\\\\/:*?\"<>|]+"), " ").trim().ifBlank { "research" } + ".docx"

    /** A topic with no source at all failed: link to the web search settings. */
    fun noSources(p: ResearchProject): Boolean {
        val sources = (p.spec?.get("sources") as? JsonPrimitive)?.contentOrNull
        return p.status == "error" && (p.counts?.sourcesIncluded ?: 0) == 0 && sources != "library"
    }
}

/** Topic page endpoints (src/research/routes.py, static/js/research/projectApi.js). */
class TopicApi(private val api: OutisApi) {
    private val p = "/api/research/projects"
    private fun seg(s: String) = s.encodeURLPathPart()

    /** `GET .../sources` (src/research/routes.py:1066). */
    suspend fun sources(id: String): List<TopicSource> =
        api.get("$p/${seg(id)}/sources").decode(SourceList.serializer()).sources

    /** `PATCH .../sources/{sid}` `{override}` or `{source_class}` (src/research/routes.py:1072). */
    suspend fun patchSource(id: String, sid: String, override: String?, setOverride: Boolean, sourceClass: String?): TopicSource? {
        val body = buildJsonObject {
            if (setOverride) { if (override == null) put("override", JsonNull) else put("override", override) }
            if (sourceClass != null) put("source_class", sourceClass)
        }
        return attempt { api.patchJson("$p/${seg(id)}/sources/${seg(sid)}", body).decode(TopicSource.serializer()) }.getOrNull()
    }

    /** `POST .../sources/{sid}/restore` (src/research/routes.py:1147). */
    suspend fun restoreSource(id: String, sid: String) { api.postJson("$p/${seg(id)}/sources/${seg(sid)}/restore") }

    /** `GET .../changes` (src/research/routes.py:1131). */
    suspend fun changes(id: String): List<TopicChange> =
        api.get("$p/${seg(id)}/changes").decode(ChangeList.serializer()).changes

    /** `POST .../changes/{eid}/revert` (src/research/routes.py:1137). */
    suspend fun revert(id: String, eventId: Long) { api.postJson("$p/${seg(id)}/changes/$eventId/revert") }

    /** `GET .../proposals` (src/research/routes.py:1183). */
    suspend fun proposals(id: String): List<Proposal> {
        val o = api.get("$p/${seg(id)}/proposals").jsonElement() as? JsonObject
        return (o?.get("proposals") as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.let(::Proposal) }
    }

    /**
     * A proposal's Save / Discard / edited Save through the draft card route (src/agent/routes/drafts.py:83-115):
     * session = the topic id (projectHub.js `_renderProposals`).
     */
    suspend fun resolve(projectId: String, pr: Proposal, decision: String, args: JsonObject? = null): Proposal? {
        val out = CardsApi(api).resolveDraft(pr.draftId, CardResume.draftResolveBody(projectId, decision, pr.digest, args = args))
        return (out["draft"] as? JsonObject ?: out).takeIf { it["draft_id"] != null }?.let(::Proposal)
    }

    /** `POST .../drafts {spec, feedback, from_draft_id, use_comments}` (src/research/routes.py:1100). */
    suspend fun newDraft(id: String, overrides: JsonObject, feedback: String, fromDraftId: String?, useComments: Boolean) {
        api.postJson("$p/${seg(id)}/drafts", buildJsonObject {
            put("spec", overrides); put("feedback", feedback); put("use_comments", useComments)
            if (!fromDraftId.isNullOrBlank()) put("from_draft_id", fromDraftId)
        })
    }

    /** `POST .../revise {feedback, rounds, cleanup, new_draft}` -> `{revision}` (src/research/routes.py:1116). */
    suspend fun revise(id: String, feedback: String, rounds: Int, cleanup: Boolean, newDraft: Boolean): Int? {
        val o = api.postJson("$p/${seg(id)}/revise", buildJsonObject {
            put("feedback", feedback); put("rounds", rounds); put("cleanup", cleanup); put("new_draft", newDraft)
        }).jsonElement() as? JsonObject
        return (o?.get("revision") as? JsonPrimitive)?.contentOrNull?.toIntOrNull()
    }

    /** Automations watching this topic: `GET /api/automations` filtered on `research_watch.project_id` (projectApi.js `listWatches`). */
    suspend fun watches(id: String): List<TopicWatch> {
        val o = api.get("/api/automations").jsonElement() as? JsonObject
        return (o?.get("automations") as? JsonArray).orEmpty().mapNotNull { t ->
            val to = t as? JsonObject ?: return@mapNotNull null
            val w = to["research_watch"] as? JsonObject ?: return@mapNotNull null
            if ((w["project_id"] as? JsonPrimitive)?.contentOrNull != id) return@mapNotNull null
            TopicWatch((to["id"] as? JsonPrimitive)?.contentOrNull.orEmpty(), (to["name"] as? JsonPrimitive)?.contentOrNull ?: "an automation")
        }
    }

    /** "Watch": `POST /api/automations {automation_type:research, watch_project, trigger_type:schedule, schedule_text, output_target}` (src/automations/routes/automations.py:103-140). */
    suspend fun watch(id: String, freq: String, time: String, deliver: String): String {
        val o = api.postJson("/api/automations", buildJsonObject {
            put("automation_type", "research"); put("watch_project", id); put("trigger_type", "schedule")
            put("schedule_text", TopicLogic.watchSchedule(freq, time)); put("output_target", deliver)
        }).jsonElement() as? JsonObject
        val name = (o?.get("name") as? JsonPrimitive)?.contentOrNull
        return name ?: "topic watch"
    }

    /** "Add to wiki" / "Update wiki": `POST /api/automations/notebook-runs {kind:research, params:{project_id, focus}}` (src/automations/routes/automations.py:1563; sandbox/notebookJobs.js `fileResearch`). */
    suspend fun fileToWiki(id: String): String? {
        val o = api.postJson("/api/automations/notebook-runs", buildJsonObject {
            put("kind", "research"); put("params", buildJsonObject { put("project_id", id); put("focus", "") })
        }).jsonElement() as? JsonObject
        return (o?.get("run_id") as? JsonPrimitive)?.contentOrNull
    }

    /** `GET /api/automations/notebook-runs/{id}` (src/automations/routes/automations.py:1593). */
    suspend fun notebookRun(runId: String): NotebookRun? =
        NotebookRun.parse((api.get("/api/automations/notebook-runs/${seg(runId)}").jsonElement() as? JsonObject)?.get("run") as? JsonObject)

    /** `POST /api/automations/notebook-runs/{id}/undo` (src/automations/routes/automations.py:1601). */
    suspend fun undoNotebookRun(runId: String): NotebookRun? =
        NotebookRun.parse((api.postJson("/api/automations/notebook-runs/${seg(runId)}/undo").jsonElement() as? JsonObject)?.get("run") as? JsonObject)

    /** Running "research" filing runs of this topic (sandbox/notebookJobs.js `activeRuns` + projectHub.js `_showWikiRuns`). */
    suspend fun activeWikiRuns(id: String): List<String> {
        val o = api.get("/api/automations/notebook-runs", mapOf("limit" to 20)).jsonElement() as? JsonObject
        return (o?.get("runs") as? JsonArray).orEmpty().mapNotNull { r ->
            val ro = r as? JsonObject ?: return@mapNotNull null
            val st = (ro["status"] as? JsonPrimitive)?.contentOrNull
            val pid = (((ro["details"] as? JsonObject)?.get("research") as? JsonObject)?.get("project_id") as? JsonPrimitive)?.contentOrNull
            if ((ro["kind"] as? JsonPrimitive)?.contentOrNull == "research" && pid == id && (st == "queued" || st == "running"))
                (ro["id"] as? JsonPrimitive)?.contentOrNull else null
        }
    }

    /** Word export: `POST /api/document/{id}/export-docx {}` into the share cache (src/documents/routes/documents.py:1284; projectApi.js `exportDocx`). */
    suspend fun exportDocx(context: Context, docId: String, name: String): File {
        val resp = api.postJson("/api/document/${seg(docId)}/export-docx", buildJsonObject { })
        val file = File(File(context.cacheDir, "share").apply { mkdirs() }, cacheName(name))
        withContext(Dispatchers.IO) { file.outputStream().use { out -> resp.bodyAsChannel().copyTo(out) } }
        return file
    }

    /** `PUT /api/research/presets/{name} {spec}` (src/research/routes.py:1195). */
    suspend fun savePreset(name: String, spec: JsonObject) { api.putJson("/api/research/presets/${seg(name)}", buildJsonObject { put("spec", spec) }) }

    /** `DELETE /api/research/presets/{name}` (src/research/routes.py:1205). */
    suspend fun deletePreset(name: String) { api.delete("/api/research/presets/${seg(name)}") }

    /** "Tidy now" is a housekeeping run of `research_tidy` (projectHub.js:157-169). */
    val tidyAction: String get() = "research_tidy"

    /** The Visual report HTML (`GET /api/research/report/{sid}`, src/research/routes.py:371). */
    suspend fun reportHtml(sessionId: String): String = api.get("/api/research/report/${seg(sessionId)}").bodyAsText()

    /** A topic draft as the visual report (src/documents/routes/documents.py `document_visual_report`). */
    suspend fun draftReportHtml(docId: String): String = api.get("/api/document/${seg(docId)}/visual-report?app=1").bodyAsText()


    /** Settings spec choices for [key] (`GET /api/auth/settings/specs`, src/settings/schema.py): (value, label) and its default. */
    suspend fun settingChoices(keys: List<String>): Map<String, Pair<List<Choice>, String?>> {
        val root = api.get("/api/auth/settings/specs").jsonElement() as? JsonObject
        val specs = root?.get("specs") as? JsonObject
        return keys.associateWith { k ->
            val spec = specs?.get(k) as? JsonObject
            parseChoices(spec?.get("choices")) to (spec?.get("default") as? JsonPrimitive)?.contentOrNull
        }
    }
}

/** A JsonPrimitive's string or null; used where the topic spec is read. */
internal fun JsonObject?.str(k: String): String? = (this?.get(k) as? JsonPrimitive)?.contentOrNull

internal fun JsonElement?.prim(): String? = (this as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull

/** A run's sources as (title, url) (the stored research JSON `sources`, src/research/routes.py:471). */
fun runSources(sources: List<JsonElement>): List<Pair<String, String>> = sources.mapNotNull { e ->
    val o = e as? JsonObject ?: return@mapNotNull null
    val url = o.str("url").orEmpty()
    val title = o.str("title")?.takeIf { it.isNotBlank() } ?: url
    if (title.isBlank()) null else title to url
}
