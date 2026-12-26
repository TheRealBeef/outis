package dev.outis.app.feature.library

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.s
import dev.outis.app.core.network.o
import dev.outis.app.core.network.json
import dev.outis.app.core.network.decodeText
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** List row of `GET /api/documents/library` (src/documents/routes/documents.py:831). */
@Serializable
data class DocItem(
    val id: String,
    val title: String = "Untitled",
    /** "pdf" when it carries a PDF marker, else the document language or "text". */
    val language: String? = null,
    val preview: String? = null,
    val snippet: String? = null,
    @SerialName("version_count") val versionCount: Int = 1,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
    @SerialName("folder_id") val folderId: String? = null,
    @SerialName("session_id") val sessionId: String? = null,
    @SerialName("session_name") val sessionName: String? = null,
    val area: String? = null,
    @SerialName("research_kind") val researchKind: String? = null,
    val tags: List<String> = emptyList(),
)

/** [languages] = documents per language over the whole library (src/documents/routes/documents.py:1029), for the stats line and chips. */
@Serializable
data class DocPage(
    val documents: List<DocItem> = emptyList(),
    val total: Int = 0,
    val truncated: Boolean = false,
    val languages: Map<String, Int> = emptyMap(),
)

/** `POST /api/document/{id}/to-wiki` answer (src/documents/routes/documents.py:680, src/documents/wiki.py `send`). */
@Serializable
data class ToWikiResult(
    val page: WikiPageRef? = null,
    val updated: Boolean = false,
    val notes: List<String> = emptyList(),
    val job: kotlinx.serialization.json.JsonElement? = null,
)

@Serializable
data class WikiPageRef(val path: String = "", val id: String? = null)

/** Reference shelf: a wiki page linking a document, with the pages it links (src/vault/doc_links.py
 * `linked_from`). */
@Serializable
data class WikiLinker(val id: String = "", val path: String = "", val title: String = "", val pages: List<Int> = emptyList()) {
    val label: String get() = title.ifBlank { path.substringAfterLast('/').removeSuffix(".md") } + if (pages.isEmpty()) "" else " · p." + pages.joinToString(", ")
}

/** `GET /api/document/{id}/wiki-links` -> {items, card, pages} (src/documents/routes/reference.py). */
@Serializable
data class WikiLinks(val items: List<WikiLinker> = emptyList(), val card: WikiLinker? = null, val pages: Int = 0) {
    /** Linking pages other than the card. */
    val others: List<WikiLinker> get() = items.filter { it.path != card?.path }
    val empty: Boolean get() = items.isEmpty() && card == null
    /** Delete warning text, or null when nothing links. */
    fun deleteWarning(): String? = items.takeIf { it.isNotEmpty() }?.let { l ->
        "${l.size} wiki page${if (l.size != 1) "s" else ""} link${if (l.size == 1) "s" else ""} this document: " +
            l.take(8).joinToString(", ") { it.path } + (if (l.size > 8) " +${l.size - 8} more" else "") + ". Their links will open nothing."
    }
}

/** Library sort options (documents/library.js:2122-2125; server src/documents/routes/documents.py:953-960). */
enum class DocSort(val key: String, val label: String) {
    Recent("recent", "Recent"), Oldest("oldest", "Oldest"), Edits("edits", "Most edits"), Alpha("alpha", "A\u2013Z");
}

/** DocFull, `_doc_to_dict` (src/documents/routes/helpers.py:60). */
@Serializable
data class Doc(
    val id: String,
    @SerialName("session_id") val sessionId: String? = null,
    val title: String = "Untitled",
    val language: String? = null,
    @SerialName("current_content") val content: String = "",
    @SerialName("version_count") val versionCount: Int = 1,
    val revision: String? = null,
    @SerialName("is_active") val isActive: Boolean = true,
    val archived: Boolean = false,
    @SerialName("folder_id") val folderId: String? = null,
    val area: String? = null,
    val tags: List<String> = emptyList(),
    @SerialName("read_only") val readOnly: Boolean = false,
    @SerialName("research_kind") val researchKind: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
)

/** Folder (src/documents/routes/folders.py:30). Flat list; the client builds the tree. */
@Serializable
data class DocFolder(
    val id: String,
    @SerialName("parent_id") val parentId: String? = null,
    val name: String = "",
    val area: String? = null,
    @SerialName("sort_order") val sortOrder: Int = 0,
    val pinned: Boolean = false,
    @SerialName("doc_count") val docCount: Int = 0,
)

@Serializable
data class FoldersResp(val folders: List<DocFolder> = emptyList())

/** Version list row (src/documents/routes/documents.py:1779). */
@Serializable
data class DocVersion(
    val id: Long? = null,
    @SerialName("version_number") val number: Int,
    val summary: String? = null,
    val source: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    val size: Int? = null,
    val content: String? = null,
)

/** Comment (src/documents/comments.py:142); a thread root carries [replies]. */
@Serializable
data class DocComment(
    val id: String,
    @SerialName("parent_id") val parentId: String? = null,
    val author: String? = null,
    @SerialName("author_kind") val authorKind: String? = null,
    val body: String = "",
    val quote: String? = null,
    val status: String = "open",
    @SerialName("created_at") val createdAt: String? = null,
    val orphaned: Boolean = false,
    val replies: List<DocComment> = emptyList(),
)

@Serializable
data class CommentsResp(val threads: List<DocComment> = emptyList(), val open: Int = 0)

/** Share link (src/documents/comments.py:343); [path] only on create (the token is shown once). */
@Serializable
data class ShareLink(
    val id: String,
    val mode: String = "view",
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("expires_at") val expiresAt: String? = null,
    val revoked: Boolean = false,
    val expired: Boolean = false,
    @SerialName("last_used_at") val lastUsedAt: String? = null,
    val path: String? = null,
)

@Serializable
data class LinksResp(val links: List<ShareLink> = emptyList())

/** Template row of `GET /api/documents/templates` (src/documents/routes/documents.py:1156, src/documents/extras.py `list_templates`). */
@Serializable
data class DocTemplate(
    val id: String,
    val title: String = "Template",
    val language: String? = null,
    val preview: String? = null,
    val builtin: Boolean = false,
)

@Serializable
data class TemplatesResp(val templates: List<DocTemplate> = emptyList())

/** `bulk_report` of `POST /api/bulk-tidy/{area}/{op}` (src/data/routes/bulk_tidy.py:70, src/data/bulk_tidy.py). */
@Serializable
data class BulkReport(
    val area: String? = null,
    val op: String? = null,
    val changed: List<String> = emptyList(),
    val skipped: List<String> = emptyList(),
    @SerialName("run_id") val runId: String? = null,
)

@Serializable
data class BulkResp(val report: BulkReport = BulkReport(), val text: String = "")

@Serializable
data class BulkUndone(val undone: Int = 0, val conflicts: Int = 0)

@Serializable
data class BulkUndoResp(val undo: BulkUndone = BulkUndone())

/** An edit-conflict 409: `{detail:{code:"edit_conflict", message, current}}` (src/documents/routes/documents.py:1557). */
class EditConflict(val current: Doc?) : Exception("Changed elsewhere")

/** Library documents API (src/documents/routes/). Document ids are strings. */
class LibraryApi(private val api: OutisApi) {
    private fun seg(s: String) = s.encodeURLPathPart()

    /**
     * `GET /api/documents/library` (src/documents/routes/documents.py:831); [folderId] an id or `unfiled`; [language] a key of
     * [DocPage.languages]. A search with the default sort asks for relevance, as the web does.
     */
    suspend fun list(
        search: String?,
        folderId: String?,
        offset: Int,
        limit: Int = 50,
        sort: DocSort = DocSort.Recent,
        language: String? = null,
    ): DocPage =
        api.get("/api/documents/library", mapOf(
            "search" to search?.takeIf { it.isNotBlank() },
            "folder_id" to folderId,
            "language" to language?.takeIf { it.isNotBlank() },
            "sort" to if (!search.isNullOrBlank() && sort == DocSort.Recent) "relevance" else sort.key,
            "offset" to offset,
            "limit" to limit,
        )).decode(DocPage.serializer())

    /** `PATCH /api/document/{id}` `{tags}` (src/documents/routes/documents.py:1703; documents/library.js:945 `_editDocTags`). */
    suspend fun setTags(id: String, tags: List<String>): Doc =
        api.patchJson("/api/document/${seg(id)}", buildJsonObject {
            put("tags", JsonArray(tags.map(::JsonPrimitive)))
        }).decode(Doc.serializer())

    /** `POST /api/document/{id}/to-wiki?mode=update` (src/documents/routes/documents.py:680; documents/docToWiki.js:45). */
    suspend fun toWiki(id: String): ToWikiResult =
        api.send(io.ktor.http.HttpMethod.Post, "/api/document/${seg(id)}/to-wiki", params = mapOf("mode" to "update")).decode(ToWikiResult.serializer())

    /** `GET /api/document/{id}/wiki-page` -> `{page: {id, path} | null}`: the page a Send to wiki made (src/documents/routes/documents.py:703; documents/docToWiki.js `wikiPageFor`). */
    suspend fun wikiPage(id: String): WikiPageRef? {
        val o = api.get("/api/document/${seg(id)}/wiki-page").parsed { parseObj(it) } ?: return null
        val page = o["page"] as? JsonObject ?: return null
        return decodeText(WikiPageRef.serializer(), page.toString()).takeIf { it.path.isNotBlank() }
    }

    /** Wiki pages linking the document (reference shelf). */
    suspend fun wikiLinks(id: String): WikiLinks = api.get("/api/document/${seg(id)}/wiki-links").decode(WikiLinks.serializer())

    /** `POST /api/vault/undo {job}`: undo a Send to wiki (src/vault/routes/vault.py:348; documents/docToWiki.js:63). */
    suspend fun undoWikiJob(job: kotlinx.serialization.json.JsonElement): Boolean {
        return !DocKinds.truthy(api.postJson("/api/vault/undo", buildJsonObject { put("job", job) }).json()["conflicts"])
    }

    /** `GET /api/document/{id}` (src/documents/routes/documents.py:1358). */
    suspend fun get(id: String): Doc = api.get("/api/document/${seg(id)}").decode(Doc.serializer())

    /**
     * `PUT /api/document/{id}` `{content, base_revision}` (src/documents/routes/documents.py:1557, body src/documents/routes/helpers.py:42).
     * Throws [EditConflict] on `edit_conflict`; resend with `current.revision` to keep this version.
     */
    suspend fun save(id: String, content: String, baseRevision: String?, summary: String? = null): Doc {
        val body = buildJsonObject {
            put("content", content)
            if (baseRevision != null) put("base_revision", baseRevision)
            if (summary != null) put("summary", summary)
        }
        return try {
            api.putJson("/api/document/${seg(id)}", body).decode(Doc.serializer())
        } catch (e: ApiException) {
            if (e.status == 409 && !e.message.orEmpty().contains("read-only")) {
                throw EditConflict(attempt { get(id) }.getOrNull())
            }
            throw e
        }
    }

    /** `PATCH /api/document/{id}` `{title}` (src/documents/routes/documents.py:1686). */
    suspend fun rename(id: String, title: String): Doc =
        api.patchJson("/api/document/${seg(id)}", buildJsonObject { put("title", title) }).decode(Doc.serializer())

    /** `POST /api/document` `{title, language, content, imported}` (src/documents/routes/documents.py:214). */
    suspend fun create(title: String, language: String?, content: String, imported: Boolean): Doc =
        api.postJson("/api/document", buildJsonObject {
            put("title", title)
            if (language != null) put("language", language) else put("language", JsonNull)
            put("content", content)
            put("imported", imported)
        }).decode(Doc.serializer())

    /** `DELETE /api/document/{id}` -> Trash (src/documents/routes/documents.py:1732). */
    suspend fun trash(id: String) { api.delete("/api/document/${seg(id)}") }

    /** `POST /api/document/{id}/untrash` (src/documents/routes/documents.py:1113). */
    suspend fun untrash(id: String): Doc = api.postJson("/api/document/${seg(id)}/untrash").decode(Doc.serializer())


    // ── folders (src/documents/routes/folders.py) ───────────────────

    /** `GET /api/document/folders?area=library` (src/documents/routes/folders.py:95). */
    suspend fun folders(): List<DocFolder> = api.get("/api/document/folders", mapOf("area" to "library")).decode(FoldersResp.serializer()).folders

    /** `POST /api/document/folders {name, area, parent_id}` (src/documents/routes/folders.py:116). */
    suspend fun createFolder(name: String, parentId: String?): DocFolder =
        api.postJson("/api/document/folders", buildJsonObject {
            put("name", name); put("area", "library"); if (parentId != null) put("parent_id", parentId)
        }).decode(DocFolder.serializer())

    /** `PATCH /api/document/folders/{id} {name}` (src/documents/routes/folders.py:143). */
    suspend fun renameFolder(id: String, name: String): DocFolder =
        api.patchJson("/api/document/folders/${seg(id)}", buildJsonObject { put("name", name) }).decode(DocFolder.serializer())

    /** `DELETE /api/document/folders/{id}`: its documents go to Trash (src/documents/routes/folders.py:187). */
    suspend fun deleteFolder(id: String) { api.delete("/api/document/folders/${seg(id)}") }

    /** `POST /api/document/folders/move {doc_ids, folder_id}`; null = unfiled (src/documents/routes/folders.py:211). */
    suspend fun moveDocs(ids: List<String>, folderId: String?) {
        api.postJson("/api/document/folders/move", buildJsonObject {
            put("doc_ids", JsonArray(ids.map(::JsonPrimitive)))
            if (folderId == null) put("folder_id", JsonNull) else put("folder_id", folderId)
        })
    }

    // ── versions ────────────────────────────────────────────────────

    /** `GET /api/document/{id}/versions` newest first, bare array (src/documents/routes/documents.py:1779). */
    suspend fun versions(id: String): List<DocVersion> =
        api.get("/api/document/${seg(id)}/versions").decode(ListSerializer(DocVersion.serializer()))

    /** `GET /api/document/{id}/version/{n}` (src/documents/routes/documents.py:1816). */
    suspend fun version(id: String, n: Int): DocVersion = api.get("/api/document/${seg(id)}/version/$n").decode(DocVersion.serializer())

    /** `POST /api/document/{id}/restore/{n}` (src/documents/routes/documents.py:1871). */
    suspend fun restore(id: String, n: Int): Doc = api.postJson("/api/document/${seg(id)}/restore/$n").decode(Doc.serializer())

    // ── comments (src/documents/routes/comments.py) ─────────────────

    /** `GET /api/document/{id}/comments` (src/documents/routes/comments.py:77). */
    suspend fun comments(id: String): CommentsResp = api.get("/api/document/${seg(id)}/comments").decode(CommentsResp.serializer())

    /** `POST /api/document/{id}/comments {body, parent_id?}`; a reply reopens the thread (src/documents/routes/comments.py:84). */
    suspend fun comment(id: String, body: String, parentId: String?): DocComment =
        api.postJson("/api/document/${seg(id)}/comments", buildJsonObject {
            put("body", body); if (parentId != null) put("parent_id", parentId)
        }).decode(DocComment.serializer())

    /** `PATCH /api/document/{id}/comments/{cid} {status}` open | resolved (src/documents/routes/comments.py:92). */
    suspend fun setStatus(id: String, commentId: String, status: String) {
        api.patchJson("/api/document/${seg(id)}/comments/${seg(commentId)}", buildJsonObject { put("status", status) })
    }

    // ── share links ─────────────────────────────────────────────────

    /** `GET /api/document/{id}/share-links` (src/documents/routes/comments.py:108). */
    suspend fun links(id: String): List<ShareLink> = api.get("/api/document/${seg(id)}/share-links").decode(LinksResp.serializer()).links

    /** `POST /api/document/{id}/share-links {mode, expires_days}` -> link + `path` once (src/documents/routes/comments.py:115). */
    suspend fun createLink(id: String, mode: String, expiresDays: Int?): ShareLink =
        api.postJson("/api/document/${seg(id)}/share-links", buildJsonObject {
            put("mode", mode); if (expiresDays != null) put("expires_days", expiresDays)
        }).decode(ShareLink.serializer())

    /** `DELETE /api/document/{id}/share-links/{lid}` (src/documents/routes/comments.py:124). */
    suspend fun revokeLink(id: String, linkId: String) { api.delete("/api/document/${seg(id)}/share-links/${seg(linkId)}") }

    /** `PATCH /api/document/{id} {session_id}`: link to a chat, "" = unlink (src/documents/routes/documents.py:1686; documents/index.js:15034). */
    suspend fun setSession(id: String, sessionId: String): Doc =
        api.patchJson("/api/document/${seg(id)}", buildJsonObject { put("session_id", sessionId) }).decode(Doc.serializer())

    /** `PATCH /api/document/{id} {language}` (src/documents/routes/documents.py:1686): Convert to Rich Text. */
    suspend fun setLanguage(id: String, language: String): Doc =
        api.patchJson("/api/document/${seg(id)}", buildJsonObject { put("language", language) }).decode(Doc.serializer())

    /** `POST /api/document {session_id, title, language, content, copy_of}`: Copy to chat (documents/library.js:1460). */
    suspend fun copyToChat(src: Doc, sessionId: String, title: String): Doc =
        api.postJson("/api/document", buildJsonObject {
            put("session_id", sessionId); put("title", title)
            put("language", src.language ?: "markdown"); put("content", src.content); put("copy_of", src.id)
        }).decode(Doc.serializer())

    /** `GET /api/documents/resolve?titles=` -> title -> {id, title} or null (src/documents/routes/documents.py:1045). */
    suspend fun resolve(titles: List<String>): Map<String, String?> {
        if (titles.isEmpty()) return emptyMap()
        val q = titles.joinToString("&") { "titles=" + java.net.URLEncoder.encode(it, "UTF-8") }
        val o = api.get("/api/documents/resolve?$q").parsed { parseObj(it) }?.get("items") as? JsonObject ?: return emptyMap()
        return o.mapValues { (_, v) -> ((v as? JsonObject)?.get("id") as? JsonPrimitive)?.content }
    }

    /** `PATCH /api/document/{id}/version/{n} {name}`: a named checkpoint (src/documents/routes/documents.py:1839). */
    suspend fun nameVersion(id: String, n: Int, name: String): DocVersion =
        api.patchJson("/api/document/${seg(id)}/version/$n", buildJsonObject { put("name", name) }).decode(DocVersion.serializer())

    /** `DELETE /api/document/{id}/comments/{cid}` (src/documents/routes/comments.py:99). */
    suspend fun deleteComment(id: String, commentId: String) { api.delete("/api/document/${seg(id)}/comments/${seg(commentId)}") }

    /** `POST /api/document/{id}/comments {body, quote, offset}`: a comment anchored to selected text (src/documents/routes/comments.py:84). */
    suspend fun commentOn(id: String, body: String, quote: String, offset: Int?): DocComment =
        api.postJson("/api/document/${seg(id)}/comments", buildJsonObject {
            put("body", body); put("quote", quote); if (offset != null) put("offset", offset)
        }).decode(DocComment.serializer())

    // ── templates (src/documents/routes/documents.py:1156-1227) ─────

    suspend fun templates(): List<DocTemplate> = api.get("/api/documents/templates").decode(TemplatesResp.serializer()).templates

    /** `POST /api/documents/templates {doc_id, title}`. */
    suspend fun saveTemplate(docId: String, title: String) {
        api.postJson("/api/documents/templates", buildJsonObject { put("doc_id", docId); put("title", title) })
    }

    suspend fun deleteTemplate(templateId: String) { api.delete("/api/documents/templates/${seg(templateId)}") }

    /** `POST /api/documents/from-template {template_id, title?}` -> DocFull. */
    suspend fun fromTemplate(templateId: String, title: String?): Doc =
        api.postJson("/api/documents/from-template", buildJsonObject {
            put("template_id", templateId); if (!title.isNullOrBlank()) put("title", title)
        }).decode(Doc.serializer())

    // ── tidy / bulk (documents/library.js:3374-3460; data/bulkTidy.js:336) ───


    /** `POST /api/bulk-tidy/documents/bulk_move {document_ids | search, from_folder; folder, dry_run}` (src/data/routes/bulk_tidy.py:70). */
    suspend fun bulkMove(ids: List<String>, search: String?, fromFolder: String?, folder: String, dryRun: Boolean): BulkResp =
        api.postJson("/api/bulk-tidy/documents/bulk_move", buildJsonObject {
            if (ids.isNotEmpty()) put("document_ids", JsonArray(ids.map(::JsonPrimitive)))
            else { if (!search.isNullOrBlank()) put("search", search); if (!fromFolder.isNullOrBlank()) put("from_folder", fromFolder) }
            put("folder", folder); put("dry_run", dryRun)
        }).decode(BulkResp.serializer())

    /** `POST /api/bulk-tidy/undo {run_id}` (src/data/routes/bulk_tidy.py:52). */
    suspend fun bulkUndo(runId: String): BulkUndone =
        api.postJson("/api/bulk-tidy/undo", buildJsonObject { put("run_id", runId) }).decode(BulkUndoResp.serializer()).undo

    // ── New / Changed (seen list `documents`, core/seen.py) ─────────

    /** Opened documents: `POST /api/seen/documents {ids}` -> count marked. */
    suspend fun markSeen(ids: List<String>): Int = dev.outis.app.core.network.SeenApi(api).mark(KnowledgeSeen.DOCUMENTS, ids)

    // ── import ──────────────────────────────────────────────────────

    /** Parses a DocFull answer from an import route. */
    fun parseDoc(text: String): Doc = decodeText(Doc.serializer(), text)

    fun parseObj(text: String): JsonObject? = OutisJson.parseToJsonElement(text) as? JsonObject
}

/** How a document is shown and whether it edits natively. */
object DocKinds {
    /** JS truthiness of a JSON value: a non-empty list / object, a non-zero number, true, a non-empty string. */
    fun truthy(e: kotlinx.serialization.json.JsonElement?): Boolean = when (e) {
        null, JsonNull -> false
        is JsonArray -> e.isNotEmpty()
        is JsonObject -> true
        is JsonPrimitive -> if (e.isString) e.content.isNotEmpty() else e.content !in setOf("0", "0.0", "false")
    }

    private val PDF_MARKER = Regex("""<!--\s*pdf(?:_form)?_source\s+upload_id="([^"]+)"""")

    /** The original PDF's upload id (src/documents/pdf_form_doc.py:171), or null. */
    fun pdfUploadId(content: String): String? = PDF_MARKER.find(content)?.groupValues?.get(1)

    fun isHtml(language: String?): Boolean = language?.lowercase() in setOf("richtext", "html")

    fun isMarkdown(language: String?): Boolean = language.isNullOrBlank() || language.lowercase() in setOf("markdown", "md", "text")

    /** Native editing: markdown / plain text, not a PDF / DOCX wrapper, not read-only. */
    fun editsNatively(d: Doc): Boolean =
        !d.readOnly && isMarkdown(d.language) && pdfUploadId(d.content) == null && !d.content.contains("<!-- docx_source")

    /** Which import route a file goes to (src/documents/routes/documents.py:353, 457, 567, 613); null = text import. */
    fun importRoute(name: String): String? = when (name.substringAfterLast('.', "").lowercase()) {
        "pdf" -> "/api/documents/import-pdf"
        "docx" -> "/api/documents/import-docx"
        "doc", "odt", "rtf" -> "/api/documents/import-office"
        "pptx", "epub", "html", "htm" -> "/api/documents/import-convert"
        else -> null
    }

    /** Language for a text import, by extension (mirrors documents/library.js, simplified). */
    fun textLanguage(name: String): String? = when (val ext = name.substringAfterLast('.', "").lowercase()) {
        "md", "markdown" -> "markdown"
        "txt", "" -> "text"
        "csv" -> "csv"
        "py" -> "python"
        "js", "mjs" -> "javascript"
        "ts" -> "typescript"
        "json", "yaml", "yml", "toml", "ini", "css", "xml", "svg", "sh" -> if (ext == "yml") "yaml" else ext
        else -> null
    }

    /** Extensions for an "original format" export (documents/library.js:1264 extMap). */
    private val EXPORT_EXT = mapOf(
        "javascript" to ".js", "python" to ".py", "html" to ".html", "svg" to ".svg", "css" to ".css", "markdown" to ".md",
        "richtext" to ".html", "csv" to ".csv", "json" to ".json", "yaml" to ".yml", "bash" to ".sh", "sql" to ".sql",
        "rust" to ".rs", "go" to ".go", "java" to ".java", "c" to ".c", "cpp" to ".cpp", "typescript" to ".ts", "ruby" to ".rb",
        "php" to ".php", "xml" to ".xml", "toml" to ".toml", "ini" to ".ini",
    )

    /** File name of an "original format" export (documents/library.js:199-211 `_documentExport`, without the email case). */
    fun exportName(title: String, language: String?, content: String): String {
        val lang = language.orEmpty().lowercase()
        val ext = when {
            lang == "richtext" || lang == "rich-text" -> ".html"
            pdfUploadId(content) != null -> ".md"
            else -> EXPORT_EXT[lang] ?: ".txt"
        }
        val base = title.trim().ifBlank { "document" }.replace('/', '_')
        return if (base.lowercase().endsWith(ext)) base else base + ext
    }

    /** Web route that opens one document in the rich editor (static/js/documents/index.js:12443). */
    fun webPath(id: String) = "/#document-$id"

}
