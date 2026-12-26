package dev.outis.app.feature.workspace.ui

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.feature.workspace.WsUploaded
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Every file under a folder picked with the system's folder picker (`OpenDocumentTree`), as upload sources whose
 * [UploadSource.name] is the path inside that folder, the picked folder's name first (the web's `webkitRelativePath`
 * of an "upload a whole folder" input, workspace/files.js:876). At most [max] files.
 */
suspend fun treeSources(context: Context, tree: Uri, max: Int = 5000): List<UploadSource> = withContext(Dispatchers.IO) {
    val cr = context.contentResolver
    val rootId = DocumentsContract.getTreeDocumentId(tree)
    val out = mutableListOf<UploadSource>()
    val cols = arrayOf(
        DocumentsContract.Document.COLUMN_DOCUMENT_ID,
        DocumentsContract.Document.COLUMN_DISPLAY_NAME,
        DocumentsContract.Document.COLUMN_MIME_TYPE,
        DocumentsContract.Document.COLUMN_SIZE,
    )
    val rootName = cr.query(DocumentsContract.buildDocumentUriUsingTree(tree, rootId), cols, null, null, null)?.use { c ->
        if (c.moveToFirst()) c.getString(1) else null
    } ?: "Folder"
    fun walk(docId: String, prefix: String) {
        if (out.size >= max) return
        val children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId)
        cr.query(children, cols, null, null, null)?.use { c ->
            while (c.moveToNext() && out.size < max) {
                val id = c.getString(0) ?: continue
                val name = c.getString(1) ?: continue
                val mime = c.getString(2).orEmpty()
                if (mime == DocumentsContract.Document.MIME_TYPE_DIR) walk(id, "$prefix$name/")
                else out += UploadSource(DocumentsContract.buildDocumentUriUsingTree(tree, id), prefix + name, if (c.isNull(3)) null else c.getLong(3), mime.ifBlank { mimeFor(name) })
            }
        }
    }
    walk(rootId, "$rootName/")
    out
}

/**
 * A new file named [name] in a folder picked with `OpenDocumentTree` (bulk Download: one save place for
 * many items instead of one system dialog each). Null when the provider refused.
 */
fun createInTree(context: Context, tree: Uri, name: String, mime: String): Uri? = attempt {
    val parent = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
    DocumentsContract.createDocument(context.contentResolver, parent, mime, name)
}.getOrNull()

/** `POST /api/workspace/files/upload` with progress; the parsed answer (files, skipped, folder, chip). */
suspend fun uploadToWorkspace(
    context: Context,
    container: AppContainer,
    fields: Map<String, String>,
    sources: List<UploadSource>,
    onProgress: (sent: Long, total: Long?) -> Unit = { _, _ -> },
): WsUploaded {
    val text = uploadWithProgress(context, container, "/api/workspace/files/upload", fields, sources, "files", extraPerFile = { "paths" to it.name }, onProgress = onProgress)
    return attempt { OutisJson.decodeFromString(WsUploaded.serializer(), text) }.getOrDefault(WsUploaded())
}

/** Saves one workspace file / folder zip into a picked folder ([createInTree]). */
suspend fun saveIntoTree(context: Context, api: OutisApi, tree: Uri, name: String, mime: String, path: String, params: Map<String, Any?>): Boolean {
    val target = createInTree(context, tree, name, mime) ?: return false
    downloadToUri(context, api, path, params, target)
    return true
}
