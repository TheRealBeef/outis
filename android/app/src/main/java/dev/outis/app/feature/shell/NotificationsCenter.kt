package dev.outis.app.feature.shell

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.feature.messages.MessageDeleteDialog
import dev.outis.app.feature.messages.MessageDetailPane
import dev.outis.app.feature.messages.MessageList
import dev.outis.app.feature.messages.MessagesUnread
import dev.outis.app.feature.messages.MessagesViewModel
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.FeedItem
import dev.outis.app.core.platform.ToastLog
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.components.cardItems
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.time.OffsetDateTime

/** One stored notification: the feed entry plus its time and read state (src/notify/feed.py:133-149 item_dict). */
data class FeedRow(val item: FeedItem, val id: Long?, val createdAt: String?, val read: Boolean)

object FeedRows {
    fun parse(root: kotlinx.serialization.json.JsonElement?): List<FeedRow> =
        ((root as? JsonObject)?.get("items") as? JsonArray).orEmpty().mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            val item = FeedItem.from(o) ?: return@mapNotNull null
            FeedRow(
                item,
                (o["id"] as? JsonPrimitive)?.longOrNull,
                (o["created_at"] as? JsonPrimitive)?.contentOrNull,
                (o["read"] as? JsonPrimitive)?.booleanOrNull == true,
            )
        }.asReversed()

    /** The `{ids}` a mark-read call returns: the rows it changed, the Undo's input. */
    fun markedIds(root: kotlinx.serialization.json.JsonElement?): List<Long> =
        ((root as? JsonObject)?.get("ids") as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.longOrNull }

    /** `POST /api/notifications/feed/read` body: [ids] and / or everything up to [before]. */
    fun readBody(ids: List<Long>?, before: Long?): JsonObject = buildJsonObject {
        if (ids != null) put("ids", JsonArray(ids.map { JsonPrimitive(it) }))
        if (before != null) put("before", before)
    }

    /** `POST /api/notifications/feed/unread` body: the Undo of a mark-read. */
    fun unreadBody(ids: List<Long>): JsonObject = buildJsonObject { put("ids", JsonArray(ids.map { JsonPrimitive(it) })) }

    /** The Undo toast of Mark all read; null when nothing changed (no Undo to offer). */
    fun markedText(ids: List<Long>): String? = when (ids.size) {
        0 -> null
        1 -> "Marked 1 notification read"
        else -> "Marked ${ids.size} notifications read"
    }
}

/** The Inbox (feature key `messages`), as the web's window: tabs Needs you (`GET /api/needs-you`: decisions and unread
 * failures, InboxLogic; tap opens, alerts Dismiss with Undo) | Messages (MessageList) | Notifications (the server feed
 * `GET /api/notifications/feed?limit=`, newest first; tap opens and marks read through `POST
 * /api/notifications/feed/read`; Mark all read offers Undo through `/feed/unread` with the returned ids,
 * src/notify/routes/notifications.py) with this app run's toasts under it. `ctx.arg` = a message id, or InboxLogic.ARG_MESSAGES. */
@Composable
fun InboxScreen(ctx: FeatureContext) {
    val container = ctx.container
    val messagesVm: MessagesViewModel = viewModel { MessagesViewModel(container) }
    val messages by messagesVm.state.collectAsState()
    val unreadMessages by MessagesUnread.count.collectAsState()
    var tab by rememberSaveable { mutableIntStateOf(InboxLogic.firstTab(ctx.arg)) }
    var argHandled by rememberSaveable { mutableStateOf(false) }
    val onOpen: (DeepLink) -> Unit = { link ->
        when (link) {
            is DeepLink.Chat -> ctx.openChat(link.sessionId)
            is DeepLink.Feature -> ctx.openFeature(link.key, link.arg)
        }
    }
    val scope = rememberCoroutineScope()
    val toasts by ToastLog.entries.collectAsState()
    val known = remember { Features.all.map { it.key }.toSet() }
    LaunchedEffect(tab) { if (tab == InboxLogic.TAB_NOTES) ToastLog.markSeen() }
    val feed = dev.outis.app.core.ui.components.rememberLoad(errorText = { it.userText("Could not load notifications") }) {
        FeedRows.parse(container.api.get("/api/notifications/feed", mapOf("limit" to 100)).jsonElement())
    }
    val needs = dev.outis.app.core.ui.components.rememberLoad(errorText = { it.userText("Could not check what waits for you") }) {
        dev.outis.app.feature.today.NeedsYouMap.parse(OutisJson.parseToJsonElement(container.api.needsYouBody()))
    }
    val today = remember { dev.outis.app.feature.today.TodayApi(container.api) }
    dev.outis.app.core.platform.events.OnLive(dev.outis.app.core.platform.events.LiveRefresh.NOTIFICATIONS) { feed.reload() }
    dev.outis.app.core.platform.events.OnLive("needs_you") { needs.reload() }
    val rows = feed.data
    val error = feed.error
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(Unit) {
        val arg = InboxLogic.messageId(ctx.arg)
        if (!argHandled && arg != null) { messagesVm.select(arg); argHandled = true }
        messagesVm.notices.collect { snack.showSnackbar(it) }
    }
    dev.outis.app.core.platform.events.OnLive(*MessagesViewModel.AREAS) { messagesVm.onLive() }
    fun markRead(ids: List<Long>?, before: Long? = null, undo: Boolean = false) = scope.launch {
        val marked = attempt { FeedRows.markedIds(container.api.postJson("/api/notifications/feed/read", FeedRows.readBody(ids, before)).jsonElement()) }
        feed.reload()
        val got = marked.getOrNull().orEmpty()
        val text = FeedRows.markedText(got)
        if (undo && text != null) snack.toast(scope, text, "Undo") {
            attempt { container.api.postJson("/api/notifications/feed/unread", FeedRows.unreadBody(got)) }
                .onFailure { snack.toast(scope, dev.outis.app.core.ui.errorLine(it, dev.outis.app.core.ui.components.UNDO_FAILED_PREFIX), long = false) }
            feed.reload()
        }
        marked.exceptionOrNull()?.let { snack.toast(scope, it.userText("Could not mark read"), long = false) }
    }
    fun openNeeds(src: dev.outis.app.feature.today.NeedsSource, it: dev.outis.app.feature.today.NeedsItem) {
        val open = dev.outis.app.feature.today.NeedsYouMap.open(it, src)
        (open.target as? dev.outis.app.feature.today.NeedsTarget.Href)?.feedId?.let { id ->
            scope.launch { attempt { today.readNotification(id) }; needs.reload(); feed.reload() }
        }
        onOpen(InboxLogic.link(open, known))
    }
    fun dismissNeeds(src: dev.outis.app.feature.today.NeedsSource, it: dev.outis.app.feature.today.NeedsItem) = scope.launch {
        val done = attempt { today.dismiss(src.key, it.id) }
        needs.reload(); feed.reload()
        done.exceptionOrNull()?.let { e -> snack.toast(scope, e.userText("Could not dismiss"), long = false); return@launch }
        if (it.restorable) snack.toast(scope, "Dismissed", "Undo") {
            attempt { today.restore(src.key, it.id) }
            needs.reload(); feed.reload()
        }
    }

    fun runNeeds(action: dev.outis.app.feature.today.NeedsAction) = scope.launch {
        val done = attempt { today.run(action) }
        snack.toast(scope, done.exceptionOrNull()?.userText("Not done") ?: "Going on", long = false)
        needs.reload()
    }

    fun applyNeeds(src: dev.outis.app.feature.today.NeedsSource, it: dev.outis.app.feature.today.NeedsItem) = scope.launch {
        val done = attempt { today.apply(src.key, it.id) }
        needs.reload(); feed.reload()
        done.exceptionOrNull()?.let { e -> snack.toast(scope, e.userText("Could not apply"), long = false); return@launch }
        if (it.restorable) snack.toast(scope, "Applied", "Undo") {
            attempt { today.restore(src.key, it.id) }
                .onFailure { e -> snack.toast(scope, e.userText("Could not undo"), long = false) }
            needs.reload(); feed.reload()
        }
    }

    if (messages.selectedId != null && tab == InboxLogic.TAB_MESSAGES) {
        BackHandler { messagesVm.select(null) }
        MessageDetailPane(messagesVm, ctx, messages, snack = snack, onBack = { messagesVm.select(null) })
        MessageDeleteDialog(messagesVm, messages)
        return
    }

    Scaffold(
        topBar = {
            OutisTopBar("Inbox", onBack = ctx.onBack, icon = ShellNotifyIcons.Bell) {
                OutisIconButton(OutisIcons.Settings, contentDescription = "Phone notifications", onClick = ctx.openPhoneSetup)
                OutisIconButton(OutisIcons.Refresh, contentDescription = "Refresh", onClick = { needs.reload(); feed.reload(); messagesVm.refresh(quiet = true) })
            }
        },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        val list = rows?.let(InboxLogic::notes)
        val unread = list?.let(InboxLogic::unread) ?: 0
        Column(Modifier.fillMaxSize().padding(pad)) {
            UnderlineTabs(
                listOf(
                    TabItem("Needs you", count = needs.data?.total?.takeIf { it > 0 }),
                    TabItem("Messages", count = unreadMessages.takeIf { it > 0 }),
                    TabItem("Notifications", count = unread.takeIf { it > 0 }),
                ),
                tab, { tab = it },
            )
            when (tab) {
                InboxLogic.TAB_MESSAGES -> MessageList(messagesVm, messages, Modifier.weight(1f))
                InboxLogic.TAB_NEEDS -> LazyColumn(Modifier.fillMaxWidth().weight(1f), contentPadding = PaddingValues(bottom = Space.xl)) {
                    val waiting = InboxLogic.needsRows(needs.data)
                    val needsError = needs.error
                    when {
                        needs.data == null && needsError != null -> item("n-err") { ErrorState(needsError, onRetry = { needs.reload() }) }
                        needs.data == null -> item("n-load") { LoadingState() }
                        waiting.isEmpty() -> item("n-empty") {
                            Text("Nothing is waiting for you.", style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                        }
                        else -> cardItems(waiting, key = { (_, it) -> "n:" + it.key.ifBlank { it.id } }) { (src, it) ->
                            Column {
                                ListRow(
                                    it.title,
                                    subtitle = it.detail.takeIf(String::isNotBlank),
                                    subtitleLines = Int.MAX_VALUE,
                                    meta = src.label,
                                    trailing = it.action?.let { a -> { LinkButton(a.label, onClick = { runNeeds(a) }) } }
                                        ?: if (it.dismissable && !it.appliable) ({ LinkButton("Dismiss", onClick = { dismissNeeds(src, it) }) }) else null,
                                    onClick = { openNeeds(src, it) },
                                )
                                dev.outis.app.feature.today.NeedsChange(it, onApply = { applyNeeds(src, it) }, onDismiss = { dismissNeeds(src, it) })
                            }
                        }
                    }
                }
                else -> LazyColumn(Modifier.fillMaxWidth().weight(1f), contentPadding = PaddingValues(bottom = Space.xl)) {
                    when {
                        list == null && error != null -> item("err") { ErrorState(error, onRetry = { feed.reload() }) }
                        list == null -> item("load") { LoadingState() }
                        list.isEmpty() -> item("empty") { EmptyState("No notifications yet.", icon = ShellNotifyIcons.Bell) }
                        else -> {
                            if (unread > 0) item("h") {
                                SectionHeader("Unread", count = unread, action = {
                                    LinkButton("Mark all read", onClick = { markRead(null, list.mapNotNull { it.id }.maxOrNull(), undo = true) })
                                })
                            }
                            cardItems(list, key = { "f:" + (it.id ?: it.item.notificationId) }) { r ->
                                ListRow(
                                    r.item.title,
                                    subtitle = r.item.body.takeIf(String::isNotBlank),
                                    subtitleLines = Int.MAX_VALUE,
                                    meta = ago(r.createdAt),
                                    trailing = if (r.read) null else ({
                                        if (!r.item.routine) Badge("New", tone = BadgeTone.Accent)
                                        r.id?.let { id -> OutisIconButton(OutisIcons.Check, contentDescription = "Mark as read", onClick = { markRead(listOf(id)) }) }
                                    }),
                                    onClick = {
                                        r.id?.let { if (!r.read) markRead(listOf(it)) }
                                        onOpen(r.item.link(known))
                                    },
                                )
                            }
                        }
                    }
                    if (toasts.isNotEmpty()) {
                        item("t-h") { SectionHeader("Your recent actions", count = toasts.size, action = { LinkButton("Clear", onClick = ToastLog::clear) }) }
                        cardItems(toasts, key = { "t:" + it.atMs + it.text }) { t ->
                            ListRow(
                                t.text,
                                meta = dev.outis.app.core.ui.RelTime.ofMillis(t.atMs),
                                subtitle = t.action?.let { "Action: $it" },
                                chevron = t.link != null,
                                onClick = t.link?.let { l -> { onOpen(l) } },
                            )
                        }
                        item("t-note") {
                            Text("Undo and other toast actions work only while the toast shows.", style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                        }
                    }
                }
            }
        }
    }
    MessageDeleteDialog(messagesVm, messages)
}

private fun ago(iso: String?): String = dev.outis.app.core.ui.RelTime.of(iso)

internal object ShellNotifyIcons {
    val Bell: ImageVector get() = OutisIcons.Bell
    val Messages: ImageVector get() = OutisIcons.MessageSquareText
}
