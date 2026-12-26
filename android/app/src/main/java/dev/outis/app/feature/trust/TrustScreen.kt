package dev.outis.app.feature.trust

import dev.outis.app.core.ui.components.CardGroup
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.BadgeTone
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
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.dangerTint
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.feature.memory.HintText
import dev.outis.app.feature.memory.StateList
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.openInBrowser
import kotlinx.coroutines.launch

/**
 * The Trust window: review queue, item detail, New memories, Rules / Trusted by rule and
 * Trusted by you (static/js/trust/review.js). The web's left nav is a pill row here.
 */
@Composable
fun TrustScreen(ctx: FeatureContext) {
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    val c = remember { TrustController(TrustApi(ctx.container.api), scope, snackbar) }
    val context = LocalContext.current

    LaunchedEffect(Unit) {
        c.load()
        TrustText.parseArg(ctx.arg)?.let { (store, id) -> c.open(store, id) }
    }

    fun openInStore(it: TrustItem) {
        when (val t = openTarget(it)) {
            is TrustOpenTarget.Feature -> ctx.openFeature(t.key, t.arg)
            is TrustOpenTarget.Chat -> ctx.openChat(t.sessionId)
            is TrustOpenTarget.Web -> scope.launch { ctx.container.api.baseUrlNow()?.let { b -> openInBrowser(context, b + t.path) } }
        }
    }

    val back: () -> Unit = {
        when {
            c.detail != null -> c.closeDetail()
            c.page != TrustPage.QUEUE -> c.page = TrustPage.QUEUE
            else -> ctx.onBack?.invoke()
        }
    }
    BackHandler(enabled = c.detail != null || c.page != TrustPage.QUEUE) { back() }
    var moreOpen by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            OutisTopBar(
                title = c.page.label,
                icon = if (c.page == TrustPage.QUEUE) TrustIcons.Shield else null,
                onBack = if (c.detail != null || c.page != TrustPage.QUEUE || ctx.onBack != null) back else null,
            ) {
                if (c.page != TrustPage.MARKS) {
                    OutisIconButton(TrustIcons.History, contentDescription = "Trusted by you", onClick = { c.closeDetail(); c.page = TrustPage.MARKS })
                }
                OutisIconButton(OutisIcons.Settings, contentDescription = "Trust settings", onClick = { ctx.openFeature("settings", "trust") })
                if (c.page == TrustPage.QUEUE && c.detail == null) {
                    OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { moreOpen = true })
                } else {
                    OutisIconButton(OutisIcons.Refresh, contentDescription = "Reload", onClick = { c.load() })
                }
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        BoxWithConstraints(Modifier.fillMaxSize().padding(pad)) {
            val wide = maxWidth >= 840.dp
            when {
                c.page == TrustPage.MARKS -> MarksList(c)
                c.page == TrustPage.NEW -> NewList(c, ctx)
                c.page == TrustPage.RULES -> RulesList(c, ::openInStore)
                c.page == TrustPage.UPLOADS -> UploadsList(c)
                wide -> Row(Modifier.fillMaxSize()) {
                    Box(Modifier.weight(1f).fillMaxHeight()) { QueueList(c, ::openInStore) }
                    VerticalDivider(thickness = Borders.width, color = MaterialTheme.colorScheme.border)
                    Box(Modifier.weight(1f).fillMaxHeight()) {
                        if (c.detail == null) EmptyState("Pick an item to review it.") else DetailPane(c, ::openInStore, ctx)
                    }
                }
                c.detail != null -> DetailPane(c, ::openInStore, ctx)
                else -> QueueList(c, ::openInStore)
            }
        }
    }

    c.pendingMark?.let { p -> MarkConfirm(p, onCancel = { c.pendingMark = null }, onOk = { c.confirmMark() }) }
    c.ask?.let { a -> AskConfirm(a, onCancel = { c.ask = null }, onOk = { c.confirmAsk() }) }
    if (moreOpen) MoreSheet(c, ctx, onDismiss = { moreOpen = false })
}

/** The list's "..." menu (trust/review.js:1224-1238). */
@Composable
private fun MoreSheet(c: TrustController, ctx: FeatureContext, onDismiss: () -> Unit) {
    val shown = c.queue.visible()
    val stale = c.queue.openItems.count { it.stale }
    val running = c.batch?.running == true
    val actions = buildList {
        TrustGrouping.entries.forEach { g ->
            add(SheetAction(g.label, if (c.grouping == g) OutisIcons.Check else TrustIcons.Blank) { c.grouping = g })
        }
        if (shown.isNotEmpty() && !running) add(SheetAction("Check all shown with model (${shown.size})", TrustIcons.Spark) { c.askBatch(shown) })
        if (stale > 0) add(SheetAction("Dismiss $stale stale item${if (stale == 1) "" else "s"}…", TrustIcons.Clock) { c.askStale() })
        add(SheetAction("Reload", OutisIcons.Refresh) { c.load() })
        add(SheetAction("Trust settings", OutisIcons.Settings) { ctx.openFeature("settings", "trust") })
    }
    ActionSheet("Trust", actions, onDismiss = onDismiss)
}

/** Confirms of Dismiss stale, Check with model (many) and Trust this source (trust/review.js:1116-1178). */
@Composable
private fun AskConfirm(a: TrustAsk, onCancel: () -> Unit, onOk: () -> Unit) {
    val (title, body, ok) = when (a) {
        is TrustAsk.Stale -> Triple(TrustBatchText.staleTitle(a.items.size), TrustBatchText.staleBody(a.items.size), "Dismiss")
        is TrustAsk.Batch -> Triple(TrustBatchText.confirmTitle(a.n), TrustBatchText.confirmBody(a.n, a.items.size, a.budget), "Start")
        is TrustAsk.Rule -> Triple("Trust this source?", TrustBatchText.ruleBody(a.kind, a.value), "Trust this source")
    }
    val list = when (a) {
        is TrustAsk.Stale -> a.items
        is TrustAsk.Rule -> a.items
        is TrustAsk.Batch -> emptyList()
    }
    OutisDialog(
        onDismiss = onCancel,
        title = title,
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(body, style = MaterialTheme.typography.bodyMedium)
                list.take(50).forEach { Text("${TrustQueue.storeLabel(it.store)}: ${it.title}", style = MaterialTheme.typography.bodySmall) }
                if (list.size > 50) Text("…and ${list.size - 50} more", style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = { PrimaryButton(ok, onOk, small = true) },
        dismissButton = { GhostButton("Cancel", onCancel, small = true) },
    )
}

// ── Queue list ──────────────────────────────────────────────────

@Composable
private fun QueueList(c: TrustController, openInStore: (TrustItem) -> Unit) {
    val q = c.queue
    val shown = q.visible()
    var sheetFor by remember { mutableStateOf<TrustItem?>(null) }
    var groupFor by remember { mutableStateOf<TrustGroup?>(null) }
    val counts = q.storeCounts()

    StateList(
        loading = c.loading,
        error = c.error,
        isEmpty = shown.isEmpty(),
        emptyTitle = when {
            q.view == TrustQueue.VIEW_KEPT -> if (q.keptItems.isNotEmpty()) "Nothing matches the search." else "Nothing kept untrusted or snoozed."
            q.openItems.isNotEmpty() -> "Nothing matches these filters."
            else -> "Nothing to review: every item is yours or trusted."
        },
        onRefresh = { c.load() },
        header = {
            item { SearchField(q.search, { c.queue = q.copy(search = it) }, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search title, source, why…") }
            item {
                CardGroup(null, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                    val pages = buildList {
                        if (c.newMode != "off") add(Triple("New memories", c.newItems.size, TrustPage.NEW))
                        add(Triple("Trust rules", c.rules.rules.size, TrustPage.RULES))
                        if (c.uploads.isNotEmpty()) add(Triple("Own uploads", c.uploads.size, TrustPage.UPLOADS))
                    }
                    pages.forEachIndexed { i, (label, n, page) ->
                        ListRow(label, meta = n.toString(), chevron = true, divider = i < pages.lastIndex, onClick = { c.closeDetail(); c.page = page })
                    }
                }
            }
            item {
                PillRow {
                    Pill("To review", selected = q.view == TrustQueue.VIEW_ALL, count = q.openItems.size,
                        onClick = { c.queue = q.copy(view = TrustQueue.VIEW_ALL) })
                    TRUST_STORE_ORDER.filter { (counts[it] ?: 0) > 0 || q.view == it }.forEach { s ->
                        Pill(TrustQueue.storeLabel(s), selected = q.view == s, count = counts[s] ?: 0,
                            onClick = { c.queue = q.copy(view = if (q.view == s) TrustQueue.VIEW_ALL else s) })
                    }
                    if (q.keptItems.isNotEmpty() || q.view == TrustQueue.VIEW_KEPT) {
                        Pill("Kept untrusted", selected = q.view == TrustQueue.VIEW_KEPT, count = q.keptItems.size,
                            onClick = { c.queue = q.copy(view = if (q.view == TrustQueue.VIEW_KEPT) TrustQueue.VIEW_ALL else TrustQueue.VIEW_KEPT) })
                    }
                }
            }
            if (q.view != TrustQueue.VIEW_KEPT) {
                item {
                    val n = q.chipCounts()
                    PillRow {
                        TrustChip.entries.forEach { chip ->
                            Pill(chip.label, selected = chip in q.chips, count = n[chip] ?: 0, variant = PillVariant.Toggle,
                                onClick = { c.queue = q.toggleChip(chip) })
                        }
                    }
                }
                c.batch?.takeIf { b -> b.running || b.id != c.batchHidden }?.let { b ->
                    item {
                        Banner(
                            TrustBatchText.banner(b),
                            Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                            icon = TrustIcons.Spark,
                            actionLabel = when {
                                b.running -> "Cancel"
                                b.clean > 0 -> "Show clean ones"
                                else -> "OK"
                            },
                            onAction = {
                                when {
                                    b.running -> c.cancelBatch()
                                    b.clean > 0 -> c.hideBatch(showClean = true)
                                    else -> c.hideBatch(showClean = false)
                                }
                            },
                            onDismiss = if (b.running) null else ({ c.hideBatch(showClean = false) }),
                        )
                    }
                }
                if (TrustChip.CLEAN in q.chips && shown.isNotEmpty()) item {
                    Banner(
                        "${shown.size} item${if (shown.size == 1) "" else "s"}: the model found nothing and the scan found nothing.",
                        Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                        tone = BannerTone.Success,
                        actionLabel = "Mark ${shown.size} trusted…",
                        onAction = { c.askMark(shown) },
                    )
                }
                if (shown.isNotEmpty()) item { BulkBar(c) }
            }
            item {
                val openKeys = q.openItems.map { it.itemKey }.toSet()
                val done = c.reviewed.count { it !in openKeys }
                val total = done + openKeys.size
                if (total > 0 && done > 0) HintText("$done of $total reviewed")
            }
            item { Spacer(Modifier.height(Space.xs)) }
        },
    ) {
        val row: @Composable (TrustItem) -> Unit = { it ->
            ItemRow(
                item = it,
                selectable = q.view != TrustQueue.VIEW_KEPT,
                selected = it.itemKey in q.selected,
                onToggle = { c.queue = c.queue.toggle(it.itemKey) },
                onOpen = { c.open(it.store, it.id) },
                onLongPress = { sheetFor = it },
            )
        }
        if (!TrustGroups.grouped(q.view, c.grouping)) {
            cardItems(shown, key = { it.itemKey }) { row(it) }
        } else {
            val filtering = q.search.isNotBlank() || q.chips.isNotEmpty()
            TrustGroups.groups(shown, c.grouping).forEach { g ->
                if (g.items.size == 1) {
                    item { Spacer(Modifier.height(Space.sm)) }
                    cardItems(g.items, key = { it.itemKey }) { row(it) }
                    return@forEach
                }
                val open = TrustGroups.isOpen(g, c.expanded, filtering)
                item(key = "g:" + g.key) {
                    Column {
                        CollapsibleSectionHeader(
                            "${g.items.size} items ${g.name}",
                            expanded = open,
                            onToggle = { c.toggleGroup(g, filtering) },
                            action = { OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = { groupFor = g }, size = Dimens.controlSmall) },
                        )
                        HintText((if (g.hits > 0) "${g.hits} with scan hits" else "0 scan hits") + if (g.rule != null) " · rule on" else "")
                    }
                }
                if (open) cardItems(g.items, key = { it.itemKey }) { row(it) }
            }
        }
        val more = if (q.view == TrustQueue.VIEW_KEPT) 0 else c.hidden.entries.sumOf { (s, k) -> if (q.view == TrustQueue.VIEW_ALL || q.view == s) k else 0 }
        if (more > 0) item { HintText("$more more not listed (the oldest). They show once you act on these.") }
    }

    groupFor?.let { g ->
        val actions = buildList {
            add(SheetAction("Mark group trusted", OutisIcons.Check) { c.askMark(g.items) })
            add(SheetAction("Check group", TrustIcons.Spark) { c.askBatch(g.items) })
            if (g.canAddRule) add(SheetAction("Trust this source") { c.askRule(g.kind, g.value, g.items) })
            add(SheetAction(if (TrustGroups.isOpen(g, c.expanded, q.search.isNotBlank() || q.chips.isNotEmpty())) "Fold group" else "Open group") {
                c.toggleGroup(g, q.search.isNotBlank() || q.chips.isNotEmpty())
            })
        }
        ActionSheet("${g.items.size} items ${g.name}", actions, onDismiss = { groupFor = null })
    }

    sheetFor?.let { it ->
        val actions = buildList {
            if (it.queue == null) {
                add(SheetAction(if (it.store == "chat") "Clear outside-content mark" else "Mark trusted") { c.askMark(listOf(it)) })
                add(SheetAction("Reviewed, keep untrusted") { c.queueAction(listOf(it), QueueAction.KEPT) })
                add(SheetAction("Snooze 7 days") { c.queueAction(listOf(it), QueueAction.SNOOZED) })
                add(SheetAction(if (it.itemKey in c.queue.selected) "Unselect" else "Select") { c.queue = c.queue.toggle(it.itemKey) })
            } else {
                add(SheetAction("Back to queue") { c.undo(listOf(it.queue.markId)) })
            }
            add(SheetAction("Review") { c.open(it.store, it.id) })
            add(SheetAction("Open") { openInStore(it) })
        }
        ActionSheet(it.title, actions, onDismiss = { sheetFor = null })
    }
}

/** "Select all shown" + "Mark selected trusted" + "Keep untrusted" (trust/review.js:250-255, 493-506). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BulkBar(c: TrustController) {
    val q = c.queue
    val chosen = q.chosen()
    val state = q.selectAllState()
    FlowRow(
        Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
        verticalArrangement = Arrangement.spacedBy(Space.xs),
        horizontalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        Pill("Select all shown", selected = state == SelectAllState.ALL, variant = PillVariant.Toggle,
            onClick = { c.queue = q.selectAllShown(state != SelectAllState.ALL) })
        if (chosen.isNotEmpty()) {
            PrimaryButton("Mark ${chosen.size} trusted", { c.askMark(chosen) }, icon = OutisIcons.Check, small = true)
            GhostButton("Keep untrusted", { c.queueAction(chosen, QueueAction.KEPT) }, icon = TrustIcons.Keep, small = true)
        } else {
            GhostButton("Mark selected trusted", {}, enabled = false, small = true)
        }
    }
}

@Composable
private fun ItemRow(
    item: TrustItem,
    selectable: Boolean,
    selected: Boolean,
    onToggle: () -> Unit,
    onOpen: () -> Unit,
    onLongPress: () -> Unit,
) {
    Column {
        ListRow(
            title = item.title,
            subtitle = item.risk?.why?.takeIf { it.isNotBlank() } ?: TrustText.provenance(item).ifBlank { null },
            selected = selected,
            leading = if (selectable) ({
                Checkbox(checked = selected, onCheckedChange = { onToggle() }, modifier = Modifier.size(Dimens.icon),
                    colors = CheckboxDefaults.colors(checkedColor = MaterialTheme.colorScheme.accent))
            }) else null,
            trailing = { OutisIconButton(OutisIcons.More, contentDescription = "More actions", onClick = onLongPress, size = Dimens.controlSmall) },
            onClick = onOpen,
            onLongClick = onLongPress,
        )
        ItemBadges(item, Modifier.padding(start = Space.md, end = Space.md, bottom = Space.sm))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ItemBadges(item: TrustItem, modifier: Modifier = Modifier) {
    FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        TrustText.riskChip(item.risk)?.let { Badge(it, tone = riskTone(item.risk?.level)) }
        Badge(TrustQueue.storeLabel(item.store), tone = BadgeTone.Neutral)
        Badge(item.origin ?: item.source, tone = BadgeTone.Neutral)
        TrustText.adviceChip(item.advice)?.let { Badge(it, tone = BadgeTone.Neutral) }
        val meta = listOfNotNull(
            "stale".takeIf { item.stale },
            TrustText.ago(item.at).takeIf { it.isNotEmpty() },
            TrustText.queueWords(item.queue),
        )
        if (meta.isNotEmpty()) Text(meta.joinToString(" · "), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
    }
}

private fun riskTone(level: String?): BadgeTone = when (level) {
    "high" -> BadgeTone.Error
    "medium" -> BadgeTone.Warn
    else -> BadgeTone.Neutral
}

// ── Detail ──────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DetailPane(c: TrustController, openInStore: (TrustItem) -> Unit, ctx: FeatureContext) {
    when (val d = c.detail) {
        null -> Unit
        DetailState.Loading -> LoadingState()
        is DetailState.Error -> ErrorState(d.message, onRetry = { c.open(d.store, d.id) })
        is DetailState.Ready -> {
            val it = d.detail.item
            val isChat = it.store == "chat"
            val active = it.marks.firstOrNull { m -> m.undoneAt == null }
            val risk = d.detail.risk ?: it.risk
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = Space.gutter, vertical = Space.md),
                verticalArrangement = Arrangement.spacedBy(Space.md),
            ) {
                Text(it.title, style = OutisText.screenTitle)
                if (risk != null && !risk.unread) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        TrustText.riskChip(risk)?.let { t -> Badge(t, tone = riskTone(risk.level)) }
                        if (risk.why.isNotBlank()) Text(risk.why, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    }
                }
                OutisCard(title = "Where it came from") {
                    Text(
                        listOfNotNull(TrustQueue.storeLabel(it.store), it.path, TrustText.ago(it.at).takeIf { a -> a.isNotEmpty() }).joinToString(" · "),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    TrustText.provenance(it).takeIf { p -> p.isNotBlank() }?.let { p -> Hint(p) }
                    if (!it.origin.isNullOrBlank()) {
                        Hint("Origin: ${TrustText.originWords(it.originKind, it.origin)}" + if (it.rule != null) " (a rule trusts this source)" else "")
                        if (it.originKind in TRUST_RULE_KINDS && it.rule == null && !it.trusted) {
                            LinkButton("Trust this source", {
                                c.askRule(it.originKind, it.origin, c.queue.openItems.filter { l -> l.originKind == it.originKind && l.origin == it.origin })
                            })
                        }
                    }
                    if (it.chat != null && (!isChat || it.msg != null)) {
                        LinkButton(
                            if (isChat) "Open the turn that first read it" else if (it.msg != null) "Open the turn it came from" else "Open the chat it came from",
                            { ctx.openChat(it.chat) },
                        )
                    }
                    if (it.trusted) Hint("Trusted now" + (active?.let { m -> " (by you, ${TrustText.ago(m.at)})" } ?: "") + ".")
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    when {
                        it.trusted && active != null -> GhostButton(if (isChat) "Put mark back" else "Mark untrusted", { c.undo(listOf(active.markId)) })
                        it.trusted || it.unmarkable != null -> Unit
                        else -> PrimaryButton(if (isChat) "Clear outside-content mark" else "Mark trusted", {
                            val listed = c.queue.items.firstOrNull { l -> l.itemKey == it.itemKey } ?: it
                            c.askMark(listOf(listed.copy(fp = it.fp, risk = risk)))
                        }, icon = OutisIcons.Check)
                    }
                    GhostButton(if (d.check == CheckState.Busy) "Checking…" else "Check with model", { c.check() },
                        icon = TrustIcons.Spark, enabled = d.check != CheckState.Busy)
                    if (!it.trusted) {
                        val q = it.queue ?: c.queue.items.firstOrNull { l -> l.itemKey == it.itemKey }?.queue
                        if (q != null) {
                            GhostButton("Back to queue", { c.undo(listOf(q.markId)) })
                        } else {
                            GhostButton("Reviewed, keep untrusted", { c.queueAction(listOf(it), QueueAction.KEPT) }, icon = TrustIcons.Keep)
                            GhostButton("Snooze 7 days", { c.queueAction(listOf(it), QueueAction.SNOOZED) }, icon = TrustIcons.Clock)
                        }
                    }
                    GhostButton("Open", { openInStore(it) }, icon = OutisIcons.OpenExternal)
                }
                if (it.unmarkable != null && !it.trusted) Hint("${it.unmarkable} Check it in the Skills editor instead.")
                if (isChat && !it.trusted) Hint(TrustText.CHAT_DETAIL_NOTE)
                when (val ch = d.check) {
                    is CheckState.Done -> OutisCard(title = "Model check (advice only${if (ch.result.model.isNotBlank()) ", ${ch.result.model}" else ""})") {
                        if (ch.result.error != null) {
                            Hint(ch.result.error)
                        } else {
                            if (ch.result.summary.isNotBlank()) Text(ch.result.summary, style = MaterialTheme.typography.bodyMedium)
                            if (ch.result.findings.isEmpty()) Hint("The model reported nothing.")
                            ch.result.findings.forEach { f ->
                                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), modifier = Modifier.padding(top = Space.xs)) {
                                    Badge(f.kind, tone = BadgeTone.Warn)
                                    Text("“${f.quote}”", style = MaterialTheme.typography.bodySmall)
                                }
                                Hint(f.why)
                            }
                        }
                    }
                    else -> it.advice?.let { a ->
                        OutisCard(title = "Model check (advice only${if (a.model.isNotBlank()) ", ${a.model}" else ""}, ${TrustText.ago(a.at)})") {
                            Text(a.summary.ifBlank { if (a.clean) "Nothing found." else "" }, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
                OutisCard(title = "Scan") {
                    val findings = d.detail.scan.findings
                    if (findings.isEmpty()) Hint("No hidden text, agent-aimed lines, hidden elements, data-carrying links or role tokens found.")
                    findings.forEach { f ->
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), modifier = Modifier.padding(top = Space.xs)) {
                            Badge(f.kind, tone = BadgeTone.Warn)
                            Text("${f.label} (${f.count})", style = MaterialTheme.typography.bodySmall)
                        }
                        if (f.samples.isNotEmpty()) {
                            Text(f.samples.joinToString("  "), style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                        }
                    }
                }
                d.detail.uses?.let { u ->
                    OutisCard(title = "What uses it") {
                        if (u.kind == "backlinks") {
                            if (u.items.isEmpty()) Hint("No page links to it.")
                            u.items.forEach { p -> LinkButton(p.title.ifBlank { p.path }, { ctx.openFeature("notes", p.path.ifBlank { p.id }) }) }
                        } else {
                            Hint(u.note)
                        }
                    }
                }
                d.detail.diff?.let { df -> DiffCard(df) }
                OutisCard(title = "Text" + if (d.detail.scan.truncated) " (first part)" else "") { PreviewText(d.detail.scan.preview) }
            }
        }
    }
}

@Composable
private fun PreviewText(text: String) {
    val hidden = MaterialTheme.colorScheme.dangerTint
    val onHidden = MaterialTheme.colorScheme.error
    val annotated = remember(text, hidden) {
        buildAnnotatedString {
            for ((run, isHidden) in TrustText.previewRuns(text)) {
                if (isHidden) withStyle(SpanStyle(background = hidden, color = onHidden)) { append(run) } else append(run)
            }
        }
    }
    SelectionContainer {
        Text(
            annotated,
            Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
            style = MaterialTheme.typography.bodySmall,
            fontFamily = FontFamily.Monospace,
        )
    }
}

@Composable
private fun Hint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** "Changes since the last trusted version" (trust/review.js:789-797): unified diff lines, + / - coloured. */
@Composable
private fun DiffCard(df: TrustDiff) {
    val label = df.label.ifBlank { "Changes since the last trusted version" }
    val since = TrustText.ago(df.since).takeIf { it.isNotEmpty() }?.let { " · $it" } ?: ""
    OutisCard(title = "$label$since (+${df.added} / -${df.removed})") {
        val add = MaterialTheme.colorScheme.success
        val del = MaterialTheme.colorScheme.error
        val hunk = MaterialTheme.colorScheme.muted
        val text = remember(df.lines, add, del) {
            buildAnnotatedString {
                df.lines.forEachIndexed { i, line ->
                    if (i > 0) append("\n")
                    val color = when {
                        line.startsWith("@@") -> hunk
                        line.startsWith("+") -> add
                        line.startsWith("-") -> del
                        else -> null
                    }
                    if (color != null) withStyle(SpanStyle(color = color)) { append(line) } else append(line)
                }
            }
        }
        SelectionContainer {
            Text(
                text,
                Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                style = MaterialTheme.typography.bodySmall,
                fontFamily = FontFamily.Monospace,
            )
        }
        if (df.truncated) Hint("Only the first part of the changes is shown.")
    }
}

// ── Own uploads (trust/review.js:620-641, 703-707) ──────────────

@Composable
private fun UploadsList(c: TrustController) {
    StateList(
        loading = c.loading,
        error = c.error,
        isEmpty = c.uploads.isEmpty(),
        emptyTitle = "No chat uploads read as your own data.",
        onRefresh = { c.load() },
        header = {
            item {
                Column {
                    SectionHeader("Own chat uploads", count = c.uploads.size)
                    HintText("Files you attached in chat that the agent reads as your own data. \"Mark untrusted\" makes one outside content.")
                }
            }
        },
    ) {
        cardItems(c.uploads, key = { "up:" + it.id }) { u ->
            ListRow(
                title = u.title.ifBlank { u.id },
                subtitle = listOf(if (u.marked) "Marked trusted" else "Own upload", TrustBatchText.size(u.size), TrustText.ago(u.at))
                    .filter { it.isNotBlank() }.joinToString(" · "),
                subtitleLines = 1,
                trailing = { LinkButton("Mark untrusted", { c.untrustUpload(u) }, danger = true) },
            )
        }
    }
}

// ── New memories (trust/review.js:1293-1372) ────────────────────

@Composable
private fun NewList(c: TrustController, ctx: FeatureContext) {
    val items = c.newItems
    StateList(
        loading = c.loading,
        error = c.error,
        isEmpty = items.isEmpty(),
        emptyTitle = if (c.newMode == "off") "Checking new memories is off (Settings > Memory & Skills)." else "No new memories since your last review.",
        onRefresh = { c.load() },
        header = {
            if (items.isNotEmpty()) item {
                val n = items.size
                Column {
                    SectionHeader("New memories", count = n)
                    dev.outis.app.core.ui.components.NewSinceBar(c.newSince, n, onMarkAll = c::seenAll)
                    HintText("$n new memor${if (n == 1) "y" else "ies"}${if (c.newMode == "outside") " from outside content" else ""}. Mark trusted, edit, trash, or mark as read.")
                }
            }
        },
    ) {
        cardItems(items, key = { it.itemKey }) { it ->
            Column(Modifier.padding(bottom = Space.sm)) {
                ListRow(
                    title = it.text ?: it.title,
                    subtitle = listOfNotNull(it.kind ?: "memory", it.source, TrustText.ago(it.at).takeIf { a -> a.isNotEmpty() }).joinToString(" · "),
                    subtitleLines = 1,
                    trailing = {
                        dev.outis.app.core.ui.components.SeenBadge(it.seen)
                        if (!it.trusted) Badge("outside content", tone = BadgeTone.Warn)
                    },
                )
                if (it.seen.isChanged) dev.outis.app.core.ui.components.SeenDiffBlock(it.seen.diff, Modifier.padding(horizontal = Space.md))
                TrustText.provenance(it).takeIf { p -> p.isNotBlank() }?.let { p -> HintText(p, Modifier.padding(start = Space.xs)) }
                FlowRow4(Modifier.padding(horizontal = Space.md)) {
                    if (!it.trusted) LinkButton("Mark trusted", { c.askMark(listOf(it)) })
                    LinkButton("Edit", { ctx.openFeature("memory", it.id) })
                    LinkButton("Trash", { c.trashMemory(it.id) }, danger = true)
                    LinkButton("Seen", { c.seen(listOf(it.id)) })
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FlowRow4(modifier: Modifier, content: @Composable () -> Unit) {
    FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) { content() }
}

// ── Rules / Trusted by rule (trust/review.js:665-691) ───────────

@Composable
private fun RulesList(c: TrustController, openInStore: (TrustItem) -> Unit) {
    val r = c.rules
    StateList(
        loading = c.loading,
        error = c.error,
        isEmpty = r.rules.isEmpty() && r.byRule.isEmpty(),
        emptyTitle = "No source rules yet.",
        emptyBody = "Trust this source (in an item's group) adds one: new items from it that the scan finds nothing in are marked trusted.",
        onRefresh = { c.load() },
    ) {
        if (r.rules.isNotEmpty()) {
            item { SectionHeader("Trust rules", count = r.rules.size) }
            cardItems(r.rules, key = { "rule:" + it.ruleId }) { rule ->
                val n = r.byRule.count { b -> b.rule == rule.label }
                ListRow(
                    title = rule.label,
                    subtitle = listOfNotNull(rule.kind, "added ${TrustText.ago(rule.at)}", "$n to spot-check".takeIf { n > 0 }).joinToString(" · ") +
                        "\nNew items from this source that the scan finds nothing in are marked trusted when Trust lists them. Items with scan hits and chats stay in the queue.",
                    subtitleLines = 4,
                    trailing = { LinkButton("Remove rule", { c.removeRule(rule) }, danger = true) },
                )
            }
        }
        if (r.byRule.isNotEmpty()) {
            item {
                SectionHeader("Trusted by rule", count = r.byRule.size, action = {
                    GhostButton("All look fine", { c.byRuleOk(r.byRule.map { it.seenId }) }, small = true)
                })
            }
            cardItems(r.byRule, key = { "by:" + it.seenId }) { b ->
                Column(Modifier.padding(bottom = Space.sm)) {
                    ListRow(
                        title = b.title.ifBlank { b.id },
                        subtitle = listOf(TrustQueue.storeLabel(b.store), b.rule, TrustText.ago(b.at)).filter { it.isNotBlank() }.joinToString(" · "),
                        subtitleLines = 1,
                    )
                    FlowRow4(Modifier.padding(horizontal = Space.md)) {
                        LinkButton("Open", { openInStore(TrustItem(store = b.store, id = b.id, title = b.title)) })
                        LinkButton("Looks fine", { c.byRuleOk(listOf(b.seenId)) })
                        LinkButton("Mark untrusted", { c.byRuleUntrust(b) }, danger = true)
                    }
                }
            }
        }
    }
}

// ── Trusted by you ──────────────────────────────────────────────

@Composable
private fun MarksList(c: TrustController) {
    StateList(
        loading = c.loading,
        error = c.error,
        isEmpty = c.marks.isEmpty(),
        emptyTitle = "Nothing marked trusted yet.",
        onRefresh = { c.load() },
        header = { item { SectionHeader("Trusted by you", count = c.marks.size) } },
    ) {
        cardItems(c.marks, key = { it.markId }) { m ->
            ListRow(
                title = m.title.ifBlank { m.id },
                subtitle = listOfNotNull(TrustQueue.storeLabel(m.store), "${TrustText.markVerb(m)} ${TrustText.ago(m.at)}", "undone".takeIf { m.undoneAt != null })
                    .joinToString(" · "),
                subtitleLines = 1,
                trailing = if (m.undoneAt == null) ({ LinkButton(TrustText.unmarkLabel(m), { c.undo(listOf(m.markId)) }) }) else null,
            )
        }
    }
}

// ── Confirm ─────────────────────────────────────────────────────

/** The web confirms a trust mark and lists every item with its scan hits (trust/review.js:977-1013). */
@Composable
private fun MarkConfirm(p: PendingMark, onCancel: () -> Unit, onOk: () -> Unit) {
    val n = p.items.size
    OutisDialog(
        onDismiss = onCancel,
        title = if (n == 1) "Mark trusted?" else "Mark $n items trusted?",
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(TrustText.confirmText(n), style = MaterialTheme.typography.bodyMedium)
                p.items.take(50).forEach { it ->
                    val why = it.risk?.takeIf { r -> !r.level.isNullOrEmpty() && r.level != "none" }?.let { r -> " (scan: ${r.why})" } ?: ""
                    Text("${TrustQueue.storeLabel(it.store)}: ${it.title}$why", style = MaterialTheme.typography.bodySmall)
                }
                if (n > 50) Text("…and ${n - 50} more", style = MaterialTheme.typography.bodySmall)
                if (p.items.any { it.store == "chat" }) Hint(TrustText.CHAT_NOTE)
            }
        },
        confirmButton = { PrimaryButton(if (n == 1) "Mark trusted" else "Mark $n trusted", onOk, small = true) },
        dismissButton = { GhostButton("Cancel", onCancel, small = true) },
    )
}
