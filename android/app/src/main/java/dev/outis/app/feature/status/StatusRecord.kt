package dev.outis.app.feature.status

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.AppSpec
import dev.outis.app.core.network.AppSpecs
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.RelTime
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.InlineSpinner
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull


/** One progress entry: `facts` (counted by Outis) first, then `model` (the agent's own report, marked). */
data class StatusProgress(val source: String, val done: Double?, val total: Double?, val unit: String, val label: String) {
    val isModel: Boolean get() = source == "model"
}

/** The chat turn's phase (`turn_status`: prefill, writing, waking, loading, ...), server words. */
data class StatusPhase(val state: String, val label: String, val detail: String, val since: String?)

/** Live step count and the current activity (a tool name, "" while the model works). */
data class StatusSteps(val n: Int, val current: String, val kind: String)

/** An action of the record (`POST /api/status/{kind}/{id}/{action}`; [follows]: it opens the record's link). */
data class StatusAction(val kind: String, val label: String) {
    val follows: Boolean get() = kind == "open" || kind == "answer"
    fun text(): String = label.ifBlank { AppSpecs.current.status.actions[kind] ?: kind }
}

/** `{key, kind, id, session_id, project_id, title, state, reason, label, detail, since, started_at, ended_at, phase, steps, progress, action, more_actions, href}`. */
data class StatusRecord(
    val key: String,
    val kind: String,
    val id: String,
    val sessionId: String? = null,
    val projectId: String? = null,
    val title: String = "",
    val state: String,
    val reason: String = "",
    val label: String = "",
    val detail: String = "",
    val since: String? = null,
    val startedAt: String? = null,
    val endedAt: String? = null,
    val phase: StatusPhase? = null,
    val steps: StatusSteps? = null,
    val progress: List<StatusProgress> = emptyList(),
    val action: StatusAction? = null,
    /** Further actions, after [action]. */
    val moreActions: List<StatusAction> = emptyList(),
    val href: String? = null,
) {
    val actions: List<StatusAction> get() = listOfNotNull(action) + moreActions

    fun isLive(spec: AppSpec.StatusSpec = AppSpecs.current.status): Boolean = state in spec.liveStates

    /** The server's label, else the spec's words for the state. */
    fun text(spec: AppSpec.StatusSpec = AppSpecs.current.status): String = label.ifBlank { spec.label(state, reason) }

    /** Elapsed ms: `(ended_at || now) - started_at`; an ended record without `ended_at` stops at `since`. Null without a start. */
    fun elapsedMs(now: Long, spec: AppSpec.StatusSpec = AppSpecs.current.status): Long? {
        val start = RelTime.millis(startedAt) ?: return null
        val end = RelTime.millis(endedAt) ?: if (isLive(spec)) now else (RelTime.millis(since) ?: now)
        return (end - start).coerceAtLeast(0)
    }

    /** The clock moves (live, no end time). */
    fun ticks(spec: AppSpec.StatusSpec = AppSpecs.current.status): Boolean = isLive(spec) && endedAt == null && startedAt != null

    companion object {
        fun from(o: JsonObject?): StatusRecord? {
            o ?: return null
            val kind = o.s("kind") ?: return null
            val id = o.s("id").orEmpty()
            val state = o.s("state") ?: return null
            return StatusRecord(
                key = o.s("key") ?: "$kind:$id",
                kind = kind,
                id = id,
                sessionId = o.s("session_id"),
                projectId = o.s("project_id"),
                title = o.s("title").orEmpty(),
                state = state,
                reason = o.s("reason").orEmpty(),
                label = o.s("label").orEmpty(),
                detail = o.s("detail").orEmpty(),
                since = o.s("since"),
                startedAt = o.s("started_at"),
                endedAt = o.s("ended_at"),
                phase = (o["phase"] as? JsonObject)?.let { p ->
                    p.s("state")?.let { StatusPhase(it, p.s("label").orEmpty(), p.s("detail").orEmpty(), p.s("since")) }
                },
                steps = (o["steps"] as? JsonObject)?.let { s ->
                    StatusSteps((s["n"] as? JsonPrimitive)?.intOrNull ?: 0, s.s("current").orEmpty(), s.s("kind").orEmpty())
                },
                progress = (o["progress"] as? JsonArray).orEmpty().mapNotNull { e ->
                    val p = e as? JsonObject ?: return@mapNotNull null
                    StatusProgress(p.s("source") ?: "facts", p.d("done"), p.d("total"), p.s("unit").orEmpty(), p.s("label").orEmpty())
                }.sortedBy { if (it.isModel) 1 else 0 },
                action = action(o["action"]),
                moreActions = (o["more_actions"] as? JsonArray).orEmpty().mapNotNull(::action),
                href = o.s("href"),
            )
        }

        private fun action(el: JsonElement?): StatusAction? =
            (el as? JsonObject)?.let { a -> a.s("kind")?.let { StatusAction(it, a.s("label").orEmpty()) } }

        /** A `records` array (or any array of records); unreadable entries dropped. */
        fun list(el: JsonElement?): List<StatusRecord> =
            (el as? JsonArray).orEmpty().mapNotNull { from(it as? JsonObject) }

        private fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull?.takeIf { it.isNotEmpty() }
        private fun JsonObject.d(k: String): Double? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull
    }
}

/** `{state, reason, label}` of a chat's turn (`/api/sessions` row `status`, the `session` event). */
data class StatusBrief(val state: String, val reason: String = "", val label: String = "") {
    fun text(spec: AppSpec.StatusSpec = AppSpecs.current.status): String = label.ifBlank { spec.label(state, reason) }
    fun isLive(spec: AppSpec.StatusSpec = AppSpecs.current.status): Boolean = state in spec.liveStates

    companion object {
        fun from(o: JsonObject?): StatusBrief? {
            val state = (o?.get("state") as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() } ?: return null
            fun s(k: String) = (o[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
            return StatusBrief(state, s("reason"), s("label"))
        }
    }
}

/** Words and picks over records (pure, JVM-tested). */
object StatusText {
    /** Kinds the chat's Background chip covers (the Goal, Plan, Lookout and Research views have their own). */
    val BACKGROUND_KINDS = setOf("helper", "wakeup", "bg_job")

    /** Urgency for "the one to show": waiting for you, paused, running / preparing, queued / waiting, the rest. */
    fun rank(state: String): Int = when (state) {
        "waiting_you" -> 0
        "paused" -> 1
        "running", "preparing" -> 2
        "queued", "waiting" -> 3
        else -> 4
    }

    /** web ui/widgets/ticker.js fmtElapsed: "42s", "3m 5s", "1h 12m"; from 48 h "319 d 23 h". */
    fun elapsed(ms: Long): String {
        val s = (ms.coerceAtLeast(0) + 500) / 1000
        if (s < 60) return "${s}s"
        val m = s / 60
        if (m < 60) return "${m}m ${s % 60}s"
        val h = m / 60
        if (h < 48) return "${h}h ${m % 60}m"
        return "${h / 24} d ${h % 24} h"
    }

    private fun num(d: Double?): String = when {
        d == null -> "?"
        d == Math.floor(d) && !d.isInfinite() -> d.toLong().toString()
        else -> d.toString()
    }

    /** The entry's label, else "N of M unit" (facts) / "<model mark> N/M unit" (model). */
    fun progress(p: StatusProgress, spec: AppSpec.StatusSpec = AppSpecs.current.status): String {
        if (p.label.isNotBlank()) return p.label
        val unit = if (p.unit.isNotBlank()) " ${p.unit}" else ""
        return if (p.isModel) "${spec.modelMark.ifBlank { "agent reports" }} ${num(p.done)}${p.total?.let { "/${num(it)}" } ?: ""}$unit"
        else if (p.total != null) "${num(p.done ?: 0.0)} of ${num(p.total)}$unit" else "${num(p.done)}$unit"
    }

    /** Facts first, then the agent's report: "turn 4 of 60 · 2 h of 8 h · agent reports 3/10". */
    fun progressLine(list: List<StatusProgress>): String =
        list.sortedBy { if (it.isModel) 1 else 0 }.map { progress(it) }.filter { it.isNotBlank() }.joinToString(" · ")

    /** "14 steps · web_search" / "1 step" / "" (no steps). */
    fun steps(s: StatusSteps?): String {
        if (s == null || s.n <= 0) return ""
        val n = "${s.n} step${if (s.n == 1) "" else "s"}"
        return if (s.current.isNotBlank()) "$n · ${s.current}" else n
    }

    /** The first record of [kind] (the record list of one chat holds one turn, goal, plan). */
    fun ofKind(records: List<StatusRecord>, kind: String): StatusRecord? = records.firstOrNull { it.kind == kind }

    /** The record of [kind] with [id]. */
    fun find(records: List<StatusRecord>, kind: String, id: String?): StatusRecord? =
        if (id.isNullOrBlank()) null else records.firstOrNull { it.kind == kind && it.id == id }

    /** The chat's Background work: live helpers, continuations and jobs, most urgent first. */
    fun background(records: List<StatusRecord>, spec: AppSpec.StatusSpec = AppSpecs.current.status): List<StatusRecord> =
        records.filter { it.kind in BACKGROUND_KINDS && it.isLive(spec) }.sortedBy { rank(it.state) }

    /** One chip text for [live] (most urgent first): its label, "+N" for the rest. Null when nothing is live. */
    fun backgroundChip(live: List<StatusRecord>): String? {
        val top = live.firstOrNull() ?: return null
        return if (live.size > 1) "${top.text()} +${live.size - 1}" else top.text()
    }

    /** Badge tone of a state (the web's `.status-badge[data-state]`). */
    fun tone(state: String): BadgeTone = when (state) {
        "running", "preparing", "waiting_you" -> BadgeTone.Accent
        "waiting", "paused", "queued" -> BadgeTone.Warn
        "failed" -> BadgeTone.Error
        "done" -> BadgeTone.Success
        else -> BadgeTone.Neutral
    }

    private fun asksYou(r: StatusRecord) = r.state == "waiting_you" || (r.state == "waiting" && r.reason == "you")

    /** "2 running · 1 queued · 1 waiting for you · 1 paused" (web statusChip.js `countWords`). */
    fun countWords(records: List<StatusRecord>, paused: Int = 0, spec: AppSpec.StatusSpec = AppSpecs.current.status): String {
        val you = records.count(::asksYou)
        val held = paused + records.count { it.state == "paused" }
        val queued = records.count { it.state == "queued" }
        val on = records.count { it.isLive(spec) && !asksYou(it) && it.state !in setOf("paused", "queued") }
        return listOfNotNull("$on running".takeIf { on > 0 }, "$queued queued".takeIf { queued > 0 }, "$you waiting for you".takeIf { you > 0 }, "$held paused".takeIf { held > 0 }).joinToString(" · ")
    }

    /** States drawn with a spinner instead of a dot. */
    fun spins(rec: StatusRecord): Boolean = rec.state in setOf("preparing", "running") && rec.endedAt == null

    /** The line under a chip: steps, elapsed, progress, detail ("" parts dropped). */
    fun meta(rec: StatusRecord, now: Long, detail: Boolean = false): String = listOfNotNull(
        steps(rec.steps).ifBlank { null },
        rec.elapsedMs(now)?.let(::elapsed),
        progressLine(rec.progress).ifBlank { null },
        rec.detail.takeIf { detail && it.isNotBlank() },
    ).joinToString(" · ")
}

/** `/api/status*` (src/app/routes/status.py). */
class StatusApi(private val api: OutisApi) {
    /** `GET /api/status` → `{records, count, at}` (live only). */
    suspend fun all(): List<StatusRecord> = StatusRecord.list(api.get("/api/status").jsonOrEmpty()["records"])

    /** `GET /api/status/chat/{sid}` → `{records, turn}`: every record of one chat (turn first). */
    suspend fun chat(sid: String): List<StatusRecord> =
        StatusRecord.list(api.get("/api/status/chat/${sid.encodeURLPathPart()}").jsonOrEmpty()["records"])

    /** `POST /api/status/{kind}/{id}/{action}` → `{ok, result, record}`; the new record (null when it is gone). */
    suspend fun act(rec: StatusRecord, action: String): StatusRecord? {
        val out = api.postJson("/api/status/${rec.kind.encodeURLPathPart()}/${rec.id.encodeURLPathPart()}/${action.encodeURLPathPart()}").jsonOrEmpty()
        return StatusRecord.from(out["record"] as? JsonObject)
    }
}

/** The state dot (or spinner while it runs); colours from the theme only. */
@Composable
fun StatusDot(rec: StatusRecord, modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    val lost by dev.outis.app.core.platform.events.LiveEvents.lost.collectAsState()
    if (StatusText.spins(rec) && !lost) {
        InlineSpinner(modifier, size = 12.dp)
        return
    }
    val color: Color = if (lost) c.muted else when (StatusText.tone(rec.state)) {
        BadgeTone.Accent -> c.primary
        BadgeTone.Warn -> c.warn
        BadgeTone.Error -> c.error
        BadgeTone.Success -> c.success
        BadgeTone.Neutral -> if (rec.state == "idle") c.divider else c.muted
    }
    Box(modifier.size(8.dp).clip(CircleShape).background(color))
}

/**
 * One status chip: dot by state, the server's label, then steps · elapsed · progress (facts first, the agent's
 * report in italics) and its actions. [compact]: dot + label only (rows that show more elsewhere).
 * [onAction] null hides them; one that [StatusAction.follows] is the caller's to follow (href).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun StatusChip(
    rec: StatusRecord,
    modifier: Modifier = Modifier,
    compact: Boolean = false,
    detail: Boolean = false,
    onAction: ((StatusRecord, StatusAction) -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    val lost by dev.outis.app.core.platform.events.LiveEvents.lost.collectAsState()
    val ticks = rec.ticks() && !lost
    LaunchedEffect(rec.key, ticks) { while (ticks) { delay(1000); now = System.currentTimeMillis() } }
    val tone = StatusText.tone(rec.state)
    val fg = if (lost) c.muted else when (tone) {
        BadgeTone.Accent -> c.primary
        BadgeTone.Warn -> c.warn
        BadgeTone.Error -> c.error
        BadgeTone.Success -> c.success
        BadgeTone.Neutral -> c.muted
    }
    val text = rec.text()
    Column(modifier.semantics { contentDescription = text }, verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            StatusDot(rec)
            Text(text, style = OutisText.meta, color = fg, maxLines = 1, modifier = Modifier.weight(1f, fill = false))
            if (!compact) {
                if (onAction != null) rec.actions.forEach { a -> GhostButton(a.text(), onClick = { onAction(rec, a) }, small = true) }
            }
        }
        if (!compact) {
            val facts = rec.progress.filter { !it.isModel }
            val claims = rec.progress.filter { it.isModel }
            val head = listOfNotNull(
                StatusText.steps(rec.steps).ifBlank { null },
                rec.elapsedMs(now)?.let(StatusText::elapsed),
            ) + facts.map { StatusText.progress(it) }
            if (head.isNotEmpty() || claims.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (head.isNotEmpty()) Text(head.joinToString(" · "), style = OutisText.meta, color = c.muted)
                // The agent's own count, never mixed into the facts.
                claims.forEach { Text((if (head.isNotEmpty()) "· " else "") + StatusText.progress(it), style = OutisText.meta.copy(fontStyle = FontStyle.Italic), color = c.muted) }
            }
            val more = listOfNotNull(rec.detail.ifBlank { null }, rec.phase?.detail?.ifBlank { null }).distinct()
            if (detail && more.isNotEmpty()) Text(more.joinToString(" · "), style = OutisText.meta, color = c.muted)
        }
    }
}
