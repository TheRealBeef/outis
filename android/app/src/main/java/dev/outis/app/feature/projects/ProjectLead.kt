package dev.outis.app.feature.projects

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.FoldLine
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.ErrorBlock
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Lead run L (src/agent/lead.py `_run_view`). status: active | done | stopped; pauses live in [control]. */
@Serializable
data class LeadRun(
    val id: String,
    @SerialName("session_id") val sessionId: String = "",
    val goal: String = "",
    @SerialName("done_when") val doneWhen: String = "",
    val status: String = "active",
    val reason: String = "",
    val limits: LeadLimits = LeadLimits(),
    val used: LeadUsed = LeadUsed(),
    /** The run's question cards (feature/questions): project scope; a walk card while its page is current. */
    val waiting: List<dev.outis.app.feature.questions.QuestionCard> = emptyList(),
    @SerialName("last_report") val lastReport: LeadReport? = null,
    val workers: List<LeadWorker> = emptyList(),
    /** scoping (no brief yet) | awaiting_start | working | rescoping. */
    val phase: String = "working",
    val brief: LeadBrief? = null,
    /** Brief written, the user's Start comes first (Wiki structure project). */
    @SerialName("needs_start") val needsStart: Boolean = false,
    @SerialName("project_kind") val projectKind: String = "",
    /** Wiki review project (project_kind wiki_review): the slice it reviews. */
    @SerialName("review_slice") val reviewSlice: LeadReviewSlice? = null,
    /** Wiki review: the walk with the user and its ripple batches (ReviewWalk.kt). */
    @SerialName("review_walk") val reviewWalk: LeadWalk? = null,
    /** `used` counts from here. */
    @SerialName("counted_from") val countedFrom: String? = null,
    /** Scoping questions the user answered, skipped or dismissed (a Restructure brief needs one round). */
    @SerialName("questions_answered") val questionsAnswered: Int = 0,
    val start: LeadStart? = null,
    /** Newest question round. */
    val round: Int = 0,
    /** The lead's live turn while scoping / re-scoping / revising (null otherwise). */
    val activity: LeadActivity? = null,
    /** The one run state (RunControl.kt); null from an older server. */
    val control: RunControl? = null,
    /** The lead waits for the user (null = not waiting). */
    val wait: LeadWait? = null,
) {
    val isActive: Boolean get() = status == "active"
}

/** The lead's wait (src/agent/lead/wait.py `wait_view`). until: answer | user | time; by: lead | question. */
@Serializable
data class LeadWait(
    val until: String = "",
    val note: String = "",
    /** ISO UTC (until time). */
    val at: String? = null,
    /** Question card id it waits on. */
    val question: String? = null,
    /** Worker results still wake it. */
    val workers: Boolean = false,
    val since: String? = null,
    val by: String = "lead",
)

/** One row of the Overview's run list (src/agent/lead/views.py `run_summary`). */
@Serializable
data class LeadRunRow(
    val id: String,
    val goal: String = "",
    @SerialName("done_when") val doneWhen: String = "",
    /** active | done | stopped. */
    val status: String = "",
    val reason: String = "",
    @SerialName("session_id") val sessionId: String = "",
    val chat: String = "",
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    val phase: String = "working",
    val control: RunControl? = null,
    val wait: LeadWait? = null,
    @SerialName("steps_done") val stepsDone: Int = 0,
    @SerialName("steps_total") val stepsTotal: Int = 0,
    @SerialName("workers_live") val workersLive: Int = 0,
    val workers: Int = 0,
    /** Last report's summary ('' = none). */
    val result: String = "",
) {
    val isActive: Boolean get() = status == "active"
}

/** The lead's brief: its shared understanding before the plan (`lead_workers brief`). */
@Serializable
data class LeadBrief(
    val goal: String = "",
    @SerialName("done_when") val doneWhen: String = "",
    @SerialName("in_scope") val inScope: List<String> = emptyList(),
    @SerialName("out_scope") val outScope: List<String> = emptyList(),
    val constraints: List<String> = emptyList(),
    val assumptions: List<String> = emptyList(),
    val risks: List<String> = emptyList(),
    val revision: Int = 1,
    /** Why the lead re-scopes ('' = it doesn't). */
    val rescoping: String = "",
    /** When this revision was written (the resulting tree reloads per revision). */
    val at: String? = null,
    /** Proposed structure (Wiki structure project): moves, merges, new folders, keep, why ([RestructurePanel]). */
    val proposal: LeadProposal? = null,
    /** Wiki review brief, shown instead of [proposal]. */
    val slice: SliceBrief? = null,
    /** Revised after Start without a new Start (the draft changed while the work goes on). */
    val adjusted: Boolean = false,
)

@Serializable
data class LeadReviewSlice(val kind: String = "", val value: kotlinx.serialization.json.JsonElement? = null, val name: String = "",
    /** List reviews (memories | entities | rules | skills); "" = the wiki. */
    val list: String = "")

/** Wiki review brief (web lead.js `sliceBriefHtml`). */
@Serializable
data class SliceBrief(
    val topic: String = "",
    val goal: String = "",
    val must: List<String> = emptyList(),
    @SerialName("must_not") val mustNot: List<MustNot> = emptyList(),
    val now: String = "",
    val should: String = "",
    val gaps: List<String> = emptyList(),
    /** Pages leaving or entering the slice (shown as the resulting tree). */
    val moves: List<ProposalMove> = emptyList(),
    val merges: List<ProposalMerge> = emptyList(),
)

@Serializable
data class MustNot(val what: String = "", val where: String = "")

@Serializable
data class LeadProposal(
    val moves: List<ProposalMove> = emptyList(),
    val merges: List<ProposalMerge> = emptyList(),
    @SerialName("new_folders") val newFolders: List<String> = emptyList(),
    val keep: List<String> = emptyList(),
    val why: String = "",
)

@Serializable
data class ProposalMove(val from: String = "", val to: String = "")

@Serializable
data class LeadLimits(val hours: Int = 24, val turns: Int = 400, val chats: Int = 100) {
    companion object {
        /** src/constants.py LEAD_MAX_*_CAP (spec `leads.caps`); a lead view's own `limit_caps` wins. */
        val CAPS: LeadLimits get() = dev.outis.app.core.network.AppSpecs.current.leadCaps.let { (h, t, c) -> LeadLimits(hours = h, turns = t, chats = c) }
    }
}

@Serializable
data class LeadUsed(val turns: Int = 0, val chats: Int = 0,
                    /** Working hours only (not paused, not waiting on you). */
                    val hours: Double = 0.0,
                    /** Lead turns on your walk answers (not counted). */
                    @SerialName("walk_turns") val walkTurns: Int = 0)

/** Worker W (`_worker_view`). status: queued | running | blocked | checking | done | stopped | failed. */
@Serializable
data class LeadWorker(
    val id: String,
    val number: Int = 0,
    val label: String = "",
    val name: String = "",
    val step: Int? = null,
    val status: String = "queued",
    val goal: String = "",
    val check: String = "",
    @SerialName("session_id") val sessionId: String = "",
    @SerialName("last_line") val lastLine: String = "",
    /** Plan step numbers it covers now (the step it shows under first). */
    val steps: List<Int> = emptyList(),
    /** Why it sits outside the plan (Other work). */
    val reason: String = "",
    val slot: String = "",
    val covers: String = "",
    val removed: Boolean = false,
    val subplan: SubPlan? = null,
    /** Plain-state key (src/agent/lead_tree.py worker_look; '' = from [status]). */
    val look: String = "",
    @SerialName("moved_at") val movedAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
    @SerialName("result_line") val resultLine: String = "",
    /** Scoping research worker that changes nothing (wiki review). */
    @SerialName("read_only") val readOnly: Boolean = false,
) {
    val lookKey: String get() = look.ifBlank { LeadText.look(status) }
}

@Serializable
data class StepPointer(val id: String = "", val label: String = "", val under: Int = 0,
                       @SerialName("session_id") val sessionId: String = "")

/** Start on the brief: ready, or held (`questions` open | the lead `revising` after a change or answers). */
@Serializable
data class LeadActivity(val running: Boolean = false, val seconds: Int = 0, val calls: Int = 0, val what: String = "",
                        val done: Boolean = false)

@Serializable
data class LeadStart(val ready: Boolean = false, val block: String = "", val pending: LeadPending? = null, val kept: LeadPending? = null)

@Serializable
data class LeadPending(val kind: String = "", val at: String? = null, val text: String = "")

@Serializable
data class LeadReport(val at: String? = null, val title: String = "", val summary: String = "", val body: String = "")

/** A worker chat's own plan / checklist, nested under the lead's step (read-only). */
@Serializable
data class SubStep(val text: String = "", val done: Boolean = false, val state: String = "todo", val result: String = "")

@Serializable
data class SubPlan(val id: String = "", val title: String = "", val status: String = "", val done: Int = 0, val total: Int = 0,
                   val steps: List<SubStep> = emptyList(), val kind: String = "",
                   /** Its vault note (Open plan), its chat, a change waiting for approval (change id, '' = none). */
                   val note: String = "", @SerialName("session_id") val sessionId: String = "", val pending: String = "",
                   @SerialName("updated_at") val updatedAt: String? = null,
                   @SerialName("pending_diff") val pendingDiff: List<DiffRow> = emptyList())

/** Current plan of another project chat (`plans` of the lead view; lead and workers excluded). */
@Serializable
data class ChatPlan(
    @SerialName("session_id") val sessionId: String = "",
    val chat: String = "",
    val archived: Boolean = false,
    @SerialName("updated_at") val updatedAt: String? = null,
    val plan: SubPlan = SubPlan(),
)

/** Plan step of the server tree: `state` from its workers (lead_tree.step_state), the workers shown under it
 *  (start order) and pointers to workers shown under an earlier step. */
@Serializable
data class LeadStep(
    val text: String = "",
    val done: Boolean = false,
    val check: String = "",
    val state: String = "todo",
    val result: String = "",
    val id: String = "",
    val workers: List<LeadWorker> = emptyList(),
    val pointers: List<StepPointer> = emptyList(),
    val n: Int = 0,
    /** Plain-state key (lead_tree.step_look): needs_you / stuck split blocked; queued = waiting to start. */
    val look: String = "",
    @SerialName("sub_done") val subDone: Int = 0,
    @SerialName("sub_total") val subTotal: Int = 0,
    @SerialName("moved_at") val movedAt: String? = null,
) {
    val lookKey: String get() = look.ifBlank { if (done) "done" else state }
}

@Serializable
data class PlanNote(val id: String = "", val path: String = "")

@Serializable
data class PlanChange(val id: String = "", val status: String = "", val diff: List<DiffRow> = emptyList())

@Serializable
data class LeadPlan(val id: String = "", val title: String = "Plan", val status: String = "proposed", val steps: List<LeadStep> = emptyList(),
                    val note: PlanNote? = null, @SerialName("session_id") val sessionId: String? = null,
                    @SerialName("pending_change") val pendingChange: PlanChange? = null,
                    /** Workers on no step, or whose steps were removed (Other work). */
                    val other: List<LeadWorker> = emptyList()) {
    val pending: Boolean get() = pendingChange?.status == "pending"
}

/** Overview's main plan: top-level steps only (web lead.js `_mainPlanHtml`). */
data class MainPlan(val head: String, val steps: List<MainStep>, val sessionId: String, val note: String, val pending: Boolean,
                    val title: String, val done: Int, val total: Int, val where: String)

data class MainStep(val text: String, val state: String, val worker: String, val workerChat: String,
                    val count: Int = 0, val pointers: String = "")

@Serializable
data class LeadSlots(
    val total: Int? = null, val parallel: Int = 1, val reserve: Int = 1,
    /** "" (not chosen) / parallel / serial; suggest = several workers on one local model. */
    @SerialName("worker_mode") val workerMode: String = "",
    @SerialName("suggest_one_at_a_time") val suggestOneAtATime: Boolean = false,
)

/** `GET /api/projects/{pid}/lead` (src/projects/routes.py `_lead_view`). */
@Serializable
data class LeadView(
    val run: LeadRun? = null,
    /** The project's runs, active first (newest first), then ended ones (newest first). */
    val runs: List<LeadRunRow> = emptyList(),
    val plan: LeadPlan? = null,
    val slots: LeadSlots? = null,
    val limits: LeadLimits = LeadLimits(),
    @SerialName("limit_caps") val limitCaps: LeadLimits = LeadLimits.CAPS,
    val delivered: String? = null,
    val paused: List<String> = emptyList(),
    val plans: List<ChatPlan> = emptyList(),
    @SerialName("state_words") val stateWords: Map<String, String> = emptyMap(),
    @SerialName("server_now") val serverNow: String? = null,
    val summary: LeadSummary = LeadSummary(),
    val now: List<NowRow> = emptyList(),
    val since: LeadSince = LeadSince(),
    val board: List<BoardColumn> = emptyList(),
    val outputs: LeadOutputs = LeadOutputs(),
    /** A review the user walks alone: its walk, with or without a run. */
    @SerialName("review_walk") val reviewWalk: LeadWalk? = null,
)

/** Labels and lines shared by the tab (pure, JVM-tested). */
object LeadText {
    /** Plain state words by key: src/constants.py LEAD_STATE_WORDS via GET /api/app/spec (web static/js/projects/words.js). */
    val STATE: Map<String, String> get() = dev.outis.app.core.network.AppSpecs.current.leadStateWords

    /** Worker / step status -> plain-state key: blocked = waiting on a card for the user. */
    fun look(status: String): String = if (status == "blocked") "needs_you" else status

    fun word(look: String): String = STATE[look] ?: look
    private val RUN = mapOf("active" to "Leading", "done" to "Done", "stopped" to "Stopped")

    fun state(s: String): String = word(look(s))

    fun runLabel(s: String): String = RUN[s] ?: s

    private val PHASE = mapOf("scoping" to "Getting on the same page", "rescoping" to "Re-scoping",
        "awaiting_start" to "Waiting for your Start")
    const val START_NOTE = "The lead waits for you: read the proposal, then Start, or say what to change."
    const val SEND_FIRST = "Send your changes first: the lead revises the proposal, then Start."

    /** Brief rows shown as one plain line (no bullet). */
    val PLAIN_ROWS = setOf("Goal", "Done when", "Topic", "Slice goal", "Now", "Should be")

    /** Start banner: "read the brief" for a review brief, else "read the proposal". */
    fun startNote(b: LeadBrief?): String = if (b?.slice != null) START_NOTE.replace("read the proposal", "read the brief") else START_NOTE

    /** Start held (web lead.js _heldHtml): more questions open, or the lead revising after what the user sent. */
    const val ACTIVITY_POLL_MS = 4000L

    /** Live line of the lead's turn before work starts: (head, detail), or null when there is nothing to say. */
    fun activity(run: LeadRun): Pair<String, String>? {
        val a = run.activity ?: return null
        if (!run.isActive) return null
        if (a.running) {
            val steps = if (a.calls > 0) " · ${a.calls} step${if (a.calls == 1) "" else "s"}" else ""
            val now = if (a.what.isNotBlank()) "${if (a.done) "Just did" else "Now"}: ${a.what}" else "Thinking"
            return "The lead is working · ${duration(a.seconds)}$steps" to now
        }
        if (run.phase == "working" || (run.phase == "awaiting_start" && run.start?.block != "revising")) return null
        if (run.waiting.any { it.status == "open" }) return null
        val research = run.workers.filter { it.status == "running" || it.status == "queued" }
        if (research.isNotEmpty()) {
            val n = research.size
            return "Waiting for $n research worker${if (n == 1) "" else "s"}" to research.joinToString("; ") { w ->
                w.name.ifBlank { w.label } + (w.lastLine.takeIf { it.isNotBlank() }?.let { ": $it" } ?: "")
            }
        }
        return "The lead isn’t working right now" to "Its next turn starts on its own; Open lead chat shows what it has done so far."
    }

    fun duration(seconds: Int): String = when {
        seconds < 60 -> "${seconds}s"
        seconds < 3600 -> "${seconds / 60}m ${seconds % 60}s"
        else -> "${seconds / 3600}h ${seconds / 60 % 60}m"
    }

    fun heldNote(run: LeadRun): String? {
        val st = run.start ?: return null
        if (!run.needsStart || st.ready) return null
        val what = if (run.brief?.slice != null) "brief" else "proposal"
        return when (st.block) {
            "questions" -> "The lead asked more questions (above). Answer them or Skip all; Start comes back once it has what it needs."
            "revising" -> {
                val sent = if (st.pending?.kind == "answers") "your answers" else "your change"
                val quote = st.pending?.text?.takeIf { it.isNotBlank() }?.let { ": “$it”" }.orEmpty()
                "The lead is revising the $what after $sent$quote. Start comes back with the new revision."
            }
            else -> null
        }
    }

    /** The lead's turn ended without a new revision. */
    fun keptNote(run: LeadRun): String {
        val k = run.start?.kept ?: return ""
        val what = if (run.brief?.slice != null) "brief" else "proposal"
        return " It kept the $what as it was after your ${if (k.kind == "answers") "answers" else "change"}."
    }

    /** Card head: Proposed structure / Review brief / Brief. */
    fun briefTitle(b: LeadBrief): String = if (b.proposal != null) "Proposed structure (draft)" else if (b.slice != null) "Review brief (draft)" else "Brief"

    /** Line under a draft's title: what a draft means, or that it changed while the work goes on. */
    fun draftNote(b: LeadBrief): String? = when {
        b.proposal == null && b.slice == null -> null
        b.adjusted -> "Adjusted while the work goes on: the workers found a better way for part of it."
        else -> "A draft of the general shape: workers refine it as they read the pages; new removals or compactions come back to you first."
    }

    /** Review brief rows (label, lines) in order; empty ones left out. */
    fun sliceRows(s: SliceBrief): List<Pair<String, List<String>>> = listOf(
        "Topic" to listOf(s.topic), "Slice goal" to listOf(s.goal), "Must contain" to s.must,
        "Must not" to s.mustNot.filter { it.what.isNotBlank() }.map { if (it.where.isNotBlank()) "${it.what} → ${it.where}" else it.what },
        "Now" to listOf(s.now), "Should be" to listOf(s.should), "Gaps" to s.gaps,
    ).map { (k, v) -> k to v.filter { it.isNotBlank() } }.filter { it.second.isNotEmpty() }

    fun moveLine(m: ProposalMove): String = "${m.from} → ${m.to}"

    /**
     * The run's words: the server's `run_control.label` ("Running", "Sleeping", "Waiting on you", "Paused at a
     * limit", the end); "Getting on the same page" / "Re-scoping" while scoping (no server state word for that).
     * Without a control (older server): "Leading" / the phase / the end state.
     */
    fun runLabel(run: LeadRun): String {
        val scoping = run.isActive && run.phase in SCOPING
        run.control?.label?.takeIf { it.isNotBlank() && !scoping }?.let { return it }
        return (if (run.isActive) PHASE[run.phase] else null) ?: runLabel(run.status)
    }

    private val SCOPING = setOf("scoping", "rescoping")

    /** "Waiting for you: <note>" while the lead waits (null = not waiting); web runControl.js `waitHtml`. */
    fun waitLine(w: LeadWait?): String? = w?.let { if (it.note.isNotBlank()) "Waiting for you: ${it.note}" else "Waiting for you" }

    /** Run list row meta (web lead.js `_runsHtml`): "2/5 steps · 1 working · Waiting for you: …" / "… · ended 16
     * Nov 2026 · <result>". */
    fun runRowMeta(r: LeadRunRow, ended: (String) -> String = { DateText.isoDate(it) }): String = listOfNotNull(
        if (r.stepsTotal > 0) "${r.stepsDone}/${r.stepsTotal} steps" else null,
        if (r.isActive) (if (r.workersLive > 0) "${r.workersLive} working" else null) else r.endedAt?.let { "ended ${ended(it)}" },
        if (r.isActive) waitLine(r.wait) else r.result.ifBlank { null },
    ).joinToString(" · ")

    /** Run list row title (goal; the lead chat's name when it has none). */
    fun runRowTitle(r: LeadRunRow): String = r.goal.ifBlank { r.chat.ifBlank { "Run" } }

    /** The run list shows with two runs or more, or beside an active one (Hand off another run). */
    fun showsRunList(runs: List<LeadRunRow>, writable: Boolean): Boolean = runs.size > 1 || (writable && runs.any { it.isActive })

    /** Hand off card title: another run beside active ones. */
    fun handOffTitle(runs: List<LeadRunRow>): String = if (runs.any { it.isActive }) "Hand off another run" else "Hand off to a lead"

    /** "Last run: Ended at a limit (reason) · turns 400/400 · chats 3/100". */
    fun lastRunLine(run: LeadRun): String =
        "Last run: ${runLabel(run)}${if (run.reason.isNotBlank()) " (${run.reason})" else ""}" +
            " · turns ${run.used.turns}/${run.limits.turns} · chats ${run.used.chats}/${run.limits.chats}"

    /** Brief rows (label, lines) in order; empty lists left out. */
    fun briefRows(b: LeadBrief): List<Pair<String, List<String>>> = listOf(
        "Goal" to listOf(b.goal), "Done when" to listOf(b.doneWhen), "In scope" to b.inScope, "Out of scope" to b.outScope,
        "Constraints" to b.constraints, "Assumptions" to b.assumptions, "Open risks and questions" to b.risks,
    ).map { (k, v) -> k to v.filter { it.isNotBlank() } }.filter { it.second.isNotEmpty() }

    /** "Brief · revision 2 · goal" (the fold's head once the plan exists). */
    fun briefHead(b: LeadBrief): String = listOfNotNull("Brief", if (b.revision > 1) "revision ${b.revision}" else null, b.goal.ifBlank { null }).joinToString(" · ")

    /** "Re-scoping: why. New workers wait …" ('' = not re-scoping). */
    fun rescopeLine(run: LeadRun): String = if (run.isActive && run.phase == "rescoping")
        "Re-scoping${run.brief?.rescoping?.takeIf { it.isNotBlank() }?.let { ": $it" } ?: ""}. New workers wait for a revised brief; running ones go on." else ""

    fun tone(s: String): BadgeTone = when (s) {
        "blocked", "failed", "needs_you", "stuck" -> BadgeTone.Error
        "checking" -> BadgeTone.Warn
        "done" -> BadgeTone.Success
        "running" -> BadgeTone.Accent
        else -> BadgeTone.Neutral
    }

    fun duration(hours: Double): String {
        val m = Math.round(hours * 60).toInt().coerceAtLeast(0)
        return if (m >= 60) "${m / 60}h${(m % 60).toString().padStart(2, '0')}m" else "${m}m"
    }

    /** "Leading · 3h12m of 24h · 37/400 turns · 3/100 chats · 2 at once" (web lead.js `_headHtml`). */
    /** Lead.js `_cacheHintHtml` text. */
    fun cacheHint(parallel: Int): String =
        "$parallel workers can run at once on this local model, but each pushes the others' cache out, so every step reads its whole chat again. One at a time keeps the cache."

    fun runLine(run: LeadRun, slots: LeadSlots?): String {
        val bits = mutableListOf(
            "${runLabel(run)} · ${duration(run.used.hours)} of ${run.limits.hours}h",
            "${run.used.turns}/${run.limits.turns} turns",
            "${run.used.chats}/${run.limits.chats} chats",
        )
        if (slots != null) bits += "${slots.parallel} at once"
        RunControlText.walkTurnsLine(run.used.walkTurns)?.let { bits += it }
        return bits.joinToString(" · ")
    }

    /** Stop shows while a worker runs, waits or is blocked; a checking one waits for the lead. */
    fun canStop(w: LeadWorker): Boolean = w.status in setOf("queued", "running", "blocked")

    fun openQuestions(run: LeadRun): List<dev.outis.app.feature.questions.QuestionCard> = run.waiting.filter { it.isOpen }

    /** "Sub-plan · Build pages · 2/5 done". */
    fun subplanLine(p: SubPlan): String = listOf("Sub-plan", p.title.ifBlank { null }, "${p.done}/${p.total.takeIf { it > 0 } ?: p.steps.size} done")
        .filterNotNull().joinToString(" · ")

    fun workerHead(w: LeadWorker): String = "${w.label} ${w.name}".trim()

    fun earlyWorkersNote(ws: List<LeadWorker>): String =
        if (ws.any { it.readOnly }) "Reading for the lead before the plan (read-only: they change nothing)." else "Started before the plan."

    /** Muted line: Other work's reason ("step removed" when its steps are gone), last line without its own plan. */
    fun workerLine(w: LeadWorker, other: Boolean = false): String = listOfNotNull(
        if (other) (if (w.removed) "step removed" else w.reason.ifBlank { null }) else null,
        w.lastLine.takeIf { it.isNotBlank() && w.subplan == null },
    ).joinToString(" · ")

    fun pointerLine(p: StepPointer): String = "↳ ${p.label}, shown under ${p.under}"

    /** "Lead plan · 2/5 done" while running; "Lead plan · Done" / "Stopped" after. */
    fun leadPlanTitle(run: LeadRun, plan: LeadPlan): String =
        if (run.isActive) "Lead plan · ${plan.steps.count { it.done }}/${plan.steps.size} done" else "Lead plan · ${runLabel(run)}"

    /** The lead plan (also after its run), else the newest chat plan; null = none. */
    fun mainPlan(v: LeadView): MainPlan? {
        val run = v.run
        val plan = v.plan
        if (run != null && plan != null && plan.steps.isNotEmpty()) {
            val done = plan.steps.count { it.done }
            val end = if (run.isActive) "" else " · ${runLabel(run)}"
            return MainPlan("Plan · ${plan.title} · $done/${plan.steps.size} done$end",
                plan.steps.map { s ->
                    val one = s.workers.singleOrNull()
                    MainStep(s.text, s.lookKey, one?.label.orEmpty(), one?.sessionId.orEmpty(), s.workers.size,
                        if (s.pointers.isEmpty()) "" else "↳ " + s.pointers.joinToString(", ") { it.label })
                }, run.sessionId, plan.note?.path.orEmpty(), plan.pending, plan.title, done, plan.steps.size, "lead")
        }
        val cp = chatPlans(v).firstOrNull() ?: return null
        val p = cp.plan
        return MainPlan("Plan · ${cp.chat} · ${p.title.ifBlank { "Plan" }} · ${doneOf(p)}",
            p.steps.map { MainStep(it.text, if (it.done) "done" else if (it.state == "current") "running" else "todo", "", "") },
            cp.sessionId, p.note, p.pending.isNotBlank(), p.title.ifBlank { "Plan" }, p.done, p.total.takeIf { it > 0 } ?: p.steps.size, cp.chat)
    }

    /** The project page's live line: "Plan: Recipe site · 1/4 done" (never copied into Goals / Progress). */
    fun pageLine(m: MainPlan?): String = m?.let { "Plan${if (it.where != "lead") " (${it.where})" else ""}: ${it.title} · ${it.done}/${it.total} done" }.orEmpty()

    /** A chat plan this short shows its steps open (web `CHAT_PLAN_OPEN_MAX`). */
    const val CHAT_PLAN_OPEN_MAX = 6

    /** Chat plans, newest first. */
    fun chatPlans(v: LeadView): List<ChatPlan> = v.plans.sortedByDescending { it.updatedAt.orEmpty() }

    /** "2/5 done" of a chat plan. */
    fun doneOf(p: SubPlan): String = "${p.done}/${p.total.takeIf { it > 0 } ?: p.steps.size} done"

    /** "08:00 · 1/4 steps done" today, "Nov 5 · …" before (web lead.js `reportLine`); older reports have only a title. */
    fun reportLine(at: String?, summary: String, title: String, zone: java.time.ZoneId = java.time.ZoneId.systemDefault(),
                   now: java.time.Instant = java.time.Instant.now()): String {
        val t = dev.outis.app.core.ui.RelTime.parse(at)
        val time = t?.let {
            val local = it.atZone(zone)
            if (local.toLocalDate() == now.atZone(zone).toLocalDate()) DateText.time(local)
            else DateText.monthDay(local)
        }
        return listOfNotNull(time, summary.ifBlank { title }.ifBlank { null }).joinToString(" · ")
    }

    fun stepMeta(s: LeadStep): String = listOf(s.check.takeIf { it.isNotBlank() }?.let { "Done-check: $it" }, firstLine(s.result).ifBlank { null })
        .filterNotNull().joinToString(" · ")

    /** "1.2" under lead step 1; "2." in a chat plan. */
    fun subNo(prefix: String, j: Int): String = if (prefix.isNotBlank()) "$prefix.${j + 1}" else "${j + 1}."

    fun firstLine(text: String): String = text.lineSequence().firstOrNull { it.isNotBlank() }.orEmpty()
}

/** `/api/projects/{pid}/lead` (src/projects/routes.py); per-run actions under `/lead/{rid}/...` (a project may run several leads). */
class LeadApi(private val api: OutisApi) {
    private fun base(pid: String) = LeadPaths.base(pid)
    private fun run(pid: String, rid: String) = LeadPaths.run(pid, rid)

    /** Overview: `runs` + the picked run ([rid] when it belongs to the project, else the newest active, else the newest). */
    suspend fun get(pid: String, rid: String? = null): LeadView =
        api.get(base(pid), rid?.takeIf { it.isNotBlank() }?.let { mapOf("run" to it) } ?: emptyMap()).decode(LeadView.serializer())

    /** Always another run (409 only when [sessionId] already leads an active run / is a live worker); the view picks it. */
    suspend fun handOff(pid: String, goal: String, doneWhen: String, hours: Int?, turns: Int?, chats: Int?, sessionId: String? = null): LeadView =
        api.postJson(base(pid), buildJsonObject {
            put("goal", goal); put("done_when", doneWhen)
            sessionId?.takeIf { it.isNotBlank() }?.let { put("session_id", it) }
            hours?.let { put("hours", it) }; turns?.let { put("turns", it) }; chats?.let { put("chats", it) }
        }).decode(LeadView.serializer())

    suspend fun steer(pid: String, rid: String, message: String): LeadView =
        api.postJson("${run(pid, rid)}/steer", buildJsonObject { put("message", message) }).decode(LeadView.serializer())

    suspend fun stopWorker(pid: String, rid: String, wid: String): LeadView =
        api.postJson("${run(pid, rid)}/workers/${wid.encodeURLPathPart()}/stop").decode(LeadView.serializer())

    suspend fun stop(pid: String, rid: String): LeadView = api.postJson("${run(pid, rid)}/stop").decode(LeadView.serializer())

    suspend fun pause(pid: String, rid: String): LeadView = api.postJson("${run(pid, rid)}/pause").decode(LeadView.serializer())

    /** Any pause, or the lead's wait; a limit pause takes `{reset: true, limits?}` (409 when neither reset nor raised enough). */
    suspend fun resume(pid: String, rid: String, body: kotlinx.serialization.json.JsonObject = buildJsonObject { }): LeadView =
        api.postJson("${run(pid, rid)}/resume", body).decode(LeadView.serializer())

    /** Ended run: the same run goes on, counts afresh; [message] = the user's message to the lead. */
    suspend fun restart(pid: String, rid: String, message: String? = null): LeadView =
        api.postJson("${run(pid, rid)}/restart", buildJsonObject { message?.takeIf { it.isNotBlank() }?.let { put("message", it) } })
            .decode(LeadView.serializer())

    /** Workers one at a time ("serial") keep the local model's cache, or "parallel" (the project's: every run). */
    suspend fun workerMode(pid: String, mode: String, rid: String? = null): LeadView =
        api.postJson("${base(pid)}/worker_mode", buildJsonObject { put("mode", mode); rid?.takeIf { it.isNotBlank() }?.let { put("run", it) } })
            .decode(LeadView.serializer())

    /** Start on the brief (Wiki structure project). */
    suspend fun start(pid: String, rid: String): LeadView = api.postJson("${run(pid, rid)}/start").decode(LeadView.serializer())

    /** Change on the brief: the lead revises it; Start still waits. */
    suspend fun change(pid: String, rid: String, message: String, exclude: List<RsExclude> = emptyList()): LeadView =
        api.postJson("${run(pid, rid)}/change", buildJsonObject {
            put("message", message)
            if (exclude.isNotEmpty()) put("exclude", kotlinx.serialization.json.JsonArray(exclude.map { it.json() }))
        }).decode(LeadView.serializer())
}

/** Lead URLs (pure, JVM-tested). */
object LeadPaths {
    fun base(pid: String): String = "/api/projects/$pid/lead"

    /** One run's actions: `/api/projects/{pid}/lead/{rid}`. */
    fun run(pid: String, rid: String): String = "${base(pid)}/${rid.encodeURLPathPart()}"
}

/**
 * Overview tab (web static/js/projects/lead.js): goal + Done when, Waiting on you, the lead plan (each step's
 * worker with Open / Stop and its sub-plan), Message the lead, last report, chat plans; then [page] folded.
 * No run: last run banner, plans, [page], Hand off.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LeadTab(
    ctx: FeatureContext,
    pid: String,
    readOnly: Boolean,
    toast: (String) -> Unit,
    onOpenChat: (String) -> Unit = { ctx.openChat(it) },
    refreshKey: Any? = null,
    mode: LeadMode = LeadMode.Overview,
    onPlanTab: (Int) -> Unit = {},
    focusStep: Int = 0,
    onFocused: () -> Unit = {},
    /** Open another tab of the project: "overview" | "review". */
    onOpenTab: (String) -> Unit = {},
    /** Review tab: the page's questions (filled by the question system). */
    pageQuestions: @Composable (pagePath: String) -> Unit = {},
    /** Review tab: a project as fields (id, last reviewed, archived -> next). */
    reviewProject: @Composable (String, String, () -> Unit) -> Unit = { _, _, _ -> },
    onPause: () -> Unit = {},
    /** The run shown (null = the server picks: newest active, else newest); shared by the tabs. */
    runId: String? = null,
    /** The shown run changed (a pick in the run list, a hand-off's new run). */
    onRun: (String?) -> Unit = {},
    page: androidx.compose.foundation.lazy.LazyListScope.() -> Unit = {},
) {
    val openNote: (String) -> Unit = { path -> ctx.openFeature("notes", path) }
    val api = remember { LeadApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    var view by remember { mutableStateOf<LeadView?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var steer by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var goal by remember { mutableStateOf("") }
    var doneWhen by remember { mutableStateOf("") }
    var limits by remember { mutableStateOf<LimitsInput?>(null) }
    var limitsOpen by remember { mutableStateOf(false) }
    var handOffMore by remember(pid) { mutableStateOf(false) }
    val openSub = remember { mutableStateMapOf<Int, Boolean>() }
    var pageOpen by remember { mutableStateOf<Boolean?>(null) }
    var reportOpen by remember { mutableStateOf(false) }
    var briefOpen by remember { mutableStateOf(false) }
    var change by remember { mutableStateOf("") }
    val rsApi = remember { RsApi(ctx.container.api) }
    val walkApi = remember { WalkApi(ctx.container.api) }
    val questionsApi = remember { dev.outis.app.feature.questions.QuestionsApi(ctx.container.api) }
    val notesApi = remember { dev.outis.app.feature.notes.NotesApi(ctx.container.api) }
    val excl = remember { mutableStateMapOf<String, RsExclude>() }
    var rsTree by remember { mutableStateOf<RsTree?>(null) }
    var rsError by remember { mutableStateOf<String?>(null) }
    var rsReload by remember { mutableIntStateOf(0) }
    val folds = rememberPlanFolds()
    var planOpen by remember(pid) { mutableStateOf(folds.open(pid)) }
    val board = remember { BoardApi(ctx.container.api) }
    var detailStep by remember { mutableStateOf<Int?>(null) }
    var detailWorker by remember { mutableStateOf<String?>(null) }
    var keptSince by remember(pid) { mutableStateOf<List<SinceItem>?>(null) }
    var firstSeenAt by remember(pid) { mutableStateOf<String?>(null) }
    var sinceCleared by remember(pid) { mutableStateOf(false) }
    val openStep: (Int) -> Unit = { n -> detailWorker = null; detailStep = n }
    val openWorkerDetail: (String) -> Unit = { id -> detailStep = null; detailWorker = id }
    val openOutput: (OutputItem) -> Unit = { o ->
        when (o.kind) {
            "page" -> if (o.path.isNotBlank()) openNote(o.path)
            "document" -> BoardText.documentId(o.href).takeIf { it.isNotBlank() }?.let { ctx.openFeature("library", it) }
            else -> toast(o.path.ifBlank { o.label })
        }
    }

    val pollLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(pid, runId, reload, refreshKey) {
        val toolPoll = dev.outis.app.core.platform.events.JobPoll(LeadText.ACTIVITY_POLL_MS)
        while (true) {
            dev.outis.app.core.ui.awaitResumed(pollLifecycle)
            try {
                view = api.get(pid, runId); error = null
            } catch (e: Exception) {
                if (view == null) error = e.userText()
            }
            if (view?.reviewWalk?.ahead?.state == "preparing") { delay(LeadText.ACTIVITY_POLL_MS); continue }
            if (view?.runs?.any { it.isActive } != true && view?.run?.isActive != true) break
            if (view?.run?.activity?.running == true) {
                val ms = toolPoll.nextMs()
                delay(ms); toolPoll.advance(ms)
                continue
            }
            do { delay(5000); dev.outis.app.core.ui.awaitResumed(pollLifecycle) } while (dev.outis.app.core.platform.events.LiveEvents.streamUp)
        }
    }

    fun act(block: suspend () -> LeadView, done: String? = null) {
        if (busy) return
        busy = true
        scope.runAction({ toast(it) }, always = { busy = false }) {
            val nv = block(); view = nv; done?.let(toast)
            val rid = nv.run?.id
            if (rid != null && rid != runId) onRun(rid) else reload++
        }
    }

    LaunchedEffect(pid, firstSeenAt, mode) {
        val at = firstSeenAt ?: return@LaunchedEffect
        if (mode != LeadMode.Overview) return@LaunchedEffect
        delay(SEEN_DWELL_MS)
        attempt { board.seen(pid, at, runId) }
    }
    val v = view
    if (v != null && mode == LeadMode.Overview && firstSeenAt == null && v.serverNow != null) {
        firstSeenAt = v.serverNow
        keptSince = v.since.items
    }
    if (v == null) {
        error?.let { ErrorBlock(it, onRetry = { error = null; reload++ }) } ?: EmptyState("Loading the lead…")
        return
    }
    val run = v.run
    val showsTree = run != null && RsText.hasProposal(run.brief)
    LaunchedEffect(pid, run?.id, run?.brief?.revision, run?.brief?.at, showsTree, rsReload) {
        rsTree = null; rsError = null; excl.clear()
        if (!showsTree) return@LaunchedEffect
        try { rsTree = rsApi.tree(pid, run!!.id) } catch (e: Exception) { rsError = e.userText() }
    }
    @Composable
    fun Control(r: LeadRun, here: String, showStop: Boolean = true) {
        val c = r.control ?: return
        val a = RunControlText.primary(c)
        val onTab = a != null && when (a.kind) {
            "hand_off" -> here == "overview"
            "start" -> here == "overview" && r.needsStart
            "answer" -> (a.tab ?: "overview") == here
            else -> false
        }
        val shown = if (onTab) c.copy(action = null) else c
        RunControlBar(api, pid, r.id, shown, r.limits, v.limitCaps, onChanged = { nv -> nv?.let { view = it }; reload++ },
            onOpen = { tab -> if (tab != here) onOpenTab(tab) }, toast = toast, showStop = showStop && !readOnly, wait = r.wait)
    }
    fun stopWorker(w: LeadWorker) { val rid = run?.id ?: return; act({ api.stopWorker(pid, rid, w.id) }, "${w.label} stopped") }
    val main = LeadText.mainPlan(v)
    fun answerChange(p: PendingChange, approve: Boolean) = act({
        board.answerChange(p.planId, p.changeId, approve); api.get(pid, run?.id)
    }, if (approve) "Plan change approved" else "Plan change rejected")
    if (run != null && (detailStep != null || detailWorker != null)) {
        StepDetailSheet(pid, run.id, detailStep, detailWorker, board, v.serverNow, refreshKey,
            onClose = { detailStep = null; detailWorker = null }, onOpenChat = onOpenChat, onOpen = openOutput,
            onChanged = { reload++ }, toast = toast)
    }
    if (mode == LeadMode.Review) {
        val alone = v.reviewWalk
        val shown = when {
            alone == null -> run
            run?.isActive == true -> run.copy(reviewWalk = alone)
            else -> LeadRun(id = "", reviewSlice = LeadReviewSlice(list = alone.list), reviewWalk = alone)
        }
        if (shown == null) { EmptyState("No review run yet: hand the project to a lead on the Overview."); return }
        ReviewTab(shown, notesApi, busy,
            control = { if (alone == null || shown.control?.state == "paused") Control(shown, "review") },
            onGo = { go, path -> act({ walkApi.move(pid, go, path, at = alone?.current?.path) }) },
            onApply = { rid, paths -> act({ walkApi.apply(pid, rid, paths) }, "Applied: undo it from Activity") },
            onDismiss = { rid -> act({ walkApi.dismiss(pid, rid) }, "Dismissed") },
            onSteer = { text, done -> act({ api.steer(pid, shown.id, text).also { done() } }, "Sent to the lead") },
            openNote = openNote, pageQuestions = pageQuestions, reviewProject = reviewProject, onPause = onPause)
        return
    }
    if (mode == LeadMode.Plan) {
        PlanTab(v, pid, board, openSub, onOpenChat, openNote, if (busy) null else ::stopWorker, focusStep, onFocused,
            openStep, openWorkerDetail, openOutput, folds)
        return
    }
    val sinceItems = if (sinceCleared) v.since.items else BoardText.mergeSince(keptSince.orEmpty(), v.since.items)
    val leadPlan = v.plan?.takeIf { run != null && it.steps.isNotEmpty() }
    @Composable
    fun HandOffCard() {
        OutisCard(title = LeadText.handOffTitle(v.runs)) {
            Text("A lead chat plans the work, runs each step in a worker chat of this project and reports back. Its plan and questions then show at the top of this Overview.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            OutisTextField(goal, { goal = it }, Modifier.fillMaxWidth(), label = "Goal", singleLine = false, minLines = 2)
            OutisTextField(doneWhen, { doneWhen = it }, Modifier.fillMaxWidth(), label = "Done when", singleLine = false, minLines = 2)
            val lim = limits ?: LimitsInput(v.limits)
            LeadLimitsFields(lim, { limits = it }, limitsOpen, { limitsOpen = !limitsOpen })
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Hand off", enabled = goal.isNotBlank() && !busy, loading = busy, small = true, onClick = {
                    val caps = v.limitCaps
                    act({ api.handOff(pid, goal.trim(), doneWhen.trim(), lim.hours(caps), lim.turns(caps), lim.chats(caps)).also {
                        goal = ""; doneWhen = ""; handOffMore = false
                    } }, "Handed off: the lead is planning")
                })
                if (handOffMore) GhostButton("Cancel", small = true, onClick = { handOffMore = false })
            }
        }
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        if (LeadText.showsRunList(v.runs, !readOnly)) item {
            RunList(v.runs, run?.id, onPick = { rid ->
                // text typed for this run must not reach the other one
                steer = ""; change = ""; detailStep = null; detailWorker = null; openSub.clear(); onRun(rid)
            },
                onHandOff = if (!readOnly && v.runs.any { it.isActive } && !handOffMore && run?.isActive == true) ({ handOffMore = true }) else null)
        }
        if (run != null && run.isActive && handOffMore && !readOnly) item { HandOffCard() }
        if (run == null || !run.isActive) {
            if (run != null) item {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Banner(LeadText.lastRunLine(run))
                    Control(run, "overview", showStop = false)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        GhostButton("Open lead chat", icon = OutisIcons.Chat, small = true, onClick = { onOpenChat(run.sessionId) })
                    }
                }
            }
            if (leadPlan != null && main != null) item {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    SummaryBlock(v.summary)
                    CompactSteps(leadPlan, run, v.serverNow, openStep) { MainPlanLinks(main, onPlanTab, onOpenChat, openNote) }
                }
            } else item { MainPlanCard(main, run != null, onPlanTab, onOpenChat, openNote) }
            if (v.outputs.total > 0) item { OutputsLine(v.outputs.total, onPlanTab) }
            item { PagePlanLine(main, onPlanTab) }
            page()
            if (RunControlText.canHandOff(run)) item {
                if (readOnly) EmptyState("Archived: restore the project to hand it to a lead.")
                else HandOffCard()
            }
            return@LazyColumn
        }
        item {
            OutisCard {
                if (RsText.isStartKind(run)) RsStepper(run)
                Text(run.goal, style = MaterialTheme.typography.titleSmall)
                if (run.doneWhen.isNotBlank()) Text("Done when: ${run.doneWhen}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Control(run, "overview")
                Text(LeadText.runLine(run, v.slots), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                SummaryBlock(WalkText.summaryLine(run.reviewWalk)?.let { v.summary.copy(line = it) } ?: v.summary)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Open lead chat", icon = OutisIcons.Chat, small = true, onClick = { onOpenChat(run.sessionId) })
                    if (run.reviewSlice != null) GhostButton("Open Review tab", small = true, onClick = { onOpenTab("review") })
                }
            }
        }
        if (sinceItems.isNotEmpty() || v.since.outputs > 0) item {
            SinceCard(sinceItems, v.since.more, v.since.outputs,
                onSeen = { sinceCleared = true; keptSince = emptyList(); act({ board.seen(pid, v.serverNow, run.id) }) },
                onOutputs = { onPlanTab(OUTPUTS_FOCUS) }, onStep = openStep, onOpenChat = onOpenChat)
        }
        BoardText.pendingChanges(v).forEach { pc -> item { PendingChangeCard(pc, busy) { ok -> answerChange(pc, ok) } } }
        if (v.now.isNotEmpty()) item { NowCard(v.now, v.serverNow, openStep, openWorkerDetail) }
        // Lead.js `_cacheHintHtml`: one-click choice, never automatic
        v.slots?.takeIf { it.suggestOneAtATime && run.status == "active" }?.let { s ->
            item {
                OutisCard {
                    Text(LeadText.cacheHint(s.parallel), style = MaterialTheme.typography.bodySmall)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        PrimaryButton("Run workers one at a time to keep the model cache", small = true, enabled = !busy,
                            onClick = { act({ api.workerMode(pid, "serial", run.id) }, "Workers now run one at a time") })
                        GhostButton("In parallel", small = true, enabled = !busy,
                            onClick = { act({ api.workerMode(pid, "parallel", run.id) }, "Workers run in parallel") })
                    }
                }
            }
        }
        val pastRounds = RsText.isStartKind(run) || run.phase != "working"
        if (run.waiting.any { it.isOpen || dev.outis.app.feature.questions.QuestionCards.isSent(it) } ||
            (pastRounds && dev.outis.app.feature.questions.QuestionCards.earlier(run.waiting).isNotEmpty())) item {
            dev.outis.app.feature.questions.QuestionCardList(run.waiting, questionsApi, onChanged = { reload++ },
                showEarlier = pastRounds, openNote = openNote, toast = toast)
        }
        LeadText.rescopeLine(run).takeIf { it.isNotBlank() }?.let { line -> item { Banner(line, tone = BannerTone.Warn) } }
        if (run.phase != "scoping") LeadText.activity(run)?.let { (head, sub) -> item { ActivityLine(head, sub, run.activity?.running == true) } }
        val hasPlan = v.plan?.steps?.isNotEmpty() == true
        val brief = run.brief
        if (run.needsStart) item {
            OutisCard {
                val held = LeadText.heldNote(run)
                if (held != null) Banner(held, tone = BannerTone.Warn)
                else if (excl.isEmpty()) Banner(LeadText.startNote(brief) + LeadText.keptNote(run), tone = BannerTone.Warn, actionLabel = "Start", onAction = { act({ api.start(pid, run.id) }, "Started: the lead plans the moves") })
                else Banner(LeadText.SEND_FIRST, tone = BannerTone.Warn)
                if (held == null) {
                    OutisTextField(change, { change = it }, Modifier.fillMaxWidth(), placeholder = "What to do differently (the lead revises the proposal)…", singleLine = false, minLines = 2)
                    GhostButton("Send change", icon = OutisIcons.Send, small = true, enabled = (change.isNotBlank() || excl.isNotEmpty()) && !busy, onClick = {
                        val text = change.trim()
                        val left = excl.values.toList()
                        act({ api.change(pid, run.id, text, left).also { change = ""; excl.clear() } }, "Sent: the lead revises the proposal")
                    })
                }
            }
        }
        if (brief != null) item {
            BriefCard(brief, folded = hasPlan && !run.needsStart, open = briefOpen, onToggle = { briefOpen = !briefOpen },
                panel = if (!showsTree) null else ({
                    RestructurePanel(rsTree, rsError, wait = run.needsStart, excl = excl, busy = busy,
                        onExclude = { x, on -> if (on) excl[x.key] = x else excl.remove(x.key) },
                        onSend = {
                            val left = excl.values.toList()
                            act({ api.change(pid, run.id, "", left).also { excl.clear() } }, "Sent: the lead revises the proposal")
                        },
                        openNote = openNote, onRetry = { rsReload++ })
                }))
        }
        else if (run.phase == "scoping") item {
            OutisCard(title = "Getting on the same page") {
                LeadText.activity(run)?.let { (head, sub) -> ActivityLine(head, sub, run.activity?.running == true) }
                Text(if (RsText.isStartKind(run)) "The lead reads the wiki’s structure and the pages it can’t place, then asks what is unclear before it proposes anything."
                    else "The lead reads the project, then writes a brief of what it understood, or asks what is unclear. Workers start once the brief is written; the plan then shows here.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        }
        if (main != null) item {
            FoldLine(main.head, planOpen, { planOpen = !planOpen; folds.set(pid, planOpen) }, style = MaterialTheme.typography.titleSmall)
        }
        if (main == null && run.workers.isNotEmpty()) item {
            OutisCard(title = "Workers") {
                Text(LeadText.earlyWorkersNote(run.workers), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                run.workers.forEach { w -> TreeWorker(w, run, onOpenChat, null, openNote, other = true, onDetail = { onOpenChat(w.sessionId) }) }
            }
        }
        if (main == null || planOpen) item {
            if (leadPlan != null && main != null) CompactSteps(leadPlan, run, v.serverNow, openStep) { MainPlanLinks(main, onPlanTab, onOpenChat, openNote) }
            else MainPlanCard(main, true, onPlanTab, onOpenChat, openNote)
        }
        if (v.outputs.total > 0) item { OutputsLine(v.outputs.total, onPlanTab) }
        item {
            OutisCard(title = "Message the lead") {
                Text("Posts in the lead chat as your words; it reads it at its next step.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                OutisTextField(steer, { steer = it }, Modifier.fillMaxWidth(), placeholder = "Change course, add a constraint…", singleLine = false, minLines = 2)
                PrimaryButton("Send", icon = OutisIcons.Send, small = true, enabled = steer.isNotBlank() && !busy, onClick = {
                    val text = steer.trim()
                    act({ api.steer(pid, run.id, text).also { steer = "" } }, "Sent to the lead")
                })
            }
        }
        run.lastReport?.let { r ->
            item {
                Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    FoldLine("Last report · " + LeadText.reportLine(r.at, r.summary, r.title), reportOpen, { reportOpen = !reportOpen },
                        style = MaterialTheme.typography.bodyMedium, maxLines = 2)
                    if (reportOpen) OutisCard { Text(r.body, style = MaterialTheme.typography.bodySmall) }
                }
            }
        }
        val showPage = pageOpen ?: false
        item {
            FoldLine("Project page: goals, log, rules", showPage, { pageOpen = !showPage }, style = MaterialTheme.typography.titleSmall)
        }
        if (showPage) {
            item { PagePlanLine(main, onPlanTab) }
            page()
        }
    }
}

enum class LeadMode { Overview, Plan, Review }

/** The project's runs (active first, then finished with their result line); a tap opens that run. */
@Composable
private fun RunList(runs: List<LeadRunRow>, shown: String?, onPick: (String) -> Unit, onHandOff: (() -> Unit)?) {
    OutisCard(title = "Runs", count = runs.size) {
        if (runs.size > 1) runs.forEach { r ->
            val cur = r.id == shown
            Column(Modifier.fillMaxWidth().clickable(enabled = !cur) { onPick(r.id) }.padding(vertical = Space.xs),
                verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    r.control?.let { RunBadge(it) } ?: Badge(LeadText.runLabel(r.status))
                    Text(LeadText.runRowTitle(r), Modifier.weight(1f), style = if (cur) MaterialTheme.typography.titleSmall else MaterialTheme.typography.bodyMedium,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                    if (cur) Text("Shown", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
                LeadText.runRowMeta(r).takeIf { it.isNotBlank() }?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
        }
        onHandOff?.let { GhostButton("Hand off another run", icon = OutisIcons.Plus, small = true, onClick = it) }
    }
}

/** [LeadTab] focusStep that scrolls the Plan tab to its Outputs section. */
const val OUTPUTS_FOCUS = -1
private const val SEEN_DWELL_MS = 8000L

/** Open Plan tab / plan / chat links above the compact steps. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MainPlanLinks(m: MainPlan, onPlanTab: (Int) -> Unit, onOpenChat: (String) -> Unit, openNote: (String) -> Unit) {
    Text(m.head, style = MaterialTheme.typography.titleSmall)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        dev.outis.app.core.ui.components.LinkButton("Open Plan tab", onClick = { onPlanTab(0) })
        PlanLinks(m.note, m.sessionId, onOpenChat, openNote)
    }
}

/** "12 outputs · Show": the Plan tab's Outputs section. */
@Composable
private fun OutputsLine(total: Int, onPlanTab: (Int) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text("$total output${if (total == 1) "" else "s"}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        dev.outis.app.core.ui.components.LinkButton("Show", onClick = { onPlanTab(OUTPUTS_FOCUS) })
    }
}

/** Overview's main plan: top-level steps (tap = that step in the Plan tab), worker link, Open Plan tab / plan / chat. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MainPlanCard(m: MainPlan?, hasRun: Boolean, onPlanTab: (Int) -> Unit, onOpenChat: (String) -> Unit, openNote: (String) -> Unit) {
    if (m == null) {
        OutisCard(title = "Plan") {
            Text(if (hasRun) "The lead has not proposed a plan yet." else "No plans in this project yet. Hand off to a lead below, or ask for a plan in any of its chats.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        return
    }
    OutisCard(title = m.head) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            dev.outis.app.core.ui.components.LinkButton("Open Plan tab", onClick = { onPlanTab(0) })
            PlanLinks(m.note, m.sessionId, onOpenChat, openNote)
        }
        if (m.pending) PendingLine(m.sessionId, onOpenChat)
        m.steps.forEachIndexed { i, s ->
            Row(Modifier.fillMaxWidth().clickable { onPlanTab(i + 1) }.padding(vertical = Space.xxs),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("${i + 1}. ${s.text}", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f, fill = false))
                Badge(LeadText.word(s.state), tone = LeadText.tone(s.state))
                if (s.worker.isNotBlank() && s.workerChat.isNotBlank()) dev.outis.app.core.ui.components.LinkButton(s.worker, onClick = { onOpenChat(s.workerChat) })
                else if (s.count > 1) Text("${s.count} workers", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                if (s.pointers.isNotBlank()) Text(s.pointers, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        }
    }
}

/** The brief: open before the plan exists, a fold above the plan after (web lead.js `_briefHtml`). */
@Composable
private fun BriefCard(b: LeadBrief, folded: Boolean, open: Boolean, onToggle: () -> Unit, panel: (@Composable () -> Unit)? = null) {
    val rows = LeadText.briefRows(b)
    if (folded) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            FoldLine(LeadText.briefHead(b), open, onToggle, style = MaterialTheme.typography.bodyMedium, maxLines = 2)
            if (open) OutisCard { BriefRows(rows); b.slice?.let { BriefRows(LeadText.sliceRows(it)) }; panel?.invoke(); b.proposal?.let { ProposalWhy(it) } }
        }
        return
    }
    val head = LeadText.briefTitle(b)
    OutisCard(title = if (b.revision > 1) "$head · revision ${b.revision}" else head) {
        LeadText.draftNote(b)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        BriefRows(rows); b.slice?.let { BriefRows(LeadText.sliceRows(it)) }; panel?.invoke(); b.proposal?.let { ProposalWhy(it) }
    }
}

/** Proposal "Why" under the resulting tree ([RestructurePanel] draws the rest). */
@Composable
private fun ProposalWhy(p: LeadProposal) {
    if (p.why.isBlank()) return
    Text("Why", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
    Text(p.why, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun BriefRows(rows: List<Pair<String, List<String>>>) {
    rows.forEach { (label, lines) ->
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        lines.forEach { Text(if (lines.size > 1 || label !in LeadText.PLAIN_ROWS) "• $it" else it, style = MaterialTheme.typography.bodySmall) }
    }
}

/** Overview plan fold per project, remembered on this device. */
class PlanFolds(context: android.content.Context) {
    private val sp = context.applicationContext.getSharedPreferences("outis_project_folds", android.content.Context.MODE_PRIVATE)
    fun open(pid: String): Boolean = sp.getBoolean("plan:$pid", true)
    fun set(pid: String, open: Boolean) { sp.edit().apply { if (open) remove("plan:$pid") else putBoolean("plan:$pid", false) }.apply() }
    /** Plan tab view per project: Board (true) or Tree. */
    fun board(pid: String): Boolean = sp.getBoolean("board:$pid", false)
    fun setBoard(pid: String, on: Boolean) { sp.edit().apply { if (on) putBoolean("board:$pid", true) else remove("board:$pid") }.apply() }
}

@Composable
private fun rememberPlanFolds(): PlanFolds {
    val context = androidx.compose.ui.platform.LocalContext.current
    return remember(context) { PlanFolds(context) }
}

/** The project page's live plan line with a link to the Plan tab. */
@Composable
private fun PagePlanLine(m: MainPlan?, onPlanTab: (Int) -> Unit) {
    val line = LeadText.pageLine(m)
    if (line.isBlank()) return
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f, fill = false))
        dev.outis.app.core.ui.components.LinkButton("Open Plan tab", onClick = { onPlanTab(0) })
    }
}

@Composable
private fun PlanLinks(note: String, sid: String, onOpenChat: (String) -> Unit, openNote: (String) -> Unit) {
    if (note.isNotBlank()) dev.outis.app.core.ui.components.LinkButton("Open plan", onClick = { openNote(note) })
    if (sid.isNotBlank()) dev.outis.app.core.ui.components.LinkButton("Open chat", onClick = { onOpenChat(sid) })
}

@Composable
private fun PendingLine(sid: String, onOpenChat: (String) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text("A plan change is waiting for you", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.warn)
        if (sid.isNotBlank()) dev.outis.app.core.ui.components.LinkButton("Open chat", onClick = { onOpenChat(sid) })
    }
}

/** Plan tab: Tree (the lead plan, each worker's plan under its step) or Board (columns), filters, outputs,
 *  then other chats' plans. A step opens its detail sheet. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlanTab(v: LeadView, pid: String, board: BoardApi, openSub: MutableMap<Int, Boolean>, onOpenChat: (String) -> Unit,
                    openNote: (String) -> Unit, onStop: ((LeadWorker) -> Unit)?, focusStep: Int, onFocused: () -> Unit,
                    onStep: (Int) -> Unit, onWorker: (String) -> Unit, onOutput: (OutputItem) -> Unit, folds: PlanFolds) {
    val run = v.run
    val lead = v.plan?.takeIf { run != null && it.steps.isNotEmpty() }
    val chats = LeadText.chatPlans(v)
    var briefOpen by remember { mutableStateOf(false) }
    var boardView by remember(pid) { mutableStateOf(folds.board(pid)) }
    var filter by remember(pid) { mutableStateOf(PlanFilter()) }
    val list = androidx.compose.foundation.lazy.rememberLazyListState()
    LaunchedEffect(focusStep) {
        if (focusStep == OUTPUTS_FOCUS && lead != null) { list.animateScrollToItem(OUTPUTS_ITEM); onFocused() }
        else if (focusStep > 0 && lead != null) { list.animateScrollToItem(OUTPUTS_ITEM - 1); onFocused() }
    }
    LazyColumn(Modifier.fillMaxSize(), state = list, contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        if (lead == null && chats.isEmpty()) {
            item { EmptyState("No plans in this project yet. Hand off to a lead on the Overview, or ask for a plan in any of its chats (Plan).") }
            return@LazyColumn
        }
        item { run?.brief?.let { b -> BriefCard(b, folded = true, open = briefOpen, onToggle = { briefOpen = !briefOpen }) } }
        item {
            if (lead != null) Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                SummaryBlock(v.summary)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    dev.outis.app.core.ui.components.Pill("Tree", selected = !boardView, onClick = { boardView = false; folds.setBoard(pid, false) })
                    dev.outis.app.core.ui.components.Pill("Board", selected = boardView, onClick = { boardView = true; folds.setBoard(pid, true) })
                }
                FilterRow(v, filter) { filter = it }
            }
        }
        item {
            if (lead != null) {
                if (boardView) BoardList(v, filter, onStep, onWorker)
                else {
                    val title = if (run!!.isActive) "Lead plan · ${lead.title} · ${lead.steps.count { it.done }}/${lead.steps.size} done"
                        else "Lead plan · ${LeadText.runLabel(run)} · ${lead.title} · ${lead.steps.count { it.done }}/${lead.steps.size} done"
                    Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                        LeadPlanCard(title, lead, run, openSub, onOpenChat, if (run.isActive) onStop else null, openNote, focusStep, filter, onStep)
                        val others = lead.other.filter { BoardText.keepWorker(it, filter) }
                        if (others.isNotEmpty()) OutisCard(title = "Other work", count = others.size) {
                            others.forEach { w -> TreeWorker(w, run, onOpenChat, if (run.isActive) onStop else null, openNote, other = true, onDetail = { onWorker(w.id) }) }
                        }
                    }
                }
            }
        }
        item { if (lead != null) OutputsCard(v, pid, board, onOutput) }
        if (chats.isNotEmpty()) item { ChatPlansCard(chats, onOpenChat, openNote, if (lead != null) "Other chat plans" else "Plans") }
    }
}

private const val OUTPUTS_ITEM = 3

/** The lead's plan: steps with state, done-check · result, the worker link (and Stop), its own plan expanded (1.1, 1.2 …,
 *  read-only; Open plan) or, without one, the worker's last line. Tap a step: its detail. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LeadPlanCard(title: String, plan: LeadPlan, run: LeadRun?, openSub: MutableMap<Int, Boolean>, onOpenChat: (String) -> Unit,
                         onStop: ((LeadWorker) -> Unit)?, openNote: (String) -> Unit, focusStep: Int = 0,
                         filter: PlanFilter = PlanFilter(), onStep: (Int) -> Unit = {}) {
    OutisCard(title = title) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PlanLinks(plan.note?.path.orEmpty(), run?.sessionId ?: plan.sessionId.orEmpty(), onOpenChat, openNote)
        }
        val shown = plan.steps.mapIndexed { i, s -> BoardText.stepNo(s, i) to s }.filter { BoardText.keepStep(it.second, filter) }
        if (shown.isEmpty()) Text("No step matches the filters.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        shown.forEach { (n, s) ->
            val focused = focusStep == n
            Column(Modifier.fillMaxWidth().let { if (focused) it.background(MaterialTheme.colorScheme.primary.copy(alpha = 0.10f)) else it },
                verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Row(Modifier.fillMaxWidth().clickable { onStep(n) }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text("$n. ${s.text}", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f, fill = false))
                    Badge(LeadText.word(s.lookKey), tone = LeadText.tone(s.lookKey))
                }
                MiniProgress(s.subDone, s.subTotal)
                LeadText.stepMeta(s).takeIf { it.isNotBlank() }?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                BoardText.pointerNames(s, run).takeIf { it.isNotBlank() }?.let { line ->
                    Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
                s.workers.forEach { w -> TreeWorker(w, run, onOpenChat, onStop, openNote, Modifier.padding(start = Space.md), onDetail = { onStep(n) }) }
            }
        }
    }
}

/** One worker of the tree in full: slot (2a), name, state, covers, its last line or reason, its own plan as
 *  2a.1 … (read-only), Open / Plan / Stop. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TreeWorker(w: LeadWorker, run: LeadRun?, onOpenChat: (String) -> Unit, onStop: ((LeadWorker) -> Unit)?,
                       openNote: (String) -> Unit, modifier: Modifier = Modifier, other: Boolean = false, onDetail: () -> Unit = {}) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(Modifier.clickable(onClick = onDetail), verticalArrangement = Arrangement.Center, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                StateDot(w.lookKey)
                Text((if (w.slot.isNotBlank()) "${w.slot} " else "") + w.name.ifBlank { w.label }, style = MaterialTheme.typography.bodyMedium)
            }
            Badge(LeadText.word(w.lookKey), tone = LeadText.tone(w.lookKey))
            if (w.covers.isNotBlank()) Badge("covers ${w.covers}")
            if (w.readOnly) Badge("read-only", tone = BadgeTone.Neutral)
        }
        LeadText.workerLine(w, other).takeIf { it.isNotBlank() }?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        w.subplan?.let { sp ->
            SubSteps(sp.steps, Modifier.padding(start = Space.md), prefix = w.slot.ifBlank { w.label })
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Open chat", icon = OutisIcons.OpenExternal, small = true, onClick = { onOpenChat(w.sessionId) })
            w.subplan?.note?.takeIf { it.isNotBlank() }?.let { n -> GhostButton("Plan", small = true, onClick = { openNote(n) }) }
            if (run?.isActive == true && LeadText.canStop(w) && onStop != null) {
                GhostButton("Stop", icon = OutisIcons.Stop, small = true, onClick = { onStop(w) })
            }
        }
    }
}

@Composable
private fun SubSteps(steps: List<SubStep>, modifier: Modifier, prefix: String = "") {
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        steps.forEachIndexed { j, st ->
            val state = if (st.done) "done" else st.state
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text(LeadText.subNo(prefix, j) + " " + st.text, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f, fill = false))
                Badge(LeadText.word(if (state == "current") "running" else state), tone = LeadText.tone(if (state == "current") "running" else state))
            }
            if (st.result.isNotBlank()) Text(st.result, Modifier.padding(start = Space.lg), style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** Other project chats' current plans, newest first: each its own small tree, open when short; Open plan / chat. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ChatPlansCard(plans: List<ChatPlan>, onOpenChat: (String) -> Unit, openNote: (String) -> Unit, title: String) {
    val open = remember { mutableStateMapOf<String, Boolean>() }
    OutisCard(title = title, count = plans.size) {
        plans.forEach { cp ->
            val key = cp.plan.id.ifBlank { cp.sessionId }
            val shown = open[key] ?: (cp.plan.steps.size <= LeadText.CHAT_PLAN_OPEN_MAX)
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    FoldLine(cp.chat + (if (cp.archived) " (archived)" else "") + " · " + cp.plan.title.ifBlank { "Plan" } + " · " + LeadText.doneOf(cp.plan),
                        shown, { open[key] = !shown }, Modifier.weight(1f, fill = false), color = MaterialTheme.colorScheme.onSurface,
                        style = MaterialTheme.typography.bodyMedium, maxLines = 2, fill = false)
                    if (cp.plan.status.isNotBlank()) Badge(cp.plan.status, tone = LeadText.tone(if (cp.plan.status == "done") "done" else if (cp.plan.status == "approved") "running" else "todo"))
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) { PlanLinks(cp.plan.note, cp.sessionId, onOpenChat, openNote) }
                if (cp.plan.pending.isNotBlank()) PendingLine(cp.sessionId, onOpenChat)
                if (shown) SubSteps(cp.plan.steps, Modifier.padding(start = Space.md))
            }
        }
    }
}

/** The lead's live turn before work starts (scoping, re-scoping, revising): dot + "working · time · steps" + now. */
@Composable
private fun ActivityLine(head: String, sub: String, running: Boolean) {
    val c = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        if (running) StateDot("running")
        Column(Modifier.weight(1f)) {
            Text(head, style = MaterialTheme.typography.bodySmall)
            if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.labelSmall, color = c.muted)
        }
    }
}
