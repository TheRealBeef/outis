package dev.outis.app.feature.chat.cards

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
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
import androidx.compose.ui.platform.LocalUriHandler
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import dev.outis.app.feature.chat.render.LocalChatEnv
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/**
 * Wiki runs (`/api/automations/notebook-runs`, static/js/sandbox/notebookJobs.js) and Tidy / Organise runs
 * (`/api/automations/housekeeping-runs`, static/js/data/housekeepingRuns.js) started from a chat, shown under it.
 */
class RunsApi(private val api: OutisApi) {
    private fun p(s: String) = s.encodeURLPathPart()

    /** `GET /api/automations/notebook-runs?session_id=&limit=10` → `{runs}` (src/automations/routes/automations.py). */
    suspend fun notebookRuns(sid: String): List<JsonObject> =
        api.get("/api/automations/notebook-runs", mapOf("session_id" to sid, "limit" to 10)).jsonOrEmpty().a("runs").mapNotNull { it.obj() }

    /** `GET /api/automations/housekeeping-runs?session_id=&limit=10` → `{runs}`. */
    suspend fun housekeepingRuns(sid: String): List<JsonObject> =
        api.get("/api/automations/housekeeping-runs", mapOf("session_id" to sid, "limit" to 10)).jsonOrEmpty().a("runs").mapNotNull { it.obj() }

    suspend fun notebookUndo(id: String): JsonObject? = api.postJson("/api/automations/notebook-runs/${p(id)}/undo").jsonOrEmpty().o("run")
    suspend fun notebookDismiss(id: String) { api.postJson("/api/automations/notebook-runs/${p(id)}/dismiss") }
    suspend fun housekeepingUndo(id: String): JsonObject? = api.postJson("/api/automations/housekeeping-runs/${p(id)}/undo").jsonOrEmpty().o("run")
    suspend fun housekeepingUndoStep(id: String, step: Int): JsonObject? = api.postJson("/api/automations/housekeeping-runs/${p(id)}/undo/$step").jsonOrEmpty().o("run")
    suspend fun housekeepingUndoOp(id: String, n: Int): JsonObject? = api.postJson("/api/automations/housekeeping-runs/${p(id)}/undo-op/$n").jsonOrEmpty().o("run")
    suspend fun housekeepingDismiss(id: String) { api.postJson("/api/automations/housekeeping-runs/${p(id)}/dismiss") }

    /** `POST /api/automations/{automation_id}/stop` (the run's automation). */
    suspend fun stopAutomation(automationId: String) { api.postJson("/api/automations/${p(automationId)}/stop") }
}

object RunWords {
    val ACTIVE = setOf("queued", "running")
    private val nbStatus = mapOf(
        "queued" to "queued", "running" to "running", "success" to "done", "skipped" to "nothing to do", "error" to "failed",
        "aborted" to "stopped", "partial" to "partly done", "needs_approval" to "waiting",
    )
    private val nbKind = mapOf("file" to "Filing into the wiki", "email" to "Filing an email", "research" to "Adding to the wiki", "structure" to "Changing the wiki structure")
    val CHANGE = mapOf("created" to "new", "updated" to "updated", "moved" to "moved", "removed" to "removed")

    fun status(run: JsonObject, undone: Boolean): String = if (undone) "undone" else nbStatus[run.s("status")] ?: run.s("status").orEmpty()

    /** sandbox/notebookJobs.js `_title`. */
    fun notebookTitle(run: JsonObject): String {
        val d = run.o("details")
        val base = nbKind[run.s("kind")] ?: run.s("automation_name") ?: "Wiki run"
        return when (run.s("kind")) {
            "file" -> d.a("chats").mapNotNull { it.obj().s("name") }.joinToString(", ") { "\"$it\"" }.takeIf { it.isNotEmpty() }?.let { "$base: $it" } ?: base
            "email" -> d.o("email").s("subject")?.let { "$base: \"$it\"" } ?: base
            "research" -> d.o("research").s("title")?.let { "$base: \"$it\"" } ?: base
            "structure" -> base
            else -> "$base " + (d.s("folder")?.let { "$it/" } ?: "the whole wiki")
        }
    }

    /** data/housekeepingRuns.js `_progressText`. */
    fun progress(run: JsonObject): String {
        val p = run.o("record").o("progress")
        val bits = listOfNotNull(
            p.i("round")?.let { r -> "Round $r" + (p.i("rounds")?.let { " of $it" } ?: "") + (p.s("step")?.let { ": $it" } ?: "") },
            run.s("result"),
        )
        return bits.joinToString(" · ").ifEmpty { if (run.s("status") == "queued") "Waiting to start…" else "Starting…" }
    }

    fun undoneNote(u: JsonObject, word: String = "change"): String =
        "Undone: ${u.i("undone") ?: 0} $word${if ((u.i("undone") ?: 0) == 1) "" else "s"} put back" +
            ((u.i("conflicts") ?: 0).takeIf { it > 0 }?.let { "; $it changed again since and left as they are." } ?: ".")
}

private val RunIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Library
private val TidyIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Sparkles

/** One run card: a notebook run (`_hk` absent) or a housekeeping run (`_hk: true`). */
@Composable
fun RunCard(run: JsonObject, onChanged: (JsonObject?) -> Unit, onOpenAutomation: (String?) -> Unit) {
    if (run.b("_hk")) HousekeepingRunCard(run, onChanged, onOpenAutomation) else NotebookRunCard(run, onChanged, onOpenAutomation)
}

@Composable
private fun RunMuted(t: String) = Text(t, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)

/** sandbox/notebookJobs.js:192 `_render`: steps, report (pages changed), Stop / Undo this run / Dismiss / Automation. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun NotebookRunCard(run: JsonObject, onChanged: (JsonObject?) -> Unit, onOpenAutomation: (String?) -> Unit) {
    val env = LocalChatEnv.current
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current
    var error by remember(run.s("id")) { mutableStateOf<String?>(null) }
    var confirmUndo by remember { mutableStateOf(false) }
    val d = run.o("details")
    val active = run.s("status") in RunWords.ACTIVE
    val undone = d.o("undo") != null
    fun act(block: suspend RunsApi.() -> Unit) {
        val api = env.api ?: return
        scope.runAction({ error = it }) { RunsApi(api).block() }
    }
    OutisCard(title = RunWords.notebookTitle(run), icon = RunIcon, headerAction = { Badge(RunWords.status(run, undone), tone = if (active) BadgeTone.Accent else BadgeTone.Neutral) }) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            d.s("focus")?.let { RunMuted("Focus: $it") }
            val steps = d.a("steps").mapNotNull { it.obj().s("text") }
            var allSteps by remember { mutableStateOf(false) }
            val shown = if (allSteps) steps else steps.takeLast(if (active) 6 else 3)
            shown.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
            if (steps.size > shown.size || allSteps && steps.size > 3) LinkButton(if (allSteps) "Fewer steps" else "All ${steps.size} steps", onClick = { allSteps = !allSteps })
            if (!active) {
                val pages = d.o("report").a("pages").mapNotNull { it.obj() }
                if (pages.isNotEmpty()) {
                    Text("${pages.size} page${if (pages.size == 1) "" else "s"} changed", style = MaterialTheme.typography.labelMedium)
                    pages.forEach { p ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Badge(RunWords.CHANGE[p.s("change")] ?: p.s("change").orEmpty(), tone = BadgeTone.Neutral)
                            val title = p.s("title") ?: p.s("path").orEmpty()
                            if (p.s("change") != "removed" && p.s("path") != null) LinkButton(title, onClick = { attempt { uri.openUri(p.s("path")!!) } })
                            else Text(" $title", style = MaterialTheme.typography.bodySmall)
                        }
                        p.s("reason")?.let { RunMuted(it) }
                    }
                }
                d.o("structure")?.let { st ->
                    st.a("made").mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.takeIf { it.isNotEmpty() }?.let { RunMuted("New folders: " + it.joinToString(", ") { f -> "$f/" }) }
                    st.a("moved").mapNotNull { it.obj() }.forEach { m -> RunMuted("${m.s("from")}/ to ${m.s("to")}/ (${m.i("pages") ?: 0} page${if (m.i("pages") == 1) "" else "s"})") }
                }
                d.o("report").s("notes")?.let { RunMuted(it) }
                d.o("undo")?.let { RunMuted(RunWords.undoneNote(it, "page")) }
            }
            if (run.s("status") in setOf("error", "aborted", "partial")) (d.s("error") ?: run.s("error"))?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (active) {
                    run.s("automation_id")?.let { tid -> GhostButton("Stop", small = true, icon = OutisIcons.Stop, onClick = { act { stopAutomation(tid); onChanged(null) } }) }
                } else {
                    val touched = d.o("report").a("pages").isNotEmpty() || d.o("structure").a("made").isNotEmpty()
                    if (!undone && touched) GhostButton("Undo this run", small = true, onClick = { confirmUndo = true })
                    GhostButton("Dismiss", small = true, onClick = { act { notebookDismiss(run.s("id")!!); onChanged(JsonObject(run + ("_dismissed" to JsonPrimitive(true)))) } })
                }
                GhostButton("Automation", small = true, onClick = { onOpenAutomation(run.s("automation_id")) })
            }
        }
    }
    if (confirmUndo) {
        OutisDialog(
            onDismiss = { confirmUndo = false },
            title = "Put every page this run changed back the way it was?",
            confirmButton = { DangerButton("Undo run", small = true, onClick = { confirmUndo = false; act { onChanged(notebookUndo(run.s("id")!!)) } }) },
            dismissButton = { GhostButton("Cancel", small = true, onClick = { confirmUndo = false }) },
        )
    }
}

/** data/housekeepingRuns.js:313 `_fillCard` (chat form): progress + Stop while it runs; changes with their own Undo, Undo this run, Dismiss. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun HousekeepingRunCard(run: JsonObject, onChanged: (JsonObject?) -> Unit, onOpenAutomation: (String?) -> Unit) {
    val env = LocalChatEnv.current
    val scope = rememberCoroutineScope()
    var note by remember(run.s("id"), run.s("status")) { mutableStateOf<String?>(null) }
    val rec = run.o("record")
    val active = run.s("status") in RunWords.ACTIVE
    val undone = rec.o("undone")
    val canUndo = rec.a("undo").isNotEmpty() && undone == null && !active
    var details by remember(run.s("id")) { mutableStateOf(false) }
    fun act(working: String?, block: suspend RunsApi.() -> Unit) {
        val api = env.api ?: return
        working?.let { note = it }
        scope.runAction({ note = it }, failPrefix = "Undo failed") { RunsApi(api).block() }
    }
    OutisCard(title = run.s("automation_name") ?: "Organise", icon = TidyIcon, headerAction = { Badge(RunWords.status(run, undone != null), tone = if (active) BadgeTone.Accent else BadgeTone.Neutral) }) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            if (active) {
                RunMuted(RunWords.progress(run))
            } else {
                val sameAsError = run.s("status") == "error" && run.s("error")?.trim() == run.s("result")?.trim()
                run.s("result")?.takeIf { !sameAsError }?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                val ops = rec.a("ops").mapNotNull { it.obj() }
                val undoSteps = rec.a("undo").mapNotNull { it.obj() }
                if (ops.isNotEmpty()) {
                    Text("${ops.size} change${if (ops.size == 1) "" else "s"}", style = MaterialTheme.typography.labelMedium)
                    ops.forEach { op ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Badge(op.s("op").orEmpty(), tone = BadgeTone.Neutral)
                            Text(" " + op.s("titles").orEmpty(), style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                            if (op.b("undone")) RunMuted("(undone)")
                            else if (canUndo) op.i("n")?.let { n -> OutisIconButton(OutisIcons.Refresh, "Undo: ${op.s("op")} ${op.s("titles").orEmpty()}", onClick = { act("Undoing…") { onChanged(housekeepingUndoOp(run.s("id")!!, n)) } }) }
                        }
                        op.s("reason")?.let { RunMuted(it) }
                    }
                }
                val loose = rec.a("items").mapNotNull { it.obj() }.filter { ops.isEmpty() || it.i("op") == null }
                if (loose.isNotEmpty()) {
                    val more = if (ops.isEmpty()) rec.i("more") ?: 0 else 0
                    Text(if (ops.isNotEmpty()) "Other changes (${loose.size})" else "${loose.size + more} change${if (loose.size + more == 1) "" else "s"}", style = MaterialTheme.typography.labelMedium)
                    loose.forEach { it2 ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Badge(it2.s("change").orEmpty(), tone = BadgeTone.Neutral)
                            Column(Modifier.weight(1f).padding(start = Space.xs)) {
                                Text(it2.s("label").orEmpty(), style = MaterialTheme.typography.bodySmall)
                                val before = it2.s("before")
                                val after = it2.s("after")
                                val was = when {
                                    (it2.s("change") == "updated" || it2.s("change") == "retitled") && before != null -> "was: $before"
                                    before != null && after != null -> "$before → $after"
                                    else -> before ?: after
                                }
                                was?.let { RunMuted(it) }
                            }
                            val step = it2.i("step")?.let { undoSteps.getOrNull(it) }
                            if (step != null) {
                                if (step.b("undone")) RunMuted("(undone)")
                                else if (canUndo) OutisIconButton(OutisIcons.Refresh, "Undo: ${it2.s("label").orEmpty()}", onClick = { act("Undoing…") { onChanged(housekeepingUndoStep(run.s("id")!!, it2.i("step")!!)) } })
                            }
                        }
                    }
                    if (more > 0) RunMuted("… and $more more (see Automations > Activity)")
                }
                rec.a("skipped").takeIf { it.isNotEmpty() }?.let { sk ->
                    RunMuted("Skipped: " + sk.take(5).joinToString("; ") { e -> (e as? JsonPrimitive)?.contentOrNull ?: e.obj().s("item") ?: e.obj().s("label") ?: "" })
                }
                if (run.s("status") == "error") run.s("error")?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            }
            (undone?.let { RunWords.undoneNote(it) } ?: note)?.let { Text(it, style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (active) run.s("automation_id")?.let { tid ->
                    GhostButton("Stop", small = true, icon = OutisIcons.Stop, onClick = { act(null) { stopAutomation(tid); note = "Stopping… what it applied keeps its Undo." } })
                }
                if (canUndo) GhostButton("Undo this run", small = true, onClick = { act("Undoing…") { onChanged(housekeepingUndo(run.s("id")!!)) } })
                if (!active) GhostButton("Dismiss", small = true, onClick = { act(null) { housekeepingDismiss(run.s("id")!!); onChanged(JsonObject(run + ("_dismissed" to JsonPrimitive(true)))) } })
                if (!active) GhostButton("Details", small = true, onClick = { details = true })
                GhostButton("Automation", small = true, onClick = { onOpenAutomation(run.s("automation_id")) })
            }
        }
    }
    if (details) {
        val api = env.api
        val hk = dev.outis.app.feature.trash.HkParse.run(run)
        if (api != null && hk != null) dev.outis.app.feature.trash.HousekeepingRunSheet(
            api, hk, onClose = { details = false },
            onOpenAutomations = { tid -> details = false; onOpenAutomation(tid) },
            onUndone = { onChanged(null) },
        ) else details = false
    }
}
