package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.muted
import java.time.LocalDate
import java.time.temporal.ChronoUnit

/** Tasks parity on the phone. Quick-add tokens (static/js/tasks/quickAdd.js `takeTokens`): `#tag`, `~List`,
 * `!high` / `!medium` / `!low` typed in the bar become the bar's removable chips (a space after them, or at Add,
 * which then shows them first); an unknown `~` / `!` word stays text. Nothing is read silently. */
object QuickTokens {
    data class Taken(val text: String, val tags: List<String>, val listId: String?, val priority: String?)

    private val TOKEN = Regex("""(^|\s)([#~!])([^\s#~!]+)(?=\s|$)""")
    private val PRIORITIES = setOf("high", "medium", "low")

    private fun norm(v: String) = v.lowercase().replace(Regex("""[\s_-]+"""), "")

    /** The list a `~word` names: exact name (spaces typed as - or _), else the one open task list it starts. */
    fun matchList(lists: List<TodoList>, word: String): TodoList? {
        val want = norm(word)
        if (want.isEmpty()) return null
        val open = lists.filter { !it.closed && it.kind != "note" }
        open.firstOrNull { norm(if (it.isInbox) "inbox" else it.name) == want }?.let { return it }
        return open.filter { norm(it.name).startsWith(want) }.singleOrNull()
    }

    /** Tokens of [text] taken out; null when none. [trailing] false leaves a token still being typed at the end. */
    fun take(text: String, lists: List<TodoList>, trailing: Boolean = true): Taken? {
        val tags = mutableListOf<String>()
        var listId: String? = null
        var priority: String? = null
        var found = false
        val rest = TOKEN.replace(text) { m ->
            val (lead, sigil, word) = m.destructured
            if (!trailing && m.range.last == text.length - 1) return@replace m.value
            when {
                sigil == "#" -> { tags += word; found = true; lead }
                sigil == "!" && word.lowercase() in PRIORITIES -> { priority = word.lowercase(); found = true; lead }
                sigil == "~" -> matchList(lists, word)?.let { listId = it.id; found = true; lead } ?: m.value
                else -> m.value
            }
        }
        if (!found) return null
        return Taken(rest.replace(Regex("""\s{2,}"""), " ").trimStart(), tags, listId, priority)
    }

    /** Folds [taken] into the bar's chips; returns the new text. */
    fun apply(state: QuickAddState, taken: Taken): String {
        state.tags = (state.tags + taken.tags.filter { t -> state.tags.none { it.equals(t, ignoreCase = true) } })
        taken.listId?.let { state.listId = it }
        taken.priority?.let { state.priority = it }
        return taken.text
    }
}

/** read-only timeline of a list TickTick shows as "timeline" (web: static/js/tasks/gantt.js). */
object TasksTimeline {
    data class Bar(val item: TodoItem, val first: LocalDate, val last: LocalDate)
    data class Range(val from: LocalDate, val days: Int)

    fun bar(item: TodoItem): Bar? {
        val last = item.day?.let { attempt { LocalDate.parse(it) }.getOrNull() } ?: return null
        val start = item.startDay?.let { attempt { LocalDate.parse(it) }.getOrNull() }
        return Bar(item, if (start != null && start < last) start else last, last)
    }

    /** Today minus 3 days to at least four weeks on, widened to the bars (at most 60 days back, 240 long). */
    fun range(bars: List<Bar>, today: LocalDate): Range {
        var from = today.minusDays(3)
        var to = today.plusDays(27)
        bars.forEach { if (it.first < from) from = it.first; if (it.last > to) to = it.last }
        if (from < today.minusDays(60)) from = today.minusDays(60)
        return Range(from, minOf(240, ChronoUnit.DAYS.between(from, to).toInt() + 1))
    }

    /** (offset, span) of a bar in [range], clipped to it. */
    fun place(bar: Bar, range: Range): Pair<Int, Int> {
        val start = ChronoUnit.DAYS.between(range.from, bar.first).toInt().coerceIn(0, range.days - 1)
        val end = ChronoUnit.DAYS.between(range.from, bar.last).toInt().coerceIn(start, range.days - 1)
        return start to (end - start + 1)
    }
}

@Composable
internal fun TimelinePane(items: List<TodoItem>, today: LocalDate, onOpen: (TodoItem) -> Unit) {
    val c = MaterialTheme.colorScheme
    val bars = items.filter { !it.isNote }.mapNotNull { TasksTimeline.bar(it) }.sortedBy { it.first }
    val undated = items.filter { !it.isNote && it.day == null }
    if (bars.isEmpty() && undated.isEmpty()) {
        EmptyState("No tasks here.", body = "Add one in the bar below.", icon = TasksIcons.Calendar)
        return
    }
    val range = TasksTimeline.range(bars, today)
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
        item("range") {
            Text("${DateText.shortDate(range.from, today)} to ${DateText.shortDate(range.from.plusDays(range.days - 1L), today)}",
                style = MaterialTheme.typography.labelSmall, color = c.muted,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        }
        items(bars, key = { it.item.id }) { bar ->
            val (offset, span) = TasksTimeline.place(bar, range)
            Column(Modifier.fillMaxWidth()) {
                ListRow(
                    title = bar.item.title.ifBlank { "(untitled)" },
                    subtitle = if (bar.first == bar.last) DateText.shortDate(bar.last, today)
                    else "${DateText.shortDate(bar.first, today)} to ${DateText.shortDate(bar.last, today)}",
                    onClick = { onOpen(bar.item) },
                    struck = !bar.item.isOpen,
                )
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter).height(6.dp), horizontalArrangement = Arrangement.Start) {
                    if (offset > 0) Spacer(Modifier.weight(offset.toFloat()))
                    Box(Modifier.weight(span.toFloat()).height(6.dp).clip(RoundedCornerShape(3.dp))
                        .background(priorityColor(bar.item.priority) ?: c.accent))
                    val rest = range.days - offset - span
                    if (rest > 0) Spacer(Modifier.weight(rest.toFloat()))
                }
                Spacer(Modifier.height(Space.xs))
            }
        }
        if (undated.isNotEmpty()) item("undated") {
            Text("No dates", style = MaterialTheme.typography.labelSmall, color = c.muted,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        }
        items(undated, key = { "u:" + it.id }) { t ->
            ListRow(title = t.title.ifBlank { "(untitled)" }, onClick = { onOpen(t) })
        }
    }
}
