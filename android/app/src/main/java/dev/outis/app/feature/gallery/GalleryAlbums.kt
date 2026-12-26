package dev.outis.app.feature.gallery

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.widget.Toast
import androidx.activity.compose.BackHandler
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
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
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
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.clickOrLongPress
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.rememberAuthImageLoader
import dev.outis.app.feature.workspace.ui.FileIcons
import kotlinx.coroutines.launch

/**
 * Albums tab, the Gallery's first view (gallery/index.js `_renderAlbumsGrid`): All images (one-offs), the built-in
 * albums (derived, read-only, empty ones hidden), then the user's albums with cover and count; search, New album,
 * per-album Open / Upload here / Rename / Delete (user albums), Select for bulk delete. [onOpen] null = All images.
 */
@Composable
internal fun AlbumsTab(api: GalleryApi, st: GalleryState, snack: SnackbarHostState, onOpen: (Album?) -> Unit, onUpload: (Album) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val loader = rememberAuthImageLoader(api.raw)
    var search by rememberSaveable { mutableStateOf("") }
    var menu by remember { mutableStateOf<Album?>(null) }
    var renaming by remember { mutableStateOf<Album?>(null) }
    var deleting by remember { mutableStateOf<List<Album>>(emptyList()) }
    var creating by remember { mutableStateOf(false) }
    var selecting by remember { mutableStateOf(false) }
    val selected = remember { mutableStateListOf<String>() }
    BackHandler(enabled = selecting) { selecting = false; selected.clear() }
    val all = st.allImages
    val shown = (listOfNotNull(all?.takeIf { search.isBlank() && !selecting }?.let {
        Album(id = "", name = "All images", count = it.count, coverUrl = it.coverUrl)
    }) + st.albums.filter { !selecting || !it.builtin })
        .filter { search.isBlank() || it.name.contains(search.trim(), ignoreCase = true) }

    fun fail(e: Throwable) = Toast.makeText(context, e.userText(), Toast.LENGTH_LONG).show()
    fun delete(list: List<Album>) = scope.launch {
        var failed = 0
        list.forEach { a -> attempt { api.deleteAlbum(a.id) }.onFailure { failed++ } }
        if (st.query.album in list.map { it.id }) st.query = st.query.copy(album = null)
        selecting = false; selected.clear()
        st.refresh()
        snack.showSnackbar(if (failed > 0) "Failed to delete $failed of ${list.size} albums"
            else if (list.size == 1) "Album deleted" else "Deleted ${GalleryLogic.albums(list.size)}")
    }

    Column(Modifier.fillMaxSize()) {
        if (selecting) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("${selected.size} selected", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                GhostButton("All", small = true, onClick = { selected.clear(); selected.addAll(shown.filter { !it.builtin && it.id.isNotEmpty() }.map { it.id }) })
                DangerButton("Delete", small = true, enabled = selected.isNotEmpty(), onClick = { deleting = st.albums.filter { it.id in selected } })
                OutisIconButton(OutisIcons.Cross, "Cancel", onClick = { selecting = false; selected.clear() })
            }
        } else {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                SearchField(search, { search = it }, Modifier.weight(1f), placeholder = "Search albums")
                GhostButton("Select", small = true, enabled = st.albums.any { !it.builtin }, onClick = { selecting = true })
                PrimaryButton("New album", small = true, icon = OutisIcons.Plus, onClick = { creating = true })
            }
        }
        SectionHeader("Albums", count = st.albums.size.takeIf { it > 0 })
        if (shown.isEmpty() && search.isNotBlank()) {
            EmptyState(if (st.albums.isEmpty()) "No albums yet." else "No albums match.", icon = FileIcons.Album,
                actionLabel = if (st.albums.isEmpty()) "New album" else null, onAction = { creating = true })
        } else {
            LazyVerticalGrid(GridCells.Adaptive(Space.xxl * 5), Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = Space.gutter - Space.xs, vertical = Space.xs)) {
                items(shown, key = { it.id }) { a ->
                    val isSel = a.id in selected
                    val c = MaterialTheme.colorScheme
                    Column(
                        Modifier.padding(Space.xs).clip(OutisShapes.card).background(c.card)
                            .border(if (isSel) Borders.focused else Borders.width, if (isSel) c.accentBorder else c.border, OutisShapes.card)
                            .clickOrLongPress(
                                onClick = { if (selecting) { if (isSel) selected.remove(a.id) else selected.add(a.id) } else onOpen(a.takeIf { it.id.isNotEmpty() }) },
                                onLongClick = { if (!selecting && a.id.isNotEmpty()) menu = a },
                            ),
                    ) {
                        Box(Modifier.fillMaxWidth().aspectRatio(1.4f).background(c.background)) {
                            val cover = GalleryLogic.authImageOf(a.coverUrl)
                            if (cover != null) AsyncImage(cover, a.name, imageLoader = loader, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                            else Icon(FileIcons.Album, null, tint = c.muted, modifier = Modifier.align(Alignment.Center).size(Dimens.icon))
                            if (selecting && isSel) Icon(OutisIcons.Check, "Selected", tint = c.accent, modifier = Modifier.align(Alignment.TopEnd).padding(Space.xs).size(Dimens.icon))
                        }
                        Row(Modifier.fillMaxWidth().padding(start = Space.md, end = Space.xxs), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f).padding(vertical = Space.sm)) {
                                Text(a.name, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(GalleryLogic.images(a.count) + when { a.id.isEmpty() -> " · one-offs"; a.builtin -> " · built-in"; else -> "" },
                                    style = MaterialTheme.typography.labelSmall, color = c.muted)
                            }
                            if (!selecting && !a.builtin && a.id.isNotEmpty()) OutisIconButton(FileIcons.MoreVert, "More actions", onClick = { menu = a })
                        }
                    }
                }
            }
        }
    }
    menu?.let { a ->
        if (a.builtin) ActionSheet(a.name, listOf(SheetAction("Open", FileIcons.Image) { onOpen(a) }), onDismiss = { menu = null })
        else ActionSheet(a.name, listOf(
            SheetAction("Open", FileIcons.Image) { onOpen(a) },
            SheetAction("Upload here", FileIcons.Upload) { onUpload(a) },
            SheetAction("Rename", FileIcons.Edit) { renaming = a },
            SheetAction("Delete", FileIcons.Trash, danger = true) { deleting = listOf(a) },
        ), onDismiss = { menu = null })
    }
    renaming?.let { a ->
        NameDialog("Rename album", a.name, confirm = "Rename", onDismiss = { renaming = null }) { name ->
            renaming = null
            if (name != a.name) scope.launch {
                attempt { api.updateAlbum(a.id, name = name) }.onSuccess { st.refresh(); snack.showSnackbar("Album renamed") }.onFailure { snack.showSnackbar("Rename failed") }
            }
        }
    }
    if (deleting.isNotEmpty()) {
        val list = deleting
        ConfirmDialog(
            "Delete album",
            if (list.size == 1) "Delete album \"${list[0].name}\"? Photos inside will stay in your library."
            else "Delete ${GalleryLogic.albums(list.size)}? Photos inside will stay in your library.",
            "Delete", danger = true, onDismiss = { deleting = emptyList() },
        ) { delete(list) }
    }
    if (creating) {
        NameDialog("New album", "", label = "Name", onDismiss = { creating = false }) { name ->
            creating = false
            scope.launch { attempt { api.createAlbum(name) }.onFailure(::fail); st.refresh() }
        }
    }
}


/**
 * "Move to album…" (gallery/albumPicker.js): the user's albums plus a new one; [ids] move into the pick (an image sits
 * in one user album). [onDone] true when something was added.
 */
@Composable
internal fun AlbumPickerSheet(api: GalleryApi, st: GalleryState, ids: List<String>, snack: SnackbarHostState, onDone: (Boolean) -> Unit) {
    val scope = rememberCoroutineScope()
    var naming by remember { mutableStateOf(false) }
    fun add(albumId: String) = scope.launch {
        attempt { api.addToAlbum(albumId, ids) }
            .onSuccess { n -> snack.showSnackbar(if (n > 0) "Moved ${GalleryLogic.images(n)} to the album" else "Already in that album"); onDone(n > 0) }
            .onFailure { snack.showSnackbar(it.userText()); onDone(false) }
    }
    val mine = GalleryLogic.userAlbums(st.albums)
    dev.outis.app.core.ui.components.OutisSheet(onDismiss = { onDone(false) }, title = if (ids.size > 1) "Move ${ids.size} images to album" else "Move to album", fullHeight = false) {
        dev.outis.app.core.ui.components.CardGroup(null) {
            mine.forEachIndexed { i, a ->
                dev.outis.app.core.ui.components.ListRow(a.name, icon = FileIcons.Album, divider = i < mine.lastIndex, onClick = { add(a.id) })
            }
        }
        Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.End) {
            PrimaryButton("New album", small = true, icon = OutisIcons.Plus, onClick = { naming = true })
        }
    }
    if (naming) {
        NameDialog("New album", "", label = "Name", onDismiss = { naming = false }) { name ->
            naming = false
            scope.launch { attempt { api.createAlbum(name) }.onSuccess { id -> if (id != null) add(id) else onDone(false) }.onFailure { snack.showSnackbar(it.userText()) } }
        }
    }
}
