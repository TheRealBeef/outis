package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put


@Serializable
data class RunChange(
    val change: String = "",
    val label: String = "",
    val before: String? = null,
    val after: String? = null,
    val step: Int? = null,
    val op: Int? = null,
)

/** An Organise op (data/housekeepingRuns.js:212 `_opsEl`): {n, op, titles, reason, undone}. */
@Serializable
data class RunOp(val n: Int = 0, val op: String = "", val titles: String = "", val reason: String? = null, val undone: Boolean = false)

@Serializable
data class RunUndoneCount(val undone: Int = 0, val conflicts: Int = 0)

@Serializable
data class RunReview(val verdict: String? = null, val reason: String? = null, val note: String? = null)

@Serializable
data class OrganiseRecord(val findings: List<String> = emptyList())

@Serializable
data class RunProgress(val round: Int = 0, val rounds: Int = 0)

@Serializable
data class OrganiseRunRecord(
    val items: List<RunChange> = emptyList(),
    val undo: List<JsonObject> = emptyList(),
    val undone: RunUndoneCount? = null,
    val more: Int = 0,
    val ops: List<RunOp> = emptyList(),
    val review: RunReview? = null,
    val organise: OrganiseRecord? = null,
    val skipped: List<JsonElement> = emptyList(),
    val progress: RunProgress? = null,
)

/** `run_view` (src/data/housekeeping_runs.py). */
@Serializable
data class OrganiseRun(
    val id: String = "",
    @SerialName("automation_id") val automationId: String? = null,
    @SerialName("automation_name") val automationName: String = "",
    val status: String = "",
    val result: String? = null,
    val error: String? = null,
    val record: OrganiseRunRecord? = null,
) {
    val active get() = status == "queued" || status == "running"
    val canUndo get() = record != null && record.undo.isNotEmpty() && record.undone == null && !active

    /** data/housekeepingRuns.js:144 `_headline`. */
    val headline get() = when {
        status == "error" -> "$automationName failed"
        record?.undone != null -> "$automationName: undone"
        else -> "$automationName finished"
    }

    /** data/housekeepingRuns.js:62 `recordSummary`. */
    val summary get() = record?.items.orEmpty().groupingBy { it.change }.eachCount().entries.joinToString(", ") { "${it.value} ${it.key}" }

    /** data/housekeepingRuns.js:133 `afterRun`: finished with nothing changed and no findings only toasts. */
    val nothingToShow get() = status != "error" && record?.items.orEmpty().isEmpty() && record?.organise?.findings.orEmpty().isEmpty() && record?.ops.orEmpty().isEmpty()

    /** "2/7" of a multi-round Tidy (data/housekeepingRuns.js:84 `progressCount`). */
    val progressText get() = record?.progress?.takeIf { it.round > 0 }?.let { "${it.round}/${if (it.rounds > 0) it.rounds else it.round}" }.orEmpty()

    /** Skipped lines (data/housekeepingRuns.js:243 `_skipText`): {op, titles, why} or plain strings. */
    val skippedText: List<String> get() = record?.skipped.orEmpty().map { e ->
        if (e is JsonObject) listOfNotNull((e["op"] as? JsonPrimitive)?.contentOrNull, (e["titles"] as? JsonPrimitive)?.contentOrNull,
            (e["why"] as? JsonPrimitive)?.contentOrNull?.let { "($it)" }).joinToString(" ")
        else (e as? JsonPrimitive)?.contentOrNull ?: e.toString()
    }
}

@Serializable
private data class OrganiseEnvelope(val run: OrganiseRun? = null)

@Serializable
private data class RunStart(@SerialName("run_id") val runId: String = "", @SerialName("automation_name") val automationName: String = "")

/** The review verdict words (data/housekeepingRuns.js:254 `VERDICT`). */
private val VERDICT = mapOf("keep" to "kept", "report" to "reported for you to check", "undo" to "undone (clearly worse)")

object RunWords {
    fun undoneNote(u: RunUndoneCount): String =
        "Undone: ${u.undone} change${if (u.undone == 1) "" else "s"} put back" + (if (u.conflicts > 0) "; ${u.conflicts} changed again since and left as they are." else ".")

    fun verdict(v: String): String = VERDICT[v] ?: v
}

/** `/api/automations/housekeeping-runs` with params (the memory package's client starts without params). */
class OrganiseRuns(private val api: NotesApi) {
    private fun enc(s: String) = NotesApi.enc(s)

    /** `POST /api/automations/housekeeping-runs {action, params}` (src/automations/routes/automations.py:1641). */
    suspend fun start(action: String, params: JsonObject): Pair<String, String> {
        val r = api.http.postJson("/api/automations/housekeeping-runs", buildJsonObject {
            put("action", action); put("params", params)
        }).decode(RunStart.serializer())
        return r.runId to r.automationName
    }

    suspend fun get(id: String): OrganiseRun? = api.http.get("/api/automations/housekeeping-runs/${enc(id)}").decode(OrganiseEnvelope.serializer()).run
    suspend fun undo(id: String): OrganiseRun? = api.http.postJson("/api/automations/housekeeping-runs/${enc(id)}/undo").decode(OrganiseEnvelope.serializer()).run
    /** `POST .../undo/{step}` (src/automations/routes/automations.py:1720): one recorded change. */
    suspend fun undoStep(id: String, step: Int): OrganiseRun? = api.http.postJson("/api/automations/housekeeping-runs/${enc(id)}/undo/$step").decode(OrganiseEnvelope.serializer()).run
    /** `POST .../undo-op/{n}` (src/automations/routes/automations.py:1733): one Organise op. */
    suspend fun undoOp(id: String, n: Int): OrganiseRun? = api.http.postJson("/api/automations/housekeeping-runs/${enc(id)}/undo-op/$n").decode(OrganiseEnvelope.serializer()).run

    /** Follow a run as `waitForRun` (data/housekeepingRuns.js:91): 1.5 s polls up to 15 min; 5 misses = it ended with nothing to do. */
    suspend fun follow(runId: String, name: String, onProgress: (OrganiseRun) -> Unit = {}): OrganiseRun? {
        val poll = dev.outis.app.core.platform.events.JobPoll(1500, dev.outis.app.core.platform.events.JobPoll.RUN_CAP_MS)
        var misses = 0
        var last: OrganiseRun? = null
        while (!poll.expired) {
            val r = attempt { get(runId) }
            val run = r.getOrNull()
            if (run == null) {
                val e = r.exceptionOrNull()
                if (((e as? ApiException)?.status == 404 || e?.message.orEmpty().contains("Unknown run")) && ++misses >= 5) {
                    return OrganiseRun(id = runId, automationName = name, status = "skipped")
                }
            } else {
                last = run.copy(automationName = run.automationName.ifBlank { name })
                if (!run.active) return last
                onProgress(last)
            }
            poll.pause()
        }
        return last?.takeIf { !it.active }
    }
}

/** The scope of a Tidy: the whole area, one folder, or a page and the pages around it (vault/editor.js:1813). */
object TidyScope {
    fun wiki(): JsonObject = buildJsonObject { put("area", "wiki") }
    fun folder(f: String): JsonObject = buildJsonObject { put("area", "wiki"); put("folder", f) }
    fun page(path: String): JsonObject = buildJsonObject { put("area", "wiki"); put("paths", kotlinx.serialization.json.JsonArray(listOf(JsonPrimitive(path)))) }
}

/**
 * Starts an Organise run and shows its result: a toast when nothing changed, else the result sheet. Hosted once per
 * screen: [TidyHost] draws the sheet; [start] is called from buttons. [onChanged] refreshes the screen after the run and
 * after any Undo.
 */
class TidyController(private val ui: NotesUi, private val onChanged: () -> Unit) {
    private val runs = OrganiseRuns(ui.api)
    var running by mutableStateOf(false)
        private set
    var progress by mutableStateOf("")
        private set
    var shown by mutableStateOf<OrganiseRun?>(null)

    fun start(params: JsonObject) = go { runs.start("organise_tidy", params) }

    /** A window's Tidy: one run of [action] (`wiki_tidy`); [step] = that step only. */
    fun window(action: String, step: String = "") = go {
        runs.start(action, buildJsonObject { if (step.isNotBlank()) put("steps", kotlinx.serialization.json.JsonArray(listOf(JsonPrimitive(step)))) })
    }

    /** Harvest entities over a folder (vault/editor.js folder menu, data/bulkTidy.js `harvestWikiPages`). */
    fun harvest(folder: String) = go("Harvest entities") {
        ui.toast("Harvest entities started; it runs in the background (Automations > Activity).")
        runs.start("organise_harvest", buildJsonObject { put("folder", folder) })
    }

    /** Follow a run another call started (the Import's Tidy, vault/libraryWiki.js:113 `_followTidy`). */
    fun follow(runId: String, name: String) = go { runId to name }

    private fun go(what: String = "Tidy", begin: suspend () -> Pair<String, String>) {
        if (running) return
        running = true
        progress = ""
        ui.scope.launch {
            attempt {
                val (id, name) = begin()
                val run = runs.follow(id, name) { r -> progress = r.progressText }
                when {
                    run == null || run.active -> ui.toast("$name: still running; see Automations > Activity.")
                    run.nothingToShow -> ui.toast("${run.automationName}: ${if (run.status == "skipped" && !run.result.isNullOrBlank()) run.result else "nothing to change."}")
                    else -> shown = run
                }
                onChanged()
            }.onFailure { ui.toast("$what: ${it.userText()}") }
            running = false
            progress = ""
        }
    }

    /** The label for a Tidy button while it runs ("Tidying 2/7"). */
    fun label(idle: String = "Tidy"): String = if (!running) idle else if (progress.isNotEmpty()) "Tidying $progress" else "Tidying…"

    fun undoRun() = act { runs.undo(it.id) }
    fun undoStep(step: Int) = act { runs.undoStep(it.id, step) }
    fun undoOp(n: Int) = act { runs.undoOp(it.id, n) }

    private fun act(f: suspend (OrganiseRun) -> OrganiseRun?) {
        val cur = shown ?: return
        ui.scope.runAction({ ui.toast(it) }, failPrefix = "Undo failed") {
            val r = f(cur)
            if (r != null) shown = r.copy(automationName = r.automationName.ifBlank { cur.automationName })
            onChanged()
        }
    }
}

@Composable
fun rememberTidy(ui: NotesUi, onChanged: () -> Unit): TidyController = remember(ui) { TidyController(ui, onChanged) }

/** The result sheet of [c] when one is shown. */
@Composable
fun TidyHost(c: TidyController, onOpenActivity: (String?) -> Unit) {
    val run = c.shown ?: return
    OrganiseResultSheet(run, onDismiss = { c.shown = null }, onUndoRun = c::undoRun, onUndoStep = c::undoStep, onUndoOp = c::undoOp,
        onOpenActivity = { c.shown = null; onOpenActivity(run.automationId) })
}

/** The after-action sheet (web `showHousekeepingResult`, data/housekeepingRuns.js:471-509 + `_organiseEl` l.257). */
@Composable
fun OrganiseResultSheet(
    run: OrganiseRun,
    onDismiss: () -> Unit,
    onUndoRun: () -> Unit,
    onUndoStep: (Int) -> Unit,
    onUndoOp: (Int) -> Unit,
    onOpenActivity: () -> Unit,
) {
    val muted = MaterialTheme.colorScheme.muted
    OutisSheet(onDismiss = onDismiss, title = run.headline, subtitle = run.summary.ifBlank { null }, closeButton = true) {
        val rec = run.record
        @Composable fun hint(t: String, err: Boolean = false) = Text(t, style = MaterialTheme.typography.bodySmall,
            color = if (err) MaterialTheme.colorScheme.error else muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        if (!run.result.isNullOrBlank() && run.status != "error") hint(run.result)
        if (run.status == "error") hint(run.error ?: run.result ?: "Failed", err = true)
        rec?.undone?.let { hint(RunWords.undoneNote(it)) }
        rec?.review?.verdict?.let { v ->
            hint("Review: ${RunWords.verdict(v)}" + (rec.review.reason ?: rec.review.note)?.let { ". $it" }.orEmpty())
        }
        val ops = rec?.ops.orEmpty()
        if (ops.isNotEmpty()) {
            CardGroup(title = "Changes", count = ops.size) {
                ops.forEachIndexed { i, op ->
                    ListRow(
                        title = op.titles.ifBlank { op.op },
                        subtitle = op.reason,
                        leading = { Badge(op.op, tone = BadgeTone.Neutral) },
                        trailing = when {
                            op.undone -> ({ Text("(undone)", style = OutisText.meta, color = muted) })
                            run.canUndo -> ({ GhostButton("Undo", { onUndoOp(op.n) }, small = true) })
                            else -> null
                        },
                        divider = i < ops.lastIndex,
                    )
                }
            }
        }
        val loose = if (ops.isNotEmpty()) rec?.items.orEmpty().filter { it.op == null } else rec?.items.orEmpty()
        if (loose.isNotEmpty()) {
            CardGroup(title = if (ops.isNotEmpty()) "Other changes" else "Changes", count = loose.size + if (ops.isEmpty()) (rec?.more ?: 0) else 0) {
                loose.forEachIndexed { i, it ->
                    val stepUndone = it.step?.let { s -> rec?.undo?.getOrNull(s)?.get("undone")?.toString() == "true" } == true
                    ListRow(
                        title = it.label.ifBlank { it.change },
                        subtitle = when {
                            it.change == "updated" || it.change == "retitled" -> it.before?.let { b -> "was: $b" }
                            it.before != null && it.after != null -> "${it.before} -> ${it.after}"
                            else -> it.before ?: it.after
                        },
                        leading = { Badge(it.change, tone = if (it.change == "removed" || it.change == "deleted") BadgeTone.Error else BadgeTone.Neutral) },
                        trailing = when {
                            it.step == null -> null
                            stepUndone -> ({ Text("(undone)", style = OutisText.meta, color = muted) })
                            run.canUndo -> ({ GhostButton("Undo", { onUndoStep(it.step) }, small = true) })
                            else -> null
                        },
                        divider = i < loose.lastIndex,
                    )
                }
            }
            if (ops.isEmpty() && (rec?.more ?: 0) > 0) hint("… and ${rec!!.more} more (see Automations > Activity)")
        }
        val skipped = run.skippedText
        if (skipped.isNotEmpty()) hint("Skipped: ${skipped.take(5).joinToString("; ")}")
        val found = rec?.organise?.findings.orEmpty()
        if (found.isNotEmpty()) {
            CardGroup(title = "Findings", count = found.size) {
                found.take(4).forEachIndexed { i, f -> ListRow(title = f, divider = i < minOf(found.size, 4) - 1) }
            }
        }
        Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
            if (run.automationId != null) GhostButton("Open in Automations", onOpenActivity)
            if (run.canUndo) GhostButton("Undo this run", onUndoRun)
        }
    }
}

/** "File chats": a run of "Wiki: File chats" over recent chats (vault/libraryWiki.js:209; sandbox/notebookJobs.js:544 `fileRecentChats`). */
fun fileRecentChats(ui: NotesUi) {
    ui.scope.launch {
        attempt { ui.api.notebookRun("file", buildJsonObject { put("sweep", true) }) }
            .onSuccess { id ->
                if (id != null) ui.withAction("File chats started.", "Activity") { ui.ctx.openFeature("automations", null) } else ui.toast("Nothing to file.")
            }
            .onFailure { ui.toast(it.userText()) }
    }
}

/** "Restructure": the Wiki structure project's lead (made, reopened or continued); opens its Overview (vault/libraryWiki.js `restructureWiki`). */
fun restructure(ui: NotesUi) {
    ui.scope.launch {
        attempt { ui.api.restructure() }
            .onSuccess { (pid, action) ->
                ui.toast(when (action) {
                    "started" -> "Restructure started: the lead reads the wiki, then proposes a structure."
                    "continued" -> "Restructure continued."
                    else -> "Restructure is at work."
                })
                ui.ctx.openFeature("projects", "$pid/lead")
            }
            .onFailure { ui.toast(it.userText()) }
    }
}
