package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsBytes
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.put

// ── Wiki (src/vault/routes/vault.py; shapes: src/vault/editor.py, src/vault/store.py) ───

/** Reference shelf `[label](doc:<id>#page=N)` link (vault_editor.page_view `doc_links`). */
@Serializable
data class DocLink(
    val label: String = "",
    @SerialName("doc_id") val docId: String,
    val page: Int? = null,
    val title: String = "",
    val pages: Int = 0,
    val exists: Boolean = false,
)

/** A link in a page view: parse_links + _resolve_link (src/vault/editor.py:49); `kind` = page|doc|entity|unresolved. */
@Serializable
data class PageLink(
    val target: String,
    val heading: String? = null,
    val alias: String? = null,
    val kind: String? = null,
    val id: String? = null,
    val path: String? = null,
)

@Serializable
data class Relink(val pages: List<String> = emptyList(), val links: Int = 0, val missed: List<JsonObject> = emptyList())

/** GET /api/vault/page: vault_store.read_page (l.1425) + vault_editor.page_view (l.100). */
@Serializable
data class VaultPage(
    val path: String,
    val id: String? = null,
    val title: String = "",
    val frontmatter: JsonObject = JsonObject(emptyMap()),
    val body: String = "",
    val hash: String = "",
    val links: List<PageLink> = emptyList(),
    @SerialName("frontmatter_text") val frontmatterText: String = "",
    val tags: List<String> = emptyList(),
    val type: String = "note",
    val plan: JsonObject? = null,
    val entity: JsonObject? = null,
    val manual: JsonObject? = null,
    /** Installed built-in skill page (vault_editor.page_view `builtin_skill`): read-only like the Manual. */
    @SerialName("builtin_skill") val builtinSkill: Boolean = false,
    val folder: String = "",
    val stale: String = "",
    val checked: String = "",
    val untrusted: Boolean = false,
    /** The review date passed because the source changed (vault/editor.js:957 `recheckText`). */
    @SerialName("stale_outside") val staleOutside: Boolean = false,
    /** Only on POST /api/vault/move (vault_editor.move_page l.520). */
    val relink: Relink? = null,
    /** The move's history job (POST /api/vault/undo {job} = its Undo). */
    val job: String? = null,
    /** Frontmatter moc: true = a map of contents page (vault_editor.page_view `moc`). */
    val moc: Boolean = false,
    /** Lower-cased link target -> that page's outline line, shown read-only under MOC lines ([MocDecor]). */
    @SerialName("moc_lines") val mocLines: Map<String, String> = emptyMap(),
    @SerialName("doc_links") val docLinks: List<DocLink> = emptyList(),
    /** Wiki review state ([PageReview]); null on older servers. */
    val review: PageReview? = null,
) {
    val readOnly get() = manual != null || builtinSkill
    /** Skill page (Skills/): trust and edits in the Skills window, never as a wiki page (trust/review.py). */
    val isSkill get() = skillPage(path) != null
    /** Skill name: run-block slug, else the file name. */
    val skillName get() = (frontmatter["skill"] as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it.isNotBlank() }
        ?: path.substringAfterLast('/').removeSuffix(".md")
    val isPlan get() = plan != null
    /** Card badge: special page role by path, else the app marker (`type`), else map of contents / page (propertyCard.js `_plainKind`). */
    val badge get() = specialPage(path) ?: skillPage(path) ?: if (type != "note") type else when {
        moc -> "map of contents"
        else -> "page"
    }
    /** Property card: Mark reviewed shows on a trusted, editable, unchecked page (vault/editor.js:902-924). */
    val canMarkReviewed get() = id != null && entity == null && !isSkill && type.lowercase() != "memory" && !untrusted && !readOnly && checked.isEmpty()
    /** Make skill: ordinary editable pages only (vault/editor.js). */
    val canMakeSkill get() = canToggleMoc && !moc
    /** Map of contents toggle: ordinary editable pages (vault/editor.js). */
    val canToggleMoc get() = !readOnly && !isSkill && entity == null && specialPage(path) == null
}

/** Skill page by path (server src/vault/skill_pages.py; vault/propertyCard.js skillPage): edited in the Skills window. */
fun skillPage(path: String): String? =
    if (Regex("^Skills/[^/]+\\.md$", RegexOption.IGNORE_CASE).matches(path)) "skill" else null

/** Special page role by path (server src/vault/library.py special_kind; vault/propertyCard.js specialPage). */
fun specialPage(path: String): String? = when {
    Regex("^Profile/Rules\\.md$", RegexOption.IGNORE_CASE).matches(path) -> "rules"
    Regex("^Profile/[^/]+\\.md$", RegexOption.IGNORE_CASE).matches(path) -> "user page"
    Regex("^Profile/Projects/[^/]+\\.md$", RegexOption.IGNORE_CASE).matches(path) -> "project"
    else -> null
}

@Serializable
data class TreeItem(
    val type: String,
    val path: String,
    val id: String? = null,
    @SerialName("note_type") val noteType: String? = null,
    val tags: List<String> = emptyList(),
    val stale: String = "",
    @SerialName("read_only") val readOnly: Boolean = false,
    /** Map of contents (listed first in its folder) and untrusted current text (vault_editor.tree_view). */
    val moc: Boolean = false,
    val untrusted: Boolean = false,
) {
    val name get() = path.substringAfterLast('/').let { if (type == "page") WikiResolver.noExt(it) else it }
    val parent get() = if ('/' in path) path.substringBeforeLast('/') else ""
}

/** A page using a wiki file (POST /api/vault/file/usage). */
@Serializable
data class FileUser(val id: String? = null, val path: String, val title: String = "")

@Serializable
data class FileUsage(val usage: Map<String, List<FileUser>> = emptyMap())

@Serializable
data class FileTrashed(val path: String, val token: String? = null)

/** POST /api/vault/file/delete: moved files with their Trash tokens, failed ones with the reason. */
@Serializable
data class FileTrashOut(val moved: List<FileTrashed> = emptyList(), val failed: List<JsonObject> = emptyList())

/** A wiki file renamed / moved: `relink` = pages whose links were fixed. */
@Serializable
data class FileMoved(val path: String, val title: String = "", val relink: Int = 0, val job: String? = null)

@Serializable
data class TreeResponse(val items: List<TreeItem> = emptyList(), @SerialName("folder_rules") val folderRules: JsonObject? = null, val version: Long = 0) {
    /** The folders the web hides unless "Internal folders" is on (folder_rules.internal, src/vault/routes/vault.py:129). */
    val internal: List<String> get() = (folderRules?.get("internal") as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }.orEmpty()
}

@Serializable
data class NamePage(val id: String, val path: String, val title: String = "", val aliases: List<String> = emptyList(), val kind: String? = null)

@Serializable
data class NamesResponse(val pages: List<NamePage> = emptyList())

@Serializable
data class SearchHit(
    val id: String, val path: String, val title: String = "", val tags: List<String> = emptyList(), val snippet: String = "", val stale: String = "",
    /** one-line summary, the other name that matched, map of contents, trust (vault_editor.search `_annotate`). */
    val summary: String = "", val alias: String = "", val moc: Boolean = false, val untrusted: Boolean = false,
) {
    /** Second line: summary (entity links as names), else snippet (vault/editor.js `hitLine`). */
    val line get() = listOf(
        if (alias.isNotEmpty()) "also called $alias" else "",
        WikiTree.plainLinks(summary).ifEmpty { snippet },
    ).filter { it.isNotEmpty() }.joinToString(" · ")
}

@Serializable
data class Backlink(val id: String, val path: String, val title: String? = null, val kind: String? = null, val snippet: String = "")

@Serializable
data class TagCount(val tag: String, val count: Int = 0)

/** vault_history._row_view (l.500). */
@Serializable
data class VersionRow(
    val v: Long,
    val ts: String = "",
    val author: String? = null,
    val reason: String? = null,
    val op: String? = null,
    val path: String? = null,
    @SerialName("prev_path") val prevPath: String? = null,
    val hash: String? = null,
    val size: Long? = null,
    val current: Boolean = false,
    /** Only on GET /api/vault/version. */
    val text: String? = null,
)

@Serializable
data class HistoryResponse(val id: String, val path: String? = null, val deleted: Boolean = false, val hash: String? = null, val versions: List<VersionRow> = emptyList())

/** GET /api/vault/embed (vault_extras.embed l.172): kind page|image|video|audio|pdf|file|missing_file|unresolved|cycle|depth (pdf: page, height). */
@Serializable
data class Embed(
    val kind: String = "unresolved",
    val target: String? = null,
    val path: String? = null,
    val url: String? = null,
    val title: String? = null,
    val body: String? = null,
    val truncated: Boolean = false,
)

@Serializable
data class GraphNode(
    val id: String,
    val title: String = "",
    val path: String = "",
    val kind: String = "page",
    val folder: String = "",
    val tags: List<String> = emptyList(),
    val archived: Boolean = false,
    val degree: Int = 0,
    /** Frontmatter `type` (note, memory, ...). */
    val type: String = "",
    /** Timelapse time: frontmatter `created`, else file time (ISO). */
    val created: String? = null,
)

/** [ambiguous] = a shared name (dashed); [linked] = an entity linked to a memory / note (dotted). */
@Serializable
data class GraphEdge(val s: String, val t: String, val ambiguous: Boolean = false, val linked: Boolean = false)

/** GET /api/vault/graph (src/vault/extras.py:42 `graph`). */
@Serializable
data class Graph(
    val nodes: List<GraphNode> = emptyList(),
    val edges: List<GraphEdge> = emptyList(),
    val truncated: Boolean = false,
    val total: Int = 0,
    val internal: List<String> = emptyList(),
)

/** POST /api/trust/check-page (src/trust/routes/trust.py:246; trust_review.check_page). */
@Serializable
data class CheckMark(@SerialName("mark_id") val markId: String? = null, @SerialName("next_review") val nextReview: String = "", val checked: String = "")

/** `emptied_folder` of a page delete: the folder the page left empty, or null. */
internal fun emptiedFolder(body: String): String? = attempt {
    (kotlinx.serialization.json.Json.parseToJsonElement(body) as? JsonObject)?.get("emptied_folder")
        ?.let { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content }
}.getOrNull()?.takeIf { it.isNotBlank() }

/** Endpoint calls for the wiki. Every function cites its server route. */
class NotesApi(private val api: OutisApi) {
    /** The underlying client, for the shared image loader (core/ui/AuthImages.kt). */
    val http: OutisApi get() = api

    /** `DELETE /api/vault/page?id=`: the page goes to the vault's trash; returns the folder it left empty. */
    suspend fun deletePage(id: String): String? = api.delete("/api/vault/page?id=${enc(id)}").parsed { emptiedFolder(it) }

    /** `POST /api/trash/pages/{id}/restore`: the Undo of a delete (src/data/routes/trash.py:66; static/js/data/trash.js:60). */
    suspend fun restorePage(id: String) { api.postJson("/api/trash/pages/${enc(id)}/restore") }

    /** `POST /api/vault/file/usage {paths}`: pages embedding / linking each wiki file (src/vault/trash.py
     * `files_usage`; web vault/fileTrash.js). */
    suspend fun fileUsage(paths: List<String>): Map<String, List<FileUser>> =
        api.postJson("/api/vault/file/usage", buildJsonObject { put("paths", JsonArray(paths.map { JsonPrimitive(it) })) }).decode<FileUsage>().usage

    /** `POST /api/vault/file/delete {paths}`: wiki files (any non-page file) to the Trash, source `wiki_images`
     * (src/vault/trash.py `delete_files`). */
    suspend fun deleteFiles(paths: List<String>): FileTrashOut =
        api.postJson("/api/vault/file/delete", buildJsonObject { put("paths", JsonArray(paths.map { JsonPrimitive(it) })) }).decode()

    /** `POST /api/trash/wiki_images/{token}/restore`: a trashed wiki file back where it was. */
    suspend fun restoreFile(token: String) { api.postJson("/api/trash/wiki_images/${enc(token)}/restore") }

    /** `POST /api/vault/move` for a wiki file (vault_editor.move_file): {path, title, relink: pages, job}; the
     * extension stays. */
    suspend fun moveFile(path: String, folder: String?, title: String?): FileMoved =
        api.postJson("/api/vault/move", buildJsonObject {
            put("path", path)
            put("folder", folder?.let { JsonPrimitive(it) } ?: JsonNull)
            put("title", title?.let { JsonPrimitive(it) } ?: JsonNull)
        }).decode()

    // ── wiki ────────────────────────────────────────────────────────

    private val treeSync = TreeSync { since ->
        api.get("/api/vault/tree", mapOf("since" to since)).jsonElement() as? JsonObject ?: JsonObject(emptyMap())
    }

    /**
     * `GET /api/vault/tree[?since=]` -> {version, items, folder_rules} or a delta (src/vault/routes/vault.py get_tree);
     * one held tree per api, parsed off Main (~3.5 MB at 10k pages).
     */
    suspend fun tree(): TreeResponse = withContext(Dispatchers.Default) { treeSync.load() }

    /** `GET /api/vault/page?path=|id=` (src/vault/routes/vault.py:133). */
    suspend fun page(path: String? = null, id: String? = null): VaultPage =
        api.get("/api/vault/page", mapOf("path" to path, "id" to id)).decode()

    /** `GET /api/vault/names` -> {pages, entities, docs} (src/vault/routes/vault.py:161; vault_editor.names). */
    suspend fun names(): List<NamePage> = api.get("/api/vault/names").decode<NamesResponse>().pages

    /** `GET /api/vault/tags` -> {items: [{tag, count}]} (src/vault/routes/vault.py:169). */
    suspend fun tags(): List<TagCount> = api.get("/api/vault/tags").parsed { itemsOf(it) }

    /** `GET /api/vault/search?q=&tag=&limit=` (src/vault/routes/vault.py:173; vault_editor.search). */
    suspend fun search(q: String, tag: String = "", limit: Int = 50): List<SearchHit> =
        api.get("/api/vault/search", mapOf("q" to q, "tag" to tag.ifBlank { null }, "limit" to limit)).parsed { itemsOf(it) }

    /** `GET /api/vault/backlinks?id=` (src/vault/routes/vault.py:155; vault_editor.backlinks). */
    suspend fun backlinks(id: String): List<Backlink> = api.get("/api/vault/backlinks", mapOf("id" to id)).parsed { itemsOf(it) }

    /**
     * `PUT /api/vault/page` body PageSave {path, body, hash, set, remove, force_over}
     * (src/vault/routes/vault.py:15, 177; vault_editor.save_page). `hash` = the version loaded;
     * a changed file answers 409 {detail, disk} (thrown as ApiException 409, see [ConflictLogic]).
     */
    suspend fun savePage(path: String, body: String, hash: String, set: Map<String, JsonElement>, remove: List<String>, forceOver: String? = null): VaultPage {
        val req = buildJsonObject {
            put("path", path)
            put("body", body)
            put("hash", hash)
            put("set", JsonObject(set))
            put("remove", JsonArray(remove.map { JsonPrimitive(it) }))
            if (forceOver != null) put("force_over", forceOver)
        }
        return api.putJson("/api/vault/page", req).decode()
    }

    /** `POST /api/vault/page` {folder, title, body, set} (src/vault/routes/vault.py:188). */
    suspend fun createPage(folder: String, title: String, body: String = ""): VaultPage =
        api.postJson("/api/vault/page", buildJsonObject { put("folder", folder); put("title", title); put("body", body); put("set", JsonObject(emptyMap())) }).decode()

    /** `POST /api/vault/page` with properties: a new page from a template (body and frontmatter filled in). */
    suspend fun createPageWith(folder: String, title: String, body: String, set: Map<String, JsonElement>): VaultPage =
        api.postJson("/api/vault/page", buildJsonObject { put("folder", folder); put("title", title); put("body", body); put("set", JsonObject(set)) }).decode()

    /**
     * `POST /api/vault/daily` {day}: opens `Daily/<day>.md`, creating it from `Templates/Daily.md` when missing
     * (src/vault/routes/vault.py:315; src/vault/extras.py:274 `daily`). [day] is the phone's local date, as the web
     * sends the browser's (static/js/vault/libraryWiki.js:405-418).
     */
    suspend fun daily(day: String): VaultPage = api.postJson("/api/vault/daily", buildJsonObject { put("day", day) }).decode()

    /** `POST /api/vault/page/copy` {path, body, set}: "Open both" saves ours as a conflict copy (src/vault/routes/vault.py:196). */
    suspend fun saveCopy(path: String, body: String, set: Map<String, JsonElement>): VaultPage =
        api.postJson("/api/vault/page/copy", buildJsonObject { put("path", path); put("body", body); put("set", JsonObject(set)) }).decode()

    /** `POST /api/vault/manual/copy` {path}: an editable copy of a read-only manual page (src/vault/routes/vault.py:206). */
    suspend fun manualCopy(path: String): VaultPage =
        api.postJson("/api/vault/manual/copy", buildJsonObject { put("path", path) }).decode()

    /** `POST /api/vault/move` {path, folder?, title?} -> page view + `relink` {pages, links, missed} (src/vault/routes/vault.py:228; vault_editor.move_page). */
    suspend fun move(path: String, folder: String?, title: String?): VaultPage =
        api.postJson("/api/vault/move", buildJsonObject {
            put("path", path)
            put("folder", folder?.let { JsonPrimitive(it) } ?: JsonNull)
            put("title", title?.let { JsonPrimitive(it) } ?: JsonNull)
        }).decode()

    /** `GET /api/vault/embed?raw=&source=` (src/vault/routes/vault.py:279; vault_extras.embed). */
    suspend fun embed(raw: String, source: String): Embed = api.get("/api/vault/embed", mapOf("raw" to raw, "source" to source)).decode()

    /** `GET /api/vault/graph` (src/vault/routes/vault.py:275; vault_extras.graph): the lint fallback reads its unresolved nodes. */
    suspend fun graph(): Graph = api.get("/api/vault/graph").decode()

    /** `GET /api/vault/history?id=` (src/vault/routes/vault.py:306; vault_history.history). */
    suspend fun history(id: String): HistoryResponse = api.get("/api/vault/history", mapOf("id" to id)).decode()

    /** `GET /api/vault/version?id=&v=` -> row + `text` (src/vault/routes/vault.py:310). */
    suspend fun version(id: String, v: Long): VersionRow = api.get("/api/vault/version", mapOf("id" to id, "v" to v)).decode()

    /** `POST /api/vault/restore` {id, v, hash} (src/vault/routes/vault.py:321; vault_history.restore); 409 when the page changed. */
    suspend fun restore(id: String, v: Long, hash: String?) {
        api.postJson("/api/vault/restore", buildJsonObject { put("id", id); put("v", v); if (hash != null) put("hash", hash) })
    }

    /** `POST /api/trust/check-page` {id, fp}: the property card's "Mark reviewed" (src/trust/routes/trust.py:246; vault/editor.js:982). */
    suspend fun checkPage(id: String, hash: String): CheckMark =
        api.postJson("/api/trust/check-page", buildJsonObject { put("id", id); put("fp", hash) }).decode()

    /** `POST /api/trust/undo` {mark_ids} (src/trust/routes/trust.py, vault/editor.js:991). */
    suspend fun undoMark(markId: String) {
        api.postJson("/api/trust/undo", buildJsonObject { put("mark_ids", JsonArray(listOf(JsonPrimitive(markId)))) })
    }

    /**
     * Lint: `GET /api/vault/lint?folder=` (src/vault/routes/vault.py `get_lint`, the
     * src/vault/maintenance.py `lint` dict). An older server without the route (404 / 405) gets
     * the report built from the graph's unresolved links ([Lint.fromGraph]).
     */
    suspend fun lint(): LintReport {
        val server = try {
            api.get("/api/vault/lint").parsed { Lint.parseServer(it) }
        } catch (e: dev.outis.app.core.network.ApiException) {
            if (e.status != 404 && e.status != 405) throw e
            null
        } catch (_: kotlinx.serialization.SerializationException) {
            null
        } catch (_: ClassCastException) {
            null
        }
        return server ?: Lint.fromGraph(graph(), names())
    }

    /** Bytes of an app-relative file (`/api/vault/file?path=`, upload / drawing URLs) with the device auth. */
    suspend fun bytes(relUrl: String): ByteArray {
        val path = relUrl.substringBefore('?')
        val query = relUrl.substringAfter('?', "")
        val params = if (query.isEmpty()) emptyMap() else query.split('&').associate {
            java.net.URLDecoder.decode(it.substringBefore('='), "UTF-8") to java.net.URLDecoder.decode(it.substringAfter('=', ""), "UTF-8")
        }
        return api.get(path, params).bodyAsBytes()
    }

    suspend fun baseUrl(): String? = api.baseUrlNow()

    private inline fun <reified T> itemsOf(text: String): List<T> {
        val o = OutisJson.parseToJsonElement(text) as? JsonObject ?: return emptyList()
        return OutisJson.decodeFromJsonElement(o["items"] ?: JsonArray(emptyList()))
    }

    companion object {
        fun enc(s: String): String = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
    }
}
