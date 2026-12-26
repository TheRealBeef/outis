package dev.outis.app.feature.email

import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.EuDatePicker
import dev.outis.app.core.ui.rememberEuDatePickerState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.Text
import androidx.compose.material3.TimePicker
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.Toolbar
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.clickOrLongPress
import dev.outis.app.core.ui.muted
import dev.outis.app.openInBrowser
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun InboxScreen(
    vm: EmailViewModel,
    snackHost: SnackbarHostState,
    serverUrl: String,
    onBack: (() -> Unit)?,
    selectedKey: String?,
    onOpen: (MailItem) -> Unit,
) {
    val context = LocalContext.current
    var searchText by remember { mutableStateOf(vm.query) }
    var accountMenu by remember { mutableStateOf(false) }
    var folderMenu by remember { mutableStateOf(false) }
    var filterMenu by remember { mutableStateOf(false) }
    var optionsOpen by remember { mutableStateOf(false) }
    var rowSheet by remember { mutableStateOf<MailItem?>(null) }
    var remindFor by remember { mutableStateOf<MailItem?>(null) }
    var noteFor by remember { mutableStateOf<MailItem?>(null) }
    var clearAsk by remember { mutableStateOf(false) }
    var exporting by remember { mutableStateOf(false) }
    val list = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val saveZip = rememberSaveBytes("application/zip") { vm.snack(it) }
    LaunchedEffect(vm.singleAccount, vm.isUnified) { if (!vm.isUnified) vm.loadConfig(vm.singleAccount) }

    /** Bulk Export Attachments (mail/index.js:1009-1074): one zip of the selected mails' attachments. */
    fun exportSelected() {
        val sel = vm.selection.values.toList()
        if (sel.isEmpty()) { vm.snack("Select emails first"); return }
        exporting = true
        scope.launch {
            try {
                val (name, bytes) = vm.api.attachmentsZipBulk(sel, vm.filter.removePrefix("tag:").takeIf { it != "all" }.orEmpty())
                vm.snack("Exported attachments from ${sel.size} selected email" + if (sel.size == 1) "" else "s")
                saveZip(name, bytes)
            } catch (e: Exception) { vm.snack(errorText(e, "Failed to export attachments")) }
            exporting = false
        }
    }

    LaunchedEffect(list) {
        snapshotFlow { list.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0 }.collect { last ->
            if (last >= vm.items.size - 5 && vm.hasMore) vm.loadMore()
        }
    }

    val unread = if (vm.isUnified) vm.unread.values.sum() else vm.unread[vm.singleAccount] ?: 0
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(snackHost) },
        topBar = {
            if (vm.selecting) {
                OutisTopBar("${vm.selection.size} selected", accentTitle = false) {
                    GhostButton("All in view", { vm.items.forEach { vm.selection[it.key] = it } }, small = true)
                    OutisIconButton(EmailIcons.Close, "Cancel selection", onClick = { vm.selection.clear() })
                }
            } else {
                OutisTopBar(
                    if (vm.autoReplyActive) "Auto Reply - Active" else "Email",
                    icon = if (vm.autoReplyActive) EmailIcons.Reply else EmailIcons.Mail,
                    onBack = onBack,
                    subtitle = if (vm.accountsLoaded && vm.accounts.isEmpty()) null else
                        listOfNotNull(
                            if (vm.isUnified) "All accounts" else vm.accountLabel(vm.singleAccount),
                            "${vm.total} email${if (vm.total == 1) "" else "s"}",
                            if (unread > 0) "$unread unread" else null,
                        ).joinToString(" · "),
                ) {
                    OutisIconButton(EmailIcons.Gear, "Email settings", onClick = { vm.push(EmailScreen.Settings) })
                }
            }
        },
        bottomBar = {
            if (vm.selecting) {
                Toolbar(Modifier.background(MaterialTheme.colorScheme.background)) {
                    OutisIconButton(EmailIcons.Read, "Mark Read", onClick = { vm.bulkRead(true) }, bordered = true, size = Dimens.control)
                    OutisIconButton(EmailIcons.Unread, "Mark Unread", onClick = { vm.bulkRead(false) }, bordered = true, size = Dimens.control)
                    OutisIconButton(EmailIcons.Done, "Done", onClick = { vm.bulkDone() }, bordered = true, size = Dimens.control)
                    OutisIconButton(EmailIcons.Archive, "Archive", onClick = { vm.bulkArchive() }, bordered = true, size = Dimens.control)
                    OutisIconButton(EmailIcons.Download, "Export Attachments", onClick = { if (!exporting) exportSelected() }, bordered = true, size = Dimens.control, enabled = !exporting)
                    Spacer(Modifier.weight(1f))
                    DangerButton("Move to Trash", { vm.bulkDelete() }, icon = EmailIcons.Trash, small = true)
                }
            }
        },
        floatingActionButton = {
            if (!vm.selecting && vm.configured && vm.accounts.isNotEmpty()) {
                FloatingActionButton(onClick = {
                    vm.push(EmailScreen.Compose(ComposeState.new(vm.singleAccount)))
                }) { Icon(EmailIcons.Compose, "New email") }
            }
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            if (!vm.selecting && vm.accounts.isNotEmpty() && vm.configured) {
                PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.sm)) {
                    if (vm.enabledAccounts.size > 1) Box {
                        Pill(if (vm.isUnified) "All accounts" else vm.accountLabel(vm.singleAccount), icon = EmailIcons.Person,
                            variant = PillVariant.Input, onClick = { accountMenu = true })
                        DropdownMenu(accountMenu, { accountMenu = false }) {
                            DropdownMenuItem(text = { Text("All accounts (${vm.unread.values.sum()})") }, onClick = { accountMenu = false; vm.selectScope(UNIFIED) })
                            vm.enabledAccounts.forEach { a ->
                                DropdownMenuItem(
                                    text = { Text(a.label + (vm.unread[a.id]?.takeIf { it > 0 }?.let { " ($it)" } ?: "")) },
                                    onClick = { accountMenu = false; vm.selectScope(a.id) },
                                )
                            }
                        }
                    }
                    if (!vm.isUnified) Box {
                        Pill(folderLabel(vm.folder), icon = EmailIcons.Folder, variant = PillVariant.Input, onClick = { folderMenu = true })
                        DropdownMenu(folderMenu, { folderMenu = false }) {
                            (vm.folders + SCHEDULED_FOLDER).forEach { f ->
                                DropdownMenuItem(
                                    text = { Text(folderLabel(f), fontWeight = if (f == vm.folder) FontWeight.Bold else null) },
                                    onClick = { folderMenu = false; vm.selectFolder(f) },
                                )
                            }
                        }
                    }
                    Box {
                        Pill(EMAIL_FILTERS.firstOrNull { it.first == vm.filter }?.second ?: "All", icon = EmailIcons.Filter,
                            selected = vm.filter != "all", variant = PillVariant.Input, onClick = { filterMenu = true })
                        DropdownMenu(filterMenu, { filterMenu = false }) {
                            EMAIL_FILTERS.forEach { (k, label) ->
                                DropdownMenuItem(
                                    text = { Text(label, fontWeight = if (k == vm.filter) FontWeight.Bold else null) },
                                    onClick = { filterMenu = false; vm.applyFilter(k) },
                                )
                            }
                        }
                    }
                    OutisIconButton(OutisIcons.Refresh, "Refresh", onClick = { vm.reload(refresh = true) }, bordered = true, size = Dimens.controlSmall)
                }
                OutisTextField(
                    value = searchText,
                    onValueChange = { searchText = it; if (it.isBlank()) vm.clearSearch() },
                    placeholder = "Search by name or text",
                    leadingIcon = EmailIcons.Search,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { vm.search(searchText) }),
                    trailing = {
                        Row {
                            if (searchText.isNotEmpty()) OutisIconButton(OutisIcons.Cross, "Clear search", onClick = { searchText = ""; vm.clearSearch() }, size = Dimens.controlSmall)
                            OutisIconButton(OutisIcons.More, "More actions", onClick = { optionsOpen = true }, selected = vm.options.active || vm.filter == "undone", size = Dimens.controlSmall)
                        }
                    },
                    modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter),
                )
                OptionPills(vm)
            }
            vm.bulkProgress?.let { p ->
                androidx.compose.material3.LinearProgressIndicator(Modifier.fillMaxWidth())
                Text(p, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
            }
            PullToRefreshBox(isRefreshing = vm.loading && vm.loaded, onRefresh = { vm.reload(refresh = true) }, modifier = Modifier.fillMaxSize()) {
                when {
                    !vm.accountsLoaded -> LoadingState()
                    vm.accountsError != null && vm.accounts.isEmpty() -> ErrorState(vm.accountsError!!, onRetry = { vm.start(null) })
                    vm.accounts.isEmpty() || !vm.configured -> EmptyState(
                        "No mail account yet.",
                        body = "Add one: Gmail, Fastmail, iCloud, Outlook or any IMAP server.",
                        icon = EmailIcons.Mail,
                        actionLabel = "Add account",
                        onAction = { vm.push(EmailScreen.AccountForm(null)) },
                    )
                    !vm.loaded && vm.loading -> LoadingState()
                    vm.error != null && vm.items.isEmpty() -> ErrorState(vm.error!!, onRetry = { vm.reload() })
                    vm.items.isEmpty() -> EmptyState(if (vm.query.isNotBlank()) "No mail matches \"${vm.query}\"" else "No mail here", icon = EmailIcons.Mail)
                    else -> LazyColumn(state = list, modifier = Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl * 3)) {
                        if (vm.newMailWaiting) item("new-mail") {
                            Box(Modifier.fillMaxWidth().padding(top = Space.sm), contentAlignment = Alignment.Center) {
                                PrimaryButton("Show new mail", { vm.showNewMail() }, icon = EmailIcons.Mail, small = true)
                            }
                        }
                        item("scope") {
                            SectionHeader(
                                listOfNotNull(
                                    folderLabel(vm.folder),
                                    EMAIL_FILTERS.firstOrNull { it.first == vm.filter }?.second?.takeIf { vm.filter != "all" },
                                    vm.query.takeIf { it.isNotBlank() }?.let { "\"$it\"" },
                                ).joinToString(" · "),
                                count = vm.total,
                                action = if (vm.filter == "reminders" && !vm.isUnified) {
                                    { dev.outis.app.core.ui.components.LinkButton("Clear", { clearAsk = true }, danger = true) }
                                } else null,
                            )
                        }
                        cardItems(vm.items, key = { it.key }) { item ->
                            SwipeMailRow(vm, item, enabled = !vm.selecting) {
                                MailRow(
                                    vm = vm, item = item,
                                    selected = vm.selection.containsKey(item.key),
                                    current = item.key == selectedKey,
                                    divider = item.key != vm.items.lastOrNull()?.key,
                                    onClick = { if (vm.selecting) vm.toggleSelect(item) else onOpen(item) },
                                    onLongClick = { vm.toggleSelect(item) },
                                    onMore = { rowSheet = item },
                                )
                            }
                        }
                        if (vm.hasMore || vm.loadingMore) {
                            item("more") {
                                Box(Modifier.fillMaxWidth().padding(Space.md), contentAlignment = Alignment.Center) {
                                    if (vm.loadingMore) CircularProgressIndicator(Modifier.size(Dimens.icon), strokeWidth = Borders.focused)
                                    else GhostButton("Load more", { vm.loadMore() }, small = true)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    rowSheet?.let { it0 ->
        val item = vm.items.firstOrNull { it.key == it0.key } ?: it0
        val row = item.row
        ActionSheet(
            title = row.subject.ifBlank { "(no subject)" },
            onDismiss = { rowSheet = null },
            actions = buildList {
                add(SheetAction("Open", EmailIcons.Mail) { onOpen(item) })
                add(SheetAction("Remind me", EmailIcons.Bell) { remindFor = item })
                add(SheetAction(if (row.isRead) "Mark as Unread" else "Mark as Read", if (row.isRead) EmailIcons.Unread else EmailIcons.Read) { vm.setRead(item, !row.isRead) })
                add(SheetAction(if (row.isFlagged) "Unfavourite" else "Favourite (pin to top)", EmailIcons.Star) { vm.setFlag(item, !row.isFlagged) })
                add(SheetAction(if (row.isAnswered) "Not Done" else "Done", EmailIcons.Done) { vm.setDone(item, !row.isAnswered) })
                if (row.isSpam) add(SheetAction("Not spam", EmailIcons.Check) { vm.notSpam(item) })
                add(SheetAction("Archive", EmailIcons.Archive) { vm.archive(item) })
                add(SheetAction("Spam", EmailIcons.Spam) { vm.moveToSpam(item) })
                add(SheetAction("Select", EmailIcons.Check) { vm.toggleSelect(item) })
                add(SheetAction("Move to Trash", EmailIcons.Trash, danger = true) { vm.delete(item) })
            },
        )
    }
    remindFor?.let { item -> RemindSheet(onDismiss = { remindFor = null }, onNote = { remindFor = null; noteFor = item }) { due -> remindFor = null; vm.remind(item, due) } }
    noteFor?.let { item -> ReplyNoteDialog(item.row.subject, onDismiss = { noteFor = null }) { text -> noteFor = null; vm.saveReplyPage(item, text) } }
    if (clearAsk) {
        OutisDialog(
            onDismiss = { clearAsk = false },
            title = null,
            text = { Text("Permanently delete all Outis reminder emails?") },
            confirmButton = { DangerButton("Delete", { clearAsk = false; vm.clearReminderMails() }, small = true) },
            dismissButton = { GhostButton("Cancel", { clearAsk = false }, small = true) },
        )
    }
    if (optionsOpen) SearchOptionsSheet(vm, onDismiss = { optionsOpen = false })

    vm.pendingPermanent?.let { p ->
        OutisDialog(
            onDismiss = { vm.pendingPermanent = null },
            title = "Delete forever?",
            text = { Text("These ${p.third.size} emails will be deleted for good. This mailbox has no Trash that takes them, so there is no Undo.") },
            confirmButton = { DangerButton("Delete forever", { vm.pendingPermanent = null; vm.bulkDelete(allowPermanentFor = p) }, small = true) },
            dismissButton = { GhostButton("Cancel", { vm.pendingPermanent = null }, small = true) },
        )
    }
}

/** The active search options as removable pills under the search box. */
@Composable
private fun OptionPills(vm: EmailViewModel) {
    val o = vm.options
    if (!o.active && vm.filter != "undone") return
    PillRow {
        if (vm.filter == "undone") Pill("Not done", variant = PillVariant.Input, onRemove = { vm.applyFilter("all") })
        if (o.attachments) Pill("Attachments", icon = EmailIcons.Attach, variant = PillVariant.Input, onRemove = { vm.applyOptions(o.copy(attachments = false)) })
        if (o.dateFrom != null || o.dateTo != null) Pill("${o.dateFrom ?: "…"} to ${o.dateTo ?: "…"}", icon = EmailIcons.Clock, variant = PillVariant.Input,
            onRemove = { vm.applyOptions(o.copy(dateFrom = null, dateTo = null)) })
    }
}

/** "Filter by..." (mail/index.js:2217-2232): Not done, Attachments, Date range. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SearchOptionsSheet(vm: EmailViewModel, onDismiss: () -> Unit) {
    var from by remember { mutableStateOf(vm.options.dateFrom) }
    var to by remember { mutableStateOf(vm.options.dateTo) }
    var picking by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    OutisSheet(onDismiss = onDismiss, title = "Filter by...", icon = EmailIcons.Filter, fullHeight = false) {
        SwitchRow("Not done", checked = vm.filter == "undone", onCheckedChange = { vm.applyFilter(if (it) "undone" else "all") }, icon = EmailIcons.Done, divider = true)
        SwitchRow("Attachments", checked = vm.options.attachments, onCheckedChange = { vm.applyOptions(vm.options.copy(attachments = it)) }, icon = EmailIcons.Attach, divider = true)
        SectionHeader("Date range")
        Row(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("From: ${from?.let { DateText.isoDate(it) } ?: "any"}", { picking = "from" }, icon = EmailIcons.Clock, small = true)
            GhostButton("To: ${to?.let { DateText.isoDate(it) } ?: "any"}", { picking = "to" }, icon = EmailIcons.Clock, small = true)
        }
        error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) }
        Row(Modifier.padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Clear", { from = null; to = null; error = null; vm.applyOptions(vm.options.copy(dateFrom = null, dateTo = null)) }, small = true)
            PrimaryButton("Apply", {
                if (from != null && to != null && from!! > to!!) { error = "From date must be before To date"; return@PrimaryButton }
                vm.applyOptions(vm.options.copy(dateFrom = from, dateTo = to)); onDismiss()
            }, small = true)
        }
        if (vm.query.isNotBlank()) Text("A text search ignores these options, as on the web.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
    }
    picking?.let { which ->
        val st = rememberEuDatePickerState((if (which == "from") from else to)?.let { attempt { LocalDate.parse(it) }.getOrNull() } ?: LocalDate.now())
        DatePickerDialog(
            onDismissRequest = { picking = null },
            confirmButton = {
                PrimaryButton("OK", {
                    val d = st.selectedDateMillis?.let { DateText.pickerDay(it).toString() }
                    if (which == "from") from = d else to = d
                    picking = null
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { picking = null }, small = true) },
        ) { EuDatePicker(st) }
    }
}

/** "Remind me" (mail/aiReply.js:305-371): Later today, Tomorrow, Next week, Pick date and time... */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RemindSheet(onDismiss: () -> Unit, onNote: (() -> Unit)? = null, onPick: (LocalDateTime) -> Unit) {
    var pickDate by remember { mutableStateOf(false) }
    var pickTime by remember { mutableStateOf<LocalDate?>(null) }
    val now = LocalDateTime.now()
    if (!pickDate && pickTime == null) {
        ActionSheet(
            title = "Remind me",
            onDismiss = onDismiss,
            actions = listOf(
                SheetAction("Later today (${DateText.time(ReplyReminder.laterToday(now))})", EmailIcons.Clock) { onPick(ReplyReminder.laterToday(LocalDateTime.now())) },
                SheetAction("Tomorrow (${DateText.time(ReplyReminder.tomorrow(now))})", EmailIcons.Clock) { onPick(ReplyReminder.tomorrow(LocalDateTime.now())) },
                SheetAction("Next week (${DateText.weekdayMonthDay(ReplyReminder.nextWeek(now)) + " " + DateText.time(ReplyReminder.nextWeek(now))})", EmailIcons.Clock) { onPick(ReplyReminder.nextWeek(LocalDateTime.now())) },
                SheetAction("Pick date and time…", EmailIcons.Bell) { pickDate = true },
            ) + listOfNotNull(onNote?.let { n -> SheetAction("Wiki page", EmailIcons.Edit) { n() } }),
        )
    }
    if (pickDate) {
        val st = rememberEuDatePickerState(LocalDate.now().plusDays(1))
        DatePickerDialog(
            onDismissRequest = onDismiss,
            confirmButton = {
                PrimaryButton("Next", {
                    pickDate = false
                    pickTime = st.selectedDateMillis?.let(DateText::pickerDay)
                    if (pickTime == null) onDismiss()
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
        ) { EuDatePicker(st) }
    }
    pickTime?.let { day ->
        val st = rememberTimePickerState(initialHour = 8, initialMinute = 0, is24Hour = true)
        OutisDialog(
            onDismiss = onDismiss,
            title = "Remind me at",
            text = { TimePicker(st) },
            confirmButton = { PrimaryButton("Set reminder", { onPick(day.atTime(st.hour, st.minute)) }, small = true) },
            dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
        )
    }
}

/** "Wiki page" from Remind me: a page about the mail in the wiki's Inbox. */
@Composable
fun ReplyNoteDialog(subject: String, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Wiki page about ${subject.ifBlank { "(no subject)" }}",
        text = { OutisTextField(text, { text = it }, placeholder = "Write it down…", singleLine = false, minLines = 3, modifier = Modifier.fillMaxWidth()) },
        confirmButton = { PrimaryButton("Save", { if (text.isNotBlank()) onSave(text.trim()) }, enabled = text.isNotBlank(), small = true) },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
    )
}

/**
 * Swipe left archives (as the web's mobile inbox, mail/inbox.js:896-950); swipe right toggles Read / Unread
 * (an app gesture; Delete stays in the row sheet).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SwipeMailRow(vm: EmailViewModel, item: MailItem, enabled: Boolean, content: @Composable () -> Unit) {
    if (!enabled) { content(); return }
    val state = rememberSwipeToDismissBoxState()
    val scope = rememberCoroutineScope()
    val c = MaterialTheme.colorScheme
    SwipeToDismissBox(
        state = state,
        backgroundContent = {
            val dir = state.dismissDirection
            val archive = dir == SwipeToDismissBoxValue.EndToStart
            val read = vm.items.firstOrNull { it.key == item.key }?.row?.isRead ?: item.row.isRead
            Row(
                Modifier.fillMaxSize().background(c.accentTint).padding(horizontal = Space.lg),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = if (archive) Arrangement.End else Arrangement.Start,
            ) {
                if (dir != SwipeToDismissBoxValue.Settled) {
                    Icon(if (archive) EmailIcons.Archive else if (read) EmailIcons.Unread else EmailIcons.Read, null, tint = c.accent)
                    Spacer(Modifier.width(Space.sm))
                    Text(if (archive) "Archive" else if (read) "Mark Unread" else "Mark Read", color = c.accent)
                }
            }
        },
        onDismiss = { v ->
            when (v) {
                SwipeToDismissBoxValue.EndToStart -> vm.archive(item)
                SwipeToDismissBoxValue.StartToEnd -> {
                    val cur = vm.items.firstOrNull { it.key == item.key } ?: item
                    vm.setRead(cur, !cur.row.isRead)
                }
                else -> {}
            }
            scope.launch { state.snapTo(SwipeToDismissBoxValue.Settled) }
        },
    ) { Box(Modifier.background(MaterialTheme.colorScheme.background)) { content() } }
}

/** A sender's round initial (the web's inbox avatar). */
@Composable
fun SenderAvatar(name: String, address: String, modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    Box(
        modifier.size(Dimens.control).clip(CircleShape).background(c.accentTint).border(Borders.width, c.accentBorder, CircleShape),
        contentAlignment = Alignment.Center,
    ) { Text(senderInitial(name, address), style = MaterialTheme.typography.titleSmall, color = c.accent) }
}

/** An inbox row: avatar, sender (bold + accent dot when unread), date on the right, subject, summary, tag badges. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MailRow(
    vm: EmailViewModel,
    item: MailItem,
    selected: Boolean,
    current: Boolean,
    divider: Boolean,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
    onMore: () -> Unit,
) {
    val r = item.row
    val c = MaterialTheme.colorScheme
    val bg = when {
        selected -> c.accentTint
        current -> c.accentTint
        else -> c.background.copy(alpha = 0f)
    }
    Column(Modifier.fillMaxWidth().background(bg)) {
        Row(
            Modifier.fillMaxWidth().clickOrLongPress(onClick, onLongClick)
                .padding(start = Space.md, top = Space.md, bottom = Space.md, end = Space.xs),
            verticalAlignment = Alignment.Top,
        ) {
            Box(Modifier.size(Dimens.control), contentAlignment = Alignment.Center) {
                if (vm.selecting) {
                    Icon(if (selected) EmailIcons.Check else EmailIcons.Mail, contentDescription = if (selected) "Selected" else "Not selected",
                        tint = if (selected) c.accent else c.muted)
                } else SenderAvatar(r.fromName, r.fromAddress)
            }
            Spacer(Modifier.width(Space.md))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (!r.isRead) {
                        Box(Modifier.size(Space.sm).clip(CircleShape).background(c.accent).padding(Space.xxs))
                        Spacer(Modifier.width(Space.xs + Space.xxs))
                    }
                    val who = if (item.folder.contains("sent", true) || item.folder.contains("draft", true)) "To: ${r.to}" else r.fromName.ifBlank { r.fromAddress }
                    Text(who, style = MaterialTheme.typography.bodyLarge, fontWeight = if (r.isRead) FontWeight.Normal else FontWeight.Bold,
                        color = if (r.isRead) c.onSurface else c.accent, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                    if (r.isFlagged) Icon(EmailIcons.Star, "Favourite", Modifier.size(Dimens.iconSmall), tint = c.accent)
                    if (r.hasAttachments) Icon(EmailIcons.Attach, "Has attachments", Modifier.size(Dimens.iconSmall), tint = c.muted)
                    if (r.isAnswered) Icon(EmailIcons.Done, "Done", Modifier.size(Dimens.iconSmall), tint = c.muted)
                    Spacer(Modifier.width(Space.xs))
                    Text(shortDate(r.dateEpoch), style = OutisText.meta, color = if (r.isRead) c.muted else c.accent)
                }
                Text(r.subject.ifBlank { "(no subject)" }, style = MaterialTheme.typography.bodyMedium,
                    fontWeight = if (r.isRead) FontWeight.Normal else FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                r.cachedSummary?.takeIf { it.isNotBlank() }?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                val tags = if (vm.showTags) r.tags + listOfNotNull("spam".takeIf { r.isSpam }) else emptyList()
                if (tags.isNotEmpty() || vm.isUnified) {
                    FlowRow(Modifier.padding(top = Space.xxs), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        if (vm.isUnified) Badge(vm.accountLabel(item.accountId), tone = BadgeTone.Neutral)
                        tags.forEach { t ->
                            Box(Modifier.clip(dev.outis.app.core.ui.OutisShapes.badge).clickable { vm.applyFilter("tag:$t") }) {
                                Badge(EmailTags.label(t), tone = if (t == "urgent" || t == "spam") BadgeTone.Error else BadgeTone.Accent)
                            }
                        }
                    }
                }
            }
            OutisIconButton(EmailIcons.More, "More actions", onClick = onMore, size = Dimens.control)
        }
        if (divider) dev.outis.app.core.ui.components.OutisDivider(inset = Space.md + Dimens.control + Space.md)
    }
}

internal fun folderLabel(f: String): String = when (f) {
    "INBOX" -> "Inbox"
    SCHEDULED_FOLDER -> "Scheduled"
    else -> f
}

private fun shortDate(epoch: Double): String {
    if (epoch <= 0) return ""
    val z = Instant.ofEpochMilli((epoch * 1000).toLong()).atZone(ZoneId.systemDefault())
    val today = LocalDate.now()
    return when {
        z.toLocalDate() == today -> DateText.time(z)
        else -> DateText.shortDate(z.toLocalDate(), today)
    }
}

