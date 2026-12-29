package dev.outis.app.feature.automations

import dev.outis.app.core.ui.components.PollQuietly
import dev.outis.app.core.ui.components.rememberLoad
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.zIndex
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalTime
import kotlin.math.roundToInt

/** Texts of the Queue tab (web automations/queue.js). */
object QueueText {
    private val KIND = mapOf("followup" to "Follow-up", "new" to "New chat")

    /** `_headHtml`: the queue's one-line state. */
    fun head(st: QueueSwitches?, items: List<QueueItem>): String {
        val running = items.firstOrNull { it.status == "running" }
        val line = when {
            st?.paused == true -> "Paused" + (st.pausedReason?.takeIf { it.isNotBlank() }?.let { ": $it" } ?: "") + "."
            st?.holdUntil != null -> "Starts at ${st.holdClock.orEmpty()}."
            running != null -> "Running: ${running.chat ?: "a chat"}."
            items.isNotEmpty() -> "Waiting for the next start condition."
            else -> "Nothing queued."
        }
        return "$line One queued chat runs at a time."
    }

    /** `_rowHtml` meta: kind, start condition (waiting), files, chat type. */
    fun meta(q: QueueItem): String = listOfNotNull(
        KIND[q.kind] ?: q.kind,
        q.startText?.takeIf { q.status == "queued" && it.isNotBlank() },
        q.files.takeIf { it > 0 }?.let { "$it file${if (it == 1) "" else "s"}" },
        dev.outis.app.core.network.PlanState.fromWire(q.planState)?.takeIf { it != dev.outis.app.core.network.PlanState.AUTO }?.label,
    ).joinToString(" · ")

    /** Waiting ids with [id] moved by [delta], or null at an edge. */
    fun moved(items: List<QueueItem>, id: String, delta: Int): List<String>? {
        val ids = items.filter { it.status == "queued" }.map { it.id }.toMutableList()
        val at = ids.indexOf(id)
        val to = at + delta
        if (at < 0 || to < 0 || to >= ids.size) return null
        ids.removeAt(at)
        ids.add(to, id)
        return ids
    }

    /** Waiting ids with [id] dragged [steps] rows (clamped to the waiting list), or null when it stays put. */
    fun dropped(items: List<QueueItem>, id: String, steps: Int): List<String>? {
        val ids = items.filter { it.status == "queued" }.map { it.id }.toMutableList()
        val at = ids.indexOf(id)
        if (at < 0) return null
        val to = (at + steps).coerceIn(0, ids.size - 1)
        if (to == at) return null
        ids.removeAt(at)
        ids.add(to, id)
        return ids
    }

    /** The last digest card's head (queue.js `_digestHtml`): "Last digest" + when. */
    fun digestHead(d: QueueDigest, now: java.time.Instant): String =
        "Last digest" + (d.at?.let { AutomationLogic.relTime(it, now) }?.let { " · $it" } ?: "")

    val AGAIN = setOf("failed", "attention", "interrupted", "cancelled")
}

/**
 * Chat queue (web automations/queue.js): the queue's state with Pause / Resume, "Start queue at" and the digest time;
 * waiting items drag (handle) / Up / Down / Edit (message + start condition) / Run now / Remove, a running one Stop,
 * finished ones Run again / Remove; every row opens its chat; the last digest under the lists. Polls 5 s while one
 * runs, 15 s otherwise (not while editing or dragging).
 */
@Composable
internal fun QueueList(api: AutomationsApi, nav: AutoNav, snackbar: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val load = rememberLoad { api.queue() }
    val data = load.data
    val night = rememberLoad { api.overnight() to attempt { api.podcast() }.getOrNull() }
    var nightJob by remember { mutableStateOf<OvernightJob?>(null) }
    var nightAdd by remember { mutableStateOf(false) }
    var nightFeed by remember { mutableStateOf<String?>(null) }
    var nightItem by remember { mutableStateOf<PodcastItem?>(null) }
    var menuFor by remember { mutableStateOf<QueueItem?>(null) }
    var editing by remember { mutableStateOf<QueueItem?>(null) }
    var holdPick by remember { mutableStateOf(false) }
    var digestPick by remember { mutableStateOf(false) }
    var digestMenu by remember { mutableStateOf(false) }
    var dragId by remember { mutableStateOf<String?>(null) }
    var dragOffset by remember { mutableFloatStateOf(0f) }
    var rowHeight by remember { mutableIntStateOf(1) }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    load.PollQuietly(lifecycle, paused = { editing != null || dragId != null }) { q ->
        val busy = q?.items.orEmpty().any { it.status == "running" }
        dev.outis.app.core.platform.events.PollPolicy.nextMs(busy, dev.outis.app.core.platform.events.LiveEvents.streamUp, 5_000, 15_000, dev.outis.app.core.platform.events.PollPolicy.QUEUE_IDLE_STREAM_MS)
    }
    val live = data?.items.orEmpty()
    val recent = data?.recent.orEmpty()
    val st = data?.state
    fun act(block: suspend () -> Unit) = scope.tryLaunch(snackbar) { block(); load.reload() }
    night.PollQuietly(lifecycle, paused = { nightAdd }) { n ->
        val busy = n?.first?.jobs.orEmpty().any { it.state == "running" }
        if (busy) 5_000L else 20_000L
    }

    AutoList(
        load.loading, load.error, live.isEmpty() && recent.isEmpty() && st?.lastDigest == null, "Nothing queued. Send later in the composer queues a message.", onRefresh = { load.reload(); night.reload() },
        header = {
            overnightItems(night.data?.first, night.data?.second, Instant.now(),
                onJob = { nightJob = it }, onPauseAll = { p -> scope.tryLaunch(snackbar) { api.pauseOvernight(p); night.reload() } },
                onAddLink = { nightAdd = true }, onFeed = { nightFeed = night.data?.second?.feedUrl }, onItem = { nightItem = it })
            if (data != null) item {
                Text(QueueText.head(st, live), Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
            if (data != null) item {
                PillRow {
                    if (st?.paused == true) Pill("Resume queue", icon = OutisIcons.Send, onClick = { act { api.pauseQueue(false) } })
                    else Pill("Pause queue", icon = OutisIcons.Pause, onClick = { act { api.pauseQueue(true) } })
                    val hold = st?.holdUntil != null
                    Pill(if (hold) "Starts at ${st?.holdClock.orEmpty()}" else "Start queue at…", selected = hold, onClick = {
                        if (hold) { act { api.queueClock("hold", "") } } else { holdPick = true }
                    })
                    val digest = st?.digestClock?.takeIf { it.isNotBlank() }
                    Pill(digest?.let { "Digest at $it" } ?: "Digest: when through", onClick = { digestMenu = true })
                }
            }
        },
    ) {
        if (live.isNotEmpty()) {
            item { SectionHeader("Queued", count = live.size) }
            cardItems(live, key = { "q:" + it.id }) { q ->
                val dragging = dragId == q.id
                ListRow(
                    modifier = Modifier.onSizeChanged { rowHeight = it.height.coerceAtLeast(1) }
                        .zIndex(if (dragging) 1f else 0f)
                        .graphicsLayer { translationY = if (dragging) dragOffset else 0f },
                    selected = dragging,
                    leading = if (q.status != "queued" || live.count { it.status == "queued" } < 2) null else {
                        {
                            Icon(dev.outis.app.feature.tasks.TasksIcons.Drag, "Reorder ${q.chat ?: "queued chat"}",
                                Modifier.size(Dimens.touch).pointerInput(q.id, live) {
                                    detectDragGestures(
                                        onDragStart = { dragId = q.id; dragOffset = 0f },
                                        onDrag = { change, amount -> change.consume(); dragOffset += amount.y },
                                        onDragEnd = {
                                            val ids = QueueText.dropped(live, q.id, (dragOffset / rowHeight).roundToInt())
                                            dragId = null; dragOffset = 0f
                                            if (ids != null) act { load.data = api.reorderQueue(ids) }
                                        },
                                        onDragCancel = { dragId = null; dragOffset = 0f },
                                    )
                                },
                                tint = MaterialTheme.colorScheme.muted)
                        }
                    },
                    title = q.chat ?: "Chat",
                    subtitle = listOfNotNull(
                        if (q.status == "running") q.statusText else QueueText.meta(q).takeIf { it.isNotBlank() },
                        (q.message?.trim()?.takeIf { it.isNotEmpty() } ?: "(files only)").take(200),
                    ).joinToString("\n"),
                    divider = true,
                    onClick = { menuFor = q },
                    onLongClick = { menuFor = q },
                    trailing = { q.statusText?.takeIf { it.isNotBlank() }?.let { Badge(it, tone = if (q.status == "running") BadgeTone.Accent else BadgeTone.Neutral) } },
                )
            }
        }
        if (recent.isNotEmpty()) {
            item { SectionHeader("Finished", count = recent.size) }
            cardItems(recent, key = { "r:" + it.id }) { q ->
                ListRow(
                    title = q.chat ?: "Chat",
                    subtitle = listOfNotNull(q.statusText, (q.reason?.takeIf { it.isNotBlank() } ?: q.result)?.trim()?.takeIf { it.isNotEmpty() }?.take(200))
                        .joinToString("\n"),
                    divider = true,
                    onClick = { menuFor = q },
                    onLongClick = { menuFor = q },
                )
            }
        }
        st?.lastDigest?.let { d ->
            item { SectionHeader(QueueText.digestHead(d, Instant.now())) }
            item {
                Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)) {
                    if (d.title.isNotBlank()) Text(d.title, style = MaterialTheme.typography.bodyMedium)
                    d.lines.forEach { l -> Text("· $l", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                }
            }
        }
    }

    OvernightSheets(api, scope, snackbar, night.data?.first?.jobs.orEmpty(),
        nightJob, { nightJob = null }, nightAdd, { nightAdd = false }, nightFeed, { nightFeed = null },
        nightItem, { nightItem = null }, reload = { night.reload() })
    menuFor?.let { q ->
        val queued = q.status == "queued"
        ActionSheet(q.chat ?: "Queued message", buildList {
            if (queued) {
                QueueText.moved(live, q.id, -1)?.let { ids -> add(SheetAction("Move up") { act { load.data = api.reorderQueue(ids) } }) }
                QueueText.moved(live, q.id, 1)?.let { ids -> add(SheetAction("Move down") { act { load.data = api.reorderQueue(ids) } }) }
                add(SheetAction("Edit") { editing = q })
                add(SheetAction("Run now") { act { snackbar.showSnackbar(if (api.runQueuedNow(q.id)) "It starts next, after the running one." else "Starting now.") } })
                add(SheetAction("Remove", danger = true) { act { api.removeQueued(q.id) } })
            } else if (q.status == "running") {
                add(SheetAction("Stop", OutisIcons.Stop) { act { api.cancelQueued(q) } })
            } else {
                if (q.status in QueueText.AGAIN) add(SheetAction("Run again") { act { api.runQueuedNow(q.id) } })
                add(SheetAction("Remove", danger = true) { act { api.removeQueued(q.id) } })
            }
            add(SheetAction("Open chat", OutisIcons.Chat) { nav.openChat(q.sessionId) })
        }, onDismiss = { menuFor = null })
    }
    editing?.let { q ->
        var message by remember(q.id) { mutableStateOf(q.message.orEmpty()) }
        var start by remember(q.id) { mutableStateOf(QueueStart.of(q.startKind, q.startSessionId ?: q.sessionId, q.startAt)) }
        OutisSheet(onDismiss = { editing = null; load.reload() }, title = "Edit queued message") {
            OutisTextField(message, { message = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), label = "Message", singleLine = false, minLines = 3)
            QueueStartFields(api.outis, start, { start = it }, defaultChat = q.sessionId)
            Row(Modifier.padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Save", small = true, onClick = {
                    val problem = start.problem()
                    if (problem != null) { scope.launch { snackbar.showSnackbar(problem) }; return@PrimaryButton }
                    act { api.updateQueued(q.id, message, start); editing = null }
                })
                GhostButton("Cancel", small = true, onClick = { editing = null; load.reload() })
            }
        }
    }
    if (digestMenu) {
        ActionSheet("Digest", listOf(
            SheetAction("When the queue is through") { act { api.queueClock("digest", "") } },
            SheetAction("At a time…") { digestPick = true },
        ), onDismiss = { digestMenu = false })
    }
    if (holdPick) {
        dev.outis.app.feature.tasks.TimePick(LocalTime.of(1, 0), onDismiss = { holdPick = false }) { t ->
            holdPick = false
            act { api.queueClock("hold", "%02d:%02d".format(t.hour, t.minute)) }
        }
    }
    if (digestPick) {
        dev.outis.app.feature.tasks.TimePick(LocalTime.of(7, 0), onDismiss = { digestPick = false }) { t ->
            digestPick = false
            act { api.queueClock("digest", "%02d:%02d".format(t.hour, t.minute)) }
        }
    }
}
