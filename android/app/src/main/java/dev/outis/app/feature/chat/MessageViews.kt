package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.components.InlineSpinner
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import kotlinx.coroutines.flow.first
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.mikepenz.markdown.compose.components.markdownComponents
import com.mikepenz.markdown.compose.elements.MarkdownCodeBlock
import com.mikepenz.markdown.compose.elements.MarkdownCodeFence
import com.mikepenz.markdown.compose.elements.MarkdownHighlightedCode
import com.mikepenz.markdown.m3.Markdown
import com.mikepenz.markdown.m3.markdownColor
import com.mikepenz.markdown.m3.markdownTypography
import com.mikepenz.markdown.model.rememberMarkdownState
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Radius
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.label
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.questions.QuestionForm
import dev.outis.app.feature.chat.cards.CardActions
import dev.outis.app.feature.chat.cards.CardView
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.i
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import dev.outis.app.feature.chat.render.ChatImageKind
import dev.outis.app.feature.chat.render.LocalChatEnv
import dev.outis.app.feature.chat.render.MarkdownSegments
import dev.outis.app.feature.chat.render.MathBlock
import dev.outis.app.feature.chat.render.MermaidBlock
import dev.outis.app.feature.chat.render.Segment
import dev.outis.app.feature.chat.render.saveImageToGallery
import dev.outis.app.feature.chat.render.shareImage
import dev.outis.app.openInBrowser
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Everything a message row can do; the chat screen wires these to the view model. */
class MessageCallbacks(
    val latestAssistantKey: String?,
    val latestUserKey: String?,
    val running: Boolean,
    val grants: List<ToolGrant>,
    val sessionCost: Double?,
    val persona: String?,
    val cards: CardActions,
    val onCopy: (String) -> Unit,
    val onRegenerate: (ChatItem.Assistant) -> Unit,
    val onBranch: (ChatItem) -> Unit,
    val onRewrite: (ChatItem.Assistant, Boolean) -> Unit,
    val onDelete: (ChatItem) -> Unit,
    val onContinue: () -> Unit,
    val onEdit: (ChatItem.User) -> Unit,
    val onResend: (ChatItem.User) -> Unit,
    val onTemplate: (ChatItem.User) -> Unit,
    val onShowManifest: (ChatItem.Assistant) -> Unit,
    val onRetry: (ChatItem) -> Unit,
    val onSaveToWiki: (ChatItem.Assistant) -> Unit,
    val onCompact: () -> Unit,
    val onRemoveGrant: (ToolGrant) -> Unit,
    val onRemoveAllGrants: () -> Unit,
    val sessionId: String? = null,
    /** Snackbar with an optional action (Undo). */
    val onSnack: (String, String?, (() -> Unit)?) -> Unit = { _, _, _ -> },
    /** Opens another app screen (Memory, Gallery, Skills). */
    val onOpenFeature: (String, String?) -> Unit = { _, _ -> },
    /** Edit an answer's saved text (chat/index.js:8641 editAIMessage). */
    val onEditAnswer: (ChatItem.Assistant) -> Unit = {},
    /** Save as skill / Update skill... (static/js/skills/actions.js). */
    val onSaveSkill: (ChatItem.Assistant) -> Unit = {},
    val onUpdateSkill: (ChatItem.Assistant) -> Unit = {},
    /** Read aloud / stop (speech/tts.js); [speakingKey] is the answer being read. */
    val ttsAvailable: Boolean = false,
    val speakingKey: String? = null,
    val onReadAloud: (ChatItem.Assistant) -> Unit = {},
    val speakingPaused: Boolean = false,
    val onPauseReading: () -> Unit = {},
    /** The current persona answers in chat mode (the `[[needs-tools]]` chip only then, agent/personaChooser.js `_decorate`). */
    val personaChatMode: Boolean = false,
    val onSwitchPersona: (String) -> Unit = {},
    /** Sensitive-info blur (chat/censor.js; the app's own switch in the chat menu). */
    val censor: Boolean = false,
    /** The persona handoff marker's Undo (agent/personaChooser.js buildHandoffCard). */
    val onUndoHandoff: (String) -> Unit = {},
    /** The image actions that need the chat (attach to the composer; delete with Undo). */
    val onAttachImage: (Block.Image) -> Unit = {},
    val onDeleteImage: (Block.Image) -> Unit = {},
)

@Composable
fun ChatItemView(item: ChatItem, cb: MessageCallbacks) {
    when (item) {
        is ChatItem.User -> UserBubble(item, cb)
        is ChatItem.Assistant -> AssistantMessage(item, cb)
        is ChatItem.System -> Text(item.text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.xs))
        is ChatItem.Marker -> MarkerView(item, cb)
        is ChatItem.CardItem -> CardView(item.card, cb.cards)
    }
}

/** `metadata.timestamp` as the web's role time ("05:48 AM", chat/renderer.js:1926 roleTimestamp). */
fun roleTime(iso: String?): String? {
    if (iso.isNullOrBlank()) return null
    val t = iso.toLongOrNull()?.let { Instant.ofEpochMilli(it).atZone(ZoneId.systemDefault()) }
        ?: dev.outis.app.core.ui.RelTime.parse(iso)?.atZone(ZoneId.systemDefault())
        ?: return null
    return DateText.time(t)
}


/** Under the latest ended turn (static/js/chat/turnStatus.js): "Finished at", or while other [work] goes on "Last answer at 14:05 · 2 helpers running". */
fun finishedAt(iso: String?, work: String = ""): String? = roleTime(iso)?.let { if (work.isEmpty()) "Finished at $it" else "Last answer at $it · $work" }

/** The role line: dot, name, extra, time (the web's `.role` row). */
@Composable
private fun RoleLine(name: String, dot: Color, time: String?, onName: (() -> Unit)? = null, extra: @Composable () -> Unit = {}) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Box(Modifier.size(10.dp).clip(CircleShape).background(dot))
        Text(
            name,
            style = MaterialTheme.typography.titleSmall,
            color = if (onName != null) dot else MaterialTheme.colorScheme.onSurface,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f, fill = false).then(if (onName != null) Modifier.clickable(onClick = onName) else Modifier),
        )
        extra()
        time?.let { Text(it, style = OutisText.meta, color = MaterialTheme.colorScheme.muted, maxLines = 1) }
    }
}

// ── user ────────────────────────────────────────────────────────

@OptIn(ExperimentalFoundationApi::class, ExperimentalLayoutApi::class)
@Composable
private fun UserBubble(item: ChatItem.User, cb: MessageCallbacks) {
    var menu by remember { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    val latest = item.key == cb.latestUserKey
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        Column(
            Modifier
                .widthIn(max = 560.dp)
                .padding(start = Space.xxl + Space.sm)
                .clip(RoundedLg)
                .background(c.background)
                .border(Borders.width, c.border, RoundedLg)
                .combinedClickable(onClick = {}, onLongClick = { menu = true })
                .padding(start = Space.md, end = Space.md, top = Space.md, bottom = Space.xxs),
            verticalArrangement = Arrangement.spacedBy(Space.sm),
        ) {
            RoleLine(if (item.automationPrompt) "Automation prompt" else "You", c.muted, remember(item.timestamp) { roleTime(item.timestamp) }) {
                item.mode?.let { mode ->
                    val title = if (item.autoEscalated) "Auto-promoted from chat for this tool request" else "Sent in $mode mode"
                    Box(
                        Modifier.clip(OutisShapes.badge).border(Borders.width, c.border, OutisShapes.badge)
                            .padding(horizontal = Space.xs, vertical = Space.xxs).semantics { contentDescription = title },
                    ) {
                        when (mode) {
                            "agent" -> Icon(OutisIcons.Agent, null, Modifier.size(14.dp), tint = c.muted)
                            "chat" -> Icon(OutisIcons.Chat, null, Modifier.size(14.dp), tint = c.muted)
                            else -> Text(mode, style = OutisText.badge, color = c.muted)
                        }
                    }
                }
            }
            val shown = QuestionForm.stripAnswersJson(item.text)
            // An @ mention from the composer shows as its entity chip (ui/widgets/markdown.js:1036); plain text
            // otherwise.
            if (item.questionAnswers != null) dev.outis.app.feature.projects.QuestionAnswersBody(item.questionAnswers)
            else if (dev.outis.app.feature.chat.render.EntityMentions.has(shown)) RichText(shown) else Text(shown, style = MaterialTheme.typography.bodyLarge)
            if (item.refs.isNotEmpty()) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    item.refs.forEach { r -> Pill("${refKind(r.kind)}: ${r.label}", variant = PillVariant.Input, icon = refIcon(r.kind)) }
                }
            }
            if (item.attachments.isNotEmpty()) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    item.attachments.forEach { a ->
                        if (a.isImage && a.id != null) AttachmentChip(a, onRegenerate = if (!cb.running && item.dbId != null) ({ cb.onResend(item) }) else null)
                        else AttachmentCard(a)
                    }
                }
            }
            Row(Modifier.align(Alignment.End), verticalAlignment = Alignment.CenterVertically) {
                OutisIconButton(MsgIcons.Edit, "Edit", onClick = { cb.onEdit(item) }, enabled = !cb.running, size = Dimens.controlSmall, tint = c.muted)
                OutisIconButton(OutisIcons.More, "More actions", onClick = { menu = true }, size = Dimens.controlSmall, tint = c.muted)
            }
        }
        if (item.injected.isNotEmpty()) Box(Modifier.padding(start = Space.xxl, top = Space.xs)) { InjectedLines(item.injected) }
        item.turnEndError?.let {
            Row(Modifier.padding(top = Space.xs), verticalAlignment = Alignment.CenterVertically) {
                Text("Error: $it", style = MaterialTheme.typography.bodySmall, color = c.error, modifier = Modifier.weight(1f, fill = false))
                if (latest && !cb.running) LinkButton("Retry", onClick = { cb.onRetry(item) })
            }
        }
    }
    if (menu) {
        ActionSheet(
            title = null,
            onDismiss = { menu = false },
            actions = buildList {
                if (!cb.running) add(SheetAction("Edit", MsgIcons.Edit) { cb.onEdit(item) })
                if (!cb.running && item.dbId != null) add(SheetAction("Resend", OutisIcons.Refresh) { cb.onResend(item) })
                add(SheetAction("Copy", MsgIcons.Copy) { cb.onCopy(item.text) })
                add(SheetAction("Branch from here", MsgIcons.Branch) { cb.onBranch(item) })
                add(SheetAction("Save as template", MsgIcons.Template) { cb.onTemplate(item) })
                if (!cb.running && item.dbId != null) add(SheetAction("Delete", MsgIcons.Trash, danger = true) { cb.onDelete(item) })
            },
        )
    }
}

/** chat/chipKinds.js:43-59. */
fun refKind(kind: String) = when (kind) {
    "note" -> "Wiki page"
    "todo" -> "Task"
    "doc" -> "Doc"
    "chat" -> "Chat"
    "memory" -> "Memory"
    "file" -> "File"
    "workspace" -> "Workspace"
    "url" -> "Page"
    else -> kind.replaceFirstChar { it.uppercase() }
}

private fun refIcon(kind: String) = when (kind) {
    "note" -> OutisIcons.Notes
    "todo" -> OutisIcons.Tasks
    "chat" -> OutisIcons.Chat
    else -> MsgIcons.Attach
}

/** An attached image: the thumbnail (tap: full screen) and its "Caption" button (the vision text editor, chat/renderer.js:985). */
@Composable
private fun AttachmentChip(a: Attachment, onRegenerate: (() -> Unit)?) {
    var full by remember { mutableStateOf(false) }
    var caption by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        Box(Modifier.clip(OutisShapes.control).clickable { full = true }) {
            AuthImage("/api/upload/${a.id}?thumb=1", a.name, Modifier.heightIn(max = 160.dp).widthIn(max = 220.dp))
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(a.name, style = OutisText.meta, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.widthIn(max = 150.dp))
            LinkButton("Caption", onClick = { caption = true })
        }
    }
    if (full) FullImage("/api/upload/${a.id}", a.name) { full = false }
    if (caption) VisionEditorSheet(a, onRegenerate) { caption = false }
}

// ── assistant ───────────────────────────────────────────────────

@Composable
private fun AssistantMessage(item: ChatItem.Assistant, cb: MessageCallbacks) {
    val latest = item.key == cb.latestAssistantKey
    val m = item.meta
    val c = MaterialTheme.colorScheme
    var more by remember { mutableStateOf(false) }
    var stats by remember { mutableStateOf(false) }
    var modelInfo by remember { mutableStateOf(false) }
    var context by remember { mutableStateOf(false) }
    var grants by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf(false) }
    val label = ModelLabels.answer(m, m.personaName ?: cb.persona)
    val dot = ModelLabels.hue(m.model ?: m.requestedModel)?.let { c.label(Color.hsl(it, 0.55f, 0.65f)) } ?: c.primary
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        InjectedLines(item.lookoutNotes)
        item.continuation?.let { ContinuationLine(it) }
        OutisCard(contentPadding = PaddingValues(start = Space.md, end = Space.md, top = Space.md, bottom = Space.xxs)) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                RoleLine(label, dot, remember(m.finishedAt) { roleTime(m.finishedAt) }, onName = { modelInfo = true }) {
                    item.personaTag?.let { dev.outis.app.core.ui.components.Badge(it, tone = dev.outis.app.core.ui.components.BadgeTone.Neutral) }
                }
                AssistantBlocks(item.blocks, streaming = false, onRetry = if (latest && !cb.running) ({ cb.onRetry(item) }) else null, censor = cb.censor)
                if (m.edited) Text("[Message edited]", style = OutisText.meta, color = c.muted)
                Sources(m, cb)
                val stoppedLine = item.stopped && !m.cancelled && !m.resumed
                if (stoppedLine || m.cutOff) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(if (m.cutOff) "Answer cut off" else if (m.cutByRestart) "Outis restarted; this answer was cut" else "Stopped", modifier = Modifier.weight(1f, fill = false), style = MaterialTheme.typography.labelSmall, color = c.muted)
                        if (latest && !cb.running && m.cutByRestart) LinkButton("Regenerate", onClick = { cb.onRegenerate(item) })
                        if (latest && !cb.running && !(m.cutByRestart && item.blocks.isEmpty())) LinkButton("Continue", onClick = cb.onContinue)
                    }
                }
                AnswerFooter(item, latest, cb, onStats = { stats = true }, onMore = { more = true }, onContext = { context = true }, onGrants = { grants = true })
            }
        }
        if (latest && !cb.running) finishedAt(m.finishedAt, LocalChatWork.current.words)?.let {
            Text(it, style = OutisText.meta, color = c.muted, modifier = Modifier.padding(horizontal = Space.sm))
        }
        if (latest && item.needsTools && cb.personaChatMode && !cb.running) {
            var gone by remember(item.key) { mutableStateOf(false) }
            if (!gone) Pill("Switch to Generalist (can use tools)", icon = OutisIcons.Agent, variant = PillVariant.Input,
                onClick = { gone = true; cb.onSwitchPersona("generalist") }, onRemove = { gone = true })
        }
    }
    if (more) {
        ActionSheet(
            title = null,
            onDismiss = { more = false },
            actions = buildList {
                add(SheetAction("Copy", MsgIcons.Copy) { cb.onCopy(item.answerText()) })
                if (latest && !cb.running) add(SheetAction("Regenerate", OutisIcons.Refresh) { cb.onRegenerate(item) })
                add(SheetAction("Branch from here", MsgIcons.Branch) { cb.onBranch(item) })
                if (latest && !cb.running) {
                    add(SheetAction("Rewrite shorter", MsgIcons.Edit) { cb.onRewrite(item, false) })
                    add(SheetAction("Explain simpler", MsgIcons.Edit) { cb.onRewrite(item, true) })
                }
                if (!cb.running && item.dbId != null) add(SheetAction("Edit", MsgIcons.Edit) { cb.onEditAnswer(item) })
                add(SheetAction("Save to wiki", OutisIcons.Notes) { cb.onSaveToWiki(item) })
                if (!cb.running) {
                    add(SheetAction("Save as skill", MsgIcons.Layers) { cb.onSaveSkill(item) })
                    add(SheetAction("Update skill...", MsgIcons.Layers) { cb.onUpdateSkill(item) })
                }
                if (cb.ttsAvailable && cb.speakingKey == item.key) add(SheetAction(if (cb.speakingPaused) "Resume reading" else "Pause reading", SpeakIcon) { cb.onPauseReading() })
                if (cb.ttsAvailable) add(SheetAction(if (cb.speakingKey == item.key) "Stop reading" else "Read aloud", if (cb.speakingKey == item.key) OutisIcons.Stop else SpeakIcon) { cb.onReadAloud(item) })
                if (MessageStats.hasAny(m)) add(SheetAction("Message stats", MsgIcons.Stats) { stats = true })
                if (m.manifest != null) add(SheetAction("What the model saw", MsgIcons.Layers) { cb.onShowManifest(item) })
                if (!cb.running && item.dbId != null) add(SheetAction("Delete", MsgIcons.Trash, danger = true) { cb.onDelete(item) })
            },
        )
    }
    if (stats) StatsSheet(m, cb.sessionCost) { stats = false }
    if (modelInfo) ModelInfoSheet(m) { modelInfo = false }
    if (context) ContextSheet(m, onManifest = if (m.manifest != null) ({ context = false; cb.onShowManifest(item) }) else null, onCompact = { context = false; cb.onCompact() }) { context = false }
    if (grants) GrantsSheet(cb.grants, onRemove = { grants = false; cb.onRemoveGrant(it) }, onRemoveAll = { grants = false; cb.onRemoveAllGrants() }) { grants = false }
}

/** The answer footer (chat/renderer.js:2745, 3080, 3248; trust/grants.js:189): metrics | actions | context ring, grants. */
@Composable
private fun AnswerFooter(item: ChatItem.Assistant, latest: Boolean, cb: MessageCallbacks, onStats: () -> Unit, onMore: () -> Unit, onContext: () -> Unit, onGrants: () -> Unit) {
    val m = item.meta
    val c = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
        MessageStats.footerLabel(m)?.let { t ->
            Text(
                t, style = OutisText.meta, color = c.muted,
                modifier = Modifier.clip(OutisShapes.control).clickable(onClick = onStats).padding(horizontal = Space.xs, vertical = Space.sm)
                    .semantics { contentDescription = "Message stats: $t" },
            )
            FooterDivider()
        }
        if (m.manifest != null) OutisIconButton(MsgIcons.Layers, "What the model saw", onClick = { cb.onShowManifest(item) }, size = Dimens.controlSmall, tint = c.muted)
        OutisIconButton(MsgIcons.Copy, "Copy", onClick = { cb.onCopy(item.answerText()) }, size = Dimens.controlSmall, tint = c.muted)
        if (latest) OutisIconButton(OutisIcons.Refresh, "Regenerate", onClick = { cb.onRegenerate(item) }, enabled = !cb.running, size = Dimens.controlSmall, tint = c.muted)
        OutisIconButton(OutisIcons.More, "More actions", onClick = onMore, size = Dimens.controlSmall, tint = c.muted)
        val pct = m.contextPercent?.takeIf { it > 0 }
        val showGrants = latest && cb.grants.isNotEmpty()
        if (pct != null || showGrants) FooterDivider()
        pct?.let {
            Row(
                Modifier.clip(OutisShapes.control).clickable(onClick = onContext).padding(horizontal = Space.xs, vertical = Space.sm)
                    .semantics { contentDescription = "${"%.0f".format(it)}% context used" },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                ContextRing(it)
                Text("${"%.0f".format(it)}%", style = OutisText.meta, color = if (it >= 70) c.warn else c.muted)
            }
        }
        if (showGrants) {
            val names = cb.grants.take(2).joinToString(", ") { it.label } + if (cb.grants.size > 2) " +${cb.grants.size - 2}" else ""
            Row(
                Modifier.clip(OutisShapes.control).clickable(onClick = onGrants).padding(horizontal = Space.xs, vertical = Space.sm)
                    .semantics { contentDescription = "${cb.grants.size} tool${if (cb.grants.size == 1) "" else "s"} kept for this chat: ${cb.grants.joinToString { it.label }}. Show the list" },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(MsgIcons.Wrench, null, Modifier.size(14.dp), tint = c.muted)
                Spacer(Modifier.width(Space.xs))
                Text(names, style = OutisText.meta, color = c.muted, maxLines = 1)
            }
        }
    }
}

@Composable
private fun FooterDivider() {
    VerticalDivider(Modifier.height(16.dp).padding(horizontal = Space.xs), thickness = Borders.width, color = MaterialTheme.colorScheme.divider)
}

/**
 * Sources (chat/renderer.js:4856-4886): the research or web sources box, the raw findings box, "Open Visual Report"
 * on a research answer, and the memories-used pill.
 */
@Composable
private fun Sources(m: AnswerMeta, cb: MessageCallbacks) {
    val ctx = LocalContext.current
    val env = LocalChatEnv.current
    if (m.researchSources.isNotEmpty()) SourcesBox("Research sources", m.researchSources)
    else if (m.webSources.isNotEmpty()) SourcesBox("Web sources", m.webSources)
    if (m.findings.isNotEmpty()) SourcesBox("findings", m.findings, findings = true)
    if (m.research && cb.sessionId != null) {
        GhostButton("Open Visual Report", small = true, icon = FindingsIcon, onClick = { openInBrowser(ctx, env.absolute("/api/research/report/${cb.sessionId}")) })
    }
    val mems = m.usedMemories.ifEmpty { m.memories.map { dev.outis.app.feature.chat.render.UsedMemory("recalled", it) } }
    if (mems.isNotEmpty()) MemoriesPill(mems) { cb.onOpenFeature("memory", null) }
}

@Composable
fun ContextRing(percent: Double, modifier: Modifier = Modifier) {
    val p = (percent / 100.0).toFloat().coerceIn(0f, 1f)
    Box(modifier.padding(end = Space.xs).size(16.dp), contentAlignment = Alignment.Center) {
        CircularProgressIndicator(
            progress = { p },
            modifier = Modifier.size(14.dp),
            strokeWidth = 2.dp,
            color = if (percent >= 85) MaterialTheme.colorScheme.error else if (percent >= 70) MaterialTheme.colorScheme.warn else MaterialTheme.colorScheme.primary,
            trackColor = MaterialTheme.colorScheme.divider,
        )
    }
}

// ── sheets ──────────────────────────────────────────────────────

/** "Message stats" (chat/renderer.js:3165-3197). */
@Composable
private fun StatsSheet(m: AnswerMeta, sessionCost: Double?, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Message stats", icon = MsgIcons.Stats, fullHeight = false) {
        val rows = MessageStats.rows(m, sessionCost)
        val groups = mutableListOf(mutableListOf<Pair<String, String>>())
        rows.forEach { if (it.first.isEmpty()) groups += mutableListOf<Pair<String, String>>() else groups.last() += it }
        groups.filter { it.isNotEmpty() }.forEach { g ->
            CardGroup(null) { g.forEachIndexed { i, (k, v) -> ListRow(k, meta = v, divider = i < g.lastIndex) } }
        }
        m.contextPercent?.takeIf { it > 0 }?.let { pct ->
            val c = MaterialTheme.colorScheme
            Text(
                "Context: ${"%.0f".format(pct)}% used", style = MaterialTheme.typography.bodySmall,
                color = if (pct >= 85) c.error else if (pct >= 70) c.warn else c.muted,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
            )
        }
        if (m.estimated) Text("~ estimated token count", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
    }
}

/** Model info (chat/renderer.js:1570): the full name, the route that answered, what was asked for. */
@Composable
private fun ModelInfoSheet(m: AnswerMeta, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = ModelLabels.short(m.model ?: m.requestedModel), icon = OutisIcons.Agent, fullHeight = false) {
        val rows = listOfNotNull(
            "Model" to (m.model ?: m.requestedModel ?: ModelLabels.BRAND).substringAfterLast('/'),
            (m.endpointLabel ?: m.requestedEndpointLabel)?.let { "Provider" to it },
            m.requestedModel?.takeIf { !ModelLabels.same(it, m.model) && m.model != null }?.let { "Requested" to it.substringAfterLast('/') },
            m.requestedEndpointLabel?.takeIf { it != m.endpointLabel && m.endpointLabel != null }?.let { "Requested route" to it },
            m.contextLength?.let { "Context" to "%,d tokens".format(it) },
        )
        CardGroup(null) { rows.forEachIndexed { i, (k, v) -> ListRow(k, meta = v, divider = i < rows.lastIndex) } }
    }
}

/** The context ring's popup ("Context Window", chat/renderer.js:3248ff): used / total, Compact at 70%. */
@Composable
private fun ContextSheet(m: AnswerMeta, onManifest: (() -> Unit)?, onCompact: () -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Context Window", fullHeight = false) {
        val pct = m.contextPercent ?: 0.0
        val used = m.requestTokens ?: m.inputTokens
        androidx.compose.material3.LinearProgressIndicator(
            progress = { (pct / 100).toFloat().coerceIn(0f, 1f) },
            modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
            color = if (pct >= 70) MaterialTheme.colorScheme.warn else MaterialTheme.colorScheme.primary,
            trackColor = MaterialTheme.colorScheme.divider,
        )
        val rows = listOfNotNull(
            "Model" to (m.model ?: "Unknown").substringAfterLast('/'),
            "Usage" to "${"%.0f".format(pct)}%" + (used?.let { " · %,d used".format(it) } ?: ""),
            m.contextLength?.let { "Window" to "%,d total".format(it) },
        )
        CardGroup(null) { rows.forEachIndexed { i, (k, v) -> ListRow(k, meta = v, divider = i < rows.lastIndex) } }
        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (pct >= 70) PrimaryButton("Compact context", onClick = onCompact, small = true)
            onManifest?.let { GhostButton("What the model saw", onClick = it, small = true) }
        }
    }
}

/** The tools kept for this chat (trust/grants.js:241-264): Remove one, Remove all; Undo comes as a snackbar. */
@Composable
private fun GrantsSheet(grants: List<ToolGrant>, onRemove: (ToolGrant) -> Unit, onRemoveAll: () -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Tools kept for this chat", icon = MsgIcons.Wrench, fullHeight = false) {
        Text(
            "Offered with every message.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
        )
        CardGroup(null) {
            grants.forEachIndexed { i, g ->
                ListRow(
                    "Remove ${g.label}" + if (!g.active) " (switched off)" else "",
                    subtitle = g.name,
                    icon = OutisIcons.Cross,
                    divider = i < grants.lastIndex,
                    onClick = { onRemove(g) },
                )
            }
        }
        if (grants.size > 1) {
            CardGroup(null) { ListRow("Remove all", danger = true, icon = MsgIcons.Trash, onClick = onRemoveAll) }
        }
    }
}

// ── blocks ──────────────────────────────────────────────────────

@Composable
fun AssistantBlocks(blocks: List<Block>, streaming: Boolean, onRetry: (() -> Unit)? = null, censor: Boolean = false) {
    val marks = remember(blocks) { ClaimMarks.marks(blocks) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        blocks.forEachIndexed { i, b ->
            when (b) {
                is Block.Steer -> SteerBubble(b.text, b.questionAnswers)
                is Block.Text -> RichText(LookoutMarks.strip(b.markdown).let { if (marks.isEmpty()) it else ClaimMarks.apply(it, marks) }, censor = censor, cache = !streaming)
                is Block.Thinking -> ThinkingBlock(b, live = streaming && i == blocks.lastIndex)
                is Block.Tool -> ToolRow(b)
                is Block.Image -> ImageBlock(b)
                is Block.Note -> NoteRow(b, onRetry, blocks)
            }
        }
    }
}

/** A notice or Server check note; "Retry" when the note offers it (chat/renderer.js:4036-4063). */
@Composable
private fun NoteRow(b: Block.Note, onRetry: (() -> Unit)?, blocks: List<Block> = emptyList()) {
    val c = MaterialTheme.colorScheme
    var open by remember { mutableStateOf(false) }
    var call by remember { mutableStateOf<Block.Tool?>(null) }
    Column {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = if (b.items.isNotEmpty()) Modifier.clickable { open = !open } else Modifier) {
            Icon(OutisIcons.Warning, null, Modifier.size(14.dp), tint = if (b.retry) c.error else c.muted)
            Spacer(Modifier.width(Space.sm))
            Column(Modifier.weight(1f)) {
                Text(b.text, style = MaterialTheme.typography.bodySmall, color = c.muted)
                b.detail?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted) }
            }
            if (b.retry && onRetry != null) GhostButton("Retry", onClick = onRetry, small = true, icon = OutisIcons.Refresh)
            if (b.items.isNotEmpty()) Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(Dimens.iconSmall), tint = c.muted)
        }
        if (open) b.items.forEach { it2 ->
            Column(Modifier.padding(start = Space.xl, top = Space.xs)) {
                Text(it2.s("text").orEmpty(), style = MaterialTheme.typography.bodySmall)
                it2.s("args")?.let { Text("Sent: $it", style = OutisText.meta, color = c.muted) }
                it2.s("result")?.let { Text("Reply: $it", style = OutisText.meta, color = c.muted) }
                it2.s("why")?.let { Text((if (b.checkKind == "unverified_claims") "Why unsure: " else "Missing: ") + it, style = OutisText.meta, color = c.muted) }
                val tool = it2.s("call_id")?.let { id -> blocks.filterIsInstance<Block.Tool>().firstOrNull { t -> t.callId == id } }
                if (tool != null) LinkButton("Jump to call", onClick = { call = tool })
            }
        }
    }
    call?.let { t ->
        OutisSheet(onDismiss = { call = null }, title = t.name, icon = OutisIcons.Tool) {
            ToolDetailsBody(t, codeSection = { title, text -> CodeSection(title, text) }, diffSection = { DiffSection(it) })
        }
    }
}

/**
 * Markdown plus KaTeX blocks, inline Mermaid and SVG visuals. The server's long-list overflow links
 * ("...and N more notes") open the hidden rows in place; with [censor] on, sensitive matches are blurred
 * until tapped (chat/censor.js).
 */
@Composable
fun RichText(markdown: String, censor: Boolean = false, cache: Boolean = true) {
    val display by ChatDisplayPrefs.values.collectAsState()
    var openMore by remember(markdown) { mutableStateOf(emptySet<String>()) }
    var revealed by remember(markdown) { mutableStateOf(emptySet<Int>()) }
    val blur = censor || display.blur
    val segs = remember(markdown, openMore, revealed, blur, display.textEmojis) {
        val key = dev.outis.app.feature.chat.render.RichTextCache.Key(markdown, openMore, revealed, blur, display.textEmojis)
        if (cache) dev.outis.app.feature.chat.render.RichTextCache.segments(key, ::richSegments) else richSegments(key)
    }
    val outer = androidx.compose.ui.platform.LocalUriHandler.current
    val local = remember(outer) {
        object : androidx.compose.ui.platform.UriHandler {
            override fun openUri(uri: String) {
                dev.outis.app.feature.chat.render.MoreLists.idOf(uri)?.let { id -> openMore = if (id in openMore) openMore - id else openMore + id; return }
                if (uri.startsWith("outis-reveal:")) { uri.removePrefix("outis-reveal:").toIntOrNull()?.let { revealed = revealed + it }; return }
                outer.openUri(uri)
            }
        }
    }
    androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalUriHandler provides local) {
        segs.forEach { s ->
            when (s) {
                is Segment.Markdown -> MarkdownText(s.text, body = MaterialTheme.typography.bodyLarge, cache = cache)
                is Segment.Math -> MathBlock(s.tex)
                is Segment.Mermaid -> MermaidBlock(s.source)
                is Segment.Svg -> dev.outis.app.feature.chat.render.SvgBlock(s.svg)
                is Segment.Media -> dev.outis.app.feature.chat.render.MediaSet(s.items)
            }
        }
    }
}

/** Mentions, more-lists, emoji and censor rewrites, then the split into markdown / math / mermaid / SVG. */
internal fun richSegments(k: dev.outis.app.feature.chat.render.RichTextCache.Key): List<Segment> {
    val more0 = dev.outis.app.feature.chat.render.EntityMentions.apply(dev.outis.app.feature.chat.render.MoreLists.apply(k.markdown, k.openMore))
    val more = if (k.textEmojis) ChatDisplayPrefs.deEmojifyMarkdown(more0) else more0
    return MarkdownSegments.split(if (k.blur) dev.outis.app.feature.chat.render.Censor.apply(more, k.revealed) else more)
}

/**
 * Rendered markdown. [body] defaults to the surrounding body text (bodyMedium: project goals, task notes,
 * reports, workspace files); chat messages pass bodyLarge, the chat's reading size.
 */
@Composable
fun MarkdownText(markdown: String, body: TextStyle = MaterialTheme.typography.bodyMedium, cache: Boolean = false) {
    val colors = markdownColor(
        text = MaterialTheme.colorScheme.onSurface,
        codeBackground = MaterialTheme.colorScheme.codeBg,
        inlineCodeBackground = MaterialTheme.colorScheme.codeBg,
        dividerColor = MaterialTheme.colorScheme.divider,
    )
    val typography = markdownTypography(
        h1 = MaterialTheme.typography.headlineSmall,
        h2 = MaterialTheme.typography.titleLarge,
        h3 = MaterialTheme.typography.titleMedium,
        h4 = MaterialTheme.typography.titleSmall,
        h5 = MaterialTheme.typography.titleSmall,
        h6 = MaterialTheme.typography.titleSmall,
        text = body,
        paragraph = body,
        ordered = body,
        bullet = body,
        list = body,
        code = OutisText.code,
        inlineCode = OutisText.code,
    )
    val components = markdownComponents(
        codeBlock = { MarkdownCodeBlock(it.content, it.node, it.typography.code) { c, lang, st -> CodeBlockWithHeader(c, lang, st) } },
        codeFence = { MarkdownCodeFence(it.content, it.node, it.typography.code) { c, lang, st -> CodeBlockWithHeader(c, lang, st) } },
        checkbox = { com.mikepenz.markdown.m3.elements.MarkdownCheckBox(it.content, it.node, it.typography.text) },
    )
    val parsed = if (cache) remember(markdown) { dev.outis.app.feature.chat.render.MarkdownCache.get(markdown) } else null
    SelectionContainer {
        if (parsed != null) {
            Markdown(state = parsed, colors = colors, typography = typography, components = components, modifier = Modifier.fillMaxWidth())
        } else {
            val state = rememberMarkdownState(markdown, retainState = true)
            if (cache) LaunchedEffect(state, markdown) {
                val done = state.state.first { it is com.mikepenz.markdown.model.State.Success && it.content == markdown }
                dev.outis.app.feature.chat.render.MarkdownCache.put(markdown, done as com.mikepenz.markdown.model.State.Success)
            }
            Markdown(markdownState = state, colors = colors, typography = typography, components = components, modifier = Modifier.fillMaxWidth())
        }
    }
}

/**
 * A fenced or indented code block: a bordered box with a header row (the language, Run, Edit and a Copy button
 * labelled "Copy code" for TalkBack and tests), then the highlighted code ([CodeBlockFull]).
 */
@Composable
private fun CodeBlockWithHeader(code: String, language: String?, style: TextStyle) {
    CodeBlockFull(code, language) { current -> MarkdownHighlightedCode(current, language, style, showHeader = false) }
}

@Composable
private fun ThinkingBlock(b: Block.Thinking, live: Boolean) {
    var open by rememberSaveable { mutableStateOf(false) }
    val compact = !ChatDisplayPrefs.values.collectAsState().value.showThinking
    val c = MaterialTheme.colorScheme
    Column(
        Modifier
            .fillMaxWidth()
            .clip(OutisShapes.control)
            .border(Borders.width, c.border, OutisShapes.control)
            .clickable { open = !open }
            .padding(horizontal = Space.md, vertical = Space.sm)
            .animateContentSize(),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(Dimens.iconSmall), tint = c.muted)
            Spacer(Modifier.width(Space.sm))
            val label = when {
                live -> "Thinking"
                b.seconds != null -> "Thought for ${b.seconds.toDoubleOrNull()?.let { "%.0f".format(it) } ?: b.seconds} s"
                else -> "Thinking"
            }
            Text(label, style = MaterialTheme.typography.bodySmall, color = c.muted)
            if (live) {
                Spacer(Modifier.width(Space.sm))
                InlineSpinner(size = 12.dp)
            }
        }
        if (open) {
            SelectionContainer {
                Text(b.text, style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.padding(top = Space.sm))
            }
        } else if (live && !compact) {
            Text(
                b.text.takeLast(240),
                style = MaterialTheme.typography.bodySmall,
                color = c.muted,
                maxLines = 3,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(top = Space.xs),
            )
        }
    }
}

/** A tool row: a bordered card with the state icon, name and plain-words line, verdict; tap for details. */
@Composable
private fun ToolRow(t: Block.Tool) {
    var sheet by remember { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    Row(
        Modifier
            .fillMaxWidth()
            .clip(OutisShapes.control)
            .background(c.background)
            .border(Borders.width, c.border, OutisShapes.control)
            .clickable { sheet = true }
            .padding(horizontal = Space.md, vertical = Space.sm),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        when (t.state) {
            ToolState.RUNNING -> InlineSpinner()
            ToolState.DONE -> Icon(OutisIcons.Check, null, Modifier.size(Dimens.iconSmall), tint = c.success)
            ToolState.FAILED -> Icon(OutisIcons.Cross, null, Modifier.size(Dimens.iconSmall), tint = c.error)
            ToolState.HELD -> Icon(OutisIcons.Waiting, null, Modifier.size(Dimens.iconSmall), tint = c.warn)
        }
        Spacer(Modifier.width(Space.sm))
        Column(Modifier.weight(1f)) {
            Text(
                t.label?.lineSequence()?.firstOrNull()?.takeIf { it.isNotBlank() && it != t.name }?.let { "${t.name} · $it" } ?: t.name,
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            t.verdict?.takeIf { it.isNotBlank() }?.let {
                Text(it, style = OutisText.meta, color = c.muted)
            }
        }
        val target = remember(t.raw) { t.raw?.let(dev.outis.app.feature.chat.render.ToolTargets::of) }
        target?.let { ToolTargetButton(it) } ?: Icon(OutisIcons.ChevronRight, null, Modifier.size(Dimens.iconSmall), tint = c.muted)
    }
    if (sheet) {
        OutisSheet(onDismiss = { sheet = false }, title = t.name, icon = OutisIcons.Tool) {
            ToolDetailsBody(t, codeSection = { title, text -> CodeSection(title, text) }, diffSection = { DiffSection(it) })
        }
    }
}

@Composable
private fun CodeSection(title: String, text: String) {
    val cb = androidx.compose.ui.platform.LocalClipboardManager.current
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = Space.sm)) {
        Text(title, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
        LinkButton("Copy", onClick = { cb.setText(androidx.compose.ui.text.AnnotatedString(text)) })
    }
    SelectionContainer {
        Text(
            text,
            style = OutisText.code,
            modifier = Modifier.fillMaxWidth().clip(OutisShapes.control).background(MaterialTheme.colorScheme.codeBg)
                .border(Borders.width, MaterialTheme.colorScheme.border, OutisShapes.control)
                .horizontalScroll(rememberScrollState()).padding(Space.sm),
        )
    }
}

@Composable
private fun DiffSection(diff: String) {
    Text("DIFF", style = OutisText.section, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(top = Space.md))
    Column(
        Modifier.fillMaxWidth().clip(OutisShapes.control).background(MaterialTheme.colorScheme.codeBg)
            .border(Borders.width, MaterialTheme.colorScheme.border, OutisShapes.control)
            .horizontalScroll(rememberScrollState()).padding(Space.sm),
    ) {
        diff.lineSequence().forEach { line ->
            val color = when {
                line.startsWith("+++") || line.startsWith("---") -> MaterialTheme.colorScheme.muted
                line.startsWith("+") -> MaterialTheme.colorScheme.success
                line.startsWith("-") -> MaterialTheme.colorScheme.error
                line.startsWith("@@") -> MaterialTheme.colorScheme.primary
                else -> MaterialTheme.colorScheme.onSurface
            }
            Text(line, style = OutisText.code, color = color, softWrap = false)
        }
    }
}

// ── images ──────────────────────────────────────────────────────

/** An image from the server, through the shared authenticated Coil loader (core/ui/AuthImages.kt). */
@Composable
fun AuthImage(url: String, description: String?, modifier: Modifier = Modifier, animate: Boolean = false) {
    val env = LocalChatEnv.current
    val api = env.api
    if (api == null) {
        Text("Image not available", modifier.padding(Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        return
    }
    dev.outis.app.core.ui.ServerImage(api, url, description, modifier, ContentScale.Fit, baseUrl = env.baseUrl, animate = animate)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun FullImage(url: String, description: String?, onLongPress: (() -> Unit)? = null, animate: Boolean = false, onDismiss: () -> Unit) {
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Box(Modifier.fillMaxSize().combinedClickable(onClick = onDismiss, onLongClick = onLongPress), contentAlignment = Alignment.Center) {
                AuthImage(url, description, Modifier.fillMaxSize(), animate = animate)
                OutisIconButton(OutisIcons.Back, "Close", onClick = onDismiss, modifier = Modifier.align(Alignment.TopStart))
            }
        }
    }
}

/**
 * A generated image (chat/renderer.js:2458 buildImageBubble): tap for full screen, long-press (or the footer's
 * "...") for Save, Share, Copy prompt, Attach to new prompt, Open in gallery, Edit in image editor, Delete image;
 * the model / size / quality / cost line under it.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun ImageBlock(b: Block.Image) {
    val env = LocalChatEnv.current
    val ctx = LocalContext.current
    val cb = LocalMessageCallbacks.current
    val scope = rememberCoroutineScope()
    var full by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var agentEdit by remember { mutableStateOf(false) }
    val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
    val c = MaterialTheme.colorScheme
    val head by androidx.compose.runtime.produceState<ByteArray?>(null, b.url) { value = env.imageHead(b.url) }
    val kind = remember(b.url, head) { ChatImageKind.of(b.url, head) }
    var playing by remember(b.url) { mutableStateOf(false) }
    val still = ChatImageKind.stillUrl(b.url, b.imageId, kind)
    val play = ChatImageKind.playUrl(b.url, b.imageId, kind)
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Box(Modifier.clip(OutisShapes.control).combinedClickable(onClick = { full = true }, onLongClick = { menu = true })) {
            if (playing && kind.animated) AuthImage(play, b.prompt, Modifier.fillMaxWidth().heightIn(max = 360.dp), animate = true)
            else AuthImage(still, b.prompt, Modifier.fillMaxWidth().heightIn(max = 360.dp))
            if (kind.animated) {
                Text("Animated", style = OutisText.meta, color = c.onSurface,
                    modifier = Modifier.align(Alignment.BottomStart).padding(Space.xs).clip(OutisShapes.pill).background(c.card).padding(horizontal = Space.xs))
                OutisIconButton(if (playing) OutisIcons.Pause else OutisIcons.Play,
                    if (playing) "Stop animation" else "Play animation", onClick = { playing = !playing }, modifier = Modifier.align(Alignment.Center))
            }
        }
        b.prompt?.let { Text(it, style = OutisText.meta, color = c.muted, maxLines = 2, overflow = TextOverflow.Ellipsis) }
        Row(verticalAlignment = Alignment.CenterVertically) {
            dev.outis.app.feature.chat.render.ImageCost.line(b.model, b.size, b.quality, animated = kind.animated)?.let {
                Text(it, style = OutisText.meta, color = c.muted, modifier = Modifier.weight(1f))
            } ?: Spacer(Modifier.weight(1f))
            if (cb != null) OutisIconButton(MsgIcons.Attach, "Attach image to new prompt", onClick = { cb.onAttachImage(b) }, size = Dimens.controlSmall, tint = c.muted)
            OutisIconButton(OutisIcons.More, "More actions", onClick = { menu = true }, size = Dimens.controlSmall, tint = c.muted)
        }
    }
    if (full) FullImage(if (kind.animated) play else still, b.prompt, onLongPress = { menu = true }, animate = kind.animated) { full = false }
    if (menu) {
        val name = "outis-${System.currentTimeMillis()}.png"
        ActionSheet(
            title = null,
            onDismiss = { menu = false },
            actions = listOfNotNull(
                SheetAction("Open image", OutisIcons.OpenExternal) { full = true },
                SheetAction("Save to Pictures", MsgIcons.Download) {
                    scope.launch {
                        val bytes = env.imageBytes(env.absolute(b.url))
                        val ok = bytes != null && saveImageToGallery(ctx, bytes, name) != null
                        cb?.onSnack?.invoke(if (ok) "Saved to Pictures" else "Could not save the image", null, null)
                    }
                },
                SheetAction("Share") { scope.launch { env.imageBytes(env.absolute(b.url))?.let { shareImage(ctx, it, name) } } },
                b.prompt?.let { p -> SheetAction("Copy prompt", MsgIcons.Copy) { clipboard.setText(androidx.compose.ui.text.AnnotatedString(p)) } },
                cb?.let { SheetAction("Attach image to new prompt", MsgIcons.Attach) { it.onAttachImage(b) } },
                b.imageId?.takeIf { cb != null }?.let { id -> SheetAction("Open in gallery", GalleryIcon) { cb!!.onOpenFeature("gallery", id) } },
                b.imageId?.takeIf { cb != null }?.let { id -> SheetAction("Edit in image editor", MsgIcons.Edit) { cb!!.onOpenFeature("gallery", id) } },
                b.imageId?.takeIf { b.model?.startsWith("make_visual") == true }?.let { SheetAction("Edit with agent", MsgIcons.Edit) { agentEdit = true } },
                cb?.let { SheetAction("Move image to Trash", MsgIcons.Trash, danger = true) { confirmDelete = true } },
            ),
        )
    }
    if (agentEdit) b.imageId?.let { VisualEditSheet(it) { agentEdit = false } }
    if (confirmDelete) {
        OutisDialog(
            onDismiss = { confirmDelete = false },
            title = "Move this image to Trash?",
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Move to Trash", onClick = { confirmDelete = false; cb?.onDeleteImage(b) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { confirmDelete = false }, small = true) },
        )
    }
}

// ── markers ─────────────────────────────────────────────────────

/**
 * Persona handoff (agent/personaChooser.js:277 buildHandoffCard: "Switched from X to Y", Undo, the handoff notes, polled
 * while they are written) or a compaction marker (chat/summaries.js:396 buildCompactionMarker: kind, when, folded,
 * tokens; expanded: figures, the handoff document with Copy, "Show folded messages").
 */
@Composable
private fun MarkerView(m: ChatItem.Marker, cb: MessageCallbacks) {
    var open by remember { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    val env = LocalChatEnv.current
    OutisCard(contentPadding = PaddingValues(horizontal = Space.md, vertical = Space.sm)) {
        if (m.kind == "handoff") {
            val h = m.meta["handoff"]?.obj()
            val marker = h.s("marker_id") ?: m.dbId
            var live by remember(m.key) { mutableStateOf<kotlinx.serialization.json.JsonObject?>(null) }
            val status = live?.s("status") ?: h.s("status")
            val recap = live?.s("recap") ?: h.s("recap")
            LaunchedEffect(m.key, open) {
                val api = env.api ?: return@LaunchedEffect
                val sid = cb.sessionId ?: return@LaunchedEffect
                if (!open || marker == null || !recap.isNullOrBlank() || (status != null && status != "pending")) return@LaunchedEffect
                repeat(40) {
                    dev.outis.app.core.platform.events.awaitAppVisible()
                    val r = attempt { api.get("/api/personas/handoff/$sid/$marker").jsonOrEmpty() }.getOrNull()
                    if (r != null && r.s("status") != null && r.s("status") != "pending") { live = r; return@LaunchedEffect }
                    kotlinx.coroutines.delay(1500)
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    "Switched from ${h?.get("from")?.obj()?.s("name") ?: "previous persona"} to ${h?.get("to")?.obj()?.s("name") ?: "new persona"}" +
                        if (h.s("source") == "auto") " (suggested by the assistant)" else "",
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.weight(1f).clickable { open = !open },
                )
                if (marker != null && !cb.running) LinkButton("Undo", onClick = { cb.onUndoHandoff(marker) })
                OutisIconButton(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, if (open) "Hide handoff notes" else "Show handoff notes", onClick = { open = !open }, size = Dimens.controlSmall, tint = c.muted)
            }
            if (open) {
                when {
                    !recap.isNullOrBlank() -> RichText(recap)
                    status == "pending" || (status == null && live == null) -> Text("Writing handoff notes\u2026", style = MaterialTheme.typography.bodySmall, color = c.muted)
                    status == "failed" -> Text("No handoff notes (the summary model did not answer); the new persona reads the earlier messages.", style = MaterialTheme.typography.bodySmall, color = c.muted)
                    else -> Text("Short chat: the new persona reads the earlier messages directly.", style = MaterialTheme.typography.bodySmall, color = c.muted)
                }
            }
            return@OutisCard
        }
        val stats = m.meta["compaction"]?.obj()
        val label = Compaction.label(stats)
        Row(Modifier.fillMaxWidth().clickable { open = !open }, verticalAlignment = Alignment.CenterVertically) {
            Text(label, style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.weight(1f))
            Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(Dimens.iconSmall), tint = c.muted)
        }
        if (open) {
            Compaction.details(stats).forEach { Text(it, style = OutisText.meta, color = c.muted) }
            Text("Handoff document: what the model got in place of the folded messages.", style = MaterialTheme.typography.bodySmall, color = c.muted, modifier = Modifier.padding(top = Space.xs))
            if (m.text.isNotBlank()) RichText(m.text) else Text("The handoff document is not in this marker.", style = MaterialTheme.typography.bodySmall)
            var folded by remember(m.key) { mutableStateOf<List<kotlinx.serialization.json.JsonObject>?>(null) }
            var showFolded by remember(m.key) { mutableStateOf(false) }
            val scope = rememberCoroutineScope()
            Row {
                if (m.text.isNotBlank()) LinkButton("Copy", onClick = { cb.onCopy(m.text) })
                stats.s("summary_id")?.let { sumId ->
                    LinkButton(if (showFolded) "Hide folded messages" else "Show folded messages", onClick = {
                        if (showFolded) { showFolded = false; return@LinkButton }
                        val api = env.api ?: return@LinkButton
                        val sid = cb.sessionId ?: return@LinkButton
                        scope.launch {
                            try {
                                folded = api.get("/api/session/$sid/summaries/$sumId/originals").jsonOrEmpty().a("messages").mapNotNull { it.obj() }
                                showFolded = true
                            } catch (e: kotlinx.coroutines.CancellationException) {
                                throw e
                            } catch (e: Exception) {
                                cb.onSnack(e.userText("Could not load the folded messages"), null, null)
                            }
                        }
                    })
                }
            }
            if (showFolded) {
                val list = folded.orEmpty()
                if (list.isEmpty()) Text("No archived messages for this summary.", style = MaterialTheme.typography.bodySmall, color = c.muted)
                list.forEach { fm ->
                    val tools = fm.a("tools").mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content }
                    Column(Modifier.fillMaxWidth().padding(top = Space.sm)) {
                        Text(
                            (if (fm.s("role") == "user") "You" else if (fm.b("compacted")) "Earlier summary" else "Assistant") + if (tools.isNotEmpty()) " \u00b7 tools: " + tools.joinToString(", ") else "",
                            style = OutisText.meta, color = c.muted,
                        )
                        RichText(fm.s("content").orEmpty())
                    }
                }
            }
        }
    }
}

/** The compaction marker's words (chat/summaries.js:200-265 compactionLabel / compactionDetails). */
object Compaction {
    private val kinds = mapOf("auto" to "Auto", "manual" to "Manual", "recap" to "Recap")

    /** chat/summaries.js formatTokens: 98123 -> "98.1k". */
    fun tokens(n: Int?): String {
        val v = (n ?: 0).coerceAtLeast(0).toDouble()
        return when {
            v >= 1e6 -> if (v >= 1e7) "%.0fM".format(java.util.Locale.ROOT, v / 1e6) else "%.1fM".format(java.util.Locale.ROOT, v / 1e6)
            v >= 1000 -> if (v >= 1e5) "%.0fk".format(java.util.Locale.ROOT, v / 1000) else "%.1fk".format(java.util.Locale.ROOT, v / 1000)
            else -> v.toLong().toString()
        }
    }

    private fun pct(t: Int?, w: Int?) = if (w != null && w > 0) ((t ?: 0) * 100.0 / w).let { kotlin.math.round(it).toInt() } else null

    private fun whenText(iso: String?): String {
        val t = dev.outis.app.core.ui.RelTime.parse(iso)?.atZone(java.time.ZoneId.systemDefault()) ?: return ""
        val today = java.time.LocalDate.now()
        val time = DateText.time(t)
        return if (t.toLocalDate() == today) time else DateText.monthDay(t) + ", " + time
    }

    fun label(s: kotlinx.serialization.json.JsonObject?): String {
        val before = s.i("tokens_before") ?: 0
        val after = s.i("tokens_after") ?: 0
        val pb = pct(before, s.i("window"))
        val pa = pct(after, s.i("window"))
        val folded = s.i("folded") ?: 0
        return listOf(
            if (s.s("kind") == "recap") "Recap used as context" else "Context compacted",
            kinds[s.s("kind")] ?: "Auto",
            whenText(s.s("at")),
            if (folded > 0) "$folded message${if (folded == 1) "" else "s"} folded" else "",
            if (before > 0 || after > 0) "${tokens(before)} \u2192 ${tokens(after)} tokens" + (if (pb != null) " ($pb% \u2192 $pa%)" else "") else "",
        ).filter { it.isNotEmpty() }.joinToString(" \u00b7 ")
    }

    fun details(s: kotlinx.serialization.json.JsonObject?): List<String> {
        val out = mutableListOf<String>()
        out += "${kinds[s.s("kind")] ?: "Auto"} compaction" + whenText(s.s("at")).takeIf { it.isNotEmpty() }?.let { " \u00b7 $it" }.orEmpty()
        if ((s.i("messages_before") ?: 0) > 0 || (s.i("folded") ?: 0) > 0) {
            out += "Messages: ${s.i("messages_before") ?: 0} \u2192 ${s.i("messages_after") ?: 0} (${s.i("folded") ?: 0} folded into the summary)"
        }
        if ((s.i("tokens_before") ?: 0) > 0 || (s.i("tokens_after") ?: 0) > 0) {
            val w = s.i("window")
            out += "Tokens: ${tokens(s.i("tokens_before"))} \u2192 ${tokens(s.i("tokens_after"))}" +
                (if (w != null && w > 0) " of a ${tokens(w)} window (${pct(s.i("tokens_before"), w)}% \u2192 ${pct(s.i("tokens_after"), w)}%)" else "")
        }
        s.s("history_file")?.takeIf { it.isNotEmpty() }?.let {
            out += "Compacted from the saved history $it (the summary model failed on the chat itself)"
        }
        s.s("model")?.let { out += "Written by $it" }
        return out
    }
}

// ── "What the model saw" ────────────────────────────────────────

/** `metadata.prompt_manifest` parts (static/js/agent/promptManifestView.js); a part's full text via prompt-part/{hash}. */
@Composable
fun ManifestSheet(manifest: kotlinx.serialization.json.JsonObject, loadPart: suspend (String) -> String?, onDismiss: () -> Unit) {
    var openHash by remember { mutableStateOf<String?>(null) }
    var partText by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(openHash) {
        partText = null
        openHash?.let { partText = loadPart(it) ?: "No longer kept on the server." }
    }
    val parts = manifest.a("parts").mapNotNull { it.obj() }
    OutisSheet(onDismiss = onDismiss, title = "What the model saw", icon = MsgIcons.Layers) {
        manifest.i("tokens")?.let {
            Text("$it tokens", style = OutisText.meta, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        }
        CardGroup(null) {
            parts.forEachIndexed { idx, p ->
                val hash = p.s("hash")
                Column(
                    Modifier.fillMaxWidth().clickable(enabled = hash != null) { openHash = if (openHash == hash) null else hash }
                        .padding(horizontal = Space.md, vertical = Space.sm),
                    verticalArrangement = Arrangement.spacedBy(Space.xxs),
                ) {
                    Row {
                        Text(p.s("label") ?: p.s("kind") ?: "part", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                        p.i("tokens")?.let { Text("$it tok", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
                    }
                    if (p.s("trusted") == "false") Text("Outside content", style = OutisText.meta, color = MaterialTheme.colorScheme.warn)
                    if (openHash == hash && hash != null) {
                        Text(partText ?: "Loading", style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode))
                    } else {
                        p.s("preview")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 3, overflow = TextOverflow.Ellipsis) }
                    }
                }
                if (idx < parts.lastIndex) OutisDivider()
            }
        }
    }
}

private val RoundedLg = OutisShapes.card

object MsgIcons {
    val Copy: ImageVector get() = OutisIcons.Copy
    val Edit: ImageVector get() = OutisIcons.Edit
    val Panel: ImageVector get() = OutisIcons.Dock
    val Layers: ImageVector get() = OutisIcons.Layers
    val Wrench: ImageVector get() = OutisIcons.Wrench
    val Stats: ImageVector get() = OutisIcons.ChartNoAxesColumn
    val Branch: ImageVector get() = OutisIcons.GitBranch
    val Template: ImageVector get() = OutisIcons.LayoutTemplate
    val Trash: ImageVector get() = OutisIcons.Trash
    val Attach: ImageVector get() = OutisIcons.Paperclip
    val Globe: ImageVector get() = OutisIcons.Globe
    val Download: ImageVector get() = OutisIcons.Download
}

private val SpeakIcon: ImageVector get() = OutisIcons.Volume2
private val GalleryIcon: ImageVector get() = OutisIcons.Gallery

