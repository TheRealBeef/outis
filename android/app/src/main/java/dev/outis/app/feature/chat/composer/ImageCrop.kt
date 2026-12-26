package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream

/** A crop box in fractions of the image (static/js/chat/fileHandler.js `_openMobileCropper` `crop`). */
data class CropBox(val x: Float = 0.08f, val y: Float = 0.08f, val w: Float = 0.84f, val h: Float = 0.84f)

/** The cropper's box rules, from chat/fileHandler.js `clampCrop` (smallest side 12 %, always inside the image). */
object CropMath {
    const val MIN = 0.12f

    fun clamp(b: CropBox): CropBox {
        val w = b.w.coerceIn(MIN, 1f)
        val h = b.h.coerceIn(MIN, 1f)
        return CropBox(b.x.coerceIn(0f, 1f - w), b.y.coerceIn(0f, 1f - h), w, h)
    }

    /** Drag inside the box: move it by (dx, dy) fractions. */
    fun move(b: CropBox, dx: Float, dy: Float): CropBox = clamp(b.copy(x = b.x + dx, y = b.y + dy))

    /** Drag the bottom-right handle: resize, the top-left corner stays. */
    fun resize(b: CropBox, dx: Float, dy: Float): CropBox =
        clamp(b.copy(w = (b.w + dx).coerceAtMost(1f - b.x), h = (b.h + dy).coerceAtMost(1f - b.y)))

    /** The box in pixels of a [width] x [height] image: (left, top, width, height), at least 1 px. */
    fun pixels(b: CropBox, width: Int, height: Int): IntArray {
        val l = (b.x * width).toInt().coerceIn(0, width - 1)
        val t = (b.y * height).toInt().coerceIn(0, height - 1)
        val w = (b.w * width).toInt().coerceIn(1, width - l)
        val h = (b.h * height).toInt().coerceIn(1, height - t)
        return intArrayOf(l, t, w, h)
    }
}

private const val MAX_SIDE = 2048

private fun loadBitmap(ctx: Context, uri: Uri): Bitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    ctx.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / sample > MAX_SIDE) sample *= 2
    val opts = BitmapFactory.Options().apply { inSampleSize = sample }
    return ctx.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
}

private fun rotate(b: Bitmap): Bitmap = Bitmap.createBitmap(b, 0, 0, b.width, b.height, Matrix().apply { postRotate(90f) }, true)

/**
 * The image cropper of an image chip (the web's phone cropper, chat/fileHandler.js `_openMobileCropper`):
 * drag the box to move it, drag its corner handle to resize; Rotate turns the image clockwise; Original keeps
 * the upload as it is; Use crop uploads the cropped image in its place.
 */
@Composable
internal fun CropSheet(source: Uri, name: String, onDismiss: () -> Unit, onResult: (String, String, ByteArray) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var bitmap by remember { mutableStateOf<Bitmap?>(null) }
    var failed by remember { mutableStateOf(false) }
    var box by remember { mutableStateOf(CropBox()) }
    var rotated by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(source) {
        val b = withContext(Dispatchers.IO) { attempt { loadBitmap(ctx, source) }.getOrNull() }
        if (b == null) failed = true else bitmap = b
    }
    val c = MaterialTheme.colorScheme
    OutisSheet(onDismiss = onDismiss, title = "Crop image", icon = ComposerIcons.Image, subtitle = name) {
        val bmp = bitmap
        when {
            failed -> ErrorState("Could not open the image.", onRetry = null)
            bmp == null -> LoadingState()
            else -> {
                Box(Modifier.fillMaxWidth().padding(horizontal = Space.gutter).heightIn(max = 420.dp), contentAlignment = Alignment.Center) {
                    val ratio = bmp.width.toFloat() / bmp.height
                    Box(Modifier.aspectRatio(ratio, matchHeightConstraintsFirst = ratio < 1f)) {
                        Image(bmp.asImageBitmap(), contentDescription = name, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
                        Canvas(
                            Modifier.fillMaxSize()
                                .semantics { contentDescription = "Crop box: drag to move, drag the corner to resize" }
                                .pointerInput(bmp) {
                                    var resizing = false
                                    detectDragGestures(
                                        onDragStart = { at ->
                                            val hx = (box.x + box.w) * size.width
                                            val hy = (box.y + box.h) * size.height
                                            resizing = Offset(hx, hy).minus(at).getDistance() < 48.dp.toPx()
                                        },
                                    ) { change, drag ->
                                        change.consume()
                                        val dx = drag.x / size.width
                                        val dy = drag.y / size.height
                                        box = if (resizing) CropMath.resize(box, dx, dy) else CropMath.move(box, dx, dy)
                                    }
                                },
                        ) {
                            val l = box.x * size.width
                            val t = box.y * size.height
                            val w = box.w * size.width
                            val h = box.h * size.height
                            val shade = c.background.copy(alpha = 0.6f)
                            drawRect(shade, Offset(0f, 0f), Size(size.width, t))
                            drawRect(shade, Offset(0f, t + h), Size(size.width, size.height - t - h))
                            drawRect(shade, Offset(0f, t), Size(l, h))
                            drawRect(shade, Offset(l + w, t), Size(size.width - l - w, h))
                            drawRect(c.primary, Offset(l, t), Size(w, h), style = Stroke(2.dp.toPx()))
                            drawCircle(c.primary, 9.dp.toPx(), Offset(l + w, t + h))
                        }
                    }
                }
                Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
                    GhostButton("Original", small = true, onClick = onDismiss)
                    GhostButton("Rotate", small = true, onClick = { bitmap = rotate(bmp); rotated = true; box = CropBox() })
                    PrimaryButton("Use crop", small = true, loading = busy, onClick = {
                        busy = true
                        scope.launch {
                            val png = name.lowercase().endsWith(".png")
                            val bytes = withContext(Dispatchers.Default) {
                                val (l, t, w, h) = CropMath.pixels(box, bmp.width, bmp.height).let { listOf(it[0], it[1], it[2], it[3]) }
                                val out = Bitmap.createBitmap(bmp, l, t, w, h)
                                ByteArrayOutputStream().use { s ->
                                    out.compress(if (png) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG, 90, s)
                                    s.toByteArray()
                                }
                            }
                            val outName = if (png) name else name.substringBeforeLast('.', name) + ".jpg"
                            busy = false
                            onResult(outName, if (png) "image/png" else "image/jpeg", bytes)
                        }
                    })
                }
            }
        }
    }
}
