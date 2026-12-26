package dev.outis.app.feature.notes

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.MarkdownText
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** One guide (src/vault/formats.py `list_formats` row). */
@Serializable
data class FormatRow(
    val name: String = "",
    val generic: String? = null,
    val project: String? = null,
    val mode: String? = null,
    val summary: String = "",
    val stub: Boolean = false,
)

@Serializable
data class FormatList(val formats: List<FormatRow> = emptyList(), val project: String = "",
                      @SerialName("project_folder") val projectFolder: String = "")

/** Both versions as they are on disk (src/vault/formats.py `view`). */
@Serializable
data class FormatView(
    val name: String = "",
    val generic: String? = null,
    val project: String? = null,
    val mode: String? = null,
    val summary: String = "",
    val stub: Boolean = false,
    @SerialName("generic_text") val genericText: String = "",
    @SerialName("project_text") val projectText: String = "",
    @SerialName("project_folder") val projectFolder: String = "",
)

@Serializable
data class FormatMade(val path: String = "", val created: Boolean = false)

suspend fun NotesApi.formats(project: String): FormatList =
    http.get("/api/vault/formats", mapOf("project" to project.ifEmpty { null })).decode(FormatList.serializer())

suspend fun NotesApi.formatView(name: String, project: String): FormatView =
    http.get("/api/vault/formats/view", mapOf("name" to name, "project" to project.ifEmpty { null })).decode(FormatView.serializer())

suspend fun NotesApi.formatProjectVersion(name: String, project: String, mode: String): FormatMade =
    http.postJson("/api/vault/formats/project-version", buildJsonObject { put("name", name); put("project", project); put("mode", mode) })
        .decode(FormatMade.serializer())

/** Pure rules of the view (web vault/formats.js). */
object FormatsText {
    const val INTRO = "Writing guides: how a kind of document is written (structure, tone, wording, precision). A guide goes to Outis " +
        "before it writes one: pick it with /attach Format in a chat, set it on an automation, or Outis reads it itself. A project can add to a guide or replace it."

    const val STUB = "not written yet"

    fun badges(r: FormatRow): List<String> = buildList {
        if (r.stub) add(STUB)
        if (r.generic == null) add("project only")
        else if (r.project != null) add(if (r.mode == "replaces") "project replaces it" else "project adds to it")
    }

    fun projectTitle(v: FormatView): String = when {
        v.project == null -> "This project"
        v.mode == "replaces" -> "This project replaces it"
        else -> "This project adds to it"
    }
}

val FormatsIcon: ImageVector get() = OutisIcons.FileText

/** Library > Wiki menu "Formats"; [project] = a project's versions beside the generic ones. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun FormatsScreen(ui: NotesUi, project: String = "", top: (@Composable () -> Unit)? = null) {
    var pid by remember { mutableStateOf(project) }
    var list by remember { mutableStateOf<FormatList?>(null) }
    var projects by remember { mutableStateOf<List<dev.outis.app.feature.projects.Project>>(emptyList()) }
    var open by remember { mutableStateOf<String?>(null) }
    var view by remember { mutableStateOf<FormatView?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    dev.outis.app.core.platform.events.OnLive("wiki") { reload++ }
    LaunchedEffect(Unit) {
        attempt { dev.outis.app.feature.projects.ProjectsApi(ui.api.http).list("active") }.onSuccess { projects = it.projects }
    }
    LaunchedEffect(reload, pid, open) {
        val name = open
        if (name == null) attempt { ui.api.formats(pid) }.onSuccess { list = it; error = null }.onFailure { error = it.userText() }
        else attempt { ui.api.formatView(name, pid) }.onSuccess { view = it; error = null }.onFailure { error = it.userText() }
        refreshing = false
    }
    androidx.activity.compose.BackHandler(enabled = open != null) { open = null; view = null }
    fun refine(path: String) = openGuideChat(ui, path)
    fun makeVersion(name: String, mode: String) {
        ui.scope.launch {
            attempt { ui.api.formatProjectVersion(name, pid, mode) }.onSuccess { reload++ }.onFailure { ui.toast(it.userText()) }
        }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { OutisSnackbarHost(ui.snackbar) },
        topBar = { if (top != null && open == null) top() else OutisTopBar(open ?: "Formats", onBack = { if (open != null) { open = null; view = null } else ui.back() }, icon = FormatsIcon) },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ }, modifier = Modifier.fillMaxSize().padding(pad)) {
            val name = open
            if (name == null) {
                val l = list
                when {
                    l == null && error != null -> ErrorState("Formats could not be loaded: $error", onRetry = { reload++ })
                    l == null -> LoadingState()
                    else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = Space.sm, bottom = Space.xxl * 2)) {
                        item {
                            Text(FormatsText.INTRO, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                                modifier = Modifier.padding(horizontal = Space.gutter))
                        }
                        item {
                            Box(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                                ProjectPick(projects, pid) { pid = it }
                            }
                        }
                        if (l.formats.isEmpty()) item { EmptyState("No formats yet.") }
                        cardItems(l.formats, key = { "f-" + it.name }) { r ->
                            Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                LinkButton(r.name, { open = r.name })
                                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                    FormatsText.badges(r).forEach { Badge(it, tone = if (it == FormatsText.STUB) BadgeTone.Warn else BadgeTone.Neutral) }
                                }
                                if (r.summary.isNotEmpty()) Text(r.summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            }
                        }
                    }
                }
            } else {
                val v = view
                when {
                    v == null && error != null -> ErrorState("The format could not be loaded: $error", onRetry = { reload++ })
                    v == null || v.name != name -> LoadingState()
                    else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = Space.sm, bottom = Space.xxl * 2)) {
                        if (v.summary.isNotEmpty()) item {
                            Text(v.summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                                modifier = Modifier.padding(horizontal = Space.gutter))
                        }
                        item(key = "g") {
                            SectionHeader("Guide", action = { v.generic?.let { p -> LinkButton("Edit page", { ui.openPage(p) }) } })
                            Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                if (v.generic == null) Text("None yet.", color = MaterialTheme.colorScheme.muted)
                                else {
                                    GhostButton("Refine with Outis", { refine(v.generic) }, small = true)
                                    MarkdownText(v.genericText)
                                }
                            }
                        }
                        if (pid.isNotEmpty()) item(key = "p") {
                            SectionHeader(FormatsText.projectTitle(v), action = { v.project?.let { p -> LinkButton("Edit page", { ui.openPage(p) }) } })
                            Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                when {
                                    v.project != null -> {
                                        GhostButton("Refine with Outis", { refine(v.project) }, small = true)
                                        MarkdownText(v.projectText)
                                    }
                                    v.projectFolder.isEmpty() -> Text("This project has no wiki folder yet.", color = MaterialTheme.colorScheme.muted)
                                    else -> FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                        GhostButton("Add to it", { makeVersion(v.name, "extends") }, small = true)
                                        GhostButton("Replace it", { makeVersion(v.name, "replaces") }, small = true)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ProjectPick(projects: List<dev.outis.app.feature.projects.Project>, value: String, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        LinkButton(projects.firstOrNull { it.id == value }?.name?.ifEmpty { null } ?: "Every project", { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text("Every project") }, onClick = { open = false; onPick("") })
            projects.forEach { p ->
                DropdownMenuItem(text = { Text(p.name.ifEmpty { p.id }) }, onClick = { open = false; if (p.id != value) onPick(p.id) })
            }
        }
    }
}

/** The guide page's review chat (resumes the latest one; the server sends the guide's first line for a new one). */
private fun openGuideChat(ui: NotesUi, path: String) {
    ui.scope.launch {
        attempt { PageReviewApi(ui.api.http).open(path, false) }
            .onSuccess { r ->
                val sid = r.sessionId ?: r.offer?.sessionId?.ifEmpty { null }
                if (sid == null) return@onSuccess
                if (r.created) dev.outis.app.feature.shell.ChatNav.sendOnOpen.value = sid to (r.kickoff ?: PageReviewText.KICKOFF)
                ui.ctx.openChat(sid)
            }
            .onFailure { ui.toast("Chat not opened: ${it.userText()}") }
    }
}
