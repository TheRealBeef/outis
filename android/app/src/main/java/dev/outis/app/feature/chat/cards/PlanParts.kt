package dev.outis.app.feature.chat.cards

import dev.outis.app.core.ui.DateText
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextDecoration
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** Plan item calls shared by the plan card and the Plan tab (src/plans/routes.py). */
object PlanCalls {
    /**
     * `POST /api/plans/{id}/notes/{note_id}` `{action: resolve|reopen|remove|restore}` → `{plan}` (src/plans/routes.py:171-191);
     * Remove is soft, Undo is `restore` (static/js/plans/notes.js:62-91).
     */
    suspend fun noteAction(api: OutisApi, planId: String, noteId: String, action: String): JsonObject =
        api.postJson("/api/plans/$planId/notes/$noteId", buildJsonObject { put("action", action) }).jsonOrEmpty()

    /** `POST /api/plans/{id}/seen {}` → `{plan}`: clears `unseen` (src/plans/routes.py:149-156, plans/rail.js:149-160). */
    suspend fun seen(api: OutisApi, planId: String): JsonObject = api.postJson("/api/plans/$planId/seen", buildJsonObject { }).jsonOrEmpty()

    /** `POST /api/plans/watch {session_id}`: the 30 s heartbeat while the plan is on screen (src/plans/routes.py:35-44, plans/rail.js:54/162). */
    suspend fun watch(api: OutisApi, sid: String) { api.postJson("/api/plans/watch", buildJsonObject { put("session_id", sid) }) }

    /** `POST /api/plans/{id}/change/undo {}` → `{plan}`; 409/400 carry `detail` (src/plans/store.py:1171-1193). */
    suspend fun changeUndo(api: OutisApi, planId: String): JsonObject = api.postJson("/api/plans/$planId/change/undo", buildJsonObject { }).jsonOrEmpty()

    fun errorText(e: Throwable): String = e.userText()

    /** plans/notes.js:17-18. */
    fun kindLabel(k: String?) = when (k) {
        "issue" -> "Issue"
        "workaround" -> "Workaround"
        "todo" -> "To do"
        "note" -> "Note"
        else -> k ?: "Note"
    }

    /** plans/notes.js:116 CHANGE_LABEL. */
    val CHANGE_OPS = setOf("new", "changed", "moved", "done", "reopened", "resolved")
}

/**
 * The steps of a plan card (plans/card.js:107-161): a tick box per step, the current step accented while
 * approved, tool chips, helper badge, "after outside content", open-item markers per step.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PlanSteps(plan: JsonObject, changes: JsonObject? = null) {
    val steps = plan.a("steps").mapNotNull { it.obj() ?: (it as? JsonPrimitive)?.contentOrNull?.let { t -> JsonObject(mapOf("text" to JsonPrimitive(t))) } }
    val current = plan.i("current")
    val approved = plan.s("status") == "approved"
    val openByStep = plan.a("notes").mapNotNull { it.obj() }.filter { !it.b("done") && it.s("kind") != "note" }.groupBy { it.i("step") }
    val stepOps = changes.o("steps")
    val helpers = dev.outis.app.feature.chat.LocalChatWork.current.helpers
    val c = MaterialTheme.colorScheme
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        steps.forEachIndexed { idx, st ->
            val done = st.b("done")
            val cur = approved && current == idx
            Row(verticalAlignment = Alignment.Top) {
                Icon(
                    if (done) OutisIcons.Check else if (cur) OutisIcons.ChevronRight else StepBox,
                    contentDescription = if (done) "Done" else "Not done",
                    tint = if (done) c.success else if (cur) c.primary else c.muted,
                    modifier = Modifier.padding(top = Space.xxs).size(Dimens.iconSmall),
                )
                Spacer(Modifier.width(Space.sm))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                    Text(
                        "${idx + 1}. ${st.s("text").orEmpty()}",
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (cur) c.primary else if (done) c.muted else c.onSurface,
                        textDecoration = if (done) TextDecoration.LineThrough else null,
                    )
                    val chips = buildList {
                        stepOps.s(idx.toString())?.let { add(it to BadgeTone.Accent) }
                        st.s("turn_op")?.let { add((if (it == "added") "added" else "changed") to BadgeTone.Warn) }
                        st.a("tools").mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.forEach { add(it to BadgeTone.Neutral) }
                        if (st.b("delegate") || st.o("helper") != null) add(((helpers[st.o("helper").s("id")] ?: st.o("helper").s("state"))?.let { "helper · ${stepHelperWord(it)}" } ?: "helper") to BadgeTone.Neutral)
                        if (st.b("outside")) add("after outside content" to BadgeTone.Warn)
                        openByStep[idx + 1]?.forEach { n -> add(PlanCalls.kindLabel(n.s("kind")) to BadgeTone.Warn) }
                    }
                    if (chips.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                        chips.forEach { (t, tone) -> Badge(t, tone = tone) }
                    }
                }
            }
        }
    }
}

/** "Risks" bullets (plans/card.js:375). */
@Composable
fun PlanRisks(plan: JsonObject) {
    val risks = plan.a("risks").mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
    if (risks.isEmpty()) return
    Text("RISKS", style = OutisText.section, color = MaterialTheme.colorScheme.muted)
    risks.forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
}

/** Plan notes on the whole plan (`kind:"note"`, no step): records, no buttons (plans/notes.js:216-238). */
@Composable
fun PlanNotesList(plan: JsonObject) {
    val notes = plan.a("notes").mapNotNull { it.obj() }.filter { it.s("kind") == "note" && it.i("step") == null }
    if (notes.isEmpty()) return
    Text("NOTES", style = OutisText.section, color = MaterialTheme.colorScheme.muted)
    notes.forEach {
        Text(it.s("text").orEmpty(), style = MaterialTheme.typography.bodySmall)
        if (it.b("outside")) Text("after outside content", style = OutisText.meta, color = MaterialTheme.colorScheme.warn)
    }
}

/** History labels (plans/notes.js:25 HISTORY_LABEL). */
private val HISTORY_LABEL = mapOf(
    "append" to "added", "result" to "recorded a step result", "resolve" to "resolved", "reopen" to "reopened", "remove" to "removed", "restore" to "restored",
    "tick" to "ticked steps", "add" to "added steps", "change" to "changed steps", "edit" to "edited",
    "propose" to "proposed a step change", "change_approved" to "change approved", "change_rejected" to "change rejected",
    "change_stale" to "change out of date", "change_undone" to "change undone",
    "approved" to "approved", "done" to "done", "goal_met" to "done: the goal is met", "dropped" to "dropped", "proposed" to "proposed",
)

fun planHistoryLine(r: JsonObject): Pair<String, String?> {
    val who = when (r.s("by")) { "user" -> "You"; "agent" -> "Agent"; else -> r.s("by").orEmpty() }
    val text = "$who ${HISTORY_LABEL[r.s("op")] ?: r.s("op").orEmpty()}" + (r.s("text")?.let { ": $it" } ?: "")
    val whenText = r.s("at")?.let { at ->
        dev.outis.app.core.ui.RelTime.parse(at)?.atZone(java.time.ZoneId.systemDefault())?.let { DateText.monthDayTime(it) }
    }
    return text to whenText?.let { "v${r.s("v").orEmpty()} \u00b7 $it" }
}

/** The plan's History, newest first, folded (plans/notes.js:293). */
@Composable
fun PlanHistory(plan: JsonObject) {
    val rows = plan.a("history").mapNotNull { it.obj() }.asReversed()
    if (rows.isEmpty()) return
    var open by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    dev.outis.app.core.ui.components.LinkButton("History (${rows.size})", onClick = { open = !open })
    if (open) rows.forEach { r ->
        val (t, meta) = planHistoryLine(r)
        Column {
            Text((r.s("kind")?.let { k -> PlanCalls.kindLabel(k) + " \u00b7 " } ?: "") + t, style = MaterialTheme.typography.bodySmall)
            meta?.let { Text(it, style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
        }
    }
}

/** plans/view.js:55 spanText. */
fun planSpan(ms: Long): String {
    if (ms < 0) return ""
    val s = kotlin.math.round(ms / 1000.0).toLong()
    if (s < 60) return "$s s"
    val m = kotlin.math.round(s / 60.0).toLong()
    if (m < 60) return "$m min"
    val h = m / 60
    return if (m % 60 != 0L) "$h h ${m % 60} min" else "$h h"
}

/**
 * "Added along the way" (plans/notes.js:244-290): issue / workaround / to-do items, resolved ones too, with
 * Resolve / Reopen / Remove when [editable]. [onAction] (note id, action) calls [PlanCalls.noteAction].
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PlanAddedItems(plan: JsonObject, editable: Boolean, changes: JsonObject? = null, onAction: (JsonObject, String) -> Unit) {
    val items = plan.a("notes").mapNotNull { it.obj() }.filter { it.s("kind") != "note" }
    if (items.isEmpty()) return
    val ops = changes.o("notes")
    val c = MaterialTheme.colorScheme
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text("ADDED ALONG THE WAY", style = OutisText.section, color = c.muted)
        val counts = plan.o("note_counts")
        listOf("issue", "workaround", "todo").forEach { k ->
            val n = counts.i(k) ?: items.count { it.s("kind") == k }
            if (n > 0) Badge("${PlanCalls.kindLabel(k)} $n", tone = BadgeTone.Neutral)
        }
    }
    items.forEachIndexed { idx, n ->
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                FlowRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                    Badge(PlanCalls.kindLabel(n.s("kind")), tone = if (n.s("kind") == "issue") BadgeTone.Error else BadgeTone.Accent)
                    ops.s(n.s("id").orEmpty())?.let { Badge(it, tone = BadgeTone.Accent) }
                    n.i("step")?.let { Text("step $it", style = OutisText.meta, color = c.muted) }
                    if (n.b("done")) Text("resolved", style = OutisText.meta, color = c.success)
                }
                if (editable) {
                    OutisIconButton(
                        if (n.b("done")) OutisIcons.Refresh else OutisIcons.Check,
                        contentDescription = if (n.b("done")) "Reopen" else "Resolve",
                        size = Dimens.controlSmall,
                        onClick = { onAction(n, if (n.b("done")) "reopen" else "resolve") },
                    )
                    OutisIconButton(OutisIcons.Cross, contentDescription = "Remove", size = Dimens.controlSmall, onClick = { onAction(n, "remove") })
                }
            }
            Text(
                n.s("text").orEmpty(), style = MaterialTheme.typography.bodySmall,
                color = if (n.b("done")) c.muted else c.onSurface,
                textDecoration = if (n.b("done")) TextDecoration.LineThrough else null,
            )
            if (n.b("outside")) Text("after outside content", style = OutisText.meta, color = c.warn)
        }
        if (idx < items.lastIndex) OutisDivider()
    }
}

private val StepBox: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Circle

private fun stepHelperWord(state: String) = when (state) { "interrupted" -> "paused"; "waiting" -> "waiting for you"; else -> state }
