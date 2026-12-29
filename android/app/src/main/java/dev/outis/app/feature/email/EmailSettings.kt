package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import dev.outis.app.openInBrowser
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/**
 * Email Settings (mail/settingsPage.js `_showEmailSettingsPage` + Settings > Integrations accounts): accounts
 * (enable, default, Edit / Add with the native form), the chosen account's preferences ([EmailPreferences]), Scheduled,
 * Newsletter Unsubscribe, Agent email (the schema setting), and email rules. Add account and New rule (guided) run
 * the `email_account` / `email_rule` wizards (feature/wizards); the list reloads when a wizard closes.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EmailSettingsScreen(vm: EmailViewModel, snackHost: SnackbarHostState, serverUrl: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var rules by remember { mutableStateOf<List<AutomationRow>?>(null) }
    var rulesError by remember { mutableStateOf<String?>(null) }
    var refreshing by remember { mutableStateOf(false) }
    var pulled by remember { mutableStateOf(false) }
    var tick by remember { mutableIntStateOf(0) }
    var prefsAccount by remember { mutableStateOf(vm.singleAccount) }
    var prefsMenu by remember { mutableStateOf(false) }
    val hiddenWizards by dev.outis.app.feature.wizards.Wizards.hidden.collectAsState()
    val wizard by dev.outis.app.feature.wizards.Wizards.request.collectAsState()
    var wizardWasOpen by remember { mutableStateOf(false) }
    LaunchedEffect(wizard) { if (wizard != null) wizardWasOpen = true else if (wizardWasOpen) { wizardWasOpen = false; tick++ } }

    LaunchedEffect(tick) {
        refreshing = true
        vm.loadAccounts()
        if (prefsAccount == null || vm.accounts.none { it.id == prefsAccount }) prefsAccount = vm.singleAccount
        rulesError = null
        try { rules = vm.api.emailRules() } catch (e: Exception) { rulesError = errorText(e, "Could not load rules") }
        refreshing = false
        pulled = false
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(snackHost) },
        topBar = { OutisTopBar("Email Settings", onBack = onBack, icon = EmailIcons.Gear) },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing && pulled, onRefresh = { pulled = true; tick++ }, modifier = Modifier.padding(pad).fillMaxSize()) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = Space.xxl)) {
                CardGroup("Mail accounts", count = vm.accounts.size.takeIf { it > 0 }, action = {
                    dev.outis.app.core.ui.components.LinkButton("Add account", { dev.outis.app.feature.wizards.Wizards.open("email_account") })
                }) {
                    if (vm.accounts.isEmpty() && refreshing) LoadingState()
                    if (vm.accounts.isEmpty() && !refreshing) {
                        ListRow(vm.accountsError ?: "No mail account yet.", subtitle = "Add one: Gmail, Fastmail, iCloud, Outlook or any IMAP server.",
                            icon = EmailIcons.Mail, chevron = true, onClick = { dev.outis.app.feature.wizards.Wizards.open("email_account") })
                    }
                    vm.accounts.forEachIndexed { i, a ->
                        val check = (a.lastCheck as? JsonObject)?.let { o ->
                            when ((o["ok"] as? JsonPrimitive)?.booleanOrNull) { true -> " · connected"; false -> " · last check failed"; null -> "" }
                        }.orEmpty()
                        SwitchRow(a.label + if (a.isDefault) " (default)" else "", checked = a.enabled,
                            subtitle = a.address.ifBlank { a.imapHost } + " · " + (if (a.enabled) "Enabled" else "Disabled") + check,
                            icon = EmailIcons.Mail, divider = true,
                            onCheckedChange = { on ->
                                scope.launch {
                                    try { vm.api.setAccountEnabled(a.id, on); vm.loadAccounts(); vm.reload() }
                                    catch (e: Exception) { vm.snack(errorText(e)) }
                                }
                            })
                        Row(Modifier.padding(horizontal = Space.md, vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            GhostButton("Edit", { vm.push(EmailScreen.AccountForm(a.id)) }, icon = EmailIcons.Edit, small = true)
                            if (!a.isDefault) GhostButton("Make default", {
                                scope.launch {
                                    try { vm.api.setDefaultAccount(a.id); vm.loadAccounts(); vm.snack("${a.label} is the default account") }
                                    catch (e: Exception) { vm.snack(errorText(e)) }
                                }
                            }, icon = EmailIcons.Star, small = true)
                        }
                        if (i < vm.accounts.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
                    }
                }
                CardGroup("Mail") {
                    ListRow("Scheduled", subtitle = "Scheduled sends and the agent's emails waiting for your approval", icon = EmailIcons.Clock, chevron = true, divider = true,
                        onClick = { vm.push(EmailScreen.Scheduled) })
                    ListRow("Newsletter Unsubscribe", subtitle = "Find newsletter and ad emails with unsubscribe options.", icon = EmailIcons.Unsubscribe, chevron = true, divider = true,
                        onClick = { vm.push(EmailScreen.Unsubscribe) })
                    ListRow("Agent email", subtitle = "Whether mail the agent writes waits in Scheduled for your Send (Settings > Security).", icon = EmailIcons.Send, chevron = true,
                        onClick = { vm.openFeature("settings", "trust") })
                }
                if (vm.accounts.isNotEmpty()) {
                    val enabled = vm.enabledAccounts
                    if (enabled.size > 1) {
                        dev.outis.app.core.ui.components.PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.sm)) {
                            androidx.compose.foundation.layout.Box {
                                dev.outis.app.core.ui.components.Pill("Settings for: " + vm.accountLabel(prefsAccount), icon = EmailIcons.Person,
                                    variant = dev.outis.app.core.ui.components.PillVariant.Input, onClick = { prefsMenu = true })
                                androidx.compose.material3.DropdownMenu(prefsMenu, { prefsMenu = false }) {
                                    enabled.forEach { a ->
                                        androidx.compose.material3.DropdownMenuItem(text = { Text(a.label + if (a.isDefault) " · (default)" else "") },
                                            onClick = { prefsMenu = false; prefsAccount = a.id })
                                    }
                                }
                            }
                        }
                    }
                    EmailPreferences(vm, prefsAccount)
                }
                SectionHeader("Rules and email jobs", count = rules?.size)
                when {
                    rules == null && rulesError == null -> LoadingState()
                    rulesError != null -> ErrorState(rulesError!!, onRetry = { tick++ })
                    rules!!.isEmpty() -> EmptyState("No email rules yet.", body = "A rule runs when matching mail arrives.")
                    else -> OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                        rules!!.forEachIndexed { i, r ->
                            SwitchRow(r.name.ifBlank { r.action ?: "Rule" }, checked = r.active,
                                subtitle = if (r.triggerEvent == "email_received") "When mail arrives" else "Built-in email job",
                                divider = i < rules!!.lastIndex,
                                onCheckedChange = { on ->
                                    scope.launch {
                                        try {
                                            vm.api.setRuleActive(r.id, on)
                                            rules = rules?.map { if (it.id == r.id) it.copy(status = if (on) "active" else "paused") else it }
                                        } catch (e: Exception) { vm.snack(errorText(e)) }
                                    }
                                })
                        }
                    }
                }
                Row(Modifier.padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Edit rules in Automations", { vm.openFeature("automations", null) }, icon = EmailIcons.Filter, small = true)
                    if ("email_rule" !in hiddenWizards) GhostButton("New rule (guided)", { dev.outis.app.feature.wizards.Wizards.open("email_rule") }, icon = EmailIcons.Filter, small = true)
                }
            }
        }
    }
}

/** Account remove confirm line: its unsent mail (`GET /api/email/accounts/{id}/pending`); "" when none. Same words as the web. */
internal fun accountRemovalNote(scheduled: Int, drafts: Int): String =
    if (scheduled + drafts <= 0) ""
    else "$scheduled scheduled email${if (scheduled == 1) "" else "s"} and $drafts draft${if (drafts == 1) "" else "s"} from this account will not be sent."

/** UTC timestamps without a zone (as the scheduler stores them) read as UTC, as the web appends "Z". */
private fun utc(ts: String): String = if (ts.isBlank() || ts.endsWith("Z") || ts.contains('+')) ts else "${ts}Z"

/**
 * Scheduled: the agent's emails "Waiting for your approval" (Send / Edit in the composer / Discard, mail/index.js:4871-5090),
 * then the scheduled-send queue (`GET /api/email/scheduled`); cancel asks first (no Undo on the server).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScheduledScreen(vm: EmailViewModel, snackHost: SnackbarHostState, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var rows by remember { mutableStateOf<List<ScheduledEmail>?>(null) }
    var pending by remember { mutableStateOf<List<PendingEmail>>(emptyList()) }
    var err by remember { mutableStateOf<String?>(null) }
    var tick by remember { mutableIntStateOf(0) }
    var cancel by remember { mutableStateOf<ScheduledEmail?>(null) }
    var sendAsk by remember { mutableStateOf<PendingEmail?>(null) }
    var discardAsk by remember { mutableStateOf<PendingEmail?>(null) }
    var refreshing by remember { mutableStateOf(false) }
    LaunchedEffect(tick) {
        refreshing = true; err = null
        try {
            val r = vm.api.scheduled()
            if (r.error != null) err = r.error else rows = r.scheduled
        } catch (e: Exception) { err = errorText(e, "Could not load scheduled mail") }
        attempt { vm.api.pending() }.onSuccess { pending = it.pending }
        refreshing = false
    }

    fun editPending(p: PendingEmail) {
        // The composer takes it over; the staged copy is dropped so it cannot be sent twice (index.js:4970-4991).
        val s = ComposeState(if (p.kind == "reply") Quoting.Mode.REPLY else Quoting.Mode.NEW, p.accountId, inReplyTo = p.inReplyTo, references = p.references).apply {
            to.set(p.to); cc.set(p.cc.orEmpty()); bcc.set(p.bcc.orEmpty())
            showCcBcc = !p.cc.isNullOrBlank() || !p.bcc.isNullOrBlank()
            subject = p.subject
            body = TextFieldValue(p.body)
        }
        vm.push(EmailScreen.Compose(s))
        scope.launch { attempt { vm.api.deletePending(p.id) }; pending = pending.filterNot { it.id == p.id } }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(snackHost) },
        topBar = {
            OutisTopBar("Scheduled", onBack = onBack, icon = EmailIcons.Clock,
                subtitle = listOfNotNull(rows?.let { "${it.size} scheduled" }, pending.size.takeIf { it > 0 }?.let { "$it to approve" }).joinToString(" · "))
        },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing && rows != null, onRefresh = { tick++ }, modifier = Modifier.padding(pad).fillMaxSize()) {
            when {
                err != null && rows == null && pending.isEmpty() -> ErrorState(err!!, onRetry = { tick++ })
                rows == null && pending.isEmpty() -> LoadingState()
                else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                    if (pending.isNotEmpty()) {
                        item("pending-h") { SectionHeader("Waiting for your approval", count = pending.size) }
                        items(pending, key = { "p-" + it.id }) { p ->
                            OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                                    Badge(p.tag, tone = BadgeTone.Warn)
                                }
                                Text(p.subject.ifBlank { "(no subject)" }, style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = Space.sm))
                                val meta = listOfNotNull("To: ${p.to}", p.cc?.takeIf { it.isNotBlank() }?.let { "Cc: $it" },
                                    p.bcc?.takeIf { it.isNotBlank() }?.let { "Bcc: $it" }, p.accountId?.let { "From: ${vm.accountLabel(it)}" }).joinToString(" · ")
                                Text(meta, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                                Text("Staged ${longDate(utc(p.createdAt))} · expires ${longDate(utc(p.expiresAt))}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                                if (p.body.isNotBlank()) Text(p.body, style = MaterialTheme.typography.bodyMedium, maxLines = 6,
                                    overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis, modifier = Modifier.padding(top = Space.sm))
                                Row(Modifier.padding(top = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                    PrimaryButton("Send", { sendAsk = p }, icon = EmailIcons.Send, small = true)
                                    GhostButton("Edit in the composer", { editPending(p) }, icon = EmailIcons.Edit, small = true)
                                    DangerButton("Discard", { discardAsk = p }, small = true)
                                }
                            }
                        }
                    }
                    item("sched-h") { SectionHeader("Scheduled", count = rows?.size?.takeIf { it > 0 }) }
                    val list = rows.orEmpty()
                    if (list.isEmpty()) item("sched-empty") { EmptyState("Nothing scheduled", icon = EmailIcons.Clock) }
                    else item("sched") {
                        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
                            list.forEachIndexed { i, s ->
                                ListRow(
                                    s.subject.ifBlank { "(no subject)" },
                                    subtitle = listOfNotNull("To: ${s.to}", longDate(utc(s.sendAt)) + " · ${s.status}", s.error?.takeIf { it.isNotBlank() }).joinToString("\n"),
                                    subtitleLines = 3,
                                    icon = EmailIcons.Clock,
                                    divider = i < list.lastIndex,
                                    trailing = if (s.status == "pending") { { GhostButton("Cancel", { cancel = s }, small = true) } } else null,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
    cancel?.let { s ->
        OutisDialog(
            onDismiss = { cancel = null },
            title = "Cancel scheduled email?",
            text = { Text("\"${s.subject.ifBlank { "(no subject)" }}\" will not be sent.") },
            confirmButton = {
                DangerButton("Cancel email", {
                    cancel = null
                    scope.launch {
                        try { vm.api.cancelScheduled(s.id); rows = rows?.filterNot { it.id == s.id }; vm.snack("Scheduled email cancelled") }
                        catch (e: Exception) { vm.snack(errorText(e)) }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Keep", { cancel = null }, small = true) },
        )
    }
    sendAsk?.let { p ->
        OutisDialog(
            onDismiss = { sendAsk = null },
            title = "Send now?",
            text = { Text("Send \"${p.subject}\" to ${p.to}?") },
            confirmButton = {
                PrimaryButton("Send", {
                    sendAsk = null
                    scope.launch {
                        try {
                            val r = vm.api.approvePending(p.id)
                            if (!r.success) throw IllegalStateException(r.error ?: "Not sent")
                            vm.snack("Sending now. It shows below until the mail server takes it.")
                            tick++
                        } catch (e: Exception) {
                            val stale = dev.outis.app.feature.chat.StaleCard.closeText(e)
                            if (stale != null) { pending = pending.filterNot { it.id == p.id }; vm.snack(stale); tick++ }
                            else vm.snack("Not sent: ${errorText(e)}")
                        }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Not yet", { sendAsk = null }, small = true) },
        )
    }
    discardAsk?.let { p ->
        OutisDialog(
            onDismiss = { discardAsk = null },
            title = "Discard?",
            text = { Text("Discard the agent's email \"${p.subject}\"? Nothing is sent.") },
            confirmButton = {
                DangerButton("Discard", {
                    discardAsk = null
                    scope.launch {
                        try {
                            val r = vm.api.deletePending(p.id)
                            if (!r.success) throw IllegalStateException(r.error ?: "Not discarded")
                            pending = pending.filterNot { it.id == p.id }
                            vm.snack(Snack("Agent email discarded.", "Undo") {
                                try {
                                    val u = vm.api.restorePending(p.id)
                                    if (!u.success) throw IllegalStateException(u.error ?: "Not restored")
                                    tick++
                                } catch (e: Exception) { vm.snack("Not restored: ${errorText(e)}") }
                            })
                        } catch (e: Exception) {
                            val stale = dev.outis.app.feature.chat.StaleCard.closeText(e)
                            if (stale != null) { pending = pending.filterNot { it.id == p.id }; vm.snack(stale); tick++ }
                            else vm.snack("Not discarded: ${errorText(e)}")
                        }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Keep", { discardAsk = null }, small = true) },
        )
    }
}

/**
 * Newsletter Unsubscribe (mail/unsubscribe.js; Settings "Clean"): scan, then per sender "Request Unsubscribe"
 * (mailto, sent by the server, the mail goes to Trash with Undo), "Link Unsubscribe" (opens the link), "Agent
 * Unsubscribe" (the web's prompt, in a new chat ready to send) and Ignore; for the whole list Agent Unsubscribe All,
 * Spam + delete remaining and Delete all (confirm, Undo).
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun UnsubscribeScreen(vm: EmailViewModel, snackHost: SnackbarHostState, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var scan by remember { mutableStateOf<UnsubscribeScan?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var tick by remember { mutableIntStateOf(0) }
    var ask by remember { mutableStateOf<UnsubscribeCandidate?>(null) }
    var bulkAsk by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf<String?>(null) }
    var ignored by remember { mutableStateOf(vm.unsubIgnored(vm.singleAccount)) }
    val account = vm.singleAccount
    LaunchedEffect(tick) {
        err = null
        try {
            val r = vm.api.unsubscribeScan(account)
            if (!r.success && r.error != null) err = r.error else scan = r
        } catch (e: Exception) { err = errorText(e, "Could not scan for newsletters") }
    }
    val shown = scan?.candidates.orEmpty().filter { c ->
        "from:" + c.fromAddress.lowercase() !in ignored && c.allUids.none { "uid:$it" in ignored }
    }

    fun agentPrompt(list: List<UnsubscribeCandidate>): String? {
        val acct = account ?: "(default)"
        if (list.size == 1) {
            val c = list.first()
            if (c.agentIndex < 0) return null
            return "The user explicitly clicked Agent Unsubscribe for this reviewed email. Call unsubscribe_email once with the UID, folder and method_index below. Do not call scan_email_unsubscribes again. If unsubscribe_email says to open the link yourself, stop: give the user that exact URL and delete nothing. After a successful unsubscribe, use manage_email action=delete only for the remaining reviewed UID(s) below so they are not rediscovered; do not delete any other message.\n\nEmail UID: ${c.uid}\nFolder: ${c.folder}\nAccount: $acct\nmethod_index: ${c.agentIndex}\nReviewed UID(s): ${c.allUids.joinToString(", ")}"
        }
        val groups = list.filter { it.agentIndex >= 0 }.groupBy { it.fromAddress.lowercase().ifBlank { "uid:" + it.uid } }.values
        if (groups.isEmpty()) return null
        val lines = groups.mapIndexed { i, g ->
            val first = g.first()
            "${i + 1}. ${first.fromAddress.ifBlank { "(unknown sender)" }} | ${g.map { it.subject }.distinct().take(3).joinToString(" / ")} | UID: ${first.uid} | Folder: ${first.folder} | method_index: ${first.agentIndex} | UID(s) to delete after: ${g.flatMap { it.allUids }.distinct().joinToString(", ")}"
        }.joinToString("\n")
        return "The user explicitly chose Agent Unsubscribe All for these already-reviewed unsubscribe candidates. They are grouped by sender: call unsubscribe_email once per sender with the listed UID, folder and method_index, and never repeat an unsubscribe for the same sender. Do not call scan_email_unsubscribes again. If unsubscribe fails, skip that sender and report it. If unsubscribe_email says to open the link yourself, do not delete anything for that sender; give the user that exact URL. After a successful unsubscribe, use manage_email action=delete only for that sender group's exact reviewed UID(s), so those messages are not rediscovered. Do not delete any other messages. Report successful, skipped, and failed senders clearly.\n\nAccount: $acct\n\nReviewed sender groups (${groups.size}):\n$lines"
    }
    fun toAgent(list: List<UnsubscribeCandidate>) {
        val p = agentPrompt(list)
        if (p == null) { vm.snack("These senders need a real browser; use Link Unsubscribe"); return }
        dev.outis.app.core.platform.ComposerPrefill.requests.tryEmit(null to p)
        dev.outis.app.feature.shell.ChatNav.open(null)
        vm.snack("The unsubscribe request is in a new chat: send it there")
    }
    fun cleanup(action: String) {
        val uids = shown.flatMap { it.allUids }.distinct()
        if (uids.isEmpty()) { vm.snack("No emails to update"); return }
        busy = action
        scope.launch {
            try {
                val (n, run) = vm.api.unsubscribeCleanup(action, uids, shown.firstOrNull()?.folder ?: "INBOX", account)
                scan = scan?.let { it.copy(candidates = it.candidates.filterNot { c -> c in shown }) }
                val text = when (action) {
                    "junk_delete" -> "Marked $n email${if (n == 1) "" else "s"} as spam and deleted $n"
                    else -> "Deleted $n email${if (n == 1) "" else "s"}"
                }
                if (run != null) vm.snack(Snack(text, "Undo") { attempt { vm.api.undoRun(run) }; tick++; vm.reload() }) else vm.snack(text)
                vm.reload()
            } catch (e: Exception) { vm.snack(errorText(e, "Cleanup failed")) }
            busy = null
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(snackHost) },
        topBar = {
            OutisTopBar("Newsletter Unsubscribe", onBack = onBack, icon = EmailIcons.Unsubscribe, subtitle = vm.accountLabel(account)) {
                dev.outis.app.core.ui.components.OutisIconButton(dev.outis.app.core.ui.OutisIcons.Refresh, "Rescan", onClick = { scan = null; tick++ })
            }
        },
    ) { pad ->
        val s = scan
        Column(Modifier.padding(pad).fillMaxSize()) {
            when {
                vm.accountsLoaded && vm.accounts.isEmpty() && s == null -> EmptyState(
                    "No mail account yet.",
                    body = "Add one: Gmail, Fastmail, iCloud, Outlook or any IMAP server.",
                    icon = EmailIcons.Mail,
                    actionLabel = "Add account",
                    onAction = { dev.outis.app.feature.wizards.Wizards.open("email_account") },
                )
                err != null && s == null -> ErrorState(err!!, onRetry = { tick++ })
                s == null -> LoadingState(label = "Scanning the inbox…")
                shown.isEmpty() -> EmptyState("No newsletters found", body = "Scanned ${s.scanned} emails." +
                    if (ignored.isNotEmpty()) " Some senders are ignored." else "", icon = EmailIcons.Unsubscribe,
                    actionLabel = if (ignored.isNotEmpty()) "Show ignored" else null,
                    onAction = if (ignored.isNotEmpty()) { { vm.unsubClearIgnored(account); ignored = emptySet() } } else null)
                else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                    item {
                        dev.outis.app.core.ui.components.PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.sm)) {
                            GhostButton("Agent Unsubscribe All", { toAgent(shown) }, icon = EmailIcons.Sparkle, small = true)
                            GhostButton("Spam + delete remaining", { bulkAsk = "junk_delete" }, icon = EmailIcons.Spam, loading = busy == "junk_delete", small = true)
                            DangerButton("Delete all", { bulkAsk = "delete" }, loading = busy == "delete", small = true)
                        }
                    }
                    item { SectionHeader("Newsletters", count = shown.size, action = if (ignored.isNotEmpty()) {
                        { dev.outis.app.core.ui.components.LinkButton("Show ignored", { vm.unsubClearIgnored(account); ignored = emptySet() }) }
                    } else null) }
                    items(shown, key = { it.folder + ":" + it.uid }) { c ->
                        OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text(c.fromName.ifBlank { c.fromAddress }, style = MaterialTheme.typography.titleSmall)
                                    Text(c.subject, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 2)
                                }
                                dev.outis.app.core.ui.components.OutisIconButton(EmailIcons.Close, "Ignore this unsubscribe candidate",
                                    onClick = { vm.unsubIgnore(account, c); ignored = vm.unsubIgnored(account) })
                            }
                            if (c.reasons.isNotEmpty()) Text(c.reasons.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            androidx.compose.foundation.layout.FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                if (c.mailtoIndex >= 0) PrimaryButton("Request Unsubscribe", { ask = c }, loading = busy == c.uid, small = true)
                                c.link?.let { url -> GhostButton("Link Unsubscribe", { openInBrowser(context, url) }, icon = EmailIcons.Web, small = true) }
                                if (c.agentIndex >= 0) GhostButton("Agent Unsubscribe", { toAgent(listOf(c)) }, icon = EmailIcons.Sparkle, small = true)
                            }
                        }
                    }
                }
            }
        }
    }
    bulkAsk?.let { action ->
        val n = shown.sumOf { it.allUids.size }
        OutisDialog(
            onDismiss = { bulkAsk = null },
            title = null,
            text = { Text(if (action == "delete") "Delete all $n reviewed unsubscribe email${if (n == 1) "" else "s"}?"
                else "Mark $n remaining email${if (n == 1) "" else "s"} as spam and delete ${if (n == 1) "it" else "them"}?") },
            confirmButton = { DangerButton(if (action == "delete") "Delete all" else "Spam + delete", { bulkAsk = null; cleanup(action) }, small = true) },
            dismissButton = { GhostButton("Cancel", { bulkAsk = null }, small = true) },
        )
    }
    ask?.let { c ->
        val label = c.fromName.ifBlank { c.fromAddress }
        OutisDialog(
            onDismiss = { ask = null },
            title = "Unsubscribe?",
            text = { Text("Send unsubscribe email to $label?") },
            confirmButton = {
                PrimaryButton("Unsubscribe", {
                    ask = null
                    busy = c.uid
                    scope.launch {
                        try {
                            val r = vm.api.unsubscribeExecute(c.uid, c.folder, account, c.mailtoIndex)
                            if (!r.success) throw IllegalStateException(r.error ?: "Could not unsubscribe")
                            scan = scan?.let { it.copy(candidates = it.candidates.filterNot { x -> x.uid == c.uid && x.folder == c.folder }) }
                            val run = (r.run?.get("id") as? JsonPrimitive)?.contentOrNull
                            if (run != null) vm.snack(Snack("Unsubscribed and deleted email", "Undo") { attempt { vm.api.undoRun(run) }; vm.reload() })
                            else vm.snack("Unsubscribed" + (r.deleteError?.let { "; $it" } ?: ""))
                        } catch (e: Exception) { vm.snack(errorText(e)) }
                        busy = null
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { ask = null }, small = true) },
        )
    }
}
