package dev.outis.app.feature.vault

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.network.userText
import androidx.compose.ui.graphics.vector.ImageVector
import android.widget.Toast
import android.app.Activity
import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.Context
import android.content.ContextWrapper
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PersistableBundle
import android.view.WindowManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * Keys (src/trust/routes/keyvault.py; web static/js/trust/keyVault.js). `ctx.arg` = an entry **name**
 * (entries are keyed by name), which opens that entry's sheet. Views as the web: Entries, Trash, Audit log.
 */
val vaultFeature = FeatureEntry(
    key = "vault",
    label = "Keys",
    icon = OutisIcons.Vault,
    content = { ctx -> VaultScreen(ctx) },
)

internal const val REVEAL_TTL_MS = 30_000L

/** Clipboard clear after a copy: 30 s, the web's value (resources/manual/Vault.md, trust/keyVault.js copy). */
internal const val CLIP_CLEAR_MS = 30_000L
private const val CLIP_LABEL = "Outis Keys"

private enum class VaultView(val label: String) { ENTRIES("Entries"), PROPOSED("Proposed"), TRASH("Trash"), AUDIT("Audit log") }

private tailrec fun Context.activity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.activity()
    else -> null
}

/** A server time as the web's `_when` (date and time, local), else the raw text. */
internal fun vaultWhen(iso: String?): String {
    if (iso.isNullOrBlank()) return ""
    val t = dev.outis.app.core.ui.RelTime.parse(iso) ?: return iso
    return DateText.dateTime(t)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun VaultScreen(ctx: FeatureContext) {
    val context = LocalContext.current
    val api = remember { VaultApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var list by remember { mutableStateOf<VaultList?>(null) }
    var trash by remember { mutableStateOf<List<VaultTrashItem>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var reload by remember { mutableIntStateOf(0) }
    var view by remember { mutableStateOf(if (ctx.arg == "proposals") VaultView.PROPOSED else VaultView.ENTRIES) }
    var proposals by remember { mutableStateOf<List<VaultProposal>>(emptyList()) }
    var searching by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    var openName by remember { mutableStateOf(ctx.arg?.takeIf { it != "proposals" }) }
    var form by remember { mutableStateOf<VaultEntry?>(null) }
    var creating by remember { mutableStateOf(false) }
    var purging by remember { mutableStateOf<VaultTrashItem?>(null) }
    var emptying by remember { mutableStateOf(false) }

    val machine = remember { VaultRevealMachine() }
    var passwordFor by remember { mutableStateOf<String?>(null) }
    var scan by remember { mutableStateOf<VaultScan?>(null) }
    var reveal by remember { mutableStateOf<RevealState>(RevealState.Hidden) }
    machine.onChange = { reveal = it }

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(Unit) {
        val window = context.activity()?.window
        window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_STOP) machine.leave() }
        lifecycle.addObserver(obs)
        onDispose {
            lifecycle.removeObserver(obs)
            machine.leave()
            machine.onChange = null
            window?.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
    }

    val unlock = rememberLauncherForActivityResult(VaultUnlockContract()) { r ->
        val s = reveal as? RevealState.Authenticating ?: return@rememberLauncherForActivityResult
        if (!r.ok) {
            machine.authFailed(s.name, r.message ?: "Not confirmed")
            return@rememberLauncherForActivityResult
        }
        machine.authenticated(s.name)
        scope.launch {
            try {
                machine.fetched(s.name, api.reveal(s.name))
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e.needsVaultUnlock()) passwordFor = s.name
                else machine.fetchFailed(s.name, e.userText())
            }
        }
    }

    LaunchedEffect(reveal) {
        when (val s = reveal) {
            is RevealState.Authenticating -> unlock.launch(s.name)
            is RevealState.Shown -> {
                delay(REVEAL_TTL_MS)
                machine.expire(REVEAL_TTL_MS)
            }
            else -> Unit
        }
    }

    LaunchedEffect(scan?.running) {
        while (scan?.running == true) {
            delay(1500)
            dev.outis.app.core.ui.awaitResumed(lifecycle)
            scan = attempt { api.scan() }.getOrDefault(scan)
            if (scan?.running != true) reload++
        }
    }

    LaunchedEffect(reload) {
        loading = true
        kotlinx.coroutines.coroutineScope {
            val l = async { attempt { api.list() } }
            val t = async { attempt { api.trash() } }
            val p = async { attempt { api.proposals() } }
            val sc = async { attempt { api.scan() } }
            l.await()
                .onSuccess { list = it; error = null }
                .onFailure { e -> if (e is kotlinx.coroutines.CancellationException || e !is Exception) throw e; error = e.userText() }
            trash = t.await().getOrDefault(trash)
            proposals = p.await().getOrDefault(proposals)
            scan = sc.await().getOrDefault(scan)
        }
        loading = false
    }

    fun act(block: suspend () -> Unit) {
        scope.runAction(snack, always = { reload++ }) { block() }
    }

    fun deleteEntry(e: VaultEntry) {
        scope.launch {
            try {
                machine.hide()
                val del = api.delete(e.name)
                openName = null
                reload++
                val res = snack.showSnackbar("Moved ${e.name} to Trash", actionLabel = "Undo", duration = SnackbarDuration.Long)
                if (res == SnackbarResult.ActionPerformed && del.trashId != null) {
                    api.restore(del.trashId)
                    reload++
                }
            } catch (ex: kotlinx.coroutines.CancellationException) {
                throw ex
            } catch (ex: Exception) {
                snack.showSnackbar(ex.userText())
            }
        }
    }

    fun matches(vararg text: String?) = query.isBlank() || text.any { it?.contains(query.trim(), ignoreCase = true) == true }

    Scaffold(
        topBar = {
            OutisTopBar("Keys", onBack = ctx.onBack, icon = OutisIcons.Vault) {
                if (view != VaultView.AUDIT) OutisIconButton(VaultIcons.Search, "Search", onClick = { searching = !searching; if (!searching) query = "" }, selected = searching)
                OutisIconButton(OutisIcons.Plus, "Add entry", onClick = { creating = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            UnderlineTabs(
                VaultView.entries.map {
                    TabItem(it.label, count = when {
                        it == VaultView.TRASH && trash.isNotEmpty() -> trash.size
                        it == VaultView.PROPOSED && proposals.isNotEmpty() -> proposals.size
                        else -> null
                    })
                },
                selected = view.ordinal,
                onSelect = { view = VaultView.entries[it] },
            )
            if (searching && view != VaultView.AUDIT) {
                SearchField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search Keys")
            }
            when (view) {
                VaultView.AUDIT -> AuditView(api)
                else -> PullToRefreshBox(isRefreshing = loading && list != null, onRefresh = { reload++ }, modifier = Modifier.fillMaxSize()) {
                    val l = list
                    when {
                        l == null && error != null -> ErrorState(error!!, onRetry = { reload++ })
                        l == null -> LoadingState()
                        view == VaultView.ENTRIES -> {
                            val rows = l.entries.filter { matches(it.name, it.description, it.username, VaultKinds.label(it.kind), it.tools.joinToString(" "), it.hosts.joinToString(" ")) }
                            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                                if (l.signInOff) item {
                                    Banner("Sign-in is off on this server: values are not shown and entries only narrow, since a local program could act as you.", Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), tone = BannerTone.Warn)
                                }
                                if (error != null) item { ErrorState(error!!, onRetry = { reload++ }) }
                                if (rows.isEmpty()) item {
                                    EmptyState(if (query.isNotBlank()) "No entry matches." else "No Keys entries yet. Add a login, key or SSH key with +.")
                                } else {
                                    item { SectionHeader("Entries", count = rows.size) }
                                    cardItems(rows, key = { it.name }) { e ->
                                        ListRow(
                                            title = e.name,
                                            subtitle = entryMeta(e),
                                            icon = OutisIcons.Vault,
                                            divider = true,
                                            chevron = true,
                                            onClick = { openName = e.name },
                                        )
                                    }
                                }
                            }
                        }
                        view == VaultView.PROPOSED -> {
                            val rows = proposals.filter { matches(it.name, it.description, it.username, it.sourceLabel, it.note) }
                            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                                item {
                                    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
                                        verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                        Text((scan ?: VaultScan()).line(), style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.muted)
                                        GhostButton("Find passwords in the wiki and memory", enabled = scan?.running != true, small = true,
                                            onClick = { act { scan = api.startScan() } })
                                    }
                                }
                                if (rows.isEmpty()) item {
                                    EmptyState(if (query.isNotBlank()) "No proposal matches." else "Nothing proposed. The agent proposes entries you give it in chat; the password check and Find passwords put what they find here.")
                                } else {
                                    item {
                                        SectionHeader("Proposed", count = rows.size, action = {
                                            LinkButton("Move all", onClick = {
                                                act {
                                                    val r = api.approveAll()
                                                    snack.showSnackbar("Stored ${r.stored.size} in Keys" +
                                                        (if (r.failed.isNotEmpty()) "; ${r.failed.size} left" else ""))
                                                }
                                            })
                                        })
                                    }
                                    cardItems(rows, key = { it.id }) { p ->
                                        ListRow(
                                            title = p.name,
                                            subtitle = listOfNotNull(
                                                VaultKinds.label(p.kind) + (p.note?.takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""),
                                                if (p.sourceType == "chat") "from the agent in a chat" else p.sourceLabel.ifBlank { null },
                                                p.username?.takeIf { it.isNotBlank() },
                                            ).joinToString(" · "),
                                            subtitleLines = 3,
                                            divider = true,
                                            trailing = {
                                                LinkButton(if (p.moves) "Move to Keys" else "Approve", onClick = {
                                                    act {
                                                        val e = api.approveProposal(p.id)
                                                        snack.showSnackbar("Stored ${e?.name ?: p.name} in Keys")
                                                    }
                                                })
                                                LinkButton(if (p.moves) "Ignore" else "Deny", onClick = { act { api.denyProposal(p.id) } })
                                            },
                                        )
                                    }
                                }
                            }
                        }
                        else -> {
                            val rows = trash.filter { matches(it.name, it.description) }
                            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                                if (rows.isEmpty()) item {
                                    EmptyState(if (query.isNotBlank()) "Nothing in the Keys trash matches." else "The Keys trash is empty. Deleted keys stay here 30 days (the main Trash doesn't list them).")
                                } else {
                                    item {
                                        SectionHeader("Trash", count = rows.size, action = { LinkButton("Empty trash", onClick = { emptying = true }, danger = true) })
                                    }
                                    cardItems(rows, key = { it.id }) { t ->
                                        ListRow(
                                            title = t.name,
                                            subtitle = listOfNotNull("Deleted ${vaultWhen(t.deletedAt)}", t.description?.takeIf { it.isNotBlank() }).joinToString(" · "),
                                            divider = true,
                                            trailing = {
                                                LinkButton("Restore", onClick = {
                                                    act {
                                                        api.restore(t.id)
                                                        snack.showSnackbar("Restored ${t.name}")
                                                    }
                                                })
                                                LinkButton("Delete forever", onClick = { purging = t }, danger = true)
                                            },
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    val entries = list?.entries.orEmpty()
    val open = entries.firstOrNull { it.name == openName }
    if (open != null) {
        OutisSheet(onDismiss = { openName = null; machine.hide() }, title = open.name, icon = OutisIcons.Vault) {
            EntrySheet(
                api = api,
                entry = open,
                reveal = reveal,
                onReveal = { machine.request(open.name) },
                onHide = { machine.hide() },
                onCopy = { value -> copySensitive(context, value) },
                onEdit = { machine.hide(); form = open; openName = null },
                onDelete = { deleteEntry(open) },
            )
        }
    }

    passwordFor?.let { name ->
        VaultPasswordDialog(
            api,
            onUnlocked = {
                passwordFor = null
                scope.launch {
                    try {
                        machine.fetched(name, api.reveal(name))
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        machine.fetchFailed(name, e.userText())
                    }
                }
            },
            onCancel = { passwordFor = null; machine.fetchFailed(name, "Not unlocked") },
        )
    }

    val confirming = reveal as? RevealState.Confirming
    if (confirming != null) {
        OutisDialog(
            onDismiss = { machine.cancel() },
            title = "Reveal ${confirming.name}?",
            text = { Text("The value is shown for 30 seconds and never stored on this phone. Each reveal is logged in the Keys audit log.") },
            confirmButton = { PrimaryButton("Reveal", onClick = { machine.confirm() }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { machine.cancel() }, small = true) },
        )
    }

    purging?.let { t ->
        OutisDialog(
            onDismiss = { purging = null },
            title = "Delete forever",
            text = { Text("Delete ${t.name} forever? The value cannot be brought back.") },
            confirmButton = { DangerButton("Delete forever", onClick = { purging = null; act { api.purge(t.id) } }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { purging = null }, small = true) },
        )
    }
    if (emptying) {
        val n = trash.size
        OutisDialog(
            onDismiss = { emptying = false },
            title = "Empty trash",
            text = { Text("Delete $n ${if (n == 1) "entry" else "entries"} in the Keys trash forever? The values cannot be brought back.") },
            confirmButton = { DangerButton("Empty trash", onClick = { emptying = false; act { api.purge(null) } }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { emptying = false }, small = true) },
        )
    }

    if (creating || form != null) {
        val editing = form
        val scopes = list?.scopes?.takeIf { it.isNotEmpty() } ?: listOf("shell", "http", "ssh", "mcp")
        OutisSheet(
            onDismiss = { creating = false; form = null },
            title = if (editing == null) "New Keys entry" else "Edit ${editing.name}",
        ) {
            EntryForm(
                initial = editing,
                scopes = scopes,
                onCancel = { creating = false; form = null },
                onSave = { f ->
                    scope.launch {
                        try {
                            if (editing == null) {
                                api.create(f)
                            } else {
                                api.update(f)
                                if (f.value.isNotEmpty()) api.rotate(f.name, f.value)
                            }
                            creating = false
                            form = null
                            reload++
                        } catch (ex: kotlinx.coroutines.CancellationException) {
                            throw ex
                        } catch (ex: Exception) {
                            snack.toast(scope, ex.userText())
                        }
                    }
                },
            )
        }
    }
}

/** The list row's second line (web trust/keyVault.js:359-372). */
internal fun entryMeta(e: VaultEntry): String {
    val flags = listOfNotNull(
        "use without asking".takeIf { e.useWithoutAsking },
        "agent may read".takeIf { e.agentMayRead },
    ).joinToString(", ")
    val who = e.username?.takeIf { e.kind == "login" && it.isNotBlank() }?.let { u -> e.hosts.firstOrNull()?.let { "$u @ $it" } ?: u }
    return listOfNotNull(
        VaultKinds.label(e.kind),
        who,
        e.description?.takeIf { it.isNotBlank() },
        e.tools.joinToString(", ").ifEmpty { "no tools" },
        "hosts: " + e.hosts.joinToString(", ").ifEmpty { "any" },
        flags.ifEmpty { null },
        e.lastUsedAt?.let { "used ${vaultWhen(it)}" } ?: "never used",
    ).joinToString(" · ")
}

/** Audit log: the last 200 lines (web trust/keyVault.js:382-408). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AuditView(api: VaultApi) {
    val load = dev.outis.app.core.ui.components.rememberLoad { api.audit(200) }
    PullToRefreshBox(isRefreshing = load.loading && load.data != null, onRefresh = { load.reload() }, modifier = Modifier.fillMaxSize()) {
        val l = load.data
        val error = load.error
        when {
            l == null && error != null -> ErrorState(error, onRetry = { load.reload() })
            l == null -> LoadingState()
            l.isEmpty() -> EmptyState("Nothing yet. Every use, reveal and change is listed here.")
            else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                item { SectionHeader("Audit log", count = l.size) }
                cardItems(l.withIndex().toList(), key = { it.index }) { (_, a) ->
                    ListRow(
                        title = VaultAuditText.title(a),
                        subtitle = (listOf(vaultWhen(a.at)) + VaultAuditText.parts(a)).filter { it.isNotBlank() }.joinToString(" · ") +
                            (a.command?.takeIf { it.isNotBlank() }?.let { "\n$it" } ?: ""),
                        subtitleLines = 4,
                        divider = true,
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EntrySheet(
    api: VaultApi,
    entry: VaultEntry,
    reveal: RevealState,
    onReveal: () -> Unit,
    onHide: () -> Unit,
    onCopy: (String) -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
) {
    var activity by remember(entry.name) { mutableStateOf<List<String>?>(null) }
    LaunchedEffect(entry.name) {
        activity = attempt { api.audit(8, entry.name).map { VaultAuditText.entryLine(it, vaultWhen(it.at)) } }
            .getOrElse { listOf("Not available.") }
    }
    val context = LocalContext.current
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        entry.description?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        entry.username?.takeIf { entry.kind == "login" && it.isNotBlank() }?.let { user ->
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("Username: $user", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                GhostButton("Copy", onClick = {
                    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("Username", user))
                }, small = true)
            }
        }

        val shown = (reveal as? RevealState.Shown)?.takeIf { it.name == entry.name }
        val value = shown?.value
        when {
            value != null -> {
                Text(
                    value,
                    Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                    fontFamily = FontFamily.Monospace,
                    style = MaterialTheme.typography.bodyMedium,
                )
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    PrimaryButton("Copy", onClick = { onCopy(value) }, small = true)
                    GhostButton("Hide", onClick = onHide, small = true)
                }
            }
            reveal is RevealState.Fetching && reveal.name == entry.name -> LoadingState(label = "Revealing...")
            reveal is RevealState.Authenticating && reveal.name == entry.name -> LoadingState(label = "Waiting for confirmation...")
            else -> {
                if (reveal is RevealState.Failed && reveal.name == entry.name) {
                    Text(reveal.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                }
                PrimaryButton("Reveal ${VaultKinds.valueLabel(entry.kind).lowercase()}", onClick = onReveal, icon = OutisIcons.Eye)
            }
        }
    }
    CardGroup("Details", Modifier.padding(top = Space.sm)) {
        ListRow("Kind", meta = VaultKinds.label(entry.kind), divider = true)
        entry.url?.takeIf { it.isNotBlank() }?.let { ListRow("Sign-in URL", subtitle = it, divider = true) }
        ListRow("Tools", subtitle = entry.tools.joinToString(", ").ifEmpty { "none" }, divider = true)
        ListRow("Hosts", subtitle = entry.hosts.joinToString(", ").ifEmpty { "any" }, divider = true)
        ListRow("Use without asking", meta = if (entry.useWithoutAsking) "yes" else "no", divider = true)
        ListRow("Agent may read", meta = if (entry.agentMayRead) "yes" else "no", divider = entry.createdAt != null)
        entry.createdAt?.let { ListRow("Created", meta = vaultWhen(it), divider = true) }
        entry.rotatedAt?.let { ListRow("Rotated", meta = vaultWhen(it), divider = true) }
        ListRow("Last used", meta = entry.lastUsedAt?.let { vaultWhen(it) } ?: "never")
    }
    CardGroup("Recent activity", Modifier.padding(top = Space.sm)) {
        val a = activity
        if (a == null) {
            Text("Loading…", Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        } else {
            (a.ifEmpty { listOf("Nothing yet.") }).forEach { line ->
                Text(line, Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.xs), style = MaterialTheme.typography.bodySmall)
            }
        }
    }
    Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        GhostButton("Edit", onClick = onEdit)
        DangerButton("Move to Trash", onClick = onDelete)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EntryForm(initial: VaultEntry?, scopes: List<String>, onCancel: () -> Unit, onSave: (VaultForm) -> Unit) {
    var name by remember { mutableStateOf(initial?.name.orEmpty()) }
    var kind by remember { mutableStateOf(initial?.kind ?: "login") }
    var username by remember { mutableStateOf(initial?.username.orEmpty()) }
    var url by remember { mutableStateOf(initial?.url.orEmpty()) }
    var passphrase by remember { mutableStateOf("") }
    var value by remember { mutableStateOf("") }
    var description by remember { mutableStateOf(initial?.description.orEmpty()) }
    var tools by remember { mutableStateOf(initial?.tools?.toSet() ?: VaultKinds.tools("login").toSet()) }
    var hosts by remember { mutableStateOf(initial?.hosts?.joinToString(", ").orEmpty()) }
    var useWithoutAsking by remember { mutableStateOf(initial?.useWithoutAsking ?: false) }
    var agentMayRead by remember { mutableStateOf(initial?.agentMayRead ?: false) }
    val creating = initial == null
    // Never keep a typed value around after the sheet closes.
    DisposableEffect(Unit) { onDispose { value = ""; passphrase = "" } }

    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        if (creating) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                VaultKinds.ALL.forEach { k ->
                    Pill(VaultKinds.label(k), selected = k == kind, onClick = { kind = k; tools = VaultKinds.tools(k).toSet() })
                }
            }
            OutisTextField(name, { name = it }, Modifier.fillMaxWidth(), label = "Name")
        }
        if (kind == "login") {
            OutisTextField(username, { username = it }, Modifier.fillMaxWidth(), label = "Username",
                keyboardOptions = KeyboardOptions(autoCorrectEnabled = false))
        }
        val valueLabel = VaultKinds.valueLabel(kind)
        OutisTextField(
            value, { value = it }, Modifier.fillMaxWidth(),
            label = if (creating) valueLabel else "New ${valueLabel.lowercase()} (leave empty to keep)",
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
        )
        if (kind == "ssh" && creating) {
            OutisTextField(
                passphrase, { passphrase = it }, Modifier.fillMaxWidth(), label = "Passphrase (only if the key has one)",
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
            )
        }
        if (kind == "login") {
            OutisTextField(url, { url = it }, Modifier.fillMaxWidth(), label = "Sign-in URL (optional)",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, autoCorrectEnabled = false))
        }
        OutisTextField(description, { description = it }, Modifier.fillMaxWidth(), label = "Description")
        Text("Tools", style = MaterialTheme.typography.labelLarge)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            scopes.forEach { s ->
                Pill(s, selected = s in tools, onClick = { tools = if (s in tools) tools - s else tools + s })
            }
        }
        // The server refuses an entry with no tool scope (src/trust/keyvault/store.py _check_tools).
        if (tools.isEmpty()) {
            Text("Pick at least one tool.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        OutisTextField(hosts, { hosts = it }, Modifier.fillMaxWidth(), label = "Hosts (comma separated)")
    }
    CardGroup(null, Modifier.padding(top = Space.md)) {
        SwitchRow("Use without asking", useWithoutAsking, { useWithoutAsking = it }, divider = true)
        SwitchRow("Agent may read", agentMayRead, { agentMayRead = it })
    }
    Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm, androidx.compose.ui.Alignment.End)) {
        GhostButton("Cancel", onClick = onCancel)
        PrimaryButton(
            "Save",
            enabled = name.isNotBlank() && (!creating || value.isNotEmpty()) && tools.isNotEmpty() &&
                (kind != "login" || username.isNotBlank()),
            onClick = {
                onSave(VaultForm(name.trim(), value, description.trim(), tools.toList(), splitList(hosts), useWithoutAsking,
                    agentMayRead, kind = kind, username = username.trim(), url = url.trim(), passphrase = passphrase))
            },
        )
    }
}

private object VaultIcons {
    val Search: ImageVector get() = OutisIcons.Search
}

/** Copies with the sensitive flag (hidden from the clipboard preview) and clears it after [CLIP_CLEAR_MS]. */
internal fun copySensitive(context: Context, value: String) {
    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    val clip = ClipData.newPlainText(CLIP_LABEL, value)
    clip.description.extras = PersistableBundle().apply {
        val key = if (Build.VERSION.SDK_INT >= 33) ClipDescription.EXTRA_IS_SENSITIVE else "android.content.extra.IS_SENSITIVE"
        putBoolean(key, true)
    }
    cm.setPrimaryClip(clip)
    if (Build.VERSION.SDK_INT < 33) Toast.makeText(context, "Copied; clears in ${CLIP_CLEAR_MS / 1000} seconds", Toast.LENGTH_SHORT).show()
    Handler(Looper.getMainLooper()).postDelayed({
        val cur = attempt { cm.primaryClipDescription }.getOrNull()
        if (cur?.label == CLIP_LABEL) attempt { cm.clearPrimaryClip() }
    }, CLIP_CLEAR_MS)
}
