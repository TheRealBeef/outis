package dev.outis.app.feature.trash

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.runAction
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

/**
 * Housekeeping runs (src/data/housekeeping_runs.py; web static/js/data/housekeepingRuns.js): the manual Tidy / clean-up
 * actions as recorded runs, followed until they end, then the after-action sheet: what changed (each change with
 * its own Undo), the review and findings, Undo this run, Open in Automations. Routes: src/automations/routes/automations.py
 * 1641-1745 (`/api/automations/housekeeping-runs`).
 */
data class HkItem(val change: String, val label: String, val before: String?, val after: String?, val step: Int?, val stepUndone: Boolean)

data class HkOp(val n: Int, val op: String, val titles: String, val reason: String, val undone: Boolean)

data class HkRun(
    val id: String,
    val automationId: String?,
    val automationName: String,
    val status: String,
    val result: String,
    val error: String?,
    val items: List<HkItem>,
    val ops: List<HkOp>,
    val more: Int,
    val canUndo: Boolean,
    val undone: Boolean,
    val undoneCount: Int,
    val conflicts: Int,
    val verdict: String?,
    val verdictNote: String?,
    val findings: List<String>,
    val skipped: List<String>,
    val progress: String,
) {
    val active: Boolean get() = status == "queued" || status == "running"

    /** `_headline` (data/housekeepingRuns.js). */
    val headline: String get() = when {
        status == "error" -> "$automationName failed"
        undone -> "$automationName: undone"
        else -> "$automationName finished"
    }

    /** "3 removed, 1 updated" (`recordSummary`). */
    val summary: String get() = items.groupingBy { it.change }.eachCount().entries.joinToString(", ") { (k, v) -> "$v $k" }

    /** Nothing changed and nothing found: a toast, not the sheet (`afterRun`). */
    val quiet: Boolean get() = status != "error" && items.isEmpty() && ops.isEmpty() && findings.isEmpty()
}

object HkParse {
    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.intOrNull
    private fun JsonObject.b(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull == true

    private fun skipText(e: JsonElement): String = when (e) {
        is JsonObject -> listOfNotNull(e.s("op"), e.s("titles"), e.s("why")?.let { "($it)" }).joinToString(" ")
        is JsonPrimitive -> e.contentOrNull.orEmpty()
        else -> ""
    }

    fun run(root: JsonElement?): HkRun? {
        val o = ((root as? JsonObject)?.get("run") as? JsonObject) ?: (root as? JsonObject)?.takeIf { it["id"] != null } ?: return null
        val rec = o["record"] as? JsonObject
        val undo = (rec?.get("undo") as? JsonArray).orEmpty().map { (it as? JsonObject)?.b("undone") == true }
        val undoneObj = rec?.get("undone")
        val undone = undoneObj is JsonObject || (undoneObj as? JsonPrimitive)?.booleanOrNull == true
        val p = rec?.get("progress") as? JsonObject
        val progress = listOfNotNull(
            p?.i("round")?.let { r -> "Round $r" + (p.i("rounds")?.let { " of $it" } ?: "") + (p.s("step")?.let { ": $it" } ?: "") },
            o.s("result")?.takeIf(String::isNotBlank),
        ).joinToString(" · ")
        val review = rec?.get("review") as? JsonObject
        return HkRun(
            id = o.s("id") ?: return null,
            automationId = o.s("automation_id"),
            automationName = o.s("automation_name") ?: "Housekeeping",
            status = o.s("status") ?: "running",
            result = o.s("result").orEmpty(),
            error = o.s("error"),
            items = (rec?.get("items") as? JsonArray).orEmpty().mapNotNull { e ->
                val it = e as? JsonObject ?: return@mapNotNull null
                val step = it.i("step")
                HkItem(it.s("change") ?: "changed", it.s("label") ?: "(untitled)", it.s("before"), it.s("after"), step,
                    step != null && undo.getOrNull(step) == true)
            },
            ops = (rec?.get("ops") as? JsonArray).orEmpty().mapNotNull { e ->
                val it = e as? JsonObject ?: return@mapNotNull null
                HkOp(it.i("n") ?: return@mapNotNull null, it.s("op").orEmpty(), it.s("titles").orEmpty(), it.s("reason").orEmpty(), it.b("undone"))
            },
            more = rec?.i("more") ?: 0,
            canUndo = undo.isNotEmpty() && !undone && rec?.b("step_undo_only") != true,
            undone = undone,
            undoneCount = (undoneObj as? JsonObject)?.i("undone") ?: 0,
            conflicts = (undoneObj as? JsonObject)?.i("conflicts") ?: 0,
            verdict = review?.s("verdict"),
            verdictNote = review?.s("reason") ?: review?.s("note"),
            findings = ((rec?.get("organise") as? JsonObject)?.get("findings") as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.take(4),
            skipped = (rec?.get("skipped") as? JsonArray).orEmpty().map(::skipText).filter(String::isNotBlank).take(5),
            progress = progress,
        )
    }

    /** Review verdict words (data/housekeepingRuns.js VERDICT). */
    val VERDICT = mapOf("keep" to "kept", "report" to "reported for you to check", "undo" to "undone (clearly worse)")
}

class HousekeepingApi(private val api: OutisApi) {
    private val base = "/api/automations/housekeeping-runs"
    private suspend fun post(path: String, body: JsonObject? = null): JsonElement =
        api.postJson(path, body).jsonElement()

    /** `POST /api/automations/housekeeping-runs {action, params}` -> `{run_id, automation_id, automation_name}` (src/automations/routes/automations.py:1641-1678). */
    suspend fun start(action: String, params: JsonObject = buildJsonObject { }): Pair<String, String> {
        val o = post(base, buildJsonObject { put("action", action); put("params", params) }) as? JsonObject
        val id = (o?.get("run_id") as? JsonPrimitive)?.contentOrNull ?: error("The run did not start.")
        return id to ((o["automation_name"] as? JsonPrimitive)?.contentOrNull ?: "Housekeeping")
    }

    /** `GET .../{run_id}` (:1700-1706). */
    suspend fun get(runId: String): HkRun? = HkParse.run(api.get("$base/${runId.encodeURLPathPart()}").jsonElement())

    /** `POST .../{run_id}/undo` (:1708-1718): the whole run. */
    suspend fun undo(runId: String): HkRun? = HkParse.run(post("$base/${runId.encodeURLPathPart()}/undo"))

    /** `POST .../{run_id}/undo/{step}` (:1720-1731) and `.../undo-op/{n}` (:1733-1745): one change. */
    suspend fun undoStep(runId: String, step: Int): HkRun? = HkParse.run(post("$base/${runId.encodeURLPathPart()}/undo/$step"))
    suspend fun undoOp(runId: String, n: Int): HkRun? = HkParse.run(post("$base/${runId.encodeURLPathPart()}/undo-op/$n"))

    /**
     * Start [action] and follow it (1.5 s polls, up to 15 min; a run whose row stays missing counts as skipped),
     * as `runHousekeeping` / `waitForRun`. [onProgress] gets each poll's view.
     */
    suspend fun runAndWait(action: String, params: JsonObject = buildJsonObject { }, onProgress: (HkRun) -> Unit = {}): HkRun? {
        val (id, name) = start(action, params)
        val poll = dev.outis.app.core.platform.events.JobPoll(1500, dev.outis.app.core.platform.events.JobPoll.RUN_CAP_MS)
        var misses = 0
        var last: HkRun? = null
        while (!poll.expired) {
            val run = attempt { get(id) }.getOrElse {
                if (++misses >= 5) return HkRun(id, null, name, "skipped", "nothing to change.", null, emptyList(), emptyList(), 0,
                    false, false, 0, 0, null, null, emptyList(), emptyList(), "")
                null
            }
            if (run != null) {
                last = run.copy(automationName = run.automationName.ifBlank { name })
                if (!run.active) return last
                onProgress(last)
            }
            poll.pause()
        }
        return last
    }
}

/**
 * The after-action sheet (`showHousekeepingResult`): headline and summary, each change with its own Undo,
 * Organise ops, review verdict, findings, skipped lines; Undo this run; Open in Automations.
 */
@Composable
fun HousekeepingRunSheet(
    api: OutisApi,
    run: HkRun,
    onClose: () -> Unit,
    onOpenAutomations: ((String) -> Unit)? = null,
    onUndone: () -> Unit = {},
    onMessage: (String) -> Unit = {},
) {
    val hk = remember { HousekeepingApi(api) }
    var view by remember(run.id) { mutableStateOf(run) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun act(block: suspend () -> HkRun?) {
        if (busy) return
        busy = true
        scope.runAction({ onMessage(it) }, failPrefix = "Not undone", always = { busy = false }) {
            val next = block()
            if (next != null) {
                view = next
                if (next.undone) onMessage("Undone: ${next.undoneCount} change${if (next.undoneCount == 1) "" else "s"} put back" +
                    if (next.conflicts > 0) "; ${next.conflicts} changed again since and left as they are." else ".")
            }
            onUndone()
        }
    }
    OutisSheet(onDismiss = onClose, title = view.headline, subtitle = view.summary.ifBlank { null }, icon = HkIcons.Sparkle, closeButton = true) {
        val r = view
        if (r.status == "error" && !r.error.isNullOrBlank()) Text(r.error, color = MaterialTheme.colorScheme.error,
            style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter))
        if (r.result.isNotBlank()) Text(r.result, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        if (r.verdict != null) {
            CardGroup("Review") {
                ListRow(HkParse.VERDICT[r.verdict] ?: r.verdict, subtitle = r.verdictNote)
            }
        }
        if (r.ops.isNotEmpty()) {
            CardGroup("Changes", count = r.ops.size) {
                r.ops.forEachIndexed { i, op ->
                    ListRow(
                        op.titles.ifBlank { op.op },
                        subtitle = listOf(op.reason, if (op.undone) "(undone)" else "").filter(String::isNotBlank).joinToString(" "),
                        leading = { Badge(op.op, tone = BadgeTone.Neutral) },
                        divider = i < r.ops.size - 1,
                        trailing = if (!op.undone && !r.undone) ({
                            OutisIconButton(HkIcons.Undo, contentDescription = "Undo: ${op.op} ${op.titles}", enabled = !busy, onClick = { act { hk.undoOp(r.id, op.n) } })
                        }) else null,
                    )
                }
            }
        }
        val loose = if (r.ops.isNotEmpty()) emptyList() else r.items
        if (loose.isNotEmpty()) {
            CardGroup("${loose.size + r.more} change${if (loose.size + r.more == 1) "" else "s"}",
                footer = if (r.more > 0) "… and ${r.more} more (see Automations > Activity)" else null) {
                loose.forEachIndexed { i, it ->
                    val was = when {
                        it.change == "updated" || it.change == "retitled" -> it.before?.let { b -> "was: $b" }
                        it.before != null && it.after != null -> "${it.before} → ${it.after}"
                        else -> it.before ?: it.after
                    }
                    ListRow(
                        it.label,
                        subtitle = listOfNotNull(was, if (it.stepUndone) "(undone)" else null).joinToString(" ").ifBlank { null },
                        leading = { Badge(it.change, tone = if (it.change == "removed" || it.change == "deleted") BadgeTone.Error else BadgeTone.Neutral) },
                        divider = i < loose.size - 1,
                        trailing = if (it.step != null && !it.stepUndone && !r.undone) ({
                            OutisIconButton(HkIcons.Undo, contentDescription = "Undo: ${it.label}", enabled = !busy, onClick = { act { hk.undoStep(r.id, it.step) } })
                        }) else null,
                    )
                }
            }
        }
        if (r.findings.isNotEmpty()) CardGroup("Findings") { r.findings.forEachIndexed { i, f -> ListRow(f, divider = i < r.findings.size - 1) } }
        if (r.skipped.isNotEmpty()) Text("Skipped: " + r.skipped.joinToString("; "), style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        if (r.undone) Text("Undone: ${r.undoneCount} change${if (r.undoneCount == 1) "" else "s"} put back" +
            if (r.conflicts > 0) "; ${r.conflicts} changed again since and left as they are." else ".",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
            if (r.canUndo) GhostButton("Undo this run", onClick = { act { hk.undo(r.id) } }, icon = HkIcons.Undo, loading = busy, small = true)
            val automationId = r.automationId
            if (automationId != null && onOpenAutomations != null) GhostButton("Open in Automations", onClick = { onOpenAutomations(automationId) }, small = true)
            Row(Modifier.weight(1f), horizontalArrangement = Arrangement.End) { PrimaryButton("Close", onClick = onClose, small = true) }
        }
    }
}

/**
 * A Tidy button's flow: start [action], show the progress line, then the after-action sheet (or a toast when it
 * changed nothing). Hosts keep [state] and draw [TidyHost] once.
 */
class TidyState {
    var running by mutableStateOf<String?>(null)
    var result by mutableStateOf<HkRun?>(null)
}

suspend fun runTidy(api: OutisApi, state: TidyState, action: String, params: JsonObject, label: String, toast: (String) -> Unit) {
    if (state.running != null) return
    state.running = "$label…"
    try {
        val run = HousekeepingApi(api).runAndWait(action, params) { r -> state.running = r.progress.ifBlank { "$label…" } }
        when {
            run == null -> toast("$label: still running; see Automations > Activity.")
            run.active -> toast("${run.automationName}: still running; see Automations > Activity.")
            run.quiet -> toast("${run.automationName}: " + if (run.status == "skipped" && run.result.isNotBlank()) run.result else "nothing to change.")
            else -> state.result = run
        }
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        toast("Tidy failed: ${e.userText()}")
    } finally {
        state.running = null
    }
}

@Composable
fun TidyHost(api: OutisApi, state: TidyState, onOpenAutomations: ((String) -> Unit)?, onChanged: () -> Unit, toast: (String) -> Unit) {
    state.running?.let { line ->
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
            Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    }
    state.result?.let { r ->
        HousekeepingRunSheet(api, r, onClose = { state.result = null; onChanged() }, onOpenAutomations = onOpenAutomations, onUndone = onChanged, onMessage = toast)
    }
}

internal object HkIcons {
    val Undo: ImageVector get() = OutisIcons.Undo
    val Sparkle: ImageVector get() = OutisIcons.Sparkles
}

/**
 * Library > Documents > Tidy (web data/windowTidy.js): one "Documents Tidy" run (`documents_tidy`: Junk to the Trash,
 * then Organise documents) with the after-action sheet and its Undo; [start] with a step key runs that step only.
 * Used by Library > Documents and the Trash menu. [state] may be shared with other Tidy buttons on the screen.
 */
class DocsTidy internal constructor(
    private val api: OutisApi,
    private val scope: kotlinx.coroutines.CoroutineScope,
    val state: TidyState,
    private val toast: () -> (String) -> Unit,
    private val onChanged: () -> () -> Unit,
) {
    val busy: Boolean get() = state.running != null

    fun start(step: String = "") {
        if (busy) return
        scope.launch { runTidy(api, state, "documents_tidy", params(step), "Tidying", toast()); onChanged()() }
    }

    companion object {
        /** The run's params: none = every step; a step key = that one. */
        fun params(step: String): JsonObject = buildJsonObject {
            if (step.isNotBlank()) put("steps", JsonArray(listOf(JsonPrimitive(step))))
        }
    }
}

@Composable
fun rememberDocsTidy(api: OutisApi, state: TidyState = remember { TidyState() }, toast: (String) -> Unit, onChanged: () -> Unit): DocsTidy {
    val scope = rememberCoroutineScope()
    val t = androidx.compose.runtime.rememberUpdatedState(toast)
    val c = androidx.compose.runtime.rememberUpdatedState(onChanged)
    return remember(api, state) { DocsTidy(api, scope, state, { t.value }, { c.value }) }
}
