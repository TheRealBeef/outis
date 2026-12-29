package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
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
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.tasks.TasksApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

@Serializable
data class ReviewTask(val id: String = "", val title: String = "", val due: String = "")

@Serializable
data class ReviewRhythm(val on: String = "", val every: String = "")

/** `GET /api/projects/{pid}/card` (src/projects/board.py `card_view`). */
@Serializable
data class ReviewCard(val project: BoardProject, val every: List<String> = emptyList(), val log: List<LogEntry> = emptyList(),
                      val tasks: List<ReviewTask> = emptyList())

private val EVERY = mapOf("" to "Usual rhythm", "week" to "Every week", "month" to "Every month", "year" to "Every year", "never" to "Never due")

/** The project a review is at: its card (Edit = summary, size, target, waiting, picture, progress), status and
 * category, priority, next steps. Everything saves at once, without the agent. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ReviewProject(ctx: FeatureContext, pid: String, reviewed: String, refreshKey: Int, snack: SnackbarHostState, onArchived: () -> Unit) {
    val api = ctx.container.api
    val cards = remember { ProjectCardsApi(api) }
    val tasks = remember { TasksApi(api) }
    val scope = rememberCoroutineScope()
    var card by remember(pid) { mutableStateOf<ReviewCard?>(null) }
    var error by remember(pid) { mutableStateOf<String?>(null) }
    var bump by remember { mutableIntStateOf(0) }
    var editing by remember(pid) { mutableStateOf(false) }
    var archiving by remember(pid) { mutableStateOf(false) }
    var step by remember(pid) { mutableStateOf("") }
    var every by remember(pid) { mutableStateOf<String?>(null) }
    LaunchedEffect(pid, refreshKey, bump) {
        try { card = api.get("/api/projects/$pid/card").decode(ReviewCard.serializer()); error = null }
        catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (e: Exception) { error = e.userText("The project could not be loaded") }
    }
    val small = MaterialTheme.typography.bodySmall
    val muted = MaterialTheme.colorScheme.muted
    val c = card
    if (c == null) { Text(error ?: "Loading the project…", style = small, color = muted); return }
    val p = c.project
    val live = p.status == "active"
    fun change(said: String, save: suspend () -> Unit, back: suspend () -> Unit) = scope.runAction(snack, always = { bump++ }) {
        save()
        bump++
        snack.undoable(said, back)
    }
    suspend fun patch(key: String, value: String) { api.patchJson("/api/projects/$pid", buildJsonObject { put(key, value) }) }
    Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(if (reviewed.isEmpty()) "Never reviewed" else "Reviewed ${DateText.isoDate(reviewed)}", Modifier.weight(1f), style = small, color = muted)
            if (live) GhostButton("Archive…", { archiving = true }, icon = OutisIcons.Archive, small = true)
        }
        ProjectCard(ctx.container, p, refreshing = false, onOpen = { ctx.openFeature("projects", pid) }, onEdit = if (live) ({ editing = true }) else null,
            onOpenProject = { ctx.openFeature("projects", it) }, onOpenEntity = { ctx.openFeature("entities", it) }, full = true)
        OutisCard(title = "Priority and next review") {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                ProjectCardsLogic.PRIORITIES.forEach { k ->
                    Pill(if (k == "none") "No priority" else k.replaceFirstChar { it.uppercase() }, selected = p.priority == k,
                        onClick = { if (live && p.priority != k) change("Priority saved", { patch("priority", k) }, { patch("priority", p.priority) }) })
                }
            }
            val now = every ?: p.nav.review.every
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                (listOf("") + c.every).forEach { k ->
                    Pill(EVERY[k] ?: k, selected = now == k, onClick = {
                        if (live && now != k) change("Review rhythm saved", { patch("review_every", k); every = k }, { patch("review_every", now); every = now })
                    })
                }
            }
        }
        OutisCard(title = "Next steps") {
            c.tasks.forEach { t ->
                CheckRow(t.title, checked = false, enabled = live, subtitle = t.due.takeIf { it.isNotEmpty() }?.let { DateText.isoDate(it) },
                    onCheckedChange = { change("Done: ${t.title}", { tasks.complete(t.id, true) }, { tasks.complete(t.id, false) }) })
            }
            if (c.tasks.isEmpty()) Text("No open task.", style = small, color = muted)
            if (live) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(step, { step = it.take(300) }, Modifier.weight(1f), placeholder = if (c.tasks.isEmpty()) "What comes next?" else "Another step")
                GhostButton("Add", {
                    val title = step.trim()
                    var id: String? = null
                    change("Added $title", { id = tasks.create(TasksApi.body("title" to title, "project" to pid)); step = "" }, { id?.let { tasks.delete(it) } })
                }, icon = OutisIcons.Plus, enabled = step.isNotBlank(), small = true)
            }
        }
        ProjectSpotCard(api, pid, ProjectState(spot = p.spot, category = p.category), p.stage, !live, snack,
            { said -> scope.runAction(snack) { snack.showSnackbar(said) } }, onChanged = { bump++ })
        LogBrief(api, pid, !live, refreshKey + bump, { said -> scope.runAction(snack) { snack.showSnackbar(said) } }, onOpenPage = { ctx.openFeature("notes", it) })
    }
    if (editing) CardSummarySheet(cards, p, onDismiss = { editing = false }) { said ->
        editing = false
        bump++
        scope.runAction(snack) { snack.showSnackbar(said) }
    }
    if (archiving) ArchiveProjectSheet(api, pid, p.name, onDismiss = { archiving = false }) {
        archiving = false
        scope.runAction(snack) {
            api.postJson("/api/projects/$pid/archive")
            onArchived()
            snack.undoable("Archived ${p.name}") { api.postJson("/api/projects/$pid/restore") }
        }
    }
}
