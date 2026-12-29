package dev.outis.app.feature.projects

import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.userText
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import dev.outis.app.feature.trash.trashUndo
import dev.outis.app.feature.trash.undoTrash
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.mutableStateListOf
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.AuthImage
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.list.ChatListApi
import dev.outis.app.feature.gallery.ZoomImage
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.workspace.SheetAction
import dev.outis.app.feature.workspace.ui.ErrorBlock
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.MarkdownEditor
import dev.outis.app.feature.workspace.ui.PdfPages
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.downloadToUri
import dev.outis.app.feature.workspace.ui.humanSize
import dev.outis.app.feature.workspace.ui.mimeFor
import dev.outis.app.feature.workspace.ui.shareFile
import dev.outis.app.feature.workspace.ui.uploadSource
import dev.outis.app.feature.workspace.ui.uploadWithProgress
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.collectLatest
import androidx.lifecycle.repeatOnLifecycle
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.toast
import java.io.File

/**
 * Projects (src/projects/routes.py; web static/js/projects/index.js). `ctx.arg` = a project id (`pj-...`).
 */
val projectsFeature = FeatureEntry(
    key = "projects",
    label = "Projects",
    icon = OutisIcons.Projects,
    content = { ctx -> ProjectsRoot(ctx) },
)

@Serializable
private sealed interface PScreen {
    @Serializable
    data object List : PScreen
    @Serializable
    data class Detail(val pid: String, val tab: Int = 0, val inner: String = "") : PScreen
    @Serializable
    data class FileView(val pid: String, val file: ProjectFile, val readOnly: Boolean) : PScreen
    @Serializable
    data class Main(val pid: String, val readOnly: Boolean) : PScreen
    /** A page across projects (ProjectPages.kt). */
    @Serializable
    data class Page(val key: String) : PScreen
}

/** Open screens, kept over a rotation and over another window opened on top. */
private val STACK_SAVER = Saver<List<PScreen>, String>(
    save = { OutisJson.encodeToString(ListSerializer(PScreen.serializer()), it) },
    restore = { s -> dev.outis.app.core.ui.attempt { OutisJson.decodeFromString(ListSerializer(PScreen.serializer()), s) }.getOrNull()?.takeIf { it.isNotEmpty() } },
)

/** `ctx.arg` "page/<key>": a page across projects (Back from a chat opened there). */
internal const val PAGE_ARG = "page/"

private fun screenOf(arg: String): PScreen? =
    if (arg.startsWith(PAGE_ARG)) arg.removePrefix(PAGE_ARG).takeIf { k -> PROJECT_PAGES.any { it.first == k } }?.let { PScreen.Page(it) } else detailOf(arg)

@Composable
private fun ProjectsRoot(ctx: FeatureContext) {
    val api = remember { ProjectsApi(ctx.container.api) }
    val startNew = ctx.arg == "new"
    var stack by rememberSaveable(stateSaver = STACK_SAVER) {
        mutableStateOf(listOfNotNull<PScreen>(PScreen.List, ctx.arg?.takeIf { it.isNotBlank() && !startNew }?.let { screenOf(it) }))
    }
    val states = rememberSaveableStateHolder()
    fun push(s: PScreen) { states.removeState(stack.size); stack = stack + s }
    fun pop() { if (stack.size > 1) { states.removeState(stack.lastIndex); stack = stack.dropLast(1) } else ctx.onBack?.invoke() }
    BackHandler(enabled = stack.size > 1) { pop() }
    val snack = remember { SnackbarHostState() }
    val rootScope = rememberCoroutineScope()
    val notice: (String) -> Unit = { snack.toast(rootScope, it) }
    states.SaveableStateProvider(stack.lastIndex) { when (val s = stack.last()) {
        PScreen.List -> ProjectList(ctx, api, onOpen = { push(PScreen.Detail(it)) }, onReview = { pid, tab -> push(PScreen.Detail(pid, tab)) }, onPage = { push(PScreen.Page(it)) }, onBack = { ctx.onBack?.invoke() }, startNew = startNew)
        is PScreen.Page -> ProjectPageScreen(ctx, s.key, onOpen = { pid, tab -> push(PScreen.Detail(pid, tab)) }, onBack = ::pop)
        is PScreen.Detail -> ProjectDetail(ctx, api, s.pid, snack, initialTab = s.tab, initialInner = s.inner, onBack = ::pop, onFile = { f, ro -> push(PScreen.FileView(s.pid, f, ro)) }, onMain = { ro -> push(PScreen.Main(s.pid, ro)) })
        is PScreen.FileView -> ProjectFileScreen(ctx, api, s.pid, s.file, s.readOnly, snack, notice, onBack = ::pop)
        is PScreen.Main -> ProjectPageEditScreen(api, s.pid, s.readOnly, snack, notice, onBack = ::pop)
    } }
}

/** `ctx.arg` "pj-..." or "pj-.../<tab or inner view>" (also the old plan, tasks, lead and log) -> (id, tab). */
internal fun detailArg(arg0: String): Pair<String, Int> {
    val arg = arg0.substringBefore('?')
    val tab = when (val k = arg.substringAfter('/', "").substringBefore('/')) {
        "plan", "tasks", "lead", "lead-plan" -> TAB_WORK
        "log" -> TAB_TIMELINE
        else -> TAB_KEYS.indexOf(k).coerceAtLeast(TAB_OVERVIEW)
    }
    return arg.substringBefore('/') to tab
}

/** View inside the page that "pj-.../<key>" opens; "" = none. */
internal fun innerArg(arg: String): String = arg.substringBefore('?').substringAfter('/', "").substringBefore('/').takeIf { it in INNER_KEYS }.orEmpty()

internal const val TAB_OVERVIEW = 0
/** Own tasks, agent plans, the review or Restructure run, open items (ProjectWork.kt). */
internal const val TAB_WORK = 1
internal const val TAB_FILES = 2
internal const val TAB_CHATS = 3
/** Review projects only (wiki and list reviews): the walk. */
internal const val TAB_REVIEW = 4
/** The whole Log, then goals, deadlines and events. */
internal const val TAB_TIMELINE = 5
/** The project's story for a write-up (ProjectStory.kt). */
internal const val TAB_STORY = 6
internal val TAB_KEYS = listOf("overview", "work", "files", "chats", "review", "timeline", "story")

/** Tabs in screen order: Review after Overview for a wiki review project. */
internal fun projectTabs(kind: String, paged: Boolean = true): List<Int> =
    listOfNotNull(TAB_OVERVIEW, TAB_REVIEW.takeIf { kind in REVIEW_KINDS }, TAB_WORK, TAB_TIMELINE, TAB_STORY.takeIf { paged && kind !in REVIEW_KINDS }, TAB_FILES, TAB_CHATS)

/** Project kinds with the Review tab: wiki and list reviews (src/constants.py REVIEW_PROJECT_KINDS). */
internal val REVIEW_KINDS = setOf("wiki_review", "memory_review", "entity_review", "rules_review", "skill_review", "projects_review")
internal const val STRUCTURE_KIND = "wiki_structure"

private fun detailOf(arg: String): PScreen.Detail = detailArg(arg).let { (pid, tab) -> PScreen.Detail(pid, tab, innerArg(arg)) }

/** Projects whose name contains [q] (the web's nav search, projects/index.js:683-692; case-insensitive). */
internal fun filterProjects(list: List<Project>, q: String): List<Project> {
    val needle = q.trim().lowercase()
    return if (needle.isEmpty()) list else list.filter { needle in it.name.lowercase() }
}

@Composable
private fun ProjectList(ctx: FeatureContext, api: ProjectsApi, onOpen: (String) -> Unit, onReview: (String, Int) -> Unit, onPage: (String) -> Unit, onBack: () -> Unit, startNew: Boolean = false) {
    var query by rememberSaveable { mutableStateOf("") }
    var creating by rememberSaveable { mutableStateOf(false) }
    var reviewList by rememberSaveable { mutableStateOf<String?>(null) }
    val reviewContext = androidx.compose.ui.platform.LocalContext.current
    val reviewToast: (String) -> Unit = { android.widget.Toast.makeText(reviewContext, it, android.widget.Toast.LENGTH_LONG).show() }
    fun newProject() { creating = true }
    var startedNew by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(startNew) { if (startNew && !startedNew) { startedNew = true; newProject() } }
    val cardsApi = remember { ProjectCardsApi(ctx.container.api) }
    val boardPrefsStore = remember { ctx.container.appContext.getSharedPreferences("project_board_view", android.content.Context.MODE_PRIVATE) }
    fun str(k: String, d: String = "") = boardPrefsStore.getString(k, d) ?: d
    var prefs by remember { mutableStateOf(BoardPrefs(
        sort = str("sort", "updated"), machine = str("machine"), size = str("size"), stale = boardPrefsStore.getBoolean("stale", false),
        waiting = boardPrefsStore.getBoolean("waiting", false),
        type = str("type"), category = str("category"), status = str("status", "open"), place = str("place"), tag = str("tag"),
        group = str("group", "category"), layout = str("layout", "cards"), detail = str("detail", "simple"),
        pictures = boardPrefsStore.getBoolean("pictures", true))) }
    val expanded = remember { mutableStateListOf<String>() }
    fun setPrefs(p: BoardPrefs) {
        prefs = p
        boardPrefsStore.edit().putString("sort", p.sort).putString("machine", p.machine).putString("size", p.size).putBoolean("stale", p.stale).putBoolean("waiting", p.waiting)
            .putString("type", p.type).putString("category", p.category).putString("status", p.status).putString("place", p.place)
            .putString("tag", p.tag).putString("group", p.group).putString("layout", p.layout).putString("detail", p.detail).putBoolean("pictures", p.pictures).apply()
    }
    val navApi = remember { ProjectNavApi(ctx.container.api) }
    var views by remember { mutableStateOf<List<BoardView>>(emptyList()) }
    LaunchedEffect(Unit) { views = dev.outis.app.core.ui.attempt { navApi.views() }.getOrDefault(emptyList()) }
    var showDone by rememberSaveable { mutableStateOf(false) }
    var showArchived by rememberSaveable { mutableStateOf(false) }
    var editing by remember { mutableStateOf<BoardProject?>(null) }
    val asked = remember { mutableStateListOf<String>() }
    val boardScope = rememberCoroutineScope()
    val lists = rememberLoad(Unit) { api.list("active").settings to cardsApi.board() }
    OnResumeAgain { lists.reload(quiet = true) }
    fun refreshAll() {
        boardScope.launch {
            try {
                val r = cardsApi.refresh()
                asked.addAll(r.started)
                reviewToast(if (r.started.isEmpty()) r.message.ifBlank { "Every card is up to date." } else "Asked the agent to rewrite ${r.started.size} card${if (r.started.size == 1) "" else "s"}.")
            } catch (e: Exception) { reviewToast(e.userText("Not asked")) }
        }
    }
    Scaffold(
        topBar = {
            OutisTopBar("Projects", onBack = onBack, icon = FileIcons.Folder) {
                OutisIconButton(OutisIcons.Archive, contentDescription = "Archived projects", onClick = { ctx.openFeature("library", "archive:projects") })
                OutisIconButton(OutisIcons.ClipboardCheck, contentDescription = "Review…", onClick = { reviewList = "projects" })
                OutisIconButton(OutisIcons.Sparkles, contentDescription = "Refresh summaries", onClick = { refreshAll() })
                OutisIconButton(OutisIcons.Settings, contentDescription = "Project settings", onClick = { ctx.openFeature("settings", "projects") })
                OutisIconButton(OutisIcons.Plus, contentDescription = "New project", onClick = { newProject() })
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.padding(pad)) {
            SearchField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search name, summary, tags")
            dev.outis.app.core.ui.components.PillRow { PROJECT_PAGES.forEach { (key, label, icon) -> dev.outis.app.core.ui.components.Pill(label, icon = icon, onClick = { onPage(key) }) } }
            LoadBox(lists.state, lists.refreshing, lists::refresh, "No projects yet. Start one with New project.", { it.second.projects.isEmpty() }) { (settings, board) ->
                val (once, lasting) = board.projects.partition { it.oneOff && it.status == "active" }
                val split = ProjectNavLogic.split(lasting, prefs, query)
                val oneOffs = ProjectNavLogic.sorted(once.filter { ProjectNavLogic.matches(it, query) }, prefs)
                val shown = split.main
                val done = split.done.orEmpty()
                val archived = split.archived.orEmpty()
                val searching = query.isNotBlank()
                val busy = board.board.refreshing + asked
                fun pin(p: BoardProject) { boardScope.launch {
                    try { navApi.setPinned(p.id, !p.nav.pinned); lists.reload(quiet = true) } catch (e: Exception) { reviewToast(e.userText("Not pinned")) }
                } }
                val card: @androidx.compose.runtime.Composable (BoardProject, Boolean) -> Unit = { p, live ->
                    ProjectCard(ctx.container, p, live && p.id in busy, onOpen = { onOpen(p.id) }, onEdit = if (live) ({ editing = p }) else null,
                        onPin = { pin(p) }, onPick = { f -> setPrefs(prefs.f()) }, onOpenProject = { onOpen(it) },
                        onOpenEntity = { ctx.openFeature("entities", it) }, words = board.board.sectionWords,
                        full = prefs.detail == "detailed" || p.id in expanded,
                        onExpand = if (prefs.detail == "detailed") null else ({ if (!expanded.remove(p.id)) expanded.add(p.id) }))
                }
                androidx.compose.foundation.layout.BoxWithConstraints {
                    val perRow = wallColumns(maxWidth)
                    fun androidx.compose.foundation.lazy.LazyListScope.rows(of: List<BoardProject>, key: String, live: Boolean) = when (prefs.layout) {
                        "list" -> items(of, key = { key + it.id }) { p -> ProjectListRow(p) { onOpen(p.id) } }
                        "wall" -> if (prefs.pictures) items(of.chunked(perRow), key = { "wall-$key" + it.first().id }) { row -> ProjectWall(row, ctx.container.api) { onOpen(it) } }
                            else item(key = "wall-$key") { ProjectWall(of) { onOpen(it) } }
                        else -> items(of, key = { key + it.id }) { p -> card(p, live) }
                    }
                    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.lg)) {
                        item {
                            val s = settings
                            Text(
                                if (s.deleteDays > 0) "Projects are archived only by you, except finished one-offs (their files are kept first); archived ones move to the Trash ${s.deleteDays} days later."
                                else "Projects are archived only by you, except finished one-offs (their files are kept first); archived ones are never deleted automatically.",
                                Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.muted,
                            )
                        }
                        item {
                            BoardNavFilters(lasting, prefs, views, { setPrefs(it) },
                                onSaveView = { n -> boardScope.launch {
                                    dev.outis.app.core.ui.attempt { navApi.changeViews { all -> ProjectNavLogic.saveView(all, n, prefs) } }
                                        .onSuccess { views = it; reviewToast("View saved.") }.onFailure { reviewToast(it.userText("Not saved")) }
                                } },
                                onDeleteView = { n -> boardScope.launch {
                                    dev.outis.app.core.ui.attempt { navApi.changeViews { all -> all.filter { it.name != n } } }
                                        .onSuccess { views = it }.onFailure { reviewToast(it.userText("Not deleted")) }
                                } }, words = board.board.sectionWords)
                        }
                        item { BoardFilters(lasting, prefs, board.board.staleDays) { setPrefs(it) } }
                        if (prefs.layout == "wall") item { WallLegend() }
                        val groups = ProjectNavLogic.group(shown, prefs.group, board.board.sectionWords)
                        if (prefs.group.isEmpty()) item { SectionHeader("Projects", count = shown.size) }
                        if (shown.isEmpty()) item { EmptyState("No projects match.") }
                        groups.forEach { (label, rows) ->
                            if (prefs.group.isNotEmpty()) item(key = "g-$label") { SectionHeader(label, count = rows.size) }
                            rows(rows, "g-$label-", true)
                        }
                        if (oneOffs.isNotEmpty()) {
                            item(key = "once") { SectionHeader("One-off", count = oneOffs.size) }
                            items(oneOffs, key = { "o-" + it.id }) { p -> ProjectListRow(p) { onOpen(p.id) } }
                        }
                        if (done.isNotEmpty()) {
                            item { CollapsibleSectionHeader("Done", showDone || searching, { showDone = !showDone }, count = done.size) }
                            if (showDone || searching) rows(done, "d-", true)
                        }
                        if (archived.isNotEmpty()) {
                            item { CollapsibleSectionHeader("Archived", showArchived || searching, { showArchived = !showArchived }, count = archived.size) }
                            if (showArchived || searching) rows(archived, "a-", false)
                        }
                    }
                }
            }
        }
    }
    if (creating) {
        NewProjectDialog(ctx.container.api, onDismiss = { creating = false },
            onReviewList = { l -> reviewList = l }) { pid, _, goal ->
            creating = false
            lists.reload()
            if (goal == null) onOpen(pid)
            else boardScope.launch {
                val chat = dev.outis.app.core.ui.attempt { startGoalChat(ctx.container, pid, goal) }.onFailure { reviewToast(it.userText("The chat did not start")) }.getOrNull()
                if (chat != null) ctx.openChatFrom(chat, "projects", "$pid/overview") else onOpen(pid)
            }
        }
    }
    editing?.let { p ->
        CardSummarySheet(cardsApi, p, onDismiss = { editing = null }) { msg ->
            editing = null
            reviewToast(msg)
            lists.reload(quiet = true)
        }
    }
    reviewList?.let { l ->
        ListReviewDialog(l, ctx.container.api, openProject = { reviewList = null; lists.reload(); onReview(it, if (l == "projects") TAB_REVIEW else TAB_WORK) }, toast = { reviewToast(it) }, onDismiss = { reviewList = null })
    }
}

@Composable
private fun ProjectDetail(
    ctx: FeatureContext,
    api: ProjectsApi,
    pid: String,
    snack: SnackbarHostState,
    initialTab: Int = 0,
    initialInner: String = "",
    onBack: () -> Unit,
    onFile: (ProjectFile, Boolean) -> Unit,
    onMain: (Boolean) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var tab by rememberSaveable { mutableIntStateOf(initialTab) }
    var inner by rememberSaveable(pid) { mutableStateOf(initialInner) }
    var fileActions by remember { mutableStateOf<ProjectFile?>(null) }
    var chatActions by remember { mutableStateOf<ProjectChat?>(null) }
    var renamingChat by remember { mutableStateOf<ProjectChat?>(null) }
    var renamingFile by remember { mutableStateOf<ProjectFile?>(null) }
    var editingImage by remember { mutableStateOf<ProjectFile?>(null) }
    var renaming by remember { mutableStateOf(false) }
    var lifecycle by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    var archiving by remember { mutableStateOf(false) }
    var removingChats by remember { mutableStateOf<List<String>?>(null) }
    var addingChat by remember { mutableStateOf(false) }
    var upload by remember { mutableStateOf<Float?>(null) }
    var busy by remember { mutableStateOf(false) }
    var recapping by remember { mutableStateOf(false) }
    var saveTarget by remember { mutableStateOf<ProjectFile?>(null) }

    val project = rememberLoad(pid) { api.get(pid) }
    val state = project.state
    val reload = project.generation
    var glance by remember(pid) { mutableStateOf<ProjectGlance?>(null) }
    var glanceError by remember(pid) { mutableStateOf<String?>(null) }
    var page by remember(pid) { mutableStateOf<PageData?>(null) }
    var pageError by remember(pid) { mutableStateOf<String?>(null) }
    var log by remember(pid) { mutableStateOf<PageEntries?>(null) }
    var logError by remember(pid) { mutableStateOf<String?>(null) }
    var sections by remember(pid) { mutableStateOf<SectionsView?>(null) }
    var links by remember(pid) { mutableStateOf<List<NavLink>>(emptyList()) }
    var code by remember(pid) { mutableStateOf<CodeView?>(null) }
    var bump by remember { mutableIntStateOf(0) }
    val pageApi = remember { ProjectPageApi(ctx.container.api) }
    val shown = if (inner.isEmpty()) tab else -1
    LaunchedEffect(pid, shown == TAB_OVERVIEW, reload, bump) {
        if (shown != TAB_OVERVIEW) return@LaunchedEffect
        val http = ctx.container.api
        launch { dev.outis.app.core.ui.attempt { api.glance(pid) }.onSuccess { glance = it; glanceError = null }.onFailure { glanceError = it.userText() } }
        launch { dev.outis.app.core.ui.attempt { ProjectNavApi(http).links(pid) }.onSuccess { links = it } }
        dev.outis.app.core.ui.attempt { ProjectSectionsApi(http).get(pid) }.onSuccess { v ->
            sections = v
            if ("code" in v.on) dev.outis.app.core.ui.attempt { ProjectCodeApi(http).get(pid) }.onSuccess { code = it }
        }
    }
    LaunchedEffect(pid, shown == TAB_OVERVIEW || shown == TAB_WORK, reload, bump) {
        if (shown == TAB_OVERVIEW || shown == TAB_WORK) dev.outis.app.core.ui.attempt { pageApi.page(pid) }.onSuccess { page = it; pageError = null }.onFailure { pageError = it.userText() }
    }
    LaunchedEffect(pid, shown == TAB_TIMELINE, reload, bump) {
        if (shown == TAB_TIMELINE) dev.outis.app.core.ui.attempt { pageApi.entries(pid) }.onSuccess { log = it; logError = null }.onFailure { logError = it.userText() }
    }
    dev.outis.app.core.platform.events.OnLive(dev.outis.app.core.platform.events.LiveRefresh.STATUS, dev.outis.app.core.platform.events.LiveRefresh.TASKS,
        dev.outis.app.core.platform.events.LiveRefresh.NEEDS_YOU) { bump++ }
    val chatApi = remember { ChatListApi(ctx.container) }
    OnResumeAgain { project.reload(quiet = true) }
    val chatIds = (state as? Load.Ok)?.value?.chats?.map { it.id }?.toSet().orEmpty()
    val screenLife = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(screenLife, chatIds) {
        screenLife.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.RESUMED) {
            launch {
                dev.outis.app.core.platform.events.LiveEvents.sessions.collect { e ->
                    if (e.chatId in chatIds && !e.running) { project.reload(quiet = true) }
                }
            }
            launch {
                dev.outis.app.core.platform.events.LiveEvents.projects.collectLatest { e ->
                    if (e.projectId == pid) { kotlinx.coroutines.delay(ProjectEvents.DEBOUNCE_MS); project.reload(quiet = true) }
                }
            }
            dev.outis.app.core.platform.events.pollWhileResumed(30_000) {
                if (!dev.outis.app.core.platform.events.LiveEvents.streamUp) { project.reload(quiet = true) }
                true
            }
        }
    }
    fun openChat(sid: String) = ctx.openChatFrom(sid, "projects", "$pid/${inner.ifEmpty { TAB_KEYS.getOrElse(tab) { "overview" } }}")
    val notify: (String) -> Unit = { snack.toast(scope, it) }
    val runs = remember(pid) { RunHolder(pid, ctx.container.api, scope, notify) }
    /** Work opens at the run: from a link, and from the Review tab. */
    var toRun by rememberSaveable(pid) { mutableStateOf(initialTab == TAB_WORK) }
    fun showTab(t: Int) { toRun = t == TAB_WORK; tab = t }
    val questionsApi = remember { dev.outis.app.feature.questions.QuestionsApi(ctx.container.api) }
    fun run(block: suspend () -> Unit) {
        scope.runAction(notify, always = { project.reload() }) { block() }
    }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        val src = uris.map { uploadSource(context, it) }
        scope.launch {
            upload = 0f
            try {
                uploadWithProgress(context, ctx.container, api.uploadPath(pid), emptyMap(), src, "files") { sent, total ->
                    upload = total?.takeIf { it > 0 }?.let { sent.toFloat() / it }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                notify(e.userText())
            } finally {
                upload = null
                project.reload()
            }
        }
    }
    val fileSaver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri ->
        val f = saveTarget ?: return@rememberLauncherForActivityResult
        saveTarget = null
        if (uri == null) return@rememberLauncherForActivityResult
        scope.runAction(notify) {
            downloadToUri(context, ctx.container.api, api.filePath(pid, f.path), mapOf("download" to 1), uri)
            snack.showSnackbar("Saved ${f.name.ifEmpty { f.path }}")
        }
    }

    /** New chat in the project: create the session, attach it before the first turn (projects/index.js:270-294). */
    fun newChat() {
        if (busy) return
        busy = true
        scope.launch {
            try {
                val def = ctx.container.api.defaultChat()
                val created = ctx.container.api.createSession("New chat", def)
                api.addChat(pid, created.id)
                openChat(created.id)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                notify(e.userText())
            } finally {
                busy = false
            }
        }
    }
    /** Update now (projects/index.js `_recapNow`): recap the latest chat into the project's Log. */
    fun recap() {
        if (recapping) return
        recapping = true
        scope.launch {
            try {
                val out = api.recap(pid)
                snack.showSnackbar(ProjectLifecycle.recapMessage(out.added))
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                snack.showSnackbar("Not updated: ${e.userText()}")
            } finally {
                recapping = false
                project.reload()
            }
        }
    }

    val p = (state as? Load.Ok)?.value
    val readOnly = p != null && !p.isActive
    fun openInner(key: String) { if (key == INNER_GOAL) onMain(readOnly) else inner = key }
    fun closeInner() { inner = "" }
    BackHandler(enabled = inner.isNotEmpty()) { closeInner() }
    fun startGoal(goal: String) {
        if (busy) return
        busy = true
        scope.runAction(notify, always = { busy = false }) { openChat(startGoalChat(ctx.container, pid, goal)) }
    }
    fun pageActions(proj: Project): List<dev.outis.app.core.ui.SheetAction> {
        fun a(icon: androidx.compose.ui.graphics.vector.ImageVector, label: String, danger: Boolean = false, go: () -> Unit) = dev.outis.app.core.ui.SheetAction(label, icon, danger, go)
        return buildList {
            if (proj.isActive) {
                add(a(FileIcons.Edit, "Rename") { renaming = true })
                if (proj.oneOff) add(a(FileIcons.Folder, "Keep as project") { run { api.keep(pid) } })
                add(a(FileIcons.History, "Keep how long…") { lifecycle = true })
                if (proj.chats.isNotEmpty()) add(a(OutisIcons.Cross, "Remove chats…") { removingChats = proj.chats.map { it.id } })
                add(a(FileIcons.Archive, "Archive…") { archiving = true })
            } else add(a(FileIcons.Archive, "Restore") { run { api.restore(pid) } })
            add(a(FileIcons.Folder, "Open in Workspace") { ctx.openFeature("workspace", "Projects/$pid") })
            add(a(FileIcons.Trash, "Move to Trash", danger = true) { deleting = true })
        }
    }
    editingImage?.let { f ->
        val gapi = remember { dev.outis.app.feature.gallery.GalleryApi(ctx.container.api) }
        dev.outis.app.feature.gallery.PhotoEditor(ctx, gapi, dev.outis.app.feature.gallery.PhotoSource.ProjectFile(pid, f.path),
            onClose = { editingImage = null }, onSaved = { project.reload() })
        return
    }
    Scaffold(
        topBar = {
            OutisTopBar(p?.name ?: "Project", onBack = { if (inner.isEmpty()) onBack() else closeInner() }, accentTitle = false) {
                if (p != null && !readOnly) OutisIconButton(OutisIcons.Plus, contentDescription = "New chat", enabled = !busy, onClick = ::newChat)
                if (p != null) OutisIconButton(OutisIcons.Settings, contentDescription = "Project settings", onClick = { inner = INNER_SETTINGS })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.padding(pad)) {
            if (p != null) {
                Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    val last = p.lastActivity?.let { "last active ${ProjectLifecycle.ago(it)}" }.orEmpty()
                    Text(
                        PageText.head(p, last),
                        style = MaterialTheme.typography.bodySmall,
                        color = if (p.expiring) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted,
                    )
                    if (readOnly) Banner(
                        "This project is archived and read-only.",
                        tone = BannerTone.Warn,
                        actionLabel = "Restore project",
                        onAction = { run { api.restore(pid) } },
                    )
                }
            }
            val tabs = projectTabs(p?.kind.orEmpty(), paged = p?.state?.local != true).let { if (tab == TAB_REVIEW && TAB_REVIEW !in it) listOf(TAB_OVERVIEW, TAB_REVIEW) + it.drop(1) else it }
            if (inner.isNotEmpty()) dev.outis.app.core.ui.components.SectionHeader(innerTitle(inner))
            else UnderlineTabs(
                tabs.map { t ->
                    when (t) {
                        TAB_REVIEW -> TabItem("Review"); TAB_STORY -> TabItem("Story"); TAB_TIMELINE -> TabItem("Timeline")
                        TAB_WORK -> TabItem("Work", count = page?.counts?.work?.takeIf { it > 0 })
                        TAB_FILES -> TabItem("Files", count = p?.files?.size?.takeIf { it > 0 })
                        TAB_CHATS -> TabItem("Chats", count = p?.chats?.size?.takeIf { it > 0 })
                        else -> TabItem("Overview")
                    }
                },
                selected = tabs.indexOf(tab).coerceAtLeast(0),
                onSelect = { toRun = false; tab = tabs[it] },
                scrollable = true,
            )
            upload?.let { LinearProgressIndicator(progress = { it }, modifier = Modifier.fillMaxWidth()) }
            if (busy || recapping) LinearProgressIndicator(Modifier.fillMaxWidth())
            LoadBox(state, project.refreshing, project::refresh, "", { false }) { proj ->
                val scoped = PageScope(ctx, pid, proj, page, pageError, readOnly, snack, notify, changed = { project.reload(quiet = true) }, openChat = ::openChat, startGoal = ::startGoal,
                    openTab = { tab = it }, openInner = ::openInner)
                val hasRun = proj.kind in RUN_KINDS
                if (hasRun) FollowRun(runs, inner.isEmpty() && (tab == TAB_WORK || tab == TAB_REVIEW), reload)
                if (inner.isNotEmpty()) when (inner) {
                    INNER_SETTINGS -> ProjectSettingsInner(scoped, proj.card(), reload, pageActions(proj))
                    else -> SectionInner(scoped, inner, reload)
                } else when (tab) {
                    TAB_REVIEW -> RunReviewTab(runs, remember { dev.outis.app.feature.notes.NotesApi(ctx.container.api) }, readOnly,
                        openNote = { p -> ctx.openFeature("notes", p) }, openTab = ::showTab, toast = notify,
                        reviewProject = { id, reviewed, archived -> ReviewProject(ctx, id, reviewed, reload, snack, archived) },
                        onPause = onBack,
                        pageQuestions = { path ->
                            dev.outis.app.feature.questions.ProjectPageQuestions(questionsApi, pid, path,
                                openNote = { p -> ctx.openFeature("notes", p) }, toast = notify)
                        })
                    TAB_OVERVIEW -> ProjectOverview(scoped, proj.card(), glance, glanceError, onGlanceRetry = { bump++ }, sections, links, code, reload,
                        onMark = { note -> run { ProjectCardsApi(ctx.container.api).markProgress(pid, note) } })
                    TAB_WORK -> {
                        val parts = if (hasRun) runSections(runs, proj.kind, readOnly, ::openChat, { p -> ctx.openFeature("notes", p) }, ::showTab, notify) else emptyList()
                        ProjectTasksTab(ctx, pid, readOnly, snack, showLast = if (toRun && parts.isNotEmpty() && runs.view != null && page != null) parts.size + 1 else 0, onShown = { toRun = false }) { workItems(scoped, parts) }
                    }
                    TAB_TIMELINE -> ProjectTimelineTab(scoped, log, logError, recapping, ::recap)
                    TAB_STORY -> ProjectStoryTab(ctx, pid, readOnly, reload, snack, ::openChat)
                    TAB_FILES -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.sm)) {
                        if (!readOnly) item {
                            Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                                GhostButton("Upload", icon = FileIcons.Upload, small = true, enabled = upload == null, onClick = { picker.launch(arrayOf("*/*")) })
                            }
                        }
                        val files = proj.files
                        if (files.isEmpty()) item { EmptyState("No files.") }
                        cardItems(files, key = { it.path }) { f ->
                            ListRow(
                                title = f.path,
                                icon = FileIcons.forKind(f.kind),
                                iconTint = MaterialTheme.colorScheme.muted,
                                subtitle = listOfNotNull(if (f.main) "workspace notes" else null, humanSize(f.size).ifEmpty { null }, f.modified?.let(ProjectLifecycle::day)).joinToString(" · "),
                                trailing = { OutisIconButton(FileIcons.MoreVert, contentDescription = "More actions", onClick = { fileActions = f }) },
                                onClick = { onFile(f, readOnly) },
                                onLongClick = { fileActions = f },
                            )
                        }
                    }
                    else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.sm)) {
                        if (!readOnly) item {
                            Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                PrimaryButton("New chat", icon = OutisIcons.Plus, small = true, enabled = !busy, onClick = ::newChat)
                                GhostButton("Add a chat…", icon = OutisIcons.Chat, small = true, onClick = { addingChat = true })
                            }
                        }
                        if (proj.chats.isEmpty()) item { dev.outis.app.core.ui.components.CardGroup(null) { EmptyState(if (readOnly) "No chats." else "No chats yet. Start one with New chat.") } }
                        cardItems(proj.chats, key = { it.id }) { c ->
                            val bits = listOfNotNull("${c.messageCount} messages", c.lastMessageAt?.let { ProjectLifecycle.ago(it) }, "archived".takeIf { c.archived }, "in Trash".takeIf { c.trashed })
                            ListRow(
                                title = c.name,
                                icon = OutisIcons.Chat,
                                subtitle = bits.joinToString(" · "),
                                trailing = {
                                    if (!readOnly) OutisIconButton(FileIcons.MoreVert, contentDescription = "More actions", onClick = { chatActions = c })
                                },
                                onClick = { openChat(c.id) },
                                onLongClick = { chatActions = c },
                            )
                        }
                    }
                }
            }
        }
    }

    chatActions?.let { c ->
        OutisSheet(onDismiss = { chatActions = null }, title = c.name) {
            SheetAction(OutisIcons.Chat, "Open chat") { chatActions = null; openChat(c.id) }
            if (!readOnly) SheetAction(OutisIcons.Cross, "Leave project") { chatActions = null; run { api.removeChat(pid, c.id) } }
            if (!readOnly && !c.archived && !c.trashed) {
                SheetAction(FileIcons.Edit, "Rename") { chatActions = null; renamingChat = c }
                SheetAction(FileIcons.Archive, "Archive") { chatActions = null; run { chatApi.archive(c.id) } }
                SheetAction(FileIcons.Trash, "Move to Trash") {
                    chatActions = null
                    scope.launch {
                        val r = dev.outis.app.core.ui.attempt { chatApi.trash(c.id) }
                        project.reload()
                        r.exceptionOrNull()?.let { notify("Not moved: ${it.userText()}") }
                            ?: if (snack.trashUndo("Moved ${c.name} to the Trash", "chats")) run { chatApi.restore(c.id) } else Unit
                    }
                }
            }
        }
    }
    renamingChat?.let { c ->
        NameDialog("Rename chat", c.name, confirm = "Rename", onDismiss = { renamingChat = null }) { name ->
            renamingChat = null
            run { chatApi.rename(c.id, name) }
        }
    }

    fileActions?.let { f ->
        OutisSheet(onDismiss = { fileActions = null }, title = f.path) {
            fun close(b: () -> Unit) { fileActions = null; b() }
            SheetAction(FileIcons.File, "Open") { close { onFile(f, readOnly) } }
            if (!readOnly && f.kind == "image") SheetAction(FileIcons.Edit, "Edit in image editor") { close { editingImage = f } }
            SheetAction(FileIcons.Download, "Download") { close { saveTarget = f; fileSaver.launch(f.name.ifEmpty { f.path.substringAfterLast('/') }) } }
            SheetAction(FileIcons.Share, "Share") {
                close {
                    scope.runAction(notify) {
                        val file = downloadToCache(context, ctx.container.api, api.filePath(pid, f.path), mapOf("download" to 1), f.name.ifEmpty { f.path })
                        shareFile(context, file, mimeFor(file.name))
                    }
                }
            }
            if (!readOnly && !f.main) {
                SheetAction(FileIcons.Text, "Save to wiki") {
                    close { scope.runAction(notify) { val p = api.toWiki(pid, f.path); snack.showSnackbar(p?.let { "Saved to wiki: $it" } ?: "Saved to wiki") } }
                }
                SheetAction(FileIcons.Edit, "Rename") { close { renamingFile = f } }
                SheetAction(FileIcons.Trash, "Move to Trash", danger = true) {
                    close {
                        scope.runAction(notify) {
                            val t = api.deleteFile(pid, f.path)
                            project.reload()
                            if (snack.undoTrash("Moved ${f.name} to the Trash", t.undo, api::untrash)) project.reload()
                        }
                    }
                }
            }
        }
    }

    if (addingChat && p != null) {
        AddChatSheet(ctx, exclude = p.chats.map { it.id }.toSet(), projectName = p.name, onDismiss = { addingChat = false }) { sid ->
            addingChat = false
            scope.launch {
                dev.outis.app.core.ui.attempt { api.addChat(pid, sid) }
                    .onSuccess { snack.showSnackbar("Moved to project ${p.name}"); project.reload() }
                    .onFailure { snack.showSnackbar("Not moved: ${it.userText()}") }
            }
        }
    }
    renamingFile?.let { f ->
        NameDialog("Rename", f.name.ifEmpty { f.path.substringAfterLast('/') }, confirm = "Rename", onDismiss = { renamingFile = null }) { to ->
            renamingFile = null
            run { api.rename(pid, f.path, to) }
        }
    }
    if (renaming && p != null) {
        NameDialog("Rename project", p.name, confirm = "Rename", onDismiss = { renaming = false }) { name ->
            renaming = false
            run { api.update(pid, name, null, setDays = false) }
        }
    }
    if (archiving && p != null) {
        ArchiveProjectSheet(ctx.container.api, pid, p.name, onDismiss = { archiving = false }) {
            archiving = false
            notify("Archiving ${p.name}: keeping its files…")
            run { api.archive(pid) }
        }
    }
    if (deleting && p != null) {
        DeleteProjectSheet(ctx.container.api, pid, p.name, onDismiss = { deleting = false }) { how ->
            deleting = false
            scope.runAction(notify) {
                val t = ProjectSpotApi(ctx.container.api).delete(pid, how)
                if (snack.undoTrash("Moved ${p.name} to the Trash", t.undo, api::untrash)) project.reload() else onBack()
            }
        }
    }
    removingChats?.let { ids ->
        if (p != null) RemoveChatsSheet(ids.size, p.name, onDismiss = { removingChats = null }) { toTrash ->
            removingChats = null
            scope.launch {
                val left = mutableListOf<String>()
                for (sid in ids) {
                    val r = dev.outis.app.core.ui.attempt { api.removeChat(pid, sid) }
                    r.exceptionOrNull()?.let { notify("Not removed: ${it.userText()}") }
                    if (r.isFailure) break
                    left += sid
                }
                val trashed = if (toTrash) left.filter { sid -> dev.outis.app.core.ui.attempt { chatApi.trash(sid) }.isSuccess } else emptyList()
                project.reload()
                if (left.isEmpty()) return@launch
                val msg = RemoveChatsLogic.done(left.size, trashed.size, if (toTrash) left.size - trashed.size else 0, p.name)
                if (trashed.isNotEmpty()) {
                    if (snack.trashUndo(msg, "chats")) {
                        trashed.forEach { sid -> dev.outis.app.core.ui.attempt { chatApi.restore(sid) } }
                    }
                } else snack.showSnackbar(msg)
            }
        }
    }
    if (lifecycle && p != null) {
        LifecycleDialog(p, onDismiss = { lifecycle = false }) { d ->
            lifecycle = false
            run { api.update(pid, null, d, setDays = true) }
        }
    }
}

/** Runs [block] each time the screen resumes after the first (back from a chat, another app). */
@Composable
internal fun OnResumeAgain(block: () -> Unit) {
    val owner = androidx.lifecycle.compose.LocalLifecycleOwner.current
    val latest = androidx.compose.runtime.rememberUpdatedState(block)
    androidx.compose.runtime.DisposableEffect(owner) {
        var first = true
        val obs = androidx.lifecycle.LifecycleEventObserver { _, ev ->
            if (ev == androidx.lifecycle.Lifecycle.Event.ON_RESUME) { if (first) first = false else latest.value() }
        }
        owner.lifecycle.addObserver(obs)
        onDispose { owner.lifecycle.removeObserver(obs) }
    }
}

/**
 * "Add a chat…" (projects/index.js:1389-1396 `_addChat`, chat/picker.js): pick one of your chats; it leaves any
 * other project it is in.
 */
@Composable
private fun AddChatSheet(ctx: FeatureContext, exclude: Set<String>, projectName: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    var q by remember { mutableStateOf("") }
    val all = rememberLoad { ctx.container.api.sessions() }
    OutisSheet(onDismiss = onDismiss, title = "Add a chat to $projectName", subtitle = "It leaves any other project it is in.") {
        SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search chats")
        when (val s = all.state) {
            Load.Loading -> dev.outis.app.core.ui.components.LoadingState()
            is Load.Err -> ErrorBlock(s.message, { all.reload() })
            is Load.Ok -> {
                val needle = q.trim().lowercase()
                val rows = s.value.filter { it.id !in exclude && (needle.isEmpty() || needle in (it.name ?: "").lowercase()) }.take(100)
                if (rows.isEmpty()) EmptyState(if (needle.isEmpty()) "No other chats." else "Nothing matches.")
                else dev.outis.app.core.ui.components.CardGroup(title = null) {
                    rows.forEachIndexed { i, c ->
                        ListRow(
                            title = c.name?.ifBlank { null } ?: "Untitled chat",
                            icon = OutisIcons.Chat,
                            subtitle = c.lastMessageAt?.let { ProjectLifecycle.ago(it) },
                            divider = i < rows.lastIndex,
                            onClick = { onPick(c.id) },
                        )
                    }
                }
            }
        }
    }
}

/** Keep how long… (projects/index.js `_openKeep`): days archived before the Trash (empty = the setting; 0 = never).
 * Only a finished one-off is archived automatically. */
@Composable
private fun LifecycleDialog(p: Project, onDismiss: () -> Unit, onSave: (Int?) -> Unit) {
    var d by remember { mutableStateOf(p.deleteDaysOverride?.toString().orEmpty()) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Keep how long…",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("Leave empty to use the default. 0 means never. Projects are archived only by you.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                OutisTextField(d, { d = it.filter(Char::isDigit) }, label = "Delete days after archiving", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            }
        },
        confirmButton = { PrimaryButton("Save", onClick = { onSave(d.toIntOrNull()) }, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** A project file: text files edit in place (`PUT {content}`), images / PDFs preview, others share. */
@Composable
private fun ProjectFileScreen(ctx: FeatureContext, api: ProjectsApi, pid: String, f: ProjectFile, readOnly: Boolean, snack: SnackbarHostState, notice: (String) -> Unit, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var text by remember { mutableStateOf<Load<String>>(Load.Loading) }
    var pdf by remember { mutableStateOf<Load<File>>(Load.Loading) }
    var value by remember { mutableStateOf(TextFieldValue("")) }
    var original by remember { mutableStateOf("") }
    var attempt by remember { mutableIntStateOf(0) }
    var saving by remember { mutableStateOf(false) }
    LaunchedEffect(attempt) {
        when (f.kind) {
            "text" -> {
                val r = loadOf { api.readText(pid, f.path) }
                if (r is Load.Ok) { original = r.value; value = TextFieldValue(r.value) }
                text = r
            }
            "pdf" -> pdf = loadOf { downloadToCache(context, ctx.container.api, api.filePath(pid, f.path), emptyMap(), "preview.pdf") }
        }
    }
    val dirty = f.kind == "text" && value.text != original
    Scaffold(
        snackbarHost = { OutisSnackbarHost(snack) },
        topBar = {
            OutisTopBar(f.name.ifEmpty { f.path }, onBack = onBack, accentTitle = false) {
                if (f.kind == "text" && !readOnly) {
                    PrimaryButton(if (saving) "Saving" else "Save", enabled = dirty && !saving, loading = saving, small = true, onClick = {
                        saving = true
                        scope.launch {
                            dev.outis.app.core.ui.attempt { api.writeText(pid, f.path, value.text) }
                                .onSuccess { original = value.text }
                                .onFailure { notice(it.userText()) }
                            saving = false
                        }
                    })
                }
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when (f.kind) {
                "text" -> when (val s = text) {
                    Load.Loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                    is Load.Err -> ErrorBlock(s.message, { attempt++ })
                    is Load.Ok -> MarkdownEditor(value, { value = it }, readOnly = readOnly, markdown = f.path.endsWith(".md", true))
                }
                "image" -> ZoomImage(ctx.container, AuthImage(api.filePath(pid, f.path), version = f.modified), f.name)
                "pdf" -> when (val s = pdf) {
                    Load.Loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                    is Load.Err -> ErrorBlock(s.message, { attempt++ })
                    is Load.Ok -> PdfPages(s.value)
                }
                else -> dev.outis.app.feature.workspace.ui.CenterText("No preview for this file type. Use Download or Share from the file's actions.")
            }
        }
    }
}

/**
 * The project page edit: Goals (projects/index.js `_renderMainDoc`), saved with `base_hash` to `PUT /state`; the page's
 * other sections (`## Rules`, notes) stay; history lives in the Log. A 409 = it changed since you opened it.
 */
@Composable
private fun ProjectPageEditScreen(api: ProjectsApi, pid: String, readOnly: Boolean, snack: SnackbarHostState, notice: (String) -> Unit, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<Load<ProjectState>>(Load.Loading) }
    var goals by remember { mutableStateOf("") }
    var base by remember { mutableStateOf<ProjectState?>(null) }
    var attempt by remember { mutableIntStateOf(0) }
    var conflict by remember { mutableStateOf(false) }
    LaunchedEffect(attempt) {
        val r = loadOf { api.state(pid) }
        if (r is Load.Ok) { base = r.value; goals = r.value.goals }
        state = r
    }
    fun save(force: Boolean) {
        scope.launch {
            try {
                val hash = if (force) api.state(pid).hash else base?.hash
                base = api.saveState(pid, goals, hash)
                conflict = false
                notice("Project page saved")
                onBack()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: ApiException) {
                if (e.status == 409) conflict = true else notice("Not saved: ${e.userText()}")
            } catch (e: Exception) {
                notice("Not saved: ${e.userText()}")
            }
        }
    }
    val dirty = base != null && goals != base?.goals
    Scaffold(
        snackbarHost = { OutisSnackbarHost(snack) },
        topBar = {
            OutisTopBar("Project page", onBack = onBack) {
                if (!readOnly) PrimaryButton("Save", enabled = dirty, small = true, onClick = { save(false) })
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when (val s = state) {
                Load.Loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                is Load.Err -> ErrorBlock(s.message, { attempt++ })
                is Load.Ok -> Column(
                    Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Space.gutter),
                    verticalArrangement = Arrangement.spacedBy(Space.md),
                ) {
                    if (conflict) Banner(
                        "It changed since you opened it (a recap or the agent). Your text is still here.",
                        tone = BannerTone.Warn,
                    )
                    if (conflict) Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        GhostButton("Show the new version", small = true, onClick = { conflict = false; attempt++ })
                        PrimaryButton("Save mine anyway", small = true, onClick = { save(true) })
                    }
                    OutisTextField(goals, { goals = it }, label = "Goals", placeholder = "What this project is for and what done looks like", singleLine = false, minLines = 5, readOnly = readOnly)
                }
            }
        }
    }
}
