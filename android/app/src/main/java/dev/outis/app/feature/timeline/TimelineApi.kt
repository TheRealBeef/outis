package dev.outis.app.feature.timeline

import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import java.net.URLEncoder

/**
 * One Timeline entry (src/timeline/store.py `public`, derive.py): stored on a page, a memory's dates, or
 * derived on read. [label] is the server's date wording ("by 2027", "~Jun 2024", "14 Jun 2026").
 */
@Serializable
data class TimelineEntry(
    val id: String = "",
    val kind: String = "event",
    @SerialName("when") val whenText: String = "",
    val end: String? = null,
    val approx: Boolean = false,
    val rel: String? = null,
    val status: String? = null,
    val text: String = "",
    val source: String? = null,
    val confirmed: Boolean = true,
    val trusted: Boolean = true,
    /** stored | memory | derived. */
    val origin: String = "stored",
    val editable: Boolean = false,
    /** page | history | field | relation | fact | memory | project | lead | frontmatter | open_item ... */
    val basis: String? = null,
    val link: JsonObject? = null,
    val label: String = "",
    /** ISO day the entry starts on (sort key); "" when the date does not read. */
    val start: String? = null,
    @SerialName("source_label") val sourceLabel: String? = null,
    /** Listings only (`/entries`, `/upcoming`): whose entry it is. */
    val subject: TimelineSubjectRef? = null,
    /** `/upcoming` only: an open goal / deadline whose date has passed. */
    val overdue: Boolean = false,
) {
    val hasStatus: Boolean get() = kind in TimelineLogic.STATUS_KINDS
    val open: Boolean get() = hasStatus && (status ?: "open") == "open"
    val year: String get() = (start?.takeIf { it.length >= 4 } ?: whenText).take(4)
    fun linkStr(key: String): String? = (link?.get(key) as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() }
}

@Serializable
data class TimelineRollupItem(
    val id: String = "",
    val title: String = "",
    /** Date only (all day) or UTC ISO. */
    val due: String? = null,
    @SerialName("all_day") val allDay: Boolean = false,
    val repeat: String? = null,
    val overdue: Boolean = false,
    val past: Boolean = false,
)

@Serializable
data class TimelineRollupNext(val title: String = "", val due: String? = null, val id: String = "")

/** Tasks / Calendar items linked to the subject's page: one row each, never one row per item. */
@Serializable
data class TimelineRollup(
    val key: String = "",
    val label: String = "",
    val count: Int = 0,
    val overdue: Int = 0,
    val next: TimelineRollupNext? = null,
    val items: List<TimelineRollupItem> = emptyList(),
)

@Serializable
data class TimelineSubject(val type: String = "", val id: String = "", val title: String = "", val writable: Boolean = false)

@Serializable
data class TimelineData(
    val subject: TimelineSubject = TimelineSubject(),
    val entries: List<TimelineEntry> = emptyList(),
    val rollups: List<TimelineRollup> = emptyList(),
)

/** A listed entry's subject: `href` is the web link that opens it (`#open=entity:<id>`, `#open=projects&id=<id>`). */
@Serializable
data class TimelineSubjectRef(
    val type: String = "",
    val id: String = "",
    val title: String = "",
    @SerialName("entity_kind") val entityKind: String? = null,
    val href: String? = null,
)

/** `GET /api/timeline/entries`: one page of entries across subjects, open goals and deadlines first. */
@Serializable
data class TimelineListing(val entries: List<TimelineEntry> = emptyList(), val total: Int = 0)

/** `GET /api/timeline/upcoming`: open goals and deadlines up to [days] ahead, overdue ones included. */
@Serializable
data class TimelineUpcoming(val days: Int = 0, val entries: List<TimelineEntry> = emptyList())

/** All-entities listing filters: entry [kind] (event / change / deadline / goal), [entityKind]; null = any. */
data class TimelineAllFilter(val kind: String? = null, val entityKind: String? = null)

/** A new or edited entry from the Add form. */
data class TimelineDraft(
    val kind: String = "event",
    val whenText: String = "",
    val end: String = "",
    val approx: Boolean = false,
    val rel: String = "at",
    val text: String = "",
)

/** `/api/timeline` (src/timeline/routes.py). Writes are the user's: source "you", confirmed. */
class TimelineApi(private val api: OutisApi) {
    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    /** `GET /api/timeline/{type}/{id}`: stored + derived entries, oldest first, and roll-ups. */
    suspend fun read(type: String, id: String): TimelineData =
        api.get("/api/timeline/${enc(type)}/${enc(id)}").decode(TimelineData.serializer())

    /** `POST /api/timeline/{type}/{id}`; a repeat adds nothing (`added: false`). */
    suspend fun add(type: String, id: String, d: TimelineDraft): TimelineEntry =
        api.postJson("/api/timeline/${enc(type)}/${enc(id)}", body(d)).decode(TimelineEntry.serializer())

    /** `PATCH /api/timeline/entry/{id}` with the draft's fields (the user's edit confirms it). */
    suspend fun update(entryId: String, d: TimelineDraft): TimelineEntry =
        api.patchJson("/api/timeline/entry/${enc(entryId)}", body(d)).decode(TimelineEntry.serializer())

    suspend fun confirm(entryId: String) {
        api.patchJson("/api/timeline/entry/${enc(entryId)}", buildJsonObject { put("confirm", true) })
    }

    /** open | met | missed | dropped (goals and deadlines). */
    suspend fun setStatus(entryId: String, status: String) {
        api.patchJson("/api/timeline/entry/${enc(entryId)}", buildJsonObject { put("status", status) })
    }

    /** `GET /api/timeline/entries?subject=entity&...`: every entity's entries, one page. */
    suspend fun entries(f: TimelineAllFilter, offset: Int = 0, limit: Int = ComingUp.PAGE): TimelineListing =
        api.get("/api/timeline/entries", ComingUp.entriesParams(f, offset, limit)).decode(TimelineListing.serializer())

    /** `GET /api/timeline/upcoming?days=`: Coming up, sorted by [ComingUp.sort]. */
    suspend fun upcoming(days: Int = ComingUp.DAYS): List<TimelineEntry> =
        ComingUp.sort(api.get("/api/timeline/upcoming", mapOf("days" to days)).decode(TimelineUpcoming.serializer()).entries)

    suspend fun remove(entryId: String) { api.delete("/api/timeline/entry/${enc(entryId)}") }

    /** A memory's "true from / until" ([TimelineLogic.memoryDraft]); both blank clears them. */
    suspend fun setMemoryDates(memoryId: String, from: String, until: String) {
        val d = TimelineLogic.memoryDraft(from, until)
        if (d == null) remove("mem:$memoryId") else add("memory", memoryId, d)
    }

    companion object {
        fun body(d: TimelineDraft): JsonObject = buildJsonObject {
            put("kind", d.kind)
            put("when", d.whenText.trim())
            if (d.end.isNotBlank() && TimelineLogic.spanRel(d.rel)) put("end", d.end.trim()) else put("end", JsonNull)
            put("approx", d.approx)
            put("rel", d.rel)
            put("text", d.text.trim())
        }
    }
}

/** Coming up (goals and deadlines across entities, projects and pages) and the all-entities listing; pure, JVM-tested. */
object ComingUp {
    /** Days ahead `/upcoming` covers by default (server default, `days` 30). */
    const val DAYS = 30
    /** Rows a Coming up card / section shows before "Show all". */
    const val ROWS = 5
    /** All-entities listing page size. */
    const val PAGE = 50

    fun entriesParams(f: TimelineAllFilter, offset: Int, limit: Int): Map<String, Any?> = mapOf(
        "subject" to "entity",
        "entity_kind" to f.entityKind?.ifBlank { null },
        "kind" to f.kind?.ifBlank { null },
        "limit" to limit,
        "offset" to offset.takeIf { it > 0 },
    )

    /** Overdue first, then by date (undated last), then text. */
    fun sort(entries: List<TimelineEntry>): List<TimelineEntry> =
        entries.sortedWith(compareBy<TimelineEntry>({ !it.overdue }, { it.start.orEmpty().ifEmpty { it.whenText }.ifEmpty { "9999" } }, { it.text }))

    /** "Garden project · by 2027 · from a chat". */
    fun subtitle(e: TimelineEntry): String =
        listOfNotNull(e.subject?.title?.ifBlank { null }, TimelineLogic.subtitle(e).ifBlank { null }).joinToString(" · ")

    /**
     * Where a listed entry opens: (feature key, arg). The subject's `href` first (through [parse], the deep-link
     * parser), else by subject type; null = nowhere.
     */
    fun target(e: TimelineEntry, parse: (String) -> Pair<String, String?>? = { null }): Pair<String, String?>? {
        val s = e.subject ?: return TimelineLogic.target(e)
        s.href?.takeIf { it.isNotBlank() }?.let(parse)?.let { return it }
        if (s.id.isBlank()) return TimelineLogic.target(e)
        return when (s.type) {
            "entity" -> "entities" to s.id
            "project" -> "projects" to "${s.id}/overview"
            "memory" -> "memory" to s.id
            else -> TimelineLogic.target(e)
        }
    }

    /** Append a further page, an entry once. */
    fun merge(old: List<TimelineEntry>, page: List<TimelineEntry>): List<TimelineEntry> {
        val seen = old.mapTo(HashSet()) { it.id }
        return old + page.filter { it.id.isBlank() || seen.add(it.id) }
    }
}
