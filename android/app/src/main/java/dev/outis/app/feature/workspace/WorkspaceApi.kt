package dev.outis.app.feature.workspace

import dev.outis.app.core.network.s
import dev.outis.app.core.network.o
import dev.outis.app.core.network.json
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.HttpTimeouts
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpMethod
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** RootView (src/workspace/files.py resolve_root / src/workspace/routes.py:179). */
@Serializable
data class WsRoot(
    val kind: String? = null,
    val path: String? = null,
    @SerialName("session_id") val sessionId: String? = null,
    @SerialName("project_id") val projectId: String? = null,
    val display: String? = null,
    @SerialName("is_default") val isDefault: Boolean = false,
    /** An archived project's files: browse only. */
    @SerialName("read_only") val readOnly: Boolean = false,
)

/** Entry: kind folder | image | pdf | office | text | other; `outside` = untrusted upload. */
@Serializable
data class WsEntry(
    val name: String,
    val path: String,
    val kind: String = "other",
    val size: Long? = null,
    val modified: String? = null,
    @SerialName("workspace_path") val workspacePath: String? = null,
    val outside: Boolean = false,
    /** Not writable for Outis (a read-only badge). */
    @SerialName("read_only") val readOnly: Boolean = false,
    /** A dot file, listed only with `hidden=true` (admin); the routes refuse to open it. */
    val hidden: Boolean = false,
) {
    val isFolder: Boolean get() = kind == "folder"

    /** Images (not SVG) and PDFs get a grid thumbnail (`GET /thumb`). */
    val hasThumb: Boolean get() = (kind == "image" && !name.endsWith(".svg", true)) || kind == "pdf"
}

@Serializable
data class WsListing(
    val root: WsRoot? = null,
    val path: String = "",
    val entries: List<WsEntry> = emptyList(),
    val truncated: Boolean = false,
    /** The server lets this viewer list hidden files (admin). */
    @SerialName("hidden_allowed") val hiddenAllowed: Boolean = false,
)

/** One item of the in-window Trash (`GET /trash`): deleted from this root. */
@Serializable
data class WsTrashItem(
    val id: String,
    val name: String = "",
    val path: String = "",
    val kind: String = "other",
    val size: Long? = null,
    @SerialName("deleted_at") val deletedAt: String? = null,
    @SerialName("workspace_path") val workspacePath: String? = null,
) {
    val isFolder: Boolean get() = kind == "folder"
}

@Serializable
data class WsTrash(val items: List<WsTrashItem> = emptyList(), val truncated: Boolean = false)

/** One item of the Space view (src/workspace/space.py); a folder's [size] and [files] are of all below it. */
@Serializable
data class WsSpaceNode(
    val name: String = "",
    val path: String = "",
    val kind: String = "other",
    val size: Long = 0,
    val files: Int = 0,
    val children: List<WsSpaceNode> = emptyList(),
    /** Items past the list's length, summed. */
    val smaller: WsSpaceRest? = null,
    /** Hidden, linked and private files: counted, never named. */
    val unlisted: WsSpaceRest? = null,
    val unreadable: Boolean = false,
    val partial: Boolean = false,
    val rebuild: WsSpaceRebuild? = null,
    /** A dot folder; not opened here, and only [removable] ones (a tool can make them again) go to the Trash. */
    val hidden: Boolean = false,
    val removable: Boolean = false,
) {
    val isFolder: Boolean get() = kind == "folder"
}

@Serializable
data class WsSpaceRest(val count: Int = 0, val files: Int = 0, val size: Long = 0)

/** A tool can make the folder again; [unsure] = only looks like build output. */
@Serializable
data class WsSpaceRebuild(val why: String = "", val unsure: Boolean = false)

@Serializable
data class WsDisk(val free: Long = 0, val total: Long = 0)

@Serializable
data class WsTrashSpace(
    val items: Int = 0,
    val size: Long = 0,
    @SerialName("same_disk") val sameDisk: Boolean = true,
    /** Moving there copies the files: slow for a big folder. */
    val copies: Boolean = false,
    @SerialName("keep_days") val keepDays: Int = 0,
)

@Serializable
data class WsLeftOut(val links: Int = 0, val denied: Int = 0, val unreadable: Int = 0)

@Serializable
data class WsSpace(
    val path: String = "",
    val size: Long = 0,
    val files: Int = 0,
    /** The walk ran out of time: every size is "at least". */
    val partial: Boolean = false,
    val disk: WsDisk? = null,
    val trash: WsTrashSpace = WsTrashSpace(),
    @SerialName("left_out") val leftOut: WsLeftOut = WsLeftOut(),
    val tree: WsSpaceNode = WsSpaceNode(),
)

@Serializable
data class WsRestored(val path: String? = null)

@Serializable
data class WsRestoreFail(val id: String = "", val error: String = "")

@Serializable
data class WsRestore(val restored: List<WsRestored> = emptyList(), val failed: List<WsRestoreFail> = emptyList())

/** `PUT /text` answer: the new version is the next save's base. */
@Serializable
data class WsSaved(val path: String = "", val version: String? = null, val modified: String? = null)

@Serializable
data class WsTree(val folders: List<String> = emptyList(), val truncated: Boolean = false)

@Serializable
data class WsPreview(
    val path: String = "",
    val name: String = "",
    val kind: String = "other",
    val size: Long? = null,
    @SerialName("workspace_path") val workspacePath: String? = null,
    val text: String? = null,
    val truncated: Boolean = false,
    val markdown: Boolean = false,
    /** mtime in ns: the base a text save sends (409 when the file changed since). */
    val version: String? = null,
    val outside: Boolean = false,
)

/** Composer chip `{kind:"workspace_files", label, paths, text}` (src/workspace/files.py:1829). */
@Serializable
data class WsChip(val kind: String? = null, val label: String? = null, val paths: List<String> = emptyList(), val text: String = "")

@Serializable
data class WsAsk(val chip: WsChip? = null, @SerialName("session_id") val sessionId: String? = null)

@Serializable
data class WsLibraryDoc(val id: String? = null, val title: String? = null, val path: String? = null)

@Serializable
data class WsLibrarySkip(val path: String? = null, val reason: String? = null)

@Serializable
data class WsToLibrary(val documents: List<WsLibraryDoc> = emptyList(), val skipped: List<WsLibrarySkip> = emptyList())

/** The web's toast after Add to Library (workspace/files.js:609): "N added to the Library, K skipped". */
fun WsToLibrary.message(): String {
    val n = documents.size
    val k = skipped.size
    if (n == 0) return skipped.firstOrNull()?.reason ?: "Nothing added"
    return "$n added to the Library" + if (k > 0) ", $k skipped" else ""
}

/** One Clean up candidate (src/workspace/files.py `cleanup_preview`): `action` trash | archive. */
@Serializable
data class WsCleanItem(val path: String = "", val action: String = "archive", val reason: String = "")

@Serializable
data class WsCleanup(val items: List<WsCleanItem> = emptyList(), val days: Int = 0)

/** `POST /upload` answer: the files, what was skipped, the folder they went to, and the composer chip. */
@Serializable
data class WsUploaded(
    val files: List<JsonElement> = emptyList(),
    val skipped: List<JsonElement> = emptyList(),
    val folder: String = "",
    val chip: WsChip? = null,
) {
    /** workspace/files.js:837 `_uploadedText`. */
    fun message(): String {
        val n = files.size
        return "$n file${if (n == 1) "" else "s"} uploaded to ${folder.ifBlank { "the workspace" }}" + if (skipped.isNotEmpty()) ", ${skipped.size} skipped" else ""
    }
}

/** `POST /file-into-library` answer: documents imported, skipped ones, and the Organise run's error if it did not start. */
@Serializable
data class WsFiled(val documents: List<WsLibraryDoc> = emptyList(), val skipped: List<WsLibrarySkip> = emptyList(), val error: String? = null)

/** workspace/files.js:176 `addChip`: a workspace chip's paths as one `workspace` ref (ids joined by newlines, capped). */
fun WsChip.refId(max: Int = 4000): String {
    val keep = mutableListOf<String>()
    var len = 0
    for (p in paths) {
        if (len + p.length + 1 > max) break
        keep += p; len += p.length + 1
    }
    val more = paths.size - keep.size
    return keep.joinToString("\n") + if (more > 0) "\n+$more more" else ""
}

/** Opaque undo steps from a mutation; sent back as-is to `/undo`. */
data class WsChange(val undo: JsonArray, val raw: JsonObject)

/**
 * `/api/workspace/files/...` (src/workspace/routes.py). The root is the default workspace
 * (admin only; others get 403), or a project chat's folder when [sessionId] is set.
 */
class WorkspaceApi(private val api: OutisApi, private val sessionId: String? = null) {
    private fun q(vararg p: Pair<String, Any?>): Map<String, Any?> = mapOf("session_id" to sessionId, *p)

    private fun body(build: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit): JsonObject = buildJsonObject {
        if (sessionId != null) put("session_id", sessionId)
        build()
    }

    private fun strings(list: List<String>) = JsonArray(list.map(::JsonPrimitive))

    private suspend fun change(resp: io.ktor.client.statement.HttpResponse): WsChange {
        val obj = resp.jsonElement() as? JsonObject ?: JsonObject(emptyMap())
        return WsChange(obj["undo"] as? JsonArray ?: JsonArray(emptyList()), obj)
    }

    /** `GET /list?path=[&hidden=true]` (src/workspace/routes.py `files_list`); hidden only counts for the admin. */
    suspend fun list(path: String, hidden: Boolean = false): WsListing =
        api.get("/api/workspace/files/list", q("path" to path, "hidden" to if (hidden) "true" else null)).decode(WsListing.serializer())

    /**
     * `GET /find?q=&under=&kind=&days=` (src/workspace/files.py `find`): path contains [q]; [under] = only inside
     * that folder ("" = everywhere); [kind] folder | image | pdf | text | office | other; [days] = modified within.
     */
    suspend fun find(q: String, under: String = "", kind: String = "", days: Int? = null): WsListing =
        api.get("/api/workspace/files/find", q("q" to q, "under" to under.ifEmpty { null }, "kind" to kind.ifEmpty { null }, "days" to days))
            .decode(WsListing.serializer())

    /** `GET /thumb?path=&size=` grid thumbnail (images, a PDF's first page); for [dev.outis.app.core.ui.AuthImage]. */
    val thumbPath = "/api/workspace/files/thumb"
    fun thumbParams(path: String, size: Int = 256): Map<String, String> = buildMap {
        put("path", path)
        put("size", size.toString())
        if (sessionId != null) put("session_id", sessionId)
    }

    /** `PUT /text {path, content, base_mtime}`: save a text file; 409 ([dev.outis.app.core.network.ApiException]) when it changed since [baseMtime]. */
    suspend fun writeText(path: String, content: String, baseMtime: String?): WsSaved =
        api.putJson("/api/workspace/files/text", body {
            put("path", path)
            put("content", content)
            if (baseMtime != null) put("base_mtime", baseMtime)
        }).decode(WsSaved.serializer())

    /** `GET /trash`: what was deleted from this root (src/workspace/files.py `trash_items`). */
    suspend fun trash(): WsTrash =
        api.get("/api/workspace/files/trash", q()).decode(WsTrash.serializer())

    /** `GET /space?path=[&fresh=true]`: sizes below [path], biggest first; [fresh] measures again. */
    suspend fun space(path: String, fresh: Boolean = false): WsSpace =
        api.get("/api/workspace/files/space", q("path" to path, "fresh" to if (fresh) "true" else null)).decode(WsSpace.serializer())

    /** `POST /trash/restore {ids}`: put them back where they were. */
    suspend fun restoreTrash(ids: List<String>): WsRestore =
        api.postJson("/api/workspace/files/trash/restore", body { put("ids", strings(ids)) }).decode(WsRestore.serializer())

    /** `POST /trash/purge {ids}`: delete forever. */
    suspend fun purgeTrash(ids: List<String>) {
        api.postJson("/api/workspace/files/trash/purge", body { put("ids", strings(ids)) })
    }

    /** `GET /tree` -> all folder paths (src/workspace/routes.py:189); used by the move picker. */
    suspend fun tree(): WsTree =
        api.get("/api/workspace/files/tree", q()).decode(WsTree.serializer())

    /** `GET /preview?path=` -> text (<= 2 MB) for text files (src/workspace/routes.py:195). */
    suspend fun preview(path: String): WsPreview =
        api.get("/api/workspace/files/preview", q("path" to path)).decode(WsPreview.serializer())

    /** `GET /file?path=[&download=true]` raw bytes (src/workspace/routes.py:202). */
    fun fileParams(path: String, download: Boolean = false): Map<String, Any?> =
        q("path" to path, "download" to if (download) "true" else null)

    val filePath = "/api/workspace/files/file"

    /** `GET /zip?path=` (src/workspace/routes.py:226). */
    val zipPath = "/api/workspace/files/zip"
    fun zipParams(path: String): Map<String, Any?> = q("path" to path)

    /**
     * Upload form fields for `POST /upload` (src/workspace/routes.py:237-241): `files` + parallel `paths`, `folder`;
     * `outside` marks the files from outside sources (untrusted); `.zip` files unpack by default (`unzip=True`).
     */
    fun uploadFields(folder: String, outside: Boolean = false, chatFolder: Boolean = false, chatId: String? = null): Map<String, String> = buildMap {
        if (folder.isNotEmpty() || !chatFolder) put("folder", folder)
        if (sessionId != null) put("session_id", sessionId)
        if (outside) put("outside", "true")
        if (chatFolder) put("chat_folder", "true")
        if (chatId != null) put("chat_id", chatId)
    }

    /** `POST /folder {path}` (src/workspace/routes.py:273). */
    suspend fun mkdir(path: String): WsChange = change(api.postJson("/api/workspace/files/folder", body { put("path", path) }))

    /** `POST /rename {path, name}` (src/workspace/routes.py:280). */
    suspend fun rename(path: String, name: String): WsChange =
        change(api.postJson("/api/workspace/files/rename", body { put("path", path); put("name", name) }))

    /** `POST /move {paths, to}` (src/workspace/routes.py:287). */
    suspend fun move(paths: List<String>, to: String): WsChange =
        change(api.postJson("/api/workspace/files/move", body { put("paths", strings(paths)); put("to", to) }))

    /** `POST /delete {paths}` -> Trash, with undo steps (src/workspace/routes.py:294). */
    suspend fun delete(paths: List<String>): WsChange =
        change(api.send(HttpMethod.Post, "/api/workspace/files/delete", body { put("paths", strings(paths)) }, timeoutMs = HttpTimeouts.LONG_CALL_MS))

    /** `POST /undo {undo}` (src/workspace/routes.py:305). */
    suspend fun undo(steps: JsonArray): JsonElement =
        api.postJson("/api/workspace/files/undo", body { put("undo", steps) }).jsonElement()

    /** `POST /to-library {paths}` (src/workspace/routes.py:336); needs `can_use_documents`. */
    suspend fun toLibrary(paths: List<String>): Pair<WsToLibrary, WsChange> {
        val resp = api.postJson("/api/workspace/files/to-library", body { put("paths", strings(paths)) })
        val obj = resp.json()
        return OutisJson.decodeFromJsonElement(WsToLibrary.serializer(), obj) to WsChange(obj["undo"] as? JsonArray ?: JsonArray(emptyList()), obj)
    }

    /**
     * `POST /ask-agent {paths, chat_id?}` -> composer chip (src/workspace/routes.py:360; web: workspace/files.js:623 `_ask`).
     * [chatId]: the chat the chip goes to; 409 when that chat works in another folder.
     */
    suspend fun askAgent(paths: List<String>, chatId: String? = null): WsAsk =
        api.postJson("/api/workspace/files/ask-agent", body {
            put("paths", strings(paths))
            if (chatId != null) put("chat_id", chatId)
        }).decode(WsAsk.serializer())

    /** `POST /file-into-library {paths}`: import, then an Organise run on those documents (src/workspace/routes.py:346, workspace/files.js:612). */
    suspend fun fileIntoLibrary(paths: List<String>): Pair<WsFiled, WsChange> {
        val obj = api.postJson("/api/workspace/files/file-into-library", body { put("paths", strings(paths)) }).json()
        return OutisJson.decodeFromJsonElement(WsFiled.serializer(), obj) to WsChange(obj["undo"] as? JsonArray ?: JsonArray(emptyList()), obj)
    }

    /** `GET /cleanup?days=` -> what Clean up would move (src/workspace/routes.py:313, workspace/files.js:741). */
    suspend fun cleanupPreview(days: Int?): WsCleanup =
        api.get("/api/workspace/files/cleanup", q("days" to days)).decode(WsCleanup.serializer())

    /** `POST /cleanup {paths, days}`: only the kept items (src/workspace/routes.py:320). */
    suspend fun cleanupRun(paths: List<String>, days: Int?): Pair<Int, WsChange> {
        val ch = change(api.postJson("/api/workspace/files/cleanup", body { put("paths", strings(paths)); if (days != null) put("days", days) }))
        return ((ch.raw["done"] as? JsonArray)?.size ?: 0) to ch
    }
}
