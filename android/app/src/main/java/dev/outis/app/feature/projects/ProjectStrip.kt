package dev.outis.app.feature.projects

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.unit.dp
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
import androidx.compose.ui.text.style.TextOverflow
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.FoldLine
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.ChatNav
import dev.outis.app.feature.shell.FeatureNav
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.collectLatest
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Run of a chat role (src/agent/lead.py `chat_role`). */
@Serializable
data class RoleRun(val id: String = "", val status: String = "", val goal: String = "", @SerialName("done_when") val doneWhen: String = "",
                   /** scoping | working | rescoping. */
                   val phase: String = "working",
                   val reason: String = "",
                   /** The lead's wait (null = not waiting). */
                   val wait: LeadWait? = null,
                   /** The one run state (RunControl.kt). */
                   val control: RunControl? = null,
                   val limits: LeadLimits = LeadLimits(),
                   @SerialName("limit_caps") val limitCaps: LeadLimits = LeadLimits.CAPS)

@Serializable
data class RoleWorker(
    val id: String = "",
    val label: String = "",
    val name: String = "",
    val number: Int = 0,
    val step: Int? = null,
    @SerialName("step_text") val stepText: String = "",
    val status: String = "",
    /** Paused by message_lead wait=true until the lead replies. */
    @SerialName("waiting_lead") val waitingLead: Boolean = false,
)

@Serializable
data class RoleReport(val at: String? = null, val title: String = "", val summary: String = "", val body: String = "")

/** A project chat's place: lead / worker / member (`GET /api/projects/by-session/{sid}` `role`). */
@Serializable
data class ChatRole(
    val kind: String = "member",
    @SerialName("project_id") val projectId: String = "",
    @SerialName("project_name") val projectName: String = "",
    @SerialName("lead_chat") val leadChat: String? = null,
    @SerialName("lead_name") val leadName: String = "",
    val run: RoleRun? = null,
    val worker: RoleWorker? = null,
    @SerialName("lead_said") val leadSaid: String = "",
    /** Worker <-> lead messages, newest last (worker chats). */
    val talk: List<TalkItem> = emptyList(),
    /** Open question cards (feature/questions). */
    val waiting: List<dev.outis.app.feature.questions.QuestionCard> = emptyList(),
    val report: RoleReport? = null,
)

@Serializable
data class BySession(val role: ChatRole? = null)

/** Live `project` events (pure parts, JVM-tested). */
object ProjectEvents {
    const val DEBOUNCE_MS = 300L

    /** `what` values that change the chat list's project groups (members, the lead run, worker states). */
    fun touchesList(what: String): Boolean = what in setOf("", "lead", "worker", "chats", "project")
}

/** Strip lines (pure, JVM-tested); web static/js/projects/strip.js. */
object StripText {
    private val RUN = mapOf("active" to "Leading", "done" to "Done", "stopped" to "Stopped")

    fun runLabel(status: String): String = RUN[status] ?: status

    private val PHASE = mapOf("scoping" to "Getting on the same page", "rescoping" to "Re-scoping")

    /** The server's `run_control.label`, except while scoping (its own words); "Leading" / the end without a control. */
    fun runLabel(run: RoleRun): String {
        val scoping = run.status == "active" && run.phase in PHASE
        run.control?.label?.takeIf { it.isNotBlank() && !scoping }?.let { return it }
        return (if (run.status == "active") PHASE[run.phase] else null) ?: runLabel(run.status)
    }

    fun roleLine(r: ChatRole): String = when (r.kind) {
        "lead" -> "Lead" + (r.run?.takeIf { it.status.isNotBlank() }?.let { " · ${runLabel(it)}" } ?: "")
        "worker" -> listOfNotNull(
            r.worker?.label?.ifBlank { null } ?: "Worker",
            r.worker?.step?.let { "step $it" },
            r.worker?.status?.takeIf { it.isNotBlank() }?.let { LeadText.state(it) },
        ).joinToString(" · ")
        else -> ""
    }

    /** Overview of the project at this chat's run (Projects detail arg). */
    fun overviewArg(r: ChatRole): String = withRun("${r.projectId}/overview", r.run?.id)

    /** A tab of the project ("overview" | "review"), at this chat's run. */
    fun tabArg(r: ChatRole, tab: String): String = withRun("${r.projectId}/${if (tab == "review") "review" else "overview"}", r.run?.id)

    /** A worker's step in the Plan tab ("pj-.../plan/2?run=…"). */
    fun planArg(r: ChatRole): String = withRun("${r.projectId}/plan" + (r.worker?.step?.let { "/$it" } ?: ""), r.run?.id)

    fun leadSaid(r: ChatRole): String = LeadText.firstLine(r.leadSaid).let { if (it.length > 160) it.take(159) + "…" else it }

    /** The lead's open questions (the strip shows no sent ones). */
    fun openQuestions(r: ChatRole): List<dev.outis.app.feature.questions.QuestionCard> = r.waiting.filter { it.isOpen }

    /** More than one question and the fold closed: only the count line. */
    fun folded(count: Int, open: Boolean): Boolean = count > 1 && !open

    fun foldLine(count: Int): String = "$count questions for you"

    /** Lead link label: "Lead chat" from a worker or member chat; none in the lead itself. */
    fun leadLink(r: ChatRole): String? = if (r.leadChat.isNullOrBlank() || r.kind == "lead") null else "Lead chat"
}

/** Strip question fold (several questions), one app-wide choice; closed by default (web strip.js `QFOLD_KEY`). */
class StripFold(private val read: () -> Boolean, private val write: (Boolean) -> Unit) {
    var open by mutableStateOf(read())
        private set

    fun toggle() { open = !open; write(open) }
}

@Composable
private fun rememberStripFold(): StripFold {
    val context = androidx.compose.ui.platform.LocalContext.current
    return remember(context) {
        val sp = context.applicationContext.getSharedPreferences("outis_project_folds", android.content.Context.MODE_PRIVATE)
        StripFold({ sp.getBoolean("strip_questions", false) }, { sp.edit().putBoolean("strip_questions", it).apply() })
    }
}

class StripApi(private val api: OutisApi) {
    suspend fun role(sid: String): ChatRole? =
        api.get("/api/projects/by-session/${sid.encodeURLPathPart()}").decode(BySession.serializer()).role
}

/**
 * Project strip under the chat header (web static/js/projects/strip.js): project › role, links to the
 * Overview and the lead chat; a worker's "Lead said"; the lead's open questions and last report.
 * [refreshKey] changes (turn ended) re-read it.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ProjectStrip(container: AppContainer, sessionId: String?, refreshKey: Any?, modifier: Modifier = Modifier) {
    if (sessionId.isNullOrBlank()) return
    val api = remember { StripApi(container.api) }
    val lead = remember { LeadApi(container.api) }
    val questionsApi = remember { dev.outis.app.feature.questions.QuestionsApi(container.api) }
    var role by remember(sessionId) { mutableStateOf<ChatRole?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var reportOpen by remember(sessionId) { mutableStateOf(false) }
    LaunchedEffect(sessionId, refreshKey, reload) {
        attempt { api.role(sessionId) }.onSuccess { role = it; RunRoles.put(sessionId, it) }
    }
    val pidNow = role?.projectId
    LaunchedEffect(sessionId, pidNow) {
        if (pidNow.isNullOrBlank()) return@LaunchedEffect
        dev.outis.app.core.platform.events.LiveEvents.projects.collectLatest { e ->
            if (e.projectId == pidNow) { kotlinx.coroutines.delay(ProjectEvents.DEBOUNCE_MS); reload++ }
        }
    }
    val r = role ?: return
    val muted = MaterialTheme.colorScheme.muted
    Column(modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(verticalArrangement = Arrangement.Center, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            LinkButton(r.projectName.ifBlank { "Project" }, onClick = { FeatureNav.requests.tryEmit("projects" to StripText.overviewArg(r)) })
            val role = StripText.roleLine(r)
            if (role.isNotBlank()) {
                androidx.compose.material3.Icon(dev.outis.app.core.ui.OutisIcons.ChevronRight, null, Modifier.align(Alignment.CenterVertically).size(14.dp), tint = muted)
                if (r.kind == "worker") LinkButton(role, onClick = { FeatureNav.requests.tryEmit("projects" to StripText.planArg(r)) })
                else Text(role, Modifier.align(Alignment.CenterVertically), style = MaterialTheme.typography.bodySmall, color = muted)
            }
            StripText.leadLink(r)?.let { label -> LinkButton(label, onClick = { ChatNav.open(r.leadChat) }) }
        }
        if (r.kind == "worker" && r.talk.any { it.text.isNotBlank() }) {
            LeadTalkBody(r.talk, r.worker?.waitingLead == true)
        } else if (r.kind == "worker" && r.leadSaid.isNotBlank()) {
            Text("Lead said: ${StripText.leadSaid(r)}", style = MaterialTheme.typography.bodySmall, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (r.kind == "lead") {
            val open = StripText.openQuestions(r)
            if (open.isNotEmpty()) {
                val fold = rememberStripFold()
                val maxH = (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp / 3).dp
                if (open.size > 1) {
                    FoldLine(StripText.foldLine(open.size), fold.open, { fold.toggle() })
                }
                if (!StripText.folded(open.size, fold.open)) {
                    Column(Modifier.fillMaxWidth().heightIn(max = maxH).verticalScroll(rememberScrollState())) {
                        dev.outis.app.feature.questions.QuestionCardList(open, questionsApi, onChanged = { reload++ }, title = null, showSent = false,
                            openNote = { path -> FeatureNav.requests.tryEmit("notes" to path) })
                    }
                }
            }
            r.run?.let { run ->
                run.control?.let { c ->
                    RunControlBar(lead, r.projectId, run.id, c, run.limits, run.limitCaps, onChanged = { reload++ },
                        onOpen = { tab -> FeatureNav.requests.tryEmit("projects" to StripText.tabArg(r, tab)) }, wait = run.wait)
                }
            }
            r.report?.takeIf { it.body.isNotBlank() }?.let { rep ->
                OutisCard(onClick = { reportOpen = !reportOpen }) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        Badge("Last report")
                        Text(LeadText.reportLine(rep.at, rep.summary, rep.title), Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(if (reportOpen) "Hide" else "Show", Modifier.clickable { reportOpen = !reportOpen }, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                    }
                    if (reportOpen) Text(rep.body, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}
