package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.clickable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.outis.app.core.platform.events.LiveRefresh
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.CardHeader
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.network.SeenMark
import dev.outis.app.core.ui.components.NewSinceBar
import dev.outis.app.core.ui.components.SeenBadge
import dev.outis.app.core.ui.components.SeenDiffBlock
import dev.outis.app.feature.library.KnowledgeSeen
import dev.outis.app.feature.library.rememberSeenList
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive

// ── Wiki home ───────────────────────────────────────────────────

/** The wiki's tabs, as the web Library's: Pages | Open items (counts the questions to answer) | Formats. */
@Composable
fun WikiTabs(ui: NotesUi) {
    val header: @Composable () -> Unit = { Text("Wiki", style = MaterialTheme.typography.titleLarge) }
    var tab by rememberSaveable { mutableStateOf(0) }
    val questions = dev.outis.app.feature.today.rememberKnowledgeQuestions(ui.ctx.container.api, dev.outis.app.feature.today.QuestionHome.Wiki)
    var lines by remember { mutableStateOf(0) }
    var countReload by remember { mutableStateOf(0) }
    OnLive("wiki") { countReload++ }
    LaunchedEffect(countReload) {
        attempt { ui.api.openItems("open", OpenItemsText.QUESTION, "", "", limit = 1) }.onSuccess { lines = it.open[OpenItemsText.QUESTION] ?: 0 }
    }
    val waiting = questions.count + lines
    val tabs: @Composable () -> Unit = {
        dev.outis.app.core.ui.components.UnderlineTabs(
            listOf(
                dev.outis.app.core.ui.components.TabItem("Pages", NotesIcons.Page),
                dev.outis.app.core.ui.components.TabItem("Open items", OpenItemsIcon, count = waiting.takeIf { it > 0 }),
                dev.outis.app.core.ui.components.TabItem("Formats", FormatsIcon),
            ),
            selected = tab, onSelect = { tab = it }, scrollable = true,
        )
    }
    val top: @Composable () -> Unit = {
        Column {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically) { header() }
            tabs()
        }
    }
    androidx.activity.compose.BackHandler(enabled = tab != 0) { tab = 0 }
    when (tab) {
        1 -> OpenItemsScreen(ui, top = top, questions = questions)
        2 -> FormatsScreen(ui, top = top)
        else -> WikiHome(ui, header, tabs)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WikiHome(ui: NotesUi, header: @Composable () -> Unit, tabs: @Composable () -> Unit = {}) {
    var tree by remember { mutableStateOf<TreeResponse?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var refreshing by remember { mutableStateOf(false) }
    var reload by remember { mutableStateOf(0) }
    var folder by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var hits by remember { mutableStateOf<List<SearchHit>?>(null) }
    var searchError by remember { mutableStateOf<String?>(null) }
    var showInternal by remember { mutableStateOf(ui.prefs.showInternal) }
    var menu by remember { mutableStateOf(false) }
    var newMenu by remember { mutableStateOf(false) }
    var newPage by remember { mutableStateOf(false) }
    var templatePick by remember { mutableStateOf(false) }
    var tagFilter by remember { mutableStateOf("") }
    var tags by remember { mutableStateOf<List<TagCount>>(emptyList()) }
    var folderMenu by remember { mutableStateOf<String?>(null) }
    var pageMenu by remember { mutableStateOf<TreeItem?>(null) }
    var fileMenu by remember { mutableStateOf<TreeItem?>(null) }
    var ask by remember { mutableStateOf<TreeAsk?>(null) }
    var reviewOpen by remember { mutableStateOf(false) }
    var exportOpen by remember { mutableStateOf(false) }
    var whereOpen by remember { mutableStateOf(false) }
    var selecting by remember { mutableStateOf(false) }
    var picked by remember { mutableStateOf(setOf<String>()) }
    var bulkOpen by remember { mutableStateOf(false) }
    var pulling by remember { mutableStateOf<List<String>?>(null) }
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val context = androidx.compose.ui.platform.LocalContext.current
    val ops = remember(ui) { TreeOps(ui) { reload++ } }
    val tidy = rememberTidy(ui) { reload++ }
    val marks = rememberSeenList(ui.ctx.container.api, KnowledgeSeen.WIKI, reload)
    var newOnly by remember { mutableStateOf(false) }
    fun open(path: String, id: String? = null) { marks.opened(id, path); ui.openPage(path) }
    val importer = androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        ui.scope.launch {
            attempt { importUris(ui, context, uris) }
                .onSuccess { out ->
                    val job = out.job?.takeIf { it.isNotBlank() }
                    if (job != null) ui.undoable(out.message()) { ui.api.undoJob(job); reload++ } else ui.toast(out.message())
                    reload++; out.runId?.let { id -> tidy.follow(id, out.automationName) }
                }
                .onFailure { ui.toast(it.userText()) }
        }
    }

    OnLive(LiveRefresh.WIKI, LiveRefresh.SKILLS) { reload++ }
    LaunchedEffect(reload) {
        attempt { ui.api.tree() }.onSuccess { tree = it; error = null }.onFailure { error = "Couldn't load the wiki. ${it.userText()}" }
        tags = attempt { ui.api.tags() }.getOrDefault(tags)
        refreshing = false
    }
    LaunchedEffect(query, tagFilter, reload) {
        val q = query.trim()
        if (q.isEmpty() && tagFilter.isEmpty()) { hits = null; return@LaunchedEffect }
        delay(300)
        attempt { ui.api.search(q, tagFilter) }.onSuccess { hits = it; searchError = null }.onFailure { searchError = it.userText() }
    }
    val rules = remember(tree) { FolderRules.of(tree) }
    val allFolders = remember(tree) { tree?.items.orEmpty().filter { it.type == "folder" }.map { it.path }.sorted() }

    val internal = tree?.internal.orEmpty()
    val visible = remember(tree, showInternal) { tree?.let { WikiTree.visible(it.items, internal, showInternal) }.orEmpty() }
    LaunchedEffect(visible) { picked = WikiSelect.prune(picked, visible) }
    androidx.activity.compose.BackHandler(enabled = selecting && !drawer.isOpen) { selecting = false; picked = emptySet() }

    androidx.activity.compose.BackHandler(enabled = drawer.isOpen) { scope.launch { drawer.close() } }
    ModalNavigationDrawer(
        drawerState = drawer,
        gesturesEnabled = drawer.isOpen,
        drawerContent = {
            ModalDrawerSheet(drawerContainerColor = MaterialTheme.colorScheme.background, drawerShape = OutisShapes.card) {
                SectionHeader("Folders")
                FolderTree(visible, selected = folder) { f -> folder = f; query = ""; scope.launch { drawer.close() } }
            }
        },
    ) {
        Scaffold(
            containerColor = MaterialTheme.colorScheme.background,
            snackbarHost = { OutisSnackbarHost(ui.snackbar) },
            floatingActionButton = {
                Box {
                    FloatingActionButton(onClick = { newMenu = true }) { Icon(OutisIcons.Plus, "New page") }
                    DropdownMenu(expanded = newMenu, onDismissRequest = { newMenu = false }) {
                        DropdownMenuItem(text = { Text("Blank page") }, leadingIcon = { Icon(NotesIcons.Page, null) },
                            onClick = { newMenu = false; newPage = true })
                        DropdownMenuItem(text = { Text("From template") }, leadingIcon = { Icon(NotesIcons.Template, null) },
                            onClick = { newMenu = false; templatePick = true })
                    }
                }
            },
        ) { pad ->
            Column(Modifier.fillMaxSize().padding(pad)) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(Space.sm),
                ) {
                    OutisIconButton(NotesIcons.Folder, "Folders", onClick = { scope.launch { drawer.open() } }, bordered = true, size = Dimens.control)
                    header()
                    Spacer(Modifier.weight(1f))
                    OutisIconButton(NotesIcons.Calendar, "Today's note", onClick = { openDaily(ui) }, bordered = true, size = Dimens.control)
                    Box {
                        OutisIconButton(OutisIcons.More, "More actions", onClick = { menu = true }, bordered = true, size = Dimens.control)
                        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                            DropdownMenuItem(text = { Text("What goes where") }, leadingIcon = { Icon(NotesIcons.Map, null) },
                                onClick = { menu = false; whereOpen = true })
                            DropdownMenuItem(
                                text = { Text("Internal folders") },
                                leadingIcon = { Icon(if (showInternal) NotesIcons.BoxChecked else NotesIcons.Box, null) },
                                onClick = { showInternal = !showInternal; ui.prefs.showInternal = showInternal; menu = false },
                            )
                            DropdownMenuItem(text = { Text("Folder") }, leadingIcon = { Icon(NotesIcons.FolderNew, null) }, onClick = { menu = false; ask = TreeAsk.NewFolder("") })
                            DropdownMenuItem(text = { Text(if (selecting) "Cancel select" else "Select") }, leadingIcon = { Icon(OutisIcons.ListChecks, null) },
                                onClick = { menu = false; selecting = !selecting; picked = emptySet() })
                            if (selecting && picked.isNotEmpty()) DropdownMenuItem(text = { Text("Pull ${picked.size} into project…") },
                                leadingIcon = { Icon(NotesIcons.Move, null) }, onClick = { menu = false; pulling = picked.toList() })
                            DropdownMenuItem(text = { Text(tidy.label()) }, leadingIcon = { Icon(NotesIcons.Tidy, null) }, enabled = !tidy.running,
                                onClick = { menu = false; tidy.window("wiki_tidy") })
                            DropdownMenuItem(text = { Text("File chats") }, leadingIcon = { Icon(OutisIcons.Chat, null) }, onClick = { menu = false; fileRecentChats(ui) })
                            DropdownMenuItem(text = { Text("Import") }, leadingIcon = { Icon(NotesIcons.Import, null) },
                                onClick = { menu = false; importer.launch(arrayOf("text/markdown", "text/plain", "application/zip", "text/x-markdown", "application/octet-stream")) })
                            DropdownMenuItem(text = { Text("Export") }, leadingIcon = { Icon(NotesIcons.Export, null) }, onClick = { menu = false; exportOpen = true })
                            DropdownMenuItem(text = { Text("Review…") }, leadingIcon = { Icon(ReviewIcon, null) }, onClick = { menu = false; reviewOpen = true })
                            DropdownMenuItem(text = { Text("Lint") }, leadingIcon = { Icon(NotesIcons.Lint, null) }, onClick = { menu = false; ui.push(NotesScreen.Lint) })
                            DropdownMenuItem(text = { Text("Graph") }, leadingIcon = { Icon(NotesIcons.Graph, null) },
                                onClick = { menu = false; ui.openGraph() })
                            DropdownMenuItem(text = { Text("Rescan outside changes") }, leadingIcon = { Icon(OutisIcons.Refresh, null) }, onClick = { menu = false; ops.rescan() })
                        }
                    }
                }
                tabs()
                SearchField(query, { query = it }, Modifier.padding(horizontal = Space.gutter).padding(top = Space.sm), placeholder = "Search the wiki…")
                if (tags.isNotEmpty() || marks.count > 0 || newOnly) dev.outis.app.core.ui.components.PillRow {
                    if (marks.count > 0 || newOnly) dev.outis.app.core.ui.components.Pill("New", count = marks.count.takeIf { it > 0 }, selected = newOnly,
                        onClick = { newOnly = !newOnly })
                    tags.take(30).forEach { t ->
                        dev.outis.app.core.ui.components.Pill("#${t.tag}", count = t.count, selected = tagFilter == t.tag,
                            onClick = { tagFilter = if (tagFilter == t.tag) "" else t.tag })
                    }
                }
                if (marks.count > 0) NewSinceBar(marks.since, marks.count, onMarkAll = { marks.markAll(ui.snackbar) { reload++ } })
                PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ }, modifier = Modifier.fillMaxSize()) {
                    when {
                        newOnly -> {
                            val pages = remember(visible, marks.state) {
                                KnowledgeSeen.newOnly(visible.filter { it.type != "folder" }, marks.marks) { listOf(it.id, it.path) }
                            }
                            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl * 3)) {
                                if (pages.isEmpty()) item { EmptyState("Nothing new since you last looked") }
                                else cardItems(pages, key = { it.path }) { p ->
                                    val m = marks[p.id, p.path]
                                    Column {
                                        PageRow(p.name, p.path.substringBeforeLast('/', ""), "", p.stale, mark = m, moc = p.moc, untrusted = p.untrusted,
                                            onLongClick = { pageMenu = p }) { open(p.path, p.id) }
                                        if (m?.isChanged == true) SeenDiffBlock(m.diff, Modifier.padding(horizontal = Space.md, vertical = Space.xs))
                                    }
                                }
                            }
                        }
                        query.isNotBlank() || tagFilter.isNotEmpty() -> {
                            val shown = hits?.filter { showInternal || !WikiTree.isInternal(it.path, internal) }
                            when {
                                searchError != null && shown == null -> ErrorState(searchError!!, onRetry = { reload++ })
                                shown == null -> LoadingState()
                                shown.isEmpty() -> EmptyState(if (query.isBlank()) "No pages tagged #$tagFilter" else "No pages match \"$query\"")
                                else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl * 3)) {
                                    item { SectionHeader("Results", count = shown.size) }
                                    cardItems(shown, key = { it.id }) { h ->
                                        PageRow(h.title, h.path.substringBeforeLast('/', ""), h.line, h.stale, mark = marks[h.id, h.path],
                                            moc = h.moc, untrusted = h.untrusted,
                                            onLongClick = { pageMenu = visible.firstOrNull { p -> p.path == h.path } }) { open(h.path, h.id) }
                                    }
                                }
                            }
                        }
                        tree == null && error != null -> ErrorState(error!!, onRetry = { reload++ })
                        tree == null -> LoadingState()
                        else -> {
                            val kids = remember(visible, folder) { WikiTree.children(visible, folder) }
                            val toFile = remember(visible) { WikiTree.toFile(visible) }
                            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl * 3)) {
                                if (selecting) item(key = "select") {
                                    WikiSelectBar(picked.size, WikiSelect.allPicked(picked, kids), onAll = { picked = WikiSelect.toggleAll(picked, kids) },
                                        onBulk = { bulkOpen = true }, onCancel = { selecting = false; picked = emptySet() },
                                        onTrash = {
                                            val byPath = visible.associateBy { it.path }
                                            val ids = WikiFiles.pages(picked).mapNotNull { byPath[it]?.takeIf { p -> !p.readOnly }?.id }
                                            ops.requestTrash(ids, WikiFiles.files(picked)) { a -> ask = a }
                                            selecting = false; picked = emptySet()
                                        })
                                }
                                item {
                                    SectionHeader(if (folder.isEmpty()) "All pages" else folder.substringAfterLast('/'), count = kids.size, action = if (folder.isEmpty()) null else {
                                        { GhostButton("Up", { folder = folder.substringBeforeLast('/', "") }, icon = OutisIcons.Back, small = true) }
                                    })
                                }
                                if (kids.isEmpty()) item { EmptyState(if (folder.isEmpty()) "No pages yet. Tap + to write one." else "This folder is empty") }
                                else cardItems(kids, key = { it.path }) { it ->
                                    if (it.type == "folder") ListRow(it.name, icon = NotesIcons.Folder, chevron = true, onClick = { folder = it.path },
                                        meta = listOfNotNull(
                                            if (it.path == WikiTree.INBOX) toFile.takeIf { n -> n > 0 }?.let { n -> "$n to file" } else null,
                                            KnowledgeSeen.under(marks.marks, it.path).size.takeIf { n -> n > 0 }?.let { n -> "$n unread" },
                                        ).joinToString(" · ").ifEmpty { null },
                                        onLongClick = { folderMenu = it.path })
                                    else if (it.type == "file") ListRow(it.name, icon = OutisIcons.Paperclip,
                                        leading = (if (selecting) it.path in picked else null)?.let { p -> { PickBox(p) } },
                                        selected = selecting && it.path in picked,
                                        onLongClick = { if (selecting) picked = WikiSelect.toggle(picked, it) else fileMenu = it },
                                        onClick = { if (selecting) picked = WikiSelect.toggle(picked, it) else openWikiFile(ui, it.path) })
                                    else PageRow(it.name, "", "", it.stale, mark = marks[it.id, it.path], moc = it.moc, untrusted = it.untrusted,
                                        picked = if (selecting && WikiSelect.selectable(it)) it.path in picked else null,
                                        onLongClick = { if (selecting) picked = WikiSelect.toggle(picked, it) else pageMenu = it }) {
                                        if (selecting) picked = WikiSelect.toggle(picked, it) else open(it.path, it.id)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (newPage) {
        val target = folder.ifEmpty { "Inbox" }
        NewPageDialog(target, onDismiss = { newPage = false }) { title ->
            newPage = false
            ui.scope.launch {
                attempt { ui.api.createPage(target, title) }
                    .onSuccess { p -> reload++; ui.push(NotesScreen.PageEdit(p.path)) }
                    .onFailure { ui.toast("Could not create the page: ${it.userText()}") }
            }
        }
    }
    if (templatePick) {
        TemplatePicker(ui, folder, onDismiss = { templatePick = false }) { p -> templatePick = false; reload++; ui.push(NotesScreen.PageEdit(p.path)) }
    }
    folderMenu?.let { f ->
        val n = pagesIn(tree?.items.orEmpty(), f)
        val unread = KnowledgeSeen.under(marks.marks, f)
        ActionSheet(f, onDismiss = { folderMenu = null }, actions = buildList {
            if (unread.isNotEmpty()) add(SheetAction("Mark folder as read (${unread.size})", OutisIcons.BookOpen) { marks.markRead(unread, ui.snackbar) })
            add(SheetAction("New page here", OutisIcons.Plus) { folder = f; newPage = true })
            add(SheetAction("New folder here", NotesIcons.FolderNew) { ask = TreeAsk.NewFolder(f) })
            if (rules.movable(f)) {
                add(SheetAction("Rename folder", NotesIcons.Edit) { ask = TreeAsk.RenameFolder(f) })
                add(SheetAction("Move folder", NotesIcons.Move) { ask = TreeAsk.MoveFolder(f) })
            }
            if (rules.tidyable(f)) add(SheetAction("Tidy folder", NotesIcons.Tidy) { tidy.start(TidyScope.folder(f)) })
            if (rules.tidyable(f)) add(SheetAction("Harvest entities", NotesIcons.People) { tidy.harvest(f) })
            add(SheetAction("Review this folder", ReviewIcon) { startReview(ui, SliceReq.folder(f)) })
            if (rules.movable(f)) add(SheetAction("Pull into project…", NotesIcons.Move) { pulling = listOf(f) })
            if (rules.deletable(f)) add(SheetAction("Delete folder ($n page${if (n == 1) "" else "s"})", NotesIcons.Trash, danger = true) { ops.deleteFolder(f, n) })
        })
    }
    pageMenu?.let { it ->
        ActionSheet(it.name, onDismiss = { pageMenu = null }, actions = buildList {
            add(SheetAction("Open", NotesIcons.Page) { open(it.path, it.id) })
            KnowledgeSeen.markedId(marks.marks, it.id, it.path)?.let { id ->
                add(SheetAction("Mark as read", OutisIcons.BookOpen) { marks.markRead(listOf(id), ui.snackbar) })
            }
            if (WikiSelect.selectable(it)) add(SheetAction("Select", OutisIcons.ListChecks) { selecting = true; picked = setOf(it.path) })
            if (!it.readOnly) {
                add(SheetAction("Rename", NotesIcons.Edit) { ask = TreeAsk.RenamePage(it.path, it.name) })
                add(SheetAction("Move to folder", NotesIcons.Move) { ask = TreeAsk.MovePage(it.path) })
            }
            add(SheetAction("Tidy around this page", NotesIcons.Tidy) { tidy.start(TidyScope.page(it.path)) })
            add(SheetAction("Review this page", ReviewIcon) { startReview(ui, SliceReq.paths(listOf(it.path))) })
            if (it.moc) add(SheetAction("Review this map's pages", ReviewIcon) { startReview(ui, SliceReq.moc(it.path)) })
            if (!it.readOnly) add(SheetAction("Pull into project…", NotesIcons.Move) { pulling = listOf(it.path) })
            val id = it.id
            if (id != null && !it.readOnly) add(SheetAction("Move to Trash", NotesIcons.Trash, danger = true) { ops.requestDelete(id) { a -> ask = a } })
        })
    }
    fileMenu?.let { it ->
        ActionSheet(it.name, onDismiss = { fileMenu = null }, actions = buildList {
            add(SheetAction("Open", OutisIcons.Paperclip) { openWikiFile(ui, it.path) })
            add(SheetAction("Select", OutisIcons.ListChecks) { selecting = true; picked = setOf(it.path) })
            add(SheetAction("Rename", NotesIcons.Edit) { ask = TreeAsk.RenameFile(it.path) })
            add(SheetAction("Move to folder", NotesIcons.Move) { ask = TreeAsk.MoveFile(it.path) })
            add(SheetAction("Pull into project…", NotesIcons.Move) { pulling = listOf(it.path) })
            if (rules.fileDeletable(it.path)) add(SheetAction("Move to Trash", NotesIcons.Trash, danger = true) {
                ops.requestTrash(emptyList(), listOf(it.path)) { a -> ask = a }
            })
        })
    }
    pulling?.let { paths ->
        dev.outis.app.feature.projects.PullIntoProjectSheet(ui.ctx.container.api, paths, ui.snackbar, ui.scope,
            onDismiss = { pulling = null }, onDone = { selecting = false; picked = emptySet(); reload++ })
    }
    ask?.let { a -> TreeAskDialog(a, ops, ui, tree, if (showInternal) emptyList() else internal) { ask = null } }
    if (reviewOpen) dev.outis.app.feature.projects.ListReviewDialog("wiki", ui.ctx.container.api,
        openProject = { ui.ctx.openFeature("projects", "$it/overview") }, toast = { ui.toast(it) }, onDismiss = { reviewOpen = false })
    if (exportOpen) ExportSheet(ui, allFolders, tags.map { it.tag }, onDismiss = { exportOpen = false })
    if (bulkOpen) BulkSheet(ui, allFolders, tags.map { it.tag }, ids = WikiFiles.pages(picked), onDismiss = { bulkOpen = false },
        onDone = { selecting = false; picked = emptySet(); reload++ })
    if (whereOpen) WhereDialog(onDismiss = { whereOpen = false }) { go ->
        whereOpen = false
        when (go) {
            "rules" -> open("Profile/Rules.md")
            "manual" -> open("Manual/Manual.md")
            else -> ui.ctx.openFeature(go, null)
        }
    }
    TidyHost(tidy) { ui.ctx.openFeature("automations", null) }
}

/** "What goes where" (vault/libraryWiki.js `.lib-wiki-where`): each kind of knowledge and its home. */
@Composable
private fun WhereDialog(onDismiss: () -> Unit, onGo: (String) -> Unit) {
    val rows = listOf(
        Triple("Wiki pages", "Things, places, topics and how-tos, in area folders (Home, Money, ...). Each area's map of contents lists its pages with a one-line outline.", null),
        Triple("Memory", "Single lines the agent notes in chats. Each night they fold onto the page they belong to; the page's details list what it took in.", "memory"),
        Triple("People and organisations", "Entities, one page each (hidden Entities folder).", "entities"),
        Triple("Projects", "Each project has its own wiki folder under a category (<Category>/<Project>/): its page (goals, rules, notes), Log and the pages about it.", "projects"),
        Triple("Rules", "Standing rules sent with every chat.", "rules"),
        Triple("How Outis works", "The Manual, read-only.", "manual"),
    )
    val label = mapOf("memory" to "Open Memory", "entities" to "Open Entities", "projects" to "Open Projects", "rules" to "Open Rules page", "manual" to "Open Manual")
    OutisDialog(
        onDismiss = onDismiss,
        title = "What goes where",
        text = {
            Column(Modifier.verticalScroll(androidx.compose.foundation.rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                rows.forEach { (name, text, go) ->
                    Column {
                        Text(name, style = MaterialTheme.typography.labelLarge)
                        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        if (go != null) GhostButton(label.getValue(go), { onGo(go) }, small = true)
                    }
                }
            }
        },
        confirmButton = { GhostButton("Close", onDismiss, small = true) },
    )
}

/** A wiki file from the tree: a canvas in the canvas viewer, anything else served by the app (image / video /
 * audio / PDF inline, the rest downloads; GET /api/vault/file). */
fun openWikiFile(ui: NotesUi, path: String) {
    if (CanvasFiles.isCanvas(path)) { ui.openPage(path); return }
    ui.openUrl("/api/vault/file?path=" + java.net.URLEncoder.encode(path, "UTF-8").replace("+", "%20"))
}

/** Opens (creating from `Templates/Daily.md` when missing) today's `Daily/<date>.md` (POST /api/vault/daily). */
fun openDaily(ui: NotesUi, day: java.time.LocalDate = java.time.LocalDate.now()) {
    ui.scope.launch {
        attempt { ui.api.daily(day.toString()) }
            .onSuccess { p -> ui.openPage(p.path) }
            .onFailure { ui.toast("Could not open the daily note: ${it.userText()}") }
    }
}

/** The folder tree in the drawer: one card of rows, indented by depth. */
@Composable
private fun FolderTree(all: List<TreeItem>, selected: String, onPick: (String) -> Unit) {
    val open = remember { mutableStateMapOf<String, Boolean>() }
    val byParent = remember(all) {
        all.filter { it.type == "folder" }.groupBy { it.parent }
            .mapValues { (_, l) -> l.sortedWith(compareBy({ it.path != WikiTree.INBOX }, { it.name.lowercase() })) }
    }
    val toFile = remember(all) { WikiTree.toFile(all) }
    fun visibleFolders(parent: String, depth: Int, out: MutableList<Pair<TreeItem?, Int>>) {
        byParent[parent].orEmpty().forEach { f ->
            out += f to depth
            if (open[f.path] == true) visibleFolders(f.path, depth + 1, out)
        }
    }
    val rows = mutableListOf<Pair<TreeItem?, Int>>(null to 0).also { visibleFolders("", 0, it) }
    LazyColumn(Modifier.fillMaxHeight(), contentPadding = PaddingValues(bottom = Space.xl)) {
        cardItems(rows, key = { it.first?.path ?: "\u0000all" }) { (f, depth) ->
            if (f == null) {
                ListRow("All pages", icon = NotesIcons.Page, selected = selected == "", onClick = { onPick("") })
            } else {
                val hasKids = !byParent[f.path].isNullOrEmpty()
                val expanded = open[f.path] == true
                ListRow(
                    f.name,
                    modifier = Modifier.padding(start = Space.md * depth),
                    icon = NotesIcons.Folder,
                    meta = if (f.path == WikiTree.INBOX) toFile.takeIf { it > 0 }?.let { "$it to file" } else null,
                    selected = selected == f.path,
                    onClick = { onPick(f.path) },
                    trailing = if (hasKids) {
                        {
                            OutisIconButton(
                                if (expanded) OutisIcons.ChevronDown else OutisIcons.ChevronRight,
                                if (expanded) "Collapse" else "Expand",
                                onClick = { open[f.path] = !expanded },
                                size = Dimens.controlSmall,
                            )
                        }
                    } else null,
                )
            }
        }
    }
}

@Composable
private fun PageRow(title: String, folder: String, snippet: String, stale: String, divider: Boolean = false, mark: SeenMark? = null,
                    moc: Boolean = false, untrusted: Boolean = false, picked: Boolean? = null,
                    onLongClick: (() -> Unit)? = null, onClick: () -> Unit) {
    ListRow(
        title,
        subtitle = listOf(folder, snippet).filter { it.isNotEmpty() }.joinToString("\n").ifEmpty { null },
        icon = if (moc) NotesIcons.Map else NotesIcons.Page,
        leading = picked?.let { p -> { PickBox(p) } },
        selected = picked == true,
        iconTint = if (moc) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.muted,
        trailing = if (stale.isEmpty() && mark?.any != true && !untrusted) null else ({
            SeenBadge(mark)
            if (untrusted) Badge("untrusted", tone = BadgeTone.Warn)
            if (stale.isNotEmpty()) Badge("review due", tone = BadgeTone.Warn)
        }),
        divider = divider,
        subtitleLines = 3,
        onClick = onClick,
        onLongClick = onLongClick,
    )
}

@Composable
fun NewPageDialog(folder: String, initial: String = "", onDismiss: () -> Unit, onCreate: (String) -> Unit) {
    var title by remember { mutableStateOf(initial) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "New page",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (folder.isNotEmpty()) Text("In $folder", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                OutisTextField(title, { title = it }, label = "Title", modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = { PrimaryButton("Create", { onCreate(title.trim()) }, enabled = title.isNotBlank(), small = true) },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
    )
}

// ── Page view ───────────────────────────────────────────────────

/** Opens a link from a page: resolved links by the server's pick, others by the vault names, else offer to write the page. */
class LinkOpener(private val ui: NotesUi, private val page: () -> VaultPage?, private val onMissing: (String) -> Unit) {
    private var resolver: WikiResolver? = null

    fun open(target: String, heading: String? = null) {
        val p = page()
        ui.pendingHeading = heading
        val link = p?.links?.firstOrNull { it.target.equals(target, ignoreCase = true) }
        when {
            link?.path != null && CanvasFiles.isCanvas(link.path) -> ui.openPage(link.path)
            CanvasFiles.isCanvas(target) && (link == null || link.kind != "page") -> ui.scope.launch {
                val r = resolver ?: attempt { WikiResolver(ui.api.names().map { WikiResolver.Page(it.id, it.path, it.aliases) }) }.getOrNull()?.also { resolver = it }
                ui.openPage(link?.path ?: r?.resolve(target, p?.path.orEmpty())?.path ?: CanvasFiles.near(target, p?.path.orEmpty()))
            }
            link?.kind == "page" && link.path != null -> ui.openPage(link.path)
            link?.kind == "entity" && link.id != null -> ui.ctx.openFeature("entities", link.id)
            link?.kind == "doc" && link.id != null -> ui.ctx.openFeature("library", link.id)
            else -> ui.scope.launch {
                val r = resolver ?: attempt { WikiResolver(ui.api.names().map { WikiResolver.Page(it.id, it.path, it.aliases) }) }.getOrNull()?.also { resolver = it }
                val hit = r?.resolve(target, p?.path.orEmpty())
                if (hit != null) ui.openPage(hit.path) else onMissing(target)
            }
        }
    }

    /** The page path [target] opens, for a long-press preview (null: not a page). */
    fun pathOf(target: String, then: (String?) -> Unit) {
        val p = page()
        if (target.isEmpty()) { then(p?.path); return }
        val link = p?.links?.firstOrNull { it.target.equals(target, ignoreCase = true) }
        if (link?.kind == "page" && link.path != null) { then(link.path); return }
        if (link != null && link.kind != "page" && link.kind != "unresolved") { then(null); return }
        ui.scope.launch {
            val r = resolver ?: attempt { WikiResolver(ui.api.names().map { WikiResolver.Page(it.id, it.path, it.aliases) }) }.getOrNull()?.also { resolver = it }
            then(r?.resolve(target, p?.path.orEmpty())?.path)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PageView(ui: NotesUi, path: String) {
    var page by remember(path) { mutableStateOf<VaultPage?>(null) }
    var error by remember(path) { mutableStateOf<String?>(null) }
    var refreshing by remember { mutableStateOf(false) }
    var reload by remember { mutableStateOf(0) }
    var backlinks by remember(path) { mutableStateOf<List<Backlink>?>(null) }
    var menu by remember { mutableStateOf(false) }
    var moveDialog by remember { mutableStateOf(false) }
    var renameDialog by remember { mutableStateOf(false) }
    var reviewOffer by remember { mutableStateOf<ReviewOffer?>(null) }
    var rulesReview by remember { mutableStateOf<String?>(null) }   // List review scope (global | project page)
    var missing by remember { mutableStateOf<String?>(null) }
    var links by remember(path) { mutableStateOf<List<PageLinkFull>?>(null) }
    var graphDepth by remember { mutableStateOf(ui.prefs.graphDepth) }
    var gallery by remember { mutableStateOf(false) }
    var blocks by remember { mutableStateOf(false) }
    var trustAsk by remember { mutableStateOf(false) }
    var recheck by remember { mutableStateOf(false) }
    var pageTab by androidx.compose.runtime.saveable.rememberSaveable(path) { mutableStateOf(PageTabs.PAGE) }
    val tidy = rememberTidy(ui) { reload++ }

    OnLive(LiveRefresh.WIKI, LiveRefresh.SKILLS, keys = { listOf(path, page?.path, page?.id) }) { reload++ }
    LaunchedEffect(path, reload) {
        attempt { ui.api.page(path = path) }
            .onSuccess { p ->
                val first = page == null
                page = p; error = null
                if (first) ui.scope.launch {
                    val seen = dev.outis.app.core.network.SeenApi(ui.api.http)
                    attempt { seen.viewed(dev.outis.app.core.network.Seen.WIKI, listOf(p.path)) }
                }
                kotlinx.coroutines.coroutineScope {
                    val b = p.id?.let { id -> async { attempt { ui.api.backlinks(id) }.getOrNull() } }
                    val l = async { attempt { ui.api.pageLinks(p.path) }.getOrNull() }
                    if (b != null) backlinks = b.await()
                    links = l.await()
                }
            }
            .onFailure { error = it.userText() }
        refreshing = false
    }
    val opener = remember(path) { LinkOpener(ui, { page }, { missing = it }) }
    val p = page
    val saved = remember(path) { PageScroll.get(path) }
    val listState = androidx.compose.foundation.lazy.rememberLazyListState(saved.first, saved.second)
    DisposableEffect(path) { onDispose { PageScroll.put(path, listState.firstVisibleItemIndex, listState.firstVisibleItemScrollOffset) } }
    val blockList = remember(p?.body, p?.mocLines) { p?.let { MocDecor.apply(PageBlock.split(it.body), if (it.moc) it.mocLines else emptyMap()) }.orEmpty() }
    val headerItems = if (p == null) 0 else listOf(p.isPlan, p.readOnly, p.stale.isNotEmpty()).count { it } + 2
    fun jump(h: String) {
        val i = WikiLinks.headingBlock(blockList.map { (it as? PageBlock.Md)?.text.orEmpty() }, h)
        if (i < 0) ui.toast("No heading \"$h\" on this page") else ui.scope.launch { listState.animateScrollToItem(headerItems + i) }
    }
    var outline by remember { mutableStateOf(false) }
    val foldedStarts = remember(path) { androidx.compose.runtime.mutableStateListOf<Int>().apply { addAll(PageFolds.get(path)) } }
    val blockLevels = remember(blockList) { blockList.map { Folds.level(it) } }
    val hiddenBlocks = Folds.hidden(blockLevels, blockList.indices.filter { (blockList[it] as? PageBlock.Md)?.start in foldedStarts }.toSet())
    var preview by remember { mutableStateOf<Pair<String, String?>?>(null) }
    val tickLock = remember { kotlinx.coroutines.sync.Mutex() }
    fun tick(mark: Int) {
        val cur = page ?: return
        if (cur.readOnly) return
        val body = Tasks.toggle(cur.body, mark)
        if (body == cur.body) return
        page = cur.copy(body = body)
        ui.scope.launch {
            tickLock.lock()
            try {
                val base = page ?: return@launch
                attempt { ui.api.savePage(base.path, base.body, base.hash, emptyMap(), emptyList()) }
                    .onSuccess { r -> page = page?.copy(hash = r.hash) }
                    .onFailure { ui.toast("Not saved: ${it.userText()}"); reload++ }
            } finally { tickLock.unlock() }
        }
    }
    fun saveProps(d: Frontmatter.Diff) {
        if (d.isEmpty) return
        ui.scope.launch {
            tickLock.lock()
            try {
                val base = page ?: return@launch
                attempt { ui.api.savePage(base.path, base.body, base.hash, d.set, d.remove) }
                    .onSuccess { r -> page = r }
                    .onFailure { ui.toast("Not saved: ${it.userText()}"); reload++ }
            } finally { tickLock.unlock() }
        }
    }
    fun toFootnotes() {
        val i = blockList.indexOfFirst { it is PageBlock.Notes }
        if (i >= 0) ui.scope.launch { listState.animateScrollToItem(headerItems + i) }
    }
    LaunchedEffect(p?.path) {
        val h = ui.pendingHeading
        if (p != null && h != null) { ui.pendingHeading = null; kotlinx.coroutines.delay(150); jump(h) }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(ui.snackbar) },
        topBar = {
            OutisTopBar(
                title = p?.title ?: WikiResolver.stem(path),
                subtitle = p?.folder?.ifEmpty { null },
                onBack = { ui.back() },
                accentTitle = false,
            ) {
                if (p != null) OutisIconButton(NotesIcons.Outline, "Outline", onClick = { outline = true })
                if (p != null && !p.readOnly) OutisIconButton(NotesIcons.Edit, "Edit", onClick = { ui.push(NotesScreen.PageEdit(p.path)) })
                Box {
                    OutisIconButton(OutisIcons.More, "More actions", onClick = { menu = true })
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        if (p != null && !p.readOnly && !p.isPlan) {
                            DropdownMenuItem(text = { Text("Rename") }, leadingIcon = { Icon(NotesIcons.Edit, null) }, onClick = { menu = false; renameDialog = true })
                            DropdownMenuItem(text = { Text("Move to folder") }, leadingIcon = { Icon(NotesIcons.Move, null) }, onClick = { menu = false; moveDialog = true })
                        }
                        if (p != null && !p.readOnly) DropdownMenuItem(text = { Text("Insert image or video") }, leadingIcon = { Icon(NotesIcons.Image, null) },
                            onClick = { menu = false; gallery = true })
                        if (p != null && blockLevels.any { it != null }) DropdownMenuItem(
                            text = { Text(if (foldedStarts.isEmpty()) "Fold all headings" else "Unfold all headings") },
                            leadingIcon = { Icon(NotesIcons.Outline, null) },
                            onClick = {
                                menu = false
                                val all = if (foldedStarts.isEmpty()) Folds.allStarts(blockList) else emptySet()
                                foldedStarts.clear(); foldedStarts.addAll(all)
                                PageFolds.put(path, all)
                            })
                        if (p != null) DropdownMenuItem(text = { Text("Edit a block") }, leadingIcon = { Icon(NotesIcons.Block, null) }, onClick = { menu = false; blocks = true })
                        if (p != null && !p.readOnly) DropdownMenuItem(text = { Text(tidy.label("Tidy around this page")) }, leadingIcon = { Icon(NotesIcons.Tidy, null) },
                            enabled = !tidy.running, onClick = { menu = false; tidy.start(TidyScope.page(p.path)) })
                        if (p != null) DropdownMenuItem(text = { Text("Graph") }, leadingIcon = { Icon(NotesIcons.Graph, null) }, onClick = { menu = false; ui.openGraph(p.path) })
                        if (p?.id != null && !p.readOnly && !p.isPlan) DropdownMenuItem(text = { Text("Review and rewrite with the agent") },
                            leadingIcon = { Icon(OutisIcons.Chat, null) },
                            onClick = { menu = false; openReviewChat(ui, p.path, new = false) { reviewOffer = it } })
                        if (p != null && p.review?.tracked == true) DropdownMenuItem(text = { Text("Review this page") }, leadingIcon = { Icon(ReviewIcon, null) },
                            onClick = { menu = false; startReview(ui, SliceReq.paths(listOf(p.path))) })
                        if (p != null && p.review?.tracked == true && (p.moc || PageReviewEdit.isMoc(p.frontmatter))) DropdownMenuItem(text = { Text("Review this map's pages") },
                            leadingIcon = { Icon(ReviewIcon, null) }, onClick = { menu = false; startReview(ui, SliceReq.moc(p.path)) })
                        val rulesScope = p?.takeIf { it.id != null }?.let { RulesScope.of(it.path, (it.frontmatter["project"] as? JsonPrimitive)?.content.orEmpty()) }
                        if (rulesScope != null) DropdownMenuItem(text = { Text("Review rules & preferences…") }, leadingIcon = { Icon(ReviewIcon, null) },
                            onClick = { menu = false; rulesReview = rulesScope })
                        if (p != null && p.canToggleMoc && p.id != null) DropdownMenuItem(text = { Text("Map of contents") }, leadingIcon = { Icon(NotesIcons.Outline, null) },
                            trailingIcon = { if (p.moc) Icon(OutisIcons.Check, "On") },
                            onClick = {
                                menu = false
                                ui.scope.launch {
                                    val set = if (p.moc) emptyMap() else mapOf("moc" to JsonPrimitive(true))
                                    val remove = if (p.moc) listOf("moc") else emptyList()
                                    attempt { ui.api.savePage(p.path, p.body, p.hash, set, remove) }
                                        .onSuccess { r -> page = r; ui.toast(if (r.moc) "Map of contents: linked outlines shown" else "Plain page") }
                                        .onFailure { ui.toast("Not saved: ${it.userText()}"); reload++ }
                                }
                            })
                        if (p?.id != null && !p.readOnly) DropdownMenuItem(text = { Text("Move to Trash", color = MaterialTheme.colorScheme.error) },
                            leadingIcon = { Icon(NotesIcons.Trash, null, tint = MaterialTheme.colorScheme.error) },
                            onClick = {
                                menu = false
                                val id = p.id
                                ui.scope.launch {
                                    attempt { ui.api.deletePage(id) }.onSuccess {
                                        ui.back()
                                        ui.trashUndoable("Page moved to Trash", "pages") { ui.api.restorePage(id) }
                                    }.onFailure { ui.toast(it.userText()) }
                                }
                            })
                    }
                }
            }
        },
    ) { pad ->
      Column(Modifier.fillMaxSize().padding(pad)) {
        val pid = p?.id
        if (pid != null) PageTabsBar(pageTab, onTab = { pageTab = it }, onHistory = { ui.push(NotesScreen.History(pid, p?.path ?: path)) })
        if (pid != null && pageTab == PageTabs.TIMELINE) PageTimelineTab(ui, pid, readOnly = p?.readOnly == true)
        else PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ }, modifier = Modifier.fillMaxSize()) {
            when {
                p == null && error != null -> ErrorState("Couldn't open the page. $error", onRetry = { reload++ })
                p == null -> LoadingState()
                else -> LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = PaddingValues(start = Space.gutter, top = Space.md, end = Space.gutter, bottom = Space.xxl)) {
                    if (p.isPlan) item { PlanBanner(ui, p) }
                    if (p.builtinSkill) item { Banner("Built-in skill, read-only (refreshed on upgrade).", modifier = Modifier.padding(bottom = Space.sm)) }
                    else if (p.readOnly) item {
                        Banner(
                            "Manual page, read-only. A personal copy can be edited.",
                            modifier = Modifier.padding(bottom = Space.sm),
                            actionLabel = "Make a personal copy",
                            onAction = {
                                ui.scope.launch {
                                    attempt { ui.api.manualCopy(p.path) }.onSuccess { c -> ui.push(NotesScreen.PageEdit(c.path)) }.onFailure { ui.toast(it.userText()) }
                                }
                            },
                        )
                    }
                    if (p.stale.isNotEmpty()) item {
                        Banner(if (p.staleOutside) "Review due since ${p.stale}: its source changed." else "Review due since ${p.stale}.",
                            modifier = Modifier.padding(bottom = Space.sm), tone = dev.outis.app.core.ui.components.BannerTone.Warn,
                            actionLabel = "Re-check in chat", onAction = { recheck = true })
                    }
                    item {
                        PropertyCard(ui, p, onEdit = { ui.push(NotesScreen.PageEdit(p.path, propsOpen = true)) }, reload = { reload++ },
                            onReviewEdit = if (p.readOnly) null else ({ d -> saveProps(d) }),
                            onRecheck = { recheck = true }, onMarkTrusted = { trustAsk = true })
                    }
                    if (!p.readOnly) item(key = "talk") {
                        dev.outis.app.core.ui.ItemTalkBox(ui.api.http, "wiki", p.path, Modifier.padding(top = Space.sm), onChanged = { reload++ })
                    }
                    item { Spacer(Modifier.height(Space.md)) }
                    val blocks = blockList
                    items(blocks.size) { i ->
                        if (hiddenBlocks.getOrElse(i) { false }) return@items
                        val b = blocks[i]
                        val resolved = { l: WikiLink -> l.target.isEmpty() || p.links.firstOrNull { it.target.equals(l.target, true) }?.kind != "unresolved" }
                        val onWiki = { t: String, h: String? -> if (t.isEmpty() && h != null) jump(h) else opener.open(t, h) }
                        val onTickMark = if (p.readOnly) null else ({ m: Int -> tick(m) })
                        val onLong = { t: String, h: String? -> opener.pathOf(t) { pp -> if (pp != null) preview = pp to h else ui.toast("Not a wiki page") } }
                        if (b is PageBlock.Md && blockLevels.getOrNull(i) != null) {
                            HeadingBlockView(ui, b, p.path, opener, folded = b.start in foldedStarts, onFold = {
                                if (b.start in foldedStarts) foldedStarts.remove(b.start) else foldedStarts.add(b.start)
                                PageFolds.put(path, foldedStarts.toSet())
                            }, resolved = resolved, onWikiLink = onWiki, onTickMark = onTickMark, onFootnote = { toFootnotes() }, onLongLink = onLong)
                        } else PageBlockView(ui, b, p.path, opener, resolved = resolved, onWikiLink = onWiki, onTickMark = onTickMark,
                            onFootnote = { toFootnotes() }, onLongLink = onLong)
                    }
                    item {
                        LinksSection(ui, links, p.readOnly, onOpen = { l -> if (l.kind == "page" && l.path != null) ui.openPage(l.path) else opener.open(l.target) }, onChanged = { reload++ },
                            onPreview = { l -> preview = l.path!! to null })
                    }
                    if (p.docLinks.isNotEmpty()) item { DocLinksSection(p.docLinks) { ui.openUrl("doc:" + dev.outis.app.feature.library.DocLinks.arg(dev.outis.app.feature.library.DocLinks.Target(it.docId, it.page))) } }
                    item { BacklinksSection(backlinks, onPreview = { preview = it to null }) { ui.openPage(it) } }
                    if (p.id != null) item {
                        Column(Modifier.padding(top = Space.lg)) {
                            LocalGraph(ui, p.id, graphDepth, entityId = (p.entity?.get("id") as? kotlinx.serialization.json.JsonPrimitive)?.content, pagePath = p.path) { graphDepth = it; ui.prefs.graphDepth = it }
                        }
                    }
                }
            }
        }
      }
    }

    if (outline && p != null) {
        val heads = remember(p.body) { PageOutline.headings(p.body) }
        OutlineSheet(heads, onPick = { h ->
            outline = false
            val i = blockList.indexOfLast { (it as? PageBlock.Md)?.start?.let { s -> s <= h.offset } == true || (it as? PageBlock.Callout)?.start?.let { s -> s <= h.offset } == true }
            while (i >= 0 && Folds.hidden(blockLevels, blockList.indices.filter { (blockList[it] as? PageBlock.Md)?.start in foldedStarts }.toSet()).getOrElse(i) { false }) {
                val k = (i - 1 downTo 0).firstOrNull { (blockList[it] as? PageBlock.Md)?.start in foldedStarts } ?: break
                foldedStarts.remove((blockList[k] as PageBlock.Md).start)
            }
            PageFolds.put(path, foldedStarts.toSet())
            if (i >= 0) ui.scope.launch { listState.animateScrollToItem(headerItems + i) }
        }, onDismiss = { outline = false })
    }
    preview?.let { (pp, h) ->
        LinkPreviewSheet(ui, pp, h, onOpen = { preview = null; ui.openPage(pp) }, onDismiss = { preview = null })
    }
    TidyHost(tidy) { ui.ctx.openFeature("automations", null) }
    rulesReview?.let { sc ->
        dev.outis.app.feature.projects.ListReviewDialog("rules", ui.ctx.container.api, openProject = { ui.ctx.openFeature("projects", "$it/overview") },
            toast = { ui.toast(it) }, presetKind = "scope", presetValue = sc, onDismiss = { rulesReview = null })
    }
    reviewOffer?.let { o ->
        OutisDialog(
            onDismiss = { reviewOffer = null },
            title = "Review chat",
            text = { Text(PageReviewText.offerLine(o)) },
            confirmButton = { PrimaryButton("Start a new one", { reviewOffer = null; p?.let { openReviewChat(ui, it.path, new = true) {} } }) },
            dismissButton = { GhostButton("Resume", { reviewOffer = null; ui.ctx.openChat(o.sessionId) }) },
        )
    }
    if (renameDialog && p != null) {
        NameDialog("Rename page", p.title, "Title", "Rename", hint = "Links to this page are updated.", onDismiss = { renameDialog = false }) { t ->
            renameDialog = false
            ui.scope.launch {
                attempt { ui.api.move(p.path, null, t) }.onSuccess { moved -> ui.replaceTop(NotesScreen.Page(moved.path)); ui.toast(moveMessage(moved)) }
                    .onFailure { ui.toast(it.userText()) }
            }
        }
    }
    if (gallery && p != null) {
        GalleryPickerSheet(ui.api, onDismiss = { gallery = false }) { g ->
            gallery = false
            ui.scope.launch {
                attempt { ui.api.galleryInsert(g.id, p.path) }.onSuccess { reload++; ui.toast("Inserted ![[${it.embed}]]") }
                    .onFailure { ui.toast(it.userText().ifBlank { "Could not insert the file" }) }
            }
        }
    }
    if (blocks && p != null) {
        BlockEditSheet(ui, p, onDismiss = { blocks = false }) { body ->
            val cur = ui.api.page(path = p.path)
            ui.api.savePage(p.path, body, cur.hash, emptyMap(), emptyList())
            reload++
        }
    }
    if (trustAsk && p != null) MarkTrustedDialog(ui, p, onDismiss = { trustAsk = false }) { reload++ }
    if (recheck && p != null) ChatPickSheet(ui, "Re-check in which chat?", recheckText(p), onDismiss = { recheck = false })
    if (moveDialog && p != null) {
        MoveDialog(ui, p, onDismiss = { moveDialog = false }) { moved ->
            moveDialog = false
            ui.replaceTop(NotesScreen.Page(moved.path))
            val job = moved.job
            if (job.isNullOrBlank()) ui.toast(moveMessage(moved))
            else ui.undoable(moveMessage(moved)) { ui.api.undoJob(job); ui.replaceTop(NotesScreen.Page(p.path)) }
        }
    }
    missing?.let { t ->
        OutisDialog(
            onDismiss = { missing = null },
            title = "Page not written yet",
            text = { Text("No page is called \"$t\". Write it now?") },
            confirmButton = {
                PrimaryButton("Write page", {
                    missing = null
                    ui.scope.launch {
                        attempt { ui.api.createPage(p?.folder.orEmpty(), t) }
                            .onSuccess { c -> reload++; ui.push(NotesScreen.PageEdit(c.path)) }
                            .onFailure { ui.toast(it.userText()) }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { missing = null }, small = true) },
        )
    }
}

/** The "N links updated" line of a move (vault_editor.move_page `relink`). */
fun moveMessage(p: VaultPage): String {
    val r = p.relink ?: return "Moved"
    val n = r.links
    val base = if (n == 0) "Moved; no links needed updating" else "Moved; $n link${if (n == 1) "" else "s"} updated in ${r.pages.size} page${if (r.pages.size == 1) "" else "s"}"
    return if (r.missed.isNotEmpty()) "$base (${r.missed.size} could not be updated)" else base
}

@Composable
private fun PlanBanner(ui: NotesUi, p: VaultPage) {
    val chat = (p.plan?.get("chat") as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() && it != "null" }
    Banner(
        "Chat plan: tick, add, remove or reorder the steps here; the plan follows. Added items change in the plan view.",
        modifier = Modifier.padding(bottom = Space.sm),
        actionLabel = if (chat != null) "Open chat" else null,
        onAction = chat?.let { c -> { ui.ctx.openChat(c) } },
    )
}

/** The collapsible property card (static/js/vault/propertyCard.js + vault/editor.js _renderCard l.880). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PropertyCard(ui: NotesUi, p: VaultPage, onEdit: () -> Unit, reload: () -> Unit, onRecheck: () -> Unit, onMarkTrusted: () -> Unit,
                         onReviewEdit: ((Frontmatter.Diff) -> Unit)? = null) {
    var open by remember { mutableStateOf(ui.prefs.propsOpen) }
    var src by remember { mutableStateOf(false) }
    val memApi = remember { dev.outis.app.feature.memory.MemoryApi(ui.ctx.container) }
    var absorbed by remember(p.id) { mutableStateOf<List<dev.outis.app.feature.memory.FoldedMemory>>(emptyList()) }
    var forgetting by remember { mutableStateOf<dev.outis.app.feature.memory.FoldedMemory?>(null) }
    LaunchedEffect(p.id, p.hash) {
        val id = p.id ?: return@LaunchedEffect
        absorbed = attempt { memApi.foldedInto(id) }.getOrDefault(emptyList())
    }
    val tracked = p.review?.tracked == true
    val rows = Frontmatter.rows(p.frontmatter, p.path).filter { it.key != "tags" && it.key != "expects" && !(tracked && it.key in PageReviewEdit.KEYS) }
    val c = MaterialTheme.colorScheme
    val status = (p.frontmatter["status"] as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() }
    val folded = listOfNotNull(
        p.badge.replaceFirstChar { it.uppercase() }, status, if (p.untrusted) "Untrusted" else null,
        p.tags.take(2).joinToString(" ") { "#$it" }.ifEmpty { null }?.let { if (p.tags.size > 2) "$it +${p.tags.size - 2}" else it },
    ).joinToString(" · ")
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        CardHeader(
            title = "Properties",
            icon = NotesIcons.Tag,
            subtitle = when {
                p.stale.isNotEmpty() -> "Review due since ${p.stale}"
                !open -> folded
                p.checked.isNotEmpty() -> "Checked ${p.checked}"
                else -> p.badge.replaceFirstChar { it.uppercase() }
            },
            modifier = Modifier.clickable { open = !open; ui.prefs.propsOpen = open },
            action = {
                OutisIconButton(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, if (open) "Collapse" else "Expand",
                    onClick = { open = !open; ui.prefs.propsOpen = open }, size = Dimens.controlSmall)
            },
        )
        if (open && p.tags.isNotEmpty()) {
            FlowRow(Modifier.padding(start = Space.md, end = Space.md, bottom = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                p.tags.forEach { t -> Badge("#$t", tone = BadgeTone.Accent) }
            }
        }
        if (open) {
            OutisDivider()
            if (rows.isEmpty()) Text("No properties", style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.padding(Space.md))
            rows.forEachIndexed { i, r ->
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm)) {
                    Text(r.key, style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.width(Dimens.row * 2 + Space.md))
                    Text(r.text, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                }
                if (i < rows.lastIndex) OutisDivider(inset = Space.md)
            }
            OutisDivider()
            if (absorbed.isNotEmpty()) {
                Text("Folded memories (${absorbed.size})", style = MaterialTheme.typography.labelMedium, color = c.muted,
                    modifier = Modifier.padding(start = Space.md, end = Space.md, top = Space.sm))
                absorbed.forEach { a ->
                    Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.xs)) {
                        Text(a.text + if (a.asOf.isNotEmpty()) " (as of ${a.asOf})" else "", style = MaterialTheme.typography.bodySmall)
                        if (!p.readOnly) Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton("Delete", {
                                ui.scope.launch {
                                    attempt { memApi.deleteFolded(a.id) }.onSuccess { out ->
                                        reload()
                                        val job = out.job
                                        if (job == null) ui.toast("Its line is no longer on the page")
                                        else ui.undoable("Removed its line from ${out.path}") { memApi.undoDeleteFolded(a.id, job); reload() }
                                        out.leftovers.forEach { ui.toast(it.text()) }
                                    }.onFailure { ui.toast(it.userText()) }
                                }
                            }, small = true)
                            GhostButton("Forget", { forgetting = a }, small = true)
                        }
                    }
                }
                OutisDivider()
            }
            if (tracked) { ReviewBlock(p, onReviewEdit); OutisDivider() }
            if (PageReviewEdit.expects(p.frontmatter).isNotEmpty()) { ExpectsLine(p); OutisDivider() }
            if (src) Box(Modifier.padding(horizontal = Space.md)) { SourceBox(p) }
            FlowRow(Modifier.padding(Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (!p.readOnly) GhostButton("Edit properties", onEdit, small = true)
                GhostButton("Source", { src = !src }, icon = NotesIcons.Source, small = true)
                if (p.stale.isNotEmpty()) GhostButton("Re-check in chat", onRecheck, small = true)
                val trustable = p.id != null && p.entity == null && !p.isSkill && p.type.lowercase() != "memory"
                if (p.isSkill) GhostButton("Open in Skills", { ui.ctx.openFeature("skills", p.skillName) }, small = true)
                if (p.isSkill && p.untrusted) GhostButton("Review", { ui.ctx.openFeature("trust", "skill:${p.skillName}") }, small = true)
                if (p.canMakeSkill) GhostButton("Make skill", { makeSkill(ui, p) }, icon = NotesIcons.Skill, small = true)
                if (trustable && p.untrusted) {
                    GhostButton("Review", { ui.ctx.openFeature("trust", p.id) }, small = true)
                    if (!p.readOnly) GhostButton("Mark trusted", onMarkTrusted, small = true)
                }
                else if (p.canMarkReviewed) GhostButton("Mark reviewed", {
                    val id = p.id ?: return@GhostButton
                    ui.scope.launch {
                        attempt { ui.api.checkPage(id, p.hash) }.onSuccess { m ->
                            reload()
                            val msg = if (m.nextReview.isNotEmpty()) "Marked reviewed; next review ${m.nextReview}" else "Marked reviewed"
                            val mark = m.markId
                            if (mark != null) ui.undoable(msg) { ui.api.undoMark(mark); reload() } else ui.toast(msg)
                        }.onFailure { ui.toast(it.userText().ifBlank { "Could not mark it reviewed" }) }
                    }
                }, small = true)
            }
        }
    }
    forgetting?.let { a ->
        OutisDialog(
            onDismiss = { forgetting = null },
            title = "Forget memory",
            text = { Text("Forget this memory for good? Its line leaves the page and the page history; no Undo.") },
            confirmButton = {
                dev.outis.app.core.ui.components.DangerButton("Forget", {
                    forgetting = null
                    ui.scope.launch {
                        attempt { memApi.forgetFolded(a.id) }.onSuccess { r -> reload(); ui.toast("Forgotten"); r.leftovers.forEach { ui.toast(it.text()) } }.onFailure { ui.toast(it.userText()) }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { forgetting = null }, small = true) },
        )
    }
}

@Composable
internal fun EmbedView(ui: NotesUi, b: PageBlock.EmbedLine, source: String, opener: LinkOpener) {
    var zoom by remember { mutableStateOf(false) }
    var embed by remember(b.raw, source) { mutableStateOf<Embed?>(null) }
    var failed by remember(b.raw, source) { mutableStateOf(false) }
    LaunchedEffect(b.raw, source) {
        attempt { ui.api.embed(b.raw, source) }.onSuccess { embed = it }.onFailure { failed = true }
    }
    val e = embed
    Box(Modifier.fillMaxWidth().padding(vertical = Space.sm)) {
        when {
            failed -> Text("![[${b.raw}]]", color = MaterialTheme.colorScheme.muted)
            e == null -> LoadingState()
            e.kind == "image" && e.url != null -> {
                AuthImage(ui.api, e.url, Modifier.fillMaxWidth().clip(OutisShapes.control).clickable { zoom = true }, animate = true)
                if (zoom) ImageViewerDialog(ui, e.url, b.link.target, onDismiss = { zoom = false })
            }
            e.kind == "page" -> OutisCard(onClick = { e.path?.let { ui.openPage(it) } }) {
                Text(e.title ?: b.link.target, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.accent)
                Spacer(Modifier.height(Space.xs))
                PageBlock.split(e.body.orEmpty()).forEach { nb ->
                    when (nb) {
                        is PageBlock.EmbedLine -> Text("![[${nb.raw}]]", color = MaterialTheme.colorScheme.muted, style = MaterialTheme.typography.bodySmall)
                        else -> PageBlockView(ui, nb, source, opener, resolved = { true }, onWikiLink = { t, _ -> opener.open(t) })
                    }
                }
                if (e.truncated) Text("…", color = MaterialTheme.colorScheme.muted)
            }
            e.kind == "video" -> GhostButton("Video: ${b.link.target} (open in browser)", { e.url?.let { ui.openUrl(it) } }, small = true)
            CanvasFiles.isCanvas(e.path ?: b.link.target) -> GhostButton("Canvas: ${(e.path ?: b.link.target).substringAfterLast('/')}",
                { ui.openPage(e.path ?: CanvasFiles.near(b.link.target, source)) }, small = true)
            (e.kind == "audio" || e.kind == "file" || e.kind == "pdf") && e.url != null ->
                GhostButton("File: ${(e.path ?: b.link.target).substringAfterLast('/')} (open or download)", { ui.openUrl(e.url) }, small = true)
            else -> Text("Not found: ${b.link.target}", color = MaterialTheme.colorScheme.muted, style = MaterialTheme.typography.bodySmall)
        }
    }
}

/** Reference shelf: the page's links to Library documents (web side pane "Links to documents"). */
@Composable
private fun DocLinksSection(items: List<DocLink>, onOpen: (DocLink) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = Space.lg)) {
        SectionHeader("Links to documents", count = items.size, gutter = 0.dp)
        OutisCard(contentPadding = PaddingValues(0.dp)) {
            items.forEachIndexed { i, l ->
                val name = l.title.ifBlank { l.label.ifBlank { "Document" } }
                ListRow(
                    name + (l.page?.let { " · p.$it" } ?: ""),
                    subtitle = if (!l.exists) "No such document" else l.label.takeIf { it.isNotBlank() && it != name },
                    icon = NotesIcons.Link,
                    divider = i < items.lastIndex,
                    onClick = if (l.exists) ({ onOpen(l) }) else null,
                )
            }
        }
    }
}

@Composable
private fun BacklinksSection(items: List<Backlink>?, onPreview: ((String) -> Unit)? = null, onOpen: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = Space.lg)) {
        SectionHeader("Linked mentions", count = items?.size, gutter = 0.dp)
        when {
            items == null -> Text("Not loaded", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            items.isEmpty() -> Text("No pages link here", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            else -> OutisCard(contentPadding = PaddingValues(0.dp)) {
                items.forEachIndexed { i, b ->
                    ListRow(
                        b.title?.takeIf { it.isNotBlank() } ?: WikiResolver.stem(b.path),
                        subtitle = b.snippet.ifEmpty { null },
                        icon = NotesIcons.Link,
                        divider = i < items.lastIndex,
                        onClick = { onOpen(b.path) },
                        onLongClick = onPreview?.let { f -> { f(b.path) } },
                    )
                }
            }
        }
    }
}

/** Rename and/or move: the server rewrites the links to the page (POST /api/vault/move). */
@Composable
fun MoveDialog(ui: NotesUi, p: VaultPage, onDismiss: () -> Unit, onMoved: (VaultPage) -> Unit) {
    var title by remember { mutableStateOf(p.title) }
    var folder by remember { mutableStateOf(p.folder) }
    var pick by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    if (pick) FolderPickerSheet(ui, "Move ${p.title} to", FolderPick.Mode.PAGE, p.path, current = folder.trim().trim('/'), confirm = "Choose",
        onDismiss = { pick = false }) { folder = it; pick = false }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Rename or move",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(title, { title = it }, label = "Title", modifier = Modifier.fillMaxWidth())
                OutisTextField(folder, { folder = it }, label = "Folder",
                    trailing = { OutisIconButton(NotesIcons.Folder, "Pick a folder", onClick = { pick = true }, size = Dimens.controlSmall) },
                    modifier = Modifier.fillMaxWidth())
                Text("Links to this page are updated.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        },
        confirmButton = {
            PrimaryButton("Move", {
                val newTitle = title.trim().takeIf { it != p.title }
                val newFolder = folder.trim().trim('/').takeIf { it != p.folder }
                if (newTitle == null && newFolder == null) { onDismiss(); return@PrimaryButton }
                busy = true
                ui.scope.launch {
                    attempt { ui.api.move(p.path, newFolder, newTitle) }.onSuccess(onMoved).onFailure { busy = false; ui.toast(it.userText()) }
                }
            }, enabled = !busy && title.isNotBlank(), loading = busy, small = true)
        },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
    )
}


/** Resume the page's review chat or start one; an old / finished one comes back as [onOffer]. */
private fun openReviewChat(ui: NotesUi, path: String, new: Boolean, onOffer: (ReviewOffer) -> Unit) {
    ui.scope.launch {
        attempt { PageReviewApi(ui.api.http).open(path, new) }
            .onSuccess { r ->
                when {
                    r.offer != null -> onOffer(r.offer)
                    r.sessionId != null -> {
                        if (r.created) dev.outis.app.feature.shell.ChatNav.sendOnOpen.value = r.sessionId to (r.kickoff ?: PageReviewText.KICKOFF)
                        ui.ctx.openChat(r.sessionId)
                    }
                }
            }
            .onFailure { ui.toast("Review chat not opened: ${it.userText()}") }
    }
}

/** List review scope of a page's rule / preference lines: "global" (Rules page), "project:<pj-id>" (a project
 * page), else null. */
object RulesScope {
    fun of(path: String, projectId: String = ""): String? = when {
        path.equals("Profile/Rules.md", ignoreCase = true) -> "global"
        Regex("^Profile/Projects/[^/]+\\.md$", RegexOption.IGNORE_CASE).matches(path) && projectId.isNotEmpty() -> "project:$projectId"
        else -> null
    }
}
