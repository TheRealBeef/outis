package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.OutisTopBar
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Base64
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.BuildConfig
import dev.outis.app.core.data.Account
import dev.outis.app.core.network.Compatibility
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import kotlinx.coroutines.launch

/** What a confirm dialog on this screen is about (revoking signs a device out: no undo). */
private sealed interface Confirm {
    data class Revoke(val device: DeviceRow) : Confirm
    data object RevokeOthers : Confirm
}

/**
 * Settings > Account: who is signed in, 2FA (src/app/routes/auth.py `/2fa/...`), Devices with Revoke and
 * "Revoke all other devices" (§2.1), Sign out. Was feature/shell/SettingsScreen.kt.
 */
@Composable
fun AccountScreen(container: AppContainer, account: Account, onBack: () -> Unit) {
    val api = remember { SettingsApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current

    var totp by remember { mutableStateOf<Boolean?>(null) }
    var totpError by remember { mutableStateOf<String?>(null) }
    var setup by remember { mutableStateOf<TotpSetup?>(null) }
    var backup by remember { mutableStateOf<List<String>?>(null) }
    var disabling by remember { mutableStateOf(false) }
    var devices by remember { mutableStateOf<List<DeviceRow>?>(null) }
    var devicesError by remember { mutableStateOf<String?>(null) }
    var confirm by remember { mutableStateOf<Confirm?>(null) }
    var busy by remember { mutableStateOf(false) }

    fun loadTotp() = scope.launch {
        totpError = null
        attempt { api.totpEnabled() }.onSuccess { totp = it }.onFailure { totpError = it.userText("Could not load") }
    }
    fun loadDevices() = scope.launch {
        devicesError = null
        attempt { api.devices() }.onSuccess { devices = it }.onFailure { devicesError = it.userText("Could not load") }
    }
    fun signOut(changeServer: Boolean) {
        busy = true
        scope.launch {
            container.api.deviceLogout()
            if (changeServer) container.store.clearAll() else container.store.clearToken(byServer = false)
        }
    }
    LaunchedEffect(Unit) { loadTotp(); loadDevices() }

    Scaffold(
        topBar = { OutisTopBar("Account", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
            CardGroup("Signed in") {
                ListRow(title = (account.username ?: "?") + if (account.isAdmin) " (admin)" else "", subtitle = "Signed in as", icon = SettingsIcons.User, divider = true)
                ListRow(title = account.serverUrl.orEmpty(), subtitle = "Server", icon = SettingsIcons.Server, divider = true)
                ListRow(title = "Outis ${BuildConfig.VERSION_NAME} · API level ${Compatibility.APP_API_LEVEL}", subtitle = "App", icon = SettingsIcons.Phone)
            }

            ChangePasswordCard(api)

            CardGroup("Two-factor authentication") {
                when {
                    totpError != null && totp == null -> ErrorState(totpError!!, onRetry = { loadTotp() })
                    totp == null -> LoadingState()
                    totp == true -> ListRow(
                        title = "On: sign-in asks for an authenticator code.",
                        icon = OutisIcons.Lock,
                        trailing = { GhostButton("Turn off", onClick = { disabling = true }, small = true) },
                    )
                    else -> ListRow(
                        title = "Off.",
                        icon = OutisIcons.Lock,
                        iconTint = MaterialTheme.colorScheme.onSurfaceVariant,
                        trailing = {
                            PrimaryButton("Set up", small = true, onClick = {
                                scope.launch {
                                    attempt { api.totpSetup() }.onSuccess { setup = it }.onFailure { snack.showSnackbar(it.userText("Could not start")) }
                                }
                            })
                        },
                    )
                }
            }

            CardGroup(
                "Devices",
                count = devices?.size,
                action = if ((devices?.count { !it.current } ?: 0) > 0) {
                    { LinkButton("Revoke all other devices", onClick = { confirm = Confirm.RevokeOthers }, danger = true) }
                } else null,
            ) {
                when {
                    devicesError != null && devices == null -> ErrorState(devicesError!!, onRetry = { loadDevices() })
                    devices == null -> LoadingState()
                    devices!!.isEmpty() -> EmptyState("No signed-in devices.")
                    else -> devices!!.forEachIndexed { i, d ->
                        ListRow(
                            title = d.name + if (d.current) " (this device)" else "",
                            subtitle = listOf(d.platform, d.appVersion, d.lastSeenAt?.let { "last seen ${it.take(16).replace('T', ' ')}" }.orEmpty(), d.lastIp)
                                .filter(String::isNotBlank).joinToString(" · "),
                            icon = SettingsIcons.Phone,
                            iconTint = if (d.current) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                            divider = i < devices!!.size - 1,
                            trailing = { LinkButton(if (d.current) "Sign out" else "Revoke", onClick = { confirm = Confirm.Revoke(d) }, danger = true) },
                        )
                    }
                }
            }

            SectionHeader("Sign out")
            Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                DangerButton("Sign out", onClick = { signOut(changeServer = false) }, enabled = !busy, modifier = Modifier.fillMaxWidth())
                GhostButton("Sign out and change server", onClick = { signOut(changeServer = true) }, enabled = !busy, modifier = Modifier.fillMaxWidth())
            }
        }
    }

    when (val c = confirm) {
        is Confirm.Revoke -> OutisDialog(
            onDismiss = { confirm = null },
            title = if (c.device.current) "Sign out this device?" else "Revoke ${c.device.name}?",
            text = { Text("That device has to sign in again with your password.") },
            confirmButton = {
                LinkButton(if (c.device.current) "Sign out" else "Revoke", danger = true, onClick = {
                    confirm = null
                    if (c.device.current) {
                        signOut(changeServer = false)
                    } else {
                        scope.launch {
                            attempt { api.revokeDevice(c.device.id) }
                                .onSuccess { snack.showSnackbar("${c.device.name} signed out") }
                                .onFailure { snack.showSnackbar(it.userText("Not revoked")) }
                            loadDevices()
                        }
                    }
                })
            },
            dismissButton = { LinkButton("Cancel", onClick = { confirm = null }) },
        )
        Confirm.RevokeOthers -> OutisDialog(
            onDismiss = { confirm = null },
            title = "Revoke all other devices?",
            text = { Text("Every other phone or tablet has to sign in again. This device stays signed in.") },
            confirmButton = {
                LinkButton("Revoke all", danger = true, onClick = {
                    confirm = null
                    scope.launch {
                        attempt { api.revokeOthers() }
                            .onSuccess { snack.showSnackbar("$it device${if (it == 1) "" else "s"} signed out") }
                            .onFailure { snack.showSnackbar(it.userText("Not revoked")) }
                        loadDevices()
                    }
                })
            },
            dismissButton = { LinkButton("Cancel", onClick = { confirm = null }) },
        )
        null -> Unit
    }

    setup?.let { s ->
        TotpSetupDialog(
            s,
            onOpenApp = { attempt { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(s.uri)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } },
            onDismiss = { setup = null },
            onConfirm = { code, done ->
                scope.launch {
                    attempt { api.totpConfirm(code) }
                        .onSuccess { codes -> setup = null; backup = codes; totp = true; done(null) }
                        .onFailure { done(it.userText("Invalid code")) }
                }
            },
        )
    }
    backup?.let { codes ->
        OutisDialog(
            onDismiss = { backup = null },
            title = "Backup codes",
            text = {
                Column {
                    Text("Keep these somewhere safe. Each one signs you in once without the authenticator.")
                    SelectionContainer {
                        Text(codes.joinToString("\n"), fontFamily = FontFamily.Monospace, modifier = Modifier.padding(top = Space.sm))
                    }
                }
            },
            confirmButton = { LinkButton("Done", onClick = { backup = null }) },
        )
    }
    if (disabling) {
        PasswordDialog(
            onDismiss = { disabling = false },
            onConfirm = { pw, done ->
                scope.launch {
                    attempt { api.totpDisable(pw) }
                        .onSuccess { disabling = false; totp = false; done(null); snack.showSnackbar("Two-factor authentication is off") }
                        .onFailure { done(it.userText("Not turned off")) }
                }
            },
        )
    }
}

@Composable
private fun Field(label: String, value: String) {
    Column {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyLarge)
    }
}

@Composable
private fun TotpSetupDialog(s: TotpSetup, onOpenApp: () -> Unit, onDismiss: () -> Unit, onConfirm: (String, (String?) -> Unit) -> Unit) {
    var code by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    val qr = remember(s.qrDataUrl) {
        attempt {
            val b64 = s.qrDataUrl!!.substringAfter("base64,")
            val bytes = Base64.decode(b64, Base64.DEFAULT)
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
        }.getOrNull()
    }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Set up two-factor",
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("Scan the code with an authenticator app, or add the key by hand, then enter the 6-digit code it shows.")
                qr?.let { Image(it, contentDescription = "QR code", modifier = Modifier.size(180.dp).align(Alignment.CenterHorizontally)) }
                SelectionContainer { Text(s.secret, fontFamily = FontFamily.Monospace) }
                LinkButton("Open in authenticator app", onClick = onOpenApp)
                OutisTextField(
                    value = code,
                    onValueChange = { code = it.filter(Char::isDigit).take(8); problem = null },
                    label = "Code",
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    errorText = problem,
                )
            }
        },
        confirmButton = {
            LinkButton("Turn on", enabled = code.length >= 6 && !sending, onClick = {
                sending = true
                onConfirm(code) { err -> sending = false; problem = err }
            })
        },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

@Composable
private fun PasswordDialog(onDismiss: () -> Unit, onConfirm: (String, (String?) -> Unit) -> Unit) {
    var pw by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Turn off two-factor?",
        text = {
            OutisTextField(
                value = pw,
                onValueChange = { pw = it; problem = null },
                label = "Your password",
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                errorText = problem,
            )
        },
        confirmButton = {
            LinkButton("Turn off", enabled = pw.isNotEmpty() && !sending, danger = true, onClick = {
                sending = true
                onConfirm(pw) { err -> sending = false; problem = err }
            })
        },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}
