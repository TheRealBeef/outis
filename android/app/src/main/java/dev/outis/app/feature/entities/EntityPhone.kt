package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** One phone password (`_token_row`, src/entities/carddav.py). */
@Serializable
data class PhoneToken(
    val id: String = "",
    val name: String = "",
    @SerialName("token_prefix") val tokenPrefix: String = "",
    @SerialName("is_active") val isActive: Boolean = true,
    @SerialName("last_used_at") val lastUsedAt: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
)

@Serializable
private data class PhoneTokens(val tokens: List<PhoneToken> = emptyList())

/** `POST /api/entities/phone-passwords` result: the raw token, shown once (src/entities/carddav.py:177). */
@Serializable
data class MintedToken(val id: String = "", val name: String = "", val token: String = "", @SerialName("token_prefix") val tokenPrefix: String = "")

/** Phone passwords: own contacts-only tokens (src/entities/routes.py:106-125; web entities/api.js:66-70). */
class PhonePasswordsApi(private val api: OutisApi) {
    suspend fun list(): List<PhoneToken> =
        api.get("/api/entities/phone-passwords").decode(PhoneTokens.serializer()).tokens

    suspend fun mint(name: String): MintedToken =
        api.postJson("/api/entities/phone-passwords", buildJsonObject { put("name", name) }).decode(MintedToken.serializer())

    /** [state] = revoke / restore / delete (delete: revoked ones only). */
    suspend fun setState(id: String, state: String) { api.postJson("/api/entities/phone-passwords/${java.net.URLEncoder.encode(id, "UTF-8")}/$state") }
}

/** The web's "used <date>" / "never used" / "revoked" line (entities/index.js:625). */
fun phoneTokenState(t: PhoneToken): String = when {
    !t.isActive -> "revoked"
    !t.lastUsedAt.isNullOrBlank() -> "used " + DateText.isoDate(t.lastUsedAt, t.lastUsedAt.take(10))
    else -> "never used"
}

/** The CardDAV address (`carddavUrl`, entities/api.js:66; CARDDAV_ROOT in src/constants.py). */
fun carddavUrl(serverUrl: String): String = serverUrl.trimEnd('/') + "/carddav/"

private const val PHONE_DELETE_UNDO_MS = 6000L

/**
 * Phone contacts (CardDAV)… (entities/index.js:607-690): the address, New phone password (shown once, Copy), the list with
 * last use, Revoke (Undo) / Restore, and Delete for revoked ones (held back behind a 6 s Undo, as the web).
 * On Android a CardDAV client (e.g. DAVx5) adds the account: this address, any user name, the phone password.
 */
@Composable
fun PhoneContactsSheet(api: OutisApi, serverUrl: String, onDismiss: () -> Unit, notify: (String, (suspend () -> Unit)?) -> Unit) {
    val phone = remember { PhonePasswordsApi(api) }
    val scope = rememberCoroutineScope()
    val clip = LocalClipboardManager.current
    var fresh by remember { mutableStateOf<MintedToken?>(null) }
    var naming by remember { mutableStateOf(false) }
    var revokedOpen by remember { mutableStateOf(false) }
    val pendingDelete = remember { mutableStateOf(setOf<String>()) }
    val url = carddavUrl(serverUrl)

    val load = dev.outis.app.core.ui.components.rememberLoad { phone.list() }
    val tokens = load.data
    val error = load.error
    fun change(t: PhoneToken, state: String) {
        scope.launch {
            try {
                phone.setState(t.id, state)
                if (state == "revoke") notify("Phone password revoked") { phone.setState(t.id, "restore"); load.reload() }
                load.reload()
            } catch (e: Exception) { notify(e.userText(), null) }
        }
    }
    fun delete(t: PhoneToken) {
        pendingDelete.value = pendingDelete.value + t.id
        notify("Phone password deleted") { pendingDelete.value = pendingDelete.value - t.id }
        scope.launch {
            delay(PHONE_DELETE_UNDO_MS)
            if (t.id in pendingDelete.value) {
                attempt { phone.setState(t.id, "delete") }.onFailure { notify(it.userText(), null) }
                pendingDelete.value = pendingDelete.value - t.id
                load.reload()
            }
        }
    }

    OutisSheet(onDismiss = onDismiss, title = "Phone contacts (CardDAV)", icon = EntityIcons.Phone, closeButton = true) {
        Text("Read-only address book of your people. On the phone add a CardDAV account: this address, any user name, a phone password as password.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(start = Space.gutter, end = Space.gutter, top = Space.md))
        CopyLine(url) { clip.setText(AnnotatedString(url)); notify("Copied", null) }
        fresh?.let { f ->
            Text("New password, shown once:", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
            CopyLine(f.token) { clip.setText(AnnotatedString(f.token)); notify("Copied", null) }
        }
        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
            PrimaryButton("New phone password", { naming = true }, small = true)
        }
        val list = tokens
        when {
            error != null && list == null -> ErrorState(error, onRetry = { load.reload() })
            list == null -> LoadingState()
            else -> {
                val active = list.filter { it.isActive }
                val revoked = list.filter { !it.isActive && it.id !in pendingDelete.value }
                if (active.isEmpty() && revoked.isEmpty()) EmptyState("No phone passwords yet.")
                if (active.isNotEmpty()) CardGroup("Phone passwords", count = active.size) {
                    active.forEachIndexed { i, t ->
                        ListRow("${t.name} · ${t.tokenPrefix}…", subtitle = phoneTokenState(t), divider = i < active.lastIndex,
                            trailing = { GhostButton("Revoke", { revokedOpen = true; change(t, "revoke") }, small = true) })
                    }
                }
                if (revoked.isNotEmpty()) {
                    CollapsibleSectionHeader("Revoked (${revoked.size})", expanded = revokedOpen, onToggle = { revokedOpen = !revokedOpen })
                    if (revokedOpen) OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.xs)) {
                        revoked.forEachIndexed { i, t ->
                            ListRow("${t.name} · ${t.tokenPrefix}…", subtitle = phoneTokenState(t), divider = i < revoked.lastIndex,
                                trailing = {
                                    Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                                        GhostButton("Restore", { change(t, "restore") }, small = true)
                                        DangerButton("Delete", { delete(t) }, small = true)
                                    }
                                })
                        }
                    }
                }
            }
        }
    }
    if (naming) {
        var name by remember { mutableStateOf("Phone") }
        OutisDialog(
            onDismiss = { naming = false },
            title = "New phone password",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text("Name it after the phone (shown in the list).")
                    OutisTextField(name, { name = it }, modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = {
                PrimaryButton("Make", {
                    naming = false
                    scope.launch {
                        try { fresh = phone.mint(name); load.reload() } catch (e: Exception) { notify(e.userText(), null) }
                    }
                }, small = true)
            },
            dismissButton = { GhostButton("Cancel", { naming = false }, small = true) },
        )
    }
}

@Composable
private fun CopyLine(text: String, onCopy: () -> Unit) {
    OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            SelectionContainer(Modifier.weight(1f)) { Text(text, style = OutisText.meta, color = MaterialTheme.colorScheme.onSurface) }
            GhostButton("Copy", onCopy, small = true)
        }
    }
}
