package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.zIndex
import dev.outis.app.core.platform.OutisFileProvider
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.accentFill
import dev.outis.app.core.ui.accentTint
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.Toolbar
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.readableOn
import kotlinx.coroutines.launch
import java.io.File
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime
import java.time.YearMonth
import java.time.format.TextStyle
import java.time.temporal.ChronoUnit
import java.time.temporal.IsoFields
import kotlin.math.abs
import kotlin.math.roundToInt

private val GUTTER = 44.dp

/**
 * The Calendar (a view of dated tasks plus read-only subscribed calendars), TickTick-like on phones: a month
 * grid with dots and the selected day's agenda below (swipe the agenda for the next / previous day; swipe
 * the grid for the month), a week strip over the Day timeline, the Week timeline (drag to move, drag the
 * edges to resize), the Agenda list, and Year on tablets.
 */
@Composable
fun CalendarScreen(cal: CalendarViewModel, vm: TasksViewModel, widthDp: Int, onCreate: (QuickAddPrefill) -> Unit) {
    LaunchedEffect(Unit) { cal.start() }
    val bus = CalendarBus.version.value
    LaunchedEffect(bus) { if (bus > 0) cal.load() }
    var showUnscheduled by remember { mutableStateOf(false) }
    var showFilters by remember { mutableStateOf(false) }
    var showSettings by remember { mutableStateOf(false) }
    var searching by remember { mutableStateOf(false) }
    var eventSheet by remember { mutableStateOf<CalEvent?>(null) }
    LaunchedEffect(cal.focusEvent) {
        cal.focusEvent?.let { eventSheet = it; cal.consumeFocus() }
    }
    var itemSheet by remember { mutableStateOf<TodoItem?>(null) }
    val drop = remember { DropState() }
    var rootCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val wide = widthDp >= 600

    fun endDrop() {
        val c = drop.carry ?: return
        val target = drop.resolve(drop.pos)
        drop.carry = null
        if (target == null) return
        if (target.unschedule) { if (c is Carry.Event) cal.clearDate(c.ev); return }
        when (c) {
            is Carry.Item -> cal.scheduleUnscheduled(c.item, target.day, target.minutes)
            is Carry.Event -> cal.move(c.ev, target.day, target.minutes)
        }
    }
    val dnd = DragHooks(
        start = { c, p -> drop.carry = c; drop.pos = p },
        move = { d -> drop.pos += d },
        end = { endDrop() },
        cancel = { drop.carry = null },
    )

    Box(Modifier.fillMaxSize().onGloballyPositioned { rootCoords = it }) {
        Column(Modifier.fillMaxSize()) {
            CalendarToolbar(cal, widthDp)
            val hidden = cal.hiddenCals.size + cal.hiddenLists.size
            PillRow {
                Pill("Go to today", icon = TasksIcons.Sun, onClick = { cal.today() }, variant = PillVariant.Toggle, selected = false)
                Pill("Unscheduled", icon = TasksIcons.Inbox, selected = showUnscheduled, variant = PillVariant.Toggle, onClick = {
                    showUnscheduled = !showUnscheduled
                    if (showUnscheduled) cal.loadUnscheduled()
                })
                Pill("Filters", icon = TasksIcons.ListIcon, selected = hidden > 0, count = hidden.takeIf { it > 0 }, variant = PillVariant.Toggle, onClick = { showFilters = true })
                Pill("Search", icon = TasksIcons.Search, variant = PillVariant.Toggle, selected = searching, onClick = {
                    searching = !searching
                    if (!searching) cal.query = ""
                })
                Pill("Calendars", icon = TasksIcons.Calendar, variant = PillVariant.Toggle, selected = false, onClick = { showSettings = true })
            }
            if (searching) {
                dev.outis.app.core.ui.components.SearchField(cal.query, { cal.query = it }, placeholder = "Search tasks and events...",
                    modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs))
            }
            OutisDivider()
            cal.error?.let { ErrorState(it, onRetry = { cal.load() }) }
            cal.subscribedError?.let { Banner(it, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), tone = BannerTone.Warn, actionLabel = "Retry", onAction = { cal.load() }) }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                val openEvent: (CalEvent) -> Unit = { eventSheet = it }
                if (searching && cal.query.isNotBlank()) SearchResults(cal, openEvent) else when (cal.view) {
                    CalView.AGENDA -> AgendaView(cal, openEvent, onNew = { onCreate(QuickAddPrefill()) })
                    CalView.DAY -> Column(Modifier.fillMaxSize()) {
                        WeekStrip(cal)
                        Box(Modifier.weight(1f)) { TimeGrid(cal, listOf(cal.anchor), drop, dnd, openEvent, onCreate) }
                    }
                    CalView.WEEK -> TimeGrid(cal, CalendarLayout.weekDays(cal.anchor, cal.firstDay), drop, dnd, openEvent, onCreate)
                    CalView.MONTH -> if (wide) MonthView(cal, drop, dnd, openEvent, onCreate) else MonthDots(cal, drop, openEvent, onCreate)
                    CalView.YEAR -> YearView(cal)
                }
                if (cal.loading && cal.events.isEmpty() && cal.error == null) LoadingState(label = "Loading calendar")
            }
            if (showUnscheduled) UnscheduledPanel(cal, vm, drop, dnd, onClose = { showUnscheduled = false }, onPick = { itemSheet = it })
        }
        val c = drop.carry
        val rc = rootCoords
        if (c != null && rc != null && rc.isAttached) {
            val local = rc.windowToLocal(drop.pos)
            val hover = drop.hover
            Box(
                Modifier.offset { IntOffset(local.x.roundToInt() - 40, local.y.roundToInt() - 60) }.zIndex(10f)
                    .clip(OutisShapes.control).background(MaterialTheme.colorScheme.accentFill)
                    .border(Borders.width, MaterialTheme.colorScheme.accent, OutisShapes.control)
                    .padding(horizontal = Space.md, vertical = Space.xs + Space.xxs),
            ) {
                Column {
                    Text(when (c) { is Carry.Item -> c.item.title; is Carry.Event -> c.ev.title }, maxLines = 1, style = MaterialTheme.typography.labelLarge)
                    Text(hover?.let { h -> if (h.unschedule) "Clear the date" else TasksFormat.dayLabel(h.day, LocalDate.now()) + (h.minutes?.let { m -> " " + minLabel(m) } ?: "") } ?: "Drop on a day or time",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                }
            }
        }
    }

    eventSheet?.let { ev -> EventSheet(cal, vm, ev, onDismiss = { eventSheet = null }) }
    itemSheet?.let { item -> UnscheduledSheet(cal, vm, item, onDismiss = { itemSheet = null }) }
    if (showFilters) FilterSheet(cal, vm, onDismiss = { showFilters = false })
    if (showSettings) CalendarSettingsSheet(cal, onDismiss = { showSettings = false })
}

@Composable
private fun CalendarToolbar(cal: CalendarViewModel, widthDp: Int) {
    var menu by remember { mutableStateOf(false) }
    Toolbar(divider = false) {
        OutisIconButton(TasksIcons.ChevronLeft, "Previous", onClick = { cal.step(false) }, size = 40.dp)
        Column(Modifier.weight(1f)) {
            Text(rangeTitle(cal), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(clockLabel(rememberNow()), style = OutisText.meta, color = MaterialTheme.colorScheme.muted, maxLines = 1,
                modifier = Modifier.semantics { contentDescription = "Time now" })
        }
        OutisIconButton(OutisIcons.ChevronRight, "Next", onClick = { cal.step(true) }, size = 40.dp)
        val timeline = cal.view == CalView.WEEK || cal.view == CalView.DAY
        if (timeline && widthDp >= 600) {
            OutisIconButton(TasksIcons.ZoomOut, "Zoom out", onClick = { cal.zoomBy(-TasksFormat.HOUR_STEP) }, size = 40.dp, enabled = cal.hourDp > TasksFormat.HOUR_MIN)
            OutisIconButton(TasksIcons.ZoomIn, "Zoom in", onClick = { cal.zoomBy(TasksFormat.HOUR_STEP) }, size = 40.dp, enabled = cal.hourDp < TasksFormat.HOUR_MAX)
        }
        OutisIconButton(TasksIcons.Sync, "Refresh calendar", onClick = { cal.refresh() }, size = 40.dp, enabled = !cal.loading)
        Box {
            GhostButton(cal.view.label, onClick = { menu = true }, small = true)
            DropdownMenu(menu, onDismissRequest = { menu = false }) {
                CalendarLayout.viewsFor(widthDp).forEach { v ->
                    DropdownMenuItem(text = { Text(v.label) }, onClick = { menu = false; cal.chooseView(v) },
                        trailingIcon = { if (v == cal.view) Icon(OutisIcons.Check, "Selected", tint = MaterialTheme.colorScheme.accent) })
                }
                if (timeline) {
                    DropdownMenuItem(text = { Text("Zoom in") }, enabled = cal.hourDp < TasksFormat.HOUR_MAX, onClick = { cal.zoomBy(TasksFormat.HOUR_STEP) },
                        leadingIcon = { Icon(TasksIcons.ZoomIn, null) })
                    DropdownMenuItem(text = { Text("Zoom out") }, enabled = cal.hourDp > TasksFormat.HOUR_MIN, onClick = { cal.zoomBy(-TasksFormat.HOUR_STEP) },
                        leadingIcon = { Icon(TasksIcons.ZoomOut, null) })
                    DropdownMenuItem(text = { Text("Reset zoom") }, enabled = cal.hourDp != TasksFormat.HOUR_DEFAULT, onClick = { menu = false; cal.zoomReset() })
                }
            }
        }
    }
}

private fun rangeTitle(cal: CalendarViewModel): String {
    val a = cal.anchor
    return when (cal.view) {
        CalView.DAY -> DateText.weekdayShort(a) + ", " + DateText.date(a)
        CalView.WEEK -> {
            val d = CalendarLayout.weekDays(a, cal.firstDay)
            "W${d.first().plusDays(3).get(IsoFields.WEEK_OF_WEEK_BASED_YEAR)} · " +
                DateText.monthDay(d.first()) + " - " + DateText.monthDay(d.last())
        }
        CalView.MONTH -> DateText.pattern("MMMM yyyy").format(a)
        CalView.YEAR -> a.year.toString()
        CalView.AGENDA -> DateText.monthDay(a) + " - " + DateText.monthDay(a.plusDays(CalendarLayout.AGENDA_DAYS - 1L))
    }
}

/** The colour of an entry: its list / calendar colour, else the theme's. */
@Composable
private fun eventColor(ev: CalEvent): Color = hexColor(ev.color) ?: if (ev.readOnly) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.primary

private fun timeRange(ev: CalEvent): String = when {
    ev.allDay -> "All day"
    ev.isPoint -> DateText.time(ev.start)
    else -> "${DateText.time(ev.start)}-${DateText.time(ev.end)}"
}

/** Horizontal swipe: [onSwipe] with true for a swipe to the left (next). */
private fun Modifier.swipeStep(key: Any, onSwipe: (Boolean) -> Unit): Modifier = pointerInput(key) {
    var total = 0f
    detectHorizontalDragGestures(
        onDragStart = { total = 0f },
        onHorizontalDrag = { _, d -> total += d },
        onDragEnd = { if (abs(total) > 80.dp.toPx()) onSwipe(total < 0) },
    )
}

// ── Month (phone): the grid with dots, the day below ────────────

@Composable
private fun MonthDots(cal: CalendarViewModel, drop: DropState, onOpen: (CalEvent) -> Unit, onCreate: (QuickAddPrefill) -> Unit) {
    val month = YearMonth.from(cal.anchor)
    val rows = CalendarLayout.monthGrid(month, cal.firstDay)
    val today = LocalDate.now()
    val events = cal.visibleEvents
    val byDay = remember(events, rows) { CalendarLayout.byDay(events, rows.flatten()) }
    var gridCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val rowsNow by rememberUpdatedState(rows)
    DisposableEffect(Unit) {
        drop.resolvers["month"] = { p ->
            val gc = gridCoords
            if (gc == null || !gc.isAttached || !gc.boundsInWindow().contains(p)) null else {
                val l = gc.windowToLocal(p)
                val r = (l.y / (gc.size.height.toFloat() / rowsNow.size)).toInt()
                val c = (l.x / (gc.size.width / 7f)).toInt()
                rowsNow.getOrNull(r)?.getOrNull(c)?.let { DropTarget(it, null) }
            }
        }
        onDispose { drop.resolvers.remove("month") }
    }
    val hover = drop.hover
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxWidth().swipeStep(month) { cal.step(it) }) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.sm)) {
                rows.first().forEach { d ->
                    Text(DateText.weekdayShort(d).take(2), Modifier.weight(1f).padding(vertical = Space.xs),
                        style = MaterialTheme.typography.labelSmall, color = c.muted, textAlign = TextAlign.Center)
                }
            }
            Column(Modifier.fillMaxWidth().padding(horizontal = Space.sm).onGloballyPositioned { gridCoords = it }) {
                rows.forEach { week ->
                    Row(Modifier.fillMaxWidth()) {
                        week.forEach { d ->
                            val inMonth = d.month == month.month
                            val sel = d == cal.selectedDay
                            val dots = byDay[d].orEmpty().take(3)
                            Column(
                                Modifier.weight(1f).height(44.dp).clip(OutisShapes.control)
                                    .background(if (hover?.day == d) c.accentTint else Color.Transparent)
                                    .clickable(onClickLabel = "Select ${d}") { cal.selectDay(d) }
                                    .semantics { selected = sel },
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.Center,
                            ) {
                                Box(
                                    Modifier.size(28.dp).clip(CircleShape)
                                        .background(when { sel -> c.accentFill; else -> Color.Transparent })
                                        .then(if (d == today && !sel) Modifier.border(Borders.width, c.accent, CircleShape) else Modifier),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    Text(
                                        d.dayOfMonth.toString(), style = MaterialTheme.typography.bodySmall,
                                        fontWeight = if (d == today || sel) FontWeight.SemiBold else null,
                                        color = when { d == today -> c.accent; inMonth -> c.onSurface; else -> c.muted.copy(alpha = 0.6f) },
                                    )
                                }
                                Row(Modifier.height(6.dp), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalAlignment = Alignment.CenterVertically) {
                                    dots.forEach { ev -> Box(Modifier.size(4.dp).background(eventColor(ev), CircleShape)) }
                                }
                            }
                        }
                    }
                }
            }
        }
        OutisDivider(Modifier.padding(top = Space.xs))
        DayAgenda(cal, cal.selectedDay, onOpen, onCreate, Modifier.weight(1f))
    }
}

/** The selected day's entries as a card (swipe for the next / previous day). */
@Composable
private fun DayAgenda(cal: CalendarViewModel, day: LocalDate, onOpen: (CalEvent) -> Unit, onCreate: (QuickAddPrefill) -> Unit, modifier: Modifier = Modifier) {
    val today = LocalDate.now()
    val evs = cal.visibleEvents.filter { it.covers(day) }.sortedWith(compareBy<CalEvent>({ !it.allDay }, { it.start }, { it.title }))
    LazyColumn(modifier.fillMaxSize().swipeStep(day) { cal.stepDay(it) }, contentPadding = PaddingValues(bottom = Space.xl)) {
        item("h") { SectionHeader(TasksFormat.dayHeading(day, today), count = evs.size.takeIf { it > 0 }) }
        if (evs.isEmpty()) item("e") {
            EmptyState("Nothing on this day.", actionLabel = "New task", onAction = { onCreate(QuickAddPrefill(date = day)) })
        }
        cardItems(evs, key = { "d:" + it.uid }) { ev -> AgendaRow(cal, ev, day, onOpen) }
    }
}

// ── week strip (over the Day timeline) ──────────────────────────

@Composable
private fun WeekStrip(cal: CalendarViewModel) {
    val days = CalendarLayout.weekDays(cal.anchor, cal.firstDay)
    val today = LocalDate.now()
    val c = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.sm, vertical = Space.xs).swipeStep(days.first()) { fwd ->
        cal.selectDay(cal.anchor.plusWeeks(if (fwd) 1 else -1))
    }) {
        days.forEach { d ->
            val sel = d == cal.anchor
            val has = cal.visibleEvents.any { it.covers(d) }
            Column(
                Modifier.weight(1f).clip(OutisShapes.control).background(if (sel) c.accentFill else Color.Transparent)
                    .clickable { cal.selectDay(d) }.padding(vertical = Space.xs).semantics { selected = sel },
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(DateText.weekdayShort(d).take(2), style = MaterialTheme.typography.labelSmall, color = c.muted)
                Text(d.dayOfMonth.toString(), style = MaterialTheme.typography.bodyMedium,
                    color = if (d == today) c.accent else c.onSurface, fontWeight = if (sel || d == today) FontWeight.SemiBold else null)
                Box(Modifier.size(4.dp).background(if (has) c.muted else Color.Transparent, CircleShape))
            }
        }
    }
    OutisDivider()
}

// ── Agenda ──────────────────────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AgendaView(cal: CalendarViewModel, onOpen: (CalEvent) -> Unit, onNew: () -> Unit) {
    val (from, to) = cal.range
    val days = CalendarLayout.agenda(cal.visibleEvents, from, to)
    val today = LocalDate.now()
    PullToRefreshBox(isRefreshing = cal.loading && cal.events.isNotEmpty(), onRefresh = { cal.load() }, modifier = Modifier.fillMaxSize()) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            if (days.isEmpty() && !cal.loading) item { EmptyState("Nothing coming up", icon = TasksIcons.Calendar, actionLabel = "New task", onAction = onNew) }
            days.forEach { (day, evs) ->
                item(key = "d:$day") { SectionHeader(TasksFormat.dayHeading(day, today), count = evs.size) }
                cardItems(evs, key = { "e:$day:" + it.uid }) { ev -> AgendaRow(cal, ev, day, onOpen) }
            }
        }
    }
}

/** One entry: the time column, its colour bar, title and meta; tasks get the round checkbox (complete in place). */
@Composable
private fun AgendaRow(cal: CalendarViewModel, ev: CalEvent, day: LocalDate, onOpen: (CalEvent) -> Unit) {
    val color = eventColor(ev)
    val c = MaterialTheme.colorScheme
    ListRow(
        title = ev.title.ifBlank { "(untitled)" },
        subtitle = listOfNotNull(ev.raw.list ?: ev.calendar?.takeIf { it.isNotBlank() },
            ev.raw.location?.takeIf { it.isNotBlank() }).joinToString(" · ").ifEmpty { null },
        onClick = { onOpen(ev) },
        leading = {
            if (ev.isTodo && !ev.done) {
                PriorityCheckBox(false, ev.priority, ev.title) { cal.complete(ev) }
            } else {
                Box(Modifier.size(Dimens.controlSmall), contentAlignment = Alignment.Center) {
                    Box(Modifier.width(4.dp).height(24.dp).background(color, RoundedCornerShape(2.dp)))
                }
            }
        },
        meta = when {
            ev.allDay -> "All day"
            ev.start.toLocalDate() != day -> "..."
            ev.isPoint -> DateText.time(ev.start)
            else -> timeRange(ev)
        },
        trailing = if (ev.repeating || ev.readOnly) ({
            if (ev.repeating) Icon(TasksIcons.Repeat, "Repeats", Modifier.size(12.dp), tint = c.muted)
            if (ev.readOnly) Icon(TasksIcons.Lock, "Read-only", Modifier.size(12.dp), tint = c.muted)
        }) else null,
    )
}

/** Where a drop lands: a day (all-day) or a day + minutes (a time slot). */
data class DropTarget(val day: LocalDate, val minutes: Int?, val unschedule: Boolean = false)

/** What is being carried across views: an Unscheduled task or a calendar entry (month / all-day band). */
sealed interface Carry {
    data class Item(val item: TodoItem) : Carry
    data class Event(val ev: CalEvent) : Carry
}

/** Long-press drag across composables: the carried thing, the finger (window coordinates), and the views' drop maps. */
class DropState {
    var carry by mutableStateOf<Carry?>(null)
    var pos by mutableStateOf(Offset.Zero)
    val resolvers = mutableStateMapOf<String, (Offset) -> DropTarget?>()
    val hover: DropTarget? get() = if (carry == null) null else resolve(pos)
    fun resolve(p: Offset): DropTarget? = resolvers.values.firstNotNullOfOrNull { it(p) }
}

/** Callbacks of a carry gesture, positions in window coordinates. */
class DragHooks(val start: (Carry, Offset) -> Unit, val move: (Offset) -> Unit, val end: () -> Unit, val cancel: () -> Unit)

private fun minLabel(m: Int): String = "%02d:%02d".format(m / 60 % 24, m % 60)

/** Long-press then drag carries [carry]; the drop goes to whatever view is under the finger. */
private fun Modifier.carryable(key: Any, carry: () -> Carry?, hooks: DragHooks, coords: () -> LayoutCoordinates?): Modifier = pointerInput(key) {
    detectDragGesturesAfterLongPress(
        onDragStart = { off ->
            val c = carry() ?: return@detectDragGesturesAfterLongPress
            val lc = coords() ?: return@detectDragGesturesAfterLongPress
            hooks.start(c, lc.localToWindow(off))
        },
        onDrag = { ch, amount -> ch.consume(); hooks.move(amount) },
        onDragEnd = { hooks.end() },
        onDragCancel = { hooks.cancel() },
    )
}

// ── Day / Week time grid ────────────────────────────────────────

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TimeGrid(
    cal: CalendarViewModel,
    days: List<LocalDate>,
    drop: DropState,
    dnd: DragHooks,
    onOpen: (CalEvent) -> Unit,
    onCreate: (QuickAddPrefill) -> Unit,
) {
    val density = LocalDensity.current
    val HOUR_HEIGHT = cal.hourDp.dp
    val hourPx = with(density) { HOUR_HEIGHT.toPx() }
    val gutterPx = with(density) { GUTTER.toPx() }
    val scroll = rememberScrollState()
    LaunchedEffect(Unit) { scroll.scrollTo((hourPx * 7.5f).roundToInt()) }
    val today = LocalDate.now()
    var contentCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    var viewportCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    var bandCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val daysNow by rememberUpdatedState(days)

    DisposableEffect(Unit) {
        drop.resolvers["grid"] = { p ->
            val vp = viewportCoords; val cc = contentCoords
            if (vp == null || cc == null || !vp.isAttached || !cc.isAttached || !vp.boundsInWindow().contains(p)) null else {
                val l = cc.windowToLocal(p)
                val dayW = (cc.size.width - gutterPx) / daysNow.size
                val i = ((l.x - gutterPx) / dayW).toInt()
                if (i !in daysNow.indices) null else DropTarget(daysNow[i], CalendarLayout.snap(CalendarLayout.pxToMinutes(l.y, hourPx), lengthMinutes = 60))
            }
        }
        drop.resolvers["band"] = { p ->
            val bc = bandCoords
            if (bc == null || !bc.isAttached || !bc.boundsInWindow().contains(p)) null else {
                val l = bc.windowToLocal(p)
                val dayW = (bc.size.width - gutterPx) / daysNow.size
                val i = ((l.x - gutterPx) / dayW).toInt()
                if (i !in daysNow.indices) null else DropTarget(daysNow[i], null)
            }
        }
        onDispose { drop.resolvers.remove("grid"); drop.resolvers.remove("band") }
    }

    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth()) {
            Spacer(Modifier.width(GUTTER))
            days.forEach { d ->
                Column(Modifier.weight(1f).clickable { cal.goTo(d, CalView.DAY) }.padding(vertical = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(DateText.weekdayShort(d), style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(d.dayOfMonth.toString(), style = MaterialTheme.typography.titleSmall,
                        fontWeight = if (d == today) FontWeight.Bold else null,
                        color = if (d == today) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface)
                }
            }
        }
        val hoverBand = drop.hover?.takeIf { it.minutes == null }
        Row(Modifier.fillMaxWidth().heightIn(min = 28.dp).onGloballyPositioned { bandCoords = it }) {
            Text("all day", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.width(GUTTER).padding(top = 6.dp, start = 4.dp))
            days.forEach { d ->
                Column(
                    Modifier.weight(1f).padding(1.dp)
                        .background(if (hoverBand?.day == d) MaterialTheme.colorScheme.accentTint else Color.Transparent)
                        .pointerInput(d) { detectTapGestures { onCreate(QuickAddPrefill(date = d)) } },
                ) {
                    cal.visibleEvents.filter { it.allDay && it.covers(d) }.forEach { ev ->
                        var lc by remember { mutableStateOf<LayoutCoordinates?>(null) }
                        Text(
                            ev.title, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelSmall,
                            color = readableOn(eventColor(ev), MaterialTheme.colorScheme.onPrimary),
                            modifier = Modifier.fillMaxWidth().padding(vertical = 1.dp).background(eventColor(ev), RoundedCornerShape(4.dp))
                                .onGloballyPositioned { lc = it }
                                .then(if (ev.isTodo && !ev.readOnly) Modifier.carryable(ev.uid, { Carry.Event(ev) }, dnd) { lc } else Modifier)
                                .clickable { onOpen(ev) }.padding(horizontal = 4.dp, vertical = 2.dp),
                        )
                    }
                }
            }
        }
        OutisDivider()
        Box(Modifier.weight(1f).fillMaxWidth().onGloballyPositioned { viewportCoords = it }.pinchZoom { cal.zoomScale(it) }.verticalScroll(scroll)) {
            Row(Modifier.fillMaxWidth().height(HOUR_HEIGHT * 24).onGloballyPositioned { contentCoords = it }) {
                Column(Modifier.width(GUTTER)) {
                    (0 until 24).forEach { h ->
                        Box(Modifier.height(HOUR_HEIGHT).fillMaxWidth()) {
                            if (h > 0) Text("%02d".format(h), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.offset(y = (-7).dp).padding(start = 6.dp))
                        }
                    }
                }
                BoxWithConstraints(Modifier.weight(1f).fillMaxHeight()) {
                    val dayWpx = constraints.maxWidth.toFloat() / days.size
                    Row(Modifier.fillMaxSize()) {
                        days.forEachIndexed { idx, d ->
                            DayColumn(cal, d, idx, days, dayWpx, hourPx, drop, onOpen, onCreate, Modifier.weight(1f).fillMaxHeight())
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DayColumn(
    cal: CalendarViewModel,
    day: LocalDate,
    idx: Int,
    days: List<LocalDate>,
    dayWpx: Float,
    hourPx: Float,
    drop: DropState,
    onOpen: (CalEvent) -> Unit,
    onCreate: (QuickAddPrefill) -> Unit,
    modifier: Modifier,
) {
    val line = MaterialTheme.colorScheme.divider
    val density = LocalDensity.current
    val hover = drop.hover?.takeIf { it.day == day && it.minutes != null }
    BoxWithConstraints(
        modifier
            .border(0.5.dp, line.copy(alpha = 0.5f))
            .pointerInput(day) {
                detectTapGestures { off ->
                    val m = (CalendarLayout.pxToMinutes(off.y, hourPx) / 30f).toInt() * 30
                    onCreate(QuickAddPrefill(date = day, time = LocalTime.of(m / 60, m % 60), durationMinutes = 60))
                }
            },
    ) {
        val colW = constraints.maxWidth.toFloat()
        (1 until 24).forEach { h ->
            Box(Modifier.fillMaxWidth().height(0.5.dp).offset { IntOffset(0, (h * hourPx).roundToInt()) }.background(line.copy(alpha = 0.5f)))
        }
        if (day == LocalDate.now()) {
            val now = rememberNow()
            Box(Modifier.fillMaxWidth().height(2.dp).offset { IntOffset(0, ((now.hour * 60 + now.minute) / 60f * hourPx).roundToInt()) }
                .background(MaterialTheme.colorScheme.error))
        }
        hover?.let { h ->
            Box(Modifier.fillMaxWidth().height(cal.hourDp.dp).offset { IntOffset(0, CalendarLayout.minutesToPx(h.minutes!!, hourPx).roundToInt()) }
                .background(MaterialTheme.colorScheme.accentFill))
        }
        val placed = CalendarLayout.placeOverlaps(CalendarLayout.segmentsFor(cal.visibleEvents, day))
        placed.forEach { p ->
            EventBlock(cal, p, day, idx, days, colW, dayWpx, hourPx, density, onOpen)
        }
    }
}

/** A timed block: tap opens it; long-press drags it (15-minute steps, across days); top / bottom handles resize. */
@Composable
private fun EventBlock(
    cal: CalendarViewModel,
    p: PlacedSegment,
    day: LocalDate,
    idx: Int,
    days: List<LocalDate>,
    colW: Float,
    dayWpx: Float,
    hourPx: Float,
    density: androidx.compose.ui.unit.Density,
    onOpen: (CalEvent) -> Unit,
) {
    val ev = p.seg.event
    val editable = ev.isTodo && !ev.readOnly
    var dx by remember(ev.uid, day) { mutableFloatStateOf(0f) }
    var dy by remember(ev.uid, day) { mutableFloatStateOf(0f) }
    var dragging by remember(ev.uid, day) { mutableStateOf(false) }
    var topDy by remember(ev.uid, day) { mutableFloatStateOf(0f) }
    var bottomDy by remember(ev.uid, day) { mutableFloatStateOf(0f) }
    val w = colW / p.cols
    val x = w * p.col
    val y = CalendarLayout.minutesToPx(p.seg.startMin, hourPx) + topDy
    val h = (CalendarLayout.minutesToPx(p.seg.endMin - p.seg.startMin, hourPx) - topDy + bottomDy).coerceAtLeast(with(density) { 18.dp.toPx() })
    val color = eventColor(ev)
    val handlePx = with(density) { 10.dp.toPx() }
    Box(
        Modifier
            .offset { IntOffset((x + if (dragging) dx else 0f).roundToInt(), (y + if (dragging) dy else 0f).roundToInt()) }
            .size(with(density) { (w - 2).coerceAtLeast(4f).toDp() }, with(density) { h.toDp() })
            .zIndex(if (dragging) 5f else 1f)
            .graphicsLayer { alpha = if (dragging) 0.85f else 1f }
            .background(color.copy(alpha = if (ev.readOnly) 0.55f else 0.9f), RoundedCornerShape(4.dp))
            .clickable { onOpen(ev) }
            .then(
                if (editable) Modifier.pointerInput(ev.uid, day) {
                    detectDragGesturesAfterLongPress(
                        onDragStart = { dragging = true; dx = 0f; dy = 0f },
                        onDrag = { ch, a -> ch.consume(); dx += a.x; dy += a.y },
                        onDragEnd = {
                            dragging = false
                            val dayShift = (dx / dayWpx).roundToInt()
                            val target = days.getOrNull((idx + dayShift).coerceIn(0, days.size - 1)) ?: day
                            val baseMin = ev.start.hour * 60 + ev.start.minute
                            val delta = (CalendarLayout.pxToMinutes(dy, hourPx) / CalendarLayout.SNAP_MINUTES).roundToInt() * CalendarLayout.SNAP_MINUTES
                            val len = if (ev.isPoint) CalendarLayout.SNAP_MINUTES else ev.durationMinutes.toInt().coerceAtMost(CalendarLayout.DAY_MINUTES)
                            val newMin = CalendarLayout.snap((baseMin + delta).toFloat(), lengthMinutes = len)
                            val targetDay = target.plusDays(ChronoUnit.DAYS.between(day, ev.start.toLocalDate()))
                            dx = 0f; dy = 0f
                            cal.move(ev, targetDay, newMin)
                        },
                        onDragCancel = { dragging = false; dx = 0f; dy = 0f },
                    )
                } else Modifier,
            ),
    ) {
        Column(Modifier.padding(horizontal = 3.dp, vertical = 2.dp)) {
            val fg = readableOn(eventColor(ev), MaterialTheme.colorScheme.onPrimary)
            Text(ev.title, style = MaterialTheme.typography.labelSmall, color = fg, maxLines = 3, overflow = TextOverflow.Ellipsis)
            if (h > hourPx * 0.7f) Text(timeRange(ev), style = MaterialTheme.typography.labelSmall, color = fg.copy(alpha = 0.8f), maxLines = 1)
        }
        if (editable && !ev.repeating) {
            val segStartIsStart = ev.start.toLocalDate() == day
            val segEndIsEnd = ev.isPoint || ev.end.toLocalDate() == day || (ev.end.toLocalDate() == day.plusDays(1) && ev.end.toLocalTime() == LocalTime.MIDNIGHT)
            if (segStartIsStart && !ev.isPoint) {
                Box(Modifier.align(Alignment.TopCenter).fillMaxWidth().height(with(density) { handlePx.toDp() })
                    .pointerInput(ev.uid, "top") {
                        detectDragGestures(
                            onDrag = { ch, a -> ch.consume(); topDy += a.y },
                            onDragEnd = {
                                val m = CalendarLayout.snapEdge(p.seg.startMin + CalendarLayout.pxToMinutes(topDy, hourPx), p.seg.endMin, isEnd = false)
                                topDy = 0f
                                if (m != p.seg.startMin) cal.resize(ev, day, m, null)
                            },
                            onDragCancel = { topDy = 0f },
                        )
                    }) { Handle(Modifier.align(Alignment.TopCenter)) }
            }
            if (segEndIsEnd) {
                Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(with(density) { handlePx.toDp() })
                    .pointerInput(ev.uid, "bottom") {
                        detectDragGestures(
                            onDrag = { ch, a -> ch.consume(); bottomDy += a.y },
                            onDragEnd = {
                                val m = CalendarLayout.snapEdge(p.seg.endMin + CalendarLayout.pxToMinutes(bottomDy, hourPx), p.seg.startMin, isEnd = true)
                                bottomDy = 0f
                                if (m != p.seg.endMin || ev.isPoint) cal.resize(ev, day, null, m)
                            },
                            onDragCancel = { bottomDy = 0f },
                        )
                    }) { Handle(Modifier.align(Alignment.BottomCenter)) }
            }
        }
    }
}

@Composable
private fun Handle(modifier: Modifier) {
    Box(modifier.padding(vertical = 2.dp).width(18.dp).height(3.dp).background(MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.7f), RoundedCornerShape(2.dp)))
}

// ── Month ───────────────────────────────────────────────────────

@Composable
private fun MonthView(cal: CalendarViewModel, drop: DropState, dnd: DragHooks, onOpen: (CalEvent) -> Unit, onCreate: (QuickAddPrefill) -> Unit) {
    val month = YearMonth.from(cal.anchor)
    val rows = CalendarLayout.monthGrid(month, cal.firstDay)
    val today = LocalDate.now()
    val visible = cal.visibleEvents
    val byDay = remember(visible, rows) {
        CalendarLayout.byDay(visible, rows.flatten()).mapValues { (_, l) -> l.sortedWith(compareBy<CalEvent>({ !it.allDay }, { it.start })) }
    }
    var gridCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val rowsNow by rememberUpdatedState(rows)
    DisposableEffect(Unit) {
        drop.resolvers["month"] = { p ->
            val gc = gridCoords
            if (gc == null || !gc.isAttached || !gc.boundsInWindow().contains(p)) null else {
                val l = gc.windowToLocal(p)
                val r = (l.y / (gc.size.height.toFloat() / rowsNow.size)).toInt()
                val c = (l.x / (gc.size.width / 7f)).toInt()
                rowsNow.getOrNull(r)?.getOrNull(c)?.let { DropTarget(it, null) }
            }
        }
        onDispose { drop.resolvers.remove("month") }
    }
    val hover = drop.hover
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth()) {
            rows.first().forEach { d ->
                Text(DateText.weekdayShort(d), Modifier.weight(1f).padding(vertical = 4.dp),
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            }
        }
        Column(Modifier.weight(1f).fillMaxWidth().onGloballyPositioned { gridCoords = it }) {
            rows.forEach { week ->
                Row(Modifier.weight(1f).fillMaxWidth()) {
                    week.forEach { d ->
                        val inMonth = d.month == month.month
                        val evs = byDay[d].orEmpty()
                        Column(
                            Modifier.weight(1f).fillMaxHeight().border(0.5.dp, MaterialTheme.colorScheme.divider.copy(alpha = 0.5f))
                                .background(if (hover?.day == d) MaterialTheme.colorScheme.accentTint else Color.Transparent)
                                .pointerInput(d) { detectTapGestures { onCreate(QuickAddPrefill(date = d)) } }
                                .padding(2.dp),
                        ) {
                            Text(
                                d.dayOfMonth.toString(), style = MaterialTheme.typography.labelMedium,
                                fontWeight = if (d == today) FontWeight.Bold else null,
                                color = when { d == today -> MaterialTheme.colorScheme.primary; inMonth -> MaterialTheme.colorScheme.onSurface; else -> MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.6f) },
                                modifier = Modifier.clickable { cal.goTo(d, CalView.DAY) }.padding(horizontal = 4.dp, vertical = 2.dp),
                            )
                            evs.take(3).forEach { ev -> MonthChip(ev, dnd, onOpen) }
                            if (evs.size > 3) Text("+${evs.size - 3}", style = OutisText.badge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.clickable { cal.goTo(d, CalView.DAY) })
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MonthChip(ev: CalEvent, dnd: DragHooks, onOpen: (CalEvent) -> Unit) {
    var lc by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val color = eventColor(ev)
    val movable = ev.isTodo && !ev.readOnly
    Text(
        (if (!ev.allDay) DateText.time(ev.start) + " " else "") + ev.title,
        maxLines = 1, overflow = TextOverflow.Clip, style = MaterialTheme.typography.labelSmall,
        color = if (ev.allDay) readableOn(color, MaterialTheme.colorScheme.onPrimary) else MaterialTheme.colorScheme.onSurface,
        modifier = Modifier.fillMaxWidth().padding(vertical = 1.dp)
            .background(if (ev.allDay) color else color.copy(alpha = 0.2f), RoundedCornerShape(3.dp))
            .onGloballyPositioned { lc = it }
            .then(if (movable) Modifier.carryable(ev.uid, { Carry.Event(ev) }, dnd) { lc } else Modifier)
            .clickable { onOpen(ev) }.padding(horizontal = 2.dp),
    )
}

// ── Year (840dp and wider) ──────────────────────────────────────

@Composable
private fun YearView(cal: CalendarViewModel) {
    val year = cal.anchor.year
    val busy = remember(cal.visibleEvents) {
        val s = mutableSetOf<LocalDate>()
        cal.visibleEvents.forEach { ev ->
            var d = ev.firstDay
            var n = 0
            while (!d.isAfter(ev.lastDay) && n < 400) { s += d; d = d.plusDays(1); n++ }
        }
        s
    }
    val today = LocalDate.now()
    BoxWithConstraints(Modifier.fillMaxSize()) {
    val monthW = if (maxWidth < 480.dp) (maxWidth - Space.sm * 2 - Space.md) / 2 else 220.dp
    val cell = monthW / 7
    FlowRow(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        (1..12).forEach { m ->
            val ym = YearMonth.of(year, m)
            Column(Modifier.width(monthW)) {
                Text(DateText.MONTHS[ym.monthValue - 1], style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.clickable { cal.goTo(ym.atDay(1), CalView.MONTH) }.padding(4.dp))
                CalendarLayout.monthGrid(ym, cal.firstDay).forEach { week ->
                    Row {
                        week.forEach { d ->
                            val inMonth = d.month == ym.month
                            Box(Modifier.size(cell).clickable(enabled = inMonth) { cal.goTo(d, CalView.DAY) }, contentAlignment = Alignment.Center) {
                                if (inMonth) Text(
                                    d.dayOfMonth.toString(), style = MaterialTheme.typography.labelSmall,
                                    fontWeight = if (d in busy || d == today) FontWeight.Bold else null,
                                    color = when { d == today -> MaterialTheme.colorScheme.primary; d in busy -> MaterialTheme.colorScheme.onSurface; else -> MaterialTheme.colorScheme.onSurfaceVariant },
                                )
                            }
                        }
                    }
                }
            }
        }
    }
    }
}
// ── Unscheduled ─────────────────────────────────────────────────

@Composable
private fun UnscheduledPanel(cal: CalendarViewModel, vm: TasksViewModel, drop: DropState, dnd: DragHooks, onClose: () -> Unit, onPick: (TodoItem) -> Unit) {
    val st = cal.unscheduled
    val c = MaterialTheme.colorScheme
    var paneCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    DisposableEffect(Unit) {
        drop.resolvers["unsched"] = { p ->
            val pc = paneCoords
            if (pc != null && pc.isAttached && pc.boundsInWindow().contains(p)) DropTarget(LocalDate.MIN, null, unschedule = true) else null
        }
        onDispose { drop.resolvers.remove("unsched") }
    }
    val hoverHere = drop.hover?.unschedule == true && drop.carry is Carry.Event
    Column(Modifier.fillMaxWidth().fillMaxHeight(0.4f).background(if (hoverHere) c.accentTint else c.card).onGloballyPositioned { paneCoords = it }) {
        OutisDivider()
        Row(Modifier.fillMaxWidth().padding(start = Space.gutter, end = Space.xs, top = Space.xs), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Unscheduled" + (st.data?.size?.takeIf { it > 0 }?.let { " ($it)" } ?: ""), style = MaterialTheme.typography.titleSmall)
                Text("Long-press and drag onto a day or time, or tap to pick one. Drop a dated task here to clear its date.", style = MaterialTheme.typography.labelSmall, color = c.muted)
            }
            OutisIconButton(OutisIcons.Cross, "Close Unscheduled", onClick = onClose)
        }
        UnscheduledFilters(cal, vm)
        val data = st.data
        when {
            data == null && st.loading -> LoadingState()
            data == null && st.error != null -> ErrorState(st.error, onRetry = { cal.loadUnscheduled() })
            else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.md)) {
                if (st.error != null) item { ErrorState(st.error, onRetry = { cal.loadUnscheduled() }) }
                if (data.isNullOrEmpty()) item {
                    EmptyState(if (cal.unschedQ.isNotBlank() || cal.unschedList != null || cal.unschedTag != null) "Nothing matches." else "Every open task has a date.")
                }
                cardItems(data.orEmpty(), key = { it.id }) { item ->
                    var lc by remember { mutableStateOf<LayoutCoordinates?>(null) }
                    Box(Modifier.onGloballyPositioned { lc = it }.carryable(item.id, { Carry.Item(item) }, dnd) { lc }) {
                        ListRow(item.title, icon = TasksIcons.Drag, iconTint = c.muted, meta = item.list, onClick = { onPick(item) })
                    }
                }
            }
        }
    }
}

// ── the accessible path: day / time / length in a sheet ─────────

@Composable
private fun EventSheet(cal: CalendarViewModel, vm: TasksViewModel, ev: CalEvent, onDismiss: () -> Unit) {
    var day by remember { mutableStateOf(ev.firstDay) }
    var time by remember { mutableStateOf(if (ev.allDay) null else ev.start.toLocalTime()) }
    var length by remember { mutableStateOf(if (ev.allDay || ev.isPoint) 60 else ev.durationMinutes.toInt().coerceAtLeast(15)) }
    var whenSheet by remember { mutableStateOf(false) }
    var lastPick by remember { mutableStateOf(false) }
    val editable = ev.isTodo && !ev.readOnly && !ev.repeating
    val today = LocalDate.now()
    OutisSheet(
        onDismiss = onDismiss, title = ev.title.ifBlank { "(untitled)" }, icon = if (ev.readOnly) TasksIcons.Lock else TasksIcons.Calendar,
        subtitle = TasksFormat.dayHeading(ev.firstDay, today) + (if (ev.lastDay != ev.firstDay) " - " + TasksFormat.dayHeading(ev.lastDay, today) else "") + " · " + timeRange(ev),
    ) {
        CardGroup(null) {
            (ev.raw.list ?: ev.calendar)?.takeIf { it.isNotBlank() }?.let { ListRow(it, icon = TasksIcons.ListIcon, iconTint = eventColor(ev), divider = true) }
            if (ev.readOnly) {
                ListRow("Subscribed calendar (read-only)", icon = TasksIcons.Lock, iconTint = MaterialTheme.colorScheme.muted,
                    divider = !ev.raw.location.isNullOrBlank() || !ev.raw.description.isNullOrBlank())
                ev.raw.location?.takeIf { it.isNotBlank() }?.let { ListRow("Where", subtitle = it, icon = TasksIcons.Flag, divider = !ev.raw.description.isNullOrBlank()) }
                ev.raw.description?.takeIf { it.isNotBlank() }?.let { ListRow(it, subtitleLines = 12) }
            } else if (ev.repeating) {
                ListRow("Repeating task", subtitle = "Open it to change its schedule.", icon = TasksIcons.Repeat)
            } else if (editable) {
                ListRow("When", icon = TasksIcons.Clock, meta = TasksFormat.dayLabel(day, today) + (time?.let { " $it · " + TasksFormat.durationLabel(length) } ?: " · All day"),
                    chevron = true, divider = ev.allDay, onClick = { whenSheet = true })
                if (ev.allDay) ListRow("Last day", icon = TasksIcons.Week, meta = TasksFormat.dayLabel(ev.lastDay, today), chevron = true, onClick = { lastPick = true })
            }
        }
        if (ev.isTodo) {
            FlowRow(Modifier.padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (editable) PrimaryButton("Save", onClick = { cal.reschedule(ev, day, time?.let { it.hour * 60 + it.minute }, length); onDismiss() }, small = true)
                GhostButton("Open task", onClick = { ev.todoId?.let { vm.openDetail(it) }; onDismiss() }, small = true)
                if (!ev.done) GhostButton("Complete", onClick = { cal.complete(ev); onDismiss() }, icon = OutisIcons.Check, small = true)
                if (!ev.repeating) GhostButton("Clear date", onClick = { cal.clearDate(ev); onDismiss() }, small = true)
                DangerButton("Delete", onClick = { cal.delete(ev); onDismiss() }, icon = TasksIcons.Trash, small = true)
            }
        }
    }
    if (whenSheet) WhenSheet(day, time, if (time != null) length else null, onDismiss = { whenSheet = false }, onClear = null, title = "Schedule") { d, t, m ->
        day = d; time = t; length = m ?: length; whenSheet = false
    }
    if (lastPick) DatePick(ev.lastDay, onDismiss = { lastPick = false }) { d -> lastPick = false; cal.setLastDay(ev, d); onDismiss() }
}

/** Tap an Unscheduled task: pick a day, a time (optional) and a length (tasks/calendar.js:3376-3393). */
@Composable
private fun UnscheduledSheet(cal: CalendarViewModel, vm: TasksViewModel, item: TodoItem, onDismiss: () -> Unit) {
    var day by remember { mutableStateOf(cal.selectedDay) }
    var time by remember { mutableStateOf<LocalTime?>(null) }
    var length by remember { mutableStateOf(60) }
    var whenSheet by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = "Schedule \"${item.title}\"", icon = TasksIcons.Calendar) {
        CardGroup(null) {
            ListRow("When", icon = TasksIcons.Clock, meta = TasksFormat.dayLabel(day, LocalDate.now()) + (time?.let { " $it · " + TasksFormat.durationLabel(length) } ?: " · All day"),
                chevron = true, onClick = { whenSheet = true })
        }
        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Schedule", onClick = { cal.scheduleUnscheduled(item, day, time?.let { it.hour * 60 + it.minute }, length); onDismiss() }, small = true)
            GhostButton("Open task", onClick = { vm.openDetail(item.id); onDismiss() }, small = true)
        }
    }
    if (whenSheet) WhenSheet(day, time, if (time != null) length else null, onDismiss = { whenSheet = false }, onClear = null, title = "Schedule") { d, t, m ->
        day = d; time = t; length = m ?: length; whenSheet = false
    }
}

// ── filters (tasks/calendar.js `_filtersData`) ──────────────────

@Composable
private fun FilterSheet(cal: CalendarViewModel, vm: TasksViewModel, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Filters", icon = TasksIcons.ListIcon, actions = {
        if (cal.hiddenCals.isNotEmpty() || cal.hiddenLists.isNotEmpty()) dev.outis.app.core.ui.components.LinkButton("Show all", onClick = { cal.clearFilters() })
    }) {
        CardGroup("Calendars") {
            dev.outis.app.core.ui.components.CheckRow("Tasks", TASKS_SOURCE !in cal.hiddenCals, { cal.toggleCalendar(TASKS_SOURCE) }, divider = cal.calendars.isNotEmpty())
            cal.calendars.forEachIndexed { i, sc ->
                dev.outis.app.core.ui.components.CheckRow(sc.name, sc.href !in cal.hiddenCals, { cal.toggleCalendar(sc.href) }, divider = i < cal.calendars.size - 1)
            }
        }
        val lists = vm.taskLists(false)
        if (lists.isNotEmpty() && TASKS_SOURCE !in cal.hiddenCals) CardGroup("Lists") {
            lists.forEachIndexed { i, l ->
                dev.outis.app.core.ui.components.CheckRow(if (l.isInbox) "Inbox" else l.name, l.id !in cal.hiddenLists, { cal.toggleList(l.id) }, divider = i < lists.size - 1)
            }
        }
    }
}

// ── calendar settings (tasks/calendar.js `_showCalSettings`) ────

@Composable
private fun CalendarSettingsSheet(cal: CalendarViewModel, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var edit by remember { mutableStateOf<SubscribedCalendar?>(null) }
    var remove by remember { mutableStateOf<SubscribedCalendar?>(null) }
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) scope.launch {
            val name = attempt {
                context.contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cur ->
                    if (cur.moveToFirst()) cur.getString(0) else null
                }
            }.getOrNull() ?: "calendar.ics"
            val bytes = attempt { context.contentResolver.openInputStream(uri)?.use { it.readBytes() } }.getOrNull()
            if (bytes != null) cal.importIcs(name, bytes)
        }
    }
    fun export(sc: SubscribedCalendar) = scope.launch {
        attempt {
            val bytes = cal.exportIcs(sc)
            val dir = File(context.cacheDir, "share").apply { mkdirs() }
            val f = File(dir, sc.name.replace(Regex("[^A-Za-z0-9 _-]"), "").ifBlank { "calendar" } + ".ics")
            f.writeBytes(bytes)
            val uri = OutisFileProvider.uriFor(context, f)
            context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/calendar").putExtra(Intent.EXTRA_STREAM, uri)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), "Export calendar"))
        }.onFailure { cal.notifyError(it, "Export failed") }
    }
    OutisSheet(onDismiss = onDismiss, title = "Calendars", icon = TasksIcons.Calendar) {
        CardGroup("Subscribed", count = cal.calendars.size.takeIf { it > 0 }) {
            if (cal.calendars.isEmpty()) ListRow("No subscribed calendars", subtitle = "Add CalDAV accounts on Settings > Integrations (Add…, CalDAV calendar).", icon = OutisIcons.Waiting, subtitleLines = 3)
            cal.calendars.forEachIndexed { i, sc ->
                ListRow(sc.name, leading = { Box(Modifier.size(Dimens.icon), contentAlignment = Alignment.Center) {
                    Box(Modifier.size(10.dp).background(hexColor(sc.color) ?: MaterialTheme.colorScheme.muted, CircleShape)) } },
                    subtitle = sc.source, chevron = true, divider = i < cal.calendars.size - 1, onClick = { edit = sc })
            }
        }
        CardGroup("Actions") {
            ListRow("Sync now", subtitle = "Pull the CalDAV calendars", icon = TasksIcons.Sync, divider = true, enabled = !cal.calBusy, onClick = { cal.syncCalendars() })
            ListRow("Import .ics", icon = TasksIcons.Upload, onClick = { importer.launch(arrayOf("text/calendar", "application/octet-stream", "*/*")) })
        }
        SectionHeader("Week starts on")
        SegmentedTabs(listOf(TabItem("Monday"), TabItem("Sunday")), if (cal.firstDay == DayOfWeek.SUNDAY) 1 else 0,
            { cal.chooseWeekStart(if (it == 1) DayOfWeek.SUNDAY else DayOfWeek.MONDAY) }, Modifier.padding(horizontal = Space.gutter))
    }
    edit?.let { sc ->
        var name by remember(sc.href) { mutableStateOf(sc.name) }
        OutisSheet(onDismiss = { edit = null }, title = sc.name, icon = TasksIcons.Calendar) {
            Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                dev.outis.app.core.ui.components.OutisTextField(name, { name = it }, label = "Name", modifier = Modifier.weight(1f))
                Spacer(Modifier.width(Space.sm))
                PrimaryButton("Rename", onClick = { cal.renameCalendar(sc, name.trim()); edit = null }, enabled = name.isNotBlank() && name.trim() != sc.name, small = true)
            }
            SectionHeader("Colour")
            FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                themeSwatches().forEach { sw ->
                    val hex = sw.toHex()
                    Box(Modifier.size(Dimens.touch).background(sw, CircleShape).border(Borders.width, MaterialTheme.colorScheme.border, CircleShape)
                        .clickable { cal.recolorCalendar(sc, hex); edit = null }.semantics { contentDescription = "Colour $hex" })
                }
            }
            Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.lg), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Export .ics", onClick = { export(sc) }, icon = TasksIcons.Download, small = true)
                DangerButton("Remove", onClick = { remove = sc }, icon = TasksIcons.Trash, small = true)
            }
        }
    }
    remove?.let { sc ->
        OutisDialog(
            onDismiss = { remove = null },
            title = null,
            text = { Text("Remove the calendar \"${sc.name}\"? Its events leave Outis; a CalDAV calendar comes back on the next sync while its account stays.", style = MaterialTheme.typography.bodyMedium) },
            confirmButton = { DangerButton("Remove", onClick = { cal.removeCalendar(sc); remove = null; edit = null }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { remove = null }, small = true) },
        )
    }
}

// ── phase C: clock, pinch zoom, search, unscheduled filters ─────

/** The wall clock, ticking on the minute while shown (no wakeups when the screen is gone). */
@Composable
internal fun rememberNow(): LocalTime {
    val tickLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    val now = androidx.compose.runtime.produceState(LocalTime.now().withSecond(0).withNano(0)) {
        while (true) {
            dev.outis.app.core.ui.awaitResumed(tickLifecycle)
            value = LocalTime.now().withSecond(0).withNano(0)
            val t = LocalTime.now()
            kotlinx.coroutines.delay(((60 - t.second) * 1000L - t.nano / 1_000_000L).coerceAtLeast(500L))
            value = LocalTime.now().withSecond(0).withNano(0)
        }
    }
    return now.value
}

/** "09:41" (tasks/calendar.js `_nowClock`). */
@Composable
private fun clockLabel(t: LocalTime): String {
    return DateText.time(t)
}

/** Two-finger pinch: [onScale] with each step's zoom factor; one finger passes through (scroll, drags). */
private fun Modifier.pinchZoom(onScale: (Float) -> Unit): Modifier = pointerInput(Unit) {
    awaitEachGesture {
        awaitFirstDown(requireUnconsumed = false, pass = androidx.compose.ui.input.pointer.PointerEventPass.Initial)
        do {
            val ev = awaitPointerEvent(androidx.compose.ui.input.pointer.PointerEventPass.Initial)
            if (ev.changes.count { it.pressed } >= 2) {
                val z = ev.calculateZoom()
                if (z != 1f) onScale(z)
                ev.changes.forEach { it.consume() }
            }
        } while (ev.changes.any { it.pressed })
    }
}

/** Search results over the loaded range (tasks/calendar.js:2334-2360): "N results", each row opens its entry. */
@Composable
private fun SearchResults(cal: CalendarViewModel, onOpen: (CalEvent) -> Unit) {
    val hits = TasksFormat.searchEvents(cal.visibleEvents, cal.query)
    val today = LocalDate.now()
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
        item("n") { SectionHeader("${hits.size} result" + if (hits.size == 1) "" else "s") }
        if (hits.isEmpty()) item("e") { EmptyState("Nothing matches", body = "Searches the tasks and events of the loaded range.") }
        cardItems(hits, key = { "s:" + it.uid }) { ev ->
            ListRow(ev.title.ifBlank { "(untitled)" }, subtitle = TasksFormat.dayHeading(ev.firstDay, today) + " · " + timeRange(ev),
                leading = { Box(Modifier.size(Dimens.icon), contentAlignment = Alignment.Center) { Box(Modifier.size(10.dp).background(eventColor(ev), CircleShape)) } },
                onClick = { onOpen(ev) })
        }
    }
}

/** The Unscheduled pane's search, list and tag filters (tasks/calendar.js:3174-3243). */
@Composable
private fun UnscheduledFilters(cal: CalendarViewModel, vm: TasksViewModel) {
    var q by remember { mutableStateOf(cal.unschedQ) }
    var menu by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(q) {
        if (q == cal.unschedQ) return@LaunchedEffect
        kotlinx.coroutines.delay(250)
        cal.filterUnscheduled(q = q.trim())
    }
    val lists = vm.taskLists(false)
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        dev.outis.app.core.ui.components.SearchField(q, { q = it }, placeholder = "Search", modifier = Modifier.weight(1f))
        Box {
            Pill(cal.unschedList?.let { id -> lists.firstOrNull { it.id == id }?.let { if (it.isInbox) "Inbox" else it.name } } ?: "All lists",
                selected = cal.unschedList != null, onClick = { menu = "list" })
            DropdownMenu(menu == "list", onDismissRequest = { menu = null }) {
                DropdownMenuItem(text = { Text("All lists") }, onClick = { menu = null; cal.filterUnscheduled(list = null) })
                lists.forEach { l -> DropdownMenuItem(text = { Text(if (l.isInbox) "Inbox" else l.name) }, onClick = { menu = null; cal.filterUnscheduled(list = l.id) }) }
            }
        }
        Box {
            Pill(cal.unschedTag?.let { "#$it" } ?: "All tags", selected = cal.unschedTag != null, onClick = { menu = "tag" })
            DropdownMenu(menu == "tag", onDismissRequest = { menu = null }) {
                DropdownMenuItem(text = { Text("All tags") }, onClick = { menu = null; cal.filterUnscheduled(tag = null) })
                vm.tags.forEach { t -> DropdownMenuItem(text = { Text("#" + (t.label ?: t.name)) }, onClick = { menu = null; cal.filterUnscheduled(tag = t.name) }) }
            }
        }
    }
}
