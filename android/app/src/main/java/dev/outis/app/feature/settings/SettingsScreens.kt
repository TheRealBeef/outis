package dev.outis.app.feature.settings

import kotlinx.coroutines.launch
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.repeatOnLifecycle
import dev.outis.app.AppContainer
import dev.outis.app.BuildConfig
import dev.outis.app.core.data.Account
import dev.outis.app.core.network.Compatibility
import dev.outis.app.core.ui.OutisIcons
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.height
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.theme.themeFeature
import dev.outis.app.core.ui.WebStopgapScreen
import dev.outis.app.core.ui.components.LinkButton

object SettingsIcons {
    val Search: ImageVector get() = OutisIcons.Search
    val Phone: ImageVector get() = OutisIcons.Smartphone
    val User: ImageVector get() = OutisIcons.User
    val ArrowUp: ImageVector get() = OutisIcons.ArrowUp
    val Sliders: ImageVector get() = OutisIcons.SlidersHorizontal
    val Server: ImageVector get() = OutisIcons.Server
    val Layers: ImageVector get() = OutisIcons.Layers
    val Plug: ImageVector get() = OutisIcons.Plug
    val Users: ImageVector get() = OutisIcons.Users
    val Database: ImageVector get() = OutisIcons.Database
    val Terminal: ImageVector get() = OutisIcons.Terminal
}

/** Where Settings is: the list, a page, or a local section. Saved as a string stack. */
private const val ROOT = "root"
private const val APP = "app"
private const val ACCOUNT = "account"
private const val THEME = "theme"
private const val PREFS = "prefs"
private const val WEB = "web"
private const val PAGE = "page:"
private const val ADMIN = "admin:"
private const val TICKTICK = "ticktick"
/** Settings > Models; `model_settings` (the web's deep link) is the same page,
 * `model_settings:<endpoint>::<model>` opens one model, `model_settings:<host>` that host's Server page. */
internal const val MODEL_SETTINGS = "model_settings"
/** Settings > Models > Shown in pickers: the per-endpoint on / off list. */
private const val SHOWN_LIST = "models_shown"
/** `host_settings:<host id>` = Settings > Hosts with that host's settings open. */
internal const val HOST_SETTINGS = "host_settings"

/** The admin pages drawn natively (route suffix, label, detail). Shown only to admins, as the web does. */
private val ADMIN_PAGES = listOf(
    Triple("setup", "Set up", "Host, roles, integrations: the first-run chain"),
    Triple("hosts", "Hosts", "Model servers, load / unload, host settings, cloud APIs"),
    Triple("models", "Models", "Shown in pickers; a Server page per host, a page per model"),
    Triple("roles", "Roles", "Which model does what, fallbacks, re-index"),
    Triple("tools", "Tools", "Turn agent tools on / off, by safety label"),
    Triple("prompt", "System prompt", "Sections, preview, export / import"),
    Triple("decisions", "Decision log", "Approval decisions, labels, export"),
    Triple("personas", "Personas", "Edit, add, hide personas"),
    Triple("integrations", "Integrations", "API services, MCP servers, calendars, TickTick, Keys"),
    Triple("users", "Users", "Accounts, privileges, open signup"),
    Triple("tokens", "API tokens & webhooks", "Tokens with permissions, event webhooks"),
    Triple("data", "Data", "Export, import, backups, reset"),
    Triple("logs", "Terminal logs", "The server's log, live"),
)

/**
 * Settings (§5.9): App and Account (local), Theme, then every server settings page rendered from
 * `GET /api/auth/settings/specs`, as a list → page drill-down like Obsidian, with search across
 * all settings. [startAt] opens a page directly ("app", "account", or a section id).
 */
@Composable
fun SettingsHome(
    container: AppContainer,
    account: Account,
    onBack: (() -> Unit)?,
    startAt: String? = null,
    openFeature: (String, String?) -> Unit = { _, _ -> },
) {
    val vm: SettingsViewModel = viewModel(key = "settings:" + account.username) {
        SettingsViewModel(SettingsApi(container.api), account.isAdmin)
    }
    val first = when (startAt) {
        null, "" -> ROOT
        APP, ACCOUNT, THEME, PREFS, TICKTICK -> startAt
        in ADMIN_PAGES.map { it.first }, MODEL_SETTINGS -> if (account.isAdmin) ADMIN + startAt else ROOT
        else -> if (startAt.startsWith("$MODEL_SETTINGS:") || startAt.startsWith("$HOST_SETTINGS:")) { if (account.isAdmin) ADMIN + startAt else ROOT } else PAGE + startAt
    }
    var stack by rememberSaveable { mutableStateOf(if (first == ROOT) listOf(ROOT) else listOf(ROOT, first)) }
    fun push(r: String) { stack = stack + r }
    fun pop() { if (stack.size > 1) stack = stack.dropLast(1) else onBack?.invoke() }
    BackHandler(enabled = stack.size > 1) { pop() }

    val snack = remember { SnackbarHostState() }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(vm) { lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.RESUMED) { vm.watchChanges() } }
    val liveScope = androidx.compose.runtime.rememberCoroutineScope()
    dev.outis.app.core.platform.events.OnLive(dev.outis.app.core.platform.events.LiveRefresh.SETTINGS) { liveScope.launch { vm.checkChanges() } }
    LaunchedEffect(vm.message) { vm.message?.let { snack.showSnackbar(it); vm.message = null } }
    val back: () -> Unit = { pop() }
    var lookoutSheet by remember { mutableStateOf(false) }
    val openNative = nativeOpener(vm, ::push) { lookoutSheet = true }
    val top = stack.last()
    when {
        top == ROOT -> SettingsRoot(vm, account, snack, onBack, ::push, openNative)
        top == APP -> AppSettingsScreen(container, account, back)
        top == ACCOUNT -> AccountScreen(container, account, back)
        top == PREFS -> PrefsScreen(vm, snack, back)
        top == WEB -> WebStopgapScreen(container, WEB_SETTINGS_PATH, "Settings (web)", onBack = back)
        top == THEME -> themeFeature.content(FeatureContext(container, account, { }, { _, _ -> }, back, null))
        top == TICKTICK -> TickTickScreen(container, back)
        top.startsWith(ADMIN) -> AdminPage(container, account, vm, top.removePrefix(ADMIN), openFeature, ::push, back)
        top.startsWith(PAGE) -> SettingsPageScreen(container, vm, top.removePrefix(PAGE), snack, back, openFeature, ::push, openNative)
    }
    if (lookoutSheet) {
        dev.outis.app.feature.chat.drawer.LookoutSettingsSheet(container.api, snack, onOpenSettings = null) { lookoutSheet = false; vm.load() }
    }
}

@Composable
private fun AdminPage(container: AppContainer, account: Account, vm: SettingsViewModel, id: String, openFeature: (String, String?) -> Unit, push: (String) -> Unit, onBack: () -> Unit) {
    val openAdmin: (String) -> Unit = { push(ADMIN + it) }
    val tab: (String) -> TabRows = { t -> TabRows(vm, vm.tabKeys(t), nativeOpener(vm, push) { }) }
    when (id) {
        "setup" -> SetupScreen(container, openAdmin, onBack)
        "tools" -> AgentToolsScreen(container, onBack)
        "prompt" -> SystemPromptScreen(container, vm, onBack, tab("personas"))
        "decisions" -> DecisionLogScreen(container, vm, onBack)
        "personas" -> PersonasScreen(container, onBack)
        "integrations" -> IntegrationsScreen(container, openFeature, onBack, tab("integrations"))
        "hosts" -> HostsScreen(container, onBack, onModelSettings = { openAdmin("$MODEL_SETTINGS:${it.route}") }, tabRows = tab("hosts"))
        "models", MODEL_SETTINGS -> ModelSettingsScreen(container, null, onBack, onRoles = { openAdmin("roles") }, onShownList = { openAdmin(SHOWN_LIST) }, onHostSettings = { openAdmin("$HOST_SETTINGS:$it") })
        SHOWN_LIST -> ModelsScreen(container, onBack, onModel = { openAdmin("$MODEL_SETTINGS:${it.route}") })
        "roles" -> RolesScreen(container, onBack, tab("roles"))
        "users" -> UsersScreen(container, account.username, onBack)
        "tokens" -> TokensScreen(container, onBack)
        "data" -> DataScreen(container, onBack)
        "logs" -> LogsScreen(container, onBack)
        else -> when {
            id.startsWith("$MODEL_SETTINGS:") -> ModelSettingsScreen(container, id.substringAfter(':'), onBack, onRoles = { openAdmin("roles") }, onShownList = { openAdmin(SHOWN_LIST) }, onHostSettings = { openAdmin("$HOST_SETTINGS:$it") })
            id.startsWith("$HOST_SETTINGS:") -> HostsScreen(container, onBack, openHost = id.substringAfter(':'), onModelSettings = { openAdmin("$MODEL_SETTINGS:${it.route}") }, tabRows = tab("hosts"))
            else -> onBack()
        }
    }
}

/**
 * Where a generic row's link goes: the admin page that edits the key, the Lookout options sheet
 * ([onLookoutSheet]), else the web settings.
 */
internal fun nativeOpener(vm: SettingsViewModel, push: (String) -> Unit, onLookoutSheet: () -> Unit): (SettingSpec) -> Unit = { sp ->
    val n = SettingsNav.nativePage(sp)?.takeIf { vm.isAdmin }
    when {
        n == null -> push(WEB)
        n.first == SettingsNav.LOOKOUT_SHEET -> onLookoutSheet()
        else -> push(ADMIN + n.first)
    }
}

/** The web app with its Settings window open (static/js/ui/boot/lazyModules.js `openFromHash`), for the widgets drawn only there. */
internal const val WEB_SETTINGS_PATH = "/#open=settings"

/** Local entries the search also finds. */
private data class LocalEntry(val route: String, val label: String, val words: String)

private val LOCAL_ENTRIES = listOf(
    LocalEntry(APP, "Server URLs", "server address url alternate tailnet failover app"),
    LocalEntry(APP, "Device name", "device name phone app"),
    LocalEntry(APP, "Biometric lock", "biometric fingerprint lock unlock app"),
    LocalEntry(APP, "Bottom bar", "bottom bar navigation slots tabs app"),
    LocalEntry(APP, "Clear cache", "cache clear storage app"),
    LocalEntry(APP, "Export logs", "log logs logcat export share debug app"),
    LocalEntry(APP, "Phone notifications", "notifications notify phone push this phone app"),
    LocalEntry(APP, "Stay connected", "connection connected stay background push notifications phone app"),
    LocalEntry(APP, "Battery", "battery optimisation optimization exemption doze background phone app"),
    LocalEntry(ACCOUNT, "Two-factor authentication", "2fa totp two factor authenticator account"),
    LocalEntry(ACCOUNT, "Devices", "devices revoke sign out sessions account"),
    LocalEntry(ACCOUNT, "Sign out", "sign out logout account"),
    LocalEntry(ACCOUNT, "Change password", "password change account"),
    LocalEntry(PREFS, "Include memories in chat context", "memory memories enabled context preferences"),
    LocalEntry(PREFS, "Auto-extract memories", "memory auto extract preferences"),
    LocalEntry(PREFS, "Skills in chats", "skills enabled index how-tos inject list preferences"),
    LocalEntry(PREFS, "Auto-extract skills", "skills auto extract preferences"),
    LocalEntry(PREFS, "Auto-approve skills", "skills auto approve preferences"),
    LocalEntry(PREFS, "Trust count", "trust badge count stripe preferences"),
    LocalEntry(PREFS, "Automation results in Needs you", "automations results needs you preferences"),
    LocalEntry(PREFS, "Week starts on", "calendar week start monday sunday preferences"),
    LocalEntry(THEME, "Theme", "theme colours colors dark light material you dynamic appearance presets import export"),
    LocalEntry(ADMIN + "setup", "Set up", "set up setup first run chain wizard host roles"),
    LocalEntry(TICKTICK, "TickTick", "ticktick tasks sync token connect disconnect"),
    LocalEntry(ADMIN + "tools", "Tools", "agent tools enable disable safety labels"),
    LocalEntry(ADMIN + "prompt", "System prompt", "system prompt sections preview export import override"),
    LocalEntry(ADMIN + "decisions", "Decision log", "approval decisions log label reviewer export eval"),
    LocalEntry(ADMIN + "personas", "Personas", "personas persona editor instructions"),
    LocalEntry(ADMIN + "integrations", "Integrations", "integrations mcp servers api service caldav calendar vault oauth"),
    LocalEntry(ADMIN + "hosts", "Hosts", "hosts model server load unload switch scan add host cloud api provider probe"),
    LocalEntry(ADMIN + "models", "Models", "models model settings server alias name tool schema thinking default hide show pinned shown in pickers ninfer profile context lanes concurrency vision image tokens output max output cap 16k 48k no cap unlimited reply length parallel slots kv cache prefill draft mtp vram memory fit relaunch keep earlier thinking"),
    LocalEntry(ADMIN + "roles", "Roles", "roles main utility vision image embeddings teacher fallbacks reindex re-index"),
    LocalEntry(ADMIN + "users", "Users", "users accounts privileges open signup registration admin password"),
    LocalEntry(ADMIN + "tokens", "API tokens & webhooks", "api tokens scopes permissions revoke webhooks events"),
    LocalEntry(ADMIN + "data", "Data", "data export import backup restore reset scheduled backups passphrase"),
    LocalEntry(ADMIN + "logs", "Terminal logs", "logs terminal diagnostics errors warning system"),
)

@Composable
private fun SettingsRoot(vm: SettingsViewModel, account: Account, snack: SnackbarHostState, onBack: (() -> Unit)?, push: (String) -> Unit, openNative: (SettingSpec) -> Unit) {
    val context = LocalContext.current
    var query by rememberSaveable { mutableStateOf("") }
    Scaffold(
        topBar = { OutisTopBar("Settings", onBack = onBack, icon = OutisIcons.Settings) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            SearchField(
                value = query,
                onValueChange = { query = it },
                placeholder = "Search settings",
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md),
            )
            OutisDivider()
            if (query.isNotBlank()) {
                val words = query.lowercase().split(Regex("\\s+")).filter(String::isNotEmpty)
                val local = LOCAL_ENTRIES.filter { e -> (account.isAdmin || !e.route.startsWith(ADMIN)) && words.all { it in (e.label + " " + e.words).lowercase() } }
                val hits = SettingsSearch.filter(query, vm.pages, vm.specs)
                val hitChoices = rememberDynamicChoices(vm.http, hits.map { it.spec.key })
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                    if (local.isNotEmpty()) {
                        item(key = "h:local") { SectionHeader("App and account") }
                        cardItems(local, key = { "l:" + it.label }) { e ->
                            NavRow(null, e.label, when { e.route == APP -> "This device > App"; e.route == ACCOUNT -> "Your account > Account"; e.route == PREFS -> "Your account > Your preferences"; e.route == TICKTICK -> "Your account > TickTick"; e.route.startsWith(ADMIN) -> "Server"; else -> "Appearance" }) { push(e.route) }
                        }
                    }
                    if (hits.isNotEmpty()) {
                        item(key = "h:server") { SectionHeader("Server", count = hits.size) }
                        cardItems(hits, key = { "s:" + it.spec.key }) { h ->
                            VmSettingRow(vm, DynamicChoices.apply(h.spec, hitChoices[h.spec.key], vm.values[h.spec.key]), openNative,
                                context = h.page.label + (h.spec.cardTitle?.let { " > $it" } ?: ""))
                        }
                    }
                    if (local.isEmpty() && hits.isEmpty()) {
                        item { if (vm.loading) LoadingState(label = "Loading settings") else EmptyState("No setting matches \"$query\".") }
                    }
                }
            } else {
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                    item(key = "g:device") {
                        CardGroup("This device") {
                            NavRow(SettingsIcons.Phone, "App", "Server URLs, lock, notifications and connection, bottom bar, cache, logs") { push(APP) }
                        }
                    }
                    item(key = "g:account") {
                        CardGroup("Your account") {
                            NavRow(SettingsIcons.User, "Account", (account.username ?: "?") + (if (account.isAdmin) " (admin)" else "") + " · password, two-factor, devices", divider = true) { push(ACCOUNT) }
                            NavRow(SettingsIcons.Sliders, "Your preferences", "Memory, skills, trust, Needs you, calendar", divider = true) { push(PREFS) }
                            NavRow(OutisIcons.Tasks, "TickTick", "Optional task sync: connect, sync every, sync now") { push(TICKTICK) }
                        }
                    }
                    item(key = "g:appearance") {
                        CardGroup("Appearance") {
                            NavRow(dev.outis.app.feature.theme.ThemeIcons.Palette, "Theme", "Pick a theme; the app follows it") { push(THEME) }
                        }
                    }
                    serverPages(vm, push)
                    item {
                        Muted("Outis ${BuildConfig.VERSION_NAME} · API level ${Compatibility.APP_API_LEVEL}")
                    }
                }
            }
        }
    }
}

/** Every row of the Server card has an icon, so the titles line up (a lone icon pushed one title right). */
private fun adminIcon(id: String) = when (id) {
    "setup" -> OutisIcons.Check
    "hosts" -> SettingsIcons.Server
    "models" -> OutisIcons.Agent
    "roles" -> SettingsIcons.Layers
    "tools" -> OutisIcons.Tool
    "prompt" -> OutisIcons.FileText
    "decisions" -> OutisIcons.Waiting
    "personas" -> SettingsIcons.User
    "integrations" -> SettingsIcons.Plug
    "users" -> SettingsIcons.Users
    "tokens" -> OutisIcons.Lock
    "data" -> SettingsIcons.Database
    "logs" -> SettingsIcons.Terminal
    else -> null
}

private fun LazyListScope.serverPages(vm: SettingsViewModel, push: (String) -> Unit) {
    when {
        vm.loading && vm.pages.isEmpty() -> item { LoadingState(label = "Loading settings") }
        vm.error != null && vm.pages.isEmpty() -> item { ErrorState(vm.error!!, vm::load) }
        else -> {
            if (!vm.isAdmin) item { Muted("Only an admin can change server settings; they are shown read-only. Your own choices are under Your preferences.") }
            if (vm.isAdmin) item(key = "g:admin") {
                CardGroup("Server") {
                    ADMIN_PAGES.forEachIndexed { i, (id, label, detail) ->
                        NavRow(adminIcon(id), label, detail, divider = i < ADMIN_PAGES.size - 1) { push(ADMIN + id) }
                    }
                }
            }
            val listed = vm.listedPages
            if (listed.isNotEmpty()) item(key = "h:pages") { SectionHeader("Pages", count = listed.size) }
            cardItems(listed, key = { "p:" + it.id }) { p ->
                val changed = p.keys.count { k -> vm.specs[k]?.let { SettingInput.changed(it, vm.values[k]) } == true }
                NavRow(null, p.label, "${p.keys.size} setting" + (if (p.keys.size == 1) "" else "s") + if (changed > 0) " · $changed changed" else "") { push(PAGE + p.id) }
            }
        }
    }
}

@Composable
private fun SettingsPageScreen(container: AppContainer, vm: SettingsViewModel, id: String, snack: SnackbarHostState, onBack: () -> Unit,
                               openFeature: (String, String?) -> Unit, push: (String) -> Unit, openNative: (SettingSpec) -> Unit) {
    val api = remember { SettingsApi(container.api) }
    val tools = remember { ToolsApi(container.api) }
    val page = SettingsParse.pageOf(vm.pages, id)
    var resetting by remember { mutableStateOf(false) }
    val advancedOpen = remember(id) { mutableStateMapOf<String, Boolean>() }
    val changed = page?.keys.orEmpty().filter { k -> vm.specs[k]?.let { SettingInput.changed(it, vm.values[k]) } == true }
    val choices = rememberDynamicChoices(container.api, page?.keys.orEmpty())
    Scaffold(
        topBar = {
            OutisTopBar(page?.label ?: "Settings", onBack = onBack) {
                if (vm.isAdmin && page != null && changed.isNotEmpty()) LinkButton("Reset", onClick = { resetting = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            when {
                page == null && vm.loading -> item { LoadingState(label = "Loading settings") }
                page == null -> item { ErrorState(vm.error ?: "This page is not on the server any more.", vm::load) }
                else -> page.parts.forEachIndexed { pi, part ->
                    val sid = part.id
                    val native = mutableSetOf<String>()
                    if (sid == "notifications") native += NativeKeys.NOTIFICATIONS
                    if (vm.isAdmin) native += toolKeys(sid, vm.values)
                    if (sid == "trust") native += NativeKeys.TRUST
                    val lists = part.keys.filter { it in NativeKeys.TRUSTED_LISTS && vm.isAdmin }
                    native += lists
                    val machinesHere = vm.isAdmin && part.keys.any { it in dev.outis.app.feature.machines.MACHINES_KEYS }
                    if (machinesHere) native += dev.outis.app.feature.machines.MACHINES_KEYS
                    val keys = part.keys.filter { it !in native }
                    val vaultRow: @Composable () -> Unit = {
                        ListRow("Open Keys", subtitle = "API keys, passwords and SSH keys the agent uses by name, never by value.", chevron = true,
                            onClick = { openFeature("vault", null) })
                    }
                    val vaultInCard = sid == "trust" && keys.any { vm.specs[it]?.let { sp -> !sp.internal && sp.card == VAULT_CARD } == true }
                    val nativeItems: LazyListScope.() -> Unit = {
                        if (sid == "notifications") {
                            notificationCards(vm, api)
                            item(key = "n:phone") {
                                CardGroup("This phone") {
                                    ListRow("Phone notifications", subtitle = "Connection, battery and how this phone is notified (Settings > App)", chevron = true, onClick = { push(APP) })
                                }
                            }
                        }
                        if (sid == "system") item(key = "s:about") { AboutCard(container) }
                        if (sid == "email") emailTabCards(container, snack, openFeature)
                        if (sid == "context") item(key = "c:effective") {
                            ContextEffectiveCard(container.api, vm.values, onModels = if (vm.isAdmin) ({ push(ADMIN + MODEL_SETTINGS) }) else null)
                        }
                        toolCards(sid, vm, tools, snack)
                        if (sid == "trust") {
                            item(key = "t:sources") { TrustSourcesCard(api, vm.isAdmin, snack) }
                            if (!vaultInCard) item(key = "t:vault") { CardGroup("Keys") { vaultRow() } }
                        }
                        if (lists.isNotEmpty()) item(key = "t:lists") { TrustedListsCard(vm, api, lists) }
                        if (machinesHere) item(key = "m:machines") { dev.outis.app.feature.machines.MachinesCard(container) }
                    }
                    val multi = page.parts.size > 1
                    if (!multi) nativeItems()
                    val single = !multi && native.isEmpty() &&
                        SettingsCards.blocks(keys.mapNotNull { vm.specs[it] }, part.label).size <= 1
                    settingBlocks(vm, keys, advancedOpen, "p$pi.", openNative, fallbackTitle = part.label, titles = !single, choices = choices,
                        extraRows = if (vaultInCard) mapOf(VAULT_CARD to vaultRow) else emptyMap())
                    if (multi) nativeItems()
                }
            }
        }
    }
    if (resetting && page != null) {
        ResetSectionDialog(page, changed.map { vm.specs[it]?.label ?: it }, { resetting = false }) { vm.resetSection(*page.parts.map { it.id }.toTypedArray()) }
    }
}

private const val VAULT_CARD = "trust.vault"

/** A drill-down row (icon, label, detail, chevron) on [ListRow]. */
@Composable
internal fun NavRow(icon: ImageVector?, label: String, detail: String?, divider: Boolean = false, onClick: () -> Unit) {
    ListRow(title = label, subtitle = detail, icon = icon, chevron = true, divider = divider, onClick = onClick)
}

@Composable
internal fun Muted(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = Space.gutter + Space.xs, vertical = Space.sm + Space.xxs),
    )
}

@Composable
internal fun ErrorRow(text: String, onRetry: () -> Unit) {
    Banner(text, tone = BannerTone.Error, actionLabel = "Retry", onAction = onRetry, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
}
