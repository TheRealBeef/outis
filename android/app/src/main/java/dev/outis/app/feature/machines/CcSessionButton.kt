package dev.outis.app.feature.machines

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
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
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import kotlinx.coroutines.launch

/**
 * MACHINES interface (Android): the Claude Code session button of a project location (web
 * static/js/machines/ccButton.js `ccSessionButton`). Status dot + Start or Stop + Push commands.
 * [cwd] / [commands] = the location's `path` and `claude_code.commands`; Push shows only with both.
 * Admin only on the server: a 403 hides the whole button.
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun CcSessionButton(
    container: AppContainer,
    machine: String,
    session: String,
    cwd: String? = null,
    commands: List<String> = emptyList(),
    modifier: Modifier = Modifier,
) {
    val api = remember(container) { MachinesApi(container.api) }
    val scope = rememberCoroutineScope()
    var state by remember(machine, session) { mutableStateOf("checking") }
    var line by remember(machine, session) { mutableStateOf("Claude Code: checking…") }
    var allowPush by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<String?>(null) }
    val gen = CcSessionCache.generation.intValue
    val canPush = !cwd.isNullOrBlank() && commands.isNotEmpty()

    LaunchedEffect(machine, session, gen) {
        try {
            val s = api.sessions(machine)
            allowPush = s.allowPush
            when (val running = s.running[session]) {
                null -> { state = "missing"; line = "Not set up on $machine" + if (canPush && s.allowPush) " (Push commands)" else "" }
                true -> { state = "running"; line = "Running on $machine: tmux attach -t $session" }
                else -> { state = "stopped"; line = "Stopped on $machine" }
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            if ((e as? ApiException)?.status == 403) state = "hidden"
            else { state = "error"; line = e.userText("Could not reach $machine") }
        }
    }
    if (state == "hidden") return

    fun act(verb: String) {
        busy = true
        scope.launch {
            try {
                val r = when (verb) {
                    "start" -> api.start(machine, session)
                    "stop" -> api.stop(machine, session)
                    else -> api.push(machine, session, cwd.orEmpty(), commands)
                }
                if (verb == "start" && r["already"] == null) line = "Started on $machine: tmux attach -t $session"
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                state = "error"; line = e.userText("$verb failed")
            } finally {
                busy = false
            }
        }
    }

    val c = MaterialTheme.colorScheme
    Column(modifier.testTag("cc-session-$machine-$session"), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            val dot = when (state) { "running" -> c.success; "error" -> c.error; else -> c.muted }
            Box(Modifier.size(7.dp).background(dot, CircleShape))
            Text(line, style = MaterialTheme.typography.bodySmall, color = if (state == "error") c.error else c.muted)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            if (state == "running") GhostButton("Stop", onClick = { confirm = "stop" }, enabled = !busy, small = true)
            else GhostButton("Start", onClick = { act("start") }, enabled = !busy && state != "checking", small = true)
            if (canPush) GhostButton("Push commands", onClick = { confirm = "push" }, enabled = !busy, small = true)
        }
    }
    when (confirm) {
        "stop" -> ConfirmDialog("Stop Claude Code", "Stop the Claude Code session $session on $machine? Unsaved work in it is lost.",
            "Stop", danger = true, onDismiss = { confirm = null }, onConfirm = { act("stop") })
        "push" -> ConfirmDialog("Push commands",
            "Save session $session on $machine? Folder: ${cwd.orEmpty()}. Commands: ${commands.joinToString(" && ")}. Start runs exactly these on $machine." +
                if (!allowPush) " The machine has pushes off (allow_push false), so it will refuse." else "",
            "Push", onDismiss = { confirm = null }, onConfirm = { act("push") })
    }
}
