package dev.outis.app.feature.skills

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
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
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull

object AuditText {
    val ACTIVE = setOf("queued", "running")
    private val STATUS = mapOf(
        "queued" to "queued", "running" to "running", "success" to "done", "skipped" to "nothing to do",
        "error" to "failed", "aborted" to "stopped", "partial" to "partly done",
    )

    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.intOrNull ?: 0

    fun status(run: JsonObject): String = run.s("status").orEmpty().let { STATUS[it] ?: it }
    fun active(run: JsonObject): Boolean = run.s("status") in ACTIVE

    /** `_auditRunTitle`. */
    fun title(run: JsonObject): String {
        val total = run.i("total"); val done = run.i("done")
        if (active(run)) {
            if (total == 0) return "Skills audit: starting"
            return "Skills audit: $done/$total" + (run.s("current")?.takeIf { it.isNotBlank() }?.let { " ($it)" } ?: "")
        }
        return if (total > 0) "Skills audit: $done/$total audited" else "Skills audit"
    }

    /** The summary line: counts per result while running, the run's result after (`_renderAuditRunCard`). */
    fun summary(run: JsonObject): String? {
        val counts = linkedMapOf<String, Int>()
        (run["results"] as? JsonArray)?.forEach { r -> (r as? JsonObject)?.s("result")?.let { counts[it] = (counts[it] ?: 0) + 1 } }
        val sum = counts.entries.joinToString(" · ") { (k, v) -> "$v ${k.replace('_', ' ')}" }
        var line = if (active(run)) sum else (run.s("result")?.takeIf { it.isNotBlank() } ?: sum)
        if (line == run.s("error")) line = ""
        if (line.isBlank()) return null
        return line + (run.s("teacher")?.takeIf { it.isNotBlank() }?.let { " · teacher: $it" } ?: "")
    }

    data class Rewrite(val name: String, val label: String, val undoable: Boolean)

    fun rewrites(run: JsonObject): List<Rewrite> = (run["rewrites"] as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }.map { rw ->
        val name = rw.s("name").orEmpty()
        val teacher = (rw["authors"] as? JsonArray)?.any { (it as? JsonPrimitive)?.contentOrNull == "teacher" } == true
        val changed = (rw["changed"] as? JsonPrimitive)?.booleanOrNull == true
        Rewrite(name, "Rewritten: $name" + (if (teacher) " (teacher)" else "") + (if (changed) " (changed since; see its History)" else ""),
            (rw["undoable"] as? JsonPrimitive)?.booleanOrNull == true)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AuditRunCard(model: SkillsModel) {
    val run = model.auditRun ?: return
    val runId = model.auditRunId
    val scope = rememberCoroutineScope()
    val active = AuditText.active(run)
    var undone by remember(runId) { mutableStateOf(setOf<String>()) }
    val pollLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(runId, active) {
        if (runId == null || !active) return@LaunchedEffect
        var misses = 0
        val poll = dev.outis.app.core.platform.events.JobPoll(1500)
        delay(600)
        while (true) {
            dev.outis.app.core.ui.awaitResumed(pollLifecycle)
            val next = try { model.api.auditRun(runId) } catch (e: Exception) { null }
            if (next == null) {
                if (++misses > 15) {
                    model.auditRun = kotlinx.serialization.json.buildJsonObject {
                        put("id", JsonPrimitive(runId)); put("status", JsonPrimitive("skipped")); put("result", JsonPrimitive("Nothing to audit."))
                    }
                    break
                }
            } else {
                misses = 0
                model.auditRun = next
                if (!AuditText.active(next)) { model.refresh(); break }
            }
            poll.pause()
        }
    }
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(AuditText.title(run), style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
            Badge(AuditText.status(run), tone = when (run["status"]?.let { (it as? JsonPrimitive)?.contentOrNull }) {
                "success", "skipped" -> BadgeTone.Success
                "error", "aborted", "partial" -> BadgeTone.Error
                else -> BadgeTone.Neutral
            })
        }
        AuditText.summary(run)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        val err = (run["error"] as? JsonPrimitive)?.contentOrNull
        if (!err.isNullOrBlank() && !active) Text(err, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        if (!active) AuditText.rewrites(run).forEach { rw ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = Space.xs)) {
                Text(rw.label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                if (rw.undoable && runId != null) GhostButton(if (rw.name in undone) "Undone" else "Undo", {
                    scope.launch {
                        try {
                            model.api.undoAuditRewrite(rw.name, runId)
                            undone = undone + rw.name
                            model.toast("${rw.name}: back to its text before this audit")
                            model.refresh()
                        } catch (e: Exception) { model.toast("Could not undo: ${e.userText()}") }
                    }
                }, enabled = rw.name !in undone, small = true)
            }
        }
        FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            val automationId = (run["automation_id"] as? JsonPrimitive)?.contentOrNull
            if (active) GhostButton("Stop", {
                scope.launch {
                    try { automationId?.let { model.api.stopAutomation(it) } } catch (e: Exception) { model.toast("Could not stop the audit: ${e.userText()}") }
                }
            }, small = true)
            else GhostButton("Dismiss", { model.dismissAudit() }, small = true)
            if (automationId != null) GhostButton("Automation", { model.openFeature("automations", automationId) }, small = true)
        }
    }
    if (!active && runId != null) MergeSuggestions(model, runId)
}

/** "These skills look alike" merge cards (static/js/skills/actions.js:178-291). */
@Composable
internal fun MergeSuggestions(model: SkillsModel, reloadKey: Any?) {
    val scope = rememberCoroutineScope()
    var list by remember(reloadKey) { mutableStateOf<List<JsonObject>>(emptyList()) }
    var note by remember(reloadKey) { mutableStateOf("") }
    var merged by remember(reloadKey) { mutableStateOf(mapOf<String, String>()) }
    var skipped by remember(reloadKey) { mutableStateOf(setOf<String>()) }
    var tick by remember { mutableIntStateOf(0) }
    LaunchedEffect(reloadKey, tick) {
        attempt { model.api.mergeSuggestions() }.onSuccess { (l, n) -> list = l; note = n }
    }
    val shown = list.filter { (it["key"] as? JsonPrimitive)?.contentOrNull !in skipped }
    if (shown.isEmpty()) return
    Text((if (shown.size == 1) "These skills look alike" else "${shown.size} groups of skills look alike") + (if (note.isNotBlank()) " ($note):" else ":"),
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
    shown.forEach { s ->
        val key = (s["key"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val keeper = (s["keeper"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val skills = (s["skills"] as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }
        val others = (s["others"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val job = merged[key]
        OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(if (job != null) "Merged into $keeper: ${others.joinToString(", ")}"
                    else "Merge ${skills.joinToString(", ") { (it["name"] as? JsonPrimitive)?.contentOrNull.orEmpty() }} into $keeper",
                    style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                Badge(if (job != null) "Merged" else "Suggestion", tone = if (job != null) BadgeTone.Success else BadgeTone.Neutral)
            }
            if (job == null) {
                Column(verticalArrangement = Arrangement.spacedBy(Space.xxs), modifier = Modifier.padding(top = Space.xs)) {
                    skills.forEach { k ->
                        fun ks(f: String) = (k[f] as? JsonPrimitive)?.contentOrNull.orEmpty()
                        val uses = (k["uses"] as? JsonPrimitive)?.intOrNull ?: 0
                        val outside = (k["from_outside"] as? JsonPrimitive)?.booleanOrNull == true
                        Text("${ks("name")} (${ks("status")}${if (uses > 0) ", used ${uses}x" else ""}${if (outside) ", from outside" else ""}): ${ks("description")}",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                    (s["reason"] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() }?.let {
                        Text("Why: $it", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    }
                    Text("Keeps $keeper's text, adds the others' steps and checks, moves them to the bin.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
            }
            Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (job == null) {
                    PrimaryButton("Merge", {
                        scope.launch {
                            try {
                                val out = model.api.mergeSuggestion("apply", key = key)
                                val j = (out["job"] as? JsonPrimitive)?.contentOrNull.orEmpty()
                                merged = merged + (key to j)
                                model.refresh()
                                model.toast("Merged into ${(out["keeper"] as? JsonPrimitive)?.contentOrNull ?: keeper}")
                            } catch (e: Exception) { model.toast(e.userText()) }
                        }
                    }, small = true)
                    GhostButton("Skip", {
                        scope.launch {
                            try { model.api.mergeSuggestion("skip", key = key); skipped = skipped + key } catch (e: Exception) { model.toast(e.userText()) }
                        }
                    }, small = true)
                } else if (job.isNotBlank()) {
                    GhostButton("Undo", {
                        scope.launch {
                            try { model.api.mergeSuggestion("undo", job = job); merged = merged - key; model.refresh(); model.toast("Merge undone"); tick++ }
                            catch (e: Exception) { model.toast("Undo failed: ${e.userText()}") }
                        }
                    }, small = true)
                }
            }
        }
    }
}
