package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.network.userText
import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/** One snackbar: text, and an optional action (Undo, Retry). */
data class Snack(val text: String, val action: String? = null, val onAction: (suspend () -> Unit)? = null)

/** Email's inner navigation. */
sealed interface EmailScreen {
    data object Inbox : EmailScreen
    data class Reader(val item: MailItem) : EmailScreen
    data class Compose(val state: ComposeState) : EmailScreen
    data object Settings : EmailScreen
    data object Scheduled : EmailScreen
    data object Unsubscribe : EmailScreen
    /** Add (null) or edit an account (static/js/settings/index.js:1658 `showEmailForm`). */
    data class AccountForm(val id: String?) : EmailScreen
}

/** Account scope of the inbox: one account, or every enabled account merged. */
const val UNIFIED = "*"
const val SCHEDULED_FOLDER = "__scheduled__"

/** [userText], rethrowing cancellation. */
fun errorText(e: Throwable, fallback: String = "Something went wrong"): String =
    if (e is kotlinx.coroutines.CancellationException) throw e else e.userText(fallback)

class EmailViewModel(private val outis: OutisApi, appContext: Context) : ViewModel() {
    val api = EmailApi(outis)
    private val prefs = appContext.getSharedPreferences("email_prefs", Context.MODE_PRIVATE)

    private val _snacks = MutableSharedFlow<Snack>(extraBufferCapacity = 8)
    val snacks: SharedFlow<Snack> = _snacks
    fun snack(s: Snack) { _snacks.tryEmit(s) }
    fun snack(text: String) = snack(Snack(text))
    /** Runs a snackbar action in the view model scope (survives leaving the screen). */
    fun runAction(block: suspend () -> Unit) { viewModelScope.runAction({ snack(it) }) { block() } }

    // ── navigation ──────────────────────────────────────────────────
    val stack = mutableStateListOf<EmailScreen>(EmailScreen.Inbox)
    val screen: EmailScreen get() = stack.last()
    fun push(s: EmailScreen) { stack.add(s) }
    /** False when already at the inbox (the feature itself should go back). */
    fun pop(): Boolean { if (stack.size <= 1) return false; stack.removeAt(stack.lastIndex); return true }

    // ── accounts ────────────────────────────────────────────────────
    var accounts by mutableStateOf<List<EmailAccount>>(emptyList()); private set
    var accountsLoaded by mutableStateOf(false); private set
    var accountsError by mutableStateOf<String?>(null); private set
    var configured by mutableStateOf(true); private set
    var canSend by mutableStateOf(true); private set
    /** Account id, [UNIFIED], or null (server default) before accounts load. */
    var scope by mutableStateOf<String?>(prefs.getString("scope", null)); private set
    val unread = mutableStateMapOf<String, Int>()
    private val configs = mutableStateMapOf<String, Map<String, String>>()

    val myAddresses: List<String> get() = accounts.mapNotNull { it.address.ifBlank { null } }
    val enabledAccounts: List<EmailAccount> get() = accounts.filter { it.enabled }
    val isUnified: Boolean get() = scope == UNIFIED && enabledAccounts.size > 1
    /** Account id for calls in single scope (null = server default). */
    val singleAccount: String? get() = scope?.takeIf { it != UNIFIED } ?: accounts.firstOrNull { it.isDefault }?.id

    fun accountLabel(id: String?): String =
        accounts.firstOrNull { it.id == id }?.label ?: accounts.firstOrNull { it.isDefault }?.label ?: "Email"

    // ── inbox ───────────────────────────────────────────────────────
    var folders by mutableStateOf(listOf("INBOX")); private set
    var folder by mutableStateOf("INBOX"); private set
    var filter by mutableStateOf("all"); private set
    var query by mutableStateOf(""); private set
    /** Search options (Attachments, Date range); "Not done" is the `undone` filter. Not sent with a text search, as the web. */
    var options by mutableStateOf(SearchOptions()); private set
    /** The server address, for the "Open email" link in reply reminders. */
    var serverBase: String = ""
    val items = mutableStateListOf<MailItem>()
    var total by mutableStateOf(0); private set
    var loading by mutableStateOf(false); private set
    var loadingMore by mutableStateOf(false); private set
    var loaded by mutableStateOf(false); private set
    var error by mutableStateOf<String?>(null); private set
    private val unifiedCursor = mutableMapOf<String, Pair<Int, Int>>()
    private var loadJob: Job? = null

    val selection = mutableStateMapOf<String, MailItem>()
    val selecting: Boolean get() = selection.isNotEmpty()
    /** Bulk delete waiting for "delete for good" confirmation: (account, folder, uids). */
    var pendingPermanent by mutableStateOf<Triple<String?, String, List<String>>?>(null)

    val hasMore: Boolean get() = when {
        query.isNotBlank() -> false
        isUnified -> unifiedCursor.values.any { (next, tot) -> next < tot }
        else -> items.size < total
    }

    fun start(arg: String?) {
        if (accountsLoaded) { if (arg != null) openArg(arg); return }
        viewModelScope.launch {
            loadAccounts()
            reload()
            if (arg != null) openArg(arg)
        }
    }

    suspend fun loadAccounts() {
        try {
            val r = api.accounts()
            accounts = r.accounts
            configured = r.configured
            canSend = r.canSend
            accountsError = null
            val valid = scope == UNIFIED && r.accounts.count { it.enabled } > 1 || r.accounts.any { it.id == scope }
            if (!valid) scope = r.accounts.firstOrNull { it.isDefault }?.id ?: r.accounts.firstOrNull()?.id
            accountsLoaded = true
            refreshUnread()
            loadFolders()
        } catch (e: Exception) {
            accountsError = errorText(e, "Could not load mail accounts")
            accountsLoaded = true
        }
    }

    private fun refreshUnread() {
        enabledAccounts.forEach { a ->
            viewModelScope.launch { attempt { api.unreadState(a.id) }.onSuccess { unread[a.id] = it.unreadCount } }
        }
    }

    private suspend fun loadFolders() {
        if (isUnified) { folders = listOf("INBOX"); return }
        attempt { api.folders(singleAccount) }.onSuccess { r ->
            if (r.folders.isNotEmpty()) folders = r.folders
        }
    }

    fun selectScope(id: String) {
        if (id == scope) return
        scope = id
        prefs.edit().putString("scope", id).apply()
        folder = "INBOX"
        selection.clear()
        listMaxUid = null
        viewModelScope.launch { loadFolders() }
        reload()
    }

    fun selectFolder(f: String) {
        if (f == SCHEDULED_FOLDER) { push(EmailScreen.Scheduled); return }
        folder = f; selection.clear(); reload()
    }

    fun applyFilter(f: String) { filter = f; reload() }

    fun applyOptions(o: SearchOptions) { options = o; reload() }

    fun search(q: String) { query = q.trim(); reload() }

    fun clearSearch() { if (query.isNotEmpty()) { query = ""; reload() } }

    fun reload(refresh: Boolean = false) {
        loadJob?.cancel()
        loadJob = viewModelScope.launch {
            loading = true
            error = null
            try {
                val (rows, tot) = fetchFirst(refresh)
                items.clear(); items.addAll(rows); total = tot
                loaded = true
                newMailWaiting = false
                if (!isUnified && folder == "INBOX" && filter == "all" && query.isBlank() && !options.active) listMaxUid = rows.mapNotNull { it.row.uid.toLongOrNull() }.maxOrNull() ?: listMaxUid
                if (refresh) refreshUnread()
            } catch (e: Exception) {
                error = errorText(e, "Could not load mail")
            } finally {
                loading = false
            }
        }
    }

    private suspend fun fetchFirst(refresh: Boolean): Pair<List<MailItem>, Int> {
        val q = query
        if (isUnified) {
            unifiedCursor.clear()
            val pages = enabledAccounts.map { a ->
                viewModelScope.async {
                    val r = if (q.length >= 2) api.search(q, "INBOX", a.id) else api.list("INBOX", a.id, filter, 0, refresh = refresh, options = options)
                    if (r.error != null && r.emails.isEmpty()) throw ApiException(0, "${a.label}: ${r.error}")
                    unifiedCursor[a.id] = r.emails.size to r.total
                    r.emails.map { MailItem(a.id, it.folder ?: "INBOX", it) }
                }
            }.awaitAll()
            return UnifiedInbox.merge(pages) to unifiedCursor.values.sumOf { it.second }
        }
        val acct = singleAccount
        val r = if (q.length >= 2) api.search(q, folder, acct) else api.list(folder, acct, filter, 0, refresh = refresh, options = options)
        if (r.error != null && r.emails.isEmpty()) throw ApiException(0, r.error)
        return r.emails.map { MailItem(acct, it.folder ?: folder, it) } to r.total
    }

    fun loadMore() {
        if (loadingMore || loading || !hasMore) return
        viewModelScope.launch {
            loadingMore = true
            try {
                if (isUnified) {
                    val pages = enabledAccounts.filter { a -> unifiedCursor[a.id]?.let { it.first < it.second } == true }.map { a ->
                        viewModelScope.async {
                            val (next, _) = unifiedCursor.getValue(a.id)
                            val r = api.list("INBOX", a.id, filter, next, options = options)
                            unifiedCursor[a.id] = (next + r.emails.size).let { n -> if (r.emails.isEmpty()) r.total else n } to r.total
                            r.emails.map { MailItem(a.id, it.folder ?: "INBOX", it) }
                        }
                    }.awaitAll()
                    val merged = UnifiedInbox.merge(listOf(items.toList()) + pages)
                    items.clear(); items.addAll(merged)
                } else {
                    val acct = singleAccount
                    val r = api.list(folder, acct, filter, items.size, options = options)
                    if (r.emails.isEmpty()) total = items.size
                    val known = items.map { it.key }.toHashSet()
                    items.addAll(r.emails.map { MailItem(acct, it.folder ?: folder, it) }.filter { it.key !in known })
                }
            } catch (e: Exception) {
                snack(errorText(e, "Could not load more"))
            } finally {
                loadingMore = false
            }
        }
    }

    // ── row mutations ───────────────────────────────────────────────

    private fun replace(item: MailItem, row: EmailRow) {
        val i = items.indexOfFirst { it.key == item.key }
        if (i >= 0) items[i] = item.copy(row = row)
    }

    private fun removeLocal(item: MailItem): Int {
        val i = items.indexOfFirst { it.key == item.key }
        if (i >= 0) { items.removeAt(i); total = (total - 1).coerceAtLeast(0) }
        selection.remove(item.key)
        return i
    }

    private fun restoreLocal(item: MailItem, at: Int) {
        if (items.none { it.key == item.key }) { items.add(at.coerceIn(0, items.size), item); total += 1 }
    }

    fun markReadLocal(item: MailItem) {
        val cur = items.firstOrNull { it.key == item.key } ?: return
        if (!cur.row.isRead) {
            replace(cur, cur.row.copy(isRead = true))
            item.accountId?.let { a -> unread[a]?.let { unread[a] = (it - 1).coerceAtLeast(0) } }
        }
    }

    fun setRead(item: MailItem, read: Boolean) = viewModelScope.launch {
        val before = items.firstOrNull { it.key == item.key }?.row ?: item.row
        replace(item, before.copy(isRead = read))
        try {
            val r = api.setRead(item.row.uid, item.folder, item.accountId, read)
            if (!r.success) throw ApiException(0, r.error ?: "Could not change read state")
            item.accountId?.let { a -> unread[a]?.let { unread[a] = (it + if (read) -1 else 1).coerceAtLeast(0) } }
        } catch (e: Exception) {
            replace(item, before); snack(errorText(e))
        }
    }

    fun setFlag(item: MailItem, on: Boolean) = viewModelScope.launch {
        val before = items.firstOrNull { it.key == item.key }?.row ?: item.row
        replace(item, before.copy(isFlagged = on))
        try {
            val r = api.setFlag(item.row.uid, item.folder, item.accountId, on)
            if (!r.success) throw ApiException(0, r.error ?: "Could not change Favourite")
        } catch (e: Exception) { replace(item, before); snack(errorText(e)) }
    }

    fun setDone(item: MailItem, done: Boolean) = viewModelScope.launch {
        val before = items.firstOrNull { it.key == item.key }?.row ?: item.row
        replace(item, before.copy(isAnswered = done))
        try {
            val r = api.setDone(item.row.uid, item.folder, item.accountId, done)
            if (!r.success) throw ApiException(0, r.error ?: "Could not change Done")
        } catch (e: Exception) { replace(item, before); snack(errorText(e)) }
    }

    /** Archive: the server records no Undo run, so a plain notice (as the web). */
    fun archive(item: MailItem, onDone: () -> Unit = {}) = viewModelScope.launch {
        val at = removeLocal(item)
        try {
            val r = api.archive(item.row.uid, item.folder, item.accountId)
            if (!r.success) throw ApiException(0, r.error ?: "Could not archive")
            snack("Archived")
            onDone()
        } catch (e: Exception) {
            restoreLocal(item, at); snack(errorText(e, "Could not archive"))
        }
    }

    /** Delete = move to Trash; the toast carries Undo when the server recorded a run (static/js/mail/index.js:899-1165). */
    fun delete(item: MailItem, onDone: () -> Unit = {}) = viewModelScope.launch {
        val at = removeLocal(item)
        try {
            val r = api.delete(item.row.uid, item.folder, item.accountId, item.row.messageId)
            if (!r.success) throw ApiException(0, r.error ?: "Could not move the email to Trash.")
            onDone()
            when {
                r.alreadyDeleted -> snack("The email was already gone from this folder")
                else -> undoSnack("Moved to Trash", listOfNotNull(runId(r.run)))
            }
        } catch (e: Exception) {
            restoreLocal(item, at); snack(errorText(e, "Could not move the email to Trash."))
        }
    }

    private fun runId(run: kotlinx.serialization.json.JsonObject?): String? {
        if (run == null) return null
        val id = (run["id"] as? JsonPrimitive)?.contentOrNull ?: return null
        val record = run["record"] as? kotlinx.serialization.json.JsonObject
        val undo = record?.get("undo") as? kotlinx.serialization.json.JsonArray
        val undone = (record?.get("undone") as? JsonPrimitive)?.booleanOrNull == true
        return if (undo.isNullOrEmpty() || undone) null else id
    }

    private fun undoSnack(text: String, runs: List<String>) {
        if (runs.isEmpty()) { snack(text); return }
        snack(Snack(text, "Undo") {
            var failed = 0
            runs.forEach { id -> attempt { api.undoRun(id) }.onFailure { failed++ } }
            snack(if (failed == 0) "Put back" else "Some emails could not be put back")
            reload()
        })
    }

    /** Move to Spam (`dest=Junk`): no Undo and no confirm, as the web; toast "Moved to Spam" (mail/inbox.js:1546-1559). */
    fun moveToSpam(item: MailItem, onDone: () -> Unit = {}) = viewModelScope.launch {
        val at = removeLocal(item)
        try {
            val r = api.move(item.row.uid, item.folder, item.accountId, "Junk")
            if (!r.success) throw ApiException(0, r.error ?: "Failed to move email to Spam")
            snack("Moved to Spam")
            onDone()
        } catch (e: Exception) { restoreLocal(item, at); snack(errorText(e, "Failed to move email to Spam")) }
    }

    /** Delete Permanently (after the confirm): no Undo. */
    fun deletePermanent(item: MailItem, onDone: () -> Unit = {}) = viewModelScope.launch {
        val at = removeLocal(item)
        try {
            val r = api.deletePermanent(item.row.uid, item.folder, item.accountId)
            if (!r.success) throw ApiException(0, r.error ?: "Failed to delete email")
            snack("Deleted forever")
            onDone()
        } catch (e: Exception) { restoreLocal(item, at); snack(errorText(e, "Failed to delete email")) }
    }

    /** "Not spam": clears the AI verdict (the mail is not moved), as the sidebar inbox's tick in the spam tag. */
    fun notSpam(item: MailItem) = viewModelScope.launch {
        val before = items.firstOrNull { it.key == item.key }?.row ?: item.row
        replace(item, before.copy(isSpam = false))
        try { api.unflagSpam(item.row.uid, item.folder, item.accountId) } catch (e: Exception) { replace(item, before); snack(errorText(e)) }
    }

    /** "Remind me": a task with a reminder at [due]; toast "Reminder set for <date>". */
    fun remind(item: MailItem, due: java.time.LocalDateTime) = viewModelScope.launch {
        val r = item.row
        try {
            api.createReplyReminder(ReplyReminder.body(r.subject, r.fromName.ifBlank { r.fromAddress }, item.folder, r.uid, serverBase, due))
            snack("Reminder set for " + DateText.monthDayTime(due))
        } catch (e: Exception) { snack(errorText(e, "Failed to create reminder")) }
    }

    /** Save to wiki: starts the notebook run; its progress and Undo live in Automations (no chat on this screen). */
    fun saveToWiki(item: MailItem) = viewModelScope.launch {
        try {
            api.fileToWiki(item.row.uid, item.folder, item.accountId)
            snack("Filing the email into the wiki; see Automations > Wiki: File email.")
        } catch (e: Exception) { snack(errorText(e)) }
    }

    // ── bulk ────────────────────────────────────────────────────────

    fun toggleSelect(item: MailItem) {
        if (selection.containsKey(item.key)) selection.remove(item.key) else selection[item.key] = item
    }

    fun bulkRead(read: Boolean) {
        val list = selection.values.toList(); selection.clear()
        list.forEach { setRead(it, read) }
    }

    /** Bulk Done (`mark-answered` per message, mail/menus.js:661). */
    fun bulkDone() {
        val list = selection.values.toList(); selection.clear()
        list.forEach { setDone(it, true) }
    }

    fun bulkArchive() {
        val list = selection.values.toList(); selection.clear()
        viewModelScope.launch {
            var failed = 0
            list.forEach { item ->
                val at = removeLocal(item)
                val ok = attempt { api.archive(item.row.uid, item.folder, item.accountId).success }.getOrDefault(false)
                if (!ok) { failed++; restoreLocal(item, at) }
            }
            snack(if (failed == 0) "Archived ${list.size}" else "Archived ${list.size - failed}; $failed failed")
        }
    }

    fun bulkDelete(allowPermanentFor: Triple<String?, String, List<String>>? = null) {
        val groups: Map<Pair<String?, String>, List<MailItem>> = if (allowPermanentFor != null) {
            val (acct, fld, uids) = allowPermanentFor
            mapOf((acct to fld) to uids.map { u -> items.firstOrNull { it.accountId == acct && it.folder == fld && it.row.uid == u } ?: MailItem(acct, fld, EmailRow(uid = u)) })
        } else selection.values.groupBy { it.accountId to it.folder }
        selection.clear()
        val count = groups.values.sumOf { it.size }
        bulkProgress = if (allowPermanentFor != null) "Deleting $count for good…" else "Moving $count to Trash…"
        viewModelScope.launch {
            val runs = mutableListOf<String>()
            var moved = 0
            var failed = 0
            for ((key, list) in groups) {
                val (acct, fld) = key
                val positions = list.associateWith { removeLocal(it) }
                try {
                    val r = api.deleteBulk(list.map { it.row.uid }, fld, acct, allowPermanent = allowPermanentFor != null)
                    runId(r.run)?.let(runs::add)
                    moved += r.deletedUids.size
                    val keep = (r.failedUids + r.needsPermanentUids).toSet()
                    list.filter { it.row.uid in keep }.forEach { restoreLocal(it, positions.getValue(it)) }
                    failed += r.failedUids.size
                    if (r.needsPermanentUids.isNotEmpty()) pendingPermanent = Triple(acct, fld, r.needsPermanentUids)
                    if (!r.success && r.error != null) snack(r.error)
                } catch (e: Exception) {
                    list.forEach { restoreLocal(it, positions.getValue(it)) }
                    failed += list.size
                    snack(errorText(e))
                }
            }
            val text = when {
                allowPermanentFor != null -> "Deleted $moved forever"
                failed > 0 -> "Moved $moved to Trash; $failed failed"
                else -> "Moved $moved to Trash"
            }
            bulkProgress = null
            if (moved > 0 || failed > 0) undoSnack(text, runs)
        }
    }

    /** The bulk delete's progress line (the web's delete overlay, mail/deleteOverlay.js); null when idle. */
    var bulkProgress by mutableStateOf<String?>(null); private set

    // ── deep link ───────────────────────────────────────────────────

    private fun openArg(arg: String) {
        when (val t = EmailTarget.parse(arg)) {
            null -> snack("That email link is not understood")
            is EmailTarget.AccountForm -> push(EmailScreen.AccountForm(t.id))
            EmailTarget.SettingsPage -> push(EmailScreen.Settings)
            is EmailTarget.DocDraft -> viewModelScope.launch {
                try {
                    val (title, content) = api.document(t.docId)
                    push(EmailScreen.Compose(composeFromDoc(EmailDoc.parse(content), title)))
                } catch (e: Exception) { snack(errorText(e, "That email draft was not found")) }
            }
            EmailTarget.ScheduledPage -> push(EmailScreen.Scheduled)
            is EmailTarget.OAuthDone -> {
                snack(t.message)
                oauthReturns++
                viewModelScope.launch { loadAccounts() }
            }
            is EmailTarget.Location -> push(EmailScreen.Reader(MailItem(t.accountId ?: singleAccount, t.folder, EmailRow(uid = t.uid))))
            is EmailTarget.MessageRef -> viewModelScope.launch {
                try {
                    val loc = api.locate(t.ref)
                    push(EmailScreen.Reader(MailItem(loc.accountId, loc.folder, EmailRow(uid = loc.uid))))
                } catch (e: Exception) { snack(errorText(e, "That email was not found in your accounts")) }
            }
        }
    }

    /** A composer filled from an email-draft document (Library > Open in Email). */
    fun composeFromDoc(p: EmailDoc.Parsed, title: String): ComposeState =
        ComposeState(if (p.inReplyTo != null) Quoting.Mode.REPLY else Quoting.Mode.NEW, singleAccount,
            sourceUid = p.sourceUid, sourceFolder = p.sourceFolder, inReplyTo = p.inReplyTo, references = p.references).apply {
            to.set(p.to); cc.set(p.cc); bcc.set(p.bcc)
            showCcBcc = p.cc.isNotBlank() || p.bcc.isNotBlank()
            subject = p.subject.ifBlank { title.takeUnless { it == "Email draft" || it == "New Email" }.orEmpty() }
            body = androidx.compose.ui.text.input.TextFieldValue(p.body)
            initial = fingerprint()
        }

    /**
     * Save as document (the web's composer is an email document, documents/index.js email mode): the draft goes to the
     * Library as an email document; Open shows it there.
     */
    fun saveAsDocument(s: ComposeState) {
        viewModelScope.launch {
            try {
                val m = s.outgoing()
                val id = api.createEmailDoc(m.subject.ifBlank { "Email draft" }, EmailDoc.build(m))
                snack(Snack("Saved to Library as a document", if (id.isNotBlank()) "Open" else null) { openFeature("library", id) })
            } catch (e: Exception) { snack(errorText(e, "Could not save the draft as a document")) }
        }
    }

    /** Bumped when a Google sign-in returns to the app, so an open account form reloads its status. */
    var oauthReturns by mutableStateOf(0); private set

    // ── per-account preferences ─────────────────────────────────────

    /** Email Preferences > Show Inline Images off is `email_view_inline_images` false (src/mail/routes.py:7090). */
    fun inlineImagesShown(accountId: String?): Boolean =
        configs[accountId.orEmpty()]?.get("email_view_inline_images")?.let { it != "false" } ?: true

    fun translateLanguage(accountId: String?): String =
        configs[accountId.orEmpty()]?.get("email_translate_language")?.ifBlank { null } ?: "English"

    fun loadConfig(accountId: String?, force: Boolean = false) {
        val k = accountId.orEmpty()
        if (!force && configs.containsKey(k)) return
        viewModelScope.launch {
            attempt { api.config(accountId) }.onSuccess { o ->
                configs[k] = o.mapValues { (_, v) -> (v as? JsonPrimitive)?.contentOrNull.orEmpty() }
            }
        }
    }

    /** The loaded `/api/email/config` of [accountId], as strings (null before it loads). */
    fun configOf(accountId: String?): Map<String, String>? = configs[accountId.orEmpty()]

    /** "Auto Reply - Active" in the header (settingsPage.js:241-251) for the inbox scope. */
    val autoReplyActive: Boolean get() {
        if (isUnified) return false
        val acct = singleAccount
        val c = configOf(acct) ?: return false
        return AutoReply.isActive(AutoReply.parse(c), acct, java.time.LocalDate.now())
    }

    /** Show Email Tags (the web keeps it per browser, `outis.email.showTags`, settingsPage.js:624-627). */
    var showTags by mutableStateOf(prefs.getBoolean("show_tags", true)); private set
    fun updateShowTags(on: Boolean) { showTags = on; prefs.edit().putBoolean("show_tags", on).apply() }

    /** Opens another feature (Library document, Settings page); set by the feature root. */
    var openFeature: (String, String?) -> Unit = { _, _ -> }

    /**
     * Keeps the away period on the calendar as one all-day task (settingsPage.js:173-227, todo M16): deleted when Auto
     * Reply is off, else updated or created. Found by its marker each time (the web caches the id per browser).
     */
    suspend fun syncAwayTask(c: AutoReply.Config, accountId: String) {
        if (accountId.isBlank()) return
        val found = api.todoItems(AutoReply.MARKER_QUERY + accountId).filter { o ->
            AutoReply.isAwayTask((o["content"] as? JsonPrimitive)?.contentOrNull.orEmpty(), accountId)
        }.mapNotNull { (it["id"] as? JsonPrimitive)?.contentOrNull }
        if (!c.enabled) { found.forEach { attempt { api.deleteTodo(it) } }; return }
        val body = kotlinx.serialization.json.buildJsonObject {
            AutoReply.calendarTask(c, accountId, java.time.LocalDate.now()).forEach { (k, v) ->
                when (v) { is Boolean -> put(k, JsonPrimitive(v)); else -> put(k, JsonPrimitive(v.toString())) }
            }
        }
        val id = found.firstOrNull()
        if (id != null) api.updateTodo(id, body) else api.createTodo(body)
    }

    /** Reminders filter > Clear (mail/index.js:2466-2497): deletes Outis reminder mails for good. */
    fun clearReminderMails() = viewModelScope.launch {
        try {
            val n = api.clearReminderMails(singleAccount)
            snack("Deleted $n reminder email" + if (n == 1) "" else "s")
            filter = "all"
            reload()
        } catch (e: Exception) { snack(errorText(e, "Failed to clear reminder emails")) }
    }

    /** "Wiki page" in Remind me: a page about the mail, nothing fires. */
    fun saveReplyPage(item: MailItem, text: String) = viewModelScope.launch {
        val link = serverBase.trimEnd('/') + "/#email=" + java.net.URLEncoder.encode(item.folder, "UTF-8") + ":" + item.row.uid
        try { api.saveReplyPage(item.row.subject, text, link); snack("Saved to the wiki Inbox") }
        catch (e: Exception) { snack(errorText(e, "Failed to save the page")) }
    }

    // ── new mail ────────────────────────────────────────────────────
    /** The newest uid the list was loaded with (single scope), for "Show new mail" (mail/inbox.js:495-512). */
    private var listMaxUid: Long? = null
    var newMailWaiting by mutableStateOf(false); private set

    /**
     * On resume: `GET /api/email/unread-state` (max_uid). New mail reloads the first page, or, when more pages are
     * loaded or a filter / search is on, shows "Show new mail" so the list never resets under the user.
     */
    fun checkNewMail() {
        if (isUnified || !loaded || loading) return
        val acct = singleAccount
        viewModelScope.launch {
            val st = attempt { api.unreadState(acct) }.getOrNull() ?: return@launch
            acct?.let { unread[it] = st.unreadCount }
            val max = st.maxUid.takeIf { it > 0 } ?: return@launch
            val known = listMaxUid
            if (known == null) { listMaxUid = max; return@launch }
            if (max > known && folder == "INBOX") {
                listMaxUid = max
                if (filter != "all" || query.isNotBlank() || options.active || items.size > EmailApi.PAGE) newMailWaiting = true
                else reload()
            }
        }
    }

    fun showNewMail() { newMailWaiting = false; filter = "all"; query = ""; options = SearchOptions(); reload() }

    /** Newsletter Unsubscribe: senders / uids the user ignored, per account (the web keeps them per browser, unsubscribe.js:255-300). */
    fun unsubIgnored(accountId: String?): Set<String> = prefs.getStringSet("unsub_ignored_" + accountId.orEmpty(), emptySet()).orEmpty()
    fun unsubIgnore(accountId: String?, c: UnsubscribeCandidate) {
        val keys = unsubIgnored(accountId) + c.allUids.map { "uid:$it" } + listOfNotNull(c.fromAddress.lowercase().ifBlank { null }?.let { "from:$it" })
        prefs.edit().putStringSet("unsub_ignored_" + accountId.orEmpty(), keys.toList().takeLast(2500).toSet()).apply()
    }
    fun unsubClearIgnored(accountId: String?) { prefs.edit().remove("unsub_ignored_" + accountId.orEmpty()).apply() }

    var summaryCollapsed: Boolean
        get() = prefs.getBoolean("summary_collapsed", false)
        set(v) { prefs.edit().putBoolean("summary_collapsed", v).apply() }
}
