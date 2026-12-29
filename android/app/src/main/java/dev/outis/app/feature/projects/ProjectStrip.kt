package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.platform.events.LiveEvents
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.FoldLine
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.shell.FeatureNav
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.serialization.Serializable

/** The project a chat is in. */
@Serializable
data class ChatProject(val id: String = "", val name: String = "", val kind: String = "")

/** `GET /api/projects/by-session/{sid}`. */
@Serializable
data class BySession(val project: ChatProject? = null)

/** Live `project` events (pure parts). */
object ProjectEvents {
    const val DEBOUNCE_MS = 300L

    /** `what` values that change the chat list's project groups. */
    fun touchesList(what: String): Boolean = what in setOf("", "run", "chats", "project")
}

class StripApi(private val api: OutisApi) {
    suspend fun project(sid: String): ChatProject? =
        api.get("/api/projects/by-session/${sid.encodeURLPathPart()}").decode(BySession.serializer()).project
}

/** The walk fold of the strip, one choice for every chat (open at first). */
private const val FOLD_KEY = "strip_walk"

/**
 * Project strip under the chat header (web static/js/projects/strip.js): the project; in the chat of a review or
 * Restructure its state, main action and Stop, and the walk. [refreshKey] changes (turn ended) re-read it.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ProjectStrip(container: AppContainer, sessionId: String?, refreshKey: Any?, toast: (String) -> Unit, modifier: Modifier = Modifier) {
    if (sessionId.isNullOrBlank()) return
    val api = remember { StripApi(container.api) }
    val runs = remember { RunApi(container.api) }
    var project by remember(sessionId) { mutableStateOf<ChatProject?>(null) }
    var run by remember(sessionId) { mutableStateOf<GuidedRun?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    fun got(v: RunView) { run = v.run?.takeIf { it.sessionId == sessionId }; RunChats.put(sessionId, run) }
    LaunchedEffect(sessionId, refreshKey, reload) {
        attempt { api.project(sessionId) }.onSuccess { p ->
            project = p
            if (p == null || p.kind !in RUN_KINDS) got(RunView()) else attempt { runs.get(p.id) }.onSuccess(::got)
        }
    }
    val pid = project?.id
    LaunchedEffect(sessionId, pid) {
        if (pid.isNullOrBlank()) return@LaunchedEffect
        LiveEvents.projects.collectLatest { e -> if (e.projectId == pid) { delay(ProjectEvents.DEBOUNCE_MS); reload++ } }
    }
    val p = project ?: return
    val open: (String) -> Unit = { tab -> FeatureNav.requests.tryEmit("projects" to "${p.id}/$tab") }
    Column(modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        val r = run
        FlowRow(verticalArrangement = Arrangement.Center, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            LinkButton(p.name.ifBlank { "Project" }, onClick = { open("overview") })
            if (r != null) {
                val muted = MaterialTheme.colorScheme.muted
                Icon(OutisIcons.ChevronRight, null, Modifier.align(Alignment.CenterVertically).size(14.dp), tint = muted)
                Text(RunText.title(r.projectKind), Modifier.align(Alignment.CenterVertically), style = MaterialTheme.typography.bodySmall, color = muted)
            }
        }
        if (r != null) {
            RunControlBar(runs, p.id, r, onChanged = { got(it); reload++ }, onOpen = open, toast = toast)
            if (r.reviewSlice != null && r.isActive && r.phase == "working") StripWalk(container.api, p.id, r, toast, open, ::got)
        }
    }
}

/** The walk of a review at work: progress, the page now, Back / Skip / Next, fixes waiting on other pages. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StripWalk(http: OutisApi, pid: String, run: GuidedRun, toast: (String) -> Unit, open: (String) -> Unit, got: (RunView) -> Unit) {
    val api = remember { WalkApi(http) }
    val scope = rememberCoroutineScope()
    val context = androidx.compose.ui.platform.LocalContext.current
    val folds = remember(context) { context.applicationContext.getSharedPreferences("outis_project_folds", android.content.Context.MODE_PRIVATE) }
    var shown by remember { mutableStateOf(folds.getBoolean(FOLD_KEY, true)) }
    var busy by remember { mutableStateOf(false) }
    val w = run.reviewWalk
    val noun = WalkText.nounOf(run)
    val small = MaterialTheme.typography.bodySmall
    val muted = MaterialTheme.colorScheme.muted
    fun go(what: String) {
        if (busy) return
        busy = true
        scope.runAction({ toast(it) }, always = { busy = false }) { got(api.move(pid, what, at = w?.current?.path)) }
    }
    FoldLine("Review · " + if (w?.started == true) WalkText.tabLine(w) else "Walk through the ${WalkText.plural(noun)}", shown,
        { shown = !shown; folds.edit().putBoolean(FOLD_KEY, shown).apply() }, style = small, color = muted, maxLines = 2)
    if (!shown) return
    if (w?.started != true) PrimaryButton("Start the walk", { go("start") }, small = true, enabled = !busy)
    else {
        LinearProgressIndicator(progress = { WalkText.progress(w.counts) }, modifier = Modifier.fillMaxWidth())
        w.current?.takeIf { !w.done }?.let { cur ->
            val note = cur.item?.page ?: cur.path
            NowLine("Now: " + (cur.item?.label?.ifEmpty { null } ?: WalkText.name(cur.path, cur.label)), if (note.isEmpty()) null else ({ FeatureNav.requests.tryEmit("notes" to note); Unit }))
        }
        if (!w.done) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Back", { go("back") }, small = true, enabled = !busy)
            GhostButton("Skip", { go("skip") }, small = true, enabled = !busy)
            PrimaryButton("Next", { go("next") }, small = true, enabled = !busy)
        }
        val fixes = w.ripples.size
        if (fixes > 0) Text("$fixes fix${if (fixes == 1) "" else "es"} to check on other ${WalkText.plural(noun)}", style = small, color = muted)
    }
    LinkButton("Review tab", onClick = { open("review") })
}

@Composable
private fun NowLine(text: String, onClick: (() -> Unit)?) {
    if (onClick != null) LinkButton(text, onClick = onClick) else Text(text, style = MaterialTheme.typography.bodySmall)
}
