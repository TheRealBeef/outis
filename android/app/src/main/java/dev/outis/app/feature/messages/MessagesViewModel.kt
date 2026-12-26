package dev.outis.app.feature.messages

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.events.LiveEvents
import dev.outis.app.core.platform.events.LiveRefresh
import dev.outis.app.core.ui.attempt
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** The Messages unread count for the shell's badges (feature key `messages`). */
object MessagesUnread {
    const val KEY = "messages"
    const val AREA = "messages"
    private val _count = MutableStateFlow(0)
    val count: StateFlow<Int> = _count.asStateFlow()

    fun set(n: Int) { _count.value = n.coerceAtLeast(0) }

    /** Re-read from the server; an older server without Messages keeps 0. */
    suspend fun refresh(container: AppContainer) {
        attempt { MessagesApi(container.api).unread() }.onSuccess(::set)
    }
}

/** Keeps [MessagesUnread] current: on resume and on `messages` live pings (shell-wide). */
@Composable
fun MessagesUnreadUpdater(container: AppContainer) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            MessagesUnread.refresh(container)
            with(LiveRefresh) {
                LiveEvents.areas.filter { it.area == MessagesUnread.AREA }.coalesced().collect { MessagesUnread.refresh(container) }
            }
        }
    }
}

data class MessagesState(
    val archived: Boolean = false,
    val loading: Boolean = true,
    val error: String? = null,
    val items: List<UserMessage> = emptyList(),
    val more: Boolean = false,
    val loadingMore: Boolean = false,
    val unread: Int = 0,
    val selectedId: String? = null,
    val detail: UserMessage? = null,
    val detailLoading: Boolean = false,
    val detailError: String? = null,
    val confirmDelete: UserMessage? = null,
)

class MessagesViewModel(container: AppContainer) : ViewModel() {
    val api = MessagesApi(container.api)
    private val _state = MutableStateFlow(MessagesState())
    val state: StateFlow<MessagesState> = _state.asStateFlow()
    val notices = MutableSharedFlow<String>(extraBufferCapacity = 4)
    private var loadJob: Job? = null
    private var detailJob: Job? = null

    init { refresh() }

    private fun setUnread(n: Int) {
        _state.update { it.copy(unread = n) }
        MessagesUnread.set(n)
    }

    /** First page again; [quiet] (live pings) keeps what is shown while it reads. */
    fun refresh(quiet: Boolean = false) {
        loadJob?.cancel()
        if (!quiet) _state.update { it.copy(loading = true, error = null) }
        val archived = state.value.archived
        loadJob = viewModelScope.launch {
            attempt { api.list(archived) }
                .onSuccess { p ->
                    _state.update { it.copy(loading = false, error = null, items = p.messages, more = p.more) }
                    setUnread(p.unread)
                }
                .onFailure { e ->
                    if (!quiet || state.value.items.isEmpty()) _state.update { it.copy(loading = false, error = "Couldn't load messages. " + e.userText()) }
                }
        }
    }

    fun setArchivedView(archived: Boolean) {
        if (archived == state.value.archived) return
        _state.update { it.copy(archived = archived, items = emptyList(), more = false) }
        refresh()
    }

    fun loadMore() {
        val s = state.value
        val last = s.items.lastOrNull()?.id ?: return
        if (!s.more || s.loadingMore) return
        _state.update { it.copy(loadingMore = true) }
        viewModelScope.launch {
            attempt { api.list(s.archived, before = last) }
                .onSuccess { p ->
                    _state.update { it.copy(loadingMore = false, items = MessagesLogic.append(it.items, p.messages), more = p.more) }
                    setUnread(p.unread)
                }
                .onFailure { e -> _state.update { it.copy(loadingMore = false) }; notices.tryEmit("Couldn't load more: " + e.userText()) }
        }
    }

    fun markAllRead() {
        val before = state.value
        _state.update { it.copy(items = MessagesLogic.allRead(it.items), detail = it.detail?.copy(read = true)) }
        setUnread(0)
        viewModelScope.launch {
            attempt { api.readAll() }.onFailure { e ->
                _state.update { it.copy(items = before.items) }
                setUnread(before.unread)
                notices.tryEmit("Not marked: " + e.userText())
            }
        }
    }

    /** Opens message [id] (null = back to the list); opening marks it read. */
    fun select(id: String?) {
        detailJob?.cancel()
        _state.update { it.copy(selectedId = id, detail = it.items.firstOrNull { m -> m.id == id }?.takeIf { id != null },
            detailError = null, detailLoading = id != null) }
        if (id != null) loadDetail(id, markRead = true)
    }

    /** Re-read the open message (live pings, after a reply). */
    fun reloadDetail() { state.value.selectedId?.let { loadDetail(it, markRead = false, quiet = true) } }

    private fun loadDetail(id: String, markRead: Boolean, quiet: Boolean = false) {
        detailJob?.cancel()
        if (!quiet) _state.update { it.copy(detailLoading = true, detailError = null) }
        detailJob = viewModelScope.launch {
            attempt { api.get(id) }
                .onSuccess { m ->
                    _state.update { it.copy(detail = m, detailLoading = false, detailError = null) }
                    if (markRead && !m.read) setRead(m, true, quietly = true)
                }
                .onFailure { e ->
                    if (!quiet) _state.update { it.copy(detailLoading = false, detailError = "Couldn't open the message. " + e.userText()) }
                }
        }
    }

    /** Mark read / unread; [quietly] = no notice (opening it). */
    fun setRead(m: UserMessage, read: Boolean, quietly: Boolean = false) {
        val prev = state.value.unread
        patch(m.id) { it.copy(read = read) }
        setUnread(MessagesLogic.unreadAfter(prev, m, read))
        viewModelScope.launch {
            attempt { api.setRead(m.id, read) }
                .onSuccess { if (!quietly && !read) notices.tryEmit("Marked unread") }
                .onFailure { e ->
                    patch(m.id) { it.copy(read = m.read) }
                    setUnread(prev)
                    if (!quietly) notices.tryEmit("Not changed: " + e.userText())
                }
        }
    }

    /** Archive / back to the inbox; leaves the current list and closes the detail. */
    fun setArchived(m: UserMessage, archived: Boolean) {
        val before = state.value
        _state.update { it.copy(items = it.items.filterNot { x -> x.id == m.id }, selectedId = null, detail = null) }
        setUnread(MessagesLogic.unreadAfterArchive(before.unread, m, archived))
        viewModelScope.launch {
            attempt { api.setArchived(m.id, archived) }
                .onSuccess { notices.tryEmit(if (archived) "Archived" else "Moved to the inbox") }
                .onFailure { e ->
                    _state.update { it.copy(items = before.items) }
                    setUnread(before.unread)
                    notices.tryEmit("Not changed: " + e.userText())
                }
        }
    }

    fun askDelete(m: UserMessage) { _state.update { it.copy(confirmDelete = m) } }
    fun cancelDelete() { _state.update { it.copy(confirmDelete = null) } }

    fun confirmDelete() {
        val m = state.value.confirmDelete ?: return
        val before = state.value
        _state.update { it.copy(confirmDelete = null, items = it.items.filterNot { x -> x.id == m.id },
            selectedId = if (it.selectedId == m.id) null else it.selectedId, detail = if (it.selectedId == m.id) null else it.detail) }
        setUnread(MessagesLogic.unreadAfterDelete(before.unread, m))
        viewModelScope.launch {
            attempt { api.delete(m.id) }
                .onSuccess { notices.tryEmit("Deleted") }
                .onFailure { e ->
                    _state.update { it.copy(items = before.items) }
                    setUnread(before.unread)
                    notices.tryEmit("Not deleted: " + e.userText())
                }
        }
    }

    /** Reply to an automation message; the answer arrives by live ping (thread entry `pending` meanwhile). */
    suspend fun reply(m: UserMessage, text: String) {
        val run = m.runId ?: return
        api.reply(run, text)
        reloadDetail()
    }

    /** Questions in messages: submit the answers once; the message comes back settled. */
    suspend fun answer(m: UserMessage, rows: kotlinx.serialization.json.JsonArray) {
        val out = api.answer(m.id, rows)
        patch(m.id) { it.copy(answers = out.answers, answeredAt = out.answeredAt, read = true) }
        reloadDetail()
    }

    private fun patch(id: String, change: (UserMessage) -> UserMessage) {
        _state.update { s ->
            s.copy(items = s.items.map { if (it.id == id) change(it) else it },
                detail = s.detail?.let { d -> if (d.id == id) change(d) else d })
        }
    }

    /** Live ping of area `messages`: list (and open detail) re-read quietly. */
    fun onLive() {
        refresh(quiet = true)
        reloadDetail()
    }

    companion object {
        /** Areas the screen reloads on: its own, and automations (the run's reply answer). */
        val AREAS = arrayOf(MessagesUnread.AREA, LiveRefresh.AUTOMATIONS)
    }
}
