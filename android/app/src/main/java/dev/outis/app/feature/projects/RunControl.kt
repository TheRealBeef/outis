package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable


/** The run's one action. kind: pause | resume | start | answer | restart; tab (answer): work | review. */
@Serializable
data class RunAction(val kind: String = "", val label: String = "", val question: String? = null, val tab: String? = null)

/** state: running | sleeping | paused | waiting | ended; label / detail / action labels are server text. */
@Serializable
data class RunControl(
    val state: String = "",
    val reason: String = "",
    val label: String = "",
    val detail: String = "",
    val action: RunAction? = null,
    @SerialName("can_stop") val canStop: Boolean = false,
    val since: String? = null,
) {
    val paused: Boolean get() = state == "paused"
    val ended: Boolean get() = state == "ended"
}

/** Run-state rules (pure, JVM-tested); web static/js/projects/runControl.js. */
object RunControlText {
    val KINDS = setOf("pause", "resume", "start", "answer", "restart")

    const val STOP_TITLE = "Stop run"
    const val STOP_TEXT = "Stop this run? Its chat and helpers stop; what they did stays, and Restart goes on where it ended."
    const val STOP_LABEL = "Stop run"
    const val STOPPED = "Run stopped: Restart starts it again"
    const val PAUSED = "Paused: nothing new starts until Continue"
    const val RESUMED = "The run goes on where it paused"
    const val STARTED = "Started: the agent works through the plan"
    const val RESTARTED = "Restarted: the agent picks up where the run ended"

    const val RESTART_TITLE = "Restart the run"
    const val RESTART_TEXT = "Restart this run? The same goal and plan go on where they ended."

    /** The one action beside the badge (null = none, or a Start that is held). */
    fun primary(run: GuidedRun): RunAction? =
        run.control?.action?.takeIf { it.kind in KINDS && it.label.isNotBlank() && (it.kind != "start" || run.start?.ready == true) }

    fun tone(c: RunControl): BadgeTone = when (c.state) {
        "running" -> BadgeTone.Accent
        "waiting", "paused" -> BadgeTone.Warn
        "ended" -> if (c.reason == "goal_met") BadgeTone.Success else BadgeTone.Neutral
        else -> BadgeTone.Neutral
    }
}

/** A send into the chat of an ended run: restart it with the message, or send as usual. */
object RunSend {
    const val RESTART = "Restart the run and send"
    const val PLAIN = "Send as a plain message"
    const val TITLE = "This run has ended"
    const val NOTE = "Restart goes on with the same goal and plan."
    const val SENT = "Restarted: the agent picks up your message"

    /** The composer keeps the text until the choice is made. */
    fun holds(control: RunControl?, message: String): Boolean = control?.ended == true && message.isNotBlank()
}

/** The review and Restructure chats on screen (written by [ProjectStrip]; read by the composer). */
object RunChats {
    private val runs = androidx.compose.runtime.mutableStateMapOf<String, GuidedRun>()
    fun put(sid: String, run: GuidedRun?) { if (run == null) runs.remove(sid) else runs[sid] = run }
    fun get(sid: String?): GuidedRun? = sid?.let { runs[it] }
}

/** The run's state badge (server label). */
@Composable
fun RunBadge(c: RunControl, modifier: Modifier = Modifier) {
    if (c.label.isNotBlank()) Badge(c.label, modifier, tone = RunControlText.tone(c))
}

/**
 * Badge + the one action (+ an overflow with Stop run when [showStop] and the run can stop); the detail under it.
 * Restart and Stop ask first; Answer goes to [onOpen] ("work" | "review"). [onChanged] gets the new view.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RunControlBar(
    api: RunApi,
    pid: String,
    run: GuidedRun,
    onChanged: (RunView) -> Unit,
    onOpen: (String) -> Unit,
    toast: (String) -> Unit = {},
    showStop: Boolean = true,
    modifier: Modifier = Modifier,
) {
    val c = run.control ?: return
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var confirmStop by remember { mutableStateOf(false) }
    var confirmRestart by remember { mutableStateOf(false) }
    fun go(done: String, block: suspend () -> RunView) {
        if (busy) return
        busy = true
        scope.runAction({ toast(it) }, always = { busy = false }) { val v = block(); toast(done); onChanged(v) }
    }
    fun act(a: RunAction) = when (a.kind) {
        "pause" -> go(RunControlText.PAUSED) { api.pause(pid) }
        "resume" -> go(RunControlText.RESUMED) { api.resume(pid) }
        "start" -> go(RunControlText.STARTED) { api.start(pid) }
        "restart" -> confirmRestart = true
        else -> onOpen(a.tab ?: "work")
    }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.Center) {
            RunBadge(c, Modifier.align(Alignment.CenterVertically))
            RunControlText.primary(run)?.let { a ->
                if (a.kind == "pause") GhostButton(a.label, { act(a) }, small = true, enabled = !busy)
                else PrimaryButton(a.label, { act(a) }, small = true, enabled = !busy)
            }
            if (showStop && c.canStop) Box {
                OutisIconButton(OutisIcons.More, contentDescription = "More run actions", onClick = { menu = true })
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text(RunControlText.STOP_LABEL, color = MaterialTheme.colorScheme.error) },
                        leadingIcon = { Icon(OutisIcons.Stop, null, tint = MaterialTheme.colorScheme.error) },
                        onClick = { menu = false; confirmStop = true })
                }
            }
        }
        if (c.detail.isNotBlank()) Text(c.detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
    if (confirmStop) ConfirmDialog(RunControlText.STOP_TITLE, RunControlText.STOP_TEXT, RunControlText.STOP_LABEL, danger = true,
        onDismiss = { confirmStop = false }) { go(RunControlText.STOPPED) { api.stop(pid) } }
    if (confirmRestart) ConfirmDialog(RunControlText.RESTART_TITLE, RunControlText.RESTART_TEXT, "Restart",
        onDismiss = { confirmRestart = false }) { go(RunControlText.RESTARTED) { api.restart(pid) } }
}

/** The choice for [text] typed in the chat of the ended [run]; [send] = the normal send, [onDone] closes it after either. */
@Composable
fun RunSendChoiceDialog(run: GuidedRun, text: String, api: RunApi, send: () -> Unit, notice: (String) -> Unit, onDone: () -> Unit, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    dev.outis.app.core.ui.components.OutisDialog(
        onDismiss = onDismiss,
        title = RunSend.TITLE,
        text = { Text(RunSend.NOTE, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) },
        confirmButton = {
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                PrimaryButton(RunSend.RESTART, {
                    busy = true
                    scope.runAction({ notice(it) }, always = { busy = false }) { api.restart(run.projectId, text); notice(RunSend.SENT); onDone() }
                }, small = true, enabled = !busy, loading = busy)
                GhostButton(RunSend.PLAIN, { send(); onDone() }, small = true, enabled = !busy)
            }
        },
        dismissButton = { GhostButton("Cancel", small = true, onClick = onDismiss) },
    )
}
