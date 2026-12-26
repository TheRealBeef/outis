package dev.outis.app.feature.notes

import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.HttpTimeouts
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsBytes
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put


/** `POST /api/vault/folder/delete` -> {source: "folders", id, pages, ...} (src/vault/routes/vault.py:251; src/vault/trash.delete_folder). */
@Serializable
data class FolderTrashed(val id: String = "", val pages: Int? = null)

/** `POST /api/vault/folder/move` -> {from, to, pages, relinked} (src/vault/routes/vault.py:270; src/vault/structure.py:341). */
@Serializable
data class FolderMoved(val from: String = "", val to: String = "", val pages: Int = 0, val relinked: List<String> = emptyList())

/** One candidate of an ambiguous `[[name]]` (src/vault/ambiguity.py:93 `describe`). */
@Serializable
data class LinkMatch(val id: String = "", val path: String = "", val kind: String = "page", val title: String = "")

/** A link in the page view with its `matches` (vault_editor._resolve_link l.50). */
@Serializable
data class PageLinkFull(
    val target: String,
    val heading: String? = null,
    val kind: String? = null,
    val id: String? = null,
    val path: String? = null,
    val matches: List<LinkMatch> = emptyList(),
)

/** `POST /api/vault/qualify` -> {job, link, changed, skipped} (src/vault/routes/vault.py:227; src/vault/ambiguity.py:363). */
@Serializable
data class QualifyResult(val job: String = "", val link: String = "", val changed: List<String> = emptyList(), val skipped: List<String> = emptyList())

/** `POST /api/vault/import` -> {folder, pages, skipped, okf?, run?, note?} (src/vault/routes/vault.py:360). */
@Serializable
data class ImportResult(
    val folder: String = "",
    val pages: List<JsonElement> = emptyList(),
    val skipped: List<JsonElement> = emptyList(),
    val okf: JsonObject? = null,
    val run: JsonObject? = null,
    val note: String? = null,
    val job: String? = null,
) {
    val runId: String? get() = (run?.get("run_id") as? JsonPrimitive)?.contentOrNull
    val automationName: String get() = (run?.get("automation_name") as? JsonPrimitive)?.contentOrNull ?: "Organise: Tidy"

    /** The web's toast (static/js/vault/libraryWiki.js:104-112). */
    fun message(): String {
        val n = pages.size
        var msg = "Imported $n page${if (n == 1) "" else "s"} into $folder"
        if (skipped.isNotEmpty()) msg += " (${skipped.size} skipped)"
        if (okf != null) msg += ". OKF bundle: ${(okf["links"] as? JsonPrimitive)?.contentOrNull ?: "0"} links converted to [[links]]; pages are untrusted until you mark them"
        msg += if (run != null) ". A Tidy of that folder has started; each change is undoable." else if (!note.isNullOrBlank()) ". $note" else "."
        return msg
    }
}

/** A zip from `POST /api/vault/export` (src/vault/routes/vault.py:393): the bytes, name and the headers' counts. */
class ExportZip(val name: String, val bytes: ByteArray, val files: Int?, val report: String?)

/** `GET /api/gallery/library` items (src/gallery/routes/gallery.py:690), only what the picker needs. */
@Serializable
data class GalleryPick(
    val id: String,
    val url: String? = null,
    val filename: String? = null,
    val prompt: String? = null,
    @SerialName("vault_path") val vaultPath: String? = null,
) {
    val isVideo get() = Regex("""\.(mp4|webm|mov|m4v|mkv)$""", RegexOption.IGNORE_CASE).containsMatchIn(filename ?: vaultPath ?: "")
}

@Serializable
private data class GalleryPicks(val items: List<GalleryPick> = emptyList())

/** `POST /api/vault/gallery/insert` -> {path, embed, page?} (src/vault/routes/vault.py:463). */
@Serializable
data class GalleryInserted(val path: String = "", val embed: String = "", val page: JsonObject? = null)

/** `POST /api/block-edit` -> {ok, reply, replacement, error} (src/vault/routes/block_edit.py:60; src/vault/block_edit.py:96). */
@Serializable
data class BlockProposal(val ok: Boolean = false, val reply: String? = null, val replacement: String? = null, val error: String? = null)

/** `/api/vault/names` with entities and docs (vault_editor.names l.232). */
@Serializable
data class NamesFull(
    val pages: List<NamePage> = emptyList(),
    val entities: List<NameEntity> = emptyList(),
    val docs: List<NameDoc> = emptyList(),
)

@Serializable
data class NameEntity(val id: String, val name: String = "", val aliases: List<String> = emptyList())

@Serializable
data class NameDoc(val id: String, val title: String = "")

private fun obj(text: String): JsonObject = dev.outis.app.core.network.parseJson(text) as? JsonObject ?: JsonObject(emptyMap())
private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull

// ── wiki folders, rescan, links ─────────────────────────────────

/** `POST /api/vault/rescan` (src/vault/routes/vault.py:112): reads changes made outside Outis. */
suspend fun NotesApi.rescan() { http.postJson("/api/vault/rescan") }

/** `POST /api/vault/folder` {path} (src/vault/routes/vault.py:259; vault_editor.make_folder). */
suspend fun NotesApi.makeFolder(path: String): String =
    http.postJson("/api/vault/folder", buildJsonObject { put("path", path) }).parsed { obj(it) }.str("path") ?: path

/** `POST /api/vault/folder/delete` {path}: the folder goes to the vault's trash whole (src/vault/routes/vault.py:251). */
suspend fun NotesApi.deleteFolder(path: String): FolderTrashed =
    http.postJson("/api/vault/folder/delete", buildJsonObject { put("path", path) }).decode(FolderTrashed.serializer())

/** `POST /api/trash/folders/{id}/restore`: the Undo of a folder delete (src/data/routes/trash.py:66; vault/editor.js:2075 `undoToast`). */
suspend fun NotesApi.restoreFolder(id: String) { http.postJson("/api/trash/folders/${NotesApi.enc(id)}/restore") }

/** `POST /api/vault/folder/move` {path, to}: rename or move a folder, links follow (src/vault/routes/vault.py:270). */
suspend fun NotesApi.moveFolder(path: String, to: String): FolderMoved =
    http.postJson("/api/vault/folder/move", buildJsonObject { put("path", path); put("to", to) }).decode(FolderMoved.serializer())

/** `POST /api/vault/qualify` {name, path}: point every `[[name]]` at one page (src/vault/routes/vault.py:227). */
suspend fun NotesApi.qualify(name: String, path: String): QualifyResult =
    http.postJson("/api/vault/qualify", buildJsonObject { put("name", name); put("path", path) }).decode(QualifyResult.serializer())

/** `POST /api/vault/undo` {job}: the Undo of a qualify (src/vault/routes/vault.py:348; vault/editor.js:1161). */
suspend fun NotesApi.undoJob(job: String) { http.postJson("/api/vault/undo", buildJsonObject { put("job", job) }) }

/** `GET /api/vault/page` links with their `matches` (the plain [VaultPage.links] drops them). */
suspend fun NotesApi.pageLinks(path: String): List<PageLinkFull> {
    val o = http.get("/api/vault/page", mapOf("path" to path)).parsed { obj(it) }
    return OutisJson.decodeFromJsonElement(kotlinx.serialization.builtins.ListSerializer(PageLinkFull.serializer()), o["links"] ?: JsonArray(emptyList()))
}

/** `GET /api/vault/headings?target=&source=` -> {items: [heading]} (src/vault/routes/vault.py:163). */
suspend fun NotesApi.headings(target: String, source: String): List<String> {
    val o = http.get("/api/vault/headings", mapOf("target" to target, "source" to source)).parsed { obj(it) }
    return (o["items"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()
}

/** `GET /api/vault/names` whole: pages, entities, docs (src/vault/routes/vault.py:159). */
suspend fun NotesApi.namesFull(): NamesFull = http.get("/api/vault/names").decode(NamesFull.serializer())

// ── import / export ─────────────────────────────────────────────

/** `POST /api/vault/import` multipart `files`, `tidy=true` (src/vault/routes/vault.py:360; vault/libraryWiki.js:97). */
suspend fun NotesApi.importFiles(files: List<OutisApi.FilePart>): ImportResult =
    http.postMultipart("/api/vault/import", fields = mapOf("tidy" to "true"), files = files).decode(ImportResult.serializer())

/** `POST /api/vault/export` {include, folder, tag, format} -> zip (src/vault/routes/vault.py:393; vault/wikiExport.js:106). */
suspend fun NotesApi.export(include: List<String>, folder: String?, tag: String?, format: String): ExportZip {
    val r = http.send(io.ktor.http.HttpMethod.Post, "/api/vault/export", buildJsonObject {
        put("include", JsonArray(include.map { JsonPrimitive(it) }))
        put("folder", folder?.let { JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
        put("tag", tag?.let { JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
        put("format", format)
    }, timeoutMs = HttpTimeouts.LONG_CALL_MS)
    val disp = r.headers["Content-Disposition"].orEmpty()
    val name = Regex("""filename="?([^";]+)"?""").find(disp)?.groupValues?.get(1) ?: "wiki-export.zip"
    return ExportZip(name, r.bodyAsBytes(), r.headers["X-Export-Files"]?.toIntOrNull(), r.headers["X-Export-Report"])
}

// ── gallery ─────────────────────────────────────────────────────

/** `GET /api/gallery/library?limit=60&offset=0&sort=recent&search=` (src/gallery/routes/gallery.py:690; vault/wikiGallery.js:155). */
suspend fun NotesApi.galleryPicks(search: String): List<GalleryPick> =
    http.get("/api/gallery/library", mapOf(
        "limit" to 60, "offset" to 0, "sort" to "recent", "search" to search.trim().ifEmpty { null },
    )).decode(GalleryPicks.serializer()).items

/** `POST /api/vault/gallery/insert` {image_id, page?}: the `![[...]]` text, appended to [page] when given (src/vault/routes/vault.py:463). */
suspend fun NotesApi.galleryInsert(imageId: String, page: String? = null): GalleryInserted =
    http.postJson("/api/vault/gallery/insert", buildJsonObject {
        put("image_id", imageId)
        if (page != null) put("page", page)
    }).decode(GalleryInserted.serializer())

// ── trust, skills ───────────────────────────────────────────────

/**
 * `POST /api/trust/mark` {items: [{store: "wiki", id, fp}]} -> {marked: [{mark_id}], failed} (src/trust/routes/trust.py:275;
 * static/js/trust/review.js:1388 `markTrustedInPlace`). Returns the mark id for the Undo.
 */
suspend fun NotesApi.markTrusted(id: String, fp: String): String? {
    val o = http.postJson("/api/trust/mark", buildJsonObject {
        put("items", JsonArray(listOf(buildJsonObject { put("store", "wiki"); put("id", id); put("fp", fp) })))
    }).parsed { obj(it) }
    return ((o["marked"] as? JsonArray)?.firstOrNull() as? JsonObject)?.str("mark_id")
}

/** `POST /api/skills/from-page` {path} -> {draft}: a skill draft from a page with steps (src/skills/routes.py:2281; skills/actions.js:166). */
suspend fun NotesApi.skillFromPage(path: String): JsonObject =
    (http.postJson("/api/skills/from-page", buildJsonObject { put("path", path) }).parsed { obj(it) }["draft"] as? JsonObject) ?: JsonObject(emptyMap())

// ── block edit ──────────────────────────────────────────────────

/** `POST /api/block-edit` {kind, source, current, instruction, context, title, history} (src/vault/routes/block_edit.py:60; vault/blockEdit.js:457). */
suspend fun NotesApi.blockEdit(kind: String, source: String, current: String, instruction: String, context: String, title: String, history: List<Pair<String, String>>): BlockProposal =
    http.send(io.ktor.http.HttpMethod.Post, "/api/block-edit", buildJsonObject {
        put("kind", kind); put("source", source); put("current", current); put("instruction", instruction)
        put("context", context); put("title", title)
        put("history", JsonArray(history.map { (role, content) -> buildJsonObject { put("role", role); put("content", content) } }))
    }, timeoutMs = HttpTimeouts.LONG_CALL_MS).decode(BlockProposal.serializer())

// ── restructure ─────────────────────────────────────────────────

/** `POST /api/projects/restructure` -> {project_id, action: started | opened | continued} (src/projects/routes.py). */
suspend fun NotesApi.restructure(): Pair<String, String> {
    val o = http.postJson("/api/projects/restructure", buildJsonObject { }).parsed { obj(it) }
    return (o.str("project_id") ?: error("No project")) to (o.str("action") ?: "")
}

/** `POST /api/automations/notebook-runs` {kind, params} -> {run_id, ...} (src/automations/routes/automations.py:1563; sandbox/notebookJobs.js:491). */
suspend fun NotesApi.notebookRun(kind: String, params: JsonObject): String? =
    http.postJson("/api/automations/notebook-runs", buildJsonObject { put("kind", kind); put("params", params) }).parsed { obj(it) }.str("run_id")
