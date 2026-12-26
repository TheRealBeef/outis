package dev.outis.app.feature.memory

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ServerPrefs
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.jsonPrimitive

/** The import review list (web memory/index.js:1760-1880 "Imported from X (n) Review"). */
data class ImportReview(val filename: String, val items: List<MemorySuggestion>)

data class MemoryState(
    val loading: Boolean = true,
    val error: String? = null,
    val items: List<MemoryItem> = emptyList(),
    /** Kind chips and picker (src/constants.py MEMORY_KINDS). */
    val kinds: List<String> = MEMORY_KINDS,
    val trust: TrustKeys = TrustKeys(),
    val query: String = "",
    /** Kind filter; null = All. */
    val kind: String? = null,
    /** Source filter (a source key or `project:<pj-id>`); null = every source. */
    val source: String? = null,
    val sort: MemorySort = MemorySort.NEWEST,
    /** Select mode (web `#memory-select-btn`): taps toggle, the bulk bar deletes. */
    val selecting: Boolean = false,
    val selected: Set<String> = emptySet(),
    val conflicts: List<MemoryConflict> = emptyList(),
    /** chat-only targets past their day, older targets to sort (src/memory/targets.py). */
    val targets: TargetReview = TargetReview(),
    val foldConflicts: List<FoldConflict> = emptyList(),
    /** "Folded into pages" (web memory/index.js `foldedAtoms`). */
    val folded: List<FoldedMemory> = emptyList(),
    /** Placed rules / preferences (web memory/index.js `ruleLines`) and the always-on budget. */
    val lines: List<RuleLine> = emptyList(),
    val budget: RuleBudget = RuleBudget(),
    /** A finished run to show in the after-action sheet. */
    val run: HousekeepingRun? = null,
    val tidyBusy: Boolean = false,
    /** Memory Tidy's steps for the "Only: <step>" menu (`GET /api/automations/housekeeping-runs/tidy`). */
    val tidy: WindowTidy? = null,
    val importBusy: Boolean = false,
    val review: ImportReview? = null,
    /** Per-user prefs (src/settings/routes/prefs.py:29-30): null until read. */
    val memoryEnabled: Boolean? = null,
    val autoMemory: Boolean? = null,
) {
    val visible: List<MemoryItem> by lazy { sortMemories(filterMemories(items, query, kind, source), sort) }
    val counts: Map<String, Int> by lazy { kindCounts(items) }
}

/** A snackbar to show; [undo] runs when the user taps Undo. */
/** [trashSource] set = a delete toast with "Open Trash" (data/trash.js `undoToast`); [openPath] = an Open action
 *  for that wiki page (a page still mentioning a deleted memory). */
class MemoryNotice(val text: String, val undo: (suspend () -> Unit)? = null, val error: Boolean = false, val trashSource: String? = null,
                   val openPath: String? = null)

class MemoryViewModel(container: AppContainer) : ViewModel() {
    private val api = MemoryApi(container)
    private val raw = container.api
    private val runs = HousekeepingApi(container.api)
    private val prefs = ServerPrefs(container.api)

    private val _state = MutableStateFlow(MemoryState())
    val state: StateFlow<MemoryState> = _state.asStateFlow()
    val notices = MutableSharedFlow<MemoryNotice>(extraBufferCapacity = 4)

    init {
        refresh()
        loadPrefs()
    }

    /** [quiet]: a live ping; no spinner. */
    fun refresh(quiet: Boolean = false) {
        if (!quiet) _state.update { it.copy(loading = true, error = null) }
        viewModelScope.launch {
            val trustD = async { TrustCalls.keys(raw) }
            val allD = async { attempt { api.allConflicts() }.getOrNull() }
            val foldedD = async { attempt { api.folded() }.getOrNull() }
            val linesD = async { attempt { api.lines() }.getOrNull() }
            val listD = async { attempt { api.list() } }
            val targetsD = async { attempt { api.targetReview() }.getOrNull() }
            val trust = trustD.await()
            val all = allD.await()
            val conflicts = all?.conflicts ?: _state.value.conflicts
            val foldConflicts = all?.fold ?: _state.value.foldConflicts
            val folded = foldedD.await() ?: _state.value.folded
            val lines = linesD.await()
            val targets = targetsD.await() ?: _state.value.targets
            listD.await()
                .onSuccess { list ->
                    val ids = list.map { it.id }.toSet()
                    _state.update {
                        it.copy(loading = false, items = list, trust = trust, conflicts = conflicts, foldConflicts = foldConflicts, folded = folded,
                            targets = targets,
                            lines = lines?.lines ?: it.lines, budget = lines?.budget ?: it.budget,
                            selected = it.selected.filter { id -> id in ids }.toSet())
                    }
                }
                .onFailure { e -> _state.update { it.copy(loading = false, error = "Couldn't load memories. " + e.userText()) } }
        }
    }

    private fun loadPrefs() {
        viewModelScope.launch {
            val enabled = attempt { prefs.get("memory_enabled")?.jsonPrimitive?.booleanOrNull != false }.getOrNull()
            val auto = attempt { prefs.get("auto_memory")?.jsonPrimitive?.booleanOrNull != false }.getOrNull()
            _state.update { it.copy(memoryEnabled = enabled, autoMemory = auto) }
        }
    }

    /** `PUT /api/prefs/{key}` with the web's toasts (memory/index.js:291, 296, 470-497); reverts on failure. */
    fun setPref(key: String, value: Boolean) {
        val (on, off) = when (key) {
            "memory_enabled" -> "Memory enabled" to "Memory disabled"
            else -> "Auto-extract memories enabled" to "Auto-extract memories disabled"
        }
        fun apply(v: Boolean) = _state.update { if (key == "memory_enabled") it.copy(memoryEnabled = v) else it.copy(autoMemory = v) }
        apply(value)
        viewModelScope.launch {
            attempt { prefs.put(key, JsonPrimitive(value)) }
                .onSuccess { notices.tryEmit(MemoryNotice(if (value) on else off)) }
                .onFailure { apply(!value); notices.tryEmit(MemoryNotice("Failed to save preference", error = true)) }
        }
    }

    fun setQuery(q: String) = _state.update { it.copy(query = q) }
    fun setKind(k: String?) = _state.update { it.copy(kind = k) }
    fun setSource(key: String?) = _state.update { it.copy(source = key) }

    /** "Select all" on a source group (web `_selectSource`). */
    fun selectSource(key: String) = _state.update { s ->
        s.copy(selecting = true, selected = s.selected + s.visible.filter { it.sourceInfo.key == key }.map { it.id })
    }

    /** "Forget all" on a source group: for good, no Undo (the screen asks first). */
    fun forgetSource(key: String) {
        viewModelScope.launch {
            attempt { api.forgetSource(key) }
                .onSuccess { r ->
                    notices.tryEmit(MemoryNotice("Forgot ${r.forgotten} ${if (r.forgotten == 1) "memory" else "memories"}"))
                    r.leftovers.forEach { notices.tryEmit(MemoryNotice(it.text(), openPath = it.path)) }
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice("Could not forget them: " + it.userText(), error = true)) }
        }
    }
    fun setSort(s: MemorySort) = _state.update { it.copy(sort = s) }

    // ── Select mode (web memory/index.js:540-600) ───────────────────

    fun startSelect(firstId: String? = null) = _state.update { it.copy(selecting = true, selected = setOfNotNull(firstId)) }
    fun endSelect() = _state.update { it.copy(selecting = false, selected = emptySet()) }
    fun toggleSelected(id: String) = _state.update { s -> s.copy(selected = if (id in s.selected) s.selected - id else s.selected + id) }

    /** "All": every visible (filtered) memory, or none when all are already picked (memory/index.js:582-596). */
    fun toggleAll() = _state.update { s ->
        val ids = s.visible.map { it.id }.toSet()
        s.copy(selected = if (s.selected.containsAll(ids) && ids.isNotEmpty()) emptySet() else ids)
    }

    /** Move to Trash (no confirm, web memory/index.js `_bulkTrash`): a snackbar with Undo and Open Trash. */
    fun bulkDelete() {
        val ids = _state.value.selected
        if (ids.isEmpty()) return
        viewModelScope.launch {
            attempt { api.bulkDelete(ids) }
                .onSuccess { out ->
                    endSelect()
                    refresh()
                    if (out.run != null) {
                        _state.update { it.copy(run = out.run) }
                    } else {
                        val n = out.deleted
                        val undoIds = out.undo?.ids?.ifEmpty { null } ?: out.ids
                        notices.tryEmit(MemoryNotice("Moved $n ${if (n == 1) "memory" else "memories"} to Trash", trashSource = out.undo?.source ?: "memories", undo = {
                            api.restoreMany(out.undo?.source ?: "memories", undoIds); refresh()
                        }))
                        out.leftovers.forEach { notices.tryEmit(MemoryNotice(it.text(), openPath = it.path)) }
                    }
                }
                .onFailure { notices.tryEmit(MemoryNotice("Delete failed: " + it.userText(), error = true)) }
        }
    }

    // ── Tidy (one "Memory Tidy" run: Merge duplicates + Fold into pages) / Conflicts ───

    /** The window's Tidy steps, for the step menu (web data/windowTidy.js). */
    fun loadTidy() {
        if (_state.value.tidy != null) return
        viewModelScope.launch { attempt { runs.tidyWindows()["memory"] }.onSuccess { t -> _state.update { it.copy(tidy = t) } } }
    }

    /** Tidy = a run of "Memory Tidy" (`memory_tidy`; [step] = that step only, web memory/index.js `tidyMemories`); a toast when nothing changed. */
    fun tidy(step: String = "") {
        if (_state.value.tidyBusy) return
        _state.update { it.copy(tidyBusy = true) }
        viewModelScope.launch {
            attempt { runs.run("memory_tidy", if (step.isBlank()) emptyList() else listOf(step)) }
                .onSuccess { (name, run) ->
                    when {
                        run == null -> notices.tryEmit(MemoryNotice("$name: still running; see Running > Activity."))
                        run.nothingChanged -> notices.tryEmit(MemoryNotice("${run.automationName.ifBlank { name }}: " +
                            (if (run.status == "skipped" && !run.result.isNullOrBlank()) run.result else "nothing to change.")))
                        else -> _state.update { it.copy(run = run) }
                    }
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice("Tidy failed: " + it.userText(), error = true)) }
            _state.update { it.copy(tidyBusy = false) }
        }
    }

    /** Keep newer (`a`) / Keep older (`b`) / Both are true (memory/index.js:822-836). */
    fun resolve(c: MemoryConflict, keep: String) {
        viewModelScope.launch {
            attempt { api.resolveConflict(c.a.id, c.b.id, keep) }
                .onSuccess { _state.update { s -> s.copy(conflicts = s.conflicts - c) }; refresh() }
                .onFailure { notices.tryEmit(MemoryNotice("Could not resolve the conflict", error = true)) }
        }
    }

    /** Fold conflict card: Page is right / Add memory to page / Fold again later. */
    fun resolveFold(c: FoldConflict, keep: String) {
        viewModelScope.launch {
            attempt { api.resolveFold(c.id, keep) }
                .onSuccess { _state.update { s -> s.copy(foldConflicts = s.foldConflicts - c) }; refresh() }
                .onFailure { notices.tryEmit(MemoryNotice("Could not resolve the conflict: " + it.userText(), error = true)) }
        }
    }

    /** Delete a folded memory: its line leaves the page, Undo puts it back (web `_deleteFolded`). */
    fun deleteFolded(f: FoldedMemory) {
        viewModelScope.launch {
            attempt { api.deleteFolded(f.id) }
                .onSuccess { r ->
                    val job = r.job
                    if (job == null) notices.tryEmit(MemoryNotice("Its line is no longer on the page"))
                    else notices.tryEmit(MemoryNotice("Removed its line from ${r.path}", undo = { api.undoDeleteFolded(f.id, job); refresh() }))
                    r.leftovers.forEach { notices.tryEmit(MemoryNotice(it.text(), openPath = it.path)) }
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice("Could not delete: " + it.userText(), error = true)) }
        }
    }

    /** Forget a folded memory for good (page and memory history too; no Undo). */
    /** "Make rule" / "Make preference" / Remove on a placed line (web memory/index.js `_editLine`). */
    fun editLine(line: RuleLine, kind: String? = null, delete: Boolean = false) {
        viewModelScope.launch {
            attempt { api.editLine(line, kind, delete) }
                .onSuccess { r ->
                    notices.tryEmit(MemoryNotice(r.warning ?: when {
                        delete -> "Removed (Undo in the page history)"
                        kind == "rule" -> "Now a rule"
                        else -> "Now a preference"
                    }))
                    refresh(quiet = true)
                }
                .onFailure { e -> notices.tryEmit(MemoryNotice("Could not change the line: " + e.userText(), error = true)) }
        }
    }

    fun forgetFolded(f: FoldedMemory) {
        viewModelScope.launch {
            attempt { api.forgetFolded(f.id) }
                .onSuccess { r ->
                    _state.update { s -> s.copy(folded = s.folded - f) }; notices.tryEmit(MemoryNotice("Forgotten"))
                    r.leftovers.forEach { notices.tryEmit(MemoryNotice(it.text(), openPath = it.path)) }
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice("Could not forget it", error = true)) }
        }
    }

    // ── Run sheet ───────────────────────────────────────────────────

    fun closeRun() = _state.update { it.copy(run = null) }

    fun undoRun() {
        val id = _state.value.run?.id ?: return
        viewModelScope.launch {
            attempt { runs.undo(id) }
                .onSuccess { next -> _state.update { it.copy(run = next ?: it.run) }; refresh() }
                .onFailure { notices.tryEmit(MemoryNotice(it.userText().ifBlank { "Undo failed" }, error = true)) }
        }
    }

    fun undoStep(step: Int) {
        val id = _state.value.run?.id ?: return
        viewModelScope.launch {
            attempt { runs.undoStep(id, step) }
                .onSuccess { next -> _state.update { it.copy(run = next ?: it.run) }; refresh() }
                .onFailure { notices.tryEmit(MemoryNotice(it.userText().ifBlank { "Undo failed" }, error = true)) }
        }
    }

    // ── Import / Export ─────────────────────────────────────────────

    fun import(name: String, mime: String, bytes: ByteArray) {
        _state.update { it.copy(importBusy = true) }
        viewModelScope.launch {
            attempt { api.importFile(name, mime, bytes) }
                .onSuccess { (list, file) ->
                    if (list.isEmpty()) notices.tryEmit(MemoryNotice("No useful information found in file."))
                    else _state.update { it.copy(review = ImportReview(file ?: name, list)) }
                }
                .onFailure { notices.tryEmit(MemoryNotice("Import failed — " + it.userText(), error = true)) }
            _state.update { it.copy(importBusy = false) }
        }
    }

    fun closeReview() = _state.update { it.copy(review = null) }

    /** "delete" on a suggestion: drop it from the review only (memory/index.js:1855-1860). */
    fun dropSuggestion(s: MemorySuggestion) = _state.update { st ->
        val r = st.review ?: return@update st
        st.copy(review = r.copy(items = r.items - s))
    }

    fun saveSuggestion(s: MemorySuggestion) {
        viewModelScope.launch {
            attempt { api.add(s.text, s.kind, s.subject) }
                .onSuccess { dropSuggestion(s); notices.tryEmit(MemoryNotice(it.rulePage?.let { p -> "Rule added to $p" } ?: "Saved to memory")); refresh() }
                .onFailure { notices.tryEmit(MemoryNotice("Could not save the memory: " + it.userText(), error = true)) }
        }
    }

    /** "save all" (memory/index.js:1792-1812): each one, skipping failures, then "Saved n memories". */
    fun saveAll() {
        val items = _state.value.review?.items.orEmpty()
        viewModelScope.launch {
            var saved = 0
            for (s in items) if (attempt { api.add(s.text, s.kind, s.subject) }.isSuccess) saved++
            _state.update { it.copy(review = null) }
            notices.tryEmit(MemoryNotice("Saved $saved memories"))
            refresh()
        }
    }

    suspend fun exportJson(): String = api.exportJson()

    fun notify(text: String, error: Boolean = false) { notices.tryEmit(MemoryNotice(text, error = error)) }

    // ── Row actions ─────────────────────────────────────────────────

    private fun act(ok: String?, block: suspend () -> Unit) {
        viewModelScope.runAction({ notices.tryEmit(MemoryNotice(it, error = true)) }) {
            block()
            if (ok != null) notices.tryEmit(MemoryNotice(ok))
            refresh()
        }
    }

    fun add(text: String, kind: String) {
        viewModelScope.launch {
            attempt { api.add(text.trim(), kind) }
                .onSuccess { notices.tryEmit(MemoryNotice(it.toastText())); refresh() }
                .onFailure { notices.tryEmit(MemoryNotice("Failed to add memory: " + it.userText(), error = true)) }
        }
    }

    fun save(id: String, text: String, kind: String?) = act("Memory updated") { api.update(id, text.trim(), kind) }

    /** A target only for the chat it came from ([chatOnly]) or lasting. */
    fun setChatOnly(m: MemoryItem, chatOnly: Boolean) =
        act(if (chatOnly) "Now only for its chat" else "Now lasting") { api.update(m.id, m.text, m.kindOrDefault, if (chatOnly) "chat" else "global") }

    /** Review buttons for targets (web memory/index.js `_settleTargets`); trash has Undo. */
    fun settleTargets(ids: List<String>, action: String) {
        viewModelScope.launch {
            attempt { api.settleTargets(ids, action) }
                .onSuccess { out ->
                    if (action == "trash") {
                        val undoIds = out.undo?.ids ?: out.ids
                        val n = out.changed
                        notices.tryEmit(MemoryNotice("Moved $n ${if (n == 1) "memory" else "memories"} to Trash", trashSource = "memories",
                            undo = { api.restoreMany("memories", undoIds); refresh() }))
                    } else {
                        notices.tryEmit(MemoryNotice(when (action) {
                            "lasting" -> "Now lasting"; "chat" -> "Now only for its chat"; else -> "Kept for its chat a while longer"
                        }))
                    }
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice("Could not change those targets: " + it.userText(), error = true)) }
        }
    }

    fun archive(m: MemoryItem) = act(if (m.archived) "Restored" else "Archived") { api.archive(m.id, !m.archived) }

    /** A fact -> one line of the user page summary; a rule -> the Rules page; a target -> `## Goals` (the tap trusts it). */
    fun promote(m: MemoryItem, then: String) {
        viewModelScope.launch {
            attempt { api.promote(m.id, then) }
                .onSuccess { r ->
                    val kind = m.kindOrDefault
                    notices.tryEmit(MemoryNotice(r.page?.let { if (kind == "rule") "Rule added to $it; always on from the next message" else "Goal added to $it (Goals)" }
                        ?: if (then == "archive") "Added to your user page; memory archived" else "Added to your user page"))
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice(it.userText(), error = true)) }
        }
    }

    /** Delete goes to the Trash; the snackbar's Undo restores it (memory/index.js:1583-1600). */
    fun delete(m: MemoryItem) {
        _state.update { s -> s.copy(items = s.items.filterNot { it.id == m.id }) }
        viewModelScope.launch {
            attempt { api.delete(m.id) }
                .onSuccess { out ->
                    val source = out.undo?.source ?: "memories"
                    val id = out.undo?.id ?: m.id
                    notices.tryEmit(MemoryNotice("Memory moved to Trash", trashSource = source, undo = { api.restoreFromTrash(source, id); refresh() }))
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice("Could not delete the memory: " + it.userText(), error = true)); refresh() }
        }
    }

    fun markTrusted(m: MemoryItem) {
        val fp = state.value.trust.fp(STORE, m.id)
        viewModelScope.launch {
            attempt { TrustCalls.mark(raw, STORE, m.id, fp) }
                .onSuccess { ids ->
                    notices.tryEmit(MemoryNotice("Marked trusted", if (ids.isEmpty()) null else ({ TrustCalls.undo(raw, ids); refresh() })))
                    refresh()
                }
                .onFailure { notices.tryEmit(MemoryNotice(it.userText(), error = true)) }
        }
    }

    suspend fun pagePath(m: MemoryItem): String? = attempt { api.page(m.id).path }.getOrNull()

    // ── Profile ─────────────────────────────────────────────────────

    suspend fun suggest(): ProfileSuggestion = api.suggestProfile()
    suspend fun currentProfile(): String = api.profile().profile
    suspend fun profile(): UserProfile = api.profile()
    suspend fun applyProfile(text: String) = api.saveProfile(text)

    companion object {
        /** Trust store name for memories (src/trust/review.py `_memory_mark`, store "memory"). */
        const val STORE = "memory"
    }
}
