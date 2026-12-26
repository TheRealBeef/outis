package dev.outis.app.feature.projects

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.FoldLine
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class DiffRow(val op: String = "same", val text: String = "", val old: String = "", val moved: Boolean = false)

@Serializable
data class LeadSummary(val value: Double = 0.0, val percent: Int = 0, val done: Int = 0, val total: Int = 0,
                       val counts: Map<String, Int> = emptyMap(), val questions: Int = 0, val changes: Int = 0,
                       val line: String = "")

@Serializable
data class NowWorker(val id: String = "", val label: String = "", val name: String = "", val look: String = "",
                     val line: String = "", @SerialName("session_id") val sessionId: String = "",
                     @SerialName("sub_done") val subDone: Int = 0, @SerialName("sub_total") val subTotal: Int = 0,
                     @SerialName("moved_at") val movedAt: String? = null)

@Serializable
data class NowRow(val step: Int? = null, val text: String = "", val look: String = "",
                  @SerialName("moved_at") val movedAt: String? = null, val workers: List<NowWorker> = emptyList())

@Serializable
data class SinceItem(val kind: String = "", val step: Int? = null, val text: String = "", val label: String = "",
                     val name: String = "", val look: String = "", @SerialName("session_id") val sessionId: String = "",
                     val at: String? = null)

@Serializable
data class LeadSince(@SerialName("seen_at") val seenAt: String? = null, val items: List<SinceItem> = emptyList(),
                     val more: Int = 0, val outputs: Int = 0)

@Serializable
data class BoardCardRef(val step: Int? = null, val worker: String? = null)

@Serializable
data class BoardColumn(val key: String = "", val title: String = "", val cards: List<BoardCardRef> = emptyList())

@Serializable
data class OutputItem(val kind: String = "", val label: String = "", val path: String = "", val href: String = "",
                      val change: String = "", val at: String? = null, val worker: String = "", val name: String = "",
                      @SerialName("session_id") val sessionId: String = "", val steps: List<Int> = emptyList())

@Serializable
data class LeadOutputs(val items: List<OutputItem> = emptyList(), val total: Int = 0)

@Serializable
data class DetailHead(val kind: String = "step", val n: Int? = null, val text: String = "", val check: String = "",
                      val result: String = "", val look: String = "", val done: Boolean = false,
                      @SerialName("sub_done") val subDone: Int = 0, @SerialName("sub_total") val subTotal: Int = 0)

@Serializable
data class DetailWorker(val id: String = "", val label: String = "", val name: String = "", val status: String = "",
                        val look: String = "", @SerialName("session_id") val sessionId: String = "",
                        val goal: String = "", val check: String = "", val result: String = "",
                        val lines: List<String> = emptyList(), val turns: Int = 0, val hours: Double = 0.0,
                        @SerialName("moved_at") val movedAt: String? = null, val subplan: SubPlan? = null,
                        @SerialName("can_stop") val canStop: Boolean = false,
                        @SerialName("can_steer") val canSteer: Boolean = false,
                        /** Worker <-> lead messages. */
                        val talk: List<TalkItem> = emptyList())

@Serializable
data class StepDetail(val head: DetailHead = DetailHead(), val workers: List<DetailWorker> = emptyList(),
                      val outputs: LeadOutputs = LeadOutputs())

/** One board card: a lead step or a worker on no step (Other work). */
data class BoardCard(val step: LeadStep? = null, val worker: LeadWorker? = null)

/** Plan tab filters (chip row): hide done, only needs you / stuck, one worker (id). */
data class PlanFilter(val hideDone: Boolean = false, val attention: Boolean = false, val worker: String? = null) {
    val any: Boolean get() = hideDone || attention || worker != null
}

/** A pending change to answer inline: plan id, change id, its diff. */
data class PendingChange(val planId: String, val changeId: String, val diff: List<DiffRow>, val who: String)

/** Pure text and grouping helpers (JVM-tested). */
object BoardText {
    private fun instant(at: String?): java.time.Instant? = dev.outis.app.core.ui.RelTime.parse(at)

    /** [RelTime] of [at] against the server's [now]; '' = unknown. */
    fun ago(at: String?, now: String?): String {
        val a = instant(at) ?: return ""
        val n = instant(now) ?: java.time.Instant.now()
        return dev.outis.app.core.ui.RelTime.of(minOf(a, n), n)
    }

    fun subLine(done: Int, total: Int): String = if (total > 0) "($done of $total)" else ""

    /** "Step 2 · Build the site" / Other work's reason. */
    fun nowHead(r: NowRow): String = if (r.step != null) "Step ${r.step} · ${r.text}" else listOf("Other work", r.text.ifBlank { null }).filterNotNull().joinToString(" · ")

    /** "Build the site · in progress · Templates done (12 of 40) · updated 3 min ago". */
    fun nowWorker(w: NowWorker, now: String?): String {
        val tail = listOf(w.line.ifBlank { null }, subLine(w.subDone, w.subTotal).ifBlank { null }).filterNotNull().joinToString(" ")
        return listOf(w.name.ifBlank { w.label }, LeadText.word(w.look), tail.ifBlank { null },
            ago(w.movedAt, now).ifBlank { null }?.let { "updated $it" }).filterNotNull().joinToString(" · ")
    }

    /** "Step 2 done: text" / "Photos finished: result" / "Report: 1/4 steps done". */
    fun sinceLine(i: SinceItem): String = when (i.kind) {
        "step" -> (if (i.step != null) "Step ${i.step} done" else "Done") + (if (i.text.isNotBlank()) ": ${i.text}" else "")
        "worker" -> {
            val verb = when (i.look) { "failed" -> "failed"; "stopped" -> "stopped"; "checking" -> "finished, being checked"; else -> "finished" }
            "${i.name.ifBlank { i.label }} $verb" + (if (i.text.isNotBlank()) ": ${i.text}" else "")
        }
        "report" -> "Report" + (if (i.text.isNotBlank()) ": ${i.text}" else "")
        else -> i.text
    }

    /** Items shown at first stay for the rest of the visit; newer ones join (newest first). */
    fun mergeSince(kept: List<SinceItem>, fresh: List<SinceItem>): List<SinceItem> =
        (fresh + kept).distinctBy { Triple(it.kind, it.at, it.text + it.label + it.step) }.sortedByDescending { it.at.orEmpty() }

    /** "Added: x" / "Removed: x" / "Reworded: old → new" / "Moved: x"; null for unchanged rows. */
    fun diffLine(d: DiffRow): String? = when (d.op) {
        "added" -> "Added: ${d.text}"
        "removed" -> "Removed: ${d.text}"
        "reworded" -> "Reworded: ${d.old} → ${d.text}"
        "moved" -> "Moved: ${d.text}"
        else -> null
    }

    fun pendingChanges(v: LeadView): List<PendingChange> {
        val out = mutableListOf<PendingChange>()
        val plan = v.plan ?: return out
        if (v.run == null) return out
        plan.pendingChange?.takeIf { it.status == "pending" && it.id.isNotBlank() && plan.id.isNotBlank() }?.let {
            out += PendingChange(plan.id, it.id, it.diff, "Lead plan")
        }
        (plan.steps.flatMap { it.workers } + plan.other).forEach { w ->
            val sp = w.subplan ?: return@forEach
            if (sp.pending.isNotBlank() && sp.id.isNotBlank()) out += PendingChange(sp.id, sp.pending, sp.pendingDiff, "${w.name.ifBlank { w.label }}'s plan")
        }
        return out
    }

    /** Names of the workers a step only points to: "also worked on by Photos". */
    fun pointerNames(s: LeadStep, run: LeadRun?): String {
        if (s.pointers.isEmpty()) return ""
        val names = s.pointers.map { p -> run?.workers?.firstOrNull { it.id == p.id || it.label == p.label }?.name?.ifBlank { null } ?: p.label }
        return "also worked on by " + names.joinToString(", ")
    }

    /** Worker names of a step: those shown under it. */
    fun workerNames(s: LeadStep): String = s.workers.joinToString(", ") { it.name.ifBlank { it.label } }

    fun stepNo(s: LeadStep, i: Int): Int = if (s.n > 0) s.n else i + 1

    fun keepStep(s: LeadStep, f: PlanFilter): Boolean {
        if (f.hideDone && s.lookKey == "done") return false
        if (f.attention && s.lookKey !in setOf("needs_you", "stuck")) return false
        if (f.worker != null && s.workers.none { it.id == f.worker } && s.pointers.none { it.id == f.worker }) return false
        return true
    }

    fun keepWorker(w: LeadWorker, f: PlanFilter): Boolean {
        if (f.hideDone && w.lookKey in setOf("done", "stopped", "failed")) return false
        if (f.attention && w.lookKey != "needs_you") return false
        if (f.worker != null && w.id != f.worker) return false
        return true
    }

    /** Worker chips of the filter row: everyone in the run, start order. */
    fun workerChips(v: LeadView): List<Pair<String, String>> = v.run?.workers.orEmpty().sortedBy { it.number }.map { it.id to it.name.ifBlank { it.label } }

    /** Board columns resolved to cards from the plan tree, filtered. */
    fun boardCards(v: LeadView, f: PlanFilter = PlanFilter()): List<Pair<BoardColumn, List<BoardCard>>> {
        val plan = v.plan ?: return emptyList()
        val steps = plan.steps.mapIndexed { i, s -> stepNo(s, i) to s }.toMap()
        return v.board.map { col ->
            col to col.cards.mapNotNull { ref ->
                when {
                    ref.step != null -> steps[ref.step]?.takeIf { keepStep(it, f) }?.let { BoardCard(step = it) }
                    ref.worker != null -> plan.other.firstOrNull { it.id == ref.worker }?.takeIf { keepWorker(it, f) }?.let { BoardCard(worker = it) }
                    else -> null
                }
            }
        }
    }

    /** "12 turns · 1h12m". */
    fun usage(w: DetailWorker): String = "${w.turns} turn${if (w.turns == 1) "" else "s"} · ${LeadText.duration(w.hours)}"

    fun outputLine(o: OutputItem, now: String?): String {
        val kind = when (o.kind) { "page" -> "Wiki page"; "file" -> "File"; "document" -> "Document"; else -> o.kind }
        return listOf("$kind ${o.change}".trim(), o.label, o.name.ifBlank { o.worker }.ifBlank { null }, ago(o.at, now).ifBlank { null })
            .filterNotNull().joinToString(" · ")
    }

    /** Document id of a `#document-<id>` link. */
    fun documentId(href: String): String = href.substringAfter("#document-", "").let { java.net.URLDecoder.decode(it, "UTF-8") }
}

/** Board / detail / seen / outputs / plan change routes; detail, outputs and worker actions under the run [rid]. */
class BoardApi(private val api: OutisApi) {
    private fun base(pid: String) = LeadPaths.base(pid)
    private fun run(pid: String, rid: String) = LeadPaths.run(pid, rid)

    /** Mark seen; [rid] = which run's view comes back. */
    suspend fun seen(pid: String, at: String?, rid: String? = null): LeadView = api.postJson("${base(pid)}/seen", buildJsonObject {
        at?.let { put("at", it) }; rid?.takeIf { it.isNotBlank() }?.let { put("run", it) }
    }).decode(LeadView.serializer())

    suspend fun detail(pid: String, rid: String, step: Int?, worker: String?): StepDetail =
        api.get("${run(pid, rid)}/detail", if (step != null) mapOf("step" to step) else mapOf("worker" to worker)).decode(StepDetail.serializer())

    suspend fun outputs(pid: String, rid: String, limit: Int = 500): LeadOutputs =
        api.get("${run(pid, rid)}/outputs", mapOf("limit" to limit)).decode(LeadOutputs.serializer())

    suspend fun steerWorker(pid: String, rid: String, worker: String, message: String) {
        api.postJson("${run(pid, rid)}/steer", buildJsonObject { put("message", message); put("worker", worker) })
    }

    suspend fun stopWorker(pid: String, rid: String, wid: String) {
        api.postJson("${run(pid, rid)}/workers/${wid.encodeURLPathPart()}/stop")
    }

    suspend fun answerChange(planId: String, changeId: String, approve: Boolean) {
        api.postJson("/api/plans/${planId.encodeURLPathPart()}/change", buildJsonObject {
            put("change_id", changeId); put("decision", if (approve) "approve" else "reject")
        })
    }
}

@Composable
internal fun lookColor(look: String): Color {
    val c = MaterialTheme.colorScheme
    return when (look) {
        "running" -> c.success
        "checking", "queued" -> c.warn
        "needs_you", "stuck", "failed" -> c.error
        "done" -> c.accent
        else -> c.muted
    }
}

@Composable
internal fun StateDot(look: String) {
    Box(Modifier.size(7.dp).clip(CircleShape).background(lookColor(look)))
}

@Composable
internal fun MiniProgress(done: Int, total: Int, modifier: Modifier = Modifier) {
    if (total <= 0) return
    LinearProgressIndicator(progress = { done.toFloat() / total }, modifier = modifier.fillMaxWidth().padding(vertical = Space.xxs),
        color = MaterialTheme.colorScheme.accent, trackColor = MaterialTheme.colorScheme.surfaceVariant)
}

/** Top of the Overview: progress bar (lead steps, workers' sub-steps weighted in) + one plain line. */
@Composable
internal fun SummaryBlock(s: LeadSummary) {
    if (s.total <= 0 && s.line.isBlank()) return
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        LinearProgressIndicator(progress = { s.percent / 100f }, modifier = Modifier.fillMaxWidth(),
            color = MaterialTheme.colorScheme.accent, trackColor = MaterialTheme.colorScheme.surfaceVariant)
        Text(listOf("${s.percent}%", s.line.ifBlank { null }).filterNotNull().joinToString(" · "),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

/** What happens this minute: running steps and their workers' latest lines. */
@Composable
internal fun NowCard(rows: List<NowRow>, now: String?, onStep: (Int) -> Unit, onWorker: (String) -> Unit) {
    if (rows.isEmpty()) return
    OutisCard(title = "Now") {
        rows.forEach { r ->
            Column(Modifier.fillMaxWidth().clickable { if (r.step != null) onStep(r.step) else r.workers.firstOrNull()?.let { onWorker(it.id) } }
                .padding(vertical = Space.xxs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                Text(BoardText.nowHead(r), style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                r.workers.forEach { w ->
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        StateDot(w.look)
                        Text(BoardText.nowWorker(w, now), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                            maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}

/** Since you last looked: highlighted; Mark seen clears it. */
@Composable
internal fun SinceCard(items: List<SinceItem>, more: Int, newOutputs: Int, onSeen: () -> Unit, onOutputs: () -> Unit,
                       onStep: (Int) -> Unit, onOpenChat: (String) -> Unit) {
    if (items.isEmpty() && newOutputs == 0) return
    OutisCard(title = "Since you last looked", count = items.size, selected = true) {
        items.forEach { i ->
            Text(BoardText.sinceLine(i), Modifier.fillMaxWidth().clickable {
                when { i.step != null -> onStep(i.step); i.sessionId.isNotBlank() -> onOpenChat(i.sessionId) }
            }.padding(vertical = Space.xxs), style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        if (more > 0) Text("and $more more", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
            if (newOutputs > 0) LinkButton("$newOutputs new output${if (newOutputs == 1) "" else "s"}", onClick = onOutputs)
            GhostButton("Mark seen", icon = OutisIcons.Check, small = true, onClick = onSeen)
        }
    }
}

@Composable
internal fun PendingChangeCard(p: PendingChange, busy: Boolean, onAnswer: (Boolean) -> Unit) {
    OutisCard(title = "Plan change waiting · ${p.who}") {
        val rows = p.diff.mapNotNull { BoardText.diffLine(it) }
        if (rows.isEmpty()) Text("The steps change; see its card in the chat.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        rows.forEach { Text(it, style = MaterialTheme.typography.bodySmall) }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Approve", small = true, enabled = !busy, onClick = { onAnswer(true) })
            GhostButton("Reject", small = true, enabled = !busy, onClick = { onAnswer(false) })
        }
    }
}

/** One compact step: number, text, word, mini sub-step bar, worker names with dots, moved time, pointers. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CompactStep(s: LeadStep, no: Int, run: LeadRun?, now: String?, onClick: () -> Unit) {
    Column(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = Space.xxs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("$no. ${s.text}", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f, fill = false))
            Badge(LeadText.word(s.lookKey), tone = LeadText.tone(s.lookKey))
        }
        MiniProgress(s.subDone, s.subTotal)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.Center) {
            s.workers.forEach { w ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    StateDot(w.lookKey)
                    Text(w.name.ifBlank { w.label }, style = MaterialTheme.typography.bodySmall)
                }
            }
            val bits = listOfNotNull(BoardText.subLine(s.subDone, s.subTotal).ifBlank { null },
                BoardText.ago(s.movedAt, now).ifBlank { null }?.let { "moved $it" })
            if (bits.isNotEmpty()) Text(bits.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        BoardText.pointerNames(s, run).takeIf { it.isNotBlank() }?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    }
}

/** Overview steps: open ones listed, done ones folded into "N done". */
@Composable
internal fun CompactSteps(plan: LeadPlan, run: LeadRun?, now: String?, onStep: (Int) -> Unit, links: @Composable () -> Unit) {
    var doneOpen by remember { mutableStateOf(false) }
    val numbered = plan.steps.mapIndexed { i, s -> BoardText.stepNo(s, i) to s }
    val done = numbered.filter { it.second.lookKey == "done" }
    OutisCard {
        links()
        numbered.filter { it.second.lookKey != "done" }.forEach { (n, s) -> CompactStep(s, n, run, now) { onStep(n) } }
        if (done.isNotEmpty()) {
            FoldLine("${done.size} done", doneOpen, { doneOpen = !doneOpen })
            if (doneOpen) done.forEach { (n, s) -> CompactStep(s, n, run, now) { onStep(n) } }
        }
    }
}

/** Filter chips: Hide done, Needs you / stuck, one worker. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun FilterRow(v: LeadView, f: PlanFilter, onChange: (PlanFilter) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Pill("Hide done", selected = f.hideDone, onClick = { onChange(f.copy(hideDone = !f.hideDone)) })
        Pill("Needs you / stuck", selected = f.attention, onClick = { onChange(f.copy(attention = !f.attention)) })
        BoardText.workerChips(v).forEach { (id, name) ->
            Pill(name, selected = f.worker == id, onClick = { onChange(f.copy(worker = if (f.worker == id) null else id)) })
        }
    }
}

/** Board on a phone: one section per column (title + count), cards = steps or Other work. */
@Composable
internal fun BoardList(v: LeadView, f: PlanFilter, onStep: (Int) -> Unit, onWorker: (String) -> Unit) {
    val cols = BoardText.boardCards(v, f)
    if (cols.isEmpty()) { EmptyState("The lead has not proposed a plan yet."); return }
    Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
        cols.forEach { (col, cards) ->
            OutisCard(title = col.title, count = cards.size) {
                if (cards.isEmpty()) Text("Nothing here", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                cards.forEach { c ->
                    val s = c.step
                    val w = c.worker
                    if (s != null) {
                        val n = BoardText.stepNo(s, v.plan?.steps?.indexOf(s) ?: 0)
                        CompactStep(s, n, v.run, v.serverNow) { onStep(n) }
                    } else if (w != null) {
                        Column(Modifier.fillMaxWidth().clickable { onWorker(w.id) }.padding(vertical = Space.xxs)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                StateDot(w.lookKey)
                                Text("Other work · ${w.name.ifBlank { w.label }}", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f, fill = false))
                                Badge(LeadText.word(w.lookKey), tone = LeadText.tone(w.lookKey))
                            }
                            LeadText.workerLine(w, other = true).takeIf { it.isNotBlank() }?.let {
                                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                }
            }
        }
    }
}

/** Outputs of the run, newest first; tap opens a page / document. */
@Composable
internal fun OutputRows(items: List<OutputItem>, now: String?, onOpen: (OutputItem) -> Unit) {
    items.forEach { o ->
        Text(BoardText.outputLine(o, now), Modifier.fillMaxWidth().clickable(enabled = o.href.isNotBlank()) { onOpen(o) }.padding(vertical = Space.xxs),
            style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis,
            color = if (o.href.isNotBlank()) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.muted)
    }
}

@Composable
internal fun OutputsCard(v: LeadView, pid: String, api: BoardApi, onOpen: (OutputItem) -> Unit) {
    val rid = v.run?.id.orEmpty()
    var all by remember(pid, rid) { mutableStateOf<LeadOutputs?>(null) }
    val scope = rememberCoroutineScope()
    val shown = all ?: v.outputs
    OutisCard(title = "Outputs", count = v.outputs.total) {
        if (shown.items.isEmpty()) Text("Nothing produced yet: files, wiki pages and documents the workers write show here.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        OutputRows(shown.items, v.serverNow, onOpen)
        if (all == null && v.outputs.total > v.outputs.items.size) LinkButton("Show more (${v.outputs.total - v.outputs.items.size})", onClick = {
            if (rid.isNotBlank()) scope.launch { all = attempt { api.outputs(pid, rid) }.getOrNull() }
        })
    }
}

/** Step detail (full sheet): done-check, result, each worker's lines / usage / result, Open chat / Steer / Stop,
 *  the step's outputs. */
@Composable
internal fun StepDetailSheet(pid: String, rid: String, step: Int?, worker: String?, api: BoardApi, now: String?, refreshKey: Any?,
                             onClose: () -> Unit, onOpenChat: (String) -> Unit, onOpen: (OutputItem) -> Unit,
                             onChanged: () -> Unit, toast: (String) -> Unit) {
    var d by remember(rid, step, worker) { mutableStateOf<StepDetail?>(null) }
    var error by remember(rid, step, worker) { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    val steer = remember { mutableStateMapOf<String, String>() }
    val scope = rememberCoroutineScope()
    LaunchedEffect(rid, step, worker, reload, refreshKey) {
        try { d = api.detail(pid, rid, step, worker); error = null } catch (e: Exception) { if (d == null) error = e.userText() }
    }
    val head = d?.head
    val title = when {
        head == null -> "Step"
        head.kind == "step" -> "Step ${head.n} · ${LeadText.word(head.look)}"
        else -> "Other work · ${LeadText.word(head.look)}"
    }
    OutisSheet(onDismiss = onClose, title = title, closeButton = true, fullHeight = true) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            if (d == null) { Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted); return@Column }
            val h = d!!.head
            if (h.text.isNotBlank()) Text(h.text, style = MaterialTheme.typography.titleSmall)
            MiniProgress(h.subDone, h.subTotal)
            if (h.check.isNotBlank()) Text("Done-check: ${h.check}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            if (h.result.isNotBlank()) OutisCard(title = "Result") { Text(h.result, style = MaterialTheme.typography.bodySmall) }
            d!!.workers.forEach { w ->
                OutisCard(title = w.name.ifBlank { w.label }) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        StateDot(w.look)
                        Badge(LeadText.word(w.look), tone = LeadText.tone(w.look))
                        Text(listOfNotNull(BoardText.usage(w), BoardText.ago(w.movedAt, now).ifBlank { null }?.let { "moved $it" }).joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                    w.lines.forEach { Text(it, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis) }
                    if (w.result.isNotBlank()) Text(w.result, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    LeadTalkBody(w.talk, waiting = w.status == "blocked" && w.talk.lastOrNull()?.let { it.by != "lead" && it.wait } == true)
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        GhostButton("Open chat", icon = OutisIcons.Chat, small = true, onClick = { onClose(); onOpenChat(w.sessionId) })
                        if (w.canStop) GhostButton("Stop", icon = OutisIcons.Stop, small = true, onClick = {
                            scope.launch {
                                try { api.stopWorker(pid, rid, w.id); toast("${w.label} stopped"); reload++; onChanged() } catch (e: Exception) { toast(e.userText()) }
                            }
                        })
                    }
                    if (w.canSteer) {
                        OutisTextField(steer[w.id].orEmpty(), { steer[w.id] = it }, Modifier.fillMaxWidth(), placeholder = "Steer this worker…", singleLine = false, minLines = 2)
                        GhostButton("Send", icon = OutisIcons.Send, small = true, enabled = !steer[w.id].isNullOrBlank(), onClick = {
                            val text = steer[w.id].orEmpty().trim()
                            scope.launch {
                                try { api.steerWorker(pid, rid, w.id, text); steer.remove(w.id); toast("Sent to ${w.name.ifBlank { w.label }}"); reload++ } catch (e: Exception) { toast(e.userText()) }
                            }
                        })
                    }
                }
            }
            OutisCard(title = "Outputs", count = d!!.outputs.total) {
                if (d!!.outputs.items.isEmpty()) Text("Nothing produced yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                OutputRows(d!!.outputs.items, now, onOpen)
            }
        }
    }
}
