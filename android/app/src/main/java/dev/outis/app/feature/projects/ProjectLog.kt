package dev.outis.app.feature.projects

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.EuDatePicker
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.ServerImage
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadState
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.rememberEuDatePickerState
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.workspace.SheetAction
import kotlinx.coroutines.CoroutineScope
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.add
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import java.time.LocalDate


@Serializable
data class LogPhoto(val url: String = "", val title: String = "", val day: String = "")

@Serializable
data class TopicRef(val id: String = "", val name: String = "")

/** An entry (src/projects/log_book.py `parse`); [from], [fromName], [suggested]: ideas; [project]: weekly review. */
@Serializable
data class LogEntry(val line: String = "", val key: String = "", val day: String = "", val kind: String = "", val look: String = "note",
                    val text: String = "", val raw: String = "", val chat: String = "", val photos: List<LogPhoto> = emptyList(),
                    val from: String = "", @SerialName("from_name") val fromName: String = "",
                    val suggested: TopicRef? = null, val project: TopicRef? = null)

@Serializable
data class LogChanged(@SerialName("project_id") val projectId: String = "", val line: String = "", val undo: JsonObject = JsonObject(emptyMap()))

object LogText {
    private val LOOKS = mapOf("progress" to "Progress", "decision" to "Decision", "failed" to "Didn't work", "tried" to "Tried", "idea" to "Idea", "photo" to "Photos")
    /** Server clips an entry here (src/constants.py PROJECT_LOG_LINE_CHARS). */
    const val LINE_MAX = 600
    val KINDS = listOf("" to "Note", "Progress" to "Progress", "Decision" to "Decision", "Problem" to "Didn't work", "Tried" to "Tried", "Idea" to "Idea")

    fun word(e: LogEntry): String = LOOKS[e.look] ?: e.kind.ifEmpty { "Note" }
    fun date(day: String): LocalDate? = dev.outis.app.core.ui.attempt { LocalDate.parse(day) }.getOrNull()
    fun day(day: String): String = date(day)?.let { DateText.shortDate(it) }.orEmpty()
    fun meta(e: LogEntry, vararg where: String): String = (where.toList() + word(e) + day(e.day)).filter { it.isNotBlank() }.joinToString(" · ")

    /** PATCH body: only what changed; null = nothing did. */
    fun fix(e: LogEntry, text: String, kind: String, day: String): JsonObject? = buildJsonObject {
        val was = e.raw.ifEmpty { e.text }
        put("line", e.line)
        if (text.trim() != was) put("text", text.trim())
        if (kind != e.kind) put("kind", kind)
        if (day.isNotEmpty() && day != e.day) put("day", day)
    }.takeIf { it.size > 1 }
}

class ProjectViewsApi(val api: OutisApi) {
    private fun body(vararg kv: Pair<String, String?>) = buildJsonObject { kv.forEach { (k, v) -> if (v == null) put(k, JsonNull) else put(k, v) } }

    suspend fun change(pid: String, body: JsonObject): LogChanged = api.patchJson("/api/projects/$pid/log", body).decode(LogChanged.serializer())
    suspend fun undo(u: JsonObject) { api.postJson("/api/projects/log/undo", u) }
    suspend fun timeline(back: Int): TimelineView = api.get("/api/projects/timeline", mapOf("back" to back)).decode(TimelineView.serializer())
    suspend fun ideas(): IdeasView = api.get("/api/projects/ideas").decode(IdeasView.serializer())
    suspend fun addIdea(text: String) { api.postJson("/api/projects/ideas", body("text" to text)) }
    /** [topic]: an id, a new name, or "" (out of its topic). */
    suspend fun place(from: String, key: String, topic: String) { api.postJson("/api/projects/ideas/place", body("from" to from, "key" to key, "topic" to topic)) }
    suspend fun suggest() { api.postJson("/api/projects/ideas/suggest", JsonObject(emptyMap())) }
    /** [key]: only that idea; null = all of the topic's. */
    suspend fun makeProject(topic: String, name: String, key: String? = null): TopicRef =
        api.postJson("/api/projects/ideas/$topic/project", buildJsonObject { put("name", name); if (key != null) putJsonArray("keys") { add(key) } }).decode(TopicRef.serializer())
    suspend fun weekly(): WeeklyView = api.get("/api/projects/weekly").decode(WeeklyView.serializer())
    suspend fun weeklyDone(at: String? = null): WeeklyDone =
        api.postJson("/api/projects/weekly/done", if (at == null) JsonObject(emptyMap()) else body("at" to at)).decode(WeeklyDone.serializer())
    suspend fun keep(pid: String, on: Boolean) { api.postJson("/api/projects/$pid/keep", buildJsonObject { put("on", on) }) }
    suspend fun stage(pid: String, stage: String) { api.patchJson("/api/projects/$pid", body("stage" to stage)) }
    suspend fun story(pid: String): StoryView = api.get("/api/projects/$pid/story").decode(StoryView.serializer())
    suspend fun answer(pid: String, key: String, text: String) { api.postJson("/api/projects/$pid/story/gap", body("key" to key, "text" to text)) }
    suspend fun skip(pid: String, key: String) { api.postJson("/api/projects/$pid/story/gap", buildJsonObject { put("key", key); put("skip", true) }) }
    suspend fun draft(pid: String) { api.postJson("/api/projects/$pid/story/draft", JsonObject(emptyMap())) }
}

/** The mark of an entry's kind: same shapes as the web's. */
@Composable
internal fun LogMark(look: String, modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    val ink = if (look == "progress") c.accent else c.muted
    Canvas(modifier.size(12.dp)) {
        val u = size.width / 12
        val line = Stroke(1.6f * u)
        fun path(vararg p: Pair<Float, Float>) = Path().apply { p.forEachIndexed { i, (x, y) -> if (i == 0) moveTo(x * u, y * u) else lineTo(x * u, y * u) }; close() }
        when (look) {
            "progress" -> drawCircle(ink, 4.5f * u)
            "decision" -> drawPath(path(6f to 1f, 11f to 6f, 6f to 11f, 1f to 6f), ink)
            "failed" -> { drawLine(ink, Offset(2 * u, 2 * u), Offset(10 * u, 10 * u), 2 * u); drawLine(ink, Offset(10 * u, 2 * u), Offset(2 * u, 10 * u), 2 * u) }
            "tried" -> drawCircle(ink, 4 * u, style = line)
            "idea" -> drawPath(path(6f to 1.2f, 11f to 10.4f, 1f to 10.4f), ink, style = line)
            "photo" -> drawRect(ink, Offset(1.5f * u, 1.5f * u), Size(9 * u, 9 * u), style = line)
            else -> drawCircle(ink, 2 * u)
        }
    }
}

@Composable
internal fun LogPhotos(api: OutisApi, photos: List<LogPhoto>) {
    if (photos.isNotEmpty()) LazyRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        items(photos) { p -> ServerImage(api, p.url, p.title.ifEmpty { "Photo" }, Modifier.size(64.dp).clip(OutisShapes.control), ContentScale.Crop) }
    }
}

/** One entry: mark, words, [meta]; [onMenu] = its actions. */
@Composable
internal fun LogRow(api: OutisApi, e: LogEntry, meta: String, onClick: (() -> Unit)? = null, onMenu: (() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
        .padding(start = Space.gutter, top = Space.xs, bottom = Space.xs, end = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        LogMark(e.look, Modifier.padding(top = Space.xs))
        Column(Modifier.weight(1f)) {
            Text(e.text, style = MaterialTheme.typography.bodyMedium)
            Text(meta, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            LogPhotos(api, e.photos)
        }
        if (onMenu != null) OutisIconButton(OutisIcons.Ellipsis, contentDescription = "Entry actions", onClick = onMenu)
    }
}

/** Projects an entry can move to: active, no idea topics. */
@Composable
internal fun rememberMoveTargets(api: OutisApi): LoadState<List<TopicRef>> = rememberLoad(Unit) {
    ProjectsApi(api).list("active").projects.filter { it.nav.topic.isEmpty() }.map { TopicRef(it.id, it.name) }
}

/** Pick one of [rows] by name (null = not read yet, or [error] with [onRetry]); [fresh]: words for making a new one from the search text (its ref has no id). */
@Composable
internal fun PickSheet(title: String, rows: List<TopicRef>?, onDismiss: () -> Unit, fresh: String = "", error: String? = null, onRetry: () -> Unit = {}, onPick: (TopicRef) -> Unit) {
    var q by remember { mutableStateOf("") }
    OutisSheet(onDismiss, title = title) {
        SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), placeholder = if (fresh.isEmpty()) "Search" else "Search, or name a new one")
        val name = q.trim()
        if (rows == null) { if (error != null) ErrorState(error, onRetry) else LoadingState(); return@OutisSheet }
        val hits = rows.filter { it.name.contains(name, ignoreCase = true) }
        hits.forEach { r -> ListRow(title = r.name, onClick = { onPick(r) }) }
        if (hits.isEmpty() && (fresh.isEmpty() || name.isEmpty())) EmptyState(if (fresh.isEmpty()) "Nothing matches." else "Type a name.")
        if (fresh.isNotEmpty() && name.isNotEmpty() && rows.none { it.name.equals(name, ignoreCase = true) })
            ListRow(title = "$fresh \"$name\"", icon = OutisIcons.Plus, onClick = { onPick(TopicRef("", name)) })
    }
}

/** What is open for an entry of project [pid]: its actions, then Fix or the project to move it to. */
internal data class EntryAt(val pid: String, val entry: LogEntry, val step: String = "menu")

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun EntryActions(at: EntryAt?, set: (EntryAt?) -> Unit, api: ProjectViewsApi, projects: LoadState<List<TopicRef>>, scope: CoroutineScope, snack: SnackbarHostState,
                          onChanged: () -> Unit, onOpenChat: (String) -> Unit, onOpenProject: ((String) -> Unit)? = null) {
    val (pid, e, step) = at ?: return
    fun send(body: JsonObject, said: String) {
        set(null)
        scope.runAction({ snack.showSnackbar(it) }, always = onChanged) {
            val out = api.change(pid, body)
            onChanged()
            snack.undoable(said) { api.undo(out.undo) }
        }
    }
    when (step) {
        "menu" -> OutisSheet({ set(null) }, title = e.text) {
            if (e.line.isNotEmpty()) {
                SheetAction(OutisIcons.Edit, "Fix…") { set(at.copy(step = "fix")) }
                SheetAction(OutisIcons.FolderInput, "Wrong project…") { set(at.copy(step = "move")) }
            }
            if (e.chat.isNotEmpty()) SheetAction(OutisIcons.MessageSquare, "Open its chat") { set(null); onOpenChat(e.chat) }
            if (onOpenProject != null) SheetAction(OutisIcons.Projects, "Open the project") { set(null); onOpenProject(pid) }
            if (e.line.isNotEmpty()) SheetAction(OutisIcons.Trash2, "Remove from the Log", danger = true) {
                send(buildJsonObject { put("line", e.line); put("remove", true) }, "Log entry removed")
            }
        }
        "move" -> {
            LaunchedEffect(Unit) { projects.nudge() }
            PickSheet("Which project does it belong to?", projects.data?.filter { it.id != pid }, { set(null) },
                error = projects.error?.let { "Couldn't load the projects. $it" }, onRetry = { projects.reload() }) { to ->
                send(buildJsonObject { put("line", e.line); put("to", to.id) }, "Moved to ${to.name}")
            }
        }
        else -> {
            var text by remember(e) { mutableStateOf(e.raw.ifEmpty { e.text }) }
            var kind by remember(e) { mutableStateOf(e.kind) }
            var day by remember(e) { mutableStateOf(e.day) }
            var picking by remember { mutableStateOf(false) }
            OutisSheet({ set(null) }, title = "Fix the Log entry") {
                Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(text, { if (it.length <= LogText.LINE_MAX || it.length < text.length) text = it }, Modifier.fillMaxWidth(), label = "What happened", singleLine = false, minLines = 3)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        val kinds = if (LogText.KINDS.any { it.first == e.kind }) LogText.KINDS else listOf(e.kind to e.kind) + LogText.KINDS
                        kinds.forEach { (k, w) -> Pill(w, selected = k == kind, onClick = { kind = k }) }
                    }
                    GhostButton(LogText.day(day).ifEmpty { "Day" }, { picking = true }, icon = OutisIcons.CalendarDays, small = true)
                    PrimaryButton("Save", { LogText.fix(e, text, kind, day)?.let { send(it, "Log entry changed") } ?: set(null) }, enabled = text.isNotBlank())
                }
            }
            if (picking) {
                val st = rememberEuDatePickerState(LogText.date(day))
                OutisDialog({ picking = false }, null, confirmButton = {
                    LinkButton("OK", { st.selectedDateMillis?.let { day = DateText.pickerDay(it).toString() }; picking = false })
                }, dismissButton = { LinkButton("Cancel", { picking = false }) }, text = { EuDatePicker(st, plain = true) })
            }
        }
    }
}
