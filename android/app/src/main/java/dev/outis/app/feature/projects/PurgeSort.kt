package dev.outis.app.feature.projects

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
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.workspace.ui.humanSize
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject


@Serializable
data class PurgeItem(
    val path: String = "", val dir: Boolean = false, val group: String = "other", val why: String = "",
    val unclear: Boolean = false, val repo: Boolean = false, val chosen: Boolean = false,
    val suggested: Boolean = false, val size: Long = 0, val files: Int = 0,
)

@Serializable
data class PurgeGroup(val key: String = "", val label: String = "")

/** `GET /api/projects/{pid}/purge-sort`: wiki = `<spot>/Files` ("" = none), archive folder, forge set; kept = an
 * archive kept the files already (a delete keeps only what changed since). */
@Serializable
data class PurgeSortView(
    val items: List<PurgeItem> = emptyList(), val groups: List<PurgeGroup> = emptyList(),
    val wiki: String = "", val archive: String = "", val forge: Boolean = false, val kept: Boolean = false,
)

class PurgeSortApi(private val api: OutisApi) {
    suspend fun sort(pid: String, suggest: Boolean): PurgeSortView =
        api.get("/api/projects/$pid/purge-sort", if (suggest) mapOf("suggest" to 1) else emptyMap())
            .decode(PurgeSortView.serializer())

    /** `PUT /{pid}/purge-plan {plan: {path: group}}`. */
    suspend fun savePlan(pid: String, plan: Map<String, String>) {
        api.putJson("/api/projects/$pid/purge-plan", buildJsonObject {
            put("plan", JsonObject(plan.mapValues { JsonPrimitive(it.value) }))
        })
    }
}

/** Pure rules and words of the sorted list (unit-tested). */
object PurgeSortText {
    const val CODE = "code"

    /** "code" only for a git repository. */
    fun groupsFor(item: PurgeItem, groups: List<PurgeGroup>): List<PurgeGroup> = groups.filter { it.key != CODE || item.repo }

    fun title(item: PurgeItem): String = item.path.ifBlank { "The whole folder" } + if (item.dir) "/" else ""

    fun subtitle(item: PurgeItem): String = listOfNotNull(
        item.why.ifBlank { null },
        when { item.suggested -> "suggested by the agent"; item.unclear && !item.chosen -> "type not known"; else -> null },
        humanSize(item.size).ifBlank { null },
    ).joinToString(" · ")

    fun where(v: PurgeSortView, archiving: Boolean = false): String {
        val wiki = if (v.wiki.isNotBlank()) "wiki: ${v.wiki}/" else "no wiki folder, so those files are zipped too"
        val code = if (v.forge) "code is pushed to the forge" else "no forge set, so repositories become git bundles in the archive"
        if (archiving) return "Archiving keeps copies now: $wiki; archive: ${v.archive}/; $code. Its folder keeps its files except those set to " +
            "Remove (rebuild them after a Restore); uncommitted edits stay there, not pushed. If a step fails it stays active and shows in Needs you."
        val kept = if (v.kept) " Kept when it was archived: only what changed since is kept again." else ""
        return "When it is deleted for good (Delete forever, Empty Trash or the automatic clean-up): $wiki; archive: ${v.archive}/; " +
            "$code.$kept Nothing is removed until every push, copy and zip has worked; if one fails the project stays in the Trash and shows in Needs you."
    }

    /** Unclear rows nobody chose: worth asking the agent. */
    fun wantsHints(v: PurgeSortView): Boolean = v.items.any { it.unclear && !it.chosen }

    /** The agent's rows replace the structural ones (the user's picks are kept apart and win in [plan]). */
    fun merge(v: PurgeSortView, hinted: PurgeSortView): PurgeSortView {
        val by = hinted.items.associateBy { it.path }
        return v.copy(items = v.items.map { by[it.path] ?: it })
    }

    /** The whole plan: the user's pick, else the row's group. */
    fun plan(v: PurgeSortView, picked: Map<String, String>): Map<String, String> =
        v.items.associate { it.path to (picked[it.path] ?: it.group) }
}

/** Loaded sort + the user's picks; [plan] null until loaded (nothing to save). */
class PurgeSortState {
    var view by mutableStateOf<PurgeSortView?>(null)
    var error by mutableStateOf<String?>(null)
    val picked = mutableStateMapOf<String, String>()
    fun plan(): Map<String, String>? = view?.let { PurgeSortText.plan(it, picked) }
}

@Composable
internal fun rememberPurgeSort(api: OutisApi, pid: String): PurgeSortState {
    val s = remember(pid) { PurgeSortState() }
    val sorter = remember { PurgeSortApi(api) }
    LaunchedEffect(pid) {
        attempt { sorter.sort(pid, false) }.onSuccess { v ->
            s.view = v
            if (PurgeSortText.wantsHints(v)) attempt { sorter.sort(pid, true) }.onSuccess { s.view = PurgeSortText.merge(v, it) }
        }.onFailure { s.error = it.userText() }
    }
    return s
}

/** "Its files": where things go, then each item with its group picker. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PurgeSortList(s: PurgeSortState, archiving: Boolean = false) {
    val muted = MaterialTheme.colorScheme.muted
    Text("Its files", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = Space.sm))
    val v = s.view
    when {
        s.error != null -> Text("Its files could not be listed: ${s.error}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        v == null -> Text("Sorting its files…", style = MaterialTheme.typography.bodySmall, color = muted)
        else -> {
            Text(PurgeSortText.where(v, archiving), style = MaterialTheme.typography.bodySmall, color = muted)
            if (v.items.isEmpty()) Text("Its folder is empty.", style = MaterialTheme.typography.bodySmall, color = muted)
            v.items.forEach { it ->
                val now = s.picked[it.path] ?: it.group
                Column(Modifier.padding(top = Space.xs)) {
                    Text(PurgeSortText.title(it), style = MaterialTheme.typography.bodyMedium)
                    Text(PurgeSortText.subtitle(it), style = MaterialTheme.typography.bodySmall, color = muted)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        PurgeSortText.groupsFor(it, v.groups).forEach { g ->
                            Pill(g.label, selected = g.key == now, onClick = { s.picked[it.path] = g.key })
                        }
                    }
                }
            }
        }
    }
}

/** Saves the plan (when loaded); false = not saved (its error shows in the list). */
internal suspend fun savePurgePlan(api: OutisApi, pid: String, s: PurgeSortState): Boolean {
    val plan = s.plan() ?: return true
    return attempt { PurgeSortApi(api).savePlan(pid, plan) }.onFailure { s.error = "Not saved: ${it.userText()}" }.isSuccess
}

/** Archive of a project with its files' sorted list (web spot.js askArchiveProject): the files are kept first. */
@Composable
fun ArchiveProjectSheet(api: OutisApi, pid: String, name: String, onDismiss: () -> Unit, onConfirmed: () -> Unit) {
    val s = rememberPurgeSort(api, pid)
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = "Archive project",
        subtitle = "Archive \"$name\"? Its files are kept first (sorted as below); then it becomes read-only and leaves the " +
            "project list, its chats archived with it. Restore brings it back.") {
        PurgeSortList(s, archiving = true)
        Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            GhostButton("Cancel", onDismiss)
            PrimaryButton("Archive", {
                busy = true
                scope.launch { if (savePurgePlan(api, pid, s)) onConfirmed(); busy = false }
            }, enabled = !busy, loading = busy)
        }
    }
}

/** Trash: Delete forever of a project with its files' sorted list (web spot.js askPurgeProject). */
@Composable
fun PurgeProjectSheet(api: OutisApi, pid: String, title: String, onDismiss: () -> Unit, onConfirmed: () -> Unit) {
    val s = rememberPurgeSort(api, pid)
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = "Delete project forever",
        subtitle = "Delete \"$title\" forever? Its chats and record go; its files are sorted as below. This can't be undone.") {
        PurgeSortList(s)
        Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            GhostButton("Cancel", onDismiss)
            DangerButton("Delete forever", {
                busy = true
                scope.launch { if (savePurgePlan(api, pid, s)) onConfirmed(); busy = false }
            }, enabled = !busy, loading = busy)
        }
    }
}
