package dev.outis.app.feature.research

import androidx.compose.ui.graphics.vector.ImageVector
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry

val researchFeature = FeatureEntry(
    key = "research",
    label = "Research",
    icon = ResearchIcons.Research,
    content = { ctx -> ResearchScreen(ctx) },
)

object ResearchIcons {
    /** The web's research (microscope) icon, static/js/research/panel.js:407. */
    val Research: ImageVector get() = OutisIcons.Research
    val Pin: ImageVector get() = OutisIcons.Pin
}

/**
 * Where `ctx.arg` points. Topic (project) ids are `rp-` + 16 hex (src/research/store.py:49,314);
 * `topic:<id>` forces a topic. Anything else is a run / research session id (`rr-` + 12 hex for
 * topic runs, src/research/pipeline.py:157; `rp-` + 12 hex for panel runs, src/research/routes.py:631;
 * chat research uses the chat's id); `run:<id>` forces a run.
 */
sealed interface ResearchRoute {
    data object Home : ResearchRoute
    data class Run(val id: String) : ResearchRoute
    data class Topic(val id: String) : ResearchRoute
    data class Report(val id: String, val title: String) : ResearchRoute
    /** A topic draft's document as the finished report page (`/api/document/{id}/visual-report`). */
    data class DraftReport(val docId: String, val title: String) : ResearchRoute
    /** "New (guided)" (resources/wizards/defs/research_project.json). */
    data object Wizard : ResearchRoute

    fun encode(): String = when (this) {
        Home -> "home"
        is Run -> "run:$id"
        is Topic -> "topic:$id"
        is Report -> "report:$id:$title"
        is DraftReport -> "draftreport:$docId:$title"
        Wizard -> "wizard"
    }

    companion object {
        private val TOPIC_ID = Regex("^rp-[0-9a-f]{16}$")

        fun decode(s: String): ResearchRoute = when {
            s == "home" || s.isBlank() -> Home
            s == "wizard" -> Wizard
            s.startsWith("run:") -> Run(s.removePrefix("run:"))
            s.startsWith("topic:") -> Topic(s.removePrefix("topic:"))
            s.startsWith("draftreport:") -> s.removePrefix("draftreport:").split(":", limit = 2).let { DraftReport(it[0], it.getOrElse(1) { "Report" }) }
            s.startsWith("report:") -> s.removePrefix("report:").split(":", limit = 2).let { Report(it[0], it.getOrElse(1) { "Report" }) }
            else -> Home
        }

        /** Maps a feature arg (deep link / openFeature) to a route. */
        fun fromArg(arg: String?): ResearchRoute {
            val a = arg?.trim().orEmpty()
            return when {
                a.isEmpty() -> Home
                a.startsWith("topic:") || a.startsWith("run:") -> decode(a)
                TOPIC_ID.matches(a) -> Topic(a)
                else -> Run(a)
            }
        }
    }
}

@Composable
private fun ResearchScreen(ctx: FeatureContext) {
    val rapi = remember { ResearchApi(ctx.container.api) }
    var stackText by rememberSaveable { mutableStateOf(listOf("home", ResearchRoute.fromArg(ctx.arg).encode()).distinct().joinToString("\n")) }
    val stack = stackText.split("\n").map(ResearchRoute::decode)
    val route = stack.last()
    fun push(r: ResearchRoute) { stackText = (stack + r).joinToString("\n") { it.encode() } }
    fun pop() { if (stack.size > 1) stackText = stack.dropLast(1).joinToString("\n") { it.encode() } else ctx.onBack?.invoke() }
    BackHandler(enabled = stack.size > 1) { pop() }

    when (route) {
        ResearchRoute.Home -> ResearchHome(ctx, rapi, onOpen = ::push)
        is ResearchRoute.Run -> RunDetail(ctx, rapi, route.id, onBack = ::pop, onOpen = ::push)
        is ResearchRoute.Topic -> TopicDetail(ctx, rapi, route.id, onBack = ::pop, onOpen = ::push)
        is ResearchRoute.Report -> VisualReportScreen(ctx, route.id, route.title, onBack = ::pop)
        is ResearchRoute.DraftReport -> VisualReportScreen(ctx, route.docId, route.title, onBack = ::pop) { it.draftReportHtml(route.docId) }
        ResearchRoute.Wizard -> ResearchWizard(ctx, rapi, onBack = ::pop, onStarted = { id -> stackText = (stack.dropLast(1) + ResearchRoute.Topic(id)).joinToString("\n") { it.encode() } })
    }
}

@Composable
private fun ResearchHome(ctx: FeatureContext, rapi: ResearchApi, onOpen: (ResearchRoute) -> Unit) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val snackbar = remember { SnackbarHostState() }
    ResearchTabRequest.pending?.let { LaunchedEffect(it) { ResearchTabRequest.consume()?.let { t -> tab = t } } }
    Scaffold(
        topBar = { OutisTopBar("Research", onBack = ctx.onBack, icon = ResearchIcons.Research) },
        snackbarHost = { OutisSnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            UnderlineTabs(listOf(TabItem("New"), TabItem("Topics"), TabItem("Runs")), selected = tab, onSelect = { tab = it })
            Box(Modifier.fillMaxSize()) {
                when (tab) {
                    0 -> NewResearchTab(ctx, rapi, snackbar, onStarted = { id -> onOpen(ResearchRoute.Topic(id)) }, onGuided = { onOpen(ResearchRoute.Wizard) })
                    1 -> TopicsTab(ctx, rapi, snackbar, onOpen = { onOpen(ResearchRoute.Topic(it)) })
                    else -> RunsTab(ctx, rapi, snackbar, onOpen = onOpen)
                }
            }
        }
    }
}
