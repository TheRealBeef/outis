package dev.outis.app.feature.library

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import android.graphics.Bitmap
import android.graphics.Canvas as AndroidCanvas
import android.graphics.Paint
import android.util.Base64
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.ServerImage
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.shareFile
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayOutputStream

/**
 * PDF documents: annotations (text, check, signature stamped at a page position) and AcroForm fields, both kept as
 * Markdown bullets in the document (src/documents/pdf_form_doc.py; documents/index.js:1915-2010 `_parseAnnotations` / `_writeAnnotations`).
 * Pure, so it is unit-tested.
 */
object PdfLogic {
    data class Annotation(
        val id: String, val page: Int, val x: Double, val y: Double, val w: Double, val h: Double,
        val kind: String = "text", val lineHeight: Double = 1.3, val fontSize: Double = 11.0, val value: String = "",
    )

    private val ANN = Regex("""^[ \t]*-\s+(.*?)\s*<!--\s*annotation\s+id=([\w-]+)\s+page=(\d+)\s+x=([\d.]+)\s+y=([\d.]+)\s+w=([\d.]+)\s+h=([\d.]+)(?:\s+kind=(\w+))?(?:\s+lh=([\d.]+))?(?:\s+fs=([\d.]+))?\s*-->[ \t]*$""", RegexOption.MULTILINE)

    fun escape(s: String) = s.replace("\\", "\\\\").replace("\n", "\\n")
    fun unescape(s: String): String {
        val sb = StringBuilder(); var i = 0
        while (i < s.length) {
            val c = s[i]
            if (c == '\\' && i + 1 < s.length) { val n = s[i + 1]; sb.append(if (n == 'n') '\n' else n); i += 2 } else { sb.append(c); i++ }
        }
        return sb.toString()
    }

    fun parse(md: String): List<Annotation> = ANN.findAll(md).mapNotNull { m ->
        attempt {
            val g = m.groupValues
            Annotation(g[2], g[3].toInt(), g[4].toDouble(), g[5].toDouble(), g[6].toDouble(), g[7].toDouble(),
                g[8].ifEmpty { "text" }, g[9].toDoubleOrNull() ?: 1.3, g[10].toDoubleOrNull() ?: 11.0,
                if (g[1] == "_(empty)_") "" else unescape(g[1]))
        }.getOrNull()
    }.toList()

    fun line(a: Annotation): String {
        val v = if (a.value.isEmpty()) "_(empty)_" else escape(a.value)
        return "- $v <!-- annotation id=${a.id} page=${a.page} x=${"%.2f".format(java.util.Locale.ROOT, a.x)} y=${"%.2f".format(java.util.Locale.ROOT, a.y)} " +
            "w=${"%.2f".format(java.util.Locale.ROOT, a.w)} h=${"%.2f".format(java.util.Locale.ROOT, a.h)} kind=${a.kind} " +
            "lh=${"%.2f".format(java.util.Locale.ROOT, a.lineHeight)} fs=${"%.1f".format(java.util.Locale.ROOT, a.fontSize)} -->"
    }

    /** Strip every annotation bullet and the "## Annotations" heading, then re-emit them at the end (documents/index.js `_writeAnnotations`). */
    fun write(md: String, anns: List<Annotation>): String {
        var out = ANN.replace(md, "")
        out = out.replace(Regex("""\n##\s+Annotations\s*\r?\n+"""), "\n")
        out = out.replace(Regex("""\n{3,}"""), "\n\n")
        if (anns.isEmpty()) return out
        if (!out.endsWith("\n")) out += "\n"
        out += "\n## Annotations\n\n"
        anns.forEach { out += line(it) + "\n" }
        return out
    }

    /** Default box per kind, % of the page (documents/index.js:2351-2355); a check is centred on the tap. */
    fun place(kind: String, page: Int, xPct: Double, yPct: Double, id: String): Annotation {
        val (w, h) = when (kind) { "check" -> 2.5 to 2.5; "signature" -> 22.0 to 6.0; else -> 8.0 to 2.5 }
        val centred = kind == "check"
        val x = ((if (centred) xPct - w / 2 else xPct)).coerceIn(0.0, 100 - w)
        val y = ((if (centred) yPct - h / 2 else yPct)).coerceIn(0.0, 100 - h)
        return Annotation(id, page, x, y, w, h, kind, value = if (kind == "check") "✓" else "")
    }

    // ── form fields (src/documents/pdf_form_doc.py `_FIELD_BULLET_RE`, `_format_field_bullet`) ───

    data class Field(val line: Int, val name: String, val type: String, val label: String, val options: List<String>, val value: String, val checked: Boolean)

    private val FIELD = Regex("""^\s*-\s+(.*?)\s*<!--\s*field=([A-Za-z0-9_.%-]+)\s+type=(\w+)\s*-->\s*$""")
    private val TEXT_V = Regex("""^\*\*(.+?):\*\*\s*(.*)$""")
    private val CHOICE_V = Regex("""^\*\*(.+?)\*\*\s*\[([^\]]*)\]\s*:\s*(.*)$""")
    private val CHECK_V = Regex("""^\s*\[([xX ])\]\s*\*\*(.*?)\*\*""")
    private val PLACEHOLDERS = setOf("_(empty)_", "_(not selected)_", "_(empty)_.", "_(unsigned)_")

    fun fields(md: String): List<Field> = md.split('\n').mapIndexedNotNull { i, l ->
        val m = FIELD.matchEntire(l) ?: return@mapIndexedNotNull null
        val body = m.groupValues[1]; val name = m.groupValues[2]; val type = m.groupValues[3]
        when (type) {
            "checkbox" -> CHECK_V.find(body)?.let { Field(i, name, type, it.groupValues[2], emptyList(), "", it.groupValues[1].lowercase() == "x") }
            "choice" -> CHOICE_V.find(body)?.let {
                Field(i, name, type, it.groupValues[1], it.groupValues[2].split(" / ").map(String::trim).filter(String::isNotEmpty),
                    it.groupValues[3].trim().takeIf { v -> v !in PLACEHOLDERS }.orEmpty(), false)
            }
            else -> TEXT_V.find(body)?.let { Field(i, name, type, it.groupValues[1], emptyList(), it.groupValues[2].trim().takeIf { v -> v !in PLACEHOLDERS }.orEmpty(), false) }
        }
    }

    fun fieldLine(f: Field): String {
        val v = f.value.replace(Regex("""\s+"""), " ").trim()
        val body = when (f.type) {
            "checkbox" -> "${if (f.checked) "[x]" else "[ ]"} **${f.label}**"
            "choice" -> "**${f.label}** [${f.options.joinToString(" / ")}]: ${v.ifEmpty { "_(not selected)_" }}"
            "signature" -> "**${f.label}:** ${if (v.startsWith("signature:")) v else "_(unsigned)_"}"
            else -> "**${f.label}:** ${v.ifEmpty { "_(empty)_" }}"
        }
        return "- $body <!-- field=${f.name} type=${f.type} -->"
    }

    fun setField(md: String, f: Field): String {
        val lines = md.split('\n').toMutableList()
        if (f.line in lines.indices) lines[f.line] = fieldLine(f)
        return lines.joinToString("\n")
    }

    fun newId() = "ann-" + java.lang.Long.toString(System.currentTimeMillis(), 36) + "-" + java.util.UUID.randomUUID().toString().take(5)
}

@Serializable
private data class RenderPage(val page: Int, val width: Int = 0, val height: Int = 0)

@Serializable
private data class RenderPages(val pages: List<RenderPage> = emptyList())

@Serializable
internal data class Signature(val id: String, val name: String = "Signature", @SerialName("data_url") val dataUrl: String = "")

@Serializable
private data class SignaturesResp(val signatures: List<Signature> = emptyList())

/** Sign / annotate / fill a PDF document (documents/index.js PDF pane: Add text / check / signature, form fields, Filled PDF). */
@Composable
internal fun PdfEditScreen(ctx: FeatureContext, api: LibraryApi, id: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var content by remember { mutableStateOf("") }
    var revision by remember { mutableStateOf<String?>(null) }
    var saved by remember { mutableStateOf("") }
    var mode by remember { mutableStateOf<String?>(null) }
    var tab by remember { mutableIntStateOf(0) }
    var editing by remember { mutableStateOf<PdfLogic.Annotation?>(null) }
    var signFor by remember { mutableStateOf<((String) -> Unit)?>(null) }
    var status by remember { mutableStateOf("Saved") }
    val undo = remember { mutableStateListOf<String>() }

    val state = rememberLoad {
        val d = api.get(id)
        content = d.content; saved = d.content; revision = d.revision
        val pages = ctx.container.api.get("/api/document/$id/render-pages").decode(RenderPages.serializer()).pages
        d to pages
    }
    LaunchedEffect(content) {
        if (content == saved || revision == null) return@LaunchedEffect
        status = "Unsaved"
        delay(600)
        status = "Saving"
        try {
            val d = api.save(id, content, revision)
            saved = d.content; revision = d.revision; status = "Saved"
        } catch (e: CancellationException) { throw e } catch (e: EditConflict) {
            status = "Changed elsewhere"; snack.showSnackbar("Changed elsewhere; reloading"); state.reload()
        } catch (e: Exception) { status = "Save failed"; snack.showSnackbar(e.userText()) }
    }
    fun change(next: String) { if (next != content) { undo.add(content); if (undo.size > 50) undo.removeAt(0); content = next } }
    val anns = remember(content) { PdfLogic.parse(content) }
    val fields = remember(content) { PdfLogic.fields(content) }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            Column {
                OutisTopBar((state.state as? Load.Ok)?.value?.first?.title ?: "PDF", subtitle = status, onBack = onBack, accentTitle = false) {
                    OutisIconButton(DocIcons.Undo, contentDescription = "Undo", enabled = undo.isNotEmpty(), onClick = { content = undo.removeAt(undo.lastIndex) })
                    OutisIconButton(FileIcons.Download, contentDescription = "Filled PDF", onClick = {
                        scope.launch {
                            try {
                                val title = (state.state as? Load.Ok)?.value?.first?.title ?: "document"
                                val f = downloadToCache(context, ctx.container.api, "/api/document/$id/export-pdf", emptyMap(), DocExport.baseName(title) + ".pdf")
                                shareFile(context, f, "application/pdf")
                            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack.showSnackbar("PDF export failed: ${e.userText()}") }
                        }
                    })
                }
                if (fields.isNotEmpty()) SegmentedTabs(listOf(TabItem("Pages"), TabItem("Fields", count = fields.size)), tab, { tab = it },
                    modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                if (tab == 0) PillRow {
                    Pill("Text box", selected = mode == "text", onClick = { mode = if (mode == "text") null else "text" }, icon = FileIcons.Edit)
                    Pill("Checkmark", selected = mode == "check", onClick = { mode = if (mode == "check") null else "check" }, icon = OutisIcons.Check)
                    Pill("Signature", selected = mode == "signature", onClick = { mode = if (mode == "signature") null else "signature" }, icon = DocIcons.Sign)
                }
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            when (val s = state.state) {
                Load.Loading -> LoadingState(Modifier.fillMaxSize())
                is Load.Err -> ErrorState(s.message, onRetry = { state.reload() })
                is Load.Ok -> if (tab == 1) FieldsPane(fields, onChange = { change(PdfLogic.setField(content, it)) }, onSign = { cb -> signFor = cb })
                else {
                    val pages = s.value.second
                    if (pages.isEmpty()) EmptyState("No pages to show.")
                    else LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                        if (mode != null) item { Text("Tap the page where it goes.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                        items(pages, key = { it.page }) { p ->
                            PdfPage(ctx, id, p, anns.filter { it.page == p.page }, onTap = { x, y ->
                                val m = mode ?: return@PdfPage
                                val a = PdfLogic.place(m, p.page, x, y, PdfLogic.newId())
                                if (m == "signature") signFor = { sig -> change(PdfLogic.write(content, anns + a.copy(value = "signature:$sig"))) }
                                else { change(PdfLogic.write(content, anns + a)); if (m == "text") editing = a }
                                mode = null
                            }, onOpen = { editing = it })
                        }
                    }
                }
            }
        }
    }
    editing?.let { a ->
        var text by remember(a.id) { mutableStateOf(a.value) }
        OutisDialog(
            onDismiss = { editing = null },
            title = when (a.kind) { "check" -> "Checkmark"; "signature" -> "Signature"; else -> "Text box" },
            text = {
                if (a.kind == "text") OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = false, maxLines = 6, placeholder = "Text")
                else Text("Page ${a.page}")
            },
            confirmButton = {
                if (a.kind == "text") PrimaryButton("Save", onClick = {
                    editing = null
                    change(PdfLogic.write(content, anns.map { if (it.id == a.id) it.copy(value = text) else it }))
                }, small = true) else if (a.kind == "signature") PrimaryButton("Change signature", onClick = {
                    editing = null
                    signFor = { sig -> change(PdfLogic.write(content, anns.map { if (it.id == a.id) it.copy(value = "signature:$sig") else it })) }
                }, small = true) else GhostButton("Close", onClick = { editing = null }, small = true)
            },
            dismissButton = { DangerButton("Remove", onClick = { editing = null; change(PdfLogic.write(content, anns.filter { it.id != a.id })) }, small = true) },
        )
    }
    signFor?.let { cb -> SignaturePicker(ctx, onDismiss = { signFor = null }) { sid -> signFor = null; cb(sid) } }
}

@Composable
private fun PdfPage(ctx: FeatureContext, id: String, p: RenderPage, anns: List<PdfLogic.Annotation>, onTap: (Double, Double) -> Unit, onOpen: (PdfLogic.Annotation) -> Unit) {
    val c = MaterialTheme.colorScheme
    val ratio = if (p.width > 0 && p.height > 0) p.width.toFloat() / p.height else 0.707f
    BoxWithConstraints(Modifier.fillMaxWidth().aspectRatio(ratio).border(Borders.width, c.border).background(c.card)) {
        val wPx = constraints.maxWidth.toFloat()
        val hPx = constraints.maxHeight.toFloat()
        ServerImage(ctx.container.api, "/api/document/$id/page/${p.page}.png", "Page ${p.page}", Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds)
        Box(Modifier.fillMaxSize().pointerInput(p.page) {
            detectTapGestures { o -> onTap(o.x / size.width * 100.0, o.y / size.height * 100.0) }
        })
        val density = LocalDensity.current
        anns.forEach { a ->
            with(density) {
                Box(
                    Modifier.offset((wPx * a.x / 100).toFloat().toDp(), (hPx * a.y / 100).toFloat().toDp())
                        .size((wPx * a.w / 100).toFloat().toDp(), (hPx * a.h / 100).toFloat().toDp())
                        .border(Borders.width, c.accent).background(c.accentTint.copy(alpha = 0.5f))
                        .clickable { onOpen(a) },
                    contentAlignment = Alignment.CenterStart,
                ) {
                    if (a.kind == "check") androidx.compose.material3.Icon(OutisIcons.Check, null, tint = c.accent)
                    else Text(when (a.kind) { "signature" -> if (a.value.startsWith("signature:")) "Signed" else "Sign here"; else -> a.value.ifEmpty { "Text" } },
                        style = MaterialTheme.typography.labelSmall, maxLines = 2)
                }
            }
        }
    }
}

@Composable
private fun FieldsPane(fields: List<PdfLogic.Field>, onChange: (PdfLogic.Field) -> Unit, onSign: ((String) -> Unit) -> Unit) {
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
        item { CardGroup(title = "Form fields", count = fields.size, footer = "Changes save to the document; Download gives the filled PDF.") {} }
        items(fields, key = { it.name + it.line }) { f ->
            Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
                when (f.type) {
                    "checkbox" -> CheckRow(f.label, f.checked, { onChange(f.copy(checked = it)) })
                    "choice" -> {
                        Text(f.label, style = MaterialTheme.typography.labelMedium)
                        PillRow(contentPadding = PaddingValues()) { f.options.forEach { o -> Pill(o, selected = f.value == o, onClick = { onChange(f.copy(value = if (f.value == o) "" else o)) }) } }
                    }
                    "signature" -> ListRow(f.label, subtitle = if (f.value.startsWith("signature:")) "Signed" else "Unsigned", icon = DocIcons.Sign,
                        onClick = { onSign { sid -> onChange(f.copy(value = "signature:$sid")) } })
                    else -> {
                        var v by remember(f.name, f.line) { mutableStateOf(f.value) }
                        OutisTextField(v, { v = it }, Modifier.fillMaxWidth(), label = f.label,
                            trailing = { if (v != f.value) OutisIconButton(OutisIcons.Check, contentDescription = "Save field", onClick = { onChange(f.copy(value = v)) }) })
                    }
                }
            }
        }
    }
}

/** Your saved signatures (`GET /api/signatures`, src/documents/routes/signatures.py:119) and New signature (a drawing pad). */
@Composable
private fun SignaturePicker(ctx: FeatureContext, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var drawing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val list = rememberLoad { ctx.container.api.get("/api/signatures").decode(SignaturesResp.serializer()).signatures }
    OutisSheet(onDismiss = onDismiss, title = "Signature", closeButton = true) {
        error?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(horizontal = Space.gutter)) }
        when (val l = list.state) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(l.message, onRetry = { list.reload() })
            is Load.Ok -> CardGroup(title = "Saved signatures", count = l.value.size) {
                l.value.forEachIndexed { i, s ->
                    ListRow(s.name, leading = { ServerImage(ctx.container.api, s.dataUrl, s.name, Modifier.size(Dimens.row * 2, Dimens.row)) },
                        divider = true, onClick = { onPick(s.id) })
                }
                ListRow("New signature", icon = OutisIcons.Plus, onClick = { drawing = true })
            }
        }
    }
    if (drawing) SignaturePad(onDismiss = { drawing = false }) { png, w, h ->
        drawing = false
        scope.launch {
            try {
                val sig = ctx.container.api.postJson("/api/signatures", buildJsonObject {
                    put("name", "Signature"); put("data", "data:image/png;base64,$png"); put("width", w); put("height", h)
                }).decode(Signature.serializer())
                onPick(sig.id)
            } catch (e: CancellationException) { throw e } catch (e: Exception) { error = e.userText() }
        }
    }
}

/** A drawing pad (web documents/signature.js): strokes on a white card, saved as a transparent PNG. */
@Composable
private fun SignaturePad(onDismiss: () -> Unit, onSave: (String, Int, Int) -> Unit) {
    val strokes = remember { mutableStateListOf<List<Offset>>() }
    var current by remember { mutableStateOf<List<Offset>>(emptyList()) }
    var padSize by remember { mutableStateOf(androidx.compose.ui.unit.IntSize.Zero) }
    val ink = MaterialTheme.colorScheme.onSurface
    OutisDialog(
        onDismiss = onDismiss,
        title = "Draw your signature",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Canvas(Modifier.fillMaxWidth().height(180.dp).border(Borders.width, MaterialTheme.colorScheme.border)
                    .pointerInput(Unit) {
                        padSize = size
                        detectDragGestures(
                            onDragStart = { current = listOf(it) },
                            onDrag = { ch, _ -> current = current + ch.position },
                            onDragEnd = { strokes.add(current); current = emptyList() },
                        )
                    }) {
                    (strokes + listOf(current)).forEach { pts ->
                        if (pts.size > 1) {
                            val path = Path().apply { moveTo(pts[0].x, pts[0].y); pts.drop(1).forEach { lineTo(it.x, it.y) } }
                            drawPath(path, ink, style = Stroke(width = 4f, cap = StrokeCap.Round, join = StrokeJoin.Round))
                        }
                    }
                }
                Row { GhostButton("Clear", onClick = { strokes.clear() }, small = true) }
            }
        },
        confirmButton = {
            PrimaryButton("Save", enabled = strokes.isNotEmpty(), onClick = {
                val w = padSize.width.coerceAtLeast(1); val h = padSize.height.coerceAtLeast(1)
                val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                val cv = AndroidCanvas(bmp)
                val paint = Paint().apply { color = android.graphics.Color.BLACK; strokeWidth = 4f; style = Paint.Style.STROKE; isAntiAlias = true; strokeCap = Paint.Cap.ROUND }
                strokes.forEach { pts -> for (i in 1 until pts.size) cv.drawLine(pts[i - 1].x, pts[i - 1].y, pts[i].x, pts[i].y, paint) }
                val out = ByteArrayOutputStream(); bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
                onSave(Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP), w, h)
            }, small = true)
        },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}
