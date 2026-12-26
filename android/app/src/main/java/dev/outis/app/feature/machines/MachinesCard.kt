package dev.outis.app.feature.machines

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch

/** Settings keys this card draws instead of the generic row (web cardDefs.js `integrations.machines`). */
val MACHINES_KEYS = setOf("machines")

/** Settings > Integrations > Machines (web static/js/machines/settingsCard.js): the machines, Add / Edit /
 * Remove, host key (fingerprint shown, trusted only on the button) and Check guard. Admin only. */
@Composable
fun MachinesCard(container: AppContainer) {
    val api = remember(container) { MachinesApi(container.api) }
    var rows by remember { mutableStateOf<List<Machine>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var editing by remember { mutableStateOf<Machine?>(null) }
    var adding by remember { mutableStateOf(false) }
    var open by remember { mutableStateOf<Machine?>(null) }
    LaunchedEffect(reload) {
        try { rows = api.list(); error = null }
        catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (e: Exception) { error = if ((e as? ApiException)?.status == 403) "Admin access is required." else e.userText("Could not load the machines.") }
    }
    CardGroup("Machines", count = rows?.size, modifier = Modifier.testTag("machines-card"),
        footer = "The PCs and servers your projects live on. A machine with an SSH target and a Keys entry (SSH key) gets Claude Code Start / Stop / Push; its key may only run the Outis guard there (Manual > Machines).") {
        val list = rows
        when {
            error != null -> Banner(error!!, tone = BannerTone.Error, modifier = Modifier.padding(Space.md))
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("No machines yet.")
            else -> list.forEachIndexed { i, m ->
                val hk = if (m.sshTarget.isEmpty()) "" else if (m.hostKeys.isEmpty()) " · host key not trusted" else " · host key trusted"
                ListRow(m.name + if (m.runOnHost) " (Run on host)" else "", subtitle = m.sshLine + hk,
                    meta = MachinesParse.KINDS.firstOrNull { it.first == m.kind }?.second ?: m.kind,
                    leading = { OnlineDot(container, m.name) },
                    chevron = true, divider = i < list.size - 1, onClick = { open = m })
            }
        }
        Column(Modifier.padding(horizontal = Space.md, vertical = Space.sm)) {
            GhostButton("Add machine", onClick = { adding = true }, small = true)
        }
    }
    if (adding || editing != null) {
        MachineForm(editing, api, onDismiss = { adding = false; editing = null }) { adding = false; editing = null; reload++ }
    }
    open?.let { m ->
        MachineSheet(container, m, api, onDismiss = { open = null }, onEdit = { open = null; editing = m }, onChanged = { reload++ })
    }
}

@Composable
private fun MachineForm(m: Machine?, api: MachinesApi, onDismiss: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf(m?.name.orEmpty()) }
    var kind by remember { mutableStateOf(m?.kind ?: "desktop") }
    var target by remember { mutableStateOf(m?.sshTarget.orEmpty()) }
    var port by remember { mutableStateOf(m?.port?.takeIf { it > 0 }?.toString().orEmpty()) }
    var key by remember { mutableStateOf(m?.key.orEmpty()) }
    var notes by remember { mutableStateOf(m?.notes.orEmpty()) }
    var mac by remember { mutableStateOf(m?.mac.orEmpty()) }
    var bcast by remember { mutableStateOf(m?.wolBroadcast.orEmpty()) }
    var via by remember { mutableStateOf(m?.wolVia ?: "auto") }
    var onHost by remember { mutableStateOf(m?.runOnHost == true) }
    var err by remember { mutableStateOf<String?>(null) }
    var working by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = if (m == null) "Add machine" else "Edit ${m.name}", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            err?.let { Banner(it, tone = BannerTone.Error) }
            OutisTextField(name, { name = it }, label = "Name", placeholder = "desktop", modifier = Modifier.fillMaxWidth())
            PillRow(contentPadding = PaddingValues()) {
                MachinesParse.KINDS.forEach { (v, l) -> Pill(l, selected = kind == v, onClick = { kind = v }) }
            }
            OutisTextField(target, { target = it }, label = "SSH target", placeholder = "user@host (empty = no SSH)", modifier = Modifier.fillMaxWidth())
            OutisTextField(port, { port = it.filter(Char::isDigit).take(5) }, label = "Port", placeholder = "22",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
            OutisTextField(key, { key = it }, label = "Keys entry", placeholder = "Keys entry (kind SSH key)", modifier = Modifier.fillMaxWidth())
            OutisTextField(notes, { notes = it }, label = "Notes", singleLine = false, minLines = 2, modifier = Modifier.fillMaxWidth())
            SwitchRow("Run on host", onHost, { onHost = it },
                subtitle = "This is the machine \"Run on host\" reaches: its project folders get git state over that SSH.")
            OutisTextField(mac, { mac = it }, label = "MAC address", placeholder = "aa:bb:cc:dd:ee:ff (empty = no Wake)", modifier = Modifier.fillMaxWidth())
            OutisTextField(bcast, { bcast = it }, label = "Wake broadcast", placeholder = "255.255.255.255 or your LAN's .255 address",
                modifier = Modifier.fillMaxWidth())
            Text("Wake sent from", style = MaterialTheme.typography.labelMedium)
            PillRow(contentPadding = PaddingValues()) {
                MachinesParse.WOL_VIA.forEach { (v, l) -> Pill(l, selected = via == v, onClick = { via = v }) }
            }
            Text("Wake needs Wake-on-LAN on in the machine's firmware / network card. Automatic sends from Outis when it runs on host networking, else from the Run on host machine.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            PrimaryButton("Save", loading = working, small = true, enabled = !working && name.isNotBlank(), onClick = {
                working = true
                scope.launch {
                    try {
                        api.save(MachinesParse.row(name, kind, target, port.toIntOrNull() ?: 0, key, notes, m?.name, mac, bcast, via, onHost))
                        onDone()
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        err = e.userText("Not saved")
                    } finally {
                        working = false
                    }
                }
            })
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun MachineSheet(container: AppContainer, m: Machine, api: MachinesApi, onDismiss: () -> Unit, onEdit: () -> Unit, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    var keys by remember { mutableStateOf<List<HostKey>?>(null) }
    var note by remember { mutableStateOf<String?>(null) }
    var noteError by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf(false) }
    fun perform(block: suspend () -> String) {
        busy = true
        scope.launch {
            try { note = block(); noteError = false }
            catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: Exception) { note = e.userText("Failed"); noteError = true }
            finally { busy = false }
        }
    }
    OutisSheet(onDismiss = onDismiss, title = m.name, subtitle = m.sshLine, closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OnlineDot(container, m.name)
                Text(m.name, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                if (m.mac.isNotEmpty()) WakeButton(container, m.name, always = true) { note = it; noteError = false }
            }
            if (m.notes.isNotBlank()) Text(m.notes, style = MaterialTheme.typography.bodyMedium)
            note?.let { Banner(it, tone = if (noteError) BannerTone.Error else BannerTone.Info) }
            if (m.sshTarget.isNotEmpty()) {
                Text(if (m.hostKeys.isEmpty()) "Host key: not trusted" else "Host key: " + m.hostKeys.joinToString { "${it.type} ${it.fingerprint}" },
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
            keys?.let { list ->
                Text("Compare before trusting: on ${m.name} run ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub (or the ecdsa / rsa file). Trust only a fingerprint that matches exactly.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                list.forEach { k ->
                    Text("${k.type} ${k.fingerprint}" + if (k.trusted) " (trusted)" else "", style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                    if (!k.trusted) GhostButton("Trust this host key", small = true, enabled = !busy, onClick = {
                        perform { api.trustHostKey(m.name, listOf(k.fingerprint)); keys = null; onChanged(); "Host key of ${m.name} trusted." }
                    })
                }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                GhostButton(if (details) "Hide details" else "Details", small = true, onClick = { details = !details })
                GhostButton("Edit", small = true, onClick = onEdit)
                if (m.sshTarget.isNotEmpty()) GhostButton("Host key", small = true, enabled = !busy, onClick = {
                    perform { keys = api.scanHostKey(m.name); "Compare the fingerprint below with the machine's." }
                })
                if (m.sshTarget.isNotEmpty() && m.hostKeys.isNotEmpty()) GhostButton("Forget trusted key", small = true, enabled = !busy, onClick = {
                    perform { api.forgetHostKey(m.name); onChanged(); "Trusted host key forgotten." }
                })
                if (m.sshTarget.isNotEmpty() && m.key.isNotEmpty()) GhostButton("Check guard", small = true, enabled = !busy, onClick = {
                    perform {
                        val s = api.sessions(m.name, fresh = true)
                        val names = s.running.entries.joinToString { it.key + if (it.value) " (running)" else "" }
                        "The guard answered. Sessions: ${names.ifEmpty { "none yet" }}. Push commands: ${if (s.allowPush) "allowed" else "off (allow_push false)"}."
                    }
                })
                GhostButton("Remove", small = true, onClick = { removing = true })
            }
            if (details) MachineDetails(container, m) { note = it; noteError = false }
        }
    }
    if (removing) ConfirmDialog("Remove machine", "Remove ${m.name}? Its trusted host key is forgotten; project locations that name it keep the name.",
        "Remove", danger = true, onDismiss = { removing = false }, onConfirm = {
            scope.launch {
                try { api.remove(m.name); onChanged(); onDismiss() }
                catch (e: kotlinx.coroutines.CancellationException) { throw e }
                catch (e: Exception) { note = e.userText("Not removed"); noteError = true }
            }
        })
}

/** Details (web settingsCard.js `card`): git state of the machine's repos, then the guard file's run actions. */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun MachineDetails(container: AppContainer, m: Machine, notify: (String) -> Unit) {
    val api = remember(container) { MachinesApi(container.api) }
    var git by remember(m.name) { mutableStateOf<MachineGit?>(null) }
    var gitErr by remember(m.name) { mutableStateOf<String?>(null) }
    var refresh by remember(m.name) { mutableStateOf("stale") }
    var gitBump by remember(m.name) { mutableIntStateOf(0) }
    var acts by remember(m.name) { mutableStateOf<MachineActions?>(null) }
    var actsErr by remember(m.name) { mutableStateOf<String?>(null) }
    val muted = MaterialTheme.colorScheme.muted
    LaunchedEffect(m.name, gitBump) {
        git = null; gitErr = null
        try { git = api.git(m.name, refresh) }
        catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (e: Exception) { gitErr = e.userText("Could not read the git state.") }
    }
    LaunchedEffect(m.name) {
        if (m.sshTarget.isEmpty() || m.key.isEmpty()) return@LaunchedEffect
        try { acts = api.actions(m.name) }
        catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (e: Exception) { actsErr = e.userText("The guard did not answer.") }
    }
    Column(Modifier.testTag("machine-details-${m.name}"), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text("Repositories", style = MaterialTheme.typography.labelLarge)
        val g = git
        when {
            gitErr != null -> Text(gitErr!!, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            g == null -> Text("Reading git state…", style = MaterialTheme.typography.bodySmall, color = muted)
            g.state == "off" || g.state == "offline" -> Text(g.message.ifEmpty { "Git state is off on this machine." }, style = MaterialTheme.typography.bodySmall, color = muted)
            g.state == "error" -> Text(g.message.ifEmpty { "Could not read the git state." }, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            g.repos.isEmpty() -> Text(if (g.source == "host") "No project location on this machine yet." else "The guard file names no folders (sessions or repos).",
                style = MaterialTheme.typography.bodySmall, color = muted)
            else -> g.repos.forEach { r ->
                Column(verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                    Text(if (r.name.isNotEmpty()) "${r.name}  ${r.path}" else r.path, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                    GitChip(r)
                }
            }
        }
        GhostButton("Read git state again", small = true, enabled = g != null || gitErr != null, onClick = { refresh = "force"; gitBump++ })
        Text("Actions", style = MaterialTheme.typography.labelLarge)
        val a = acts
        when {
            m.sshTarget.isEmpty() || m.key.isEmpty() -> Text("Actions live in the guard file of a machine with SSH.", style = MaterialTheme.typography.bodySmall, color = muted)
            actsErr != null -> Text(actsErr!!, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            a == null -> Text("Asking the guard…", style = MaterialTheme.typography.bodySmall, color = muted)
            a.actions.isEmpty() -> Text("No actions in the guard file yet (Manual > Machines).", style = MaterialTheme.typography.bodySmall, color = muted)
            else -> FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                a.actions.forEach { ActionButton(container, it, notify) }
            }
        }
    }
}
