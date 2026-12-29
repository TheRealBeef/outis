package dev.outis.app.feature.projects

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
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
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SwitchRow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** New project dialog -> `POST /api/projects` body (src/projects/routes.py `create_project`). Pure, JVM-tested. */
data class NewProjectForm(
    val goal: String = "",
    val doneWhen: String = "",
    val name: String = "",
    val sessionId: String? = null,
    val template: String = "",
    val category: String = "",
    val from: JsonObject? = null,
    val oneOff: Boolean = false,
) {
    val ready: Boolean get() = goal.isNotBlank()

    /** The goal with its Done when. */
    val goals: String get() = goal.trim() + doneWhen.trim().let { if (it.isEmpty()) "" else "\n\nDone when: $it" }

    fun body(): JsonObject = buildJsonObject {
        name.trim().takeIf { it.isNotEmpty() }?.let { put("name", it) }
        sessionId?.takeIf { it.isNotBlank() }?.let { put("session_id", it) }
        template.takeIf { it.isNotBlank() }?.let { put("template", it) }
        if (oneOff) put("one_off", true) else category.trim().takeIf { it.isNotEmpty() }?.let { put("category", it) }
        from?.let { put("from", it) }
        put("goals", goals)
    }
}

/**
 * One-step New project: goal, done when, name, a chat that works at the goal (on).
 * [sessionId] joins the new project (New project with this chat). [onCreated] gets the id, the name and the goal to start a chat with (null = none).
 */
@Composable
fun NewProjectDialog(api: OutisApi, onDismiss: () -> Unit, sessionId: String? = null, onReviewList: ((String) -> Unit)? = null, onCreated: (String, String, String?) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var goal by rememberSaveable { mutableStateOf("") }
    var doneWhen by rememberSaveable { mutableStateOf("") }
    var name by rememberSaveable { mutableStateOf("") }
    var startChat by rememberSaveable { mutableStateOf(sessionId == null) }
    var template by rememberSaveable { mutableStateOf("general") }
    var category by rememberSaveable { mutableStateOf("") }
    var oneOff by rememberSaveable { mutableStateOf(false) }
    var cats by remember { mutableStateOf<SpotCategories?>(null) }
    var fromKind by rememberSaveable { mutableStateOf("") }
    var fromPick by remember { mutableStateOf<NewFromPick?>(null) }
    var issueSync by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        cats = attempt { ProjectSpotApi(api).categories() }.getOrNull()
    }
    OutisDialog(
        onDismiss = { if (!busy) onDismiss() },
        title = "New project",
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(goal, { goal = it }, Modifier.fillMaxWidth(), label = "Goal", placeholder = "What the project should reach", singleLine = false, minLines = 3)
                OutisTextField(doneWhen, { doneWhen = it }, Modifier.fillMaxWidth(), label = "Done when (optional)",
                    placeholder = "How you can tell that it is reached", singleLine = false, minLines = 2)
                OutisTextField(name, { name = it }, Modifier.fillMaxWidth(), label = "Name (optional)", placeholder = "Empty: named from the goal")
                SectionTemplatePicker(template) { template = it }
                SwitchRow("One-off", oneOff, { oneOff = it },
                    subtitle = "No wiki folder, not on the Board; archived 7 days after it is done")
                if (!oneOff) CategoryPicker(cats, category) { category = it }
                if (sessionId == null) NewFromPicker(api, fromKind, fromPick, issueSync, onKind = { fromKind = it; fromPick = null },
                    onIssueSync = { issueSync = it }) { p ->
                    fromPick = p
                    if (name.isBlank() && p.name.isNotBlank()) name = p.name
                    if (goal.isBlank() && p.goals.isNotBlank()) goal = p.goals
                    if (p.template.isNotBlank()) template = p.template
                }
                if (sessionId == null) SwitchRow("Start a chat with this goal", startChat, { startChat = it },
                    subtitle = if (startChat) "The agent plans the work and goes on until the goal is met" else "A plain project; the goal is written on its page")
                if (sessionId == null && onReviewList != null) ReviewListsRow { onDismiss(); onReviewList(it) }
            }
        },
        confirmButton = {
            PrimaryButton(if (startChat) "Create and start" else "Create", enabled = goal.isNotBlank() && !busy && !NewFrom.pending(fromKind, fromPick),
                loading = busy, small = true, onClick = {
                busy = true
                val form = NewProjectForm(goal, doneWhen, name, sessionId, template, category, NewFrom.value(fromKind, fromPick, issueSync), oneOff)
                scope.launch {
                    try {
                        val o = api.postJson("/api/projects", form.body()).jsonElement() as? JsonObject
                        val id = (o?.get("id") as? JsonPrimitive)?.contentOrNull ?: error("No project id came back.")
                        onCreated(id, (o["name"] as? JsonPrimitive)?.contentOrNull.orEmpty(), form.goals.takeIf { startChat })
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
