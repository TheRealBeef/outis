package dev.outis.app.feature.chat.render

import dev.outis.app.core.ui.attempt
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Build
import android.provider.MediaStore
import androidx.compose.runtime.staticCompositionLocalOf
import dev.outis.app.core.network.OutisApi
import io.ktor.client.statement.readRawBytes
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.ConcurrentHashMap

/** What chat rendering needs from the app: the API (authed image loads) and the server base URL (WebViews, links). */
class ChatEnv(val api: OutisApi?, val baseUrl: String?, val sessionId: String? = null) {
    fun absolute(url: String): String = when {
        url.startsWith("http://") || url.startsWith("https://") || url.startsWith("data:") -> url
        baseUrl != null -> baseUrl.trimEnd('/') + "/" + url.trimStart('/')
        else -> url
    }

    /**
     * Bytes of a server image with the device auth headers (Save / Share); relative `/api/...` paths
     * and absolute same-server URLs. Display goes through core/ui/AuthImages.kt.
     */
    suspend fun imageBytes(url: String): ByteArray? {
        cache[url]?.let { return it }
        val a = api ?: return null
        val base = baseUrl?.trimEnd('/')
        val path = when {
            base != null && url.startsWith(base) -> url.removePrefix(base)
            url.startsWith("/") -> url
            else -> return null
        }
        val bytes = attempt { a.get(path).readRawBytes() }.getOrNull() ?: return null
        if (bytes.size < 4_000_000) cache[url] = bytes
        return bytes
    }

    /** First bytes of a server image (animated / SVG sniffing, ChatImageKind); null when not fetchable. */
    suspend fun imageHead(url: String): ByteArray? {
        val a = api ?: return null
        val base = baseUrl?.trimEnd('/')
        val path = when {
            base != null && url.startsWith(base) -> url.removePrefix(base)
            url.startsWith("/") -> url
            else -> return null
        }
        return attempt { a.head(path) }.getOrNull()
    }

    companion object {
        private val cache = ConcurrentHashMap<String, ByteArray>()
    }
}

val LocalChatEnv = staticCompositionLocalOf { ChatEnv(null, null) }

/** Saves an image into Pictures/Outis (API 29+, no permission needed). Returns the content Uri or null. */
fun saveImageToGallery(context: Context, bytes: ByteArray, name: String): android.net.Uri? {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
    val values = ContentValues().apply {
        put(MediaStore.Images.Media.DISPLAY_NAME, name)
        put(MediaStore.Images.Media.MIME_TYPE, sniffMime(bytes))
        put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Outis")
    }
    val resolver = context.contentResolver
    val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: return null
    return attempt {
        resolver.openOutputStream(uri)?.use { it.write(bytes) }
        uri
    }.getOrNull()
}

fun shareImage(context: Context, bytes: ByteArray, name: String) {
    val uri = saveImageToGallery(context, bytes, name) ?: return
    val send = Intent(Intent.ACTION_SEND).apply {
        type = sniffMime(bytes)
        putExtra(Intent.EXTRA_STREAM, uri)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    attempt { context.startActivity(Intent.createChooser(send, "Share image").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

fun sniffMime(b: ByteArray): String = when {
    b.size > 3 && b[0] == 0x89.toByte() && b[1] == 'P'.code.toByte() -> "image/png"
    b.size > 2 && b[0] == 0xFF.toByte() && b[1] == 0xD8.toByte() -> "image/jpeg"
    b.size > 12 && String(b, 8, 4, Charsets.US_ASCII) == "WEBP" -> "image/webp"
    b.size > 3 && String(b, 0, 3, Charsets.US_ASCII) == "GIF" -> "image/gif"
    else -> "image/png"
}
