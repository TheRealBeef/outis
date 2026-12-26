package dev.outis.app.feature.vault

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull

/** A chat reveal card's payload `vault_reveal {id, entry, expires_in}` (src/trust/keyvault/store.py:515-528 `create_reveal`). */
data class VaultRevealRef(val id: String, val entry: String, val expiresInSec: Int, val kind: String = "key", val username: String? = null)

/** Pure text of the Vault cards in chat (static/js/trust/keyVault.js:678-738, static/js/chat/renderer.js:3752-3765). */
object VaultCardText {
    private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull

    /** The `vault_reveal` of a tool_output event (src/trust/keyvault/store.py:1354-1361; web chat/index.js:5341-5350), or null. */
    fun revealOf(event: JsonObject): VaultRevealRef? {
        val r = event["vault_reveal"] as? JsonObject ?: return null
        val id = r.str("id")?.takeIf { it.isNotEmpty() } ?: return null
        val entry = r.str("entry") ?: return null
        val ttl = (r["expires_in"] as? JsonPrimitive)?.doubleOrNull?.let { Math.round(it).toInt() } ?: 120
        return VaultRevealRef(id, entry, maxOf(1, ttl), r.str("kind") ?: "key", r.str("username")?.takeIf { it.isNotBlank() })
    }

    /** The `vault_proposal` of a tool_output event (`manage_vault propose`; no value in it), or null. */
    fun proposalOf(event: JsonObject): VaultProposal? {
        val p = event["vault_proposal"] as? JsonObject ?: return null
        return attempt { dev.outis.app.core.network.OutisJson.decodeFromJsonElement(VaultProposal.serializer(), p) }
            .getOrNull()?.takeIf { it.id.isNotEmpty() && it.name.isNotEmpty() }
    }

    fun proposalTitle(p: VaultProposal): String = "Save to Keys: ${p.name} (${VaultKinds.label(p.kind)})"

    fun proposalMeta(p: VaultProposal): String = listOfNotNull(
        p.username?.takeIf { it.isNotBlank() }?.let { "Username: $it" },
        "Hosts: " + p.hosts.joinToString(", ").ifEmpty { "any" },
        p.description?.takeIf { it.isNotBlank() },
    ).joinToString(" · ")

    const val STORED_NOTE = "Stored without asking (auto-store). Every use still asks you (or the reviewer). This chat still holds what was written; delete the chat to remove it."
    const val UNDONE = "Undone: the entry is in the Keys Trash (restorable 30 days)."

    /** Resolved line for a decided proposal, null while it waits. */
    fun proposalDone(st: VaultProposalState): String? = when (st.state) {
        "pending" -> null
        "approved" -> "Stored as ${st.name ?: "an entry"}. The agent can use it by name. This chat still holds what was written; delete the chat to remove it."
        "denied" -> "Denied; nothing was stored."
        "undone" -> UNDONE
        else -> "No longer waiting (decided elsewhere or expired)."
    }

    const val PROPOSAL_NOTE = "The assistant asked to store this. The value is held by the app and masked where it is shown. This chat still holds what was written; delete the chat to remove it."

    fun revealNote(ttlSec: Int): String =
        "The assistant asked to show you this entry. Reveal works once, within $ttlSec s; the value is not sent to the assistant or saved in the chat."

    const val EXPIRED = "This reveal card has expired; open Keys to see the value."
    const val ALREADY_SHOWN = "Shown. The link was used; open Keys to see the value again."
    const val HIDDEN = "Hidden. The link was used; open Keys to see the value again."
    fun shownNote(): String = "Hides in ${REVEAL_TTL_MS / 1000} s."

    /**
     * The Vault box of a tool approval card for a call that uses Vault entries (`vault`, `vault_hosts`,
     * src/tools/approvals.py:453-468, src/trust/keyvault/store.py:835-864): one line per entry, then the hosts the
     * command names. Null when the call names no entries. Words as chat/renderer.js:3759-3763.
     */
    fun approvalLines(ask: JsonObject): String? {
        val items = (ask["vault"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        if (items.isEmpty()) return null
        val tool = (ask["action"] as? JsonObject)?.str("tool")?.ifBlank { null } ?: "tool"
        val named = (ask["vault_hosts"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.takeIf { s -> s.isNotBlank() } }.orEmpty()
        val header = items.any { (it["header"] as? JsonPrimitive)?.contentOrNull == "true" }
        val lines = items.map { v ->
            val env = v.str("env").orEmpty()
            val isHeader = (v["header"] as? JsonPrimitive)?.contentOrNull == "true"
            val hosts = (v["hosts"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()
            "Keys entry ${v.str("entry").orEmpty()} as ${if (isHeader) "header $env" else "\$$env"} in $tool; allowed hosts: " +
                (if (hosts.isEmpty()) "any" else hosts.joinToString(", "))
        }
        val tail = if (named.isNotEmpty()) "${if (header) "The request goes to" else "The command names"}: ${named.joinToString(", ")}"
        else "The command names no host; read it below."
        return (lines + tail).joinToString("\n")
    }
}

private sealed interface CardReveal {
    data object Ready : CardReveal
    data object Busy : CardReveal
    class Shown(val value: String, val username: String?, val passphrase: String?) : CardReveal {
        override fun toString(): String = "Shown"
    }
    data class Note(val text: String) : CardReveal
}

/**
 * The chat's one-time reveal card for a Vault entry (web trust/keyVault.js `renderRevealCard`): Reveal claims the
 * link once (after the app's device confirmation, as the Vault window), the value shows for 30 s with Copy
 * (sensitive clipboard, cleared after 30 s) and Hide; Open Keys opens the entry. The value lives only in
 * this composable's state and is dropped on Hide, timeout or leaving.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun VaultRevealCard(api: OutisApi, ref: VaultRevealRef, onOpenVault: (String) -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val vault = remember(api) { VaultApi(api) }
    var expiresAt by remember(ref.id) { mutableStateOf(System.currentTimeMillis() + ref.expiresInSec * 1000L) }
    var state by remember(ref.id) { mutableStateOf<CardReveal>(CardReveal.Ready) }
    DisposableEffect(ref.id) { onDispose { state = CardReveal.Ready } }
    LaunchedEffect(ref.id) {
        val st = attempt { vault.revealStates(listOf(ref.id))[ref.id] }.getOrNull() ?: return@LaunchedEffect
        when (st.state) {
            "waiting" -> expiresAt = System.currentTimeMillis() + (st.secondsLeft ?: 0) * 1000L
            "shown" -> if (state == CardReveal.Ready) state = CardReveal.Note(VaultCardText.ALREADY_SHOWN)
            else -> if (state == CardReveal.Ready) state = CardReveal.Note(VaultCardText.EXPIRED)
        }
    }

    var askPassword by remember(ref.id) { mutableStateOf(false) }
    fun claim() {
        scope.launch {
            state = try {
                vault.claimReveal(ref.id).let { CardReveal.Shown(it.value, it.username ?: ref.username, it.passphrase) }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e.needsVaultUnlock()) { askPassword = true; CardReveal.Busy }
                else CardReveal.Note(e.userText().ifBlank { "The value could not be shown; open Keys." })
            }
        }
    }
    val unlock = rememberLauncherForActivityResult(VaultUnlockContract()) { r ->
        if (!r.ok) { state = CardReveal.Ready; return@rememberLauncherForActivityResult }
        claim()
    }
    if (askPassword) {
        VaultPasswordDialog(vault, onUnlocked = { askPassword = false; claim() },
            onCancel = { askPassword = false; state = CardReveal.Ready })
    }
    LaunchedEffect(state) {
        if (state is CardReveal.Shown) {
            delay(REVEAL_TTL_MS)
            state = CardReveal.Note(VaultCardText.HIDDEN)
        }
    }

    OutisCard(modifier, title = "Keys entry ${ref.entry} (${VaultKinds.label(ref.kind)})", icon = OutisIcons.Vault) {
        val note = when (val s = state) {
            CardReveal.Ready, CardReveal.Busy -> VaultCardText.revealNote(ref.expiresInSec)
            is CardReveal.Shown -> VaultCardText.shownNote()
            is CardReveal.Note -> s.text
        }
        Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        val user = (state as? CardReveal.Shown)?.username ?: ref.username
        user?.let { u ->
            FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("Username: $u", style = MaterialTheme.typography.bodySmall)
                GhostButton("Copy username", onClick = {
                    val cm = context.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                    cm.setPrimaryClip(android.content.ClipData.newPlainText("Username", u))
                }, small = true)
            }
        }
        (state as? CardReveal.Shown)?.let { s ->
            Text(
                s.value,
                Modifier.fillMaxWidth().padding(top = Space.sm).background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                style = MaterialTheme.typography.bodySmall,
                fontFamily = FontFamily.Monospace,
            )
        }
        FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            when (val s = state) {
                CardReveal.Ready, CardReveal.Busy -> PrimaryButton("Reveal", onClick = {
                    if (System.currentTimeMillis() > expiresAt) {
                        state = CardReveal.Note(VaultCardText.EXPIRED)
                    } else {
                        state = CardReveal.Busy
                        unlock.launch(ref.entry)
                    }
                }, enabled = s == CardReveal.Ready, small = true)
                is CardReveal.Shown -> {
                    GhostButton("Copy ${VaultKinds.valueLabel(ref.kind).lowercase()}", onClick = { copySensitive(context, s.value) }, small = true)
                    s.passphrase?.let { p -> GhostButton("Copy passphrase", onClick = { copySensitive(context, p) }, small = true) }
                    GhostButton("Hide", onClick = { state = CardReveal.Note(VaultCardText.HIDDEN) }, small = true)
                }
                is CardReveal.Note -> Unit
            }
            GhostButton("Open Keys", onClick = { onOpenVault(ref.entry) }, small = true)
        }
    }
}

/**
 * The chat card for `manage_vault propose` (web trust/keyVault.js `renderProposalCard`): Approve stores it,
 * Deny drops it, Edit opens the Vault's Proposed tab. The card never holds the value.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun VaultProposalCard(api: OutisApi, proposal: VaultProposal, onOpenVault: () -> Unit, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    val vault = remember(api) { VaultApi(api) }
    var note by remember(proposal.id) { mutableStateOf<String?>(null) }
    var busy by remember(proposal.id) { mutableStateOf(false) }
    var done by remember(proposal.id) { mutableStateOf(false) }
    var stored by remember(proposal.id) { mutableStateOf(proposal.stored) }
    LaunchedEffect(proposal.id) {
        val st = attempt { vault.proposalStates(listOf(proposal.id))[proposal.id] }.getOrNull() ?: return@LaunchedEffect
        if (st.state == "approved" && st.auto == true) { stored = st.name ?: stored; return@LaunchedEffect }
        stored = null
        VaultCardText.proposalDone(st)?.let { note = it; done = true }
    }
    stored?.let { name ->
        OutisCard(modifier, title = "Stored in Vault: $name", icon = OutisIcons.Vault) {
            Text(note ?: VaultCardText.STORED_NOTE, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            if (!done) FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Undo", enabled = !busy, small = true, onClick = {
                    busy = true
                    scope.launch {
                        note = try { vault.delete(name); done = true; VaultCardText.UNDONE } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { e.userText() }
                        busy = false
                    }
                })
                GhostButton("Edit", onClick = onOpenVault, small = true)
            }
        }
        return
    }
    fun decide(approve: Boolean) {
        busy = true
        scope.launch {
            note = try {
                val text = if (approve) "Stored as ${vault.approveProposal(proposal.id)?.name ?: proposal.name}. The agent can use it by name. This chat still holds what was written; delete the chat to remove it."
                else { vault.denyProposal(proposal.id); "Denied; nothing was stored." }
                done = true
                text
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                e.userText()
            }
            busy = false
        }
    }
    OutisCard(modifier, title = VaultCardText.proposalTitle(proposal), icon = OutisIcons.Vault) {
        Text(VaultCardText.proposalMeta(proposal), style = MaterialTheme.typography.bodySmall)
        Text(note ?: VaultCardText.PROPOSAL_NOTE, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (!done) {
                PrimaryButton("Approve", onClick = { decide(true) }, enabled = !busy, small = true)
                GhostButton("Edit", onClick = onOpenVault, small = true)
                GhostButton("Deny", onClick = { decide(false) }, enabled = !busy, small = true)
            }
        }
    }
}
