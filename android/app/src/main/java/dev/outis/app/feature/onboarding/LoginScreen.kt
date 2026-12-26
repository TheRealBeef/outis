package dev.outis.app.feature.onboarding

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.os.Build
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.BuildConfig
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.PaddingValues
import dev.outis.app.core.data.Account
import dev.outis.app.core.network.DeviceLoginRequest
import dev.outis.app.core.network.textOrNull
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.launch

fun defaultDeviceName(): String {
    val maker = Build.MANUFACTURER.orEmpty().replaceFirstChar { it.uppercase() }
    val model = Build.MODEL.orEmpty()
    return if (model.startsWith(maker, ignoreCase = true)) model else "$maker $model".trim()
}

/** Onboarding step 2: username / password, then a TOTP step when the server asks (`requires_totp`). */
@Composable
fun LoginScreen(container: AppContainer, account: Account) {
    var username by rememberSaveable { mutableStateOf(account.username.orEmpty()) }
    var password by rememberSaveable { mutableStateOf("") }
    var totp by rememberSaveable { mutableStateOf("") }
    var needsTotp by rememberSaveable { mutableStateOf(false) }
    var deviceName by rememberSaveable { mutableStateOf(defaultDeviceName()) }
    val context = androidx.compose.ui.platform.LocalContext.current
    var deviceNameEdited by rememberSaveable { mutableStateOf(false) }
    androidx.compose.runtime.LaunchedEffect(Unit) {
        val saved = dev.outis.app.feature.settings.AppPrefs.get(context).deviceName.firstOrNull()
        if (!saved.isNullOrBlank() && !deviceNameEdited) deviceName = saved
    }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val server = account.serverUrl.orEmpty()

    fun submit() {
        busy = true
        error = null
        scope.launch {
            val r = attempt {
                container.api.deviceLogin(
                    server,
                    DeviceLoginRequest(
                        username = username.trim(),
                        password = password,
                        totpCode = totp.trim().ifEmpty { null },
                        deviceName = deviceName.trim().ifEmpty { defaultDeviceName() },
                        appVersion = BuildConfig.VERSION_NAME,
                    ),
                )
            }
            busy = false
            r.onFailure { error = it.userText().let { m -> if (m == dev.outis.app.core.network.UNREACHABLE_TEXT) "$m. Is Tailscale on?" else m } }
            r.onSuccess { resp ->
                when {
                    resp.ok && !resp.token.isNullOrBlank() -> container.store.saveLogin(
                        token = resp.token,
                        username = resp.username ?: username.trim(),
                        isAdmin = resp.isAdmin,
                        deviceId = resp.deviceId.textOrNull(),
                    )
                    resp.requiresTotp -> {
                        if (needsTotp && totp.isNotBlank()) error = "Code not accepted"
                        needsTotp = true
                    }
                    else -> error = resp.error ?: "Login failed"
                }
            }
        }
    }

    Column(
        Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).safeDrawingPadding().imePadding()
            .verticalScroll(rememberScrollState()).padding(horizontal = Space.xl, vertical = Space.xl),
        verticalArrangement = Arrangement.spacedBy(Space.lg),
    ) {
        Spacer(Modifier.height(Space.xxl))
        OnboardingHeader("Sign in", server)
        if (account.signedOutByServer) {
            Banner("This device was signed out. Sign in again.", tone = BannerTone.Warn)
        }
        OutisCard(contentPadding = PaddingValues(Space.lg)) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                OutisTextField(
                    value = username, onValueChange = { username = it }, label = "Username",
                    keyboardOptions = KeyboardOptions(autoCorrectEnabled = false), modifier = Modifier.fillMaxWidth(),
                )
                OutisTextField(
                    value = password, onValueChange = { password = it }, label = "Password",
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                    modifier = Modifier.fillMaxWidth(),
                )
                if (needsTotp) {
                    OutisTextField(
                        value = totp, onValueChange = { totp = it.filter(Char::isLetterOrDigit).take(12) },
                        label = "Authenticator code",
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                OutisTextField(
                    value = deviceName, onValueChange = { deviceName = it.take(64); deviceNameEdited = true }, label = "Device name",
                    modifier = Modifier.fillMaxWidth(),
                )
                error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                PrimaryButton(
                    if (needsTotp) "Verify" else "Sign in",
                    onClick = { submit() },
                    enabled = username.isNotBlank() && password.isNotEmpty() && (!needsTotp || totp.isNotBlank()),
                    loading = busy,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
        LinkButton("Change server", onClick = { scope.launch { container.store.clearAll() } })
    }
}
