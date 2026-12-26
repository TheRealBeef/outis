package dev.outis.app.feature.email

import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.components.Load
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.ui.input.pointer.pointerInput
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.CardHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.SectionHeader
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.openInBrowser
import kotlinx.coroutines.launch
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/** Reader: headers, the summary card (collapsible), then the body; actions as the web reader (mail/reader.js:330-390). */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ReaderScreen(
    vm: EmailViewModel,
    item: MailItem,
    snackHost: SnackbarHostState,
    serverUrl: String,
    showBack: Boolean,
    onClose: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var state by remember(item.key) { mutableStateOf<Load<ReadEmail>>(Load.Loading) }
    var attempt by remember(item.key) { mutableIntStateOf(0) }
    var remoteAllowed by remember(item.key) { mutableStateOf(false) }
    var inlineForced by remember(item.key) { mutableStateOf(false) }
    var sheet by remember { mutableStateOf(false) }
    var summary by remember(item.key) { mutableStateOf<String?>(null) }
    var summaryBusy by remember(item.key) { mutableStateOf(false) }
    var summaryOpen by remember(item.key) { mutableStateOf(false) }
    var summaryCollapsed by remember { mutableStateOf(vm.summaryCollapsed) }
    var translation by remember(item.key) { mutableStateOf<String?>(null) }
    var showQuoted by remember(item.key) { mutableStateOf(false) }
    var attachments by remember(item.key) { mutableStateOf<List<EmailAttachment>>(emptyList()) }
    var downloading by remember { mutableStateOf<Int?>(null) }
    var remind by remember { mutableStateOf(false) }
    var noteOpen by remember { mutableStateOf(false) }
    var confirmPermanent by remember { mutableStateOf(false) }
    var translatePick by remember { mutableStateOf(false) }
    var attSheet by remember { mutableStateOf<EmailAttachment?>(null) }
    var recipient by remember { mutableStateOf<Recipient?>(null) }
    var showSignature by remember(item.key) { mutableStateOf(false) }
    val saveFile = rememberSaveBytes("application/octet-stream") { vm.snack(it) }
    val saveZip = rememberSaveBytes("application/zip") { vm.snack(it) }

    LaunchedEffect(item.key, attempt) {
        state = Load.Loading
        vm.loadConfig(item.accountId)
        state = try {
            val m = vm.api.read(item.row.uid, item.folder, item.accountId)
            if (m.error != null) Load.Err(m.error) else {
                if (!m.markSeenFailed) vm.markReadLocal(item)
                summary = m.cachedSummary
                summaryOpen = !m.cachedSummary.isNullOrBlank()
                attachments = m.attachments
                if (m.attachments.isEmpty() && (m.attachmentsDeferred || item.row.hasAttachments)) {
                    scope.launch {
                        dev.outis.app.core.ui.attempt { vm.api.attachments(item.row.uid, item.folder, item.accountId) }
                            .onSuccess { attachments = it.attachments }
                    }
                }
                Load.Ok(m)
            }
        } catch (e: Exception) {
            Load.Err(errorText(e, "Failed to load email"))
        }
    }

    val mail = (state as? Load.Ok)?.value
    val current = vm.items.firstOrNull { it.key == item.key } ?: item

    fun reply(mode: Quoting.Mode, ai: Boolean = false) {
        val m = mail ?: return
        vm.push(EmailScreen.Compose(ComposeState.from(mode, current, m, vm.myAddresses, autoAi = ai)))
    }

    fun translate(language: String) {
        val m = mail ?: return
        scope.launch {
            try {
                val r = vm.api.translate(m, language)
                when {
                    r.success && r.sameLanguage -> vm.snack("Already in ${r.language ?: language}")
                    r.success && !r.translation.isNullOrBlank() -> translation = r.translation
                    else -> vm.snack(r.error ?: "Translation failed")
                }
            } catch (e: Exception) { vm.snack(errorText(e, "Translation failed")) }
        }
    }

    /** Opens (or [save]s) one attachment: bytes, then the system viewer or the save dialog. */
    fun fetchAttachment(a: EmailAttachment, save: Boolean) {
        downloading = a.index
        scope.launch {
            try {
                val bytes = vm.api.attachmentBytes(item.row.uid, a.index, item.folder, item.accountId)
                if (save) saveFile(a.filename, bytes)
                else EmailFileProvider.open(context, EmailFileProvider.write(context, a.filename, bytes), a.contentType)
            } catch (e: Exception) { vm.snack(errorText(e, "Could not open ${a.filename}")) }
            downloading = null
        }
    }

    val (prevItem, nextItem) = Siblings.of(vm.items, item.key)
    fun go(to: MailItem?) {
        if (to == null) return
        val i = vm.stack.indexOfLast { it is EmailScreen.Reader }
        if (i >= 0) vm.stack[i] = EmailScreen.Reader(to)
    }
    val swipeThreshold = with(androidx.compose.ui.platform.LocalDensity.current) { (Space.xxl * 2).toPx() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(snackHost) },
        topBar = {
            OutisTopBar(
                mail?.subject?.ifBlank { "(no subject)" } ?: "Email",
                onBack = if (showBack) onClose else null,
                accentTitle = false,
            ) {
                OutisIconButton(EmailIcons.Prev, "Previous email", onClick = { go(prevItem) }, enabled = prevItem != null)
                OutisIconButton(EmailIcons.Next, "Next email", onClick = { go(nextItem) }, enabled = nextItem != null)
                OutisIconButton(EmailIcons.Archive, "Archive", onClick = { vm.archive(current) { onClose() } })
                OutisIconButton(EmailIcons.Trash, "Move to Trash", onClick = { vm.delete(current) { onClose() } })
                OutisIconButton(EmailIcons.More, "More actions", onClick = { sheet = true }, enabled = mail != null)
            }
        },
    ) { pad ->
        when (val st = state) {
            Load.Loading -> Box(Modifier.padding(pad).fillMaxSize()) { LoadingState() }
            is Load.Err -> Box(Modifier.padding(pad).fillMaxSize()) { ErrorState(st.message, onRetry = { attempt++ }) }
            is Load.Ok -> {
                val m = st.value
                var dragged by remember(item.key) { mutableStateOf(0f) }
                Column(
                    Modifier.padding(pad).fillMaxSize()
                        .pointerInput(item.key, prevItem, nextItem) {
                            detectHorizontalDragGestures(
                                onDragStart = { dragged = 0f },
                                onDragEnd = {
                                    if (dragged < -swipeThreshold) go(nextItem) else if (dragged > swipeThreshold) go(prevItem)
                                    dragged = 0f
                                },
                                onHorizontalDrag = { _, d -> dragged += d },
                            )
                        }
                        .verticalScroll(rememberScrollState()),
                ) {
                    OutisCard(Modifier.padding(start = Space.gutter, end = Space.gutter, top = Space.md)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            SenderAvatar(m.fromName, m.fromAddress)
                            Spacer(Modifier.width(Space.md))
                            Column(Modifier.weight(1f)) {
                                Text(m.fromName.ifBlank { m.fromAddress }, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.accent,
                                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(m.fromAddress, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.clickable { recipient = Recipient(m.fromName, m.fromAddress) })
                            }
                            Text(longDate(m.date), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                        }
                        Spacer(Modifier.height(Space.sm))
                        Text(m.subject.ifBlank { "(no subject)" }, style = MaterialTheme.typography.titleMedium)
                        listOf("To" to m.to, "Cc" to m.cc).forEach { (label, line) ->
                            val parsed = Recipients.parse(line)
                            val people = parsed.valid
                            if (parsed.invalid.isNotEmpty()) Text("$label: ${parsed.invalid.joinToString(", ")}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            if (people.isNotEmpty()) FlowRow(Modifier.padding(top = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                Text("$label:", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.align(Alignment.CenterVertically))
                                people.forEach { p -> Pill(p.name.ifBlank { p.address }, variant = PillVariant.Input, onClick = { recipient = p }) }
                            }
                        }
                        if (vm.isUnified || vm.enabledAccounts.size > 1) {
                            Text(vm.accountLabel(item.accountId) + " · " + item.folder, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        }
                        val tags = current.row.tags + listOfNotNull("spam".takeIf { current.row.isSpam })
                        if (tags.isNotEmpty()) FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                            tags.forEach { t -> Badge(EmailTags.label(t), tone = if (t == "urgent" || t == "spam") BadgeTone.Error else BadgeTone.Accent) }
                        }
                        OutisDivider(Modifier.padding(vertical = Space.sm))
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton("AI reply", { reply(Quoting.Mode.REPLY, ai = true) }, icon = EmailIcons.Sparkle, small = true)
                            GhostButton("Reply", { reply(Quoting.Mode.REPLY) }, icon = EmailIcons.Reply, small = true)
                            if (Quoting.hasMultipleRecipients(m.to, m.cc)) GhostButton("Reply all", { reply(Quoting.Mode.REPLY_ALL) }, icon = EmailIcons.ReplyAll, small = true)
                            GhostButton("Forward", { reply(Quoting.Mode.FORWARD) }, icon = EmailIcons.Forward, small = true)
                        }
                    }
                    if (summaryOpen || summaryBusy) {
                        OutisCard(Modifier.padding(start = Space.gutter, end = Space.gutter, top = Space.sm), contentPadding = PaddingValues(0.dp)) {
                            CardHeader(
                                "Summary", icon = EmailIcons.Sparkle,
                                modifier = Modifier.clickable { summaryCollapsed = !summaryCollapsed; vm.summaryCollapsed = summaryCollapsed },
                                action = {
                                    OutisIconButton(if (summaryCollapsed) OutisIcons.ChevronRight else OutisIcons.ChevronDown, if (summaryCollapsed) "Expand" else "Collapse",
                                        onClick = { summaryCollapsed = !summaryCollapsed; vm.summaryCollapsed = summaryCollapsed }, size = Dimens.controlSmall)
                                },
                            )
                            if (!summaryCollapsed) {
                                OutisDivider()
                                Box(Modifier.padding(Space.md)) {
                                    when {
                                        summaryBusy -> CircularProgressIndicator(Modifier.size(Dimens.iconSmall), strokeWidth = Borders.focused)
                                        summary.isNullOrBlank() -> Row(verticalAlignment = Alignment.CenterVertically) {
                                            Text("No AI summary generated.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                                            GhostButton("Generate now", {
                                                summaryBusy = true
                                                scope.launch {
                                                    try {
                                                        val r = vm.api.summarize(m, item.folder, item.accountId)
                                                        if (r.success && !r.summary.isNullOrBlank()) summary = r.summary
                                                        else vm.snack(summaryError(r))
                                                    } catch (e: Exception) { vm.snack(errorText(e, "Failed to summarize")) }
                                                    summaryBusy = false
                                                }
                                            }, small = true)
                                        }
                                        else -> SelectionContainer { Text(summary!!, style = MaterialTheme.typography.bodyMedium) }
                                    }
                                }
                            }
                        }
                    }
                    translation?.let { t ->
                        OutisCard(Modifier.padding(start = Space.gutter, end = Space.gutter, top = Space.sm), title = "Translation", icon = EmailIcons.Translate,
                            headerAction = { OutisIconButton(EmailIcons.Close, "Hide translation", onClick = { translation = null }, size = Dimens.controlSmall) }) {
                            SelectionContainer { Text(t) }
                        }
                    }
                    val visible = visibleAttachments(attachments)
                    if (visible.isNotEmpty()) {
                        SectionHeader("Attachments", count = visible.size, action = if (visible.size > 4) {
                            {
                                LinkButton("Download all", {
                                    scope.launch {
                                        try {
                                            val zip = vm.api.attachmentsZip(item.row.uid, item.folder, item.accountId)
                                            vm.snack("Downloading ${visible.size} attachments")
                                            saveZip("email-${item.row.uid}-attachments.zip", zip)
                                        } catch (e: Exception) { vm.snack(errorText(e, "Could not download attachments")) }
                                    }
                                })
                            }
                        } else null)
                        FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            visible.forEach { a ->
                                Pill(
                                    if (downloading == a.index) "Opening ${a.filename}…" else "${a.filename} (${formatSize(a.size)})",
                                    icon = EmailIcons.Attach,
                                    variant = PillVariant.Input,
                                    enabled = downloading == null,
                                    onClick = { attSheet = a },
                                )
                            }
                        }
                    }
                    Spacer(Modifier.height(Space.sm))
                    val html = m.bodyHtml
                    if (!html.isNullOrBlank()) {
                        val inlineAllowed = inlineForced || vm.inlineImagesShown(item.accountId)
                        val blockedRemote = !remoteAllowed && ImagePolicy.hasRemoteContent(html)
                        val blockedInline = !inlineAllowed && ImagePolicy.hasInlineImages(html)
                        if (blockedRemote || blockedInline) {
                            Banner(
                                if (blockedRemote) "Remote images blocked" else "Inline images hidden",
                                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                                icon = EmailIcons.Image,
                                actionLabel = "Load images",
                                onAction = { remoteAllowed = true; inlineForced = true },
                            )
                        }
                        EmailHtmlView(
                            html = html, uid = item.row.uid, folder = item.folder, accountId = item.accountId,
                            remoteAllowed = remoteAllowed, inlineAllowed = inlineAllowed, api = vm.api,
                            onLink = { url ->
                                if (url.startsWith("mailto:", true)) {
                                    val to = url.removePrefix("mailto:").removePrefix("MAILTO:").substringBefore('?')
                                    vm.push(EmailScreen.Compose(ComposeState.new(item.accountId, java.net.URLDecoder.decode(to, "UTF-8"))))
                                } else if (url.startsWith("http://", true) || url.startsWith("https://", true)) {
                                    openInBrowser(context, url)
                                }
                            },
                            modifier = Modifier.fillMaxWidth().padding(Space.xs),
                        )
                    } else {
                        val (main0, quoted) = Quoting.splitQuoted(m.body.orEmpty())
                        val (main, signature) = SignatureFold.split(main0)
                        SelectionContainer {
                            Text(main.ifBlank { "(no text)" }, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(Space.gutter))
                        }
                        if (signature != null) {
                            LinkButton(if (showSignature) "Hide signature" else "Signature", { showSignature = !showSignature }, modifier = Modifier.padding(horizontal = Space.gutter))
                            if (showSignature) SelectionContainer {
                                Text(signature, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
                            }
                        }
                        if (quoted != null) {
                            LinkButton(if (showQuoted) "Hide quoted text" else "Show quoted text", { showQuoted = !showQuoted }, modifier = Modifier.padding(horizontal = Space.gutter))
                            if (showQuoted) SelectionContainer {
                                Text(quoted, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
                            }
                        }
                    }
                    Spacer(Modifier.height(Space.xxl))
                }
            }
        }
    }

    if (sheet && mail != null) {
        val row = current.row
        ActionSheet(
            title = mail.subject.ifBlank { "(no subject)" },
            onDismiss = { sheet = false },
            actions = buildList {
                add(SheetAction("Summary", EmailIcons.Sparkle) { summaryOpen = true; summaryCollapsed = false })
                add(SheetAction("Translate", EmailIcons.Translate) { translatePick = true })
                add(SheetAction("Remind me", EmailIcons.Bell) { remind = true })
                add(SheetAction("Save to wiki", EmailIcons.Book) { vm.saveToWiki(current) })
                if ("email_rule" !in dev.outis.app.feature.wizards.Wizards.hidden.value) add(SheetAction("New rule for this sender", EmailIcons.Filter) {
                    val address = Regex("<([^>]+)>").find(mail.fromAddress)?.groupValues?.get(1) ?: mail.fromAddress.trim()
                    dev.outis.app.feature.wizards.Wizards.open("email_rule",
                        answers = if (address.isNotEmpty()) mapOf("from" to kotlinx.serialization.json.JsonPrimitive(address)) else emptyMap())
                })
                add(SheetAction(if (row.isRead) "Mark as Unread" else "Mark as Read", if (row.isRead) EmailIcons.Unread else EmailIcons.Read) { vm.setRead(current, !row.isRead) })
                add(SheetAction(if (row.isFlagged) "Unfavourite" else "Favourite (pin to top)", EmailIcons.Star) { vm.setFlag(current, !row.isFlagged) })
                add(SheetAction(if (row.isAnswered) "Mark as Not Done" else "Mark as Done", EmailIcons.Done) { vm.setDone(current, !row.isAnswered) })
                if (item.folder.contains("draft", ignoreCase = true)) {
                    add(SheetAction("Edit draft", EmailIcons.Edit) {
                        val s = ComposeState.new(item.accountId, mail.to).apply {
                            cc.set(mail.cc); showCcBcc = mail.cc.isNotBlank(); subject = mail.subject
                            body = androidx.compose.ui.text.input.TextFieldValue(Quoting.originalText(mail.body, mail.bodyHtml))
                            draftUid = item.row.uid; draftFolder = item.folder
                            initial = fingerprint(); lastSaved = initial
                        }
                        vm.push(EmailScreen.Compose(s))
                    })
                }
                add(SheetAction("Save sender to Entities", EmailIcons.Person) {
                    scope.launch {
                        try {
                            val saved = vm.api.savePerson(mail.fromName, mail.fromAddress)
                            vm.snack(if (saved) "Saved ${mail.fromName.ifBlank { mail.fromAddress }} to Entities" else "Already in Entities")
                        } catch (e: Exception) { vm.snack(errorText(e, "Could not save the sender")) }
                    }
                })
                add(SheetAction("Move to Archive", EmailIcons.Archive) { vm.archive(current) { onClose() } })
                add(SheetAction("Move to Spam", EmailIcons.Spam) { vm.moveToSpam(current) { if (nextItem != null) go(nextItem) else onClose() } })
                add(SheetAction("Open in web", EmailIcons.Web) {
                    openInBrowser(context, serverUrl.trimEnd('/') + "/#email=" + java.net.URLEncoder.encode(item.folder, "UTF-8") + ":" + item.row.uid)
                })
                add(SheetAction("Move to Trash", EmailIcons.Trash, danger = true) { vm.delete(current) { onClose() } })
                add(SheetAction("Delete forever", EmailIcons.Trash, danger = true) { confirmPermanent = true })
            },
        )
    }
    if (remind) RemindSheet(onDismiss = { remind = false }, onNote = { remind = false; noteOpen = true }) { due -> remind = false; vm.remind(current, due) }
    if (noteOpen) ReplyNoteDialog(current.row.subject.ifBlank { mail?.subject.orEmpty() }, onDismiss = { noteOpen = false }) { t -> noteOpen = false; vm.saveReplyPage(current, t) }
    if (translatePick) TranslateSheet(vm.translateLanguage(item.accountId), onDismiss = { translatePick = false }) { l -> translatePick = false; translate(l) }
    attSheet?.let { a ->
        val lower = a.filename.lowercase()
        val calendar = Regex("\\.(calendar|ics|ical)$").containsMatchIn(lower)
        val openable = Regex("\\.(pdf|docx|txt|md|markdown|eml)$").containsMatchIn(lower)
        ActionSheet(
            title = a.filename,
            onDismiss = { attSheet = null },
            actions = buildList {
                add(SheetAction("Open", EmailIcons.Attach) { fetchAttachment(a, save = false) })
                add(SheetAction("Download attachment", EmailIcons.Download) { fetchAttachment(a, save = true) })
                add(SheetAction("Share", EmailIcons.Send) {
                    scope.launch {
                        try {
                            val bytes = vm.api.attachmentBytes(item.row.uid, a.index, item.folder, item.accountId)
                            EmailFileProvider.share(context, EmailFileProvider.write(context, a.filename, bytes), a.contentType)
                        } catch (e: Exception) { vm.snack(errorText(e, "Could not share ${a.filename}")) }
                    }
                })
                if (calendar) add(SheetAction("Add to calendar", EmailIcons.Calendar) {
                    scope.launch {
                        try {
                            val bytes = vm.api.attachmentBytes(item.row.uid, a.index, item.folder, item.accountId)
                            val (added, skipped) = vm.api.importIcs(a.filename, bytes)
                            vm.snack(when {
                                added > 0 -> "$added item${if (added == 1) "" else "s"} added to the calendar"
                                skipped > 0 -> "Already on the calendar"
                                else -> "No dated events in this file"
                            })
                        } catch (e: Exception) { vm.snack("Couldn't add ${a.filename} to calendar: ${errorText(e, "Import failed")}") }
                    }
                })
                if (openable && !calendar) add(SheetAction("Open in document editor", EmailIcons.Doc) {
                    vm.snack("Opening ${a.filename}…")
                    scope.launch {
                        try { vm.openFeature("library", vm.api.attachmentAsDoc(item.row.uid, a.index, item.folder, item.accountId)) }
                        catch (e: Exception) { vm.snack("Couldn't open ${a.filename}: ${errorText(e)}") }
                    }
                })
            },
        )
    }
    recipient?.let { p ->
        val cm = androidx.compose.ui.platform.LocalClipboardManager.current
        ActionSheet(
            title = listOf(p.name, p.address).filter { it.isNotBlank() }.distinct().joinToString(" · "),
            onDismiss = { recipient = null },
            actions = buildList {
                if (p.address.isNotBlank()) add(SheetAction("Copy email", EmailIcons.Copy) {
                    cm.setText(androidx.compose.ui.text.AnnotatedString(p.address)); vm.snack("Copied")
                })
                if (p.address.isNotBlank()) add(SheetAction("New email", EmailIcons.Compose) {
                    vm.push(EmailScreen.Compose(ComposeState.new(item.accountId, p.address)))
                })
                if (p.address.isNotBlank()) add(SheetAction("Save to Entities", EmailIcons.Person) {
                    scope.launch {
                        try { vm.snack(if (vm.api.savePerson(p.name, p.address)) "Saved ${p.name.ifBlank { p.address }} to Entities" else "Already in Entities") }
                        catch (e: Exception) { vm.snack(errorText(e, "Could not save")) }
                    }
                })
            },
        )
    }
    if (confirmPermanent && mail != null) {
        OutisDialog(
            onDismiss = { confirmPermanent = false },
            title = "Delete forever?",
            text = { Text("Permanently delete \"${mail.subject.ifBlank { "(no subject)" }}\"? This cannot be undone.") },
            confirmButton = { DangerButton("Delete forever", { confirmPermanent = false; vm.deletePermanent(current) { onClose() } }, small = true) },
            dismissButton = { GhostButton("Cancel", { confirmPermanent = false }, small = true) },
        )
    }
}

/** Translate to (mail/aiReply.js:252-305): a typed language (the saved one prefilled), or one of the six. */
@Composable
private fun TranslateSheet(saved: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    var typed by remember { mutableStateOf(saved) }
    dev.outis.app.core.ui.components.OutisSheet(onDismiss = onDismiss, title = "Translate to", icon = EmailIcons.Translate, fullHeight = false) {
        dev.outis.app.core.ui.components.OutisTextField(typed, { typed = it.take(64) }, placeholder = "Write language...",
            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(imeAction = androidx.compose.ui.text.input.ImeAction.Go),
            keyboardActions = androidx.compose.foundation.text.KeyboardActions(onGo = { if (typed.isNotBlank()) onPick(typed.trim()) }),
            trailing = { LinkButton("Go", { if (typed.isNotBlank()) onPick(typed.trim()) }, enabled = typed.isNotBlank()) },
            modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter))
        Spacer(Modifier.height(Space.sm))
        listOf("English", "Swedish", "Japanese", "Spanish", "French", "German").forEachIndexed { i, l ->
            dev.outis.app.core.ui.components.ListRow(l, icon = EmailIcons.Translate, divider = i < 5, onClick = { onPick(l) })
        }
    }
}

/** The web's summary error words (static/js/mail/utils.js:30-40). */
private fun summaryError(r: SummaryResult): String = when (r.errorCode) {
    "email_summary_missing_body" -> "No email body to summarize"
    else -> r.error ?: "Failed to summarize"
}

internal fun longDate(iso: String): String = dev.outis.app.core.ui.DateText.isoDateTime(iso)
