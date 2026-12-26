package dev.outis.app.feature.machines

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch


/** Live online dot of [machine]; nothing for a non-admin. */
@Composable
fun OnlineDot(container: AppContainer, machine: String, modifier: Modifier = Modifier) {
    val api = remember(container) { MachinesApi(container.api) }
    val gen = MachineStatusCache.generation.intValue
    var st by remember(machine) { mutableStateOf<MachineStatus?>(null) }
    var read by remember(machine) { mutableStateOf(false) }
    LaunchedEffect(machine, gen) {
        while (true) {
            st = try { api.statuses()[machine] } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (_: Exception) { null }
            read = true
            delay(60_000)
        }
    }
    if (MachineStatusCache.denied) return
    val c = MaterialTheme.colorScheme
    val color = when (st?.state) { "online" -> c.success; "offline" -> c.error; else -> c.muted }
    val label = "$machine: " + MachineStateParse.statusWord(st) + (st?.checkedAt?.takeIf { it.isNotEmpty() }?.let { " · checked ${dev.outis.app.core.ui.RelTime.of(it)}" } ?: "")
    Box(modifier.size(7.dp).background(if (read) color else c.muted.copy(alpha = 0.4f), CircleShape)
        .semantics { contentDescription = label }.testTag("online-$machine"))
}

/** Wake-on-LAN button; shows only while [machine] is offline and has a MAC (status `can_wake`). */
@Composable
fun WakeButton(container: AppContainer, machine: String, always: Boolean = false, notify: (String) -> Unit) {
    val api = remember(container) { MachinesApi(container.api) }
    val scope = rememberCoroutineScope()
    val gen = MachineStatusCache.generation.intValue
    var st by remember(machine) { mutableStateOf<MachineStatus?>(null) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(machine, gen) { st = try { api.statuses()[machine] } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (_: Exception) { null } }
    val s = st
    if (MachineStatusCache.denied || (!always && (s == null || s.state != "offline" || !s.canWake))) return
    GhostButton("Wake", small = true, enabled = !busy, onClick = {
        busy = true
        scope.launch {
            try {
                val via = api.wake(machine)
                notify("Wake packet sent to $machine (${if (via == "host") "from the Run on host machine" else "from Outis"}). It shows online once it is up.")
                delay(20_000)
                MachineStatusCache.bump()
            } catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: Exception) { notify(e.userText("Not sent")) }
            finally { busy = false }
        }
    })
}

/** Git state chip of one repo (warn tone when unreadable). */
@Composable
fun GitChip(st: GitState) {
    Badge(MachineStateParse.gitChip(st), tone = if (st.ok) BadgeTone.Neutral else BadgeTone.Warn)
}

/** "Run <action>" (asks first): capture shows exit code + output; tmux shows the attach line and Stop while running. */
@Composable
fun ActionButton(container: AppContainer, a: RunAction, notify: (String) -> Unit) {
    val api = remember(container) { MachinesApi(container.api) }
    val scope = rememberCoroutineScope()
    var running by remember(a.machine, a.action) { mutableStateOf(a.running) }
    var busy by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<ActionResult?>(null) }
    val c = MaterialTheme.colorScheme
    Row(Modifier.testTag("action-${a.machine}-${a.action}"), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        if (a.mode == "tmux") Box(Modifier.size(7.dp).background(if (running) c.success else c.muted, CircleShape))
        if (a.mode == "tmux" && running) {
            Text(a.action, style = MaterialTheme.typography.bodySmall)
            GhostButton("Stop", small = true, enabled = !busy, onClick = { confirm = "stop" })
        } else GhostButton(if (busy) "Running…" else "Run ${a.action}", small = true, enabled = !busy, onClick = { confirm = "run" })
    }
    when (confirm) {
        "run" -> ConfirmDialog("Run action", "Run ${a.action} on ${a.machine}? It runs the commands stored for it in that machine's guard file.",
            "Run", onDismiss = { confirm = null }, onConfirm = {
                confirm = null
                busy = true
                scope.launch {
                    try {
                        val r = api.runAction(a.machine, a.action)
                        if (r.mode == "tmux") {
                            running = true
                            notify(if (r.already) "${a.action} is already running on ${a.machine}" else "Started on ${a.machine}: ${r.attach}")
                        } else result = r
                    } catch (e: kotlinx.coroutines.CancellationException) { throw e }
                    catch (e: Exception) { notify(e.userText("Not run")) }
                    finally { busy = false }
                }
            })
        "stop" -> ConfirmDialog("Stop action", "Stop ${a.action} on ${a.machine}?", "Stop", danger = true,
            onDismiss = { confirm = null }, onConfirm = {
                confirm = null
                busy = true
                scope.launch {
                    try { api.stopAction(a.machine, a.action); running = false }
                    catch (e: kotlinx.coroutines.CancellationException) { throw e }
                    catch (e: Exception) { notify(e.userText("Not stopped")) }
                    finally { busy = false }
                }
            })
    }
    result?.let { r ->
        OutisDialog(onDismiss = { result = null }, title = "Ran ${r.action}",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text(MachineStateParse.runHead(a.machine, r), style = MaterialTheme.typography.bodySmall, color = c.muted)
                    Text((if (r.outputCut) "[earlier output cut]\n" else "") + r.output.ifEmpty { "(no output)" },
                        Modifier.horizontalScroll(rememberScrollState()), style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                }
            },
            confirmButton = { PrimaryButton("Close", { result = null }, small = true) })
    }
}
