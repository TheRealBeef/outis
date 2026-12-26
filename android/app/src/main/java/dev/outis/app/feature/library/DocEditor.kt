package dev.outis.app.feature.library

import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import android.annotation.SuppressLint
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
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
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.viewinterop.AndroidView
import dev.outis.app.core.network.SessionSummary
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.showWithExtra
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.Toolbar
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.toHex
import dev.outis.app.feature.chat.RichText
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.MarkdownEditor
import dev.outis.app.feature.workspace.ui.PdfPages
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.mimeFor
import dev.outis.app.feature.workspace.ui.shareFile
import dev.outis.app.feature.workspace.ui.uploadSource
import dev.outis.app.openInBrowser
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.readRawBytes
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayInputStream
import java.io.File

/** Icons only the document screens use (aliases of OutisIcons). */
internal object DocIcons {
    val Undo: ImageVector get() = OutisIcons.Undo
    val Redo: ImageVector get() = OutisIcons.Redo2
    val Find: ImageVector get() = OutisIcons.Search
    val Copy: ImageVector get() = OutisIcons.Copy
    val Outline: ImageVector get() = OutisIcons.ListTree
    val Stats: ImageVector get() = OutisIcons.ChartNoAxesColumn
    val Eye: ImageVector get() = OutisIcons.Eye
    val Sign: ImageVector get() = OutisIcons.Signature
    val Print: ImageVector get() = OutisIcons.Printer
    val Template: ImageVector get() = OutisIcons.LayoutTemplate
    val Select: ImageVector get() = OutisIcons.ListChecks
    val Review: ImageVector get() = OutisIcons.Diff
}

/** How a document edits on the phone. */
internal enum class EditKind { Text, Rich }

/** Native editing kind of [d], or null (read-only, PDF / DOCX wrappers, email drafts, trashed). */
internal fun editKind(d: Doc): EditKind? = when {
    d.readOnly || !d.isActive -> null
    DocKinds.pdfUploadId(d.content) != null || d.content.contains("<!-- docx_source") -> null
    d.language?.lowercase() == "email" -> null
    d.language?.lowercase() in setOf("richtext", "rich-text") -> EditKind.Rich
    else -> EditKind.Text
}

/** The save chip's states (documents/index.js:181 `_DOC_SAVE_STATE`). */
internal enum class SaveState(val label: String) { Saved("Saved"), Dirty("Unsaved"), Saving("Saving"), Error("Save failed"), Conflict("Changed elsewhere") }

/** Undo / redo snapshots of the text editor; typing within [coalesceMs] is one step. Pure (time is passed in). */
class EditHistory(private val max: Int = 200, private val coalesceMs: Long = 800) {
    private val undo = ArrayDeque<TextFieldValue>()
    private val redo = ArrayDeque<TextFieldValue>()
    private var lastAt = 0L

    /** Called with the value before a text change. */
    fun record(before: TextFieldValue, now: Long) {
        if (undo.isEmpty() || now - lastAt > coalesceMs) {
            undo.addLast(before)
            if (undo.size > max) undo.removeFirst()
        }
        lastAt = now
        redo.clear()
    }

    fun undo(current: TextFieldValue): TextFieldValue? = undo.removeLastOrNull()?.also { redo.addLast(current); lastAt = 0 }
    fun redo(current: TextFieldValue): TextFieldValue? = redo.removeLastOrNull()?.also { undo.addLast(current); lastAt = 0 }
    val canUndo get() = undo.isNotEmpty()
    val canRedo get() = redo.isNotEmpty()
    fun clear() { undo.clear(); redo.clear() }
}

/** Autosave delay after the last keystroke (documents/index.js:5254 `_autoSaveDebounce` 800 ms). */
private const val AUTOSAVE_MS = 800L

@Composable
internal fun DocScreen(ctx: FeatureContext, api: LibraryApi, id: String, onBack: () -> Unit, push: (LScreenRef) -> Unit, page: Int? = null) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val loadImage: suspend (String) -> Pair<ByteArray, String> = remember {
        { path -> ctx.container.api.get(path).let { it.readRawBytes() to (it.headers["Content-Type"] ?: "image/jpeg") } }
    }
    var state by remember { mutableStateOf<Load<Doc>>(Load.Loading) }
    var attempt by remember { mutableIntStateOf(0) }
    var editing by remember { mutableStateOf(false) }
    var value by remember { mutableStateOf(TextFieldValue("")) }
    var rich by remember { mutableStateOf("") }
    var base by remember { mutableStateOf<Doc?>(null) }
    var save by remember { mutableStateOf(SaveState.Saved) }
    var saveTick by remember { mutableIntStateOf(0) }
    var conflict by remember { mutableStateOf<Doc?>(null) }
    var pdf by remember { mutableStateOf<Load<File>?>(null) }
    var preview by remember { mutableStateOf(false) }
    var finding by remember { mutableStateOf(false) }
    var sheet by remember { mutableStateOf<DocSheet?>(null) }
    var leaving by remember { mutableStateOf(false) }
    var sessionName by remember { mutableStateOf<String?>(null) }
    var wikiPage by remember { mutableStateOf<WikiPageRef?>(null) }
    LaunchedEffect(id) { wikiPage = dev.outis.app.core.ui.attempt { api.wikiPage(id) }.getOrNull() }
    var linkedFrom by remember { mutableStateOf<WikiLinks?>(null) }
    LaunchedEffect(id) { linkedFrom = dev.outis.app.core.ui.attempt { api.wikiLinks(id) }.getOrNull() }
    val history = remember { EditHistory() }
    val richHandle = remember { RichEditorHandle() }
    val listState = rememberLazyListState()

    fun say(m: String) { scope.launch { snack.showSnackbar(m) } }

    LaunchedEffect(id, attempt) {
        val r = loadOf { api.get(id) }
        if (r is Load.Ok) {
            base = r.value
            value = TextFieldValue(r.value.content)
            rich = r.value.content
            save = SaveState.Saved
            history.clear()
            DocKinds.pdfUploadId(r.value.content)?.let { up ->
                pdf = Load.Loading
                pdf = loadOf { downloadToCache(context, ctx.container.api, "/api/upload/$up", emptyMap(), "doc-$id.pdf") }
            }
            sessionName = r.value.sessionId?.let { sid -> dev.outis.app.core.ui.attempt { ctx.container.api.sessions().firstOrNull { it.id == sid }?.name }.getOrNull() }
            dev.outis.app.core.ui.attempt { api.markSeen(listOf(id)) }
        }
        state = r
    }
    val d = (state as? Load.Ok)?.value
    val kind = d?.let(::editKind)
    val live: String = if (kind == EditKind.Rich) rich else value.text
    val dirty = base != null && live != base?.content
    val liveNow by rememberUpdatedState(live)

    suspend fun saveNow(revision: String?): Boolean {
        val b = base ?: return false
        val text = live
        if (text == b.content && revision == b.revision) { save = SaveState.Saved; return true }
        save = SaveState.Saving
        return try {
            val saved = api.save(b.id, text, revision)
            base = saved
            conflict = null
            save = if (saved.content == liveNow) SaveState.Saved else SaveState.Dirty
            if (save == SaveState.Dirty) saveTick++
            true
        } catch (e: CancellationException) {
            throw e
        } catch (e: EditConflict) {
            conflict = e.current ?: b; save = SaveState.Conflict; false
        } catch (e: Exception) {
            save = SaveState.Error; snack.showSnackbar("Save failed: ${e.userText()}"); false
        }
    }

    // Autosave: 800 ms after the last change; the save itself runs outside this effect so typing never cancels it.
    LaunchedEffect(live, saveTick, editing) {
        if (!editing || !dirty || save == SaveState.Conflict || save == SaveState.Saving) return@LaunchedEffect
        save = SaveState.Dirty
        delay(AUTOSAVE_MS)
        scope.launch { saveNow(base?.revision) }
    }

    /** Open another screen: the document leaves composition, so save pending edits first. */
    fun go(ref: LScreenRef) { scope.launch { if (dirty) saveNow(base?.revision); push(ref) } }

    fun leave() {
        if (!dirty) { onBack(); return }
        scope.launch { if (saveNow(base?.revision)) onBack() else leaving = true }
    }
    BackHandler(enabled = true) { if (editing && !dirty) editing = false else leave() }

    fun onText(v: TextFieldValue) {
        if (v.text != value.text) history.record(value, System.currentTimeMillis())
        value = v
    }
    fun insertAtCursor(text: String) {
        if (kind == EditKind.Rich) { richHandle.insertHtml(DocExport.markdownToHtml(text)); return }
        val at = value.selection.end.coerceIn(0, value.text.length)
        onText(TextFieldValue(value.text.substring(0, at) + text + value.text.substring(at), TextRange(at + text.length)))
        editing = true
    }

    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            try {
                val src = uploadSource(context, uri)
                val body = withContext(Dispatchers.IO) { context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: error("Cannot read ${src.name}") }
                if (body.size > 5_000_000) error("Too big to insert")
                val text = body.toString(Charsets.UTF_8)
                if (text.contains('\u0000')) error("That file type can't be inserted; import it into the Library instead")
                insertAtCursor(text)
            } catch (e: CancellationException) { throw e } catch (e: Exception) { say(e.userText()) }
        }
    }

    val docUri = remember(context) {
        object : UriHandler {
            override fun openUri(uri: String) {
                val title = DocText.docLinkTitle(uri)
                if (title == null) { openInBrowser(context, uri); return }
                scope.launch {
                    val target = dev.outis.app.core.ui.attempt { api.resolve(listOf(title))[title] }.getOrNull()
                    if (target != null) go(LScreenRef.Doc(target)) else snack.showSnackbar("No document called \"$title\"")
                }
            }
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            Column {
                OutisTopBar(
                    d?.title ?: "Document",
                    onBack = { if (editing && !dirty) editing = false else leave() },
                    subtitle = d?.let { DocText.originLine(it.area, it.researchKind, sessionName, it.sessionId != null) },
                    accentTitle = false,
                    divider = !editing,
                ) {
                    if (d != null && editing) {
                        Badge(save.label, tone = when (save) {
                            SaveState.Saved -> BadgeTone.Success; SaveState.Error, SaveState.Conflict -> BadgeTone.Error; else -> BadgeTone.Neutral
                        })
                        OutisIconButton(OutisIcons.Check, contentDescription = "Done", onClick = {
                            scope.launch { if (!dirty || saveNow(base?.revision)) { editing = false; finding = false; state = Load.Ok(base ?: d) } }
                        })
                    } else if (d != null) {
                        if (kind != null) OutisIconButton(FileIcons.Edit, contentDescription = "Edit", onClick = { editing = true; preview = false })
                        OutisIconButton(FileIcons.Comment, contentDescription = "Comments", onClick = { go(LScreenRef.Comments(d.id, null)) })
                    }
                    if (d != null) OutisIconButton(FileIcons.MoreVert, contentDescription = "More actions", onClick = { sheet = DocSheet.More })
                }
                wikiPage?.takeIf { d != null && !editing }?.let { wp ->
                    androidx.compose.foundation.layout.Row(Modifier.padding(horizontal = Space.gutter)) {
                        dev.outis.app.core.ui.components.LinkButton("In wiki: ${wp.path}", onClick = { ctx.openFeature("notes", wp.path) })
                    }
                }
                linkedFrom?.takeIf { d != null && !editing && !it.empty }?.let { wl ->
                    androidx.compose.foundation.layout.Row(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        wl.card?.let { c -> dev.outis.app.core.ui.components.LinkButton("Reference card", onClick = { ctx.openFeature("notes", c.path) }) }
                        val n = wl.others.size
                        if (n > 0) dev.outis.app.core.ui.components.LinkButton("Linked from $n page${if (n != 1) "s" else ""}", onClick = { sheet = DocSheet.LinkedFrom })
                    }
                }
                if (d != null && editing) {
                    Toolbar(scroll = true) {
                        if (kind == EditKind.Text) {
                            OutisIconButton(DocIcons.Undo, contentDescription = "Undo", enabled = history.canUndo || value.text != base?.content, onClick = { history.undo(value)?.let { value = it } })
                            OutisIconButton(DocIcons.Redo, contentDescription = "Redo", enabled = history.canRedo, onClick = { history.redo(value)?.let { value = it } })
                        } else {
                            OutisIconButton(DocIcons.Undo, contentDescription = "Undo", onClick = { richHandle.undo() })
                            OutisIconButton(DocIcons.Redo, contentDescription = "Redo", onClick = { richHandle.redo() })
                        }
                        OutisIconButton(DocIcons.Find, contentDescription = "Find and replace", selected = finding, onClick = { finding = !finding; if (!finding) richHandle.clearFind() })
                        OutisIconButton(FileIcons.Comment, contentDescription = "Comment on selection", onClick = {
                            val sel = selectedText(kind, value, richHandle)
                            if (sel.isBlank()) say("Select some text first") else go(LScreenRef.Comments(d.id, CommentAnchor(sel, offsetOf(live, sel, value))))
                        })
                        if (kind == EditKind.Text && previewable(d.language)) {
                            Pill(if (preview) "Edit" else "Preview", onClick = { preview = !preview }, icon = DocIcons.Eye, selected = preview)
                        }
                    }
                }
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad).imePadding()) {
            when (val s = state) {
                Load.Loading -> LoadingState(Modifier.fillMaxSize())
                is Load.Err -> ErrorState(s.message, onRetry = { attempt++ })
                is Load.Ok -> {
                    val doc = s.value
                    when {
                        editing && kind == EditKind.Rich -> Column(Modifier.fillMaxSize()) {
                            if (finding) RichFindBar(richHandle) { finding = false }
                            RichEditor(rich, { rich = it }, richHandle, onLink = { sheet = DocSheet.Link }, modifier = Modifier.weight(1f),
                                loadImage = loadImage, research = !doc.researchKind.isNullOrBlank(), onImage = { sheet = DocSheet.Image(it) })
                        }
                        editing && preview -> PreviewPane(doc.copy(content = value.text), docUri)
                        editing -> Column(Modifier.fillMaxSize()) {
                            if (finding) TextFindBar(value, ::onText) { finding = false }
                            MarkdownEditor(value, ::onText, Modifier.weight(1f), markdown = DocKinds.isMarkdown(doc.language) && doc.language?.lowercase() != "text")
                        }
                        pdf != null -> when (val p = pdf) {
                            is Load.Ok -> PdfPages(p.value, startPage = page)
                            is Load.Err -> ErrorState(p.message, onRetry = { attempt++ })
                            else -> LoadingState(Modifier.fillMaxSize())
                        }
                        doc.language?.lowercase() == "email" && doc.isActive -> Column(Modifier.fillMaxSize()) {
                            Banner("An email draft.", actionLabel = "Open in Email", onAction = { ctx.openFeature("email", "doc:${doc.id}") },
                                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                            CompositionLocalProvider(LocalUriHandler provides docUri) { Viewer(doc, listState, loadImage) }
                        }
                        else -> CompositionLocalProvider(LocalUriHandler provides docUri) { Viewer(doc, listState, loadImage) }
                    }
                }
            }
        }
    }

    // ── sheets ──────────────────────────────────────────────────────
    if (d != null) when (val sh = sheet) {
        DocSheet.LinkedFrom -> ActionSheet("Linked from", buildList {
            linkedFrom?.card?.let { c -> add(SheetAction("Reference card: ${c.label}", FileIcons.Text) { sheet = null; ctx.openFeature("notes", c.path) }) }
            linkedFrom?.others.orEmpty().forEach { p -> add(SheetAction(p.label, FileIcons.Text) { sheet = null; ctx.openFeature("notes", p.path) }) }
        }, onDismiss = { sheet = null })
        DocSheet.More -> ActionSheet(d.title, buildList {
            add(SheetAction("Outline", DocIcons.Outline) { sheet = DocSheet.Outline })
            add(SheetAction("Word count", DocIcons.Stats) { sheet = DocSheet.Stats })
            add(SheetAction("Copy content", DocIcons.Copy) {
                copyText(context, if (kind == EditKind.Rich || DocKinds.isHtml(d.language)) DocText.stripTags(live) else DocExport.withoutMarker(live)); say("Copied")
            })
            if (kind != null && !editing) add(SheetAction("Find and replace", DocIcons.Find) { editing = true; finding = true })
            if (d.versionCount > 1 && kind != null) add(SheetAction("Review changes", DocIcons.Review) { go(LScreenRef.Review(d.id, null)) })
            add(SheetAction("Versions (${d.versionCount})", FileIcons.History) { go(LScreenRef.Versions(d.id)) })
            add(SheetAction("Comments", FileIcons.Comment) { go(LScreenRef.Comments(d.id, null)) })
            add(SheetAction("Share read-only…", FileIcons.Link) { go(LScreenRef.Links(d.id)) })
            if (kind != null) add(SheetAction("Writing tools", FileIcons.Sparkle) { sheet = DocSheet.Writing })
            add(SheetAction("Work on it in chat", OutisIcons.Chat) { sheet = DocSheet.Chat(null) })
            if (d.sessionId != null) {
                add(SheetAction("Open in its chat", OutisIcons.Chat) { ctx.openChat(d.sessionId) })
                add(SheetAction("Unlink from chat", FileIcons.Link) {
                    scope.launch {
                        dev.outis.app.core.ui.attempt { api.setSession(d.id, "") }
                            .onSuccess { base = it; state = Load.Ok(it); sessionName = null; snack.showSnackbar("Unlinked from the chat (kept in the Library)") }
                            .onFailure { say(it.userText()) }
                    }
                })
            }
            add(SheetAction(if (wikiPage != null) "Update wiki page" else "Send to wiki", FileIcons.Share) {
                scope.launch { if (!dirty || saveNow(base?.revision)) { sendToWiki(api, snack, d.id) { ctx.openFeature("notes", it.path) }; wikiPage = dev.outis.app.core.ui.attempt { api.wikiPage(d.id) }.getOrNull() } }
            })
            if (kind != null) {
                add(SheetAction("Import from library", FileIcons.Text) { sheet = DocSheet.ImportLibrary })
                add(SheetAction("Import from device", FileIcons.Upload) { importer.launch(arrayOf("text/*", "application/json", "application/xml")) })
            }
            add(SheetAction("New from template", DocIcons.Template) { sheet = DocSheet.Templates })
            if (kind != null) add(SheetAction("Save as template", DocIcons.Template) { sheet = DocSheet.SaveTemplate })
            add(SheetAction("Export…", FileIcons.Download) { sheet = DocSheet.Export })
            if (DocKinds.pdfUploadId(d.content) != null) add(SheetAction("Sign / annotate / fill", DocIcons.Sign) { go(LScreenRef.Pdf(d.id)) })
            if (d.content.contains("<!-- docx_source")) add(SheetAction("Convert to Rich Text", FileIcons.Edit) {
                scope.launch {
                    try {
                        val html = renderDocx(ctx, d.id)
                        val saved = api.save(d.id, html, d.revision, summary = "Converted to Rich Text")
                        api.setLanguage(d.id, "richtext")
                        attempt++
                        snack.showSnackbar("Converted DOCX to Rich Text")
                        saved.revision
                    } catch (e: CancellationException) { throw e } catch (e: Exception) { say("DOCX conversion failed: ${e.userText()}") }
                }
            })
            if (d.language?.lowercase() == "markdown") add(SheetAction("Preview Visual Report", DocIcons.Eye) { go(LScreenRef.Visual(d.id, d.title)) })
        }, onDismiss = { if (sheet == DocSheet.More) sheet = null })
        DocSheet.Outline -> OutlineSheet(live, kind == EditKind.Rich || DocKinds.isHtml(d.language), onDismiss = { sheet = null }) { h, i ->
            sheet = null
            when {
                editing && kind == EditKind.Rich -> richHandle.scrollToHeading(i)
                editing -> value = value.copy(selection = TextRange(h.start))
                else -> scope.launch { listState.animateScrollToItem(sectionIndex(live, h)) }
            }
        }
        DocSheet.Stats -> OutisSheet(onDismiss = { sheet = null }, title = "Word count", closeButton = true, fullHeight = false) {
            val st = DocText.stats(if (kind == EditKind.Rich || DocKinds.isHtml(d.language)) DocText.stripTags(live) else DocExport.withoutMarker(live))
            CardGroup(title = null) {
                ListRow("Words", meta = "%,d".format(st.words), divider = true)
                ListRow("Characters", meta = "%,d".format(st.characters), divider = true)
                ListRow("Characters without spaces", meta = "%,d".format(st.charactersNoSpaces), divider = true)
                ListRow("Lines", meta = "%,d".format(st.lines), divider = true)
                ListRow("Reading time", meta = if (st.readingMinutes > 0) "${st.readingMinutes} min" else "-")
            }
        }
        DocSheet.Writing -> ActionSheet("Writing tools", DocText.Writing.entries.map { w ->
            SheetAction(w.label, FileIcons.Sparkle) { sheet = DocSheet.Chat(w) }
        }, onDismiss = { if (sheet == DocSheet.Writing) sheet = null })
        is DocSheet.Chat -> ChatPickerSheet(ctx, title = sh.writing?.label ?: "Work on it in chat", onDismiss = { sheet = null }) { sid ->
            sheet = null
            scope.launch {
                try {
                    if (dirty) saveNow(base?.revision)
                    val target = sid ?: newChat(ctx)
                    api.setSession(d.id, target)
                    val w = sh.writing
                    if (w != null) {
                        val style = if (w == DocText.Writing.Style) writingStyle(ctx) else null
                        if (w == DocText.Writing.Style && style.isNullOrBlank()) {
                            if (snack.showSnackbar("You haven't set up a writing style yet.", actionLabel = "Set up in Settings", duration = SnackbarDuration.Long) == SnackbarResult.ActionPerformed) {
                                ctx.openFeature("settings", "library")
                            }
                            return@launch
                        }
                        ctx.openChat(target)
                        ComposerPrefill.requests.emit(target to DocText.writingPrompt(w, selectedText(kind, value, richHandle).ifBlank { null }, style))
                    } else {
                        ctx.openChat(target)
                    }
                } catch (e: CancellationException) { throw e } catch (e: Exception) { say("Could not move the document to the chat: ${e.userText()}") }
            }
        }
        DocSheet.ImportLibrary -> DocPickerSheet(api, "Import from library", exclude = d.id, onDismiss = { sheet = null }) { pick ->
            sheet = null
            scope.launch { dev.outis.app.core.ui.attempt { api.get(pick.id) }.onSuccess { insertAtCursor(DocExport.withoutMarker(it.content)) }.onFailure { say(it.userText()) } }
        }
        DocSheet.Templates -> TemplatesSheet(api, onDismiss = { sheet = null }) { doc -> sheet = null; go(LScreenRef.Doc(doc.id)) }
        DocSheet.SaveTemplate -> NameDialog("Save as template", d.title, onDismiss = { sheet = null }) { name ->
            sheet = null
            scope.launch {
                if (dirty) saveNow(base?.revision)
                dev.outis.app.core.ui.attempt { api.saveTemplate(d.id, name) }.onSuccess { snack.showSnackbar("Saved as template") }.onFailure { say(it.userText()) }
            }
        }
        DocSheet.Export -> ExportSheet(ctx, d.copy(content = live), snack, onDismiss = { sheet = null }, onSaveFirst = { if (dirty) saveNow(base?.revision) else true },
            onVisual = { go(LScreenRef.Visual(d.id, d.title)) })
        DocSheet.Link -> LinkDialog(onDismiss = { sheet = null }) { url -> sheet = null; richHandle.exec("createLink", url) }
        is DocSheet.Image -> RichImageSheet(sh.tap, richHandle, onSwap = { sh.tap.research?.let { sheet = DocSheet.Swap(it) } }, onDismiss = { sheet = null })
        is DocSheet.Swap -> RichImageSwapSheet(ctx.container.api, sh.ref, richHandle, onDismiss = { sheet = null })
        null -> {}
    }
    conflict?.let { cur ->
        OutisDialog(
            onDismiss = {},
            title = "Changed elsewhere",
            text = { Text("This document was saved somewhere else while you edited. Keep your version (the other one stays in Versions), or load theirs and lose your edits.") },
            confirmButton = { PrimaryButton("Keep mine", onClick = { scope.launch { saveNow(cur.revision) } }, small = true) },
            dismissButton = { GhostButton("Load theirs", onClick = { conflict = null; editing = false; attempt++ }, small = true) },
        )
    }
    if (leaving) {
        OutisDialog(
            onDismiss = { leaving = false },
            title = "Not saved",
            text = { Text("Your last changes could not be saved. Leave and lose them?") },
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Discard", onClick = { leaving = false; onBack() }, small = true) },
            dismissButton = { GhostButton("Stay", onClick = { leaving = false }, small = true) },
        )
    }
}

/** Screens the document opens (mapped to the Library's back stack). */
internal sealed interface LScreenRef {
    data class Doc(val id: String) : LScreenRef
    data class Versions(val id: String) : LScreenRef
    data class Review(val id: String, val versionNumber: Int?) : LScreenRef
    data class Comments(val id: String, val anchor: CommentAnchor?) : LScreenRef
    data class Links(val id: String) : LScreenRef
    data class Pdf(val id: String) : LScreenRef
    data class Visual(val id: String, val title: String) : LScreenRef
}

/** Selected text a new comment quotes, with its offset in the document text (documents/comments.js:90). */
data class CommentAnchor(val quote: String, val offset: Int?)

private sealed interface DocSheet {
    data object More : DocSheet
    data object Outline : DocSheet
    data object Stats : DocSheet
    data object Writing : DocSheet
    data class Chat(val writing: DocText.Writing?) : DocSheet
    data object ImportLibrary : DocSheet
    data object Templates : DocSheet
    data object SaveTemplate : DocSheet
    data object Export : DocSheet
    data object Link : DocSheet
    data object LinkedFrom : DocSheet
    data class Image(val tap: RichImageTap) : DocSheet
    data class Swap(val ref: ResearchImageRef) : DocSheet
}

private fun previewable(language: String?) = DocKinds.isMarkdown(language) || language?.lowercase() in setOf("html", "svg", "csv")

private fun selectedText(kind: EditKind?, v: TextFieldValue, rich: RichEditorHandle): String = when (kind) {
    EditKind.Rich -> rich.selection
    else -> v.text.substring(minOf(v.selection.start, v.selection.end).coerceIn(0, v.text.length), maxOf(v.selection.start, v.selection.end).coerceIn(0, v.text.length))
}

private fun offsetOf(text: String, quote: String, v: TextFieldValue): Int? =
    minOf(v.selection.start, v.selection.end).takeIf { text.regionMatches(it, quote, 0, quote.length) } ?: text.indexOf(quote).takeIf { it >= 0 }

private fun copyText(context: Context, text: String) {
    (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Document", text))
}

/** Index of the viewer section that starts at heading [h] (sections split at headings, see [sections]). */
private fun sectionIndex(text: String, h: DocText.Heading): Int = sections(text).indexOfFirst { it.first == h.start }.coerceAtLeast(0)

/** Markdown split at its headings: (start offset, chunk). The viewer renders one lazy item per chunk. */
internal fun sections(text: String): List<Pair<Int, String>> {
    val hs = DocText.outline(text).map { it.start }.filter { it > 0 }
    val cuts = listOf(0) + hs
    return cuts.mapIndexed { i, a -> a to text.substring(a, if (i + 1 < cuts.size) cuts[i + 1] else text.length) }.filter { it.second.isNotBlank() }
}

/** `GET /api/document/{id}/render-docx` -> html (src/documents/routes/documents.py:720). */
private suspend fun renderDocx(ctx: FeatureContext, id: String): String {
    val o = ctx.container.api.get("/api/document/$id/render-docx").jsonElement() as? kotlinx.serialization.json.JsonObject
    return (o?.get("html") as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it.isNotBlank() } ?: error("The DOCX contained no readable content")
}

/** The general writing style (Settings > Library & Wiki `document_writing_style`, read from `/api/auth/settings`; documents/index.js:11465). */
private suspend fun writingStyle(ctx: FeatureContext): String? = dev.outis.app.core.ui.attempt {
    val o = ctx.container.api.get("/api/auth/settings").jsonElement() as? kotlinx.serialization.json.JsonObject
    (o?.get("document_writing_style") as? kotlinx.serialization.json.JsonPrimitive)?.content?.trim()
}.getOrNull()

/** A new chat with the default model (chat/sessions.js materializePendingSession; as Projects' New chat). */
internal suspend fun newChat(ctx: FeatureContext): String = ctx.container.api.createSession("New chat", ctx.container.api.defaultChat()).id

/**
 * Send to wiki with the web's toast (documents/docToWiki.js:45-80): "Sent to wiki" / "Wiki page updated", Undo (vault undo of
 * the job) and the extra "Open" (the page in the Wiki tab). Returns the page (null after an Undo that removed it, or on failure).
 */
internal suspend fun sendToWiki(api: LibraryApi, snack: SnackbarHostState, id: String, onOpen: ((WikiPageRef) -> Unit)? = null): WikiPageRef? {
    try {
        val out = api.toWiki(id)
        val page = out.page
        val path = page?.path.orEmpty()
        val notes = if (out.notes.isNotEmpty()) " (${out.notes.joinToString(" ")})" else ""
        val job = out.job
        val msg = "${if (out.updated) "Wiki page updated" else "Sent to wiki"}: $path$notes"
        val undoLabel = if (job != null) "Undo" else null
        val r = if (page != null && onOpen != null) snack.showWithExtra(msg, undoLabel, "Open", { onOpen(page) })
            else snack.showSnackbar(msg, actionLabel = undoLabel, duration = SnackbarDuration.Long)
        if (r == SnackbarResult.ActionPerformed && job != null) {
            val clean = api.undoWikiJob(job)
            snack.showSnackbar(if (!clean) "The page was changed since; left as it is" else if (out.updated) "Wiki page put back as it was" else "Wiki page removed")
            if (clean && !out.updated) return null
        }
        return page
    } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.showSnackbar("Could not send to the wiki: ${e.userText()}"); return null }
}

// ── viewer ──────────────────────────────────────────────────────

@Composable
private fun Viewer(doc: Doc, listState: androidx.compose.foundation.lazy.LazyListState,
                   loadImage: (suspend (String) -> Pair<ByteArray, String>)? = null) {
    when {
        DocKinds.isHtml(doc.language) || doc.language?.lowercase() == "svg" -> Column(Modifier.fillMaxSize()) {
            DocBadges(doc, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
            val sc = MaterialTheme.colorScheme
            val researchCss = if (!doc.researchKind.isNullOrBlank()) researchDocCss(sc) else ""
            if (doc.readOnly && loadImage != null && RichImages.hasMermaid(doc.content)) {
                SandboxedHtml(RichImages.withMermaid(doc.content, sc.background.toHex(), sc.onBackground.toHex(), sc.primary.toHex(), sc.background.luminance() < 0.5f, researchCss),
                    js = true, loadImage = loadImage, resolve = RichImages::mermaidPath)
            } else SandboxedHtml(doc.content, loadImage = loadImage, extraCss = researchCss)
        }
        doc.language?.lowercase() == "csv" -> CsvTable(doc.content)
        DocKinds.isMarkdown(doc.language) -> {
            val secs = remember(doc.content) { sections(DocText.linkDocRefs(doc.content.ifBlank { "_Empty document._" })) }
            LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                item(key = "badges") { DocBadges(doc) }
                itemsIndexed(secs, key = { _, s -> s.first }) { _, s -> RichText(s.second) }
            }
        }
        else -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            DocBadges(doc)
            OutisCard(Modifier.fillMaxWidth()) {
                Box(Modifier.horizontalScroll(rememberScrollState())) {
                    SelectionContainer { Text(doc.content, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall) }
                }
            }
        }
    }
}

/** Edit-mode Preview (HTML / SVG / CSV / Markdown), as the web's Edit / Preview toggle. */
@Composable
private fun PreviewPane(doc: Doc, uri: UriHandler) {
    CompositionLocalProvider(LocalUriHandler provides uri) { Viewer(doc, rememberLazyListState()) }
}

@Composable
private fun CsvTable(text: String) {
    val rows = remember(text) { DocText.parseCsv(text) }
    if (rows.isEmpty()) { EmptyState("Empty CSV.", icon = FileIcons.Text); return }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).horizontalScroll(rememberScrollState()).padding(Space.gutter)) {
        OutisCard {
            rows.forEachIndexed { i, r ->
                Row(horizontalArrangement = Arrangement.spacedBy(Space.md)) {
                    r.forEach { c -> Text(c, style = if (i == 0) MaterialTheme.typography.labelLarge else MaterialTheme.typography.bodySmall, modifier = Modifier.padding(vertical = Space.xxs)) }
                }
            }
        }
    }
}

@Composable
internal fun DocBadges(doc: Doc, modifier: Modifier = Modifier) {
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        if (!doc.isActive) Banner("This document is in the Trash.", tone = BannerTone.Warn)
        if (doc.readOnly || doc.tags.isNotEmpty()) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (doc.readOnly) Badge("Read-only", tone = BadgeTone.Neutral)
                doc.tags.forEach { Badge("#$it", tone = BadgeTone.Neutral) }
            }
        }
    }
}

/** HTML documents in a WebView with JavaScript and network loads off (like the web's sandboxed srcdoc). With
 * [loadImage]  the page loads under [RichImages.DOC_BASE] and every subresource is answered in
 * `shouldInterceptRequest`: stored research images through [loadImage], anything else empty. */
@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun SandboxedHtml(html: String, js: Boolean = false, loadImage: (suspend (String) -> Pair<ByteArray, String>)? = null,
                           resolve: (String) -> String? = RichImages::serverPath, extraCss: String = "") {
    val context = LocalContext.current
    val scheme = MaterialTheme.colorScheme
    val bg = scheme.background
    val css = if (js) "" else "<style>body{background:${bg.toHex()};color:${scheme.onBackground.toHex()};font-family:sans-serif;padding:12px;" +
        "word-wrap:break-word}a{color:${scheme.primary.toHex()}}img{max-width:100%}$extraCss</style>"
    AndroidView(
        modifier = Modifier.fillMaxSize().background(bg),
        factory = { c ->
            WebView(c).apply {
                settings.javaScriptEnabled = js
                settings.blockNetworkLoads = loadImage == null
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                        val u = request.url.toString()
                        if (!u.startsWith(RichImages.DOC_BASE)) openInBrowser(context, u)
                        return true
                    }

                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                        val load = loadImage ?: return null
                        val path = resolve(request.url.toString()) ?: return RichImages.empty()
                        return dev.outis.app.core.ui.attemptBlocking { runBlocking { withTimeout(20_000) { load(path) } } }
                            .map { (bytes, type) -> WebResourceResponse(type.substringBefore(';').trim(), null, ByteArrayInputStream(bytes)) }
                            .getOrElse { RichImages.empty() }
                    }
                }
            }
        },
        update = { wv -> wv.loadDataWithBaseURL(if (loadImage != null) RichImages.DOC_BASE else null, css + html, "text/html", "utf-8", null) },
    )
}

// ── find / replace ──────────────────────────────────────────────

@Composable
private fun TextFindBar(value: TextFieldValue, onChange: (TextFieldValue) -> Unit, onClose: () -> Unit) {
    var query by remember { mutableStateOf(value.text.substring(minOf(value.selection.start, value.selection.end), maxOf(value.selection.start, value.selection.end)).take(80)) }
    var repl by remember { mutableStateOf("") }
    var matchCase by remember { mutableStateOf(false) }
    val hits = remember(value.text, query, matchCase) { DocText.find(value.text, query, matchCase) }
    val cur = hits.indexOfFirst { it == minOf(value.selection.start, value.selection.end) && maxOf(value.selection.start, value.selection.end) - it == query.length }
    fun go(i: Int) { if (hits.isNotEmpty()) { val at = hits[(i + hits.size) % hits.size]; onChange(value.copy(selection = TextRange(at, at + query.length))) } }
    FindBarLayout(
        query, { query = it }, repl, { repl = it }, matchCase, { matchCase = it },
        count = if (query.isEmpty()) null else if (cur >= 0) "${cur + 1} of ${hits.size}" else "${hits.size} found",
        onPrev = { go(if (cur >= 0) cur - 1 else hits.lastIndex) },
        onNext = { go(if (cur >= 0) cur + 1 else hits.indexOfFirst { it >= value.selection.end }.let { if (it < 0) 0 else it }) },
        onReplace = {
            val at = if (cur >= 0) hits[cur] else return@FindBarLayout go(0)
            DocText.replaceAt(value.text, at, query, repl, matchCase)?.let { onChange(TextFieldValue(it, TextRange(at + repl.length))) }
        },
        onReplaceAll = { val (t, n) = DocText.replaceAll(value.text, query, repl, matchCase); if (n > 0) onChange(TextFieldValue(t, TextRange(0))) },
        onClose = onClose,
    )
}

@Composable
private fun RichFindBar(h: RichEditorHandle, onClose: () -> Unit) {
    var query by remember { mutableStateOf("") }
    var repl by remember { mutableStateOf("") }
    var matchCase by remember { mutableStateOf(false) }
    var replaced by remember { mutableStateOf<Int?>(null) }
    LaunchedEffect(query) { h.find(query) }
    FindBarLayout(
        query, { query = it; replaced = null }, repl, { repl = it }, matchCase, { matchCase = it },
        count = replaced?.let { "Replaced $it" },
        onPrev = { h.findNext(false) }, onNext = { h.findNext(true) },
        onReplace = null,
        onReplaceAll = { h.replaceAll(query, repl, matchCase) { replaced = it } },
        onClose = { h.clearFind(); onClose() },
    )
}

@Composable
private fun FindBarLayout(
    query: String, onQuery: (String) -> Unit, repl: String, onRepl: (String) -> Unit, matchCase: Boolean, onCase: (Boolean) -> Unit,
    count: String?, onPrev: () -> Unit, onNext: () -> Unit, onReplace: (() -> Unit)?, onReplaceAll: () -> Unit, onClose: () -> Unit,
) {
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            OutisTextField(query, onQuery, Modifier.weight(1f), placeholder = "Find", leadingIcon = DocIcons.Find)
            OutisIconButton(OutisIcons.ChevronDown, contentDescription = "Next match", onClick = onNext)
            OutisIconButton(OutisIcons.Back, contentDescription = "Previous match", onClick = onPrev)
            OutisIconButton(OutisIcons.Cross, contentDescription = "Close find", onClick = onClose)
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            OutisTextField(repl, onRepl, Modifier.weight(1f), placeholder = "Replace with")
            if (onReplace != null) GhostButton("Replace", onClick = onReplace, small = true, enabled = query.isNotEmpty())
            GhostButton("Replace all", onClick = onReplaceAll, small = true, enabled = query.isNotEmpty())
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Pill("Match case", selected = matchCase, onClick = { onCase(!matchCase) })
            count?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(start = Space.sm)) }
        }
    }
}

// ── sheets ──────────────────────────────────────────────────────

@Composable
private fun OutlineSheet(text: String, html: Boolean, onDismiss: () -> Unit, onPick: (DocText.Heading, Int) -> Unit) {
    val hs = remember(text, html) { if (html) DocText.htmlOutline(text) else DocText.outline(text) }
    OutisSheet(onDismiss = onDismiss, title = "Outline", closeButton = true) {
        if (hs.isEmpty()) EmptyState("No headings in this document.", icon = DocIcons.Outline)
        else CardGroup(title = null) {
            hs.forEachIndexed { i, h ->
                ListRow("    ".repeat((h.level - 1).coerceAtMost(4)) + h.text, divider = i < hs.lastIndex, onClick = { onPick(h, i) })
            }
        }
    }
}

/** Recent chats plus "New chat" (the phone's Current chat / New chat choice, documents/library.js:1392). */
@Composable
internal fun ChatPickerSheet(ctx: FeatureContext, title: String, onDismiss: () -> Unit, onPick: (String?) -> Unit) {
    var chats by remember { mutableStateOf<Load<List<SessionSummary>>>(Load.Loading) }
    LaunchedEffect(Unit) { chats = loadOf { ctx.container.api.sessions().sortedByDescending { it.lastMessageAt ?: it.updatedAt ?: "" }.take(15) } }
    OutisSheet(onDismiss = onDismiss, title = title, closeButton = true) {
        CardGroup(title = null) { ListRow("New chat", icon = OutisIcons.Plus, onClick = { onPick(null) }) }
        when (val c = chats) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(c.message, onRetry = null)
            is Load.Ok -> if (c.value.isNotEmpty()) CardGroup(title = "Recent chats") {
                c.value.forEachIndexed { i, s -> ListRow(s.name ?: "Untitled chat", icon = OutisIcons.Chat, divider = i < c.value.lastIndex, onClick = { onPick(s.id) }) }
            }
        }
    }
}

/** Pick a Library document (Import from library). */
@Composable
internal fun DocPickerSheet(api: LibraryApi, title: String, exclude: String?, onDismiss: () -> Unit, onPick: (DocItem) -> Unit) {
    var q by remember { mutableStateOf("") }
    var list by remember { mutableStateOf<Load<List<DocItem>>>(Load.Loading) }
    LaunchedEffect(q) { delay(250); list = loadOf { api.list(q, null, 0, limit = 30).documents.filter { it.id != exclude } } }
    OutisSheet(onDismiss = onDismiss, title = title, closeButton = true) {
        dev.outis.app.core.ui.components.SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), placeholder = "Search documents…")
        when (val l = list) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(l.message, onRetry = null)
            is Load.Ok -> if (l.value.isEmpty()) EmptyState("No documents match.") else CardGroup(title = null) {
                l.value.forEachIndexed { i, d -> ListRow(d.title, subtitle = DocLogic.subtitle(d), icon = FileIcons.Text, divider = i < l.value.lastIndex, onClick = { onPick(d) }) }
            }
        }
    }
}

/** New from template (documents/index.js:16232 `_openTemplatePicker`): built-ins and your own; your own can be deleted. */
@Composable
internal fun TemplatesSheet(api: LibraryApi, onDismiss: () -> Unit, onCreated: (Doc) -> Unit) {
    val scope = rememberCoroutineScope()
    var error by remember { mutableStateOf<String?>(null) }
    val list = rememberLoad { api.templates() }
    OutisSheet(onDismiss = onDismiss, title = "New from template", closeButton = true) {
        error?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(horizontal = Space.gutter)) }
        when (val l = list.state) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(l.message, onRetry = { list.reload() })
            is Load.Ok -> {
                val (mine, built) = l.value.partition { !it.builtin }
                listOf("Your templates" to mine, "Built-in" to built).filter { it.second.isNotEmpty() }.forEach { (head, rows) ->
                    CardGroup(title = head) {
                        rows.forEachIndexed { i, t ->
                            ListRow(t.title, subtitle = t.preview?.let { DocLogic.plainPreview(it, t.title).trimEnd('…', ' ').take(120) }?.ifBlank { null }, icon = DocIcons.Template, divider = i < rows.lastIndex,
                                trailing = if (!t.builtin) ({ OutisIconButton(FileIcons.Trash, contentDescription = "Delete template", onClick = {
                                    scope.launch { dev.outis.app.core.ui.attempt { api.deleteTemplate(t.id) }.onFailure { error = it.userText() }; list.reload() }
                                }) }) else null,
                                onClick = { scope.launch { dev.outis.app.core.ui.attempt { api.fromTemplate(t.id, null) }.onSuccess(onCreated).onFailure { error = it.userText() } } })
                        }
                    }
                }
                if (l.value.isEmpty()) EmptyState("No templates.")
            }
        }
    }
}

@Composable
private fun LinkDialog(onDismiss: () -> Unit, onOk: (String) -> Unit) {
    var text by remember { mutableStateOf("https://") }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Link address",
        text = { OutisTextField(text, { text = it }, modifier = Modifier.fillMaxWidth(), placeholder = "https://") },
        confirmButton = { PrimaryButton("Insert link", onClick = { onOk(text.trim()) }, enabled = text.trim().length > 8 && !text.trim().lowercase().startsWith("javascript:"), small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** The export menu, with the web's entries per document kind (documents/index.js:15895-15985). */
@Composable
private fun ExportSheet(ctx: FeatureContext, d: Doc, snack: SnackbarHostState, onDismiss: () -> Unit, onSaveFirst: suspend () -> Boolean, onVisual: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var pdfOptions by remember { mutableStateOf(false) }
    val lang = d.language?.lowercase().orEmpty()
    val isForm = d.content.contains("pdf_form_source")
    val isDocx = d.content.contains("<!-- docx_source")
    val isPdf = DocKinds.pdfUploadId(d.content) != null
    val isRich = DocKinds.isHtml(lang)
    val isCsv = lang == "csv"
    val isMd = lang == "markdown" || lang == "md"
    val isSource = !isRich && !isCsv && !DocKinds.isMarkdown(lang) && lang != "pdf" && lang != "email"
    val base = DocExport.baseName(d.title)

    fun run(failMsg: String, block: suspend () -> File) {
        onDismiss()
        scope.runAction(snack, failPrefix = failMsg) {
            onSaveFirst()
            val f = block()
            shareFile(context, f, mimeFor(f.name))
        }
    }
    val original = { run("Failed to export document") { DocExport.cacheText(context, DocKinds.exportName(d.title, d.language, d.content), DocExport.withoutMarker(d.content)) } }
    if (pdfOptions) {
        PdfOptionsDialog(onDismiss = { pdfOptions = false }) { size, margin, landscape ->
            pdfOptions = false
            run("PDF export failed") {
                DocExport.postToCache(context, ctx.container.api, "/api/document/${d.id}/print-pdf", buildJsonObject {
                    put("html", DocExport.bodyHtml(d)); put("page_size", size); put("margin_mm", margin); put("orientation", if (landscape) "landscape" else "portrait")
                }, "$base.pdf")
            }
        }
        return
    }
    ActionSheet("Export", buildList {
        if (isForm || isPdf) add(SheetAction(if (isForm) "Filled PDF (.pdf)" else "PDF (.pdf)", FileIcons.Pdf) {
            run("PDF export failed") { downloadToCache(context, ctx.container.api, "/api/document/${d.id}/export-pdf", emptyMap(), "$base.pdf") }
        })
        when {
            isSource -> add(SheetAction("Export source (${DocKinds.exportName("x", d.language, d.content).substringAfterLast('.')})", FileIcons.File) { original() })
            isCsv -> add(SheetAction("Export CSV (.csv)", FileIcons.File) { original() })
            isRich -> {
                add(SheetAction("Export HTML", FileIcons.File) { run("Failed to export document") { DocExport.cacheText(context, "$base.html", DocExport.page(d.title, d.content)) } })
                add(SheetAction("Export Markdown (.md)", FileIcons.Text) { run("Failed to export document") { DocExport.cacheText(context, "$base.md", DocExport.htmlToMarkdown(d.content)) } })
            }
            else -> {
                add(SheetAction("Export Markdown", FileIcons.Text) { original() })
                if (isMd) add(SheetAction("Export HTML (.html)", FileIcons.File) {
                    run("Failed to export document") { DocExport.cacheText(context, "$base.html", DocExport.page(d.title, DocExport.markdownToHtml(d.content))) }
                })
            }
        }
        add(SheetAction("Plain text (.txt)", FileIcons.Text) {
            run("Failed to export document") { DocExport.cacheText(context, "$base.txt", if (isRich) DocText.stripTags(d.content) else DocExport.withoutMarker(d.content)) }
        })
        if (isMd) {
            add(SheetAction("Preview Visual Report", DocIcons.Eye) { onDismiss(); onVisual() })
            add(SheetAction("Export as Visual Report", FileIcons.Download) {
                run("Visual report failed") { downloadToCache(context, ctx.container.api, "/api/document/${d.id}/visual-report", emptyMap(), "$base report.html") }
            })
        }
        if (isDocx) add(SheetAction("Convert to PDF", FileIcons.Pdf) {
            run("Conversion failed") { downloadToCache(context, ctx.container.api, "/api/document/${d.id}/convert-original/pdf", emptyMap(), "$base.pdf") }
        })
        if (!isForm && !isPdf) add(SheetAction(if (isDocx) "Print" else "Print / save PDF", DocIcons.Print) {
            onDismiss(); DocExport.print(context, d.title, DocExport.bodyHtml(d))
        })
        if (!isForm && !isCsv && !isDocx && !isPdf && lang != "email") add(SheetAction("Download PDF…", FileIcons.Pdf) { pdfOptions = true })
        if (isPdf || lang == "pdf") add(SheetAction("Convert to Word (.docx)", FileIcons.Text) {
            run("Conversion failed") { downloadToCache(context, ctx.container.api, "/api/document/${d.id}/convert-original/docx", emptyMap(), "$base.docx") }
        })
        if (isDocx) add(SheetAction("Original Word file (.docx)", FileIcons.Text) {
            run("Export failed") { downloadToCache(context, ctx.container.api, "/api/document/${d.id}/convert-original/docx", emptyMap(), "$base.docx") }
        })
        else if (!isPdf && !isCsv) add(SheetAction("Export as Word", FileIcons.Text) {
            run("Word export failed") { DocExport.postToCache(context, ctx.container.api, "/api/document/${d.id}/export-docx", buildJsonObject { put("html", DocExport.bodyHtml(d)) }, "$base.docx") }
        })
    }, onDismiss = onDismiss)
}

@Composable
private fun PdfOptionsDialog(onDismiss: () -> Unit, onOk: (String, Int, Boolean) -> Unit) {
    var size by remember { mutableStateOf(DocExport.PAGE_SIZES.firstOrNull() ?: "A4") }
    var margin by remember { mutableIntStateOf(DocExport.DEFAULT_MARGIN) }
    var landscape by remember { mutableStateOf(false) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Download PDF",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("Page size", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                PillRow(contentPadding = PaddingValues()) { DocExport.PAGE_SIZES.forEach { s -> Pill(s, selected = size == s, onClick = { size = s }) } }
                Text("Margins (mm)", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                PillRow(contentPadding = PaddingValues()) { DocExport.MARGINS.forEach { m -> Pill("$m", selected = margin == m, onClick = { margin = m }) } }
                SegmentedTabs(listOf(TabItem("Portrait"), TabItem("Landscape")), if (landscape) 1 else 0, { landscape = it == 1 })
            }
        },
        confirmButton = { PrimaryButton("Download PDF", onClick = { onOk(size, margin, landscape) }, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** The visual report page (server HTML from `/api/document/{id}/visual-report`, src/documents/routes/documents.py:1372), JavaScript on, no network. */
@Composable
internal fun VisualScreen(ctx: FeatureContext, id: String, title: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val state = rememberLoad { downloadToCache(context, ctx.container.api, "/api/document/$id/visual-report", emptyMap(), "${DocExport.baseName(title)} report.html") }
    Scaffold(containerColor = MaterialTheme.colorScheme.background, topBar = {
        OutisTopBar("Visual report", subtitle = title, onBack = onBack) {
            (state.state as? Load.Ok)?.let { ok -> OutisIconButton(FileIcons.Share, contentDescription = "Share", onClick = { shareFile(context, ok.value, "text/html") }) }
        }
    }) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            when (val s = state.state) {
                Load.Loading -> LoadingState(Modifier.fillMaxSize())
                is Load.Err -> ErrorState(s.message, onRetry = { state.reload() })
                is Load.Ok -> SandboxedHtml(remember(s.value) { s.value.readText() }, js = true)
            }
        }
    }
}
