package dev.outis.app.feature.skills

import dev.outis.app.core.network.s
import dev.outis.app.core.network.o
import dev.outis.app.core.network.json
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** One skill as `GET /api/skills` lists it (src/skills/format.py:426-459 to_dict, plus stored keys). */
@Serializable
data class Skill(
    val id: String? = null,
    val name: String = "",
    val description: String? = null,
    val category: String? = null,
    val status: String? = null,
    val confidence: Double? = null,
    val source: String? = null,
    val owner: String? = null,
    val uses: Int = 0,
    @SerialName("last_used") val lastUsed: String? = null,
    val pinned: Boolean = false,
    @SerialName("audit_verdict") val auditVerdict: String? = null,
    @SerialName("from_outside") val fromOutside: Boolean = false,
    @SerialName("user_trusted") val userTrusted: Boolean = false,
    /** Sent back with "Mark trusted" (src/skills/routes.py:1959-1963, 2483-2486). */
    @SerialName("trust_key") val trustKey: String? = null,
    val tags: List<String> = emptyList(),
    @SerialName("saved_turns") val savedTurns: kotlinx.serialization.json.JsonElement? = null,
    val verdict: kotlinx.serialization.json.JsonElement? = null,
    @SerialName("updated_at") val updatedAt: kotlinx.serialization.json.JsonElement? = null,
    @SerialName("created_at") val createdAt: kotlinx.serialization.json.JsonElement? = null,
    val necessity: JsonObject? = null,
) {
    val key: String get() = name.ifBlank { id.orEmpty() }
    /** Read-only built-in: `source == "builtin"` without owner (src/skills/routes.py:2102). */
    val isBuiltin: Boolean get() = source == "builtin" && owner.isNullOrBlank()
    val isPublished: Boolean get() = status == "published"
    val isBinned: Boolean get() = status == "binned"
}

@Serializable
data class SkillList(val skills: List<Skill> = emptyList(), val count: Int = 0)

@Serializable
data class SkillMarkdown(val name: String = "", val markdown: String = "")

/** One lint finding (src/skills/lint.py:45-46). */
@Serializable
data class LintFinding(
    val severity: String = "info",
    val rule: String = "",
    val message: String = "",
    val field: String = "",
)

/** `POST /api/skills/lint` (src/skills/routes.py:2136-2145 -> skill_editor.lint_bundle, src/skills/editor.py:152-177). */
@Serializable
data class LintBundle(
    /** The canonical form fields (src/skills/editor.py:139-142 `form_fields`). */
    val skill: JsonObject? = null,
    val markdown: String = "",
    val findings: List<LintFinding> = emptyList(),
    val errors: Boolean = false,
    @SerialName("index_line") val indexLine: String = "",
    val injected: String = "",
    val activated: String = "",
)

/** A line hunk against the base text (src/skills/assist.py:110-120). */
@Serializable
data class AssistHunk(
    val id: Int,
    val start: Int,
    val end: Int,
    val old: List<String> = emptyList(),
    val new: List<String> = emptyList(),
)

/** `POST /api/skills/assist` (src/skills/routes.py:2342-2402 -> skill_assist.propose, src/skills/assist.py:157-203). */
@Serializable
data class AssistResult(
    val note: String = "",
    val markdown: String = "",
    val hunks: List<AssistHunk> = emptyList(),
    @SerialName("body_chars") val bodyChars: Int? = null,
    val budget: Int? = null,
)

/** One version row (src/skills/history.py:423-427 `_view`). */
@Serializable
data class SkillVersion(
    val v: Int,
    val ts: String = "",
    val author: String = "",
    val op: String = "",
    val job: String? = null,
    val reason: String? = null,
    val size: Int? = null,
    val outside: Boolean = false,
    @SerialName("user_trusted") val userTrusted: Boolean = false,
    val current: Boolean = false,
)

/** `GET /api/skills/{id}/history` (src/skills/routes.py:2502-2509). */
@Serializable
data class SkillHistory(
    val name: String = "",
    val ckey: String? = null,
    @SerialName("from_outside") val fromOutside: Boolean = false,
    @SerialName("user_trusted") val userTrusted: Boolean = false,
    val versions: List<SkillVersion> = emptyList(),
)

/** A diff row `{t: ' '|'-'|'+'|'~', s, a?, b?}` (src/skills/history.py:498-518). */
@Serializable
data class DiffRow(val t: String = " ", val s: String = "", val a: Int? = null, val b: Int? = null)

/** `GET /api/skills/{id}/history/{v}` (src/skills/routes.py:2511-2536). Diff is current -> this version. */
@Serializable
data class SkillVersionDetail(
    val v: Int,
    val ts: String = "",
    val author: String = "",
    val op: String = "",
    val reason: String? = null,
    val outside: Boolean = false,
    @SerialName("user_trusted") val userTrusted: Boolean = false,
    val text: String = "",
    val current: Boolean = false,
    val diff: List<DiffRow> = emptyList(),
)

/** Restore answer (src/skills/store.py:976-977 restore_version, wrapped by src/skills/routes.py:2533-2536). */
@Serializable
data class RestoreResult(
    val ok: Boolean = false,
    val name: String = "",
    @SerialName("undo_v") val undoV: Int? = null,
    @SerialName("from_outside") val fromOutside: Boolean = false,
)

/** `POST /{id}/markdown` answer (src/skills/routes.py:3105-3106). */
@Serializable
data class SaveResult(
    val ok: Boolean = false,
    val name: String = "",
    val findings: List<LintFinding> = emptyList(),
    val ignored: List<String> = emptyList(),
)

/** `POST /api/skills/try` answer (src/skills/routes.py:2147-2171 -> skill_editor.try_query, src/skills/editor.py:210-258). */
@Serializable
data class TryResult(
    val selected: List<String> = emptyList(),
    @SerialName("max_injected") val maxInjected: Int? = null,
    val target: TryTarget? = null,
)

@Serializable
data class TryTarget(
    val name: String = "",
    val selected: Boolean = false,
    val matched: Boolean = false,
    val lexical: Double? = null,
    val semantic: Double? = null,
    @SerialName("lexical_threshold") val lexicalThreshold: Double? = null,
    @SerialName("semantic_threshold") val semanticThreshold: Double? = null,
    val blocked: String? = null,
)

/** The verdict of a skill test (src/skills/routes.py:2795-2898; web skills/index.js:1570-1590). */
@Serializable
data class TestVerdict(
    val verdict: String? = null,
    val confidence: Double? = null,
    val summary: String? = null,
    val issues: List<String> = emptyList(),
)

/** A held action of a test run (src/skills/routes.py:2900-3021). */
@Serializable
data class TestApproval(
    @SerialName("approval_id") val approvalId: String = "",
    val question: String? = null,
    val action: JsonObject? = null,
)

/** `GET /api/skills/{id}/test-status` (src/skills/routes.py:3023-3040). `log` events as the web reads them (skills/index.js:1321-1345). */
@Serializable
data class TestStatus(
    val status: String = "none",
    val task: String? = null,
    val model: String? = null,
    val log: List<JsonObject> = emptyList(),
    val verdict: TestVerdict? = null,
    val approval: TestApproval? = null,
)

/** `POST /api/skills/add` answer (src/skills/routes.py:2034-2128). */
@Serializable
data class AddResult(val skill: Skill? = null, val deduped: Boolean = false)

/** `POST /api/skills/import-from-url` answer (src/skills/routes.py:2004-2032). */
@Serializable
data class ImportResult(val skill: Skill? = null, val files: Int = 1)

/** One earlier Assist turn, sent back as context (src/skills/assist.py:160). */
data class AssistTurn(val instruction: String, val note: String, val error: Boolean = false)

class SkillsApi(private val api: OutisApi) {
    val outis: OutisApi get() = api

    /** `GET /api/drafts/{id}` (src/agent/routes/drafts.py): a skill draft card (Review for updates, chat card) to edit. */
    suspend fun skillDraft(draftId: String): SkillDraft? {
        val o = api.get("/api/drafts/${draftId.encodeURLPathPart()}").jsonElement() as? JsonObject ?: return null
        return SkillDraft.of(o)
    }

    /**
     * Save a skill draft card from the editor (skills/editor.js:767 `_saveDraftCard`): `POST /api/drafts/{id}/resolve
     * {decision: save, session_id, card_digest, args: {markdown}}`; the server resumes a waiting chat. -> the skill name.
     */
    suspend fun saveSkillDraft(d: SkillDraft, markdown: String): String? {
        val o = api.postJson("/api/drafts/${d.draftId.encodeURLPathPart()}/resolve", buildJsonObject {
            put("decision", "save"); put("session_id", d.sessionId); put("card_digest", d.digest)
            put("args", buildJsonObject { put("markdown", markdown) })
        }).json()
        (o["error"] as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it.isNotBlank() && it != "null" }?.let { error(it) }
        return (o["result_id"] as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it != "null" }
    }

    private fun p(id: String) = "/api/skills/" + id.encodeURLPathPart()

    /** `GET /api/skills` -> `{skills, count}` (src/skills/routes.py:1956-1964). */
    suspend fun list(): SkillList = api.get("/api/skills").decode()

    /** `GET /api/skills/{id}/markdown` -> `{name, markdown}` (src/skills/routes.py:2776-2793). */
    suspend fun markdown(id: String): SkillMarkdown = api.get(p(id) + "/markdown").decode()

    /**
     * `POST /api/skills/lint` body `{markdown, name?}` (src/skills/routes.py:2136-2145, 2113-2128).
     * `name` only for an owned skill: a built-in name is refused by `_owned_match` (2102).
     */
    suspend fun lint(markdown: String, name: String?): LintBundle = api.postJson("/api/skills/lint", buildJsonObject {
            put("markdown", markdown)
            if (name != null) put("name", name)
        }).decode()

    /**
     * `POST /api/skills/{id}/markdown` body `{markdown, strict, via}` (src/skills/routes.py:3042-3106);
     * the web sends `strict: true` and `via: "assist"` after accepted Assist hunks (static/js/skills/editor.js:811-817).
     * 422 when Checks has errors (detail `{message, findings}`).
     */
    suspend fun save(id: String, markdown: String, viaAssist: Boolean): SaveResult = api.postJson(p(id) + "/markdown", buildJsonObject {
            put("markdown", markdown)
            put("strict", true)
            if (viaAssist) put("via", "assist")
        }).decode()

    /** `PUT /api/skills/{id}` `{status}`: Publish / Unpublish (src/skills/routes.py:3112-3152; web skills/index.js:1300-1309). */
    suspend fun setStatus(id: String, status: String) {
        api.putJson(p(id), buildJsonObject { put("status", status) })
    }

    /** `POST /api/skills/{id}/pin` `{pinned}` (src/skills/routes.py:2446-2456). */
    suspend fun setPinned(id: String, pinned: Boolean) {
        api.postJson(p(id) + "/pin", buildJsonObject { put("pinned", pinned) })
    }

    /**
     * `POST /api/skills/{id}/trust` `{trusted, trust_key}` (src/skills/routes.py:2458-2500): the key from the
     * list row; 409 when the text changed since.
     */
    suspend fun setTrusted(id: String, trusted: Boolean, trustKey: String?) {
        api.postJson(p(id) + "/trust", buildJsonObject {
            put("trusted", trusted)
            if (trustKey != null) put("trust_key", trustKey)
        })
    }

    /** `DELETE /api/skills/{id}`: moves to the shared Trash, answer carries `undo` (src/skills/routes.py:3154-3176). */
    suspend fun trash(id: String) {
        api.delete(p(id))
    }

    /** Undo of a move to Trash: `POST /api/trash/skills/{id}/restore` (src/data/routes/trash.py:66-70; static/js/data/trash.js:79-112). */
    suspend fun untrash(id: String) {
        api.postJson("/api/trash/skills/" + id.encodeURLPathPart() + "/restore")
    }

    /**
     * `POST /api/skills/assist` body `{markdown, instruction, references, turns, name?}`
     * (src/skills/routes.py:2342-2402; web skills/editor.js:1189-1219).
     */
    suspend fun assist(markdown: String, instruction: String, turns: List<AssistTurn>, name: String?,
                       references: List<Pair<String, String>> = emptyList()): AssistResult = api.postJson("/api/skills/assist", buildJsonObject {
            put("markdown", markdown)
            put("instruction", instruction)
            put("references", buildJsonArray { references.forEach { (kind, n) -> add(buildJsonObject { put("kind", kind); put("name", n) }) } })
            put("turns", buildJsonArray {
                turns.filter { !it.error }.forEach { t ->
                    add(buildJsonObject { put("instruction", t.instruction); put("note", t.note) })
                }
            })
            if (name != null) put("name", name)
        }).decode()

    /** `GET /api/skills/{id}/history` (src/skills/routes.py:2502-2509); 400 for built-ins. */
    suspend fun history(id: String): SkillHistory = api.get(p(id) + "/history").decode()

    /** `GET /api/skills/{id}/history/{v}` (src/skills/routes.py:2511-2536). */
    suspend fun version(id: String, v: Int): SkillVersionDetail = api.get(p(id) + "/history/$v").decode()

    /**
     * `POST /api/skills/{id}/history/{v}/restore` `{base_key}` (src/skills/routes.py:2538-2554); Undo restores
     * `undo_v` with an empty body (web skills/editor.js:1398-1417).
     */
    suspend fun restore(id: String, v: Int, baseKey: String?): RestoreResult = api.postJson(p(id) + "/history/$v/restore", buildJsonObject {
            if (baseKey != null) put("base_key", baseKey)
        }).decode()

    /** `POST /api/skills/lint` with form fields `{skill, name?}` (src/skills/routes.py:2113-2145): the canonical markdown + fields. */
    suspend fun lintFields(fields: JsonObject, name: String?): LintBundle = api.postJson("/api/skills/lint", buildJsonObject {
            put("skill", fields)
            if (name != null) put("name", name)
        }).decode()

    /**
     * `POST /api/skills/add` `{...fields, status: "draft", strict: true}`, as the web's New skill save
     * (skills/editor.js:820-826; src/skills/routes.py:2034-2128). 422 when Checks has errors.
     */
    suspend fun create(fields: JsonObject): AddResult = api.postJson("/api/skills/add", JsonObject(fields + mapOf("status" to kotlinx.serialization.json.JsonPrimitive("draft"),
            "strict" to kotlinx.serialization.json.JsonPrimitive(true)))).decode()

    /** `POST /api/skills/try` `{markdown|skill, name?, query}` (src/skills/routes.py:2147-2171; web skills/editor.js:935-965). */
    suspend fun tryQuery(draft: JsonObject, query: String): TryResult =
        api.postJson("/api/skills/try", JsonObject(draft + ("query" to kotlinx.serialization.json.JsonPrimitive(query)))).decode()

    /** `POST /api/skills/{id}/test` (src/skills/routes.py:2795-2898): starts the background agent run + judge. */
    suspend fun startTest(id: String) {
        api.postJson(p(id) + "/test", buildJsonObject { put("model", ""); put("endpoint_url", "") })
    }

    /** `GET /api/skills/{id}/test-status` (src/skills/routes.py:3023-3040). */
    suspend fun testStatus(id: String): TestStatus = api.get(p(id) + "/test-status").decode()

    /** `POST /api/skills/{id}/test-approval {approval_id, decision}` (src/skills/routes.py:2900-3021; web skills/index.js:1366-1385). */
    suspend fun testApproval(id: String, approvalId: String, decision: String) {
        api.postJson(p(id) + "/test-approval", buildJsonObject { put("approval_id", approvalId); put("decision", decision) })
    }

    /** `POST /api/skills/import-from-url {url}` (src/skills/routes.py:2004-2032; admin only; web skills/index.js:2073-2100). */
    suspend fun importUrl(url: String): ImportResult =
        api.postJson("/api/skills/import-from-url", buildJsonObject { put("url", url) }).decode()

    /** `POST /api/skills/{id}/restore` (src/skills/routes.py:2586-2593): an archived skill back as a draft. */
    suspend fun restoreArchived(id: String) {
        api.postJson(p(id) + "/restore", buildJsonObject { })
    }

    /** `DELETE /api/skills/{id}` on an archived (binned) skill removes it for good (src/skills/routes.py:3154-3176). */
    suspend fun deleteForever(id: String) {
        api.delete(p(id))
    }

    /** `POST /api/skills/{id}/archive` (src/skills/routes.py:2578-2584): the editor's Archive ("Skill archived"). */
    suspend fun archive(id: String) {
        api.postJson(p(id) + "/archive", buildJsonObject { })
    }

    /** `GET /api/skills/assist/references` -> `{skills, tools}` (src/skills/routes.py:2334-2340). */
    suspend fun references(): Pair<List<String>, List<String>> {
        val o = api.get("/api/skills/assist/references").jsonElement() as JsonObject
        fun l(k: String) = (o[k] as? JsonArray)?.mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content }.orEmpty()
        return l("skills") to l("tools")
    }

    /** `POST /api/skills/from-chat {session_id}` (src/skills/routes.py:2175): a draft's form fields from that chat. */
    suspend fun fromChat(sessionId: String): JsonObject? {
        val o = api.send(io.ktor.http.HttpMethod.Post, "/api/skills/from-chat",
            buildJsonObject { put("session_id", sessionId) }, timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).jsonElement() as JsonObject
        return o["skill"] as? JsonObject
    }

    /** `POST /api/skills/similar {skill, name?}` (src/skills/routes.py:2322-2331): near-duplicates of a draft. */
    suspend fun similar(fields: JsonObject, name: String?): List<JsonObject> {
        val o = api.postJson("/api/skills/similar", buildJsonObject {
            put("skill", fields); if (name != null) put("name", name)
        }).jsonElement() as JsonObject
        return (o["similar"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
    }

    /** `POST /api/skills/{target}/merge {picks, from | skill}` (src/skills/routes.py:2404): `from` is archived afterwards. */
    suspend fun merge(target: String, picks: Map<String, String>, from: String?, draft: JsonObject?) {
        api.postJson(p(target) + "/merge", buildJsonObject {
            put("picks", buildJsonObject { picks.forEach { (k, v) -> put(k, v) } })
            if (from != null) put("from", from) else if (draft != null) put("skill", draft)
        })
    }

    suspend fun startAudit(names: List<String>?): JsonObject =
        api.postJson("/api/skills/audit-run", buildJsonObject {
            if (names == null) put("all", true) else put("names", JsonArray(names.map(::JsonPrimitiveOf)))
        }).jsonElement() as JsonObject

    suspend fun auditRun(runId: String?): JsonObject? = try {
        val o = api.get("/api/skills/audit-run" + (runId?.let { "/" + it.encodeURLPathPart() } ?: "")).jsonElement() as JsonObject
        o["run"] as? JsonObject
    } catch (e: dev.outis.app.core.network.ApiException) { if (e.status == 404) null else throw e }

    /** Stop: `POST /api/automations/{id}/stop`. */
    suspend fun stopAutomation(automationId: String) { api.postJson("/api/automations/" + automationId.encodeURLPathPart() + "/stop") }

    suspend fun undoAuditRewrite(name: String, runId: String) {
        api.postJson(p(name) + "/history/undo-run", buildJsonObject { put("run_id", runId) })
    }

    /** `GET /api/skills/merge-suggestions` -> `{suggestions, note}` (src/skills/routes.py:2293). */
    suspend fun mergeSuggestions(): Pair<List<JsonObject>, String> {
        val o = api.get("/api/skills/merge-suggestions").jsonElement() as JsonObject
        return (o["suggestions"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty() to ((o["note"] as? kotlinx.serialization.json.JsonPrimitive)?.content ?: "")
    }

    /** `POST /api/skills/merge-suggestions/{apply|skip|undo}` (src/skills/routes.py:2301). */
    suspend fun mergeSuggestion(action: String, key: String? = null, job: String? = null): JsonObject =
        api.postJson("/api/skills/merge-suggestions/$action", buildJsonObject {
            if (key != null) put("key", key); if (job != null) put("job", job)
        }).jsonElement() as JsonObject
}

private fun JsonPrimitiveOf(s: String) = kotlinx.serialization.json.JsonPrimitive(s)

/**
 * A skill draft card opened in the editor (agent/draftCard.js:251-256): the proposed skill page, the card digest, and the skill
 * it updates ([name], null for a new skill). `status` / `stale` say whether it can still be saved.
 */
data class SkillDraft(val draftId: String, val sessionId: String, val digest: String, val markdown: String, val name: String?, val status: String, val stale: Boolean) {
    companion object {
        private fun JsonObject.s(k: String) = (this[k] as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { it !is kotlinx.serialization.json.JsonNull }?.content

        fun of(o: JsonObject): SkillDraft? {
            val id = o.s("draft_id") ?: return null
            val md = (o["form"] as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }.firstOrNull { it.s("key") == "markdown" }?.s("value").orEmpty()
            return SkillDraft(id, o.s("session_id").orEmpty(), o.s("args_digest").orEmpty(), md,
                if (o.s("kind") == "update") o.s("target_id") else null, o.s("status") ?: "pending", o.s("stale") == "true")
        }
    }
}
