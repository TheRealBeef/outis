package dev.outis.app.feature.gallery

import dev.outis.app.core.network.parsed
import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import androidx.compose.ui.graphics.vector.ImageVector
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.widgets.uploadIds
import dev.outis.app.feature.workspace.ui.FileIcons
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.readRawBytes
import kotlinx.coroutines.delay

/** Gallery-only icons (monochrome line icons, like the rest of the app). */
object GalleryIcons {
    val Play: ImageVector get() = OutisIcons.Play
    val Pause: ImageVector get() = OutisIcons.Pause
    val Select: ImageVector get() = OutisIcons.ListChecks
    val Crop: ImageVector get() = OutisIcons.Crop
    val Flip: ImageVector get() = OutisIcons.FlipHorizontal
    val Adjust: ImageVector get() = OutisIcons.SlidersHorizontal
    val Brush: ImageVector get() = OutisIcons.Brush
    val Undo: ImageVector get() = OutisIcons.Undo
    val Copy: ImageVector get() = OutisIcons.Copy
    val Chart: ImageVector get() = OutisIcons.ChartColumn
}

fun copyText(context: Context, text: String) {
    (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Outis", text))
}

/**
 * gallery/index.js:1951 `gallery-chat-photo-btn`: a photo from a chat opens that chat; any other starts a new chat
 * with the photo attached and "Let’s discuss this photo." in the composer (nothing is sent).
 */
suspend fun discussInChat(ctx: FeatureContext, img: GalleryImage) {
    val sid = img.sessionId
    if (!sid.isNullOrBlank()) { ctx.openChat(sid); return }
    val bytes = ctx.container.api.get(img.image.path).readRawBytes()
    val name = img.filename ?: "gallery-photo.jpg"
    val resp = ctx.container.api.postMultipart(
        "/api/upload", fields = emptyMap(),
        files = listOf(OutisApi.FilePart("files", name, dev.outis.app.feature.workspace.ui.mimeFor(name).takeIf { it.startsWith("image/") || it.startsWith("video/") } ?: "image/jpeg", bytes)),
    )
    val ids = resp.parsed { uploadIds(it) }
    ctx.openChat(null)
    if (ids.isNotEmpty()) ComposerPrefill.attachments.emit(null to ids)
    ComposerPrefill.requests.emit(null to "Let’s discuss this photo.")
}

/** "Reuse in chat": a new chat with the prompt in the composer (gallery/index.js `gallery-detail-reuse-prompt`). */
suspend fun reuseInChat(ctx: FeatureContext, prompt: String) {
    ctx.openChat(null)
    ComposerPrefill.requests.emit(null to prompt)
}

/** vault/wikiGallery.js `pickPage`: search wiki pages and pick one. */
@Composable
fun PagePicker(api: GalleryApi, title: String = "Insert into wiki page", hint: String = "The image is embedded at the end of the page.", onDismiss: () -> Unit, onPick: (WikiPage) -> Unit) {
    var q by remember { mutableStateOf("") }
    var state by remember { mutableStateOf<Load<List<WikiPage>>>(Load.Loading) }
    LaunchedEffect(q) { delay(180); state = loadOf { api.searchPages(q) } }
    OutisSheet(onDismiss = onDismiss, title = title, subtitle = hint) {
        SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search pages")
        when (val s = state) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(s.message, onRetry = { state = Load.Loading; q = q.trim() + "" })
            is Load.Ok -> if (s.value.isEmpty()) EmptyState("No pages match.") else CardGroup(null) {
                s.value.forEachIndexed { i, p ->
                    ListRow(p.title.ifBlank { p.path }, subtitle = p.path.substringBeforeLast('/', "").ifBlank { null }, icon = FileIcons.Text,
                        divider = i < s.value.lastIndex, onClick = { onPick(p) })
                }
            }
        }
    }
}

/** gallery/create.js `_pickDocument`: Markdown / text documents only. */
@Composable
fun DocPicker(api: GalleryApi, onDismiss: () -> Unit, onPick: (DocRef) -> Unit) {
    var q by remember { mutableStateOf("") }
    var state by remember { mutableStateOf<Load<List<DocRef>>>(Load.Loading) }
    LaunchedEffect(q) { delay(180); state = loadOf { api.documents(q) } }
    OutisSheet(onDismiss = onDismiss, title = "Attach to document", subtitle = "The image is added at the end of the document (Markdown and text documents).") {
        SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search documents")
        when (val s = state) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(s.message, onRetry = null)
            is Load.Ok -> if (s.value.isEmpty()) EmptyState("No Markdown or text documents match.") else CardGroup(null) {
                s.value.forEachIndexed { i, d -> ListRow(d.title, icon = FileIcons.Text, divider = i < s.value.lastIndex, onClick = { onPick(d) }) }
            }
        }
    }
}
