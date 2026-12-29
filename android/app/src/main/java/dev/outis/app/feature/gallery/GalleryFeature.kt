package dev.outis.app.feature.gallery

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import dev.outis.app.feature.trash.trashUndo
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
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
import dev.outis.app.core.platform.events.OnLive
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import coil3.compose.AsyncImage
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.WebStopgapScreen
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.clickOrLongPress
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.rememberAuthImageLoader
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.uploadSource
import dev.outis.app.feature.workspace.ui.uploadWithProgress
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Gallery (src/gallery/routes/; web static/js/gallery/index.js). Tabs as the web: Albums (first), All images,
 * Create, AI tagging; the web's Edit tab is the native photo editor, opened from a photo.
 * `ctx.arg` = a gallery image id, opened in the viewer, or "album:<id>".
 */
val galleryFeature = FeatureEntry(
    key = "gallery",
    label = "Gallery",
    icon = OutisIcons.Gallery,
    content = { ctx -> GalleryRoot(ctx, studio = false) },
)

/** Studio: Create, Animation library (read only, [StudioLibraryTab]) and AI tagging, the tabs the web moved out
 * of the Gallery. `ctx.arg`: `create` / `library` / `tagging`, or `storyboard` / `video` (no phone view: a
 * notice opens the web window). */
val studioFeature = FeatureEntry(
    key = "studio",
    label = "Studio",
    icon = OutisIcons.Shapes,
    content = { ctx -> GalleryRoot(ctx, studio = true) },
)

/** Studio args for web windows without a native view: (arg, label). */
internal val STUDIO_WEB_WINDOWS = mapOf("storyboard" to "Storyboard", "video" to "Video timeline")

/** The web's layered editor (projects, layers, canvases) section 8. */
private const val LAYERED_EDITOR_PATH = "/gallery"

internal enum class GTab(val label: String) { Albums("Albums"), Photos("All images"), Create("Create"), Library("Animation library"), Tagging("AI tagging") }

/** Gallery keeps photos + albums; Studio has Create, Animation library and AI tagging. */
internal val GALLERY_TABS = listOf(GTab.Albums, GTab.Photos)
internal val STUDIO_TABS = listOf(GTab.Create, GTab.Library, GTab.Tagging)

/** What the Gallery shows over its tabs. */
internal sealed interface GOverlay {
    data class Viewer(val images: List<GalleryImage>, val start: Int) : GOverlay
    data class Editor(val image: GalleryImage) : GOverlay
    /** The visual maker; [editId] re-opens a saved visual's form (gallery/index.js `gallery-edit-direct-btn`). */
    data class Maker(val editId: String?) : GOverlay
    data class AgentEdit(val image: GalleryImage) : GOverlay
    data object Layered : GOverlay
    data class StudioItem(val row: StudioRow, val listing: StudioListing?) : GOverlay
    /** A web window shown in the web view (Studio: storyboard, video timeline, sounds). */
    data class Web(val path: String, val title: String) : GOverlay
}

/** Shared Gallery state: filters, the loaded page, albums, reloads. */
internal class GalleryState {
    var query by mutableStateOf(GalleryQuery())
    val items = mutableStateListOf<GalleryImage>()
    var tags by mutableStateOf<List<String>>(emptyList())
    var models by mutableStateOf<List<String>>(emptyList())
    var modelLabels by mutableStateOf<Map<String, String>>(emptyMap())
    var wikiHidden by mutableIntStateOf(0)
    var albums by mutableStateOf<List<Album>>(emptyList())
    var allImages by mutableStateOf<AllImages?>(null)
    /** The open album when it is the user's own (order, remove, hand order). */
    val userAlbum: Album? get() = albums.firstOrNull { it.id == query.album && !it.builtin }
    var total by mutableIntStateOf(0)
    var reload by mutableIntStateOf(0)
    var progress by mutableStateOf<Pair<String, Float?>?>(null)
    fun refresh() { reload++ }
}

@Composable
private fun GalleryRoot(ctx: FeatureContext, studio: Boolean) {
    val context = LocalContext.current
    val api = remember { GalleryApi(ctx.container.api) }
    val st = remember { GalleryState() }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val tabs = if (studio) STUDIO_TABS else GALLERY_TABS
    val startTab = if (studio) when (ctx.arg) { "library", in STUDIO_WEB_WINDOWS.keys -> GTab.Library; "tagging" -> GTab.Tagging; else -> GTab.Create } else GTab.Albums
    var tab by rememberSaveable { mutableStateOf(startTab) }
    val webWindow = if (studio) STUDIO_WEB_WINDOWS[ctx.arg] else null
    var webAsk by rememberSaveable { mutableStateOf(webWindow != null) }
    val overlays = remember { mutableStateListOf<GOverlay>() }
    var uploadAlbum by remember { mutableStateOf<String?>(null) }
    fun push(o: GOverlay) { overlays.add(o) }
    fun pop() { if (overlays.isNotEmpty()) overlays.removeAt(overlays.lastIndex) }

    LaunchedEffect(Unit) {
        ctx.arg?.takeIf { it.isNotBlank() && !studio }?.let { id ->
            if (id.startsWith("album:")) { st.query = GalleryQuery(album = id.removePrefix("album:")); tab = GTab.Photos; return@let }
            attempt { api.get(id) }.onSuccess { push(GOverlay.Viewer(listOf(it), 0)) }
                .onFailure { snack.toast(scope, it.userText()) }
        }
    }
    LaunchedEffect(st.reload) { attempt { api.albums() }.onSuccess { st.albums = it.albums; st.allImages = it.allImages } }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(20)) { uris ->
        val album = uploadAlbum ?: st.query.album
        uploadAlbum = null
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        scope.launch {
            var dup = 0
            uris.forEachIndexed { i, uri ->
                val src = uploadSource(context, uri)
                val label = "Uploading ${i + 1} of ${uris.size}"
                st.progress = label to 0f
                try {
                    val fields = album?.let { mapOf("album_id" to it) } ?: emptyMap()
                    val text = uploadWithProgress(context, ctx.container, api.uploadPath, fields, listOf(src), "file") { s, t ->
                        st.progress = label to t?.takeIf { it > 0 }?.let { s.toFloat() / it }
                    }
                    if (api.parseUpload(text).duplicate) dup++
                } catch (e: CancellationException) { throw e } catch (e: Exception) {
                    snack.toast(scope, "${src.name}: ${e.userText()}")
                }
            }
            st.progress = null
            st.refresh()
            snack.showSnackbar(if (dup > 0) "Uploaded; $dup already in the Gallery" else "Uploaded")
        }
    }
    fun upload(album: String?) {
        uploadAlbum = album
        picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo))
    }

    BackHandler(enabled = overlays.isNotEmpty() && overlays.last() !is GOverlay.Layered && overlays.last() !is GOverlay.Web) { pop() }
    when (val top = overlays.lastOrNull()) {
        is GOverlay.Viewer -> {
            ViewerScreen(ctx, api, st, top.images, top.start, snack, scope, onClose = ::pop, push = ::push)
            return
        }
        is GOverlay.Editor -> { PhotoEditor(ctx, api, top.image, onClose = ::pop, onSaved = { st.refresh() }); return }
        is GOverlay.Maker -> { VisualMaker(ctx, api, st, top.editId, onClose = ::pop, onOpenImage = { id ->
            scope.launch { attempt { api.get(id) }.onSuccess { push(GOverlay.Viewer(listOf(it), 0)) } }
        }); return }
        is GOverlay.AgentEdit -> { AgentEditScreen(api, top.image, snack, scope, onClose = ::pop, onChanged = { st.refresh() }); return }
        GOverlay.Layered -> { WebStopgapScreen(ctx.container, LAYERED_EDITOR_PATH, "Layered editor", onBack = ::pop); return }
        is GOverlay.StudioItem -> { StudioItemScreen(ctx, top.row, top.listing, onClose = ::pop, onWeb = { p, t -> push(GOverlay.Web(p, t)) }); return }
        is GOverlay.Web -> { WebStopgapScreen(ctx.container, top.path, top.title, onBack = ::pop); return }
        null -> Unit
    }

    Scaffold(
        topBar = {
            Column {
                OutisTopBar(if (studio) "Studio" else "Gallery", onBack = ctx.onBack, icon = if (studio) OutisIcons.Shapes else FileIcons.Image, divider = false) {
                    if (!studio) OutisIconButton(FileIcons.Upload, "Upload photos", onClick = { upload(null) })
                    OutisIconButton(OutisIcons.Settings, if (studio) "Studio settings" else "Gallery settings", onClick = { ctx.openFeature("settings", "library") })
                }
                UnderlineTabs(tabs.map { TabItem(it.label) }, tabs.indexOf(tab).coerceAtLeast(0), { tab = tabs[it] })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            st.progress?.let { (label, f) ->
                Text(label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                if (f == null) LinearProgressIndicator(Modifier.fillMaxWidth()) else LinearProgressIndicator(progress = { f }, modifier = Modifier.fillMaxWidth())
            }
            if (webAsk && webWindow != null) WebOnlyNotice(webWindow) { webAsk = false; push(GOverlay.Web("/#open=" + ctx.arg, webWindow)) }
            when (tab) {
                GTab.Library -> StudioLibraryTab(ctx, onOpen = { r, l -> push(GOverlay.StudioItem(r, l)) }, onWeb = { p, t -> push(GOverlay.Web(p, t)) })
                GTab.Photos -> PhotosTab(ctx, api, st, snack, onUpload = { upload(null) }, push = ::push)
                GTab.Albums -> AlbumsTab(api, st, snack,
                    onOpen = { a -> st.query = GalleryQuery(album = a?.id, sort = GalleryLogic.sortOfAlbum(a?.sort)); tab = GTab.Photos },
                    onUpload = { a -> upload(a.id) })
                GTab.Create -> CreateTab(ctx, api, st, onTemplates = { push(GOverlay.Maker(null)) }, onOpenImage = { id ->
                    scope.launch { attempt { api.get(id) }.onSuccess { push(GOverlay.Viewer(listOf(it), 0)) } }
                }, onLayered = { push(GOverlay.Layered) })
                GTab.Tagging -> TaggingTab(ctx, api, st, snack)
            }
        }
    }
}

// ── Photos ──────────────────────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PhotosTab(ctx: FeatureContext, api: GalleryApi, st: GalleryState, snack: SnackbarHostState, onUpload: () -> Unit, push: (GOverlay) -> Unit) {
    val context = LocalContext.current
    val loader = rememberAuthImageLoader(ctx.container)
    val scope = rememberCoroutineScope()
    var searchText by rememberSaveable { mutableStateOf(st.query.search) }
    var state by remember { mutableStateOf<Load<Unit>>(Load.Loading) }
    var refreshing by remember { mutableStateOf(false) }
    var loadingMore by remember { mutableStateOf(false) }
    var filters by remember { mutableStateOf(false) }
    var newAlbum by remember { mutableStateOf(false) }
    var selecting by remember { mutableStateOf(false) }
    val selected = remember { mutableStateListOf<String>() }
    var bulkMenu by remember { mutableStateOf(false) }
    var bulkTag by remember { mutableStateOf(false) }
    var zipIds by remember { mutableStateOf<List<String>>(emptyList()) }
    var addTo by remember { mutableStateOf<List<String>>(emptyList()) }
    var tileMenu by remember { mutableStateOf<GalleryImage?>(null) }
    var playing by remember { mutableStateOf<String?>(null) }
    val q = st.query

    LaunchedEffect(q, st.reload) {
        if (!refreshing && st.items.isEmpty()) state = Load.Loading
        val r = loadOf { api.list(q, 0) }
        if (r is Load.Ok) {
            st.items.clear(); st.items.addAll(r.value.items); st.total = r.value.total; st.tags = r.value.tags; st.models = r.value.models
            st.modelLabels = r.value.modelLabels; st.wikiHidden = r.value.wikiHidden
        }
        state = when (r) { is Load.Ok -> Load.Ok(Unit); is Load.Err -> r; Load.Loading -> Load.Loading }
        refreshing = false
    }
    fun loadMore() {
        if (loadingMore || st.items.size >= st.total) return
        loadingMore = true
        scope.launch {
            attempt { api.list(st.query, st.items.size) }
                .onSuccess { p -> st.items.addAll(p.items.filter { n -> st.items.none { it.id == n.id } }); st.total = p.total }
                .onFailure { snack.toast(scope, it.userText()) }
            loadingMore = false
        }
    }
    fun exitSelect() { selecting = false; selected.clear() }
    BackHandler(enabled = selecting) { exitSelect() }

    val zipSaver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri ->
        val ids = zipIds
        zipIds = emptyList()
        if (uri == null || ids.isEmpty()) return@rememberLauncherForActivityResult
        scope.launch {
            st.progress = "Zipping ${GalleryLogic.photos(ids.size)}…" to null
            attempt {
                val bytes = api.downloadZip(ids)
                withContext(Dispatchers.IO) { context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) } ?: error("Could not write the file") }
            }.onSuccess { snack.showSnackbar("Downloaded ${GalleryLogic.photos(ids.size)} (zip)") }
                .onFailure { snack.toast(scope, it.userText()) }
            st.progress = null
        }
    }

    fun bulkFavorite(ids: List<String>) = scope.launch {
        var n = 0
        ids.forEach { id -> if (attempt { api.setFavorite(id, true) }.isSuccess) n++ }
        exitSelect(); st.refresh()
        snack.showSnackbar("Favourited ${GalleryLogic.photos(n)}")
    }
    fun bulkAddTag(ids: List<String>, tag: String) = scope.launch {
        var n = 0
        ids.forEach { id ->
            val it = st.items.firstOrNull { x -> x.id == id } ?: return@forEach
            val merged = GalleryLogic.addTag(it.tags, tag) ?: return@forEach
            if (attempt { api.patch(id, tags = merged) }.isSuccess) n++
        }
        exitSelect(); st.refresh()
        snack.showSnackbar("Tagged ${GalleryLogic.photos(n)} “$tag”")
    }
    fun bulkDelete(ids: List<String>) = scope.launch {
        val tokens = mutableListOf<String>()
        var deleted = 0; var failed = 0
        ids.forEach { id ->
            attempt { api.delete(id, wiki = st.query.album == GalleryLogic.WIKI_ALBUM) }
                .onSuccess { d -> deleted++; tokens.addAll(d.tokens) }.onFailure { failed++ }
        }
        exitSelect()
        if (failed > 0) snack.toast(scope, "Failed to delete $failed of ${ids.size} photos")
        st.items.removeAll { it.id in ids }
        st.refresh()
        if (deleted > 0) {
            val msg = "${GalleryLogic.photos(deleted)} moved to Trash"
            val acted = if (tokens.isNotEmpty()) snack.trashUndo(msg, "wiki_images")
                else snack.showSnackbar(msg, duration = SnackbarDuration.Long) == SnackbarResult.ActionPerformed
            if (acted) { tokens.forEach { t -> attempt { api.undoDelete(t) } }; st.refresh() }
        }
    }

    Column(Modifier.fillMaxSize()) {
        if (selecting) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("${selected.size} selected", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                GhostButton(if (selected.size == st.items.size && st.items.isNotEmpty()) "None" else "All", small = true, onClick = {
                    if (selected.size == st.items.size) selected.clear() else { selected.clear(); selected.addAll(st.items.map { it.id }) }
                })
                PrimaryButton("Actions", small = true, enabled = selected.isNotEmpty(), onClick = { bulkMenu = true })
                OutisIconButton(OutisIcons.Cross, "Cancel", onClick = ::exitSelect)
            }
        } else {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                SearchField(
                    searchText, { searchText = it }, Modifier.weight(1f), placeholder = "Search photos, tags...",
                    keyboardActions = KeyboardActions(onSearch = { st.query = q.copy(search = searchText) }, onDone = { st.query = q.copy(search = searchText) }),
                )
                GhostButton("Filters", onClick = { filters = true }, small = true)
                OutisIconButton(GalleryIcons.Select, "Select", onClick = { selecting = true })
            }
            PillRow {
                Pill("All", selected = q.album == null && !q.favorites && q.tag == null, onClick = { st.query = q.copy(album = null, favorites = false, tag = null) })
                Pill("Favourites", selected = q.favorites, onClick = { st.query = q.copy(favorites = !q.favorites) })
                if (q.album == null) Pill("Wiki images", selected = q.wiki, count = st.wikiHidden.takeIf { it > 0 && !q.wiki },
                    onClick = { st.query = q.copy(wiki = !q.wiki) })
                st.albums.forEach { a -> Pill(a.name, selected = q.album == a.id, count = a.count, onClick = { st.query = q.copy(album = if (q.album == a.id) null else a.id) }) }
                Pill("Album", variant = PillVariant.Add, onClick = { newAlbum = true })
            }
            if (st.tags.isNotEmpty()) {
                PillRow { st.tags.take(40).forEach { t -> Pill(t, selected = q.tag == t, onClick = { st.query = q.copy(tag = if (q.tag == t) null else t) }) } }
            }
            if (q.filtered) {
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        listOfNotNull(
                            q.model?.let { "Source: $it" },
                            GalleryLogic.orders(true).firstOrNull { it.first == q.sort }?.second?.takeIf { q.sort != "recent" },
                            q.search.takeIf { it.isNotBlank() }?.let { "\"$it\"" },
                        ).joinToString(" · "),
                        Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                    )
                    LinkButton("Clear all filters", onClick = { searchText = ""; st.query = GalleryQuery() })
                }
            }
        }
        PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; st.refresh() }, modifier = Modifier.fillMaxSize()) {
            when (val s = state) {
                Load.Loading -> LoadingState()
                is Load.Err -> ErrorState(s.message, onRetry = { st.refresh() })
                is Load.Ok -> if (st.items.isEmpty()) {
                    EmptyState(
                        if (q.filtered) "No photos match these filters." else "No photos here.",
                        body = if (q.filtered) null else "Upload some with the upload button.",
                        actionLabel = if (q.filtered) "Clear all filters" else "Upload photos",
                        onAction = { if (q.filtered) { searchText = ""; st.query = GalleryQuery() } else onUpload() },
                    )
                } else {
                    LazyVerticalGrid(
                        GridCells.Adaptive(Space.xxl * 3 + Space.md),
                        Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(horizontal = Space.gutter - Space.xxs, vertical = Space.xs),
                    ) {
                        itemsIndexed(st.items, key = { _, img -> img.id }) { i, img ->
                            if (i >= st.items.size - 12) LaunchedEffect(st.items.size) { loadMore() }
                            val isSel = img.id in selected
                            Tile(loader, img, isSel, selecting, playing = playing == img.id,
                                onClick = {
                                    if (selecting) { if (isSel) selected.remove(img.id) else selected.add(img.id) }
                                    else push(GOverlay.Viewer(st.items.toList(), i))
                                },
                                onLongClick = { if (!selecting) tileMenu = img },
                                onPlay = { playing = if (playing == img.id) null else img.id })
                        }
                    }
                }
            }
        }
    }

    if (bulkMenu) {
        val ids = selected.toList()
        ActionSheet("${GalleryLogic.photos(ids.size)}", listOf(
            SheetAction("Favourite", FileIcons.Star) { bulkFavorite(ids) },
            SheetAction("Add tag…", FileIcons.Tag) { bulkTag = true },
            SheetAction("Move to album…", FileIcons.Album) { addTo = ids },
            *(st.userAlbum?.let { ua -> arrayOf(SheetAction("Remove from album", FileIcons.Album) {
                scope.launch { attempt { api.removeFromAlbum(ua.id, ids) }.onSuccess { snack.showSnackbar("Removed from ${ua.name}") }; exitSelect(); st.refresh() }
            }) } ?: emptyArray()),
            SheetAction("Download", FileIcons.Download) {
                zipIds = ids
                zipSaver.launch("gallery-photos.zip")
            },
            SheetAction("Move to Trash", FileIcons.Trash, danger = true) { bulkDelete(ids) },
            SheetAction("Cancel", OutisIcons.Cross) { exitSelect() },
        ), onDismiss = { bulkMenu = false })
    }
    if (addTo.isNotEmpty()) {
        AlbumPickerSheet(api, st, addTo, snack, onDone = { added -> addTo = emptyList(); if (added) { exitSelect(); st.refresh() } })
    }
    tileMenu?.let { img ->
        val ua = st.userAlbum
        val ids = st.items.map { it.id }
        ActionSheet(img.title, listOfNotNull(
            SheetAction("Open", FileIcons.Image) { push(GOverlay.Viewer(st.items.toList(), st.items.indexOf(img).coerceAtLeast(0))) },
            SheetAction("Move to album…", FileIcons.Album) { addTo = listOf(img.id) },
            ua?.takeIf { img.albumId == it.id }?.let { SheetAction("Remove from album", FileIcons.Album) {
                scope.launch { attempt { api.removeFromAlbum(it.id, listOf(img.id)) }; st.refresh() }
            } },
            ua?.takeIf { q.sort == "manual" }?.let { a -> SheetAction("Move earlier", FileIcons.Album) {
                scope.launch { attempt { api.orderAlbum(a.id, GalleryLogic.moved(ids, img.id, -1)) }; st.refresh() }
            } },
            ua?.takeIf { q.sort == "manual" }?.let { a -> SheetAction("Move later", FileIcons.Album) {
                scope.launch { attempt { api.orderAlbum(a.id, GalleryLogic.moved(ids, img.id, 1)) }; st.refresh() }
            } },
            SheetAction("Select", GalleryIcons.Select) { selecting = true; selected.add(img.id) },
        ), onDismiss = { tileMenu = null })
    }
    if (bulkTag) {
        NameDialog("Add tag to selected", "", label = "tag", confirm = "Add", onDismiss = { bulkTag = false }) { raw ->
            bulkTag = false
            GalleryLogic.cleanTag(raw)?.let { bulkAddTag(selected.toList(), it) }
        }
    }
    if (filters) {
        OutisSheet(onDismiss = { filters = false }, title = "Source and order", fullHeight = false) {
            SectionHeader("Source")
            CardGroup(null) {
                RadioRow("All sources", selected = q.model == null, onClick = { st.query = q.copy(model = null) }, divider = st.models.isNotEmpty())
                st.models.forEachIndexed { i, m -> RadioRow(st.modelLabels[m] ?: m, selected = q.model == m, onClick = { st.query = st.query.copy(model = m) }, divider = i < st.models.lastIndex) }
            }
            SectionHeader("Order")
            CardGroup(null) {
                val ua = st.userAlbum
                val orders = GalleryLogic.orders(ua != null)
                orders.forEachIndexed { i, (v, l) ->
                    RadioRow(l, selected = st.query.sort == v, onClick = {
                        st.query = st.query.copy(sort = v, seed = if (v == "shuffle") (Math.random() * Int.MAX_VALUE).toInt() else null)
                        val keep = GalleryLogic.albumSortOf(v)
                        if (ua != null && keep != null && keep != ua.sort) scope.launch { attempt { api.updateAlbum(ua.id, sort = keep) }; st.refresh() }
                    }, divider = i < orders.lastIndex)
                }
            }
            Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Clear all filters", onClick = { searchText = ""; st.query = GalleryQuery(); filters = false })
                PrimaryButton("Done", onClick = { filters = false })
            }
        }
    }
    if (newAlbum) {
        NameDialog("New album", "", label = "Name", onDismiss = { newAlbum = false }) { name ->
            newAlbum = false
            scope.launch { attempt { api.createAlbum(name) }.onFailure { snack.toast(scope, it.userText()) }; st.refresh() }
        }
    }
}

/** One grid tile; videos get a play mark (Coil decodes images only). An animated image shows its first frame and a
 *  play button that plays it in place ([playing]); the badge says Animated. */
@Composable
private fun Tile(loader: coil3.ImageLoader, img: GalleryImage, selected: Boolean, selecting: Boolean, playing: Boolean = false,
                 onClick: () -> Unit, onLongClick: () -> Unit, onPlay: () -> Unit = {}) {
    val c = MaterialTheme.colorScheme
    Box(
        Modifier.padding(Space.xxs).aspectRatio(1f).clip(OutisShapes.tile).background(c.card)
            .border(if (selected) Borders.focused else Borders.width, if (selected) c.accentBorder else c.border, OutisShapes.tile)
            .clickOrLongPress(onClick, onLongClick),
    ) {
        if (img.isVideo) {
            Column(Modifier.fillMaxSize().padding(Space.sm), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                Icon(GalleryIcons.Play, contentDescription = "Video", tint = c.muted, modifier = Modifier.size(Dimens.icon))
                Text(img.title, style = MaterialTheme.typography.labelSmall, color = c.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        } else {
            val context = LocalContext.current
            if (img.animated && playing) {
                AsyncImage(model = AnimatedImages.request(context, img.playable), imageLoader = loader, contentDescription = img.title,
                    contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            } else {
                AsyncImage(model = img.still, imageLoader = loader, contentDescription = img.title, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            }
            if (img.animated && !selecting) {
                Text("Animated", style = MaterialTheme.typography.labelSmall, color = c.onSurface,
                    modifier = Modifier.align(Alignment.BottomStart).padding(Space.xs).clip(OutisShapes.pill).background(c.card).padding(horizontal = Space.xs))
                OutisIconButton(if (playing) GalleryIcons.Pause else GalleryIcons.Play, if (playing) "Stop animation" else "Play animation",
                    onClick = onPlay, modifier = Modifier.align(Alignment.Center))
            }
        }
        if (selecting) {
            Box(Modifier.align(Alignment.TopEnd).padding(Space.xs).size(Dimens.iconSmall + Space.xs).clip(OutisShapes.pill)
                .background(if (selected) c.accent else c.card).border(Borders.width, c.border, OutisShapes.pill)) {
                if (selected) Icon(OutisIcons.Check, contentDescription = "Selected", tint = c.onPrimary, modifier = Modifier.fillMaxSize().padding(Space.xxs))
            }
        }
        if (img.favorite && !selecting) {
            Icon(FileIcons.Star, contentDescription = "Favourite", tint = c.accent, modifier = Modifier.align(Alignment.TopEnd).padding(Space.xs).size(Dimens.iconSmall))
        }
    }
}

// ── AI tagging ──────────────────────────────────────────────────

/** The web's AI tagging tab (gallery/index.js:2600-2618, 2870-2995): Start AI tag (confirm, progress, Cancel), Clear AI tags. */
@Composable
private fun TaggingTab(ctx: FeatureContext, api: GalleryApi, st: GalleryState, snack: SnackbarHostState) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var confirmTag by remember { mutableStateOf<TagAllRun?>(null) }
    var confirmClear by remember { mutableStateOf(false) }
    var run by remember { mutableStateOf<TagAllRun?>(null) }
    var cancel by remember { mutableStateOf(false) }
    var clearing by remember { mutableStateOf(false) }
    val running = run?.running == true
    val fraction = run?.let { if (it.total > 0) it.done.toFloat() / it.total else 0f } ?: 0f
    val status = run?.takeIf { it.job != null }?.let { r ->
        val failed = if (r.failed > 0) " (${r.failed} failed)" else ""
        when (r.state) {
            "running" -> "Tagging ${r.done}/${r.total}$failed"
            "stopped" -> "Cancelled after ${r.done}/${r.total}$failed"
            else -> "Done: tagged ${r.done - r.failed}/${r.total}$failed"
        }
    }
    val album = st.query.album
    val scopeName = album?.let { id -> st.albums.firstOrNull { it.id == id }?.name ?: "this album" } ?: "entire gallery"

    fun follow() = scope.launch {
        val was = run
        val now = dev.outis.app.core.ui.attempt { api.tagAllState() }.getOrNull() ?: return@launch
        run = now
        if (!now.running) cancel = false
        if (was?.running == true && !now.running && was.job == now.job) {
            st.refresh()
            snack.showSnackbar("Tagged ${GalleryLogic.photos(now.done - now.failed)}")
        }
    }
    LaunchedEffect(Unit) { follow() }
    OnLive("status") { if (running) follow() }
    fun start() = scope.launch {
        try {
            val preview = api.tagAll(album, preview = true)
            if (preview.total == 0) snack.showSnackbar("No untagged photos in $scopeName") else confirmTag = preview
        } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.toast(scope, "Failed to fetch tag queue") }
    }
    fun runAll() = scope.launch {
        try {
            cancel = false
            run = api.tagAll(album)
        } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.toast(scope, "AI tagging could not start. ${e.userText()}") }
    }
    fun stop() = scope.launch {
        cancel = true
        dev.outis.app.core.ui.attempt { api.tagAllCancel() }
    }
    fun clearAll() = scope.launch {
        clearing = true
        try {
            val d = api.clearAiTags()
            st.refresh()
            val runId = d.run?.id
            val r = snack.showSnackbar("Cleared AI tags on ${GalleryLogic.photos(d.cleared)}", actionLabel = if (runId != null) "Undo" else null, duration = SnackbarDuration.Long)
            if (r == SnackbarResult.ActionPerformed && runId != null) { api.undoRun(runId); st.refresh(); snack.showSnackbar("AI tags put back") }
        } catch (e: CancellationException) { throw e } catch (e: Exception) {
            snack.toast(scope, "AI tags could not be cleared. ${e.userText()}")
        } finally { clearing = false }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        SectionHeader("AI tagging")
        OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("Auto-tag photos by content with your vision model. Your own tags are kept.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Text("Scope: $scopeName" + if (album != null) " (pick All on Photos for the whole gallery)" else "", style = MaterialTheme.typography.bodySmall)
                if (running || status != null) {
                    LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(if (running && cancel) "Cancelling…" else status.orEmpty(), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                        if (running) GhostButton("Cancel", small = true, enabled = !cancel, onClick = { stop() })
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Clear AI tags", small = true, loading = clearing, enabled = !running, onClick = { confirmClear = true })
                    PrimaryButton("Start AI tag", small = true, icon = FileIcons.Sparkle, enabled = !running, onClick = { start() })
                }
            }
        }
        CardGroup(title = "Model") {
            dev.outis.app.core.ui.components.ListRow("Vision model settings", subtitle = "Settings > Roles", icon = OutisIcons.Settings, chevron = true,
                onClick = { ctx.openFeature("settings", "roles") })
        }
    }
    confirmTag?.let { b ->
        val total = b.total
        val untagged = if (b.untagged > 0) b.untagged else total
        ConfirmDialog("AI tag", "Tag $total of $untagged untagged photo${if (total > 1) "s" else ""} in $scopeName?", "Tag All", danger = false,
            onDismiss = { confirmTag = null }) { runAll() }
    }
    if (confirmClear) {
        ConfirmDialog("Clear AI tags", "Remove all AI-generated tags from every photo? Your own tags are kept.", "Clear AI Tags", danger = true,
            onDismiss = { confirmClear = false }) { clearAll() }
    }
}
