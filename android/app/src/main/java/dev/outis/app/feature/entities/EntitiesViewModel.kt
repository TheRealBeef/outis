package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.feature.memory.TrustCalls
import dev.outis.app.feature.memory.TrustKeys
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class EntitiesState(
    val view: EntityView = EntityView.All,
    val query: String = "",
    val loading: Boolean = true,
    val error: String? = null,
    val items: List<Entity> = emptyList(),
    val counts: EntityCounts? = null,
    val trust: TrustKeys = TrustKeys(),
    val selectedId: String? = null,
    val detail: Entity? = null,
    val detailLoading: Boolean = false,
    val detailError: String? = null,
    /** Move to Trash waiting for the confirm dialog (the web confirms first: entities/index.js `_moveToTrash`). */
    val confirmTrash: Entity? = null,
    /** Move to wiki waiting for its confirm. */
    val confirmToWiki: Entity? = null,
    /** Relation vocabulary from the server (`GET /api/entities/relation-types`). */
    val relationTypes: List<String> = listOf("related_to"),
    /** The selected entity's History (null = not loaded / failed). */
    val history: List<EntityHistoryEvent>? = null,
    /** Every "possibly the same" pair (`GET /api/entities/merge-suggestions`), loaded on demand. */
    val mergeSuggestions: List<EntityMergeSuggestion>? = null,
    /** Entities with values nobody confirmed (`GET /api/entities/unconfirmed`), loaded with the Questions view. */
    val unconfirmed: List<EntityUnconfirmed>? = null,
    val questionsError: String? = null,
    /** New view cutoff ("Since 14:05", seen list `entities`). */
    val seenSince: Double? = null,
)

/** Words of the web's Move to wiki confirm (static/js/entities/index.js `_toWiki`). */
object EntityToWikiConfirm {
    const val TITLE = "Move to wiki"
    const val CONFIRM = "Move to wiki"
    fun message(name: String) =
        "Move \"$name\" to the wiki? It stops being an entity: its page moves to Knowledge/ with its details and relations written on it."
}

/** Words of the web's Move to Trash confirm (static/js/entities/index.js `_moveToTrash`). */
object EntityTrashConfirm {
    const val TITLE = "Move to Trash"
    const val CONFIRM = "Move to Trash"
    fun message(name: String) = "Move \"$name\" to Trash? Its links and the relations other entities have to it are removed."
}

class EntityNotice(val text: String, val undo: (suspend () -> Unit)? = null)

class EntitiesViewModel(container: AppContainer) : ViewModel() {
    internal val raw = container.api
    val api = EntitiesApi(raw)
    /** Entities > Timeline (all entities' entries). */
    val timeline = dev.outis.app.feature.timeline.TimelineApi(raw)
    /** Entities > New marks (seen list `entities`). */
    val seen = dev.outis.app.core.network.SeenApi(raw)

    private val _state = MutableStateFlow(EntitiesState())
    val state: StateFlow<EntitiesState> = _state.asStateFlow()
    val notices = MutableSharedFlow<EntityNotice>(extraBufferCapacity = 4)
    private var loadJob: Job? = null

    init {
        viewModelScope.launch { EntityKind.load(raw) }
        refresh()
    }

    /** [quiet]: a live ping; no spinner. */
    fun refresh(quiet: Boolean = false) {
        loadJob?.cancel()
        if (!quiet) _state.update { it.copy(loading = true, error = null) }
        val s = state.value
        loadJob = viewModelScope.launch {
            val countsD = async { attempt { api.counts() }.getOrNull() }
            val trustD = async { TrustCalls.keys(raw) }
            val typesD = if (state.value.relationTypes.size < 2) async { attempt { api.relationTypes() } } else null
            val listD = async { attempt { api.list(s.view, s.query) } }
            val sinceD = if (s.view == EntityView.New) async { attempt { seen.state(dev.outis.app.core.network.Seen.ENTITIES).since }.getOrNull() } else null
            val counts = countsD.await()
            sinceD?.await()?.let { v -> _state.update { it.copy(seenSince = v) } }
            val trust = trustD.await()
            typesD?.await()?.onSuccess { t -> _state.update { it.copy(relationTypes = t) } }
            listD.await()
                .onSuccess { list -> _state.update { it.copy(loading = false, items = list, counts = counts ?: it.counts, trust = trust) } }
                .onFailure { e -> _state.update { it.copy(loading = false, items = emptyList(), error = "Couldn't load entities. " + e.userText()) } }
        }
    }

    fun setView(v: EntityView) { _state.update { it.copy(view = v, items = emptyList()) }; refresh() }

    private var searchJob: Job? = null
    fun setQuery(q: String) {
        _state.update { it.copy(query = q) }
        searchJob?.cancel()
        searchJob = viewModelScope.launch { delay(250); refresh() }
    }

    fun select(id: String?) {
        _state.update { it.copy(selectedId = id, detail = if (id == null) null else it.detail?.takeIf { d -> d.id == id },
            history = if (it.selectedId == id) it.history else null) }
        if (id != null) loadDetail(id)
    }

    /** Opened: a view ; its New / Changed mark goes (no reload: the next ping or view change redraws). */
    fun markSeen(id: String) {
        viewModelScope.launch {
            attempt { seen.viewed(dev.outis.app.core.network.Seen.ENTITIES, listOf(id)) }.onSuccess { n ->
                if (n > 0) _state.update { st ->
                    st.copy(items = st.items.map { if (it.id == id) it.copy(seenState = null, seenDiffRaw = null) else it })
                }
            }
        }
    }

    fun loadDetail(id: String = state.value.selectedId.orEmpty()) {
        if (id.isBlank()) return
        _state.update { it.copy(detailLoading = true, detailError = null) }
        viewModelScope.launch {
            val historyD = async { attempt { api.history(id) }.getOrNull() }
            attempt { api.get(id) }
                .onSuccess { e -> _state.update { if (it.selectedId == id) it.copy(detail = e, detailLoading = false) else it } }
                .onFailure { e -> _state.update { it.copy(detailLoading = false, detailError = "Could not load the entity. " + e.userText()) } }
            val h = historyD.await()
            _state.update { if (it.selectedId == id) it.copy(history = h ?: it.history) else it }
        }
    }

    private fun act(ok: String?, reloadDetail: Boolean = true, block: suspend () -> Unit) {
        viewModelScope.runAction({ notices.tryEmit(EntityNotice(it)) }) {
            block()
            if (ok != null) notices.tryEmit(EntityNotice(ok))
            refresh()
            if (reloadDetail) state.value.selectedId?.let { loadDetail(it) }
        }
    }

    fun create(name: String, kind: String) {
        viewModelScope.launch {
            attempt { api.create(name.trim(), kind) }
                .onSuccess { e -> refresh(); select(e.id) }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }

    fun save(before: Entity, after: Entity) = act("Saved") { api.update(before.id, entityPatch(before, after)) }
    fun archive(e: Entity) = act("Archived") { api.archive(e.id) }
    fun restore(e: Entity) = act("Restored") { api.restore(e.id) }
    fun addFact(e: Entity, text: String) = act(null) { api.addFact(e.id, text.trim()) }
    fun removeFact(e: Entity, index: Int, fact: EntityFact) = act(null) { factUndo("Fact removed", api.removeFact(e.id, index, fact.text)) }
    fun editFact(e: Entity, index: Int, fact: EntityFact, new: String) = act(null) { factUndo("Fact changed", api.editFact(e.id, index, fact.text, new.trim())) }

    /** Undo snackbar for a fact remove / edit (server vault-job run). */
    private fun factUndo(text: String, runId: String?) {
        notices.tryEmit(EntityNotice(text, if (runId == null) null else ({ api.undoRun(runId); refresh(); loadDetail() })))
    }
    fun relate(e: Entity, to: Entity, type: String, since: String = "", until: String = "") = act(null) { api.relate(e.id, to.id, type, since, until) }
    fun setRelationDates(r: EntityRelation, since: String, until: String) = act(null) { api.setRelationDates(r.id, since, until) }
    /** Confirm a field / list value / relation ([EntityHistory.fieldKey] / [EntityHistory.relationKey]). */
    fun confirm(e: Entity, key: String, value: String? = null) = act("Confirmed") { api.confirm(e.id, key, value) }
    /** "Not right": the value or relation is removed. */
    fun reject(e: Entity, key: String, value: String? = null) = act("Removed") { api.reject(e.id, key, value) }

    /** Questions view: merge suggestions + not-confirmed entities, in parallel. */
    fun loadQuestions() {
        viewModelScope.launch {
            val mergeD = async { attempt { api.mergeSuggestions() } }
            val unconfD = async { attempt { api.unconfirmed() } }
            val m = mergeD.await()
            val u = unconfD.await()
            val err = (m.exceptionOrNull() ?: u.exceptionOrNull())?.let { "Couldn't load everything. " + it.userText() }
            _state.update { it.copy(mergeSuggestions = m.getOrNull() ?: it.mergeSuggestions, unconfirmed = u.getOrNull() ?: it.unconfirmed, questionsError = err) }
        }
    }

    fun notSame(m: EntityMergeSuggestion) {
        _state.update { s -> s.copy(mergeSuggestions = s.mergeSuggestions?.filterNot { it == m }) }
        act(null) { api.notSame(m.a.id, m.b.id) }
    }

    /** Merge a suggested pair, keeping [keepId]. */
    fun mergePair(m: EntityMergeSuggestion, keepId: String) {
        val dropId = if (m.a.id == keepId) m.b.id else m.a.id
        _state.update { s -> s.copy(mergeSuggestions = s.mergeSuggestions?.filterNot { it == m }) }
        viewModelScope.launch {
            attempt { api.merge(keepId, dropId) }
                .onSuccess { kept ->
                    notices.tryEmit(EntityNotice("Merged"))
                    val sel = state.value.selectedId
                    if (sel == dropId || sel == keepId) select(kept.id.ifBlank { keepId })
                    refresh()
                }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }
    fun unrelate(r: EntityRelation) = act(null) { api.unrelate(r.id) }
    fun unlink(l: EntityLink) = act(null) { api.unlink(l.id) }

    /** Fold [drop] into [keepId] (web entities/index.js:725-740, 800-810). */
    fun merge(keepId: String, drop: Entity) {
        viewModelScope.launch {
            attempt { api.merge(keepId, drop.id) }
                .onSuccess { kept ->
                    notices.tryEmit(EntityNotice("Merged"))
                    if (state.value.selectedId == drop.id) select(kept.id.ifBlank { keepId })
                    refresh()
                }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }

    /** Move to Trash, as the web does it: a confirm first ([requestDelete] -> dialog -> [confirmDelete]), then
     * the delete; no Undo snackbar (the web offers none: the links and relations other entities had are gone). */
    fun requestToWiki(e: Entity) = _state.update { it.copy(confirmToWiki = e) }

    fun cancelToWiki() = _state.update { it.copy(confirmToWiki = null) }

    fun confirmToWiki() {
        val e = state.value.confirmToWiki ?: return
        _state.update { it.copy(confirmToWiki = null) }
        viewModelScope.launch {
            attempt { api.toWiki(e.id) }
                .onSuccess { path ->
                    _state.update { s -> s.copy(items = s.items.filterNot { it.id == e.id }, selectedId = if (s.selectedId == e.id) null else s.selectedId) }
                    notices.tryEmit(EntityNotice(if (path.isBlank()) "Moved to the wiki" else "Moved to $path"))
                    refresh()
                }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }

    fun requestDelete(e: Entity) = _state.update { it.copy(confirmTrash = e) }

    fun cancelDelete() = _state.update { it.copy(confirmTrash = null) }

    fun confirmDelete() {
        val e = state.value.confirmTrash ?: return
        _state.update { s -> s.copy(confirmTrash = null, items = s.items.filterNot { it.id == e.id },
            selectedId = if (s.selectedId == e.id) null else s.selectedId) }
        viewModelScope.launch {
            attempt { api.delete(e.id) }
                .onSuccess { refresh() }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())); refresh() }
        }
    }

    fun markTrusted(e: Entity) {
        val fp = state.value.trust.fp(STORE, e.id)
        viewModelScope.launch {
            attempt { TrustCalls.mark(raw, STORE, e.id, fp) }
                .onSuccess { ids ->
                    notices.tryEmit(EntityNotice("Marked trusted", if (ids.isEmpty()) null else ({ TrustCalls.undo(raw, ids); refresh() })))
                    refresh()
                }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }

    /** Forget… step one: what would go (entities/index.js:704-712); the screen confirms with [ForgetPreview]. */
    val forgetting = MutableStateFlow<ForgetPreview?>(null)

    fun requestForget(e: Entity) {
        viewModelScope.launch {
            attempt { api.forgetPreview(e.id) }
                .onSuccess { forgetting.value = it }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }

    /** Forget for good, optionally with the memories about it (entities/index.js:713-727; no Undo on the web). */
    fun forget(p: ForgetPreview, alsoMemories: Boolean) {
        forgetting.value = null
        viewModelScope.launch {
            attempt { api.forget(p.id, alsoMemories) }
                .onSuccess { r ->
                    notices.tryEmit(EntityNotice(EntityPortText.forgot(r)))
                    if (state.value.selectedId == p.id) select(null)
                    refresh()
                }
                .onFailure { notices.tryEmit(EntityNotice(it.userText())) }
        }
    }

    /** Import JSON or vCard… (entities/index.js:686-702). */
    fun importText(name: String, text: String) {
        viewModelScope.launch {
            attempt { api.importFile(text, EntityPortText.isVcard(name, text)) }
                .onSuccess { r -> notices.tryEmit(EntityNotice(EntityPortText.imported(r))); refresh() }
                .onFailure { notices.tryEmit(EntityNotice("Could not import: " + it.userText())) }
        }
    }

    /** Entity search for the merge / relation pickers (`GET /api/entities?q=`). */
    suspend fun search(q: String): List<Entity> = api.list(EntityView.All, q)

    companion object {
        /** Trust store name for entities (src/trust/review.py `_entity_mark`). */
        const val STORE = "entity"
    }
}
