package dev.outis.app.feature.gallery

import dev.outis.app.core.network.decodeText
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.ui.AuthImage
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.readRawBytes
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Image row, `_image_to_dict` (src/gallery/routes/helpers.py:68). Tags are comma-joined strings. */
@Serializable
data class GalleryImage(
    val id: String,
    val filename: String? = null,
    val prompt: String? = null,
    val caption: String? = null,
    val model: String? = null,
    @SerialName("source_label") val sourceLabel: String? = null,
    /** "wiki" for every vault file (src/gallery/routes/helpers.py:78); with [model] `make_visual:*` it is a saved visual. */
    val source: String? = null,
    @SerialName("vault_path") val vaultPath: String? = null,
    val url: String? = null,
    @SerialName("session_id") val sessionId: String? = null,
    @SerialName("session_name") val sessionName: String? = null,
    val gps: Gps? = null,
    val tags: String = "",
    @SerialName("ai_tags") val aiTags: String = "",
    @SerialName("album_id") val albumId: String? = null,
    /** How Outis made it (src/constants.py GALLERY_ORIGINS); null = a file put in the wiki by hand. */
    val origin: String? = null,
    /** Animated WebP / GIF / APNG, read from the file: the grid shows the first frame. */
    val animated: Boolean = false,
    val favorite: Boolean = false,
    @SerialName("taken_at") val takenAt: String? = null,
    val camera: String? = null,
    val width: Int? = null,
    val height: Int? = null,
    @SerialName("file_size") val fileSize: Long? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
) {
    /** Stable bytes URL that follows renames (src/vault/routes/vault.py:467). */
    val image: AuthImage get() = AuthImage("/api/vault/gallery/image/$id", version = updatedAt)
    val title: String get() = prompt?.takeIf { it.isNotBlank() } ?: filename ?: id
    /** An SVG visual (visual tools' `format: auto` picks SVG for all-vector scenes): Coil has no SVG decoder. */
    val isSvg: Boolean get() = GalleryLogic.isSvgName(vaultPath ?: filename ?: url)
    /** Grid still: an SVG's server poster (`thumb=1`, src/vault/gallery.py `_svg_poster`), else the file. */
    val still: AuthImage get() = if (isSvg) AuthImage(image.path, mapOf("thumb" to "1"), version = updatedAt) else image
    /** What plays: an SVG as the animated WebP the server renders once (`/api/visuals/{id}/export?fmt=webp`). */
    val playable: AuthImage get() = if (isSvg && animated) AuthImage("/api/visuals/$id/export", mapOf("fmt" to "webp"), version = updatedAt) else still
    /** gallery/index.js:439 `_isVideoUrl`: by the file's extension. */
    val isVideo: Boolean get() = GalleryLogic.isVideoName(vaultPath ?: filename ?: url)
    /** gallery/index.js:1662 `_isVisual`: a chart / card made by the visual maker. */
    val isVisual: Boolean get() = source == "wiki" && model.orEmpty().startsWith("make_visual:")
    /** The prompt section shows only for generated images (gallery/index.js:1900). */
    val showsPrompt: Boolean get() = !prompt.isNullOrBlank() && !model.isNullOrBlank() && model != "imported" && !model.startsWith("make_visual:")
}

@Serializable
data class Gps(val lat: Double? = null, val lng: Double? = null)

@Serializable
data class GalleryPage(
    val items: List<GalleryImage> = emptyList(),
    val total: Int = 0,
    val tags: List<String> = emptyList(),
    /** Sources for the "All sources" filter (src/gallery/routes/gallery.py:828 `models`). */
    val models: List<String> = emptyList(),
    /** Friendly name per source (`model_labels`). */
    @SerialName("model_labels") val modelLabels: Map<String, String> = emptyMap(),
    /** Wiki-linked images left out of All images (`wiki_hidden`). */
    @SerialName("wiki_hidden") val wikiHidden: Int = 0,
)

@Serializable
data class Album(
    val id: String,
    val name: String = "",
    val description: String? = null,
    val count: Int = 0,
    /** The cover's file URL (src/gallery/routes/gallery.py:860), a `/api/vault/file?path=` link. */
    @SerialName("cover_url") val coverUrl: String? = null,
    @SerialName("cover_id") val coverId: String? = null,
    /** Built-in album (`builtin:<key>`, src/gallery/albums.py): derived, read-only, no rename / delete / add. */
    val builtin: Boolean = false,
    /** User album order: date / name / manual. */
    val sort: String = "date",
)

/** The Albums view's All images card: one-offs (images no wiki page links). */
@Serializable
data class AllImages(val count: Int = 0, @SerialName("cover_url") val coverUrl: String? = null)

@Serializable
data class AlbumsResp(val albums: List<Album> = emptyList(), @SerialName("all_images") val allImages: AllImages? = null)

/** One kept or listed copy's page (src/gallery/trash.py `copies`). */
@Serializable
data class CopyPage(val path: String = "", val title: String = "")

/** An identical copy of a Gallery file: `this` = the image itself; `linked` = a wiki page uses it. */
@Serializable
data class ImageCopy(val id: String? = null, val path: String? = null, val `this`: Boolean = false,
                     val pages: List<CopyPage> = emptyList(), val linked: Boolean = false)

@Serializable
data class CopiesResp(val copies: List<ImageCopy> = emptyList(), @SerialName("wiki_entry") val wikiEntry: Boolean = false)

@Serializable
data class KeptCopy(val path: String = "", val pages: List<CopyPage> = emptyList())

@Serializable
data class DeletedImage(
    val status: String? = null, val id: String? = null, @SerialName("trash_token") val trashToken: String? = null,
    /** One per file moved (the image and its identical copies). */
    @SerialName("trash_tokens") val trashTokens: List<String> = emptyList(),
    val kept: List<KeptCopy> = emptyList(),
) {
    val tokens: List<String> get() = trashTokens.ifEmpty { listOfNotNull(trashToken) }
}

@Serializable
data class AiTagResp(val ok: Boolean = false, @SerialName("ai_tags") val aiTags: String? = null, val error: String? = null)

/** A Tag All run (`job` null = none); preview answers carry only `total` / `untagged`. */
@Serializable
data class TagAllRun(
    val job: String? = null, val state: String? = null, val total: Int = 0, val done: Int = 0, val failed: Int = 0,
    val untagged: Int = 0, val already: Boolean = false,
) {
    val running: Boolean get() = job != null && state == "running"
}

@Serializable
data class UploadResp(val ok: Boolean = false, val id: String? = null, val duplicate: Boolean = false, val message: String? = null, val filename: String? = null)

/** `GET /api/visuals/image-backend` (src/gallery/routes/visuals.py:102-143). */
@Serializable
data class ImageBackend(
    val available: Boolean = false,
    val enabled: Boolean = false,
    val model: String? = null,
    val sizes: List<String> = emptyList(),
    val qualities: List<String> = emptyList(),
    /** DALL-E 3 styles (vivid / natural) (src/gallery/routes/visuals.py:140). */
    val styles: List<String> = emptyList(),
    val seed: Boolean = false,
    @SerialName("free_size") val freeSize: Boolean = false,
)

@Serializable
data class GenerateResp(
    val ok: Boolean = false,
    @SerialName("image_id") val imageId: String? = null,
    val error: String? = null,
    @SerialName("settings_tab") val settingsTab: String? = null,
)

/** Gallery query; [album] an album id. */
data class GalleryQuery(
    val search: String = "",
    val tag: String? = null,
    val album: String? = null,
    val favorites: Boolean = false,
    /** Source filter (web `#gallery-model-filter`, gallery/index.js:223 `model`). */
    val model: String? = null,
    /** Order: recent / oldest / shuffle (web `#gallery-sort`, gallery/index.js:2576-2580). */
    val sort: String = "recent",
    /** Seed of a shuffle (gallery/index.js:2783), so paging keeps one order. */
    val seed: Int? = null,
    /** All images: also show wiki-linked images (web Wiki images chip). */
    val wiki: Boolean = false,
) {
    /** Any filter on beyond the defaults (web "Clear every gallery filter"). */
    val filtered: Boolean get() = search.isNotBlank() || tag != null || album != null || favorites || model != null || sort != "recent"
}

/** `/api/gallery/...` (src/gallery/routes/gallery.py). */
class GalleryApi(private val api: OutisApi) {
    /** The client, for the image loader and file downloads. */
    val raw: OutisApi get() = api
    private fun seg(s: String) = s.encodeURLPathPart()

    /** `GET /api/gallery/library` (src/gallery/routes/gallery.py:690); limit 1..100. */
    suspend fun list(q: GalleryQuery, offset: Int, limit: Int = 48): GalleryPage =
        api.get("/api/gallery/library", mapOf(
            "search" to q.search.takeIf { it.isNotBlank() },
            "tag" to q.tag,
            "album" to q.album,
            "favorites" to if (q.favorites) "true" else null,
            "model" to q.model,
            "sort" to q.sort,
            "seed" to if (q.sort == "shuffle") q.seed else null,
            "wiki" to if (q.wiki && q.album == null) "true" else null,
            "offset" to offset,
            "limit" to limit,
        )).decode(GalleryPage.serializer())

    /** `GET /api/gallery/{id}` (src/gallery/routes/gallery.py:946). */
    suspend fun get(id: String): GalleryImage = api.get("/api/gallery/${seg(id)}").decode(GalleryImage.serializer())

    /** `PATCH /api/gallery/{id}` `{tags?, album_id?}` ("" album = none) (src/gallery/routes/gallery.py:967). */
    suspend fun patch(id: String, tags: String? = null, albumId: String? = null): GalleryImage =
        api.patchJson("/api/gallery/${seg(id)}", buildJsonObject {
            if (tags != null) put("tags", tags)
            if (albumId != null) put("album_id", albumId)
        }).decode(GalleryImage.serializer())

    /** `POST /api/gallery/{id}/favorite` toggle (src/gallery/routes/gallery.py:2212). */
    suspend fun toggleFavorite(id: String) { api.postJson("/api/gallery/${seg(id)}/favorite") }

    /** `POST /api/gallery/{id}/rename {name}` (src/gallery/routes/gallery.py:503). */
    suspend fun rename(id: String, name: String) { api.postJson("/api/gallery/${seg(id)}/rename", buildJsonObject { put("name", name) }) }

    /** `POST /api/gallery/{id}/rotate {angle}` (src/gallery/routes/gallery.py:529). */
    suspend fun rotate(id: String, angle: Int) { api.postJson("/api/gallery/${seg(id)}/rotate", buildJsonObject { put("angle", angle) }) }

    /** `GET /api/gallery/{id}/copies`: the file and its identical copies with the pages using each. */
    suspend fun copies(id: String): CopiesResp = api.get("/api/gallery/${seg(id)}/copies").decode(CopiesResp.serializer())

    /** `DELETE /api/gallery/{id}?copies=all|this&wiki=` -> vault Trash, one token per file; a page-linked image only
     *  with [wiki] (from the Wiki album), else 409 (src/gallery/routes/gallery.py `delete_gallery_image`). */
    suspend fun delete(id: String, copies: String = "all", wiki: Boolean = false): DeletedImage =
        api.delete("/api/gallery/${seg(id)}?copies=$copies" + if (wiki) "&wiki=true" else "").decode(DeletedImage.serializer())

    /** Undo: `POST /api/trash/wiki_images/{token}/restore` (src/data/routes/trash.py:66; gallery/index.js:1714). */
    suspend fun undoDelete(token: String) { api.postJson("/api/trash/wiki_images/${seg(token)}/restore") }

    /** `POST /api/gallery/{id}/ai-tag`, synchronous vision call; errors come as 200 `{error}` (src/gallery/routes/gallery.py:2226). */
    suspend fun aiTag(id: String): AiTagResp = api.postJson("/api/gallery/${seg(id)}/ai-tag").decode(AiTagResp.serializer())

    /** Tag All on the server (a gallery_tag Running record): `POST /api/gallery/tag-all?album_id=&preview=1` counts,
     *  without preview starts; `GET` the last run; `DELETE` stops it (src/gallery/routes/gallery.py tag_all_*). */
    suspend fun tagAll(albumId: String?, preview: Boolean = false): TagAllRun =
        api.send(io.ktor.http.HttpMethod.Post, "/api/gallery/tag-all", params = mapOf("album_id" to albumId, "preview" to if (preview) 1 else null))
            .decode(TagAllRun.serializer())

    suspend fun tagAllState(): TagAllRun = api.get("/api/gallery/tag-all").decode(TagAllRun.serializer())

    suspend fun tagAllCancel(): TagAllRun = api.delete("/api/gallery/tag-all").decode(TagAllRun.serializer())

    /** `GET /api/gallery/albums` (src/gallery/routes/gallery.py:838). */
    suspend fun albums(): AlbumsResp = api.get("/api/gallery/albums").decode(AlbumsResp.serializer())

    /** `POST /api/gallery/albums {name}` (src/gallery/routes/gallery.py:876). */
    suspend fun createAlbum(name: String): String? =
        api.postJson("/api/gallery/albums", buildJsonObject { put("name", name) }).decode(CreatedAlbum.serializer()).id

    /** `POST /api/gallery/albums/{id}/order {image_ids}`: hand order; the album's sort becomes manual. */
    suspend fun orderAlbum(albumId: String, ids: List<String>) {
        api.postJson("/api/gallery/albums/${seg(albumId)}/order", buildJsonObject { put("image_ids", JsonArray(ids.map(::JsonPrimitive))) })
    }

    /** `POST /api/gallery/albums/{id}/add {image_ids}` (src/gallery/routes/gallery.py:2173). */
    suspend fun addToAlbum(albumId: String, ids: List<String>): Int =
        api.postJson("/api/gallery/albums/${seg(albumId)}/add", buildJsonObject { put("image_ids", JsonArray(ids.map(::JsonPrimitive))) })
            .decode(CountResp.serializer()).count

    /** `POST /api/gallery/albums/{id}/remove {image_ids}` (src/gallery/routes/gallery.py:2191). */
    suspend fun removeFromAlbum(albumId: String, ids: List<String>) {
        api.postJson("/api/gallery/albums/${seg(albumId)}/remove", buildJsonObject { put("image_ids", JsonArray(ids.map(::JsonPrimitive))) })
    }

    /** Upload route: multipart `file` + optional `album_id` (src/gallery/routes/gallery.py:385). Duplicates answer 200 `{ok:false, duplicate}`. */
    val uploadPath = "/api/gallery/upload"

    fun parseUpload(text: String): UploadResp = decodeText(UploadResp.serializer(), text)

    /** `GET /api/visuals/image-backend` (src/gallery/routes/visuals.py:102). */
    suspend fun backend(): ImageBackend = api.get("/api/visuals/image-backend").decode(ImageBackend.serializer())

    /**
     * `POST /api/gallery/generate {prompt, size, quality, style, seed}`; blocking, up to about a minute
     * (src/gallery/routes/visuals.py:324-372; the server drops options the model does not take).
     */
    suspend fun generate(prompt: String, size: String?, quality: String?, style: String? = null, seed: String? = null): GenerateResp =
        api.postJson("/api/gallery/generate", buildJsonObject {
            put("prompt", prompt)
            if (size != null) put("size", size)
            if (quality != null) put("quality", quality)
            if (!style.isNullOrBlank()) put("style", style)
            if (!seed.isNullOrBlank()) put("seed", seed)
        }).decode(GenerateResp.serializer())

    /** `PATCH /api/gallery/{id} {favorite: true}` (src/gallery/routes/gallery.py:993; bulk Favorite, gallery/index.js:3305). */
    suspend fun setFavorite(id: String, on: Boolean) { api.patchJson("/api/gallery/${seg(id)}", buildJsonObject { put("favorite", on) }) }

    /** `PUT /api/gallery/albums/{id} {name?, cover_id?}` (src/gallery/routes/gallery.py:2136). */
    suspend fun updateAlbum(id: String, name: String? = null, coverId: String? = null, sort: String? = null) {
        api.putJson("/api/gallery/albums/${seg(id)}", buildJsonObject {
            if (name != null) put("name", name)
            if (coverId != null) put("cover_id", coverId)
            if (sort != null) put("sort", sort)
        })
    }

    /** `DELETE /api/gallery/albums/{id}`: photos stay, unfiled (src/gallery/routes/gallery.py:2157). */
    suspend fun deleteAlbum(id: String) { api.delete("/api/gallery/albums/${seg(id)}") }

    /**
     * `POST /api/gallery/clear-ai-tags[?image_id=]` (src/gallery/routes/gallery.py:1101). The all-photos clear is a recorded
     * housekeeping run ([ClearAiResp.run]) with Undo.
     */
    suspend fun clearAiTags(imageId: String? = null): ClearAiResp =
        api.send(io.ktor.http.HttpMethod.Post, "/api/gallery/clear-ai-tags", params = mapOf("image_id" to imageId)).decode(ClearAiResp.serializer())

    /** `POST /api/automations/housekeeping-runs/{id}/undo` (src/automations/routes/automations.py:1697; data/housekeepingRuns.js:77). */
    suspend fun undoRun(runId: String) { api.postJson("/api/automations/housekeeping-runs/${seg(runId)}/undo") }

    /** `POST /api/gallery/download-zip {ids}` -> a zip (src/gallery/routes/gallery.py:1019). */
    suspend fun downloadZip(ids: List<String>): ByteArray =
        api.postJson("/api/gallery/download-zip", buildJsonObject { put("ids", JsonArray(ids.map(::JsonPrimitive))) }).readRawBytes()

    // ── wiki (src/vault/routes/vault.py, prefix /api/vault) ─────────

    /** `GET /api/vault/gallery/usage?image_id=` (src/vault/routes/vault.py:520; vault/wikiGallery.js `renderUsage`). */
    suspend fun wikiUsage(id: String): WikiUsage = api.get("/api/vault/gallery/usage", mapOf("image_id" to id)).decode(WikiUsage.serializer())

    /** `GET /api/vault/search?q=&limit=40` (src/vault/routes/vault.py:185; vault/wikiGallery.js `pickPage`). */
    suspend fun searchPages(q: String): List<WikiPage> =
        api.get("/api/vault/search", mapOf("q" to q.trim(), "limit" to 40)).decode(PagesResp.serializer()).items

    /** `POST /api/vault/gallery/insert {image_id, page}`: appends `![[file]]` to the page (src/vault/routes/vault.py:463). */
    suspend fun insertIntoPage(id: String, page: String) {
        api.postJson("/api/vault/gallery/insert", buildJsonObject { put("image_id", id); put("page", page) })
    }

    // ── documents (attach a saved visual, gallery/create.js:430 `_attachToDocument`) ───

    /** `GET /api/documents/library?sort=recent&limit=30&search=` (src/documents/routes/documents.py:831). */
    suspend fun documents(search: String): List<DocRef> =
        api.get("/api/documents/library", mapOf("sort" to "recent", "limit" to 30, "search" to search.trim().ifEmpty { null })).decode(DocsResp.serializer())
            .documents.filter { GalleryLogic.isTextDoc(it.language) }

    /** Appends `![alt](url)` to a Markdown / text document: GET then `PUT {content, base_revision}` (src/documents/routes/documents.py:1358, 1557). */
    suspend fun attachToDocument(docId: String, alt: String, imageUrl: String) {
        val cur = api.get("/api/document/${seg(docId)}").decode(DocFull.serializer())
        api.putJson("/api/document/${seg(docId)}", buildJsonObject {
            put("content", GalleryLogic.appendImage(cur.content, alt, imageUrl))
            if (cur.revision != null) put("base_revision", cur.revision)
        })
    }

    // ── visuals (src/gallery/routes/visuals.py) ─────────────────────

    /** `GET /api/visuals/templates` (src/gallery/routes/visuals.py:211; src/gallery/visuals/catalog.py `catalog`). */
    suspend fun templates(): VisualCatalog = api.get("/api/visuals/templates").decode(VisualCatalog.serializer())

    /** `POST /api/visuals/preview {template, fields, theme, style, fmt: png}` -> PNG bytes (src/gallery/routes/visuals.py:223). */
    suspend fun preview(spec: VisualSpec): ByteArray =
        api.postJson("/api/visuals/preview", buildJsonObject {
            put("template", spec.template); put("fields", spec.fields); put("theme", spec.theme); put("style", spec.style); put("fmt", "png")
        }).readRawBytes()

    /** `POST /api/visuals {template, fields, theme, style, replace_id?, wiki_page?, album_id?}` (src/gallery/routes/visuals.py:242). */
    suspend fun saveVisual(spec: VisualSpec, replaceId: String? = null, wikiPage: String? = null, albumId: String? = null): VisualSaved =
        api.postJson("/api/visuals", buildJsonObject {
            put("template", spec.template); put("fields", spec.fields); put("theme", spec.theme); put("style", spec.style)
            if (replaceId != null) put("replace_id", replaceId)
            if (wikiPage != null) put("wiki_page", wikiPage)
            if (albumId != null) put("album_id", albumId)
        }).decode(VisualSaved.serializer())

    /** `POST /api/visuals/fill {template, description, fields}`: the utility model fills the fields (src/gallery/routes/visuals.py:280). */
    suspend fun fill(template: String, description: String, fields: JsonObject): FillResp =
        api.postJson("/api/visuals/fill", buildJsonObject {
            put("template", template); put("description", description); put("fields", fields)
        }).decode(FillResp.serializer())

    /** `GET /api/visuals/{id}`: a saved visual's spec (src/gallery/routes/visuals.py:296); 404 when it has none. */
    suspend fun visualSpec(id: String): VisualRow = api.get("/api/visuals/${seg(id)}").decode(VisualRow.serializer())

    /** `GET /api/visuals/{id}/export?fmt=svg|png` path (src/gallery/routes/visuals.py:302). */
    fun exportPath(id: String) = "/api/visuals/${seg(id)}/export"

    // ── pixel editor (src/gallery/routes/gallery.py) ────────────────

    /** `POST /api/gallery/{id}/replace` multipart `image` (src/gallery/routes/gallery.py:456). */
    suspend fun replace(id: String, png: ByteArray, name: String) {
        api.postMultipart("/api/gallery/${seg(id)}/replace", fields = emptyMap(), files = listOf(OutisApi.FilePart("image", name, "image/png", png)))
    }

    /** New photo from bytes: `POST /api/gallery/upload` multipart `file` (+ album_id) (src/gallery/routes/gallery.py:385). */
    suspend fun uploadBytes(png: ByteArray, name: String, albumId: String?): UploadResp =
        api.postMultipart(uploadPath, fields = buildMap { if (albumId != null) put("album_id", albumId) },
            files = listOf(OutisApi.FilePart("file", name, "image/png", png))).parsed { parseUpload(it) }

    /**
     * The editor's JSON image tools: `POST {path} {image: base64 PNG, ...extra}` -> `{image}` or `{error}`
     * (sharpen :1699, denoise :1724, upscale-local :1781, remove-bg :1957, enhance-face :2052, inpaint :1222).
     */
    suspend fun imageTool(path: String, pngB64: String, extra: JsonObject = JsonObject(emptyMap())): ToolResp =
        api.postJson(path, JsonObject(extra + ("image" to JsonPrimitive(pngB64)))).decode(ToolResp.serializer())

    /** `POST /api/gallery/style-transfer` multipart `image prompt strength` (src/gallery/routes/gallery.py:620). */
    suspend fun styleTransfer(png: ByteArray, prompt: String, strength: Float): ToolResp =
        api.postMultipart("/api/gallery/style-transfer", fields = mapOf("prompt" to prompt, "strength" to strength.toString()),
            files = listOf(OutisApi.FilePart("image", "style.png", "image/png", png))).decode(ToolResp.serializer())
}

@Serializable
data class CreatedAlbum(val id: String? = null)

@Serializable
data class CountResp(val count: Int = 0)

@Serializable
data class ClearAiResp(val ok: Boolean = false, val cleared: Int = 0, val run: RunRef? = null)

@Serializable
data class RunRef(val id: String? = null)

@Serializable
data class WikiUsage(@SerialName("vault_path") val vaultPath: String? = null, val pages: List<WikiPage> = emptyList())

@Serializable
data class WikiPage(val path: String = "", val title: String = "")

@Serializable
data class PagesResp(val items: List<WikiPage> = emptyList())

@Serializable
data class DocRef(val id: String, val title: String = "Untitled", val language: String? = null)

@Serializable
data class DocsResp(val documents: List<DocRef> = emptyList())

@Serializable
data class DocFull(@SerialName("current_content") val content: String = "", val revision: String? = null)

/** `src/gallery/visuals/catalog.py` `catalog()`. */
@Serializable
data class VisualCatalog(
    val groups: List<VisualGroup> = emptyList(),
    val templates: List<VisualTemplate> = emptyList(),
    val themes: List<String> = emptyList(),
    val styles: List<VisualStyle> = emptyList(),
    @SerialName("default_style") val defaultStyle: String = "classic",
)

@Serializable
data class VisualGroup(val id: String, val label: String = "")

@Serializable
data class VisualStyle(val id: String, val label: String = "", val help: String? = null)

@Serializable
data class VisualTemplate(
    val name: String,
    val label: String = "",
    val group: String = "",
    val summary: String = "",
    val fields: List<VisualField> = emptyList(),
    val common: List<VisualField> = emptyList(),
    val example: JsonObject = JsonObject(emptyMap()),
    val variants: List<VisualVariant> = emptyList(),
)

@Serializable
data class VisualVariant(val id: String, val label: String = "", val fields: JsonObject = JsonObject(emptyMap()))

/** catalog.py `field_json`; [editor] picks the input (text, textarea, number, bool, choice, lines, numbers, rows, outline, any). */
@Serializable
data class VisualField(
    val name: String,
    val kind: String = "text",
    val required: Boolean = false,
    val help: String? = null,
    val editor: String? = null,
    val choices: List<String> = emptyList(),
    @SerialName("max_len") val maxLen: Int? = null,
)

/** A visual's spec: what `/api/visuals` saves and `/api/visuals/{id}` returns. */
@Serializable
data class VisualSpec(
    val template: String,
    val fields: JsonObject = JsonObject(emptyMap()),
    val theme: String = "dark",
    val style: String = "classic",
)

@Serializable
data class VisualRow(val id: String, @SerialName("vault_path") val vaultPath: String? = null, val spec: VisualSpec? = null)

@Serializable
data class VisualSaved(
    val ok: Boolean = false,
    @SerialName("image_id") val imageId: String? = null,
    @SerialName("image_url") val imageUrl: String? = null,
    @SerialName("vault_path") val vaultPath: String? = null,
    val wiki: JsonElement? = null,
    @SerialName("wiki_error") val wikiError: String? = null,
)

@Serializable
data class FillResp(val ok: Boolean = false, val fields: JsonObject? = null, val error: String? = null)

@Serializable
data class ToolResp(val image: String? = null, val error: String? = null)

/** Comma-joined tag strings <-> lists, as the server stores them (", " joined). */
object GalleryTags {
    fun split(s: String?): List<String> = s.orEmpty().split(',').map { it.trim() }.filter { it.isNotEmpty() }.distinct()
    fun join(tags: List<String>): String = tags.map { it.trim() }.filter { it.isNotEmpty() }.distinct().joinToString(", ")
}
