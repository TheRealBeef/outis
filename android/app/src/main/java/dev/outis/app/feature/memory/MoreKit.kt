package dev.outis.app.feature.memory

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.delay
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/**
 * A pull-to-refresh lazy list that always shows a state: spinner on first load, error with Retry,
 * [emptyTitle] (+ [emptyBody]) when there are no rows, else [rows]. [header] stays above the rows.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun StateList(
    loading: Boolean,
    error: String?,
    isEmpty: Boolean,
    emptyTitle: String,
    onRefresh: () -> Unit,
    modifier: Modifier = Modifier,
    emptyBody: String? = null,
    header: (LazyListScope.() -> Unit)? = null,
    rows: LazyListScope.() -> Unit,
) {
    PullToRefreshBox(isRefreshing = loading && !isEmpty, onRefresh = onRefresh, modifier = modifier.fillMaxSize()) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl * 3)) {
            header?.invoke(this)
            if (error != null) item { ErrorState(error, onRefresh) }
            if (isEmpty) {
                when {
                    loading -> item { LoadingState() }
                    error == null -> item { dev.outis.app.core.ui.components.CardGroup(null) { EmptyState(emptyTitle, body = emptyBody) } }
                }
            } else {
                rows()
            }
        }
    }
}

/** A muted hint line at the gutter. */
@Composable
internal fun HintText(text: String, modifier: Modifier = Modifier, color: androidx.compose.ui.graphics.Color = MaterialTheme.colorScheme.muted) {
    Text(text, modifier.padding(horizontal = Space.gutter, vertical = Space.xs), style = MaterialTheme.typography.bodySmall, color = color)
}

// ── Housekeeping runs (Memory Tidy / Dedupe / bulk delete) ──────

/** One changed item of a run (src/data/housekeeping_runs.py `item`; web data/housekeepingRuns.js `_changeLi`). */
@Serializable
data class RunItem(
    val change: String = "",
    val label: String = "",
    val before: String? = null,
    val after: String? = null,
    val step: Int? = null,
)

@Serializable
data class RunUndone(val undone: Int = 0, val conflicts: Int = 0)

@Serializable
data class RunRecord(
    val items: List<RunItem> = emptyList(),
    val undo: List<JsonObject> = emptyList(),
    val undone: RunUndone? = null,
    val more: Int = 0,
    /** Undo per change only (knowledge migration): no "Undo this run". */
    @SerialName("step_undo_only") val stepUndoOnly: Boolean = false,
)

/** `run_view` (src/data/housekeeping_runs.py:330-334). */
@Serializable
data class HousekeepingRun(
    val id: String = "",
    @SerialName("automation_id") val automationId: String? = null,
    @SerialName("automation_name") val automationName: String = "",
    val action: String? = null,
    val status: String = "",
    val result: String? = null,
    val error: String? = null,
    val record: RunRecord? = null,
) {
    val active: Boolean get() = status == "queued" || status == "running"
    val canUndo: Boolean get() = record != null && record.undo.isNotEmpty() && record.undone == null && !active

    /** Web `_headline` (data/housekeepingRuns.js:144-148). */
    val headline: String get() = when {
        status == "error" -> "$automationName failed"
        record?.undone != null -> "$automationName: undone"
        else -> "$automationName finished"
    }

    /** Web `recordSummary` (data/housekeepingRuns.js:62-66): "3 removed, 1 updated". */
    val summary: String get() =
        (record?.items ?: emptyList()).groupingBy { it.change }.eachCount().entries.joinToString(", ") { "${it.value} ${it.key}" }

    /** True when the web would only toast (data/housekeepingRuns.js:133-141): finished with nothing changed. */
    val nothingChanged: Boolean get() = status != "error" && (record?.items ?: emptyList()).isEmpty()
}

@Serializable
private data class RunEnvelope(val run: HousekeepingRun? = null)

@Serializable
private data class RunStarted(@SerialName("run_id") val runId: String = "", @SerialName("automation_name") val automationName: String = "")

/** One step of a window's Tidy (`GET /api/automations/housekeeping-runs/tidy`, src/automations/builtin_actions.py `window_tidy_view`). */
@Serializable
data class TidyStep(val key: String = "", val label: String = "", val help: String = "")

/** A list window's Tidy: its built-in [action] (one run, options = steps) and the steps the menu lists. */
@Serializable
data class WindowTidy(val action: String = "", val name: String = "", val steps: List<TidyStep> = emptyList()) {
    /** The web's tooltip "Tidy: merge duplicates, fold into pages". */
    fun title(): String = steps.map { it.label.lowercase() }.filter { it.isNotBlank() }.joinToString(", ").let { if (it.isBlank()) "Tidy" else "Tidy: $it" }
}

@Serializable
private data class TidyWindows(val windows: Map<String, WindowTidy> = emptyMap())

/** Web `_undoneNote` (data/housekeepingRuns.js:289-291). */
fun undoneNote(u: RunUndone): String =
    "Undone: ${u.undone} change${if (u.undone == 1) "" else "s"} put back" +
        (if (u.conflicts > 0) "; ${u.conflicts} changed again since and left as they are." else ".")

fun parseRunEnvelope(text: String): HousekeepingRun? = OutisJson.decodeFromString(RunEnvelope.serializer(), text).run

/** `/api/automations/housekeeping-runs` (src/automations/routes/automations.py:1641-1745), as static/js/data/housekeepingRuns.js. */
class HousekeepingApi(private val api: OutisApi) {
    /** `POST /api/automations/housekeeping-runs {action, params}` (src/automations/routes/automations.py:1641-1678). */
    suspend fun start(action: String, steps: List<String> = emptyList()): Pair<String, String> {
        val params = if (steps.isEmpty()) JsonObject(emptyMap())
            else buildJsonObject { put("steps", kotlinx.serialization.json.JsonArray(steps.map { kotlinx.serialization.json.JsonPrimitive(it) })) }
        val r = api.postJson("/api/automations/housekeeping-runs", buildJsonObject { put("action", action); put("params", params) }).decode(RunStarted.serializer())
        return r.runId to r.automationName
    }

    /** Each list window's Tidy (`GET /api/automations/housekeeping-runs/tidy`); key = window ("memory", "documents", ...). */
    suspend fun tidyWindows(): Map<String, WindowTidy> =
        api.get("/api/automations/housekeeping-runs/tidy").parsed { OutisJson.decodeFromString(TidyWindows.serializer(), it).windows }

    /** `GET /api/automations/housekeeping-runs/{id}` (src/automations/routes/automations.py:1700-1706). */
    suspend fun get(runId: String): HousekeepingRun? = api.get("/api/automations/housekeeping-runs/${enc(runId)}").parsed { parseRunEnvelope(it) }

    /** `POST .../{id}/undo` (src/automations/routes/automations.py:1708-1718). */
    suspend fun undo(runId: String): HousekeepingRun? = api.postJson("/api/automations/housekeeping-runs/${enc(runId)}/undo").parsed { parseRunEnvelope(it) }

    /** `POST .../{id}/undo/{step}` (src/automations/routes/automations.py:1720-1731): one change put back. */
    suspend fun undoStep(runId: String, step: Int): HousekeepingRun? =
        api.postJson("/api/automations/housekeeping-runs/${enc(runId)}/undo/$step").parsed { parseRunEnvelope(it) }

    /**
     * Start [action] and follow it as the web's `runHousekeeping` / `waitForRun` (data/housekeepingRuns.js:91-128):
     * poll every 1.5 s for up to 15 min; a run row missing 5 times means it ended with nothing to do.
     * Returns null while still running at the end (the caller says "see Automations > Activity").
     */
    suspend fun run(action: String, steps: List<String> = emptyList(), onProgress: (HousekeepingRun) -> Unit = {}): Pair<String, HousekeepingRun?> {
        val (runId, name) = start(action, steps)
        val poll = dev.outis.app.core.platform.events.JobPoll(1500, dev.outis.app.core.platform.events.JobPoll.RUN_CAP_MS)
        var misses = 0
        var last: HousekeepingRun? = null
        while (!poll.expired) {
            val r = attempt { get(runId) }
            val run = r.getOrNull()
            if (run == null) {
                val msg = r.exceptionOrNull()?.message.orEmpty()
                if ((msg.contains("Unknown run") || (r.exceptionOrNull() as? ApiException)?.status == 404) && ++misses >= 5) {
                    return name to HousekeepingRun(id = runId, automationName = name, status = "skipped")
                }
            } else {
                last = run.copy(automationName = run.automationName.ifBlank { name })
                if (!run.active) return name to last
                onProgress(last)
            }
            poll.pause()
        }
        return name to last?.takeIf { !it.active }
    }
}

/**
 * The after-action sheet for a finished run (web `showHousekeepingResult`, data/housekeepingRuns.js:471-509):
 * headline, summary, each change with its own Undo, "Undo this run".
 */
@Composable
internal fun RunResultSheet(
    run: HousekeepingRun,
    onDismiss: () -> Unit,
    onUndoRun: () -> Unit,
    onUndoStep: (Int) -> Unit,
) {
    OutisSheet(onDismiss = onDismiss, title = run.headline, subtitle = run.summary.ifBlank { null }, closeButton = true) {
        val rec = run.record
        if (!run.result.isNullOrBlank() && !(run.status == "error" && run.error?.trim() == run.result.trim())) {
            HintText(run.result)
        }
        if (run.status == "error" && !run.error.isNullOrBlank()) HintText(run.error, color = MaterialTheme.colorScheme.error)
        rec?.undone?.let { HintText(undoneNote(it)) }
        val items = rec?.items.orEmpty()
        if (items.isNotEmpty()) {
            CardGroup(title = "Changes", count = items.size) {
                items.forEachIndexed { i, it ->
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
                            stepUndone -> ({ Text("(undone)", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) })
                            run.canUndo -> ({ GhostButton("Undo", { onUndoStep(it.step) }, small = true) })
                            else -> null
                        },
                        divider = i < items.lastIndex,
                    )
                }
            }
            if ((rec?.more ?: 0) > 0) HintText("…and ${rec!!.more} more")
        }
        if (run.canUndo && run.record?.stepUndoOnly != true) {
            Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
                GhostButton("Undo this run", onUndoRun)
            }
        }
    }
}

// ── Select all matching (web ui/widgets/listKit.js `selectAllMatching`) ───

/**
 * "Select all matching" for a server-paged list: every item the filter and search match, not only the loaded rows,
 * capped at [MAX] (one bulk call; LIST_KIT_MATCH_MAX in src/constants.py).
 */
object SelectMatching {
    const val MAX = 200

    /** How many a pick would select. */
    fun target(total: Int, loaded: Int): Int = minOf(maxOf(total, loaded), MAX)

    /** The button shows in Select mode while fewer than every matching item are picked. */
    fun shown(selecting: Boolean, selected: Int, total: Int, loaded: Int): Boolean {
        val n = target(total, loaded)
        return selecting && n > 0 && selected < n
    }

    /** "Select all 73 matching", or "Select the first 200 matching" past the cap. */
    fun label(total: Int, loaded: Int): String =
        if (maxOf(total, loaded) > MAX) "Select the first $MAX matching" else "Select all ${target(total, loaded)} matching"

    /** Count line once picked: "All 73 matching selected". */
    fun countText(selected: Int, matchingAll: Int): String =
        if (matchingAll > 0 && selected >= matchingAll) "All $selected matching selected" else "$selected selected"

    /** Offsets of the pages still to fetch ([page] rows each, the server's page cap) to reach [target]. */
    fun offsets(total: Int, loaded: Int, page: Int): List<Int> {
        val want = target(total, loaded)
        if (page <= 0 || loaded >= want) return emptyList()
        return (loaded until want step page).toList()
    }

    /** Loaded ids then fetched ones, de-duplicated, at most [MAX]. */
    fun ids(loaded: List<String>, fetched: List<String>): List<String> = (loaded + fetched).distinct().take(MAX)

    /** Fetch the rest ([fetch] = one page from an offset) and return the ids to select. */
    suspend fun pick(loaded: List<String>, total: Int, page: Int, fetch: suspend (offset: Int, limit: Int) -> List<String>): List<String> {
        val more = ArrayList<String>()
        for (o in offsets(total, loaded.size, page)) {
            val got = fetch(o, page)
            more += got
            if (got.size < page) break
        }
        return ids(loaded, more)
    }
}

/** The Select bar's "Select all N matching" link; hidden when every matching item is picked. */
@Composable
fun SelectMatchingLink(selecting: Boolean, selected: Int, total: Int, loaded: Int, busy: Boolean = false, onPick: () -> Unit) {
    if (!SelectMatching.shown(selecting, selected, total, loaded)) return
    dev.outis.app.core.ui.components.LinkButton(if (busy) "Selecting…" else SelectMatching.label(total, loaded), onClick = onPick, enabled = !busy)
}
