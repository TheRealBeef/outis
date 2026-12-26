package dev.outis.app.feature.workspace

import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.Icon
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextOverflow
import coil3.ImageLoader
import coil3.compose.AsyncImage
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.rememberAuthImageLoader
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.clickOrLongPress
import dev.outis.app.feature.workspace.ui.MarkdownEditor
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.Toolbar
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.core.ui.AuthImage
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.toast
import dev.outis.app.feature.gallery.ZoomImage
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.workspace.ui.CenterText
import dev.outis.app.feature.workspace.ui.ErrorBlock
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.PdfPages
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.downloadToUri
import dev.outis.app.feature.workspace.ui.humanSize
import dev.outis.app.feature.workspace.ui.mimeFor
import dev.outis.app.feature.workspace.ui.shareFile
import dev.outis.app.feature.workspace.ui.UploadSource
import dev.outis.app.feature.workspace.ui.saveIntoTree
import dev.outis.app.feature.workspace.ui.treeSources
import dev.outis.app.feature.workspace.ui.uploadSource
import dev.outis.app.feature.workspace.ui.uploadToWorkspace
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import java.io.File

/**
 * Workspace files (src/workspace/routes.py; web static/js/workspace/files.js).
 * `ctx.arg` = a workspace-relative path (`Chats/...`, `Projects/<pid>/...`, `Shared/...`):
 * a folder opens there; a file opens its parent folder and previews the file.
 */
val workspaceFeature = FeatureEntry(
    key = "workspace",
    label = "Workspace",
    icon = OutisIcons.Workspace,
    content = { ctx -> WorkspaceScreen(ctx) },
)

@Composable
fun WorkspaceScreen(ctx: FeatureContext, sessionId: String? = null, title: String = "Workspace") {
    val context = LocalContext.current
    val openChat by dev.outis.app.feature.chat.list.OpenChat.id.collectAsState()
    var rootChat by rememberSaveable { mutableStateOf(sessionId) }
    val pickRoot = sessionId == null
    val api = remember(rootChat) { WorkspaceApi(ctx.container.api, rootChat) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val initial = remember { ctx.arg?.let(WorkspacePath::normalize) }
    var path by rememberSaveable { mutableStateOf(initial ?: "") }
    var pendingFile by remember { mutableStateOf(initial) }
    var listing by remember { mutableStateOf<Load<WsListing>>(Load.Loading) }
    var refreshing by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }
    var preview by remember { mutableStateOf<WsEntry?>(null) }
    var actions by remember { mutableStateOf<WsEntry?>(null) }
    var renaming by remember { mutableStateOf<WsEntry?>(null) }
    var moving by remember { mutableStateOf<WsEntry?>(null) }
    var newFolder by remember { mutableStateOf(false) }
    var upload by remember { mutableStateOf<Pair<String, Float?>?>(null) }
    var zipTarget by remember { mutableStateOf<String?>(null) }
    var saveTarget by remember { mutableStateOf<WsEntry?>(null) }
    var bulkMove by remember { mutableStateOf<List<String>?>(null) }
    var askFor by remember { mutableStateOf<List<String>?>(null) }
    var cleanup by rememberSaveable { mutableStateOf(false) }
    var bulkSave by remember { mutableStateOf<List<WsEntry>?>(null) }
    var searching by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    var everywhere by rememberSaveable { mutableStateOf(true) }
    var fKind by rememberSaveable { mutableStateOf("") }
    var fDays by rememberSaveable { mutableStateOf<Int?>(null) }
    val finding = searching && (query.isNotBlank() || fKind.isNotEmpty() || fDays != null)
    fun endSearch() { searching = false; query = ""; fKind = ""; fDays = null }
    var grid by rememberSaveable { mutableStateOf(false) }
    var sortKey by rememberSaveable { mutableStateOf("name") }
    var sortDesc by rememberSaveable { mutableStateOf(false) }
    var showHidden by rememberSaveable { mutableStateOf(false) }
    var viewSheet by remember { mutableStateOf(false) }
    var trashView by rememberSaveable { mutableStateOf(false) }
    var spaceAt by rememberSaveable { mutableStateOf<String?>(null) }
    val loader = rememberAuthImageLoader(ctx.container)
    LaunchedEffect(rootChat) { if (!pickRoot) return@LaunchedEffect; path = ""; reload++ }
    // "From outside sources" (workspace/files.js:226, 832): marks uploads untrusted.
    var outside by rememberSaveable { mutableStateOf(false) }

    LaunchedEffect(path, reload, finding, query, everywhere, fKind, fDays, showHidden) {
        if (finding) {
            delay(250)
            if (!refreshing) listing = Load.Loading
            listing = loadOf { api.find(query.trim(), under = if (everywhere) "" else path, kind = fKind, days = fDays) }
            refreshing = false
            return@LaunchedEffect
        }
        if (!refreshing) listing = Load.Loading
        var next = loadOf { api.list(path, hidden = showHidden) }
        val pf = pendingFile
        if (next is Load.Err && pf != null && pf == path && path.isNotEmpty()) {
            path = WorkspacePath.parent(pf)
            return@LaunchedEffect
        }
        if (pf != null && next is Load.Ok) {
            next.value.entries.firstOrNull { it.path == pf && !it.isFolder }?.let { preview = it }
            pendingFile = null
        }
        listing = next
        refreshing = false
    }

    fun offerUndo(scope: CoroutineScope, message: String, undo: JsonArray) {
        scope.launch {
            val r = snack.showSnackbar(message, actionLabel = if (undo.isNotEmpty()) "Undo" else null, duration = SnackbarDuration.Long)
            if (r == SnackbarResult.ActionPerformed) {
                dev.outis.app.core.ui.attempt { api.undo(undo) }.onFailure { snack.toast(scope, it.userText()) }
                reload++
            }
        }
    }

    fun act(label: String, block: suspend () -> WsChange) {
        scope.runAction({ snack.toast(scope, it) }) {
            val ch = block()
            reload++
            offerUndo(this, label, ch.undo)
        }
    }

    /** workspace/files.js:844 `_uploadHere`: the files go to this folder; the toast offers "Add to chat" with the chip. */
    fun uploadHere(sources: List<UploadSource>) {
        if (sources.isEmpty()) return
        val folder = path
        val chipChat = openChat
        scope.launch {
            upload = "Uploading ${sources.size} file${if (sources.size == 1) "" else "s"}…" to 0f
            try {
                val out = uploadToWorkspace(context, ctx.container, api.uploadFields(folder, outside, chatId = chipChat), sources) { sent, total ->
                    upload = upload?.first.orEmpty() to total?.takeIf { it > 0 }?.let { sent.toFloat() / it }
                }
                upload = null
                reload++
                val chip = out.chip?.takeIf { chipChat != null && it.paths.isNotEmpty() }
                val r = snack.showSnackbar(out.message(), actionLabel = if (chip != null) "Add to chat" else null, duration = if (chip != null) SnackbarDuration.Long else SnackbarDuration.Short)
                if (r == SnackbarResult.ActionPerformed && chip != null) {
                    dev.outis.app.feature.chat.composer.ComposerRefs.post(chipChat, dev.outis.app.feature.chat.composer.Ref("workspace", chip.refId(), chip.label ?: "${chip.paths.size} workspace items"))
                    snack.showSnackbar("${chip.label ?: "Files"}: added to the next message")
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                snack.toast(scope, e.userText())
            } finally {
                upload = null
                reload++
            }
        }
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        uploadHere(uris.map { uploadSource(context, it) })
    }
    val folderPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree: Uri? ->
        if (tree == null) return@rememberLauncherForActivityResult
        scope.launch {
            val sources = dev.outis.app.core.ui.attempt { treeSources(context, tree) }.getOrElse { snack.toast(scope, it.userText()); return@launch }
            if (sources.isEmpty()) snack.toast(scope, "That folder is empty.") else uploadHere(sources)
        }
    }
    val treeSaver = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree: Uri? ->
        val items = bulkSave ?: return@rememberLauncherForActivityResult
        bulkSave = null
        if (tree == null) return@rememberLauncherForActivityResult
        scope.launch {
            var ok = 0
            items.forEach { e ->
                val saved = dev.outis.app.core.ui.attempt {
                    if (e.isFolder) saveIntoTree(context, ctx.container.api, tree, e.name + ".zip", "application/zip", api.zipPath, api.zipParams(e.path))
                    else saveIntoTree(context, ctx.container.api, tree, e.name, mimeFor(e.name), api.filePath, api.fileParams(e.path, download = true))
                }.getOrDefault(false)
                if (saved) ok++
            }
            snack.showSnackbar(if (ok == items.size) "Saved $ok item${if (ok == 1) "" else "s"}" else "Saved $ok of ${items.size}")
        }
    }

    val zipSaver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri ->
        val target = zipTarget ?: return@rememberLauncherForActivityResult
        zipTarget = null
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            dev.outis.app.core.ui.attempt { downloadToUri(context, ctx.container.api, api.zipPath, api.zipParams(target), uri) }
                .onSuccess { snack.showSnackbar("Saved zip") }
                .onFailure { snack.toast(scope, it.userText()) }
        }
    }
    val fileSaver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri ->
        val e = saveTarget ?: return@rememberLauncherForActivityResult
        saveTarget = null
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            dev.outis.app.core.ui.attempt { downloadToUri(context, ctx.container.api, api.filePath, api.fileParams(e.path, download = true), uri) }
                .onSuccess { snack.showSnackbar("Saved ${e.name}") }
                .onFailure { snack.toast(scope, it.userText()) }
        }
    }

    fun share(e: WsEntry) {
        scope.launch {
            dev.outis.app.core.ui.attempt {
                val f = downloadToCache(context, ctx.container.api, api.filePath, api.fileParams(e.path, download = true), e.name)
                shareFile(context, f, mimeFor(e.name))
            }.onFailure { snack.toast(scope, it.userText()) }
        }
    }

    /**
     * Ask the agent about these (workspace/files.js:623 `_ask`): the server's chip goes into the composer of this chat
     * (`chat_id`, refused when that chat works in another folder) or of a new chat.
     */
    fun askAgent(paths: List<String>, newChat: Boolean) {
        val target = if (newChat) null else openChat
        scope.launch {
            try {
                val chip = api.askAgent(paths, chatId = target).chip ?: error("The server sent no file reference")
                if (chip.paths.isEmpty()) error("Could not hand these to the agent")
                dev.outis.app.feature.chat.composer.ComposerRefs.post(target, dev.outis.app.feature.chat.composer.Ref("workspace", chip.refId(), chip.label ?: "${chip.paths.size} workspace items"))
                ctx.openChat(target)
                snack.toast(scope, "${chip.label ?: "Files"}: added to the next message", long = false)
            } catch (ex: kotlinx.coroutines.CancellationException) {
                throw ex
            } catch (ex: Exception) {
                snack.toast(scope, ex.userText())
            }
        }
    }

    /** Read and file into Library/Wiki (workspace/files.js:612 `_fileIntoLibrary`): import, then an Organise run on them. */
    fun fileIntoLibrary(paths: List<String>) {
        scope.launch {
            try {
                val (res, ch) = api.fileIntoLibrary(paths)
                val n = res.documents.size
                when {
                    n == 0 -> snack.toast(scope, if (res.skipped.isNotEmpty()) "Nothing readable to file" else "Nothing to file")
                    res.error != null -> offerUndo(this, "$n added to the Library; filing did not start: ${res.error}", ch.undo)
                    else -> snack.showSnackbar("$n added to the Library; filing them into the Library / Wiki (each change has its Undo)", duration = SnackbarDuration.Long)
                }
            } catch (ex: kotlinx.coroutines.CancellationException) {
                throw ex
            } catch (ex: Exception) {
                snack.toast(scope, ex.userText())
            }
        }
    }

    /** Add to Library for files and folders, one or many, with Undo (workspace/files.js:508, 600-610). */
    fun toLibrary(paths: List<String>) {
        scope.launch {
            try {
                val (res, ch) = api.toLibrary(paths)
                offerUndo(this, res.message(), ch.undo)
            } catch (ex: kotlinx.coroutines.CancellationException) {
                throw ex
            } catch (ex: Exception) {
                snack.toast(scope, ex.userText())
            }
        }
    }

    var selecting by rememberSaveable { mutableStateOf(false) }
    var selected by remember { mutableStateOf<Set<String>>(emptySet()) }
    fun endSelect() { selecting = false; selected = emptySet() }
    LaunchedEffect(path) { endSelect() }

    BackHandler(enabled = preview != null || path.isNotEmpty() || selecting || searching) {
        when {
            preview != null -> preview = null
            selecting -> endSelect()
            searching -> endSearch()
            else -> path = WorkspacePath.parent(path)
        }
    }

    if (trashView) {
        BackHandler { trashView = false }
        TrashScreen(api, snack, readOnly = (listing as? Load.Ok)?.value?.root?.readOnly == true, onBack = { trashView = false; reload++ })
        return
    }

    spaceAt?.let { start ->
        SpaceScreen(api, snack, start, readOnly = (listing as? Load.Ok)?.value?.root?.readOnly == true,
            onBack = { spaceAt = null; reload++ }, onOpen = { spaceAt = null; path = it; reload++ }, onTrash = { spaceAt = null; trashView = true })
        return
    }

    if (cleanup) {
        BackHandler { cleanup = false }
        CleanupScreen(api, snack, onBack = { cleanup = false; reload++ }, onUndo = { msg, undo -> cleanup = false; offerUndo(scope, msg, undo) })
        return
    }
    val p = preview
    if (p != null) {
        val rootRo = (listing as? Load.Ok)?.value?.root?.readOnly == true
        FilePreview(ctx, api, p, readOnly = rootRo || p.readOnly, onBack = { preview = null; reload++ }, onShare = { share(p) }, onSave = { saveTarget = p; fileSaver.launch(p.name) })
        return
    }

    Scaffold(
        topBar = {
            OutisTopBar(
                if (selecting) "${selected.size} selected" else if (path.isEmpty()) title else WorkspacePath.name(path),
                icon = if (selecting) null else FileIcons.Folder,
                onBack = { if (selecting) endSelect() else if (path.isNotEmpty()) path = WorkspacePath.parent(path) else ctx.onBack?.invoke() },
            ) {
                if (!selecting) {
                    OutisIconButton(OutisIcons.Search, contentDescription = if (searching) "Close find" else "Find a file", onClick = { if (searching) endSearch() else searching = true })
                    OutisIconButton(OutisIcons.LayoutGrid, contentDescription = "View and sort", onClick = { viewSheet = true })
                    OutisIconButton(OutisIcons.Check, contentDescription = "Select", onClick = { selecting = true })
                }
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
        bottomBar = {
            if (selecting) {
                val paths = selected.toList()
                val n = paths.size
                Column {
                dev.outis.app.core.ui.components.OutisDivider()
                Toolbar(Modifier.navigationBarsPadding(), scroll = true, divider = false) {
                    GhostButton("Cancel", onClick = { endSelect() }, small = true)
                    GhostButton("Add to Library", enabled = n > 0, small = true, onClick = { toLibrary(paths); endSelect() })
                    GhostButton("Read and file", enabled = n > 0, small = true, onClick = { fileIntoLibrary(paths); endSelect() })
                    GhostButton("Ask the agent", enabled = n > 0, small = true, onClick = { askFor = paths; endSelect() })
                    GhostButton(if (n == 1) "Download" else "Download $n", enabled = n > 0, small = true, onClick = {
                        bulkSave = (listing as? Load.Ok)?.value?.entries?.filter { it.path in selected }.orEmpty()
                        endSelect()
                        treeSaver.launch(null)
                    })
                    GhostButton(if (n == 1) "Move" else "Move $n", enabled = n > 0, small = true, onClick = { bulkMove = paths })
                    DangerButton(if (n == 1) "Move to Trash" else "Move $n to Trash", enabled = n > 0, small = true, onClick = {
                        endSelect()
                        act(if (n == 1) "Moved to Trash" else "Moved $n items to Trash") { api.delete(paths) }
                    })
                }
                }
            }
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            PillRow {
                if (pickRoot) {
                    Pill(title, selected = rootChat == null && path.isEmpty(), icon = FileIcons.Folder, onClick = { if (rootChat != null) rootChat = null else path = "" })
                    if (openChat != null || rootChat != null) {
                        Pill("This chat", selected = rootChat != null && path.isEmpty(), icon = OutisIcons.Chat, onClick = { if (rootChat == null) rootChat = openChat else path = "" })
                    }
                } else {
                    Pill(title, selected = path.isEmpty(), icon = FileIcons.Folder, onClick = { path = "" })
                }
                WorkspacePath.crumbs(path).drop(1).forEach { (cp, label) ->
                    Pill(label, selected = cp == path, icon = FileIcons.Folder, onClick = { path = cp })
                }
            }
            if (searching) {
                SearchField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Find a file")
                PillRow {
                    Pill("This folder", selected = !everywhere, onClick = { everywhere = false })
                    Pill("Everywhere", selected = everywhere, onClick = { everywhere = true })
                    WorkspaceSort.FIND_DAYS.forEach { (d, label) -> Pill(label, selected = fDays == d, onClick = { fDays = d }) }
                }
                PillRow {
                    WorkspaceSort.FIND_KINDS.forEach { (k, label) -> Pill(label, selected = fKind == k, onClick = { fKind = k }) }
                }
            }
            if (!selecting) {
                PillRow {
                    Pill("Files", icon = FileIcons.Upload, enabled = upload == null, onClick = { picker.launch(arrayOf("*/*")) })
                    Pill("Folder", icon = FileIcons.Upload, enabled = upload == null, onClick = { folderPicker.launch(null) })
                    Pill("New folder", icon = FileIcons.NewFolder, onClick = { newFolder = true })
                    Pill("Zip", icon = FileIcons.Download, onClick = {
                        zipTarget = path
                        zipSaver.launch((if (path.isEmpty()) "workspace" else WorkspacePath.name(path)) + ".zip")
                    })
                    Pill("From outside sources", variant = PillVariant.Toggle, selected = outside, onClick = { outside = !outside })
                    Pill("Space", icon = OutisIcons.HardDrive, onClick = { spaceAt = path })
                    Pill("Clean up", icon = FileIcons.Archive, onClick = { cleanup = true })
                    Pill("Trash", icon = FileIcons.Trash, onClick = { trashView = true })
                }
            }
            upload?.let { (label, frac) ->
                Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
                    Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    if (frac == null) LinearProgressIndicator(Modifier.fillMaxWidth()) else LinearProgressIndicator(progress = { frac }, modifier = Modifier.fillMaxWidth())
                }
            }
            val err = listing as? Load.Err
            if (err != null && path.isEmpty() && err.status == 403) {
                Column(Modifier.fillMaxSize()) {
                    CenterText(if (openChat != null && pickRoot) "The whole workspace is for the admin account. Pick \"This chat\" above, or open a project's files from Projects." else "The whole workspace is for the admin account. Open a project's files from Projects instead.")
                }
            } else {
                LoadBox(
                    state = listing,
                    refreshing = refreshing,
                    onRefresh = { refreshing = true; reload++ },
                    emptyText = if (finding) "No file matches." else "This folder is empty.",
                    isEmpty = { it.entries.isEmpty() },
                ) { l ->
                    val shown = WorkspaceSort.sort(l.entries, sortKey, sortDesc)
                    fun open(e: WsEntry) {
                        when {
                            selecting -> selected = if (e.path in selected) selected - e.path else selected + e.path
                            e.hidden -> snack.toast(scope, "Hidden files are listed only; open them from the agent's shell")
                            e.isFolder -> { if (finding) endSearch(); path = e.path }
                            else -> preview = e
                        }
                    }
                    fun more(e: WsEntry) { if (!e.hidden) actions = e }
                    fun long(e: WsEntry) { if (!selecting) { selecting = true; selected = setOf(e.path) } else more(e) }
                    val truncatedNote = "Showing the first ${l.entries.size} items."
                    if (grid) {
                        LazyVerticalGrid(GridCells.Adaptive(112.dp), Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = Space.gutter - Space.xs, vertical = Space.xs)) {
                            items(shown, key = { it.path }) { e ->
                                EntryTile(api, loader, e, label = if (finding) e.path else e.name, selecting = selecting, selected = e.path in selected,
                                    onOpen = { open(e) }, onMore = { more(e) }, onLongPress = { long(e) })
                            }
                        }
                    } else {
                        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.sm)) {
                            if (l.truncated) item {
                                Text(truncatedNote, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            }
                            cardItems(shown, key = { it.path }) { e ->
                                EntryRow(
                                    e,
                                    label = if (finding) e.path else e.name,
                                    selecting = selecting,
                                    selected = e.path in selected,
                                    onOpen = { open(e) },
                                    onMore = { more(e) },
                                    onLongPress = { long(e) },
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    actions?.let { e ->
        OutisSheet(onDismiss = { actions = null }, title = e.name, subtitle = e.workspacePath) {
            if (e.outside) Text(
                "From outside sources: untrusted until marked in the Trust window",
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
            )
            fun close(block: () -> Unit) { actions = null; block() }
            if (!e.isFolder) {
                SheetAction(FileIcons.File, "Preview") { close { preview = e } }
                SheetAction(FileIcons.Share, "Share") { close { share(e) } }
                SheetAction(FileIcons.Download, "Download") { close { saveTarget = e; fileSaver.launch(e.name) } }
            } else {
                SheetAction(FileIcons.Folder, "Open") { close { path = e.path } }
                SheetAction(OutisIcons.HardDrive, "What takes space?") { close { spaceAt = e.path } }
                SheetAction(FileIcons.Download, "Download") { close { zipTarget = e.path; zipSaver.launch(e.name + ".zip") } }
            }
            SheetAction(FileIcons.Archive, "Add to Library") { close { toLibrary(listOf(e.path)) } }
            SheetAction(FileIcons.Archive, "Read and file into Library/Wiki") { close { fileIntoLibrary(listOf(e.path)) } }
            SheetAction(OutisIcons.Agent, "Ask the agent about these") { close { askFor = listOf(e.path) } }
            SheetAction(OutisIcons.Check, "Select") { close { selecting = true; selected = setOf(e.path) } }
            SheetAction(FileIcons.Edit, "Rename") { close { renaming = e } }
            SheetAction(FileIcons.Folder, "Move") { close { moving = e } }
            SheetAction(FileIcons.Trash, "Move to Trash", danger = true) {
                close { act("Moved ${e.name} to Trash") { api.delete(listOf(e.path)) } }
            }
        }
    }

    if (viewSheet) {
        val hiddenOk = (listing as? Load.Ok)?.value?.hiddenAllowed == true || showHidden
        OutisSheet(onDismiss = { viewSheet = false }, title = "View") {
            ListRow("List", icon = if (!grid) OutisIcons.Check else OutisIcons.List, selected = !grid, modifier = Modifier.padding(horizontal = Space.xs), onClick = { grid = false; viewSheet = false })
            ListRow("Grid", icon = if (grid) OutisIcons.Check else OutisIcons.LayoutGrid, selected = grid, modifier = Modifier.padding(horizontal = Space.xs), onClick = { grid = true; viewSheet = false })
            PillRow {
                WorkspaceSort.KEYS.forEach { (k, label) -> Pill(label, selected = sortKey == k, onClick = { sortKey = k }) }
            }
            PillRow {
                Pill("Ascending", selected = !sortDesc, onClick = { sortDesc = false })
                Pill("Descending", selected = sortDesc, onClick = { sortDesc = true })
            }
            if (hiddenOk) ListRow("Show hidden files", icon = if (showHidden) OutisIcons.Check else OutisIcons.EyeOff, selected = showHidden,
                subtitle = "Dot files, listed only", modifier = Modifier.padding(horizontal = Space.xs), onClick = { showHidden = !showHidden })
        }
    }

    askFor?.let { paths ->
        val isDefault = (listing as? Load.Ok)?.value?.root?.isDefault == true
        OutisSheet(onDismiss = { askFor = null }, title = "Ask the agent about these", subtitle = "${paths.size} item${if (paths.size == 1) "" else "s"}") {
            fun go(newChat: Boolean) { askFor = null; askAgent(paths, newChat) }
            ListRow("In this chat", icon = OutisIcons.Chat, enabled = openChat != null, subtitle = if (openChat == null) "No chat open" else null,
                modifier = Modifier.padding(horizontal = Space.xs), onClick = { go(false) })
            if (isDefault || rootChat == null) ListRow("In a new chat", icon = OutisIcons.Chat, modifier = Modifier.padding(horizontal = Space.xs), onClick = { go(true) })
        }
    }

    if (newFolder) {
        NameDialog("New folder", "", confirm = "Create", onDismiss = { newFolder = false }) { name ->
            newFolder = false
            val target = WorkspacePath.join(path, name)
            if (target == null) snack.toast(scope, "Not a valid folder name") else act("Created $name") { api.mkdir(target) }
        }
    }
    renaming?.let { e ->
        NameDialog("Rename", e.name, confirm = "Rename", onDismiss = { renaming = null }) { name ->
            renaming = null
            if (!WorkspacePath.validName(name)) snack.toast(scope, "Not a valid name") else if (name != e.name) act("Renamed to $name") { api.rename(e.path, name) }
        }
    }
    moving?.let { e ->
        MoveDialog(api, listOf(e.path), e.name, onDismiss = { moving = null }) { to ->
            moving = null
            act("Moved ${e.name}") { api.move(listOf(e.path), to) }
        }
    }
    bulkMove?.let { paths ->
        MoveDialog(api, paths, "${paths.size} items", onDismiss = { bulkMove = null }) { to ->
            bulkMove = null
            endSelect()
            act("Moved ${paths.size} items") { api.move(paths, to) }
        }
    }
}

@Composable
private fun EntryRow(e: WsEntry, label: String, selecting: Boolean, selected: Boolean, onOpen: () -> Unit, onMore: () -> Unit, onLongPress: () -> Unit) {
    val meta = listOfNotNull(
        if (e.isFolder) "Folder" else humanSize(e.size).takeIf { it.isNotEmpty() },
        e.modified?.let { dev.outis.app.core.ui.DateText.isoDateTime(it) },
    )
    ListRow(
        title = label,
        subtitle = meta.joinToString(" · ").ifBlank { null },
        icon = if (selecting && selected) OutisIcons.Check else FileIcons.forKind(e.kind),
        iconTint = MaterialTheme.colorScheme.muted,
        selected = selected,
        trailing = {
            EntryBadges(e)
            if (!selecting && !e.hidden) OutisIconButton(FileIcons.MoreVert, contentDescription = "More actions", onClick = onMore)
        },
        onClick = onOpen,
        onLongClick = onLongPress,
    )
}

/** outside / hidden / read-only marks (workspace/files.js `flagsHtml`). */
@Composable
private fun EntryBadges(e: WsEntry) {
    if (e.outside) Badge("outside", tone = BadgeTone.Warn)
    if (e.hidden) Badge("hidden", tone = BadgeTone.Neutral, icon = OutisIcons.EyeOff)
    else if (e.readOnly) Badge("read-only", tone = BadgeTone.Neutral, icon = OutisIcons.Lock)
}

/** A grid tile (workspace/files.js grid view): the thumbnail (`GET /thumb`) over the kind icon, name, marks. */
@Composable
private fun EntryTile(api: WorkspaceApi, loader: ImageLoader, e: WsEntry, label: String, selecting: Boolean, selected: Boolean,
                      onOpen: () -> Unit, onMore: () -> Unit, onLongPress: () -> Unit) {
    val c = MaterialTheme.colorScheme
    Column(
        Modifier.padding(Space.xs).clip(OutisShapes.card).background(c.card)
            .border(if (selected) Borders.focused else Borders.width, if (selected) c.accentBorder else c.border, OutisShapes.card)
            .clickOrLongPress(onClick = onOpen, onLongClick = onLongPress),
    ) {
        Box(Modifier.fillMaxWidth().aspectRatio(4f / 3f).background(c.background)) {
            Icon(FileIcons.forKind(e.kind), null, tint = c.muted, modifier = Modifier.align(Alignment.Center).size(Dimens.icon))
            if (e.hasThumb) AsyncImage(dev.outis.app.core.ui.AuthImage(api.thumbPath, api.thumbParams(e.path), e.modified), e.name,
                imageLoader = loader, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            if (selecting && selected) Icon(OutisIcons.Check, "Selected", tint = c.accent, modifier = Modifier.align(Alignment.TopEnd).padding(Space.xs).size(Dimens.icon))
        }
        Row(Modifier.fillMaxWidth().padding(start = Space.sm, end = Space.xxs), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).padding(vertical = Space.xs)) {
                Text(label, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Row(horizontalArrangement = Arrangement.spacedBy(Space.xxs)) { EntryBadges(e) }
            }
            if (!selecting && !e.hidden) OutisIconButton(FileIcons.MoreVert, "More actions", onClick = onMore)
        }
    }
}

/** In-window Trash (workspace/files.js `renderTrash`): what was deleted from this root; Restore, Delete forever. */
@Composable
private fun TrashScreen(api: WorkspaceApi, snack: SnackbarHostState, readOnly: Boolean, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<Load<WsTrash>>(Load.Loading) }
    var attempt by remember { mutableIntStateOf(0) }
    var purging by remember { mutableStateOf<WsTrashItem?>(null) }
    LaunchedEffect(attempt) { state = loadOf { api.trash() } }
    Scaffold(
        topBar = { OutisTopBar("Trash", icon = FileIcons.Trash, onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LoadBox(
            state = state,
            modifier = Modifier.padding(pad),
            refreshing = false,
            onRefresh = { attempt++ },
            emptyText = "Nothing from here is in the Trash.",
            isEmpty = { it.items.isEmpty() },
        ) { t ->
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.sm)) {
                cardItems(t.items, key = { it.id }) { i ->
                    val from = WorkspacePath.parent(i.path).ifEmpty { "top" }
                    val meta = listOfNotNull(
                        "from $from",
                        i.deletedAt?.let { "deleted " + dev.outis.app.core.ui.DateText.isoDateTime(it) },
                        if (i.isFolder) null else humanSize(i.size).takeIf { it.isNotEmpty() },
                    )
                    ListRow(
                        title = i.name,
                        subtitle = meta.joinToString(" · "),
                        icon = FileIcons.forKind(i.kind),
                        iconTint = MaterialTheme.colorScheme.muted,
                        trailing = {
                            if (!readOnly) {
                                GhostButton("Restore", small = true, onClick = {
                                    scope.runAction({ snack.toast(scope, it) }) {
                                        val out = api.restoreTrash(listOf(i.id))
                                        snack.toast(scope, out.restored.firstOrNull()?.path?.let { "Restored to ${WorkspacePath.parent(it).ifEmpty { "the top" }}" }
                                            ?: out.failed.firstOrNull()?.error ?: "Nothing restored", long = false)
                                        attempt++
                                    }
                                })
                                OutisIconButton(OutisIcons.X, contentDescription = "Delete ${i.name} forever", onClick = { purging = i })
                            }
                        },
                    )
                }
            }
        }
    }
    purging?.let { i ->
        ConfirmDialog("Delete forever", "Delete ${i.name} forever? This cannot be undone.", confirm = "Delete forever", danger = true,
            onDismiss = { purging = null }) {
            scope.runAction({ snack.toast(scope, it) }) {
                api.purgeTrash(listOf(i.id))
                snack.toast(scope, "${i.name} deleted forever", long = false)
                attempt++
            }
        }
    }
}

/** A row of an action sheet (the design system's [ListRow]); shared by Projects, Library and Workspace. */
@Composable
fun SheetAction(icon: ImageVector, label: String, danger: Boolean = false, onClick: () -> Unit) {
    ListRow(
        title = label,
        icon = icon,
        iconTint = MaterialTheme.colorScheme.onSurface,
        danger = danger || label == "Move to Trash",
        modifier = Modifier.padding(horizontal = Space.xs),
        onClick = onClick,
    )
}

/** Folder picker for Move (workspace/files.js ws-move dialog). */
@Composable
private fun MoveDialog(api: WorkspaceApi, paths: List<String>, label: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    val tree = rememberLoad { api.tree() }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Move $label to",
        text = {
            Box(Modifier.heightIn(max = 420.dp)) {
                when (val t = tree.state) {
                    Load.Loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                    is Load.Err -> ErrorBlock(t.message, { tree.reload() })
                    is Load.Ok -> {
                        val options = WorkspacePath.moveTargets(t.value.folders, paths)
                        LazyColumn {
                            options.forEach { f ->
                                item(key = f) {
                                    ListRow(
                                        title = if (f.isEmpty()) "Workspace (top)" else f,
                                        icon = FileIcons.Folder,
                                        divider = true,
                                        onClick = { onPick(f) },
                                    )
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {},
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/**
 * Preview: text / markdown from `/preview` (editable with [MarkdownEditor], saved by `PUT /text` against the
 * version it opened; 409 = changed since), images via Coil, PDFs via PdfRenderer, else share / save.
 */
@Composable
private fun FilePreview(ctx: FeatureContext, api: WorkspaceApi, e: WsEntry, readOnly: Boolean, onBack: () -> Unit, onShare: () -> Unit, onSave: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var text by remember(e.path) { mutableStateOf<Load<WsPreview>>(Load.Loading) }
    var pdf by remember(e.path) { mutableStateOf<Load<File>>(Load.Loading) }
    var attempt by remember { mutableIntStateOf(0) }
    var value by remember(e.path) { mutableStateOf(TextFieldValue("")) }
    var original by remember(e.path) { mutableStateOf("") }
    var base by remember(e.path) { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var conflict by remember { mutableStateOf(false) }
    LaunchedEffect(e.path, attempt) {
        when (e.kind) {
            "text" -> {
                val r = loadOf { api.preview(e.path) }
                if (r is Load.Ok) { original = r.value.text.orEmpty(); value = TextFieldValue(original); base = r.value.version }
                text = r
            }
            "pdf" -> pdf = loadOf { downloadToCache(context, ctx.container.api, api.filePath, api.fileParams(e.path), "preview.pdf") }
            else -> Unit
        }
    }
    val editable = !readOnly && e.kind == "text" && (text as? Load.Ok)?.value?.truncated == false
    val dirty = editable && value.text != original
    fun save(force: Boolean) {
        saving = true
        scope.launch {
            try {
                val out = api.writeText(e.path, value.text, if (force) null else base)
                original = value.text
                base = out.version
                conflict = false
                snack.toast(scope, "Saved ${e.name}", long = false)
            } catch (ex: kotlinx.coroutines.CancellationException) {
                throw ex
            } catch (ex: ApiException) {
                if (ex.status == 409) conflict = true else snack.toast(scope, "Not saved: ${ex.userText()}")
            } catch (ex: Exception) {
                snack.toast(scope, "Not saved: ${ex.userText()}")
            } finally {
                saving = false
            }
        }
    }
    Scaffold(
        topBar = {
            OutisTopBar(e.name, onBack = onBack, accentTitle = false) {
                if (editable) PrimaryButton(if (saving) "Saving" else "Save", enabled = dirty && !saving, loading = saving, small = true, onClick = { save(false) })
                OutisIconButton(FileIcons.Share, contentDescription = "Share", onClick = onShare)
                OutisIconButton(FileIcons.Download, contentDescription = "Download", onClick = onSave)
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when (e.kind) {
                "image" -> ZoomImage(ctx.container, AuthImage(api.filePath, api.fileParams(e.path).mapNotNull { (k, v) -> v?.let { k to it.toString() } }.toMap(), e.modified), e.name)
                "pdf" -> when (val s = pdf) {
                    Load.Loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                    is Load.Err -> ErrorBlock(s.message, { attempt++ })
                    is Load.Ok -> PdfPages(s.value)
                }
                "text" -> when (val s = text) {
                    Load.Loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                    is Load.Err -> ErrorBlock(s.message, { attempt++ })
                    is Load.Ok -> if (editable) Column(Modifier.fillMaxSize()) {
                        if (e.outside) Text(
                            "From outside sources (untrusted until marked in the Trust window)",
                            Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.error,
                        )
                        MarkdownEditor(value, { value = it }, Modifier.weight(1f), markdown = s.value.markdown || e.name.endsWith(".md", true))
                    } else Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Space.gutter)) {
                        if (e.outside) Text(
                            "From outside sources (untrusted until marked in the Trust window)",
                            Modifier.padding(bottom = Space.sm),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.error,
                        )
                        val body = s.value.text.orEmpty()
                        if (s.value.markdown || e.name.endsWith(".md", true)) MarkdownText(body)
                        else SelectionContainer { Text(body, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall) }
                        if (s.value.truncated) Text("Preview cut at 2 MB.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                }
                else -> Column(Modifier.fillMaxSize().padding(Space.xl), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("No preview for this file type.", color = MaterialTheme.colorScheme.muted)
                    Row(Modifier.padding(top = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        GhostButton("Share", onClick = onShare)
                        GhostButton("Download", onClick = onSave)
                    }
                }
            }
        }
    }
    if (conflict) SaveConflict(e.name, onKeep = { conflict = false }, onTheirs = { conflict = false; attempt++ }, onMine = { conflict = false; save(true) })
}

/** Text save hit a newer version (workspace/files.js `conflictEdit`). */
@Composable
private fun SaveConflict(name: String, onKeep: () -> Unit, onTheirs: () -> Unit, onMine: () -> Unit) {
    OutisDialog(
        onDismiss = onKeep,
        title = "The file changed",
        text = { Text("$name changed since you opened it (the agent or another window wrote to it).", style = MaterialTheme.typography.bodyMedium) },
        confirmButton = { PrimaryButton("Overwrite with mine", onClick = onMine, small = true) },
        dismissButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Keep editing", onClick = onKeep, small = true)
                GhostButton("Load theirs", onClick = onTheirs, small = true)
            }
        },
    )
}

/**
 * Clean up (workspace/files.js:753 `_renderCleanup`): chat folders of archived or deleted chats move to
 * `Chats/Archived`; optionally what sat there unchanged for N days goes to the Trash. Show list, untick, Clean up now (Undo).
 */
@Composable
private fun CleanupScreen(api: WorkspaceApi, snack: SnackbarHostState, onBack: () -> Unit, onUndo: (String, JsonArray) -> Unit) {
    var days by rememberSaveable { mutableStateOf("0") }
    var state by remember { mutableStateOf<Load<WsCleanup>>(Load.Loading) }
    var keep by remember { mutableStateOf<Set<String>>(emptySet()) }
    var attempt by remember { mutableIntStateOf(0) }
    var running by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    LaunchedEffect(attempt) {
        state = Load.Loading
        val next = loadOf { api.cleanupPreview(days.toIntOrNull()?.coerceIn(0, 3650)) }
        state = next
        if (next is Load.Ok) keep = next.value.items.map { it.path }.toSet()
    }
    Scaffold(
        topBar = { OutisTopBar("Clean up", icon = FileIcons.Trash, onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = androidx.compose.foundation.layout.PaddingValues(bottom = Space.xl)) {
            item {
                Text(
                    "Chat folders (Chats/<chat>) move to Chats/Archived once their chat is archived or deleted. Optionally, anything in Chats/Archived unchanged for some days goes to the Trash.",
                    Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.muted,
                )
                Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(days, { v -> days = v.filter(Char::isDigit).take(4) }, Modifier.weight(1f), label = "Older than (days to the Trash, 0 = off)",
                        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number))
                    GhostButton("Show list", small = true, onClick = { attempt++ })
                }
            }
            when (val st = state) {
                Load.Loading -> item { LinearProgressIndicator(Modifier.fillMaxWidth().padding(Space.gutter)) }
                is Load.Err -> item { ErrorBlock(st.message, { attempt++ }) }
                is Load.Ok -> {
                    if (st.value.items.isEmpty()) item { CenterText("Nothing to clean up.") }
                    else cardItems(st.value.items, key = { it.path }) { i ->
                        ListRow(
                            title = i.path,
                            subtitle = (if (i.action == "trash") "To the Trash" else "To Chats/Archived") + if (i.reason.isNotBlank()) " · ${i.reason}" else "",
                            icon = if (i.path in keep) OutisIcons.Check else if (i.action == "trash") FileIcons.Trash else FileIcons.Folder,
                            selected = i.path in keep,
                            divider = true,
                            onClick = { keep = if (i.path in keep) keep - i.path else keep + i.path },
                        )
                    }
                    item {
                        Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.End) {
                            PrimaryButton(if (keep.isEmpty()) "Clean up now" else "Clean up now (${keep.size})", enabled = keep.isNotEmpty() && !running, loading = running, onClick = {
                                running = true
                                scope.launch {
                                    try {
                                        val (n, ch) = api.cleanupRun(keep.toList(), days.toIntOrNull()?.coerceIn(0, 3650))
                                        onUndo("Cleaned up $n item${if (n == 1) "" else "s"}", ch.undo)
                                    } catch (e: kotlinx.coroutines.CancellationException) {
                                        throw e
                                    } catch (e: Exception) {
                                        snack.toast(scope, e.userText())
                                    } finally {
                                        running = false
                                    }
                                }
                            })
                        }
                    }
                }
            }
        }
    }
}
