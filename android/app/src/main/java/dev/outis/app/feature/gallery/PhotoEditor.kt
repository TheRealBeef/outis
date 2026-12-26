package dev.outis.app.feature.gallery

import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import io.ktor.http.encodeURLPathPart
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.ColorMatrixColorFilter
import android.graphics.Matrix
import android.graphics.Paint
import android.util.Base64
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas as ComposeCanvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.FileIcons
import io.ktor.client.statement.readRawBytes
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream

/** Longest side the editor works at (keeps a phone's memory safe; the web editor caps its canvas too). */
private const val MAX_SIDE = 4096
private const val UNDO_DEPTH = 8

private enum class Mode { None, Crop, Adjust, Inpaint }

/** The editor's AI tools that are one call each (gallery/imageEditor.js and static/js/gallery/editor: endpoint, label, extra body). */
private data class Tool(val label: String, val path: String, val extra: Map<String, Any> = emptyMap(), val busy: String)

private val TOOLS = listOf(
    Tool("Sharpen", "/api/image/sharpen", mapOf("amount" to 50), "Sharpening…"),
    Tool("Denoise", "/api/image/denoise", mapOf("strength" to 0.55), "Denoising…"),
    Tool("Upscale 2x", "/api/image/upscale-local", mapOf("scale" to 2), "Upscaling…"),
    Tool("Remove background", "/api/image/remove-bg", emptyMap(), "Removing background…"),
    Tool("Enhance face", "/api/image/enhance-face", emptyMap(), "Enhancing…"),
)

private fun Bitmap.png(): ByteArray = ByteArrayOutputStream().also { compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()

private fun transform(src: Bitmap, m: Matrix): Bitmap = Bitmap.createBitmap(src, 0, 0, src.width, src.height, m, true)

/**
 * Native photo editor (the web's "Edit pixels", gallery/imageEditor.js, for one image): rotate, flip, crop, light /
 * contrast / colour, and the server's AI tools (sharpen, denoise, upscale, remove background, enhance face,
 * style transfer, inpaint with a finger-drawn mask). Save writes the photo in place
 * (`/api/gallery/{id}/replace`); Save as new adds a photo. Layers and editor projects stay in the web editor.
 */
@Composable
internal fun PhotoEditor(ctx: FeatureContext, api: GalleryApi, image: GalleryImage, onClose: () -> Unit, onSaved: () -> Unit) =
    PhotoEditor(ctx, api, PhotoSource.Photo(image), onClose, onSaved)

/**
 * What the editor loads and saves back: a Gallery photo, or a workspace / project file (web projects/index.js:1259
 * `_editImage`: load the file, PUT the edited image back to it; a non png / jpg / webp file is saved beside it as `.png`).
 */
sealed interface PhotoSource {
    val loadPath: String
    data class Photo(val image: GalleryImage) : PhotoSource { override val loadPath get() = image.image.path }
    data class ProjectFile(val projectId: String, val path: String) : PhotoSource {
        private fun url(p: String) = "/api/projects/${projectId.encodeURLPathPart()}/files/" + p.split('/').joinToString("/") { it.encodeURLPathPart() }
        override val loadPath get() = url(path)
        val ext: String get() = path.substringAfterLast('.', "").lowercase()
        val keep: Boolean get() = ext in setOf("png", "jpg", "jpeg", "webp")
        /** Where the edit is saved (projects/index.js:1277-1279). */
        val target: String get() = if (keep) path else path.substringBeforeLast('.') + ".png"
        val targetUrl: String get() = url(target)
        val savedLabel: String get() = if (keep) "Saved to the project: $path" else "Saved to the project as $target"
    }
}

/** The bytes and mime type the edited bitmap is saved as for [ext] (jpg / jpeg / webp kept; anything else PNG). */
internal fun encodeFor(b: Bitmap, ext: String): Pair<ByteArray, String> = ByteArrayOutputStream().let { out ->
    when (ext) {
        "jpg", "jpeg" -> { b.compress(Bitmap.CompressFormat.JPEG, 92, out); out.toByteArray() to "image/jpeg" }
        "webp" -> {
            @Suppress("DEPRECATION")
            b.compress(if (android.os.Build.VERSION.SDK_INT >= 30) Bitmap.CompressFormat.WEBP_LOSSLESS else Bitmap.CompressFormat.WEBP, 100, out)
            out.toByteArray() to "image/webp"
        }
        else -> b.png() to "image/png"
    }
}

@Composable
internal fun PhotoEditor(ctx: FeatureContext, api: GalleryApi, source: PhotoSource, onClose: () -> Unit, onSaved: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var state by remember { mutableStateOf<Load<Unit>>(Load.Loading) }
    var attempt by remember { mutableStateOf(0) }
    var bmp by remember { mutableStateOf<Bitmap?>(null) }
    val undo = remember { mutableStateListOf<Bitmap>() }
    var dirty by remember { mutableStateOf(false) }
    var mode by remember { mutableStateOf(Mode.None) }
    var busy by remember { mutableStateOf<String?>(null) }
    var tools by remember { mutableStateOf(false) }
    var styleDialog by remember { mutableStateOf(false) }
    var leaving by remember { mutableStateOf(false) }
    var crop by remember { mutableStateOf(floatArrayOf(0f, 0f, 1f, 1f)) }
    var brightness by remember { mutableFloatStateOf(0f) }
    var contrast by remember { mutableFloatStateOf(0f) }
    var saturation by remember { mutableFloatStateOf(0f) }
    val strokes = remember { mutableStateListOf<List<Offset>>() }
    var brush by remember { mutableFloatStateOf(40f) }
    var inpaintPrompt by remember { mutableStateOf("") }
    var strength by remember { mutableFloatStateOf(0.75f) }

    LaunchedEffect(attempt) {
        state = Load.Loading
        state = try {
            val bytes = ctx.container.api.get(source.loadPath).readRawBytes()
            bmp = withContext(Dispatchers.Default) {
                val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
                var sample = 1
                while (maxOf(o.outWidth, o.outHeight) / sample > MAX_SIDE) sample *= 2
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample; inMutable = false })
                    ?: error("This file can't be edited here")
            }
            Load.Ok(Unit)
        } catch (e: CancellationException) { throw e } catch (e: Exception) { Load.Err(e.userText()) }
    }
    fun apply(next: Bitmap) {
        bmp?.let { undo.add(it); if (undo.size > UNDO_DEPTH) undo.removeAt(0) }
        bmp = next
        dirty = true
    }
    fun op(block: (Bitmap) -> Bitmap) { val b = bmp ?: return; apply(block(b)) }
    fun runTool(label: String, call: suspend (Bitmap) -> ToolResp) {
        val b = bmp ?: return
        busy = label
        scope.runAction({ Toast.makeText(context, it, Toast.LENGTH_LONG).show() }, always = { busy = null }) {
            val r = call(b)
            val data = r.image ?: error(r.error ?: "No image returned")
            val bytes = Base64.decode(data.substringAfter("base64,"), Base64.DEFAULT)
            val out = withContext(Dispatchers.Default) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) } ?: error("The tool returned an unreadable image")
            apply(out)
        }
    }
    fun b64(b: Bitmap) = Base64.encodeToString(b.png(), Base64.NO_WRAP)
    fun save(asNew: Boolean) {
        val b = bmp ?: return
        busy = "Saving…"
        scope.launch {
            try {
                val msg = when (val src = source) {
                    is PhotoSource.Photo -> {
                        val image = src.image
                        val png = withContext(Dispatchers.Default) { b.png() }
                        val base = (image.filename ?: image.id).substringBeforeLast('.')
                        if (asNew) {
                            val r = api.uploadBytes(png, "$base-edited.png", image.albumId)
                            if (!r.ok && !r.duplicate) error(r.message ?: "Save failed")
                        } else api.replace(image.id, png, "$base.png")
                        if (asNew) "Saved as a new photo" else "Saved"
                    }
                    is PhotoSource.ProjectFile -> {
                        val (bytes, mime) = withContext(Dispatchers.Default) { encodeFor(b, if (src.keep) src.ext else "png") }
                        if (asNew) {
                            val r = api.uploadBytes(b.png(), src.path.substringAfterLast('/').substringBeforeLast('.') + "-edited.png", null)
                            if (!r.ok && !r.duplicate) error(r.message ?: "Save failed")
                            "Saved as a new photo in the Gallery"
                        } else {
                            ctx.container.api.putBytes(src.targetUrl, bytes, mime)
                            src.savedLabel
                        }
                    }
                }
                dirty = false
                onSaved()
                snack.showSnackbar(msg)
            } catch (e: CancellationException) { throw e } catch (e: Exception) {
                Toast.makeText(context, e.userText(), Toast.LENGTH_LONG).show()
            } finally { busy = null }
        }
    }
    fun close() { if (dirty) leaving = true else onClose() }
    BackHandler { if (mode != Mode.None) mode = Mode.None else close() }

    Scaffold(
        topBar = {
            OutisTopBar(if (source is PhotoSource.ProjectFile) source.path.substringAfterLast('/') else "Edit photo", onBack = ::close, accentTitle = source !is PhotoSource.ProjectFile) {
                OutisIconButton(GalleryIcons.Undo, "Undo", enabled = undo.isNotEmpty() && busy == null, onClick = {
                    bmp = undo.removeAt(undo.lastIndex); dirty = true
                })
                GhostButton("Save as new", small = true, enabled = dirty && busy == null, onClick = { save(true) })
                PrimaryButton("Save", small = true, enabled = dirty && busy == null, onClick = { save(false) })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        bottomBar = {
            Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).navigationBarsPadding().imePadding()) {
                when (mode) {
                    Mode.None -> Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        val on = bmp != null && busy == null
                        Pill("Rotate left", icon = OutisIcons.Refresh, enabled = on, onClick = { op { transform(it, Matrix().apply { postRotate(-90f) }) } })
                        Pill("Rotate right", icon = OutisIcons.Refresh, enabled = on, onClick = { op { transform(it, Matrix().apply { postRotate(90f) }) } })
                        Pill("Flip", icon = GalleryIcons.Flip, enabled = on, onClick = { op { transform(it, Matrix().apply { postScale(-1f, 1f) }) } })
                        Pill("Flip vertical", icon = GalleryIcons.Flip, enabled = on, onClick = { op { transform(it, Matrix().apply { postScale(1f, -1f) }) } })
                        Pill("Crop", icon = GalleryIcons.Crop, enabled = on, onClick = { crop = floatArrayOf(0f, 0f, 1f, 1f); mode = Mode.Crop })
                        Pill("Adjust", icon = GalleryIcons.Adjust, enabled = on, onClick = { brightness = 0f; contrast = 0f; saturation = 0f; mode = Mode.Adjust })
                        Pill("AI tools", icon = FileIcons.Sparkle, enabled = on, onClick = { tools = true })
                    }
                    Mode.Crop -> Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        val b = bmp
                        PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp)) {
                            listOf<Pair<String, Float?>>("Free" to null, "1:1" to 1f, "4:3" to 4f / 3, "3:4" to 3f / 4, "16:9" to 16f / 9).forEach { (l, r) ->
                                Pill(l, onClick = { if (b != null) crop = GalleryLogic.aspectCrop(b.width, b.height, r) })
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton("Cancel", onClick = { mode = Mode.None })
                            PrimaryButton("Apply crop", onClick = {
                                op { s -> val r = GalleryLogic.cropRect(s.width, s.height, crop[0], crop[1], crop[2], crop[3]); Bitmap.createBitmap(s, r[0], r[1], r[2], r[3]) }
                                mode = Mode.None
                            })
                        }
                    }
                    Mode.Adjust -> Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                        LabeledSlider("Brightness", brightness) { brightness = it }
                        LabeledSlider("Contrast", contrast) { contrast = it }
                        LabeledSlider("Saturation", saturation) { saturation = it }
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton("Cancel", onClick = { mode = Mode.None })
                            PrimaryButton("Apply", onClick = {
                                val m = GalleryLogic.adjustMatrix(brightness, contrast, saturation)
                                op { s ->
                                    val out = Bitmap.createBitmap(s.width, s.height, Bitmap.Config.ARGB_8888)
                                    Canvas(out).drawBitmap(s, 0f, 0f, Paint().apply { colorFilter = ColorMatrixColorFilter(android.graphics.ColorMatrix(m)) })
                                    out
                                }
                                mode = Mode.None
                            })
                        }
                    }
                    Mode.Inpaint -> Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        Text("Paint over the area to change, then describe what goes there.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        OutisTextField(inpaintPrompt, { inpaintPrompt = it }, Modifier.fillMaxWidth(), placeholder = "What should fill it (empty = remove)")
                        LabeledSlider("Brush", brush, range = 5f..200f) { brush = it }
                        LabeledSlider("Strength", strength, range = 0.1f..1f) { strength = it }
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton("Cancel", onClick = { strokes.clear(); mode = Mode.None })
                            GhostButton("Clear mask", enabled = strokes.isNotEmpty(), onClick = { strokes.clear() })
                            PrimaryButton("Inpaint", enabled = strokes.isNotEmpty() && busy == null, onClick = {
                                val b = bmp ?: return@PrimaryButton
                                val mask = Bitmap.createBitmap(b.width, b.height, Bitmap.Config.ARGB_8888)
                                Canvas(mask).apply {
                                    drawColor(android.graphics.Color.BLACK)
                                    val p = Paint().apply { color = android.graphics.Color.WHITE; strokeWidth = brush; style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND; isAntiAlias = true }
                                    strokes.forEach { s ->
                                        if (s.size == 1) drawCircle(s[0].x, s[0].y, brush / 2, Paint(p).apply { style = Paint.Style.FILL })
                                        for (i in 1 until s.size) drawLine(s[i - 1].x, s[i - 1].y, s[i].x, s[i].y, p)
                                    }
                                }
                                val prompt = inpaintPrompt.trim().ifEmpty { "remove the object, fill with matching background" }
                                runTool("Inpainting…") { src ->
                                    api.imageTool("/api/image/inpaint", b64(src), kotlinx.serialization.json.buildJsonObject {
                                        put("mask", kotlinx.serialization.json.JsonPrimitive(b64(mask)))
                                        put("prompt", kotlinx.serialization.json.JsonPrimitive(prompt))
                                        put("width", kotlinx.serialization.json.JsonPrimitive(src.width))
                                        put("height", kotlinx.serialization.json.JsonPrimitive(src.height))
                                        put("strength", kotlinx.serialization.json.JsonPrimitive(strength))
                                        put("feather", kotlinx.serialization.json.JsonPrimitive(0))
                                    })
                                }
                                strokes.clear(); mode = Mode.None
                            })
                        }
                    }
                }
            }
        },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when (val s = state) {
                Load.Loading -> LoadingState(Modifier.fillMaxSize(), label = "Loading photo")
                is Load.Err -> ErrorState(s.message, onRetry = { attempt++ })
                is Load.Ok -> bmp?.let { b ->
                    EditCanvas(b, mode, crop, { crop = it }, if (mode == Mode.Adjust) GalleryLogic.adjustMatrix(brightness, contrast, saturation) else null,
                        strokes, brush)
                }
            }
            busy?.let { label ->
                Column(Modifier.fillMaxWidth().align(Alignment.TopCenter)) {
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    Text(label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(Space.sm))
                }
            }
        }
    }
    if (tools) {
        ActionSheet("AI tools", TOOLS.map { t ->
            SheetAction(t.label, FileIcons.Sparkle) {
                runTool(t.busy) { src ->
                    api.imageTool(t.path, b64(src), kotlinx.serialization.json.JsonObject(t.extra.mapValues { (_, v) ->
                        when (v) { is Number -> kotlinx.serialization.json.JsonPrimitive(v); else -> kotlinx.serialization.json.JsonPrimitive(v.toString()) }
                    }))
                }
            }
        } + listOf(
            SheetAction("Style transfer…", FileIcons.Sparkle) { styleDialog = true },
            SheetAction("Inpaint (paint a mask)", GalleryIcons.Brush) { strokes.clear(); mode = Mode.Inpaint },
        ), onDismiss = { tools = false })
    }
    if (styleDialog) {
        var prompt by remember { mutableStateOf("") }
        var st by remember { mutableFloatStateOf(0.6f) }
        OutisDialog(
            onDismiss = { styleDialog = false },
            title = "Style transfer",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(prompt, { prompt = it }, Modifier.fillMaxWidth(), placeholder = "e.g. watercolour, oil painting")
                    LabeledSlider("Strength", st, range = 0.1f..1f) { st = it }
                }
            },
            confirmButton = {
                PrimaryButton("Apply", enabled = prompt.isNotBlank(), small = true, onClick = {
                    styleDialog = false
                    runTool("Applying style…") { src -> api.styleTransfer(src.png(), prompt.trim(), st) }
                })
            },
            dismissButton = { GhostButton("Cancel", small = true, onClick = { styleDialog = false }) },
        )
    }
    if (leaving) {
        OutisDialog(
            onDismiss = { leaving = false },
            title = "Discard changes?",
            text = { Text("Your edits are not saved.") },
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Discard", small = true, onClick = { leaving = false; onClose() }) },
            dismissButton = { GhostButton("Keep editing", small = true, onClick = { leaving = false }) },
        )
    }
}

@Composable
private fun LabeledSlider(label: String, value: Float, range: ClosedFloatingPointRange<Float> = -100f..100f, onChange: (Float) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(end = Space.sm))
        Slider(value, onChange, valueRange = range, modifier = Modifier.weight(1f))
        Text(if (range.endInclusive <= 1f) "%.2f".format(value) else value.toInt().toString(), style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(start = Space.sm))
    }
}

/** The image fitted to the box, with the crop frame or the inpaint brush on top. */
@Composable
private fun EditCanvas(
    b: Bitmap,
    mode: Mode,
    crop: FloatArray,
    onCrop: (FloatArray) -> Unit,
    matrix: FloatArray?,
    strokes: MutableList<List<Offset>>,
    brush: Float,
) {
    val accent = MaterialTheme.colorScheme.accent
    val scrim = MaterialTheme.colorScheme.scrim.copy(alpha = 0.45f)
    val image = remember(b) { b.asImageBitmap() }
    BoxWithConstraints(Modifier.fillMaxSize().padding(Space.gutter), contentAlignment = Alignment.Center) {
        val density = LocalDensity.current
        val boxW = with(density) { maxWidth.toPx() }
        val boxH = with(density) { maxHeight.toPx() }
        val scale = minOf(boxW / b.width, boxH / b.height)
        val w = b.width * scale
        val h = b.height * scale
        val left = (boxW - w) / 2
        val top = (boxH - h) / 2
        Box(Modifier.fillMaxSize()) {
            Image(image, contentDescription = "Photo", contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize(),
                colorFilter = matrix?.let { ColorFilter.colorMatrix(ColorMatrix(it)) })
            when (mode) {
                Mode.Crop -> {
                    var drag by remember { mutableStateOf(-1) }
                    ComposeCanvas(Modifier.fillMaxSize().pointerInput(b) {
                        detectDragGestures(
                            onDragStart = { p ->
                                val corners = listOf(Offset(crop[0], crop[1]), Offset(crop[2], crop[1]), Offset(crop[0], crop[3]), Offset(crop[2], crop[3]))
                                    .map { Offset(left + it.x * w, top + it.y * h) }
                                val i = corners.indices.minByOrNull { (corners[it] - p).getDistance() } ?: -1
                                drag = if (i >= 0 && (corners[i] - p).getDistance() < 120f) i else 4
                            },
                            onDragEnd = { drag = -1 },
                        ) { change, delta ->
                            change.consume()
                            val dx = delta.x / w; val dy = delta.y / h
                            val c = crop.copyOf()
                            when (drag) {
                                0 -> { c[0] += dx; c[1] += dy }
                                1 -> { c[2] += dx; c[1] += dy }
                                2 -> { c[0] += dx; c[3] += dy }
                                3 -> { c[2] += dx; c[3] += dy }
                                4 -> {
                                    val mx = dx.coerceIn(-c[0], 1 - c[2]); val my = dy.coerceIn(-c[1], 1 - c[3])
                                    c[0] += mx; c[2] += mx; c[1] += my; c[3] += my
                                }
                            }
                            for (k in 0..3) c[k] = c[k].coerceIn(0f, 1f)
                            if (c[2] - c[0] > 0.05f && c[3] - c[1] > 0.05f) onCrop(c)
                        }
                    }) {
                        val r0 = Offset(left + crop[0] * w, top + crop[1] * h)
                        val sz = Size((crop[2] - crop[0]) * w, (crop[3] - crop[1]) * h)
                        val shade = scrim
                        drawRect(shade, Offset(left, top), Size(w, r0.y - top))
                        drawRect(shade, Offset(left, r0.y + sz.height), Size(w, top + h - r0.y - sz.height))
                        drawRect(shade, Offset(left, r0.y), Size(r0.x - left, sz.height))
                        drawRect(shade, Offset(r0.x + sz.width, r0.y), Size(left + w - r0.x - sz.width, sz.height))
                        drawRect(accent, r0, sz, style = Stroke(width = 3f))
                        listOf(r0, Offset(r0.x + sz.width, r0.y), Offset(r0.x, r0.y + sz.height), Offset(r0.x + sz.width, r0.y + sz.height))
                            .forEach { drawCircle(accent, 14f, it) }
                    }
                }
                Mode.Inpaint -> {
                    var current by remember { mutableStateOf<List<Offset>>(emptyList()) }
                    fun toImg(p: Offset) = Offset(((p.x - left) / scale).coerceIn(0f, b.width.toFloat()), ((p.y - top) / scale).coerceIn(0f, b.height.toFloat()))
                    ComposeCanvas(Modifier.fillMaxSize().pointerInput(b) {
                        detectDragGestures(
                            onDragStart = { p -> current = listOf(toImg(p)) },
                            onDragEnd = { if (current.isNotEmpty()) strokes.add(current); current = emptyList() },
                            onDragCancel = { current = emptyList() },
                        ) { change, _ -> change.consume(); current = current + toImg(change.position) }
                    }) {
                        val paintColor = accent.copy(alpha = 0.45f)
                        (strokes + listOf(current)).forEach { s ->
                            for (i in s.indices) {
                                val p = Offset(left + s[i].x * scale, top + s[i].y * scale)
                                if (i == 0) drawCircle(paintColor, brush * scale / 2, p)
                                else drawLine(paintColor, Offset(left + s[i - 1].x * scale, top + s[i - 1].y * scale), p, strokeWidth = brush * scale,
                                    cap = androidx.compose.ui.graphics.StrokeCap.Round)
                            }
                        }
                    }
                }
                else -> Unit
            }
        }
    }
}
