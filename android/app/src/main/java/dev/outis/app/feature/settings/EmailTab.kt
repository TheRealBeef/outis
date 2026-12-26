package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.feature.email.EmailAccount
import dev.outis.app.feature.email.EmailApi
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/**
 * Settings > Email above the schema rows (index.html:2542-2585): the default account ("Set the default email and
 * choose which settings apply here", shown with more than one enabled account), Mail accounts (the account form:
 * server details, Google OAuth, Remove), Email Preferences (per account, in Email settings) and Email automations.
 * Writing style, translate language and the urgent-mail rule are the schema rows below; whether agent mail waits
 * for your OK (`agent_email_confirm`) is on Settings > Security.
 */
internal fun LazyListScope.emailTabCards(container: AppContainer, snack: SnackbarHostState, openFeature: (String, String?) -> Unit) {
    item(key = "e:mail") { EmailTabCards(container, snack, openFeature) }
}

@Composable
private fun EmailTabCards(container: AppContainer, snack: SnackbarHostState, openFeature: (String, String?) -> Unit) {
    val api = remember { EmailApi(container.api) }
    val scope = rememberCoroutineScope()
    val load = dev.outis.app.core.ui.components.rememberLoad { api.accounts().accounts }
    val error = load.error
    val wizard by dev.outis.app.feature.wizards.Wizards.request.collectAsState()
    var wizardWasOpen by remember { mutableStateOf(false) }
    LaunchedEffect(wizard) { if (wizard != null) wizardWasOpen = true else if (wizardWasOpen) { wizardWasOpen = false; load.reload(quiet = true) } }
    androidx.lifecycle.compose.LifecycleResumeEffect(Unit) { load.reload(quiet = true); onPauseOrDispose { } }

    val list = load.data
    val enabled = list.orEmpty().filter { it.enabled }
    if (enabled.size > 1) {
        CardGroup("Email Settings", footer = "Set the default email and choose which settings apply here: Email Preferences opens with the account to edit.") {
            enabled.forEachIndexed { i, a ->
                RadioRow(a.label + if (a.address.isNotBlank() && a.address != a.label) " · ${a.address}" else "", a.isDefault, {
                    if (!a.isDefault) scope.launch {
                        attempt { api.setDefaultAccount(a.id) }
                            .onSuccess { load.data = list?.map { it.copy(isDefault = it.id == a.id) }; snack.showSnackbar("${a.label} is the default account") }
                            .onFailure { snack.showSnackbar(it.userText()) }
                    }
                }, divider = i < enabled.size - 1)
            }
        }
    }
    CardGroup("Mail accounts", count = list?.size?.takeIf { it > 0 }, footer = "Server details, OAuth and removing an account: the account form.", action = {
        LinkButton("Add account", onClick = { dev.outis.app.feature.wizards.Wizards.open("email_account") })
    }) {
        when {
            list == null && error != null -> ErrorState(error, { load.reload() })
            list == null -> LoadingState()
            list.isEmpty() -> ListRow("No mail account yet.", subtitle = "Add one: Gmail, Fastmail, iCloud, Outlook or any IMAP server.", chevron = true,
                onClick = { dev.outis.app.feature.wizards.Wizards.open("email_account") })
            else -> list.forEachIndexed { i, a ->
                val check = (a.lastCheck as? JsonObject)?.let { o ->
                    when ((o["ok"] as? JsonPrimitive)?.booleanOrNull) {
                        true -> "connected"
                        false -> "Not connected: " + ((o["error"] as? JsonPrimitive)?.contentOrNull?.ifBlank { null } ?: "connection failed")
                        null -> null
                    }
                }
                ListRow(a.label + if (a.isDefault) " (default)" else "",
                    subtitle = listOfNotNull(a.address.ifBlank { a.imapHost }.ifBlank { null }, "Google OAuth".takeIf { a.oauthProvider == "google" },
                        if (a.enabled) check else "disabled").joinToString(" · ").ifBlank { null },
                    chevron = true, divider = i < list.size - 1, onClick = { openFeature("email", "accounts/${a.id}") })
            }
        }
    }
    CardGroup("Email Preferences") {
        ListRow("Email settings", subtitle = "Writing style, display, cleanup, Auto Reply, rules and Scheduled, per account.", chevron = true,
            onClick = { openFeature("email", "settings") })
    }
    CardGroup("Email automations", footer = "Manage email automations in Automations.") {
        ListRow("Open Automations", chevron = true, divider = true, onClick = { openFeature("automations", null) })
        ListRow("New rule (guided)", subtitle = "Which mail, then what happens", chevron = true, onClick = { dev.outis.app.feature.wizards.Wizards.open("email_rule") })
    }
}
