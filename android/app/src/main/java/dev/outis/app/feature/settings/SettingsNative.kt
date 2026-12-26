package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.OutisTopBar
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive

/* Settings drawn natively where the web uses its own widgets (SettingsExtras.kt has the shapes): Your
   preferences (every account), Notifications channels / sources / log / Test, Security sources, trusted MCP
   servers and integrations as checklists, Change password. */

/**
 * Settings > Your preferences: the per-user switches the web keeps on the Memory and Skills headers,
 * Settings > Memory & Skills, Security and Automations ("For your account"), and the Calendar's
 * "Week starts on". Saved with `PUT /api/prefs/{key}`, so they work for non-admin accounts too.
 */
@Composable
fun PrefsScreen(vm: SettingsViewModel, snack: SnackbarHostState, onBack: () -> Unit) {
    Scaffold(
        topBar = { OutisTopBar("Your preferences", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        val prefs = vm.prefs
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
            when {
                prefs == null && vm.prefsError != null -> ErrorState(vm.prefsError!!, vm::loadPrefs)
                prefs == null -> LoadingState(label = "Loading your preferences")
                else -> {
                    Text(
                        "These are yours: other accounts keep their own.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                    )
                    UserPrefs.GROUPS.forEach { g ->
                        CardGroup(g.title) {
                            g.switches.forEachIndexed { i, s ->
                                val on = UserPrefs.isOn(prefs, s)
                                SwitchRow(
                                    s.label, on,
                                    { v -> vm.setPref(s.key, JsonPrimitive(v), done = s.label + if (v) " on" else " off") },
                                    subtitle = s.hint,
                                    enabled = vm.saving["pref:${s.key}"] != true,
                                    divider = i < g.switches.size - 1,
                                )
                            }
                        }
                    }
                    ProfileCard(vm.http, snack)
                    CardGroup("Calendar", footer = "For the Calendar on every device of this account.") {
                        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            Text("Week starts on", style = MaterialTheme.typography.bodyMedium)
                            val sun = UserPrefs.weekStart(prefs) == "sun"
                            SegmentedTabs(
                                listOf(TabItem("Monday"), TabItem("Sunday")),
                                selected = if (sun) 1 else 0,
                                onSelect = { i -> vm.setPref(UserPrefs.WEEK_START_KEY, JsonPrimitive(if (i == 1) "sun" else "mon")) },
                            )
                        }
                    }
                }
            }
        }
    }
}

/** Notifications page cards, in the web's order (index.html:2696-2790); the leftover schema keys follow them. */
fun LazyListScope.notificationCards(vm: SettingsViewModel, api: SettingsApi) {
    item(key = "n:channels") { NotifyChannelsCard(vm, api) }
    item(key = "n:log") { NotifyLogCard(api) }
}

@Composable
private fun NotifyChannelsCard(vm: SettingsViewModel, api: SettingsApi) {
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf<NotifyStatus?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var test by remember { mutableStateOf<Pair<String, Boolean>?>(null) }
    var testing by remember { mutableStateOf(false) }
    var noticeSeen by rememberSaveable { mutableStateOf(false) }
    fun load() = scope.launch {
        error = null
        attempt { api.notifyStatus() }.onSuccess { status = it }.onFailure {
            error = if ((it as? ApiException)?.status == 403) "The notification settings are for the admin account." else it.userText("Could not load")
        }
    }
    LaunchedEffect(Unit) { load() }
    val s = status
    CardGroup(
        "Channels",
        action = {
            GhostButton("Test", small = true, loading = testing, enabled = !testing && s != null, onClick = {
                testing = true
                scope.launch {
                    test = attempt { api.notifyTest() }.getOrElse { ("Failed: " + it.userText()) to true }
                    testing = false
                }
            })
        },
    ) {
        when {
            s == null && error != null -> ErrorState(error!!, { load() })
            s == null -> LoadingState()
            else -> {
                test?.let { (text, bad) -> Banner(text, tone = if (bad) BannerTone.Error else BannerTone.Success, modifier = Modifier.padding(Space.md)) }
                if (s.appNotice.isNotEmpty() && !noticeSeen) {
                    Banner(s.appNotice, actionLabel = "OK", onAction = { noticeSeen = true }, modifier = Modifier.padding(Space.md))
                }
                Text(
                    "Every notification below goes to each channel that is on. Accounts and servers are set up in Integrations and Email.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = Space.md, vertical = Space.sm),
                )
                OutisDivider()
                s.channels.forEachIndexed { i, ch ->
                    val on = ch.id in s.picked
                    SwitchRow(
                        ch.label, on,
                        { v ->
                            val next = SettingsExtrasParse.withChannel(s.picked, ch.id, v)
                            status = s.copy(picked = next)
                            vm.save("notify_channels", JsonArray(next.map { JsonPrimitive(it) })) { ok -> if (!ok) status = s; load() }
                        },
                        subtitle = if (ch.available || on) ch.hint else ch.reason.ifEmpty { ch.hint },
                        enabled = vm.editable("notify_channels") && (ch.available || on),
                        divider = true,
                    )
                    if (ch.id == "app") {
                        val key = "notify_phone_when_desktop_active"
                        val v = (vm.values[key] as? JsonPrimitive)?.content == "true"
                        SwitchRow(
                            "Notify the phone while I'm at the computer", v,
                            { b -> vm.save(key, JsonPrimitive(b)) },
                            subtitle = "Off = while an Outis window on a computer has focus, the app lists new items without a notification.",
                            enabled = vm.editable(key),
                            divider = i < s.channels.size - 1,
                        )
                    }
                }
            }
        }
    }
    if (s != null && s.sources.isNotEmpty()) {
        val ordered = s.sources.sortedBy { if (it.security) 0 else 1 }
        s.securityWarning()?.let { Banner(it, tone = BannerTone.Warn) }
        CardGroup(
            "What sends notifications",
            footer = "Security alerts first. Off = not sent on the channels above. Automation status still shows in Automations. Task reminders default to on until TickTick is connected (its apps notify then).",
        ) {
            ordered.forEachIndexed { i, src ->
                fun put(v: JsonElement) {
                    vm.save("notify_sources", SettingsExtrasParse.withSource(vm.values["notify_sources"], src.id, v)) { load() }
                }
                SwitchRow(
                    src.label, src.on, { b -> put(JsonPrimitive(b)) },
                    subtitle = if (src.automatic) "Automatic" else if (src.security) "Security alert" else null,
                    enabled = vm.editable("notify_sources"),
                    divider = i < s.sources.size - 1 && !(src.id == "reminders" && !src.automatic),
                )
                if (src.id == "reminders" && !src.automatic && vm.editable("notify_sources")) {
                    ListRow(
                        title = "Reset to automatic",
                        subtitle = "Reminders on until TickTick is connected, then its apps remind you.",
                        divider = i < s.sources.size - 1,
                        onClick = { put(JsonPrimitive("auto")) },
                    )
                }
            }
        }
    }
}

@Composable
private fun NotifyLogCard(api: SettingsApi) {
    val scope = rememberCoroutineScope()
    var rows by remember { mutableStateOf<List<NotifyLogEntry>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var filter by rememberSaveable { mutableStateOf("ALL") }
    fun load() = scope.launch {
        error = null
        attempt { api.notifyLog() }.onSuccess { rows = it }.onFailure { error = it.userText("The notification log could not be loaded.") }
    }
    LaunchedEffect(Unit) { load() }
    CardGroup("Notification log", action = { LinkButton("Refresh", onClick = { load() }) }) {
        PillRow(contentPadding = PaddingValues(horizontal = Space.md, vertical = Space.sm)) {
            listOf("ALL" to "All", "success" to "Success", "error" to "Errors").forEach { (k, label) ->
                Pill(label, selected = filter == k, onClick = { filter = k })
            }
        }
        OutisDivider()
        val list = rows
        when {
            list == null && error != null -> ErrorState(error!!, { load() })
            list == null -> LoadingState()
            else -> {
                val shown = list.filter { filter == "ALL" || it.status.equals(filter, true) }.take(100)
                if (shown.isEmpty()) {
                    EmptyState(if (list.isEmpty()) "No notifications recorded yet." else "No notifications match the filters.")
                } else {
                    shown.forEachIndexed { i, n ->
                        ListRow(
                            title = n.name,
                            subtitle = listOfNotNull(
                                listOfNotNull(n.timestamp?.take(16)?.replace('T', ' '), n.source.replace('_', ' ').takeIf(String::isNotEmpty)).joinToString(" · "),
                                n.body.takeIf(String::isNotBlank),
                            ).joinToString("\n"),
                            subtitleLines = 4,
                            trailing = { Badge(if (n.failed) "Error" else "Success", tone = if (n.failed) BadgeTone.Error else BadgeTone.Success) },
                            divider = i < shown.size - 1,
                        )
                    }
                }
            }
        }
    }
}

/** Settings > Security > Sources (cardDefs.js `_trustSourceRows`): Trusted / Untrusted per source; admins change it. */
@Composable
fun TrustSourcesCard(api: SettingsApi, isAdmin: Boolean, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    var rows by remember { mutableStateOf<List<TrustSourceRow>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf<String?>(null) }
    fun load() = scope.launch {
        error = null
        attempt { api.trustSources() }.onSuccess { rows = it }.onFailure { error = it.userText("Could not load the sources") }
    }
    LaunchedEffect(Unit) { load() }
    CardGroup("Sources", footer = "Content from an untrusted source is marked as outside content; the agent asks before acting on it.") {
        val list = rows
        when {
            list == null && error != null -> ErrorState(error!!, { load() })
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("No sources.")
            else -> list.forEachIndexed { i, r ->
                SwitchRow(
                    r.label, r.trusted,
                    { on ->
                        busy = r.source
                        scope.launch {
                            attempt { api.setTrustSource(r.source, on) }
                                .onSuccess { rows = it }
                                .onFailure { snack.showSnackbar(it.userText("Not changed")) }
                            busy = null
                        }
                    },
                    subtitle = when {
                        r.locked -> "Always untrusted."
                        r.state == r.default -> (if (r.trusted) "Trusted" else "Untrusted") + " (default)."
                        else -> (if (r.trusted) "Trusted" else "Untrusted") + ". Default: ${r.default}."
                    },
                    enabled = isAdmin && !r.locked && busy == null,
                    divider = i < list.size - 1,
                )
            }
        }
    }
}

/** Trusted MCP servers / integrations as checklists of what is connected (cardDefs.js `_trustLists`). */
@Composable
fun TrustedListsCard(vm: SettingsViewModel, api: SettingsApi, keys: List<String>) {
    val scope = rememberCoroutineScope()
    var options by remember { mutableStateOf<TrustOptions?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    fun load() = scope.launch {
        error = null
        attempt { api.trustOptions() }.onSuccess { options = it }.onFailure { error = it.userText("The trust options could not be loaded.") }
    }
    LaunchedEffect(Unit) { load() }
    val o = options
    for (key in keys) {
        val mcp = key == "trusted_mcp_servers"
        val title = vm.specs[key]?.label ?: if (mcp) "Trusted MCP servers" else "Trusted integrations"
        CardGroup(title, footer = o?.env?.get(key)?.let { "Also trusted by an environment variable (edit on the server): $it" }) {
            when {
                o == null && error != null -> ErrorState(error!!, { load() })
                o == null -> LoadingState()
                else -> {
                    val opts = if (mcp) o.mcpServers.map { it.first to it.first } else o.integrations
                    val detail = if (mcp) o.mcpServers.associate { it.first to "${it.second} tools" } else emptyMap()
                    val rows = TrustedLists.rows(vm.values[key], opts, if (mcp) "not connected now" else "not configured now")
                    if (rows.isEmpty()) EmptyState(if (mcp) "No MCP servers connected." else "No integrations configured.")
                    rows.forEachIndexed { i, r ->
                        CheckRow(
                            r.label, r.checked,
                            { on -> vm.save(key, TrustedLists.toggled(vm.values[key], r.value, r.label, on)) },
                            subtitle = r.detail.ifEmpty { detail[r.value] ?: "" }.ifEmpty { null },
                            enabled = vm.editable(key) && vm.saving[key] != true,
                            divider = i < rows.size - 1,
                        )
                    }
                }
            }
        }
    }
}

/** Settings > Account > Change password (index.html:2424-2443, settings/index.js:750-785). */
@Composable
fun ChangePasswordCard(api: SettingsApi) {
    val scope = rememberCoroutineScope()
    var min by remember { mutableStateOf(8) }
    var current by remember { mutableStateOf("") }
    var new by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<Pair<String, Boolean>?>(null) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { min = api.passwordMin() }
    CardGroup("Change password", footer = "Your other devices have to sign in again.") {
        Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            val pw = KeyboardOptions(keyboardType = KeyboardType.Password)
            OutisTextField(current, { current = it; msg = null }, label = "Current password", visualTransformation = PasswordVisualTransformation(), keyboardOptions = pw, modifier = Modifier.fillMaxWidth())
            OutisTextField(new, { new = it; msg = null }, label = "New password", placeholder = "At least $min characters", visualTransformation = PasswordVisualTransformation(), keyboardOptions = pw, modifier = Modifier.fillMaxWidth())
            OutisTextField(confirm, { confirm = it; msg = null }, label = "Confirm new password", visualTransformation = PasswordVisualTransformation(), keyboardOptions = pw, modifier = Modifier.fillMaxWidth())
            msg?.let { (t, bad) ->
                Text(t, style = MaterialTheme.typography.bodySmall, color = if (bad) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
            }
            PrimaryButton("Update password", small = true, loading = busy, enabled = !busy, onClick = {
                val problem = PasswordChange.check(current, new, confirm, min)
                if (problem != null) {
                    msg = problem to true
                } else {
                    busy = true
                    scope.launch {
                        attempt { api.changePassword(current, new) }
                            .onSuccess { msg = "Password updated" to false; current = ""; new = ""; confirm = "" }
                            .onFailure { msg = (it.userText("Failed")) to true }
                        busy = false
                    }
                }
            })
        }
    }
}

/** A page's "Reset to defaults" confirm (settings/search.js:353-358): names the changed settings. */
@Composable
fun ResetSectionDialog(page: SettingsPage, changed: List<String>, onDismiss: () -> Unit, onReset: () -> Unit) {
    val names = changed.take(12).joinToString(", ") + if (changed.size > 12) ", and ${changed.size - 12} more" else ""
    OutisDialog(
        onDismiss = onDismiss,
        title = "Reset to defaults",
        text = { Text("Put these settings of \"${page.label}\" back to their defaults? $names") },
        confirmButton = { LinkButton("Reset", onClick = { onDismiss(); onReset() }, danger = true) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}
