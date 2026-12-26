package dev.outis.app.feature.memory

import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.jsonElement
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** Atom kinds (src/constants.py MEMORY_KINDS); a trusted rule / preference lives on the Rules page, not in this list. */
val MEMORY_KINDS = listOf("fact", "rule", "pref", "target")

/** Chip / picker label of a kind (web memory/index.js `_KIND_TITLE`). */
fun kindTitle(kind: String): String = when (kind) {
    "pref" -> "Preference"
    else -> kind.replaceFirstChar { it.uppercase() }
}

/** One rules / preferences line on the Rules page or a project page (`GET /api/memory/lines`,
 * src/vault/operators.py `lines`; web memory/index.js `_lineRow`). [anchor]: always | tool | folder | request. */
@Serializable
data class RuleLine(
    val id: String = "",
    val kind: String = "rule",
    val anchor: String = "always",
    val target: String = "",
    val scope: String = "global",
    val project: String = "",
    val text: String = "",
    @SerialName("as_of") val asOf: String = "",
    val path: String = "",
    val hash: String = "",
    val trusted: Boolean = true,
    val shown: Int = 0,
    val used: Int = 0,
) {
    /** Where it lives now (web `_lineWhere`). */
    val where: String get() {
        val page = if (scope == "global") "Rules page" else "Project $project".trim()
        val only = if (scope == "global") "" else " (its chats only)"
        return when (anchor) {
            "tool" -> "$page · when using $target$only"
            "folder" -> "$page · in $target/$only"
            "request" -> "$page · on request: $target"
            else -> if (kind == "pref") "$page · Preferences" else "$page · Rules"
        }
    }
}

@Serializable
data class RuleBudget(val global: Int = 0, val target: Int = 0)

@Serializable
data class RuleLines(val lines: List<RuleLine> = emptyList(), val budget: RuleBudget = RuleBudget())

/** `POST /api/memory/lines/edit` answer. */
@Serializable
data class LineEditResult(val ok: Boolean = false, val line: String? = null, val warning: String? = null)

/**
 * One memory (atom), as `GET /api/memory` returns it (src/memory/routes.py `api_get_memory`;
 * entries come from src/memory/ + src/vault/memories.py). The web reads the same fields
 * (static/js/memory/index.js: kind, scope, archived, source, uses, timestamp).
 */
/** Where a memory came from (`from` on `GET /api/memory`, src/memory/sources.py `describe`; web memory/index.js
 * `_srcOf`). [key] groups and filters (`chat:<id>`, `research:<id>`, `manual`, `unknown`, ...); [chat] = the
 * chat to open (an automation's own chat too); [gone] = that chat was deleted. */
@Serializable
data class MemorySource(
    val key: String = "unknown",
    val kind: String = "unknown",
    val label: String = "Unknown source",
    val title: String = "Unknown source",
    val chat: String? = null,
    val project: String? = null,
    @SerialName("project_name") val projectName: String? = null,
    val gone: Boolean = false,
    val trashed: Boolean = false,
) {
    /** Row / group name (web `_srcName`): a chat's title, else "<label>: <title>". */
    val name: String get() {
        val t = title.ifBlank { label }
        val base = if (kind == "chat" || t == label) t else "$label: $t"
        return if (gone && kind == "chat" && !t.startsWith("Deleted chat")) "$base (deleted)" else base
    }
    val openable: Boolean get() = !chat.isNullOrBlank() && !gone

    companion object { val UNKNOWN = MemorySource() }
}

/** Why a memory is on no wiki page yet (server `waits`). */
@Serializable
data class MemoryWaits(val key: String = "", val text: String = "")

@Serializable
data class MemoryItem(
    val id: String = "",
    val text: String = "",
    val kind: String? = null,
    /** `project:<pj-id>` = recalled only in that project's chats; null = global. */
    val scope: String? = null,
    /** Rule / preference: `tool:<name>` / `folder:<Folder>` (combines with [scope]). */
    val anchor: String? = null,
    val subject: String? = null,
    val source: String? = null,
    val archived: Boolean = false,
    val uses: Double = 0.0,
    /** Turns the agent opened or cited it (`uses` = turns shown). */
    val used: Double = 0.0,
    /** Unix seconds. */
    val timestamp: Double? = null,
    @SerialName("session_id") val sessionId: String? = null,
    /** Where it came from (server `from`). */
    @SerialName("from") val origin: MemorySource? = null,
    /** chat-only target (scope `chat:<sid>`): the day (YYYY-MM-DD, UTC) it goes up for review. */
    val expires: String? = null,
    val waits: MemoryWaits? = null,
) {
    /** Recalled only in the chat it came from; expires, then waits for review (src/memory/targets.py). */
    val chatOnly: Boolean get() = scope?.startsWith("chat:") == true
    /** A chat-only target whose day has passed ([todayUtc] = YYYY-MM-DD). */
    fun expired(todayUtc: String): Boolean = chatOnly && !expires.isNullOrBlank() && expires < todayUtc
    /** Badge text (web memory/index.js `_chatOnlyBadge`): "chat only · until 3 Dec" / "chat only · expired"; "" = lasting. */
    fun chatOnlyBadge(todayUtc: String): String = when {
        !chatOnly -> ""
        expired(todayUtc) -> "chat only · expired"
        expires.isNullOrBlank() -> "chat only"
        else -> "chat only · until ${shortDay(expires)}"
    }
    val sourceInfo: MemorySource get() = origin ?: MemorySource.UNKNOWN
    val kindOrDefault: String get() = kind?.takeIf { it in MEMORY_KINDS } ?: "fact"
    /** Where it lives now: an atom waits to fold, or (rule / preference) for the user's trust. */
    val where: String get() {
        if (kindOrDefault != "rule" && kindOrDefault != "pref") return if (chatOnly) "kept for its chat" else waits?.text?.ifBlank { null } ?: "goes into the wiki with the next Tidy"
        val a = anchor.orEmpty()
        val bits = listOfNotNull(
            "project".takeIf { projectScoped },
            when {
                a.startsWith("tool:") -> "when using ${a.removePrefix("tool:")}"
                a.startsWith("folder:") -> "in ${a.removePrefix("folder:")}/"
                else -> null
            },
        )
        return "waiting for your trust" + if (bits.isEmpty()) "" else " (${bits.joinToString(", ")})"
    }
    val projectScoped: Boolean get() = scope?.startsWith("project:") == true

    /** The web's source chip (memory/index.js `_srcChipHtml`): where it came from. */
    val sourceLabel: String get() = sourceInfo.name
    val usesCount: Int get() = uses.toInt()
    val usedCount: Int get() = used.toInt()
}

@Serializable
data class MemoryList(val memory: List<MemoryItem> = emptyList())

internal fun shortDay(day: String): String = try {
    val d = java.time.LocalDate.parse(day)
    "${d.dayOfMonth} ${d.month.getDisplayName(java.time.format.TextStyle.SHORT, java.util.Locale.UK)}"
} catch (_: java.time.format.DateTimeParseException) {
    day
}

/** Today as YYYY-MM-DD in UTC (the server's expiry clock). */
fun todayUtc(): String = java.time.LocalDate.now(java.time.ZoneOffset.UTC).toString()

/** `GET /api/memory/targets/review` (src/memory/targets.py `review`): chat-only targets past their day, and older
 * targets from a chat to sort once (chat-only or lasting). */
@Serializable
data class TargetReview(
    val expired: List<MemoryItem> = emptyList(),
    val unsorted: List<MemoryItem> = emptyList(),
    val days: Int = 2,
) {
    val isEmpty: Boolean get() = expired.isEmpty() && unsorted.isEmpty()
}

/** `POST /api/memory/targets/settle` answer; [undo] set after action trash. */
@Serializable
data class TargetSettle(val changed: Int = 0, val ids: List<String> = emptyList(), val skipped: Int = 0,
                        val undo: BulkUndo? = null)

/** `POST /api/memory/add` answer (src/memory/routes.py `api_add_memory`); `rule_page` = a rule went there. */
@Serializable
data class MemoryAddResult(
    val ok: Boolean = false,
    val action: String? = null,
    val id: String? = null,
    val message: String? = null,
    @SerialName("rule_page") val rulePage: String? = null,
)

/** The toast the web shows after an add (memory/index.js `addNewMemory`). */
fun MemoryAddResult.toastText(): String = when {
    action == "duplicate" -> "Already saved"
    rulePage != null -> "Added to $rulePage; holds from the next message"
    action == "merged" -> "Updated a similar memory"
    action == "conflict" -> "Saved, but it contradicts another memory"
    else -> "Memory added"
}

/** `POST /api/memory/{id}/promote-to-profile` answer: a fact's new summary, or the page a rule / target moved to. */
@Serializable
data class PromoteResult(
    val ok: Boolean = false,
    val profile: String? = null,
    val page: String? = null,
)

/** `DELETE /api/memory/{id}` answer (src/memory/routes.py:1031-1050): the memory is in the Trash. */
@Serializable
data class MemoryDeleteResult(val ok: Boolean = false, val message: String? = null, val undo: TrashRef? = null)

/** `POST /api/memory/suggest-profile` (src/memory/routes.py:678-751): a draft, never applied by the server. */
@Serializable
data class ProfileSuggestion(
    val current: String = "",
    val suggested: String = "",
    @SerialName("memory_ids") val memoryIds: List<String?> = emptyList(),
    val model: String? = null,
)

/** `GET /api/agent/profile` (src/agent/routes/system_prompt.py:171-175). */
@Serializable
data class UserProfile(val profile: String = "", @SerialName("max_chars") val maxChars: Int? = null)

/** `GET /api/memory/{id}/page` (src/memory/routes.py:874-887). */
@Serializable
data class MemoryPage(val path: String = "", @SerialName("page_id") val pageId: String? = null)

/** A memory as the dedupe / conflict views quote it (src/memory/dedupe.py:296 `_brief`). */
@Serializable
data class MemoryBrief(val id: String = "", val text: String = "", val kind: String? = null)

/** One open conflict: `a` newer, `b` older (src/memory/dedupe.py:702-713; web memory/index.js:810-820). */
@Serializable
data class MemoryConflict(val a: MemoryBrief = MemoryBrief(), val b: MemoryBrief = MemoryBrief(), val reason: String? = null)

/** A fold conflict: the atom contradicts a page section (src/organise/fold.py `conflicts`). */
@Serializable
data class FoldConflict(
    val id: String = "",
    val text: String = "",
    @SerialName("as_of") val asOf: String = "",
    val path: String = "",
    val heading: String = "",
    val why: String = "",
    val section: String = "",
)

/** An atom folded into a page (src/organise/fold.py `folded_rows`); `path` empty = page gone. */
@Serializable
data class FoldedMemory(
    val id: String = "",
    val text: String = "",
    val kind: String = "fact",
    @SerialName("as_of") val asOf: String = "",
    val page: String = "",
    val path: String = "",
    val anchor: String = "",
    @SerialName("folded_at") val foldedAt: Long = 0,
) {
    val where get() = if (path.isEmpty()) "page gone" else path + (if (anchor.isNotEmpty()) " # $anchor" else "")
}

@Serializable
data class FoldedList(val folded: List<FoldedMemory> = emptyList()) {
    companion object {
        /** A page delete's question when it absorbed [list] (web vault/absorbed.js `absorbedDeleteText`); "" = none. */
        fun pageDeleteText(list: List<FoldedMemory>): String {
            if (list.isEmpty()) return ""
            val lines = list.joinToString("\n") { "- ${it.text}" + if (it.asOf.isNotEmpty()) " (as of ${it.asOf})" else "" }
            return "This page holds ${list.size} folded memor${if (list.size == 1) "y" else "ies"}:\n$lines\n\n" +
                "They go to the Trash with the page (Undo brings both back). To erase one for good, use Forget on the page card first."
        }
    }
}

/** A page still mentioning a deleted / forgotten memory: [where] = `summary` or `was`. */
@Serializable
data class Leftover(val path: String = "", val title: String = "", val where: String = "") {
    /** Snackbar text (web vault/absorbed.js `leftoverText`). */
    fun text(): String = "Still mentioned on ${title.ifEmpty { path }} (${if (where == "summary") "in its summary" else "in a \"was\" note"})"
}

/** `POST /api/memory/folded/{id}/delete` (fold.delete_folded): `job` null = its line was already gone. */
@Serializable
data class FoldedDelete(val job: String? = null, val path: String = "", val removed: Int = 0,
                        val leftovers: List<Leftover> = emptyList())

/** `POST /api/memory/folded/{id}/forget` (fold.forget). */
@Serializable
data class FoldedForget(val removed: Int = 0, val leftovers: List<Leftover> = emptyList())

@Serializable
data class MemoryConflicts(val conflicts: List<MemoryConflict> = emptyList(), val fold: List<FoldConflict> = emptyList())

/** `POST /api/memory/bulk-delete` answer (src/memory/routes.py `bulk_delete_memories`): Trash ids; [missed] = not moved. */
@Serializable
data class BulkDeleteResult(
    val deleted: Int = 0,
    val ids: List<String> = emptyList(),
    val run: HousekeepingRun? = null,
    val undo: BulkUndo? = null,
    val missed: Int = 0,
    val leftovers: List<Leftover> = emptyList(),
)

/** `POST /api/memory/sources/forget` answer (src/memory/sources.py `forget`). */
@Serializable
data class SourceForget(val forgotten: Int = 0, val leftovers: List<Leftover> = emptyList())

@Serializable
data class BulkUndo(val source: String = "memories", val ids: List<String> = emptyList())

/** One suggestion from `POST /api/memory/import` (src/memory/routes.py): object or plain string. */
data class MemorySuggestion(val text: String, val kind: String = "fact", val subject: String = "")

/** Parses `{suggestions:[{text,kind,subject?}|"text"], filename, message}` the way the web does (memory/index.js). */
fun parseSuggestions(text: String): Pair<List<MemorySuggestion>, String?> {
    val o = OutisJson.parseToJsonElement(text) as? JsonObject ?: return emptyList<MemorySuggestion>() to null
    val list = (o["suggestions"] as? kotlinx.serialization.json.JsonArray).orEmpty().mapNotNull { el ->
        when (el) {
            is kotlinx.serialization.json.JsonPrimitive -> el.contentOrNull?.trim()?.takeIf { it.isNotEmpty() }?.let { MemorySuggestion(it) }
            is JsonObject -> {
                val t = (el["text"] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull?.trim().orEmpty()
                val k = (el["kind"] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull?.trim().orEmpty()
                val sub = (el["subject"] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull?.trim().orEmpty()
                if (t.isEmpty()) null else MemorySuggestion(t, k.takeIf { it in MEMORY_KINDS } ?: "fact", sub)
            }
            else -> null
        }
    }.distinctBy { it.text }
    return list to (o["filename"] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull
}

/** The web's sort picker (static/index.html `#memory-sort`; memory/index.js:968-996). */
enum class MemorySort(val label: String) {
    NEWEST("Newest"), OLDEST("Oldest"), ALPHA("A-Z"), USES("Most sent"), USED("Most used"),
    SOURCE("By chat"), SOURCE_RECENT("By chat, newest");

    val bySource: Boolean get() = this == SOURCE || this == SOURCE_RECENT
}

fun parseMemoryList(text: String): List<MemoryItem> = OutisJson.decodeFromString(MemoryList.serializer(), text).memory

/** Web order (memory/index.js `getFilteredMemories`): the picked sort. */
fun sortMemories(items: List<MemoryItem>, sort: MemorySort = MemorySort.NEWEST): List<MemoryItem> {
    val by: Comparator<MemoryItem> = when (sort) {
        MemorySort.NEWEST -> compareByDescending { it.timestamp ?: 0.0 }
        MemorySort.OLDEST -> compareBy { it.timestamp ?: 0.0 }
        MemorySort.ALPHA -> compareBy { it.text }
        MemorySort.USES -> compareByDescending<MemoryItem> { it.uses }.thenByDescending { it.timestamp ?: 0.0 }
        MemorySort.USED -> compareByDescending<MemoryItem> { it.usedCount }.thenByDescending { it.uses }
        MemorySort.SOURCE, MemorySort.SOURCE_RECENT ->
            return sourceGroups(items, recent = sort == MemorySort.SOURCE_RECENT).flatMap { it.second }
    }
    return items.sortedWith(by)
}

/** Memories per source (web memory/index.js `_sourceOrder`): biggest group first ([recent]: newest first),
 * unknown last; newest first inside a group. */
fun sourceGroups(items: List<MemoryItem>, recent: Boolean = false): List<Pair<MemorySource, List<MemoryItem>>> {
    val groups = items.groupBy { it.sourceInfo.key }.map { (_, list) ->
        list.first().sourceInfo to list.sortedByDescending { it.timestamp ?: 0.0 }
    }
    fun latest(g: Pair<MemorySource, List<MemoryItem>>) = g.second.maxOf { it.timestamp ?: 0.0 }
    val order = compareBy<Pair<MemorySource, List<MemoryItem>>> { it.first.key == "unknown" }.let { base ->
        if (recent) base.thenByDescending { latest(it) }.thenByDescending { it.second.size }
        else base.thenByDescending { it.second.size }.thenByDescending { latest(it) }
    }.thenBy { it.first.key }
    return groups.sortedWith(order)
}

/** Kind chip counts (web memory/index.js `buildCategoryChips`): All first, then fact, rule, target. */
fun kindCounts(items: List<MemoryItem>): Map<String, Int> = items.groupingBy { it.kindOrDefault }.eachCount()

/** Web filter (memory/index.js `_visible`): case-insensitive text (or source name) match, then kind, then
 *  [source] (a source key; `project:<pj-id>` = that project's chats or scope). */
fun filterMemories(items: List<MemoryItem>, query: String, kind: String?, source: String? = null): List<MemoryItem> {
    val q = query.trim().lowercase()
    return items.filter { m ->
        (q.isEmpty() || m.text.lowercase().contains(q) || m.sourceInfo.name.lowercase().contains(q)) &&
            (kind == null || m.kindOrDefault == kind) &&
            (source == null || if (source.startsWith("project:")) {
                val pid = source.removePrefix("project:")
                m.sourceInfo.project == pid || m.scope == source
            } else m.sourceInfo.key == source)
    }
}

/** Endpoint calls for the Memory screen. */
class MemoryApi(private val container: AppContainer) {
    private val api: OutisApi get() = container.api

    /** `GET /api/memory` (src/memory/routes.py:185-189). */
    suspend fun list(): List<MemoryItem> = api.get("/api/memory").parsed(::parseMemoryList)

    /** `POST /api/memory/add` JSON `{text, kind}` (src/memory/routes.py `api_add_memory`; web memory/index.js `addNewMemory`). */
    suspend fun add(text: String, kind: String, subject: String = ""): MemoryAddResult {
        val body = buildJsonObject { put("text", text); put("kind", kind); if (subject.isNotBlank()) put("subject", subject) }
        return api.postJson("/api/memory/add", body).decode(MemoryAddResult.serializer())
    }

    /** `PUT /api/memory/{id}` form `text, kind, scope?` (src/memory/routes.py `update_memory`); [scope] `global` or
     *  `chat` (a target: only the chat it came from). */
    suspend fun update(id: String, text: String, kind: String?, scope: String? = null) {
        val fields = buildMap {
            put("text", text); if (!kind.isNullOrBlank()) put("kind", kind); if (!scope.isNullOrBlank()) put("scope", scope)
        }
        api.putForm("/api/memory/${enc(id)}", fields)
    }

    /** `GET /api/memory/targets/review`. */
    suspend fun targetReview(): TargetReview = api.get("/api/memory/targets/review").decode(TargetReview.serializer())

    /** `POST /api/memory/targets/settle {ids, action}`; action lasting / chat / extend / trash. */
    suspend fun settleTargets(ids: Collection<String>, action: String): TargetSettle =
        api.postJson("/api/memory/targets/settle", buildJsonObject {
            put("ids", buildJsonArray { ids.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } })
            put("action", action)
        }).decode(TargetSettle.serializer())

    /** `POST /api/memory/{id}/archive` form `archived` (src/memory/routes.py:908-924). */
    suspend fun archive(id: String, archived: Boolean) {
        api.postMultipart("/api/memory/${enc(id)}/archive", mapOf("archived" to archived.toString()))
    }

    /** `DELETE /api/memory/{id}`: to the Trash, answer carries Undo (src/memory/routes.py:1031-1050). */
    suspend fun delete(id: String): MemoryDeleteResult =
        api.delete("/api/memory/${enc(id)}").decode(MemoryDeleteResult.serializer())

    /** `POST /api/trash/{source}/{id}/restore` (src/data/routes/trash.py:66-70; web static/js/data/trash.js:60). */
    suspend fun restoreFromTrash(source: String, id: String) {
        api.postJson("/api/trash/${enc(source)}/${enc(id)}/restore")
    }

    /** `POST /api/memory/{id}/promote-to-profile` `{then}`: a fact -> the user page summary, a rule -> the Rules page,
     *  a target -> `## Goals` of the user page (project-scoped: the project page). */
    suspend fun promote(id: String, then: String): PromoteResult = api.postJson("/api/memory/${enc(id)}/promote-to-profile", buildJsonObject { put("then", then) }).decode(PromoteResult.serializer())

    /** `GET /api/memory/{id}/page` (src/memory/routes.py:874-887). */
    suspend fun page(id: String): MemoryPage =
        api.get("/api/memory/${enc(id)}/page").decode(MemoryPage.serializer())

    /** `POST /api/memory/suggest-profile` (src/memory/routes.py:678-751; web static/js/memory/injection.js:258-320). */
    suspend fun suggestProfile(): ProfileSuggestion =
        api.postJson("/api/memory/suggest-profile", JsonObject(emptyMap())).decode(ProfileSuggestion.serializer())

    /** `POST /api/memory/bulk-delete {ids, folded}`: to the Trash; [folded] = folded atoms (their lines leave the
     *  page; restore puts them back). src/memory/routes.py `bulk_delete_memories`; web memory/index.js `_bulkTrash`. */
    suspend fun bulkDelete(ids: Collection<String>, folded: Collection<String> = emptyList()): BulkDeleteResult =
        api.postJson("/api/memory/bulk-delete", buildJsonObject {
            put("ids", buildJsonArray { ids.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } })
            put("folded", buildJsonArray { folded.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } })
        }).decode(BulkDeleteResult.serializer())

    /** `POST /api/memory/sources/forget {source}`: every memory from that source, for good (no Undo). */
    suspend fun forgetSource(key: String): SourceForget =
        api.postJson("/api/memory/sources/forget", buildJsonObject { put("source", key) }).decode(SourceForget.serializer())

    /** Undo of a Trash fallback: one restore per id (src/data/routes/trash.py:66-70; web data/trash.js undoToast). */
    suspend fun restoreMany(source: String, ids: List<String>) { ids.forEach { restoreFromTrash(source, it) } }

    /** `GET /api/memory/conflicts`: memory pairs and fold conflicts (src/memory/routes.py `memory_conflicts`). */
    suspend fun allConflicts(): MemoryConflicts =
        api.get("/api/memory/conflicts").decode(MemoryConflicts.serializer())

    suspend fun conflicts(): List<MemoryConflict> = allConflicts().conflicts

    /** `POST /api/memory/conflicts/fold {id, keep}`; keep = page / memory / later. */
    suspend fun resolveFold(id: String, keep: String) {
        api.postJson("/api/memory/conflicts/fold", buildJsonObject { put("id", id); put("keep", keep) })
    }

    /** `GET /api/memory/folded` (src/memory/routes.py `folded_memories`): atoms folded into pages. */
    /** Placed rules / preferences lines (src/vault/operators.py). */
    suspend fun lines(): RuleLines = api.get("/api/memory/lines").decode(RuleLines.serializer())

    /** "Make rule" / "Make preference" ([kind]), or [delete] (one page write; Undo in the page history). */
    suspend fun editLine(line: RuleLine, kind: String? = null, delete: Boolean = false): LineEditResult =
        api.postJson("/api/memory/lines/edit", buildJsonObject {
            put("id", line.id); put("hash", line.hash)
            if (kind != null) put("kind", kind)
            if (delete) put("delete", true)
        }).decode(LineEditResult.serializer())

    suspend fun folded(): List<FoldedMemory> =
        api.get("/api/memory/folded").decode(FoldedList.serializer()).folded

    /** `GET /api/memory/folded?page=<page id>`: the atoms that page absorbed (property card, delete question). */
    suspend fun foldedInto(pageId: String): List<FoldedMemory> =
        api.get("/api/memory/folded?page=${enc(pageId)}").decode(FoldedList.serializer()).folded

    /** `POST /api/memory/folded/{id}/delete`: its lines leave the page (Undo: [undoDeleteFolded]). */
    suspend fun deleteFolded(id: String): FoldedDelete =
        api.postJson("/api/memory/folded/${enc(id)}/delete").decode(FoldedDelete.serializer())

    /** `POST /api/memory/folded/{id}/undo {job}`. */
    suspend fun undoDeleteFolded(id: String, job: String) {
        api.postJson("/api/memory/folded/${enc(id)}/undo", buildJsonObject { put("job", job) })
    }

    /** `POST /api/memory/folded/{id}/forget`: lines, page history, Trash and index entry go; no Undo. */
    suspend fun forgetFolded(id: String): FoldedForget =
        api.postJson("/api/memory/folded/${enc(id)}/forget").decode(FoldedForget.serializer())

    /** `POST /api/memory/conflicts/resolve {a, b, keep}` (src/memory/routes.py:244-261); keep = a (newer) / b (older) / both. */
    suspend fun resolveConflict(a: String, b: String, keep: String) {
        api.postJson("/api/memory/conflicts/resolve", buildJsonObject { put("a", a); put("b", b); put("keep", keep) })
    }

    /** `POST /api/memory/import` multipart `file` (src/memory/routes.py:450-612; web memory/index.js:1730-1760). */
    suspend fun importFile(name: String, mime: String, bytes: ByteArray): Pair<List<MemorySuggestion>, String?> =
        api.postMultipart("/api/memory/import", files = listOf(OutisApi.FilePart("file", name, mime, bytes))).parsed { parseSuggestions(it) }

    /** `GET /api/memory` raw, for Export (the web exports the list it holds, memory/index.js:1689-1703). */
    suspend fun exportJson(): String {
        val el = api.get("/api/memory").jsonElement()
        val list = (el as? JsonObject)?.get("memory") ?: el
        return kotlinx.serialization.json.Json { prettyPrint = true }.encodeToString(kotlinx.serialization.json.JsonElement.serializer(), list)
    }

    /** `GET /api/agent/profile` (src/agent/routes/system_prompt.py:171-175). */
    suspend fun profile(): UserProfile =
        api.get("/api/agent/profile").decode(UserProfile.serializer())

    /** `PUT /api/agent/profile` `{profile}`: the user page summary (src/agent/routes/system_prompt.py; web memory/injection.js saveProfile). */
    suspend fun saveProfile(text: String) {
        api.putJson("/api/agent/profile", buildJsonObject { put("profile", text) })
    }
}

internal fun enc(s: String): String = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

/** Body for `POST /api/trust/mark` (src/trust/routes/trust.py:20-28, 275-290). */
internal fun markBody(store: String, id: String, fp: String) = buildJsonObject {
    put("items", buildJsonArray { add(buildJsonObject { put("store", store); put("id", id); put("fp", fp) }) })
}
