package dev.outis.app.feature.projects

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.chat.MarkdownText
import dev.outis.app.feature.gallery.GalleryApi
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.uploadSource
import dev.outis.app.feature.workspace.ui.uploadWithProgress
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable


@Serializable
data class StoryGap(val key: String = "", val kind: String = "question", val text: String = "", val day: String = "")

@Serializable
data class StoryDraft(val path: String = "", val title: String = "", val drafted: String = "")

@Serializable
data class StoryProject(val id: String = "", val name: String = "", val topic: String = "")

@Serializable
data class StoryView(val project: StoryProject = StoryProject(), val why: String = "", val finished: Boolean = false,
                     val tried: List<LogEntry> = emptyList(), val failed: List<LogEntry> = emptyList(), val decisions: List<LogEntry> = emptyList(),
                     val result: List<LogEntry> = emptyList(), val ideas: List<LogEntry> = emptyList(), val notes: List<LogEntry> = emptyList(),
                     val gaps: List<StoryGap> = emptyList(), val photos: List<LogPhoto> = emptyList(), @SerialName("photo_total") val photoTotal: Int = 0,
                     val drafts: List<StoryDraft> = emptyList(), val drafting: Boolean = false, val error: String = "") {
    /** (heading, entries, words when empty; "" = left out). A topic: its ideas and what was logged. */
    fun parts(): List<Triple<String, List<LogEntry>, String>> = listOf(
        Triple("What I tried", tried, "Nothing logged as tried or made yet."),
        Triple("What didn't work", failed, "Nothing logged. What failed is often what others can use most."),
        Triple("Decisions and why", decisions, "No decision logged yet."),
        Triple(if (finished) "Result" else "Result so far", result, "No progress logged yet."),
        Triple("Ideas that came out of it", ideas, "No ideas logged yet."),
        Triple("Also logged", notes, ""),
    ).filter { (_, rows, none) -> rows.isNotEmpty() || (none.isNotEmpty() && (project.topic.isEmpty() || rows === ideas)) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectStoryTab(ctx: FeatureContext, pid: String, readOnly: Boolean, refreshKey: Int, snack: SnackbarHostState, onOpenChat: (String) -> Unit) {
    val api = remember { ProjectViewsApi(ctx.container.api) }
    val gallery = remember { GalleryApi(ctx.container.api) }
    val sections = remember { ProjectSectionsApi(ctx.container.api) }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val load = rememberLoad(pid) { api.story(pid) }
    LaunchedEffect(refreshKey) { load.reload(quiet = true) }
    var at by remember { mutableStateOf<EntryAt?>(null) }
    var answering by remember { mutableStateOf<StoryGap?>(null) }
    var sent by remember { mutableStateOf<Float?>(null) }
    val projects = rememberMoveTargets(ctx.container.api)
    fun run(block: suspend () -> Unit) = scope.runAction({ snack.showSnackbar(it) }, always = { load.reload(quiet = true) }) { block() }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris ->
        if (uris.isNotEmpty() && sent == null) run {
            var known = 0
            sent = 0f
            try {
                val album = sections.album(pid).media.albumId
                uris.forEachIndexed { i, uri ->
                    val out = uploadWithProgress(context, ctx.container, gallery.uploadPath, mapOf("album_id" to album), listOf(uploadSource(context, uri)), "file") { done, total ->
                        sent = (i + (total?.takeIf { it > 0 }?.let { done.toFloat() / it } ?: 0f)) / uris.size
                    }
                    if (gallery.parseUpload(out).duplicate) known++
                }
            } finally { sent = null }
            load.reload(quiet = true)
            snack.showSnackbar(if (known == 0) "Photos added" else "$known already in the Gallery; add them to the project's album there.")
        }
    }
    Column(Modifier.fillMaxSize()) {
    sent?.let { LinearProgressIndicator(progress = { it }, modifier = Modifier.fillMaxWidth()) }
    LoadBox(load.state, load.refreshing, load::refresh) { s ->
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = Space.sm)) {
            if (!readOnly) item {
                Column(Modifier.padding(horizontal = Space.gutter)) {
                    PrimaryButton(if (s.drafting) "Writing the draft…" else if (s.drafts.isEmpty()) "Draft write-up" else "Draft again",
                        { run { api.draft(pid) } }, icon = OutisIcons.Sparkles, small = true, enabled = !s.drafting)
                    if (s.error.isNotEmpty()) Text(s.error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
            }
            if (s.drafts.isNotEmpty()) {
                item { SectionHeader("Drafts") }
                items(s.drafts) { d -> ListRow(title = d.title, subtitle = LogText.day(d.drafted), icon = OutisIcons.FileText, onClick = { ctx.openFeature("notes", d.path) }) }
            }
            if (s.gaps.isNotEmpty()) {
                item { SectionHeader("Missing for a write-up", count = s.gaps.size) }
                items(s.gaps) { g ->
                    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
                        Text(g.text, style = MaterialTheme.typography.bodyMedium)
                        if (g.day.isNotEmpty()) Muted(LogText.day(g.day))
                        if (!readOnly) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                            if (g.kind == "photo") GhostButton("Add photo", { picker.launch("image/*") }, icon = OutisIcons.Image, small = true, enabled = sent == null)
                            else GhostButton("Answer", { answering = g }, small = true)
                            GhostButton("Skip", { run { api.skip(pid, g.key) } }, small = true)
                        }
                    }
                }
            }
            item { SectionHeader("Why") }
            item { Column(Modifier.padding(horizontal = Space.gutter)) { if (s.why.isEmpty()) Muted("Not written yet.") else MarkdownText(s.why) } }
            s.parts().forEach { (title, rows, none) -> part(title, rows, none, api, s.project.id, readOnly) { at = it } }
            item { SectionHeader("Best photos" + if (s.photoTotal > s.photos.size) " (${s.photos.size} of ${s.photoTotal})" else "") }
            item {
                Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    if (s.photos.isEmpty()) Muted("No photos in its album yet.") else LogPhotos(api.api, s.photos)
                    if (!readOnly) GhostButton(if (sent == null) "Add photos" else "Adding…", { picker.launch("image/*") }, icon = OutisIcons.Image, small = true, enabled = sent == null)
                }
            }
        }
    }
    }
    EntryActions(at, { at = it }, api, projects, scope, snack, { load.reload(quiet = true) }, onOpenChat)
    answering?.let { g ->
        NameDialog("Answer", text = g.text, maxLength = 500, minLines = 3, onDismiss = { answering = null }) { text -> answering = null; run { api.answer(pid, g.key, text) } }
    }
}

@Composable
private fun Muted(text: String) = Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)

private fun LazyListScope.part(title: String, rows: List<LogEntry>, none: String, api: ProjectViewsApi, pid: String, readOnly: Boolean, onMenu: (EntryAt) -> Unit) {
    item(key = title) { SectionHeader(title) }
    if (rows.isEmpty()) item { Column(Modifier.padding(horizontal = Space.gutter)) { Muted(none) } }
    items(rows) { e ->
        LogRow(api.api, e, LogText.meta(e, e.fromName.takeIf { e.from != pid }.orEmpty()),
            onMenu = if (readOnly || e.line.isEmpty()) null else ({ onMenu(EntryAt(e.from.ifEmpty { pid }, e)) }))
    }
}
