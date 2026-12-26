package dev.outis.app.feature.trash

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.unit.dp
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/**
 * Archive & Trash (web data/archiveWindow.js, registry `archive`, view `trash`): Archive tab (library/ArchivePane,
 * `GET /api/archive`) and the one Trash for every area (data/trash.js; src/data/routes/trash.py). `ctx.arg` per
 * [ArchiveTrashArg]: `archive[:<kind>]`, `trash[:<source>]`, `tidy:documents` / `tidy:research`.
 */
val archiveFeature = FeatureEntry(
    key = DeepLinks.ARCHIVE,
    label = "Archive & Trash",
    icon = OutisIcons.Archive,
    content = { ctx -> ArchiveTrashScreen(ctx) },
)

/** What the Archive & Trash window opens on (pure: JVM-tested). */
data class ArchiveTrashArg(val trash: Boolean, val kind: String? = null, val source: String = "", val tidy: String? = null) {
    companion object {
        fun parse(arg: String?): ArchiveTrashArg {
            val a = arg?.trim().orEmpty()
            return when {
                a.startsWith("tidy:") -> ArchiveTrashArg(trash = true, tidy = a.removePrefix("tidy:").ifBlank { null })
                a == DeepLinks.TRASH_ARG -> ArchiveTrashArg(trash = true)
                a.startsWith("${DeepLinks.TRASH_ARG}:") -> ArchiveTrashArg(trash = true, source = a.substringAfter(':').trim())
                a.startsWith("${DeepLinks.ARCHIVE_ARG}:") -> ArchiveTrashArg(trash = false, kind = a.substringAfter(':').trim().ifEmpty { null })
                else -> ArchiveTrashArg(trash = false)
            }
        }
    }
}

/**
 * The Archive & Trash window. The Trash tab's menu also runs the clean-ups that fill it (data/housekeepingRuns.js):
 * Library documents Tidy (one "Documents Tidy" run) and old Research Tidy, each a recorded run with the after-action
 * sheet; `tidy:documents` / `tidy:research` starts one at once (the palette's actions).
 */
@Composable
private fun ArchiveTrashScreen(ctx: dev.outis.app.feature.shell.FeatureContext) {
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val api = ctx.container.api
    val tidy = remember { TidyState() }
    var menu by remember { mutableStateOf(false) }
    var paneKey by remember { mutableIntStateOf(0) }
    val toast: (String) -> Unit = { m -> scope.launch { snack.showSnackbar(m) } }
    val docsTidy = rememberDocsTidy(api, tidy, toast) { paneKey++ }
    fun tidyDocuments() = docsTidy.start()
    fun tidyResearch() = scope.launch { runTidy(api, tidy, "research_tidy", kotlinx.serialization.json.buildJsonObject { }, "Tidying research", toast) }
    val start = remember(ctx.arg) { ArchiveTrashArg.parse(ctx.arg) }
    var trashTab by rememberSaveable(ctx.arg) { mutableStateOf(start.trash) }
    LaunchedEffect(start) {
        when (start.tidy) {
            "documents" -> tidyDocuments()
            "research" -> tidyResearch()
        }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            androidx.compose.foundation.layout.Column {
                OutisTopBar("Archive & Trash", onBack = ctx.onBack, icon = OutisIcons.Archive, divider = false) {
                    androidx.compose.foundation.layout.Box {
                        dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { menu = true })
                        androidx.compose.material3.DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                            androidx.compose.material3.DropdownMenuItem(text = { Text("Tidy library documents") }, onClick = { menu = false; trashTab = true; tidyDocuments() })
                            androidx.compose.material3.DropdownMenuItem(text = { Text("Tidy old research") }, onClick = { menu = false; trashTab = true; tidyResearch() })
                        }
                    }
                }
                UnderlineTabs(listOf(TabItem("Archive"), TabItem("Trash")), if (trashTab) 1 else 0, { trashTab = it == 1 })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        androidx.compose.foundation.layout.Column(Modifier.padding(pad)) {
            if (!trashTab) {
                dev.outis.app.feature.library.ArchivePane(ctx, snack, start.kind)
            } else {
                TidyHost(api, tidy, onOpenAutomations = { ctx.openFeature("automations", it) }, onChanged = { paneKey++ }, toast = toast)
                androidx.compose.runtime.key(paneKey) {
                    TrashPane(TrashApi(api), snack, initialFilter = start.source,
                        onOpenAutomations = { ctx.openFeature("automations", it) })
                }
            }
        }
    }
}

private sealed interface TrashState {
    data object Loading : TrashState
    data class Err(val message: String) : TrashState
    data class Ok(val data: TrashList) : TrashState
}

/**
 * The Trash list: search, source pills, Restore / Delete forever per row, Empty trash / Empty these.
 * The Trash tab of Archive & Trash.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TrashPane(
    api: TrashApi,
    snack: SnackbarHostState,
    modifier: Modifier = Modifier,
    initialFilter: String = "",
    showTitle: Boolean = true,
    onOpenAutomations: ((String) -> Unit)? = null,
) {
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<TrashState>(TrashState.Loading) }
    var reload by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var filter by rememberSaveable { mutableStateOf(initialFilter) }
    var query by rememberSaveable { mutableStateOf("") }
    var acting by remember { mutableStateOf<TrashItem?>(null) }
    var purging by remember { mutableStateOf<TrashItem?>(null) }
    var emptying by remember { mutableStateOf(false) }
    var emptyRun by remember { mutableStateOf<HkRun?>(null) }

    LaunchedEffect(reload) {
        state = try {
            TrashState.Ok(api.list())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (state is TrashState.Ok && refreshing) state else TrashState.Err(e.userText())
        }
        refreshing = false
    }

    fun drop(it: TrashItem) {
        val s = state as? TrashState.Ok ?: return
        state = TrashState.Ok(s.data.copy(items = s.data.items.filterNot { x -> x.source == it.source && x.id == it.id }))
    }

    fun restore(it: TrashItem) {
        scope.launch {
            try {
                val res = api.restore(it.source, it.id)
                drop(it)
                val replaced = res.replaced
                if (replaced == null) {
                    snack.showSnackbar("Restored \"${it.title}\"")
                } else {
                    val r = snack.showSnackbar("Restored; the default copy that replaced it is in the Trash", actionLabel = "Undo", duration = SnackbarDuration.Long)
                    if (r == SnackbarResult.ActionPerformed) { attempt { api.restore(replaced.source, replaced.id) }; reload++ }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack.showSnackbar("Restore failed: ${e.userText()}")
            }
        }
    }

    fun purge(it: TrashItem) {
        scope.launch {
            try {
                api.purge(it.source, it.id)
                drop(it)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack.showSnackbar("Delete failed: ${e.userText()}")
            }
        }
    }

    fun empty() {
        scope.launch {
            try {
                val (out, run) = api.emptyWithRun(filter.ifBlank { null })
                if (run != null && !run.quiet) emptyRun = run
                else snack.showSnackbar(out.run?.result ?: "Deleted ${out.purged} forever")
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack.showSnackbar("Emptying the Trash failed: ${e.userText()}")
            }
            reload++
        }
    }

    emptyRun?.let { r ->
        HousekeepingRunSheet(api.api, r, onClose = { emptyRun = null; reload++ }, onOpenAutomations = onOpenAutomations,
            onUndone = { reload++ }, onMessage = { m -> scope.launch { snack.showSnackbar(m) } })
    }
    PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ }, modifier = modifier.fillMaxSize()) {
        when (val s = state) {
            TrashState.Loading -> LoadingState(Modifier.fillMaxSize(), label = "Loading the Trash")
            is TrashState.Err -> ErrorState("Couldn't load the Trash. ${s.message}", onRetry = { state = TrashState.Loading; reload++ })
            is TrashState.Ok -> {
                val data = s.data
                val rows = TrashLogic.visible(data.items, filter, query)
                val chips = TrashLogic.chips(data.items, data.sources, filter)
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                    trashHeader(
                        showTitle = showTitle,
                        count = data.items.size,
                        keepDays = data.keepDays,
                        emptyLabel = if (filter.isEmpty()) "Empty trash" else "Empty these",
                        canEmpty = data.items.isNotEmpty(),
                        onEmpty = { emptying = true },
                    )
                    if (data.items.isNotEmpty()) item(key = "search") {
                        SearchField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search trash…")
                    }
                    if (data.items.isNotEmpty()) item(key = "chips") {
                        PillRow {
                            chips.forEach { c -> Pill(c.label, selected = filter == c.key, onClick = { filter = c.key }, count = c.count) }
                        }
                    }
                    if (rows.isEmpty()) {
                        item(key = "empty") {
                            if (data.items.isEmpty()) {
                                EmptyState("The Trash is empty.", icon = TrashIcons.Trash)
                            } else {
                                EmptyState("Nothing in the Trash matches.", icon = TrashIcons.Search, actionLabel = "Clear search",
                                    onAction = { query = ""; filter = "" })
                            }
                        }
                    } else {
                        item(key = "gap") { Box(Modifier.padding(top = Space.sm)) }
                        cardItems(rows, key = { "${it.source}:${it.id}" }) { it ->
                            ListRow(
                                title = it.title,
                                subtitle = TrashLogic.meta(it, data.keepDays),
                                icon = TrashIcons.forSource(it.source),
                                trailing = { GhostButton("Restore", onClick = { restore(it) }, icon = TrashIcons.Restore, small = true) },
                                onClick = { acting = it },
                                onLongClick = { acting = it },
                            )
                        }
                    }
                }
                if (emptying) {
                    val label = data.sources.firstOrNull { it.key == filter }?.label?.takeIf { filter.isNotEmpty() } ?: filter.ifBlank { null }
                    val n = if (filter.isEmpty()) data.items.size else data.items.count { it.source == filter }
                    OutisDialog(
                        onDismiss = { emptying = false },
                        title = if (filter.isEmpty()) "Empty trash" else "Empty these",
                        text = { Text(TrashLogic.emptyConfirm(n, label)) },
                        confirmButton = { DangerButton("Empty trash", onClick = { emptying = false; empty() }, small = true) },
                        dismissButton = { GhostButton("Cancel", onClick = { emptying = false }, small = true) },
                    )
                }
            }
        }
    }

    acting?.let { a ->
        ActionSheet(a.title, listOf(
            SheetAction("Restore", TrashIcons.Restore) { restore(a) },
            SheetAction("Delete forever", TrashIcons.Trash, danger = true) { purging = a },
        ), onDismiss = { acting = null })
    }
    purging?.takeIf { it.source == PROJECTS }?.let { p ->
        dev.outis.app.feature.projects.PurgeProjectSheet(api.api, p.id, p.title, onDismiss = { purging = null },
            onConfirmed = { purging = null; purge(p) })
    }
    purging?.takeIf { it.source != PROJECTS }?.let { p ->
        OutisDialog(
            onDismiss = { purging = null },
            title = "Delete forever",
            text = { Text(TrashLogic.purgeConfirm(p.title)) },
            confirmButton = { DangerButton("Delete forever", onClick = { purging = null; purge(p) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { purging = null }, small = true) },
        )
    }
}

private const val PROJECTS = "projects"

private fun LazyListScope.trashHeader(showTitle: Boolean, count: Int, keepDays: Int, emptyLabel: String, canEmpty: Boolean, onEmpty: () -> Unit) {
    item(key = "head") {
        SectionHeader(
            "All deleted items",
            count = count.takeIf { it > 0 },
            action = if (canEmpty) ({ DangerButton(emptyLabel, onClick = onEmpty, small = true) }) else null,
        )
    }
    item(key = "desc") {
        Text(
            TrashLogic.description(keepDays),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
        )
    }
}

/** Line icons per Trash source (paths from static/js/data/trash.js:22-43). */
object TrashIcons {
    val Trash: ImageVector get() = OutisIcons.Trash
    val Restore: ImageVector get() = OutisIcons.Restore
    val Search: ImageVector get() = OutisIcons.Search
    private val Page: ImageVector get() = OutisIcons.File
    private val Folder: ImageVector get() = OutisIcons.Folder
    private val Doc: ImageVector get() = OutisIcons.FileText
    private val Chat: ImageVector get() = OutisIcons.Chat
    private val Image: ImageVector get() = OutisIcons.Image
    private val Task: ImageVector get() = OutisIcons.Tasks
    private val TaskList: ImageVector get() = OutisIcons.ListChecks
    private val User: ImageVector get() = OutisIcons.User
    private val Clock: ImageVector get() = OutisIcons.Clock
    private val Repeat: ImageVector get() = OutisIcons.Automations
    private val Bookmark: ImageVector get() = OutisIcons.Memory
    private val Bolt: ImageVector get() = OutisIcons.Skills
    private val Pen: ImageVector get() = OutisIcons.Draft

    fun forSource(source: String): ImageVector = when (source) {
        "pages", "project_files" -> Page
        "folders", "projects" -> Folder
        "chats" -> Chat
        "wiki_images" -> Image
        "tasks" -> Task
        "task_lists" -> TaskList
        "research" -> Search
        "users" -> User
        "automation_runs" -> Clock
        "automations" -> Repeat
        "memories" -> Bookmark
        "skills" -> Bolt
        "editor_drafts" -> Pen
        else -> Doc
    }
}
