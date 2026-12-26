package dev.outis.app.core.network

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray

/** One changed field of a seen item (core/seen.py `_diff`): [lines] = unified diff of long text, else empty. */
data class SeenDiff(val field: String, val before: String, val after: String, val lines: List<String> = emptyList()) {
    /** "summary" -> "Summary", "key_fields" -> "Key fields". */
    val label: String get() = this.field.replace('_', ' ').replaceFirstChar { it.uppercase() }
}

/** An item's seen state: "new", "changed" (with [diff]) or none. */
data class SeenMark(val state: String? = null, val diff: List<SeenDiff> = emptyList()) {
    val isNew: Boolean get() = state == Seen.NEW
    val isChanged: Boolean get() = state == Seen.CHANGED
    val any: Boolean get() = isNew || isChanged
}

/** `GET /api/seen/{list}`: the list's cutoff, New count and the marks by item id. */
data class SeenState(val since: Double?, val count: Int, val items: Map<String, SeenMark>)

/** `POST /api/seen/{list}` with `{all: true}` or `{ids, undo: true}`: Undo token, items marked, the new cutoff (all only). */
data class SeenAll(val undo: String?, val marked: Int, val since: Double?)

/** The seen ("New") service (core/seen.py, src/app/routes/seen.py). First read of
 * a list sets its cutoff (nothing old is new); New = arrived after it and not opened; Changed = opened before
 * and different now, with a field diff. Lists: src/constants.py `SEEN_LISTS` (spec `inbox.seen_lists`). */
object Seen {
    const val NEEDS_YOU = "needs_you"
    const val ACTIVITY = "activity"
    const val CHATS = "chats"
    const val ENTITIES = "entities"
    const val TRUST_NEW = "trust_new"
    /** Views only ("since you last looked"; src/constants.py SEEN_VIEW_LISTS) and the page lists. */
    const val AUTOMATIONS = "automations"
    const val RESEARCH = "research"
    const val WIKI = "wiki"
    const val NEW = "new"
    const val CHANGED = "changed"

    /** `seen_state` / `seen_diff` of a row (feature endpoints annotate their rows with them). */
    fun of(o: JsonObject?): SeenMark {
        if (o == null) return SeenMark()
        val st = (o["seen_state"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { it == NEW || it == CHANGED }
        return SeenMark(st, diff(o["seen_diff"]))
    }

    fun diff(e: JsonElement?): List<SeenDiff> = (e as? JsonArray).orEmpty().mapNotNull { d ->
        val o = d as? JsonObject ?: return@mapNotNull null
        val field = o.str("field") ?: return@mapNotNull null
        SeenDiff(field, o.str("before").orEmpty(), o.str("after").orEmpty(),
            (o["lines"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull })
    }

    fun state(root: JsonElement?): SeenState {
        val o = root as? JsonObject ?: return SeenState(null, 0, emptyMap())
        val items = (o["items"] as? JsonArray).orEmpty().mapNotNull { e ->
            val io = e as? JsonObject ?: return@mapNotNull null
            val id = io.str("id") ?: return@mapNotNull null
            val st = io.str("state")?.takeIf { it == NEW || it == CHANGED } ?: return@mapNotNull null
            id to SeenMark(st, diff(io["diff"]))
        }.toMap()
        return SeenState(o.num("since"), (o["count"] as? JsonPrimitive)?.intOrNull ?: items.size, items)
    }

    fun all(root: JsonElement?): SeenAll {
        val o = root as? JsonObject ?: return SeenAll(null, 0, null)
        return SeenAll(o.str("undo"), (o["marked"] as? JsonPrimitive)?.intOrNull ?: 0, o.num("since"))
    }

    /** `GET /api/seen` -> `{counts: {list: n}, areas}`. */
    fun counts(root: JsonElement?): Map<String, Int> =
        ((root as? JsonObject)?.get("counts") as? JsonObject).orEmpty().mapNotNull { (k, v) ->
            (v as? JsonPrimitive)?.intOrNull?.let { k to it }
        }.toMap()

    private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
    private fun JsonObject.num(k: String): Double? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull
}

/** Calls of the seen service (`/api/seen*`; owner = the signed-in user; unknown list = 404). */
class SeenApi(private val api: OutisApi) {
    private fun path(key: String) = "/api/seen/" + java.net.URLEncoder.encode(key, "UTF-8")

    /** `GET /api/seen` -> New count per list. */
    suspend fun counts(): Map<String, Int> = Seen.counts(api.get("/api/seen").jsonElement())

    /** `GET /api/seen/{list}`. */
    suspend fun state(key: String): SeenState = Seen.state(api.get(path(key)).jsonElement())

    /** `POST /api/seen/{list} {ids}` (opened items): count marked; no ids, no call. */
    suspend fun mark(key: String, ids: List<String>): Int {
        val clean = ids.filter { it.isNotBlank() }
        if (clean.isEmpty()) return 0
        val o = api.postJson(path(key), buildJsonObject { putJsonArray("ids") { clean.forEach { add(JsonPrimitive(it)) } } }).jsonElement()
        return ((o as? JsonObject)?.get("marked") as? JsonPrimitive)?.intOrNull ?: 0
    }

    /** `POST /api/seen/{list}/viewed {ids}`: the user opened these now (also marks them seen; baseline of "what
     * changed since you last looked"); ids not on the list are skipped. */
    suspend fun viewed(key: String, ids: List<String>): Int {
        val clean = ids.filter { it.isNotBlank() }
        if (clean.isEmpty()) return 0
        val o = api.postJson(path(key) + "/viewed", buildJsonObject { putJsonArray("ids") { clean.forEach { add(JsonPrimitive(it)) } } }).jsonElement()
        return ((o as? JsonObject)?.get("viewed") as? JsonPrimitive)?.intOrNull ?: 0
    }

    /** `POST /api/seen/{list} {all: true}` (Mark all as read) -> Undo token. */
    suspend fun markAll(key: String): SeenAll = Seen.all(api.postJson(path(key), buildJsonObject { put("all", true) }).jsonElement())

    /** `POST /api/seen/{list} {ids, undo: true}` (Mark as read) -> Undo token. */
    suspend fun markRead(key: String, ids: List<String>): SeenAll = Seen.all(api.postJson(path(key), buildJsonObject {
        putJsonArray("ids") { ids.forEach { add(JsonPrimitive(it)) } }
        put("undo", true)
    }).jsonElement())

    /** `POST /api/seen/{list}/undo {undo}`; 404 "Nothing to undo" when used / unknown. */
    suspend fun undo(key: String, token: String) {
        api.postJson(path(key) + "/undo", buildJsonObject { put("undo", token) })
    }
}

/** decisions (Needs you). A card answered after its subject changed or went gets HTTP 409
 * `{code: "stale", detail: "Already changed"}` (core/exceptions.py `StaleDecision`): it closes. */
object Decisions {
    /** True for the server's stale answer (409 + `code` = spec `inbox.stale_code`). */
    fun isStale(e: Throwable?, code: String = AppSpecs.current.inbox.staleCode): Boolean {
        val a = e as? ApiException ?: return false
        if (a.status != 409) return false
        val body = a.body ?: return false
        val o = try { OutisJson.parseToJsonElement(body) as? JsonObject } catch (_: kotlinx.serialization.SerializationException) { null } ?: return false
        return (o["code"] as? JsonPrimitive)?.contentOrNull == code
    }

    /** What a closed stale card says: the server's detail, else spec `inbox.stale_text`. */
    fun staleText(e: Throwable?): String =
        (e as? ApiException)?.message?.takeIf { it.isNotBlank() } ?: AppSpecs.current.inbox.staleText
}
