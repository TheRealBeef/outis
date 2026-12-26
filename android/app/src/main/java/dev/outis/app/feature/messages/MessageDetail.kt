package dev.outis.app.feature.messages

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.heightIn
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.ServerImage
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.launch

/** One message: markdown body, actions, and for automation messages the reply thread + Reply box. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun MessageDetailPane(vm: MessagesViewModel, ctx: FeatureContext, s: MessagesState, snack: SnackbarHostState?, onBack: () -> Unit) {
    val m = s.detail
    Scaffold(
        topBar = {
            OutisTopBar(
                m?.let { MessagesLogic.sourceLabel(it) } ?: "Message",
                onBack = onBack,
                subtitle = m?.createdAt?.let { MessagesLogic.fullTime(it) }?.takeIf { it.isNotBlank() },
                accentTitle = false,
            ) {
                if (m != null) {
                    if (m.read && !m.archived) OutisIconButton(OutisIcons.Mail, contentDescription = "Mark unread", onClick = { vm.setRead(m, false) })
                    if (m.archived) OutisIconButton(OutisIcons.ArchiveRestore, contentDescription = "Move to inbox", onClick = { vm.setArchived(m, false) })
                    else OutisIconButton(OutisIcons.Archive, contentDescription = "Archive", onClick = { vm.setArchived(m, true) })
                    OutisIconButton(OutisIcons.Trash, contentDescription = "Delete", onClick = { vm.askDelete(m) })
                }
            }
        },
        snackbarHost = { snack?.let { OutisSnackbarHost(it) } },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        when {
            m == null && s.detailError != null -> ErrorState(s.detailError, onRetry = { s.selectedId?.let(vm::select) }, modifier = Modifier.padding(pad))
            m == null -> LoadingState(Modifier.padding(pad))
            else -> LazyColumn(Modifier.fillMaxSize().padding(pad)) {
                item(key = "body") {
                    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) { MarkdownText(m.body) }
                }
                m.attachments.filter { it.url.isNotBlank() }.forEachIndexed { i, pic ->
                    item(key = "pic:$i:${pic.id ?: pic.url}") {
                        OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                            MessagePictureView(ctx, pic)
                        }
                    }
                }
                if (m.questions.isNotEmpty()) item(key = "questions:${m.id}") {
                    MessageQuestionsView(m, onSubmit = { rows -> vm.answer(m, rows) }, onError = { msg -> vm.notices.tryEmit(msg) })
                }
                item(key = "actions") {
                    FlowRow(
                        Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
                        horizontalArrangement = Arrangement.spacedBy(Space.sm),
                        verticalArrangement = Arrangement.spacedBy(Space.sm),
                    ) {
                        MessagesLogic.chatId(m)?.let { sid ->
                            GhostButton("Open chat", onClick = { ctx.openChatFrom(sid, MessagesUnread.KEY, m.id) }, icon = OutisIcons.Chat, small = true)
                        }
                        MessagesLogic.automationArg(m)?.let { arg ->
                            GhostButton(if (arg.startsWith("run:")) "Open automation run" else "Open automation",
                                onClick = { ctx.openFeature("automations", arg) }, icon = OutisIcons.Automations, small = true)
                        }
                    }
                }
                if (m.thread.isNotEmpty()) {
                    item(key = "thread-head") { SectionHeader("Replies", count = m.thread.size) }
                    m.thread.forEachIndexed { i, e ->
                        item(key = "thr:${e.id ?: i}") {
                            OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) { ThreadEntry(e, MessagesLogic.sourceLabel(m)) }
                        }
                    }
                }
                if (m.canReply) item(key = "reply") {
                    ReplyBox(pending = MessagesLogic.replyPending(m.thread), onSend = { text -> vm.reply(m, text) },
                        onError = { msg -> vm.notices.tryEmit(msg) })
                }
            }
        }
    }
}

/** One picture of a message, as the chat's image cards show it: a still first (an animation plays on Play, the
 * web's reduced-motion start), its alt text under it; tap a Gallery picture to open it in the Gallery. */
@Composable
private fun MessagePictureView(ctx: FeatureContext, pic: MessagePicture) {
    val c = MaterialTheme.colorScheme
    var playing by remember(pic.url) { mutableStateOf(false) }
    val still = MessagesLogic.stillUrl(pic)
    val open: (() -> Unit)? = pic.id?.takeIf { pic.kind == "gallery" }?.let { id -> { ctx.openFeature("gallery", id) } }
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Box(Modifier.fillMaxWidth().clip(OutisShapes.control).let { if (open != null) it.clickable(onClick = open) else it }) {
            ServerImage(ctx.container.api, if (playing) pic.url else still, pic.alt?.takeIf { it.isNotBlank() } ?: "Picture",
                Modifier.fillMaxWidth().heightIn(max = 360.dp), animate = playing)
            if (pic.animated) {
                OutisIconButton(if (playing) OutisIcons.Pause else OutisIcons.Play,
                    contentDescription = if (playing) "Stop animation" else "Play animation",
                    onClick = { playing = !playing }, modifier = Modifier.align(Alignment.Center))
            }
        }
        pic.alt?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted) }
    }
}

@Composable
private fun ThreadEntry(e: MessageThreadEntry, source: String) {
    val c = MaterialTheme.colorScheme
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        val who = if (e.role == "user") "You" else source
        Text(listOfNotNull(who, MessagesLogic.fullTime(e.at).takeIf { it.isNotBlank() }).joinToString(" · "),
            style = MaterialTheme.typography.labelMedium, color = c.muted)
        when {
            e.role != "user" && e.status == "pending" -> Text("Answering…", style = MaterialTheme.typography.bodySmall, color = c.muted)
            e.role != "user" && e.status == "failed" -> Text(e.text.ifBlank { "The reply failed." }, color = c.error, style = MaterialTheme.typography.bodyMedium)
            e.role != "user" && e.noMessage -> Text("No message sent", style = MaterialTheme.typography.bodySmall, color = c.muted)
            e.role == "user" -> Text(e.text, style = MaterialTheme.typography.bodyMedium)
            else -> MarkdownText(e.text)
        }
    }
}

/** Reply to the automation's message; it answers in the thread (pending until the run's live ping). */
@Composable
private fun ReplyBox(pending: Boolean, onSend: suspend (String) -> Unit, onError: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        OutisTextField(
            text, { text = it }, Modifier.fillMaxWidth(),
            placeholder = if (pending) "Answering your last reply…" else "Reply: ask for more detail…",
            singleLine = false, minLines = 2, maxLines = 6, enabled = !pending && !sending,
        )
        PrimaryButton("Reply", onClick = {
            val t = text.trim()
            if (t.isEmpty()) return@PrimaryButton
            sending = true
            scope.launch {
                try { onSend(t); text = "" } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { onError(e.userText()) }
                sending = false
            }
        }, enabled = !pending && text.isNotBlank(), loading = sending, small = true)
    }
}
