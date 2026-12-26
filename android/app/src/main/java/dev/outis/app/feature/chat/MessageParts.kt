package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.InlineSpinner
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.chat.render.Describes
import dev.outis.app.feature.chat.render.HtmlPreviewDialog
import dev.outis.app.feature.chat.render.LocalChatEnv
import dev.outis.app.feature.chat.render.RunResult
import dev.outis.app.feature.chat.render.ToolReview
import dev.outis.app.feature.chat.render.ToolTarget
import dev.outis.app.feature.chat.render.ToolTargets
import dev.outis.app.feature.chat.render.UsedMemories
import dev.outis.app.feature.chat.render.UsedMemory
import dev.outis.app.feature.chat.render.runJavaScript
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.readRawBytes

/** The open chat's message callbacks for nested blocks (images, code, tool rows) that do not take them as a parameter. */
val LocalMessageCallbacks = compositionLocalOf<MessageCallbacks?> { null }

private val Mono12 = TextStyle(fontFamily = FiraCode, fontSize = 12.sp, lineHeight = 17.sp)

// ── context lines ───────────────────────────────────────────────

/** Collapsed context lines (chat/renderer.js:546): label · sender · preview; tap for the text and its size. */
@Composable
fun InjectedLines(lines: List<InjectedLine>) {
    if (lines.isEmpty()) return
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        lines.forEach { l ->
            var open by remember(l) { mutableStateOf(false) }
            Column(
                Modifier.fillMaxWidth().clip(OutisShapes.control).clickable { open = !open }.padding(horizontal = Space.sm, vertical = Space.xs),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(if (l.lookout) OutisIcons.Warning else EyeIcon, null, Modifier.size(12.dp), tint = c.muted)
                    Spacer(Modifier.width(Space.xs))
                    Text(
                        listOf(l.label, l.sender).filter { it.isNotBlank() }.joinToString(" · ") + " · " + l.text.replace(Regex("\\s+"), " ").trim().take(140),
                        style = OutisText.meta, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                }
                if (open) {
                    SelectionContainer { Text(l.text, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = Space.xs)) }
                    Text(l.meta, style = OutisText.meta, color = c.muted)
                }
            }
        }
    }
}

/** "Continued by itself ..." above a self-continued turn. */
@Composable
fun ContinuationLine(text: String) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(horizontal = Space.xs)) {
        Icon(OutisIcons.Refresh, null, Modifier.size(12.dp), tint = MaterialTheme.colorScheme.muted)
        Spacer(Modifier.width(Space.sm))
        Text(text, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
    }
}

/** A message sent while the agent worked ("During the turn", chat/renderer.js:509). */
@Composable
fun SteerBubble(text: String, questionAnswers: dev.outis.app.feature.projects.QuestionAnswers? = null) {
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        Column(
            Modifier.widthIn(max = 520.dp).padding(start = Space.xxl).clip(OutisShapes.card).background(c.background)
                .border(Borders.width, c.border, OutisShapes.card).padding(Space.md),
            verticalArrangement = Arrangement.spacedBy(Space.xs),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("You", style = MaterialTheme.typography.titleSmall)
                dev.outis.app.core.ui.components.Badge("During the turn", tone = dev.outis.app.core.ui.components.BadgeTone.Neutral)
            }
            if (questionAnswers != null) dev.outis.app.feature.projects.QuestionAnswersBody(questionAnswers)
            else Text(text, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

// ── sources, memories ───────────────────────────────────────────

/** "N Web sources" / "N Research sources" box, collapsed (chat/renderer.js:2018 buildSourcesBox). */
@Composable
fun SourcesBox(label: String, sources: List<Source>, findings: Boolean = false) {
    if (sources.isEmpty()) return
    var open by rememberSaveable(label, sources.size) { mutableStateOf(false) }
    val uri = LocalUriHandler.current
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().clip(OutisShapes.control).border(Borders.width, c.border, OutisShapes.control)) {
        Row(
            Modifier.fillMaxWidth().clickable { open = !open }.padding(horizontal = Space.md, vertical = Space.sm),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(if (findings) FindingsIcon else MsgIcons.Globe, null, Modifier.size(14.dp), tint = c.muted)
            Spacer(Modifier.width(Space.sm))
            Text(if (findings) "${sources.size} Raw collected findings" else "${sources.size} $label", style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
            Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(Dimens.iconSmall), tint = c.muted)
        }
        if (open) {
            HorizontalDivider(thickness = Borders.width, color = c.divider)
            sources.forEachIndexed { i, s ->
                Column(
                    Modifier.fillMaxWidth().clickable(enabled = s.url != null) { s.url?.let { attempt { uri.openUri(it) } } }
                        .padding(horizontal = Space.md, vertical = Space.xs),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("${i + 1}", style = OutisText.badge, color = c.muted, modifier = Modifier.width(Space.xl))
                        Text(s.title, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                        Spacer(Modifier.width(Space.sm))
                        Text(s.domain, style = OutisText.meta, color = c.muted, maxLines = 1)
                    }
                    if (findings) s.summary?.takeIf { it.isNotBlank() }?.let {
                        Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.padding(start = Space.xl))
                    }
                }
            }
        }
    }
}

/** "N pinned, M recalled" (chat/renderer.js:2893); the sheet lists them, a row opens Memory. */
@Composable
fun MemoriesPill(list: List<UsedMemory>, onOpenMemory: () -> Unit) {
    if (list.isEmpty()) return
    var open by remember { mutableStateOf(false) }
    Pill(UsedMemories.label(list), icon = MemoryIcon, variant = PillVariant.Input, onClick = { open = true })
    if (open) {
        OutisSheet(onDismiss = { open = false }, title = "Memories used", icon = MemoryIcon, fullHeight = false) {
            CardGroup(null) {
                list.forEachIndexed { i, m ->
                    ListRow(
                        m.text, subtitle = if (m.type == "profile") "Profile" else "Recalled", subtitleLines = 1,
                        icon = if (m.type == "profile") OutisIcons.Check else OutisIcons.Refresh,
                        divider = i < list.lastIndex, onClick = { open = false; onOpenMemory() },
                    )
                }
            }
        }
    }
}

// ── attachments ─────────────────────────────────────────────────

private fun sizeLabel(bytes: Long): String = when {
    bytes < 1024 -> "$bytes B"
    bytes < 1_048_576 -> "%.1f KB".format(java.util.Locale.ROOT, bytes / 1024.0)
    else -> "%.1f MB".format(java.util.Locale.ROOT, bytes / 1_048_576.0)
}

/** A sent file (chat/renderer.js:1011 "Non-image file card"): icon, "Upload", name, size; tap opens it on the phone. */
@Composable
fun AttachmentCard(a: Attachment) {
    val env = LocalChatEnv.current
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val cb = LocalMessageCallbacks.current
    var busy by remember { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    Row(
        Modifier.clip(OutisShapes.control).border(Borders.width, c.border, OutisShapes.control)
            .clickable(enabled = a.id != null && !busy) {
                val api = env.api ?: return@clickable
                val id = a.id ?: return@clickable
                busy = true
                scope.launch {
                    try {
                        openFileOnPhone(ctx, ChatExtrasApi(api).uploadBytes(id), a.name, a.mime)
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        cb?.onSnack?.invoke("Could not open ${a.name}: ${e.userText()}", null, null)
                    } finally {
                        busy = false
                    }
                }
            }
            .padding(horizontal = Space.sm, vertical = Space.xs),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (busy) InlineSpinner() else Icon(MsgIcons.Attach, null, Modifier.size(14.dp), tint = c.muted)
        Spacer(Modifier.width(Space.xs))
        Text("Upload", style = OutisText.badge, color = c.muted)
        Spacer(Modifier.width(Space.xs))
        Text(a.name, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.widthIn(max = 200.dp))
        a.size?.let {
            Spacer(Modifier.width(Space.xs))
            Text(sizeLabel(it), style = OutisText.meta, color = c.muted)
        }
    }
}

/** Writes [bytes] to the share cache and opens it with the phone's viewer (FileProvider `${applicationId}.files`). */
fun openFileOnPhone(ctx: android.content.Context, bytes: ByteArray, name: String, mime: String?) {
    val dir = java.io.File(ctx.cacheDir, "share").apply { mkdirs() }
    val safe = name.replace(Regex("[^A-Za-z0-9._ -]"), "_").ifBlank { "file" }
    val f = java.io.File(dir, safe)
    f.writeBytes(bytes)
    val uri = androidx.core.content.FileProvider.getUriForFile(ctx, dev.outis.app.core.platform.OutisFileProvider.authority(ctx), f)
    val type = mime?.takeIf { it.isNotBlank() } ?: android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(safe.substringAfterLast('.', "").lowercase()) ?: "application/octet-stream"
    val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
    ctx.startActivity(Intent.createChooser(view, name).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

/**
 * "Vision text" (chat/renderer.js:1128 `_openVisionEditor`): the vision model's text of an attached image, editable;
 * Save keeps it for later messages, "Regenerate message" saves and sends the message again.
 */
@Composable
fun VisionEditorSheet(a: Attachment, onRegenerate: (() -> Unit)?, onDismiss: () -> Unit) {
    val env = LocalChatEnv.current
    val scope = rememberCoroutineScope()
    val cb = LocalMessageCallbacks.current
    var text by remember(a.id) { mutableStateOf<String?>(null) }
    var error by remember(a.id) { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    LaunchedEffect(a.id) {
        val api = env.api ?: return@LaunchedEffect
        attempt { ChatExtrasApi(api).visionText(a.id!!) }.onSuccess { text = it }.onFailure { error = "Could not read the vision text: ${it.userText()}" }
    }
    fun save(then: () -> Unit) {
        val api = env.api ?: return
        val t = text ?: return
        saving = true
        scope.launch {
            try {
                ChatExtrasApi(api).saveVisionText(a.id!!, t)
                then()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                cb?.onSnack?.invoke("Failed to save OCR text", null, null)
            } finally {
                saving = false
            }
        }
    }
    OutisSheet(onDismiss = onDismiss, title = "Vision text", icon = EyeIcon) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("Edit text and save, new chats will have the new context. Regenerate or continue from there.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            a.visionModel?.let { Text("Vision: " + it.substringAfterLast('/'), style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            when {
                error != null -> Text(error!!, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                text == null -> dev.outis.app.core.ui.components.LoadingState()
                else -> OutisTextField(text!!, { text = it }, Modifier.fillMaxWidth(), singleLine = false, minLines = 6)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Close", onClick = onDismiss, small = true)
                PrimaryButton("Save", enabled = text != null && !saving, small = true, onClick = { save { cb?.onSnack?.invoke("Saved", null, null); onDismiss() } })
                if (onRegenerate != null) PrimaryButton("Regenerate message", enabled = text != null && !saving, small = true, icon = OutisIcons.Refresh, onClick = { save { onDismiss(); onRegenerate() } })
            }
        }
    }
}

// ── tools ───────────────────────────────────────────────────────

/** The tool row's link to the item it touched (chat/renderer.js renderToolIcon / getToolActionTarget). */
@Composable
fun ToolTargetButton(target: ToolTarget) {
    val uri = LocalUriHandler.current
    OutisIconButton(
        if (target.external) OutisIcons.OpenExternal else OutisIcons.ChevronRight, target.title,
        onClick = { attempt { uri.openUri(target.href) } },
        size = Dimens.controlSmall, tint = MaterialTheme.colorScheme.primary,
    )
}

/**
 * Tool details: the plain-words call and its links, what came back (lines, links), the review panel, a
 * screenshot, a bulk run's Undo, then the raw input / diff / output (chat/renderer.js `toolDescribeParts`,
 * `toolReviewHtml`, `_historyToolNode`).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ToolDetailsBody(t: Block.Tool, codeSection: @Composable (String, String) -> Unit, diffSection: @Composable (String) -> Unit) {
    val ev = t.raw
    val desc = ev?.let(Describes::of)
    val review = ev?.let(ToolReview::panel)
    val target = ev?.let(ToolTargets::of)
    val uri = LocalUriHandler.current
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(desc?.asked ?: t.label ?: t.name, style = MaterialTheme.typography.bodyMedium)
        t.verdict?.let { Text(it, style = OutisText.meta, color = c.muted) }
        if (desc != null && desc.links.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) { desc.links.forEach { l -> LinkButton(l.label, onClick = { attempt { uri.openUri(l.href) } }) } }
        }
        target?.let { tg ->
            GhostButton(tg.title, onClick = { attempt { uri.openUri(tg.href) } }, small = true, icon = if (tg.external) OutisIcons.OpenExternal else OutisIcons.ChevronRight)
        }
        if (desc != null) {
            if (desc.found.isNotEmpty()) {
                Text((desc.headline ?: "Found") + ":", style = MaterialTheme.typography.labelLarge, color = c.muted, modifier = Modifier.padding(top = Space.sm))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) { desc.found.forEach { l -> LinkButton(l.label, onClick = { attempt { uri.openUri(l.href) } }) } }
            } else desc.headline?.let { DescribeLine(it, MaterialTheme.typography.labelLarge, if (desc.failed) c.error else c.muted, Modifier.padding(top = Space.sm)) }
            desc.lines.forEach { DescribeLine(it, MaterialTheme.typography.bodySmall, c.onSurface, bullet = true) }
            desc.chars?.let { Text("$it characters came back.", style = OutisText.meta, color = c.muted) }
            desc.undoRun?.let { run -> ToolUndoButton(run) }
        }
        review?.let { ReviewSection(it) }
        val media = remember(ev) { ev?.let(dev.outis.app.feature.chat.render.ChatMedia::ofTool).orEmpty() }
        if (media.isNotEmpty()) {
            Text(if (media.size == 1) "FILE" else "FILES (${media.size})", style = OutisText.section, color = c.muted, modifier = Modifier.padding(top = Space.md))
            dev.outis.app.feature.chat.render.MediaSet(media)
        } else ev?.let(Describes::screenshotBase64)?.let { (_, b64) -> ScreenshotSection(b64) }
        if (desc != null && desc.args.isNotEmpty()) {
            Text("ARGUMENTS", style = OutisText.section, color = c.muted, modifier = Modifier.padding(top = Space.md))
            desc.args.forEach { (k, v) -> Text("$k: $v", style = Mono12) }
        } else {
            t.input?.takeIf { it.isNotBlank() && it != t.label }?.let { codeSection("Input", it) }
        }
        t.diff?.takeIf { it.isNotBlank() }?.let { diffSection(it) }
        t.output?.takeIf { it.isNotBlank() }?.let { codeSection(if (desc != null) "Raw result" else "Output", it.take(20_000)) }
    }
}

/** A result line with its Markdown links shown as link text that opens the item (web `_describeLinkHtml`). */
@Composable
private fun DescribeLine(line: String, style: TextStyle, color: androidx.compose.ui.graphics.Color, modifier: Modifier = Modifier, bullet: Boolean = false) {
    val (plain, links) = remember(line) { Describes.inline(line) }
    val linkStyle = androidx.compose.ui.text.TextLinkStyles(androidx.compose.ui.text.SpanStyle(color = MaterialTheme.colorScheme.primary))
    val text = remember(plain, links, linkStyle, bullet) {
        androidx.compose.ui.text.buildAnnotatedString {
            val off = if (bullet) "\u2022 ".length else 0
            if (bullet) append("\u2022 ")
            append(plain)
            links.forEach { (r, href) ->
                addLink(androidx.compose.ui.text.LinkAnnotation.Url(href, linkStyle), r.first + off, r.last + 1 + off)
            }
        }
    }
    Text(text, style = style, color = color, modifier = modifier)
}

@Composable
private fun ReviewSection(r: dev.outis.app.feature.chat.render.ReviewPanel) {
    var open by remember { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().padding(top = Space.sm).clip(OutisShapes.control).border(Borders.width, c.border, OutisShapes.control)) {
        Row(Modifier.fillMaxWidth().clickable { open = !open }.padding(horizontal = Space.md, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically) {
            Text(r.summary, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
            Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(Dimens.iconSmall), tint = c.muted)
        }
        if (open) {
            HorizontalDivider(thickness = Borders.width, color = c.divider)
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                ReviewRow("Asked") {
                    Text(r.asked, style = MaterialTheme.typography.bodySmall)
                    r.args.forEach { (k, v) -> Text("$k: " + if (v.length > 160) v.take(160) + "…" else v, style = Mono12, color = c.muted) }
                }
                if (r.why.isNotEmpty()) ReviewRow("Why") { r.why.forEach { Text(it, style = MaterialTheme.typography.bodySmall) } }
                ReviewRow("Decision") {
                    Text(r.decided, style = MaterialTheme.typography.bodySmall)
                    r.meta.forEach { Text(it, style = OutisText.meta, color = c.muted) }
                }
                if (r.after.isNotEmpty()) ReviewRow("After") { Text(r.after, style = MaterialTheme.typography.bodySmall) }
            }
        }
    }
}

@Composable
private fun ReviewRow(label: String, content: @Composable () -> Unit) {
    Column {
        Text(label.uppercase(), style = OutisText.section, color = MaterialTheme.colorScheme.muted)
        content()
    }
}

@Composable
private fun ScreenshotSection(b64: String) {
    val bmp = remember(b64) {
        attempt { android.util.Base64.decode(b64, android.util.Base64.DEFAULT) }.getOrNull()
            ?.let { android.graphics.BitmapFactory.decodeByteArray(it, 0, it.size)?.asImageBitmap() }
    } ?: return
    Text("SCREENSHOT", style = OutisText.section, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(top = Space.md))
    androidx.compose.foundation.Image(
        bmp, "Screenshot",
        Modifier.fillMaxWidth().heightIn(max = 420.dp).clip(OutisShapes.control).border(Borders.width, MaterialTheme.colorScheme.border, OutisShapes.control),
    )
}

/** A bulk / move run's Undo on its tool card (chat/renderer.js:437 `_wireToolUndo`). */
@Composable
private fun ToolUndoButton(runId: String) {
    val env = LocalChatEnv.current
    val cb = LocalMessageCallbacks.current
    val scope = rememberCoroutineScope()
    var label by rememberSaveable(runId) { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    GhostButton(label ?: "Undo", enabled = label == null && !busy, loading = busy, small = true, icon = OutisIcons.Refresh, onClick = {
        val api = env.api ?: return@GhostButton
        busy = true
        scope.launch {
            try {
                val (l, toast) = Describes.undoResult(ChatExtrasApi(api).bulkUndo(runId))
                label = l
                cb?.onSnack?.invoke(toast, null, null)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (Regex("already undone", RegexOption.IGNORE_CASE).containsMatchIn(e.message.orEmpty())) label = "Undone"
                else cb?.onSnack?.invoke("Could not undo: ${e.userText()}", null, null)
            } finally {
                busy = false
            }
        }
    })
}

// ── code blocks ─────────────────────────────────────────────────

private val RUNNABLE = setOf("python", "py", "javascript", "js", "html", "bash", "sh", "shell", "zsh")

/**
 * A fenced code block (ui/widgets/markdown.js:999): language, Run (python / bash in the server sandbox, JavaScript on the
 * phone, HTML as a preview), Edit (Done updates what Copy and Run use), Copy code; the output panel below.
 */
@Composable
fun CodeBlockFull(code: String, language: String?, highlighted: @Composable (String) -> Unit) {
    val clip = androidx.compose.ui.platform.LocalClipboardManager.current
    val env = LocalChatEnv.current
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val c = MaterialTheme.colorScheme
    var edited by rememberSaveable(code) { mutableStateOf<String?>(null) }
    var editing by remember { mutableStateOf(false) }
    var running by remember { mutableStateOf(false) }
    var result by remember(code) { mutableStateOf<RunResult?>(null) }
    var preview by remember { mutableStateOf<String?>(null) }
    val current = edited ?: code
    val lang = language?.lowercase().orEmpty()
    Column(
        Modifier.fillMaxWidth().padding(vertical = Space.xs).clip(OutisShapes.control)
            .background(c.codeBg).border(Borders.width, c.border, OutisShapes.control),
    ) {
        Row(Modifier.fillMaxWidth().padding(start = Space.md), verticalAlignment = Alignment.CenterVertically) {
            Text(language?.takeIf { it.isNotBlank() }?.uppercase() ?: "CODE", style = OutisText.badge, color = c.muted, modifier = Modifier.weight(1f))
            if (lang in RUNNABLE) {
                OutisIconButton(RunIcon, "Run code", enabled = !running, size = Dimens.controlSmall, tint = c.muted, onClick = {
                    when (lang) {
                        "html" -> preview = current
                        "javascript", "js" -> {
                            running = true
                            scope.launch { result = runJavaScript(ctx, current); running = false }
                        }
                        else -> {
                            val api = env.api ?: return@OutisIconButton
                            running = true
                            scope.launch {
                                result = try {
                                    val r = ChatExtrasApi(api).shellExec(current, if (lang == "python" || lang == "py") "python" else "bash")
                                    runResult(r)
                                } catch (e: CancellationException) {
                                    throw e
                                } catch (e: dev.outis.app.core.network.ApiException) {
                                    RunResult(e.message ?: "Request failed: HTTP ${e.status}", true)
                                } catch (e: Exception) {
                                    RunResult("Execution failed: ${e.userText()}", true)
                                }
                                running = false
                            }
                        }
                    }
                })
            }
            OutisIconButton(MsgIcons.Edit, "Edit code", size = Dimens.controlSmall, tint = c.muted, onClick = { editing = true })
            OutisIconButton(MsgIcons.Copy, "Copy code", onClick = { clip.setText(androidx.compose.ui.text.AnnotatedString(current)) }, size = Dimens.controlSmall, tint = c.muted)
        }
        HorizontalDivider(thickness = Borders.width, color = c.divider)
        highlighted(current)
        if (running || result != null) {
            HorizontalDivider(thickness = Borders.width, color = c.divider)
            Column(Modifier.fillMaxWidth().padding(Space.sm)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("OUTPUT", style = OutisText.badge, color = c.muted, modifier = Modifier.weight(1f))
                    result?.let { r ->
                        LinkButton("Copy output", onClick = { clip.setText(androidx.compose.ui.text.AnnotatedString(r.text)) })
                        LinkButton("Close", onClick = { result = null })
                    }
                }
                if (running) Row(verticalAlignment = Alignment.CenterVertically) {
                    InlineSpinner()
                    Spacer(Modifier.width(Space.sm))
                    Text(if (lang in setOf("javascript", "js")) "Running..." else "Running in sandbox...", style = MaterialTheme.typography.bodySmall, color = c.muted)
                }
                result?.let { r ->
                    SelectionContainer {
                        Text(r.text, style = Mono12, color = if (r.error) c.error else c.onSurface, modifier = Modifier.horizontalScroll(rememberScrollState()))
                    }
                    r.exit?.takeIf { it != 0 }?.let { Text("Exit code: $it", style = OutisText.meta, color = c.muted) }
                }
            }
        }
    }
    if (editing) {
        var text by remember { mutableStateOf(current) }
        OutisDialog(
            onDismiss = { editing = false },
            title = "Edit code",
            text = { OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = false, minLines = 6) },
            confirmButton = { PrimaryButton("Done", onClick = { edited = text.takeIf { it != code }; editing = false }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { editing = false }, small = true) },
        )
    }
    preview?.let { HtmlPreviewDialog(it) { preview = null } }
}

/** chat/codeRunner.js:334-360: stderr first (with stdout below), else stdout, else "(no output)". */
fun runResult(r: kotlinx.serialization.json.JsonObject): RunResult {
    val out = (r["stdout"] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
    val err = (r["stderr"] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
    val exit = (r["exit_code"] as? kotlinx.serialization.json.JsonPrimitive)?.content?.toIntOrNull()
    return when {
        err.isNotBlank() -> RunResult(err + if (out.isNotBlank()) "\n$out" else "", true, exit)
        out.isNotBlank() -> RunResult(out, false, exit)
        else -> RunResult("(no output)" + if (exit != null && exit != 0) " — exit code $exit" else "", exit != null && exit != 0, exit)
    }
}

val EyeIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Eye
val MemoryIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Memory
val FindingsIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.FileText
val RunIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Play

/**
 * "Edit with agent" on a chat visual (visual-tool image, vault/blockEdit.js:377 openAgentEdit): say what should change,
 * the model refills the visual's fields (`/api/visuals/fill`), the proposal is drawn (`/api/visuals/preview`),
 * Replace saves it over the image (`/api/visuals` `replace_id`) with Undo (the old spec saved back).
 */
@Composable
fun VisualEditSheet(imageId: String, onDismiss: () -> Unit) {
    val env = LocalChatEnv.current
    val cb = LocalMessageCallbacks.current
    val scope = rememberCoroutineScope()
    val api = env.api ?: return
    var visual by remember { mutableStateOf<kotlinx.serialization.json.JsonObject?>(null) }
    var proposal by remember { mutableStateOf<kotlinx.serialization.json.JsonObject?>(null) }
    var preview by remember { mutableStateOf<androidx.compose.ui.graphics.ImageBitmap?>(null) }
    var log by remember { mutableStateOf(listOf<Pair<String, String>>()) }
    var text by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    fun spec(v: kotlinx.serialization.json.JsonObject?) = (v?.get("spec") as? kotlinx.serialization.json.JsonObject) ?: kotlinx.serialization.json.JsonObject(emptyMap())
    LaunchedEffect(imageId) {
        attempt { (api.get("/api/visuals/$imageId").let { dev.outis.app.core.network.OutisJson.parseToJsonElement(it.bodyAsTextSafe()) } as? kotlinx.serialization.json.JsonObject) }
            .onSuccess { visual = it }.onFailure { status = "This image has no editable source." }
    }
    suspend fun saveSpec(s: kotlinx.serialization.json.JsonObject) = api.postJson("/api/visuals", kotlinx.serialization.json.buildJsonObject {
        s["template"]?.let { put("template", it) }; put("fields", s["fields"] ?: kotlinx.serialization.json.JsonObject(emptyMap()))
        s["theme"]?.let { put("theme", it) }; s["style"]?.let { put("style", it) }; put("replace_id", kotlinx.serialization.json.JsonPrimitive(imageId))
    })
    OutisSheet(onDismiss = onDismiss, title = "Edit with agent: visual", icon = MsgIcons.Edit) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (visual == null && status.isEmpty()) dev.outis.app.core.ui.components.LoadingState()
            log.forEach { (who, t) -> Text((if (who == "user") "You: " else if (who == "error") "" else "Agent: ") + t, style = MaterialTheme.typography.bodySmall, color = if (who == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface) }
            preview?.let { androidx.compose.foundation.Image(it, "Preview of the visual", Modifier.fillMaxWidth().heightIn(max = 360.dp).clip(OutisShapes.control)) }
            (proposal ?: visual?.let(::spec))?.get("fields")?.let { f ->
                Text("SOURCE", style = OutisText.section, color = MaterialTheme.colorScheme.muted)
                SelectionContainer { Text(f.toString(), style = Mono12, maxLines = 12, overflow = TextOverflow.Ellipsis) }
            }
            if (status.isNotEmpty()) Text(status, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
            OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), placeholder = "What should change?", singleLine = false, enabled = visual != null)
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Send", enabled = visual != null && text.isNotBlank() && !busy, loading = busy, small = true, onClick = {
                    val ask = text.trim(); text = ""; log = log + ("user" to ask); busy = true; status = "The agent is working…"
                    scope.launch {
                        try {
                            val cur = proposal ?: spec(visual)
                            val out = dev.outis.app.core.network.OutisJson.parseToJsonElement(api.postJson("/api/visuals/fill", kotlinx.serialization.json.buildJsonObject {
                                cur["template"]?.let { put("template", it) }; put("description", kotlinx.serialization.json.JsonPrimitive(ask)); put("fields", cur["fields"] ?: kotlinx.serialization.json.JsonObject(emptyMap()))
                            }).bodyAsTextSafe()) as kotlinx.serialization.json.JsonObject
                            if ((out["ok"] as? kotlinx.serialization.json.JsonPrimitive)?.content != "true") throw IllegalStateException((out["error"] as? kotlinx.serialization.json.JsonPrimitive)?.content ?: "The model gave no fields.")
                            val next = kotlinx.serialization.json.JsonObject(cur + ("fields" to out["fields"]!!))
                            proposal = next
                            log = log + ("agent" to "Updated the fields.")
                            val png = api.postJson("/api/visuals/preview", kotlinx.serialization.json.JsonObject(next + ("fmt" to kotlinx.serialization.json.JsonPrimitive("png")))).readRawBytes()
                            preview = android.graphics.BitmapFactory.decodeByteArray(png, 0, png.size)?.asImageBitmap()
                            status = "Check the preview, then Replace or ask for more changes."
                        } catch (e: CancellationException) { throw e } catch (e: Exception) {
                            log = log + ("error" to (e.userText("The agent could not answer."))); status = "Nothing changed."
                        }
                        busy = false
                    }
                })
                GhostButton("Replace", enabled = proposal != null && !busy, small = true, onClick = {
                    val before = spec(visual)
                    val next = proposal ?: return@GhostButton
                    busy = true; status = "Replacing…"
                    scope.launch {
                        try {
                            saveSpec(next)
                            onDismiss()
                            cb?.onSnack?.invoke("Replaced the visual", "Undo") { scope.launch { attempt { saveSpec(before) } } }
                        } catch (e: CancellationException) { throw e } catch (e: Exception) { status = e.userText("Could not replace it."); busy = false }
                    }
                })
                GhostButton("Discard", small = true, onClick = onDismiss)
            }
        }
    }
}

private suspend fun io.ktor.client.statement.HttpResponse.bodyAsTextSafe(): String = bodyAsText()
