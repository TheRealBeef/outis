package dev.outis.app.feature.share

import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.feature.widgets.QuickAdd
import dev.outis.app.feature.widgets.uploadIds
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** A file read from its content URI. */
class ShareBytes(val name: String, val mime: String, val bytes: ByteArray)

/** Server calls of the share sheet. */
class ShareApi(private val api: OutisApi) {

    /** `POST /api/upload` multipart `files` (+ `session_id`) → upload ids (src/documents/routes/uploads.py:355-450). */
    suspend fun upload(files: List<ShareBytes>, sessionId: String?): List<String> {
        if (files.isEmpty()) return emptyList()
        val resp = api.postMultipart(
            "/api/upload",
            fields = buildMap { if (sessionId != null) put("session_id", sessionId) },
            files = files.map { OutisApi.FilePart("files", it.name, it.mime, it.bytes) },
        )
        return resp.parsed { uploadIds(it) }
    }

    /**
     * `POST /api/share` (src/notify/routes/share.py `receive_share_api`; device token, used when
     * `/api/version` features has `share_api`). The multipart form of the PWA's `POST /share`:
     * `title`, `text`, `url` (strings) and `files` (parts); the JSON twin is
     * `{title?, text?, url?, files?: [{name, content_type, data (base64)}]}`. 200 `{ok: true, id}`;
     * 400 / 413 `{ok: false, error, detail}` (empty, unreadable, too large: `SHARE_MAX_*`), which
     * [OutisApi] raises as an [dev.outis.app.core.network.ApiException]. Never a redirect.
     */
    suspend fun createShare(c: SharedContent, files: List<ShareBytes>): String {
        val resp = api.postMultipart(
            "/api/share",
            fields = buildMap {
                c.subject?.takeIf(String::isNotBlank)?.let { put("title", it) }
                c.text?.takeIf(String::isNotBlank)?.let { put("text", it) }
                c.url?.takeIf(String::isNotBlank)?.let { put("url", it) }
            },
            files = files.map { OutisApi.FilePart("files", it.name, it.mime, it.bytes) },
        )
        return resp.parsed { parseShareId(it) }
    }

    /**
     * `POST /api/share/{id}/notebook` -> `{page: {id, path, title}}` (src/notify/routes/share.py
     * `save_share`; src/notify/share_inbox.save_to_notebook writes a vault page). Returns what the Wiki
     * tab opens: the page path, else its id.
     */
    suspend fun shareToWiki(shareId: String): String? =
        api.postJson("/api/share/${java.net.URLEncoder.encode(shareId, "UTF-8")}/notebook").parsed { notebookTarget(it) }

    companion object {
        /** `{ok: true, id}` -> id; anything else is an error with the server's words. */
        fun parseShareId(body: String): String {
            val o = OutisJson.parseToJsonElement(body) as? JsonObject
            val ok = (o?.get("ok") as? JsonPrimitive)?.contentOrNull == "true"
            val id = (o?.get("id") as? JsonPrimitive)?.contentOrNull
            if (ok && !id.isNullOrBlank()) return id
            throw IllegalStateException((o?.get("error") as? JsonPrimitive)?.contentOrNull ?: "The server did not return a share id")
        }

        fun notebookTarget(body: String): String? {
            val page = (OutisJson.parseToJsonElement(body) as? JsonObject)?.get("page") as? JsonObject ?: return null
            return (page["path"] as? JsonPrimitive)?.contentOrNull?.takeIf(String::isNotBlank)
                ?: (page["id"] as? JsonPrimitive)?.contentOrNull
        }
    }

    /** `POST /api/vault/page` in the wiki's Inbox -> page path. */
    suspend fun createPage(title: String, content: String): String? {
        val o = api.postJson("/api/vault/page", buildJsonObject {
            put("folder", QuickAdd.WIKI_FOLDER)
            put("title", title)
            put("body", content)
        }).jsonElement() as? JsonObject
        return (o?.get("path") as? JsonPrimitive)?.contentOrNull
    }

    /** `POST /api/todos/items {title, content}` → `{ok, id}` (src/tasks/routes/tasks.py:371-382). */
    suspend fun createTask(title: String, content: String): String? {
        val o = api.postJson("/api/todos/items", buildJsonObject {
            put("title", title)
            if (content.isNotBlank()) put("content", content)
        }).jsonElement() as? JsonObject
        return (o?.get("id") as? JsonPrimitive)?.contentOrNull
    }

    /**
     * Into the Library (the web's Library Import, documents/library.js:1800-1860):
     * each file through its import route (src/documents/routes/documents.py:353 pdf, 457 docx, 567 doc/odt/rtf, 613 pptx/epub/html),
     * a text-like file as a document of its text, and shared text as one Markdown document
     * (`POST /api/document`, src/documents/routes/documents.py:214). Returns the last document id.
     */
    suspend fun toLibrary(content: SharedContent, files: List<ShareBytes>): String? {
        val lib = dev.outis.app.feature.library.LibraryApi(api)
        var last: String? = null
        for (f in files) {
            val route = dev.outis.app.feature.library.DocKinds.importRoute(f.name)
            last = if (route != null) {
                val fields = if (route.endsWith("import-docx") || route.endsWith("import-office")) mapOf("mode" to "rich") else emptyMap()
                api.postMultipart(route, fields, listOf(OutisApi.FilePart("file", f.name, f.mime, f.bytes))).parsed { lib.parseDoc(it) }.id
            } else {
                val text = f.bytes.toString(Charsets.UTF_8)
                if (text.contains('\u0000')) throw IllegalStateException("${f.name}: that file type can't be imported into the Library")
                lib.create(f.name.substringBeforeLast('.'), dev.outis.app.feature.library.DocKinds.textLanguage(f.name), text, imported = true).id
            }
        }
        val body = content.bodyText()
        if (files.isEmpty() && body.isNotBlank()) last = lib.create(content.title(), "markdown", body, imported = true).id
        return last
    }

    /**
     * `POST /api/workspace/files/upload` multipart `files folder` into [folder] of the default workspace root
     * (src/workspace/routes.py `files_upload`; "" = the root). Admin only server side.
     */
    suspend fun toWorkspace(files: List<ShareBytes>, folder: String) {
        api.postMultipart(
            "/api/workspace/files/upload",
            fields = mapOf("folder" to folder),
            files = files.map { OutisApi.FilePart("files", it.name, it.mime, it.bytes) },
        )
    }
}
