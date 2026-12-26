package dev.outis.app.feature.tasks

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import java.time.LocalDate

/** The task a wiki line was scheduled as (src/vault/open_items_store.py `linked_tasks`). */
@Serializable
data class WikiTodoTask(val id: String = "", val status: String = "open", val title: String = "", val due: String? = null)

/** One open wiki to-do line (GET /api/vault/open-items?type=task; src/vault/open_items_store.py `query`). */
@Serializable
data class WikiTodo(
    val handle: String = "",
    val path: String = "",
    val title: String = "",
    val line: Int = 0,
    val type: String = "task",
    val status: String = "open",
    val text: String = "",
    val due: String? = null,
    val scheduled: String? = null,
    val task: WikiTodoTask? = null,
) {
    val isDone: Boolean get() = status == "done" || status == "cancelled"
    /** Due wins over scheduled, as the web (vault/openItems.js `_row`). */
    val day: LocalDate? get() = CalParse.date(due ?: scheduled)
}

/** One page's lines in the Wiki view. */
data class WikiPageGroup(val path: String, val title: String, val rows: List<WikiTodo>)

/** Tasks "Wiki" view, Outis-only lists and Won't do (pure, JVM-tested). */
object TasksWiki {
    const val WONT_DO_VIEW = "wont_do"

    /** `{items, total, today}` -> task lines only, blank handles dropped. */
    fun parse(o: JsonObject): List<WikiTodo> {
        val arr = o["items"] as? JsonArray ?: return emptyList()
        return OutisJson.decodeFromJsonElement(ListSerializer(WikiTodo.serializer()), arr)
            .filter { it.handle.isNotBlank() && it.type == "task" }
    }

    /** Grouped by page: pages with the earliest date first, then by path; lines in page order (web openItems.js). */
    fun groupByPage(rows: List<WikiTodo>): List<WikiPageGroup> =
        rows.groupBy { it.path }.map { (path, r) ->
            WikiPageGroup(path, r.first().title.ifBlank { path.removeSuffix(".md") }, r.sortedBy { it.line })
        }.sortedWith(compareBy<WikiPageGroup>({ g -> g.rows.mapNotNull { it.due ?: it.scheduled }.minOrNull() ?: "9999" }, { it.path.lowercase() }))

    /** The "Sync to TickTick" switch shows for real, non-inbox lists while TickTick is connected. */
    fun syncToggleShown(l: TodoList, sync: SyncStatus?): Boolean = sync?.configured == true && !l.isInbox

    /** Confirm before turning sync off (the web's wording). */
    fun unsyncConfirm(name: String): String = "Remove '$name' from TickTick? Its tasks stay here."

    /** Won't do and the plain Completed list draw flat, without date sections. */
    fun flatView(view: String?): Boolean = view == "completed" || view == WONT_DO_VIEW || view == "notes"
}

/** The Wiki view: open to-do lines of wiki pages, by page; tick / untick with Undo, rows with a task open it. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun WikiPane(vm: TasksViewModel, onOpenWiki: (String) -> Unit) {
    val st = vm.wiki
    val data = st.data
    PullToRefreshBox(isRefreshing = st.loading && data != null, onRefresh = { vm.loadWiki() }, modifier = Modifier.fillMaxSize()) {
        when {
            data == null && st.loading -> LoadingState(label = "Reading wiki to-dos")
            data == null && st.error != null -> ErrorState(st.error, onRetry = { vm.loadWiki() })
            else -> {
                val groups = TasksWiki.groupByPage(data.orEmpty())
                val today = LocalDate.now()
                LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                    if (st.error != null) item("err") { ErrorState(st.error, onRetry = { vm.loadWiki() }) }
                    if (groups.isEmpty()) item("empty") {
                        EmptyState("No open wiki to-dos.", body = "To-do lines written in wiki pages show here.", icon = TasksIcons.Note)
                    }
                    groups.forEach { g ->
                        item("h:" + g.path) {
                            SectionHeader(g.title, action = {
                                dev.outis.app.core.ui.components.OutisIconButton(TasksIcons.Note, "Open ${g.title}", onClick = { onOpenWiki(g.path) }, size = 36.dp)
                            })
                        }
                        cardItems(g.rows, key = { "w:" + it.handle }) { r -> WikiRow(vm, r, today) }
                    }
                }
            }
        }
    }
}

@Composable
private fun WikiRow(vm: TasksViewModel, r: WikiTodo, today: LocalDate) {
    val c = MaterialTheme.colorScheme
    val day = r.day
    val late = !r.isDone && day != null && day.isBefore(today)
    ListRow(
        title = r.text.ifBlank { "(empty line)" },
        onClick = r.task?.id?.takeIf { it.isNotBlank() }?.let { id -> { vm.openDetail(id) } },
        leading = { PriorityCheckBox(r.isDone, null, r.text) { vm.tickWiki(r, !r.isDone) } },
        trailing = if (day != null || r.task != null) ({
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (r.task != null) Icon(TasksIcons.ListIcon, "Scheduled as a task", Modifier.size(12.dp), tint = c.muted)
                if (day != null) Text(TasksFormat.dayLabel(day, today), style = OutisText.meta, color = if (late) c.error else if (day == today) c.accent else c.muted, maxLines = 1)
            }
        }) else null,
    )
}

/** Small wiki-page badge on a task row scheduled from a wiki line. */
@Composable
internal fun WikiBadge(onClick: (() -> Unit)?) {
    val m = Modifier.size(Dimens.iconSmall)
    if (onClick == null) Icon(TasksIcons.Note, "From the wiki", m, tint = MaterialTheme.colorScheme.muted)
    else dev.outis.app.core.ui.components.OutisIconButton(TasksIcons.Note, "From the wiki", onClick = onClick, size = 28.dp)
}
