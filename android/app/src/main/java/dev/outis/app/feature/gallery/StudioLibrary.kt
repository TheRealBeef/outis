package dev.outis.app.feature.gallery

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.rememberAuthImageLoader
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.delay
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import java.net.URLEncoder

/** One Studio > Animation library row (src/studio/library.py `_row` + organisation). */
@Serializable
data class StudioRow(
    val ref: String,
    val kind: String,
    val name: String = "",
    val label: String = "",
    val builtin: Boolean = false,
    val description: String = "",
    val updated: JsonElement? = null,
    val where: String = "",
    val folder: String = "",
    val tags: List<String> = emptyList(),
    val collections: List<String> = emptyList(),
    /** Rig pose thumbnail (inline SVG). */
    val svg: String? = null,
    /** Storyboard: the gallery id of its render. */
    val visual: String? = null,
    /** Sound effect file. */
    val url: String? = null,
    val template: String? = null,
) {
    val title: String get() = label.ifBlank { name }
}

@Serializable
data class StudioKind(val kind: String, val label: String = "")

/** `GET /api/studio/library` (src/studio/routes.py). */
@Serializable
data class StudioListing(
    val items: List<StudioRow> = emptyList(),
    val kinds: List<StudioKind> = emptyList(),
    val folders: List<String> = emptyList(),
    val tags: List<String> = emptyList(),
    val collections: List<String> = emptyList(),
    val counts: Map<String, Int> = emptyMap(),
)

/** `GET /api/studio/library/item` (vault kinds and built-ins; storyboards / edit lists / sounds have none). */
@Serializable
data class StudioItemData(val ref: String = "", val kind: String = "", val builtin: Boolean = false, val data: JsonElement? = null)

/** Read-only client of `/api/studio/library*`. */
class StudioApi(private val api: OutisApi) {
    suspend fun list(q: String, kind: String?, folder: String?): StudioListing =
        api.get("/api/studio/library", mapOf("q" to q.takeIf { it.isNotBlank() }, "kind" to kind, "folder" to folder))
            .decode(StudioListing.serializer())

    suspend fun item(ref: String): StudioItemData = api.get("/api/studio/library/item", mapOf("ref" to ref)).decode(StudioItemData.serializer())
}

/** Pure Studio helpers (JVM-tested). */
object StudioLogic {
    /** Kinds whose rows open in their own window (web: storyboard / video windows, sound player): no item JSON. */
    val OWN_WINDOW = setOf("storyboard", "video", "sfx")

    /** Rows grouped by kind in the server's kind order; a kind the listing does not name follows, empty groups dropped. */
    fun grouped(listing: StudioListing): List<Pair<StudioKind, List<StudioRow>>> {
        val order = listing.kinds.map { it.kind }
        val extra = listing.items.map { it.kind }.distinct().filter { it !in order }
        return (order + extra).mapNotNull { k ->
            val rows = listing.items.filter { it.kind == k }
            if (rows.isEmpty()) null else (listing.kinds.firstOrNull { it.kind == k } ?: StudioKind(k, k)) to rows
        }
    }

    /** Kind label of [kind] ("Rigs", ...), else the key. */
    fun kindLabel(listing: StudioListing?, kind: String): String = listing?.kinds?.firstOrNull { it.kind == kind }?.label?.ifBlank { null } ?: kind

    /** The row's second line: where it lives (chat / project), Built-in, description, folder. */
    fun subtitle(r: StudioRow): String? = listOfNotNull(
        r.where.ifBlank { null }, if (r.builtin) "Built-in" else null, r.description.ifBlank { null }, r.folder.ifBlank { null }?.let { "Folder: $it" },
    ).joinToString(" · ").ifEmpty { null }

    /** Web window a row opens in (storyboards, edit lists, sounds): `/#open=<key>`; null for vault kinds. */
    fun webPath(r: StudioRow): String? = when (r.kind) {
        "storyboard" -> "/#open=storyboard"
        "video" -> "/#open=video"
        "sfx" -> "/#open=studio"
        else -> null
    }

    /** Pretty JSON of an item's data, cut at [max] characters. */
    fun pretty(data: JsonElement?, max: Int = 20_000): String {
        val text = data?.let { prettyJson.encodeToString(JsonElement.serializer(), it) }.orEmpty()
        return if (text.length > max) text.take(max) + "\n…" else text
    }

    private val prettyJson = kotlinx.serialization.json.Json { prettyPrint = true; prettyPrintIndent = "  " }

    fun encode(s: String): String = URLEncoder.encode(s, "UTF-8")
}

private fun kindIcon(kind: String): ImageVector = when (kind) {
    "rig" -> OutisIcons.User
    "motion" -> OutisIcons.Play
    "expression", "face" -> OutisIcons.Smile
    "look" -> OutisIcons.Palette
    "template", "card" -> OutisIcons.LayoutTemplate
    "effect" -> OutisIcons.Sparkles
    "storyboard" -> OutisIcons.Kanban
    "video" -> OutisIcons.Video
    "sfx" -> OutisIcons.Music
    else -> OutisIcons.Layers
}

/**
 * Studio > Animation library, read only (web static/js/gallery/animLibrary.js): search, kind chips, folder chips, rows
 * grouped by kind; a row opens [StudioItemScreen]. Organising (folders, tags, Trash) is on the web.
 */
@Composable
internal fun StudioLibraryTab(ctx: FeatureContext, onOpen: (StudioRow, StudioListing?) -> Unit, onWeb: (String, String) -> Unit) {
    val api = remember { StudioApi(ctx.container.api) }
    var search by rememberSaveable { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var kind by rememberSaveable { mutableStateOf<String?>(null) }
    var folder by rememberSaveable { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var state by remember { mutableStateOf<Load<StudioListing>>(Load.Loading) }
    var known by remember { mutableStateOf<StudioListing?>(null) }
    LaunchedEffect(search) { delay(300); query = search.trim() }
    LaunchedEffect(query, kind, folder, reload) {
        val r = loadOf { api.list(query, kind, folder) }
        if (r is Load.Ok && kind == null && folder == null && query.isEmpty()) known = r.value
        state = r
    }
    val chips = known ?: (state as? Load.Ok)?.value
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
        item {
            SearchField(search, { search = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search the library")
            chips?.let { l ->
                PillRow {
                    Pill("All", selected = kind == null, onClick = { kind = null })
                    l.kinds.filter { (l.counts[it.kind] ?: 0) > 0 }.forEach { k ->
                        Pill(k.label.ifBlank { k.kind }, selected = kind == k.kind, count = l.counts[k.kind], onClick = { kind = if (kind == k.kind) null else k.kind })
                    }
                }
                if (l.folders.isNotEmpty()) PillRow {
                    Pill("All folders", selected = folder == null, icon = OutisIcons.Folder, onClick = { folder = null })
                    Pill("Not in a folder", selected = folder == "", onClick = { folder = if (folder == "") null else "" })
                    l.folders.forEach { f -> Pill(f, selected = folder == f, onClick = { folder = if (folder == f) null else f }) }
                }
            }
            Text("Organising (folders, tags, Trash) and editing are on the web.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        }
        when (val s = state) {
            Load.Loading -> item { LoadingState() }
            is Load.Err -> item { ErrorState(s.message, onRetry = { reload++ }) }
            is Load.Ok -> {
                val groups = StudioLogic.grouped(s.value)
                if (groups.isEmpty()) item {
                    EmptyState(if (query.isNotEmpty() || kind != null || folder != null) "Nothing matches" else "The library is empty",
                        body = "Rigs, motion clips, looks, templates and storyboards the agent or you save show here.", icon = OutisIcons.Layers)
                }
                groups.forEach { (k, rows) ->
                    item(key = "k:" + k.kind) {
                        CardGroup(k.label.ifBlank { k.kind }, count = rows.size) {
                            rows.forEachIndexed { i, r ->
                                ListRow(r.title, subtitle = StudioLogic.subtitle(r), icon = kindIcon(r.kind), chevron = true, divider = i < rows.lastIndex,
                                    onClick = { if (r.kind == "video" || r.kind == "sfx") onWeb(StudioLogic.webPath(r)!!, r.title) else onOpen(r, s.value) })
                            }
                        }
                    }
                }
            }
        }
    }
}

/** One library item, read only: name, kind, where, tags / collections, a preview (rig pose, storyboard render) and its JSON. */
@Composable
internal fun StudioItemScreen(ctx: FeatureContext, row: StudioRow, listing: StudioListing?, onClose: () -> Unit, onWeb: (String, String) -> Unit) {
    val api = remember { StudioApi(ctx.container.api) }
    val gallery = remember { GalleryApi(ctx.container.api) }
    val loader = rememberAuthImageLoader(ctx.container)
    val context = androidx.compose.ui.platform.LocalContext.current
    BackHandler(onBack = onClose)
    var data by remember(row.ref) { mutableStateOf<Load<StudioItemData>?>(null) }
    var render by remember(row.ref) { mutableStateOf<GalleryImage?>(null) }
    var playing by remember(row.ref) { mutableStateOf(false) }
    LaunchedEffect(row.ref) {
        if (row.kind !in StudioLogic.OWN_WINDOW) { data = Load.Loading; data = loadOf { api.item(row.ref) } }
        row.visual?.let { id -> attempt { gallery.get(id) }.onSuccess { render = it } }
    }
    val c = MaterialTheme.colorScheme
    Scaffold(topBar = { OutisTopBar(row.title, onBack = onClose, accentTitle = false) }) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = Space.gutter, vertical = Space.sm),
            verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(listOfNotNull(StudioLogic.kindLabel(listing, row.kind), if (row.builtin) "Built-in" else null, row.where.ifBlank { null })
                .joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = c.muted)
            if (row.description.isNotBlank()) Text(row.description, style = MaterialTheme.typography.bodyMedium)
            if (row.folder.isNotBlank()) Text("Folder: ${row.folder}", style = MaterialTheme.typography.bodySmall, color = c.muted)
            if (row.tags.isNotEmpty() || row.collections.isNotEmpty()) PillRow(contentPadding = PaddingValues(0.dp)) {
                row.tags.forEach { Pill(it, icon = OutisIcons.Tag) }
                row.collections.forEach { Pill(it, icon = OutisIcons.Layers) }
            }
            row.svg?.takeIf { it.isNotBlank() }?.let { dev.outis.app.feature.chat.render.SvgBlock(it) }
            render?.let { img ->
                Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.fillMaxWidth()) {
                    val model: Any = if (playing && img.animated) AnimatedImages.request(context, img.playable) else img.still
                    AsyncImage(model, img.title, imageLoader = loader, modifier = Modifier.fillMaxWidth().heightIn(max = 320.dp).clip(OutisShapes.card))
                    if (img.animated) GhostButton(if (playing) "Stop animation" else "Play animation", onClick = { playing = !playing },
                        icon = if (playing) OutisIcons.Pause else OutisIcons.Play, small = true)
                }
            }
            StudioLogic.webPath(row)?.let { path -> GhostButton("Open on the web", onClick = { onWeb(path, row.title) }, icon = OutisIcons.OpenExternal, small = true) }
            when (val d = data) {
                null -> Unit
                Load.Loading -> LoadingState()
                is Load.Err -> ErrorState(d.message, onRetry = null)
                is Load.Ok -> {
                    SectionHeader("Definition", gutter = 0.dp)
                    Text(StudioLogic.pretty(d.value.data), style = OutisText.code, color = c.onSurface)
                }
            }
        }
    }
}

/** Notice for web windows without a native view (storyboard Adjust, video timeline): open them in the web view. */
@Composable
internal fun WebOnlyNotice(what: String, onOpen: () -> Unit) {
    CardGroup(null) {
        ListRow("$what opens on the web", subtitle = "There is no phone view of it yet; this opens the web window here.",
            icon = OutisIcons.OpenExternal, chevron = true, onClick = onOpen)
    }
}
