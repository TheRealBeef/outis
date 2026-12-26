package dev.outis.app.feature.vault

import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import kotlinx.coroutines.launch

/**
 * The account-password step before a Vault value is shown (web `_withUnlock`, src/trust/keyvault/unlock.py):
 * after the screen lock, a 428 from a reveal route asks for the password once; the server then keeps this
 * phone unlocked for 5 minutes. [onUnlocked] runs after a good password; the typed text is dropped on close.
 */
@Composable
fun VaultPasswordDialog(api: VaultApi, onUnlocked: () -> Unit, onCancel: () -> Unit) {
    val scope = rememberCoroutineScope()
    var password by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { password = "" } }
    OutisDialog(
        onDismiss = onCancel,
        title = "Unlock Keys",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text(VAULT_UNLOCK_NOTE, style = MaterialTheme.typography.bodySmall)
                OutisTextField(
                    password, { password = it }, Modifier.fillMaxWidth(), label = "Account password",
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                    errorText = error,
                )
            }
        },
        confirmButton = {
            PrimaryButton("Unlock", enabled = password.isNotEmpty() && !busy, small = true, onClick = {
                busy = true
                scope.launch {
                    try {
                        api.unlock(password)
                        password = ""
                        onUnlocked()
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        error = e.userText()
                    }
                    busy = false
                }
            })
        },
        dismissButton = { GhostButton("Cancel", onClick = onCancel, small = true) },
    )
}

const val VAULT_UNLOCK_NOTE = "Type your account password to show or copy Keys values on this phone for the next few minutes."
