package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.EuDatePicker
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.rememberEuDatePickerState
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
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
 * The per-account part of Email Settings, in the web's order (mail/settingsPage.js:569 `_showEmailSettingsPage`):
 * Email Reply Writing Style (Extract / Save), Show Email Tags, Show Inline Images, Translate To, Auto Reply.
 */
@Composable
fun EmailPreferences(vm: EmailViewModel, accountId: String?) {
    val scope = rememberCoroutineScope()
    var style by remember(accountId) { mutableStateOf<String?>(null) }
    var styleBusy by remember(accountId) { mutableStateOf<String?>(null) }
    var lang by remember(accountId) { mutableStateOf<String?>(null) }
    LaunchedEffect(accountId) {
        vm.loadConfig(accountId, force = true)
        style = attempt { vm.api.style(accountId) }.getOrDefault("")
    }
    val cfg = vm.configOf(accountId)
    if (lang == null && cfg != null) lang = cfg["email_translate_language"]?.ifBlank { null } ?: "English"

    CardGroup("Email Reply Writing Style", footer = "Used when Outis drafts replies for you. Extract analyses sent emails from this account and saves a writing-style prompt for AI replies.") {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (style == null) LoadingState()
            else OutisTextField(style!!, { style = it }, label = "Writing style", singleLine = false, minLines = 4, maxLines = 12, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Extract", {
                    styleBusy = "extract"
                    scope.launch {
                        try { style = vm.api.extractStyle(accountId); vm.snack("Email writing style extracted") }
                        catch (e: Exception) { vm.snack("Failed to extract email writing style: ${errorText(e)}") }
                        styleBusy = null
                    }
                }, icon = EmailIcons.Sparkle, loading = styleBusy == "extract", enabled = styleBusy == null && style != null, small = true)
                PrimaryButton("Save", {
                    styleBusy = "save"
                    scope.launch {
                        try { vm.api.putStyle(accountId, style.orEmpty()); vm.snack("Email writing style saved") }
                        catch (e: Exception) { vm.snack("Failed to save email writing style: ${errorText(e)}") }
                        styleBusy = null
                    }
                }, loading = styleBusy == "save", enabled = styleBusy == null && style != null, small = true)
            }
        }
    }

    CardGroup("Display") {
        SwitchRow("Show Email Tags", checked = vm.showTags, onCheckedChange = vm::updateShowTags, icon = EmailIcons.Filter,
            subtitle = "Choose which labels appear on email cards. Turn off tagging in Automations.", divider = true)
        val shown = cfg?.get("email_view_inline_images")?.let { it != "false" } ?: true
        SwitchRow("Show Inline Images", checked = shown, icon = EmailIcons.Image, enabled = cfg != null,
            subtitle = "Off: images embedded in email bodies stay hidden until you load them.", divider = true,
            onCheckedChange = { show ->
                scope.launch {
                    try { vm.api.putConfig(accountId, buildJsonObject { put("email_view_inline_images", show) }); vm.loadConfig(accountId, force = true) }
                    catch (e: Exception) { vm.snack("Failed to save inline image setting") }
                }
            })
        SwitchRow("Ask before event changes found in mail", checked = cfg?.get("email_calendar_changes") != "auto", icon = OutisIcons.CalendarDays, enabled = cfg != null,
            subtitle = "On: an email that moves or cancels an event you have waits in Needs you. Off: the event changes at once and you are notified. For all accounts.", divider = true,
            onCheckedChange = { ask ->
                scope.launch {
                    try { vm.api.putConfig(accountId, buildJsonObject { put("email_calendar_changes", if (ask) "ask" else "auto") }); vm.loadConfig(accountId, force = true) }
                    catch (e: Exception) { vm.snack("Failed to save the event changes setting: ${errorText(e)}") }
                }
            })
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            OutisTextField(lang.orEmpty(), { lang = it.take(64) }, label = "Translate To", leadingIcon = EmailIcons.Translate, enabled = cfg != null,
                supportingText = "Language for Translate in the reader and for the Inbox assistant's Translations option.",
                trailing = {
                    LinkButton("Save", {
                        val language = lang.orEmpty().trim().ifBlank { "English" }
                        lang = language
                        scope.launch {
                            try { vm.api.putConfig(accountId, buildJsonObject { put("email_translate_language", language) }); vm.loadConfig(accountId, force = true); vm.snack("Translate To: $language") }
                            catch (e: Exception) { vm.snack("Failed to save translation language: ${errorText(e)}") }
                        }
                    }, enabled = cfg != null)
                },
                modifier = Modifier.fillMaxWidth())
        }
    }

    if (cfg != null && !accountId.isNullOrBlank()) AutoReplyCard(vm, accountId, cfg)
}

/** Auto Reply for one account (settingsPage.js:273-323 form, 728-800 save); the switch saves at once, as the web. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AutoReplyCard(vm: EmailViewModel, accountId: String, cfg: Map<String, String>) {
    val scope = rememberCoroutineScope()
    val initial = remember(accountId, cfg) { AutoReply.parse(cfg) }
    var c by remember(accountId, cfg) { mutableStateOf(initial.copy(message = initial.message.ifBlank { AutoReply.DEFAULT_MESSAGE })) }
    var picking by remember { mutableStateOf<String?>(null) }
    var cooldownMenu by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }

    fun save(next: AutoReply.Config, quiet: Boolean) {
        saving = true
        scope.launch {
            try {
                vm.api.putConfig(accountId, buildJsonObject {
                    put("email_auto_reply", next.enabled)
                    put("email_auto_reply_start", AutoReply.dateValue(next.start))
                    put("email_auto_reply_end", AutoReply.dateValue(next.end))
                    put("email_auto_reply_subject", next.subject)
                    put("email_auto_reply_message", next.message)
                    put("email_auto_reply_cooldown", next.cooldown)
                    put("email_auto_reply_scope", "account")
                    put("email_auto_reply_account_id", accountId)
                    put("email_auto_reply_pause_notifications", next.pauseNotifications)
                    put("email_auto_reply_exclude_automated", next.excludeAutomated)
                })
                val calendarOk = attempt { vm.syncAwayTask(next, accountId) }.isSuccess
                if (!quiet) vm.snack("Email settings saved")
                if (!calendarOk) vm.snack("Saved, but the calendar event could not be updated")
                vm.loadConfig(accountId, force = true)
            } catch (e: Exception) { vm.snack("Failed to save email settings: ${errorText(e)}") }
            saving = false
        }
    }

    val active = AutoReply.isActive(c.copy(scope = "account", accountId = accountId), accountId, java.time.LocalDate.now())
    CardGroup("Auto Reply (${vm.accountLabel(accountId)})", footer = "Holiday or away replies for incoming mail. The away period shows on the calendar.") {
        SwitchRow("Auto reply", checked = c.enabled, subtitle = if (c.enabled) (if (active) "Enabled · active now" else "Enabled") else "Disabled",
            icon = EmailIcons.Reply, divider = true, enabled = !saving,
            onCheckedChange = { on -> c = c.copy(enabled = on); save(c, quiet = true) })
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Start: ${AutoReply.dateValue(c.start).ifBlank { null }?.let { DateText.isoDate(it) } ?: "any"}", { picking = "start" }, icon = EmailIcons.Clock, small = true)
                GhostButton("End: ${AutoReply.dateValue(c.end).ifBlank { null }?.let { DateText.isoDate(it) } ?: "any"}", { picking = "end" }, icon = EmailIcons.Clock, small = true)
            }
            OutisTextField(c.subject, { c = c.copy(subject = it) }, label = "Subject", placeholder = AutoReply.DEFAULT_SUBJECT, modifier = Modifier.fillMaxWidth())
            OutisTextField(c.message, { c = c.copy(message = it) }, label = "Message", singleLine = false, minLines = 3, maxLines = 8, modifier = Modifier.fillMaxWidth())
            Box {
                Pill("Send to same sender: " + (AutoReply.COOLDOWNS.firstOrNull { it.first == c.cooldown }?.second ?: c.cooldown),
                    variant = PillVariant.Input, onClick = { cooldownMenu = true })
                DropdownMenu(cooldownMenu, { cooldownMenu = false }) {
                    AutoReply.COOLDOWNS.forEach { (k, label) ->
                        DropdownMenuItem(text = { Text(label) }, onClick = { cooldownMenu = false; c = c.copy(cooldown = k) })
                    }
                }
            }
        }
        SwitchRow("Skip automated senders", checked = c.excludeAutomated, divider = true,
            subtitle = "No-reply, lists, bulk mail",
            onCheckedChange = { c = c.copy(excludeAutomated = it) })
        SwitchRow("Pause notifications", checked = c.pauseNotifications, divider = true,
            subtitle = "New-mail and urgent-mail notifications for this account, while active",
            onCheckedChange = { c = c.copy(pauseNotifications = it) })
        Row(Modifier.padding(Space.md)) { PrimaryButton("Save", { save(c, quiet = false) }, loading = saving, small = true) }
    }

    picking?.let { which ->
        val today = java.time.LocalDate.now()
        val current = AutoReply.dateValue(if (which == "start") c.start else c.end).ifBlank { today.toString() }
        val st = rememberEuDatePickerState(java.time.LocalDate.parse(current))
        DatePickerDialog(
            onDismissRequest = { picking = null },
            confirmButton = {
                PrimaryButton("OK", {
                    val d = st.selectedDateMillis?.let { DateText.pickerDay(it).toString() }.orEmpty()
                    c = if (which == "start") c.copy(start = d) else c.copy(end = d)
                    picking = null
                }, small = true)
            },
            dismissButton = {
                Row {
                    GhostButton("Clear", { c = if (which == "start") c.copy(start = "") else c.copy(end = ""); picking = null }, small = true)
                    GhostButton("Cancel", { picking = null }, small = true)
                }
            },
        ) { EuDatePicker(st) }
    }
}

/**
 * Add / Edit Email Account (static/js/settings/index.js:1658-2200): provider presets, name, email, display name, IMAP and SMTP
 * (Same as IMAP), Default; Test, then Save (a failed test asks "Save anyway"), Remove with a confirm. Google OAuth
 * (Workspace / .edu): Connect with Google saves the account, then opens the sign-in in the browser
 * (settings/index.js:1950-1961); the server callback returns to `outis://email/oauth/<status>` and the form reloads its status.
 */
@Composable
fun AccountFormScreen(vm: EmailViewModel, editId: String?, snackHost: SnackbarHostState, serverUrl: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var loaded by remember { mutableStateOf(editId == null) }
    var provider by remember { mutableStateOf<dev.outis.app.core.network.AppSpec.EmailPreset?>(null) }
    var providerMenu by remember { mutableStateOf(false) }
    var name by remember { mutableStateOf("") }
    var from by remember { mutableStateOf("") }
    var display by remember { mutableStateOf("") }
    var imapHost by remember { mutableStateOf("") }
    var imapPort by remember { mutableStateOf("993") }
    var imapUser by remember { mutableStateOf("") }
    var imapPass by remember { mutableStateOf("") }
    var starttls by remember { mutableStateOf(false) }
    var smtpHost by remember { mutableStateOf("") }
    var smtpPort by remember { mutableStateOf("465") }
    var smtpSec by remember { mutableStateOf("ssl") }
    var secMenu by remember { mutableStateOf(false) }
    var same by remember { mutableStateOf(true) }
    var smtpUser by remember { mutableStateOf("") }
    var smtpPass by remember { mutableStateOf("") }
    var isDefault by remember { mutableStateOf(false) }
    var oauth by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<String?>(null) }
    var testedOk by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf<String?>(null) }
    var askSave by remember { mutableStateOf<String?>(null) }
    var askRemove by remember { mutableStateOf(false) }
    var removeNote by remember { mutableStateOf("") }
    LaunchedEffect(askRemove) {
        removeNote = if (askRemove && editId != null) attempt { vm.api.accountPending(editId) }.getOrNull()
            ?.let { (s, d) -> accountRemovalNote(s, d) }.orEmpty() else ""
    }
    var savedId by remember { mutableStateOf(editId) }

    suspend fun refreshOauth() {
        val id = savedId ?: return
        attempt { vm.api.accountRows().firstOrNull { (it["id"] as? JsonPrimitive)?.contentOrNull == id } }.getOrNull()?.let { row ->
            oauth = (row["oauth_provider"] as? JsonPrimitive)?.contentOrNull.orEmpty()
            if (imapHost.isBlank()) (row["imap_host"] as? JsonPrimitive)?.contentOrNull?.let { imapHost = it }
            if (smtpHost.isBlank()) (row["smtp_host"] as? JsonPrimitive)?.contentOrNull?.let { smtpHost = it }
        }
    }
    LaunchedEffect(vm.oauthReturns) { if (vm.oauthReturns > 0) refreshOauth() }
    androidx.lifecycle.compose.LifecycleResumeEffect(savedId) {
        scope.launch { refreshOauth() }
        onPauseOrDispose { }
    }

    LaunchedEffect(editId) {
        if (editId == null) return@LaunchedEffect
        try {
            val row = vm.api.accountRows().firstOrNull { (it["id"] as? JsonPrimitive)?.contentOrNull == editId }
            if (row != null) {
                fun s(k: String) = (row[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
                name = s("name"); from = s("from_address"); display = s("display_name")
                imapHost = s("imap_host"); imapPort = s("imap_port").ifBlank { "993" }; imapUser = s("imap_user")
                starttls = (row["imap_starttls"] as? JsonPrimitive)?.booleanOrNull == true
                smtpHost = s("smtp_host"); smtpPort = s("smtp_port").ifBlank { "465" }
                smtpSec = s("smtp_security").ifBlank { AccountPresets.smtpSecurityFor(smtpPort.toIntOrNull() ?: 465) }
                smtpUser = s("smtp_user"); same = smtpUser.isBlank() || smtpUser == imapUser
                isDefault = (row["is_default"] as? JsonPrimitive)?.booleanOrNull == true
                oauth = s("oauth_provider")
            } else msg = "Account not found"
        } catch (e: Exception) { msg = errorText(e, "Could not load the account") }
        loaded = true
    }

    fun body(): JsonObject = buildJsonObject {
        put("name", name.trim()); put("from_address", from.trim()); put("display_name", display.trim())
        put("imap_host", imapHost.trim()); put("imap_port", imapPort.toIntOrNull() ?: 993); put("imap_user", imapUser.trim())
        put("imap_starttls", starttls)
        put("smtp_host", smtpHost.trim()); put("smtp_port", smtpPort.toIntOrNull() ?: 465); put("smtp_security", smtpSec)
        put("smtp_user", if (same) imapUser.trim() else smtpUser.trim())
        put("is_default", isDefault)
        if (imapPass.isNotEmpty()) put("imap_password", imapPass)
        val sp = if (same) imapPass else smtpPass
        if (sp.isNotEmpty()) put("smtp_password", sp)
    }

    suspend fun test(): Pair<Boolean, String> {
        var b = body()
        if (editId != null && imapPass.isEmpty()) b = JsonObject(b + ("account_id" to JsonPrimitive(editId)))
        val o = vm.api.testAccount(b)
        fun half(k: String): Pair<Boolean, String?>? = (o[k] as? JsonObject)?.let {
            ((it["ok"] as? JsonPrimitive)?.booleanOrNull == true) to (it["error"] as? JsonPrimitive)?.contentOrNull
        }
        val sendOnly = imapHost.isBlank()
        val ok = (o["ok"] as? JsonPrimitive)?.booleanOrNull == true || (sendOnly && half("smtp")?.first == true)
        return ok to AccountPresets.testMessage(listOfNotNull(half("imap")?.let { "imap" to it }, half("smtp")?.let { "smtp" to it }).toMap(), sendOnly)
    }

    fun doSave() {
        busy = "save"
        scope.launch {
            try {
                val b = body().let { if (name.isBlank()) JsonObject(it + ("name" to JsonPrimitive(from.trim()))) else it }
                val r = vm.api.saveAccount(savedId, b)
                val ok = (r["ok"] as? JsonPrimitive)?.booleanOrNull == true || r["id"] != null
                if (!ok) msg = (r["error"] as? JsonPrimitive)?.contentOrNull ?: "Failed"
                else {
                    vm.snack("Email account saved. For more settings, go to Settings > Email.")
                    vm.loadAccounts(); vm.reload()
                    onBack()
                }
            } catch (e: Exception) { msg = errorText(e) }
            busy = null
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(snackHost) },
        topBar = { OutisTopBar(if (editId == null) "Add Email Account" else "Edit Email Account", onBack = onBack, icon = EmailIcons.Mail) },
    ) { pad ->
        if (!loaded) { Box(Modifier.padding(pad).fillMaxSize()) { LoadingState() }; return@Scaffold }
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = Space.xxl)) {
            val edited: () -> Unit = { testedOk = false }
            CardGroup("Account") {
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Box {
                        Pill("Provider: " + (provider?.label ?: "Custom…"), icon = EmailIcons.Mail, variant = PillVariant.Input, onClick = { providerMenu = true })
                        DropdownMenu(providerMenu, { providerMenu = false }) {
                            DropdownMenuItem(text = { Text("Custom…") }, onClick = { providerMenu = false; provider = null })
                            AccountPresets.all.forEach { p ->
                                DropdownMenuItem(text = { Text(p.label) }, onClick = {
                                    providerMenu = false; provider = p; edited()
                                    imapHost = p.imapHost; imapPort = p.imapPort.toString(); starttls = p.imapStartTls
                                    smtpHost = p.smtpHost; smtpPort = p.smtpPort.toString(); smtpSec = p.smtpSecurity
                                })
                            }
                        }
                    }
                    provider?.let { AccountPresets.noteText(it) }?.let { note ->
                        val url = provider?.note?.url
                        Banner(note, actionLabel = url?.let { "Open" }, onAction = url?.let { u -> { openInBrowser(context, u) } })
                    }
                    OutisTextField(name, { name = it; edited() }, label = "Name", placeholder = "(optional — leave blank to use email)", modifier = Modifier.fillMaxWidth())
                    OutisTextField(from, { val old = from; from = it; edited(); if (imapUser.isBlank() || imapUser == old) imapUser = it }, label = "Email", placeholder = "you@example.com",
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
                    OutisTextField(display, { display = it }, label = "Display Name", placeholder = "Your Name", modifier = Modifier.fillMaxWidth())
                }
            }
            if (oauth == "google" || provider?.oauth != null) {
                CardGroup("Google OAuth2") {
                    ListRow(if (oauth == "google") "Connected via Google OAuth" else "Not connected — tap below to authorize",
                        subtitle = "Signs in with Google in the browser, then comes back here.", icon = EmailIcons.Web)
                    Box(Modifier.padding(Space.md)) {
                        PrimaryButton(if (oauth == "google") "Reconnect with Google" else "Connect with Google", {
                            if (name.isBlank() && from.isBlank()) { msg = "Enter a Name or Email first"; return@PrimaryButton }
                            busy = "oauth"; msg = null
                            scope.launch {
                                try {
                                    val b = body().let { if (name.isBlank()) JsonObject(it + ("name" to JsonPrimitive(from.trim()))) else it }
                                    val r = vm.api.saveAccount(savedId, b)
                                    val ok = (r["ok"] as? JsonPrimitive)?.booleanOrNull == true || r["id"] != null
                                    val id = savedId ?: (r["id"] as? JsonPrimitive)?.contentOrNull
                                    if (!ok || id == null) msg = (r["error"] as? JsonPrimitive)?.contentOrNull ?: "Save failed"
                                    else {
                                        savedId = id
                                        val url = vm.api.googleAuthorizeUrl(id)
                                        if (url.isBlank()) msg = "The server did not return a sign-in link" else openInBrowser(context, url)
                                    }
                                } catch (e: Exception) { msg = errorText(e, "Could not start the Google sign-in") }
                                busy = null
                            }
                        }, icon = EmailIcons.Web, loading = busy == "oauth", enabled = busy == null, small = true)
                    }
                }
            }
            CardGroup("Incoming (IMAP)") {
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(imapHost, { imapHost = it; edited() }, label = "Host", placeholder = "imap.example.com", modifier = Modifier.fillMaxWidth())
                    OutisTextField(imapPort, { imapPort = it.filter(Char::isDigit).take(5); edited() }, label = "Port", placeholder = "993",
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
                    OutisTextField(imapUser, { imapUser = it; edited() }, label = "Username", placeholder = "you@example.com", modifier = Modifier.fillMaxWidth())
                    OutisTextField(imapPass, { imapPass = it; edited() }, label = "Password", placeholder = if (editId != null) "(leave blank to keep current)" else null,
                        visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        supportingText = "For Gmail, iCloud and Yahoo: an App Password, not your normal account password.", modifier = Modifier.fillMaxWidth())
                }
                SwitchRow("STARTTLS", checked = starttls, onCheckedChange = { starttls = it; edited() },
                    subtitle = "On for port 143 to upgrade plain to TLS. Off for 993 (IMAPS) or a local server with no TLS.")
            }
            CardGroup("Outgoing (SMTP)") {
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(smtpHost, { smtpHost = it; edited() }, label = "Host", placeholder = "smtp.example.com",
                        supportingText = "Leave blank to make this account read-only.", modifier = Modifier.fillMaxWidth())
                    OutisTextField(smtpPort, { smtpPort = it.filter(Char::isDigit).take(5); edited() }, label = "Port", placeholder = "465",
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
                    Box {
                        Pill("Security: " + when (smtpSec) { "starttls" -> "STARTTLS"; "none" -> "None"; else -> "SSL" }, variant = PillVariant.Input, onClick = { secMenu = true })
                        DropdownMenu(secMenu, { secMenu = false }) {
                            listOf("ssl" to "SSL", "starttls" to "STARTTLS", "none" to "None").forEach { (k, l) ->
                                DropdownMenuItem(text = { Text(l) }, onClick = { secMenu = false; smtpSec = k; edited() })
                            }
                        }
                    }
                }
                SwitchRow("Same as IMAP", checked = same, onCheckedChange = { same = it; edited() }, divider = !same,
                    subtitle = "Use the IMAP username and password for SMTP too.")
                if (!same) Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(smtpUser, { smtpUser = it; edited() }, label = "Username", modifier = Modifier.fillMaxWidth())
                    OutisTextField(smtpPass, { smtpPass = it; edited() }, label = "Password", placeholder = if (editId != null) "(leave blank to keep current)" else null,
                        visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
                }
            }
            CardGroup(null) {
                SwitchRow("Default", checked = isDefault, onCheckedChange = { isDefault = it }, subtitle = "Used when nothing else is selected.", icon = EmailIcons.Star)
            }
            msg?.let { Text(it, color = if (testedOk) MaterialTheme.colorScheme.muted else MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) }
            PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.gutter)) {
                GhostButton(if (testedOk) "Test passed" else "Test", {
                    busy = "test"; msg = null
                    scope.launch {
                        try { val (ok, text) = test(); testedOk = ok; msg = text.ifBlank { null } }
                        catch (e: Exception) { testedOk = false; msg = errorText(e, "The test did not run.") }
                        busy = null
                    }
                }, icon = EmailIcons.Check, loading = busy == "test", enabled = busy == null, small = true)
                PrimaryButton(if (editId == null) "Create" else "Save", {
                    if (name.isBlank() && from.isBlank()) { msg = "Need at least a Name or Email"; return@PrimaryButton }
                    val oauthPending = provider?.oauth != null || oauth == "google"
                    if (testedOk || oauthPending) { doSave(); return@PrimaryButton }
                    busy = "save"
                    scope.launch {
                        val (ok, text) = try { test() } catch (e: Exception) { false to errorText(e, "The server could not be reached") }
                        busy = null
                        if (ok) { testedOk = true; doSave() } else askSave = text.ifBlank { "The server could not be reached" }
                    }
                }, loading = busy == "save", enabled = busy == null, small = true)
                if (editId != null) DangerButton("Remove", { askRemove = true }, enabled = busy == null, small = true)
            }
            Text("More account settings (rules, writing style, Auto Reply) are under Email settings.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
        }
    }
    askSave?.let { err ->
        OutisDialog(
            onDismiss = { askSave = null },
            title = "Connection test failed",
            text = { Text("${err.trimEnd('.', ' ')}. Save this account anyway? It shows as not connected until a check passes.") },
            confirmButton = { PrimaryButton("Save anyway", { askSave = null; doSave() }, small = true) },
            dismissButton = { GhostButton("Keep editing", { askSave = null }, small = true) },
        )
    }
    if (askRemove && editId != null) {
        OutisDialog(
            onDismiss = { askRemove = false },
            title = "Remove \"${name.ifBlank { from }}\"?",
            text = { Text(listOf("The mailbox itself is not touched.", removeNote).filter { it.isNotBlank() }.joinToString(" ")) },
            confirmButton = {
                DangerButton("Remove", {
                    askRemove = false
                    scope.launch {
                        try { vm.api.deleteAccount(editId); vm.snack("Account removed"); vm.loadAccounts(); vm.reload(); onBack() }
                        catch (e: Exception) { msg = "Could not remove \"${name.ifBlank { from }}\". ${errorText(e)}" }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { askRemove = false }, small = true) },
        )
    }
}
