package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.rememberLoad
import androidx.compose.foundation.layout.Arrangement
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import java.time.Instant

/** Row actions shared by the list's action sheet and the detail screen (web automations/actions.js). */
internal class AutomationActions(
    private val api: AutomationsApi,
    private val scope: CoroutineScope,
    private val snackbar: SnackbarHostState,
    private val reload: () -> Unit,
) {
    /** A confirm waiting to be shown ([PendingConfirmDialog]). */
    val pending = mutableStateOf<PendingConfirm?>(null)

    private fun call(done: String?, block: suspend () -> Unit) {
        scope.runAction(snackbar, done, always = reload) { block() }
    }

    fun runNow(a: Automation, force: Boolean = false) = call(if (force) "Started" else "Automation started") { api.runNow(a.id, force) }
    fun stop(a: Automation) = call("Stopping") { api.stop(a.id) }
    /** Dry run and "Run again with this input". */
    fun dryRun(a: Automation) = call("Test started: nothing is changed or delivered") { api.dryRun(a.id) }
    fun rerun(runId: String, dryRun: Boolean) =
        call(if (dryRun) "Test started with that input: nothing is changed or delivered" else "Started again with that input") { api.rerun(runId, dryRun) }
    fun setEnabled(a: Automation, enabled: Boolean) = call(if (enabled) "Resumed" else "Paused") { api.setEnabled(a.id, enabled) }
    fun dismissFailure(a: Automation) = call("Failure dismissed") { api.dismissFailure(a.id) }
    /** No repeats: forget the remembered reported items. */
    fun forgetReported(a: Automation) = call("Reported items forgotten") { api.forgetReported(a.id) }
    /** Adjust: open the automation's chat (from a run: a line naming [runId]) with [open]. */
    fun adjust(automationId: String, runId: String?, open: (String) -> Unit) {
        scope.launch {
            val sid = try { api.adjust(automationId, runId) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            if (sid.isNotBlank()) open(sid)
        }
    }
    /** Failure alert mute; [days] for a timed mute. */
    fun mute(a: Automation, mode: String, days: Long = 0) = call(if (mode == "off") "Failure alerts on again" else "Failure alerts muted") {
        api.mute(a.id, mode, if (mode == "until") Instant.now().plusSeconds(days * 86_400).toString() else null)
    }

    /** Held call answers; toasts as web automations/actions.js:97-195. */
    fun approveHeld(a: Automation, h: HeldCall, remember: Boolean) =
        call(when {
            h.replyRunId != null -> if (remember) "Approved and remembered — answering your reply again" else "Approved — answering your reply again"
            remember -> "Approved and remembered — re-running"
            else -> "Approved — re-running"
        }) { api.approveHeld(a.id, remember, h.heldAt) }
    fun denyRemember(a: Automation, h: HeldCall) = call("Denied and remembered") { api.denyHeld(a.id, true, h.heldAt) }
    fun dismissHeld(a: Automation) = call("Dismissed") { api.dismissHeld(a.id) }
    fun allowTool(a: Automation, h: HeldCall) {
        val name = AutomationLogic.toolLabel(h.tool)
        scope.launch {
            try { api.allowTool(a.id, h.tool) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); reload(); return@launch }
            try {
                api.approveHeld(a.id, false, h.heldAt, via = "allow_tool")
                snackbar.showSnackbar("$name allowed for this automation — re-running")
            } catch (e: Exception) {
                snackbar.showSnackbar("$name allowed for this automation. " + e.userText())
            }
            reload()
        }
    }
    fun removeRule(a: Automation, r: ApprovalRule) = call("Removed") { api.deleteRule(a.id, r.id) }

    /**
     * Delete goes to the Trash with an Undo snackbar (src/automations/routes/automations.py:2018-2027).
     * [onDone] (detail screen) gets whether it was restored; without it the list reloads.
     */
    fun delete(a: Automation, onDone: ((restored: Boolean) -> Unit)? = null) {
        scope.launch {
            val res = try { api.delete(a.id) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            if (onDone == null) reload()
            val undo = res.undo
            var restored = false
            if (undo != null) {
                if (snackbar.trashUndo(if (!a.name.isNullOrBlank()) "Moved ${a.name} to the Trash" else "Automation moved to the Trash", undo.source)) {
                    try { api.restore(undo); restored = true } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                }
            }
            if (onDone != null) onDone(restored) else reload()
        }
    }

    /** "Revert to default" of a modified built-in (web automations/actions.js:71, confirm first). */
    fun revert(a: Automation) {
        pending.value = PendingConfirm("Revert to default", "Revert this built-in automation to its default schedule and settings?", "Revert") {
            call("Reverted to default") { api.revert(a.id) }
        }
    }

    fun setCadence(a: Automation, cadence: String) =
        call(if (cadence == "daily") "Runs every day now" else "Runs every week now") { api.setCadence(a.id, cadence) }

    /** "Clear cache" of a built-in with a cache (web automations/actions.js:82, util.js:146 `CACHE_LABELS`). */
    fun clearCache(a: Automation) {
        val label = AutomationLogic.cacheLabel(a) ?: "cache"
        pending.value = PendingConfirm("Clear cache", "Clear cached $label for this automation?", "Clear") {
            scope.launch {
                try {
                    val data = api.clearCache(a.id)
                    if (data["ok"]?.toString() == "false") throw IllegalStateException(data.js("error") ?: "Clear cache failed")
                    val n = (data.jo("cleared")?.values?.sumOf { (it as? kotlinx.serialization.json.JsonPrimitive)?.content?.toIntOrNull() ?: 0 } ?: 0) + (data.ji("files") ?: 0)
                    snackbar.showSnackbar("Cleared $label" + if (n > 0) " ($n)" else "")
                } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            }
        }
    }

    /**
     * Bulk Pause / Resume of the selected automations (web automations/index.js:842-888): only those in the other state;
     * one toast "Paused 3 automations" or "2 of 3 failed: ...".
     */
    fun bulkPause(items: List<Automation>, pause: Boolean, done: () -> Unit) {
        val ids = items.filter { it.status == (if (pause) "active" else "paused") && (pause || AutomationLogic.canStart(it)) }.map { it.id }
        scope.launch {
            if (ids.isEmpty()) { snackbar.showSnackbar("Nothing to ${if (pause) "pause" else "resume"} in the selection"); return@launch }
            val failed = ids.mapNotNull { id -> attempt { api.setEnabled(id, !pause) }.exceptionOrNull() }
            done(); reload()
            val verb = if (pause) "Paused" else "Resumed"
            snackbar.showSnackbar(
                if (failed.isNotEmpty()) "${failed.size} of ${ids.size} failed: ${failed[0].userText()}"
                else "$verb ${ids.size} automation${if (ids.size == 1) "" else "s"}",
            )
        }
    }

    /** Bulk delete: to the Trash with one Undo for all (web automations/index.js:862 `_automationBulkDelete`, no confirm). */
    fun bulkDelete(items: List<Automation>, done: () -> Unit) {
        scope.launch {
            val undo = mutableListOf<TrashRef>()
            val failed = mutableListOf<Throwable>()
            items.forEach { a -> try { api.delete(a.id).undo?.let(undo::add) } catch (e: Exception) { failed.add(e) } }
            done(); reload()
            val moved = items.size - failed.size
            val why = if (failed.isNotEmpty()) "; ${failed.size} failed: ${failed[0].userText()}" else ""
            val msg = "Moved $moved automation${if (moved == 1) "" else "s"} to the Trash$why"
            if (undo.isNotEmpty()) {
                val r = snackbar.showSnackbar(msg, actionLabel = "Undo", duration = SnackbarDuration.Long)
                if (r == SnackbarResult.ActionPerformed) {
                    try { undo.forEach { api.restore(it) } } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                    reload()
                }
            } else snackbar.showSnackbar(msg)
        }
    }

    /** "Duplicate": the New form pre-filled from the automation (web automations/actions.js:198). */
    fun duplicate(a: Automation, nav: AutoNav) {
        scope.launch {
            try { nav.push(AutoScreen.Form(null, StarterLogic.duplicate(api.getRaw(a.id)))) } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
        }
    }
}

/** Activity lives in the Running window (feature/running); the top bar links there. */
private enum class HomeTab(val label: String) { AUTOMATIONS("Automations"), QUEUE("Queue") }

@Composable
internal fun AutomationsHome(api: AutomationsApi, nav: AutoNav, onBack: (() -> Unit)?, queueFirst: Boolean = false) {
    var tab by rememberSaveable { mutableStateOf(if (queueFirst) HomeTab.QUEUE else HomeTab.AUTOMATIONS) }
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    var newSheet by remember { mutableStateOf(false) }
    var moreSheet by remember { mutableStateOf(false) }
    var pause by remember { mutableStateOf<PauseAll?>(null) }
    var count by remember { mutableIntStateOf(0) }
    var zone by remember { mutableStateOf<String?>(null) }
    var clock by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { pause = attempt { api.pauseAll() }.getOrNull() }
    LaunchedEffect(Unit) { zone = attempt { api.settings().js("automation_timezone") }.getOrNull()?.takeIf { it.isNotBlank() } ?: "UTC" }
    val tickLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(zone) {
        val z = zone ?: return@LaunchedEffect
        while (true) {
            dev.outis.app.core.ui.awaitResumed(tickLifecycle)
            clock = AutomationLogic.zoneClock(z, Instant.now())
            kotlinx.coroutines.delay(30_000)
        }
    }
    Scaffold(
        topBar = {
            OutisTopBar("Automations", onBack = onBack, icon = AutomationsIcons.Automations) {
                OutisIconButton(OutisIcons.Running, "Activity", onClick = { nav.openFeature(dev.outis.app.core.platform.DeepLinks.RUNNING, dev.outis.app.core.platform.DeepLinks.ACTIVITY_ARG) })
                OutisIconButton(AutomationsIcons.Kebab, "More actions", onClick = { moreSheet = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            UnderlineTabs(
                HomeTab.entries.map { TabItem(it.label, count = if (it == HomeTab.AUTOMATIONS && count > 0) count else null) },
                selected = tab.ordinal,
                onSelect = { tab = HomeTab.entries[it] },
            )
            if (tab == HomeTab.AUTOMATIONS) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        listOfNotNull(clock.ifEmpty { null }, if (pause?.paused == true) "All automations are paused." else null).joinToString("\n"),
                        Modifier.weight(1f),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.muted,
                    )
                    PrimaryButton("New automation", onClick = { newSheet = true }, icon = OutisIcons.Plus, small = true)
                }
            }
            when (tab) {
                HomeTab.AUTOMATIONS -> AutomationsList(api, nav, snackbar) { count = it }
                HomeTab.QUEUE -> QueueList(api, nav, snackbar)
            }
        }
    }
    if (newSheet) {
        ActionSheet(
            "New automation",
            listOf(
                SheetAction("From a template", AutomationsIcons.Template) { nav.push(AutoScreen.Starters(describe = false)) },
                SheetAction("With the assistant", AutomationsIcons.Sparkle) { nav.push(AutoScreen.Starters(describe = true)) },
                SheetAction("Blank form", AutomationsIcons.Blank) { nav.push(AutoScreen.Form(null)) },
            ),
            onDismiss = { newSheet = false },
        )
    }
    if (moreSheet) {
        val p = pause
        ActionSheet(
            "Automations",
            buildList {
                if (p != null && p.canChange) {
                    add(SheetAction(if (p.paused) "Resume all" else "Pause all", if (p.paused) AutomationsIcons.Play else AutomationsIcons.Pause) {
                        scope.launch {
                            try {
                                pause = api.setPauseAll(!p.paused)
                                snackbar.showSnackbar(if (!p.paused) "All automations paused" else "All automations resumed")
                            } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                        }
                    })
                }
                if (count > 0) add(SheetAction("Review for updates", OutisIcons.Refresh) { nav.push(AutoScreen.Review("automations")) })
                add(SheetAction("Automation settings", OutisIcons.Settings) { nav.openFeature("settings", "automations") })
            },
            onDismiss = { moreSheet = false },
        )
    }
}

@Composable
private fun AutomationsList(api: AutomationsApi, nav: AutoNav, snackbar: SnackbarHostState, onCount: (Int) -> Unit) {
    val scope = rememberCoroutineScope()
    var items by remember { mutableStateOf<List<Automation>>(emptyList()) }
    var wakeups by remember { mutableStateOf<List<Wakeup>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var filter by rememberSaveable { mutableStateOf(StatusFilter.ALL) }
    var scopeSel by rememberSaveable { mutableStateOf(AutomationScope.MINE) }
    var category by rememberSaveable { mutableStateOf<String?>(null) }
    var tag by rememberSaveable { mutableStateOf<String?>(null) }
    var search by rememberSaveable { mutableStateOf("") }
    var sort by rememberSaveable { mutableStateOf(AutomationSort.NEXT) }
    var sortSheet by remember { mutableStateOf(false) }
    var builtinOpen by rememberSaveable { mutableStateOf(false) }
    var sheetFor by remember { mutableStateOf<Automation?>(null) }
    var selectMode by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf(setOf<String>()) }
    var now by remember { mutableStateOf(Instant.now()) }
    var reloadKey by remember { mutableIntStateOf(0) }
    val reload: () -> Unit = { reloadKey++ }
    val actions = remember(snackbar) { AutomationActions(api, scope, snackbar) { reloadKey++ } }

    var quiet by remember { mutableStateOf(false) }
    dev.outis.app.core.platform.events.OnLive("automations", busy = { selectMode }) { quiet = true; reloadKey++ }
    LaunchedEffect(reloadKey) {
        if (!quiet) loading = true
        quiet = false
        try {
            items = api.list()
            error = null
        } catch (e: Exception) {
            error = e.userText()
        }
        wakeups = attempt { api.wakeups() }.getOrDefault(wakeups)
        now = Instant.now()
        loading = false
        onCount(items.count { !it.isBuiltin })
    }

    val builtinCount = items.count { it.isBuiltin }
    if (builtinCount == 0 && scopeSel == AutomationScope.BUILTIN) scopeSel = AutomationScope.MINE
    val view = remember(items, scopeSel, filter, category, tag, search, sort) {
        val pool = items.filter { (scopeSel == AutomationScope.BUILTIN) == it.isBuiltin }
        val statusPool = pool.filter { AutomationLogic.matches(it, filter) }
        fun visible(src: List<Automation>) = AutomationLogic.sorted(
            src.filter { a ->
                AutomationLogic.matches(a, filter) &&
                    (category == null || AutomationLogic.categoryFor(a) == category) &&
                    (tag == null || a.tags.any { it.equals(tag, ignoreCase = true) }) &&
                    AutomationLogic.matchesSearch(a, search)
            },
            sort,
        )
        HomeView(
            pool = pool,
            shown = visible(pool),
            builtinShown = if (scopeSel == AutomationScope.MINE) visible(items.filter { it.isBuiltin }) else emptyList(),
            attention = items.count { AutomationLogic.matches(it, StatusFilter.ATTENTION) },
            cats = AutomationLogic.categoryCounts(statusPool),
            tags = AutomationLogic.tagCounts(statusPool),
        )
    }
    val pool = view.pool
    val shown = view.shown
    val builtinShown = view.builtinShown
    val attention = view.attention
    val cats = view.cats
    val tags = view.tags

    AutoList(
        loading = loading,
        error = error,
        isEmpty = items.isEmpty() && wakeups.isEmpty(),
        emptyText = "No automations yet. Tap New automation to make one.",
        onRefresh = reload,
        header = {
            item {
                PillRow {
                    if (builtinCount > 0) {
                        AutomationScope.entries.forEach { s ->
                            val n = items.count { (s == AutomationScope.BUILTIN) == it.isBuiltin }
                            Pill(s.label, selected = s == scopeSel, count = n, onClick = { scopeSel = s })
                        }
                    }
                    StatusFilter.entries.forEach { f ->
                        val n = if (f == StatusFilter.ATTENTION && scopeSel == AutomationScope.MINE) attention else pool.count { AutomationLogic.matches(it, f) }
                        if (f != StatusFilter.ATTENTION || n > 0 || filter == f) {
                            Pill(f.label, selected = f == filter, count = n, onClick = { filter = f })
                        }
                    }
                }
            }
            if (cats.size > 1 || tags.isNotEmpty() || category != null || tag != null) item {
                PillRow {
                    AutomationLogic.CATEGORIES.filter { (cats[it] ?: 0) > 0 || it == category }.forEach { c ->
                        Pill(c, selected = c == category, count = cats[c] ?: 0, onClick = { category = if (category == c) null else c })
                    }
                    tags.entries.sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key }).forEach { (t, n) ->
                        Pill("#$t", selected = tag.equals(t, ignoreCase = true), count = n, onClick = { tag = if (tag.equals(t, ignoreCase = true)) null else t })
                    }
                }
            }
            item {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(Space.sm),
                ) {
                    SearchField(search, { search = it }, Modifier.weight(1f), placeholder = "Search name, prompt, tags")
                    GhostButton(sort.label, onClick = { sortSheet = true }, icon = OutisIcons.ChevronDown, small = true)
                    GhostButton(if (selectMode) "Cancel" else "Select", onClick = { selectMode = !selectMode; selected = emptySet() }, small = true)
                }
            }
            if (selectMode) item {
                val visibleIds = (shown + if (builtinOpen) builtinShown else emptyList()).map { it.id }
                val picked = items.filter { it.id in selected }
                Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        androidx.compose.material3.Checkbox(
                            checked = visibleIds.isNotEmpty() && visibleIds.all { it in selected },
                            onCheckedChange = { on -> selected = if (on) visibleIds.toSet() else emptySet() },
                            colors = androidx.compose.material3.CheckboxDefaults.colors(
                                checkedColor = MaterialTheme.colorScheme.primary,
                                uncheckedColor = MaterialTheme.colorScheme.border,
                                checkmarkColor = MaterialTheme.colorScheme.card,
                            ),
                        )
                        Text("All · ${selected.size} selected", style = MaterialTheme.typography.bodySmall)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        GhostButton("Pause", enabled = picked.isNotEmpty(), small = true, onClick = { actions.bulkPause(picked, true) { selectMode = false; selected = emptySet() } })
                        GhostButton("Resume", enabled = picked.isNotEmpty(), small = true, onClick = { actions.bulkPause(picked, false) { selectMode = false; selected = emptySet() } })
                        DangerButton("Move to Trash", enabled = picked.isNotEmpty(), small = true, onClick = { actions.bulkDelete(picked) { selectMode = false; selected = emptySet() } })
                    }
                }
            }
        },
    ) {
        if (wakeups.isNotEmpty() && scopeSel == AutomationScope.MINE) {
            item { SectionHeader("Wakeups", count = wakeups.size) }
            cardItems(wakeups, key = { "w:" + it.id }) { w ->
                WakeupRow(
                    w,
                    onCancel = {
                        scope.launch {
                            try {
                                api.cancelWakeup(w)
                            } catch (e: Exception) {
                                snackbar.showSnackbar(e.userText()); return@launch
                            }
                            reload()
                            val r = snackbar.showSnackbar("Wakeup cancelled", actionLabel = "Undo", duration = SnackbarDuration.Long)
                            if (r == SnackbarResult.ActionPerformed) {
                                try { api.restoreWakeup(w) } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                                reload()
                            }
                        }
                    },
                    onOpenChat = { nav.openChat(w.sessionId) },
                )
            }
        }
        val filtering = filter != StatusFilter.ALL || search.isNotBlank() || category != null || tag != null
        item { SectionHeader(if (scopeSel == AutomationScope.BUILTIN) "Built-in" else "My automations", count = shown.size) }
        if (shown.isEmpty()) item {
            Column {
                Text(
                    if (filtering) "None of your automations match these filters." else "None yet.",
                    Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.muted,
                )
                if (filtering) LinkButton("Clear filters", onClick = {
                    filter = StatusFilter.ALL; search = ""; category = null; tag = null
                }, modifier = Modifier.padding(horizontal = Space.gutter))
            }
        }
        val rowFor: @Composable (Automation) -> Unit = { a ->
            AutomationRow(
                a, now,
                onOpen = { if (selectMode) selected = if (a.id in selected) selected - a.id else selected + a.id else nav.push(AutoScreen.Detail(a.id)) },
                onMenu = { sheetFor = a },
                onToggle = { actions.setEnabled(a, it) },
                checked = if (selectMode) a.id in selected else null,
            )
        }
        val byCat = AutomationLogic.categoryGroups(shown, category)
        if (byCat == null) cardItems(shown, key = { it.id }) { a -> rowFor(a) }
        else byCat.forEach { (cat, list) ->
            item(key = "cat:$cat") {
                Text(
                    "$cat (${list.size})",
                    Modifier.padding(start = Space.gutter + Space.xs, end = Space.gutter, top = Space.sm, bottom = Space.xs),
                    style = dev.outis.app.core.ui.OutisText.meta,
                    color = MaterialTheme.colorScheme.muted,
                )
            }
            cardItems(list, key = { it.id }) { a -> rowFor(a) }
        }
        if (builtinShown.isNotEmpty()) {
            item {
                CollapsibleSectionHeader("Built-in", expanded = builtinOpen, onToggle = { builtinOpen = !builtinOpen }, count = builtinShown.size)
            }
            if (builtinOpen) {
                cardItems(builtinShown, key = { "b:" + it.id }) { a -> rowFor(a) }
            }
        }
    }

    sheetFor?.let { a ->
        ActionSheet(a.name, rowActions(a, nav, actions, onSelect = { selectMode = true; selected = selected + a.id }), onDismiss = { sheetFor = null })
    }
    PendingConfirmDialog(actions)
    if (sortSheet) {
        ActionSheet("Sort", AutomationSort.entries.map { s -> SheetAction(s.label, if (s == sort) OutisIcons.Check else null) { sort = s } }, onDismiss = { sortSheet = false })
    }
}

/**
 * The row menu (web automations/index.js:770-795): Open, Run now / Stop, Edit, Pause / Resume, Open chat, Select, Dismiss
 * failure, Duplicate, Revert to default, Clear cache, Delete.
 */
internal fun rowActions(
    a: Automation,
    nav: AutoNav,
    actions: AutomationActions,
    includeOpen: Boolean = true,
    onDelete: (() -> Unit)? = null,
    onSelect: (() -> Unit)? = null,
): List<SheetAction> = buildList {
    val st = AutomationLogic.state(a)
    if (includeOpen) add(SheetAction("Open", AutomationsIcons.Open) { nav.push(AutoScreen.Detail(a.id)) })
    if (st == AutomationState.RUNNING) add(SheetAction("Stop", OutisIcons.Stop) { actions.stop(a) })
    else if (AutomationLogic.canStart(a)) add(SheetAction("Run now", AutomationsIcons.Play) { actions.runNow(a) })
    add(SheetAction("Edit", AutomationsIcons.Edit) { nav.push(AutoScreen.Form(a.id)) })
    if (a.status == "paused") { if (AutomationLogic.canStart(a)) add(SheetAction("Resume", AutomationsIcons.Play) { actions.setEnabled(a, true) }) }
    else if (a.status != "completed") add(SheetAction("Pause", AutomationsIcons.Pause) { actions.setEnabled(a, false) })
    if (!a.sessionId.isNullOrBlank()) add(SheetAction("Open chat", OutisIcons.Chat) { nav.openChat(a.sessionId) })
    if (onSelect != null) add(SheetAction("Select", OutisIcons.Check) { onSelect() })
    if (st == AutomationState.FAILED) add(SheetAction("Dismiss failure", OutisIcons.Cross) { actions.dismissFailure(a) })
    if (a.alerts?.mute != null) add(SheetAction("Unmute failure alerts", OutisIcons.Bell) { actions.mute(a, "off") })
    else if (a.alerts != null) {
        add(SheetAction("Mute alerts until it works again", OutisIcons.Bell) { actions.mute(a, "success") })
        add(SheetAction("Mute alerts for a day", OutisIcons.Bell) { actions.mute(a, "until", 1) })
        add(SheetAction("Mute alerts for a week", OutisIcons.Bell) { actions.mute(a, "until", 7) })
    }
    if (!a.isBuiltin) add(SheetAction("Duplicate", AutomationsIcons.Copy) { actions.duplicate(a, nav) })
    if (a.cadence != null) {
        add(SheetAction("Run daily", if (a.cadence == "daily") OutisIcons.Check else null) { if (a.cadence != "daily") actions.setCadence(a, "daily") })
        add(SheetAction("Run weekly", if (a.cadence == "weekly") OutisIcons.Check else null) { if (a.cadence != "weekly") actions.setCadence(a, "weekly") })
    }
    if (a.isBuiltin && a.isModified) add(SheetAction("Revert to default", OutisIcons.Refresh) { actions.revert(a) })
    if (AutomationLogic.cacheLabel(a) != null) add(SheetAction("Clear cache", AutomationsIcons.Eraser) { actions.clearCache(a) })
    add(SheetAction("Move to Trash", AutomationsIcons.Trash, danger = true) { onDelete?.invoke() ?: actions.delete(a) })
}

@Composable
private fun AutomationRow(a: Automation, now: Instant, onOpen: () -> Unit, onMenu: () -> Unit, onToggle: (Boolean) -> Unit, checked: Boolean? = null) {
    val st = AutomationLogic.state(a)
    val sub = listOfNotNull(AutomationLogic.rowLine(a, now), AutomationLogic.lastRunLine(a, now)).joinToString("\n")
    ListRow(
        title = a.name ?: "Automation",
        subtitle = sub,
        subtitleLines = 3,
        divider = true,
        onClick = onOpen,
        onLongClick = onMenu,
        leading = checked?.let { c ->
            {
                androidx.compose.material3.Checkbox(
                    checked = c, onCheckedChange = null,
                    colors = androidx.compose.material3.CheckboxDefaults.colors(
                        checkedColor = MaterialTheme.colorScheme.primary,
                        uncheckedColor = MaterialTheme.colorScheme.border,
                        checkmarkColor = MaterialTheme.colorScheme.card,
                    ),
                )
            }
        },
        trailing = {
            StateBadge(st)
            val paused = a.status == "paused"
            if (a.status != "completed" && (!paused || AutomationLogic.canStart(a))) {
                OutisIconButton(if (paused) AutomationsIcons.Play else AutomationsIcons.Pause, if (paused) "Resume" else "Pause", onClick = { onToggle(paused) })
            }
            OutisIconButton(AutomationsIcons.Kebab, "More actions", onClick = onMenu)
        },
    )
}

@Composable
internal fun StateBadge(st: AutomationState) {
    val tone = when (st) {
        AutomationState.FAILED, AutomationState.APPROVAL -> BadgeTone.Error
        AutomationState.RUNNING, AutomationState.WAITING -> BadgeTone.Accent
        AutomationState.ACTIVE -> BadgeTone.Success
        else -> BadgeTone.Neutral
    }
    Badge(st.label, tone = tone)
}

@Composable
private fun WakeupRow(w: Wakeup, onCancel: () -> Unit, onOpenChat: () -> Unit) {
    ListRow(
        title = w.chat ?: "Chat",
        subtitle = listOfNotNull(w.label?.takeIf { it.isNotBlank() } ?: AutomationLogic.wakeupWhen(w), w.loopText?.takeIf { it.isNotBlank() && w.label != null }, w.note?.takeIf { it.isNotBlank() }).joinToString("\n"),
        divider = true,
        onClick = onOpenChat,
        trailing = {
            LinkButton("Cancel", onClick = onCancel)
            LinkButton("Open chat", onClick = onOpenChat)
        },
    )
}

/** Derived lists of the automations home (filtered pool, shown rows, facet counts). */
private class HomeView(
    val pool: List<Automation>,
    val shown: List<Automation>,
    val builtinShown: List<Automation>,
    val attention: Int,
    val cats: Map<String, Int>,
    val tags: Map<String, Int>,
)

@Composable
internal fun RunRow(r: AutomationRun, now: Instant, showAutomation: Boolean, onClick: () -> Unit) {
    val at = r.finishedAt ?: r.startedAt
    val preview = (r.error?.takeIf { it.isNotBlank() } ?: r.result).orEmpty().let { RunLogic.oneLine(it) }
    val time = at?.let { AutomationLogic.relTime(it, now) }
    ListRow(
        title = if (showAutomation) r.automationName ?: "Automation" else (at?.let { AutomationLogic.absTime(it) } ?: "Run"),
        subtitle = preview.takeIf { it.isNotEmpty() },
        meta = if (showAutomation) time else AutomationLogic.durationText(r.durationMs),
        divider = true,
        onClick = onClick,
        trailing = {
            Badge(AutomationLogic.runStatusLabel(r.status), tone = if (AutomationLogic.isBadRun(r.status)) BadgeTone.Error else if (r.status == "success") BadgeTone.Success else BadgeTone.Neutral)
        },
    )
}

/** A confirm an action asked for (Revert to default, Clear cache). */
internal data class PendingConfirm(val title: String, val text: String, val confirm: String, val danger: Boolean = false, val run: () -> Unit)

@Composable
internal fun PendingConfirmDialog(actions: AutomationActions) {
    val p = actions.pending.value ?: return
    ConfirmDialog(p.title, p.text, p.confirm, danger = p.danger, onDismiss = { actions.pending.value = null }) { p.run() }
}
