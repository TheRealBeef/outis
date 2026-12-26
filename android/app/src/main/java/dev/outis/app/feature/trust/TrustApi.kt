package dev.outis.app.feature.trust

import dev.outis.app.core.network.s
import dev.outis.app.core.network.o
import dev.outis.app.core.network.json
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray

/* Trust window API (src/trust/routes/trust.py, src/trust/review.py; web client static/js/trust/review.js). Every
   route is signed-in-user only and refuses the tool loopback (src/trust/routes/trust.py:76-83). */

/** Store order and labels as the web shows them (trust/review.js:77, src/trust/review.py:69-75). */
val TRUST_STORE_ORDER = listOf("wiki", "document", "research", "memory", "entity", "skill", "chat", "workspace", "upload", "gallery")
val TRUST_STORE_LABELS = mapOf(
    "wiki" to "Wiki", "document" to "Documents", "research" to "Research",
    "memory" to "Memories", "entity" to "Entities", "skill" to "Skills", "chat" to "Chats",
    "workspace" to "Workspace files", "upload" to "Chat uploads", "gallery" to "Gallery captions",
)

/** Row risk chip: `{level: high|medium|none, hits, score, why}` (src/trust/scan.py:288-304); `unread` is client-side (trust/review.js:380). */
@Serializable
data class TrustRisk(
    val level: String? = null,
    val hits: Int = 0,
    val score: Int = 0,
    val why: String = "",
    val fp: String? = null,
    val unread: Boolean = false,
)

/** Model advice on an item (src/trust/review.py:2370-2377). */
@Serializable
data class TrustAdvice(
    val clean: Boolean = false,
    val summary: String = "",
    val n: Int = 0,
    val model: String = "",
    val at: String? = null,
)

/** Kept / snoozed / dismissed state (src/trust/review.py:2366-2369). */
@Serializable
data class TrustQueueState(
    val action: String,
    @SerialName("mark_id") val markId: String,
    val at: String? = null,
    val until: String? = null,
)

/** A trust decision row (`_mark_view`, src/trust/review.py:153-157). */
@Serializable
data class TrustMarkView(
    @SerialName("mark_id") val markId: String,
    val store: String = "",
    val id: String = "",
    val title: String = "",
    val action: String = "trusted",
    val at: String? = null,
    @SerialName("undone_at") val undoneAt: String? = null,
)

/**
 * One untrusted item (`_item` + `_enrich` + `_annotate`, src/trust/review.py:127-131, 2361-2383, 2408-2425).
 * The fingerprint [fp] is the text the user saw; marks are compare-and-set on it.
 */
@Serializable
data class TrustItem(
    val store: String,
    val id: String,
    val title: String = "(untitled)",
    val source: String = "unknown",
    val provenance: String = "",
    val at: String? = null,
    val fp: String = "",
    val key: String? = null,
    @SerialName("origin_kind") val originKind: String? = null,
    val origin: String? = null,
    val queue: TrustQueueState? = null,
    val advice: TrustAdvice? = null,
    val rule: String? = null,
    val risk: TrustRisk? = null,
    val stale: Boolean = false,
    val reach: Int = 0,
    val path: String? = null,
    val chat: String? = null,
    @SerialName("chat_name") val chatName: String? = null,
    @SerialName("chat_names") val chatNames: Map<String, String> = emptyMap(),
    val msg: String? = null,
    val trusted: Boolean = false,
    val unmarkable: String? = null,
    val marks: List<TrustMarkView> = emptyList(),
    /** New-memory rows only (`_memory_item(e, text=...)`, src/trust/review.py:1419-1460). */
    val text: String? = null,
    /** Memory kind: fact / rule / target (src/trust/review.py `_memory_item`). */
    val kind: String? = null,
    val seq: Int? = null,
    /** New rows: "new" / "changed" since you looked (seen list `trust_new`). */
    @SerialName("seen_state") val seenState: String? = null,
    @SerialName("seen_diff") val seenDiffRaw: kotlinx.serialization.json.JsonElement? = null,
) {
    /** New / Changed mark with its text diff. */
    val seen: dev.outis.app.core.network.SeenMark
        get() = dev.outis.app.core.network.SeenMark(seenState?.takeIf { it == "new" || it == "changed" },
            dev.outis.app.core.network.Seen.diff(seenDiffRaw))

    val itemKey: String get() = "$store:$id"
}

/** `GET /api/trust/new` (src/trust/routes/trust.py:229-233): new memories to check; mode off / outside / all. */
@Serializable
data class TrustNew(val items: List<TrustItem> = emptyList(), val mode: String? = null,
                    /** Seen cutoff of list `trust_new` (epoch). */
                    val since: Double? = null)

/** A source rule (`_rule_view`, src/trust/review.py:2428-2435); removing it is an Undo of [ruleId]. */
@Serializable
data class TrustRule(
    @SerialName("rule_id") val ruleId: String = "",
    val kind: String = "",
    val value: String = "",
    val label: String = "",
    val at: String? = null,
)

/** An item a rule trusted, to spot-check (`_by_rule_view`, src/trust/review.py:2438-2445). */
@Serializable
data class TrustByRule(
    @SerialName("seen_id") val seenId: String = "",
    @SerialName("mark_id") val markId: String = "",
    val store: String = "",
    val id: String = "",
    val title: String = "",
    val rule: String = "",
    val at: String? = null,
)

/** `GET /api/trust/rules` (src/trust/routes/trust.py:188-193). */
@Serializable
data class TrustRules(val rules: List<TrustRule> = emptyList(), @SerialName("by_rule") val byRule: List<TrustByRule> = emptyList())

/** `GET /api/trust/items` (src/trust/routes/trust.py:124-128 -> `review_list`, src/trust/review.py:2453-2491). */
@Serializable
data class TrustList(
    val items: List<TrustItem> = emptyList(),
    val counts: Map<String, Int> = emptyMap(),
    val labels: Map<String, String> = emptyMap(),
    val open: Int = 0,
    val hidden: Map<String, Int> = emptyMap(),
    val applied: List<JsonElement> = emptyList(),
    /** The running / last model check (trust/review.js:341 `data.batch`). */
    val batch: TrustBatch? = null,
)

/** One scan finding (src/trust/scan.py:186). */
@Serializable
data class TrustFinding(
    val kind: String = "",
    val label: String = "",
    val count: Int = 0,
    val samples: List<String> = emptyList(),
)

@Serializable
data class TrustScan(
    val findings: List<TrustFinding> = emptyList(),
    val preview: String = "",
    val truncated: Boolean = false,
)

/** One page that links to an item (`_uses` backlinks, src/trust/review.py:2657-2670). */
@Serializable
data class TrustUse(val id: String = "", val title: String = "", val path: String = "")

/** "What uses it": `{kind: backlinks|memory|skill, items, note}` (src/trust/review.py:2657-2677). */
@Serializable
data class TrustUses(val kind: String = "", val items: List<TrustUse> = emptyList(), val note: String = "")

/**
 * "Changes since the last trusted version": unified diff lines without the file header
 * (src/trust/review.py:2680-2737 `_diff_lines`, `_vault_diff`, `_doc_diff`).
 */
@Serializable
data class TrustDiff(
    val lines: List<String> = emptyList(),
    val truncated: Boolean = false,
    val added: Int = 0,
    val removed: Int = 0,
    val since: String? = null,
    val label: String = "",
)

/** `GET /api/trust/item` (src/trust/routes/trust.py:254-260 -> `detail`, src/trust/review.py:1967-1991). */
@Serializable
data class TrustDetail(
    val item: TrustItem,
    val scan: TrustScan = TrustScan(),
    val chars: Int = 0,
    val risk: TrustRisk? = null,
    val uses: TrustUses? = null,
    val diff: TrustDiff? = null,
)

/** One own chat upload (`own_uploads`, src/trust/upload_trust.py:345-357). */
@Serializable
data class TrustUpload(
    val store: String = "upload",
    val id: String,
    val title: String = "",
    val mime: String = "",
    val size: Long? = null,
    val at: String? = null,
    val fp: String = "",
    val marked: Boolean = false,
)

@Serializable
private data class UploadsBody(val items: List<TrustUpload> = emptyList())

/** The model-check run (`start_batch` state, src/trust/review.py:2740-2775). */
@Serializable
data class TrustBatchBudget(val calls: Int = 0, @SerialName("max_tokens") val maxTokens: Long = 0)

@Serializable
data class TrustBatch(
    val id: String = "",
    val total: Int = 0,
    val done: Int = 0,
    val clean: Int = 0,
    val flagged: Int = 0,
    val failed: Int = 0,
    @SerialName("left_out") val leftOut: Int = 0,
    val running: Boolean = false,
    val cancelled: Boolean = false,
    val error: String = "",
    val budget: TrustBatchBudget? = null,
)

/** `GET /api/trust/batch[?n=]` (src/trust/routes/trust.py:203-210): status, the per-run max and the budget of n checks. */
@Serializable
data class TrustBatchInfo(val batch: TrustBatch? = null, val max: Int = 0, val budget: TrustBatchBudget? = null)

/** `POST /api/trust/rules` answer (src/trust/review.py:2590-2615 `add_rule`). */
@Serializable
data class TrustRuleAdded(
    val rule: TrustRule = TrustRule(),
    val marked: List<TrustRuleMark> = emptyList(),
    val matching: Int = 0,
    val skipped: Int = 0,
)

/** One item a new rule trusted: its mark and spot-check ids, both undone by Undo (trust/review.js:1144). */
@Serializable
data class TrustRuleMark(
    @SerialName("mark_id") val markId: String = "",
    @SerialName("seen_id") val seenId: String = "",
    val store: String = "",
    val id: String = "",
)

/** Model finding from `POST /api/trust/check` (src/trust/routes/trust.py:262-268; web reads kind / quote / why, trust/review.js:784). */
@Serializable
data class TrustModelFinding(val kind: String = "", val quote: String = "", val why: String = "")

@Serializable
data class TrustCheckResult(
    val summary: String = "",
    val findings: List<TrustModelFinding> = emptyList(),
    val model: String = "",
    val unreadable: Boolean = false,
    val error: String? = null,
)

/** `{marked, failed}` from `/mark` and `/queue` (src/trust/routes/trust.py:177-186, 275-290). */
@Serializable
data class TrustMarkResult(
    val marked: List<TrustMarkView> = emptyList(),
    val failed: List<TrustFailure> = emptyList(),
)

@Serializable
data class TrustFailure(val store: String? = null, val id: String? = null, val error: String = "", val status: Int? = null)

@Serializable
data class TrustUndoResult(val failed: List<TrustFailure> = emptyList())

@Serializable
private data class MarksBody(val marks: List<TrustMarkView> = emptyList())

/** Queue actions the server accepts (src/trust/review.py:2245); words as trust/review.js:1096 `QUEUE_WORDS`. */
enum class QueueAction(val wire: String, val words: String) {
    KEPT("kept", "Kept untrusted"),
    SNOOZED("snoozed", "Snoozed for 7 days"),
    DISMISSED("dismissed", "Dismissed"),
}

/** Origin kinds a source rule can trust (src/trust/review.py:2246 `RULE_KINDS`). */
val TRUST_RULE_KINDS = setOf("domain", "sender", "import")

/** Max items per call (MarkBody / QueueBody / UndoBody max_length, src/trust/routes/trust.py:28, 32, 56). */
const val TRUST_MAX_PER_CALL = 500

class TrustApi(private val api: OutisApi) {
    /** New marks (seen list `trust_new`). */
    val seen = dev.outis.app.core.network.SeenApi(api)


    /** `GET /api/trust/items` (src/trust/routes/trust.py:124-128). */
    suspend fun items(): TrustList = api.get("/api/trust/items").let { it.decode(TrustList.serializer()) }

    /** `GET /api/trust/marks`: latest decisions, "Trusted by you" (src/trust/routes/trust.py:270-273). */
    suspend fun marks(): List<TrustMarkView> =
        api.get("/api/trust/marks").let { it.decode(MarksBody.serializer()).marks }

    /** `GET /api/trust/item?store=&id=` (src/trust/routes/trust.py:254-260). */
    suspend fun detail(store: String, id: String): TrustDetail =
        api.get("/api/trust/item", mapOf("store" to store, "id" to id))
            .let { it.decode(TrustDetail.serializer()) }

    /** `POST /api/trust/scan {items:[{store,id,fp}]}` -> `{risk: {"store:id": risk|null}}` (src/trust/routes/trust.py:171-175, src/trust/review.py:2505). */
    suspend fun scan(items: List<TrustItem>): Map<String, TrustRisk?> {
        val risk = api.postJson("/api/trust/scan", refsBody(items)).json().o("risk") ?: return emptyMap()
        return risk.mapValues { (_, v) ->
            if (v is JsonObject) OutisJson.decodeFromJsonElement(TrustRisk.serializer(), v) else null
        }
    }

    /** `POST /api/trust/mark {items:[{store,id,fp}]}`, chunked like the web's `_postChunked` (src/trust/routes/trust.py:275-290, trust/review.js:161-171). */
    suspend fun mark(items: List<TrustItem>): TrustMarkResult = chunked(items) { part ->
        api.postJson("/api/trust/mark", refsBody(part)).bodyAsText()
    }

    /** `POST /api/trust/queue {items, action}` (src/trust/routes/trust.py:177-186). */
    suspend fun queue(items: List<TrustItem>, action: QueueAction): TrustMarkResult = chunked(items) { part ->
        val body = buildJsonObject {
            put("action", action.wire)
            put("items", refsArray(part))
        }
        api.postJson("/api/trust/queue", body).bodyAsText()
    }

    /** `POST /api/trust/undo {mark_ids}`: Undo, Mark untrusted, Put mark back, Back to queue (src/trust/routes/trust.py:292-307). */
    suspend fun undo(markIds: List<String>): List<TrustFailure> {
        val failed = mutableListOf<TrustFailure>()
        markIds.chunked(TRUST_MAX_PER_CALL).forEach { part ->
            val body = buildJsonObject { putJsonArray("mark_ids") { part.forEach { add(it) } } }
            failed += api.postJson("/api/trust/undo", body).decode(TrustUndoResult.serializer()).failed
        }
        return failed
    }

    /** `GET /api/trust/new` (src/trust/routes/trust.py:229-233; web trust/review.js:1293-1343). */
    suspend fun newMemories(): TrustNew = api.get("/api/trust/new").decode(TrustNew.serializer())

    /** `GET /api/trust/rules` (src/trust/routes/trust.py:188-193). */
    suspend fun rules(): TrustRules = api.get("/api/trust/rules").decode(TrustRules.serializer())

    /** `POST /api/trust/rules {kind, value}` (src/trust/routes/trust.py:195-201): "Trust this source", and the Undo of Remove rule (trust/review.js:1130-1158). */
    suspend fun addRule(kind: String, value: String): TrustRuleAdded =
        api.postJson("/api/trust/rules", buildJsonObject { put("kind", kind); put("value", value) }).decode(TrustRuleAdded.serializer())

    /** `GET /api/trust/uploads` (src/trust/routes/trust.py:139-144): own chat uploads read as your own data. */
    suspend fun uploads(): List<TrustUpload> =
        api.get("/api/trust/uploads").decode(UploadsBody.serializer()).items

    /** `POST /api/trust/untrust {store, id, fp}` (src/trust/routes/trust.py:146-154): Mark untrusted; Undo = `/undo` of the returned mark. */
    suspend fun untrust(store: String, id: String, fp: String): List<String> {
        val body = buildJsonObject { put("store", store); put("id", id); put("fp", fp) }
        return api.postJson("/api/trust/untrust", body).decode(TrustMarkResult.serializer()).marked.map { it.markId }
    }

    /** `GET /api/trust/batch[?n=]` (src/trust/routes/trust.py:203-210). */
    suspend fun batch(n: Int = 0): TrustBatchInfo {
        val params: Map<String, Any?> = if (n > 0) mapOf("n" to n) else emptyMap()
        return api.get("/api/trust/batch", params).decode(TrustBatchInfo.serializer())
    }

    /** `POST /api/trust/batch {items:[{store,id}]}` (src/trust/routes/trust.py:212-218); 409 while one runs. */
    suspend fun startBatch(items: List<TrustItem>): TrustBatch? {
        val body = buildJsonObject {
            put("items", JsonArray(items.map { buildJsonObject { put("store", it.store); put("id", it.id) } }))
        }
        return api.postJson("/api/trust/batch", body).decode(TrustBatchInfo.serializer()).batch
    }

    /** `POST /api/trust/batch/cancel` (src/trust/routes/trust.py:220-226). */
    suspend fun cancelBatch(): TrustBatch? =
        api.postJson("/api/trust/batch/cancel", buildJsonObject { }).decode(TrustBatchInfo.serializer()).batch

    /** `DELETE /api/memory/{id}`: a new memory to the Trash (trust/review.js:1363-1372; src/memory/routes.py:1031-1050). */
    suspend fun trashMemory(id: String) {
        api.delete("/api/memory/" + java.net.URLEncoder.encode(id, "UTF-8").replace("+", "%20"))
    }

    /** `POST /api/trash/memories/{id}/restore` (src/data/routes/trash.py:66-70). */
    suspend fun restoreMemory(id: String) {
        api.postJson("/api/trash/memories/" + java.net.URLEncoder.encode(id, "UTF-8").replace("+", "%20") + "/restore")
    }

    /** `POST /api/trust/check {store,id}`: model advice, nothing is marked (src/trust/routes/trust.py:262-268). */
    suspend fun check(store: String, id: String): TrustCheckResult {
        val body = buildJsonObject { put("store", store); put("id", id) }
        return api.postJson("/api/trust/check", body).decode(TrustCheckResult.serializer())
    }

    private suspend fun chunked(items: List<TrustItem>, call: suspend (List<TrustItem>) -> String): TrustMarkResult {
        val marked = mutableListOf<TrustMarkView>()
        val failed = mutableListOf<TrustFailure>()
        for (part in items.chunked(TRUST_MAX_PER_CALL)) {
            val res = try {
                OutisJson.decodeFromString(TrustMarkResult.serializer(), call(part))
            } catch (e: Exception) {
                if (marked.isEmpty()) throw e
                failed += TrustFailure(error = e.userText("Request failed"))
                break
            }
            marked += res.marked
            failed += res.failed
        }
        return TrustMarkResult(marked, failed)
    }

    companion object {
        fun refsArray(items: List<TrustItem>): JsonArray = JsonArray(
            items.map { buildJsonObject { put("store", it.store); put("id", it.id); put("fp", it.fp) } },
        )

        fun refsBody(items: List<TrustItem>): JsonObject = buildJsonObject { put("items", refsArray(items)) }
    }
}
