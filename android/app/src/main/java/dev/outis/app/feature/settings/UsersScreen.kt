package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.userText
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SwitchRow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * Settings > Users (settings/admin.js users / Registration / Privileges): Open signup, Add user, and per user
 * Privileges, Make / Revoke admin (confirm), Rename, Change password, Remove (Undo, as the web).
 */
@Composable
fun UsersScreen(container: AppContainer, me: String?, onBack: () -> Unit) {
    val api = remember { AdminApi(container.api) }
    val settings = remember { SettingsApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val users = rememberLoad(errorText = ::adminErrorText) { api.users() }
    val signup = rememberLoad(errorText = ::adminErrorText) { api.signupEnabled() }
    val minLen = rememberLoad(errorText = ::adminErrorText) { settings.passwordMin() }
    var menu by remember { mutableStateOf<UserRow?>(null) }
    var privFor by remember { mutableStateOf<UserRow?>(null) }
    var renaming by remember { mutableStateOf<UserRow?>(null) }
    var passwordFor by remember { mutableStateOf<UserRow?>(null) }
    var adminFor by remember { mutableStateOf<UserRow?>(null) }
    var adding by remember { mutableStateOf(false) }

    Scaffold(
        topBar = { OutisTopBar("Users", onBack = onBack) { LinkButton("Add user", onClick = { adding = true }) } },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                CardGroup("Registration") {
                    SwitchRow(
                        "Open signup", signup.data == true,
                        { on -> signup.data = on; scope.act(snack, null, signup::reload) { api.setSignup(on) } },
                        subtitle = "Allow anyone to create an account from the login page",
                        enabled = signup.data != null,
                    )
                }
            }
            val list = users.data
            when {
                list == null && users.error != null -> item { ErrorState(users.error!!, users::reload) }
                list == null -> item { LoadingState(label = "Loading users") }
                else -> item {
                    CardGroup("Accounts", count = list.size) {
                        list.forEachIndexed { i, u ->
                            ListRow(
                                u.username + if (u.username == me) " (you)" else "",
                                subtitle = if (u.isAdmin) "Admin" else "User",
                                chevron = true,
                                divider = i < list.size - 1,
                                onClick = { menu = u },
                            )
                        }
                    }
                }
            }
        }
    }

    menu?.let { u ->
        val acts = buildList {
            if (!u.isAdmin) add(SheetAction("Privileges") { menu = null; privFor = u })
            add(SheetAction(if (u.isAdmin) "Revoke admin" else "Make admin") { menu = null; adminFor = u })
            add(SheetAction("Rename") { menu = null; renaming = u })
            if (!u.isAdmin) {
                add(SheetAction("Change password") { menu = null; passwordFor = u })
                add(SheetAction("Remove", danger = true) {
                    menu = null
                    scope.launch {
                        attempt { api.removeUser(u.username) }.onSuccess {
                            users.reload()
                            snack.undoable("Removed \"${u.username}\" (signed out, API tokens revoked)") {
                                attempt { api.restoreUser(u.username) }.onFailure { snack.showSnackbar(it.userText()) }
                                users.reload()
                            }
                        }.onFailure { snack.showSnackbar(it.userText()) }
                    }
                })
            }
        }
        ActionSheet(u.username, acts, { menu = null })
    }
    adminFor?.let { u ->
        ConfirmDialog(
            if (u.isAdmin) "Revoke admin" else "Make admin",
            if (u.isAdmin) "Take admin rights from \"${u.username}\"?" else "Make \"${u.username}\" an admin? Admins can change every setting and every account.",
            if (u.isAdmin) "Revoke admin" else "Make admin", danger = u.isAdmin, onDismiss = { adminFor = null },
        ) { scope.act(snack, "Saved", users::reload) { api.setUserAdmin(u.username, !u.isAdmin) } }
    }
    renaming?.let { u ->
        NameDialog("Rename \"${u.username}\"", u.username, label = "New username", confirm = "Rename", maxLength = 200, onDismiss = { renaming = null }) { v ->
            renaming = null
            scope.act(snack, "Renamed", users::reload) {
                if (api.renameUser(u.username, v)) snack.showSnackbar("You were renamed: sign in again with the new name.")
            }
        }
    }
    passwordFor?.let { u ->
        PasswordPair(u.username, minLen.data ?: 8, onDismiss = { passwordFor = null }) { pw ->
            passwordFor = null
            scope.act(snack, "Password changed. Existing sessions signed out.") { api.setUserPassword(u.username, pw) }
        }
    }
    privFor?.let { u -> PrivilegesSheet(api, u, onDismiss = { privFor = null; users.reload() }) }
    if (adding) AddUserDialog(minLen.data ?: 8, onDismiss = { adding = false }) { name, pw, admin ->
        scope.launch {
            attempt { api.addUser(name, pw, admin) }
                .onSuccess { adding = false; snack.showSnackbar("User created"); users.reload() }
                .onFailure { snack.showSnackbar(it.userText()) }
        }
    }
}

@Composable
private fun PasswordPair(user: String, min: Int, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var a by remember { mutableStateOf("") }
    var b by remember { mutableStateOf("") }
    val err = when {
        a.isNotEmpty() && a.length < min -> "At least $min characters"
        b.isNotEmpty() && a != b -> "Passwords do not match"
        else -> null
    }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Change password",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("New password for \"$user\". Their existing sessions will be signed out.", style = MaterialTheme.typography.bodyMedium)
                OutisTextField(a, { a = it.take(72) }, label = "New password", visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
                OutisTextField(b, { b = it.take(72) }, label = "Confirm the new password", errorText = err, visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = { PrimaryButton("Change", onClick = { onSave(a) }, enabled = a.length >= min && a == b, small = true) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

@Composable
private fun AddUserDialog(min: Int, onDismiss: () -> Unit, onAdd: (String, String, Boolean) -> Unit) {
    var name by remember { mutableStateOf("") }
    var pw by remember { mutableStateOf("") }
    var admin by remember { mutableStateOf(false) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Add user",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(name, { name = it }, label = "Username", modifier = Modifier.fillMaxWidth())
                OutisTextField(pw, { pw = it.take(72) }, label = "Password (min $min)", visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
                SwitchRow("Admin", admin, { admin = it })
            }
        },
        confirmButton = { PrimaryButton("Add", onClick = { onAdd(name, pw, admin) }, enabled = name.isNotBlank() && pw.length >= min, small = true) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

/** Privileges drawer (settings/admin.js Privileges): each switch saves at once as `{key: value}`. */
@Composable
private fun PrivilegesSheet(api: AdminApi, u: UserRow, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    var priv by remember { mutableStateOf(u.privileges) }
    var err by remember { mutableStateOf<String?>(null) }
    val endpoints = rememberLoad(errorText = ::adminErrorText) { api.endpoints().filter { it.enabled } }
    fun put(body: JsonObject) {
        val before = priv
        priv = JsonObject(priv + body)
        scope.launch { attempt { api.setPrivileges(u.username, body) }.onSuccess { priv = it }.onFailure { priv = before; err = it.userText() } }
    }
    OutisSheet(onDismiss = onDismiss, title = u.username, subtitle = "What this account may use", closeButton = true) {
        err?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(Space.gutter)) }
        CardGroup("Features") {
            AdminParse.PRIVILEGES.forEachIndexed { i, (key, label, d) ->
                SwitchRow(label, AdminParse.privilegeOn(priv, key, d), { put(JsonObject(mapOf(key to JsonPrimitive(it)))) }, divider = i < AdminParse.PRIVILEGES.size - 1)
            }
        }
        CardGroup("Daily message limit", footer = "0 = no limit") {
            val cur = (priv["max_messages_per_day"] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt() ?: 0
            var v by remember(cur) { mutableStateOf(cur.toString()) }
            OutisTextField(
                v, { v = it.filter(Char::isDigit) }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth().padding(Space.md),
                trailing = { if (v.toIntOrNull() != null && v.toInt() != cur) LinkButton("Save", onClick = { put(JsonObject(mapOf("max_messages_per_day" to JsonPrimitive(v.toInt())))) }) },
            )
        }
        val all = endpoints.data.orEmpty().flatMap { it.models }.toSet()
        val picked = AdminParse.allowedModels(priv, all)
        CardGroup("Allowed models", footer = AdminParse.allowedHint(picked, all), action = {
            LinkButton("All", onClick = { put(AdminParse.allowedModelsBody(all, all)) })
            LinkButton("None", onClick = { put(AdminParse.allowedModelsBody(emptySet(), all)) })
        }) {
            when {
                endpoints.data == null && endpoints.error != null -> ErrorState(endpoints.error!!, endpoints::reload)
                endpoints.data == null -> LoadingState()
                else -> endpoints.data!!.forEach { e ->
                    e.models.forEach { m ->
                        CheckRow(m, m in picked, { on -> put(AdminParse.allowedModelsBody(if (on) picked + m else picked - m, all)) }, subtitle = e.name, divider = true)
                    }
                }
            }
        }
    }
}

/**
 * Settings > API tokens and Event webhooks (settings/admin.js tokens / webhooks).
 * Tokens: Create (name, scopes; the token is shown once), Rename, Permissions, Revoke (confirm).
 * Webhooks: Add (name, URL, secret, events), Test, Disable / Enable, Delete (confirm).
 */
@Composable
fun TokensScreen(container: AppContainer, onBack: () -> Unit) {
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current
    val tokens = rememberLoad(errorText = ::adminErrorText) { api.tokens() }
    val hooks = rememberLoad(errorText = ::adminErrorText) { api.webhooks() }
    var creating by remember { mutableStateOf(false) }
    var shown by remember { mutableStateOf<String?>(null) }
    var tokenMenu by remember { mutableStateOf<TokenRow?>(null) }
    var renaming by remember { mutableStateOf<TokenRow?>(null) }
    var perms by remember { mutableStateOf<TokenRow?>(null) }
    var revoking by remember { mutableStateOf<TokenRow?>(null) }
    var addingHook by remember { mutableStateOf(false) }
    var hookMenu by remember { mutableStateOf<WebhookRow?>(null) }
    var deletingHook by remember { mutableStateOf<WebhookRow?>(null) }

    Scaffold(
        topBar = { OutisTopBar("API tokens & webhooks", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                shown?.let { t ->
                    Banner(
                        "Copy this token now: it is not shown again.\n$t", tone = BannerTone.Success, title = "Token created",
                        actionLabel = "Copy", onAction = { copy(context, t); scope.launch { snack.showSnackbar("Copied") } },
                        onDismiss = { shown = null }, modifier = Modifier.padding(Space.gutter),
                    )
                }
            }
            item {
                CardGroup("API tokens", count = tokens.data?.size, action = { LinkButton("Create", onClick = { creating = true }) }) {
                    val list = tokens.data
                    when {
                        list == null && tokens.error != null -> ErrorState(tokens.error!!, tokens::reload)
                        list == null -> LoadingState()
                        list.isEmpty() -> EmptyState("No API tokens.", body = "A token lets a script or integration use Outis as you.")
                        else -> list.forEachIndexed { i, t ->
                            ListRow(
                                t.name,
                                subtitle = "${t.prefix}... · Owner: ${t.owner} · " + (t.lastUsed?.let { "Last used: ${it.take(10)}" } ?: "Never used") + "\n" + t.scopes.joinToString(", "),
                                subtitleLines = 3,
                                chevron = true,
                                divider = i < list.size - 1,
                                onClick = { tokenMenu = t },
                            )
                        }
                    }
                }
            }
            item {
                CardGroup("Event webhooks", count = hooks.data?.size, action = { LinkButton("Add", onClick = { addingHook = true }) }) {
                    val list = hooks.data
                    when {
                        list == null && hooks.error != null -> ErrorState(hooks.error!!, hooks::reload)
                        list == null -> LoadingState()
                        list.isEmpty() -> EmptyState("No webhooks.", body = "Outis posts chat and session events to a URL.")
                        else -> list.forEachIndexed { i, h ->
                            val last = "Last: " + (h.lastTriggered?.take(16)?.replace('T', ' ') ?: "Never") + (h.lastStatus?.let { " $it" } ?: "")
                            ListRow(
                                h.name + if (!h.active) " (disabled)" else "",
                                subtitle = listOfNotNull(h.url, h.events.joinToString(", ") + if (h.hasSecret) " · signed" else "", last, h.lastError?.take(80)?.let { "Error: $it" }).joinToString("\n"),
                                subtitleLines = 4,
                                danger = (h.lastStatus ?: 0) >= 400,
                                chevron = true,
                                divider = i < list.size - 1,
                                onClick = { hookMenu = h },
                            )
                        }
                    }
                }
            }
        }
    }

    if (creating) CreateTokenDialog(onDismiss = { creating = false }) { name, scopes ->
        scope.launch {
            attempt { api.createToken(name, scopes) }
                .onSuccess { creating = false; shown = it; tokens.reload() }
                .onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    tokenMenu?.let { t ->
        ActionSheet(t.name, listOf(
            SheetAction("Rename") { tokenMenu = null; renaming = t },
            SheetAction("Permissions") { tokenMenu = null; perms = t },
            SheetAction("Revoke", danger = true) { tokenMenu = null; revoking = t },
        ), { tokenMenu = null })
    }
    renaming?.let { t ->
        NameDialog("Rename token", t.name, confirm = "Rename", maxLength = 100, onDismiss = { renaming = null }) { v ->
            renaming = null
            scope.act(snack, "Saved", tokens::reload) { api.patchToken(t.id, JsonObject(mapOf("name" to JsonPrimitive(v.trim())))) }
        }
    }
    perms?.let { t ->
        var picked by remember(t.id) { mutableStateOf(t.scopes.toSet()) }
        OutisSheet(onDismiss = { perms = null }, title = t.name, subtitle = "Permissions", closeButton = true) {
            CardGroup(null) {
                AdminParse.TOKEN_SCOPES.forEachIndexed { i, s ->
                    CheckRow(s, s in picked, { on ->
                        picked = if (on) picked + s else picked - s
                        val body = JsonObject(mapOf("scopes" to JsonArray(AdminParse.TOKEN_SCOPES.filter { it in picked }.map { JsonPrimitive(it) })))
                        scope.act(snack, "Saved", tokens::reload) { api.patchToken(t.id, body) }
                    }, divider = i < AdminParse.TOKEN_SCOPES.size - 1)
                }
            }
        }
    }
    revoking?.let { t ->
        ConfirmDialog("Revoke", "Revoke this API token? External integrations using it will stop working.", "Revoke", danger = true, onDismiss = { revoking = null }) {
            scope.act(snack, "API token revoked", tokens::reload) { api.revokeToken(t.id) }
        }
    }
    if (addingHook) AddWebhookSheet(onDismiss = { addingHook = false }) { n, u, s, ev ->
        scope.launch {
            attempt { api.addWebhook(n, u, s, ev) }
                .onSuccess { addingHook = false; snack.showSnackbar("Webhook added"); hooks.reload() }
                .onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    hookMenu?.let { h ->
        ActionSheet(h.name, listOf(
            SheetAction("Test") { hookMenu = null; scope.act(snack, "Test sent!", hooks::reload) { api.testWebhook(h.id) } },
            SheetAction(if (h.active) "Disable" else "Enable") { hookMenu = null; scope.act(snack, null, hooks::reload) { api.toggleWebhook(h.id) } },
            SheetAction("Delete", danger = true) { hookMenu = null; deletingHook = h },
        ), { hookMenu = null })
    }
    deletingHook?.let { h ->
        ConfirmDialog("Delete", "Delete this webhook?", "Delete", danger = true, onDismiss = { deletingHook = null }) {
            scope.act(snack, "Webhook deleted", hooks::reload) { api.deleteWebhook(h.id) }
        }
    }
}

private fun copy(context: Context, text: String) {
    (context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager)?.setPrimaryClip(ClipData.newPlainText("Outis token", text))
}

@Composable
private fun CreateTokenDialog(onDismiss: () -> Unit, onCreate: (String, String) -> Unit) {
    var name by remember { mutableStateOf("") }
    var scopes by remember { mutableStateOf(AdminParse.TOKEN_PROFILES.first().first) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Create API token",
        text = {
            Column {
                OutisTextField(name, { name = it.take(100) }, label = "Name", modifier = Modifier.fillMaxWidth())
                AdminParse.TOKEN_PROFILES.forEach { (v, label) -> RadioRow(label, scopes == v, { scopes = v }) }
            }
        },
        confirmButton = { PrimaryButton("Create", onClick = { onCreate(name, scopes) }, enabled = name.isNotBlank(), small = true) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

@Composable
private fun AddWebhookSheet(onDismiss: () -> Unit, onAdd: (String, String, String, List<String>) -> Unit) {
    var name by remember { mutableStateOf("") }
    var url by remember { mutableStateOf("") }
    var secret by remember { mutableStateOf("") }
    var events by remember { mutableStateOf(setOf("chat.completed")) }
    val err = when {
        name.isBlank() -> "Name is required"
        url.isBlank() -> "URL is required"
        events.isEmpty() -> "Select at least one event"
        else -> null
    }
    OutisSheet(onDismiss = onDismiss, title = "Add webhook", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            OutisTextField(name, { name = it }, label = "Name", modifier = Modifier.fillMaxWidth())
            OutisTextField(url, { url = it }, label = "URL", placeholder = "https://", modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
            OutisTextField(secret, { secret = it }, label = "Secret (optional)", supportingText = "Signs each post (HMAC).", visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        }
        CardGroup("Events") {
            AdminParse.WEBHOOK_EVENTS.forEachIndexed { i, e -> CheckRow(e, e in events, { on -> events = if (on) events + e else events - e }, divider = i < AdminParse.WEBHOOK_EVENTS.size - 1) }
        }
        ButtonRow {
            PrimaryButton("Add", onClick = { onAdd(name, url, secret, AdminParse.WEBHOOK_EVENTS.filter { it in events }) }, enabled = err == null, small = true)
            if (err != null && (name.isNotEmpty() || url.isNotEmpty())) Text(err, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        }
    }
}
