package dev.outis.app.feature.entities

import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

@Serializable
data class EntityFact(val text: String = "", val source: String? = null, val at: String? = null) {
    /** `YYYY-MM-DD` the fact holds as of (src/entities/vault_entities.py `as_of`). */
    val asOf: String? get() = at?.take(10)?.takeIf { Regex("""\d{4}-\d{2}-\d{2}""").matches(it) }
}

/** `relations_of` row (src/entities/store.py:781-805). */
@Serializable
data class EntityRelation(
    val id: String = "",
    val type: String = "",
    val direction: String = "out",
    @SerialName("other_id") val otherId: String = "",
    @SerialName("other_name") val otherName: String = "",
    @SerialName("other_kind") val otherKind: String? = null,
    val note: String = "",
    /** YYYY / YYYY-MM / YYYY-MM-DD or null. */
    val since: String? = null,
    val until: String? = null,
    /** false = ended. */
    val current: Boolean = true,
) {
    /** Wording from this entity: "works at" out, "employs" in. */
    val typeLabel: String get() = EntityRelations.label(type, incoming = direction == "in")
}

/** `links_of(titles=True)` row (src/entities/store.py:964-979). */
@Serializable
data class EntityLink(
    val id: String = "",
    @SerialName("target_type") val targetType: String = "",
    @SerialName("target_id") val targetId: String = "",
    val note: String = "",
    val title: String = "",
) {
    /** Web labels (static/js/entities/index.js:54). */
    val typeLabel: String get() = LINK_LABELS[targetType] ?: targetType

    companion object {
        val LINK_LABELS = mapOf(
            "note" to "Wiki page", "task" to "Task", "event" to "Event", "email" to "Email",
            "document" to "Document", "memory" to "Memory", "chat" to "Chat", "file" to "File",
            "project" to "Project",
        )
    }
}

@Serializable
data class EntityDuplicate(val id: String = "", val name: String = "", val kind: String? = null, val summary: String = "")

/**
 * One entity (`entity_dict`, src/entities/store.py:193-221); the detail call adds `relations`, `links`
 * and `page_openable` (src/entities/routes.py:276-285), the list adds `possible_duplicates` to new
 * ones (src/entities/routes.py:127-138).
 */
@Serializable
data class Entity(
    val id: String = "",
    val kind: String = "person",
    val name: String = "",
    val aliases: List<String> = emptyList(),
    val summary: String = "",
    @SerialName("context_words") val contextWords: List<String> = emptyList(),
    @SerialName("facts") val factsRaw: List<JsonElement> = emptyList(),
    val emails: List<String> = emptyList(),
    val phones: List<String> = emptyList(),
    val address: String = "",
    val birthday: String = "",
    val org: String = "",
    val title: String = "",
    val notes: String = "",
    /** Non-core kind fields: key -> string, or a list for multi fields. */
    val fields: Map<String, JsonElement> = emptyMap(),
    val status: String = "confirmed",
    val origin: String = "",
    @SerialName("text_source") val textSource: String = "",
    @SerialName("page_path") val pagePath: String = "",
    @SerialName("page_openable") val pageOpenable: Boolean = false,
    val relations: List<EntityRelation> = emptyList(),
    val links: List<EntityLink> = emptyList(),
    @SerialName("possible_duplicates") val possibleDuplicates: List<EntityDuplicate> = emptyList(),
    /** Detail only; absent = legacy values with no source. */
    val provenance: EntityProvenanceMap = EntityProvenanceMap(),
    val shared: List<EntityShared> = emptyList(),
    @SerialName("merge_suggestions") val mergeSuggestions: List<EntityMergeSuggestion> = emptyList(),
    /** New view rows (`?new=true`): "new" / "changed" since you looked (seen list `entities`). */
    @SerialName("seen_state") val seenState: String? = null,
    @SerialName("seen_diff") val seenDiffRaw: JsonElement? = null,
) {
    /** New / Changed mark with its field diff. */
    val seen: dev.outis.app.core.network.SeenMark
        get() = dev.outis.app.core.network.SeenMark(seenState?.takeIf { it == "new" || it == "changed" },
            dev.outis.app.core.network.Seen.diff(seenDiffRaw))

    /** Facts are `{text, source, at}` objects (src/entities/store.py:612); a bare string is read as text. */
    val facts: List<EntityFact>
        get() = factsRaw.mapNotNull { f ->
            when (f) {
                is JsonObject -> EntityFact(
                    text = (f["text"] as? JsonPrimitive)?.contentOrNull.orEmpty(),
                    source = (f["source"] as? JsonPrimitive)?.contentOrNull,
                    at = (f["at"] as? JsonPrimitive)?.contentOrNull,
                )
                is JsonPrimitive -> f.contentOrNull?.let { EntityFact(it) }
                else -> null
            }
        }
    val isArchived: Boolean get() = status == "archived"
    val isPerson: Boolean get() = kind == "person"

    /** A field's values: core fields from their top-level key, the rest from [fields]. */
    fun values(f: EntityField): List<String> = when (f.key) {
        "emails" -> emails
        "phones" -> phones
        "title" -> listOf(title)
        "org" -> listOf(org)
        "address" -> listOf(address)
        "birthday" -> listOf(birthday)
        else -> fieldValues(f.key)
    }.filter { it.isNotBlank() }

    fun fieldValues(key: String): List<String> = when (val v = fields[key]) {
        is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        is JsonPrimitive -> listOfNotNull(v.contentOrNull)
        else -> emptyList()
    }.filter { it.isNotBlank() }

    /** Row meta line as the web's `_rowHtml` (entities/index.js:241-246). */
    fun metaLine(): String = buildList {
        add(EntityKind.one(kind))
        listOf(title, org).filter { it.isNotBlank() }.takeIf { it.isNotEmpty() }?.let { add(it.joinToString(", ")) }
        if (aliases.isNotEmpty()) add("aka " + aliases.take(3).joinToString(", "))
    }.joinToString(" · ")
}

@Serializable
data class EntityListResponse(val entities: List<Entity> = emptyList(), val count: Int = 0)

/** `GET /api/entities/counts` (src/entities/store.py:1074-1098). */
@Serializable
data class EntityCounts(
    @SerialName("by_kind") val byKind: Map<String, Int> = emptyMap(),
    val all: Int = 0,
    /** Entities > New = arrived / changed since you looked, plus unaccepted (src/entities/seen_list.py). */
    val new: Int = 0,
    /** Found by the assistant, not accepted yet (status "new"). */
    val unaccepted: Int = 0,
    val archived: Int = 0,
    @SerialName("merge_suggestions") val mergeSuggestions: Int = 0,
    /** Asked about an entity, waiting for an answer (src/entities/questions.py). */
    val questions: Int = 0,
)

/** Where a new entity came from, in words (entities/index.js `sourceLabel`, 260-275). */
fun entitySourceLabel(origin: String?): String {
    val o = origin.orEmpty().trim().removePrefix("clean:").let { if (it == "agent:outside") "agent" else it }
    return when {
        o == "agent" -> "from the assistant"
        o == "extracted:chat" -> "found in a chat"
        o == "extracted:memory" -> "found in your memories"
        o.startsWith("extracted") -> "found by the assistant"
        o == "contacts" -> "from contacts"
        o == "user" || o.isEmpty() -> ""
        else -> "from $o"
    }
}

/** List filter: the web's left nav (entities/index.js:180-186, 222-231). */
sealed interface EntityView {
    data object All : EntityView
    data object New : EntityView
    data object Archived : EntityView
    data class Kind(val kind: EntityKind) : EntityView

    fun query(q: String): Map<String, Any?> {
        val qq = q.trim().ifBlank { null }
        return when (this) {
            All -> mapOf("q" to qq)
            New -> mapOf("new" to true, "q" to qq)
            Archived -> mapOf("status" to "archived", "q" to qq)
            is Kind -> mapOf("kind" to kind.id, "q" to qq)
        }
    }

    val title: String
        get() = when (this) {
            All -> "All entities"
            New -> "New since you looked"
            Archived -> "Archived"
            is Kind -> kind.label
        }
}

fun parseEntityList(text: String): List<Entity> = OutisJson.decodeFromString(EntityListResponse.serializer(), text).entities
fun parseEntity(text: String): Entity = OutisJson.decodeFromString(Entity.serializer(), text)

/**
 * The PATCH body for an edit: only the fields that changed (`update_entity` applies the fields
 * present, src/entities/store.py:224-254; web entities/index.js:520-540 sends one field at a time).
 */
fun entityPatch(before: Entity, after: Entity): JsonObject = buildJsonObject {
    if (after.name != before.name) put("name", after.name)
    if (after.kind != before.kind) put("kind", after.kind)
    fun list(key: String, a: List<String>, b: List<String>) {
        if (a != b) put(key, JsonArray(b.map { JsonPrimitive(it) }))
    }
    list("aliases", before.aliases, after.aliases)
    list("context_words", before.contextWords, after.contextWords)
    list("emails", before.emails, after.emails)
    list("phones", before.phones, after.phones)
    if (after.summary != before.summary) put("summary", after.summary)
    if (after.address != before.address) put("address", after.address)
    if (after.birthday != before.birthday) put("birthday", after.birthday)
    if (after.org != before.org) put("org", after.org)
    if (after.title != before.title) put("title", after.title)
    if (after.notes != before.notes) put("notes", after.notes)
    val changed = (before.fields.keys + after.fields.keys).filter { before.fieldValues(it) != after.fieldValues(it) }
    if (changed.isNotEmpty()) put("fields", buildJsonObject {
        changed.forEach { k ->
            val v = after.fields[k]
            put(k, if (v is JsonArray) JsonArray(after.fieldValues(k).map { JsonPrimitive(it) }) else JsonPrimitive(after.fieldValues(k).firstOrNull().orEmpty()))
        }
    })
}

/** [fields] with one extra field set from edit text: multi = one value per line. */
fun withField(fields: Map<String, JsonElement>, f: EntityField, text: String): Map<String, JsonElement> =
    fields + (f.key to if (f.multi) JsonArray(linesToList(text).map { JsonPrimitive(it) }) else JsonPrimitive(text.trim()))

/** One-per-line text field -> list (blank lines dropped, trimmed, case-insensitive de-dupe like `_clean_list`). */
fun linesToList(text: String): List<String> {
    val seen = HashSet<String>()
    return text.split('\n', ',').map { it.trim() }.filter { it.isNotEmpty() && seen.add(it.lowercase()) }
}

private fun enc(s: String): String = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

/** Endpoint calls (router prefix `/api/entities`, src/entities/routes.py:81). */
class EntitiesApi(private val api: OutisApi) {
    /** `GET /api/entities?kind&status&q` (src/entities/routes.py:127-138). */
    suspend fun list(view: EntityView, q: String): List<Entity> = api.get("/api/entities", view.query(q)).parsed(::parseEntityList)

    /** `GET /api/entities/counts` (src/entities/routes.py:171-174). */
    suspend fun counts(): EntityCounts = api.get("/api/entities/counts").decode(EntityCounts.serializer())

    /** `GET /api/entities/{id}` with relations and links (src/entities/routes.py:276-285). */
    suspend fun get(id: String): Entity = api.get("/api/entities/${enc(id)}").parsed { parseEntity(it) }

    /** `POST /api/entities` `{name, kind}` (src/entities/routes.py:160-164; web entities/index.js:947). */
    suspend fun create(name: String, kind: String): Entity =
        api.postJson("/api/entities", buildJsonObject { put("name", name); put("kind", kind) }).parsed { parseEntity(it) }

    /** `PATCH /api/entities/{id}` (src/entities/routes.py:287-291). */
    suspend fun update(id: String, patch: JsonObject) {
        if (patch.isNotEmpty()) api.patchJson("/api/entities/${enc(id)}", patch)
    }

    /** Accept a new one: status confirmed (web entities/index.js:744-746). */

    /** `POST /api/entities/{id}/archive` / `restore` (src/entities/routes.py:293-301). */
    suspend fun archive(id: String) { api.postJson("/api/entities/${enc(id)}/archive") }
    suspend fun restore(id: String) { api.postJson("/api/entities/${enc(id)}/restore") }

    /** `DELETE /api/entities/{id}`: the page goes to the vault Trash (src/entities/routes.py:303-307, src/entities/store.py:508-535). */
    suspend fun delete(id: String) { api.delete("/api/entities/${enc(id)}") }

    /** `POST /api/entities/merge` `{keep_id, drop_id}` (src/entities/routes.py:271-274, src/entities/store.py:1119). */
    suspend fun merge(keepId: String, dropId: String): Entity =
        api.postJson("/api/entities/merge", buildJsonObject { put("keep_id", keepId); put("drop_id", dropId) }).parsed { parseEntity(it) }

    /** `POST /api/entities/{id}/to-wiki`: the entity becomes a plain wiki page; returns its path. */
    suspend fun toWiki(id: String): String =
        api.postJson("/api/entities/${enc(id)}/to-wiki").jsonElement().jsonObject["path"]
            ?.jsonPrimitive?.contentOrNull.orEmpty()

    /** `POST /api/entities/{id}/facts` `{text}` (src/entities/routes.py:309-312). */
    suspend fun addFact(id: String, text: String) { api.postJson("/api/entities/${enc(id)}/facts", buildJsonObject { put("text", text) }) }

    /** `DELETE /api/entities/{id}/facts/{index}?text=` (src/entities/routes.py `remove_fact`): its Undo run id or null. */
    suspend fun removeFact(id: String, index: Int, text: String): String? =
        undoRunOf(api.send(io.ktor.http.HttpMethod.Delete, "/api/entities/${enc(id)}/facts/$index", params = mapOf("text" to text)))

    /** `PATCH /api/entities/{id}/facts/{index}` `{text (as seen), new}` (src/entities/routes.py `edit_fact`): Undo run id or null. */
    suspend fun editFact(id: String, index: Int, text: String, new: String): String? =
        undoRunOf(api.patchJson("/api/entities/${enc(id)}/facts/$index", buildJsonObject { put("text", text); put("new", new) }))

    /** `POST /api/bulk-tidy/undo` `{run_id}`: puts a fact remove / edit back (vault-job run). */
    suspend fun undoRun(runId: String) { api.postJson("/api/bulk-tidy/undo", buildJsonObject { put("run_id", runId) }) }

    private suspend fun undoRunOf(resp: io.ktor.client.statement.HttpResponse): String? =
        resp.jsonElement().jsonObject["undo_run"]?.jsonPrimitive?.contentOrNull?.takeIf { it.isNotBlank() }

    /** `GET /api/entities/graph?pages=` (src/entities/routes.py `entity_graph`, src/entities/graph.py): the entities map. */
    suspend fun graph(pages: Boolean = true): EntityGraph =
        api.get("/api/entities/graph", mapOf("pages" to pages)).decode(EntityGraph.serializer())

    /** `GET /api/entities/relation-types` `{types}`: the one vocabulary (src/constants.py `ENTITY_RELATIONS`). */
    suspend fun relationTypes(): List<String> =
        api.get("/api/entities/relation-types").jsonElement().jsonObject["types"]?.jsonArray
            ?.mapNotNull { it.jsonPrimitive.contentOrNull }?.takeIf { it.isNotEmpty() } ?: listOf("related_to")

    /** `POST /api/entities/{id}/relations` `{to_id, type, since?, until?}` (src/entities/routes.py:325-330). */
    suspend fun relate(id: String, toId: String, type: String, since: String = "", until: String = "") {
        api.postJson("/api/entities/${enc(id)}/relations", buildJsonObject {
            put("to_id", toId); put("type", type)
            if (since.isNotBlank()) put("since", since.trim())
            if (until.isNotBlank()) put("until", until.trim())
        })
    }

    /** `PATCH /api/entities/relations/{rid}` `{since, until}`; "" clears; 400 names a bad date. */
    suspend fun setRelationDates(relationId: String, since: String, until: String) {
        api.patchJson("/api/entities/relations/${enc(relationId)}", buildJsonObject { put("since", since.trim()); put("until", until.trim()) })
    }

    /** `GET /api/entities/{id}/history`, newest first. */
    suspend fun history(id: String): List<EntityHistoryEvent> =
        api.get("/api/entities/${enc(id)}/history").decode(EntityHistoryList.serializer()).events

    /** `POST /api/entities/{id}/confirm` `{key, value?}` -> the source, now confirmed. */
    suspend fun confirm(id: String, key: String, value: String? = null): EntitySource =
        api.postJson("/api/entities/${enc(id)}/confirm", sourceKey(key, value)).decode(EntitySource.serializer())

    /** `POST /api/entities/{id}/reject` `{key, value?}`: "Not right" removes the value or relation. */
    suspend fun reject(id: String, key: String, value: String? = null) {
        api.postJson("/api/entities/${enc(id)}/reject", sourceKey(key, value))
    }

    private fun sourceKey(key: String, value: String?) = buildJsonObject { put("key", key); if (value != null) put("value", value) }

    /** `GET /api/entities/unconfirmed`: entities holding values nobody confirmed. */
    suspend fun unconfirmed(): List<EntityUnconfirmed> =
        api.get("/api/entities/unconfirmed").decode(EntityUnconfirmedList.serializer()).entities

    /** `GET /api/entities/merge-suggestions`. */
    suspend fun mergeSuggestions(): List<EntityMergeSuggestion> =
        api.get("/api/entities/merge-suggestions").decode(EntityMergeSuggestions.serializer()).suggestions

    /** `POST /api/entities/not-same` `{a, b}`: stop suggesting this pair. */
    suspend fun notSame(a: String, b: String) {
        api.postJson("/api/entities/not-same", buildJsonObject { put("a", a); put("b", b) })
    }

    /** `DELETE /api/entities/relations/{rid}` (src/entities/routes.py:332-336). */
    suspend fun unrelate(relationId: String) { api.delete("/api/entities/relations/${enc(relationId)}") }

    /** `DELETE /api/entities/links/{lid}` (src/entities/routes.py:350-354). */
    suspend fun unlink(linkId: String) { api.delete("/api/entities/links/${enc(linkId)}") }

    /** Export path + params: `GET /export.json`, `GET /export.vcf[?id=]` (src/entities/routes.py:192-214; web api.js:64). */
    fun exportPath(vcf: Boolean): String = if (vcf) "/api/entities/export.vcf" else "/api/entities/export.json"

    /** `POST /api/entities/import`, raw JSON or vCard text (src/entities/routes.py:216-248; web api.js:71-85). */
    suspend fun importFile(text: String, vcard: Boolean): ImportResult =
        api.postText("/api/entities/import", text, if (vcard) "text/vcard" else "application/json").decode(ImportResult.serializer())

    /** `GET /api/entities/{id}/forget`: what Forget removes (src/entities/routes.py:250-254, src/entities/export.py:633-642). */
    suspend fun forgetPreview(id: String): ForgetPreview =
        api.get("/api/entities/${enc(id)}/forget").decode(ForgetPreview.serializer())

    /** `POST /api/entities/{id}/forget {also_memories}` (src/entities/routes.py:256-263, src/entities/export.py:680-683). */
    suspend fun forget(id: String, alsoMemories: Boolean): ForgetResult =
        api.postJson("/api/entities/${enc(id)}/forget", buildJsonObject { put("also_memories", alsoMemories) }).decode(ForgetResult.serializer())
}

@Serializable
data class ImportResult(val created: Int = 0, val merged: Int = 0, val skipped: Int = 0)

@Serializable
data class ForgetMemory(val id: String = "", val text: String = "")

@Serializable
data class ForgetPreview(
    val id: String = "",
    val name: String = "",
    val facts: Int = 0,
    val relations: Int = 0,
    val links: Int = 0,
    val memories: List<ForgetMemory> = emptyList(),
)

@Serializable
data class ForgetResult(val forgotten: String = "", @SerialName("memories_deleted") val memoriesDeleted: Int = 0)

/** The web's wording for export / import / forget (entities/index.js:686-727). */
object EntityPortText {
    /** vCard when the name ends .vcf or the text starts with a card (api.js:73). */
    fun isVcard(name: String, text: String): Boolean =
        name.endsWith(".vcf", ignoreCase = true) || text.take(200).contains("BEGIN:VCARD", ignoreCase = true)

    fun imported(r: ImportResult): String = "Imported: ${r.created} new, ${r.merged} merged" + if (r.skipped > 0) ", ${r.skipped} skipped" else ""

    private fun n(k: Int, one: String, many: String) = "$k ${if (k == 1) one else many}"

    fun forgetConfirm(p: ForgetPreview): String =
        "Forget \"${p.name}\"? The entity and its ${n(p.facts, "fact", "facts")}, ${n(p.relations, "relation", "relations")}, " +
            "${n(p.links, "link", "links")} are deleted for good, and the assistant stops recognising it."

    fun memoriesConfirm(p: ForgetPreview): String {
        val m = p.memories
        val list = m.take(5).joinToString("\n") { "• ${it.text}" }
        return "Also delete the ${n(m.size, "memory", "memories")} about \"${p.name}\"?\n\n$list" + if (m.size > 5) "\n…" else ""
    }

    fun forgot(r: ForgetResult): String =
        "Forgot ${r.forgotten}" + if (r.memoriesDeleted > 0) " and ${n(r.memoriesDeleted, "memory", "memories")}" else ""
}

/** Relation label from the "from" side: "works_at" -> "works at". */
fun relationLabel(type: String): String = EntityRelations.label(type)

/** Entities map node (src/entities/graph.py): an entity (`person` / `org`) or a linked wiki page (`page`). */
@Serializable
data class EntityGraphNode(
    val id: String,
    val title: String = "",
    val kind: String = "person",
    val type: String = "",
    val path: String? = null,
    val folder: String = "",
    val status: String = "",
    val created: String? = null,
    val degree: Int = 0,
)

/**
 * A typed relation ([rel] + [note], dates, [ended]), a page mention ([mention]), a memory / note link ([linked])
 * or a shared detail ([derived]: same phone / email / address / domain; [details] = every shared label).
 */
@Serializable
data class EntityGraphEdge(
    val s: String,
    val t: String,
    val rel: String? = null,
    val note: String? = null,
    val mention: Boolean = false,
    val linked: Boolean = false,
    val since: String? = null,
    val until: String? = null,
    val ended: Boolean = false,
    val derived: Boolean = false,
    val detail: String? = null,
    val label: String? = null,
    val value: String? = null,
    val details: List<String> = emptyList(),
    /** Look id in [EntityGraph.edgeStyles]; null = older server (derived here). */
    val style: Int? = null,
)

@Serializable
data class EntityGraph(
    val nodes: List<EntityGraphNode> = emptyList(),
    val edges: List<EntityGraphEdge> = emptyList(),
    val total: Int = 0,
    val truncated: Boolean = false,
    /** Link looks (src/constants.py `ENTITY_MAP_EDGE_STYLES`); empty = older server. */
    @SerialName("edge_styles") val edgeStyles: List<dev.outis.app.core.ui.graph.EdgeStyle> = emptyList(),
)
