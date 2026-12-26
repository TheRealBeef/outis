package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** Limit that paused the run: which one, how much is used, its value. */
@Serializable
data class RunLimitHit(val which: String = "", val used: Double = 0.0, val limit: Int = 0)

/** The run's one action. kind: pause | resume | reset | start | answer | hand_off (secondary: restart); tab (answer): overview | review. */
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
    val limit: RunLimitHit? = null,
    @SerialName("auto_resume") val autoResume: Boolean = false,
    /** Ended run, the project's newest: [{kind: restart}]; else empty. */
    val secondary: List<RunAction> = emptyList(),
) {
    val paused: Boolean get() = state == "paused"
    val ended: Boolean get() = state == "ended"
}

/** Run-state rules (pure, JVM-tested). */
object RunControlText {
    val KINDS = setOf("pause", "resume", "reset", "start", "answer", "hand_off")

    const val STOP_TITLE = "Stop run"
    const val STOP_TEXT = "Stop this run? Its lead and workers stop; what they did stays and the project goes on. Hand off starts a new run."
    const val STOP_LABEL = "Stop run"
    const val STOPPED = "Run stopped: Hand off or Restart starts it again"

    const val RESTART_TITLE = "Restart this run?"
    const val RESTART_TEXT = "Restart this run? The same goal, brief and plan go on; hours, turns and chats count afresh; workers its end stopped are queued again."

    /** The one action shown next to the badge (null = none). */
    fun primary(c: RunControl?): RunAction? = c?.action?.takeIf { it.kind in KINDS && it.label.isNotBlank() }

    /** Restart beside the badge (ended run, the project's newest; null = none). */
    fun restart(c: RunControl?): RunAction? = c?.secondary?.firstOrNull { it.kind == "restart" && it.label.isNotBlank() }

    /** Limit form note: "Reached: turns 400 of 400. Reset & resume counts …". */
    fun resetNote(c: RunControl?): String {
        val hit = c?.limit
        val reached = hit?.takeIf { it.which.isNotBlank() }?.let {
            val used = if (it.used % 1.0 == 0.0) it.used.toLong().toString() else "%.1f".format(java.util.Locale.ROOT, it.used)
            "Reached: ${it.which} $used of ${it.limit}. "
        }.orEmpty()
        return reached + "Reset & resume counts hours worked, turns and chats afresh from now and the run goes on where it paused; raise a limit too if it was too low."
    }

    fun tone(c: RunControl): BadgeTone = when (c.state) {
        "running" -> BadgeTone.Accent
        "waiting" -> BadgeTone.Warn
        "paused" -> if (c.reason == "limit" || (c.reason == "host" && !c.autoResume)) BadgeTone.Error else BadgeTone.Warn
        "ended" -> if (c.reason == "goal_met") BadgeTone.Success else BadgeTone.Neutral
        else -> BadgeTone.Neutral
    }

    /** Hand off form open at once: no run, or the shown run has ended (beside an active run: "Hand off another run"). */
    fun canHandOff(run: LeadRun?): Boolean = run == null || run.control?.ended ?: !run.isActive

    /** Reset form prefill: the run's limits as they are, clamped to the caps. */
    fun resetPrefill(limits: LeadLimits, caps: LeadLimits): LimitsInput = LimitsInput(
        limits.hours.coerceAtMost(caps.hours).toString(), limits.turns.coerceAtMost(caps.turns).toString(), limits.chats.coerceAtMost(caps.chats).toString())

    /** `POST .../lead/{rid}/resume` body: `{reset: true, limits: {hours, turns, chats}}`, blanks fall back to [current]. */
    fun resetBody(input: LimitsInput, current: LeadLimits, caps: LeadLimits): JsonObject = buildJsonObject {
        put("reset", true)
        put("limits", buildJsonObject {
            put("hours", input.hours(caps) ?: current.hours.coerceAtMost(caps.hours))
            put("turns", input.turns(caps) ?: current.turns.coerceAtMost(caps.turns))
            put("chats", input.chats(caps) ?: current.chats.coerceAtMost(caps.chats))
        })
    }

    /** A Resume beside the primary while the lead waits (its own action isn't Resume, e.g. Answer). */
    fun waitResume(c: RunControl?, wait: LeadWait?): Boolean =
        wait != null && c?.state == "waiting" && primary(c)?.kind != "resume"

    /** "3 walk turns not counted" (null = none). */
    fun walkTurnsLine(n: Int): String? = if (n > 0) "$n walk turn${if (n == 1) "" else "s"} not counted" else null
}

/** Lead-chat send gate: what a composer send does in a paused / ended run chat. */
enum class SendGate { Send, Paused, Ended }

/** How the send choice ended. */
enum class SendOutcome { Sent, Failed, Cancelled }

/** One button of the send choice. */
enum class SendOption { ResumeAndSend, ResetAndSend, Steer, RestartAndSend, HandOff, Plain }

object SendChoice {
    const val RESUME_AND_SEND = "Resume the run and send"
    const val RESET_AND_SEND = "Reset & resume, then send"
    const val RESTART_AND_SEND = "Restart the run and send"
    const val PLAIN = "Send as a plain message"
    const val HAND_OFF = "Hand off again"
    const val HAND_OFF_NEW_GOAL = "Hand off again (your message is the new goal)"
    const val PAUSED_TITLE = "The project run is paused"
    const val ENDED_TITLE = "The project run has ended"
    const val PAUSED_NOTE = "A plain message waits in the chat until Resume."
    const val ENDED_NOTE = "Hand off again starts a new run with this as its goal."

    /** Only a lead chat ([roleKind] "lead") is gated. */
    fun gate(roleKind: String?, control: RunControl?): SendGate = when {
        roleKind != "lead" || control == null -> SendGate.Send
        control.paused -> SendGate.Paused
        control.ended -> SendGate.Ended
        else -> SendGate.Send
    }

    /** The dialog's buttons in order (first = primary). */
    fun options(gate: SendGate, control: RunControl?): List<SendOption> = when (gate) {
        SendGate.Paused -> listOf(if (control?.reason == "limit") SendOption.ResetAndSend else SendOption.ResumeAndSend, SendOption.Steer)
        SendGate.Ended -> if (RunControlText.restart(control) != null) listOf(SendOption.RestartAndSend, SendOption.HandOff, SendOption.Plain)
            else listOf(SendOption.HandOff, SendOption.Plain)
        SendGate.Send -> emptyList()
    }

    fun label(o: SendOption, gate: SendGate, control: RunControl?): String = when (o) {
        SendOption.ResumeAndSend -> RESUME_AND_SEND
        SendOption.ResetAndSend -> RESET_AND_SEND
        SendOption.Steer, SendOption.Plain -> PLAIN
        SendOption.RestartAndSend -> RESTART_AND_SEND
        SendOption.HandOff -> if (RunControlText.restart(control) != null) HAND_OFF_NEW_GOAL else HAND_OFF
    }

    /** `/lead/{rid}/resume` body before a send: a limit pause resets its counts. */
    fun resumeBody(o: SendOption): JsonObject = buildJsonObject { if (o == SendOption.ResetAndSend) put("reset", true) }

    /** The composer holds this send for the choice (keeps its text): a gated lead chat and something to send. */
    fun holds(roleKind: String?, control: RunControl?, message: String): Boolean =
        message.isNotBlank() && gate(roleKind, control) != SendGate.Send

    /** Clear the composer only after a held send went out; Cancel / a failure keep the text. */
    fun clearsComposer(held: Boolean, outcome: SendOutcome): Boolean = held && outcome == SendOutcome.Sent

    /** The server's 409 for a send into a paused run chat. */
    fun pausedConflict(status: Int?, message: String): Boolean = status == 409 && message.startsWith("The project run is paused")
}

/** Run chat roles known to this process (written by [ProjectStrip]; read by the chat composer's send gate). */
object RunRoles {
    private val roles = androidx.compose.runtime.mutableStateMapOf<String, ChatRole>()
    fun put(sid: String, role: ChatRole?) { if (role == null) roles.remove(sid) else roles[sid] = role }
    fun get(sid: String?): ChatRole? = sid?.let { roles[it] }
}

/** The run's state badge (server label). */
@Composable
fun RunBadge(c: RunControl, modifier: Modifier = Modifier) {
    if (c.label.isNotBlank()) Badge(c.label, modifier, tone = RunControlText.tone(c))
}

/** The run's one action button (pause as an outline button, the rest primary). */
@Composable
fun RunPrimaryAction(c: RunControl, busy: Boolean, onAction: (RunAction) -> Unit) {
    val a = RunControlText.primary(c) ?: return
    if (a.kind == "pause") GhostButton(a.label, small = true, enabled = !busy, onClick = { onAction(a) })
    else PrimaryButton(a.label, small = true, enabled = !busy, onClick = { onAction(a) })
}

/** Limit pause: [note], optional Max hours / Max turns / Max chats, then Reset & resume; [error] = the server's 409 detail. */
@Composable
fun ResetLimitsForm(start: LimitsInput, note: String, label: String, busy: Boolean, error: String?, onSubmit: (LimitsInput) -> Unit, onCancel: () -> Unit) {
    var lim by remember(start) { mutableStateOf(start) }
    val num = KeyboardOptions(keyboardType = KeyboardType.Number)
    fun clean(s: String) = s.filter(Char::isDigit).take(5)
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(lim.hours, { lim = lim.copy(hours = clean(it)) }, Modifier.weight(1f), label = "Max hours", keyboardOptions = num)
            OutisTextField(lim.turns, { lim = lim.copy(turns = clean(it)) }, Modifier.weight(1f), label = "Max turns", keyboardOptions = num)
            OutisTextField(lim.chats, { lim = lim.copy(chats = clean(it)) }, Modifier.weight(1f), label = "Max chats", keyboardOptions = num)
        }
        error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton(label, small = true, enabled = !busy, loading = busy, onClick = { onSubmit(lim) })
            GhostButton("Cancel", small = true, onClick = onCancel)
        }
    }
}

/** Stop run confirm (always asked). */
@Composable
fun StopRunConfirm(onDismiss: () -> Unit, onConfirm: () -> Unit) =
    ConfirmDialog(RunControlText.STOP_TITLE, RunControlText.STOP_TEXT, RunControlText.STOP_LABEL, danger = true, onDismiss = onDismiss, onConfirm = onConfirm)

/**
 * Badge + the one action (+ Restart for an ended newest run, + an overflow with Stop run when [showStop] and
 * the run can stop); a detail line under it; the reset form inline. pause / resume / reset / start / restart / stop
 * call [api] (restart and stop confirm first); answer and hand_off go to [onOpen] (tab "overview" | "review");
 * reset without [limits] (not known here) opens the Overview too. Every call goes to run [runId].
 * [onChanged] gets the new view.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RunControlBar(
    api: LeadApi,
    pid: String,
    runId: String,
    c: RunControl,
    limits: LeadLimits?,
    caps: LeadLimits,
    onChanged: (LeadView?) -> Unit,
    onOpen: (String) -> Unit,
    toast: (String) -> Unit = {},
    showStop: Boolean = true,
    showDetail: Boolean = true,
    /** The lead's wait: "Waiting for you: <note>" in place of the detail, and Resume. */
    wait: LeadWait? = null,
    modifier: Modifier = Modifier,
) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var raising by remember(pid, c.state, c.reason) { mutableStateOf(false) }
    var error by remember(pid, c.state, c.reason) { mutableStateOf<String?>(null) }
    var menu by remember { mutableStateOf(false) }
    var confirmStop by remember { mutableStateOf(false) }
    var confirmRestart by remember { mutableStateOf(false) }
    fun run(done: String?, block: suspend () -> LeadView) {
        if (busy) return
        busy = true
        scope.launch {
            try {
                val v = block(); error = null; raising = false
                done?.let(toast); onChanged(v)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.userText()
                if (!raising) toast(e.userText())
            } finally { busy = false }
        }
    }
    fun act(a: RunAction) = when (a.kind) {
        "pause" -> run("Paused") { api.pause(pid, runId) }
        "resume" -> run("Resumed") { api.resume(pid, runId) }
        "start" -> run("Started") { api.start(pid, runId) }
        "reset" -> if (limits == null) onOpen("overview") else { error = null; raising = true }
        "restart" -> confirmRestart = true
        "answer" -> onOpen(a.tab ?: "overview")
        "hand_off" -> onOpen("overview")
        else -> Unit
    }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.Center) {
            RunBadge(c, Modifier.align(Alignment.CenterVertically))
            if (!raising) RunPrimaryAction(c, busy, ::act)
            RunControlText.restart(c)?.let { r -> GhostButton(r.label, small = true, enabled = !busy, onClick = { act(r) }) }
            if (RunControlText.waitResume(c, wait)) GhostButton("Resume", small = true, enabled = !busy, onClick = { act(RunAction("resume", "Resume")) })
            if (showStop && c.canStop) Box {
                OutisIconButton(OutisIcons.More, contentDescription = "More run actions", onClick = { menu = true })
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text(RunControlText.STOP_LABEL, color = MaterialTheme.colorScheme.error) },
                        leadingIcon = { Icon(OutisIcons.Stop, null, tint = MaterialTheme.colorScheme.error) },
                        onClick = { menu = false; confirmStop = true })
                }
            }
        }
        val waitLine = LeadText.waitLine(wait)
        if (waitLine != null) Text(waitLine, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        else if (showDetail && c.detail.isNotBlank()) Text(c.detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        if (raising && limits != null) {
            ResetLimitsForm(RunControlText.resetPrefill(limits, caps), RunControlText.resetNote(c), "Reset & resume", busy, error,
                onSubmit = { lim -> run("Resumed") { api.resume(pid, runId, RunControlText.resetBody(lim, limits, caps)) } },
                onCancel = { raising = false; error = null })
        }
    }
    if (confirmStop) StopRunConfirm(onDismiss = { confirmStop = false }) { run(RunControlText.STOPPED) { api.stop(pid, runId) } }
    if (confirmRestart) ConfirmDialog(RunControlText.RESTART_TITLE, RunControlText.RESTART_TEXT, "Restart",
        onDismiss = { confirmRestart = false }) { run("Restarted: the run goes on") { api.restart(pid, runId) } }
}

/**
 * Send choice in a lead chat whose run is paused (Resume the run and send, or Reset & resume, then send at a limit /
 * Send as a plain message, which waits until Resume) or ended (Restart the run and send when it can restart /
 * Hand off again with [text] as the goal / Send as a plain message); order from [SendChoice.options]. [send] posts the
 * message normally; [notice] shows the outcome; [onDone] closes it (and reloads the chat).
 */
@Composable
fun RunSendChoiceDialog(gate: SendGate, role: ChatRole?, sessionId: String?, text: String, api: LeadApi,
                        send: () -> Unit, notice: (String) -> Unit, onDone: () -> Unit, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    val pid = role?.projectId.orEmpty()
    val rid = role?.run?.id.orEmpty()
    fun go(block: suspend () -> Unit) {
        if (busy) return
        busy = true
        scope.launch {
            try { block(); onDone() } catch (e: CancellationException) { throw e } catch (e: Exception) { notice(e.userText()) } finally { busy = false }
        }
    }
    val paused = gate == SendGate.Paused
    dev.outis.app.core.ui.components.OutisDialog(
        onDismiss = onDismiss,
        title = if (paused) SendChoice.PAUSED_TITLE else SendChoice.ENDED_TITLE,
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                role?.run?.control?.label?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                Text(if (paused) SendChoice.PAUSED_NOTE else SendChoice.ENDED_NOTE, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        },
        confirmButton = {
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                val control = role?.run?.control
                SendChoice.options(gate, control).forEachIndexed { i, o ->
                    val label = SendChoice.label(o, gate, control)
                    val ok = !busy && (o == SendOption.Plain || (pid.isNotBlank() && (o == SendOption.HandOff || rid.isNotBlank()))) && (o != SendOption.HandOff || text.isNotBlank())
                    val click = {
                        when (o) {
                            SendOption.ResumeAndSend, SendOption.ResetAndSend -> go { api.resume(pid, rid, SendChoice.resumeBody(o)); send() }
                            SendOption.Steer -> go { api.steer(pid, rid, text); notice("Sent: it waits in the chat until Resume") }
                            SendOption.RestartAndSend -> go { api.restart(pid, rid, text); notice("Restarted: the lead reads your message") }
                            SendOption.HandOff -> go { api.handOff(pid, text, "", null, null, null, sessionId); notice("Handed off: a new run starts") }
                            SendOption.Plain -> go { send() }
                        }
                    }
                    if (i == 0) PrimaryButton(label, small = true, enabled = ok, loading = busy, onClick = click)
                    else GhostButton(label, small = true, enabled = ok, onClick = click)
                }
            }
        },
        dismissButton = { GhostButton("Cancel", small = true, onClick = onDismiss) },
    )
}

/** `project_run` of `GET /api/autonomy/chat/{sid}`: the run this chat belongs to (null outside run chats). */
@Serializable
data class ProjectRun(
    @SerialName("project_id") val projectId: String = "",
    @SerialName("run_id") val runId: String = "",
    /** lead | worker. */
    val role: String = "",
    val control: RunControl? = null,
    val limits: LeadLimits = LeadLimits(),
    @SerialName("limit_caps") val limitCaps: LeadLimits = LeadLimits.CAPS,
) {
    companion object {
        fun from(o: JsonObject?): ProjectRun? = (o?.get("project_run") as? JsonObject)?.let {
            dev.outis.app.core.ui.attemptBlocking { dev.outis.app.core.network.OutisJson.decodeFromJsonElement(serializer(), it) }.getOrNull()
        }?.takeIf { it.projectId.isNotBlank() }
    }
}
