package dev.outis.app.feature.chat.drawer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.network.userText
import dev.outis.app.core.network.s
import dev.outis.app.core.network.i
import dev.outis.app.core.network.b
import dev.outis.app.core.network.o
import dev.outis.app.core.network.a
import dev.outis.app.core.network.obj
import dev.outis.app.core.ui.components.InlineSpinner
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import dev.outis.app.core.ui.components.LoadState
import dev.outis.app.core.ui.components.rememberLoad
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.platform.events.LiveEvents
import dev.outis.app.feature.chat.cards.PlanAddedItems
import dev.outis.app.feature.chat.cards.PlanCalls
import dev.outis.app.feature.chat.cards.PlanNotesList
import dev.outis.app.feature.chat.cards.PlanRisks
import dev.outis.app.feature.chat.cards.PlanSteps
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.filter
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

enum class DrawerTab(val label: String) { PLAN("Plan"), LOOKOUT("Lookout"), BACKGROUND("Background"), GOAL("Goal") }

/**
 * The chat's right drawer (design §4.6-4.8): Plan, Lookout, Background and Goal tabs. Everything shown is
 * the server's row; actions call the server and reload. Plan editing opens the plan's page editor via
 * [onOpenFeature] (or the web when the host gave none); there are no approvals in this panel.
 */
@Composable
fun ChatDrawer(
    sessionId: String?,
    api: OutisApi,
    snackbar: SnackbarHostState,
    onOpenFeature: ((String, String?) -> Unit)?,
    onOpenWeb: (String) -> Unit,
    onOpenHelper: (String) -> Unit,
    modifier: Modifier = Modifier,
    tab: DrawerTab = DrawerTab.PLAN,
    onTab: (DrawerTab) -> Unit = {},
    /** On screen now: the phone drawer is open, or the tablet pane is shown. Polling runs only then. */
    visible: Boolean = true,
    /** This chat's turn streams (the plan's "Running" line). */
    running: Boolean = false,
    onOpenChat: (String?) -> Unit = {},
    /** The chat's card actions: a waiting plan change is answered right in the Plan tab (plans/view.js planChangeBlock). */
    cards: dev.outis.app.feature.chat.cards.CardActions? = null,
    /** "Show card" of a proposed plan: scroll the chat to its card (plans/view.js:257). */
    onShowCard: (String) -> Unit = {},
    /** Lookout's "Send to chat...": another chat as the target (lookout/index.js:191 sendToChat). */
    onPickChat: ((onPicked: (String?) -> Unit) -> Unit)? = null,
) = androidx.compose.runtime.CompositionLocalProvider(LocalDrawerActive provides visible) {
    val dapi = remember(api) { DrawerApi(api) }
    Column(modifier.fillMaxSize()) {
        UnderlineTabs(DrawerTab.entries.map { TabItem(it.label) }, tab.ordinal, { onTab(DrawerTab.entries[it]) })
        if (sessionId == null) {
            EmptyState("Nothing here yet", body = "Send a message first; this chat has nothing here yet.")
            return@Column
        }
        when (tab) {
            DrawerTab.PLAN -> PlanTab(sessionId, dapi, api, snackbar, running, onOpenFeature, onOpenWeb, cards, onShowCard)
            DrawerTab.LOOKOUT -> LookoutTab(sessionId, dapi, snackbar, onOpenFeature, onOpenChat, api)
            DrawerTab.BACKGROUND -> BackgroundTab(sessionId, dapi, snackbar, onOpenHelper, onOpenChat)
            DrawerTab.GOAL -> GoalTab(sessionId, dapi, snackbar, api)
        }
    }
}

/**
 * Goal tab (chat/autonomy.js `_renderGoalPanel`): the active goal's state, text, progress / turns, what remains and
 * comes next, the checker's "Not met yet" reason; Resume when a restart paused it, Stop ends it (the running turn too).
 */
@Composable
private fun GoalTab(sid: String, d: DrawerApi, snackbar: SnackbarHostState, api: OutisApi) {
    val leadApi = remember(api) { dev.outis.app.feature.projects.LeadApi(api) }
    val l = rememberLoader("goal-$sid", chatId = sid) { d.autonomyChat(sid) }
    LaunchedEffect(sid) {
        HeaderFeed.updates.collect { u -> if (u.kind == HeaderFeed.AUTONOMY && u.sid == sid) l.data = u.body }
    }
    LoaderBox(l) {
        val g = dev.outis.app.feature.chat.GoalView.from(l.data)
        val pr = dev.outis.app.feature.projects.ProjectRun.from(l.data)
        val prControl: (@Composable () -> Unit)? = pr?.control?.let { c ->
            {
                dev.outis.app.feature.projects.RunControlBar(leadApi, pr.projectId, pr.runId, c, pr.limits, pr.limitCaps,
                    onChanged = { l.refresh() },
                    onOpen = { tab -> dev.outis.app.feature.shell.FeatureNav.requests.tryEmit("projects" to dev.outis.app.feature.projects.withRun("${pr.projectId}/${if (tab == "review") "review" else "overview"}", pr.runId)) },
                    toast = { m -> l.act { snackbar.showSnackbar(m) } },
                    modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
            }
        }
        if (g == null && prControl != null) {
            Column { prControl() }
            return@LoaderBox
        }
        if (g == null) {
            EmptyState("No goal in this chat", body = "Set the Plan control to Goal (or /goal <what to reach>): the chat keeps working turn after turn until a checker confirms it is met.")
            return@LoaderBox
        }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            if (prControl != null) item { prControl() }
            item {
                CardGroup(null) {
                    Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Goal", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                            Badge(g.detail, tone = if (g.paused) BadgeTone.Warn else BadgeTone.Accent)
                        }
                        if (g.text.isNotBlank()) Text(g.text, style = MaterialTheme.typography.bodyMedium)
                        if (g.lines.isNotBlank()) Text(g.lines, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                        if (g.remaining.isNotBlank()) Text("Remaining: ${g.remaining}", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                        if (g.next.isNotBlank()) Text("Next: ${g.next}", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    }
                }
            }
            item {
                Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (g.checker.isNotBlank()) {
                        Banner("Not met yet: ${g.checker}", tone = BannerTone.Warn)
                        Text("The checker read the agent\u2019s claim and found this missing; the goal continues.", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (g.paused && pr == null) PrimaryButton("Resume", small = true, onClick = {
                            l.act {
                                try { d.resumeChat(sid); snackbar.showSnackbar("Resumed: the goal continues") }
                                catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar("Not resumed: ${e.userText()}") }
                            }
                        })
                        DangerButton(if (pr != null) "Stop turn" else "Stop", small = true, icon = OutisIcons.Stop, onClick = {
                            l.act {
                                try { d.stopGoal(sid); snackbar.showSnackbar(if (pr != null) "Turn stopped" else "Goal stopped") }
                                catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar("Could not stop the goal: ${e.userText()}") }
                            }
                        })
                    }
                }
            }
        }
    }
}

/** A drawer tab's read ([LoadState]) plus the last failed action; [error] shows as a dismissible banner over data. */
private class Loader(private val load: LoadState<JsonObject>, private val scope: CoroutineScope) {
    var data: JsonObject?
        get() = load.data
        set(v) { load.data = v }
    val loading: Boolean get() = load.loading

    private var actionError by mutableStateOf<String?>(null)
    private var hiddenRead by mutableIntStateOf(-1)

    /** A failed action, else a failed read (blank when signed out) until dismissed. */
    val error: String?
        get() = actionError ?: load.error?.takeIf { it.isNotBlank() && hiddenRead != load.landed }

    fun dismiss() { actionError = null; hiddenRead = load.landed }

    fun refresh() = load.reload()

    /** Live event / poll: a quiet read that does not cancel one in flight ([LoadState.nudge]). */
    fun nudge() = load.nudge()

    fun act(block: suspend () -> Unit) {
        scope.launch {
            try {
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                actionError = e.userText("Failed")
            }
            refresh()
        }
    }
}

/** Whether the drawer is on screen (phone drawer open, or the tablet side pane); set by [ChatDrawer]. */
private val LocalDrawerActive = androidx.compose.runtime.compositionLocalOf { true }

/**
 * Loads once per [key]. While the drawer is on screen and the app resumed: refreshes on live events of
 * [chatId] (any chat when null), and polls every [pollMs] only while the events stream is down.
 */
@Composable
private fun rememberLoader(key: Any, pollMs: Long = 0, chatId: String? = null, load: suspend () -> JsonObject): Loader {
    val scope = rememberCoroutineScope()
    val l = androidx.compose.runtime.key(key) {
        val read = rememberLoad(errorText = { if (it is SignedOutException) "" else "Could not load: ${it.userText()}" }, fetch = load)
        remember { Loader(read, scope) }
    }
    val active = LocalDrawerActive.current
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(key, active) {
        if (!active) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.RESUMED) {
            kotlinx.coroutines.coroutineScope {
                launch {
                    kotlinx.coroutines.flow.merge(
                        kotlinx.coroutines.flow.merge(LiveEvents.sessions, LiveEvents.messages).filter { chatId == null || it.chat == chatId },
                        LiveEvents.areas.filter { chatId != null && dev.outis.app.core.platform.events.LiveRefresh.touchesChat(it, chatId) },
                    )
                        .conflate()
                        .collect {
                            delay(400)
                            l.nudge()
                        }
                }
                if (pollMs > 0) launch {
                    dev.outis.app.core.platform.events.pollWhileResumed(pollMs) {
                        if (!LiveEvents.streamUp) l.nudge()
                        true
                    }
                }
            }
        }
    }
    return l
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LoaderBox(l: Loader, content: @Composable () -> Unit) {
    PullToRefreshBox(isRefreshing = l.loading && l.data != null, onRefresh = l::refresh, modifier = Modifier.fillMaxSize()) {
        when {
            l.data == null && l.error != null -> ErrorState(l.error!!, l::refresh)
            l.data == null -> LoadingState()
            else -> Column(Modifier.fillMaxSize()) {
                l.error?.let { Banner(it, tone = BannerTone.Error, onDismiss = { l.dismiss() }, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) }
                content()
            }
        }
    }
}

// ── Plan ────────────────────────────────────────────────────────

/** The plan's status record in the autonomy snapshot (`statuses`, kind `plan`, this plan's id). */
internal fun planRecord(auto: JsonObject?, planId: String?): dev.outis.app.feature.status.StatusRecord? =
    dev.outis.app.feature.status.StatusText.find(dev.outis.app.feature.status.StatusRecord.list(auto?.get("statuses")), "plan", planId)

@Composable
private fun PlanTab(
    sid: String,
    d: DrawerApi,
    api: OutisApi,
    snackbar: SnackbarHostState,
    running: Boolean,
    onOpenFeature: ((String, String?) -> Unit)?,
    onOpenWeb: (String) -> Unit,
    cards: dev.outis.app.feature.chat.cards.CardActions? = null,
    onShowCard: (String) -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    val l = rememberLoader("plan-$sid", pollMs = 15_000, chatId = sid) {
        val plans = d.plans(sid)
        HeaderFeed.put(HeaderFeed.PLANS, sid, plans, android.os.SystemClock.elapsedRealtime())
        val auto = attempt { d.autonomyChat(sid) }.getOrNull()
        val planId = plans.o("current").s("id")
        val results = planId?.let { attempt { d.planResults(it) }.getOrNull() }
        JsonObject(plans + mapOf("_auto" to (auto ?: JsonObject(emptyMap())), "_results" to (results ?: JsonObject(emptyMap()))))
    }
    val active = LocalDrawerActive.current
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(sid, active) {
        if (!active) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.RESUMED) {
            dev.outis.app.core.platform.events.pollWhileResumed(30_000, tickFirst = true) {
                PlanCalls.watch(api, sid)
                true
            }
        }
    }
    var shownChanges by remember(sid) { mutableStateOf<JsonObject?>(null) }
    val current = l.data?.o("current")
    LaunchedEffect(current?.s("id"), current?.b("unseen"), active) {
        val p = current ?: return@LaunchedEffect
        if (!active || !p.b("unseen")) return@LaunchedEffect
        p.o("changes")?.let { shownChanges = it }
        delay(400)
        attempt { PlanCalls.seen(api, p.s("id")!!) }.getOrNull()?.o("plan")?.let { np ->
            l.data = l.data?.let { JsonObject(it + ("current" to np)) }
        }
    }
    LoaderBox(l) {
        val data = l.data!!
        val plan = data.o("current")
        if (plan == null) {
            EmptyState("No plan in this chat", body = "Turn on Plan in the composer to have the agent propose one.", icon = PlanTabIcon)
            return@LoaderBox
        }
        val planId = plan.s("id").orEmpty()
        val auto = data.o("_auto")
        val steps = plan.a("steps").mapNotNull { it.obj() }
        val done = steps.count { it.b("done") }
        val results = data.o("_results").o("steps")
        val status = plan.s("status")
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                CardGroup(null) {
                    Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        val rec = planRecord(auto, planId)
                        Text((if (plan.s("kind") == "checklist") "Checklist: " else "") + (plan.s("title") ?: "Plan"), style = MaterialTheme.typography.titleSmall)
                        plan.s("goal")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                        if (rec != null) dev.outis.app.feature.status.StatusChip(rec)
                        else Text("$done of ${steps.size} ticked", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                        if (steps.isNotEmpty()) LinearProgressIndicator(
                            progress = { done.toFloat() / steps.size }, modifier = Modifier.fillMaxWidth().padding(top = Space.xs),
                            trackColor = MaterialTheme.colorScheme.divider,
                        )
                    }
                }
            }
            item {
                Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (auto.b("restart_paused")) {
                        Banner("Outis restarted: continue the waiting continuations and loops and interrupted helpers.", title = "Paused after restart", tone = BannerTone.Warn, actionLabel = "Resume", onAction = {
                            l.act {
                                try { d.resumeChat(sid); snackbar.showSnackbar("Resumed: background work continues") }
                                catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar("Not resumed: ${e.userText()}") }
                            }
                        })
                    }
                    val pc = plan.o("pending_change")?.takeIf { it.s("status") == "pending" }
                    if (pc != null) {
                        val changeId = pc.s("id")
                        if (cards != null && changeId != null) {
                            Text("Plan change waiting for you", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.warn)
                            dev.outis.app.feature.chat.cards.CardView(dev.outis.app.feature.chat.cards.Card.PlanChange(planId, changeId, pc), cards)
                        } else Banner("Plan change waiting for you: answer the card in the chat.", tone = BannerTone.Warn)
                    }
                    val applied = plan.o("pending_change")?.takeIf { (it.s("status") == "applied" || it.s("status") == "approved") && plan.b("change_undo") }
                    val appliedId = applied?.s("id")
                    if (applied != null && appliedId != null && cards != null) {
                        dev.outis.app.feature.chat.cards.CardView(dev.outis.app.feature.chat.cards.Card.PlanChange(planId, appliedId, applied), cards)
                    }
                    shownChanges?.let { ch -> ChangedBlock(plan, ch) }
                    @OptIn(ExperimentalLayoutApi::class)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (auto.b("run_active") || running) {
                            GhostButton("Stop", onClick = { l.act { d.stopChat(sid) } }, small = true, icon = OutisIcons.Stop)
                        } else if (auto.b("plan_waiting") || auto.b("paused")) {
                            PrimaryButton("Continue", onClick = { l.act { d.planContinue(sid) } }, small = true)
                        }
                        if (status == "approved") {
                            if (auto.b("plan_auto")) GhostButton("Stop auto-continue", onClick = { l.act { d.planAuto(sid, false) } }, small = true)
                            else GhostButton("Continue automatically", onClick = { l.act { d.planAuto(sid, true) } }, small = true)
                        }
                        GhostButton("Edit plan", small = true, onClick = {
                            l.act {
                                val path = plan.o("note").s("path") ?: d.planNote(planId).o("page").s("path")
                                if (path != null) {
                                    if (onOpenFeature != null) onOpenFeature("notes", dev.outis.app.feature.notes.NotesTarget.editArg(path))
                                    else onOpenWeb("/#open=library&tab=wiki&page=" + android.net.Uri.encode(path))
                                }
                            }
                        })
                        if (status == "proposed" || status == "approved") {
                            DangerButton("Drop", small = true, onClick = { l.act { d.dropPlan(planId) } })
                        } else if (status == "done") {
                            GhostButton("Hide", small = true, onClick = { l.act { d.dropPlan(planId) } })
                        }
                        if (status == "proposed") GhostButton("Show card", small = true, onClick = { onShowCard(planId) })
                    }
                }
            }
            item { SectionHeader("Steps", count = steps.size) }
            item {
                OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(Space.md)) {
                    PlanSteps(plan, shownChanges)
                }
            }
            val withResults = steps.indices.filter { results.o(it.toString()) != null || !steps[it].s("result").isNullOrBlank() }
            if (withResults.isNotEmpty()) {
                item { SectionHeader("What the steps did") }
                item {
                    CardGroup(null) {
                        withResults.forEachIndexed { i, idx -> StepResultRow(idx, steps[idx], results.o(idx.toString()), divider = i < withResults.lastIndex) }
                    }
                }
            }
            if (plan.a("risks").isNotEmpty() || plan.a("notes").isNotEmpty() || plan.a("history").isNotEmpty()) {
                item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.md), contentPadding = PaddingValues(Space.md)) {
                        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            PlanRisks(plan)
                            PlanNotesList(plan)
                            dev.outis.app.feature.chat.cards.PlanHistory(plan)
                            PlanAddedItems(plan, editable = status != "dropped", changes = shownChanges) { note, action ->
                                val noteId = note.s("id") ?: return@PlanAddedItems
                                l.act {
                                    PlanCalls.noteAction(api, planId, noteId, action)
                                    if (action == "remove") {
                                        snackbar.toast(scope, "${PlanCalls.kindLabel(note.s("kind"))} removed from the plan", "Undo") {
                                            l.act { PlanCalls.noteAction(api, planId, noteId, "restore") }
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
}

/** One step's result and what its run changed (plans/notes.js:212, plans/results.js); tap to expand. */
@Composable
private fun StepResultRow(idx: Int, st: JsonObject, result: JsonObject?, divider: Boolean) {
    var open by remember { mutableStateOf(false) }
    val items = result.a("items")
    Column {
        ListRow(
            "${idx + 1}. ${st.s("text").orEmpty()}",
            subtitle = st.s("result")?.takeIf { !open },
            meta = if (items.isNotEmpty()) "${items.size}" else null,
            chevron = true,
            onClick = { open = !open },
        )
        if (open) {
            Column(Modifier.padding(start = Space.md, end = Space.md, bottom = Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                st.s("result")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                items.forEach { e -> e.obj()?.let { ResultItem(it) } }
                result.i("more")?.takeIf { it > 0 }?.let { Text("and $it more", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            }
        }
        if (divider) OutisDivider()
    }
}

/** One thing a step's run changed (plans/results.js `_item`): kind, linked label, change, "Changes" (page History), "Diff". */
@Composable
private fun ResultItem(it: JsonObject) {
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    val c = MaterialTheme.colorScheme
    val safe = Regex("^#[\\w=&%.\\-/]+$")
    var diff by remember { mutableStateOf(false) }
    val kind = mapOf("page" to "Page", "document" to "Document", "file" to "Workspace file")[it.s("kind")] ?: "Change"
    val label = it.s("label") ?: kind
    Column {
        @OptIn(ExperimentalLayoutApi::class)
        FlowRow(verticalArrangement = Arrangement.Center, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            val href = it.s("href")?.takeIf { h -> safe.matches(h) && it.s("change") != "deleted" }
            if (href != null) LinkButton(label, onClick = { attempt { uri.openUri(href) } })
            else Text(label, style = MaterialTheme.typography.bodySmall)
            Text(listOfNotNull(it.s("change"), it.s("detail")).joinToString(" \u00b7 "), style = OutisText.meta, color = c.muted)
            it.s("diff_href")?.takeIf { h -> safe.matches(h) }?.let { h -> LinkButton("Changes", onClick = { attempt { uri.openUri(h) } }) }
            if (!it.s("diff").isNullOrBlank()) LinkButton(if (diff) "Hide diff" else "Diff", onClick = { diff = !diff })
        }
        if (diff) it.s("diff")?.lineSequence()?.forEach { line ->
            Text(
                line,
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = dev.outis.app.core.ui.FiraCode),
                color = when { line.startsWith("+") && !line.startsWith("+++") -> c.success; line.startsWith("-") && !line.startsWith("---") -> c.error; line.startsWith("@@") -> c.primary; else -> c.onSurface },
                softWrap = false,
            )
        }
    }
}

/** "Changed since you last looked" (plans/view.js:162 `_changedBlock`): counts, What changed (the step diff, ticks, items). */
@Composable
private fun ChangedBlock(plan: JsonObject, ch: JsonObject) {
    var open by remember { mutableStateOf(false) }
    val steps = plan.a("steps").mapNotNull { it.obj() }
    val n = ch.o("steps")?.size ?: 0
    val r = ch.a("removed").size
    val k = ch.o("notes")?.size ?: 0
    val bits = listOfNotNull(
        n.takeIf { it > 0 }?.let { "$it step${if (it == 1) "" else "s"}" },
        r.takeIf { it > 0 }?.let { "$it removed" },
        k.takeIf { it > 0 }?.let { "$it added item${if (it == 1) "" else "s"}" },
    )
    if (bits.isEmpty() && ch.a("diff").isEmpty()) return
    OutisCard(contentPadding = PaddingValues(Space.md)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Changed since you last looked", style = MaterialTheme.typography.labelLarge)
                Text(bits.joinToString(" \u00b7 "), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
            }
            LinkButton(if (open) "Hide" else "What changed", onClick = { open = !open })
        }
        if (open) {
            dev.outis.app.feature.chat.cards.StepDiff(ch.a("diff").mapNotNull { it.obj() })
            ch.o("steps")?.forEach { (i, op) ->
                val o = (op as? JsonPrimitive)?.contentOrNull
                steps.getOrNull(i.toIntOrNull() ?: -1)?.let { st ->
                    if (o == "done" || o == "reopened") Text((if (o == "done") "Done: " else "Open again: ") + st.s("text").orEmpty(), style = MaterialTheme.typography.bodySmall)
                }
            }
            val notes = plan.a("notes").mapNotNull { it.obj() }.associateBy { it.s("id") }
            ch.o("notes")?.forEach { (id, op) ->
                val note = notes[id] ?: return@forEach
                val o = (op as? JsonPrimitive)?.contentOrNull
                Text((when (o) { "new" -> "Added"; "resolved" -> "Resolved"; else -> "Reopened" }) + " ${PlanCalls.kindLabel(note.s("kind")).lowercase()}: ${note.s("text").orEmpty()}", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

// ── Lookout ─────────────────────────────────────────────────────

/** lookout/index.js:418-423 RUN_REASON. */
internal fun lookoutRunReason(reason: String?): String = when (reason) {
    "off" -> "Lookout is off in Settings"
    "incognito" -> "Lookout does not look at incognito chats"
    "auto_off" -> "Automatic reviews are off in Settings"
    "empty" -> "Nothing to review yet"
    "running" -> "Lookout is already reviewing this chat"
    "busy" -> "Wait for the answer to finish"
    else -> "Lookout could not start"
}

/** lookout/cards.js:92-105 noteLead / goneWhy. */
internal fun lookoutLead(c: JsonObject): String {
    val status = c.s("status") ?: "new"
    if (status in setOf("dropped", "stale", "withdrawn")) {
        val why = c.s("gone")?.takeIf { it.isNotBlank() && it != "true" } ?: when (status) {
            "dropped" -> "the chat moved on before the agent got it"
            "stale" -> "the answer already covered it"
            else -> "the agent was not told"
        }
        return "Withdrawn: $why."
    }
    if (status == "used") return "I told the agent" + (c.i("round")?.let { " (at step $it)" } ?: "") + ":"
    if (status == "sent") {
        return when {
            c.b("live") -> "I'll tell the agent (queued for its next step):"
            c.b("after") -> "I'll tell the agent (queued for your next message, as a note on the answer it missed):"
            else -> "I'll tell the agent (queued for your next message):"
        }
    }
    return "I'd like to tell the agent:"
}

private val NOTE_KINDS = setOf("hint", "check", "skill", "answer")

/** lookout/cards.js:83-86 CHAT_ACTION_LABEL. */
private fun actionLabel(kind: String?) = when (kind) {
    "hint", "answer" -> "Send to agent"
    "check" -> "Ask agent to check"
    "memory", "lesson" -> "Save"
    "skill" -> "Use skill"
    "persona" -> "Switch"
    "file_chat" -> "File chat"
    "task" -> "Create task"
    else -> null
}

@Composable
private fun LookoutTab(sid: String, d: DrawerApi, snackbar: SnackbarHostState, onOpenFeature: ((String, String?) -> Unit)?, onOpenChat: (String?) -> Unit = {}, api: OutisApi? = null) {
    var pane by rememberSaveable { mutableStateOf("chat") }
    var settingsOpen by remember { mutableStateOf(false) }
    if (settingsOpen && api != null) LookoutSettingsSheet(api, snackbar, onOpenSettings = onOpenFeature?.let { f -> { settingsOpen = false; f("settings", "lookout") } }) { settingsOpen = false }
    if (pane != "chat" && api != null) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                Row(Modifier.fillMaxWidth().padding(end = Space.sm), horizontalArrangement = Arrangement.End) {
                    OutisIconButton(OutisIcons.Settings, "Lookout settings", onClick = { settingsOpen = true })
                }
            }
            item { LookoutPaneView(api, sid, snackbar, onOpenFeature, onPick = { pane = it }, paneId = pane) }
        }
        return
    }
    val scope = rememberCoroutineScope()
    val l = rememberLoader("lookout-$sid", pollMs = 10_000, chatId = sid) {
        d.lookout(sid).also { HeaderFeed.put(HeaderFeed.LOOKOUT, sid, it, android.os.SystemClock.elapsedRealtime()) }
    }
    var question by rememberSaveable { mutableStateOf("") }
    val done = remember(sid) { androidx.compose.runtime.mutableStateListOf<LookoutDone>() }
    val undone = remember(sid) { androidx.compose.runtime.mutableStateListOf<String>() }
    var picking by remember { mutableStateOf<String?>(null) }
    LoaderBox(l) {
        val data = l.data!!
        val saved = data.a("saved").mapNotNull { it.obj() }
        val runs = saved.mapNotNull { it.s("task_run") }.groupingBy { it }.eachCount()
            .filterKeys { r -> "run:$r" !in undone && done.none { it.key == "run:$r" } }
            .map { (run, n) -> lookoutTaskRun(run, n, d, snackbar) }
        val shown = done + runs + saved
            .filter { s -> s.s("task_run") == null && s.s("id") != null && s.s("id") !in undone && done.none { it.key == s.s("id") } }
            .map { s -> lookoutSaved(s, sid, d, snackbar) }
        val cards = data.a("suggestions").mapNotNull { it.obj() }
            .filter { (it.s("status") ?: "new") in setOf("new", "sent", "used", "dropped", "stale", "withdrawn") }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            if (api != null) item {
                Row(Modifier.fillMaxWidth().padding(start = Space.gutter, end = Space.sm, top = Space.md), verticalAlignment = Alignment.Top) {
                    @OptIn(ExperimentalLayoutApi::class)
                    FlowRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        LOOKOUT_PANES.forEach { (id, label) -> dev.outis.app.core.ui.components.Pill(label, selected = id == pane, onClick = { pane = id }) }
                    }
                    OutisIconButton(OutisIcons.Settings, "Lookout settings", onClick = { settingsOpen = true })
                }
            }
            item {
                CardGroup("Looking at: Chat") {
                    Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        val enabled = !data.containsKey("enabled") || data.b("enabled")
                        if (!enabled) Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Lookout is off.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                            GhostButton("Turn on", small = true, onClick = {
                                l.act {
                                    try { d.lookoutTurnOn(); snackbar.showSnackbar("Lookout is on") }
                                    catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar("Lookout could not be turned on.") }
                                }
                            })
                        }
                        val muted = data.b("muted")
                        if (muted) Text("Muted for this chat: no automatic reviews.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                            PrimaryButton(
                                if (data.b("running")) (data.s("running_label") ?: "Reviewing") else "Review now",
                                enabled = !data.b("running"), loading = data.b("running"), small = true,
                                onClick = {
                                    l.act {
                                        val r = attempt { d.lookoutRun(sid) }.getOrElse { snackbar.showSnackbar("Lookout: could not start a review"); return@act }
                                        if (!r.b("started") && r.s("reason") != "running") snackbar.showSnackbar(lookoutRunReason(r.s("reason")))
                                    }
                                },
                            )
                            GhostButton(if (muted) "Unmute" else "Mute for this chat", onClick = { l.act { d.lookoutMute(sid, !muted) } }, small = true)
                        }
                        data.s("view")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                        data.s("error")?.takeIf { it.isNotBlank() }?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                    }
                }
            }
            item {
                Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.md), verticalAlignment = Alignment.CenterVertically) {
                    OutisTextField(question, { question = it.take(1000) }, Modifier.weight(1f), placeholder = "Ask about Chat")
                    Spacer(Modifier.width(Space.sm))
                    GhostButton("Ask", enabled = question.isNotBlank(), small = true, onClick = {
                        val q = question.trim()
                        question = ""
                        l.act { val r = d.lookoutAsk(sid, q); if (!r.b("ok")) r.s("error")?.let { snackbar.showSnackbar(it) } }
                    })
                }
            }
            if (shown.isNotEmpty()) item {
                CardGroup("Done here", count = shown.size) {
                    shown.forEachIndexed { i, e ->
                        ListRow(
                            e.text, subtitle = e.label, subtitleLines = 1, divider = i < shown.lastIndex,
                            trailing = {
                                LinkButton("Open", onClick = { onOpenFeature?.invoke(e.feature, e.id) })
                                if (e.undo != null) LinkButton("Undo", onClick = { l.act { e.undo.invoke(); done.remove(e); if (e.key.isNotEmpty()) undone.add(e.key) } })
                            },
                        )
                    }
                }
            }
            if (cards.isEmpty()) item { EmptyState("No Lookout cards.") }
            items(cards, key = { it.s("id") ?: it.hashCode().toString() }) { c ->
                LookoutCard(c, sid, d, l, snackbar, scope, onOpenFeature, onDone = { done.add(0, it) }, onSendToChat = { picking = c.s("id") })
            }
        }
    }
    picking?.let { cardId ->
        ChatPickerSheet(d, sid, onPick = { target, name ->
            picking = null
            l.act {
                val to = target ?: d.newChat() ?: run { snackbar.showSnackbar("Lookout: could not start a chat"); return@act }
                try {
                    val r = d.lookoutSend(sid, cardId, to)
                    snackbar.showSnackbar("Queued for ${r.o("target").s("name") ?: name}: it goes with your next message there")
                    if (target == null) onOpenChat(to)
                } catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar(e.userText("Lookout could not send it.")) }
            }
        }) { picking = null }
    }
}

/** One thing a Lookout accept made here (lookout/index.js `_done`): opened in [feature]; [undo] reverses it; [key] = card id of a Lookout save. */
class LookoutDone(val text: String, val label: String, val feature: String, val id: String?, val undo: (suspend () -> Unit)?, val key: String = "")

/** Tasks one Lookout review created (lookout/index.js `_mergeSaved` `task_run`): Open = Tasks > Recent changes, Undo = the whole run. */
private fun lookoutTaskRun(run: String, n: Int, d: DrawerApi, snackbar: SnackbarHostState): LookoutDone =
    LookoutDone("$n tasks created by Lookout", "Created", "tasks", dev.outis.app.feature.tasks.TasksArg.RECENT_CHANGES, suspend {
        val out = d.undoTaskRun(run)
        snackbar.showSnackbar(dev.outis.app.feature.tasks.TaskRunText.undone(out))
        Unit
    }, "run:$run")

/** A memory / lesson / task Lookout saved itself (`saved` of `GET /api/lookout/{sid}`), with Open and Undo. */
private fun lookoutSaved(s: JsonObject, sid: String, d: DrawerApi, snackbar: SnackbarHostState): LookoutDone {
    val key = s.s("id").orEmpty()
    if (s.s("kind") == "task") {
        val tid = s.s("task_id")
        val undo: (suspend () -> Unit)? = if (s.b("can_undo") && tid != null) suspend {
            d.deleteTodo(tid)
            attempt { d.lookoutUndo(sid, key) }
            snackbar.showSnackbar("Task removed")
            Unit
        } else null
        return LookoutDone(s.s("message") ?: "Task created", "Created", "tasks", tid, undo, key)
    }
    val mem = s.s("memory_id")
    val open = s.o("open")
    val lesson = s.s("kind") == "lesson"
    val feature = when { open.s("kind") == "skill_revision" -> "skills"; open.s("kind") == "entity" -> "entities"; open.s("kind") == "wiki" -> "notes"; else -> "memory" }
    val undo: (suspend () -> Unit)? = if (s.b("can_undo")) suspend {
        if (mem != null && (!lesson || s.s("target") == "memory")) d.deleteMemory(mem)
        d.lookoutUndo(sid, key).s("message")?.let { snackbar.showSnackbar(it) }
        Unit
    } else null
    return LookoutDone(s.s("message") ?: "Saved", if (lesson) "Lesson" else "Memory", feature, open.s("id") ?: mem, undo, key)
}

@Composable
private fun LookoutCard(
    c: JsonObject, sid: String, d: DrawerApi, l: Loader, snackbar: SnackbarHostState, scope: CoroutineScope, onOpenFeature: ((String, String?) -> Unit)?,
    onDone: (LookoutDone) -> Unit = {}, onSendToChat: () -> Unit = {},
) {
    var menu by remember { mutableStateOf(false) }
    val id = c.s("id").orEmpty()
    val kind = c.s("kind")
    val status = c.s("status") ?: "new"
    val gone = status in setOf("dropped", "stale", "withdrawn")
    val note = kind in NOTE_KINDS
    val payload = c.o("payload")
    var title by rememberSaveable(id) { mutableStateOf(payload.s("title") ?: c.s("text").orEmpty()) }
    val label = (data(l).o("labels").s(kind.orEmpty())) ?: kindLabel(kind)
    val revised = (c.i("revision") ?: 0) > 0
    OutisCard(
        Modifier.padding(horizontal = Space.gutter, vertical = Space.xs).alpha(if (gone) 0.6f else 1f),
        title = when {
            gone -> "Withdrawn"
            status == "used" -> "Told the agent"
            status == "sent" -> "Queued"
            else -> label
        } + if (revised && !gone) " \u00b7 Updated" else "",
        contentPadding = PaddingValues(Space.md),
        onLongClick = { menu = true },
        headerAction = { OutisIconButton(OutisIcons.More, "More actions", onClick = { menu = true }, size = Dimens.controlSmall) },
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (note || gone) Text(lookoutLead(c), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
            if (kind == "answer") payload.s("question")?.takeIf { it.isNotBlank() }?.let { Text("You asked: $it", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            if (kind == "lesson") LessonBody(c)
            else Text(c.s("text").orEmpty(), style = MaterialTheme.typography.bodyMedium, color = if (gone) MaterialTheme.colorScheme.muted else MaterialTheme.colorScheme.onSurface)
            if (status == "new") c.s("reason")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
            if (c.b("untrusted")) Text("Based on outside content", style = OutisText.meta, color = MaterialTheme.colorScheme.warn)
            if (status == "new" && kind == "task") {
                OutisTextField(title, { title = it.take(200) }, Modifier.fillMaxWidth(), label = "Task")
                payload.s("due")?.let { Text("Due: $it", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            }
            @OptIn(ExperimentalLayoutApi::class)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                when {
                    status == "new" && kind == "skill_update" -> GhostButton("Open skill", small = true, onClick = { onOpenFeature?.invoke("skills", payload.s("name") ?: payload.s("skill")) })
                    status == "new" -> actionLabel(kind)?.let { act ->
                        PrimaryButton(act, small = true, onClick = { l.act { lookoutAccept(c, sid, d, snackbar, scope, title, l, onDone) } })
                    }
                }
                if (status == "new" && !note && kind != "lesson" && kind != "skill_update") {
                    GhostButton("Send to agent", small = true, onClick = {
                        l.act {
                            attempt { d.lookoutSend(sid, id) }
                                .onSuccess { snackbar.showSnackbar("Lookout will pass it on with your next message") }
                                .onFailure { snackbar.showSnackbar(it.userText("Could not send")) }
                        }
                    })
                }
                if (status == "new" && kind != "skill_update") GhostButton("Send to chat...", small = true, onClick = onSendToChat)
                if (status == "new" || status == "sent") {
                    val withdraw = status == "sent"
                    GhostButton(if (withdraw) "Don't send" else "Dismiss", small = true, onClick = {
                        l.act { d.lookoutDismiss(sid, id) }
                        snackbar.toast(scope, if (withdraw) "Withdrawn: the agent was not told" else "Dismissed", "Undo") { l.act { d.lookoutRestore(sid, id) } }
                    })
                }
            }
        }
    }
    if (menu) LookoutCardMenu(c, sid, d, l, snackbar, scope, title, onDone, onSendToChat) { menu = false }
}

private fun data(l: Loader): JsonObject? = l.data

/** The card's long-press menu (lookout/index.js:30): its buttons in one sheet, plus "Send to chat...". */
@Composable
private fun LookoutCardMenu(c: JsonObject, sid: String, d: DrawerApi, l: Loader, snackbar: SnackbarHostState, scope: CoroutineScope, title: String, onDone: (LookoutDone) -> Unit, onSendToChat: () -> Unit, onDismiss: () -> Unit) {
    val id = c.s("id").orEmpty()
    val kind = c.s("kind")
    val status = c.s("status") ?: "new"
    dev.outis.app.core.ui.ActionSheet(
        title = kindLabel(kind),
        onDismiss = onDismiss,
        actions = buildList {
            if (status == "new") actionLabel(kind)?.let { a -> add(dev.outis.app.core.ui.SheetAction(a) { l.act { lookoutAccept(c, sid, d, snackbar, scope, title, l, onDone) } }) }
            if (status == "new" && kind !in NOTE_KINDS && kind != "lesson" && kind != "skill_update") add(dev.outis.app.core.ui.SheetAction("Send to agent") { l.act { attempt { d.lookoutSend(sid, id) }.onSuccess { snackbar.showSnackbar("Lookout will pass it on with your next message") } } })
            if (status == "new" && kind != "skill_update") add(dev.outis.app.core.ui.SheetAction("Send to chat...", OutisIcons.Chat) { onSendToChat() })
            if (status == "new" || status == "sent") add(dev.outis.app.core.ui.SheetAction(if (status == "sent") "Don't send" else "Dismiss", OutisIcons.Cross) {
                l.act { d.lookoutDismiss(sid, id) }
                snackbar.toast(scope, if (status == "sent") "Withdrawn: the agent was not told" else "Dismissed", "Undo") { l.act { d.lookoutRestore(sid, id) } }
            })
        },
    )
}

/** The accept flow per kind (lookout/index.js:355-414). */
private suspend fun lookoutAccept(c: JsonObject, sid: String, d: DrawerApi, snackbar: SnackbarHostState, scope: CoroutineScope, title: String, l: Loader, onDone: (LookoutDone) -> Unit = {}) {
    val id = c.s("id").orEmpty()
    val payload = c.o("payload")
    when (c.s("kind")) {
        "persona" -> {
            val pid = payload.s("persona") ?: return
            d.switchPersona(sid, pid)
            d.lookoutAccept(sid, id)
            snackbar.showSnackbar("Switched persona")
        }
        "task" -> {
            val t = title.trim().ifEmpty { c.s("text").orEmpty() }
            val made = d.createTodo(t, payload.s("due"), payload.s("notes"))
            d.lookoutAccept(sid, id)
            val todo = made.s("id")
            onDone(LookoutDone(t, "Task", "tasks", todo, todo?.let { tid -> suspend { d.deleteTodo(tid); snackbar.showSnackbar("Task removed"); Unit } }))
            snackbar.toast(scope, "Task created", if (todo != null) "Undo" else null, long = todo != null) {
                l.act { if (todo != null) { d.deleteTodo(todo); snackbar.showSnackbar("Task removed") } }
            }
        }
        "file_chat" -> {
            d.fileChat(sid)
            d.lookoutAccept(sid, id)
            snackbar.showSnackbar("Filing into the wiki; progress shows below the chat.")
        }
        else -> {
            val r = d.lookoutAccept(sid, id)
            when {
                r.s("status") == "sent" -> snackbar.showSnackbar("Lookout will pass it on with your next message")
                c.s("kind") == "memory" -> {
                    val mem = r.s("memory_id")
                    onDone(LookoutDone(c.s("text").orEmpty(), "Memory", "memory", mem, mem?.let { m -> suspend { d.deleteMemory(m); snackbar.showSnackbar("Memory removed"); Unit } }))
                    snackbar.toast(scope, r.s("message") ?: "Saved to memory", if (mem != null) "Undo" else null, long = mem != null) {
                        l.act { if (mem != null) { d.deleteMemory(mem); snackbar.showSnackbar("Memory removed") } }
                    }
                }
                c.s("kind") == "lesson" -> {
                    val mem = r.s("memory_id")
                    val canUndo = r.b("can_undo")
                    val open = r.o("open")
                    val feature = when { open.s("kind") == "skill_revision" -> "skills"; open.s("kind") == "entity" -> "entities"; open.s("kind") == "wiki" || open.s("path") != null -> "notes"; else -> "memory" }
                    onDone(LookoutDone(c.s("text").orEmpty(), "Lesson", feature, open.s("id") ?: open.s("path") ?: mem, if (canUndo) suspend {
                        if (mem != null && r.s("target") == "memory") d.deleteMemory(mem)
                        d.lookoutUndo(sid, id).s("message")?.let { snackbar.showSnackbar(it) }
                        Unit
                    } else null))
                    snackbar.toast(scope, r.s("message") ?: "Saved", if (canUndo) "Undo" else null, long = canUndo) {
                        l.act {
                            if (mem != null && r.s("target") == "memory") d.deleteMemory(mem)
                            val u = d.lookoutUndo(sid, id)
                            u.s("message")?.let { snackbar.showSnackbar(it) }
                        }
                    }
                }
                r.s("status") == "saving" -> snackbar.showSnackbar("Already being saved")
            }
        }
    }
}

private fun kindLabel(k: String?) = when (k) {
    "hint" -> "Tip"
    "check" -> "Worth checking"
    "memory" -> "Memory"
    "skill" -> "Skill"
    "persona" -> "Persona"
    "file_chat" -> "Wiki"
    "task" -> "Task"
    "answer" -> "Answer"
    "lesson" -> "Lesson"
    "skill_update" -> "Skill update"
    else -> k ?: "Note"
}

// ── Background ──────────────────────────────────────────────────

/** chat/autonomy.js:228-241 stop toast. */
internal fun stoppedText(r: JsonObject): String {
    val parts = listOfNotNull(
        "the running turn".takeIf { (r.i("run") ?: 0) > 0 },
        r.i("helpers")?.takeIf { it > 0 }?.let { "$it helper${if (it == 1) "" else "s"}" },
        r.i("wakeups")?.takeIf { it > 0 }?.let { "$it wakeup${if (it == 1) "" else "s"}" },
    )
    return if (parts.isEmpty()) "Nothing was running." else "Stopped: ${parts.joinToString(", ")}. Write to continue."
}

@Composable
private fun BackgroundTab(sid: String, d: DrawerApi, snackbar: SnackbarHostState, onOpenHelper: (String) -> Unit, onOpenChat: (String?) -> Unit) {
    val scope = rememberCoroutineScope()
    var allChats by rememberSaveable { mutableStateOf(false) }
    val l = rememberLoader("bg-$sid", pollMs = 5_000) {
        val running = d.running()
        val auto = attempt { d.autonomyChat(sid) }.getOrNull() ?: JsonObject(emptyMap())
        JsonObject(running + ("_auto" to auto))
    }
    LoaderBox(l) {
        val data = l.data!!
        fun pick(key: String) = data.a(key).mapNotNull { it.obj() }.filter { allChats || it.s("session_id") == sid }
        val needs = pick("needs_you")
        val running = pick("running")
        val waiting = pick("waiting")
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    SegmentedTabs(listOf(TabItem("This chat"), TabItem("All chats")), if (allChats) 1 else 0, { allChats = it == 1 })
                    if (data.o("_auto").b("restart_paused")) {
                        Banner(
                            "Outis restarted: continue the waiting continuations and loops and interrupted helpers.",
                            title = "Paused after restart", tone = BannerTone.Warn, actionLabel = "Resume",
                            onAction = {
                                l.act {
                                    try { d.resumeChat(sid); snackbar.showSnackbar("Resumed: background work continues") }
                                    catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar("Not resumed: ${e.userText()}") }
                                }
                            },
                        )
                    }
                    data.o("_auto").s("warning")?.takeIf { it.isNotBlank() }?.let {
                        Banner(it, tone = BannerTone.Warn, title = "Looks like no progress")
                        Text("A guess by the server: the agent got this note; Lookout looks too. Nothing was stopped.", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        GhostButton("Stop this chat", small = true, icon = OutisIcons.Stop, onClick = { l.act { snackbar.showSnackbar(stoppedText(d.stopChat(sid))) } })
                        DangerButton("Stop all", small = true, onClick = {
                            l.act { val r = d.stopAll(); snackbar.showSnackbar("Stopped background work in ${r.i("chats") ?: 0} chat${if (r.i("chats") == 1) "" else "s"}.") }
                        })
                    }
                }
            }
            if (needs.isEmpty() && running.isEmpty() && waiting.isEmpty()) item { EmptyState("Nothing is running", icon = OutisIcons.Check) }
            fun helperGroup(title: String, list: List<JsonObject>) {
                if (list.isEmpty()) return
                item { CardGroup(title, count = list.size) {
                    list.forEachIndexed { i, h ->
                        HelperLine(h, allChats, divider = i < list.lastIndex, onStop = h.s("id")?.takeIf { h.s("status") in setOf("running", "queued", "waiting") }?.let { hid ->
                            { l.act { d.helperStop(hid) } }
                        }) { h.s("id")?.let(onOpenHelper) }
                    }
                } }
            }
            helperGroup("Needs you", needs)
            helperGroup("Running", running)
            if (waiting.isNotEmpty()) {
                item {
                    CardGroup("Waiting", count = waiting.size) {
                        waiting.forEachIndexed { i, w ->
                            val wsid = w.s("session_id") ?: sid
                            val wid = w.s("id").orEmpty()
                            val paused = w.s("status") == "paused"
                            ListRow(
                                (if (paused) "Paused: " else "") + (w.s("loop_text") ?: w.s("note") ?: w.s("kind") ?: "Wakeup"),
                                subtitle = listOfNotNull(w.s("when_text"), w.s("status"), if (allChats) w.s("chat") else null).joinToString(" · "),
                                icon = if (paused) OutisIcons.Pause else OutisIcons.Clock,
                                divider = i < waiting.lastIndex,
                                trailing = {
                                    LinkButton("Cancel", onClick = {
                                        l.act { d.cancelWakeup(wsid, wid) }
                                        snackbar.toast(scope, "Cancelled", "Undo") { l.act { d.restoreWakeup(wsid, wid) } }
                                    })
                                },
                                onClick = if (allChats && wsid != sid) ({ onOpenChat(wsid) }) else null,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun HelperLine(h: JsonObject, showChat: Boolean, divider: Boolean = false, onStop: (() -> Unit)? = null, onOpen: () -> Unit) {
    val status = h.s("status")
    val c = MaterialTheme.colorScheme
    ListRow(
        h.s("label") ?: h.s("name") ?: "Helper ${h.i("number") ?: ""}",
        subtitle = listOfNotNull(status, h.i("rounds")?.let { r -> "round $r" }, h.s("current"), if (showChat) h.s("chat") else null).joinToString(" · "),
        subtitleLines = 1,
        leading = {
            Box(Modifier.size(Dimens.icon), contentAlignment = Alignment.Center) {
                when (status) {
                    "running", "queued" -> InlineSpinner()
                    "waiting" -> Icon(OutisIcons.Pause, null, Modifier.size(Dimens.iconSmall), tint = c.warn)
                    "done" -> Icon(OutisIcons.Check, null, Modifier.size(Dimens.iconSmall), tint = c.success)
                    else -> Icon(OutisIcons.Cross, null, Modifier.size(Dimens.iconSmall), tint = c.error)
                }
            }
        },
        trailing = onStop?.let { stop -> { OutisIconButton(OutisIcons.Stop, "Stop helper", onClick = stop, size = Dimens.controlSmall) } },
        chevron = true,
        divider = divider,
        onClick = onOpen,
    )
}

private val PlanTabIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Plan
