package dev.outis.app.core.ui

import dev.outis.app.core.network.decode
import android.content.Context
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import coil3.compose.SubcomposeAsyncImage
import coil3.ImageLoader
import coil3.decode.DataSource
import coil3.decode.ImageSource
import coil3.disk.DiskCache
import coil3.fetch.FetchResult
import coil3.fetch.Fetcher
import coil3.fetch.SourceFetchResult
import coil3.key.Keyer
import coil3.request.Options
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import io.ktor.client.statement.bodyAsBytes
import io.ktor.http.HttpHeaders
import io.ktor.http.contentType
import okio.Buffer
import okio.Path.Companion.toPath

/**
 * An image behind Outis auth: [path] (server-relative, e.g. `/api/vault/gallery/image/12`) plus
 * query [params]. Fetched through [OutisApi.get], so the device token and 401 handling apply;
 * HttpCore is untouched. Cached by [key]; [version] (the item's updated / modified stamp) busts the
 * cache after an edit.
 */
data class AuthImage(val path: String, val params: Map<String, String> = emptyMap(), val version: String? = null) {
    val key: String get() = buildString {
        append(path)
        params.toSortedMap().forEach { (k, v) -> append('&').append(k).append('=').append(v) }
        version?.let { append("#").append(it) }
    }
}

/**
 * Disk-cache rules for [AuthImage]. Versioned: kept until evicted (an edit changes the version, so
 * the key). Unversioned (chat / Notes images by URL): only as long as the server's
 * `Cache-Control: max-age` allows (vault files 300 s); no max-age, `no-store` or `no-cache` = not stored,
 * so an image edited in place is never older than the server itself permits.
 */
object ImageDiskPolicy {
    const val MAX_BYTES = 64L * 1024 * 1024

    data class Meta(val storedAtMs: Long, val maxAgeS: Long?, val mime: String?)

    /** `max-age` seconds of a Cache-Control value; null when absent or caching is refused. */
    fun maxAge(cacheControl: String?): Long? {
        val parts = cacheControl?.split(',')?.map { it.trim().lowercase() } ?: return null
        if (parts.any { it == "no-store" || it == "no-cache" }) return null
        return parts.firstOrNull { it.startsWith("max-age=") }?.substringAfter('=')?.trim()?.toLongOrNull()?.takeIf { it > 0 }
    }

    fun store(versioned: Boolean, maxAgeS: Long?): Boolean = versioned || maxAgeS != null

    fun fresh(versioned: Boolean, meta: Meta, nowMs: Long): Boolean =
        versioned || (meta.maxAgeS != null && nowMs - meta.storedAtMs in 0 until meta.maxAgeS * 1000)

    fun encode(m: Meta): String = "${m.storedAtMs}\n${m.maxAgeS ?: -1}\n${m.mime.orEmpty()}"

    fun decode(text: String): Meta? {
        val l = text.split('\n')
        val at = l.getOrNull(0)?.toLongOrNull() ?: return null
        val age = l.getOrNull(1)?.toLongOrNull()?.takeIf { it > 0 }
        return Meta(at, age, l.getOrNull(2)?.ifBlank { null })
    }
}

private class AuthImageFetcher(
    private val data: AuthImage,
    private val options: Options,
    private val api: OutisApi,
    private val disk: DiskCache?,
) : Fetcher {
    override suspend fun fetch(): FetchResult {
        val versioned = data.version != null
        val key = data.key
        if (disk != null && options.diskCachePolicy.readEnabled) {
            fromDisk(disk, key, versioned)?.let { return it }
        }
        val resp = api.get(data.path, data.params)
        val bytes = resp.bodyAsBytes()
        val mime = resp.contentType()?.let { "${it.contentType}/${it.contentSubtype}" }
        val maxAge = ImageDiskPolicy.maxAge(resp.headers[HttpHeaders.CacheControl])
        if (disk != null && options.diskCachePolicy.writeEnabled && ImageDiskPolicy.store(versioned, maxAge)) {
            toDisk(disk, key, bytes, ImageDiskPolicy.Meta(System.currentTimeMillis(), maxAge, mime))
        }
        return SourceFetchResult(
            source = ImageSource(Buffer().write(bytes), options.fileSystem),
            mimeType = mime,
            dataSource = DataSource.NETWORK,
        )
    }

    private fun fromDisk(disk: DiskCache, key: String, versioned: Boolean): FetchResult? {
        val snap = attempt { disk.openSnapshot(key) }.getOrNull() ?: return null
        val meta = attempt { disk.fileSystem.read(snap.metadata) { readUtf8() } }.getOrNull()?.let(ImageDiskPolicy::decode)
        if (meta == null || !ImageDiskPolicy.fresh(versioned, meta, System.currentTimeMillis())) {
            snap.close()
            return null
        }
        return SourceFetchResult(
            source = ImageSource(snap.data, disk.fileSystem, diskCacheKey = key, closeable = snap),
            mimeType = meta.mime,
            dataSource = DataSource.DISK,
        )
    }

    private fun toDisk(disk: DiskCache, key: String, bytes: ByteArray, meta: ImageDiskPolicy.Meta) {
        val ed = attempt { disk.openEditor(key) }.getOrNull() ?: return
        try {
            disk.fileSystem.write(ed.data) { write(bytes) }
            disk.fileSystem.write(ed.metadata) { writeUtf8(ImageDiskPolicy.encode(meta)) }
            ed.commit()
        } catch (e: Exception) {
            attempt { ed.abort() }
        }
    }

    class Factory(private val api: OutisApi) : Fetcher.Factory<AuthImage> {
        override fun create(data: AuthImage, options: Options, imageLoader: ImageLoader): Fetcher =
            AuthImageFetcher(data, options, api, imageLoader.diskCache)
    }
}

private class AuthImageKeyer : Keyer<AuthImage> {
    override fun key(data: AuthImage, options: Options): String = data.key
}

/**
 * The one authenticated Coil loader per process: Gallery, Workspace, Library, Projects, chat
 * images and Notes images all load through it (memory and disk cache shared, device token on every fetch).
 */
object AuthImages {
    @Volatile private var loader: ImageLoader? = null

    fun loader(context: Context, api: OutisApi): ImageLoader =
        loader ?: synchronized(this) {
            loader ?: ImageLoader.Builder(context.applicationContext)
                .components {
                    add(AuthImageFetcher.Factory(api))
                    add(AuthImageKeyer())
                    add(dev.outis.app.feature.gallery.AnimatedImages.Factory())
                }
                .diskCache {
                    DiskCache.Builder()
                        .directory(context.applicationContext.cacheDir.resolve("auth_images").absolutePath.toPath())
                        .maxSizeBytes(ImageDiskPolicy.MAX_BYTES)
                        .build()
                }
                .build()
                .also { loader = it }
        }

    fun loader(context: Context, container: AppContainer): ImageLoader = loader(context, container.api)

    /**
     * What to give Coil for an image URL found in content: a same-server URL (relative `/api/...`
     * or absolute on [baseUrl]) becomes an [AuthImage] (path + query), a `data:` URI stays a string,
     * another host is null (never fetched with the device token).
     */
    fun model(url: String, baseUrl: String?): Any? {
        val u = url.trim()
        if (u.startsWith("data:")) return u
        val base = baseUrl?.trimEnd('/')
        val rel = when {
            base != null && u.startsWith("$base/") -> u.removePrefix(base)
            u.startsWith("/") && !u.startsWith("//") -> u
            else -> return null
        }
        val path = rel.substringBefore('#').substringBefore('?')
        val query = rel.substringBefore('#').substringAfter('?', "")
        val params = if (query.isEmpty()) emptyMap() else query.split('&').filter(String::isNotEmpty).associate {
            java.net.URLDecoder.decode(it.substringBefore('='), "UTF-8") to java.net.URLDecoder.decode(it.substringAfter('=', ""), "UTF-8")
        }
        if (path == "/api/vault/file" && params["path"].orEmpty().lowercase().endsWith(".svg") && "thumb" !in params) {
            return AuthImage(path, params + ("thumb" to "1"))
        }
        return AuthImage(path, params)
    }
}

@Composable
fun rememberAuthImageLoader(container: AppContainer): ImageLoader = rememberAuthImageLoader(container.api)

@Composable
fun rememberAuthImageLoader(api: OutisApi): ImageLoader {
    val context = LocalContext.current
    return remember(api) { AuthImages.loader(context, api) }
}

/**
 * A server image by URL (chat answers, Notes pages, attachments) through [AuthImages]: a spinner
 * while loading, "Image not available" on failure or for another host.
 */
@Composable
fun ServerImage(
    api: OutisApi,
    url: String,
    description: String?,
    modifier: Modifier = Modifier,
    contentScale: ContentScale = ContentScale.Fit,
    baseUrl: String? = null,
    /** Play an animated WebP / GIF / APNG; off = the first frame. */
    animate: Boolean = false,
    /** Shown instead of "Image not available". */
    fallback: (@Composable () -> Unit)? = null,
) {
    val base by produceState(baseUrl, api, baseUrl) { if (value == null) value = api.baseUrlNow() }
    val context = LocalContext.current
    val model = remember(url, base, animate) {
        AuthImages.model(url, base)?.let { m ->
            if (animate && m is AuthImage) dev.outis.app.feature.gallery.AnimatedImages.request(context, m) else m
        }
    }
    if (model == null) {
        Text("Image not available", modifier.padding(8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
        return
    }
    SubcomposeAsyncImage(
        model = model, contentDescription = description, imageLoader = rememberAuthImageLoader(api),
        modifier = modifier, contentScale = contentScale,
        loading = { Box(Modifier.heightIn(min = 48.dp).fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator(Modifier.size(20.dp)) } },
        error = {
            if (fallback != null) fallback()
            else Text("Image not available", Modifier.padding(8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall)
        },
    )
}
