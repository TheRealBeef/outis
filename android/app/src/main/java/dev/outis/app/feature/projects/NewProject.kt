package dev.outis.app.feature.projects

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** Under the Limits fields (web lead.js). */
internal const val LIMITS_NOTE = "Chats running at once follow your model host's slots automatically; Max chats is the total the run may start."

/** Hours / turns / max chats as typed; blank or 0 = server default, else clamped to [caps]. */
data class LimitsInput(val hours: String = "", val turns: String = "", val chats: String = "") {
    constructor(l: LeadLimits) : this(l.hours.toString(), l.turns.toString(), l.chats.toString())

    private fun num(s: String, cap: Int): Int? = s.trim().toIntOrNull()?.takeIf { it > 0 }?.coerceAtMost(cap)
    fun hours(caps: LeadLimits = LeadLimits.CAPS) = num(hours, caps.hours)
    fun turns(caps: LeadLimits = LeadLimits.CAPS) = num(turns, caps.turns)
    fun chats(caps: LeadLimits = LeadLimits.CAPS) = num(chats, caps.chats)

    /** `{hours?, turns?, chats?}`. */
    fun json(caps: LeadLimits = LeadLimits.CAPS): JsonObject = buildJsonObject {
        hours(caps)?.let { put("hours", it) }; turns(caps)?.let { put("turns", it) }; chats(caps)?.let { put("chats", it) }
    }
}

/** New project dialog -> `POST /api/projects` body (src/projects/routes.py `create_project`). Pure, JVM-tested. */
data class NewProjectForm(
    val goal: String = "",
    val doneWhen: String = "",
    val name: String = "",
    val handOff: Boolean = true,
    val limits: LimitsInput = LimitsInput(),
    val sessionId: String? = null,
    val template: String = "",
    val category: String = "",
    val from: JsonObject? = null,
) {
    val ready: Boolean get() = goal.isNotBlank()

    fun body(caps: LeadLimits = LeadLimits.CAPS): JsonObject = buildJsonObject {
        val g = goal.trim()
        val d = doneWhen.trim()
        name.trim().takeIf { it.isNotEmpty() }?.let { put("name", it) }
        sessionId?.takeIf { it.isNotBlank() }?.let { put("session_id", it) }
        template.takeIf { it.isNotBlank() }?.let { put("template", it) }
        category.trim().takeIf { it.isNotEmpty() }?.let { put("category", it) }
        from?.let { put("from", it) }
        if (handOff) {
            put("hand_off", buildJsonObject {
                put("goal", g)
                if (d.isNotEmpty()) put("done_when", d)
                limits.json(caps).takeIf { it.isNotEmpty() }?.let { put("limits", it) }
            })
        } else {
            put("goals", g + if (d.isNotEmpty()) "\n\nDone when: $d" else "")
        }
    }

    companion object {
        /** Defaults: settings lead_max_* (`GET /api/auth/settings`), else [LeadLimits] defaults. */
        fun defaults(values: Map<String, kotlinx.serialization.json.JsonElement>): LeadLimits {
            fun v(k: String) = (values[k] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt()?.takeIf { it > 0 }
            val d = LeadLimits()
            return LeadLimits(v("lead_max_hours") ?: d.hours, v("lead_max_turns") ?: d.turns, v("lead_max_chats") ?: d.chats)
        }
    }
}

/** Folded Limits: Hours / Turns / Max chats and the slots note. */
@Composable
internal fun LeadLimitsFields(limits: LimitsInput, onChange: (LimitsInput) -> Unit, open: Boolean, onToggle: () -> Unit) {
    CollapsibleSectionHeader("Limits", expanded = open, onToggle = onToggle, gutter = 0.dp)
    if (!open) return
    val num = KeyboardOptions(keyboardType = KeyboardType.Number)
    fun clean(s: String) = s.filter(Char::isDigit).take(5)
    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        OutisTextField(limits.hours, { onChange(limits.copy(hours = clean(it))) }, Modifier.weight(1f), label = "Hours", keyboardOptions = num)
        OutisTextField(limits.turns, { onChange(limits.copy(turns = clean(it))) }, Modifier.weight(1f), label = "Turns", keyboardOptions = num)
        OutisTextField(limits.chats, { onChange(limits.copy(chats = clean(it))) }, Modifier.weight(1f), label = "Max chats", keyboardOptions = num)
    }
    Text(LIMITS_NOTE, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/**
 * One-step New project: goal, done when, name, hand off to a lead (on) with folded limits.
 * [sessionId] joins the new project (New project with this chat). [onCreated] gets the id and name.
 */
@Composable
fun NewProjectDialog(api: OutisApi, onDismiss: () -> Unit, sessionId: String? = null, onReviewList: ((String) -> Unit)? = null, onCreated: (String, String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var goal by rememberSaveable { mutableStateOf("") }
    var doneWhen by rememberSaveable { mutableStateOf("") }
    var name by rememberSaveable { mutableStateOf("") }
    var handOff by rememberSaveable { mutableStateOf(true) }
    var template by rememberSaveable { mutableStateOf("general") }
    var category by rememberSaveable { mutableStateOf("") }
    var cats by remember { mutableStateOf<SpotCategories?>(null) }
    var fromKind by rememberSaveable { mutableStateOf("") }
    var fromPick by remember { mutableStateOf<NewFromPick?>(null) }
    var issueSync by rememberSaveable { mutableStateOf(false) }
    var limitsOpen by rememberSaveable { mutableStateOf(false) }
    var limits by remember { mutableStateOf(LimitsInput(LeadLimits())) }
    var touched by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        val d = attempt { NewProjectForm.defaults(dev.outis.app.feature.settings.SettingsApi(api).values()) }.getOrNull()
        if (d != null && !touched) limits = LimitsInput(d)
        cats = attempt { ProjectSpotApi(api).categories() }.getOrNull()
    }
    OutisDialog(
        onDismiss = { if (!busy) onDismiss() },
        title = "New project",
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(goal, { goal = it }, Modifier.fillMaxWidth(), label = "Goal", placeholder = "What the project should reach", singleLine = false, minLines = 3)
                OutisTextField(doneWhen, { doneWhen = it }, Modifier.fillMaxWidth(), label = "Done when (optional)",
                    placeholder = "Leave empty: the lead works it out in its brief", singleLine = false, minLines = 2)
                OutisTextField(name, { name = it }, Modifier.fillMaxWidth(), label = "Name (optional)", placeholder = "Empty: named from the goal")
                SectionTemplatePicker(template) { template = it }
                CategoryPicker(cats, category) { category = it }
                if (sessionId == null) NewFromPicker(api, fromKind, fromPick, issueSync, onKind = { fromKind = it; fromPick = null },
                    onIssueSync = { issueSync = it }) { p ->
                    fromPick = p
                    if (name.isBlank() && p.name.isNotBlank()) name = p.name
                    if (goal.isBlank() && p.goals.isNotBlank()) goal = p.goals
                    if (p.template.isNotBlank()) template = p.template
                }
                SwitchRow("Hand off to a lead", handOff, { handOff = it },
                    subtitle = if (handOff) "A lead chat plans the work and runs it in worker chats" else "A plain project; the goal becomes its goals")
                if (handOff) LeadLimitsFields(limits, { limits = it; touched = true }, limitsOpen, { limitsOpen = !limitsOpen })
                if (sessionId == null && onReviewList != null) ReviewListsRow { onDismiss(); onReviewList(it) }
            }
        },
        confirmButton = {
            PrimaryButton(if (handOff) "Create and hand off" else "Create", enabled = goal.isNotBlank() && !busy && !NewFrom.pending(fromKind, fromPick),
                loading = busy, small = true, onClick = {
                busy = true
                val body = NewProjectForm(goal, doneWhen, name, handOff, limits, sessionId, template, category,
                    NewFrom.value(fromKind, fromPick, issueSync)).body()
                scope.launch {
                    try {
                        val o = api.postJson("/api/projects", body).jsonElement() as? JsonObject
                        val id = (o?.get("id") as? JsonPrimitive)?.contentOrNull ?: error("No project id came back.")
                        onCreated(id, (o["name"] as? JsonPrimitive)?.contentOrNull.orEmpty())
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        Toast.makeText(context, e.userText(), Toast.LENGTH_LONG).show()
                    }
                    busy = false
                }
            })
        },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true, enabled = !busy) },
    )
}
