package dev.outis.app.feature.messages

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry

/** Messages (src/messages/): what Outis sends you from a chat (`send_user`) or an automation run. List -> detail;
 * `ctx.arg` = a message id (notification link `#open=messages&id=<id>`). */
val messagesFeature = FeatureEntry(
    key = MessagesUnread.KEY,
    label = "Messages",
    icon = OutisIcons.MessageSquareText,
    content = { ctx -> MessagesScreen(ctx) },
)

@Composable
private fun MessagesScreen(ctx: FeatureContext) {
    val vm: MessagesViewModel = viewModel { MessagesViewModel(ctx.container) }
    val s by vm.state.collectAsState()
    val snack = remember { SnackbarHostState() }
    var argHandled by rememberSaveable { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        val arg = ctx.arg
        if (!argHandled && !arg.isNullOrBlank()) { vm.select(arg); argHandled = true }
        vm.notices.collect { snack.showSnackbar(it) }
    }
    OnLive(*MessagesViewModel.AREAS) { vm.onLive() }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val showDetail = s.selectedId != null
        if (!wide && showDetail) BackHandler { vm.select(null) }
        Row(Modifier.fillMaxSize()) {
            if (wide || !showDetail) {
                Box(if (wide) Modifier.width(380.dp).fillMaxHeight() else Modifier.fillMaxSize()) {
                    Scaffold(
                        topBar = { OutisTopBar("Messages", onBack = ctx.onBack) },
                        snackbarHost = { if (!showDetail || wide) OutisSnackbarHost(snack) },
                        containerColor = MaterialTheme.colorScheme.background,
                    ) { pad -> MessageList(vm, s, Modifier.padding(pad)) }
                }
            }
            if (wide) VerticalDivider(color = MaterialTheme.colorScheme.outline)
            if (showDetail) {
                Box(Modifier.weight(1f).fillMaxHeight()) {
                    MessageDetailPane(vm, ctx, s, snack = if (wide) null else snack, onBack = { vm.select(null) })
                }
            } else if (wide) {
                Box(Modifier.weight(1f).fillMaxHeight(), contentAlignment = Alignment.Center) {
                    Text("Pick a message.", color = MaterialTheme.colorScheme.muted)
                }
            }
        }
    }

    s.confirmDelete?.let {
        ConfirmDialog(MessagesLogic.DELETE_TITLE, MessagesLogic.DELETE_TEXT, confirm = "Delete", danger = true,
            onDismiss = vm::cancelDelete, onConfirm = vm::confirmDelete)
    }
}

@Composable
private fun MessageList(vm: MessagesViewModel, s: MessagesState, modifier: Modifier) {
    Column(modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(Space.sm),
        ) {
            SegmentedTabs(
                items = listOf(TabItem("Inbox", count = s.unread.takeIf { it > 0 }), TabItem("Archived")),
                selected = if (s.archived) 1 else 0,
                onSelect = { vm.setArchivedView(it == 1) },
                modifier = Modifier.weight(1f),
            )
            if (!s.archived) GhostButton("Mark all read", onClick = vm::markAllRead, enabled = s.unread > 0, small = true)
        }
        when {
            s.loading && s.items.isEmpty() -> LoadingState()
            s.error != null && s.items.isEmpty() -> ErrorState(s.error, onRetry = { vm.refresh() })
            s.items.isEmpty() -> EmptyState(
                if (s.archived) "Nothing archived" else "No messages",
                body = if (s.archived) null else "Messages Outis sends you from chats and automations land here.",
                icon = OutisIcons.MessageSquareText,
            )
            else -> LazyColumn(Modifier.fillMaxSize()) {
                MessagesLogic.groups(s.items).forEach { (day, rows) ->
                    item(key = "day:$day") { SectionHeader(day) }
                    items(rows, key = { it.id }) { m ->
                        MessageRow(m, selected = m.id == s.selectedId, onClick = { vm.select(m.id) })
                    }
                }
                if (s.more) item(key = "more") {
                    Box(Modifier.fillMaxWidth().padding(Space.md), contentAlignment = Alignment.Center) {
                        GhostButton("Load more", onClick = vm::loadMore, loading = s.loadingMore, small = true)
                    }
                }
            }
        }
    }
}

/** One row: unread dot, source name (bold while unread), time, preview. */
@Composable
private fun MessageRow(m: UserMessage, selected: Boolean, onClick: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val unread = !m.read
    Column(
        Modifier.fillMaxWidth()
            .background(if (selected) c.accentTint else c.background)
            .clickable(onClick = onClick)
            .semantics { if (unread) contentDescription = "Unread message from ${MessagesLogic.sourceLabel(m)}" },
    ) {
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), verticalAlignment = Alignment.Top) {
            Box(Modifier.padding(top = Space.xs + Space.xxs).size(Space.sm).clip(CircleShape)
                .background(if (unread) c.accent else androidx.compose.ui.graphics.Color.Transparent))
            Spacer(Modifier.width(Space.sm))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        MessagesLogic.sourceLabel(m), Modifier.weight(1f),
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = if (unread) FontWeight.Bold else FontWeight.Normal,
                        color = if (unread) c.onSurface else c.muted,
                        maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                    Text(MessagesLogic.rowTime(m.createdAt), style = MaterialTheme.typography.labelSmall, color = c.muted)
                }
                Text(
                    MessagesLogic.preview(m.body), style = MaterialTheme.typography.bodySmall,
                    fontWeight = if (unread) FontWeight.Medium else FontWeight.Normal,
                    color = if (unread) c.onSurface else c.muted, maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
            }
        }
        HorizontalDivider(Modifier.padding(start = Space.gutter), color = c.divider)
    }
}
