package dev.outis.app.feature.library

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.parsed
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import android.annotation.SuppressLint
import android.content.Intent
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.viewinterop.AndroidView
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.NewSinceBar
import dev.outis.app.core.ui.components.SeenBadge
import dev.outis.app.core.ui.components.SeenDiffBlock
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.feature.trash.trashUndo
import dev.outis.app.feature.trash.undoTrash
import dev.outis.app.feature.trash.rememberDocsTidy
import dev.outis.app.feature.trash.HousekeepingRunSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.toHex
import dev.outis.app.core.ui.WebStopgapScreen
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.trash.TrashLogic
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.MarkdownEditor
import dev.outis.app.feature.workspace.ui.PdfPages
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.mimeFor
import dev.outis.app.feature.workspace.ui.shareFile
import dev.outis.app.feature.workspace.ui.uploadSource
import dev.outis.app.feature.workspace.ui.uploadWithProgress
import dev.outis.app.openInBrowser
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Library (web static/js/documents/library.js): Documents; Wiki and Graph live in the Wiki tab, chats in the chat list,
 * Archive and Trash in the Archive & Trash window (feature/trash). `ctx.arg` = a document id, or `graph` for that view.
 */
val libraryFeature = FeatureEntry(
    key = "library",
    label = "Library",
    icon = OutisIcons.Library,
    content = { ctx -> LibraryRoot(ctx) },
)

private sealed interface LScreen {
    data object Home : LScreen
    data class Doc(val id: String, val page: Int? = null) : LScreen
    data class Versions(val id: String) : LScreen
    data class Compare(val id: String, val number: Int) : LScreen
    data class Review(val id: String, val number: Int?) : LScreen
    data class Comments(val id: String, val anchor: CommentAnchor?) : LScreen
    data class Links(val id: String) : LScreen
    data class Pdf(val id: String) : LScreen
    data class Visual(val id: String, val title: String) : LScreen
}

private fun LScreenRef.toScreen(): LScreen = when (this) {
    is LScreenRef.Doc -> LScreen.Doc(id)
    is LScreenRef.Versions -> LScreen.Versions(id)
    is LScreenRef.Review -> LScreen.Review(id, versionNumber)
    is LScreenRef.Comments -> LScreen.Comments(id, anchor)
    is LScreenRef.Links -> LScreen.Links(id)
    is LScreenRef.Pdf -> LScreen.Pdf(id)
    is LScreenRef.Visual -> LScreen.Visual(id, title)
}

@Composable
private fun LibraryRoot(ctx: FeatureContext) {
    val api = remember { LibraryApi(ctx.container.api) }
    val arg = ctx.arg?.trim()?.takeIf { it.isNotEmpty() }
    LaunchedEffect(arg) { if (arg == "graph" || arg?.startsWith("graph:") == true) ctx.openFeature("notes", arg) }
    val first: LScreen? = when { arg == null || arg in setOf("documents", "graph") || arg.startsWith("graph:") -> null; else -> DocLinks.fromArg(arg).let { LScreen.Doc(it.id, it.page) } }
    var stack by remember(arg) { mutableStateOf(listOfNotNull<LScreen>(LScreen.Home, first)) }
    fun push(s: LScreen) { stack = stack + s }
    fun pop() { if (stack.size > 1) stack = stack.dropLast(1) else ctx.onBack?.invoke() }
    BackHandler(enabled = stack.size > 1 && stack.last() !is LScreen.Doc) { pop() }
    when (val s = stack.last()) {
        LScreen.Home -> LibraryHome(ctx, api, onOpen = { push(LScreen.Doc(it)) }, onGraph = { ctx.openFeature("notes", "graph") })
        is LScreen.Doc -> DocScreen(ctx, api, s.id, onBack = ::pop, push = { push(it.toScreen()) }, page = s.page)
        is LScreen.Versions -> VersionsScreen(api, s.id, onBack = ::pop, onCompare = { push(LScreen.Compare(s.id, it)) })
        is LScreen.Compare -> CompareScreen(api, s.id, s.number, onBack = ::pop, onReview = { push(LScreen.Review(s.id, s.number)) })
        is LScreen.Review -> ReviewScreen(api, s.id, s.number, onBack = ::pop)
        is LScreen.Comments -> CommentsScreen(api, s.id, s.anchor, onBack = ::pop)
        is LScreen.Links -> LinksScreen(ctx, api, s.id, onBack = ::pop)
        is LScreen.Pdf -> PdfEditScreen(ctx, api, s.id, onBack = ::pop)
        is LScreen.Visual -> VisualScreen(ctx, s.id, s.title, onBack = ::pop)
    }
}

@Composable
private fun LibraryHome(ctx: FeatureContext, api: LibraryApi, onOpen: (String) -> Unit, onGraph: () -> Unit) {
    val snack = remember { SnackbarHostState() }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            Column {
                OutisTopBar("Library", onBack = ctx.onBack, icon = OutisIcons.Library) {
                    OutisIconButton(FileIcons.Text, contentDescription = "Wiki", onClick = { ctx.openFeature("notes", null) })
                    OutisIconButton(FileIcons.Graph, contentDescription = "Graph", onClick = onGraph)
                    OutisIconButton(FileIcons.Archive, contentDescription = "Archive & Trash", onClick = { ctx.openFeature("archive", null) })
                    OutisIconButton(OutisIcons.Settings, contentDescription = "Library settings", onClick = { ctx.openFeature("settings", "library") })
                }
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            DocumentsTab(ctx, api, snack, onOpen)
        }
    }
}

@Composable
private fun Desc(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
        modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
}

// ── Documents ───────────────────────────────────────────────────

@Composable
private fun DocumentsTab(ctx: FeatureContext, api: LibraryApi, snack: SnackbarHostState, onOpen: (String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var search by rememberSaveable { mutableStateOf("") }
    var folder by rememberSaveable { mutableStateOf<String?>(null) }
    var sort by rememberSaveable { mutableStateOf(DocSort.Recent) }
    var language by rememberSaveable { mutableStateOf<String?>(null) }
    var folders by remember { mutableStateOf<List<DocFolder>>(emptyList()) }
    var languages by remember { mutableStateOf<Map<String, Int>>(emptyMap()) }
    var state by remember { mutableStateOf<Load<List<DocItem>>>(Load.Loading) }
    val items = remember { mutableStateListOf<DocItem>() }
    var total by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }
    var loadingMore by remember { mutableStateOf(false) }
    var actions by remember { mutableStateOf<DocItem?>(null) }
    var folderActions by remember { mutableStateOf<DocFolder?>(null) }
    var deletingFolder by remember { mutableStateOf<DocFolder?>(null) }
    var moving by remember { mutableStateOf<List<String>?>(null) }
    var newFolder by remember { mutableStateOf(false) }
    var renamingFolder by remember { mutableStateOf<DocFolder?>(null) }
    var renamingDoc by remember { mutableStateOf<DocItem?>(null) }
    var tagging by remember { mutableStateOf<DocItem?>(null) }
    var exporting by remember { mutableStateOf<DocItem?>(null) }
    var sorting by remember { mutableStateOf(false) }
    var importing by remember { mutableStateOf<Float?>(null) }
    val marks = rememberSeenList(ctx.container.api, KnowledgeSeen.DOCUMENTS, reload)
    var newOnly by rememberSaveable { mutableStateOf(false) }
    var selecting by remember { mutableStateOf(false) }
    val selected = remember { mutableStateListOf<String>() }
    var bulkActions by remember { mutableStateOf(false) }
    var confirmBulkDelete by remember { mutableStateOf(false) }
    var trashWarn by remember { mutableStateOf<Pair<DocItem, String>?>(null) }
    var bulkWarn by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(confirmBulkDelete) {
        bulkWarn = null
        if (!confirmBulkDelete) return@LaunchedEffect
        val ids = selected.toList()
        val paths = ids.flatMap { id -> attempt { api.wikiLinks(id).items.map { it.path } }.getOrDefault(emptyList()) }.distinct()
        bulkWarn = paths.takeIf { it.isNotEmpty() }?.let { WikiLinks(items = it.map { p -> WikiLinker(path = p) }).deleteWarning()?.replace("this document", "these documents") }
    }
    var chatPick by remember { mutableStateOf<ChatPick?>(null) }
    var templates by remember { mutableStateOf(false) }
    val tidy = rememberDocsTidy(ctx.container.api, toast = { m -> scope.launch { snack.showSnackbar(m) } }) { reload++ }
    var bulkMove by remember { mutableStateOf(false) }

    fun say(m: String) { scope.launch { snack.showSnackbar(m) } }
    fun exitSelect() { selecting = false; selected.clear() }
    val tagPick = DocLogic.tagOfSearch(search)
    var tagCounts by remember { mutableStateOf<List<Pair<String, Int>>>(emptyList()) }
    LaunchedEffect(items.toList(), tagPick) {
        if (tagPick == null && search.isBlank()) tagCounts = DocLogic.tagCounts(items.map { it.tags })
        else if (tagPick != null && tagCounts.none { it.first == tagPick }) tagCounts = tagCounts + (tagPick to items.size)
    }

    var quiet by remember { mutableStateOf(false) }
    dev.outis.app.core.platform.events.OnLive("documents", busy = { selecting }) { quiet = true; reload++ }
    LaunchedEffect(search, folder, sort, language, reload) {
        if (!refreshing && !quiet) state = Load.Loading
        quiet = false
        attempt { folders = api.folders() }
        val r = loadOf { api.list(search, folder, 0, sort = sort, language = language) }
        if (r is Load.Ok) { items.clear(); items.addAll(r.value.documents); total = r.value.total; languages = r.value.languages }
        state = when (r) { is Load.Ok -> Load.Ok(items.toList()); is Load.Err -> r; Load.Loading -> Load.Loading }
        refreshing = false
    }
    fun loadMore() {
        if (loadingMore || items.size >= total) return
        loadingMore = true
        scope.launch {
            attempt { api.list(search, folder, items.size, sort = sort, language = language) }
                .onSuccess { items.addAll(it.documents.filter { d -> items.none { e -> e.id == d.id } }); total = it.total; state = Load.Ok(items.toList()) }
                .onFailure { say(it.userText()) }
            loadingMore = false
        }
    }
    fun open(d: DocItem) {
        marks.opened(d.id)
        onOpen(d.id)
    }
    fun trashDoc(d: DocItem, checked: Boolean = false) {
        scope.launch {
            try {
                if (!checked) {
                    val warn = attempt { api.wikiLinks(d.id).deleteWarning() }.getOrNull()
                    if (warn != null) { trashWarn = d to warn; return@launch }
                }
                api.trash(d.id)
                reload++
                if (snack.trashUndo("Document moved to Trash", "documents")) {
                    api.untrash(d.id); reload++
                }
            } catch (e: CancellationException) { throw e } catch (e: Exception) { say(e.userText()) }
        }
    }
    fun bulkDelete() = scope.launch {
        val ids = selected.toList()
        var done = 0
        var failed = 0
        ids.forEach { id -> attempt { api.trash(id) }.onSuccess { done++ }.onFailure { failed++ } }
        exitSelect(); reload++
        snack.showSnackbar(if (failed > 0) "Deleted $done · $failed failed" else "Deleted $done document${if (done != 1) "s" else ""}")
    }
    fun bulkExport() = scope.launch {
        try {
            val f = DocExport.postToCache(context, ctx.container.api, "/api/documents/export-zip",
                buildJsonObject { put("ids", JsonArray(selected.map(::JsonPrimitive))) }, "documents.zip")
            exitSelect()
            shareFile(context, f, "application/zip")
        } catch (e: CancellationException) { throw e } catch (e: Exception) { say("Export failed: ${e.userText()}") }
    }
    fun copyToChat(ids: List<String>, sessionId: String?) = scope.launch {
        try {
            val sid = sessionId ?: newChat(ctx)
            val taken = attempt { ctx.container.api.get("/api/documents/$sid").parsed { DocLogic.sessionTitles(it) } }.getOrDefault(emptySet()).toMutableSet()
            var done = 0
            var failed = 0
            ids.forEach { id ->
                attempt {
                    val src = api.get(id)
                    val title = DocText.uniqueTitle(src.title, taken).also { taken += it }
                    api.copyToChat(src, sid, title)
                }.onSuccess { done++ }.onFailure { failed++ }
            }
            exitSelect()
            snack.showSnackbar(if (failed > 0) "Copied $done to the chat · $failed failed" else "Copied $done document${if (done != 1) "s" else ""} to the chat")
            ctx.openChat(sid)
        } catch (e: CancellationException) { throw e } catch (e: Exception) { say("Could not start a chat") }
    }
    fun workInChat(d: DocItem, sessionId: String?) = scope.launch {
        try {
            val sid = sessionId ?: newChat(ctx)
            api.setSession(d.id, sid)
            snack.showSnackbar(if (sessionId == null) "Document moved to a new chat" else "Document moved to this chat")
            ctx.openChat(sid)
        } catch (e: CancellationException) { throw e } catch (e: Exception) { say("Could not move the document to the chat") }
    }
    fun create() {
        scope.launch {
            attempt { api.create("Untitled", "markdown", "", imported = false) }
                .onSuccess { doc ->
                    if (folder != null && folder != "unfiled") attempt { api.moveDocs(listOf(doc.id), folder) }
                    reload++; onOpen(doc.id)
                }
                .onFailure { say("Failed to create document") }
        }
    }
    fun export(d: DocItem, format: String) = scope.launch {
        try {
            val full = api.get(d.id)
            val base = DocExport.baseName(full.title)
            val file = when (format) {
                "original" -> DocExport.cacheText(context, DocKinds.exportName(full.title, full.language, full.content), DocExport.withoutMarker(full.content))
                "md" -> DocExport.cacheText(context, "$base.md", if (DocKinds.isHtml(full.language)) DocExport.htmlToMarkdown(full.content) else DocExport.withoutMarker(full.content))
                "txt" -> DocExport.cacheText(context, "$base.txt", if (DocKinds.isHtml(full.language)) DocText.stripTags(full.content) else DocExport.withoutMarker(full.content))
                else -> {
                    val hasOriginal = DocKinds.pdfUploadId(full.content) != null || full.content.contains("<!-- docx_source")
                    when {
                        format == "pdf" && DocKinds.pdfUploadId(full.content) != null ->
                            downloadToCache(context, ctx.container.api, "/api/document/${d.id}/export-pdf", emptyMap(), "$base.pdf")
                        hasOriginal -> downloadToCache(context, ctx.container.api, "/api/document/${d.id}/convert-original/$format", emptyMap(), "$base.$format")
                        format == "pdf" -> DocExport.postToCache(context, ctx.container.api, "/api/document/${d.id}/print-pdf",
                            buildJsonObject { put("html", DocExport.bodyHtml(full)); put("page_size", "A4"); put("margin_mm", 20); put("orientation", "portrait") }, "$base.pdf")
                        else -> DocExport.postToCache(context, ctx.container.api, "/api/document/${d.id}/export-docx",
                            buildJsonObject { put("html", DocExport.bodyHtml(full)) }, "$base.docx")
                    }
                }
            }
            shareFile(context, file, mimeFor(file.name))
        } catch (e: CancellationException) { throw e } catch (e: Exception) {
            say(if (format == "original") "Failed to export document" else "Export as ${format.uppercase()} failed: ${e.userText()}")
        }
    }
    fun startTidy() = tidy.start()

    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        val src = uploadSource(context, uri)
        scope.launch {
            importing = 0f
            try {
                val route = DocKinds.importRoute(src.name)
                val doc = if (route != null) {
                    val fields = if (route.endsWith("import-docx") || route.endsWith("import-office")) mapOf("mode" to "rich") else emptyMap()
                    val text = uploadWithProgress(context, ctx.container, route, fields, listOf(src), "file") { s, t ->
                        importing = t?.takeIf { it > 0 }?.let { s.toFloat() / it }
                    }
                    api.parseDoc(text)
                } else {
                    val body = withContext(Dispatchers.IO) {
                        context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: error("Cannot read ${src.name}")
                    }
                    if (body.size > 5_000_000) error("Too big for a text document")
                    val textBody = body.toString(Charsets.UTF_8)
                    if (textBody.contains('\u0000')) error("That file type can't be imported")
                    api.create(src.name.substringBeforeLast('.'), DocKinds.textLanguage(src.name), textBody, imported = true)
                }
                if (folder != null && folder != "unfiled") attempt { api.moveDocs(listOf(doc.id), folder) }
                reload++
                onOpen(doc.id)
            } catch (e: CancellationException) { throw e } catch (e: Exception) { say(e.userText()) } finally { importing = null }
        }
    }

    LoadBox(state, refreshing, { refreshing = true; reload++ }) { loaded ->
        val list = if (newOnly) KnowledgeSeen.newOnly(loaded, marks.marks) { listOf(it.id) } else loaded
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            item(key = "head") {
                SectionHeader("Documents", count = languages.values.sum().takeIf { languages.isNotEmpty() }, action = {
                    GhostButton("Import", onClick = { importer.launch(arrayOf("*/*")) }, icon = FileIcons.Upload, small = true)
                    GhostButton("Create", onClick = ::create, icon = OutisIcons.Plus, small = true)
                })
            }
            item(key = "desc") {
                val filtered = search.isNotBlank() || language != null
                Desc((if (filtered) DocLogic.stats(total, languages, filtered = true) else null)
                    ?: "Tap a document to open it; hold it for more.")
            }
            item(key = "search") {
                SearchField(search, { search = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search titles & content…")
            }
            item(key = "tools") {
                PillRow {
                    Pill("Sort: ${sort.label}", onClick = { sorting = true }, icon = OutisIcons.ChevronDown)
                    if (list.isNotEmpty() || search.isNotBlank()) {
                        Pill("Tidy", onClick = ::startTidy, icon = FileIcons.Sparkle, enabled = !tidy.busy)
                        Pill(if (selecting) "Cancel select" else "Select", selected = selecting, onClick = { if (selecting) exitSelect() else selecting = true }, icon = OutisIcons.Check)
                    }
                    Pill("Templates", onClick = { templates = true }, icon = DocIcons.Template)
                    if (marks.count > 0 || newOnly) Pill("New", selected = newOnly, onClick = { newOnly = !newOnly }, count = marks.count.takeIf { it > 0 })
                }
            }
            if (newOnly) item(key = "new-since") { NewSinceBar(marks.since, marks.count, onMarkAll = { marks.markAll(snack) }) }
            if (tagCounts.isNotEmpty()) item(key = "tags") {
                PillRow {
                    Pill("All tags", selected = tagPick == null, onClick = { if (tagPick != null) search = "" })
                    tagCounts.forEach { (t, n) ->
                        Pill("#$t", selected = tagPick == t, onClick = { search = if (tagPick == t) "" else "#$t" }, count = n, icon = FileIcons.Tag)
                    }
                }
            }
            if (languages.size > 1) item(key = "langs") {
                PillRow {
                    Pill("All", selected = language == null, onClick = { language = null })
                    DocLogic.languageChips(languages).forEach { (key, label, n) ->
                        Pill(label, selected = language == key, onClick = { language = if (language == key) null else key }, count = n)
                    }
                }
            }
            item(key = "folders") {
                PillRow {
                    Pill("All folders", selected = folder == null, onClick = { folder = null })
                    Pill("Unfiled", selected = folder == "unfiled", onClick = { folder = "unfiled" })
                    FolderTree.ordered(folders).forEach { (f, depth) ->
                        Pill((if (depth > 0) "- ".repeat(depth) else "") + f.name, selected = folder == f.id, onClick = { folder = f.id }, icon = FileIcons.Folder, count = f.docCount)
                    }
                    Pill("Folder", onClick = { newFolder = true }, variant = PillVariant.Add, icon = OutisIcons.Plus)
                }
            }
            folder?.let { id -> folders.firstOrNull { it.id == id } }?.let { f ->
                item(key = "folder-actions") {
                    Row(Modifier.padding(horizontal = Space.gutter)) { LinkButton("Folder actions", onClick = { folderActions = f }) }
                }
            }
            if (selecting) item(key = "bulkbar") {
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    val all = list.isNotEmpty() && list.all { it.id in selected }
                    Pill("All", selected = all, onClick = { if (all) selected.clear() else { selected.clear(); selected.addAll(list.map { it.id }) } })
                    Text("${selected.size} selected", style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
                    GhostButton("Actions", onClick = { if (selected.isEmpty()) say("Select documents first") else bulkActions = true }, small = true)
                    DangerButton("Move to Trash", onClick = { confirmBulkDelete = true }, small = true, enabled = selected.isNotEmpty())
                }
            }
            if (selecting && !newOnly && list.size < total) item(key = "bulkmatch") {
                Row(Modifier.padding(horizontal = Space.gutter)) {
                    dev.outis.app.feature.memory.SelectMatchingLink(true, selected.size, total, list.size) {
                        scope.launch {
                            attempt { dev.outis.app.feature.memory.SelectMatching.pick(list.map { it.id }, total, 50) { o, l -> api.list(search, folder, o, limit = l, sort = sort, language = language).documents.map { it.id } } }
                                .onSuccess { selected.clear(); selected.addAll(it) }.onFailure { say(it.userText()) }
                        }
                    }
                }
            }
            tidy.state.running?.let { line ->
                item(key = "tidy") {
                    Column(Modifier.padding(horizontal = Space.gutter)) {
                        LinearProgressIndicator(Modifier.fillMaxWidth())
                        Desc(line)
                    }
                }
            }
            importing?.let { p -> item(key = "importing") { LinearProgressIndicator(progress = { p }, modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) } }
            if (list.isEmpty()) {
                item(key = "empty") {
                    if (newOnly) {
                        if (loaded.size < total) LaunchedEffect(loaded.size) { loadMore() }
                        EmptyState("Nothing new since you last looked", icon = FileIcons.Text, actionLabel = "All documents", onAction = { newOnly = false })
                    } else if (search.isNotBlank() || language != null) {
                        EmptyState("No documents match your search.", icon = FileIcons.Text, actionLabel = "Clear search", onAction = { search = ""; language = null })
                    } else {
                        EmptyState("No documents yet.", icon = FileIcons.Text, actionLabel = "Create a document", onAction = ::create)
                    }
                }
            } else {
                item(key = "gap") { Box(Modifier.padding(top = Space.sm)) }
                cardItems(list, key = { it.id }) { d ->
                    val isSel = d.id in selected
                    val mark = marks[d.id]
                    Column {
                        ListRow(
                            title = d.title,
                            subtitle = DocLogic.subtitle(d),
                            icon = if (d.language == "pdf") FileIcons.Pdf else FileIcons.Text,
                            meta = d.updatedAt?.let { dev.outis.app.core.ui.DateText.isoDate(it) },
                            selected = isSel,
                            divider = d != list.last(),
                            leading = if (selecting) ({ SelBox(isSel) }) else null,
                            trailing = {
                                SeenBadge(mark)
                                if (!selecting) OutisIconButton(FileIcons.MoreVert, contentDescription = "More actions", onClick = { actions = d })
                            },
                            onClick = { if (selecting) { if (isSel) selected.remove(d.id) else selected.add(d.id) } else open(d) },
                            onLongClick = { if (!selecting) { selecting = true; selected.add(d.id) } else actions = d },
                        )
                        if (mark?.isChanged == true) SeenDiffBlock(mark.diff, Modifier.padding(horizontal = Space.md, vertical = Space.xs))
                    }
                }
                if (loaded.size < total) item(key = "more") {
                    LaunchedEffect(loaded.size) { loadMore() }
                    LinearProgressIndicator(Modifier.fillMaxWidth().padding(Space.gutter))
                }
            }
        }
    }

    actions?.let { d ->
        ActionSheet(d.title, buildList {
            add(SheetAction("Open", FileIcons.File) { open(d) })
            if (d.sessionId != null) add(SheetAction("Open in its chat", OutisIcons.Chat) { ctx.openChat(d.sessionId) })
            add(SheetAction("Work on it in chat", OutisIcons.Chat) { chatPick = ChatPick.Work(d) })
            add(SheetAction("Open in new chat", OutisIcons.Plus) { workInChat(d, null) })
            add(SheetAction("Rename", FileIcons.Edit) { renamingDoc = d })
            add(SheetAction("Move to folder", FileIcons.Folder) { moving = listOf(d.id) })
            add(SheetAction("Tags", FileIcons.Tag) { tagging = d })
            add(SheetAction("Send to wiki", FileIcons.Share) { scope.launch { sendToWiki(api, snack, d.id) { ctx.openFeature("notes", it.path) } } })
            add(SheetAction("Export", FileIcons.Download) { exporting = d })
            add(SheetAction("Select", DocIcons.Select) { selecting = true; selected.add(d.id) })
            add(SheetAction("Move to Trash", FileIcons.Trash, danger = true) { trashDoc(d) })
        }, onDismiss = { actions = null })
    }
    exporting?.let { d ->
        ActionSheet("Export", listOf(
            SheetAction("Original format", FileIcons.File) { export(d, "original") },
            SheetAction("Markdown (.md)", FileIcons.Text) { export(d, "md") },
            SheetAction("Plain text (.txt)", FileIcons.Text) { export(d, "txt") },
            SheetAction("PDF", FileIcons.Pdf) { export(d, "pdf") },
            SheetAction("Word (.docx)", FileIcons.Text) { export(d, "docx") },
        ), onDismiss = { exporting = null })
    }
    if (bulkActions) {
        ActionSheet("${selected.size} selected", listOf(
            SheetAction("Copy to chat", OutisIcons.Chat) { chatPick = ChatPick.Copy(selected.toList()) },
            SheetAction("Export", FileIcons.Download) { bulkExport() },
            SheetAction("Move to folder…", FileIcons.Folder) { bulkMove = true },
        ), onDismiss = { bulkActions = false })
    }
    if (confirmBulkDelete) {
        val n = selected.size
        OutisDialog(
            onDismiss = { confirmBulkDelete = false },
            title = "Move to Trash",
            text = { Text("Move $n document${if (n != 1) "s" else ""} to the Trash?" + (bulkWarn?.let { "\n\n$it" } ?: "")) },
            confirmButton = { DangerButton("Move to Trash", onClick = { confirmBulkDelete = false; bulkDelete() }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { confirmBulkDelete = false }, small = true) },
        )
    }
    trashWarn?.let { (d, warn) ->
        OutisDialog(
            onDismiss = { trashWarn = null },
            title = "Move to Trash",
            text = { Text("Move \"${d.title}\" to the Trash?\n\n$warn") },
            confirmButton = { DangerButton("Move to Trash", onClick = { trashWarn = null; trashDoc(d, checked = true) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { trashWarn = null }, small = true) },
        )
    }
    chatPick?.let { p ->
        ChatPickerSheet(ctx, title = if (p is ChatPick.Copy) "Copy to chat" else "Work on it in chat", onDismiss = { chatPick = null }) { sid ->
            chatPick = null
            when (p) { is ChatPick.Copy -> copyToChat(p.ids, sid); is ChatPick.Work -> workInChat(p.doc, sid) }
        }
    }
    if (templates) TemplatesSheet(api, onDismiss = { templates = false }) { doc -> templates = false; reload++; onOpen(doc.id) }
    if (bulkMove) BulkMoveSheet(api, folders, search, ids = if (selecting) selected.toList() else emptyList(), onDismiss = { bulkMove = false }, snack = snack) { exitSelect(); reload++ }
    tidy.state.result?.let { run ->
        HousekeepingRunSheet(ctx.container.api, run, onClose = { tidy.state.result = null; reload++ },
            onOpenAutomations = { ctx.openFeature("automations", it) }, onUndone = { reload++ }, onMessage = ::say)
    }
    if (sorting) {
        ActionSheet("Sort", DocSort.entries.map { s -> SheetAction(s.label, if (s == sort) OutisIcons.Check else null) { sort = s } }, onDismiss = { sorting = false })
    }
    folderActions?.let { f ->
        ActionSheet(f.name, listOf(
            SheetAction("Rename folder", FileIcons.Edit) { renamingFolder = f },
            SheetAction("Delete folder", FileIcons.Trash, danger = true) { deletingFolder = f },
        ), onDismiss = { folderActions = null })
    }
    deletingFolder?.let { f ->
        OutisDialog(
            onDismiss = { deletingFolder = null },
            title = "Delete folder",
            text = { Text("Delete \"${f.name}\"? Its documents go to the Trash.") },
            confirmButton = {
                DangerButton("Delete", onClick = {
                    deletingFolder = null
                    scope.launch {
                        attempt { api.deleteFolder(f.id) }
                            .onSuccess { if (folder == f.id) folder = null; reload++; snack.showSnackbar("Folder deleted; its documents are in Trash") }
                            .onFailure { say(it.userText()) }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", onClick = { deletingFolder = null }, small = true) },
        )
    }
    moving?.let { ids ->
        val one = ids.singleOrNull()?.let { id -> items.firstOrNull { it.id == id } }
        fun moveTo(target: String?) {
            moving = null
            scope.launch { attempt { api.moveDocs(ids, target) }.onSuccess { if (ids.size > 1) exitSelect() }.onFailure { say(it.userText()) }; reload++ }
        }
        OutisSheetList("Move to folder", onDismiss = { moving = null }) {
            ListRow("Unfiled", icon = FileIcons.Folder, divider = true, onClick = { moveTo(null) })
            FolderTree.ordered(folders).forEach { (f, depth) ->
                ListRow("- ".repeat(depth) + f.name, icon = FileIcons.Folder, selected = one?.folderId == f.id, divider = true, onClick = { moveTo(f.id) })
            }
        }
    }
    tagging?.let { d ->
        TagsDialog(d.tags, onDismiss = { tagging = null }) { tags ->
            tagging = null
            scope.launch {
                val before = d.tags
                attempt { api.setTags(d.id, tags) }
                    .onSuccess {
                        reload++
                        if (snack.showSnackbar("Tags saved", actionLabel = "Undo") == SnackbarResult.ActionPerformed) {
                            attempt { api.setTags(d.id, before) }; reload++
                        }
                    }
                    .onFailure { say(it.userText()) }
            }
        }
    }
    if (newFolder) {
        NameDialog("New folder", "", confirm = "Create", onDismiss = { newFolder = false }) { name ->
            newFolder = false
            val parent = folder?.takeIf { it != "unfiled" }
            scope.launch { attempt { api.createFolder(name, parent) }.onFailure { say(it.userText()) }; reload++ }
        }
    }
    renamingFolder?.let { f ->
        NameDialog("Rename folder", f.name, confirm = "Rename", onDismiss = { renamingFolder = null }) { name ->
            renamingFolder = null
            scope.launch { attempt { api.renameFolder(f.id, name) }.onFailure { say(it.userText()) }; reload++ }
        }
    }
    renamingDoc?.let { d ->
        NameDialog("Rename", d.title, confirm = "Rename", onDismiss = { renamingDoc = null }) { name ->
            renamingDoc = null
            scope.launch { attempt { api.rename(d.id, name) }.onFailure { say(it.userText()) }; reload++ }
        }
    }
}

/** A selection checkbox, as CheckRow draws it (the row's tap toggles it). */
@Composable
private fun SelBox(checked: Boolean) {
    val c = MaterialTheme.colorScheme
    androidx.compose.material3.Checkbox(checked = checked, onCheckedChange = null,
        colors = androidx.compose.material3.CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.card))
}

private sealed interface ChatPick {
    data class Copy(val ids: List<String>) : ChatPick
    data class Work(val doc: DocItem) : ChatPick
}

/** Tidy: checking, the preview to confirm, the run in progress. */

/** Bulk tidy documents > Move to folder: form, Preview (dry run), Move, then the result with Undo (data/bulkTidy.js:336). */
@Composable
private fun BulkMoveSheet(api: LibraryApi, folders: List<DocFolder>, search: String, ids: List<String>, onDismiss: () -> Unit, snack: SnackbarHostState, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var q by remember { mutableStateOf(search) }
    var from by remember { mutableStateOf("") }
    var to by remember { mutableStateOf("") }
    var preview by remember { mutableStateOf<BulkReport?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val names = remember(folders) { folders.map { it.name }.filter { it.isNotBlank() }.distinct().sorted() }
    fun args(): String? = when {
        to.isBlank() -> "Name the folder to move the documents into."
        ids.isEmpty() && q.isBlank() && from.isBlank() -> "Pick the documents: a search or a folder."
        else -> null
    }
    OutisSheet(onDismiss = onDismiss, title = "Move to folder", subtitle = "Preview first; every change can be undone.", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            val p = preview
            if (p == null) {
                if (ids.isNotEmpty()) Text("${ids.size} selected document${if (ids.size != 1) "s" else ""}.", style = MaterialTheme.typography.bodySmall)
                else {
                    OutisTextField(q, { q = it }, Modifier.fillMaxWidth(), label = "Search", placeholder = "Words in the title or text")
                    Text("From folder", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                    PillRow(contentPadding = PaddingValues()) {
                        Pill("Any folder", selected = from.isEmpty(), onClick = { from = "" })
                        names.forEach { n -> Pill(n, selected = from == n, onClick = { from = n }) }
                    }
                }
                OutisTextField(to, { to = it }, Modifier.fillMaxWidth(), label = "Into folder", placeholder = "Folder name (made if missing)")
                PillRow(contentPadding = PaddingValues()) { names.forEach { n -> Pill(n, selected = to == n, onClick = { to = n }) } }
                Text(error ?: "Preview first: nothing changes until you confirm.", style = MaterialTheme.typography.bodySmall,
                    color = if (error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted)
                PrimaryButton("Preview", loading = busy, onClick = {
                    error = args(); if (error != null) return@PrimaryButton
                    busy = true
                    scope.launch {
                        attempt { api.bulkMove(ids, q, from, to.trim(), dryRun = true) }.onSuccess { preview = it.report }.onFailure { error = it.userText() }
                        busy = false
                    }
                })
            } else {
                val n = p.changed.size
                Text(if (n > 0) "Move to folder: $n document${if (n != 1) "s" else ""} would change" else "Nothing would change", style = MaterialTheme.typography.titleSmall)
                if (n == 0) Text("No match for that selection.", style = MaterialTheme.typography.bodySmall)
                p.changed.take(50).forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
                if (n > 50) Text("… and ${n - 50} more", style = MaterialTheme.typography.bodySmall)
                if (p.skipped.isNotEmpty()) Text("Skipped ${p.skipped.size}: ${p.skipped.take(5).joinToString("; ")}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Back", onClick = { preview = null })
                    PrimaryButton("Move", enabled = n > 0, loading = busy, onClick = {
                        busy = true
                        scope.launch {
                            try {
                                val out = api.bulkMove(ids, q, from, to.trim(), dryRun = false).report
                                onDismiss(); onDone()
                                val count = out.changed.size
                                val runId = out.runId
                                val r = snack.showSnackbar(if (count > 0) "Moved $count document${if (count != 1) "s" else ""}" else "Nothing changed",
                                    actionLabel = if (runId != null) "Undo" else null, duration = SnackbarDuration.Long)
                                if (r == SnackbarResult.ActionPerformed && runId != null) {
                                    val u = api.bulkUndo(runId)
                                    onDone()
                                    snack.showSnackbar("Undone: ${u.undone} document${if (u.undone != 1) "s" else ""} put back" +
                                        if (u.conflicts > 0) "; ${u.conflicts} changed again since and were left as they are." else "")
                                }
                            } catch (e: CancellationException) { throw e } catch (e: Exception) { error = e.userText(); busy = false }
                        }
                    })
                }
            }
        }
    }
}

/** A titled sheet of rows (pickers). */
@Composable
private fun OutisSheetList(title: String, onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    dev.outis.app.core.ui.components.OutisSheet(onDismiss = onDismiss, title = title, content = content)
}

/** Tags as removable pills plus an Add field (the web's editTags, documents/library.js:945). */
@Composable
private fun TagsDialog(initial: List<String>, onDismiss: () -> Unit, onSave: (List<String>) -> Unit) {
    var tags by remember { mutableStateOf(initial) }
    var draft by remember { mutableStateOf("") }
    fun add() { DocLogic.cleanTag(draft)?.let { t -> if (t !in tags) tags = tags + t }; draft = "" }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Document tags",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (tags.isEmpty()) Text("No tags yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    tags.forEach { t -> Pill("#$t", variant = PillVariant.Input, onRemove = { tags = tags - t }) }
                }
                OutisTextField(draft, { draft = it }, placeholder = "New tag", modifier = Modifier.fillMaxWidth(),
                    trailing = { OutisIconButton(OutisIcons.Plus, contentDescription = "Add tag", onClick = ::add, enabled = draft.isNotBlank()) })
            }
        },
        confirmButton = { PrimaryButton("Save", onClick = { add(); onSave(tags) }, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** Flat folder list -> depth-first order with depth (children under parents, by sort_order then name). */
object FolderTree {
    fun ordered(all: List<DocFolder>): List<Pair<DocFolder, Int>> {
        val ids = all.map { it.id }.toSet()
        val byParent = all.groupBy { f -> f.parentId?.takeIf { it in ids } }
        val out = mutableListOf<Pair<DocFolder, Int>>()
        val seen = HashSet<String>()
        fun walk(parent: String?, depth: Int) {
            byParent[parent].orEmpty().sortedWith(compareBy({ !it.pinned }, { it.sortOrder }, { it.name.lowercase() })).forEach { f ->
                if (seen.add(f.id)) { out += f to depth; walk(f.id, depth + 1) }
            }
        }
        walk(null, 0)
        return out
    }
}

// ── Archive ─────────────────────────────────────────────────────

/**
 * The one archive list (`GET /api/archive`): kind chips as served, Restore with Undo, Move to Trash with Undo.
 * The Archive tab of the Archive & Trash window (feature/trash/TrashFeature.kt).
 */
@Composable
fun ArchivePane(ctx: FeatureContext, snack: SnackbarHostState, startKind: String?) {
    val api = remember { ArchiveApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    var query by rememberSaveable { mutableStateOf("") }
    var kind by rememberSaveable(startKind) { mutableStateOf(startKind) }
    var acting by remember { mutableStateOf<ArchiveItem?>(null) }

    val state = rememberLoad { api.list() }
    fun open(e: ArchiveItem) = when (val t = ArchiveLogic.target(e)) {
        is ArchiveTarget.Chat -> ctx.openChat(t.id)
        is ArchiveTarget.Feature -> ctx.openFeature(t.key, t.arg)
    }
    fun restore(e: ArchiveItem) = scope.launch {
        try {
            api.restore(e.kind, e.id)
            state.reload()
            if (snack.showSnackbar("Restored \"${e.title}\"", actionLabel = "Undo", duration = SnackbarDuration.Long) == SnackbarResult.ActionPerformed) {
                api.archive(e.kind, e.id); state.reload()
            }
        } catch (x: CancellationException) { throw x } catch (x: Exception) { snack.showSnackbar(x.userText()) }
    }
    fun delete(e: ArchiveItem) = scope.launch {
        try {
            val ref = api.trash(e.kind, e.id)
            state.reload()
            if (snack.undoTrash("${ArchiveLogic.noun(e.kind)} moved to Trash", ref) { api.undoTrash(it) }) state.reload()
        } catch (x: CancellationException) { throw x } catch (x: Exception) { snack.showSnackbar(x.userText()) }
    }

    LoadBox(state.state, state.refreshing, { state.refresh() }) { list ->
        val all = list.items
        val chips = ArchiveLogic.chips(list, query)
        val rows = ArchiveLogic.visible(all, kind, query)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            item(key = "head") { SectionHeader("Archive", count = list.total.takeIf { it > 0 }) }
            item(key = "desc") { Desc("Archived items, newest first. Restore brings an item back with its parked work.") }
            item(key = "search") {
                SearchField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search archive…")
            }
            item(key = "chips") {
                PillRow {
                    Pill("All", selected = kind == null, onClick = { kind = null }, count = chips.sumOf { it.count })
                    for (k in chips) Pill(k.label, selected = kind == k.key, onClick = { kind = k.key }, count = k.count.takeIf { it > 0 })
                }
            }
            if (rows.isEmpty()) {
                item(key = "empty") {
                    if (all.isEmpty()) EmptyState("Nothing archived yet.", icon = FileIcons.Archive)
                    else EmptyState("Nothing archived matches.", icon = FileIcons.Archive, actionLabel = "Clear search", onAction = { query = ""; kind = null })
                }
            } else {
                item(key = "gap") { Box(Modifier.padding(top = Space.sm)) }
                cardItems(rows, key = { "${it.kind}:${it.id}" }) { e ->
                    ListRow(
                        title = e.title,
                        subtitle = ArchiveLogic.meta(e, { TrashLogic.whenText(it) }),
                        icon = archiveKindIcon(e.kind),
                        divider = e != rows.last(),
                        trailing = { GhostButton("Restore", onClick = { restore(e) }, small = true) },
                        onClick = { open(e) },
                        onLongClick = { acting = e },
                    )
                }
            }
        }
    }
    acting?.let { e ->
        ActionSheet(e.title, listOf(
            SheetAction("Open", archiveKindIcon(e.kind)) { open(e) },
            SheetAction("Restore", FileIcons.Archive) { restore(e) },
            SheetAction("Move to Trash", FileIcons.Trash, danger = true) { delete(e) },
        ), onDismiss = { acting = null })
    }
}

private fun archiveKindIcon(kind: String) = when (kind) {
    "chats" -> OutisIcons.Chat
    "projects" -> OutisIcons.Projects
    "research" -> OutisIcons.Research
    "entities" -> OutisIcons.Entities
    "memories" -> OutisIcons.Memory
    else -> FileIcons.Archive
}

// ── Versions, compare, review ───────────────────────────────────

@Composable
private fun VersionsScreen(api: LibraryApi, id: String, onBack: () -> Unit, onCompare: (Int) -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var naming by remember { mutableStateOf<DocVersion?>(null) }
    var acting by remember { mutableStateOf<DocVersion?>(null) }
    val state = rememberLoad { api.versions(id) }
    Scaffold(containerColor = MaterialTheme.colorScheme.background, topBar = { OutisTopBar("Versions", onBack = onBack) }, snackbarHost = { OutisSnackbarHost(snack) }) { pad ->
        LoadBox(state.state, state.refreshing, { state.refresh() }, modifier = Modifier.padding(pad)) { list ->
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.md)) {
                if (list.isEmpty()) item { EmptyState("No versions.", icon = FileIcons.History) }
                else {
                    item { SectionHeader("History", count = list.size) }
                    item { Desc("Tap a version to compare it with now; hold it to name it (named versions are kept as checkpoints).") }
                    cardItems(list, key = { it.number }) { v ->
                        ListRow(
                            title = "v${v.number}" + (v.summary?.let { " · $it" } ?: ""),
                            subtitle = listOfNotNull(v.createdAt?.let { dev.outis.app.core.ui.DateText.isoDateTime(it) }, v.source).joinToString(" · "),
                            icon = FileIcons.History,
                            trailing = { OutisIconButton(FileIcons.MoreVert, contentDescription = "More actions", onClick = { acting = v }) },
                            divider = v != list.last(),
                            onClick = { onCompare(v.number) },
                            onLongClick = { acting = v },
                        )
                    }
                }
            }
        }
    }
    acting?.let { v ->
        ActionSheet("v${v.number}", listOf(
            SheetAction("Compare with now", DocIcons.Review) { onCompare(v.number) },
            SheetAction("Name this version", FileIcons.Edit) { naming = v },
        ), onDismiss = { acting = null })
    }
    naming?.let { v ->
        NameDialog("Name this version", v.summary.orEmpty(), onDismiss = { naming = null }) { name ->
            naming = null
            scope.launch { attempt { api.nameVersion(id, v.number, name) }.onSuccess { state.reload() }.onFailure { snack.showSnackbar(it.userText()) } }
        }
    }
}

/** Version vs current, line diff (read-only), with Restore and Review changes (accept / reject each change). */
@Composable
private fun CompareScreen(api: LibraryApi, id: String, number: Int, onBack: () -> Unit, onReview: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var restoring by remember { mutableStateOf(false) }
    val state = rememberLoad {
        val v = api.version(id, number)
        val cur = api.get(id)
        withContext(Dispatchers.Default) { LineDiff.diff(v.content.orEmpty(), cur.content) }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { OutisTopBar("v$number vs now", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Restore v$number", loading = restoring, onClick = {
                    restoring = true
                    scope.launch {
                        attempt { api.restore(id, number) }
                            .onSuccess { onBack() }
                            .onFailure { snack.showSnackbar(it.userText()) }
                        restoring = false
                    }
                })
                GhostButton("Review changes", onClick = onReview, icon = DocIcons.Review)
            }
            when (val s = state.state) {
                Load.Loading -> LoadingState(Modifier.fillMaxSize())
                is Load.Err -> ErrorState(s.message, onRetry = { state.reload() })
                is Load.Ok -> {
                    val lines = s.value
                    if (lines == null) EmptyState("Too large to compare on the phone.", body = "Restore still works.")
                    else {
                        val (added, removed) = LineDiff.counts(lines)
                        SectionHeader("+$added  -$removed lines since v$number")
                        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                            cardItems(List(lines.size) { it }) { i -> DiffLine(lines[i].op, lines[i].text) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DiffLine(op: LineDiff.Op, text: String) {
    val (prefix, color) = when (op) {
        LineDiff.Op.ADDED -> "+ " to MaterialTheme.colorScheme.success
        LineDiff.Op.REMOVED -> "- " to MaterialTheme.colorScheme.error
        LineDiff.Op.SAME -> "  " to MaterialTheme.colorScheme.muted
    }
    Text(prefix + text, color = color, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall,
        modifier = Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.xxs))
}

/**
 * Compare changes (documents/index.js:8874 `doc-diff-toggle-btn`, enterDiffMode): the previous version (or v[number]) against
 * now, one card per change with Accept / Reject, Accept all / Reject all; Save writes the reviewed text.
 */
@Composable
private fun ReviewScreen(api: LibraryApi, id: String, number: Int?, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val rejected = remember { mutableStateListOf<Int>() }
    val decided = remember { mutableStateListOf<Int>() }
    var saving by remember { mutableStateOf(false) }
    var label by remember { mutableStateOf("") }
    val state = rememberLoad {
        val cur = api.get(id)
        val n = number ?: api.versions(id).getOrNull(1)?.number ?: error("No previous version to compare")
        label = "v$n"
        val old = api.version(id, n).content.orEmpty()
        if (old == cur.content) error("No changes from the previous version")
        cur to withContext(Dispatchers.Default) { DocText.parts(old, cur.content) }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { OutisTopBar("Compare changes", subtitle = if (label.isNotEmpty()) "$label vs now" else null, onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        when (val s = state.state) {
            Load.Loading -> LoadingState(Modifier.padding(pad).fillMaxSize())
            is Load.Err -> Box(Modifier.padding(pad)) { ErrorState(s.message, onRetry = { state.reload() }) }
            is Load.Ok -> {
                val (doc, parts) = s.value
                if (parts == null) Box(Modifier.padding(pad)) { EmptyState("Too large to review on the phone.") }
                else {
                    val hunks = parts.filterIsInstance<DocText.Part.Change>().map { it.hunk }
                    LazyColumn(Modifier.padding(pad).fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                        item {
                            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm),
                                verticalAlignment = Alignment.CenterVertically) {
                                GhostButton("Accept all", onClick = { rejected.clear(); decided.clear(); decided.addAll(hunks.map { it.index }) }, small = true)
                                GhostButton("Reject all", onClick = { rejected.clear(); rejected.addAll(hunks.map { it.index }); decided.clear(); decided.addAll(hunks.map { it.index }) }, small = true)
                                Box(Modifier.weight(1f))
                                PrimaryButton("Save", loading = saving, enabled = rejected.isNotEmpty(), small = true, onClick = {
                                    saving = true
                                    scope.launch {
                                        try {
                                            api.save(id, DocText.apply(parts, rejected.toSet()), doc.revision, summary = "Reviewed changes")
                                            onBack()
                                        } catch (e: CancellationException) { throw e } catch (e: EditConflict) {
                                            snack.showSnackbar("Changed elsewhere; reload and review again"); state.reload()
                                        } catch (e: Exception) { snack.showSnackbar(e.userText()) }
                                        saving = false
                                    }
                                })
                            }
                        }
                        item { Desc("${hunks.size} change${if (hunks.size != 1) "s" else ""}. Rejected changes go back to $label; accepted ones stay.") }
                        hunks.forEach { h ->
                            item(key = "h${h.index}") {
                                val rej = h.index in rejected
                                val done = h.index in decided
                                OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
                                    h.removed.forEach { DiffLine(LineDiff.Op.REMOVED, it) }
                                    h.added.forEach { DiffLine(LineDiff.Op.ADDED, it) }
                                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                                        Pill("Accept", selected = done && !rej, onClick = { rejected.remove(h.index); if (!done) decided.add(h.index) }, icon = OutisIcons.Check)
                                        Pill("Reject", selected = rej, onClick = { if (!rej) rejected.add(h.index); if (!done) decided.add(h.index) }, icon = OutisIcons.Cross)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

// ── Comments, links ─────────────────────────────────────────────

@Composable
private fun CommentsScreen(api: LibraryApi, id: String, anchor: CommentAnchor?, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var draft by remember { mutableStateOf("") }
    var replyTo by remember { mutableStateOf<DocComment?>(null) }
    var quote by remember { mutableStateOf(anchor) }
    var showResolved by rememberSaveable { mutableStateOf(false) }
    var deleting by remember { mutableStateOf<DocComment?>(null) }
    val state = rememberLoad { api.comments(id) }
    fun send() {
        val body = draft.trim()
        if (body.isEmpty()) return
        scope.launch {
            val q = quote
            attempt { if (replyTo == null && q != null) api.commentOn(id, body, q.quote, q.offset) else api.comment(id, body, replyTo?.id) }
                .onSuccess { draft = ""; replyTo = null; quote = null; state.reload() }
                .onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { OutisTopBar("Comments", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        bottomBar = {
            Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).imePadding().navigationBarsPadding()
                .padding(horizontal = Space.gutter, vertical = Space.sm)) {
                replyTo?.let { r ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Replying to ${r.author ?: "comment"}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                        LinkButton("Cancel", onClick = { replyTo = null })
                    }
                }
                if (replyTo == null) quote?.let { q ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("On \"${q.quote.take(80)}\"", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 2, modifier = Modifier.weight(1f))
                        LinkButton("Remove", onClick = { quote = null })
                    }
                }
                OutisTextField(draft, { draft = it }, placeholder = if (replyTo == null) "New comment" else "Reply", singleLine = false, maxLines = 4,
                    modifier = Modifier.fillMaxWidth(),
                    trailing = { OutisIconButton(OutisIcons.Send, contentDescription = "Send", onClick = ::send, enabled = draft.isNotBlank()) })
            }
        },
    ) { pad ->
        LoadBox(state.state, state.refreshing, { state.refresh() }, modifier = Modifier.padding(pad)) { r ->
            val (resolved, open) = r.threads.partition { it.status == "resolved" }
            val shown = if (showResolved) open + resolved else open
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                if (r.threads.isEmpty()) item { EmptyState("No comments yet.", body = "Select text in the editor and tap Comment to quote it.", icon = FileIcons.Comment) }
                items(shown, key = { it.id }) { t ->
                    OutisCard(Modifier.fillMaxWidth()) {
                        t.quote?.takeIf { it.isNotBlank() }?.let { Text("\"$it\"", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 3) }
                        if (t.orphaned) Badge("The quoted text is gone", tone = BadgeTone.Warn)
                        CommentBody(t)
                        t.replies.forEach { rep ->
                            Row(Modifier.padding(start = Space.lg, top = Space.sm)) {
                                Column(Modifier.weight(1f)) { CommentBody(rep) }
                                OutisIconButton(FileIcons.Trash, contentDescription = "Delete reply", onClick = { deleting = rep })
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            LinkButton("Reply", onClick = { replyTo = t })
                            LinkButton(if (t.status == "resolved") "Reopen" else "Resolve", onClick = {
                                scope.launch {
                                    attempt { api.setStatus(id, t.id, if (t.status == "resolved") "open" else "resolved") }
                                        .onFailure { snack.showSnackbar(it.userText()) }
                                    state.reload()
                                }
                            })
                            LinkButton("Delete", danger = true, onClick = { deleting = t })
                        }
                    }
                }
                if (resolved.isNotEmpty()) item(key = "toggle") {
                    LinkButton("${if (showResolved) "Hide" else "Show"} resolved (${resolved.size})", onClick = { showResolved = !showResolved })
                }
            }
        }
    }
    deleting?.let { c ->
        OutisDialog(
            onDismiss = { deleting = null },
            title = "Delete comment",
            text = { Text("Delete this comment?") },
            confirmButton = { DangerButton("Delete", onClick = {
                deleting = null
                scope.launch { attempt { api.deleteComment(id, c.id) }.onFailure { snack.showSnackbar(it.userText()) }; state.reload() }
            }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { deleting = null }, small = true) },
        )
    }
}

@Composable
private fun CommentBody(c: DocComment) {
    Text(listOfNotNull(c.author, c.authorKind?.takeIf { it != "user" }, c.createdAt?.let { dev.outis.app.core.ui.DateText.isoDateTime(it) }, "resolved".takeIf { c.status == "resolved" && c.parentId == null }).joinToString(" · "),
        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
    Text(c.body, style = MaterialTheme.typography.bodyMedium)
}

@Composable
private fun LinksScreen(ctx: FeatureContext, api: LibraryApi, id: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var created by remember { mutableStateOf<String?>(null) }
    var mode by remember { mutableIntStateOf(0) }
    var expiry by remember { mutableStateOf<Int?>(null) }
    val state = rememberLoad { api.links(id) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { OutisTopBar("Share links", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        LoadBox(state.state, state.refreshing, { state.refresh() }, modifier = Modifier.padding(pad)) { list ->
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                item {
                    SectionHeader("New link")
                    OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) {
                        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            Text("Anyone with a link can open this document without signing in.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            SegmentedTabs(listOf(TabItem("View"), TabItem("Comment")), mode, { mode = it })
                            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                                DocLogic.EXPIRY.forEach { (days, label) -> Pill(label, selected = expiry == days, onClick = { expiry = days }) }
                            }
                            PrimaryButton("Create link", onClick = {
                                scope.launch {
                                    try {
                                        val l = api.createLink(id, if (mode == 1) "comment" else "view", expiry)
                                        val base = ctx.container.api.baseUrlNow().orEmpty().trimEnd('/')
                                        created = l.path?.let { base + it }
                                        state.reload()
                                    } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.showSnackbar(e.userText()) }
                                }
                            })
                            created?.let { url ->
                                SelectionContainer { Text(url, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall) }
                                Text("Shown once. Send it now.", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                                GhostButton("Share", icon = FileIcons.Share, onClick = {
                                    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, url)
                                    context.startActivity(Intent.createChooser(send, "Share link"))
                                })
                            }
                        }
                    }
                }
                item { SectionHeader("Links", count = list.size) }
                if (list.isEmpty()) item { EmptyState("No links.") }
                cardItems(list, key = { it.id }) { l ->
                    val st = when { l.revoked -> "revoked"; l.expired -> "expired"; else -> "active" }
                    ListRow(
                        title = "${l.mode} link",
                        subtitle = listOfNotNull(st, l.createdAt?.let { "created ${dev.outis.app.core.ui.DateText.isoDate(it)}" }, l.expiresAt?.let { "expires ${dev.outis.app.core.ui.DateText.isoDate(it)}" }, l.lastUsedAt?.let { "used ${dev.outis.app.core.ui.DateText.isoDate(it)}" }).joinToString(" · "),
                        icon = FileIcons.Link,
                        divider = l != list.last(),
                        trailing = {
                            if (!l.revoked && !l.expired) GhostButton("Revoke", small = true, onClick = {
                                scope.launch { attempt { api.revokeLink(id, l.id) }.onFailure { snack.showSnackbar(it.userText()) }; state.reload() }
                            })
                        },
                    )
                }
            }
        }
    }
}

/** Library list text, pure for tests. */
object DocLogic {
    /** Share-link expiry presets: (days or null = never, label) (documents/comments.js:377). */
    val EXPIRY: List<Pair<Int?, String>> = listOf(null to "Never expires", 1 to "1 day", 7 to "7 days", 30 to "30 days", 365 to "1 year")

    /** The stats line (documents/library.js:767-776): "N documents" or "M of N documents"; null before the first load. */
    fun stats(total: Int, languages: Map<String, Int>, filtered: Boolean): String? {
        if (languages.isEmpty()) return null
        val all = languages.values.sum()
        val noun = "document${if (all != 1) "s" else ""}"
        return if (filtered) "$total of $all $noun" else "$all $noun"
    }

    /** Language pills: (key, label, count), largest first. */
    fun languageChips(languages: Map<String, Int>): List<Triple<String, String, Int>> =
        languages.filterValues { it > 0 }.entries.sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key })
            .map { Triple(it.key, languageLabel(it.key), it.value) }

    fun languageLabel(key: String): String = when (key.lowercase()) {
        "markdown" -> "Markdown"
        "richtext" -> "Rich text"
        "pdf" -> "PDF"
        "html" -> "HTML"
        "csv" -> "CSV"
        "json" -> "JSON"
        "text" -> "Text"
        else -> key.replaceFirstChar { it.uppercase() }
    }

    /** Row subtitle: the snippet (or preview) as plain text (no Markdown marks, no heading that repeats the title), then #tags. */
    fun subtitle(d: DocItem): String? {
        val text = plainPreview((d.snippet ?: d.preview).orEmpty(), d.title).take(140)
        val tags = d.tags.joinToString(" ") { "#$it" }
        return listOf(text, tags).filter { it.isNotBlank() }.joinToString("  ").ifBlank { null }
    }

    private val MD_LINE_MARK = Regex("""^\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+\[[ xX]]\s+|[-*+]\s+|\d+[.)]\s+)""")
    private val MD_INLINE = Regex("""(\*\*|__|`|~~)""")
    private val MD_LINK = Regex("""!?\[([^\]]*)]\([^)]*\)""")

    /** A Markdown snippet as one plain line: line marks and emphasis dropped, a first heading equal to [title] skipped. */
    fun plainPreview(md: String, title: String? = null): String {
        val lines = md.lines().map { it.trim() }.filter { it.isNotEmpty() }.toMutableList()
        val first = lines.firstOrNull()
        if (first != null && first.startsWith("#") && first.trimStart('#').trim().equals(title?.trim(), ignoreCase = true)) lines.removeAt(0)
        return lines.joinToString(" ") { l -> MD_INLINE.replace(MD_LINK.replace(MD_LINE_MARK.replace(l, ""), "$1"), "") }.trim()
    }

    /** Tag counts over items' tags, most used first, then by name (chat/itemTags.js `tagCounts`). */
    fun tagCounts(tags: List<List<String>>): List<Pair<String, Int>> =
        tags.flatten().groupingBy { it }.eachCount().entries.sortedWith(compareBy({ -it.value }, { it.key })).map { it.key to it.value }

    /** The tag a search for exactly `#tag` picks (the tag pills' filter), else null. */
    fun tagOfSearch(search: String): String? {
        val s = search.trim()
        return if (s.length > 1 && s.startsWith("#") && s.drop(1).none { it.isWhitespace() || it == '#' }) s.drop(1) else null
    }

    /** A tag as typed: no leading '#', trimmed; null when empty. */
    fun cleanTag(raw: String): String? = raw.trim().removePrefix("#").trim().takeIf { it.isNotEmpty() }

    /** Titles of a chat's documents (`GET /api/documents/{session_id}`, src/documents/routes/documents.py:1334: a bare array). */
    fun sessionTitles(body: String): Set<String> =
        (dev.outis.app.core.network.OutisJson.parseToJsonElement(body) as? JsonArray).orEmpty()
            .mapNotNull { ((it as? JsonObject)?.get("title") as? JsonPrimitive)?.content }.toSet()
}
