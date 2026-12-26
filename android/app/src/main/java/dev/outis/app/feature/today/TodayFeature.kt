package dev.outis.app.feature.today

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.NewSinceBar
import dev.outis.app.core.ui.components.SeenBadge
import dev.outis.app.core.ui.components.SeenDiffBlock
import dev.outis.app.core.ui.components.SeenText
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.automations.AutomationsIcons
import dev.outis.app.feature.tasks.CalendarBus
import dev.outis.app.feature.tasks.PriorityCheckBox
import dev.outis.app.feature.tasks.TaskRow
import dev.outis.app.feature.tasks.TasksApi
import dev.outis.app.feature.tasks.TasksFormat
import dev.outis.app.feature.tasks.TasksIcons
import dev.outis.app.openInBrowser
import dev.outis.app.feature.chat.list.relativeTime
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

val todayFeature = FeatureEntry(
    key = "today",
    label = "Today",
    icon = OutisIcons.Today,
    content = { ctx -> TodayScreen(ctx) },
)

/** Matches static/js/notify/needsYou.js POLL_MS: refresh every 60 s while the screen is visible. */
const val TODAY_POLL_MS = 60_000L

/**
 * The Today tab, TickTick's "Today" with Outis's own cards on top: the shared Home layout's cards (Needs you,
 * Running, Projects, New in knowledge, Quick add, ...), the Today widget: today's and overdue tasks grouped (complete in place, Undo), the events strip
 * and the dated tasks of the days ahead (one `GET /api/home/today`), unread mail and automation results. Reads as the web home dashboard
 * (src/ui/routes/home.py, static/js/ui/boot/homeDashboard.js) and Needs-you (static/js/notify/needsYou.js).
 */
@Composable
fun TodayScreen(ctx: FeatureContext) {
    val vm: TodayViewModel = viewModel { TodayViewModel(TodayApi(ctx.container.api), TasksApi(ctx.container.api)) }
    val leadApi = remember { dev.outis.app.feature.projects.LeadApi(ctx.container.api) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            launch {
                kotlinx.coroutines.flow.merge(dev.outis.app.core.platform.events.LiveEvents.sessions,
                    dev.outis.app.core.platform.events.LiveEvents.messages)
                    .collectLatest {
                        delay(500)
                        vm.refresh()
                    }
            }
            var last = 0L
            while (true) {
                val now = android.os.SystemClock.elapsedRealtime()
                if (last == 0L || dev.outis.app.core.platform.events.PollPolicy.due(dev.outis.app.core.platform.events.LiveEvents.streamUp, now - last, TODAY_POLL_MS, dev.outis.app.core.platform.events.PollPolicy.TODAY_STREAM_MS)) {
                    last = now
                    vm.refresh()
                }
                delay(TODAY_POLL_MS)
            }
        }
    }
    val bus = CalendarBus.version.value
    LaunchedEffect(bus) { if (bus > 0) vm.refresh() }
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    LaunchedEffect(vm.message) {
        vm.message?.let { snack.showSnackbar(it); vm.message = null }
    }
    LaunchedEffect(Unit) {
        vm.notices.collect { n ->
            scope.launch {
                val r = snack.showSnackbar(n.text, actionLabel = n.action, withDismissAction = n.action == null,
                    duration = if (n.action != null) SnackbarDuration.Long else SnackbarDuration.Short)
                if (r == SnackbarResult.ActionPerformed) n.onAction?.invoke()
            }
        }
    }
    val context = LocalContext.current
    val webBase = ctx.account.serverUrl.orEmpty()
    var confirmStop by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf(false) }
    var editOpen by remember { mutableStateOf<String?>(null) }
    val widthDp = androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp
    vm.phone = widthDp < 600
    dev.outis.app.core.platform.events.OnLive("needs_you", "entity_questions", "tasks", "calendar", "automations", "trust", "research",
        dev.outis.app.core.platform.events.LiveRefresh.TIMELINE,
        dev.outis.app.core.platform.events.LiveRefresh.ACTIVITY,
        dev.outis.app.core.platform.events.LiveRefresh.STATUS,
        busy = { editing || editOpen != null }) { vm.refresh() }
    dev.outis.app.core.platform.events.OnLive("wiki", "documents", "memory", "entities", "skills", "notes",
        busy = { editing || editOpen != null }) { vm.refreshKnowledge() }

    fun go(open: NeedsOpen) {
        val list = open.seenList
        val id = open.seenId
        if (list != null && id != null) vm.markSeen(list, id)
        when (val t = open.target) {
            is NeedsTarget.Chat -> ctx.openChat(t.sessionId)
            is NeedsTarget.Feature -> ctx.openFeature(t.key, t.arg)
            NeedsTarget.Lookout -> ctx.openFeature("lookout", "review")
            NeedsTarget.Web -> openInBrowser(context, webBase)
            is NeedsTarget.Href -> {
                t.feedId?.let(vm::readNotification)
                val known = dev.outis.app.feature.shell.Features.all.map { it.key }.toSet()
                when (val l = DeepLinks.parse(t.href, known)) {
                    is dev.outis.app.core.platform.DeepLink.Chat -> ctx.openChat(l.sessionId)
                    is dev.outis.app.core.platform.DeepLink.Feature -> ctx.openFeature(l.key, l.arg)
                    null -> ctx.openFeature("today", null)
                }
            }
        }
    }
    fun openHref(href: String) {
        val known = dev.outis.app.feature.shell.Features.all.map { it.key }.toSet()
        when (val l = DeepLinks.parse(href, known)) {
            is dev.outis.app.core.platform.DeepLink.Chat -> ctx.openChat(l.sessionId)
            is dev.outis.app.core.platform.DeepLink.Feature -> ctx.openFeature(l.key, l.arg)
            null -> Unit
        }
    }
    fun openComingUp(entry: dev.outis.app.feature.timeline.TimelineEntry) {
        val known = dev.outis.app.feature.shell.Features.all.map { it.key }.toSet()
        dev.outis.app.feature.timeline.ComingUp.target(entry) { href ->
            (DeepLinks.parse(href, known) as? dev.outis.app.core.platform.DeepLink.Feature)?.let { it.key to it.arg }
        }?.let { (k, a) -> ctx.openFeature(k, a) }
    }
    val openTask: (String) -> Unit = { id -> ctx.openFeature("tasks", id) }
    val openEvent: (String?) -> Unit = { uid -> ctx.openFeature("tasks", uid?.let(DeepLinks::eventArg) ?: DeepLinks.CALENDAR_ARG) }
    val today = LocalDate.now()

    Scaffold(
        topBar = {
            OutisTopBar("Today", icon = OutisIcons.Today, subtitle = DateText.weekdayLongMonthDay(today)) {
                OutisIconButton(TodayIcons.Edit, contentDescription = "Edit the dashboard", onClick = { editing = true })
                OutisIconButton(OutisIcons.Refresh, contentDescription = "Refresh", onClick = { vm.refresh(pull = true) })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        PullToRefreshBox(
            isRefreshing = vm.refreshing,
            onRefresh = { vm.refresh(pull = true) },
            modifier = Modifier.fillMaxSize().padding(pad),
        ) {
            val lay = vm.layout
            val order = lay?.let { TodayLayout.order(it, vm.phone) } ?: DEFAULT_ORDER
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                vm.configError?.let { err -> if (lay == null) item("cfg-err") { ErrorState("Couldn't load the dashboard. $err", onRetry = vm::refresh) } }
                val visible = order.filter { id -> lay?.entry(id)?.hidden != true }
                if (lay != null && visible.isEmpty()) {
                    item("all-hidden") { EmptyState("Every widget is hidden. Edit to show some.", actionLabel = "Edit", onAction = { editing = true }) }
                }
                visible.forEach { id ->
                    val e = lay?.entry(id)
                    when (id) {
                        "needs_you" -> item("needs") { NeedsCard(vm, e, leadApi, ::go) }
                        "running" -> item("running") { RunningCard(vm, e, onOpen = { ctx.openChat(it) }, onOpenHref = ::openHref, onStopAll = { confirmStop = true }, openAll = { ctx.openFeature(DeepLinks.RUNNING, null) }) }
                        "projects" -> item("projects") { ProjectsCard(vm, e, open = { ctx.openFeature("projects", it) }) }
                        HomeCards.TASK_FILTER -> item("task_filter") {
                            TaskFilterCard(vm, e, today, open = openTask, openFilter = { ctx.openFeature("tasks", dev.outis.app.feature.tasks.TasksArg.viewArg("filter:$it")) },
                                onPick = { editing = true; editOpen = HomeCards.TASK_FILTER })
                        }
                        HomeCards.COMING_UP -> item("coming_up") { ComingUpCard(vm, e, open = ::openComingUp, openAll = { ctx.openFeature("tasks", null) }) }
                        "knowledge_new" -> item("knowledge") { KnowledgeCard(vm, e, open = { ctx.openFeature(it, null) }) }
                        "capture" -> item("capture") { CaptureCard(vm, open = { k, a -> ctx.openFeature(k, a) }) }
                        "today" -> {
                            tasksSections(vm, e, today, openTask) { ctx.openFeature("tasks", null) }
                            item("events") { EventsStrip(vm, e, openEvent) }
                            laterSection(vm, e, today, openTask)
                        }
                        "mail" -> item("mail") { MailCard(vm, e, open = { ctx.openFeature("email", it) }) }
                        "automations" -> item("automations") { AutomationsCard(vm, e, ::go, openAll = { ctx.openFeature("automations", null) }) }
                        "recent_chats" -> item("recent") { RecentCard(vm, e, open = { ctx.openChat(it) }) }
                        "model_hosts" -> item("hosts") { HostsCard(vm) }
                        "weather" -> item("weather") { WeatherCard(vm, onSetCity = { editing = true; editOpen = "weather" }) }
                    }
                }
            }
        }
    }
    if (editing) {
        val l = vm.layout
        if (l != null) EditSheet(vm, l, vm.catalog, openId = editOpen, onOpen = { editOpen = it }, onDone = { editing = false; editOpen = null })
        else LaunchedEffect(Unit) { editing = false; vm.message = "The dashboard layout is not loaded yet." }
    }
    if (confirmStop) {
        // Stopping cannot be undone (helpers end, wakeups are cancelled), so it asks first.
        OutisDialog(
            onDismiss = { confirmStop = false },
            title = "Stop all background work?",
            text = { Text("Every running helper stops and every waiting continuation is cancelled, in all chats. Work done so far is kept.") },
            confirmButton = { DangerButton("Stop all", onClick = { confirmStop = false; vm.stopAll() }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { confirmStop = false }, small = true) },
        )
    }
}

/** Loading / error / empty lines inside a card. */
@Composable
private fun <T> SliceBody(slice: Slice<T>, onRetry: () -> Unit, empty: (T) -> Boolean, emptyText: String, content: @Composable (T) -> Unit) {
    val v = slice.value
    when {
        !slice.loaded && v == null -> LoadingState()
        v == null && slice.error != null -> ErrorState(slice.error, onRetry)
        else -> {
            @Suppress("UNCHECKED_CAST")
            val value = v as T
            if (slice.error != null) ErrorState(slice.error, onRetry)
            if (empty(value)) Muted(emptyText) else content(value)
        }
    }
}

@Composable
private fun Muted(text: String) {
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.md, vertical = Space.md))
}

private val cardPad = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)

/** Needs you. "Titles" (default): the waiting items grouped by source up to Rows, "and N more"; "Counts only":
 * one row per source with its count (ui/boot/homeDashboard.js `_renderNeedsYou`). Tap opens the item / the
 * source and marks it seen. "Since 14:05 · N new · Mark all as read", Now / Later chips while something is put off,
 * New / Changed marks with "What changed", Decide later on every item that can wait, Dismiss where the source
 * has one; Later rows say when they come back and have Bring back. */
@Composable
private fun NeedsCard(vm: TodayViewModel, e: WidgetEntry?, leadApi: dev.outis.app.feature.projects.LeadApi, go: (NeedsOpen) -> Unit) {
    val app = androidx.compose.ui.platform.LocalContext.current.applicationContext as dev.outis.app.OutisApp
    val questionsApi = remember(app) { dev.outis.app.feature.questions.QuestionsApi(app.container.api) }
    val n = vm.needs.value
    val shown = n?.sources.orEmpty().filter { it.count > 0 }
    val later = n?.later.orEmpty()
    var view by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("now") }
    if (later.isEmpty() && view == "later") view = "now"
    val showLater = view == "later"
    val counts = e?.countsOnly == true
    val rows = e?.int("rows", 5) ?: 5
    OutisCard(cardPad.padding(top = Space.sm), title = "Needs you", icon = OutisIcons.NeedsYou, count = shown.sumOf { it.count }.takeIf { it > 0 },
        contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.needs, vm::refresh, { false }, "Nothing is waiting on you.") {
            if (!counts && n != null && view == "now") NewSinceBar(n.seenSince, n.seenCount, onMarkAll = { vm.markAllNeedsSeen() })
            dev.outis.app.core.ui.components.PillRow {
                dev.outis.app.core.ui.components.Pill("Now", selected = view == "now", count = n?.total ?: 0, onClick = { view = "now" })
                if (later.isNotEmpty()) dev.outis.app.core.ui.components.Pill("Later", selected = showLater, count = later.size, onClick = { view = "later" })
                dev.outis.app.core.ui.components.Pill("Answered", selected = view == "answered",
                    count = shown.firstOrNull { it.key == Answers.SOURCE }?.count?.takeIf { it > 0 }, onClick = { view = "answered" })
            }
            if (view == "answered") { AnsweredList(vm, go); return@SliceBody }
            if (showLater) {
                later.forEachIndexed { i, l ->
                    ListRow(
                        l.title.ifBlank { "Item" },
                        subtitle = listOf(l.label, SeenText.back(l.until)).filter(String::isNotBlank).joinToString(" · "),
                        subtitleLines = 2,
                        divider = i < later.size - 1,
                        trailing = { LinkButton("Bring back", onClick = { vm.wake(l) }) },
                        onClick = { go(NeedsYouMap.open(l.link, n?.source(l.source))) },
                    )
                }
                return@SliceBody
            }
            if (shown.isEmpty()) { Muted("Nothing is waiting on you now.") ; return@SliceBody }
            if (counts) {
                shown.forEachIndexed { i, src ->
                    ListRow(
                        src.label,
                        trailing = { Badge(src.count.toString(), tone = BadgeTone.Accent) },
                        chevron = true,
                        divider = i < shown.size - 1,
                        onClick = {
                            val first = src.items.firstOrNull()
                            go(if (first != null) NeedsYouMap.open(first, src) else NeedsYouMap.fallback(src))
                        },
                    )
                }
            } else {
                var left = rows
                val groups = shown.mapNotNull { src ->
                    if (left <= 0) return@mapNotNull null
                    val items = src.items.take(left)
                    left -= items.size
                    src to items
                }
                groups.forEachIndexed { gi, (src, items) ->
                    ListRow(
                        src.label,
                        trailing = { Badge(src.count.toString(), tone = BadgeTone.Accent) },
                        divider = true,
                        onClick = { go(NeedsYouMap.fallback(src)) },
                    )
                    items.forEachIndexed { i, it ->
                        it.card?.let { qc ->
                            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                it.detail.takeIf(String::isNotBlank)?.let { d -> LinkButton(d, onClick = { go(NeedsYouMap.open(it, src)) }) }
                                androidx.compose.runtime.key(qc.id) {
                                    dev.outis.app.feature.questions.QuestionCardBox(qc, questionsApi, onChanged = { vm.refresh() },
                                        openNote = { path -> go(NeedsOpen(NeedsTarget.Feature("notes", path))) },
                                        toast = { m -> vm.message = m }, onStale = { vm.refresh() })
                                }
                                DecisionFoot(it, vm)
                            }
                            return@forEachIndexed
                        }
                        it.run?.let { lr ->
                            val overview = { go(NeedsOpen(NeedsTarget.Feature("projects", dev.outis.app.feature.projects.withRun("${lr.projectId}/overview", lr.runId))).seen(dev.outis.app.core.network.Seen.NEEDS_YOU, it.key)) }
                            Column(Modifier.fillMaxWidth().clickable(onClick = overview).padding(horizontal = Space.gutter, vertical = Space.sm),
                                verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                Text(it.detail.ifBlank { it.title }, style = MaterialTheme.typography.bodyMedium)
                                dev.outis.app.feature.projects.RunControlBar(leadApi, lr.projectId, lr.runId, lr.control, null, dev.outis.app.feature.projects.LeadLimits.CAPS,
                                    onChanged = { vm.refresh() },
                                    onOpen = { tab -> go(NeedsOpen(NeedsTarget.Feature("projects", dev.outis.app.feature.projects.withRun("${lr.projectId}/${if (tab == "review") "review" else "overview"}", lr.runId)))) },
                                    toast = { m -> vm.message = m }, showStop = false)
                                DecisionFoot(it, vm)
                            }
                            return@forEachIndexed
                        }
                        it.answer?.let { a ->
                            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                AnsweredRow(a, vm, go, dismiss = false)
                                DecisionFoot(it, vm)
                            }
                            return@forEachIndexed
                        }
                        val q = it.question
                        if (EntityQuestions.isCard(src.key) && q != null) {
                            EntityQuestionCard(q, onAnswer = { option, text, act, onError -> vm.answerQuestion(it, q, option, text, act, onError) },
                                onOpen = q.link?.let { link -> { go(NeedsYouMap.open(link, src).seen(dev.outis.app.core.network.Seen.NEEDS_YOU, it.key)) } },
                                seen = it.seen, canLater = it.snooze)
                            SeenDiffBlock(it.seen.diff, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                            return@forEachIndexed
                        }
                        ListRow(
                            it.title.ifBlank { "Item" },
                            subtitle = it.detail.takeIf(String::isNotBlank),
                            subtitleLines = 1,
                            divider = it.seen.diff.isEmpty() && !it.appliable && (gi < groups.size - 1 || i < items.size - 1),
                            onClick = { go(NeedsYouMap.open(it, src)) },
                            trailing = {
                                SeenBadge(it.seen)
                                if (it.snooze) OutisIconButton(OutisIcons.Clock, contentDescription = DECIDE_LATER, onClick = { vm.later(it) })
                                if (it.dismissable && !it.appliable) OutisIconButton(OutisIcons.Close, contentDescription = "Dismiss", onClick = { vm.dismiss(it) })
                            },
                        )
                        NeedsChange(it, onApply = { vm.apply(it) }, onDismiss = { vm.dismiss(it) })
                        SeenDiffBlock(it.seen.diff, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                    }
                }
                val total = n?.total ?: 0
                val drawn = groups.sumOf { (_, items) -> items.sumOf { x -> x.weight } }
                if (total > drawn && drawn > 0) Muted("and ${total - drawn} more")
            }
        }
    }
}

/** Decide later's words (spec `inbox.decide_later_label`). */
private val DECIDE_LATER: String get() = dev.outis.app.core.network.AppSpecs.current.inbox.decideLaterLabel.ifBlank { "Decide later" }

/** What an item changes ([NeedsItem.lines]) and its Apply / Dismiss, below its row; nothing for other items. */
@Composable
internal fun NeedsChange(item: NeedsItem, onApply: () -> Unit, onDismiss: () -> Unit) {
    if (item.lines.isEmpty() && !item.appliable) return
    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        item.lines.forEach { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        if (item.appliable) androidx.compose.foundation.layout.Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Apply", onClick = onApply, small = true)
            if (item.dismissable) GhostButton("Dismiss", onClick = onDismiss, icon = OutisIcons.Close, small = true)
        }
    }
}

/** A card's seen mark, Decide later and Dismiss (sources with one; cards draw their own answer buttons above it). */
@Composable
private fun DecisionFoot(item: NeedsItem, vm: TodayViewModel) {
    if (!item.seen.any && !item.snooze && !item.dismissable) return
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        androidx.compose.foundation.layout.Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            SeenBadge(item.seen)
            androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
            if (item.snooze) GhostButton(DECIDE_LATER, onClick = { vm.later(item) }, icon = OutisIcons.Clock, small = true)
            if (item.dismissable) GhostButton("Dismiss", onClick = { vm.dismiss(item) }, icon = OutisIcons.Close, small = true)
        }
        SeenDiffBlock(item.seen.diff)
    }
}

/** Record actions a Running work row runs in place. */
private val TODAY_ROW_ACTIONS = setOf("stop", "cancel", "resume", "pause")

/** Running (Home card `running`, GET /api/status): live records; "Counts only" = running / waiting on you. The header and "and N more" open the Running window. */
@Composable
private fun RunningCard(vm: TodayViewModel, e: WidgetEntry?, onOpen: (String) -> Unit, onOpenHref: (String) -> Unit, onStopAll: () -> Unit, openAll: () -> Unit) {
    val r = vm.running.value
    val counts = e?.countsOnly == true
    if (!counts && r != null && r.records.isEmpty() && vm.running.error == null) return
    OutisCard(
        cardPad, title = "Running", icon = OutisIcons.Agent, count = r?.total?.takeIf { it > 0 },
        headerAction = { if ((r?.total ?: 0) > 0) LinkButton("Stop all", onClick = onStopAll, danger = true) },
        onClick = openAll,
        contentPadding = PaddingValues(0.dp),
    ) {
        SliceBody(vm.running, vm::refresh, { !counts && it.records.isEmpty() }, "Nothing is running.") { run ->
            if (counts) {
                val waiting = run.records.count { it.state == "waiting_you" }
                ListRow("${run.total} running", meta = if (waiting > 0) "$waiting waiting on you" else null)
                return@SliceBody
            }
            var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
            LaunchedEffect(run) { while (true) { delay(1000); now = System.currentTimeMillis() } }
            val rows = run.records.take(e?.int("rows", 5) ?: 5)
            rows.forEachIndexed { i, rec ->
                ListRow(
                    rec.title.ifBlank { rec.text() },
                    subtitle = dev.outis.app.feature.status.StatusText.meta(rec, now).ifBlank { null },
                    subtitleLines = 1,
                    trailing = {
                        Badge(rec.text(), tone = dev.outis.app.feature.status.StatusText.tone(rec.state))
                        rec.action?.takeIf { it.kind in TODAY_ROW_ACTIONS }?.let { a ->
                            LinkButton(a.label.ifBlank { a.kind }, onClick = { vm.statusAction(rec) }, danger = a.kind == "stop")
                        }
                    },
                    divider = i < rows.size - 1 || run.records.size > rows.size,
                    onClick = rec.sessionId?.let { sid -> { onOpen(sid) } }
                        ?: rec.href?.takeIf { it.isNotBlank() }?.let { h -> { onOpenHref(h) } },
                )
            }
            if (run.records.size > rows.size) LinkButton("and ${run.records.size - rows.size} more", onClick = openAll, modifier = Modifier.padding(horizontal = Space.gutter))
        }
    }
}

/** Projects (Home card `projects`, GET /api/home/projects): active projects by last activity; a row opens the project. */
@Composable
private fun ProjectsCard(vm: TodayViewModel, e: WidgetEntry?, open: (String?) -> Unit) {
    val p = vm.projects.value
    val counts = e?.countsOnly == true
    OutisCard(cardPad, title = "Projects", icon = OutisIcons.Folder, count = p?.count?.takeIf { it > 0 }, onClick = { open(null) },
        contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.projects, vm::refresh, { !counts && it.items.isEmpty() }, "No active projects.") { list ->
            if (counts) {
                ListRow("${list.count} active", meta = listOfNotNull("${list.leadRunning} lead running",
                    list.waiting.takeIf { it > 0 }?.let { "$it waiting on you" }).joinToString(" · "))
                return@SliceBody
            }
            list.items.forEachIndexed { i, pr ->
                val lead = pr.lead
                ListRow(
                    pr.name.ifBlank { "Project" },
                    subtitle = listOf("${pr.chats} ${if (pr.chats == 1) "chat" else "chats"}", relativeTime(pr.lastActivity)).filter(String::isNotBlank).joinToString(" · "),
                    subtitleLines = 1,
                    trailing = if (lead != null) ({ Badge(lead.text(), tone = dev.outis.app.feature.status.StatusText.tone(lead.state)) }) else null,
                    divider = i < list.items.size - 1 || list.count > list.items.size,
                    onClick = { open(pr.id) },
                )
            }
            if (list.count > list.items.size) Muted("and ${list.count - list.items.size} more")
        }
    }
}

/** Saved filter (Home card `task_filter`, hidden by default; GET /api/home/task-filter): the picked saved
 * filter's count and first tasks, tick with Undo, a row opens the task, Open filter the view; Counts only = one
 * line. */
@Composable
private fun TaskFilterCard(vm: TodayViewModel, e: WidgetEntry?, today: java.time.LocalDate, open: (String) -> Unit, openFilter: (String) -> Unit, onPick: () -> Unit) {
    val c = vm.taskFilter.value
    val ok = c != null && c.configured && !c.missing
    OutisCard(cardPad, title = c?.name?.takeIf { ok && it.isNotBlank() } ?: "Saved filter", icon = TasksIcons.Filter,
        count = c?.count?.takeIf { ok && it > 0 }, contentPadding = PaddingValues(0.dp),
        headerAction = if (ok) ({ LinkButton("Open filter", onClick = { openFilter(c!!.id) }) }) else null) {
        SliceBody(vm.taskFilter, vm::refresh, { false }, "") { card ->
            if (!card.configured || card.missing) {
                ListRow(if (card.missing) "That filter was deleted." else "No filter picked.", trailing = { LinkButton("Pick a filter", onClick = onPick) })
                return@SliceBody
            }
            if (e?.countsOnly == true) {
                ListRow("${card.count} ${if (card.count == 1) "task" else "tasks"}" + if (card.overdue > 0) " · ${card.overdue} overdue" else "")
                return@SliceBody
            }
            if (card.items.isEmpty()) { Muted("No tasks match this filter."); return@SliceBody }
            card.items.forEach { t ->
                TaskRow(t, 0, today, showList = true, onClick = { open(t.id) }, onLongClick = null,
                    onToggle = { if (t.isOpen) vm.complete(t.id, t.title) else open(t.id) })
            }
            if (card.count > card.items.size) Muted("and ${card.count - card.items.size} more")
        }
    }
}

/**
 * Coming up (Home card `coming_up`, GET /api/timeline/upcoming): open goals and deadlines of entities, projects and
 * pages, overdue first and flagged; a row opens its subject. "Counts only": one line. Tasks shows the full list.
 */
@Composable
private fun ComingUpCard(vm: TodayViewModel, e: WidgetEntry?, open: (dev.outis.app.feature.timeline.TimelineEntry) -> Unit, openAll: () -> Unit) {
    val list = vm.comingUp.value
    val overdue = list?.count { it.overdue } ?: 0
    OutisCard(cardPad, title = "Coming up", icon = OutisIcons.Milestone, count = list?.size?.takeIf { it > 0 }, contentPadding = PaddingValues(0.dp),
        headerAction = { LinkButton("Show all", onClick = openAll) }) {
        SliceBody(vm.comingUp, vm::refresh, { e?.countsOnly != true && it.isEmpty() }, "No goals or deadlines coming up.") { all ->
            if (e?.countsOnly == true) {
                ListRow("${all.size} coming up" + if (overdue > 0) " · $overdue overdue" else "")
                return@SliceBody
            }
            val (rows, more) = HomeCards.comingUpRows(all, e?.int("rows", dev.outis.app.feature.timeline.ComingUp.ROWS) ?: dev.outis.app.feature.timeline.ComingUp.ROWS)
            rows.forEachIndexed { i, entry ->
                ListRow(
                    dev.outis.app.feature.timeline.TimelineLogic.title(entry),
                    subtitle = dev.outis.app.feature.timeline.ComingUp.subtitle(entry),
                    subtitleLines = 1,
                    trailing = if (entry.overdue) ({ Badge("Overdue", tone = BadgeTone.Error) }) else null,
                    divider = i < rows.size - 1 || more > 0,
                    onClick = { open(entry) },
                )
            }
            if (more > 0) Muted("and $more more")
        }
    }
}

/** New in knowledge (Home card `knowledge_new`, GET /api/seen counts): one row per list with New items; a row opens that list. */
@Composable
private fun KnowledgeCard(vm: TodayViewModel, e: WidgetEntry?, open: (String) -> Unit) {
    val lists = vm.knowledge.value
    val total = lists?.sumOf { it.count } ?: 0
    OutisCard(cardPad, title = "New in knowledge", icon = OutisIcons.Sparkles, count = total.takeIf { it > 0 }, contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.knowledge, vm::refresh, { e?.countsOnly != true && it.isEmpty() }, "Nothing new since you last looked.") { ks ->
            if (e?.countsOnly == true) {
                ListRow("$total new in knowledge")
                return@SliceBody
            }
            ks.forEachIndexed { i, k ->
                ListRow(HomeCards.knowledgeTitle(k), chevron = true, divider = i < ks.size - 1,
                    onClick = { open(HomeCards.knowledgeFeature(k.kind)) })
            }
        }
    }
}

/** Quick add (Home card `capture`, hidden by default): explicit Wiki page / Task buttons, no parsing of the text. */
@Composable
private fun CaptureCard(vm: TodayViewModel, open: (String, String?) -> Unit) {
    var text by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun add(kind: dev.outis.app.feature.widgets.QuickAdd.Kind) {
        if (text.isBlank() || busy) return
        busy = true
        scope.launch {
            if (vm.capture(kind, text, open)) text = ""
            busy = false
        }
    }
    OutisCard(cardPad, title = "Quick add", icon = OutisIcons.Plus) {
        dev.outis.app.core.ui.components.OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), placeholder = "Write it down…",
            singleLine = false, minLines = 2, maxLines = 6, enabled = !busy)
        androidx.compose.foundation.layout.Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Wiki page", onClick = { add(dev.outis.app.feature.widgets.QuickAdd.Kind.PAGE) }, small = true, enabled = text.isNotBlank() && !busy)
            GhostButton("Task", onClick = { add(dev.outis.app.feature.widgets.QuickAdd.Kind.TASK) }, small = true, enabled = text.isNotBlank() && !busy)
        }
    }
}

/** The events strip: today's (and the days ahead's) events as small cards in a row (tap: the event in the Calendar). */
@Composable
private fun EventsStrip(vm: TodayViewModel, e: WidgetEntry?, open: (String?) -> Unit) {
    val events = vm.todayRows.value.orEmpty().filter { !it.isTask }
    val days = e?.int("days", 1) ?: 7
    val counts = e?.countsOnly == true
    SectionHeader("Events", count = events.size.takeIf { it > 0 }, action = { LinkButton("Calendar", onClick = { open(null) }) })
    when {
        !vm.todayRows.loaded && vm.todayRows.value == null -> LoadingState()
        vm.todayRows.value == null && vm.todayRows.error != null -> ErrorState(vm.todayRows.error!!, onRetry = vm::refresh)
        events.isEmpty() -> OutisCard(Modifier.padding(horizontal = Space.gutter)) {
            Text(if (days > 1) "No events in the next $days days." else "Nothing on the calendar today.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.muted)
        }
        counts -> Text("${events.size} " + (if (events.size == 1) "event" else "events") + if (days > 1) " in the next $days days" else " today",
            style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = Space.gutter + Space.xs))
        else -> LazyRow(contentPadding = PaddingValues(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            items(events, key = { "ev:" + (it.uid ?: it.id) + it.start }) { e ->
                OutisCard(Modifier.widthIn(min = 140.dp, max = 220.dp), onClick = { open((e.uid ?: e.id)?.takeIf(String::isNotBlank)) }) {
                    Text(
                        dayOf(e.day ?: e.start) + " · " + if (e.allDay) "all day" else timeOf(e.start),
                        style = OutisText.meta, color = MaterialTheme.colorScheme.accent, maxLines = 1,
                    )
                    Spacer(Modifier.height(Space.xxs))
                    Text(e.title.ifBlank { "(no title)" }, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    val where = e.location.ifBlank { e.calendar.orEmpty() }
                    if (where.isNotBlank()) Text(where, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

/**
 * Overdue and Today groups of task rows (complete in place), up to the widget's Rows with "and N more" (opens
 * Tasks); "Counts only" shows the numbers (ui/boot/homeDashboard.js RENDERERS.today).
 */
private fun androidx.compose.foundation.lazy.LazyListScope.tasksSections(
    vm: TodayViewModel, e: WidgetEntry?, today: LocalDate, open: (String) -> Unit, openAll: () -> Unit,
) {
    val slice = vm.tasks
    val list = slice.value
    val limit = e?.int("rows", 5) ?: Int.MAX_VALUE
    when {
        !slice.loaded && list == null -> { item("t-h") { SectionHeader("Today") }; item("t-load") { LoadingState() } }
        list == null && slice.error != null -> { item("t-h") { SectionHeader("Today") }; item("t-err") { ErrorState(slice.error, onRetry = vm::refresh) } }
        e?.countsOnly == true -> {
            val rows = list.orEmpty()
            val overdue = rows.count { TasksFormat.isOverdue(it, today) }
            item("t-h") { SectionHeader("Today", count = rows.size.takeIf { it > 0 }) }
            item("t-counts") {
                OutisCard(cardPad, onClick = openAll, contentPadding = PaddingValues(0.dp)) {
                    ListRow("${rows.size - overdue} due today", meta = if (overdue > 0) "$overdue overdue" else null, chevron = true, onClick = openAll)
                }
            }
        }
        else -> {
            val rows = list.orEmpty()
            val overdueAll = rows.filter { TasksFormat.isOverdue(it, today) }
            val overdue = overdueAll.take(limit)
            val todays = (rows - overdueAll.toSet()).take((limit - overdue.size).coerceAtLeast(0))
            val hidden = rows.size - overdue.size - todays.size
            if (overdue.isNotEmpty()) {
                item("o-h") { SectionHeader("Overdue", count = overdueAll.size) }
                cardItems(overdue, key = { "o:" + it.id }) { t ->
                    TaskRow(t, 0, today, showList = true, onClick = { open(t.id) }, onLongClick = { open(t.id) }, onToggle = { vm.complete(t.id, t.title) })
                }
            }
            item("t-h") { SectionHeader("Today", count = (rows.size - overdueAll.size).takeIf { it > 0 }) }
            if (rows.size == overdueAll.size) item("t-empty") { EmptyState("Nothing due today.", icon = TasksIcons.Sun) }
            cardItems(todays, key = { "t:" + it.id }) { t ->
                TaskRow(t, 0, today, showList = true, onClick = { open(t.id) }, onLongClick = { open(t.id) }, onToggle = { vm.complete(t.id, t.title) })
            }
            if (hidden > 0) item("t-more") { LinkButton("and $hidden more", onClick = openAll, modifier = Modifier.padding(horizontal = Space.gutter)) }
        }
    }
}

/** Dated tasks of the days ahead from the merged Today rows ("Next N days"; the web's Today widget day groups). */
private fun androidx.compose.foundation.lazy.LazyListScope.laterSection(vm: TodayViewModel, e: WidgetEntry?, today: LocalDate, open: (String) -> Unit) {
    if (e?.countsOnly == true) return
    val days = e?.int("days", 1) ?: 7
    val shown = vm.tasks.value.orEmpty().map { it.id }.toSet()
    val later = vm.todayRows.value.orEmpty().filter { it.isTask && !it.overdue && it.id != null && it.id !in shown }.distinctBy { it.id }
    if (later.isEmpty()) return
    item("n-h") { SectionHeader(if (days > 1) "Next $days days" else "Also today", count = later.size) }
    cardItems(later, key = { "n:" + it.id }) { a ->
        ListRow(
            a.title.ifBlank { "(untitled)" },
            subtitle = a.list,
            leading = { PriorityCheckBox(false, a.priority, a.title) { vm.complete(a.id!!, a.title) } },
            meta = dayOf(a.day ?: a.start, today) + if (a.allDay) "" else " " + timeOf(a.start),
            onClick = { open(a.id!!) },
        )
    }
}

/**
 * Mail: unread and urgent counts, and with "Titles" the newest unread rows (tap: that message); skipped without a
 * mail account, as the web (ui/boot/homeDashboard.js RENDERERS.mail). [open] gets an Email arg (`INBOX:<uid>`) or null.
 */
@Composable
private fun MailCard(vm: TodayViewModel, e: WidgetEntry?, open: (String?) -> Unit) {
    val m = vm.mail.value
    if (m != null && !m.configured && vm.mail.error == null) return
    OutisCard(cardPad.padding(top = Space.md), title = "Mail", icon = TodayIcons.Mail, count = m?.unread?.takeIf { it > 0 }, onClick = { open(null) },
        contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.mail, vm::refresh, { false }, "") { s ->
            val emails = s.emails
            if (e?.countsOnly == true || emails == null) {
                ListRow("${s.unread} unread", meta = if (s.urgent > 0) "${s.urgent} urgent" else null, divider = emails == null && e?.countsOnly != true)
                if (emails == null && e?.countsOnly != true) Muted("Rows show once the inbox has been opened.")
            } else if (emails.isEmpty()) {
                Muted(if (s.unread > 0) "Unread mail is not indexed yet." else "No unread mail.")
            } else {
                emails.forEachIndexed { i, em ->
                    ListRow(
                        em.subject.ifBlank { "(no subject)" },
                        subtitle = listOf(em.from, relativeTime(em.date)).filter(String::isNotBlank).joinToString(" · "),
                        subtitleLines = 1,
                        divider = i < emails.size - 1 || s.urgent > 0 || s.unread > emails.size,
                        onClick = { open("INBOX:" + em.uid) },
                    )
                }
                val tail = listOfNotNull(s.urgent.takeIf { it > 0 }?.let { "$it urgent" }, s.unread.takeIf { it > emails.size }?.let { "$it unread in all" })
                if (tail.isNotEmpty()) Muted(tail.joinToString(" · "))
            }
        }
    }
}

/** Recent chats: the latest active chats, or with "Counts only" active today / this week (no names). */
@Composable
private fun RecentCard(vm: TodayViewModel, e: WidgetEntry?, open: (String) -> Unit) {
    OutisCard(cardPad, title = "Recent chats", icon = OutisIcons.Chat, contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.recent, vm::refresh, { e?.countsOnly != true && it.chats.isEmpty() }, "No chats yet.") { r ->
            if (e?.countsOnly == true) {
                ListRow("${r.today ?: 0} active today", meta = "${r.week ?: 0} this week")
            } else {
                r.chats.forEachIndexed { i, c ->
                    ListRow(c.name.ifBlank { "Chat" }, meta = relativeTime(c.lastAt), chevron = true, divider = i < r.chats.size - 1, onClick = { open(c.id) })
                }
            }
        }
    }
}

/** Model hosts: problems only, else "N hosts answering" (ui/boot/homeDashboard.js RENDERERS.model_hosts); tap shows detail. */
@Composable
private fun HostsCard(vm: TodayViewModel) {
    val hosts = vm.hosts.value
    var openHost by remember { mutableStateOf<String?>(null) }
    OutisCard(cardPad, title = "Model hosts", icon = TodayIcons.Server, count = hosts?.count { it.answering }?.takeIf { hosts.isNotEmpty() },
        contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.hosts, vm::refresh, { it.isEmpty() }, "No model hosts are set up.") { list ->
            val problems = list.filter { it.isProblem }
            val answering = list.count { it.answering }
            if (problems.isEmpty()) {
                val unchecked = list.size - answering
                ListRow("$answering " + if (answering == 1) "host answering" else "hosts answering", meta = if (unchecked > 0) "$unchecked not checked yet" else null)
            } else {
                problems.forEachIndexed { i, h ->
                    val text = h.problem ?: "${h.name}: ${h.state}"
                    ListRow(
                        h.name, subtitle = text, subtitleLines = 2,
                        danger = h.state == "down" || h.state == "error",
                        divider = i < problems.size - 1 || openHost == h.name,
                        onClick = { openHost = if (openHost == h.name) null else h.name },
                    )
                    if (openHost == h.name) {
                        val lines = buildList {
                            add("State: " + (HOST_STATE_LABEL[h.state] ?: h.state) + (if (h.full) " (all slots busy)" else "") + if (h.stale) ", last check is old" else "")
                            h.latencyMs?.let { add("Answer time: $it ms") }
                            if (h.loaded.isNotEmpty()) add("Loaded: " + h.loaded.take(4).joinToString(", ") + if (h.loaded.size > 4) " +${h.loaded.size - 4}" else "")
                            add("An admin manages model hosts; pick another model meanwhile.")
                        }
                        Muted(lines.joinToString("\n"))
                    }
                }
            }
        }
    }
}

private val HOST_STATE_LABEL = mapOf("ok" to "Answering", "down" to "Down", "error" to "Error", "waking" to "Waking up", "unknown" to "Not checked yet")

/** Weather: now and three days for the stored city; "Set city" without one (ui/boot/homeDashboard.js RENDERERS.weather). */
@Composable
private fun WeatherCard(vm: TodayViewModel, onSetCity: () -> Unit) {
    OutisCard(cardPad, title = "Weather", icon = TodayIcons.Weather, contentPadding = PaddingValues(0.dp)) {
        SliceBody(vm.weather, vm::refresh, { false }, "") { wx ->
            when {
                !wx.configured -> {
                    Muted("Pick a city to see the forecast.")
                    GhostButton("Set city", onClick = onSetCity, small = true, modifier = Modifier.padding(start = Space.md, bottom = Space.md))
                }
                wx.temp == null && wx.days.isEmpty() -> Muted(wx.error ?: "No forecast.")
                else -> {
                    ListRow(
                        TodayWidgets.temp(wx.temp, wx.tempUnit) + "  " + wx.label,
                        subtitle = listOf(wx.location, wx.wind?.let { "wind ${Math.round(it)} ${wx.windUnit}".trim() }.orEmpty()).filter(String::isNotBlank).joinToString(" · "),
                        divider = wx.days.isNotEmpty(),
                    )
                    wx.days.forEachIndexed { i, d ->
                        ListRow(
                            dayOf(d.date),
                            subtitle = listOf(d.label, d.precip?.let { "$it%" }.orEmpty()).filter(String::isNotBlank).joinToString(" · "),
                            meta = TodayWidgets.temp(d.max, wx.tempUnit) + " / " + TodayWidgets.temp(d.min, wx.tempUnit),
                            divider = i < wx.days.size - 1,
                        )
                    }
                }
            }
        }
    }
}

/**
 * Automations: the newest run of each automation that ran today or is still unread (ui/boot/homeDashboard.js
 * RENDERERS.automations); tap opens that run's view, marked read. "Counts only": ran / unread / failed.
 */
@Composable
private fun AutomationsCard(vm: TodayViewModel, e: WidgetEntry?, go: (NeedsOpen) -> Unit, openAll: () -> Unit) {
    val a = vm.autos.value
    OutisCard(
        cardPad, title = "Automations", icon = AutomationsIcons.Automations, count = a?.count?.takeIf { it > 0 }, onClick = openAll,
        headerAction = { if ((a?.unread ?: 0) > 0) LinkButton("Mark all read", onClick = vm::markAllRead) },
        contentPadding = PaddingValues(0.dp),
    ) {
        SliceBody(vm.autos, vm::refresh, { e?.countsOnly != true && it.items.isEmpty() }, "No automation ran today.") { r ->
            if (e?.countsOnly == true) {
                val failed = r.items.count { it.bad }
                ListRow("${r.count} ran", meta = listOfNotNull("${r.unread} unread", failed.takeIf { it > 0 }?.let { "$it failed" }).joinToString(" · "))
            } else {
                r.items.forEachIndexed { i, run ->
                    ListRow(
                        run.name, subtitle = TodayAutomations.subtitle(run), subtitleLines = 2,
                        meta = runTime(run.finishedAt, r.day),
                        divider = i < r.items.size - 1 || r.count > r.items.size,
                        onClick = { go(TodayAutomations.open(run)) },
                        trailing = {
                            if (run.bad) Badge(run.statusLabel.ifBlank { "Failed" }.lowercase(), tone = BadgeTone.Error)
                            if (run.unread) Badge("new", tone = BadgeTone.Accent)
                        },
                    )
                }
                if (r.count > r.items.size) Muted("and ${r.count - r.items.size} more")
            }
        }
    }
}

/** "06:00" for a run that finished on [day], else "Mon 3 Nov 06:00". */
internal fun runTime(iso: String?, day: String?): String {
    if (iso.isNullOrBlank()) return ""
    val local = attempt { OffsetDateTime.parse(iso).atZoneSameInstant(ZoneId.systemDefault()) }.getOrNull() ?: return timeOf(iso)
    val t = DateText.time(local)
    return if (day == null || local.toLocalDate().toString() == day) t else "${DateText.weekdayMonthDay(local)}, $t"
}


/** "14:30" in the phone's zone for an ISO date-time; the input when it does not parse. */
internal fun timeOf(iso: String?): String {
    if (iso.isNullOrBlank()) return ""
    return attempt { OffsetDateTime.parse(iso).atZoneSameInstant(ZoneId.systemDefault()).let { DateText.time(it) } }
        .recoverCatching { DateText.time(LocalDateTime.parse(iso.removeSuffix("Z"))) }
        .getOrDefault(iso)
}

/** "Today", "Tomorrow" or "Wed 22 Oct" for an ISO date or date-time. */
internal fun dayOf(iso: String?, today: LocalDate = LocalDate.now()): String {
    if (iso.isNullOrBlank()) return ""
    val d = attempt { LocalDate.parse(iso.take(10)) }.getOrNull() ?: return iso
    return when (d) {
        today -> "Today"
        today.plusDays(1) -> "Tomorrow"
        else -> DateText.weekdayMonthDay(d)
    }
}
