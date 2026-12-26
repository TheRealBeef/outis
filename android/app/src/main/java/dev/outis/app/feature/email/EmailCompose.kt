package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.EuDatePicker
import dev.outis.app.core.ui.rememberEuDatePickerState
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Box
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.CardHeader
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/** One recipient field (To / Cc / Bcc): chips plus the text being typed. */
class RecipientField {
    val chips = mutableStateListOf<Recipient>()
    var text by mutableStateOf("")
    /** Tokens typed that are not addresses; send is blocked until they are fixed. */
    val invalid = mutableStateListOf<String>()

    fun set(header: String) {
        chips.clear(); invalid.clear()
        val p = Recipients.parse(header)
        chips.addAll(p.valid); invalid.addAll(p.invalid)
    }

    /** Turns typed text into chips (on separator, Enter or leaving the field). */
    fun commit() {
        if (text.isBlank()) return
        val p = Recipients.parse(text)
        p.valid.filter { r -> chips.none { it.address.equals(r.address, true) } }.forEach(chips::add)
        text = p.invalid.joinToString(", ")
        invalid.clear(); invalid.addAll(p.invalid)
    }

    fun add(r: Recipient) {
        if (chips.none { it.address.equals(r.address, true) }) chips.add(r)
        text = ""; invalid.clear()
    }

    fun header(): String { commit(); return Recipients.join(chips) }
    val isEmpty: Boolean get() = chips.isEmpty() && text.isBlank()
}

data class StagedAttachment(val token: String, val filename: String, val size: Long)

/** The composer's state; lives in the view model so rotation keeps the draft. */
class ComposeState(
    val mode: Quoting.Mode,
    accountId: String?,
    val sourceUid: String? = null,
    val sourceFolder: String? = null,
    val inReplyTo: String? = null,
    val references: String? = null,
    /** Quoted history (reply) or forwarded block, sent under the body, shown collapsed. */
    val quote: String = "",
    /** Run AI reply as soon as the composer opens (reader's AI reply). */
    val autoAi: Boolean = false,
    /** Original text for AI reply. */
    val originalBody: String = "",
    /** Forward: original attachments to stage as real attachments. */
    val forwardAttachments: List<EmailAttachment> = emptyList(),
) {
    var accountId by mutableStateOf(accountId)
    val to = RecipientField()
    val cc = RecipientField()
    val bcc = RecipientField()
    var showCcBcc by mutableStateOf(false)
    var subject by mutableStateOf("")
    var body by mutableStateOf(TextFieldValue(""))
    var quoteExpanded by mutableStateOf(false)
    val attachments = mutableStateListOf<StagedAttachment>()
    var uploading by mutableStateOf(0)
    var draftUid by mutableStateOf<String?>(null)
    var draftFolder by mutableStateOf<String?>(null)
    var lastSaved by mutableStateOf("")
    var initial = ""
    var sending by mutableStateOf(false)
    var aiRunning by mutableStateOf(false)
    var aiStarted = false
    var forwardStaged = false
    var aiJob: Job? = null

    fun fingerprint(): String = listOf(
        Recipients.join(to.chips) + to.text, Recipients.join(cc.chips) + cc.text, Recipients.join(bcc.chips) + bcc.text,
        subject, body.text, attachments.joinToString { it.token },
    ).joinToString("\u0001")

    val dirty: Boolean get() = fingerprint() != initial && fingerprint() != lastSaved

    fun outgoing(): OutgoingMail = OutgoingMail(
        accountId = accountId,
        to = to.header(), cc = cc.header(), bcc = bcc.header(),
        subject = subject.trim(),
        body = Quoting.composeBody(body.text, quote),
        inReplyTo = inReplyTo, references = references,
        attachments = attachments.map { it.token },
        sourceUid = sourceUid, sourceFolder = sourceFolder,
        draftUid = draftUid, draftFolder = draftFolder,
    )

    companion object {
        private fun niceDate(iso: String): String =
            dev.outis.app.core.ui.RelTime.parse(iso)?.atZone(ZoneId.systemDefault())?.let { DateText.weekdayDateTime(it) } ?: iso

        fun new(accountId: String?, to: String = ""): ComposeState =
            ComposeState(Quoting.Mode.NEW, accountId).apply { this.to.set(to); initial = fingerprint() }

        /** Reply / Reply all / Forward from a read message (static/js/mail/inbox.js:1113-1233). */
        fun from(mode: Quoting.Mode, item: MailItem, mail: ReadEmail, mine: List<String>, autoAi: Boolean = false): ComposeState {
            val original = Quoting.originalText(mail.body, mail.bodyHtml)
            val date = niceDate(mail.date)
            val quote = if (mode == Quoting.Mode.FORWARD) {
                Quoting.forwardBlock(date, mail.fromName, mail.fromAddress, mail.subject, mail.to, original)
            } else Quoting.replyQuote(date, mail.fromName, mail.fromAddress, original)
            val replying = mode != Quoting.Mode.FORWARD && mail.messageId.isNotBlank()
            val s = ComposeState(
                mode = mode,
                accountId = mail.accountId ?: item.accountId,
                sourceUid = item.row.uid,
                sourceFolder = item.folder,
                inReplyTo = mail.messageId.takeIf { replying },
                references = Quoting.references(mail.references, mail.messageId).takeIf { replying },
                quote = quote,
                autoAi = autoAi,
                originalBody = original,
                forwardAttachments = if (mode == Quoting.Mode.FORWARD) visibleAttachments(mail.attachments) else emptyList(),
            )
            val (to, cc) = Quoting.replyRecipients(mode, mail.fromAddress, mail.to, mail.cc, mine)
            s.to.set(to)
            s.cc.set(cc)
            s.showCcBcc = cc.isNotBlank()
            s.subject = Quoting.subjectFor(mode, mail.subject)
            s.initial = s.fingerprint()
            if (autoAi && !mail.cachedAiReply.isNullOrBlank()) {
                s.body = TextFieldValue(Quoting.cleanAiReply(mail.cachedAiReply))
                s.aiStarted = true
            }
            return s
        }
    }
}

// ── actions (in the view model scope so they survive leaving the screen) ───

fun EmailViewModel.saveDraft(s: ComposeState, silent: Boolean, then: (() -> Unit)? = null) = viewModelScope.launch {
    val print = s.fingerprint()
    try {
        val r = api.saveDraft(s.outgoing())
        if (!r.success) throw IllegalStateException(r.error ?: "Draft save failed")
        s.draftUid = (r.draftUid as? JsonPrimitive)?.contentOrNull ?: s.draftUid
        s.draftFolder = r.draftFolder ?: s.draftFolder
        s.lastSaved = print
        if (!silent) snack("Draft saved")
        then?.invoke()
    } catch (e: Exception) {
        if (!silent || then != null) snack(errorText(e, "Draft save failed"))
        then?.invoke()
    }
}

fun EmailViewModel.validate(s: ComposeState): String? {
    s.to.commit(); s.cc.commit(); s.bcc.commit()
    val bad = s.to.invalid + s.cc.invalid + s.bcc.invalid
    return when {
        bad.isNotEmpty() -> "Not an email address: ${bad.joinToString(", ")}"
        s.to.chips.isEmpty() -> "To and body are required"
        s.body.text.isBlank() -> if (s.inReplyTo != null) "Reply body is empty" else "To and body are required"
        s.uploading > 0 -> "Wait for the attachments to finish uploading"
        else -> null
    }
}

/** Send: an explicit tap; the recovery draft first, then `/send` (static/js/documents/index.js:6400-6560). No confirm, as the web. */
fun EmailViewModel.send(s: ComposeState) {
    validate(s)?.let { snack(it); return }
    s.sending = true
    viewModelScope.launch {
        try {
            attempt { api.saveDraft(s.outgoing()) }.getOrNull()?.takeIf { it.success }?.let { r ->
                s.draftUid = (r.draftUid as? JsonPrimitive)?.contentOrNull ?: s.draftUid
                s.draftFolder = r.draftFolder ?: s.draftFolder
            }
            val mail = s.outgoing()
            val r = api.send(mail)
            if (!r.success) throw IllegalStateException(r.error ?: "Could not send")
            s.lastSaved = s.fingerprint()
            closeCompose(s)
            snack("Message sent")
            s.sourceUid?.let { uid ->
                attempt { api.setDone(uid, s.sourceFolder ?: "INBOX", r.accountId ?: s.accountId, true) }
                items.firstOrNull { it.row.uid == uid && it.folder == (s.sourceFolder ?: "INBOX") }?.let { setDoneLocal(it) }
            }
            (s.to.chips + s.cc.chips + s.bcc.chips).distinctBy { it.address.lowercase() }.forEach { rcp ->
                launch { attempt { api.savePerson(rcp.name, rcp.address) } }
            }
        } catch (e: Exception) {
            snack(errorText(e, "Could not send") + if (s.draftUid != null) ". The draft is kept in Drafts." else "")
        } finally {
            s.sending = false
        }
    }
}

private fun EmailViewModel.setDoneLocal(item: MailItem) {
    val i = items.indexOfFirst { it.key == item.key }
    if (i >= 0) items[i] = item.copy(row = item.row.copy(isAnswered = true))
}

fun EmailViewModel.schedule(s: ComposeState, at: Instant) {
    validate(s)?.let { snack(it); return }
    s.sending = true
    viewModelScope.launch {
        try {
            val iso = DateTimeFormatter.ISO_INSTANT.format(at.atOffset(ZoneOffset.UTC).withNano(0).toInstant())
            val r = api.schedule(s.outgoing(), iso)
            if (!r.success) throw IllegalStateException(r.error ?: "Could not schedule")
            s.lastSaved = s.fingerprint()
            closeCompose(s)
            val local = DateText.dateTime(at.atZone(ZoneId.systemDefault()))
            snack("Scheduled for $local")
        } catch (e: Exception) {
            snack(errorText(e, "Could not schedule"))
        } finally { s.sending = false }
    }
}

fun EmailViewModel.closeCompose(s: ComposeState) {
    s.aiJob?.cancel()
    val i = stack.indexOfLast { it is EmailScreen.Compose && it.state === s }
    if (i > 0) stack.removeAt(i)
}

/** Leaving the composer keeps the work: unsaved edits are saved as a draft first (no confirm dialog). */
fun EmailViewModel.leaveCompose(s: ComposeState) {
    if (s.dirty && !s.sending && !(s.to.isEmpty && s.subject.isBlank() && s.body.text.isBlank() && s.attachments.isEmpty())) {
        saveDraft(s, silent = false)
    }
    closeCompose(s)
}

/** "Mark Unread" in the send menu: the source mail back to unread, then the draft is discarded (documents/index.js:7095-7104). */
fun EmailViewModel.markUnreadAndClose(s: ComposeState) {
    val uid = s.sourceUid
    if (uid != null) setRead(MailItem(s.accountId, s.sourceFolder ?: "INBOX", EmailRow(uid = uid, isRead = true)), false)
    discardCompose(s)
}

/** Discard: the mailbox draft (if any) goes to Trash with Undo; staged uploads are dropped. */
fun EmailViewModel.discardCompose(s: ComposeState) {
    closeCompose(s)
    viewModelScope.launch { s.attachments.forEach { api.removeUpload(it.token) } }
    val uid = s.draftUid
    if (uid != null) delete(MailItem(s.accountId, s.draftFolder ?: "Drafts", EmailRow(uid = uid)))
    else snack("Draft discarded")
}

fun EmailViewModel.uploadAttachment(s: ComposeState, context: Context, uri: Uri) {
    s.uploading++
    viewModelScope.launch {
        try {
            val (name, mime, bytes) = withContext(Dispatchers.IO) {
                val cr = context.contentResolver
                val name = cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                    if (c.moveToFirst()) c.getString(0) else null
                } ?: uri.lastPathSegment ?: "attachment"
                val mime = cr.getType(uri) ?: "application/octet-stream"
                val bytes = cr.openInputStream(uri)?.use { it.readBytes() } ?: throw IllegalStateException("Could not read $name")
                Triple(name, mime, bytes)
            }
            val r = api.upload(name, mime, bytes)
            if (!r.success || r.token == null) throw IllegalStateException(r.error ?: "Upload failed")
            s.attachments.add(StagedAttachment(r.token, r.filename ?: name, r.size))
        } catch (e: Exception) {
            snack(errorText(e, "Upload failed"))
        } finally { s.uploading-- }
    }
}

private fun EmailViewModel.stageForward(s: ComposeState) {
    if (s.forwardStaged || s.forwardAttachments.isEmpty()) return
    s.forwardStaged = true
    val uid = s.sourceUid ?: return
    s.forwardAttachments.forEach { a ->
        s.uploading++
        viewModelScope.launch {
            try {
                val r = api.stageAttachment(uid, a.index, s.sourceFolder ?: "INBOX", s.accountId)
                if (!r.success || r.token == null) throw IllegalStateException(r.error ?: "Could not attach ${a.filename}")
                s.attachments.add(StagedAttachment(r.token, r.filename ?: a.filename, r.size))
            } catch (e: Exception) { snack(errorText(e)) } finally { s.uploading-- }
        }
    }
}

/** AI reply via SSE into the body; stops if the user edits (static/js/documents/index.js:6840-6955). */
fun EmailViewModel.runAiReply(s: ComposeState, hint: String, fast: Boolean) {
    s.aiJob?.cancel()
    s.aiJob = viewModelScope.launch {
        val ready = attempt { api.aiReady() }.getOrNull()
        if (ready != null && !ready.ready) {
            snack(ready.error ?: "No model is set for AI reply. Set one in Settings > Roles.")
            return@launch
        }
        val before = s.body
        s.aiRunning = true
        try {
            var result: AiReplyResult? = null
            api.aiReply(
                to = s.to.header(), subject = s.subject, originalBody = s.originalBody,
                messageId = s.inReplyTo, uid = s.sourceUid, folder = s.sourceFolder, accountId = s.accountId,
                userHint = hint, fast = fast,
            ).collect { ev ->
                when (ev) {
                    is AiReplyEvent.Partial -> if (ev.text.isNotEmpty()) s.body = TextFieldValue(ev.text, TextRange(ev.text.length))
                    is AiReplyEvent.Done -> result = ev.result
                    is AiReplyEvent.Failed -> throw IllegalStateException(ev.message)
                }
            }
            val r = result ?: throw IllegalStateException("AI reply connection ended before completion")
            if (r.success && !r.reply.isNullOrBlank()) {
                val text = Quoting.cleanAiReply(r.reply)
                s.body = TextFieldValue(text, TextRange(text.length))
                snack("AI draft inserted (${r.modelUsed ?: "AI"})")
            } else {
                s.body = before
                val msg = r.error ?: "Failed to generate reply"
                if (r.retryable) snack(Snack(msg, "Retry") { runAiReply(s, hint, fast) }) else snack(msg)
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            s.body = before
            snack("AI reply failed: ${errorText(e, "Unable to reach the AI reply service")}")
        } finally {
            s.aiRunning = false
        }
    }
}

// ── UI ──────────────────────────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class, FlowPreview::class)
@Composable
fun ComposeScreen(vm: EmailViewModel, s: ComposeState, snackHost: SnackbarHostState) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var menu by remember { mutableStateOf(false) }
    var fromMenu by remember { mutableStateOf(false) }
    var aiDialog by remember { mutableStateOf(false) }
    var pickDate by remember { mutableStateOf(false) }
    var pickTime by remember { mutableStateOf<LocalDate?>(null) }
    var missingAttachment by remember { mutableStateOf(false) }
    // "No attachments found" (documents/index.js:6413-6418): a confirm on Send, never an action taken from the
    // words.
    fun trySend() { if (MissingAttachment.shouldWarn(s.body.text, s.attachments.size + s.uploading)) missingAttachment = true else vm.send(s) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        uris.forEach { vm.uploadAttachment(s, context, it) }
    }

    LaunchedEffect(s) {
        vm.loadConfig(s.accountId)
        if (s.mode == Quoting.Mode.FORWARD) vm.stageForward(s)
        if (s.autoAi && !s.aiStarted) { s.aiStarted = true; vm.runAiReply(s, "", fast = true) }
    }
    LaunchedEffect(s) {
        snapshotFlow { s.fingerprint() }.distinctUntilChanged().debounce(AUTOSAVE_MS).collect { print ->
            if (print != s.initial && print != s.lastSaved && !s.sending && !s.aiRunning && s.uploading == 0 &&
                (s.body.text.isNotBlank() || s.attachments.isNotEmpty())
            ) vm.saveDraft(s, silent = true)
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { dev.outis.app.core.ui.components.OutisSnackbarHost(snackHost) },
        topBar = {
            OutisTopBar(
                when (s.mode) { Quoting.Mode.NEW -> "New email"; Quoting.Mode.FORWARD -> "Forward"; else -> "Reply" },
                icon = EmailIcons.Compose,
                onBack = { vm.leaveCompose(s) },
            ) {
                OutisIconButton(EmailIcons.Attach, "Attach files", onClick = { picker.launch(arrayOf("*/*")) })
                if (s.sending) CircularProgressIndicator(Modifier.padding(Space.sm).size(Dimens.icon), strokeWidth = Borders.focused)
                else OutisIconButton(EmailIcons.Send, "Send", onClick = { trySend() }, enabled = !s.aiRunning, tint = MaterialTheme.colorScheme.accent)
                Box {
                    OutisIconButton(EmailIcons.More, "More actions", onClick = { menu = true })
                    DropdownMenu(menu, { menu = false }) {
                        DropdownMenuItem(text = { Text("Save Draft") }, onClick = { menu = false; vm.saveDraft(s, silent = false) })
                        DropdownMenuItem(text = { Text("Save as document") }, onClick = { menu = false; vm.saveAsDocument(s) })
                        DropdownMenuItem(text = { Text("Schedule Send...") }, leadingIcon = { Icon(EmailIcons.Clock, null) }, onClick = { menu = false; pickDate = true })
                        if (s.sourceUid != null) DropdownMenuItem(text = { Text("Mark Unread") }, leadingIcon = { Icon(EmailIcons.Unread, null) },
                            onClick = { menu = false; vm.markUnreadAndClose(s) })
                        DropdownMenuItem(text = { Text("AI reply") }, leadingIcon = { Icon(EmailIcons.Sparkle, null) }, onClick = { menu = false; aiDialog = true })
                        DropdownMenuItem(text = { Text(if (s.showCcBcc) "Hide Cc / Bcc" else "Cc / Bcc") }, onClick = { menu = false; s.showCcBcc = !s.showCcBcc })
                        OutisDivider()
                        DropdownMenuItem(text = { Text("Discard") }, leadingIcon = { Icon(EmailIcons.Trash, null) }, onClick = { menu = false; vm.discardCompose(s) })
                    }
                }
            }
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().imePadding().verticalScroll(rememberScrollState())) {
            if (s.aiRunning || s.uploading > 0) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (vm.enabledAccounts.size > 1) {
                Row(Modifier.fillMaxWidth().clickable { fromMenu = true }.padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("From", style = MaterialTheme.typography.labelLarge, modifier = Modifier.width(48.dp))
                    val acct = vm.accounts.firstOrNull { it.id == s.accountId } ?: vm.accounts.firstOrNull { it.isDefault }
                    Text(acct?.let { "${it.label} <${it.address}>" } ?: "Default account", maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                    Icon(EmailIcons.Chevron, null)
                    DropdownMenu(fromMenu, { fromMenu = false }) {
                        vm.enabledAccounts.forEach { a ->
                            DropdownMenuItem(text = { Text("${a.label} <${a.address}>") }, onClick = { fromMenu = false; s.accountId = a.id })
                        }
                    }
                }
                OutisDivider()
            }
            RecipientRow("To", s.to, vm)
            if (s.showCcBcc) {
                RecipientRow("Cc", s.cc, vm)
                RecipientRow("Bcc", s.bcc, vm)
            } else {
                LinkButton("Cc / Bcc", onClick = { s.showCcBcc = true }, modifier = Modifier.padding(start = Space.sm))
            }
            OutisTextField(
                value = s.subject, onValueChange = { s.subject = it },
                placeholder = "Subject",
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
            )
            MarkdownToolbar(s)
            OutisTextField(
                value = s.body,
                onValueChange = { v -> if (s.aiRunning) s.aiJob?.cancel(); s.body = v },
                placeholder = "Write your message (markdown: **bold**, *italic*, - lists)",
                singleLine = false,
                minLines = 10,
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
            )
            if (s.attachments.isNotEmpty()) {
                FlowRow(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    s.attachments.forEach { a ->
                        Pill(
                            "${a.filename} (${formatSize(a.size)})",
                            icon = EmailIcons.Attach,
                            variant = PillVariant.Input,
                            onRemove = {
                                s.attachments.remove(a)
                                scope.launch { vm.api.removeUpload(a.token) }
                            },
                        )
                    }
                }
            }
            if (s.quote.isNotBlank()) {
                OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), contentPadding = PaddingValues(0.dp)) {
                    CardHeader(
                        if (s.mode == Quoting.Mode.FORWARD) "Forwarded message" else "Quoted history",
                        icon = EmailIcons.Reply,
                        modifier = Modifier.clickable { s.quoteExpanded = !s.quoteExpanded },
                        action = { LinkButton(if (s.quoteExpanded) "Hide" else "Show", { s.quoteExpanded = !s.quoteExpanded }) },
                    )
                    if (s.quoteExpanded) {
                        OutisDivider()
                        Text(s.quote, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(Space.md))
                    }
                }
            }
            val savedNote = when {
                s.draftUid != null && s.lastSaved == s.fingerprint() -> "Draft saved in ${s.draftFolder ?: "Drafts"}"
                else -> null
            }
            savedNote?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(16.dp)) }
            Spacer(Modifier.heightIn(min = 48.dp))
        }
    }

    if (missingAttachment) {
        OutisDialog(
            onDismiss = { missingAttachment = false },
            title = "No attachments found",
            text = { Text("Your message mentions an attachment, but nothing is attached. Send anyway?") },
            confirmButton = { PrimaryButton("Send anyway", { missingAttachment = false; vm.send(s) }, small = true) },
            dismissButton = { GhostButton("Go back", { missingAttachment = false }, small = true) },
        )
    }
    if (aiDialog) {
        var hint by remember { mutableStateOf("") }
        OutisDialog(
            onDismiss = { aiDialog = false },
            title = "AI reply",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text("The model drafts in your writing style. Optional context:", style = MaterialTheme.typography.bodySmall)
                    OutisTextField(hint, { hint = it }, Modifier.fillMaxWidth(), placeholder = "Context note")
                }
            },
            confirmButton = { PrimaryButton("Draft reply", { aiDialog = false; vm.runAiReply(s, hint.trim(), fast = true) }, small = true) },
            dismissButton = { GhostButton("Full context", { aiDialog = false; vm.runAiReply(s, hint.trim(), fast = false) }, small = true) },
        )
    }
    if (pickDate) {
        val st = rememberEuDatePickerState(java.time.LocalDate.now())
        DatePickerDialog(
            onDismissRequest = { pickDate = false },
            confirmButton = {
                LinkButton("Next", onClick = {
                    pickDate = false
                    pickTime = st.selectedDateMillis?.let(DateText::pickerDay)
                })
            },
            dismissButton = { LinkButton("Cancel", onClick = { pickDate = false }) },
        ) { EuDatePicker(st) }
    }
    pickTime?.let { day ->
        val now = LocalTime.now().plusHours(1)
        val st = rememberTimePickerState(initialHour = now.hour, initialMinute = 0, is24Hour = true)
        OutisDialog(
            onDismiss = { pickTime = null },
            title = "Send at",
            text = { TimePicker(st) },
            confirmButton = {
                PrimaryButton("Schedule", {
                    pickTime = null
                    val at = day.atTime(st.hour, st.minute).atZone(ZoneId.systemDefault()).toInstant()
                    if (at.isBefore(Instant.now())) vm.snack("Pick a time in the future") else vm.schedule(s, at)
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { pickTime = null }, small = true) },
        )
    }
}

private const val AUTOSAVE_MS = 4000L

@Composable
private fun plainFieldColors() = TextFieldDefaults.colors(
    focusedContainerColor = MaterialTheme.colorScheme.background,
    unfocusedContainerColor = MaterialTheme.colorScheme.background,
)

/** Inserts markdown markers the server renders (`_md_to_email_html`, src/mail/routes.py:1813). */
@Composable
private fun MarkdownToolbar(s: ComposeState) {
    fun wrap(mark: String) {
        val v = s.body
        val sel = v.selection
        val t = v.text
        val inner = t.substring(sel.min, sel.max)
        val nt = t.substring(0, sel.min) + mark + inner + mark + t.substring(sel.max)
        s.body = TextFieldValue(nt, TextRange(sel.min + mark.length, sel.min + mark.length + inner.length))
    }
    fun linePrefix(prefix: String) {
        val v = s.body
        val start = v.text.lastIndexOf('\n', (v.selection.min - 1).coerceAtLeast(0)).let { if (it < 0 || v.selection.min == 0) 0 else it + 1 }
        val nt = v.text.substring(0, start) + prefix + v.text.substring(start)
        s.body = TextFieldValue(nt, TextRange(v.selection.min + prefix.length))
    }
    var linkFor by remember { mutableStateOf<TextRange?>(null) }
    androidx.compose.foundation.lazy.LazyRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Space.gutter, vertical = Space.xs),
        horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        item { GhostButton("B", { wrap("**") }, small = true) }
        item { GhostButton("I", { wrap("*") }, small = true) }
        item { GhostButton("S", { wrap("~~") }, small = true) }
        item { GhostButton("Code", { wrap("`") }, small = true) }
        item { GhostButton("Link", { linkFor = s.body.selection }, small = true) }
        item { GhostButton("Heading", { linePrefix("## ") }, small = true) }
        item { GhostButton("List", { linePrefix("- ") }, small = true) }
        item { GhostButton("1. List", { linePrefix("1. ") }, small = true) }
    }
    linkFor?.let { sel ->
        var url by remember { mutableStateOf("https://") }
        dev.outis.app.core.ui.components.OutisDialog(
            onDismiss = { linkFor = null },
            title = "Link",
            text = { dev.outis.app.core.ui.components.OutisTextField(url, { url = it.trim() }, placeholder = "https://example.com",
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Uri)) },
            confirmButton = {
                dev.outis.app.core.ui.components.PrimaryButton("Insert", {
                    val t = s.body.text
                    val a = sel.min.coerceIn(0, t.length); val b = sel.max.coerceIn(a, t.length)
                    val label = t.substring(a, b).ifBlank { url }
                    val md = "[$label]($url)"
                    s.body = TextFieldValue(t.substring(0, a) + md + t.substring(b), TextRange(a + md.length))
                    linkFor = null
                }, enabled = url.startsWith("http://") || url.startsWith("https://"), small = true)
            },
            dismissButton = { GhostButton("Cancel", { linkFor = null }, small = true) },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class, FlowPreview::class)
@Composable
private fun RecipientRow(label: String, f: RecipientField, vm: EmailViewModel) {
    var suggestions by remember { mutableStateOf<List<Recipient>>(emptyList()) }
    LaunchedEffect(f) {
        snapshotFlow { f.text }.debounce(250).collect { t ->
            val frag = Recipients.split(t).lastOrNull()?.trim().orEmpty()
            suggestions = if (frag.length < 2) emptyList() else attempt { vm.api.people(frag) }.getOrDefault(emptyList())
                .flatMap { p -> p.emails.map { Recipient(p.name, it) } }
                .filter { r -> f.chips.none { it.address.equals(r.address, true) } }
                .take(8)
        }
    }
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(verticalArrangement = Arrangement.spacedBy(Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            Text(label, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.muted, modifier = Modifier.width(Space.xxl + Space.sm).align(Alignment.CenterVertically))
            f.chips.forEach { r ->
                Pill(r.label, variant = PillVariant.Input, onRemove = { f.chips.remove(r) })
            }
        }
        OutisTextField(
            value = f.text,
            onValueChange = { v ->
                f.text = v
                if (Recipients.endsWithSeparator(v)) f.commit()
            },
            placeholder = "Add $label",
            errorText = if (f.invalid.isNotEmpty()) "Not an email address" else null,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
            keyboardActions = KeyboardActions(onNext = { f.commit() }),
            modifier = Modifier.fillMaxWidth(),
        )
        suggestions.forEach { r ->
            Row(Modifier.fillMaxWidth().clickable { f.add(r); suggestions = emptyList() }.padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(EmailIcons.Person, null, Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Column {
                    Text(r.label, style = MaterialTheme.typography.bodyMedium)
                    Text(r.address, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
    OutisDivider()
}

fun formatSize(bytes: Long): String = when {
    bytes >= 1_048_576 -> String.format(java.util.Locale.US, "%.1f MB", bytes / 1_048_576.0)
    bytes >= 1024 -> "${bytes / 1024} KB"
    else -> "$bytes B"
}
