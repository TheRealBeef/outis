package dev.outis.app.feature.gallery

import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import android.widget.MediaController
import dev.outis.app.feature.trash.trashUndo
import android.widget.Toast
import android.widget.VideoView
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.humanSize
import dev.outis.app.feature.workspace.ui.mimeFor
import dev.outis.app.feature.workspace.ui.shareFile
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Photo detail (gallery/index.js `_openDetail`): swipe prev / next, zoom, videos play; the details sheet is the web's
 * inspector plus its "..." menu and the tile menu (gallery/index.js:1722 `_tileMenuItems`).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ViewerScreen(
    ctx: FeatureContext,
    api: GalleryApi,
    st: GalleryState,
    images: List<GalleryImage>,
    start: Int,
    snack: SnackbarHostState,
    /** The Gallery's scope: snackbars with Undo that outlive the viewer. */
    outer: kotlinx.coroutines.CoroutineScope,
    onClose: () -> Unit,
    push: (GOverlay) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val pager = rememberPagerState(initialPage = start.coerceIn(0, (images.size - 1).coerceAtLeast(0))) { images.size }
    val overrides = remember { mutableStateListOf<GalleryImage>() }
    var info by remember { mutableStateOf(false) }
    var renaming by remember { mutableStateOf(false) }
    var editingTags by remember { mutableStateOf(false) }
    var pickAlbum by remember { mutableStateOf(false) }
    var pickPage by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var saveTarget by remember { mutableStateOf<GalleryImage?>(null) }
    var asking by remember { mutableStateOf<Pair<GalleryImage, CopiesResp>?>(null) }
    if (images.isEmpty()) { LaunchedEffect(Unit) { onClose() }; return }
    fun current(): GalleryImage {
        val base = images[pager.currentPage.coerceIn(0, images.size - 1)]
        return overrides.firstOrNull { it.id == base.id } ?: base
    }
    fun refreshCurrent() {
        val id = current().id
        scope.launch { dev.outis.app.core.ui.attempt { api.get(id) }.onSuccess { fresh -> overrides.removeAll { it.id == id }; overrides.add(fresh) } }
        st.refresh()
    }
    fun run(done: String? = null, block: suspend () -> Unit) {
        busy = true
        scope.runAction({ snack.toast(scope, it) }, always = { busy = false }) { block(); refreshCurrent(); done?.let { snack.showSnackbar(it) } }
    }
    val saver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri ->
        val img = saveTarget
        saveTarget = null
        if (uri == null || img == null) return@rememberLauncherForActivityResult
        scope.launch {
            dev.outis.app.core.ui.attempt {
                val f = downloadToCache(context, ctx.container.api, img.image.path, emptyMap(), img.filename ?: "${img.id}.jpg")
                withContext(Dispatchers.IO) {
                    context.contentResolver.openOutputStream(uri)?.use { out -> f.inputStream().use { it.copyTo(out) } } ?: error("Could not write the file")
                }
            }.onSuccess { snack.showSnackbar("Saved") }.onFailure { snack.toast(scope, it.userText()) }
        }
    }
    fun edit(img: GalleryImage) { if (img.isVisual) push(GOverlay.Maker(img.id)) else push(GOverlay.Editor(img)) }
    val fromWiki = st.query.album == GalleryLogic.WIKI_ALBUM
    fun trash(img: GalleryImage, copies: String) = outer.launch {
        try {
            val d = api.delete(img.id, copies, fromWiki)
            st.items.removeAll { it.id == img.id }
            st.refresh()
            onClose()
            val msg = if (d.tokens.size > 1) "${d.tokens.size} copies moved to Trash" else "Photo moved to Trash"
            if (if (d.tokens.isNotEmpty()) snack.trashUndo(msg, "wiki_images")
                else snack.showSnackbar(msg, duration = SnackbarDuration.Long) == SnackbarResult.ActionPerformed) {
                d.tokens.forEach { api.undoDelete(it) }
                st.refresh()
            }
        } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.toast(scope, e.userText()) }
    }
    fun delete(img: GalleryImage) = outer.launch {
        val info = try { api.copies(img.id) } catch (e: CancellationException) { throw e } catch (e: Exception) {
            snack.toast(scope, "Could not check the copies"); return@launch
        }
        val me = info.copies.firstOrNull()
        if (me?.linked == true && !fromWiki) {
            snack.toast(scope, "Used on wiki page(s) ${me.pages.joinToString { it.title }}: a wiki entry. Delete it from the Wiki album.")
            return@launch
        }
        if (info.copies.size <= 1 && me?.linked != true) trash(img, "all") else asking = img to info
    }

    val img = current()
    Scaffold(
        topBar = {
            OutisTopBar(img.title, onBack = onClose, accentTitle = false) {
                if (!img.isVideo) OutisIconButton(FileIcons.Edit, if (img.isVisual) "Edit visual" else "Edit photo", onClick = { edit(img) })
                OutisIconButton(FileIcons.Star, if (img.favorite) "Unfavourite" else "Favourite", onClick = { run { api.toggleFavorite(img.id) } }, selected = img.favorite)
                OutisIconButton(FileIcons.MoreVert, "More actions", onClick = { info = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            HorizontalPager(pager, Modifier.fillMaxSize(), key = { images[it].id }) { page ->
                val p = images[page]
                val shown = overrides.firstOrNull { it.id == p.id } ?: p
                if (shown.isVideo) VideoPlayer(ctx, shown, active = pager.currentPage == page)
                else ZoomImage(ctx.container, shown.playable, shown.title, animate = shown.animated)
            }
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth().align(Alignment.TopCenter))
        }
    }
    if (info) {
        fun close(b: () -> Unit) { info = false; b() }
        var usage by remember(img.id) { mutableStateOf<WikiUsage?>(null) }
        LaunchedEffect(img.id) { if (img.vaultPath != null) usage = dev.outis.app.core.ui.attempt { api.wikiUsage(img.id) }.getOrNull() }
        OutisSheet(onDismiss = { info = false }, title = img.title) {
            Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                img.caption?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                val meta = listOfNotNull(
                    img.sourceLabel,
                    img.takenAt?.take(10)?.let { d -> dev.outis.app.core.ui.attempt { dev.outis.app.core.ui.DateText.date(java.time.LocalDate.parse(d)) }.getOrNull() ?: d }
                        ?: img.createdAt?.let { dev.outis.app.core.ui.RelTime.parse(it)?.let { t -> dev.outis.app.core.ui.DateText.date(t) } ?: it.take(10) },
                    img.camera,
                    if (img.width != null && img.height != null) "${img.width}x${img.height}" else null, humanSize(img.fileSize).takeIf { it.isNotEmpty() },
                )
                Text(meta.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                GalleryLogic.location(img.gps)?.let { Text("Location: $it", style = MaterialTheme.typography.bodySmall) }
                (img.sessionName ?: img.sessionId)?.let { s ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Session: ", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        if (img.sessionId != null) LinkButton(s, onClick = { close { ctx.openChat(img.sessionId) } }) else Text(s, style = MaterialTheme.typography.bodySmall)
                    }
                }
                st.albums.firstOrNull { it.id == img.albumId }?.let { Text("Album: ${it.name}", style = MaterialTheme.typography.bodySmall) }
            }
            if (img.showsPrompt) {
                SectionHeader("Prompt")
                Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    SelectionContainer { Text(img.prompt.orEmpty(), style = MaterialTheme.typography.bodySmall) }
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.md)) {
                        LinkButton("Copy", onClick = { copyText(context, img.prompt.orEmpty()); scope.launch { snack.showSnackbar("Copied") } })
                        LinkButton("Reuse in chat", onClick = { close { scope.launch { reuseInChat(ctx, img.prompt.orEmpty()) } } })
                    }
                }
            }
            val own = GalleryTags.split(img.tags)
            val ai = GalleryTags.split(img.aiTags)
            if (own.isNotEmpty() || ai.isNotEmpty()) {
                SectionHeader("Tags")
                FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    own.forEach { t -> Pill(t, variant = PillVariant.Input, onClick = { close { st.query = GalleryQuery(tag = t); onClose() } },
                        onRemove = { run { api.patch(img.id, tags = GalleryTags.join(own - t)) } }) }
                    ai.forEach { t -> Pill(t, variant = PillVariant.Input, icon = FileIcons.Sparkle, onClick = { close { st.query = GalleryQuery(tag = t); onClose() } }) }
                }
            }
            img.vaultPath?.let { vp ->
                SectionHeader("In the wiki")
                Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    Text(vp, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    val pages = usage?.pages.orEmpty()
                    if (usage != null && pages.isEmpty()) Text("Not used on any page yet", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    if (pages.isNotEmpty()) {
                        Text("Used in", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            pages.forEach { p -> Pill(p.title.ifBlank { p.path }, icon = FileIcons.Text, onClick = { close { ctx.openFeature("notes", p.path) } }) }
                        }
                    }
                }
            }
            SectionHeader("Actions")
            CardGroup(null) {
                ListRow(if (img.sessionId != null) "Open chat" else "Discuss in chat", icon = OutisIcons.Chat, divider = true, onClick = {
                    close { scope.launch { dev.outis.app.core.ui.attempt { discussInChat(ctx, img) }.onFailure { snack.toast(scope, "Could not start photo chat") } } }
                })
                ListRow("Edit tags", icon = FileIcons.Tag, divider = true, onClick = { close { editingTags = true } })
                if (ai.isNotEmpty()) {
                    ListRow("Clear AI tags", icon = FileIcons.Sparkle, divider = true, onClick = { close { run("AI tags cleared") { api.clearAiTags(img.id) } } })
                } else {
                    ListRow("AI Tag", icon = FileIcons.Sparkle, divider = true, onClick = {
                        close { run { val r = api.aiTag(img.id); if (!r.ok) error(r.error ?: "AI tagging failed") } }
                    })
                }
                ListRow("Move to album…", icon = FileIcons.Album, divider = true, onClick = { close { pickAlbum = true } })
                img.albumId?.takeIf { it.isNotBlank() }?.let { aid ->
                    ListRow("Set as album cover", icon = FileIcons.Image, divider = true, onClick = {
                        close { scope.launch { dev.outis.app.core.ui.attempt { api.updateAlbum(aid, coverId = img.id) }.onSuccess { st.refresh(); snack.showSnackbar("Album cover updated") }.onFailure { snack.toast(scope, "Failed to set cover") } } }
                    })
                }
                ListRow("Rename", icon = FileIcons.Edit, divider = true, onClick = { close { renaming = true } })
                if (!img.isVideo) {
                    ListRow("Rotate left", icon = OutisIcons.Refresh, divider = true, onClick = { close { run { api.rotate(img.id, -90) } } })
                    ListRow("Rotate right", icon = OutisIcons.Refresh, divider = true, onClick = { close { run { api.rotate(img.id, 90) } } })
                }
                if (img.isVisual) {
                    ListRow("Edit", subtitle = "The visual's fields", icon = GalleryIcons.Chart, divider = true, onClick = { close { push(GOverlay.Maker(img.id)) } })
                    ListRow("Edit with agent", icon = OutisIcons.Agent, divider = true, onClick = { close { push(GOverlay.AgentEdit(img)) } })
                }
                if (!img.isVideo) ListRow("Edit pixels", icon = GalleryIcons.Brush, divider = true, onClick = { close { push(GOverlay.Editor(img)) } })
                ListRow("Insert into wiki page...", icon = FileIcons.Text, divider = true, onClick = { close { pickPage = true } })
                ListRow("Download", icon = FileIcons.Download, divider = true, onClick = { close { saveTarget = img; saver.launch(img.filename ?: "${img.id}.jpg") } })
                ListRow("Share", icon = FileIcons.Share, divider = true, onClick = {
                    close {
                        scope.launch {
                            dev.outis.app.core.ui.attempt {
                                val name = img.filename ?: "${img.id}.jpg"
                                val f = downloadToCache(context, ctx.container.api, img.image.path, emptyMap(), name)
                                shareFile(context, f, mimeFor(name).takeIf { it.startsWith("image/") || it.startsWith("video/") } ?: "image/*")
                            }.onFailure { snack.toast(scope, it.userText()) }
                        }
                    }
                })
                ListRow("Move to Trash", icon = FileIcons.Trash, danger = true, onClick = { close { delete(img) } })
            }
        }
    }
    asking?.let { (target, info) ->
        val others = info.copies.drop(1)
        val gone = others.filter { fromWiki || !it.linked }
        val kept = others.filter { !fromWiki && it.linked }
        val me = info.copies.firstOrNull()
        fun line(c: ImageCopy) = "• ${c.path.orEmpty()}" + (if (c.`this`) " (this one)" else "") +
            (if (c.pages.isNotEmpty()) " used on ${c.pages.joinToString { it.title }}" else "")
        val text = buildString {
            if (me?.linked == true) appendLine("Wiki pages use this image; they will show a missing image.")
            if (others.isNotEmpty()) appendLine("${others.size + 1} identical copies of this file are in the wiki.")
            (listOfNotNull(me) + gone).forEach { appendLine(line(it)) }
            if (kept.isNotEmpty()) {
                appendLine("Kept: wiki pages use these; delete them from the Wiki album.")
                kept.forEach { appendLine(line(it)) }
            }
        }.trim()
        OutisDialog(
            onDismiss = { asking = null },
            title = "Move to Trash",
            text = { Text(text, style = MaterialTheme.typography.bodyMedium) },
            confirmButton = { DangerButton(GalleryLogic.trashAllLabel(gone.size + 1), onClick = { asking = null; trash(target, "all") }, small = true) },
            dismissButton = {
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Cancel", onClick = { asking = null }, small = true)
                    if (gone.isNotEmpty()) GhostButton("Only this one", onClick = { asking = null; trash(target, "this") }, small = true)
                }
            },
        )
    }
    if (renaming) {
        NameDialog("Rename", img.prompt.orEmpty().ifBlank { img.filename.orEmpty() }, label = "Name", onDismiss = { renaming = false }) { name ->
            renaming = false
            run { api.rename(img.id, name) }
        }
    }
    if (editingTags) {
        NameDialog("Tags", GalleryTags.split(img.tags).joinToString(", "), label = "Comma separated", onDismiss = { editingTags = false }) { text ->
            editingTags = false
            run { api.patch(img.id, tags = GalleryTags.join(GalleryTags.split(text))) }
        }
    }
    if (pickAlbum) {
        OutisSheet(onDismiss = { pickAlbum = false }, title = "Album", fullHeight = false) {
            CardGroup(null) {
                val mine = GalleryLogic.userAlbums(st.albums)
                RadioRow("None", selected = img.albumId.isNullOrBlank(), onClick = { pickAlbum = false; run { api.patch(img.id, albumId = "") } }, divider = mine.isNotEmpty())
                mine.forEachIndexed { i, a ->
                    RadioRow(a.name, selected = img.albumId == a.id, onClick = { pickAlbum = false; run { api.addToAlbum(a.id, listOf(img.id)) } }, divider = i < mine.lastIndex)
                }
            }
        }
    }
    if (pickPage) {
        PagePicker(api, onDismiss = { pickPage = false }) { page ->
            pickPage = false
            scope.launch {
                try {
                    api.insertIntoPage(img.id, page.path)
                    refreshCurrent()
                    if (snack.showSnackbar("Added to ${page.title}", actionLabel = "Open page") == SnackbarResult.ActionPerformed) ctx.openFeature("notes", page.path)
                } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.toast(scope, e.userText().ifBlank { "Could not add the image to the page" }) }
            }
        }
    }
}

/** A gallery video: downloaded to the cache (device token), then a VideoView with controls (gallery/index.js `<video controls>`). */
@Composable
private fun VideoPlayer(ctx: FeatureContext, img: GalleryImage, active: Boolean) =
    CachedVideo(ctx.container.api, img.image.path, "video-${img.id}." + (img.filename?.substringAfterLast('.', "mp4") ?: "mp4"), active)

/** Video or audio at a server [path], downloaded to the cache as [name] (one name per file), with controls. */
@Composable
fun CachedVideo(api: dev.outis.app.core.network.OutisApi, path: String, name: String, active: Boolean, loading: String = "Loading video") {
    val context = LocalContext.current
    var file by remember(name) { mutableStateOf<Load<File>>(Load.Loading) }
    var attempt by remember { mutableStateOf(0) }
    LaunchedEffect(name, attempt) {
        file = loadOf { downloadToCache(context, api, path, emptyMap(), name) }
    }
    when (val f = file) {
        Load.Loading -> LoadingState(Modifier.fillMaxSize(), label = loading)
        is Load.Err -> ErrorState(f.message, onRetry = { attempt++ })
        is Load.Ok -> {
            var view by remember { mutableStateOf<VideoView?>(null) }
            DisposableEffect(f.value) { onDispose { view?.stopPlayback() } }
            LaunchedEffect(active) { if (!active) view?.pause() }
            AndroidView(
                modifier = Modifier.fillMaxSize(),
                factory = { c ->
                    VideoView(c).apply {
                        val mc = MediaController(c)
                        mc.setAnchorView(this)
                        setMediaController(mc)
                        setVideoPath(f.value.absolutePath)
                        setOnPreparedListener { seekTo(1) }
                        view = this
                    }
                },
            )
        }
    }
}
