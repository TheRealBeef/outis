package dev.outis.app.feature.chat.render

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PagerState
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.AuthImage
import dev.outis.app.core.ui.AuthImages
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.ServerImage
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.gallery.CachedVideo
import dev.outis.app.feature.gallery.ZoomImage
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.net.URLEncoder

/** One picture / video / audio by reference: a workspace path, `gallery:<id>` or `wiki:<path>`. */
data class MediaItem(val ref: String, val name: String) {
    val kind: String get() = ChatMedia.kindOf(ref)
}

/**
 * Media by reference in a chat (static/js/ui/widgets/mediaRefs.js): `![caption](/workspace/...)` in an answer,
 * consecutive ones = one set, and the files a tool returned. Served by GET /api/workspace/files/media.
 */
object ChatMedia {
    private val exts = mapOf(
        "image" to setOf("png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "avif"),
        "video" to setOf("mp4", "m4v", "mov", "webm", "mkv"),
        "audio" to setOf("mp3", "m4a", "ogg", "oga", "opus", "wav", "flac"),
    )
    private const val REF = """(?:(?:sandbox:)?/workspace/|(?:gallery|wiki):)[^\n<>()]*(?:\([^\n<>()]*\)[^\n<>()]*)*"""
    private const val ANY = """!\[[^\]\n]*\]\(\s*<?$REF>?\s*\)"""
    private val one = Regex("""!\[([^\]\n]*)\]\(\s*<?($REF)>?\s*\)""", RegexOption.IGNORE_CASE)
    private val run = Regex("""$ANY(?:[ \t]*\n?[ \t]*\n?[ \t]*$ANY)*""", RegexOption.IGNORE_CASE)
    private val hint = Regex("""\]\(\s*<?(?:(?:sandbox:)?/workspace/|gallery:|wiki:)""", RegexOption.IGNORE_CASE)

    fun present(md: String): Boolean = md.contains("![") && hint.containsMatchIn(md)

    fun runs(md: String): Sequence<Pair<IntRange, List<MediaItem>>> = run.findAll(md).map { r ->
        r.range to one.findAll(r.value).map { MediaItem(it.groupValues[2].trim(), it.groupValues[1].trim()) }.toList()
    }

    /** "" = not shown here; a gallery id has no name, so a picture until its first bytes say otherwise. */
    fun kindOf(ref: String): String {
        if (ref.startsWith("gallery:", ignoreCase = true)) return "image"
        val ext = ref.substringAfterLast('/').substringAfterLast('.', "").lowercase()
        return exts.entries.firstOrNull { ext in it.value }?.key.orEmpty()
    }

    fun ofTool(ev: JsonObject): List<MediaItem> = (ev["media"] as? JsonArray).orEmpty().mapNotNull { m ->
        val o = m as? JsonObject ?: return@mapNotNull null
        val path = (o["path"] as? JsonPrimitive)?.contentOrNull?.takeIf { kindOf(it).isNotEmpty() } ?: return@mapNotNull null
        MediaItem(path, (o["name"] as? JsonPrimitive)?.contentOrNull ?: path.substringAfterLast('/'))
    }

    fun url(ref: String, sessionId: String?): String = "/api/workspace/files/media?ref=" + URLEncoder.encode(ref, "UTF-8") +
        (sessionId?.takeIf { it.isNotBlank() }?.let { "&session_id=" + URLEncoder.encode(it, "UTF-8") } ?: "")

    /** MP4 / MOV (`ftyp`) or WebM / MKV (EBML) by the first bytes. */
    fun isVideo(head: ByteArray?): Boolean = head != null && head.size >= 12 &&
        ((head.decodeToString(4, 8) == "ftyp" && !head.decodeToString(8, 12).startsWith("avi")) ||
            (head[0] == 0x1A.toByte() && head[1] == 0x45.toByte() && head[2] == 0xDF.toByte()))
}

@Composable
private fun mediaKind(item: MediaItem, url: String): String {
    val env = LocalChatEnv.current
    if (!item.ref.startsWith("gallery:", ignoreCase = true)) return item.kind
    val kind by produceState(item.kind, url) { if (ChatMedia.isVideo(env.imageHead(url))) value = "video" }
    return kind
}

/** One item fills the width; several = a strip. A tap opens the set full screen, swipe to flip. */
@Composable
fun MediaSet(items: List<MediaItem>) {
    if (items.isEmpty()) return
    var open by remember(items) { mutableStateOf<Int?>(null) }
    if (items.size == 1) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            MediaTile(items[0], Modifier.fillMaxWidth().heightIn(max = 360.dp)) { open = 0 }
            items[0].name.takeIf { it.isNotBlank() }?.let { Text(it, style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
        }
    } else {
        LazyRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            itemsIndexed(items) { i, item -> MediaTile(item, Modifier.width(220.dp).height(180.dp)) { open = i } }
        }
    }
    open?.let { MediaPager(items, it) { open = null } }
}

@Composable
private fun MediaTile(item: MediaItem, modifier: Modifier, onOpen: () -> Unit) {
    val env = LocalChatEnv.current
    val c = MaterialTheme.colorScheme
    val url = ChatMedia.url(item.ref, env.sessionId)
    val name = item.name.ifBlank { item.ref.substringAfterLast('/') }
    val kind = mediaKind(item, url)
    val api = env.api
    if (kind == "image" && api != null) {
        ServerImage(api, url, name, modifier.clip(OutisShapes.control).clickable(onClickLabel = "Open", onClick = onOpen), baseUrl = env.baseUrl)
        return
    }
    val openable = kind.isNotEmpty() && api != null
    Row(
        Modifier.clip(OutisShapes.control).background(c.card).clickable(enabled = openable, onClickLabel = "Play", onClick = onOpen).padding(Space.md),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        if (openable) Icon(OutisIcons.Play, null)
        Text(name, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun MediaPager(items: List<MediaItem>, start: Int, onDismiss: () -> Unit) {
    val env = LocalChatEnv.current
    val api = env.api ?: return
    MediaFrame(items.map { it.name.ifBlank { it.ref.substringAfterLast('/') } }, start, onDismiss) { page, pager ->
        val item = items[page]
        val url = ChatMedia.url(item.ref, env.sessionId)
        val kind = mediaKind(item, url)
        if (kind == "image") {
            (AuthImages.model(url, env.baseUrl) as? AuthImage)?.let { ZoomImage(api, it, item.name, animate = true) }
        } else if (kind.isNotEmpty()) {
            val ext = item.ref.substringAfterLast('/').substringAfterLast('.', "mp4").takeIf { it.length <= 5 } ?: "mp4"
            CachedVideo(api, url, "chat-media-${Integer.toHexString(url.hashCode())}.$ext", active = pager.settledPage == page,
                loading = if (kind == "audio") "Loading audio" else "Loading video")
        }
    }
}

/** Server pictures (url to name) in the same full-screen viewer. */
@Composable
internal fun PicturePager(api: OutisApi, pictures: List<Pair<String, String>>, start: Int, onDismiss: () -> Unit) {
    MediaFrame(pictures.map { it.second }, start, onDismiss) { page, _ ->
        val (url, name) = pictures[page]
        (AuthImages.model(url, null) as? AuthImage)?.let { ZoomImage(api, it, name, animate = true) }
    }
}

@Composable
private fun MediaFrame(names: List<String>, start: Int, onDismiss: () -> Unit, content: @Composable (Int, PagerState) -> Unit) {
    val pager = rememberPagerState(initialPage = start) { names.size }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(end = Space.md), verticalAlignment = Alignment.CenterVertically) {
                    OutisIconButton(OutisIcons.Back, "Close", onClick = onDismiss)
                    Text(names[pager.currentPage], Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.bodyMedium)
                    if (names.size > 1) Text("${pager.currentPage + 1} / ${names.size}", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                }
                HorizontalPager(pager, Modifier.weight(1f).fillMaxWidth()) { page ->
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { content(page, pager) }
                }
            }
        }
    }
}
