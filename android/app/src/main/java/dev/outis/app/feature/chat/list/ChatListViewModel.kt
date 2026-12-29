package dev.outis.app.feature.chat.list

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.ServerPrefs
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.network.SyncPrefShapes
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ChatListUiState(
    val rows: List<ChatRow> = emptyList(),
    val loading: Boolean = false,
    val error: String? = null,
    val sort: ChatSort = ChatSort.ACTIVE,
    val folderOrder: List<String> = emptyList(),
    val tagFilter: Set<String> = emptySet(),
    val collapsed: Set<String> = emptySet(),
    val unread: Set<String> = emptySet(),
    val query: String = "",
    val hits: List<ChatHit>? = null,
    val searching: Boolean = false,
    val selection: Set<String> = emptySet(),
    val projects: List<ProjectRow> = emptyList(),
    val projectsError: String? = null,
    /** "Manage chats" (the web's Library > Chats tab; null = closed). */
    val manage: ManageState? = null,
    /** Search over everything (`/api/search/all`, all kinds), beside the chat hits. */
    val allHits: List<dev.outis.app.core.platform.PaletteItem> = emptyList(),
    /** A finished housekeeping run (AI sort, Tidy, Harvest) for its after-action sheet. */
    val run: dev.outis.app.feature.memory.HousekeepingRun? = null,
    /** A housekeeping run is going: its label ("Tidying chats", "Harvesting …"). */
    val running: String? = null,
    /** Needs-you count of the Chats header (`chats`; notify/needsYou.js:26 TARGETS) with its label. */
    val needs: Map<String, Pair<Int, String>> = emptyMap(),
) {
    private val projectChatIds: Set<String> by lazy { projects.flatMap { it.chatIds }.toSet() }
    /** The Chats list: no project, automation or page review chats, as on the web. */
    val visible: List<ChatRow> by lazy { ChatListLogic.sort(ChatListLogic.filterTags(plain, tagFilter), sort) }
    /** [visible] before the tag filter. */
    val plain: List<ChatRow> by lazy { ChatListLogic.plainChats(rows, projectChatIds) }
    val tagFilterOne: String? get() = tagFilter.firstOrNull()
    val groups: List<ChatGroup> by lazy { ChatListLogic.group(visible, folderOrder) }
    val tags: List<String> by lazy { ChatListLogic.allTags(plain) }
    val folders: List<String> by lazy { ChatListLogic.folders(rows, folderOrder) }
    val selecting: Boolean get() = selection.isNotEmpty()
}

/** Library > Chats (documents/library.js `_renderChatsGrid`): search, sort, folder chip, bulk. */
data class ManageState(
    val query: String = "",
    val sort: String = "recent",
    /** null = all folders, "" = no folder. */
    val folder: String? = null,
    val selection: Set<String> = emptySet(),
    val selecting: Boolean = false,
)

/** A snackbar with an optional Undo. */
/** [trashSource] set = a delete toast with "Open Trash" (data/trash.js `undoToast`). */
data class ListNotice(val text: String, val trashSource: String? = null, val undo: (() -> Unit)? = null)

class ChatListViewModel(private val c: AppContainer, context: android.content.Context) : ViewModel() {
    /** Raw API for sheets that load their own data (archive's file sort). */
    private val api = ChatListApi(c)
    private val prefs = ChatListPrefs(context)
    private val serverPrefs = ServerPrefs(c.api)
    private val _state = MutableStateFlow(ChatListUiState())
    val state: StateFlow<ChatListUiState> = _state.asStateFlow()
    private val _notices = MutableSharedFlow<ListNotice>(extraBufferCapacity = 4)
    val notices: SharedFlow<ListNotice> = _notices

    private val seen = dev.outis.app.core.network.SeenApi(c.api)

    /** The chat open on screen: it never gets an unread dot; opening it marks it seen (seen list `chats`). */
    var openId: String? = null
        set(v) {
            field = v
            if (v != null) markRead(v)
        }

    private var searchJob: Job? = null

    init {
        viewModelScope.launch {
            val p = prefs.load()
            _state.update { it.copy(sort = p.sort, folderOrder = p.folderOrder, tagFilter = p.tagFilter.take(1).toSet(), collapsed = p.collapsed) }
            refresh()
            pullServerPrefs()
        }
    }

    private fun fail(e: Exception): String? = when (e) {
        is SignedOutException -> null
        is ApiException -> e.message ?: "Server answered ${e.status}"
        else -> e.userText().let { if (it == dev.outis.app.core.network.UNREACHABLE_TEXT) "$it. Is Tailscale on?" else it }
    }

    private suspend fun guarded(what: String, block: suspend () -> Unit): Boolean = try {
        block(); true
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        fail(e)?.let { _notices.tryEmit(ListNotice("$what: $it")) }
        false
    }

    /** [quiet]: a background poll (running dots), without the pull-to-refresh spinner. */
    fun refresh(quiet: Boolean = false) {
        if (!quiet) _state.update { it.copy(loading = true, error = null) }
        viewModelScope.launch {
            try {
                val rows = api.sessions(IncognitoChats.current)
                IncognitoChats.mark(rows.filter { it.private }.map { it.id })
                val open = openId
                if (open != null && rows.any { it.id == open && it.unread }) markRead(open)
                _state.update { it.copy(rows = rows, loading = false, error = null, unread = ChatListLogic.unreadIds(rows, open)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (!quiet) _state.update { it.copy(loading = false, error = fail(e)) }
            }
        }
        if (!quiet) loadProjects()
    }

    /**
     * A live `session {chat_id, running, waiting}` event: update that row in place (a chat that stops running
     * while not open gets the done dot); an unknown chat reloads the list quietly.
     */
    fun applySession(chatId: String, running: Boolean, waiting: Boolean, status: dev.outis.app.feature.status.StatusBrief? = null) {
        val rows = _state.value.rows
        val row = rows.firstOrNull { it.id == chatId }
        if (row == null) {
            refresh(quiet = true)
            return
        }
        val next = ChatListLogic.applySession(row, running, waiting, status)
        if (next == row) return
        if (row.running && !running) { if (chatId != openId) setUnread(_state.value.unread + chatId) else markRead(chatId) }
        _state.update { st -> st.copy(rows = st.rows.map { if (it.id == chatId) next else it }) }
    }

    fun loadProjects() {
        viewModelScope.launch {
            try {
                val p = api.projects()
                _state.update { it.copy(projects = p, projectsError = null) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { it.copy(projectsError = fail(e)) }
            }
        }
    }

    private fun setUnread(ids: Set<String>) {
        _state.update { it.copy(unread = ids) }
    }

    /** `POST /api/seen/chats {ids:[sid]}`: the dot goes here and on every other device. */
    private fun markRead(sid: String) {
        if (sid in _state.value.unread) setUnread(_state.value.unread - sid)
        viewModelScope.launch { attempt { seen.mark(dev.outis.app.core.network.Seen.CHATS, listOf(sid)) } }
    }

    /**
     * `chat_sort`, `chat_folders`, `chat_tag_filter` are server prefs (core/network/ServerPrefs.kt,
     * the web's `outis-session-sort`, `outis-folder-order` + `outis-folder-state`,
     * `outis-session-tag-filter`); the DataStore copy is the first-paint cache. The server value
     * wins; an unset key gets this phone's value. Done dots (`unread`) are the server's (seen list `chats`).
     */
    private suspend fun pullServerPrefs() {
        suspend fun pull(key: String, local: () -> JsonElement?, apply: suspend (JsonElement) -> Unit) {
            val r = try { Result.success(serverPrefs.get(key)) } catch (e: CancellationException) { throw e } catch (e: Exception) { Result.failure(e) }
            val v = r.getOrNull()
            if (v != null) attempt { apply(v) } else if (r.isSuccess) local()?.let { serverPrefs.putSoft(key, it) }
        }
        pull(ServerPrefs.CHAT_SORT, { JsonPrimitive(_state.value.sort.key) }) { el ->
            SyncPrefShapes.string(el)?.let { k -> val s = ChatSort.of(k); prefs.setSort(s); _state.update { it.copy(sort = s) } }
        }
        pull(ServerPrefs.CHAT_FOLDERS, { foldersValue(null) }) { el ->
            SyncPrefShapes.folders(el)?.let { f ->
                lastFolders = el
                prefs.setFolderOrder(f.order); prefs.setCollapsed(f.collapsed)
                _state.update { it.copy(folderOrder = f.order, collapsed = f.collapsed) }
            }
        }
        pull(ServerPrefs.CHAT_TAG_FILTER, { SyncPrefShapes.tagFilterValue(_state.value.tagFilter) }) { el ->
            SyncPrefShapes.tagFilter(el)?.let { all -> val t = all.take(1).toSet(); prefs.setTagFilter(t); _state.update { it.copy(tagFilter = t) } }
        }
    }

    /** The server's last `chat_folders` object, so other folders' web state is kept on write. */
    private var lastFolders: JsonElement? = null

    private fun foldersValue(server: JsonElement?) =
        SyncPrefShapes.mergeFolders(server, SyncPrefShapes.Folders(_state.value.folderOrder, _state.value.collapsed))

    private suspend fun pushFolders() {
        val v = foldersValue(lastFolders)
        lastFolders = v
        serverPrefs.putSoft(ServerPrefs.CHAT_FOLDERS, v)
    }

    fun setSort(s: ChatSort) {
        _state.update { it.copy(sort = s) }
        viewModelScope.launch { prefs.setSort(s); serverPrefs.putSoft(ServerPrefs.CHAT_SORT, JsonPrimitive(s.key)) }
    }

    /** The web's tag filter takes one tag (chat/sessions.js `setSessionTagFilter`): tap the shown one to clear it. */
    fun toggleTag(tag: String) {
        val cur = _state.value.tagFilter
        val next = if (tag in cur) emptySet() else setOf(tag)
        _state.update { it.copy(tagFilter = next) }
        viewModelScope.launch { prefs.setTagFilter(next); serverPrefs.putSoft(ServerPrefs.CHAT_TAG_FILTER, SyncPrefShapes.tagFilterValue(next)) }
    }

    fun clearTags() {
        _state.update { it.copy(tagFilter = emptySet()) }
        viewModelScope.launch { prefs.setTagFilter(emptySet()); serverPrefs.putSoft(ServerPrefs.CHAT_TAG_FILTER, null) }
    }

    fun toggleCollapsed(folder: String) {
        val cur = _state.value.collapsed
        val next = if (folder in cur) cur - folder else cur + folder
        _state.update { it.copy(collapsed = next) }
        viewModelScope.launch { prefs.setCollapsed(next); pushFolders() }
    }

    /** Adds a folder name to the device's folder list (folders are just a session field on the server). */
    fun addFolder(name: String) {
        val n = name.trim()
        if (n.isEmpty() || n in _state.value.folderOrder) return
        val next = _state.value.folderOrder + n
        _state.update { it.copy(folderOrder = next) }
        viewModelScope.launch { prefs.setFolderOrder(next); pushFolders() }
    }

    fun search(q: String) {
        _state.update { it.copy(query = q) }
        searchJob?.cancel()
        if (q.isBlank()) {
            _state.update { it.copy(hits = null, searching = false, allHits = emptyList()) }
            return
        }
        searchJob = viewModelScope.launch {
            delay(250)
            _state.update { it.copy(searching = true) }
            try {
                val hits = api.search(q.trim())
                _state.update { it.copy(hits = hits, searching = false) }
                val all = attempt { dev.outis.app.core.platform.PaletteSearch.parseServer(api.searchAll(q.trim()), c.featureKeys()) }.getOrDefault(emptyList())
                _state.update { it.copy(allHits = all.filterNot { h -> h.link is dev.outis.app.core.platform.DeepLink.Chat }) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { it.copy(hits = emptyList(), searching = false) }
                fail(e)?.let { _notices.tryEmit(ListNotice("Search failed: $it")) }
            }
        }
    }

    // ── selection ───────────────────────────────────────────────────
    fun toggleSelect(id: String) = _state.update { s -> s.copy(selection = if (id in s.selection) s.selection - id else s.selection + id) }
    fun clearSelection() = _state.update { it.copy(selection = emptySet()) }
    /** The web's "Select all" (chat/sessions.js `session-select-all`): every chat the list shows. */
    fun selectAll() = _state.update { s -> s.copy(selection = s.visible.map { it.id }.toSet()) }

    // ── row actions ─────────────────────────────────────────────────
    private fun patchRow(id: String, f: (ChatRow) -> ChatRow) = _state.update { s -> s.copy(rows = s.rows.map { if (it.id == id) f(it) else it }) }
    private fun dropRows(ids: Set<String>) = _state.update { s -> s.copy(rows = s.rows.filterNot { it.id in ids }, selection = s.selection - ids) }

    fun rename(id: String, name: String) {
        val n = name.trim()
        if (n.isEmpty()) return
        viewModelScope.launch {
            var note: String? = null
            if (guarded("Rename failed") { note = api.rename(id, n) }) { patchRow(id) { it.copy(name = n) }; note?.let(::notice) }
        }
    }

    fun moveToFolder(id: String, folder: String?) {
        viewModelScope.launch {
            if (guarded("Move failed") { api.setFolder(id, folder) }) {
                patchRow(id) { it.copy(folder = folder?.ifBlank { null }) }
                folder?.let(::addFolder)
            }
        }
    }

    fun setTags(id: String, tags: List<String>) {
        viewModelScope.launch { if (guarded("Tags not saved") { api.setTags(id, tags) }) refresh() }
    }

    fun togglePin(row: ChatRow) {
        viewModelScope.launch { if (guarded("Pin failed") { api.setPinned(row.id, !row.pinned) }) patchRow(row.id) { it.copy(pinned = !row.pinned) } }
    }

    /**
     * Archive. One chat: "Chat archived" with Undo (the web toasts "Session archived", chat/sessions.js:1370). Several:
     * the caller confirms first, as the web's "Archive N session(s)?" (chat/sessions.js:2121), so no Undo.
     */
    fun archive(ids: Set<String>) {
        if (ids.isEmpty()) return
        val removed = _state.value.rows.filter { it.id in ids }
        dropRows(ids)
        viewModelScope.launch {
            val done = ids.filter { id -> guarded("Archive failed") { api.archive(id) } }
            if (done.size < ids.size) refresh()
            if (done.isEmpty()) return@launch
            if (ids.size > 1) {
                _notices.emit(ListNotice("${done.size} chats archived"))
                return@launch
            }
            _notices.emit(ListNotice("Chat archived") {
                viewModelScope.launch {
                    done.forEach { id -> guarded("Undo failed") { api.unarchive(id) } }
                    refresh()
                }
            })
        }
        if (removed.isEmpty()) refresh()
    }

    /**
     * Delete = move to Trash with Undo (restore), as the web's undoToast (static/js/data/trash.js:79-130).
     * A favorite is kept, as the web does ("Unfavourite before deleting", chat/sessions.js:1326, 2975); the server
     * refuses it too (409).
     */
    private val drafts = dev.outis.app.feature.chat.composer.ComposerStore(context)

    fun trash(ids: Set<String>) {
        if (ids.isEmpty()) return
        val pinned = _state.value.rows.filter { it.id in ids && it.pinned }.map { it.id }.toSet()
        val target = ids - pinned
        if (pinned.isNotEmpty()) _notices.tryEmit(ListNotice("Unfavourite before deleting"))
        if (target.isEmpty()) return
        dropRows(target)
        viewModelScope.launch {
            val done = target.filter { id -> guarded("Delete failed") { api.trash(id) } }
            if (done.size < target.size) refresh()
            if (done.isEmpty()) return@launch
            val dropped = done.map { drafts.dropDrafts(it) }
            val label = if (done.size == 1) "Chat moved to Trash" else "${done.size} chats moved to Trash"
            _notices.emit(ListNotice(label, "chats") {
                viewModelScope.launch {
                    done.forEach { id -> guarded("Undo failed") { api.restore(id) } }
                    dropped.forEach { had -> had.forEach { (k, text) -> drafts.setDraft(k, text) } }
                    refresh()
                }
            })
        }
    }

    /** Copies the whole chat to a new one; calls [onOpen] with the new id. */
    fun branch(id: String, onOpen: (String) -> Unit) {
        viewModelScope.launch {
            var newId: String? = null
            if (guarded("Branch failed") { newId = api.branch(id) }) {
                refresh()
                newId?.let(onOpen)
            }
        }
    }

    fun copyText(id: String, markdown: Boolean, onText: (String) -> Unit) {
        viewModelScope.launch {
            var text = ""
            if (guarded("Copy failed") { text = if (markdown) api.exportMarkdown(id) else api.copyText(id) }) onText(text)
        }
    }


    fun moveToProject(id: String, project: ProjectRow) {
        viewModelScope.launch {
            if (guarded("Not moved") { api.addToProject(project.id, id) }) {
                _notices.emit(ListNotice("Moved to project ${project.name}"))
                loadProjects()
            }
        }
    }

    fun leaveProject(id: String) {
        val pid = _state.value.projects.firstOrNull { id in it.chatIds }?.id ?: _state.value.rows.firstOrNull { it.id == id }?.projectId ?: return
        viewModelScope.launch {
            if (guarded("Not changed") { api.removeFromProject(pid, id) }) {
                _notices.emit(ListNotice("Left the project"))
                loadProjects()
                refresh(quiet = true)
            }
        }
    }

    /** For the New project dialog (projects/NewProject.kt). */
    val http: dev.outis.app.core.network.OutisApi get() = c.api

    /** After the New project dialog made [name] with a chat. */
    fun projectCreated(name: String) {
        viewModelScope.launch {
            _notices.emit(ListNotice("Made project $name with this chat"))
            loadProjects()
            refresh(quiet = true)
        }
    }

    // ── folders (chat/sessions.js `_folderMenuItems`) ───────────────

    fun renameFolder(old: String, new: String) {
        val n = new.trim()
        if (n.isEmpty() || n == old) return
        val ids = _state.value.rows.filter { it.folder == old }.map { it.id }
        val order = _state.value.folderOrder.map { if (it == old) n else it }.let { if (n in it) it else it + n }.distinct()
        _state.update { s -> s.copy(folderOrder = order, rows = s.rows.map { if (it.folder == old) it.copy(folder = n) else it }, collapsed = s.collapsed - old) }
        viewModelScope.launch {
            prefs.setFolderOrder(order); pushFolders()
            val failed = ids.filterNot { id -> guarded("Rename failed") { api.setFolder(id, n) } }
            if (failed.isNotEmpty()) refresh()
        }
    }

    /** "Remove folder (keep chats)": the chats go back to no folder. */
    fun removeFolder(name: String) {
        val ids = _state.value.rows.filter { it.folder == name }.map { it.id }
        val order = _state.value.folderOrder - name
        _state.update { s -> s.copy(folderOrder = order, rows = s.rows.map { if (it.folder == name) it.copy(folder = null) else it }) }
        viewModelScope.launch {
            prefs.setFolderOrder(order); pushFolders()
            ids.forEach { id -> guarded("Move failed") { api.setFolder(id, null) } }
            _notices.emit(ListNotice("Removed folder $name"))
        }
    }

    /** "Delete folder and chats": the chats the list shows go to the Trash (favorites kept, one Undo), then the folder goes. */
    fun deleteFolder(name: String) {
        val ids = _state.value.plain.filter { it.folder == name }.map { it.id }.toSet()
        val order = _state.value.folderOrder - name
        _state.update { it.copy(folderOrder = order) }
        viewModelScope.launch { prefs.setFolderOrder(order); pushFolders() }
        trash(ids)
    }

    // ── housekeeping (chat/sessions.js `_runTidy`, documents/library.js Tidy / Harvest) ───

    private val cmdApi = dev.outis.app.feature.chat.composer.CommandApi(c)
    private val hkApi = dev.outis.app.feature.memory.HousekeepingApi(c.api)

    /** AI sort / Tidy: a "Chat Sessions Tidy" run (housekeeping `tidy_sessions`) with its result sheet and Undo. */
    fun tidy() = housekeeping("Tidying chats", "tidy_sessions", emptyMap())

    /** Harvest one chat (`organise_harvest {session_id}`): what it holds that is new goes to memories, entities, skills and the wiki. */
    fun harvest(row: ChatRow) = housekeeping("Harvesting \"${row.name}\"", "organise_harvest", mapOf("session_id" to row.id))

    private fun housekeeping(label: String, action: String, params: Map<String, String>) {
        if (_state.value.running != null) return
        _state.update { it.copy(running = label) }
        viewModelScope.launch {
            var r: dev.outis.app.feature.memory.HousekeepingRun? = null
            val ok = guarded("$label failed") { r = cmdApi.runHousekeeping(action, params) }
            _state.update { it.copy(running = null) }
            refresh(quiet = true)
            if (!ok) return@launch
            val run = r ?: run { _notices.emit(ListNotice("Still running; see Automations > Activity.")); return@launch }
            if (run.nothingChanged) _notices.emit(ListNotice(run.result?.ifBlank { null } ?: "Nothing to change."))
            else _state.update { it.copy(run = run) }
        }
    }

    fun closeRun() = _state.update { it.copy(run = null) }

    fun undoRun() {
        val r = _state.value.run ?: return
        viewModelScope.launch {
            var n: dev.outis.app.feature.memory.HousekeepingRun? = null
            if (guarded("Undo failed") { n = hkApi.undo(r.id) }) { _state.update { it.copy(run = n ?: r) }; refresh(quiet = true) }
        }
    }

    fun undoRunStep(step: Int) {
        val r = _state.value.run ?: return
        viewModelScope.launch {
            var n: dev.outis.app.feature.memory.HousekeepingRun? = null
            if (guarded("Undo failed") { n = hkApi.undoStep(r.id, step) }) { _state.update { it.copy(run = n ?: r) }; refresh(quiet = true) }
        }
    }

    // ── folders: order and the unsorted group ───────────────────────

    /** Rearrange: moves [name] up or down the folder order (chat/sessions.js folder drag handle; `chat_folders.order`). */
    fun moveFolder(name: String, delta: Int) {
        val all = _state.value.folders.filter { it != "Automations" }
        val i = all.indexOf(name)
        val j = i + delta
        if (i < 0 || j !in all.indices) return
        val next = all.toMutableList().apply { add(j, removeAt(i)) } + _state.value.folderOrder.filter { it !in all }
        _state.update { it.copy(folderOrder = next) }
        viewModelScope.launch { prefs.setFolderOrder(next); pushFolders() }
    }

    /** The unsorted group's x (chat/sessions.js:1845): every chat without a folder to the Trash (favorites kept, one Undo). */
    fun trashUnsorted() = trash(_state.value.plain.filter { it.folder == null }.map { it.id }.toSet())

    // ── needs-you badges (notify/needsYou.js `_renderBadges`) ───────

    fun loadNeeds() {
        viewModelScope.launch {
            val n = try { dev.outis.app.feature.today.TodayApi(c.api).needsYou() } catch (e: CancellationException) { throw e } catch (e: Exception) { return@launch }
            val per = n.sources.filter { it.count > 0 && it.target == "chats" }.groupBy { it.target }
                .mapValues { (_, l) -> l.sumOf { it.count } to l.joinToString(", ") { "${it.label}: ${it.count}" } }
            _state.update { it.copy(needs = per) }
        }
    }

    // ── Manage chats (Library > Chats) ──────────────────────────────

    fun openManage() = _state.update { it.copy(manage = ManageState()) }
    fun closeManage() = _state.update { it.copy(manage = null) }
    fun manageQuery(q: String) = _state.update { it.copy(manage = it.manage?.copy(query = q)) }
    fun manageSort(s: String) = _state.update { it.copy(manage = it.manage?.copy(sort = s)) }
    fun manageFolder(f: String?) = _state.update { it.copy(manage = it.manage?.copy(folder = f)) }
    fun manageSelect(id: String) = _state.update { s -> s.copy(manage = s.manage?.let { m -> m.copy(selecting = true, selection = if (id in m.selection) m.selection - id else m.selection + id) }) }
    fun manageSelecting(on: Boolean) = _state.update { s -> s.copy(manage = s.manage?.copy(selecting = on, selection = emptySet())) }
    fun manageSelectAll() = _state.update { s -> s.copy(manage = s.manage?.let { m -> m.copy(selection = ChatListLogic.manageRows(s.rows, m).map { it.id }.toSet()) }) }
    fun manageArchive(ids: Set<String>) { archive(ids); manageSelecting(false) }
    fun manageTrash(ids: Set<String>) { trash(ids); manageSelecting(false) }

    fun purgeIncognito(id: String) {
        viewModelScope.launch { attempt { api.purgeSession(id) } }
    }

    fun notice(text: String) { _notices.tryEmit(ListNotice(text)) }
}
