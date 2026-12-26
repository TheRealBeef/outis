package dev.outis.app.feature.workspace.ui

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import io.ktor.client.request.forms.ChannelProvider
import io.ktor.client.statement.bodyAsChannel
import io.ktor.client.statement.bodyAsText
import io.ktor.http.Headers
import io.ktor.http.HttpHeaders
import io.ktor.utils.io.jvm.javaio.copyTo
import io.ktor.utils.io.jvm.javaio.toByteReadChannel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File

/** FileProvider authority ([dev.outis.app.core.platform.OutisFileProvider], `cache/share/`). */
fun shareAuthority(context: Context) = dev.outis.app.core.platform.OutisFileProvider.authority(context)

/** Safe single file name for the cache (no separators, no leading dot). */
fun cacheName(name: String): String {
    val n = name.substringAfterLast('/').replace(Regex("[\\\\:*?\"<>|\\x00-\\x1f]"), "_").trimStart('.').trim()
    return n.ifEmpty { "file" }.take(120)
}

/** Downloads [path] (+[params]) into `cache/share/<name>` and returns the file. */
suspend fun downloadToCache(context: Context, api: OutisApi, path: String, params: Map<String, Any?>, name: String): File {
    val dir = File(context.cacheDir, "share").apply { mkdirs() }
    val file = File(dir, cacheName(name))
    val resp = api.get(path, params)
    withContext(Dispatchers.IO) {
        file.outputStream().use { out -> resp.bodyAsChannel().copyTo(out) }
    }
    return file
}

suspend fun downloadToUri(context: Context, api: OutisApi, path: String, params: Map<String, Any?>, target: Uri) {
    val resp = api.get(path, params)
    withContext(Dispatchers.IO) {
        context.contentResolver.openOutputStream(target)?.use { out -> resp.bodyAsChannel().copyTo(out) }
            ?: error("Could not write the file")
    }
}

/** ACTION_SEND for a cached file through the workspace FileProvider. */
fun shareFile(context: Context, file: File, mime: String) {
    val uri = FileProvider.getUriForFile(context, shareAuthority(context), file)
    val send = Intent(Intent.ACTION_SEND)
        .setType(mime)
        .putExtra(Intent.EXTRA_STREAM, uri)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    context.startActivity(Intent.createChooser(send, file.name).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

fun mimeFor(name: String): String {
    val ext = name.substringAfterLast('.', "").lowercase()
    return android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: when (ext) {
        "md" -> "text/markdown"
        else -> "application/octet-stream"
    }
}

/** A local file to upload (SAF / photo picker). */
class UploadSource(val uri: Uri, val name: String, val size: Long?, val mime: String)

fun uploadSource(context: Context, uri: Uri): UploadSource {
    val (name, size) = queryUri(context, uri)
    val mime = context.contentResolver.getType(uri) ?: mimeFor(name)
    return UploadSource(uri, name, size, mime)
}

/**
 * Multipart upload with progress, streamed from the content resolver (no full read into memory),
 * through [dev.outis.app.core.network.OutisApi.uploadForm] (device headers, 401 and error handling). [fileField] repeats once per file; [extraPerFile] adds a parallel field
 * (the workspace route's `paths`).
 */
suspend fun uploadWithProgress(
    context: Context,
    container: AppContainer,
    path: String,
    fields: Map<String, String>,
    files: List<UploadSource>,
    fileField: String,
    extraPerFile: ((UploadSource) -> Pair<String, String>)? = null,
    onProgress: (sent: Long, total: Long?) -> Unit,
): String {
    val resp = container.api.uploadForm(path, onProgress = onProgress) {
        fields.forEach { (k, v) -> append(k, v) }
        files.forEach { f ->
            val headers = Headers.build {
                append(HttpHeaders.ContentType, f.mime)
                append(HttpHeaders.ContentDisposition, "filename=\"${f.name.replace("\"", "_")}\"")
            }
            append(fileField, ChannelProvider(f.size) {
                (context.contentResolver.openInputStream(f.uri) ?: error("Cannot read ${f.name}")).toByteReadChannel()
            }, headers)
            extraPerFile?.invoke(f)?.let { (k, v) -> append(k, v) }
        }
    }
    return resp.bodyAsText()
}

/**
 * Renders a local PDF with [PdfRenderer], one page per row, at screen width.
 * The renderer is not thread safe, so pages render one at a time under a lock.
 */
@Composable
fun PdfPages(file: File, modifier: Modifier = Modifier, startPage: Int? = null) {
    val holder = remember(file) {
        attempt {
            val fd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
            fd to PdfRenderer(fd)
        }
    }
    DisposableEffect(holder) {
        onDispose { holder.getOrNull()?.let { (fd, r) -> attempt { r.close() }; attempt { fd.close() } } }
    }
    val pair = holder.getOrNull()
    if (pair == null) {
        CenterText("This PDF could not be opened: ${holder.exceptionOrNull()?.message}", modifier)
        return
    }
    val renderer = pair.second
    val lock = remember(renderer) { Mutex() }
    val width = LocalContext.current.resources.displayMetrics.widthPixels.coerceAtMost(1600)
    val list = androidx.compose.foundation.lazy.rememberLazyListState()
    LaunchedEffect(renderer, startPage) {
        startPage?.let { if (it in 1..renderer.pageCount) list.scrollToItem(it - 1) }
    }
    LazyColumn(modifier.fillMaxSize(), state = list, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(renderer.pageCount) { index ->
            var bmp by remember(index) { mutableStateOf<Bitmap?>(null) }
            var ratio by remember(index) { mutableStateOf(1.414f) }
            LaunchedEffect(index) {
                bmp = lock.withLock {
                    withContext(Dispatchers.IO) {
                        renderer.openPage(index).use { page ->
                            ratio = page.height.toFloat() / page.width.coerceAtLeast(1)
                            val h = (width * ratio).toInt().coerceAtLeast(1)
                            Bitmap.createBitmap(width, h, Bitmap.Config.ARGB_8888).also {
                                it.eraseColor(Color.WHITE)
                                page.render(it, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                            }
                        }
                    }
                }
            }
            Box(
                Modifier.fillMaxWidth().aspectRatio(1f / ratio).background(MaterialTheme.colorScheme.surfaceVariant),
                contentAlignment = Alignment.Center,
            ) {
                val b = bmp
                if (b == null) CircularProgressIndicator() else Image(b.asImageBitmap(), "Page ${index + 1}", Modifier.fillMaxSize(), contentScale = ContentScale.FillWidth)
            }
            Text("${index + 1} / ${renderer.pageCount}", style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(start = 8.dp))
        }
    }
}
