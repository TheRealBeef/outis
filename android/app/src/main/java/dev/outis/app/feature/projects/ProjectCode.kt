package dev.outis.app.feature.projects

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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.machines.ActionButton
import dev.outis.app.feature.machines.CcSessionButton
import dev.outis.app.feature.machines.GitChip
import dev.outis.app.feature.machines.MachineStateParse
import dev.outis.app.feature.machines.MachinesApi
import dev.outis.app.feature.machines.OnlineDot
import dev.outis.app.feature.machines.ProjectMachinesView
import dev.outis.app.feature.machines.WakeButton
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject


@Serializable
data class CodeRepo(
    @SerialName("full_name") val fullName: String = "",
    @SerialName("default_branch") val defaultBranch: String = "main",
    val url: String = "",
)

@Serializable
data class ClaudeCode(val commands: List<String> = emptyList(), @SerialName("tmux_session") val tmuxSession: String = "")

@Serializable
data class CodePlace(
    val id: String = "",
    val machine: String = "",
    val path: String = "",
    val role: String = "dev",
    val note: String = "",
    @SerialName("claude_code") val claudeCode: ClaudeCode? = null,
)

@Serializable
data class AgentWork(val mode: String = "none", @SerialName("host_path") val hostPath: String = "", val machine: String = "")

@Serializable
data class IssuesSync(val enabled: Boolean = false, @SerialName("task_list_id") val taskListId: String = "",
                      @SerialName("last_sync") val lastSync: String = "")

@Serializable
data class CodeSetup(val state: String = "", val at: String = "", val message: String = "", val log: String = "")

@Serializable
data class ProjectCode(
    val repo: CodeRepo? = null,
    val locations: List<CodePlace> = emptyList(),
    @SerialName("agent_work") val agentWork: AgentWork = AgentWork(),
    @SerialName("issues_sync") val issuesSync: IssuesSync = IssuesSync(),
    val notes: String = "",
    val setup: CodeSetup = CodeSetup(),
)

@Serializable
data class CodeIssues(val enabled: Boolean = false, val open: Int? = null, val done: Int? = null,
                      @SerialName("last_sync") val lastSync: String = "")

@Serializable
data class CodeSummary(val linked: Boolean = false, val issues: CodeIssues = CodeIssues())

@Serializable
data class CodeForge(val configured: Boolean = false, val url: String = "")

@Serializable
data class CodeView(
    val code: ProjectCode = ProjectCode(),
    val summary: CodeSummary = CodeSummary(),
    val forge: CodeForge = CodeForge(),
    val machines: List<String>? = null,
    val roles: List<String> = listOf("dev", "deploy", "data", "backup", "other"),
    val modes: List<String> = listOf("none", "sandbox", "host_path"),
    val warnings: List<String> = emptyList(),
)

@Serializable
data class SetupStarted(val started: Boolean = false, val message: String = "")

/** `/api/projects/{pid}/code` (GET view, PUT patch, POST setup). */
class ProjectCodeApi(private val api: OutisApi) {
    suspend fun get(pid: String): CodeView = api.get("/api/projects/$pid/code").decode(CodeView.serializer())

    suspend fun save(pid: String, c: ProjectCode): CodeView =
        api.putJson("/api/projects/$pid/code", buildJsonObject {
            val repo = c.repo
            if (repo == null || repo.fullName.isBlank()) put("repo", JsonNull)
            else putJsonObject("repo") { put("full_name", repo.fullName.trim()); put("default_branch", repo.defaultBranch.trim()) }
            put("locations", buildJsonArray {
                c.locations.forEach { l ->
                    add(buildJsonObject {
                        if (l.id.isNotBlank()) put("id", l.id)
                        put("machine", l.machine.trim()); put("path", l.path.trim()); put("role", l.role); put("note", l.note.trim())
                        val cc = l.claudeCode
                        if (cc == null) put("claude_code", JsonNull)
                        else putJsonObject("claude_code") {
                            put("commands", buildJsonArray { cc.commands.map { it.trim() }.filter { it.isNotEmpty() }.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } })
                            put("tmux_session", cc.tmuxSession.trim())
                        }
                    })
                }
            })
            putJsonObject("agent_work") { put("mode", c.agentWork.mode); put("host_path", c.agentWork.hostPath.trim()); put("machine", c.agentWork.machine.trim()) }
            putJsonObject("issues_sync") { put("enabled", c.issuesSync.enabled) }
            put("notes", c.notes)
        }).decode(CodeView.serializer())

    suspend fun setup(pid: String): SetupStarted = api.postJson("/api/projects/$pid/code/setup").decode(SetupStarted.serializer())
}

private val CODE_MODE_WORDS = mapOf(
    "none" to "None (read only)",
    "sandbox" to "Sandbox clone in the project folder",
    "host_path" to "A folder on the host (Run on host)",
)

/** Overview card: repo, where it lives, agent's work, notes; Edit opens a sheet. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectCodeCard(ctx: FeatureContext, pid: String, readOnly: Boolean, refreshKey: Int, notify: (String) -> Unit) {
    val api = remember { ProjectCodeApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current
    var view by remember(pid) { mutableStateOf<CodeView?>(null) }
    var error by remember(pid) { mutableStateOf<String?>(null) }
    var bump by remember { mutableIntStateOf(0) }
    var editing by remember { mutableStateOf(false) }
    val machinesApi = remember { MachinesApi(ctx.container.api) }
    var mview by remember(pid) { mutableStateOf<ProjectMachinesView?>(null) }
    LaunchedEffect(pid, refreshKey, bump) {
        try { view = api.get(pid); error = null } catch (e: Exception) { error = e.userText() }
    }
    LaunchedEffect(pid, refreshKey, view?.code?.locations) {
        if (view?.code?.locations.isNullOrEmpty()) return@LaunchedEffect
        mview = try { machinesApi.project(pid) } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (_: Exception) { null }
    }
    LaunchedEffect(view?.code?.setup?.state, bump) {
        if (view?.code?.setup?.state == "running") { delay(3000); bump++ }
    }
    OutisCard(title = "Code", icon = OutisIcons.GitBranch,
        headerAction = if (!readOnly && view != null) ({ GhostButton("Edit", { editing = true }, icon = OutisIcons.SquarePen, small = true) }) else null) {
        val v = view
        if (v == null) {
            Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            return@OutisCard
        }
        val c = v.code
        val repo = c.repo
        if (repo == null) {
            Text("No repository linked." + if (v.forge.configured) "" else " Set the forge in Settings > Integrations first.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        } else FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (repo.url.isNotBlank()) GhostButton(repo.fullName, { uri.openUri(repo.url) }, icon = OutisIcons.ExternalLink, small = true)
            else Text(repo.fullName, style = MaterialTheme.typography.bodyMedium)
            Badge(repo.defaultBranch, tone = BadgeTone.Neutral)
        }
        Text("Where it lives", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
        if (c.locations.isEmpty()) Text("No places yet (machine, folder, role).", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        c.locations.forEach { l ->
            Column(Modifier.padding(top = Space.xs)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xxs)) {
                        if (l.machine.isNotBlank()) OnlineDot(ctx.container, l.machine)
                        Badge(l.machine, tone = BadgeTone.Neutral)
                    }
                    Badge(l.role, tone = BadgeTone.Neutral)
                    l.claudeCode?.let { Badge("Claude Code ${it.tmuxSession}", tone = BadgeTone.Neutral, icon = OutisIcons.Terminal) }
                }
                Text(l.path, style = MaterialTheme.typography.bodySmall)
                if (l.note.isNotBlank()) Text(l.note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                mview?.let { mv ->
                    val ls = mv.locations.firstOrNull { it.id == l.id }
                    val acts = MachineStateParse.actionsAt(mv, l.id)
                    if (ls != null) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                        ls.git?.let { GitChip(it) }
                        if (!readOnly) {
                            WakeButton(ctx.container, l.machine, notify = notify)
                            acts.forEach { ActionButton(ctx.container, it, notify) }
                        }
                    }
                }
                l.claudeCode?.takeIf { it.tmuxSession.isNotBlank() }?.let { cc ->
                    CcSessionButton(ctx.container, machine = l.machine, session = cc.tmuxSession, cwd = l.path,
                        commands = cc.commands.map(String::trim).filter(String::isNotEmpty))
                }
            }
        }
        Text("Agent's work", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
        val w = c.agentWork
        Text((CODE_MODE_WORDS[w.mode] ?: w.mode) + if (w.mode == "host_path") ": ${w.hostPath}" else "", style = MaterialTheme.typography.bodySmall)
        if (w.mode == "sandbox") {
            val s = c.setup
            Text(if (s.state.isBlank()) "Not set up yet." else s.message.ifBlank { s.state },
                style = MaterialTheme.typography.bodySmall, color = if (s.state == "failed") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted)
            if (!readOnly) GhostButton(if (s.state == "done") "Update" else "Set up", {
                scope.launch {
                    try { val r = api.setup(pid); if (!r.started && r.message.isNotBlank()) notify(r.message); bump++ }
                    catch (e: Exception) { notify(e.userText()) }
                }
            }, icon = OutisIcons.RefreshCw, small = true, enabled = s.state != "running")
        }
        if (v.summary.issues.enabled) {
            Text("Issues", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
            Text("Synced with the forge issues" + (v.summary.issues.open?.let { ": $it open" } ?: ""),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        if (repo != null) ProjectForgeBits(ctx.container.api, pid, readOnly, refreshKey, notify)
        if (c.notes.isNotBlank()) {
            Text("Notes", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
            Text(c.notes, style = MaterialTheme.typography.bodySmall)
        }
    }
    val v = view
    if (editing && v != null) ProjectCodeSheet(v, onDismiss = { editing = false }) { draft, done ->
        scope.launch {
            try {
                val out = api.save(pid, draft)
                view = out
                out.warnings.forEach(notify)
                editing = false
                done(null)
            } catch (e: Exception) { done(e.userText()) }
        }
    }
}

/** Edit sheet (web `_drawForm`): repo, places, agent's work, issue sync, notes. */
@Composable
private fun ProjectCodeSheet(v: CodeView, onDismiss: () -> Unit, onSave: (ProjectCode, (String?) -> Unit) -> Unit) {
    val c = v.code
    var repo by remember { mutableStateOf(c.repo?.fullName.orEmpty()) }
    var branch by remember { mutableStateOf(c.repo?.defaultBranch.orEmpty()) }
    val places = remember { mutableStateListOf<CodePlace>().apply { addAll(c.locations) } }
    var mode by remember { mutableStateOf(c.agentWork.mode) }
    var hostPath by remember { mutableStateOf(c.agentWork.hostPath) }
    var hostMachine by remember { mutableStateOf(c.agentWork.machine) }
    var issues by remember { mutableStateOf(c.issuesSync.enabled) }
    var notes by remember { mutableStateOf(c.notes) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val machineHint = v.machines?.takeIf { it.isNotEmpty() }?.joinToString(", ")?.let { "One of: $it" } ?: "Name from Settings > Integrations > Machines"

    OutisSheet(onDismiss = onDismiss, title = "Code", icon = OutisIcons.GitBranch) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(repo, { repo = it }, Modifier.fillMaxWidth(), label = "Repository (owner/name)", placeholder = "owner/name")
            OutisTextField(branch, { branch = it }, Modifier.fillMaxWidth(), label = "Default branch", placeholder = "main")
            Text("Where it lives", style = MaterialTheme.typography.labelMedium)
            places.forEachIndexed { i, l ->
                OutisCard {
                    OutisTextField(l.machine, { places[i] = l.copy(machine = it) }, Modifier.fillMaxWidth(), label = "Machine", supportingText = machineHint)
                    OutisTextField(l.path, { places[i] = l.copy(path = it) }, Modifier.fillMaxWidth(), label = "Path", placeholder = "/full/path")
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        v.roles.forEach { r ->
                            if (r == l.role) PrimaryButton(r, { }, small = true) else GhostButton(r, { places[i] = l.copy(role = r) }, small = true)
                        }
                    }
                    OutisTextField(l.note, { places[i] = l.copy(note = it) }, Modifier.fillMaxWidth(), label = "Note")
                    SwitchRow("Claude Code session here", l.claudeCode != null, { on ->
                        places[i] = l.copy(claudeCode = if (on) ClaudeCode() else null)
                    })
                    l.claudeCode?.let { cc ->
                        OutisTextField(cc.tmuxSession, { places[i] = l.copy(claudeCode = cc.copy(tmuxSession = it)) }, Modifier.fillMaxWidth(),
                            label = "tmux session", placeholder = "default: repo name")
                        OutisTextField(cc.commands.joinToString("\n"), { t -> places[i] = l.copy(claudeCode = cc.copy(commands = t.split('\n'))) },
                            Modifier.fillMaxWidth(), label = "Start commands (one per line)", singleLine = false)
                    }
                    GhostButton("Remove this place", { places.removeAt(i) }, icon = OutisIcons.X, small = true)
                }
            }
            GhostButton("Add a place", { places.add(CodePlace()) }, icon = OutisIcons.Plus, small = true)
            Text("Agent's own work", style = MaterialTheme.typography.labelMedium)
            v.modes.forEach { m ->
                SwitchRow(CODE_MODE_WORDS[m] ?: m, mode == m, { if (it) mode = m })
            }
            if (mode == "host_path") {
                OutisTextField(hostPath, { hostPath = it }, Modifier.fillMaxWidth(), label = "Host path", placeholder = "/srv/project")
                OutisTextField(hostMachine, { hostMachine = it }, Modifier.fillMaxWidth(), label = "Host machine", supportingText = machineHint)
            }
            SwitchRow("Sync forge issues with a task list", issues, { issues = it })
            OutisTextField(notes, { notes = it }, Modifier.fillMaxWidth(), label = "Notes", placeholder = "Where things are, quirks", singleLine = false)
            error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm, androidx.compose.ui.Alignment.End)) {
                GhostButton("Cancel", onDismiss)
                PrimaryButton("Save", {
                    saving = true
                    error = null
                    val draft = c.copy(
                        repo = if (repo.isBlank()) null else CodeRepo(repo.trim(), branch.trim()),
                        locations = places.toList(),
                        agentWork = AgentWork(mode, hostPath, hostMachine),
                        issuesSync = c.issuesSync.copy(enabled = issues), notes = notes,
                    )
                    onSave(draft) { err -> saving = false; error = err }
                }, loading = saving)
            }
        }
    }
}
