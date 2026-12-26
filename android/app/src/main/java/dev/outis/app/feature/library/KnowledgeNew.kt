package dev.outis.app.feature.library

import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.SeenApi
import dev.outis.app.core.network.SeenMark
import dev.outis.app.core.network.SeenState
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.markAllSeen
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/** New / Changed on the knowledge lists through the seen service (core/seen.py; seen lists `memory`, `wiki`,
 * `documents`, `skills`, as `entities`). Pure parts JVM-tested. */
object KnowledgeSeen {
    const val MEMORY = "memory"
    const val WIKI = "wiki"
    const val DOCUMENTS = "documents"
    const val SKILLS = "skills"

    /** Live area pinged when a list's marks change (src/constants.py SEEN_LISTS; the list's window area). */
    fun area(key: String): String = key

    /** The first of [ids] (item id, then path / name) that carries a mark. */
    fun markOf(marks: Map<String, SeenMark>, vararg ids: String?): SeenMark? =
        ids.firstNotNullOfOrNull { id -> id?.takeIf { it.isNotBlank() }?.let(marks::get) }

    /** The id under which [ids] is marked, or null. */
    fun markedId(marks: Map<String, SeenMark>, vararg ids: String?): String? =
        ids.firstOrNull { id -> !id.isNullOrBlank() && id in marks }

    /** The New filter: rows with a mark, order kept. */
    fun <T> newOnly(rows: List<T>, marks: Map<String, SeenMark>, ids: (T) -> List<String?>): List<T> =
        rows.filter { r -> markOf(marks, *ids(r).toTypedArray()) != null }

    /** [state] minus the opened [id] (its mark goes at once; the server mark follows). */
    fun without(state: SeenState, id: String): SeenState =
        if (id !in state.items) state else SeenState(state.since, maxOf(0, state.count - 1), state.items - id)

    /** Marked paths under [folder] (wiki marks go by page path). */
    fun under(marks: Map<String, SeenMark>, folder: String): List<String> = marks.keys.filter { it.startsWith("$folder/") }
}

/** One list's seen state: marks by item id, cutoff, New count. Opening an item marks it read. */
class SeenListState(private val seen: SeenApi, val key: String, private val scope: CoroutineScope) {
    var state by mutableStateOf(SeenState(null, 0, emptyMap()))
        private set
    val marks: Map<String, SeenMark> get() = state.items
    val since: Double? get() = state.since
    val count: Int get() = state.items.size

    suspend fun load() {
        try { state = seen.state(key) } catch (e: CancellationException) { throw e } catch (_: Exception) { /* offline: keep last */ }
    }

    fun reload() { scope.launch { load() } }

    operator fun get(vararg ids: String?): SeenMark? = KnowledgeSeen.markOf(marks, *ids)

    /** Opened: `POST /api/seen/{key} {ids}` for the marked one of [ids]. */
    fun opened(vararg ids: String?) {
        val id = KnowledgeSeen.markedId(marks, *ids) ?: return
        state = KnowledgeSeen.without(state, id)
        scope.launch { attempt { seen.mark(key, listOf(id)) } }
    }

    /** Mark as read with an Undo snackbar; their marks go at once. */
    fun markRead(ids: List<String>, snackbar: SnackbarHostState) {
        val marked = ids.filter { it in marks }
        if (marked.isEmpty()) return
        state = marked.fold(state, KnowledgeSeen::without)
        scope.launch {
            markAllSeen(seen, key, snackbar, if (marked.size == 1) "Marked as read" else "Marked ${marked.size} as read", marked) { reload() }
            load()
        }
    }

    /** Mark all as read with an Undo snackbar. */
    fun markAll(snackbar: SnackbarHostState, after: () -> Unit = {}) {
        scope.launch { markAllSeen(seen, key, snackbar) { reload(); after() } }
    }
}

/** Seen state of list [key], read again when [reloadKey] changes and on the list's seen pings. */
@Composable
fun rememberSeenList(api: OutisApi, key: String, reloadKey: Any?): SeenListState {
    val scope = rememberCoroutineScope()
    val state = remember(key) { SeenListState(SeenApi(api), key, scope) }
    LaunchedEffect(reloadKey) { state.load() }
    OnLive(KnowledgeSeen.area(key)) { state.reload() }
    return state
}
