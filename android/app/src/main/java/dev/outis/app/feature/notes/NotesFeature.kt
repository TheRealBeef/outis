package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.snapshots.SnapshotStateList
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.openInBrowser
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/** Wiki tab (vault). Key `notes`: saved nav slots and deep links carry it. */
val notesFeature = FeatureEntry(
    key = "notes",
    label = "Wiki",
    icon = OutisIcons.Notes,
    content = { ctx -> NotesRoot(ctx) },
)

/** Screens inside the Wiki tab, kept on a small back stack. */
sealed interface NotesScreen {
    data object Home : NotesScreen
    data class Page(val path: String) : NotesScreen
    data class PageEdit(val path: String, val propsOpen: Boolean = false) : NotesScreen
    data class History(val id: String, val path: String) : NotesScreen
    data object Lint : NotesScreen
    /** Open items in wiki pages (GET /api/vault/open-items); [project] = one project's pages. */
    data class OpenItems(val project: String = "") : NotesScreen
    /** What Outis asks about pages (today/KnowledgeQuestions.kt). */
    /** Writing guides (Formats.kt); [project] = its versions beside the generic ones. */
    data class Formats(val project: String = "") : NotesScreen
    /** The link graph; [focus] a page path to centre on (Library's Graph tab on the web). */
    data class GraphView(val focus: String? = null) : NotesScreen
    /** A JSON Canvas file, read-only (CanvasView.kt). */
    data class CanvasFile(val path: String) : NotesScreen
}

/** What every wiki screen shares: the API, the snackbar, navigation. */
class NotesUi(
    val api: NotesApi,
    val ctx: FeatureContext,
    val prefs: NotesPrefs,
    val snackbar: SnackbarHostState,
    val scope: CoroutineScope,
    private val stack: SnapshotStateList<NotesScreen>,
    private val context: android.content.Context,
) {
    fun push(s: NotesScreen) { stack.add(s) }

    /** A heading the next page view scrolls to (`[[Page#Heading]]`, vault/wikiLinks.js). */
    var pendingHeading: String? = null
    fun back() { if (stack.size > 1) stack.removeAt(stack.lastIndex) else ctx.onBack?.invoke() }
    fun replaceTop(s: NotesScreen) { if (stack.size > 1) stack[stack.lastIndex] = s else stack.add(s) }
    fun openPage(path: String) = push(if (CanvasFiles.isCanvas(path)) NotesScreen.CanvasFile(path) else NotesScreen.Page(path))

    fun toast(msg: String) { snackbar.toast(scope, msg, long = false) }

    /** Snackbar with Undo; [undo] runs when tapped. */
    fun undoable(msg: String, undo: suspend () -> Unit) {
        scope.launch { snackbar.undoable(msg, undo) }
    }

    /** A delete's Undo toast with "Open Trash" (data/trash.js `undoToast`); [source] = the Trash source key ("pages", "folders"). */
    fun trashUndoable(msg: String, source: String, undo: suspend () -> Unit) {
        scope.launch {
            if (snackbar.trashUndo(msg, source)) dev.outis.app.core.ui.attempt { undo() }.onFailure { toast(dev.outis.app.core.ui.errorLine(it, dev.outis.app.core.ui.components.UNDO_FAILED_PREFIX)) }
        }
    }

    /** Stopgap web view for parts not native yet (graph, drawing editor). */
    fun openWeb(hash: String) {
        scope.launch {
            val base = api.baseUrl() ?: return@launch
            openInBrowser(context, base.trimEnd('/') + "/" + hash)
        }
    }

    /** The wiki's link graph, native ([GraphScreen]); [focus] a page path. */
    fun openGraph(focus: String? = null) = push(NotesScreen.GraphView(focus))

    /** Snackbar with an action other than Undo. */
    fun withAction(msg: String, action: String, run: () -> Unit) {
        scope.launch {
            val r = snackbar.showSnackbar(msg, actionLabel = action, duration = SnackbarDuration.Long)
            if (r == SnackbarResult.ActionPerformed) run()
        }
    }

    val appContext: android.content.Context get() = context

    fun openUrl(url: String) {
        dev.outis.app.feature.library.DocLinks.parse(url)?.let { ctx.openFeature("library", dev.outis.app.feature.library.DocLinks.arg(it)); return }
        scope.launch {
            val full = if (url.startsWith("/")) (api.baseUrl()?.trimEnd('/') ?: "") + url else url
            openInBrowser(context, full)
        }
    }
}

/** The Wiki back stack as saved state: one string per screen. */
internal object NotesStackCodec {
    fun encode(s: NotesScreen): String = when (s) {
        NotesScreen.Home -> "home"
        NotesScreen.Lint -> "lint"
        is NotesScreen.OpenItems -> "items\u0000" + s.project
        is NotesScreen.Formats -> "formats\u0000" + s.project
        is NotesScreen.GraphView -> "graph\u0000" + s.focus.orEmpty()
        is NotesScreen.Page -> "page\u0000" + s.path
        is NotesScreen.PageEdit -> "pageedit\u0000" + s.propsOpen + "\u0000" + s.path
        is NotesScreen.History -> "history\u0000" + s.id + "\u0000" + s.path
        is NotesScreen.CanvasFile -> "canvas\u0000" + s.path
    }

    fun decode(v: String): NotesScreen? {
        val p = v.split('\u0000', limit = 3)
        return when (p[0]) {
            "home" -> NotesScreen.Home
            "lint" -> NotesScreen.Lint
            "items" -> NotesScreen.OpenItems(p.getOrNull(1).orEmpty())
            "formats" -> NotesScreen.Formats(p.getOrNull(1).orEmpty())
            "graph" -> NotesScreen.GraphView(p.getOrNull(1)?.ifEmpty { null })
            "page" -> p.getOrNull(1)?.let { NotesScreen.Page(it) }
            "pageedit" -> if (p.size == 3) NotesScreen.PageEdit(p[2], p[1] == "true") else null
            "history" -> if (p.size == 3) NotesScreen.History(p[1], p[2]) else null
            "canvas" -> p.getOrNull(1)?.let { NotesScreen.CanvasFile(it) }
            else -> null
        }
    }
}

private val NotesScreenSaver = androidx.compose.runtime.saveable.Saver<SnapshotStateList<NotesScreen>, ArrayList<String>>(
    save = { ArrayList(it.map(NotesStackCodec::encode)) },
    restore = { saved ->
        val screens = saved.mapNotNull(NotesStackCodec::decode)
        mutableStateListOf<NotesScreen>().apply { addAll(if (screens.firstOrNull() == NotesScreen.Home) screens else listOf(NotesScreen.Home)) }
    },
)

@Composable
fun NotesRoot(ctx: FeatureContext) {
    val context = LocalContext.current
    val api = remember(ctx.container) { NotesApi(ctx.container.api) }
    val prefs = remember { NotesPrefs(context) }
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val stack = rememberSaveable(saver = NotesScreenSaver) { mutableStateListOf<NotesScreen>(NotesScreen.Home) }
    val ui = remember(api) { NotesUi(api, ctx, prefs, snackbar, scope, stack, context) }

    var handledArg by rememberSaveable { mutableStateOf<String?>(null) }
    LaunchedEffect(ctx.arg) {
        if (ctx.arg == handledArg) return@LaunchedEffect
        handledArg = ctx.arg
        when (val t = NotesTarget.parse(ctx.arg)) {
            null -> Unit
            is NotesTarget.PagePath -> {
                stack.removeRange(1, stack.size); stack.add(NotesScreen.Page(t.path))
                if (t.edit || RewriteDrafts.has(t.path)) stack.add(NotesScreen.PageEdit(t.path))
            }
            is NotesTarget.Daily -> openDaily(ui, t.day)
            is NotesTarget.GraphOf -> { stack.removeRange(1, stack.size); stack.add(NotesScreen.GraphView(t.focus)) }
            is NotesTarget.OpenItemsOf -> { stack.removeRange(1, stack.size); stack.add(NotesScreen.OpenItems(t.project)) }
            is NotesTarget.PageId -> attempt { api.page(id = t.id) }
                .onSuccess { p -> stack.removeRange(1, stack.size); stack.add(NotesScreen.Page(p.path)) }
                .onFailure { ui.toast("Could not open it: ${it.userText()}") }
        }
    }

    BackHandler(enabled = stack.size > 1) { ui.back() }

    Box(Modifier.fillMaxSize()) {
        when (val top = stack.last()) {
            NotesScreen.Home -> WikiTabs(ui)
            is NotesScreen.Page -> PageView(ui, top.path)
            is NotesScreen.PageEdit -> PageEditor(ui, top.path, top.propsOpen)
            is NotesScreen.History -> HistoryScreen(ui, top.id, top.path)
            NotesScreen.Lint -> LintScreen(ui)
            is NotesScreen.OpenItems -> OpenItemsScreen(ui, top.project)
            is NotesScreen.Formats -> FormatsScreen(ui, top.project)
            is NotesScreen.GraphView -> GraphScreen(ui, top.focus)
            is NotesScreen.CanvasFile -> CanvasScreen(ui, top.path)
        }
    }
}
