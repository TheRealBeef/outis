package dev.outis.app.feature.tasks

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.snapping.rememberSnapFlingBehavior
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.AwaitPointerEventScope
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerInputChange
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlin.math.roundToInt

/** Drag state of one board: what is held, where, and the lanes / rows on screen (root coordinates). */
@Stable
internal class BoardDragState {
    var id by mutableStateOf<String?>(null)
    var title by mutableStateOf("")
    /** Pointer in board coordinates (the ghost). */
    var pointer by mutableStateOf(Offset.Zero)
    var grab = Offset.Zero
    var width by mutableStateOf(0)
    /** Lane key and insert index of the drop now. */
    var target by mutableStateOf<Pair<String, Int>?>(null)
    var from: TaskBoard.Lane? = null
    var board: LayoutCoordinates? = null
    val rows = HashMap<String, Rect>()
    val lanes = HashMap<String, Rect>()
    val laneLists = HashMap<String, LazyListState>()

    fun toRoot(local: Offset): Offset = board?.takeIf { it.isAttached }?.localToRoot(local) ?: local
}

/** True when the press ended or moved before the long-press timeout (a tap or a scroll). */
private suspend fun AwaitPointerEventScope.endsBeforeHold(down: PointerInputChange, slop: Float): Boolean {
    while (true) {
        val ev = awaitPointerEvent(PointerEventPass.Initial)
        val c = ev.changes.firstOrNull { it.id == down.id } ?: return true
        if (!c.pressed || c.isConsumed) return true
        if ((c.position - down.position).getDistance() > slop) return true
    }
}

/**
 * The board: lanes side by side (a phone shows one lane and the edge of the next, snapping; 600dp+ several),
 * each lane a list of task cards with "Add task". Long-press a card and move it to drag (between lanes: the drop
 * sets the lane's field; inside one: the order); long-press and let go = [onLongPress] (the row sheet, whose
 * Move to section / quadrant, Priority, Move to list and Tags rows do the same without dragging).
 * [rowsOf]: the cards of a lane with their depth (subtasks under their parent); only top-level rows count for order.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun TaskBoardView(
    lanes: List<TaskBoard.Lane>,
    dragEnabled: Boolean,
    rowsOf: (TaskBoard.Lane) -> List<Pair<TodoItem, Int>>,
    onDrop: (TaskBoard.Drop, TaskBoard.Lane) -> Unit,
    onLongPress: (TodoItem) -> Unit,
    modifier: Modifier = Modifier,
    onAdd: ((TaskBoard.Lane) -> Unit)? = null,
    laneAction: (TaskBoard.Lane) -> (@Composable RowScope.() -> Unit)? = { null },
    trailing: (@Composable () -> Unit)? = null,
    row: @Composable (item: TodoItem, depth: Int, lane: TaskBoard.Lane) -> Unit,
) {
    val drag = remember { BoardDragState() }
    val haptic = LocalHapticFeedback.current
    val density = LocalDensity.current
    val current by rememberUpdatedState(lanes)
    val drop by rememberUpdatedState(onDrop)
    val longPress by rememberUpdatedState(onLongPress)
    val rowsNow by rememberUpdatedState(rowsOf)
    val rowState = rememberLazyListState()
    val edge = with(density) { 40.dp.toPx() }
    val count = lanes.size + if (trailing != null) 1 else 0

    fun laneOf(id: String) = current.firstOrNull { l -> l.rows.any { it.id == id } }
        ?: current.firstOrNull { l -> rowsNow(l).any { it.first.id == id } }

    fun retarget() {
        val from = drag.from ?: return
        val id = drag.id ?: return
        val p = drag.toRoot(drag.pointer)
        val key = drag.lanes.entries.firstOrNull { (_, r) -> p.x >= r.left && p.x <= r.right }?.key
        val lane = current.firstOrNull { it.key == key }
        if (lane == null || !TaskBoard.canDrop(from, lane)) { drag.target = null; return }
        val ids = lane.rows.map { it.id }.filter { it != id }
        val mids = ids.mapNotNull { r -> drag.rows[r]?.let { r to it.center.y } }.toMap()
        drag.target = lane.key to TaskBoard.dropIndex(ids, mids, p.y)
    }

    fun end(commit: Boolean) {
        val id = drag.id
        val from = drag.from
        val t = drag.target
        drag.id = null; drag.from = null; drag.target = null
        if (!commit || id == null || from == null || t == null) return
        val to = current.firstOrNull { it.key == t.first } ?: return
        TaskBoard.drop(id, from, to, t.second)?.let { drop(it, to) }
    }

    LaunchedEffect(drag.id) {
        if (drag.id == null) return@LaunchedEffect
        while (drag.id != null) {
            withFrameNanos { }
            val w = drag.board?.size?.width ?: break
            val x = drag.pointer.x
            if (x > w - edge) rowState.scrollBy(12f) else if (x < edge) rowState.scrollBy(-12f)
            drag.target?.first?.let { key ->
                val r = drag.lanes[key]
                val ls = drag.laneLists[key]
                val y = drag.toRoot(drag.pointer).y
                if (r != null && ls != null) { if (y > r.bottom - edge) ls.scrollBy(10f) else if (y < r.top + edge * 2) ls.scrollBy(-10f) }
            }
            retarget()
        }
    }

    BoxWithConstraints(
        modifier.fillMaxSize()
            .onGloballyPositioned { drag.board = it }
            .pointerInput(dragEnabled) {
                if (!dragEnabled) return@pointerInput
                awaitEachGesture {
                    val down = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                    val rootDown = drag.toRoot(down.position)
                    val hit = drag.rows.entries.firstOrNull { it.value.contains(rootDown) } ?: return@awaitEachGesture
                    val slop = viewConfiguration.touchSlop
                    if (withTimeoutOrNull(viewConfiguration.longPressTimeoutMillis) { endsBeforeHold(down, slop) } != null) return@awaitEachGesture
                    val lane = laneOf(hit.key) ?: return@awaitEachGesture
                    val item = rowsNow(lane).firstOrNull { it.first.id == hit.key }?.first ?: return@awaitEachGesture
                    haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                    var dragging = false
                    var finished = false
                    while (true) {
                        val ev = awaitPointerEvent(PointerEventPass.Initial)
                        val c = ev.changes.firstOrNull { it.id == down.id } ?: break
                        c.consume()
                        if (!c.pressed) {
                            finished = true
                            if (dragging) end(true) else longPress(item)
                            break
                        }
                        if (!dragging && (c.position - down.position).getDistance() > slop && TaskBoard.canDrag(lane)) {
                            dragging = true
                            drag.from = lane
                            drag.title = item.title.ifBlank { "(untitled)" }
                            drag.width = hit.value.width.roundToInt()
                            drag.grab = rootDown - hit.value.topLeft
                            drag.id = item.id
                        }
                        if (dragging) { drag.pointer = c.position; retarget() }
                    }
                    if (!finished && dragging) end(false)
                }
            },
    ) {
        val narrow = maxWidth < 600.dp
        val laneW = if (!narrow) 300.dp else maxWidth * 0.86f
        Column(Modifier.fillMaxSize()) {
            if (narrow && count > 1) {
                val at = rowState.firstVisibleItemIndex
                Row(Modifier.fillMaxWidth().padding(top = Space.sm), horizontalArrangement = Arrangement.Center) {
                    (0 until count).forEach { i ->
                        Box(Modifier.padding(horizontal = Space.xxs).size(6.dp).clip(CircleShape)
                            .background(if (i == at) MaterialTheme.colorScheme.accent else MaterialTheme.colorScheme.border))
                    }
                }
            }
            LazyRow(
                Modifier.weight(1f).fillMaxWidth(),
                state = rowState,
                flingBehavior = if (narrow) rememberSnapFlingBehavior(rowState) else androidx.compose.foundation.gestures.ScrollableDefaults.flingBehavior(),
                contentPadding = PaddingValues(horizontal = Space.md),
                horizontalArrangement = Arrangement.spacedBy(Space.md),
            ) {
                itemsIndexed(lanes, key = { _, l -> "lane:" + l.kind + ":" + l.key }) { _, lane ->
                    BoardLane(lane, laneW, drag, rowsOf(lane), onAdd, laneAction(lane), row)
                }
                if (trailing != null) item("trailing") {
                    Box(Modifier.width(laneW).padding(top = Space.lg)) { trailing() }
                }
            }
        }
        if (drag.id != null) {
            val w = with(density) { drag.width.toDp() }
            OutisCard(
                Modifier.offset { IntOffset((drag.pointer.x - drag.grab.x).roundToInt(), (drag.pointer.y - drag.grab.y).roundToInt()) }
                    .width(w).alpha(0.92f),
                contentPadding = PaddingValues(Space.md),
            ) {
                Text(drag.title, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable
private fun BoardLane(
    lane: TaskBoard.Lane,
    width: androidx.compose.ui.unit.Dp,
    drag: BoardDragState,
    rows: List<Pair<TodoItem, Int>>,
    onAdd: ((TaskBoard.Lane) -> Unit)?,
    action: (@Composable RowScope.() -> Unit)?,
    row: @Composable (TodoItem, Int, TaskBoard.Lane) -> Unit,
) {
    val listState = rememberLazyListState()
    DisposableEffect(lane.key) {
        drag.laneLists[lane.key] = listState
        onDispose { drag.laneLists.remove(lane.key); drag.lanes.remove(lane.key) }
    }
    val foldable = lane.kind == TaskBoard.DONE_LANE
    var open by remember(lane.key) { mutableStateOf(false) }
    val targeted = drag.target?.first == lane.key
    val marker = drag.target?.takeIf { targeted && !foldable }?.second
    val order = lane.rows.map { it.id }.filter { it != drag.id }
    val beforeId = marker?.let { order.getOrNull(it) }
    val afterId = if (marker != null && beforeId == null) order.lastOrNull() else null
    val accent = MaterialTheme.colorScheme.accent
    Column(
        Modifier.width(width).fillMaxHeight()
            .onGloballyPositioned { drag.lanes[lane.key] = it.boundsInRoot() }
            .clip(MaterialTheme.shapes.medium)
            .background(if (targeted) MaterialTheme.colorScheme.accentTint else androidx.compose.ui.graphics.Color.Transparent)
            .semantics { contentDescription = "Lane ${lane.name}" },
    ) {
        LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = PaddingValues(bottom = Space.xl)) {
            item("h") {
                if (foldable) CollapsibleSectionHeader(lane.name, expanded = open, onToggle = { open = !open }, count = lane.rows.size, gutter = Space.xs)
                else SectionHeader(lane.name, count = lane.rows.size, gutter = Space.xs, action = action)
            }
            if (foldable && !open) return@LazyColumn
            if (rows.isEmpty()) item("e") {
                OutisCard(Modifier.padding(horizontal = Space.xs), contentPadding = PaddingValues(Space.md)) {
                    Text(if (marker != null || (targeted && foldable)) "Drop here" else if (foldable) "Nothing completed lately." else "No tasks here.", style = MaterialTheme.typography.bodySmall,
                        color = if (marker != null) accent else MaterialTheme.colorScheme.muted)
                }
            }
            cardItems(rows, key = { "r:" + it.first.id }, gutter = Space.xs) { (item, depth) ->
                DisposableEffect(item.id) { onDispose { drag.rows.remove(item.id) } }
                val line = when (item.id) { beforeId -> 1; afterId -> 2; else -> 0 }
                Box(
                    Modifier.fillMaxWidth()
                        .onGloballyPositioned { drag.rows[item.id] = it.boundsInRoot() }
                        .alpha(if (item.id == drag.id) 0.35f else 1f)
                        .drawWithContent {
                            drawContent()
                            if (line != 0) {
                                val y = if (line == 1) 0f else size.height
                                drawLine(accent, Offset(0f, y), Offset(size.width, y), strokeWidth = 2.dp.toPx())
                            }
                        },
                ) { row(item, depth, lane) }
            }
            if (lane.addable && onAdd != null) item("add") {
                LinkButton("Add task", onClick = { onAdd(lane) }, modifier = Modifier.padding(top = Space.sm, start = Space.xs))
            }
        }
    }
}

/** The board's "Group by" chooser (board.js GROUPS; Section only on one list). */
@Composable
internal fun BoardGroupSheet(vm: TasksViewModel, onDismiss: () -> Unit) {
    val isList = vm.sel is TaskSel.ListSel
    val choices = TaskBoard.GROUPS.filter { it.first != TaskBoard.SECTION || isList }
    OutisSheet(onDismiss = onDismiss, title = "Group the board by", icon = TasksIcons.Board) {
        OutisCard(Modifier.padding(horizontal = Space.gutter), contentPadding = PaddingValues(0.dp)) {
            choices.forEachIndexed { i, (k, l) ->
                RadioRow(l, vm.boardMode == k, onClick = { vm.setBoardGroup(k); onDismiss() },
                    subtitle = when (k) {
                        TaskBoard.STATUS -> "To do, Won't do and the latest done"
                        TaskBoard.SOURCE -> "Where each task comes from (no drops between lanes)"
                        TaskBoard.MATRIX -> "Urgent (due by tomorrow) against important (high or medium priority)"
                        else -> null
                    },
                    divider = i < choices.size - 1)
            }
        }
        Text(BOARD_HINT, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.md))
    }
}

internal const val BOARD_HINT = "Long-press a task and move it to another lane to set that field, or up and down to change the order. " +
    "Long-press and let go for the task's actions."
