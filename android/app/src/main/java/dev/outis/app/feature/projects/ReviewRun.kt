package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.events.LiveEvents
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.awaitResumed
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.FoldLine
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.questions.QuestionCard
import dev.outis.app.feature.questions.QuestionCardList
import dev.outis.app.feature.questions.QuestionCards
import dev.outis.app.feature.questions.QuestionsApi
import dev.outis.app.feature.workspace.ui.ErrorBlock
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** A review or Restructure at work (src/projects/guided.py): one chat with a goal, a plan and helpers.
 * status: active | done | stopped; phase: scoping | awaiting_start | working. */
@Serializable
data class GuidedRun(
    val id: String = "",
    @SerialName("project_id") val projectId: String = "",
    @SerialName("project_kind") val projectKind: String = "",
    @SerialName("session_id") val sessionId: String = "",
    val goal: String = "",
    @SerialName("done_when") val doneWhen: String = "",
    val status: String = "active",
    val phase: String = "working",
    /** Brief written, the user's Start comes first. */
    @SerialName("needs_start") val needsStart: Boolean = false,
    val start: RunStart? = null,
    val brief: RunBrief? = null,
    val waiting: List<QuestionCard> = emptyList(),
    @SerialName("questions_answered") val questionsAnswered: Int = 0,
    /** Newest question round. */
    val round: Int = 0,
    @SerialName("review_slice") val reviewSlice: ReviewSlice? = null,
    @SerialName("review_walk") val reviewWalk: ReviewWalk? = null,
    val control: RunControl? = null,
) {
    val isActive: Boolean get() = status == "active"
}

/** `GET /api/projects/{pid}/review/run`; [reviewWalk] = the walk of a review the user walks alone, run or not. */
@Serializable
data class RunView(val run: GuidedRun? = null, @SerialName("review_walk") val reviewWalk: ReviewWalk? = null) {
    /** The run as the screens show it (null = nothing yet). */
    fun shown(): GuidedRun? = when {
        reviewWalk == null -> run
        run?.isActive == true -> run.copy(reviewWalk = reviewWalk)
        else -> GuidedRun(reviewSlice = ReviewSlice(list = reviewWalk.list), reviewWalk = reviewWalk)
    }
}

/** Start on the brief: ready, or held (`questions` open | the agent `revising` after a change or answers). */
@Serializable
data class RunStart(val ready: Boolean = false, val block: String = "", val pending: RunPending? = null, val kept: RunPending? = null)

@Serializable
data class RunPending(val kind: String = "", val text: String = "")

@Serializable
data class RunBrief(
    val goal: String = "",
    @SerialName("done_when") val doneWhen: String = "",
    @SerialName("in_scope") val inScope: List<String> = emptyList(),
    @SerialName("out_scope") val outScope: List<String> = emptyList(),
    val constraints: List<String> = emptyList(),
    val assumptions: List<String> = emptyList(),
    val risks: List<String> = emptyList(),
    val revision: Int = 1,
    /** When this revision was written (the resulting tree reloads per revision). */
    val at: String? = null,
    /** Proposed structure (Restructure). */
    val proposal: RunProposal? = null,
    /** Review brief, shown instead of [proposal]. */
    val slice: SliceBrief? = null,
    /** Revised after Start without a new Start. */
    val adjusted: Boolean = false,
)

/** What a review goes through; list: memories | entities | rules | skills | projects, "" = the wiki. */
@Serializable
data class ReviewSlice(val kind: String = "", val value: JsonElement? = null, val name: String = "", val list: String = "")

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
data class RunProposal(
    val moves: List<ProposalMove> = emptyList(),
    val merges: List<ProposalMerge> = emptyList(),
    @SerialName("new_folders") val newFolders: List<String> = emptyList(),
    val keep: List<String> = emptyList(),
    val why: String = "",
)

@Serializable
data class ProposalMove(val from: String = "", val to: String = "")

/** Kinds whose project keeps a run: the reviews and Restructure. */
internal val RUN_KINDS = REVIEW_KINDS + STRUCTURE_KIND

/** `/api/projects/{pid}/review/run` (src/projects/routes.py). */
class RunApi(private val api: OutisApi) {
    private fun base(pid: String) = "/api/projects/$pid/review/run"
    private suspend fun post(pid: String, action: String, body: JsonObject = buildJsonObject { }): RunView =
        api.postJson("${base(pid)}/$action", body).decode(RunView.serializer())

    suspend fun get(pid: String): RunView = api.get(base(pid)).decode(RunView.serializer())
    suspend fun tree(pid: String): RsTree = api.get("${base(pid)}/tree").decode(RsTree.serializer())
    suspend fun start(pid: String): RunView = post(pid, "start")
    suspend fun stop(pid: String): RunView = post(pid, "stop")
    suspend fun pause(pid: String): RunView = post(pid, "pause")
    suspend fun resume(pid: String): RunView = post(pid, "resume")

    /** An ended run goes on; [message] = the user's words to the agent. */
    suspend fun restart(pid: String, message: String? = null): RunView =
        post(pid, "restart", buildJsonObject { message?.takeIf { it.isNotBlank() }?.let { put("message", it) } })

    /** What to do differently: the agent revises the brief, Start still waits. */
    suspend fun change(pid: String, message: String, exclude: List<RsExclude> = emptyList()): RunView = post(pid, "change", buildJsonObject {
        put("message", message)
        if (exclude.isNotEmpty()) put("exclude", JsonArray(exclude.map { it.json() }))
    })

    /** A message in the run's chat; a paused run goes on with it. */
    suspend fun tell(pid: String, message: String): RunView = post(pid, "tell", buildJsonObject { put("message", message) })
}

/** Labels and lines of a run (pure); web static/js/projects/run.js. */
object RunText {
    const val POLL_AHEAD_MS = 4000L
    const val POLL_MS = 5000L
    private val PHASE = mapOf("scoping" to "Getting on the same page", "awaiting_start" to "Waiting for your Start")
    const val SEND_FIRST = "Send your changes first: the agent revises the plan, then Start."
    const val ENDED_NEXT = "Restart goes on where this run ended."
    const val NONE = "No review run yet. Start one with Review… in the Library."

    /** Brief rows shown as one plain line (no bullet). */
    val PLAIN_ROWS = setOf("Goal", "Done when", "Topic", "Slice goal", "Now", "Should be")

    fun title(kind: String): String = if (kind == STRUCTURE_KIND) "Restructure" else "Review"

    fun phase(run: GuidedRun): String = PHASE[run.phase] ?: "Working"

    /** Start banner, with what the agent kept after a change or answers. */
    fun startNote(run: GuidedRun): String {
        val kept = run.start?.kept?.let { " It kept the plan as it was after your ${if (it.kind == "answers") "answers" else "change"}." }.orEmpty()
        return "Waiting for you: read the plan, then press Start, or say what to change below.$kept"
    }

    /** Start held: more questions open, or the agent revising after what the user sent (null = ready). */
    fun heldNote(run: GuidedRun): String? {
        val st = run.start ?: return null
        if (!run.needsStart || st.ready) return null
        if (st.block == "questions") return "The agent asked more questions (above). Answer or skip them; Start comes back once it has what it needs."
        val sent = if (st.pending?.kind == "answers") "your answers" else "your change"
        val quote = st.pending?.text?.takeIf { it.isNotBlank() }?.let { ": “$it”" }.orEmpty()
        return "The agent is revising the plan after $sent$quote. Start comes back with the new revision."
    }

    fun scopingNote(run: GuidedRun): String =
        if (run.projectKind == STRUCTURE_KIND) "The agent reads the wiki’s structure and the pages it can’t place, then asks what is unclear before it proposes anything."
        else "The agent reads what is to be reviewed, then writes a plan of what it understood, or asks what is unclear. Nothing changes before your Start."

    fun briefTitle(b: RunBrief): String {
        val head = if (b.proposal != null) "Plan: the new structure (draft)" else if (b.slice != null) "Plan of the review (draft)" else "Plan"
        return if (b.revision > 1) "$head · revision ${b.revision}" else head
    }

    fun draftNote(b: RunBrief): String? = when {
        b.proposal == null && b.slice == null -> null
        b.adjusted -> "Adjusted while the work goes on: a better way was found for part of it."
        else -> "A draft of the general shape: it is refined as the pages are read; new removals or compactions come back to you first."
    }

    private fun rows(vararg r: Pair<String, List<String>>): List<Pair<String, List<String>>> =
        r.map { (k, v) -> k to v.filter { it.isNotBlank() } }.filter { it.second.isNotEmpty() }

    /** Brief rows (label, lines) in order; empty ones left out. */
    fun briefRows(b: RunBrief): List<Pair<String, List<String>>> = rows(
        "Goal" to listOf(b.goal), "Done when" to listOf(b.doneWhen), "In scope" to b.inScope, "Out of scope" to b.outScope,
        "Constraints" to b.constraints, "Assumptions" to b.assumptions, "Open risks and questions" to b.risks,
    ) + b.slice?.let(::sliceRows).orEmpty()

    fun sliceRows(s: SliceBrief): List<Pair<String, List<String>>> = rows(
        "Topic" to listOf(s.topic), "Slice goal" to listOf(s.goal), "Must contain" to s.must,
        "Must not" to s.mustNot.filter { it.what.isNotBlank() }.map { if (it.where.isNotBlank()) "${it.what} → ${it.where}" else it.what },
        "Now" to listOf(s.now), "Should be" to s.should.lines(), "Gaps" to s.gaps,
    )

    /** "Plan · revision 2 · goal" (the fold once started). */
    fun briefHead(b: RunBrief): String = listOfNotNull("Plan", if (b.revision > 1) "revision ${b.revision}" else null, b.goal.ifBlank { null }).joinToString(" · ")

    fun messageHint(run: GuidedRun): String = if (run.control?.paused == true) "The run is paused: your message starts it again."
        else "Posts in the chat as your words; the agent reads it at its next step."

    fun messageSent(before: GuidedRun?): String =
        if (before?.control?.state == "running") "Sent: the agent reads it at its next step" else "Sent: the agent answers now"
}

/** The run of the open project, shared by its Work and Review tabs: what the server said and what was typed. */
internal class RunHolder(val pid: String, http: OutisApi, private val scope: CoroutineScope, private val toast: (String) -> Unit) {
    val api = RunApi(http)
    val walk = WalkApi(http)
    val questions = QuestionsApi(http)
    var view by mutableStateOf<RunView?>(null)
    var error by mutableStateOf<String?>(null)
    var busy by mutableStateOf(false)
        private set
    var reload by mutableIntStateOf(0)
    var change by mutableStateOf("")
    var message by mutableStateOf("")
    var briefOpen by mutableStateOf(false)
    val excl = mutableStateMapOf<String, RsExclude>()
    var tree by mutableStateOf<RsTree?>(null)
    var treeError by mutableStateOf<String?>(null)
    var treeReload by mutableIntStateOf(0)

    val run: GuidedRun? get() = view?.shown()

    fun act(done: String? = null, block: suspend () -> RunView) {
        if (busy) return
        busy = true
        scope.runAction({ toast(it) }, always = { busy = false }) {
            view = block()
            done?.let(toast)
            reload++
        }
    }

    fun sendChange(text: String) = act("Sent: the agent revises the plan") {
        api.change(pid, text, excl.values.toList()).also { if (text.isNotEmpty()) change = ""; excl.clear() }
    }

    fun tell() {
        val text = message.trim()
        if (text.isEmpty()) return
        act(RunText.messageSent(view?.run)) { api.tell(pid, text).also { message = "" } }
    }

    /** Reads the run, then again while it works and nothing else says so. */
    suspend fun follow(life: androidx.lifecycle.Lifecycle) {
        while (true) {
            awaitResumed(life)
            try {
                view = api.get(pid); error = null
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (view == null) error = e.userText()
            }
            if (view?.reviewWalk?.ahead?.state == "preparing") { delay(RunText.POLL_AHEAD_MS); continue }
            if (view?.run?.isActive != true) return
            do { delay(RunText.POLL_MS); awaitResumed(life) } while (LiveEvents.streamUp)
        }
    }

    suspend fun loadTree() {
        tree = null; treeError = null; excl.clear()
        if (!RsText.hasProposal(run?.brief)) return
        try { tree = api.tree(pid) } catch (e: CancellationException) { throw e } catch (e: Exception) { treeError = e.userText() }
    }
}

/** Keeps [h] read while one of its tabs is on screen ([shown]). */
@Composable
internal fun FollowRun(h: RunHolder, shown: Boolean, refreshKey: Any?) {
    val life = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(h, shown, h.reload, refreshKey) { if (shown) h.follow(life) }
    val b = h.run?.brief
    LaunchedEffect(h, h.run?.id, b?.revision, b?.at, h.treeReload) { h.loadTree() }
}

/** The run's state and main action; [here] = the tab it stands on (its own Answer / Start are left out there). */
@Composable
internal fun RunHead(h: RunHolder, run: GuidedRun, here: String, readOnly: Boolean, openTab: (String) -> Unit, toast: (String) -> Unit, showStop: Boolean = true) {
    val c = run.control ?: return
    val a = RunControlText.primary(run)
    val onTab = when (a?.kind) { "start" -> here == "work"; "answer" -> (a.tab ?: "work") == here; else -> false }
    RunControlBar(h.api, h.pid, if (onTab || readOnly) run.copy(control = c.copy(action = null)) else run,
        onChanged = { v -> h.view = v; h.reload++ }, onOpen = { if (it != here) openTab(it) }, toast = toast, showStop = showStop && !readOnly)
}

/** The run on Work (web run.js): what it does and where it stands, its questions, the walk, the brief with Start and
 * Change, a message; an ended one: Restart. One entry per list item, keyed. */
internal fun runSections(h: RunHolder, kind: String, readOnly: Boolean, openChat: (String) -> Unit, openNote: (String) -> Unit,
                         openTab: (Int) -> Unit, toast: (String) -> Unit): List<Pair<String, @Composable () -> Unit>> = buildList {
    fun part(key: String, body: @Composable () -> Unit) { add("w:run:$key" to body) }
    val title = RunText.title(kind)
    if (h.view == null) {
        part("load") {
            OutisCard(title = title) {
                h.error?.let { ErrorBlock(it, onRetry = { h.error = null; h.reload++ }) }
                    ?: Text("Loading the review…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        }
        return@buildList
    }
    val run = h.run ?: return@buildList
    val toTab: (String) -> Unit = { openTab(if (it == "review") TAB_REVIEW else TAB_WORK) }
    if (run.id.isEmpty()) { part("walk") { WalkPointer(run) { openTab(TAB_REVIEW) } }; return@buildList }
    if (!run.isActive) {
        part("ended") {
            OutisCard(title = title) {
                Text(run.goal, style = MaterialTheme.typography.titleSmall)
                RunHead(h, run, "work", readOnly, toTab, toast)
                if (!readOnly) Text(RunText.ENDED_NEXT, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                GhostButton("Open chat", { openChat(run.sessionId) }, icon = OutisIcons.Chat, small = true)
            }
        }
        run.brief?.let { b -> part("brief") { BriefCard(h, run, b, openNote) } }
        return@buildList
    }
    part("head") {
        OutisCard(title = title) {
            RsStepper(run)
            Text(run.goal, style = MaterialTheme.typography.titleSmall)
            if (run.doneWhen.isNotBlank()) Text("Done when: ${run.doneWhen}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            Text(RunText.phase(run), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            RunHead(h, run, "work", readOnly, toTab, toast)
            GhostButton("Open chat", { openChat(run.sessionId) }, icon = OutisIcons.Chat, small = true)
        }
    }
    if (run.waiting.any { it.isOpen || QuestionCards.isSent(it) } || QuestionCards.earlier(run.waiting).isNotEmpty()) part("questions") {
        QuestionCardList(run.waiting, h.questions, onChanged = { h.reload++ }, showEarlier = true, openNote = openNote, toast = toast)
    }
    if (run.reviewSlice != null && run.phase == "working") part("walk") { WalkPointer(run) { openTab(TAB_REVIEW) } }
    if (run.needsStart && !readOnly) part("start") { StartCard(h, run) }
    val brief = run.brief
    if (brief != null) part("brief") { BriefCard(h, run, brief, openNote) }
    else if (run.phase == "scoping") part("scoping") {
        OutisCard(title = "Getting on the same page") {
            Text(RunText.scopingNote(run), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    }
    if (!readOnly) part("message") { RunMessageCard(h, run, "Change course, add a constraint, answer something…") }
}

/** Where the walk stands, and the way to the Review tab. */
@Composable
private fun WalkPointer(run: GuidedRun, onReview: () -> Unit) {
    val w = run.reviewWalk
    OutisCard(title = "Walk through the ${WalkText.plural(WalkText.nounOf(run))}") {
        Text(if (w?.started == true) WalkText.tabLine(w) else WalkText.intro(WalkText.nounOf(run)), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        PrimaryButton("Review tab", onReview, small = true)
    }
}

/** Start on the brief, or what to do differently first. */
@Composable
private fun StartCard(h: RunHolder, run: GuidedRun) {
    OutisCard {
        val held = RunText.heldNote(run)
        if (held != null) { Banner(held, tone = BannerTone.Warn); return@OutisCard }
        if (h.excl.isNotEmpty()) Banner(RunText.SEND_FIRST, tone = BannerTone.Warn)
        else Banner(RunText.startNote(run), tone = BannerTone.Warn, actionLabel = "Start", onAction = { h.act(RunControlText.STARTED) { h.api.start(h.pid) } })
        OutisTextField(h.change, { h.change = it }, Modifier.fillMaxWidth(), placeholder = "What to do differently (the agent revises the plan)…", singleLine = false, minLines = 2)
        GhostButton("Send change", { h.sendChange(h.change.trim()) }, icon = OutisIcons.Send, small = true, enabled = (h.change.isNotBlank() || h.excl.isNotEmpty()) && !h.busy)
    }
}

/** The brief: open while Start waits, a fold after. */
@Composable
private fun BriefCard(h: RunHolder, run: GuidedRun, b: RunBrief, openNote: (String) -> Unit) {
    val waits = run.isActive && run.needsStart
    if (waits) OutisCard(title = RunText.briefTitle(b)) { BriefBody(h, b, true, openNote) }
    else Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FoldLine(RunText.briefHead(b), h.briefOpen, { h.briefOpen = !h.briefOpen }, style = MaterialTheme.typography.bodyMedium, maxLines = 2)
        if (h.briefOpen) OutisCard { BriefBody(h, b, false, openNote) }
    }
}

@Composable
private fun BriefBody(h: RunHolder, b: RunBrief, waits: Boolean, openNote: (String) -> Unit) {
    val small = MaterialTheme.typography.bodySmall
    val muted = MaterialTheme.colorScheme.muted
    RunText.draftNote(b)?.let { Text(it, style = small, color = muted) }
    RunText.briefRows(b).forEach { (label, lines) ->
        Text(label, style = MaterialTheme.typography.labelMedium, color = muted)
        lines.forEach { Text(if (lines.size > 1 || label !in RunText.PLAIN_ROWS) "• $it" else it, style = small) }
    }
    if (RsText.hasProposal(b)) RestructurePanel(h.tree, h.treeError, wait = waits, excl = h.excl, busy = h.busy,
        onExclude = { x, on -> if (on) h.excl[x.key] = x else h.excl.remove(x.key) },
        onSend = { h.sendChange("") }, openNote = openNote, onRetry = { h.treeReload++ })
    b.proposal?.why?.takeIf { it.isNotBlank() }?.let {
        Text("Why", style = MaterialTheme.typography.labelMedium, color = muted)
        Text(it, style = small)
    }
}

/** A message to the agent of the run, from Work or the Review tab. */
@Composable
internal fun RunMessageCard(h: RunHolder, run: GuidedRun, placeholder: String) {
    OutisCard(title = "Message the agent") {
        Text(RunText.messageHint(run), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        OutisTextField(h.message, { h.message = it }, Modifier.fillMaxWidth(), placeholder = placeholder, singleLine = false, minLines = 2)
        PrimaryButton("Send", h::tell, icon = OutisIcons.Send, small = true, enabled = h.message.isNotBlank() && !h.busy)
    }
}

/** Review tab of a review project: loading, nothing yet, else [ReviewTab]. */
@Composable
internal fun RunReviewTab(h: RunHolder, notes: dev.outis.app.feature.notes.NotesApi, readOnly: Boolean, openNote: (String) -> Unit, openTab: (Int) -> Unit, toast: (String) -> Unit,
                          pageQuestions: @Composable (String) -> Unit, reviewProject: @Composable (String, String, () -> Unit) -> Unit, onPause: () -> Unit) {
    if (h.view == null) {
        h.error?.let { ErrorBlock(it, onRetry = { h.error = null; h.reload++ }) } ?: EmptyState("Loading the review…")
        return
    }
    val run = h.run
    if (run == null) { EmptyState(RunText.NONE); return }
    val alone = h.view?.reviewWalk
    ReviewTab(run, notes, h.busy,
        control = {
            if (alone == null || run.control?.paused == true)
                RunHead(h, run, "review", readOnly, { openTab(if (it == "review") TAB_REVIEW else TAB_WORK) }, toast, showStop = false)
        },
        onGo = { go, path -> h.act { h.walk.move(h.pid, go, path, at = run.reviewWalk?.current?.path) } },
        onApply = { rid, paths -> h.act("Applied: undo it from Activity") { h.walk.apply(h.pid, rid, paths) } },
        onDismiss = { rid -> h.act("Dismissed") { h.walk.dismiss(h.pid, rid) } },
        message = { if (!readOnly) RunMessageCard(h, run, "Something about this ${WalkText.nounOf(run)} or the walk…") },
        openNote = openNote, pageQuestions = pageQuestions, reviewProject = reviewProject, onPause = onPause)
}
