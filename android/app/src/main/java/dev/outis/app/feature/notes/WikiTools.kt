package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import android.net.Uri
import android.provider.OpenableColumns
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.SessionSummary
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/**
 * The tree's folder rules (GET /api/vault/tree `folder_rules`, src/vault/trash.py:57 + `internal`), read the way
 * vault/editor.js:2099-2111 and 1873-1882 do: which folders offer Delete, Rename / Move and Tidy.
 */
data class FolderRules(
    val protected: List<String> = emptyList(),
    val generated: List<String> = emptyList(),
    val shipped: List<String> = emptyList(),
    val shippedOpen: List<String> = emptyList(),
    val internal: List<String> = emptyList(),
    /** Top folders a move doesn't put pages into (folder_rules.no_pages). */
    val noPages: List<String> = emptyList(),
) {
    private fun top(f: String) = f.split('/')[0]
    private fun has(l: List<String>, s: String) = l.any { it.equals(s, ignoreCase = true) }

    fun deletable(f: String): Boolean {
        val parts = f.split('/')
        if (parts[0] in generated) return false
        if (parts.size > 1 && parts[0] in shipped && shippedOpen.none { f.startsWith("$it/") }) return false
        return !(parts.size == 1 && parts[0] in protected)
    }

    fun movable(f: String): Boolean {
        val parts = f.split('/')
        if (has(internal, parts[0]) || has(shipped, parts[0])) return false
        return !(parts.size == 1 && has(protected, parts[0]))
    }

    fun tidyable(f: String): Boolean = !has(internal + shipped, top(f))

    /** A wiki file goes to Trash unless it ships with the Manual (its Notes/ excepted). */
    fun fileDeletable(path: String): Boolean = !has(shipped, top(path)) || shippedOpen.any { path.startsWith("$it/") }

    companion object {
        fun of(t: TreeResponse?): FolderRules {
            val r = t?.folderRules ?: return FolderRules(internal = t?.internal.orEmpty())
            fun list(k: String) = (r[k] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()
            return FolderRules(list("protected"), list("generated"), list("shipped"), list("shipped_open"), list("internal"), list("no_pages"))
        }
    }
}

/** Pages under folder [f] (the "Delete folder (n pages)" count, vault/editor.js:1881). */
fun pagesIn(items: List<TreeItem>, f: String): Int = items.count { it.type == "page" && it.path.startsWith("$f/") }

/** What a tree row's long-press asks for. */
sealed interface TreeAsk {
    data class NewFolder(val parent: String) : TreeAsk
    data class RenameFolder(val folder: String) : TreeAsk
    data class MoveFolder(val folder: String) : TreeAsk
    data class RenamePage(val path: String, val title: String) : TreeAsk
    data class MovePage(val path: String) : TreeAsk
    /** Delete of a page that absorbed memories: [text] names them (FoldedList.pageDeleteText). */
    data class DeletePage(val id: String, val text: String) : TreeAsk
    /** The deleted page was the last one in [folder]: remove the folder too? */
    data class EmptyFolder(val folder: String) : TreeAsk
    /** Wiki files (any non-page file). */
    data class RenameFile(val path: String) : TreeAsk
    data class MoveFile(val path: String) : TreeAsk
    /** Pages ([pageIds]) and files to Trash; [text] lists the pages using the files (WikiFiles.usageText). */
    data class TrashFiles(val pageIds: List<String>, val files: List<String>, val text: String) : TreeAsk
}

/** The folder and page operations of the tree (vault/editor.js:2053-2139), with their toasts and Undo. */
class TreeOps(private val ui: NotesUi, private val reload: () -> Unit) {
    fun newFolder(parent: String, name: String) = run {
        val f = ui.api.makeFolder(listOf(parent, name.trim()).filter { it.isNotEmpty() }.joinToString("/"))
        ui.toast("Folder $f made")
    }

    fun moveFolderTo(f: String, to: String) {
        if (to.isBlank() || to == f) return
        run {
            val out = ui.api.moveFolder(f, to)
            val n = out.relinked.size
            ui.undoable("Folder moved to ${out.to}/ (${out.pages} page${if (out.pages == 1) "" else "s"}${if (n > 0) ", links fixed in $n" else ""})") {
                ui.api.moveFolder(out.to, out.from); reload()
            }
        }
    }

    fun renameFolder(f: String, name: String) {
        val parent = f.substringBeforeLast('/', "")
        moveFolderTo(f, listOf(parent, name.trim()).filter { it.isNotEmpty() }.joinToString("/"))
    }

    fun moveFolder(f: String, into: String) {
        val parent = into.trim().trim('/')
        if (parent == f.substringBeforeLast('/', "")) return
        moveFolderTo(f, listOf(parent, f.substringAfterLast('/')).filter { it.isNotEmpty() }.joinToString("/"))
    }

    fun deleteFolder(f: String, count: Int) = run {
        val out = ui.api.deleteFolder(f)
        val n = out.pages ?: count
        ui.trashUndoable("Folder \"${f.substringAfterLast('/')}\" ($n page${if (n == 1) "" else "s"}) moved to Trash", "folders") { ui.api.restoreFolder(out.id); reload() }
    }

    fun renamePage(path: String, title: String) = run {
        val moved = ui.api.move(path, null, title.trim())
        ui.toast(moveMessage(moved))
    }

    fun movePage(path: String, folder: String) = run {
        val moved = ui.api.move(path, folder.trim().trim('/'), null)
        val job = moved.job
        if (job.isNullOrBlank()) ui.toast(moveMessage(moved)) else ui.undoable(moveMessage(moved)) { ui.api.undoJob(job); reload() }
    }

    /** Where follow-up questions go (empty folder after a delete); set by [requestDelete]. */
    private var asker: ((TreeAsk) -> Unit)? = null

    fun deletePage(id: String) = run {
        val emptied = ui.api.deletePage(id)
        ui.trashUndoable("Page moved to Trash", "pages") { ui.api.restorePage(id); reload() }
        if (emptied != null) asker?.invoke(TreeAsk.EmptyFolder(emptied))
    }

    fun removeEmptyFolder(f: String) = run {
        val out = ui.api.deleteFolder(f)
        ui.trashUndoable("Folder \"${f.substringAfterLast('/')}\" moved to Trash", "folders") { ui.api.restoreFolder(out.id); reload() }
    }

    /** Delete, asking first through [onAsk] when the page absorbed memories (vault/absorbed.js `confirmPageDelete`). */
    fun requestDelete(id: String, onAsk: (TreeAsk) -> Unit) {
        asker = onAsk
        ui.scope.launch {
            val list = attempt { dev.outis.app.feature.memory.MemoryApi(ui.ctx.container).foldedInto(id) }.getOrDefault(emptyList())
            val text = dev.outis.app.feature.memory.FoldedList.pageDeleteText(list)
            if (text.isEmpty()) deletePage(id) else onAsk(TreeAsk.DeletePage(id, text))
        }
    }

    fun renameFile(path: String, stem: String) = run { fileMoved(ui.api.moveFile(path, null, stem.trim())) }

    fun moveFile(path: String, folder: String) = run { fileMoved(ui.api.moveFile(path, folder.trim().trim('/'), null)) }

    private fun fileMoved(m: FileMoved) {
        val msg = "Moved to ${m.path}" + if (m.relink > 0) "; links fixed in ${m.relink} page${if (m.relink == 1) "" else "s"}" else ""
        val job = m.job
        if (job.isNullOrBlank()) ui.toast(msg) else ui.undoable(msg) { ui.api.undoJob(job); reload() }
    }

    /** Picked pages and files to Trash: when pages embed or link the files, [onAsk] lists them first (web vault/fileTrash.js). */
    fun requestTrash(pageIds: List<String>, files: List<String>, onAsk: (TreeAsk) -> Unit) {
        if (pageIds.isEmpty() && files.isEmpty()) return
        ui.scope.launch {
            val text = if (files.isEmpty()) "" else WikiFiles.usageText(attempt { ui.api.fileUsage(files) }.getOrDefault(emptyMap()), files)
            if (text.isEmpty()) trash(pageIds, files) else onAsk(TreeAsk.TrashFiles(pageIds, files, text))
        }
    }

    fun trash(pageIds: List<String>, files: List<String>) = run {
        val out = if (files.isEmpty()) FileTrashOut() else ui.api.deleteFiles(files)
        val pages = pageIds.filter { id -> attempt { ui.api.deletePage(id) }.isSuccess }
        val tokens = out.moved.mapNotNull { it.token }
        val n = out.moved.size
        val what = listOfNotNull(pages.size.takeIf { it > 0 }?.let { "$it page${if (it == 1) "" else "s"}" },
            n.takeIf { it > 0 }?.let { if (it == 1) "\"${out.moved[0].path.substringAfterLast('/')}\"" else "$it files" })
        if (what.isEmpty()) { ui.toast("Nothing was moved to Trash"); return@run }
        ui.trashUndoable("${what.joinToString(" and ")} moved to Trash", if (n > 0) "wiki_images" else "pages") {
            pages.forEach { ui.api.restorePage(it) }
            tokens.forEach { ui.api.restoreFile(it) }
            reload()
        }
        if (out.failed.isNotEmpty()) ui.toast("${out.failed.size} file${if (out.failed.size == 1) "" else "s"} not moved")
    }

    fun rescan() = run {
        ui.api.rescan()
        ui.toast("Wiki rescanned")
    }

    private fun run(block: suspend () -> Unit) {
        ui.scope.runAction({ ui.toast(it) }, always = reload) { block() }
    }
}

/** The dialog for a [TreeAsk]. */
@Composable
fun TreeAskDialog(ask: TreeAsk, ops: TreeOps, ui: NotesUi? = null, tree: TreeResponse? = null, hidden: List<String> = emptyList(), onDone: () -> Unit) {
    when (ask) {
        is TreeAsk.NewFolder -> NameDialog(if (ask.parent.isEmpty()) "New folder" else "New folder in ${ask.parent}", "", "Name", "Create",
            hint = "Use / for a subfolder.", onDismiss = onDone) { onDone(); ops.newFolder(ask.parent, it) }
        is TreeAsk.RenameFolder -> NameDialog("Rename folder ${ask.folder}", ask.folder.substringAfterLast('/'), "Name", "Rename",
            hint = "Pages and [[Folder/Path]] links follow.", onDismiss = onDone) { onDone(); ops.renameFolder(ask.folder, it) }
        is TreeAsk.MoveFolder -> if (ui != null) FolderPickerSheet(ui, "Move folder ${ask.folder.substringAfterLast('/')} into", FolderPick.Mode.FOLDER, ask.folder,
            tree = tree, hidden = hidden, onDismiss = onDone) { onDone(); ops.moveFolder(ask.folder, it) }
        else NameDialog("Move folder ${ask.folder}", ask.folder.substringBeforeLast('/', ""), "Into (empty = top level)", "Move",
            allowEmpty = true, onDismiss = onDone) { onDone(); ops.moveFolder(ask.folder, it) }
        is TreeAsk.RenamePage -> NameDialog("Rename page", ask.title, "Title", "Rename", hint = "Links to this page are updated.", onDismiss = onDone) {
            onDone(); ops.renamePage(ask.path, it)
        }
        is TreeAsk.MovePage -> if (ui != null) FolderPickerSheet(ui, "Move ${ask.path.substringAfterLast('/').removeSuffix(".md")} to", FolderPick.Mode.PAGE, ask.path,
            tree = tree, hidden = hidden, onDismiss = onDone) { onDone(); ops.movePage(ask.path, it) }
        else NameDialog("Move to folder", ask.path.substringBeforeLast('/', ""), "Folder (empty = top level)", "Move",
            allowEmpty = true, hint = "Links to this page are updated.", onDismiss = onDone) { onDone(); ops.movePage(ask.path, it) }
        is TreeAsk.DeletePage -> OutisDialog(
            onDismiss = onDone,
            title = "Move page to Trash",
            text = { Text(ask.text) },
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Move to Trash", { onDone(); ops.deletePage(ask.id) }, small = true) },
            dismissButton = { GhostButton("Cancel", onDone, small = true) },
        )
        is TreeAsk.RenameFile -> NameDialog("Rename file", WikiFiles.stem(ask.path), "Name", "Rename",
            hint = "Stays ${WikiFiles.ext(ask.path).ifEmpty { "without an extension" }}; links to it are updated.", onDismiss = onDone) {
            onDone(); ops.renameFile(ask.path, it)
        }
        is TreeAsk.MoveFile -> if (ui != null) FolderPickerSheet(ui, "Move ${ask.path.substringAfterLast('/')} to", FolderPick.Mode.PAGE, ask.path,
            tree = tree, hidden = hidden, onDismiss = onDone) { onDone(); ops.moveFile(ask.path, it) }
        else NameDialog("Move to folder", ask.path.substringBeforeLast('/', ""), "Folder (empty = top level)", "Move",
            allowEmpty = true, hint = "Links to this file are updated.", onDismiss = onDone) { onDone(); ops.moveFile(ask.path, it) }
        is TreeAsk.TrashFiles -> OutisDialog(
            onDismiss = onDone,
            title = if (ask.files.size + ask.pageIds.size == 1) "Delete ${ask.files.first().substringAfterLast('/')}" else "Delete ${ask.files.size + ask.pageIds.size} items",
            text = { Text(ask.text) },
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Move to Trash", { onDone(); ops.trash(ask.pageIds, ask.files) }, small = true) },
            dismissButton = { GhostButton("Cancel", onDone, small = true) },
        )
        is TreeAsk.EmptyFolder -> OutisDialog(
            onDismiss = onDone,
            title = "Empty folder",
            text = { Text("Folder \"${ask.folder.substringAfterLast('/')}\" is now empty. Remove it too?") },
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Remove folder", { onDone(); ops.removeEmptyFolder(ask.folder) }, small = true) },
            dismissButton = { GhostButton("Keep it", onDone, small = true) },
        )
    }
}

// ── import / export ─────────────────────────────────────────────

/** Import picker: `.md` / `.txt` / zip files into Inbox/<name>/, then a Tidy of that folder (vault/libraryWiki.js:97). */
suspend fun importUris(ui: NotesUi, context: android.content.Context, uris: List<Uri>): ImportResult {
    val parts = withContext(Dispatchers.IO) {
        uris.take(50).map { uri ->
            val cr = context.contentResolver
            val name = cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c -> if (c.moveToFirst()) c.getString(0) else null }
                ?: uri.lastPathSegment ?: "file"
            OutisApi.FilePart("files", name, cr.getType(uri) ?: "application/octet-stream", cr.openInputStream(uri)?.use { it.readBytes() } ?: ByteArray(0))
        }
    }
    return ui.api.importFiles(parts)
}

/** The export parts (static/js/vault/wikiExport.js:17 `PARTS`). */
val EXPORT_PARTS = listOf(
    Triple("wiki", "Wiki pages", true), Triple("memory", "Memory", false), Triple("entities", "Entities", false),
    Triple("research", "Research", false), Triple("daily", "Daily notes", false), Triple("templates", "Templates", false),
    Triple("manual", "App manual", false),
)

/** Export (vault/wikiExport.js `openExportDialog`): format, parts, folder or tag; the zip goes to a file the user picks. */
@Composable
fun ExportSheet(ui: NotesUi, folders: List<String>, tags: List<String>, onDismiss: () -> Unit) {
    val context = LocalContext.current
    var format by remember { mutableStateOf(0) }
    val parts = remember { mutableStateListOf<String>().apply { addAll(EXPORT_PARTS.filter { it.third }.map { it.first }) } }
    var folder by remember { mutableStateOf("") }
    var tag by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var zip by remember { mutableStateOf<ExportZip?>(null) }
    val saver = androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.CreateDocument("application/zip")) { uri ->
        val z = zip ?: return@rememberLauncherForActivityResult
        if (uri == null) { status = "Not saved"; return@rememberLauncherForActivityResult }
        ui.scope.launch {
            attempt { withContext(Dispatchers.IO) { context.contentResolver.openOutputStream(uri)?.use { it.write(z.bytes) } } }
                .onSuccess {
                    onDismiss()
                    ui.toast("Exported ${z.files ?: "the"} file${if (z.files == 1) "" else "s"} as ${z.name}${z.report?.let { ": $it" }.orEmpty()}")
                }
                .onFailure { status = it.userText() }
        }
    }
    OutisSheet(onDismiss = onDismiss, title = "Export the wiki", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            SegmentedTabs(listOf(TabItem("Obsidian folder"), TabItem("OKF bundle")), selected = format, onSelect = { format = it })
            Text(
                if (format == 0) "A zip of a plain Obsidian folder: the markdown files with their properties and [[links]], and their attachments. History, the index and the trash are never included."
                else "A zip of an Open Knowledge Format bundle for other agents: [[links]] become markdown links, every page gets a type, an index.md per folder and a log.md are added, with a conformance report. Untrusted pages are marked, nothing is marked verified.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            )
        }
        CardGroup(title = "Include") {
            EXPORT_PARTS.forEachIndexed { i, (key, label, _) ->
                CheckRow(label, checked = key in parts, onCheckedChange = { on -> if (on) parts.add(key) else parts.remove(key) }, divider = i < EXPORT_PARTS.lastIndex)
            }
        }
        Column(Modifier.padding(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            PickField("Folder", folder, listOf("") + folders, { if (it.isEmpty()) "All folders" else it }) { folder = it }
            PickField("Tag", tag, listOf("") + tags, { if (it.isEmpty()) "Any tag" else "#$it" }) { tag = it }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
                if (status.isNotEmpty()) Text(status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                GhostButton("Cancel", onDismiss)
                PrimaryButton("Export", {
                    busy = true; status = "Preparing the zip..."
                    ui.scope.launch {
                        attempt { ui.api.export(parts.toList(), folder.ifEmpty { null }, tag.ifEmpty { null }, if (format == 0) "obsidian" else "okf") }
                            .onSuccess { z -> zip = z; status = ""; saver.launch(z.name) }
                            .onFailure { status = it.userText().ifBlank { "Export failed" } }
                        busy = false
                    }
                }, enabled = !busy && (folder.isNotEmpty() || parts.isNotEmpty()), loading = busy)
            }
        }
    }
}

// ── gallery picker ──────────────────────────────────────────────

/** "Insert image or video from the Gallery" (vault/wikiGallery.js:145 `pickGalleryImage`): a searchable grid; [onPick] gets the image. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun GalleryPickerSheet(api: NotesApi, onDismiss: () -> Unit, title: String = "Insert image or video from the Gallery",
                       imagesOnly: Boolean = false, onPick: (GalleryPick) -> Unit) {
    var q by remember { mutableStateOf("") }
    var items by remember { mutableStateOf<List<GalleryPick>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    LaunchedEffect(q, reload) {
        delay(200)
        attempt { api.galleryPicks(q) }.onSuccess { got -> items = got.filterNot { imagesOnly && it.isVideo }; error = null }.onFailure { error = "Couldn't load the images. ${it.userText()}" }
    }
    OutisSheet(onDismiss = onDismiss, title = title, closeButton = true, scrollable = false) {
        SearchField(q, { q = it }, Modifier.padding(horizontal = Space.gutter), placeholder = "Search the Gallery")
        val list = items
        when {
            list == null && error != null -> ErrorState(error!!, onRetry = { reload++ })
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("No images or videos.")
            else -> LazyVerticalGrid(
                GridCells.Adaptive(Dimens.row * 2),
                modifier = Modifier.fillMaxWidth().heightIn(max = Dimens.row * 10),
                contentPadding = PaddingValues(Space.gutter),
                horizontalArrangement = Arrangement.spacedBy(Space.sm),
                verticalArrangement = Arrangement.spacedBy(Space.sm),
            ) {
                items(list, key = { it.id }) { g ->
                    Box(Modifier.aspectRatio(1f).clip(OutisShapes.control).border(Borders.width, MaterialTheme.colorScheme.border, OutisShapes.control).clickable { onPick(g) }) {
                        val url = g.url
                        if (url != null && !g.isVideo) AuthImage(api, url, Modifier.fillMaxWidth().aspectRatio(1f), contentScale = ContentScale.Crop)
                        else Column(Modifier.padding(Space.sm)) {
                            androidx.compose.material3.Icon(NotesIcons.Image, null, tint = MaterialTheme.colorScheme.muted)
                            Text(g.filename ?: "Video", style = MaterialTheme.typography.bodySmall, maxLines = 3)
                        }
                    }
                }
            }
        }
    }
}

// ── chat picker (Re-check in chat) ──────────────────────────────

/**
 * "Re-check in which chat?" (vault/editor.js:1001 `_recheckInChat`, chat/picker.js): a new chat or a recent one; the text
 * goes into its composer, nothing is sent until the user sends it.
 */
@Composable
fun ChatPickSheet(ui: NotesUi, title: String, text: String, onDismiss: () -> Unit) {
    var chats by remember { mutableStateOf<List<SessionSummary>?>(null) }
    var q by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { chats = attempt { ui.ctx.container.api.sessions() }.getOrDefault(emptyList()) }
    fun go(id: String?) {
        onDismiss()
        ui.ctx.openChat(id)
        ComposerPrefill.requests.tryEmit(id to text)
    }
    OutisSheet(onDismiss = onDismiss, title = title, closeButton = true) {
        Text("It goes into the composer; nothing is sent until you send it.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
        SearchField(q, { q = it }, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search chats")
        CardGroup(title = null) {
            ListRow("New chat", icon = OutisIcons.Plus, divider = true, onClick = { go(null) })
            val shown = chats.orEmpty().filter { q.isBlank() || it.name.orEmpty().contains(q.trim(), ignoreCase = true) }.take(20)
            if (chats == null) ListRow("Loading…")
            shown.forEachIndexed { i, s -> ListRow(s.name?.ifBlank { null } ?: "Untitled chat", divider = i < shown.lastIndex, onClick = { go(s.id) }) }
        }
    }
}

/** The composer text of a stale page's re-check (vault/editor.js:956 `recheckText`). */
fun recheckText(p: VaultPage): String {
    val link = "[[${WikiResolver.noExt(p.path)}]]"
    val src = (p.frontmatter["source_url"] as? JsonPrimitive)?.contentOrNull.orEmpty()
    val url = if (Regex("^https?://", RegexOption.IGNORE_CASE).containsMatchIn(src)) " ($src)" else ""
    return if (p.staleOutside) "Re-check $link against its source$url: read the source, fix what changed, then mark it reviewed (manage_review mark)."
    else "Re-check $link: is it still right? Fix what changed, then mark it reviewed (manage_review mark)."
}
