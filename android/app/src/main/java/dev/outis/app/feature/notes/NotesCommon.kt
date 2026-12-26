package dev.outis.app.feature.notes

import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.input.pointer.pointerInput
import kotlinx.coroutines.withTimeoutOrNull
import com.mikepenz.markdown.annotator.buildMarkdownAnnotatedString
import com.mikepenz.markdown.compose.elements.listDepth
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import com.mikepenz.markdown.compose.components.markdownComponents
import com.mikepenz.markdown.compose.elements.highlightedCodeBlock
import com.mikepenz.markdown.compose.elements.highlightedCodeFence
import com.mikepenz.markdown.m3.Markdown
import com.mikepenz.markdown.m3.markdownColor
import com.mikepenz.markdown.m3.markdownTypography
import com.mikepenz.markdown.model.rememberMarkdownState
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.codeBg

/** An image the server serves behind auth (`/api/vault/file?path=`, uploads), through the shared loader (core/ui/AuthImages.kt). */
@Composable
fun AuthImage(api: NotesApi, url: String, modifier: Modifier = Modifier, contentScale: ContentScale = ContentScale.FillWidth,
              animate: Boolean = false) =
    dev.outis.app.core.ui.ServerImage(api.http, url, null, modifier, contentScale, animate = animate)

/**
 * Markdown with tappable `[[wikilinks]]`: [WikiLinks.toMarkdown] turns them into `outis-wiki:`
 * links and the URI handler sends those to [onWikiLink]; other URLs go to [onUrl].
 */
@Composable
fun WikiMarkdown(
    markdown: String,
    onWikiLink: (target: String, heading: String?) -> Unit,
    onUrl: (String) -> Unit,
    modifier: Modifier = Modifier,
    onTick: ((Int) -> Unit)? = null,
    onFootnote: ((String) -> Unit)? = null,
    onLongLink: ((String, String?) -> Unit)? = null,
) {
    val handler = remember(onWikiLink, onUrl, onFootnote) {
        object : UriHandler {
            override fun openUri(uri: String) {
                val fn = Footnotes.fromUri(uri)
                if (fn != null) { onFootnote?.invoke(fn); return }
                if (Unconfirmed.isUri(uri)) return
                val w = WikiLinks.fromUri(uri)
                if (w != null) onWikiLink(w.first, w.second) else onUrl(uri)
            }
        }
    }
    val md = remember(markdown) { Unconfirmed.toLinks(Footnotes.refsToLinks(markdown)) }
    val state = rememberMarkdownState(md, retainState = true)
    val body = MaterialTheme.typography.bodyLarge
    CompositionLocalProvider(LocalUriHandler provides handler) {
        SelectionContainer {
            Markdown(
                markdownState = state,
                colors = markdownColor(
                    text = MaterialTheme.colorScheme.onBackground,
                    codeBackground = MaterialTheme.colorScheme.codeBg,
                    inlineCodeBackground = MaterialTheme.colorScheme.codeBg,
                    dividerColor = MaterialTheme.colorScheme.outlineVariant,
                ),
                typography = markdownTypography(
                    h1 = MaterialTheme.typography.headlineSmall,
                    h2 = MaterialTheme.typography.titleLarge,
                    h3 = MaterialTheme.typography.titleMedium,
                    h4 = MaterialTheme.typography.titleSmall,
                    h5 = MaterialTheme.typography.titleSmall,
                    h6 = MaterialTheme.typography.titleSmall,
                    text = body, paragraph = body, ordered = body, bullet = body, list = body,
                    code = OutisText.code,
                    inlineCode = OutisText.code,
                ),
                components = markdownComponents(
                    codeBlock = highlightedCodeBlock,
                    codeFence = { model -> LabeledCodeFence(model) },
                    paragraph = { model -> LinkParagraph(model, onLongLink) },
                    unorderedList = { model ->
                        ListGuide(model) { com.mikepenz.markdown.compose.elements.MarkdownBulletList(model.content, model.node, style = model.typography.bullet, depth = it) }
                    },
                    orderedList = { model ->
                        ListGuide(model) { com.mikepenz.markdown.compose.elements.MarkdownOrderedList(model.content, model.node, style = model.typography.ordered, depth = it) }
                    },
                    checkbox = { model ->
                        if (onTick == null) com.mikepenz.markdown.m3.elements.MarkdownCheckBox(model.content, model.node, model.typography.text)
                        else com.mikepenz.markdown.compose.elements.MarkdownCheckBox(model.content, model.node, model.typography.text) { checked, mod ->
                            val k = Tasks.marks(model.content).indexOfFirst { it >= model.node.startOffset }
                            androidx.compose.material3.Checkbox(checked = checked, onCheckedChange = { if (k >= 0) onTick(k) }, modifier = mod)
                        }
                    },
                ),
                modifier = modifier.fillMaxWidth(),
            )
        }
    }
}

/** A paragraph whose `[[link]]` answers a long press (the page preview sheet), as the web's hover preview; a tap
 * still follows the link (LinkAnnotation), and a press outside a link is left to text selection. */
@Composable
private fun LinkParagraph(model: com.mikepenz.markdown.compose.components.MarkdownComponentModel, onLongLink: ((String, String?) -> Unit)?) {
    if (onLongLink == null) {
        com.mikepenz.markdown.compose.elements.MarkdownParagraph(model.content, model.node, style = model.typography.paragraph)
        return
    }
    val settings = com.mikepenz.markdown.annotator.annotatorSettings()
    val text = remember(model.content, model.node.startOffset, model.node.endOffset) {
        model.content.buildMarkdownAnnotatedStringFor(model.node, model.typography.paragraph, settings)
    }
    var layout by remember { mutableStateOf<androidx.compose.ui.text.TextLayoutResult?>(null) }
    com.mikepenz.markdown.compose.elements.MarkdownText(
        text,
        modifier = Modifier.pointerInput(text) {
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                val l = layout ?: return@awaitEachGesture
                val at = l.getOffsetForPosition(down.position)
                val url = text.getLinkAnnotations(at, at).firstNotNullOfOrNull { (it.item as? androidx.compose.ui.text.LinkAnnotation.Url)?.url }
                    ?: return@awaitEachGesture
                val w = WikiLinks.fromUri(url) ?: return@awaitEachGesture
                val up = withTimeoutOrNull(viewConfiguration.longPressTimeoutMillis) { waitForUpOrCancellation() }
                if (up == null) {
                    onLongLink(w.first, w.second)
                    do { val e = awaitPointerEvent(); e.changes.forEach { it.consume() } } while (e.changes.any { it.pressed })
                }
            }
        },
        style = model.typography.paragraph,
        onTextLayout = { r, _ -> layout = r },
    )
}

private fun String.buildMarkdownAnnotatedStringFor(
    node: org.intellij.markdown.ast.ASTNode,
    style: TextStyle,
    settings: com.mikepenz.markdown.annotator.AnnotatorSettings,
) = buildMarkdownAnnotatedString(node, style, settings)

/** A nested list (depth > 0) with a thin guide line down its left edge (vault/editor.js list guides). */
@Composable
private fun ListGuide(model: com.mikepenz.markdown.compose.components.MarkdownComponentModel, list: @Composable (Int) -> Unit) {
    val depth = model.listDepthOf()
    val guide = MaterialTheme.colorScheme.outlineVariant
    if (depth <= 0) { list(depth); return }
    Box(
        Modifier.padding(start = dev.outis.app.core.ui.Space.xs).drawBehind {
            drawLine(guide, androidx.compose.ui.geometry.Offset(0f, 0f), androidx.compose.ui.geometry.Offset(0f, size.height), strokeWidth = 1.dp.toPx())
        }.padding(start = dev.outis.app.core.ui.Space.xs),
    ) { list(depth) }
}

private fun com.mikepenz.markdown.compose.components.MarkdownComponentModel.listDepthOf(): Int = listDepth

/** A fenced code block with its language and a Copy button above the highlighted code (the web's `pre[data-lang]`
 * label and `.copy-code`). */
@Composable
private fun LabeledCodeFence(model: com.mikepenz.markdown.compose.components.MarkdownComponentModel) {
    val node = model.node
    val lang = node.children.firstOrNull { it.type == org.intellij.markdown.MarkdownTokenTypes.FENCE_LANG }
        ?.let { model.content.substring(it.startOffset, it.endOffset).trim() }.orEmpty()
    val code = remember(model.content, node.startOffset) {
        val lines = model.content.substring(node.startOffset, node.endOffset).split('\n')
        lines.drop(1).let { l -> if (l.isNotEmpty() && l.last().trim().let { it.startsWith("```") || it.startsWith("~~~") }) l.dropLast(1) else l }.joinToString("\n")
    }
    val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
    Column(Modifier.fillMaxWidth().padding(vertical = dev.outis.app.core.ui.Space.xs)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(lang, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
            dev.outis.app.core.ui.components.OutisIconButton(NotesIcons.Copy, "Copy code",
                onClick = { clipboard.setText(androidx.compose.ui.text.AnnotatedString(code)) }, size = dev.outis.app.core.ui.Dimens.controlSmall)
        }
        highlightedCodeFence(model)
    }
}

/** The shared action sheet (core/ui/CommonUi.kt). */
typealias SheetAction = dev.outis.app.core.ui.SheetAction

@Composable
fun ActionSheet(title: String?, actions: List<SheetAction>, onDismiss: () -> Unit, header: (@Composable () -> Unit)? = null) =
    dev.outis.app.core.ui.ActionSheet(title, actions, onDismiss, header)

@Composable
fun FillBox(content: @Composable () -> Unit) = Box(Modifier.fillMaxSize()) { content() }
