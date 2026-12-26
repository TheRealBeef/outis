package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.outis.app.core.ui.AuthImage
import dev.outis.app.core.ui.AuthImages
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.SectionHeader


/** The page view's scroll per page while the app runs (Edit and back lands where you were). */
object PageScroll {
    private val at = HashMap<String, Pair<Int, Int>>()
    fun get(path: String): Pair<Int, Int> = at[path] ?: (0 to 0)
    fun put(path: String, index: Int, offset: Int) { at[path] = index to offset }
}

/** The tone of a callout family (vault/editor.js `.cm-vcallout-<family>`). */
@Composable
private fun calloutTone(family: String): Color {
    val c = MaterialTheme.colorScheme
    return when (family) {
        "tip", "success" -> c.success
        "warning", "question" -> c.warn
        "danger" -> c.error
        "quote" -> c.muted
        else -> c.accent
    }
}

private fun calloutIcon(family: String): ImageVector = when (family) {
    "info" -> NotesIcons.CalloutInfo
    "tip" -> NotesIcons.CalloutTip
    "success" -> NotesIcons.CalloutSuccess
    "question" -> NotesIcons.CalloutQuestion
    "warning" -> NotesIcons.CalloutWarning
    "danger" -> NotesIcons.CalloutDanger
    "quote" -> NotesIcons.CalloutQuote
    "list" -> NotesIcons.CalloutList
    else -> NotesIcons.CalloutNote
}

/** An Obsidian callout: tinted box, icon + title; `[!x]-` starts folded, `[!x]+` folds and starts open. */
@Composable
fun CalloutView(
    c: CalloutSpec,
    onWikiLink: (String, String?) -> Unit,
    onUrl: (String) -> Unit,
    onTick: ((Int) -> Unit)? = null,
    onFootnote: ((String) -> Unit)? = null,
    onLongLink: ((String, String?) -> Unit)? = null,
) {
    val tone = calloutTone(c.family)
    val cs = MaterialTheme.colorScheme
    var open by remember(c) { mutableStateOf(c.fold != '-') }
    Column(
        Modifier.fillMaxWidth().padding(vertical = Space.xs)
            .background(lerp(cs.card, tone, 0.10f), OutisShapes.control)
            .border(Borders.width, lerp(cs.border, tone, 0.45f), OutisShapes.control)
            .padding(horizontal = Space.md, vertical = Space.sm),
    ) {
        Row(
            Modifier.fillMaxWidth().let { if (c.fold != null) it.clickable { open = !open } else it },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(calloutIcon(c.family), null, tint = tone, modifier = Modifier.size(Dimens.iconSmall))
            Spacer(Modifier.width(Space.sm))
            Text(c.title, style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold),
                color = if (c.family == "quote") cs.onSurface else tone, modifier = Modifier.weight(1f))
            if (c.fold != null) Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, if (open) "Fold" else "Unfold",
                tint = tone, modifier = Modifier.size(Dimens.iconSmall))
        }
        if (open && c.body.isNotBlank()) {
            Spacer(Modifier.size(Space.xs))
            WikiMarkdown(WikiLinks.toMarkdown(c.body), onWikiLink = onWikiLink, onUrl = onUrl, onTick = onTick, onFootnote = onFootnote, onLongLink = onLongLink)
        }
    }
}

/** The page's footnotes (`[^1]: text`), under the page. */
@Composable
fun FootnotesView(notes: List<Footnotes.Note>, onWikiLink: (String, String?) -> Unit, onUrl: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = Space.md)) {
        OutisDivider()
        Spacer(Modifier.size(Space.sm))
        notes.forEach { n ->
            Row(Modifier.fillMaxWidth().padding(vertical = Space.xxs)) {
                Text(Footnotes.mark(n.id), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.accent,
                    modifier = Modifier.width(Dimens.iconSmall + Space.sm))
                Box(Modifier.weight(1f)) {
                    WikiMarkdown(WikiLinks.toMarkdown(n.text), onWikiLink = onWikiLink, onUrl = onUrl)
                }
            }
        }
    }
}

/** One block of a page in the reading view (page view and the editor's preview). [onTickMark] gets a body offset. */
@Composable
fun PageBlockView(
    ui: NotesUi,
    b: PageBlock,
    source: String,
    opener: LinkOpener,
    resolved: (WikiLink) -> Boolean,
    onWikiLink: (String, String?) -> Unit,
    onTickMark: ((Int) -> Unit)? = null,
    onFootnote: ((String) -> Unit)? = null,
    onLongLink: ((String, String?) -> Unit)? = null,
) {
    when (b) {
        is PageBlock.Md -> {
            val segs = remember(b.text) { dev.outis.app.feature.chat.render.MarkdownSegments.split(b.text) }
            if (segs.size == 1 && segs[0] is dev.outis.app.feature.chat.render.Segment.Markdown) WikiMarkdown(
                WikiLinks.toMarkdown(b.text, resolved), onWikiLink = onWikiLink, onUrl = { ui.openUrl(it) },
                onTick = onTickMark?.let { t -> { k: Int -> Tasks.marks(b.text).getOrNull(k)?.let { t(b.start + it) } } },
                onFootnote = onFootnote, onLongLink = onLongLink,
            ) else Column(Modifier.fillMaxWidth()) {
                var tasksBefore = 0
                for (seg in segs) when (seg) {
                    is dev.outis.app.feature.chat.render.Segment.Markdown -> {
                        val base = tasksBefore
                        tasksBefore += Tasks.marks(seg.text).size
                        WikiMarkdown(
                            WikiLinks.toMarkdown(seg.text, resolved), onWikiLink = onWikiLink, onUrl = { ui.openUrl(it) },
                            onTick = onTickMark?.let { t -> { k: Int -> Tasks.marks(b.text).getOrNull(base + k)?.let { t(b.start + it) } } },
                            onFootnote = onFootnote, onLongLink = onLongLink,
                        )
                    }
                    is dev.outis.app.feature.chat.render.Segment.Math -> dev.outis.app.feature.chat.render.MathBlock(seg.tex)
                    is dev.outis.app.feature.chat.render.Segment.Mermaid -> dev.outis.app.feature.chat.render.MermaidBlock(seg.source)
                    is dev.outis.app.feature.chat.render.Segment.Svg -> dev.outis.app.feature.chat.render.SvgBlock(seg.svg)
                    is dev.outis.app.feature.chat.render.Segment.Media -> {
                        val api = ui.ctx.container.api
                        val base by androidx.compose.runtime.produceState<String?>(null, api) { value = api.baseUrlNow() }
                        androidx.compose.runtime.CompositionLocalProvider(
                            dev.outis.app.feature.chat.render.LocalChatEnv provides dev.outis.app.feature.chat.render.ChatEnv(api, base),
                        ) { dev.outis.app.feature.chat.render.MediaSet(seg.items) }
                    }
                }
            }
        }
        is PageBlock.Callout -> CalloutView(
            b.callout, onWikiLink = onWikiLink, onUrl = { ui.openUrl(it) },
            onTick = onTickMark?.let { t -> { k: Int -> Tasks.marks(b.raw, quoted = true).getOrNull(k)?.let { t(b.start + it) } } },
            onFootnote = onFootnote, onLongLink = onLongLink,
        )
        is PageBlock.EmbedLine -> EmbedView(ui, b, source, opener)
        is PageBlock.Query -> QueryBlockView(ui, b.raw, readOnly = onTickMark == null, onOpen = { ui.openPage(it) })
        is PageBlock.Notes -> FootnotesView(b.notes, onWikiLink = onWikiLink, onUrl = { ui.openUrl(it) })
        is PageBlock.MocOutline -> Text(
            buildAnnotatedString {
                for (part in MocDecor.parts(b.text)) when (part) {
                    is MocDecor.Part.Plain -> append(part.text)
                    is MocDecor.Part.Link -> withLink(
                        LinkAnnotation.Clickable(
                            part.target,
                            TextLinkStyles(SpanStyle(textDecoration = TextDecoration.Underline)),
                        ) { onWikiLink(part.target, null) },
                    ) { append(part.label) }
                }
            },
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(start = Space.lg, bottom = Space.xs),
        )
    }
}

/** A tapped image, full screen with pinch / double-tap zoom (feature/gallery ZoomImage). */
@Composable
fun ImageViewerDialog(ui: NotesUi, url: String, title: String, onDismiss: () -> Unit) {
    val model = remember(url) { AuthImages.model(url, null) as? AuthImage }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
            if (model != null) dev.outis.app.feature.gallery.ZoomImage(ui.ctx.container, model, title)
            else Text("Image not available", color = MaterialTheme.colorScheme.muted, modifier = Modifier.align(Alignment.Center))
            OutisIconButton(OutisIcons.Cross, "Close", onClick = onDismiss, bordered = true,
                modifier = Modifier.align(Alignment.TopEnd).statusBarsPadding().padding(Space.md))
        }
    }
}

/** The page's headings; picking one scrolls the page there. */
@Composable
fun OutlineSheet(headings: List<PageOutline.Heading>, onPick: (PageOutline.Heading) -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Outline", icon = NotesIcons.Outline, fullHeight = false) {
        if (headings.isEmpty()) {
            Text("No headings on this page", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.muted,
                modifier = Modifier.padding(Space.gutter))
        } else {
            val min = headings.minOf { it.level }
            OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp)) {
                headings.forEachIndexed { i, h ->
                    ListRow(
                        h.text,
                        modifier = Modifier.padding(start = Space.md * (h.level - min)),
                        divider = i < headings.lastIndex,
                        subtitleLines = 1,
                        onClick = { onPick(h) },
                    )
                }
            }
        }
    }
}


/**
 * A long-pressed link: the linked page's card line and first lines in a sheet (the touch
 * equivalent of the web's hover preview, vault/editor.js `_mountHoverPreview`).
 */
@Composable
fun LinkPreviewSheet(ui: NotesUi, path: String, heading: String?, onOpen: () -> Unit, onDismiss: () -> Unit) {
    var page by remember(path) { mutableStateOf<VaultPage?>(null) }
    var failed by remember(path) { mutableStateOf(false) }
    LaunchedEffect(path) { attempt { ui.api.page(path = path) }.onSuccess { page = it }.onFailure { failed = true } }
    val p = page
    OutisSheet(onDismiss = onDismiss, title = p?.title ?: WikiResolver.stem(path), icon = NotesIcons.Link, subtitle = path, fullHeight = false,
        actions = { OutisIconButton(OutisIcons.ChevronRight, "Open page", onClick = onOpen) }) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
            when {
                failed -> Text("Couldn't load the page.", color = MaterialTheme.colorScheme.muted)
                p == null -> LoadingState()
                else -> {
                    val line = listOfNotNull(p.badge, (p.frontmatter["status"] as? kotlinx.serialization.json.JsonPrimitive)?.content,
                        p.tags.take(3).joinToString(" ") { "#$it" }.ifEmpty { null }).joinToString(" · ")
                    SectionHeader(line, gutter = 0.dp)
                    WikiMarkdown(WikiLinks.toMarkdown(LinkPreview.excerpt(p.body, p.title, heading)), onWikiLink = { _, _ -> }, onUrl = { ui.openUrl(it) })
                }
            }
        }
    }
}

/** The text a link preview shows (pure: JVM-tested). */
object LinkPreview {
    const val CHARS = 1400

    /** [body]'s section under [heading] (else the whole body), its embeds dropped, a first `# Title` repeating [title] dropped, cut at a line. */
    fun excerpt(body: String, title: String, heading: String?): String {
        var text = body
        if (!heading.isNullOrBlank() && heading.trim().startsWith("^")) {
            WikiLinks.blockText(body, heading)?.let { text = it }
        } else if (!heading.isNullOrBlank()) {
            val hs = PageOutline.headings(body)
            val i = hs.indexOfFirst { it.text.trim().equals(heading.trim(), ignoreCase = true) }
            if (i >= 0) {
                val end = hs.drop(i + 1).firstOrNull { it.level <= hs[i].level }?.offset ?: body.length
                text = body.substring(hs[i].offset, end)
            }
        }
        text = text.replace(Regex("""!\[\[[^\]\n]*]]"""), "").trim()
        Regex("""^#\s+(.+?)\s*(?:\n|$)""").find(text)?.let { m ->
            if (m.groupValues[1].trim().equals(title.trim(), ignoreCase = true)) text = text.substring(m.range.last + 1).trim()
        }
        if (text.length > CHARS) {
            val cut = text.lastIndexOf('\n', CHARS)
            text = text.substring(0, if (cut > CHARS / 2) cut else CHARS).trimEnd() + "\n\n…"
        }
        return text
    }
}

/** A heading block of the page view with its fold chevron; folded, only the heading line shows. */
@Composable
fun HeadingBlockView(
    ui: NotesUi, b: PageBlock.Md, source: String, opener: LinkOpener, folded: Boolean, onFold: () -> Unit,
    resolved: (WikiLink) -> Boolean, onWikiLink: (String, String?) -> Unit,
    onTickMark: ((Int) -> Unit)? = null, onFootnote: ((String) -> Unit)? = null, onLongLink: ((String, String?) -> Unit)? = null,
) {
    val (head, rest) = remember(b) { Folds.split(b) }
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) { PageBlockView(ui, head, source, opener, resolved, onWikiLink, onTickMark, onFootnote, onLongLink) }
            OutisIconButton(if (folded) OutisIcons.ChevronRight else OutisIcons.ChevronDown, if (folded) "Unfold section" else "Fold section",
                onClick = onFold, size = Dimens.controlSmall)
        }
        if (!folded && rest != null) PageBlockView(ui, rest, source, opener, resolved, onWikiLink, onTickMark, onFootnote, onLongLink)
    }
}
