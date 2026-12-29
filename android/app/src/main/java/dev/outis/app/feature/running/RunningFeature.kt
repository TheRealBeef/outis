package dev.outis.app.feature.running

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.AppSpecs
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.WebStopgapScreen
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadBox
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PollQuietly
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.feature.automations.ActivityList
import dev.outis.app.feature.automations.AutoNav
import dev.outis.app.feature.automations.AutoScreen
import dev.outis.app.feature.automations.AutomationsApi
import dev.outis.app.feature.automations.RunScreen
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.status.StatusApi
import dev.outis.app.feature.status.StatusAction
import dev.outis.app.feature.status.StatusRecord
import dev.outis.app.feature.status.StatusText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Running (web static/js/running/index.js, registry `running`): live status records (`GET /api/status`) grouped by
 * project, chat and kind, and the Activity tab (automations/Activity.kt). `ctx.arg` `activity` opens Activity.
 */
val runningFeature = FeatureEntry(
    key = DeepLinks.RUNNING,
    label = "Running",
    icon = OutisIcons.Running,
    content = { ctx -> RunningRoot(ctx) },
)

/** Screens over the tabs: an Activity run and its web report. */
private sealed interface RunScreenRef {
    data class Run(val runId: String) : RunScreenRef
    data class Web(val title: String, val path: String) : RunScreenRef
}

@Composable
private fun RunningRoot(ctx: FeatureContext) {
    val autoApi = remember { AutomationsApi(ctx.container.api) }
    val stack = remember { mutableStateListOf<RunScreenRef>() }
    fun follow(href: String) {
        val known = dev.outis.app.feature.shell.Features.all.map { it.key }.toSet()
        when (val l = DeepLinks.parse(href, known)) {
            is DeepLink.Chat -> ctx.openChat(l.sessionId)
            is DeepLink.Feature -> ctx.openFeature(l.key, l.arg)
            null -> Unit
        }
    }
    val nav = remember(ctx) {
        object : AutoNav {
            override val appScope get() = ctx.container.appScope
            override fun push(s: AutoScreen) {
                when (s) {
                    is AutoScreen.Run -> stack.add(RunScreenRef.Run(s.runId))
                    is AutoScreen.Web -> stack.add(RunScreenRef.Web(s.title, s.path))
                    is AutoScreen.Detail -> ctx.openFeature("automations", s.id)
                    else -> ctx.openFeature("automations", null)
                }
            }
            override fun pop() { if (stack.isNotEmpty()) stack.removeAt(stack.lastIndex) else ctx.onBack?.invoke() }
            override fun replace(s: AutoScreen) { if (stack.isNotEmpty()) stack.removeAt(stack.lastIndex); push(s) }
            override fun openChat(sessionId: String) = ctx.openChat(sessionId)
            override fun openFeature(key: String, arg: String?) = ctx.openFeature(key, arg)
            override fun openLink(href: String) = follow(href)
        }
    }
    BackHandler(enabled = stack.isNotEmpty()) { nav.pop() }
    when (val s = stack.lastOrNull()) {
        null -> RunningHome(ctx, autoApi, nav, ::follow)
        is RunScreenRef.Run -> RunScreen(autoApi, s.runId, nav)
        is RunScreenRef.Web -> WebStopgapScreen(ctx.container, s.path, s.title) { nav.pop() }
    }
}

@Composable
private fun RunningHome(ctx: FeatureContext, autoApi: AutomationsApi, nav: AutoNav, follow: (String) -> Unit) {
    val snackbar = remember { SnackbarHostState() }
    var tab by rememberSaveable(ctx.arg) { mutableStateOf(RunningLogic.tab(ctx.arg)) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            Column {
                OutisTopBar("Running", onBack = ctx.onBack, icon = OutisIcons.Running, divider = false)
                UnderlineTabs(RunningLogic.Tab.entries.map { TabItem(it.label) }, tab.ordinal, { tab = RunningLogic.Tab.entries[it] })
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            when (tab) {
                RunningLogic.Tab.RUNNING -> RunningList(ctx, snackbar, follow)
                RunningLogic.Tab.ACTIVITY -> ActivityList(autoApi, nav, snackbar)
            }
        }
    }
}

private class RunningData(val records: List<StatusRecord>, val projects: Map<String, String>)

@Composable
private fun RunningList(ctx: FeatureContext, snackbar: SnackbarHostState, follow: (String) -> Unit) {
    val api = remember { StatusApi(ctx.container.api) }
    val projectsApi = remember { dev.outis.app.feature.projects.ProjectsApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    val load = rememberLoad {
        val records = api.all()
        val names = if (records.any { !it.projectId.isNullOrBlank() }) {
            attempt { projectsApi.list("active").projects.associate { it.id to it.name } }.getOrDefault(emptyMap())
        } else emptyMap()
        RunningData(records, names)
    }
    val spec = AppSpecs.current.status
    OnLive(spec.pingArea.ifBlank { "status" }) { load.nudge() }
    load.PollQuietly(everyMs = { (spec.backstopSeconds.takeIf { it > 0 } ?: 30) * 1000L })
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { delay(1000); now = System.currentTimeMillis() } }

    fun act(rec: StatusRecord, a: StatusAction) {
        if (a.follows) { RunningLogic.target(rec)?.let(follow); return }
        scope.launch {
            try { api.act(rec, a.kind) } catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar(e.userText("Not done")) }
            load.reload(quiet = true)
        }
    }

    LoadBox(load.state, load.refreshing, { load.refresh() },
        emptyText = "Nothing is running. Chats, helpers, goals, research and automations show here while they work.",
        isEmpty = { it.records.isEmpty() }) { data ->
        val groups = RunningLogic.group(data.records, data.projects)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = Space.sm, bottom = Space.xl)) {
            groups.forEach { g ->
                item(key = g.key) {
                    CardGroup(g.title, count = (g.items.size + g.chats.sumOf { it.items.size }).takeIf { it > 0 },
                        action = if (g.href != null) ({ LinkButton("Open", onClick = { follow(g.href) }) }) else null) {
                        val heads = listOf(g.title)
                        g.items.forEachIndexed { i, rec ->
                            RecordRow(rec, now, named = RunningLogic.named(rec, false, heads), divider = i < g.items.lastIndex || g.chats.isNotEmpty(), onAct = ::act, follow = follow)
                        }
                        g.chats.forEachIndexed { ci, c ->
                            ListRow(c.title, icon = OutisIcons.Chat, chevron = true, divider = true, onClick = { follow(c.href) })
                            c.items.forEachIndexed { i, rec ->
                                RecordRow(rec, now, named = RunningLogic.named(rec, true, listOf(g.title, c.title)),
                                    divider = i < c.items.lastIndex || ci < g.chats.lastIndex, onAct = ::act, follow = follow)
                            }
                        }
                    }
                }
            }
        }
    }
}

private const val BADGE_BESIDE = 20

/** One record: its title (unless the heading names it), steps · clock · progress, the state badge and its actions. */
@Composable
private fun RecordRow(rec: StatusRecord, now: Long, named: Boolean, divider: Boolean, onAct: (StatusRecord, StatusAction) -> Unit, follow: (String) -> Unit) {
    val meta = StatusText.meta(rec, now, detail = true).ifBlank { null }
    // a long state or two actions stand under the row
    val wide = rec.actions.size > 1 || rec.text().length > BADGE_BESIDE
    @Composable fun State() {
        Badge(rec.text(), tone = StatusText.tone(rec.state))
        rec.actions.forEach { a -> LinkButton(a.text(), onClick = { onAct(rec, a) }, danger = a.kind == "stop") }
    }
    ListRow(
        if (named) rec.text() else rec.title.ifBlank { RunningLogic.kindName(rec.kind) },
        subtitle = if (named) meta else listOfNotNull(RunningLogic.kindName(rec.kind), meta).joinToString(" · "),
        subtitleLines = 2,
        trailing = if (wide) null else ({ State() }),
        divider = divider && !wide,
        onClick = RunningLogic.target(rec)?.let { h -> { follow(h) } },
    )
    if (wide) {
        Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) { State() }
        if (divider) OutisDivider()
    }
}
