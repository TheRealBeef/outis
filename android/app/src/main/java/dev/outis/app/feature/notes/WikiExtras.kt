package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.FiraCode
import kotlinx.coroutines.launch

/** A version's stored timestamp as the app's date and time ("21 Oct 2026, 12:00", phone zone). */
fun shortTs(ts: String): String = dev.outis.app.core.ui.DateText.isoDateTime(ts)

/** One version row's words: who and what (vault/history.js). */
fun versionLine(v: VersionRow): String {
    val op = when (v.op) {
        "move" -> "Moved" + (v.prevPath?.let { " from ${WikiResolver.noExt(it)}" } ?: "")
        "delete" -> "Deleted"
        "restore" -> "Restored"
        "create" -> "Created"
        else -> "Edited"
    }
    val who = when (v.author) { "user" -> "you"; "agent" -> "the agent"; "external" -> "outside Outis"; "system" -> "Outis"; null, "" -> null; else -> v.author }
    return listOfNotNull(op, who?.let { "by $it" }, v.reason?.takeIf { it.isNotBlank() }?.let { "($it)" }).joinToString(" ")
}

/** Versions of a page: list, view one, restore (GET /api/vault/history, /version; POST /restore). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HistoryScreen(ui: NotesUi, id: String, path: String) {
    var hist by remember { mutableStateOf<HistoryResponse?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var viewing by remember { mutableStateOf<VersionRow?>(null) }
    LaunchedEffect(reload) {
        attempt { ui.api.history(id) }.onSuccess { hist = it; error = null }.onFailure { error = it.userText() }
        refreshing = false
    }
    Scaffold(
        snackbarHost = { OutisSnackbarHost(ui.snackbar) },
        topBar = {
            OutisTopBar("History: ${WikiResolver.stem(path)}", onBack = { ui.back() }, icon = NotesIcons.History)
        },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ }, modifier = Modifier.fillMaxSize().padding(pad)) {
            val h = hist
            when {
                h == null && error != null -> ErrorState("Couldn't load the history. $error", onRetry = { reload++ })
                h == null -> LoadingState()
                h.versions.isEmpty() -> EmptyState("No versions recorded yet")
                else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                    item { SectionHeader("Versions", count = h.versions.size) }
                    cardItems(h.versions, key = { it.v }) { v ->
                        ListRow(
                            shortTs(v.ts),
                            subtitle = versionLine(v),
                            icon = NotesIcons.History,
                            iconTint = MaterialTheme.colorScheme.muted,
                            trailing = if (v.current) { { Badge("Current", tone = BadgeTone.Success) } } else null,
                            enabled = v.op != "delete",
                            divider = v != h.versions.last(),
                            onClick = {
                                ui.scope.launch {
                                    attempt { ui.api.version(id, v.v) }.onSuccess { viewing = it.copy(current = v.current) }.onFailure { ui.toast(it.userText()) }
                                }
                            },
                        )
                    }
                }
            }
        }
    }
    var currentBody by remember { mutableStateOf<String?>(null) }
    var showDiff by remember { mutableStateOf(true) }
    LaunchedEffect(viewing?.v) {
        if (viewing != null && currentBody == null) currentBody = attempt { ui.api.page(id = id).body }.getOrNull()
    }
    viewing?.let { v ->
        OutisSheet(onDismiss = { viewing = null }, title = shortTs(v.ts), subtitle = versionLine(v), scrollable = false) {
            val (fm, body) = Frontmatter.split(v.text.orEmpty())
            val cur = currentBody
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(Space.gutter)) {
                if (!v.current) PrimaryButton("Restore this version", {
                    viewing = null
                    ui.scope.launch {
                        attempt { ui.api.restore(id, v.v, hist?.hash) }
                            .onSuccess { ui.toast("Restored version ${v.v}. The text before it is kept as a version too."); currentBody = null; reload++ }
                            .onFailure { e ->
                                ui.toast(if (ConflictLogic.isConflict(e)) "The page changed since you opened its history; reload and try again." else e.userText())
                            }
                    }
                }, small = true)
                if (!v.current && cur != null) {
                    Spacer(Modifier.height(8.dp))
                    dev.outis.app.core.ui.components.SegmentedTabs(listOf(dev.outis.app.core.ui.components.TabItem("Changes"), dev.outis.app.core.ui.components.TabItem("Text")),
                        selected = if (showDiff) 0 else 1, onSelect = { showDiff = it == 0 })
                }
                if (!v.current && cur != null && showDiff) {
                    Spacer(Modifier.height(8.dp))
                    Text("Changes if version ${v.v} is restored", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                    Spacer(Modifier.height(4.dp))
                    val diff = ConflictLogic.lineDiff(body, cur)
                    if (diff.none { it.side != DiffLine.Side.BOTH }) Text("Same text as now", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    else DiffView(diff, mineLabel = "+ after restore", diskLabel = "- now")
                } else if (!fm.isNullOrBlank()) {
                    Spacer(Modifier.height(8.dp))
                    Text(fm, style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode), color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.fillMaxWidth().clip(OutisShapes.control).background(MaterialTheme.colorScheme.codeBg).padding(Space.sm))
                }
                if (v.current || cur == null || !showDiff) {
                    Spacer(Modifier.height(8.dp))
                    WikiMarkdown(WikiLinks.toMarkdown(body), onWikiLink = { _, _ -> }, onUrl = { ui.openUrl(it) })
                }
                Spacer(Modifier.height(32.dp))
            }
        }
    }
}

/** Lint: typos apart from pages not written yet (and planned pages), as the server sorts them. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LintScreen(ui: NotesUi) {
    var report by remember { mutableStateOf<LintReport?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    LaunchedEffect(reload) {
        attempt { ui.api.lint() }.onSuccess { report = it; error = null }.onFailure { error = it.userText() }
        refreshing = false
    }
    Scaffold(
        snackbarHost = { OutisSnackbarHost(ui.snackbar) },
        topBar = {
            OutisTopBar("Lint", onBack = { ui.back() }, icon = NotesIcons.Lint)
        },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ }, modifier = Modifier.fillMaxSize().padding(pad)) {
            val r = report
            when {
                r == null && error != null -> ErrorState("Couldn't lint the wiki. $error", onRetry = { reload++ })
                r == null -> LoadingState()
                r.typos.isEmpty() && r.unwritten.isEmpty() && r.planned.isEmpty() -> EmptyState("No broken links")
                else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = Space.gutter, top = Space.xs, end = Space.gutter, bottom = Space.xxl)) {
                    if (r.approximate) item {
                        Banner("Checked on the phone from the link graph: typos are names close to an existing page; the server's full lint (moved pages, planned: lists) is not reachable over HTTP yet.")
                    }
                    lintSection("Possible typos", "A link close to a page that exists.", r.typos, ui)
                    lintSection("Pages not written yet", "Links to pages nobody has written.", r.unwritten, ui)
                    lintSection("Planned pages", "Listed under planned:, or empty stub pages.", r.planned, ui)
                }
            }
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.lintSection(title: String, hint: String, rows: List<LintLink>, ui: NotesUi) {
    if (rows.isEmpty()) return
    item(key = "h-$title") { SectionHeader(title, count = rows.size, gutter = 0.dp) }
    item(key = "hint-$title") { Text(hint, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(bottom = Space.sm)) }
    item(key = "c-$title") {
        OutisCard(contentPadding = PaddingValues(0.dp)) {
            rows.forEachIndexed { i, l ->
                ListRow(
                    "[[${l.link}]]",
                    subtitle = "in ${WikiResolver.noExt(l.page)}",
                    divider = i < rows.lastIndex,
                    onClick = { ui.openPage(l.page) },
                    trailing = l.suggest?.let { s -> { GhostButton(WikiResolver.stem(s), { ui.openPage(s) }, small = true) } },
                )
            }
        }
    }
}
