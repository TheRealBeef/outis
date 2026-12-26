package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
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
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class SpotCategory(val name: String = "", val depth: Int = 1, val projects: Int = 0, val pages: Int = 0)

@Serializable
data class SpotCategories(
    val categories: List<SpotCategory> = emptyList(),
    val default: String = "Projects",
    val stages: List<String> = listOf("active", "paused", "done"),
    @SerialName("on_delete") val onDelete: List<String> = listOf("keep", "archive", "delete"),
    @SerialName("archive_folder") val archiveFolder: String = "Archive/Projects",
)

@Serializable
data class SpotMoved(val spot: String = "", val moved: Int = 0, val job: String = "")

/** PATCH result: the project row + `moved` after a category change. */
@Serializable
data class SpotUpdate(val id: String = "", val stage: String = "active", val spot: String = "", val category: String = "",
                      val moved: SpotMoved? = null)

@Serializable
data class SpotLog(val path: String = "", val entries: List<String> = emptyList())

@Serializable
data class PullProposal(val id: String = "", val paths: List<String> = emptyList(), val why: String = "",
                        val how: String = "move", val at: String? = null)

@Serializable
data class PullProposals(val proposals: List<PullProposal> = emptyList())

@Serializable
data class PullSkip(val path: String = "", val why: String = "")

@Serializable
data class PullMove(val from: String = "", val to: String = "")

@Serializable
data class PullResult(
    val moved: List<PullMove> = emptyList(), val linked: List<String> = emptyList(),
    val skipped: List<PullSkip> = emptyList(), val job: String = "", val spot: String = "",
    val dismissed: Boolean = false,
)

@Serializable
data class SpotDeleted(val trashed: Boolean = false, val undo: dev.outis.app.core.network.TrashRef? = null)

/** `/api/projects` wiki spot routes (src/projects/routes.py). */
class ProjectSpotApi(private val api: OutisApi) {
    suspend fun categories(): SpotCategories = api.get("/api/projects/categories").decode(SpotCategories.serializer())

    suspend fun addCategory(name: String) { api.postJson("/api/projects/categories", buildJsonObject { put("name", name) }) }

    suspend fun setStage(pid: String, stage: String): SpotUpdate =
        api.patchJson("/api/projects/$pid", buildJsonObject { put("stage", stage) }).decode(SpotUpdate.serializer())

    suspend fun setCategory(pid: String, category: String): SpotUpdate =
        api.patchJson("/api/projects/$pid", buildJsonObject { put("category", category) }).decode(SpotUpdate.serializer())

    suspend fun log(pid: String): SpotLog = api.get("/api/projects/$pid/log").decode(SpotLog.serializer())

    suspend fun addLog(pid: String, text: String, kind: String?) {
        api.postJson("/api/projects/$pid/log", buildJsonObject { put("text", text); if (!kind.isNullOrBlank()) put("kind", kind) })
    }

    /** `DELETE /api/projects/{pid}?wiki=keep|archive|delete`. */
    suspend fun delete(pid: String, wiki: String): SpotDeleted =
        api.send(io.ktor.http.HttpMethod.Delete, "/api/projects/$pid", params = mapOf("wiki" to wiki)).decode(SpotDeleted.serializer())

    suspend fun pull(pid: String, paths: List<String>, how: String): PullResult =
        api.postJson("/api/projects/$pid/pull", buildJsonObject {
            put("paths", JsonArray(paths.map { JsonPrimitive(it) })); put("how", how)
        }).decode(PullResult.serializer())

    suspend fun proposals(pid: String): List<PullProposal> =
        api.get("/api/projects/$pid/pull-proposals").decode(PullProposals.serializer()).proposals

    /** Empty [approve] = dismiss. */
    suspend fun decide(pid: String, prid: String, approve: List<String>): PullResult =
        api.postJson("/api/projects/$pid/pull-proposals/$prid", buildJsonObject {
            put("approve", JsonArray(approve.map { JsonPrimitive(it) }))
        }).decode(PullResult.serializer())

    suspend fun undo(job: String) { api.postJson("/api/vault/undo", buildJsonObject { put("job", job) }) }
}

/** Pure rules and words of the spot UI (unit-tested). */
object SpotText {
    val STAGES = listOf("active", "paused", "done")
    fun stageLabel(stage: String): String = when (stage) {
        "paused" -> "Paused"; "done" -> "Done"; "archived" -> "Archived"; else -> "Active"
    }

    /** Delete choices: (wiki value, title, subtitle); keep first (the default). */
    fun deleteChoices(archiveFolder: String): List<Triple<String, String, String>> = listOf(
        Triple("keep", "Keep its wiki folder", "Pages, log and notes stay where they are; a new project can attach to them later."),
        Triple("archive", "Move the folder to $archiveFolder", "Kept, out of the way."),
        Triple("delete", "Delete the folder too", "Its pages go to the wiki Trash (restorable there)."),
    )

    /** "Moved 3 pages into Projects/Robot arm, linked 1; 1 skipped". */
    fun pullMessage(r: PullResult): String {
        val bits = buildList {
            if (r.moved.isNotEmpty()) add("moved ${r.moved.size} into ${r.spot.ifBlank { "the project" }}")
            if (r.linked.isNotEmpty()) add("linked ${r.linked.size} under Related")
            if (r.skipped.isNotEmpty()) add("${r.skipped.size} skipped (${r.skipped.first().why})")
        }
        return if (bits.isEmpty()) "Nothing pulled in" else bits.joinToString("; ").replaceFirstChar { it.uppercase() }
    }

    /** "Moved to Electronics/Robot arm" after a category change. */
    fun categoryMessage(m: SpotMoved?): String =
        if (m == null || m.job.isBlank()) "Category unchanged" else "Moved its folder to ${m.spot}"

    /** Newest first for display, capped. */
    fun newestFirst(entries: List<String>, max: Int = 12): List<String> = entries.takeLast(max).reversed()

    /** Entry text without the list marker. */
    fun entryText(line: String): String = line.trim().removePrefix("- ").removePrefix("* ").trim()

    /** Category choices: in-use and area folders, the current one first. */
    fun categoryChoices(all: List<SpotCategory>, current: String): List<String> =
        (listOfNotNull(current.ifBlank { null }) + all.map { it.name }).distinct()
}

/** Overview card: stage, category (folder move with Undo), Log (newest entries + add one). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectSpotCard(api: OutisApi, pid: String, state: ProjectState?, stage: String, readOnly: Boolean,
                             refreshKey: Int, snack: SnackbarHostState, notify: (String) -> Unit, onChanged: () -> Unit,
                             onOpenPage: (String) -> Unit) {
    val spot = remember { ProjectSpotApi(api) }
    val scope = rememberCoroutineScope()
    var log by remember(pid) { mutableStateOf<SpotLog?>(null) }
    var bump by remember { mutableIntStateOf(0) }
    var entry by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("") }
    var picking by remember { mutableStateOf(false) }
    LaunchedEffect(pid, refreshKey, bump) { try { log = spot.log(pid) } catch (_: Exception) { } }
    OutisCard(title = "Status and log", icon = OutisIcons.History) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            SpotText.STAGES.forEach { s ->
                when {
                    s == stage -> PrimaryButton(SpotText.stageLabel(s), { }, small = true)
                    !readOnly -> GhostButton(SpotText.stageLabel(s), {
                        scope.launch { try {
                            spot.setStage(pid, s); onChanged()
                            if (snack.undoable("${SpotText.stageLabel(s)} now") { spot.setStage(pid, stage) }) onChanged()
                        } catch (e: Exception) { notify(e.userText()) } }
                    }, small = true)
                }
            }
        }
        val where = state?.spot.orEmpty()
        Row(Modifier.fillMaxWidth().padding(top = Space.xs), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            Text(if (where.isBlank()) "No wiki folder" else "Folder: $where/", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
            if (!readOnly) GhostButton("Category…", { picking = true }, icon = OutisIcons.Folder, small = true)
        }
        Text("Log", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = Space.sm))
        val entries = SpotText.newestFirst(log?.entries.orEmpty())
        if (entries.isEmpty()) Text("No entries yet. Recaps, plan steps and your own notes land here.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        entries.forEach { Text(SpotText.entryText(it), style = MaterialTheme.typography.bodySmall) }
        log?.path?.takeIf { it.isNotBlank() && entries.isNotEmpty() }?.let { p ->
            GhostButton("Open the whole Log", { onOpenPage(p) }, small = true)
        }
        if (!readOnly) {
            OutisTextField(entry, { entry = it }, label = "Add an entry", placeholder = "What happened or was decided")
            Row(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalAlignment = Alignment.CenterVertically) {
                OutisTextField(kind, { kind = it }, label = "Kind (optional)", placeholder = "Decision, Problem…",
                    modifier = Modifier.weight(1f))
                PrimaryButton("Add", {
                    val t = entry.trim()
                    if (t.isNotEmpty()) scope.launch {
                        try { spot.addLog(pid, t, kind.trim()); entry = ""; kind = ""; bump++ } catch (e: Exception) { notify(e.userText()) }
                    }
                }, small = true, enabled = entry.isNotBlank())
            }
        }
    }
    if (picking) CategorySheet(spot, state?.category.orEmpty(), onDismiss = { picking = false }) { cat ->
        picking = false
        scope.launch {
            try {
                val out = spot.setCategory(pid, cat)
                onChanged()
                val job = out.moved?.job.orEmpty()
                if (job.isNotBlank()) {
                    if (snack.undoable(SpotText.categoryMessage(out.moved)) { spot.undo(job) }) onChanged()
                } else notify(SpotText.categoryMessage(out.moved))
            } catch (e: Exception) { notify(e.userText()) }
        }
    }
}

@Composable
private fun CategorySheet(spot: ProjectSpotApi, current: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    var cats by remember { mutableStateOf<SpotCategories?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var fresh by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { try { cats = spot.categories() } catch (e: Exception) { error = e.userText() } }
    OutisSheet(onDismiss = onDismiss, title = "Category", subtitle = "The project's wiki folder moves under it; links follow.") {
        val c = cats
        if (c == null) Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        else SpotText.categoryChoices(c.categories, current).forEach { name ->
            val n = c.categories.firstOrNull { it.name == name }
            RadioRow(ProjectNavLogic.categoryLabel(name), selected = name == current, onClick = { if (name != current) onPick(name) },
                subtitle = n?.let { "${it.projects} project${if (it.projects == 1) "" else "s"}, ${it.pages} pages" })
        }
        Row(Modifier.padding(top = Space.sm), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            OutisTextField(fresh, { fresh = it }, label = "New category", placeholder = "Electronics", modifier = Modifier.weight(1f))
            PrimaryButton("Use", { fresh.trim().takeIf { it.isNotEmpty() }?.let(onPick) }, small = true, enabled = fresh.isNotBlank())
        }
    }
}

/** Delete project: what happens to its wiki folder (keep is the default) and its files' sort for the delete for
 * good (saved on the project before [onPick]; web spot.js askDeleteProject). */
@Composable
internal fun DeleteProjectSheet(api: OutisApi, pid: String, name: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    val spot = remember { ProjectSpotApi(api) }
    val scope = rememberCoroutineScope()
    var folder by remember { mutableStateOf("Archive/Projects") }
    var how by remember { mutableStateOf("keep") }
    var busy by remember { mutableStateOf(false) }
    val sort = rememberPurgeSort(api, pid)
    LaunchedEffect(Unit) { try { folder = spot.categories().archiveFolder } catch (_: Exception) { } }
    OutisSheet(onDismiss = onDismiss, title = "Move $name to the Trash",
        subtitle = "Chats, files and the project record go to the Trash (restorable). Its wiki folder:") {
        SpotText.deleteChoices(folder).forEach { (k, t, sub) -> RadioRow(t, selected = how == k, onClick = { how = k }, subtitle = sub) }
        PurgeSortList(sort)
        Row(Modifier.padding(top = Space.sm)) {
            PrimaryButton("Move to Trash", {
                busy = true
                scope.launch { if (savePurgePlan(api, pid, sort)) onPick(how); busy = false }
            }, enabled = !busy, loading = busy)
        }
    }
}

/** Overview: the agent's pull proposals; the owner ticks pages and approves, or dismisses. */
@Composable
internal fun PullProposalsCard(api: OutisApi, pid: String, readOnly: Boolean, refreshKey: Int, snack: SnackbarHostState,
                               notify: (String) -> Unit, onChanged: () -> Unit) {
    val spot = remember { ProjectSpotApi(api) }
    val scope = rememberCoroutineScope()
    var items by remember(pid) { mutableStateOf<List<PullProposal>>(emptyList()) }
    var bump by remember { mutableIntStateOf(0) }
    var unticked by remember { mutableStateOf(setOf<String>()) }
    LaunchedEffect(pid, refreshKey, bump) { try { items = spot.proposals(pid) } catch (_: Exception) { } }
    if (items.isEmpty()) return
    OutisCard(title = "Pages to pull in", icon = OutisIcons.Folder, count = items.size) {
        items.forEach { p ->
            Column(Modifier.padding(top = Space.xs)) {
                if (p.why.isNotBlank()) Text(p.why, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Text(if (p.how == "link") "Listed under Related" else "Moved into the project's folder",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                p.paths.forEach { path ->
                    val key = "${p.id}|$path"
                    CheckRow(path, checked = key !in unticked, enabled = !readOnly,
                        onCheckedChange = { on -> unticked = if (on) unticked - key else unticked + key })
                }
                if (!readOnly) Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    val chosen = p.paths.filter { "${p.id}|$it" !in unticked }
                    PrimaryButton("Approve ${chosen.size}", {
                        scope.launch {
                            try {
                                val r = spot.decide(pid, p.id, chosen)
                                bump++; onChanged()
                                if (r.job.isNotBlank()) { if (snack.undoable(SpotText.pullMessage(r)) { spot.undo(r.job) }) onChanged() }
                                else notify(SpotText.pullMessage(r))
                            } catch (e: Exception) { notify(e.userText()) }
                        }
                    }, small = true, enabled = chosen.isNotEmpty())
                    GhostButton("Dismiss", {
                        scope.launch { try { spot.decide(pid, p.id, emptyList()); bump++ } catch (e: Exception) { notify(e.userText()) } }
                    }, small = true)
                }
            }
        }
    }
}

/** Wiki: Pull into project (pages / files / folders); pick the project and move or link. */
@Composable
fun PullIntoProjectSheet(api: OutisApi, paths: List<String>, snack: SnackbarHostState, scope: kotlinx.coroutines.CoroutineScope,
                         onDismiss: () -> Unit, onDone: () -> Unit) {
    val spot = remember { ProjectSpotApi(api) }
    val projects = remember { ProjectsApi(api) }
    var list by remember { mutableStateOf<List<Project>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var pick by remember { mutableStateOf<String?>(null) }
    var how by remember { mutableStateOf("move") }
    LaunchedEffect(Unit) { try { list = projects.list("active").projects } catch (e: Exception) { error = e.userText() } }
    OutisSheet(onDismiss = onDismiss, title = "Pull into project",
        subtitle = if (paths.size == 1) paths.first() else "${paths.size} items") {
        RadioRow("Move into its folder", selected = how == "move", onClick = { how = "move" }, subtitle = "Links follow; one Undo.")
        RadioRow("Link from the project page", selected = how == "link", onClick = { how = "link" },
            subtitle = "Pages stay where they are, listed under Related.")
        Text("Project", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = Space.sm))
        val l = list
        if (l == null) Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        else if (l.isEmpty()) Text("No active projects.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        else l.forEach { p -> RadioRow(p.name, selected = pick == p.id, onClick = { pick = p.id }, subtitle = p.spot.ifBlank { null }) }
        Row(Modifier.padding(top = Space.sm)) {
            PrimaryButton("Pull in", {
                val pid = pick ?: return@PrimaryButton
                onDismiss()
                scope.launch {
                    try {
                        val r = spot.pull(pid, paths, how)
                        onDone()
                        if (r.job.isNotBlank() && (r.moved.isNotEmpty() || r.linked.isNotEmpty())) {
                            if (snack.undoable(SpotText.pullMessage(r)) { spot.undo(r.job) }) onDone()
                        } else snack.showSnackbar(SpotText.pullMessage(r))
                    } catch (e: Exception) { snack.showSnackbar("Not pulled in: ${e.userText()}") }
                }
            }, enabled = pick != null)
        }
    }
}
