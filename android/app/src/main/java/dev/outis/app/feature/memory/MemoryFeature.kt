package dev.outis.app.feature.memory

import dev.outis.app.core.ui.attempt
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.network.userText
import android.net.Uri
import dev.outis.app.feature.trash.trashUndo
import android.provider.OpenableColumns
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.horizontalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.trust.TrustText
import dev.outis.app.core.network.SeenMark
import dev.outis.app.core.ui.components.NewSinceBar
import dev.outis.app.core.ui.components.SeenBadge
import dev.outis.app.core.ui.components.SeenDiffBlock
import dev.outis.app.feature.library.KnowledgeSeen
import dev.outis.app.feature.library.rememberSeenList
import kotlinx.coroutines.launch

/**
 * Memory, laid out like the web's Memory window (static/index.html:397-470;
 * android/design/web-ref/memory.png): tabs Memories / Add; the Memories card has the "Include
 * memories in chat context" switch, sort, Tidy, Dedupe, Select, search and kind pills (fact / rule / target).
 * `ctx.arg` = a memory id: opens its edit sheet once loaded.
 * Web: static/js/memory/index.js, memory/injection.js (Suggest from memories), data/housekeepingRuns.js (run popup).
 */
val memoryFeature = FeatureEntry(
    key = "memory",
    label = "Memory",
    icon = OutisIcons.Memory,
    content = { ctx -> MemoryScreen(ctx) },
)

internal object MemoryIcons {
    val Suggest: ImageVector get() = OutisIcons.Wand
    val More: ImageVector get() = OutisIcons.More
    val Sparkle: ImageVector get() = OutisIcons.Sparkles
    val Merge: ImageVector get() = OutisIcons.GitMerge
    val Select: ImageVector get() = OutisIcons.ListChecks
    val Sort: ImageVector get() = OutisIcons.Sort
    val Profile: ImageVector get() = OutisIcons.User
    val Upload: ImageVector get() = OutisIcons.Upload
    val Download: ImageVector get() = OutisIcons.Download
}

private const val QUESTIONS_TAB = 2

private sealed interface MemSheet {
    data class Edit(val m: MemoryItem) : MemSheet
    data class Actions(val m: MemoryItem) : MemSheet
    data class Promote(val m: MemoryItem) : MemSheet
    data class Trust(val m: MemoryItem) : MemSheet
    data object Suggest : MemSheet
    data object Sort : MemSheet
    data object Settings : MemSheet
}

@Composable
private fun MemoryScreen(ctx: FeatureContext) {
    val vm: MemoryViewModel = viewModel { MemoryViewModel(ctx.container) }
    val s by vm.state.collectAsState()
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var sheet by remember { mutableStateOf<MemSheet?>(null) }
    var tab by rememberSaveable { mutableStateOf(0) }
    var argHandled by rememberSaveable { mutableStateOf(false) }
    val questions = dev.outis.app.feature.today.rememberKnowledgeQuestions(ctx.container.api, dev.outis.app.feature.today.QuestionHome.Memory)

    LaunchedEffect(Unit) {
        vm.notices.collect { n ->
            val acted = if (n.trashSource != null) snack.trashUndo(n.text, n.trashSource, if (n.undo != null) "Undo" else null)
                else snack.showSnackbar(n.text, actionLabel = if (n.undo != null) "Undo" else if (n.openPath != null) "Open" else null,
                    duration = if (n.undo != null || n.openPath != null) SnackbarDuration.Long else SnackbarDuration.Short) == SnackbarResult.ActionPerformed
            if (acted && n.openPath != null) ctx.openFeature("notes", n.openPath)
            else if (acted) {
                attempt { n.undo?.invoke() }.onFailure { snack.showSnackbar("Undo failed: " + it.userText()) }
            }
        }
    }
    LaunchedEffect(s.items, ctx.arg) {
        val arg = ctx.arg
        if (!argHandled && arg != null && s.items.isNotEmpty()) {
            argHandled = true
            val hit = s.items.firstOrNull { it.id == arg } ?: s.items.firstOrNull { it.id.startsWith(arg) }
            if (hit != null) sheet = MemSheet.Edit(hit)
            else if (arg != "conflicts") snack.showSnackbar("That memory is gone")
        }
    }
    dev.outis.app.core.platform.events.OnLive("memory", busy = { sheet != null || s.selecting || s.review != null }) { vm.refresh(quiet = true) }
    BackHandler(enabled = s.selecting || s.review != null) { if (s.review != null) vm.closeReview() else vm.endSelect() }

    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val cr = context.contentResolver
            val name = attempt {
                cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c -> if (c.moveToFirst()) c.getString(0) else null }
            }.getOrNull() ?: "import.txt"
            val bytes = attempt { cr.openInputStream(uri)?.use { it.readBytes() } }.getOrNull()
            if (bytes == null) vm.notify("Could not read the file", error = true)
            else { tab = 0; vm.import(name, cr.getType(uri) ?: "application/octet-stream", bytes) }
        }
    }
    val exporter = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri: Uri? ->
        if (uri != null) scope.launch {
            attempt {
                val json = vm.exportJson()
                context.contentResolver.openOutputStream(uri)?.use { it.write(json.toByteArray()) }
            }.onSuccess { vm.notify("Exported ${s.items.size} memories") }
                .onFailure { vm.notify("Export failed: " + it.userText(), error = true) }
        }
    }

    Scaffold(
        topBar = {
            OutisTopBar("Memory", onBack = ctx.onBack, icon = OutisIcons.Agent) {
                OutisIconButton(MemoryIcons.Suggest, contentDescription = "Suggest from memories", onClick = { sheet = MemSheet.Suggest })
                dev.outis.app.feature.projects.ListReviewButton("memories", ctx.container.api, openProject = { ctx.openFeature("projects", "$it/overview") })
                OutisIconButton(OutisIcons.Settings, contentDescription = "Memory settings", onClick = { sheet = MemSheet.Settings })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            UnderlineTabs(
                items = listOf(TabItem("Memories", count = s.items.size), TabItem("Add", icon = OutisIcons.Plus),
                    TabItem("Questions", count = questions.count)),
                selected = tab,
                onSelect = { tab = it },
            )
            if (tab == 0) MemoriesTab(s, vm, onSheet = { sheet = it }, ctx = ctx, snack = snack)
            else if (tab == QUESTIONS_TAB) dev.outis.app.feature.today.KnowledgeQuestionCards(questions,
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = Space.sm), toast = { vm.notify(it) })
            else AddTab(s, vm, onImport = { importer.launch(arrayOf("*/*")) }, onExport = {
                if (s.items.isEmpty()) vm.notify("No memories to export") else exporter.launch("memories.json")
            }, onAdded = { tab = 0 })
        }
    }

    s.run?.let { run -> RunResultSheet(run, onDismiss = vm::closeRun, onUndoRun = vm::undoRun, onUndoStep = vm::undoStep) }

    when (val sh = sheet) {
        null -> Unit
        is MemSheet.Edit -> {
            val m = s.items.firstOrNull { it.id == sh.m.id } ?: sh.m
            MemoryEditSheet("Edit memory", m.text, m.kindOrDefault, s.kinds, "Save", onDismiss = { sheet = null },
                dates = { dev.outis.app.feature.timeline.MemoryDatesFields(ctx, m.id) },
                talk = { dev.outis.app.core.ui.ItemTalkBox(ctx.container.api, "memory", m.id, onChanged = { vm.refresh(quiet = true) }) }) { text, kind ->
                sheet = null
                if (text.trim() != m.text || kind != m.kindOrDefault) vm.save(m.id, text, kind)
            }
        }
        is MemSheet.Actions -> {
            val m = sh.m
            ActionSheet(
                title = m.text,
                actions = listOfNotNull(
                    SheetAction("Edit") { sheet = MemSheet.Edit(m) },
                    SheetAction("Open as page") {
                        scope.launch {
                            val path = vm.pagePath(m)
                            if (path != null) ctx.openFeature("notes", path) else snack.showSnackbar("Could not open the memory page")
                        }
                    },
                    when (m.kindOrDefault) {
                        "rule" -> SheetAction("Move to Rules page") { vm.promote(m, "keep") }
                        "target" -> SheetAction("Move to Goals") { vm.promote(m, "keep") }
                        else -> SheetAction("Add to user page") { sheet = MemSheet.Promote(m) }
                    },
                    if (m.kindOrDefault == "target" && m.chatOnly) SheetAction("Make lasting") { vm.setChatOnly(m, false) }
                    else if (m.kindOrDefault == "target" && !m.sessionId.isNullOrBlank()) SheetAction("Only its chat") { vm.setChatOnly(m, true) }
                    else null,
                    SheetAction(if (m.archived) "Restore" else "Archive") { vm.archive(m) },
                    SheetAction("Select") { vm.startSelect(m.id) },
                    SheetAction("Move to Trash", danger = true) { vm.delete(m) },
                ),
                onDismiss = { if (sheet is MemSheet.Actions) sheet = null },
            )
        }
        is MemSheet.Promote -> ActionSheet(
            title = "Add this line to your user page summary (Profile/, sent with every chat as \"About the user\"). Then:",
            actions = listOf(
                SheetAction("Archive it (recommended): kept, but no longer sent twice") { vm.promote(sh.m, "archive") },
                SheetAction("Leave it as it is") { vm.promote(sh.m, "keep") },
            ),
            onDismiss = { if (sheet is MemSheet.Promote) sheet = null },
        )
        is MemSheet.Trust -> MarkTrustedDialog(
            text = sh.m.text,
            onDismiss = { sheet = null },
            onReview = { sheet = null; ctx.openFeature("trust", "${MemoryViewModel.STORE}:${sh.m.id}") },
            onMark = { sheet = null; vm.markTrusted(sh.m) },
        )
        MemSheet.Sort -> OutisSheet(onDismiss = { sheet = null }, title = "Sort memories", fullHeight = false) {
            MemorySort.entries.forEachIndexed { i, o ->
                RadioRow(o.label, selected = s.sort == o, onClick = { vm.setSort(o); sheet = null }, divider = i < MemorySort.entries.lastIndex)
            }
        }
        MemSheet.Settings -> MemorySettingsSheet(s, vm, ctx, onDismiss = { sheet = null }, onDone = { msg -> sheet = null; scope.launch { snack.showSnackbar(msg) } })
        MemSheet.Suggest -> SuggestProfileSheet(vm, onDismiss = { sheet = null }, onDone = { msg ->
            sheet = null; scope.launch { snack.showSnackbar(msg) }
        })
    }
}

// ── Memories tab ────────────────────────────────────────────────

@Composable
private fun MemoriesTab(s: MemoryState, vm: MemoryViewModel, onSheet: (MemSheet) -> Unit, ctx: FeatureContext, snack: SnackbarHostState) {
    val reviewPicked = dev.outis.app.feature.projects.rememberReviewPicked(ctx.container.api) { ctx.openFeature("projects", "$it/overview") }
    val review = s.review
    val marks = rememberSeenList(ctx.container.api, KnowledgeSeen.MEMORY, s.items)
    var newOnly by rememberSaveable { mutableStateOf(false) }
    val visible = if (newOnly) KnowledgeSeen.newOnly(s.visible, marks.marks) { listOf(it.id) } else s.visible
    val checks = rememberRuleChecks(ctx.container, s.lines)
    var forgetting by remember { mutableStateOf<Pair<MemorySource, Int>?>(null) }
    forgetting?.let { (src, n) ->
        ConfirmDialog(
            title = "Forget memories",
            text = "Forget all $n ${if (n == 1) "memory" else "memories"} from ${src.label.lowercase()} \"${src.title}\" for good? " +
                "Folded lines leave their pages and the page history, copies in the Trash go too; there is no Undo.",
            confirm = "Forget $n",
            danger = true,
            onDismiss = { forgetting = null },
            onConfirm = { forgetting = null; vm.forgetSource(src.key) },
        )
    }
    StateList(
        loading = s.loading,
        error = s.error,
        isEmpty = if (review != null) false else visible.isEmpty(),
        emptyTitle = if (newOnly) "Nothing new since you last looked" else if (s.query.isNotBlank() || s.kind != null) "No matches." else "No memories yet",
        emptyBody = if (!newOnly && s.query.isBlank() && s.kind == null) "Add one on the Add tab, or let the AI save them from chats." else null,
        onRefresh = vm::refresh,
        header = {
            item {
                SectionHeader(
                    "Memories",
                    count = s.items.size,
                    action = {
                        s.memoryEnabled?.let { on ->
                            Text(if (on) "Enabled" else "Disabled", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                            OutisSwitch(on, onCheckedChange = { vm.setPref("memory_enabled", it) },
                                modifier = Modifier.padding(start = Space.xs))
                        }
                    },
                )
                HintText("Everything the AI captured: facts, rules (musts), preferences (defaults) and targets. Trusted rules and preferences live on the Rules page; the list below is the inbox.")
            }
            item {
                PillRow {
                    Pill(s.sort.label, icon = MemoryIcons.Sort, variant = PillVariant.Input, onClick = { onSheet(MemSheet.Sort) })
                    TidyPills(s, vm)
                    Pill(if (s.selecting) "Cancel" else "Select", icon = if (s.selecting) OutisIcons.Cross else MemoryIcons.Select,
                        variant = PillVariant.Toggle, selected = s.selecting,
                        onClick = { if (s.selecting) vm.endSelect() else vm.startSelect() })
                }
            }
            item { SearchField(s.query, vm::setQuery, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search memories…") }
            item {
                PillRow {
                    Pill("All", selected = s.kind == null && !newOnly, count = s.items.size, onClick = { vm.setKind(null); newOnly = false })
                    if (marks.count > 0 || newOnly) Pill("New", selected = newOnly, count = marks.count.takeIf { it > 0 }, onClick = { newOnly = !newOnly })
                    s.kinds.forEach { k ->
                        val placed = s.lines.count { it.kind == k } + s.folded.count { it.kind == k }
                        Pill(kindTitle(k), selected = s.kind == k, count = ((s.counts[k] ?: 0) + placed).takeIf { it > 0 },
                            onClick = { vm.setKind(if (s.kind == k) null else k) })
                    }
                }
            }
            val projects = s.items.mapNotNull { m -> m.sourceInfo.project?.let { it to (m.sourceInfo.projectName ?: it) } }.distinct()
            if (projects.isNotEmpty()) item {
                PillRow {
                    projects.forEach { (pid, name) ->
                        val key = "project:$pid"
                        Pill(name, selected = s.source == key, onClick = { vm.setSource(if (s.source == key) null else key) })
                    }
                }
            }
            if (newOnly) item { NewSinceBar(marks.since, marks.count, onMarkAll = { marks.markAll(snack) }) }
            if (s.selecting) item { BulkBar(s, vm, onReview = { refs -> reviewPicked("memories", refs) }) }
            if (s.conflicts.isNotEmpty()) item { ConflictsCard(s.conflicts, vm) }
            if (s.targets.expired.isNotEmpty()) item { TargetReviewCard(expired = true, s.targets.expired, vm) }
            if (s.targets.unsorted.isNotEmpty()) item { TargetReviewCard(expired = false, s.targets.unsorted, vm) }
            if (s.foldConflicts.isNotEmpty()) item { FoldConflictsCard(s.foldConflicts, vm) }
            listOf("rule", "pref").filter { s.kind == null || s.kind == it }.forEach { k ->
                val rows = s.lines.filter { it.kind == k && (s.query.isBlank() || it.text.contains(s.query, ignoreCase = true)) }
                if (rows.isNotEmpty()) item(key = "lines:$k") { RuleLinesCard(k, rows, s.budget, vm, checks, onOpen = { ctx.openFeature("notes", it) }) }
            }
            val foldedShown = s.folded.filter { s.kind == null || it.kind == s.kind }
            if (foldedShown.isNotEmpty()) item { FoldedCard(foldedShown, vm, onOpen = { ctx.openFeature("notes", it) }) }
            if (review != null) {
                item {
                    SectionHeader("Imported from ${review.filename} (${review.items.size}) Review", action = {
                        if (review.items.isNotEmpty()) GhostButton("Save all", vm::saveAll, small = true)
                        GhostButton("Back", vm::closeReview, small = true)
                    })
                }
                cardItems(review.items, key = { "sug:" + it.text }) { sug ->
                    ListRow(
                        title = sug.text,
                        subtitle = sug.kind,
                        subtitleLines = 1,
                        trailing = {
                            LinkButton("Save", { vm.saveSuggestion(sug) })
                            LinkButton("Delete", { vm.dropSuggestion(sug) }, danger = true)
                        },
                    )
                }
                if (review.items.isEmpty()) item { HintText("Nothing left to review.") }
            }
        },
    ) {
        if (review == null) {
            item { Spacer(Modifier.padding(top = Space.sm)) }
            val groups = if (s.sort.bySource) sourceGroups(visible, recent = s.sort == MemorySort.SOURCE_RECENT)
                else listOf(MemorySource.UNKNOWN to visible)
            groups.forEach { (src, rows) ->
                if (s.sort.bySource) item(key = "src:" + src.key) {
                    SourceHead(src, rows.size, onOpen = { ctx.openChat(src.chat) }, onSelect = { vm.selectSource(src.key) },
                        onForget = { forgetting = src to rows.size })
                }
                cardItems(rows, key = { it.id }) { m ->
                    MemoryRow(
                        m = m,
                        mark = marks[m.id],
                        untrusted = s.trust.isUntrusted(MemoryViewModel.STORE, m.id),
                        selecting = s.selecting,
                        selected = m.id in s.selected,
                        onOpen = { marks.opened(m.id); if (s.selecting) vm.toggleSelected(m.id) else onSheet(MemSheet.Edit(m)) },
                        onLongPress = { if (s.selecting) vm.toggleSelected(m.id) else vm.startSelect(m.id) },
                        onMenu = { onSheet(MemSheet.Actions(m)) },
                        onReview = { ctx.openFeature("trust", "${MemoryViewModel.STORE}:${m.id}") },
                        onMarkTrusted = { onSheet(MemSheet.Trust(m)) },
                    )
                }
            }
        }
    }
}

/** A source group's head (web memory/index.js `_groupExtra`): "<name> — N memories" and its actions. */
@Composable
private fun SourceHead(src: MemorySource, n: Int, onOpen: () -> Unit, onSelect: () -> Unit, onForget: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(start = Space.gutter + Space.xs, end = Space.gutter, top = Space.lg)) {
        Text("${src.name} — $n ${if (n == 1) "memory" else "memories"}", style = MaterialTheme.typography.bodyMedium,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (src.openable) LinkButton("Open chat", onOpen)
            LinkButton("Select all", onSelect)
            LinkButton("Forget all", onForget, danger = true)
        }
    }
}

/** "All · n Selected · Delete · Cancel" (static/index.html `#memory-bulk-bar`; memory/index.js:540-600). */
@Composable
private fun BulkBar(s: MemoryState, vm: MemoryViewModel, onReview: (Collection<String>) -> Unit = {}) {
    val ids = s.visible.map { it.id }.toSet()
    val all = ids.isNotEmpty() && s.selected.containsAll(ids)
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Pill("All", selected = all, variant = PillVariant.Toggle, onClick = vm::toggleAll)
            Text("${s.selected.size} selected", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
            GhostButton("Cancel", vm::endSelect, small = true)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Review picked", { onReview(s.selected.map { "mem:$it" }) }, enabled = s.selected.isNotEmpty(), small = true)
            DangerButton("Move to Trash", vm::bulkDelete, enabled = s.selected.isNotEmpty(), small = true)
        }
    }
}

/** Tidy (one "Memory Tidy" run) and its step menu "Only: <step>" (web data/windowTidy.js `tidyControl`). */
@Composable
private fun TidyPills(s: MemoryState, vm: MemoryViewModel) {
    var steps by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.loadTidy() }
    Pill(if (s.tidyBusy) "Tidying…" else "Tidy", icon = MemoryIcons.Sparkle, variant = PillVariant.Input,
        enabled = !s.tidyBusy, onClick = { vm.tidy() })
    androidx.compose.foundation.layout.Box {
        Pill("Steps", icon = OutisIcons.ChevronDown, variant = PillVariant.Input,
            enabled = !s.tidyBusy && (s.tidy?.steps?.size ?: 0) > 1, onClick = { steps = true })
        androidx.compose.material3.DropdownMenu(expanded = steps, onDismissRequest = { steps = false }) {
            s.tidy?.steps.orEmpty().forEach { st ->
                androidx.compose.material3.DropdownMenuItem(text = { Text("Only: ${st.label}") },
                    onClick = { steps = false; vm.tidy(st.key) })
            }
        }
    }
}

/** "Conflicting memories (n)": Keep newer / Keep older / Both are true (memory/index.js:780-800). */
@Composable
private fun ConflictsCard(conflicts: List<MemoryConflict>, vm: MemoryViewModel) {
    CardGroup(title = "Conflicting memories", count = conflicts.size) {
        conflicts.forEachIndexed { i, c ->
            Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(c.a.text, style = MaterialTheme.typography.bodyMedium)
                Text(c.b.text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.muted)
                if (!c.reason.isNullOrBlank()) Text(c.reason, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Keep newer", { vm.resolve(c, "a") }, small = true)
                    GhostButton("Keep older", { vm.resolve(c, "b") }, small = true)
                    GhostButton("Both are true", { vm.resolve(c, "both") }, small = true)
                }
            }
            if (i < conflicts.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
    }
}

/** chat-only targets past their day ([expired]) or older targets from a chat to sort once (web memory/index.js
 * `_renderTargetReview`); nothing is deleted until the user picks. */
@Composable
private fun TargetReviewCard(expired: Boolean, targets: List<MemoryItem>, vm: MemoryViewModel) {
    val today = todayUtc()
    CardGroup(title = if (expired) "Chat-only targets past their date" else "Targets saved from a chat, before chat-only targets existed",
        count = targets.size) {
        Text(if (expired) "Kept only for the chat they came from; their date passed. Nothing is deleted until you choose."
            else "One-off check: mark the ones that only mattered in their chat, keep the lasting ones.",
            Modifier.padding(horizontal = Space.md, vertical = Space.xs), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
        targets.forEachIndexed { i, m ->
            Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(m.text, style = MaterialTheme.typography.bodyMedium)
                Text(listOf(m.chatOnlyBadge(today), m.sourceLabel).filter { it.isNotBlank() }.joinToString(" · "),
                    style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (expired) {
                        GhostButton("Keep for its chat", { vm.settleTargets(listOf(m.id), "extend") }, small = true)
                        GhostButton("Make lasting", { vm.settleTargets(listOf(m.id), "lasting") }, small = true)
                    } else {
                        if (!m.sessionId.isNullOrBlank()) GhostButton("Only its chat", { vm.settleTargets(listOf(m.id), "chat") }, small = true)
                        GhostButton("Lasting", { vm.settleTargets(listOf(m.id), "lasting") }, small = true)
                    }
                    DangerButton("Move to Trash", { vm.settleTargets(listOf(m.id), "trash") }, small = true)
                }
            }
            if (i < targets.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
        if (targets.size > 1) Row(Modifier.fillMaxWidth().padding(Space.md), horizontalArrangement = Arrangement.End) {
            LinkButton("Move all to Trash", { vm.settleTargets(targets.map { it.id }, "trash") }, danger = true)
        }
    }
}

/** "Memories that contradict a page (n)" (web memory/index.js `_renderFold`). */
@Composable
private fun FoldConflictsCard(conflicts: List<FoldConflict>, vm: MemoryViewModel) {
    CardGroup(title = "Memories that contradict a page", count = conflicts.size) {
        conflicts.forEachIndexed { i, c ->
            Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(c.text, style = MaterialTheme.typography.bodyMedium)
                Text(c.path + (if (c.heading.isNotBlank()) " # ${c.heading}" else "") + ": " + c.section.ifBlank { c.why },
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.muted)
                if (c.why.isNotBlank()) Text(c.why, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Page is right", { vm.resolveFold(c, "page") }, small = true)
                    GhostButton("Add memory to page", { vm.resolveFold(c, "memory") }, small = true)
                    GhostButton("Fold again later", { vm.resolveFold(c, "later") }, small = true)
                }
            }
            if (i < conflicts.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
    }
}

/** "Rules (n)" / "Preferences (n)": each line, where it lives, Make rule / Make preference, Remove. */
@Composable
private fun RuleLinesCard(kind: String, lines: List<RuleLine>, budget: RuleBudget, vm: MemoryViewModel,
                          checks: RuleChecksState, onOpen: (String) -> Unit) {
    CardGroup(title = if (kind == "pref") "Preferences" else "Rules", count = lines.size) {
        if (kind == "rule" && budget.target > 0) {
            val over = budget.global > budget.target
            Text("Always on: ${budget.global} characters, aim for about ${budget.target / 100 / 10.0}k" + if (over) " (worth merging)" else "",
                Modifier.padding(horizontal = Space.md, vertical = Space.xs), style = OutisText.meta,
                color = if (over) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted)
        }
        lines.forEachIndexed { i, l ->
            Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(l.text, style = MaterialTheme.typography.bodyMedium)
                Text(buildList {
                    add(l.where)
                    if (!l.trusted) add("change waits in Trust")
                    if (l.shown > 0) add("${l.shown}×")
                    if (l.used > 0) add("used ${l.used}")
                    if (l.asOf.isNotBlank()) add("as of ${l.asOf}")
                }.joinToString(" · "), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                if (l.kind == "rule") checks.byKey[l.id]?.let { c -> RuleCheckRow(c) { checks.recompile(c.key) } }
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (l.kind == "pref") GhostButton("Make rule", { vm.editLine(l, kind = "rule") }, small = true)
                    else GhostButton("Make preference", { vm.editLine(l, kind = "pref") }, small = true)
                    if (l.path.isNotEmpty()) GhostButton("Open page", { onOpen(l.path) }, small = true)
                    GhostButton("Remove", { vm.editLine(l, delete = true) }, small = true)
                }
            }
            if (i < lines.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
    }
}

/** "Folded into pages (n)", Show / Hide (web memory/index.js `_renderReview`): Open page, Delete (Undo), Forget (confirm). */
@Composable
private fun FoldedCard(folded: List<FoldedMemory>, vm: MemoryViewModel, onOpen: (String) -> Unit) {
    var open by rememberSaveable { mutableStateOf(false) }
    var forget by remember { mutableStateOf<FoldedMemory?>(null) }
    CardGroup(title = "Folded into pages", count = folded.size, action = {
        GhostButton(if (open) "Hide" else "Show", { open = !open }, small = true)
    }) {
        if (open) folded.forEachIndexed { i, f ->
            Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text("${f.text} (as of ${f.asOf})", style = MaterialTheme.typography.bodyMedium)
                Text(f.where, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (f.path.isNotEmpty()) GhostButton("Open page", { onOpen(f.path) }, small = true)
                    if (f.path.isNotEmpty()) GhostButton("Delete", { vm.deleteFolded(f) }, small = true)
                    GhostButton("Forget", { forget = f }, small = true)
                }
            }
            if (i < folded.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
    }
    forget?.let { f ->
        OutisDialog(
            onDismiss = { forget = null },
            title = "Forget memory",
            text = { Text("Forget this memory for good? Its line leaves the page and the page history; no Undo.", style = MaterialTheme.typography.bodyMedium) },
            confirmButton = { dev.outis.app.core.ui.components.DangerButton("Forget", { forget = null; vm.forgetFolded(f) }, small = true) },
            dismissButton = { GhostButton("Cancel", { forget = null }, small = true) },
        )
    }
}

@Composable
private fun MemoryRow(
    m: MemoryItem,
    mark: SeenMark?,
    untrusted: Boolean,
    selecting: Boolean,
    selected: Boolean,
    onOpen: () -> Unit,
    onLongPress: () -> Unit,
    onMenu: () -> Unit,
    onReview: () -> Unit,
    onMarkTrusted: () -> Unit,
) {
    Column {
        ListRow(
            title = m.text,
            subtitle = memoryMeta(m, System.currentTimeMillis() / 1000),
            subtitleLines = 1,
            selected = selected,
            leading = if (selecting) ({
                Checkbox(
                    checked = selected,
                    onCheckedChange = { onOpen() },
                    modifier = Modifier.size(Dimens.icon),
                    colors = CheckboxDefaults.colors(checkedColor = MaterialTheme.colorScheme.accent),
                )
            }) else null,
            trailing = if (selecting && mark?.any != true) null else ({
                SeenBadge(mark)
                if (!selecting) OutisIconButton(MemoryIcons.More, contentDescription = "More actions", onClick = onMenu, size = Dimens.controlSmall)
            }),
            enabled = true,
            onClick = onOpen,
            onLongClick = onLongPress,
        )
        if (mark?.isChanged == true) SeenDiffBlock(mark.diff, Modifier.padding(horizontal = Space.md, vertical = Space.xs))
        if (untrusted) OutsideContentLine(onReview, onMarkTrusted, Modifier.padding(start = Space.md, bottom = Space.xs))
    }
}

/** The web's badge line (memory/index.js `renderMemoryList`): archived, kind, project, source, uses, age. */
fun memoryMeta(m: MemoryItem, nowSec: Long): String = buildList {
    if (m.archived) add("archived")
    add(m.kindOrDefault)
    add(m.where)
    if (m.projectScoped) add("project")
    m.chatOnlyBadge(todayUtc()).takeIf { it.isNotEmpty() }?.let { add(it) }
    add(m.sourceLabel)
    if (m.usesCount > 0) add("${m.usesCount}×")
    if (m.usedCount > 0) add("used ${m.usedCount}")
    m.timestamp?.let { add(relativeAge(it.toLong(), nowSec)) }
}.joinToString(" · ")

fun relativeAge(tsSec: Long, nowSec: Long): String =
    dev.outis.app.core.ui.RelTime.of(java.time.Instant.ofEpochSecond(minOf(tsSec, nowSec)), java.time.Instant.ofEpochSecond(nowSec))

/** The web's in-place confirm before a trust mark (trust/review.js:1388-1407 `markTrustedInPlace`, review: true). */
@Composable
private fun MarkTrustedDialog(text: String, onDismiss: () -> Unit, onReview: () -> Unit, onMark: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = "Mark trusted?",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text(TrustText.confirmText(1), style = MaterialTheme.typography.bodyMedium)
                Text("Memory: $text", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 4, overflow = TextOverflow.Ellipsis)
            }
        },
        confirmButton = { PrimaryButton("Mark trusted", onMark, small = true) },
        dismissButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Review first", onReview, small = true)
                GhostButton("Cancel", onDismiss, small = true)
            }
        },
    )
}

// ── Add tab ─────────────────────────────────────────────────────

/** The web's Add tab (static/index.html:455-470): Add Memory with Import / Export. */
@Composable
private fun AddTab(s: MemoryState, vm: MemoryViewModel, onImport: () -> Unit, onExport: () -> Unit, onAdded: () -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    var kind by rememberSaveable { mutableStateOf("fact") }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
        item {
            SectionHeader("Add Memory")
            OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                OutisTextField(
                    value = text,
                    onValueChange = { text = it },
                    placeholder = "Add a memory — e.g. 'Lives in Leeds'",
                    singleLine = false,
                    minLines = 3,
                    modifier = Modifier.fillMaxWidth(),
                )
                KindPicker(s.kinds, kind, onPick = { kind = it })
                Row(Modifier.fillMaxWidth().padding(top = Space.sm), horizontalArrangement = Arrangement.End) {
                    PrimaryButton("Add", {
                        vm.add(text, kind)
                        text = ""
                        onAdded()
                    }, icon = OutisIcons.Plus, enabled = text.isNotBlank())
                }
            }
        }
        item {
            SectionHeader("Import / Export")
            OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                Text(
                    "Import a .txt, .md, .pdf, .csv, .log, .json, .py, .js, or .html file — the AI reads it and suggests candidate memories you can approve.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                )
                Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton(if (s.importBusy) "Importing" else "Import", onImport, icon = MemoryIcons.Upload, loading = s.importBusy, enabled = !s.importBusy)
                    GhostButton("Export", onExport, icon = MemoryIcons.Download)
                }
            }
        }
    }
}

/** Kind pills (memory/index.js kind select): fact, rule (one directive line; to the Rules page), target. */
@Composable
private fun KindPicker(kinds: List<String>, kind: String, onPick: (String) -> Unit) {
    Text("Kind", Modifier.padding(top = Space.sm), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
    PillRow(contentPadding = PaddingValues(vertical = Space.xs)) {
        kinds.forEach { k -> Pill(kindTitle(k), selected = kind == k, onClick = { onPick(k) }) }
    }
    if (kind == "rule") HintText("A standing order, one line; always followed (the AI asks when it blocks the task). It goes to the Rules page.")
    if (kind == "pref") HintText("How you like things done (\"Use metric units\"); a default the task may override. It goes to Preferences on the Rules page.")
}

@Composable
private fun MemoryEditSheet(
    title: String,
    initialText: String,
    initialKind: String,
    kinds: List<String>,
    confirm: String,
    onDismiss: () -> Unit,
    /** True from / until (edit only; saved on its own). */
    dates: (@Composable () -> Unit)? = null,
    talk: (@Composable () -> Unit)? = null,
    onSave: (String, String) -> Unit,
) {
    var text by rememberSaveable(initialText) { mutableStateOf(initialText) }
    var kind by rememberSaveable(initialKind) { mutableStateOf(initialKind) }
    OutisSheet(onDismiss = onDismiss, title = title, closeButton = true) {
        Column(Modifier.fillMaxWidth().padding(start = Space.gutter, end = Space.gutter, top = Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(
                value = text,
                onValueChange = { text = it },
                placeholder = "Memory text",
                singleLine = false,
                minLines = 4,
                modifier = Modifier.fillMaxWidth().heightIn(min = Dimens.row * 2),
            )
            KindPicker(kinds, kind, onPick = { kind = it })
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
                GhostButton("Cancel", onDismiss)
                PrimaryButton(confirm, { onSave(text, kind) }, enabled = text.isNotBlank())
            }
            dates?.invoke()
            talk?.invoke()
        }
    }
}

// ── Settings (header gear): per-user switches + Your profile ────

/**
 * The web's gear opens Settings > Memory & Skills; its per-user part is here: "Include memories in chat
 * context" (`memory_enabled`), "Auto-extract memories" (`auto_memory`; memory/index.js:291-296) and
 * "Your profile" with Save profile (memory/injection.js:250-256).
 */
@Composable
private fun MemorySettingsSheet(s: MemoryState, vm: MemoryViewModel, ctx: FeatureContext, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var profile by remember { mutableStateOf<String?>(null) }
    var loaded by remember { mutableStateOf("") }
    var max by remember { mutableStateOf<Int?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var reload by remember { mutableStateOf(0) }
    LaunchedEffect(reload) {
        error = null
        attempt { vm.profile() }
            .onSuccess { profile = it.profile; loaded = it.profile; max = it.maxChars }
            .onFailure { error = "Could not load your profile: " + it.userText() }
    }
    OutisSheet(onDismiss = onDismiss, title = "Memory settings", closeButton = true) {
        CardGroup(title = "Memory") {
            SwitchRow(
                "Include memories in chat context",
                checked = s.memoryEnabled ?: true,
                onCheckedChange = { vm.setPref("memory_enabled", it) },
                enabled = s.memoryEnabled != null,
                divider = true,
            )
            SwitchRow(
                "Auto-extract memories",
                checked = s.autoMemory ?: true,
                onCheckedChange = { vm.setPref("auto_memory", it) },
                subtitle = "Save in the background durable knowledge from your chats as memories: about you, your things, places, projects, topics, tools.",
                enabled = s.autoMemory != null,
            )
        }
        SectionHeader("Your profile")
        HintText("Your user page summary (Profile/ in the wiki): sent to the AI with every chat as \"About the user\".")
        val p = profile
        when {
            error != null -> ErrorState(error!!, onRetry = { reload++ })
            p == null -> LoadingState()
            else -> Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(
                    value = p,
                    onValueChange = { profile = it },
                    singleLine = false,
                    minLines = 5,
                    supportingText = max?.let { m -> "${p.length} / $m characters" },
                    errorText = max?.takeIf { p.length > it }?.let { "Longer than $it characters" },
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    PrimaryButton("Save profile", {
                        saving = true
                        scope.launch {
                            attempt { vm.applyProfile(p) }
                                .onSuccess { loaded = p; onDone("Profile saved") }
                                .onFailure { error = "Could not save: " + it.userText() }
                            saving = false
                        }
                    }, enabled = p != loaded && !saving, loading = saving)
                }
            }
        }
        CardGroup(title = "More settings") {
            ListRow("Memory & skills settings", subtitle = "Retrieval, semantic search, new-memory checks, skills in requests",
                chevron = true, onClick = { onDismiss(); ctx.openFeature("settings", "memory") })
        }
        if (ctx.account.isAdmin) MemoryDryRunCard(ctx.container.api)
    }
}

/** "Suggest from memories": a profile draft, applied only on "Apply draft" (memory/injection.js:258-320). */
@Composable
private fun SuggestProfileSheet(vm: MemoryViewModel, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    var draft by remember { mutableStateOf<ProfileSuggestion?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(true) }
    var changedSince by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun load() {
        busy = true; error = null
        scope.launch {
            attempt { vm.suggest() }.onSuccess { draft = it }.onFailure { error = "Could not draft a profile: " + it.userText() }
            busy = false
        }
    }
    LaunchedEffect(Unit) { load() }
    OutisSheet(onDismiss = onDismiss, title = "Suggest from memories", icon = MemoryIcons.Suggest, closeButton = true) {
        val d = draft
        when {
            busy -> { HintText("Drafting from your user page summary and often used fact memories…"); LoadingState() }
            error != null -> ErrorState(error!!, ::load)
            d == null -> Unit
            d.memoryIds.isEmpty() -> HintText("Nothing to draft from yet: save fact memories about yourself, or use memories in chats, first.")
            d.suggested.trim() == d.current.trim() -> HintText("Your profile already covers these memories.")
            else -> {
                HintText("Draft from ${d.memoryIds.size} memories" + (d.model?.let { " ($it)" } ?: "") + ".")
                CardGroup(title = "Current profile") {
                    Text(d.current.ifBlank { "(empty)" }, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall)
                }
                CardGroup(title = "Draft") {
                    Text(d.suggested, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall)
                }
                if (changedSince) {
                    Banner(
                        "Your profile changed after this draft was made. Applying the draft replaces the whole profile and drops those changes.",
                        Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                        tone = BannerTone.Warn,
                    )
                } else {
                    HintText("Applying replaces your whole profile with the draft.")
                }
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
                    GhostButton("Discard", { onDone("Draft discarded") })
                    PrimaryButton(if (changedSince) "Replace anyway" else "Apply draft", {
                        scope.launch {
                            val now = attempt { vm.currentProfile() }.getOrDefault(d.current)
                            if (!changedSince && now.trim() != d.current.trim()) { changedSince = true; return@launch }
                            attempt { vm.applyProfile(d.suggested) }
                                .onSuccess { onDone("Profile updated from the draft") }
                                .onFailure { error = "Could not save: " + it.userText() }
                        }
                    })
                }
            }
        }
    }
}
