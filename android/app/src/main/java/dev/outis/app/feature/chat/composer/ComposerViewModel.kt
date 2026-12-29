package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.content.Context
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.PlanState
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.network.ServerPrefs
import dev.outis.app.core.network.SyncPrefShapes
import dev.outis.app.core.platform.ComposerPrefill
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import dev.outis.app.feature.chat.list.IncognitoChats
import dev.outis.app.feature.shell.ChatNav
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class PopupState(val match: TriggerMatch, val items: List<PopupItem> = emptyList(), val loading: Boolean = true, val note: String? = null)

/** The /attach picker (chat/contextRefs.js `openPicker`): a tab per kind, a query, results. */
data class AttachPicker(val kind: String = "note", val query: String = "", val items: List<PopupItem.RefItem> = emptyList(), val loading: Boolean = false, val note: String? = null)

data class Notice(
    val text: String,
    val actionLabel: String? = null,
    val action: (() -> Unit)? = null,
    val action2Label: String? = null,
    val action2: (() -> Unit)? = null,
)

/** The `/t` template picker (vault/promptTemplates.js `openTemplatePicker`). */
data class TemplatePicker(val loading: Boolean = true, val items: List<PromptTemplate> = emptyList(), val folder: String = "Templates/Prompts", val error: String? = null)

/**
 * A command's answer that the web prints into the chat (`slashReply` `<pre>` blocks): shown as a sheet.
 * [busy]: still streaming lines in (`/probe`).
 */
data class CommandReply(val title: String, val lines: List<String>, val busy: Boolean = false)

/** The `/refine` picker ("Update which skill?", skills/actions.js:88 `pickSkill`): your own skills. */
data class SkillPick(val skills: List<Pair<String, String>>, val focus: String = "")

/** One-shot UI work the view model can't do itself. */
sealed interface ComposerEffect {
    data class Share(val title: String, val text: String) : ComposerEffect
}

data class ComposerState(
    val sessionId: String? = null,
    val field: TextFieldValue = TextFieldValue(""),
    val armed: ArmedSymbol? = null,
    val mentions: List<PickedMention> = emptyList(),
    val popup: PopupState? = null,
    val refs: List<Ref> = emptyList(),
    val pins: List<Ref> = emptyList(),
    val uploads: List<Upload> = emptyList(),
    val lookout: List<Pair<String, String>> = emptyList(),
    val loops: List<Pair<String, String>> = emptyList(),
    val grants: List<Triple<String, String, Boolean>> = emptyList(),
    val personas: List<Persona> = emptyList(),
    val personaId: String? = null,
    /** What this chat does ([ChatTypeView]), remembered per chat in [ComposerViewModel]'s [PlanMemory]. */
    val chatType: ChatTypeView = ChatTypeView(),
    val routes: List<ModelRoute> = emptyList(),
    val routesLoading: Boolean = false,
    val routesError: String? = null,
    val model: ModelPick? = null,
    val modelPicked: Boolean = false,
    val thinking: String = "",
    val toggles: ComposerStore.Toggles = ComposerStore.Toggles(true, false, true),
    val privileges: Privileges = Privileges(),
    val workspace: String = "",
    val queue: SteerQueueState = SteerQueueState(),
    val notice: Notice? = null,
    val recentMessages: List<String> = emptyList(),
    val favorites: List<String> = emptyList(),
    val modelRecents: List<String> = emptyList(),
    val inject: Triple<Boolean, String, String> = Triple(false, "", ""),
    val picker: AttachPicker? = null,
    val skills: List<SlashCommand> = emptyList(),
    /** A command asked the UI to open a sheet ("model", "persona", "workspace"). */
    val openSheet: String? = null,
    val templates: TemplatePicker? = null,
    val reply: CommandReply? = null,
    /** `/messages` is open (its rows come from the chat, [ChatCommandHost.sentMessages]). */
    val messages: Boolean = false,
    /** A Save as skill / Update skill draft from `/learn` or `/refine`, shown as its card. */
    val draft: kotlinx.serialization.json.JsonObject? = null,
    val skillPick: SkillPick? = null,
    /** A finished housekeeping run (`/chats sort`, `/tidy`) for its after-action sheet. */
    val run: dev.outis.app.feature.memory.HousekeepingRun? = null,
    /** Upload keys sent at full size instead of the vision max side (chat/fileHandler.js `_sendOriginal`). */
    val fullSize: Set<String> = emptySet(),
    /** Settings > "My uploads are trusted" (`chat_uploads_trusted`): chips offer "from outside sources" only then. */
    val uploadsTrusted: Boolean = true,
    /** Settings > Roles > Vision max side (`vision_max_image_side`, 0 = original). */
    val visionMaxSide: Int = 0,
) {
    val persona: Persona? get() = personas.firstOrNull { it.id == personaId }
    val nobody: Boolean get() = IncognitoChats.contains(sessionId)
    /** What a Nobody chat has (web chatType.js `nobodyTools`). */
    val nobodyTools: String get() = if (web) "web only" else "no tools"
    val agentMode: Boolean get() = !nobody && (persona?.agent ?: true)
    val planLocked: Boolean get() = persona?.planLocked == true
    val web: Boolean get() = if (agentMode) toggles.webAgent else toggles.webChat
    val commands: List<SlashCommand> get() = SlashCommands.builtIn + skills
    val shellOn: Boolean get() = toggles.shell && agentMode && privileges.bash
    val planState: PlanState get() = chatType.state
    /** The tool toggles that are on, as (id, label) chips: Web, Shell, Workspace. */
    val toolChips: List<Pair<String, String>> get() = listOfNotNull(
        ("web" to "Web").takeIf { web },
        ("shell" to "Shell").takeIf { shellOn },
        workspace.takeIf { it.isNotBlank() }?.let { "workspace" to "Workspace: " + it.trimEnd('/').substringAfterLast('/').ifBlank { it } },
    )
    val chips: List<Chip> get() = ChipStrip.build(
        uploads, mentions, refs, lookout, loops, pins, emptyList(),
        tools = toolChips,
        overrides = inject.first && (inject.second.isNotBlank() || inject.third.isNotBlank()),
    )
    /** Thinking can be changed for this model (the web hides its chip otherwise, index.html `#thinking-chip-wrap`). */
    val thinkingAvailable: Boolean get() = thinkingChoices.size > 1
    val thinkingLabel: String get() = thinkingChoices.firstOrNull { it.value == thinking }?.label ?: "Default"
    val thinkingChoices: List<ThinkingChoice> get() {
        val m = model ?: return listOf(ThinkingChoice("", "Default"))
        val route = routes.firstOrNull { (m.endpointId != null && it.endpointId == m.endpointId) || it.url == m.endpointUrl }
        return thinkingChoices(route?.metadata?.get(m.model))
    }
    val uploading: Boolean get() = uploads.any { !it.done && it.error == null }
}

class ComposerViewModel(private val c: AppContainer, context: Context) : ViewModel() {
    private val api = ComposerApi(c)
    private val store = ComposerStore(context)
    private val serverPrefs = ServerPrefs(c.api)
    private val _state = MutableStateFlow(ComposerState())
    val state: StateFlow<ComposerState> = _state.asStateFlow()
    private var popupJob: Job? = null
    private var draftJob: Job? = null
    private var pickerJob: Job? = null
    private var bound = false
    private val planMemory = PlanMemory()

    init {
        viewModelScope.launch {
            val t = store.toggles()
            _state.update {
                it.copy(toggles = t, workspace = store.workspace(), recentMessages = store.recentMessages(),
                    favorites = store.favorites(), modelRecents = SyncPrefShapes.recentModels(store.recents()))
            }
            pullServerPrefs()
        }
        viewModelScope.launch {
            ChatTypes.snapshots.collect { snap -> if (snap.at > typeEditedAt && !typeSaving && typeUnsaved != snap.sessionId) adoptType(snap.sessionId, snap.view) }
        }
        viewModelScope.launch { ChatTypes.changed.collect { sid -> soft { api.planState(sid) }?.let { adoptType(sid, it) } } }
        viewModelScope.launch {
            ComposerPrefill.requests.collect { (sid, text) -> pendingText = sid to text; applyPrefill() }
        }
        viewModelScope.launch {
            // Never returns (a shared flow): the reads below each get their own coroutine.
            ComposerPrefill.attachments.collect { (sid, ids) -> pendingUploads = sid to ids; applyPrefill() }
        }
        viewModelScope.launch {
            ComposerPrefill.refs.collect { (kind, id, label) ->
                if (!bound) return@collect
                ComposerPrefill.clearRefs()
                addRef(Ref(kind, id, label))
            }
        }
        viewModelScope.launch { ComposerRefs.pending.collect { if (it.isNotEmpty()) applyPrefill() } }
        viewModelScope.launch { dev.outis.app.feature.chat.list.RefusedSends.events.collect { (sid, msg) -> giveBack(sid, msg) } }
        loadServerFacts()
    }

    /** Web toggle, privileges, slash-command skills and the Chat Overrides inject: independent best-effort reads. */
    private fun loadServerFacts() {
        viewModelScope.launch { soft { api.webToggle() }?.let { (a, ch) -> _state.update { s -> s.copy(toggles = s.toggles.copy(webAgent = a, webChat = ch)) } } }
        viewModelScope.launch { soft { api.privileges() }?.let { p -> _state.update { it.copy(privileges = p) } } }
        viewModelScope.launch { soft { api.skillCatalog() }?.let { sk -> _state.update { it.copy(skills = sk) } } }
        viewModelScope.launch { soft { api.inject() }?.let { inj -> _state.update { it.copy(inject = inj) } } }
        viewModelScope.launch { soft { api.uploadSettings() }?.let { (t, side) -> _state.update { it.copy(uploadsTrusted = t, visionMaxSide = side) } } }
    }

    private var pendingText: Pair<String?, String>? = null
    private var pendingUploads: Pair<String?, List<String>>? = null

    /**
     * Applies a [ComposerPrefill] value meant for the chat this composer shows (a null session =
     * the new chat), then clears that flow's replayed value so it is applied once. A value for another chat
     * waits until [bind] switches to it.
     */
    private fun applyPrefill() {
        if (!bound) return
        val sid = st().sessionId
        ComposerRefs.take(sid).forEach { addRef(it) }
        pendingUploads?.let { (target, ids) ->
            if (target == sid) {
                pendingUploads = null
                ComposerPrefill.clearAttachments()
                val fresh = ids.filter { id -> st().uploads.none { it.id == id } }
                if (fresh.isNotEmpty()) {
                    _state.update { s -> s.copy(uploads = s.uploads + fresh.map { Upload("p$it", "Shared file", "", 0, progress = 1f, id = it) }) }
                }
            }
        }
        pendingText?.let { (target, text) ->
            if (target == sid) {
                pendingText = null
                ComposerPrefill.clearText()
                val cur = st().field.text
                val next = when {
                    text.isBlank() -> cur
                    cur.isBlank() -> text
                    cur.contains(text) -> cur
                    else -> cur.trimEnd() + "\n\n" + text
                }
                setText(next)
            }
        }
    }

    /**
     * The server prefs win over the DataStore cache (a value set on the web or another phone); a
     * key unset on the server gets this phone's value (static/js/ui/boot/prefsMirror.js does the same).
     */
    private suspend fun pullServerPrefs() {
        suspend fun pull(key: String, local: () -> JsonElement?, apply: suspend (JsonElement) -> Unit) {
            val r = try { Result.success(serverPrefs.get(key)) } catch (e: CancellationException) { throw e } catch (e: Exception) { Result.failure(e) }
            val v = r.getOrNull()
            if (v != null) attempt { apply(v) } else if (r.isSuccess) local()?.let { serverPrefs.putSoft(key, it) }
        }
        pull(ServerPrefs.TOOL_TOGGLES, { SyncPrefShapes.mergeToggles(null, st().toggles.sync()) }) { el ->
            val t = SyncPrefShapes.toggles(el, st().toggles.sync()).let { ComposerStore.Toggles(it.webAgent, it.webChat, it.shell) }
            store.setToggles(t)
            _state.update { it.copy(toggles = t) }
        }
        pull(ServerPrefs.WORKSPACE, { st().workspace.takeIf(String::isNotBlank)?.let(::JsonPrimitive) }) { el ->
            SyncPrefShapes.string(el)?.let { w -> store.setWorkspace(w); _state.update { it.copy(workspace = w.trim()) } }
        }
        pull(ServerPrefs.MODEL_FAVORITES, { st().favorites.takeIf { it.isNotEmpty() }?.let(SyncPrefShapes::stringList) }) { el ->
            SyncPrefShapes.strings(el)?.let { f -> store.setFavorites(f); _state.update { it.copy(favorites = f) } }
        }
        val rawRecents = store.recents()
        pull(ServerPrefs.MODEL_RECENTS, { rawRecents.takeIf { it.isNotEmpty() }?.let(SyncPrefShapes::stringList) }) { el ->
            SyncPrefShapes.strings(el)?.let { r -> store.setRecents(r); _state.update { it.copy(modelRecents = SyncPrefShapes.recentModels(r)) } }
        }
    }

    private fun ComposerStore.Toggles.sync() = SyncPrefShapes.Toggles(webAgent, webChat, shell)

    private suspend fun <T> soft(block: suspend () -> T): T? = try { block() } catch (e: CancellationException) { throw e } catch (e: Exception) { null }

    private fun say(text: String, actionLabel: String? = null, action: (() -> Unit)? = null) =
        _state.update { it.copy(notice = Notice(text, actionLabel, action)) }

    private val _effects = kotlinx.coroutines.flow.MutableSharedFlow<ComposerEffect>(extraBufferCapacity = 4)
    val effects: kotlinx.coroutines.flow.SharedFlow<ComposerEffect> = _effects
    private val appContext = context.applicationContext
    private val listApi = dev.outis.app.feature.chat.list.ChatListApi(c)

    fun sheetOpened() = _state.update { it.copy(openSheet = null) }

    fun dismissNotice() = _state.update { it.copy(notice = null) }

    /** Shows [text] in the composer's notice line (sheets that report back). */
    fun notify(text: String) = say(text)

    private fun errText(e: Exception): String? = when (e) {
        is SignedOutException -> null
        is ApiException -> e.message
        else -> e.userText()
    }

    private suspend fun guarded(what: String, block: suspend () -> Unit): Boolean = try {
        block(); true
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        errText(e)?.let { say("$what: $it") }
        false
    }

    // ── binding to a chat ───────────────────────────────────────────

    /** Called when the open chat changes. A new chat that just got its id keeps everything chosen for it. */
    fun bind(sessionId: String?) {
        val prev = _state.value.sessionId
        if (bound && prev == sessionId) return
        val adopting = bound && prev == null && sessionId != null
        bound = true
        if (adopting) {
            planMemory.adopt(sessionId!!)
            _state.update { it.copy(sessionId = sessionId) }
            viewModelScope.launch { store.setDraft("new", "") }
            loadChatScoped(sessionId!!)
            applyPrefill()
            return
        }
        flushDraft()
        _state.update {
            it.copy(sessionId = sessionId, field = TextFieldValue(""), armed = null, mentions = emptyList(), popup = null, refs = emptyList(),
                pins = emptyList(), uploads = emptyList(), lookout = emptyList(), loops = emptyList(), grants = emptyList(), queue = SteerQueueState(),
                model = null, modelPicked = false, thinking = "", notice = null, picker = null,
                chatType = planMemory.get(sessionId) ?: ChatTypeView())
        }
        viewModelScope.launch {
            val d = store.draft(sessionId ?: "new")
            if (d.isNotEmpty() && _state.value.sessionId == sessionId && _state.value.field.text.isEmpty()) {
                _state.update { it.copy(field = TextFieldValue(d, TextRange(d.length))) }
            }
        }
        loadPersonas(sessionId)
        loadRoute(sessionId)
        if (sessionId != null) loadChatScoped(sessionId)
        applyPrefill()
    }

    /** The persona editor changed something: re-read the picker's list (agent/personaEditor.js `_onChange`). */
    fun reloadPersonas() {
        val sid = st().sessionId
        viewModelScope.launch {
            val list = soft { api.personas(sid) } ?: return@launch
            _state.update { s -> s.copy(personas = list.personas, personaId = s.personaId?.takeIf { id -> list.personas.any { it.id == id } } ?: list.personas.firstOrNull()?.id) }
        }
    }

    /** Persona editor "Try it": re-read the list, then pick that persona here (agent/personaEditor.js `_tryIt`). */
    fun tryPersona(id: String, onAgentMode: (Boolean) -> Unit) {
        val sid = st().sessionId
        viewModelScope.launch {
            val list = soft { api.personas(sid) } ?: return@launch
            _state.update { it.copy(personas = list.personas) }
            list.personas.firstOrNull { it.id == id.removePrefix("persona:") }?.let { choosePersona(it, onAgentMode) }
        }
    }

    private fun loadPersonas(sid: String?) {
        viewModelScope.launch {
            val before = planMemory.get(sid)
            val server = async { soft { api.planState(sid.orEmpty()) } }
            val list = soft { api.personas(sid) } ?: return@launch
            val stored = server.await()
            if (_state.value.sessionId != sid && sid != null) return@launch
            val want = if (sid == null) dev.outis.app.feature.shell.ChatNav.personaOnOpen.value else null
            val pick = want ?: (list.current ?: list.default)?.removePrefix("persona:")
            val p = list.personas.firstOrNull { it.id == pick } ?: list.personas.firstOrNull()
            val plan = PlanRules.onLoad(p, PlanRules.loaded(before, planMemory.get(sid), stored), newChat = sid == null)
            if (p?.planLocked != true || plan.running) planMemory.put(sid, plan)
            _state.update {
                it.copy(personas = list.personas, personaId = p?.id, chatType = plan)
            }
        }
    }

    private fun loadRoute(sid: String?) {
        viewModelScope.launch {
            if (sid == null) {
                soft { api.defaultRoute() }?.let { m -> if (_state.value.sessionId == null && !_state.value.modelPicked) _state.update { it.copy(model = m) } }
            } else {
                soft { api.sessionRoute(sid) }?.let { (m, t) -> if (_state.value.sessionId == sid) _state.update { it.copy(model = m ?: it.model, thinking = t) } }
            }
            if (_state.value.routes.isEmpty()) loadModels(refresh = false)
        }
    }

    private fun loadChatScoped(sid: String) {
        viewModelScope.launch {
            val pins = async { soft { api.pins(sid) } }
            val look = async { soft { api.lookoutNotes(sid) } }
            val loops = async { soft { api.loops(sid) } }
            val queue = async { soft { api.queue(sid) } }
            val p = pins.await(); val l = look.await(); val lo = loops.await(); val q = queue.await()
            if (_state.value.sessionId != sid) return@launch
            _state.update { s ->
                s.copy(
                    pins = p ?: s.pins,
                    refs = if (p != null) s.refs.filterNot { r -> p.any { it.same(r) } } else s.refs,
                    lookout = l ?: s.lookout, loops = lo ?: s.loops,
                    queue = q?.let { SteerQueueState(it) } ?: s.queue,
                )
            }
        }
    }

    // ── text and triggers ───────────────────────────────────────────

    fun onField(v: TextFieldValue) {
        val old = _state.value.field
        val armed = Triggers.arm(_state.value.armed, old.text, v.text, v.selection.end)
        val mentions = Mentions.track(_state.value.mentions, old.text, v.text)
        _state.update { it.copy(field = v, armed = armed, mentions = mentions) }
        if (old.text != v.text) saveDraftSoon()
        refreshPopup()
    }

    /** The draft waiting for its debounced save: (chat key, text). */
    private var pendingDraft: Pair<String, String>? = null

    private fun saveDraftSoon() {
        val key = _state.value.sessionId ?: "new"
        draftJob?.cancel()
        if (IncognitoChats.contains(key)) return
        pendingDraft = key to _state.value.field.text
        draftJob = viewModelScope.launch {
            delay(400)
            pendingDraft = null
            store.setDraft(key, _state.value.field.text)
        }
    }

    /** Switching chats: the draft of the chat being left is saved now, not dropped with the debounce. */
    private fun flushDraft() {
        draftJob?.cancel()
        val (key, text) = pendingDraft ?: return
        pendingDraft = null
        c.appScope.launch { store.setDraft(key, text) }
    }

    override fun onCleared() {
        flushDraft()
        super.onCleared()
    }

    /** Inserts a trigger character at the caret (toolbar buttons); it arms like a typed keystroke. */
    fun insertTrigger(ch: Char) {
        val f = _state.value.field
        if (ch == '/') {
            if (f.text.isEmpty()) onField(TextFieldValue("/", TextRange(1)))
            else say("Commands start a message: clear the box to use /")
            return
        }
        val pos = f.selection.start
        val needsSpace = pos > 0 && !f.text[pos - 1].isWhitespace() && !(ch == '@' && f.text[pos - 1] in "([\"'")
        val ins = (if (needsSpace) " " else "") + ch
        val next = f.text.substring(0, pos) + ins + f.text.substring(f.selection.end)
        onField(TextFieldValue(next, TextRange(pos + ins.length)))
    }

    fun closePopup() {
        popupJob?.cancel()
        _state.update { it.copy(popup = null, armed = null) }
    }

    private fun refreshPopup() {
        val s = _state.value
        val m = Triggers.match(s.field.text, s.field.selection.start, s.field.selection.end, s.armed)
        popupJob?.cancel()
        if (m == null) {
            _state.update { it.copy(popup = null) }
            return
        }
        if (m.kind == TriggerKind.SLASH) {
            val items = SlashCommands.search(s.commands, m.query).map { PopupItem.CommandItem(it) }
            val hide = items.isEmpty() && m.query.contains(' ')
            _state.update { it.copy(popup = if (hide) null else PopupState(m, items, loading = false, note = if (items.isEmpty()) "No commands match ${m.query}" else null)) }
            return
        }
        if (m.kind == TriggerKind.AT && m.query.isEmpty()) {
            _state.update { it.copy(popup = PopupState(m, emptyList(), loading = false, note = "Type a name")) }
            return
        }
        _state.update { it.copy(popup = PopupState(m, it.popup?.takeIf { p -> p.match.kind == m.kind }?.items.orEmpty(), loading = true)) }
        popupJob = viewModelScope.launch {
            delay(120)
            val items: List<PopupItem> = try {
                when (m.kind) {
                    TriggerKind.AT -> api.entities(m.query)
                    else -> interleave(m.kind.refKinds.map { k -> async { soft { api.searchRefs(k, m.query, s.sessionId, s.workspace).first }.orEmpty() } }.map { it.await() })
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                emptyList()
            }
            val cur = _state.value.popup ?: return@launch
            if (cur.match != m) return@launch
            _state.update {
                it.copy(popup = cur.copy(items = items, loading = false, note = if (items.isEmpty()) "Nothing found for ${m.kind.symbol}${m.query}" else null))
            }
        }
    }

    /** chat/contextRefs.js `_symbolSearch`: kinds interleaved, at most 12. */
    private fun interleave(lists: List<List<PopupItem.RefItem>>): List<PopupItem> {
        val out = mutableListOf<PopupItem>()
        var i = 0
        while (out.size < 12 && lists.any { i < it.size }) {
            for (l in lists) if (i < l.size && out.size < 12) out += l[i]
            i++
        }
        return out
    }

    fun pick(item: PopupItem) {
        val s = _state.value
        val m = s.popup?.match ?: return
        popupJob?.cancel()
        when (item) {
            is PopupItem.CommandItem -> {
                val t = item.cmd.token + " "
                _state.update { it.copy(field = TextFieldValue(t, TextRange(t.length)), popup = null) }
            }
            is PopupItem.EntityItem -> {
                val (text, caret, pm) = Triggers.insertMention(s.field.text, m, item.name)
                val mentions = Mentions.track(s.mentions, s.field.text, text) + pm.copy(id = item.id)
                _state.update { it.copy(field = TextFieldValue(text, TextRange(caret)), mentions = mentions, popup = null) }
            }
            is PopupItem.RefItem -> {
                val (text, caret) = Triggers.removeTyped(s.field.text, m)
                _state.update { it.copy(field = TextFieldValue(text, TextRange(caret)), popup = null, armed = null, mentions = Mentions.track(it.mentions, s.field.text, text)) }
                addRef(item.ref)
            }
        }
        saveDraftSoon()
    }

    fun addRef(ref: Ref): Boolean {
        val s = _state.value
        val next = ChipStrip.addRef(s.refs, s.pins, ref)
        if (next == null) {
            if (!ChipStrip.canAdd(s.refs, s.pins)) say("At most ${ChipStrip.MAX_REFS} attached items")
            return false
        }
        _state.update { it.copy(refs = next) }
        return true
    }

    // ── /attach picker ──────────────────────────────────────────────

    fun openPicker(kind: String = "note", query: String = "") {
        _state.update { it.copy(picker = AttachPicker(kind = Triggers.kindOf(kind).ifEmpty { "note" }, query = query)) }
        searchPicker()
    }

    fun closePicker() = _state.update { it.copy(picker = null) }

    fun pickerKind(kind: String) { _state.update { it.copy(picker = it.picker?.copy(kind = kind, query = "", items = emptyList(), note = null)) }; searchPicker() }
    fun pickerQuery(q: String) { _state.update { it.copy(picker = it.picker?.copy(query = q)) }; searchPicker() }

    private fun searchPicker() {
        val p = _state.value.picker ?: return
        pickerJob?.cancel()
        if (p.kind == "url") return
        pickerJob = viewModelScope.launch {
            delay(150)
            _state.update { it.copy(picker = it.picker?.copy(loading = true)) }
            val s = _state.value
            try {
                val (items, ws) = api.searchRefs(p.kind, p.query.trim(), s.sessionId, s.workspace)
                val note = if (p.kind == "file") (ws?.let { "In $it" } ?: "No workspace set for this chat.") else null
                _state.update { it.copy(picker = it.picker?.takeIf { x -> x.kind == p.kind }?.copy(items = items, loading = false, note = note)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val msg = if (e is ApiException && e.status == 403) "Files need an admin account." else "Search failed."
                _state.update { it.copy(picker = it.picker?.copy(items = emptyList(), loading = false, note = msg)) }
            }
        }
    }

    /** Toggles a picker row on or off the next message (chat/contextRefs.js `toggle`). */
    fun togglePicked(ref: Ref) {
        val s = _state.value
        when {
            s.pins.any { it.same(ref) } -> unpin(ref, keep = false)
            s.refs.any { it.same(ref) } -> _state.update { it.copy(refs = it.refs.filterNot { r -> r.same(ref) }) }
            else -> addRef(ref)
        }
    }

    /** chat/contextRefs.js `addUrl`. */
    fun addUrl(url: String): Boolean {
        val u = url.trim()
        if (!Regex("""^https?://\S+$""", RegexOption.IGNORE_CASE).matches(u)) {
            _state.update { it.copy(picker = it.picker?.copy(note = "Enter a full http(s) address.")) }
            return false
        }
        val ok = addRef(Ref("url", u, u.replace(Regex("^https?://", RegexOption.IGNORE_CASE), "").take(80)))
        if (ok) _state.update { it.copy(picker = it.picker?.copy(query = "", note = "Added.")) }
        return ok
    }

    // ── chips ───────────────────────────────────────────────────────

    fun removeChip(chip: Chip) {
        val s = _state.value
        val sid = s.sessionId
        when (chip.kind) {
            ChipKind.UPLOAD, ChipKind.IMAGE -> cancelUpload(chip.itemId)
            ChipKind.ENTITY -> {
                val m = s.mentions.firstOrNull { "mention:${it.start}" == chip.itemId } ?: return
                val t = s.field.text
                if (m.end <= t.length && t.substring(m.start, m.end) == "@${m.name}") {
                    val next = t.removeRange(m.start, m.start + 1)
                    _state.update { it.copy(field = TextFieldValue(next, TextRange(minOf(it.field.selection.end, next.length))), mentions = Mentions.track(it.mentions - m, t, next)) }
                } else {
                    _state.update { it.copy(mentions = it.mentions - m) }
                }
            }
            ChipKind.REF, ChipKind.URL -> chip.ref?.let { r -> _state.update { it.copy(refs = it.refs.filterNot { x -> x.same(r) }) } }
            ChipKind.PIN -> chip.ref?.let { unpin(it, keep = false) }
            ChipKind.LOOKOUT -> if (sid != null) viewModelScope.launch {
                if (guarded("Could not remove the note") { api.removeLookoutNote(sid, chip.itemId) }) _state.update { it.copy(lookout = it.lookout.filterNot { n -> n.first == chip.itemId }) }
            }
            ChipKind.LOOP -> if (sid != null) viewModelScope.launch {
                if (guarded("Could not cancel") { api.cancelLoop(sid, chip.itemId) }) {
                    _state.update { it.copy(loops = it.loops.filterNot { n -> n.first == chip.itemId }) }
                    say("Wakeup cancelled", "Undo") { viewModelScope.launch { guarded("Undo failed") { api.restoreLoop(sid, chip.itemId) }; loadChatScoped(sid) } }
                }
            }
            ChipKind.GRANT -> if (sid != null) viewModelScope.launch {
                var token: String? = null
                if (guarded("Could not remove the tool") { token = api.removeGrant(sid, chip.itemId) }) {
                    _state.update { it.copy(grants = it.grants.filterNot { g -> g.first == chip.itemId }) }
                    token?.let { t -> say("${chip.label} removed from this chat", "Undo") { viewModelScope.launch { guarded("Undo failed") { api.restoreGrant(sid, t) }; loadChatScoped(sid) } } }
                }
            }
            ChipKind.TOOL -> when (chip.itemId) {
                "web" -> if (s.web) toggleWeb()
                "shell" -> if (s.shellOn) toggleShell()
                "workspace" -> clearWorkspace()
            }
            ChipKind.OVERRIDES -> saveInject(false, s.inject.second, s.inject.third)
            ChipKind.OTHER -> Unit
        }
    }

    /** Pins a one-shot ref to the chat (chat/contextRefs.js `pinRef`). */
    fun pin(ref: Ref) {
        val sid = _state.value.sessionId ?: run { say("Pins belong to a chat: send a message first."); return }
        val before = _state.value.pins
        if (before.any { it.same(ref) }) return
        viewModelScope.launch {
            var saved: List<Ref>? = null
            if (guarded("Could not save the pin") { saved = api.savePins(sid, before + ref) }) {
                _state.update { it.copy(pins = saved ?: (before + ref), refs = it.refs.filterNot { r -> r.same(ref) }) }
            }
        }
    }

    /** Unpins; with [keep] it stays attached to the next message. */
    fun unpin(ref: Ref, keep: Boolean) {
        val sid = _state.value.sessionId ?: return
        val next = _state.value.pins.filterNot { it.same(ref) }
        viewModelScope.launch {
            var saved: List<Ref>? = null
            if (guarded("Could not save the pin") { saved = api.savePins(sid, next) }) {
                _state.update { it.copy(pins = saved ?: next) }
                if (keep) addRef(ref)
            }
        }
    }

    // ── persona / plan / tools / model ──────────────────────────────

    fun choosePersona(p: Persona, onAgentMode: (Boolean) -> Unit) {
        val s = _state.value
        if (p.id == s.personaId) return
        val prevId = s.personaId
        val planNow = if (s.chatType.running) s.planState else PlanRules.onPick(s.persona, p, s.planState)
        _state.update { it.copy(personaId = p.id) }
        if (planNow != s.planState) putType(s.chatType.copy(state = planNow))
        onAgentMode(p.agent)
        val hint = if (s.planState != PlanState.PLAN && planNow == PlanState.PLAN) "${p.name} plans first" else null
        val sid = s.sessionId ?: run { hint?.let { say(it) }; return }
        viewModelScope.launch {
            var marker: String? = null
            if (guarded("Persona switch failed") { marker = api.switchPersona(sid, p.id) }) {
                val m = marker
                say(listOfNotNull("Now ${p.name}", hint).joinToString(" · "), if (m != null) "Undo" else null, m?.let {
                    {
                        viewModelScope.launch {
                            if (guarded("Undo failed") { api.undoSwitch(sid, it) }) {
                                _state.update { st -> st.copy(personaId = prevId) }
                                st().persona?.let { pp -> onAgentMode(pp.agent) }
                            }
                        }
                    }
                })
            } else {
                _state.update { it.copy(personaId = prevId) }
                st().persona?.let { onAgentMode(it.agent) }
            }
        }
    }

    private fun st() = _state.value

    /** When the user last changed the type here (elapsed ms), whether that change is on its way, and the chat whose change the server missed. */
    private var typeEditedAt = 0L
    private var typeSaving = false
    private var typeUnsaved: String? = null

    private fun adoptType(sid: String, v: ChatTypeView) {
        val shown = if (st().sessionId == sid) PlanRules.onLoad(st().persona, v, newChat = false) else v
        planMemory.put(sid, v)
        _state.update { if (it.sessionId == sid) it.copy(chatType = shown) else it }
    }

    /** Why the type can't become [to] here, or null. */
    private fun typeBlocked(to: PlanState?): String? {
        val s = st()
        return when {
            s.chatType.running -> "A goal is running here; Stop ends it"
            to != null && IncognitoChats.contains(s.sessionId) && PlanRules.privateRefusal(to) != null -> PlanRules.privateRefusal(to)
            s.planLocked && to != PlanState.PLAN -> "${s.persona?.name ?: "This persona"} always plans first."
            !s.privileges.agent && (to == PlanState.PLAN || to == PlanState.GOAL) -> "${to.label} needs the agent, which this account can't use."
            !s.privileges.research && to == PlanState.RESEARCH -> "Research is switched off for this account."
            else -> null
        }
    }

    /** The composer swipe: the next type. */
    fun stepType(back: Boolean = false) {
        if (IncognitoChats.contains(st().sessionId)) { say(PlanRules.privateRefusal(PlanState.ASK)!!); return }
        val list = PlanRules.types(st().privileges.research)
        var next = PlanRules.next(st().planState, st().privileges.research, back)
        repeat(list.size) { if (typeBlocked(next) != null && !st().chatType.running && !st().planLocked) next = PlanRules.next(next, st().privileges.research, back) }
        if (setType(next)) say("${next.label}: ${next.about}")
    }

    /** Picks what this chat does; [approval]: who approves its plans. A running goal stays: only Stop ends it. */
    fun setType(to: PlanState, approval: String? = null): Boolean {
        typeBlocked(to)?.let { say(it); return false }
        val now = st().chatType
        putType(now.copy(state = to, approval = approval ?: now.approval, approvalSet = now.approvalSet || approval != null), approval)
        return true
    }

    /** The user's change: shown at once, kept per chat, and for an existing chat saved (a missed save goes with the next send). */
    private fun putType(v: ChatTypeView, approval: String? = null) {
        val sid = st().sessionId
        _state.update { it.copy(chatType = v) }
        planMemory.put(sid, v)
        val at = maxOf(android.os.SystemClock.elapsedRealtime(), typeEditedAt + 1)
        typeEditedAt = at
        if (sid == null) return
        typeSaving = true
        typeUnsaved = null
        viewModelScope.launch {
            val saved = soft { api.setPlanState(sid, v.state, approval) }
            if (at != typeEditedAt) return@launch
            typeSaving = false
            if (saved != null) adoptType(sid, saved) else typeUnsaved = sid
        }
    }

    /** Pause / Continue / Stop of the running goal, the Goal tab's own calls. */
    fun goalAction(what: String) {
        val sid = st().sessionId ?: return
        val d = dev.outis.app.feature.chat.drawer.DrawerApi(c.api)
        viewModelScope.launch {
            when (what) {
                "pause" -> if (guarded("Not paused") { d.pauseGoal(sid) }) say("Goal paused: the answer being written still ends, its helpers hold")
                "resume" -> if (guarded("Could not continue") { d.resumeChat(sid) }) say("The goal goes on")
                "stop" -> if (guarded("Could not stop the goal") { d.stopGoal(sid) }) say("Goal stopped")
            }
            ChatTypes.changed.tryEmit(sid)
        }
    }

    fun toggleWeb() {
        val s = st()
        val t = if (s.agentMode) s.toggles.copy(webAgent = !s.toggles.webAgent) else s.toggles.copy(webChat = !s.toggles.webChat)
        saveToggles(t)
        viewModelScope.launch { soft { api.saveWebToggle(t.webAgent, t.webChat) } }
    }

    fun toggleShell() {
        val s = st()
        if (!s.privileges.bash) { say("Shell is switched off for this account."); return }
        if (!s.agentMode) { say(if (s.nobody) "Not in a Nobody chat: only Web." else "Shell is an agent tool; pick an agent persona."); return }
        saveToggles(s.toggles.copy(shell = !s.toggles.shell))
    }

    private fun saveToggles(t: ComposerStore.Toggles) {
        _state.update { it.copy(toggles = t) }
        viewModelScope.launch {
            store.setToggles(t)
            val server = soft { serverPrefs.get(ServerPrefs.TOOL_TOGGLES, maxAgeMs = 0) }
            serverPrefs.putSoft(ServerPrefs.TOOL_TOGGLES, SyncPrefShapes.mergeToggles(server, t.sync()))
        }
    }

    private fun storeWorkspace(path: String) {
        _state.update { it.copy(workspace = path.trim()) }
        viewModelScope.launch {
            store.setWorkspace(path)
            serverPrefs.putSoft(ServerPrefs.WORKSPACE, path.trim().takeIf(String::isNotEmpty)?.let(::JsonPrimitive))
        }
    }

    fun clearWorkspace() {
        storeWorkspace("")
        say("Workspace cleared.")
    }

    /**
     * Vets [path] on the server first and saves the canonical path (static/js/workspace/index.js:75-88
     * `vetAndSetWorkspace`); a refused path is not saved. Calls [onDone] with the result.
     */
    fun setWorkspace(path: String, onDone: (Boolean) -> Unit = {}) {
        val p = path.trim()
        if (p.isEmpty()) { clearWorkspace(); onDone(true); return }
        viewModelScope.launch {
            val resolved = try {
                api.vetWorkspace(p)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is ApiException && e.status == 403) say("Choosing a workspace needs an admin account.") else errText(e)?.let { say("Workspace: $it") }
                onDone(false)
                return@launch
            }
            if (resolved == null) {
                say("Not a usable workspace folder on the server: $p")
                onDone(false)
            } else {
                storeWorkspace(resolved)
                say("Workspace set: $resolved")
                onDone(true)
            }
        }
    }

    /** One folder of the workspace browser (`/api/workspace/browse`). */
    suspend fun browseWorkspace(path: String?): Result<FolderListing> = try {
        Result.success(api.browseWorkspace(path))
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        Result.failure(if (e is ApiException && e.status == 403) IllegalStateException("Browsing folders needs an admin account.") else e)
    }

    fun loadModels(refresh: Boolean) {
        _state.update { it.copy(routesLoading = true, routesError = null) }
        viewModelScope.launch {
            try {
                val r = api.models(refresh)
                _state.update { it.copy(routes = r, routesLoading = false) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { it.copy(routesLoading = false, routesError = errText(e) ?: "Could not load models") }
            }
        }
    }

    fun pickModel(route: ModelRoute, model: String) {
        val pick = ModelPick(model, route.url, route.endpointId, route.endpointName)
        _state.update { it.copy(model = pick, modelPicked = true, thinking = "") }
        viewModelScope.launch {
            val raw = SyncPrefShapes.pushRecent(store.recents(), route.endpointId ?: route.url, model)
            store.setRecents(raw)
            _state.update { it.copy(modelRecents = SyncPrefShapes.recentModels(raw)) }
            serverPrefs.putSoft(ServerPrefs.MODEL_RECENTS, SyncPrefShapes.stringList(raw))
            val sid = st().sessionId ?: return@launch
            guarded("Model not saved") { api.setSessionModel(sid, pick) }
        }
    }

    fun toggleFavorite(model: String) {
        val cur = st().favorites
        val next = if (model in cur) cur - model else cur + model
        _state.update { it.copy(favorites = next) }
        viewModelScope.launch {
            store.setFavorites(next)
            serverPrefs.putSoft(ServerPrefs.MODEL_FAVORITES, SyncPrefShapes.stringList(next))
        }
    }

    fun setThinking(v: String) {
        _state.update { it.copy(thinking = v) }
        val sid = st().sessionId ?: return
        viewModelScope.launch { guarded("Thinking not saved") { api.setThinking(sid, v) } }
    }

    fun saveInject(enabled: Boolean, prefix: String, suffix: String) {
        viewModelScope.launch {
            if (guarded("Overrides not saved") { api.saveInject(enabled, prefix, suffix) }) {
                _state.update { it.copy(inject = Triple(enabled, prefix, suffix)) }
                say("Chat Overrides saved")
            }
        }
    }

    // ── uploads ─────────────────────────────────────────────────────

    private val uploadJobs = mutableMapOf<String, Job>()

    /**
     * Uploads a picked file at once (`POST /api/upload`), with progress on its chip. [source] is the
     * content URI, kept so an image can be cropped and sent again. At most [UploadRules.MAX_FILES].
     */
    fun addUpload(name: String, mime: String, size: Long, source: String? = null, longest: Int? = null, read: suspend () -> ByteArray) {
        UploadRules.check(name, size)?.let { say(it); return }
        if (st().uploads.size >= UploadRules.MAX_FILES) { say("At most ${UploadRules.MAX_FILES} files per message."); return }
        val key = "u" + System.nanoTime()
        _state.update { it.copy(uploads = it.uploads + Upload(key, name, mime, size, source = source, longest = longest)) }
        startUpload(key, name, mime, read)
    }

    /** The Full size toggle shows on a photo longer than the vision cap (chat/fileHandler.js:106 `_addSizeToggle`). */
    fun canSendFull(u: Upload): Boolean = u.isImage && st().visionMaxSide > 0 && (u.longest ?: 0) > st().visionMaxSide

    fun toggleFull(key: String) = _state.update { it.copy(fullSize = if (key in it.fullSize) it.fullSize - key else it.fullSize + key) }

    /**
     * "From outside sources" on a chip (chat/fileHandler.js:72 `_addOutsideToggle`). The flag is an upload field, and the
     * phone uploads at pick time, so the file goes up again with the new mark; the server keeps a stricter earlier mark.
     */
    fun toggleOutside(key: String) {
        val u = st().uploads.firstOrNull { it.key == key } ?: return
        val src = u.source ?: run { say("This file can't be uploaded again; remove it and attach it once more."); return }
        val next = !u.outside
        uploadJobs.remove(key)?.cancel()
        _state.update { s -> s.copy(uploads = s.uploads.map { if (it.key == key) it.copy(outside = next, progress = 0f, id = null, error = null) else it }) }
        startUpload(key, u.name, u.mime) {
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { appContext.contentResolver.openInputStream(android.net.Uri.parse(src))?.use { it.readBytes() } ?: ByteArray(0) }
        }
        if (next) say("From outside sources: untrusted until you mark it in Trust.")
    }

    private fun startUpload(key: String, name: String, mime: String, read: suspend () -> ByteArray) {
        uploadJobs[key] = viewModelScope.launch {
            try {
                val bytes = read()
                UploadRules.check(name, bytes.size.toLong())?.let { msg ->
                    _state.update { it.copy(uploads = it.uploads.filterNot { u -> u.key == key }) }
                    say(msg)
                    return@launch
                }
                val outside = st().uploads.firstOrNull { it.key == key }?.outside == true
                val id = api.upload(st().sessionId, name, mime, bytes, outside) { p ->
                    _state.update { s -> s.copy(uploads = s.uploads.map { if (it.key == key) it.copy(progress = p) else it }) }
                }
                _state.update { s -> s.copy(uploads = s.uploads.map { if (it.key == key) it.copy(id = id, progress = 1f, error = null) else it }) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { s -> s.copy(uploads = s.uploads.map { if (it.key == key) it.copy(error = errText(e) ?: "failed") else it }) }
            } finally {
                uploadJobs.remove(key)
            }
        }
    }

    /** × on an upload chip: stops a running upload (chat/fileHandler.js `cancelUpload`) and drops the file. */
    fun cancelUpload(key: String) {
        val running = uploadJobs.remove(key)
        running?.cancel()
        _state.update { it.copy(uploads = it.uploads.filterNot { u -> u.key == key }) }
        if (running != null) say("Upload cancelled")
    }

    /** The cropper's result replaces an image upload: the old one is dropped, the edited bytes upload again. */
    fun replaceUpload(key: String, name: String, mime: String, bytes: ByteArray) {
        uploadJobs.remove(key)?.cancel()
        _state.update { s -> s.copy(uploads = s.uploads.map { if (it.key == key) it.copy(name = name, mime = mime, size = bytes.size.toLong(), progress = 0f, id = null, error = null) else it }) }
        startUpload(key, name, mime) { bytes }
    }

    // ── voice ───────────────────────────────────────────────────────

    /** STT on, server engine present, account's engine choice (speech/engines.js). */
    suspend fun speechSetup() = api.speechSetup()

    /** Server STT; false when the server has none (503), so the caller attaches the audio. Every failure says why. */
    suspend fun transcribe(fileName: String, mime: String, bytes: ByteArray): Boolean {
        return try {
            val heard = api.transcribe(fileName, mime, bytes).trim()
            if (heard.isEmpty()) say("Voice: no speech heard in the recording") else appendText(heard)
            true
        } catch (e: CancellationException) {
            throw e
        } catch (e: ApiException) {
            if (e.status == 503) false
            else { say("Voice: " + dev.outis.app.feature.chat.sttErrorText(e.status, dev.outis.app.feature.chat.speechErrorCode(e.body), e.message)); true }
        } catch (e: Exception) {
            errText(e)?.let { say("Voice: $it") }
            true
        }
    }

    fun appendText(t: String) {
        val add = t.trim()
        if (add.isEmpty()) return
        val cur = st().field.text
        val next = if (cur.isBlank()) add else cur.trimEnd() + " " + add
        onField(TextFieldValue(next, TextRange(next.length)))
    }

    fun useRecent(t: String) = onField(TextFieldValue(t, TextRange(t.length)))

    // ── queue ───────────────────────────────────────────────────────

    fun editQueued(item: SteerItem, text: String) {
        val sid = st().sessionId ?: return
        viewModelScope.launch {
            try {
                api.editQueued(sid, item.id, text)?.let { i -> _state.update { it.copy(queue = it.queue.edited(i)) } }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is ApiException && e.status == 409) refreshQueue(sid) else errText(e)?.let { say("Could not edit the queued message: $it") }
            }
        }
    }

    fun removeQueued(item: SteerItem) {
        val sid = st().sessionId ?: return
        viewModelScope.launch {
            try {
                api.removeQueued(sid, item.id)
                _state.update { it.copy(queue = it.queue.removed(item.id)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is ApiException && e.status == 409) refreshQueue(sid) else errText(e)?.let { say("Could not remove: $it") }
            }
        }
    }

    private suspend fun refreshQueue(sid: String) {
        soft { api.queue(sid) }?.let { q -> if (st().sessionId == sid) _state.update { it.copy(queue = it.queue.replaced(q)) } }
    }

    /** The turn ended: what is still queued goes as the next message, unless a card waits (chat/index.js:1838-1871). */
    fun onTurnEnded(cardPending: Boolean, trySend: (TurnRequest) -> Boolean) {
        val sid = st().sessionId ?: return
        viewModelScope.launch {
            delay(180)
            refreshQueue(sid)
            when (st().queue.drainAction(cardPending)) {
                DrainAction.NOTHING, DrainAction.HOLD -> Unit
                DrainAction.TO_COMPOSER -> returnQueuedToComposer(sid)
                DrainAction.SEND -> {
                    val claimed = soft { api.claim(sid) }.orEmpty()
                    _state.update { it.copy(queue = SteerQueueState()) }
                    val left = SteerQueueState.drainSend(claimed) { text -> st().sessionId == sid && trySend(buildRequest(text, withChips = false)) }
                    if (left.isNotEmpty()) {
                        // Not sent (a turn already runs, chat changed): back in its queue, never dropped
                        val lost = left.filter { item -> soft { api.enqueue(sid, item.text) } == null }
                        refreshQueue(sid)
                        if (lost.isNotEmpty() && st().sessionId == sid) {
                            val next = SteerQueueState.intoComposer(lost, st().field.text)
                            onField(TextFieldValue(next, TextRange(next.length)))
                        }
                        say("The next queued message was not sent; it is back in the queue.")
                    }
                }
            }
            loadChatScoped(sid)
        }
    }

    /** Stop: the queued texts are not sent; they go back into the box (chat/index.js:1725-1745). */
    fun onStopped() {
        val sid = st().sessionId ?: return
        viewModelScope.launch { returnQueuedToComposer(sid) }
    }

    private suspend fun returnQueuedToComposer(sid: String) {
        val claimed = soft { api.claim(sid) }.orEmpty()
        _state.update { it.copy(queue = SteerQueueState()) }
        if (claimed.isEmpty()) return
        val next = SteerQueueState.intoComposer(claimed, st().field.text)
        onField(TextFieldValue(next, TextRange(next.length)))
    }

    // ── send ────────────────────────────────────────────────────────

    /**
     * The send button. While a turn runs, text goes to the server queue. Otherwise a known slash
     * command runs (natively, a screen, or "Open in web"); an unknown `/word` asks first; anything else is a turn.
     * [host] gives the chat-level commands (`/retry`, `/undo`, ...) the open chat.
     */
    fun submit(
        running: Boolean,
        onSend: (TurnRequest) -> Unit,
        onOpenFeature: ((String, String?) -> Unit)?,
        onOpenWeb: () -> Unit,
        host: ChatCommandHost? = null,
    ) {
        val s = st()
        val text = s.field.text.trim()
        if (running) {
            if (text.isEmpty()) return
            if (s.uploads.isNotEmpty()) { say("Finish the current response before queueing messages with attachments."); return }
            val sid = s.sessionId ?: return
            // A command is never for the agent: it runs now, or stays in the box
            val hit = if (text.startsWith("/") && s.mentions.isEmpty()) SlashCommands.resolve(s.commands, text) else null
            if (hit != null) {
                val sends = hit.first.action is SlashAction.Skill || (hit.first.action as? SlashAction.Native)?.what in SENDING_COMMANDS
                if (sends) say("An answer is still running; stop it first.") else runCommand(hit.first, hit.second, onSend, onOpenFeature, onOpenWeb, host)
                return
            }
            clearText()
            viewModelScope.launch {
                try {
                    api.enqueue(sid, text)?.let { i -> _state.update { it.copy(queue = it.queue.added(i)) } }
                    val n = st().queue.chips.size
                    say(if (n <= 1) "Queued: the agent gets it at its next step" else "$n messages queued")
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    // Not queued: the text goes back into the box so nothing is lost.
                    val next = SteerQueueState.intoComposer(listOf(SteerItem("x", text)), st().field.text)
                    onField(TextFieldValue(next, TextRange(next.length)))
                    errText(e)?.let { say("Could not queue the message: $it") }
                }
            }
            return
        }
        if (text.isEmpty() && s.uploads.isEmpty()) return
        if (s.uploading) { say("Wait for the uploads to finish."); return }
        if (s.uploads.any { it.error != null }) { say("Remove the failed upload first."); return }
        if (text.startsWith("/") && s.mentions.isEmpty()) {
            SlashCommands.helpFor(s.commands, text)?.let { lines -> clearText(); reply(text.substringBefore(' '), lines); return }
            val hit = SlashCommands.resolve(s.commands, text)
            if (hit != null) {
                runCommand(hit.first, hit.second, onSend, onOpenFeature, onOpenWeb, host)
                return
            }
            if (SlashCommands.looksLikeCommand(text)) {
                val token = text.substringBefore(' ')
                val near = SlashCommands.suggestions(s.commands, token)
                _state.update {
                    it.copy(notice = if (near.isNotEmpty()) {
                        Notice("Unknown command \"$token\". Did you mean: ${near.joinToString(", ")}?", near.first(), { setText(near.first() + " " + text.substringAfter(' ', "")); refreshPopup() }, "Send as message") { send(onSend) }
                    } else Notice("Unknown command $token", "Open in web", onOpenWeb, "Send as message") { send(onSend) })
                }
                return
            }
        }
        send(onSend)
    }

    private fun openFeature(key: String, arg: String?, onOpenFeature: ((String, String?) -> Unit)?, token: String, onOpenWeb: () -> Unit) {
        if (onOpenFeature != null) onOpenFeature(key, arg) else say("$token opens in the web app", "Open in web", onOpenWeb)
    }

    private fun needChat(host: ChatCommandHost?, token: String): ChatCommandHost? {
        if (host == null || st().sessionId == null) { say("$token needs an open chat."); return null }
        return host
    }

    private fun runCommand(
        cmd: SlashCommand,
        arg: String,
        onSend: (TurnRequest) -> Unit,
        onOpenFeature: ((String, String?) -> Unit)?,
        onOpenWeb: () -> Unit,
        host: ChatCommandHost?,
    ) {
        val sid = st().sessionId
        when (val a = cmd.action) {
            is SlashAction.Native -> when (a.what) {
                NativeCmd.ATTACH -> {
                    val (kind, q) = Triggers.parseAttach("/attach $arg") ?: ("note" to "")
                    clearText(); openPicker(kind, q)
                }
                NativeCmd.PLAN, NativeCmd.ASK, NativeCmd.GOAL, NativeCmd.RESEARCH -> {
                    val (type, request) = when (a.what) {
                        NativeCmd.ASK -> PlanState.ASK to arg.trim()
                        NativeCmd.GOAL -> PlanState.GOAL to arg.trim()
                        NativeCmd.RESEARCH -> PlanState.RESEARCH to arg.trim()
                        else -> PlanRules.parseArg(arg)
                    }
                    if (!setType(type)) return
                    if (request.isEmpty()) { clearText(); say(PlanRules.said(type)) }
                    else { setText(request); send(onSend) }
                }
                NativeCmd.SEARCH -> {
                    if (arg.isEmpty()) { say("Usage: /search query"); return }
                    if (!st().web) toggleWeb()
                    setText(arg); send(onSend)
                }
                NativeCmd.TOGGLE_WEB -> { clearText(); if (wants(arg, st().web)) toggleWeb(); say("Web: " + onOff(st().web)) }
                NativeCmd.TOGGLE_SHELL -> { clearText(); val b = st().shellOn; if (wants(arg, b)) toggleShell(); if (st().shellOn != b || !wants(arg, b)) say("Bash: " + onOff(st().shellOn)) }
                NativeCmd.TOGGLE_SHOW -> {
                    clearText()
                    val x = st()
                    say("Toggles: web ${onOff(x.web)} · bash ${onOff(x.shellOn)}")
                }
                NativeCmd.MODEL -> {
                    clearText()
                    val sub = arg.substringBefore(' ').lowercase()
                    if (sub == "list" || sub == "ls") listModels()
                    else {
                        val m = st().model
                        reply("Model", listOf("Current model: ${m?.model ?: "None selected"}", if (m != null) "Endpoint: ${m.endpointName ?: m.endpointUrl}" else "Endpoint: not available", "", "Usage: /model list to show all available models"))
                    }
                }
                NativeCmd.MODELS -> { clearText(); listModels() }
                NativeCmd.WORKSPACE -> {
                    clearText()
                    when (val w = SlashCommands.workspaceArg(arg)) {
                        SlashCommands.WorkspaceArg.Show -> say(st().workspace.ifBlank { null }?.let { "Workspace: $it" } ?: "No workspace set. Use /workspace <path> or /workspace pick.")
                        SlashCommands.WorkspaceArg.Clear -> clearWorkspace()
                        SlashCommands.WorkspaceArg.Pick -> _state.update { it.copy(openSheet = "workspace") }
                        SlashCommands.WorkspaceArg.Usage -> say("Usage: /workspace <path>")
                        is SlashCommands.WorkspaceArg.Set -> setWorkspace(w.path)
                    }
                }
                NativeCmd.NEW_CHAT -> { clearText(); if (arg.isEmpty()) ChatNav.open(null) else newNamedChat(arg) }
                NativeCmd.DAILY -> {
                    clearText()
                    val day = arg.takeIf { Regex("""\d{4}-\d{2}-\d{2}""").matches(it) }
                    openFeature("notes", "daily" + (day?.let { ":$it" } ?: ""), onOpenFeature, cmd.token, onOpenWeb)
                }
                NativeCmd.HELP -> setText("/").also { refreshPopup() }
                NativeCmd.OPEN_LIST -> setText("/open ").also { refreshPopup() }
                NativeCmd.RELOAD_SKILLS -> {
                    clearText()
                    viewModelScope.launch {
                        var sk: List<SlashCommand> = emptyList()
                        if (guarded("Could not reload skills") { sk = api.skillCatalog() }) {
                            _state.update { it.copy(skills = sk) }
                            say("Reloaded skills. ${sk.size} skill command${if (sk.size == 1) "" else "s"} available.")
                        }
                    }
                }
                NativeCmd.TODO -> runTodo(arg, onOpenFeature, cmd.token, onOpenWeb)
                NativeCmd.NOTE -> {
                    if (arg.isEmpty()) { say("Usage: /note Your text here"); return }
                    val (title, body) = QuickShape.of(arg)
                    clearText()
                    viewModelScope.launch { if (guarded("Failed to save the page") { api.addPage(title, body) }) say("Added to the wiki Inbox: $title") }
                }
                NativeCmd.MEMORY_ADD -> {
                    if (arg.isEmpty()) { say("Usage: /memory add Your text here"); return }
                    clearText()
                    viewModelScope.launch {
                        var dup = false
                        if (guarded("Failed to add memory") { dup = api.addMemory(arg) }) say(if (dup) "That memory is already saved" else "Memory added: $arg")
                    }
                }
                NativeCmd.TEMPLATE -> {
                    clearText()
                    val words = arg.split(Regex("""\s+""")).filter { it.isNotEmpty() }
                    if (words.isEmpty()) openTemplates() else useTemplate(words[0], words.drop(1).joinToString(" "))
                }
                NativeCmd.THEME -> {
                    clearText()
                    val words = arg.split(Regex("""\s+""")).filter { it.isNotEmpty() }
                    when {
                        words.isEmpty() -> openFeature("theme", null, onOpenFeature, cmd.token, onOpenWeb)
                        words[0].equals("save", true) && words.size > 1 -> saveTheme(words.drop(1).joinToString(" "))
                        words[0].lowercase() in setOf("delete", "del", "rm", "remove") ->
                            if (words.size < 2) say("Usage: /theme delete <name> or /theme delete all") else deleteThemes(words[1])
                        else -> applyTheme(arg)
                    }
                }
                NativeCmd.RETRY -> {
                    val h = needChat(host, cmd.token) ?: return
                    if (h.running) { say("An answer is still running; stop it first."); return }
                    clearText()
                    if (!h.retry()) say("Nothing to retry yet.")
                }
                NativeCmd.UNDO -> {
                    val h = needChat(host, cmd.token) ?: return
                    if (h.running) { say("An answer is still running; stop it first."); return }
                    clearText()
                    val back = h.undo()
                    if (back == null) say("Nothing to undo.") else setText(back)
                }
                NativeCmd.COMPACT -> { val h = needChat(host, cmd.token) ?: return; clearText(); h.compact() }
                NativeCmd.LOOKOUT -> {
                    val chat = sid ?: run { say("No active chat"); return }
                    clearText()
                    val inc = IncognitoChats.contains(chat)
                    viewModelScope.launch {
                        if (arg.isEmpty()) {
                            var out: kotlinx.serialization.json.JsonObject? = null
                            if (guarded("Lookout") { out = api.lookoutRun(chat, inc) }) {
                                val started = out?.bool("started") ?: true
                                say(if (started) "The Lookout is reviewing this chat; its notes show in the Lookout tab." else "The Lookout did not start: ${out?.str("reason") ?: "nothing new to review"}")
                            }
                        } else if (guarded("Lookout") { api.lookoutAsk(chat, arg, inc) }) {
                            say("Asked the Lookout; its answer shows in the Lookout tab.")
                        }
                    }
                }
                NativeCmd.CHAT_RENAME -> {
                    if (arg.isEmpty()) { say("Usage: /chats rename New Name"); return }
                    val h = needChat(host, cmd.token) ?: return
                    clearText(); h.rename(arg); say("Renamed to \"$arg\"")
                }
                NativeCmd.CHAT_DELETE -> deleteChats(arg, host, cmd.token)
                NativeCmd.CHAT_ARCHIVE -> {
                    val chat = sid ?: run { say("No session to archive"); return }
                    clearText()
                    viewModelScope.launch {
                        if (guarded("Archive failed") { listApi.archive(chat) }) {
                            say("Chat archived", "Undo") { viewModelScope.launch { if (guarded("Undo failed") { listApi.unarchive(chat) }) say("Chat restored") } }
                        }
                    }
                }
                NativeCmd.CHAT_FAVORITE, NativeCmd.CHAT_UNFAVORITE -> {
                    val chat = sid ?: run { say("No active chat"); return }
                    val on = a.what == NativeCmd.CHAT_FAVORITE
                    clearText()
                    viewModelScope.launch {
                        if (guarded("Could not change the favourite") { listApi.setPinned(chat, on) }) say(if (on) "Chat marked as a favourite" else "Chat is no longer a favourite")
                    }
                }
                NativeCmd.CHAT_EXPORT -> {
                    val chat = sid ?: run { say("No active session"); return }
                    clearText()
                    viewModelScope.launch {
                        var md = ""
                        if (guarded("Export failed") { md = listApi.exportMarkdown(chat) }) _effects.tryEmit(ComposerEffect.Share("Chat export", md))
                    }
                }
                NativeCmd.CHAT_SWITCH -> {
                    if (arg.isEmpty()) { say("Usage: /chats switch name"); return }
                    clearText()
                    viewModelScope.launch {
                        var rows: List<dev.outis.app.feature.chat.list.ChatRow> = emptyList()
                        if (!guarded("Could not load chats") { rows = listApi.sessions() }) return@launch
                        val hit = dev.outis.app.feature.chat.list.ChatListLogic.findByName(rows, arg)
                        if (hit == null) say("No chat called \"$arg\"") else ChatNav.open(hit.id)
                    }
                }
                NativeCmd.CHAT_FORK -> {
                    val chat = sid ?: run { say("No active session"); return }
                    clearText()
                    if (host?.fork(arg.substringBefore(' ').toIntOrNull() ?: 0) == true) return
                    viewModelScope.launch {
                        var out: Pair<String?, Int>? = null
                        if (guarded("Fork failed") { out = cmdApi.fork(chat, arg.substringBefore(' ').toIntOrNull() ?: 0) }) {
                            out?.first?.let { ChatNav.open(it); say("Forked chat (${out?.second ?: 0} messages)") } ?: say("Fork failed")
                        }
                    }
                }
                NativeCmd.CHAT_SORT -> {
                    clearText()
                    say("Tidying chats…")
                    housekeeping("tidy_sessions", listOfNotNull(st().personaId?.takeIf { sid != null }?.let { "persona" to it }).toMap())
                }
                NativeCmd.SKILLS -> runSkills(arg, onSend)
                NativeCmd.MEMORY_LIST -> {
                    clearText()
                    viewModelScope.launch {
                        var m: List<MemoryLine> = emptyList()
                        if (guarded("Could not load memories") { m = cmdApi.memories() }) {
                            if (m.isEmpty()) say("No memories stored")
                            else reply("Memories", m.take(40).map { "[${it.kind}] ${it.id.take(8)} — ${it.text}" } + listOfNotNull("... and ${m.size - 40} more".takeIf { m.size > 40 }))
                        }
                    }
                }
                NativeCmd.MEMORY_SEARCH -> {
                    if (arg.isEmpty()) { say("Usage: /memory search query"); return }
                    clearText()
                    viewModelScope.launch {
                        var m: List<MemoryLine> = emptyList()
                        if (guarded("Memory search failed") { m = cmdApi.searchMemories(arg) }) {
                            if (m.isEmpty()) say("No memories matching \"$arg\"") else reply("Memories matching \"$arg\"", m.map { "[${it.kind}] ${it.text}" })
                        }
                    }
                }
                NativeCmd.MEMORY_DELETE -> {
                    if (arg.isEmpty()) { say("Usage: /memory delete <id>"); return }
                    clearText()
                    viewModelScope.launch {
                        var id = arg
                        var preview = arg.take(8)
                        if (arg.length < 36) soft { cmdApi.memories() }?.firstOrNull { it.id.startsWith(arg) }?.let { id = it.id; preview = it.text.take(50) }
                        if (guarded("Delete failed — check the ID") { cmdApi.deleteMemory(id) }) say("Deleted: $preview" + if (preview.length >= 50) "..." else "")
                    }
                }
                NativeCmd.LEARN -> {
                    val chat = sid ?: run { say("No active chat"); return }
                    if (host?.running == true) { say("An answer is still running; stop it first."); return }
                    clearText()
                    say("Drafting a skill from this answer…")
                    viewModelScope.launch {
                        var d: kotlinx.serialization.json.JsonObject? = null
                        if (guarded("No skill drafted") { d = cmdApi.learn(chat, arg) }) {
                            if (d == null) say("No skill drafted") else _state.update { it.copy(draft = d, notice = null) }
                        }
                    }
                }
                NativeCmd.REFINE -> {
                    val chat = sid ?: run { say("No active chat"); return }
                    if (host?.running == true) { say("An answer is still running; stop it first."); return }
                    clearText()
                    val name = arg.substringBefore(' ').trim()
                    val focus = arg.substringAfter(' ', "").trim()
                    if (name.isEmpty()) {
                        viewModelScope.launch {
                            var list: List<Pair<String, String>> = emptyList()
                            if (guarded("Could not list your skills") { list = cmdApi.ownSkills(chat) }) {
                                if (list.isEmpty()) say("You have no skills of your own yet; use Save as skill.")
                                else _state.update { it.copy(skillPick = SkillPick(list)) }
                            }
                        }
                    } else refineSkill(name, focus)
                }
                NativeCmd.SETUP -> { clearText(); runSetup(arg, onOpenFeature, cmd.token, onOpenWeb) }
                NativeCmd.WIZARD -> { clearText(); runWizard(arg) }
                NativeCmd.PROMPT -> {
                    viewModelScope.launch {
                        val first = !store.promptUsed()
                        if (first) store.setPromptUsed()
                        setText(if (first) PromptIdeas.FIRST else PromptIdeas.all.random())
                        saveDraftSoon()
                    }
                }
                NativeCmd.FILE -> {
                    val chat = sid ?: run { say("Open a saved chat first."); return }
                    clearText()
                    val chats = st().refs.filter { it.kind == "chat" }.map { it.id }
                    viewModelScope.launch {
                        if (guarded("Could not file the chat") { cmdApi.fileChat(chat, chats, arg) }) say("Filing into the wiki; progress shows below the chat.")
                    }
                }
                NativeCmd.TIDY -> {
                    clearText()
                    val folder = arg.trim().trim('/')
                    val params = buildMap {
                        put("area", "wiki")
                        if (folder.isNotEmpty()) put("folder", folder)
                        if (sid != null) { st().personaId?.let { put("persona", it) }; put("session_id", sid) }
                    }
                    val where = if (folder.isNotEmpty()) "$folder/" else "the wiki"
                    say(if (sid == null) "Tidying $where in the background; the result shows when it ends (Automations > Activity)."
                        else "Tidying $where in the background; its progress card shows below, each change with its own Undo.")
                    housekeeping("organise_tidy", params, sheet = sid == null)
                }
                NativeCmd.MCP -> {
                    clearText()
                    viewModelScope.launch {
                        val lines = cmdApi.mcpLines()
                        when {
                            lines == null -> say("MCP status is unavailable for this user.")
                            lines.isEmpty() -> say("No MCP servers configured.")
                            else -> reply("MCP servers", lines)
                        }
                    }
                }
                NativeCmd.USAGE -> {
                    val chat = sid ?: run { say("No active session."); return }
                    clearText()
                    viewModelScope.launch {
                        val row = soft { cmdApi.sessionRow(chat) }
                        fun n(k: String) = (row?.get(k) as? JsonPrimitive)?.content?.toDoubleOrNull()?.toLong() ?: 0L
                        reply("Usage", listOf(
                            "Session: ${row?.str("name") ?: "Current chat"}",
                            "Model: ${row?.str("model") ?: "Unknown"}",
                            "Messages: ${"%,d".format(n("message_count"))}",
                            "Recorded tokens: ${"%,d".format(n("total_tokens"))}",
                            "Estimated local cost: shown on the chat header's model pill",
                            "",
                            "Provider account usage is not available from here; check the provider dashboard for account quota/billing.",
                        ))
                    }
                }
                NativeCmd.MESSAGES -> {
                    val h = needChat(host, cmd.token) ?: return
                    clearText()
                    if (h.sentMessages().isEmpty()) say("Nothing sent in this chat yet.") else _state.update { it.copy(messages = true) }
                }
                NativeCmd.RECAP -> {
                    val chat = sid ?: run { say("No active chat to recap"); return }
                    if (host?.running == true) { say("An answer is still running; stop it first."); return }
                    clearText()
                    if (host?.writeRecap(arg) == true) { say("Writing a recap card…"); return }
                    say("Writing a recap card…")
                    viewModelScope.launch {
                        if (guarded("Recap failed") { cmdApi.recap(chat, arg) }) {
                            host?.refreshSideFacts()
                            say("Recap card ready: it is pinned above the chat.")
                        }
                    }
                }
                NativeCmd.PING -> {
                    clearText()
                    reply("Ping", listOf("Pinging endpoints..."), busy = true)
                    viewModelScope.launch {
                        try {
                            val eps = cmdApi.ping()
                            reply("Ping", if (eps.isEmpty()) listOf("No endpoints configured.") else eps.map { e ->
                                (if (e.online) "online  " else "offline ") + e.name.padEnd(20) + " " + (e.latencyMs?.let { "${it}ms" } ?: "--").padStart(7) +
                                    "  ${e.models} model${if (e.models == 1) "" else "s"}" + (e.error?.let { "  (${it.take(60)})" } ?: "")
                            })
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            reply("Ping", listOf("Failed to ping: ${errText(e) ?: "error"}"))
                        }
                    }
                }
                NativeCmd.PROBE -> { clearText(); probe(arg) }
                NativeCmd.CHAT_INFO -> {
                    val chat = sid ?: run { say("No active chat"); return }
                    clearText()
                    viewModelScope.launch {
                        var rows: List<dev.outis.app.feature.chat.list.ChatRow> = emptyList()
                        if (!guarded("Could not load the chat") { rows = listApi.sessions(IncognitoChats.current) }) return@launch
                        val r = rows.firstOrNull { it.id == chat }
                        say(listOfNotNull(
                            "Chat: ${r?.name ?: chat.take(8)}",
                            r?.model?.let { "Model: $it" },
                            r?.let { "Messages: ${it.messageCount}" },
                            r?.folder?.let { "Folder: $it" },
                            r?.takeIf { it.pinned }?.let { "Favourite" },
                        ).joinToString(" · "))
                    }
                }
            }
            is SlashAction.Feature -> {
                clearText()
                openFeature(a.key, arg.takeIf { a.passArg && it.isNotEmpty() } ?: a.fixedArg, onOpenFeature, cmd.token, onOpenWeb)
            }
            SlashAction.Web -> say("${cmd.token} runs in the web app", "Open in web", onOpenWeb)
            is SlashAction.Skill -> {
                viewModelScope.launch {
                    var msg: String? = null
                    if (guarded("Skill failed") { msg = api.invokeSkill(a.name, arg) }) {
                        msg?.takeIf { it.isNotBlank() }?.let { setText(it); send(onSend) }
                    }
                }
            }
        }
    }

    // ── command replies and the web's in-chat command answers ───────

    private val cmdApi = CommandApi(c)
    private val hkApi = dev.outis.app.feature.memory.HousekeepingApi(c.api)

    private fun reply(title: String, lines: List<String>, busy: Boolean = false) = _state.update { it.copy(reply = CommandReply(title, lines, busy), notice = null) }
    fun closeReply() = _state.update { it.copy(reply = null) }
    fun closeMessages() = _state.update { it.copy(messages = false) }
    fun closeDraft() = _state.update { it.copy(draft = null) }
    fun closeSkillPick() = _state.update { it.copy(skillPick = null) }
    fun closeRun() = _state.update { it.copy(run = null) }

    /** `/models` (`_cmdModels`): every route and its models. */
    private fun listModels() {
        viewModelScope.launch {
            var r: List<ModelRoute> = emptyList()
            if (guarded("Could not load models") { r = api.models(false) }) {
                _state.update { it.copy(routes = r) }
                reply("Models", r.flatMap { e -> listOf(e.endpointName.ifBlank { e.url }) + e.models.map { "  $it" } }.ifEmpty { listOf("No models found") })
            }
        }
    }

    /** `/chats new <name>` (`_cmdSessionNew`): a chat named [name] on this chat's model, else the default. */
    private fun newNamedChat(name: String) {
        viewModelScope.launch {
            val cur = st().model
            var def = cur?.let { dev.outis.app.core.network.DefaultChat(it.endpointId, it.endpointUrl, it.model, it.endpointName) }
            if (def == null || def.model.isNullOrBlank()) def = soft { c.api.defaultChat() }
            if (def == null || def.model.isNullOrBlank()) { say("No model available — open the model picker and add a model endpoint."); return@launch }
            var id: String? = null
            if (guarded("Failed to create session") { id = c.api.createSession(name, def).id }) {
                id?.let { ChatNav.open(it) }
                say("New session — ${def.model?.substringAfterLast('/') ?: "ready"}.")
            }
        }
    }

    /** `/chats delete [id|all]` (`_cmdSessionDelete`): to the Trash with Undo; favorites are kept. */
    private fun deleteChats(arg: String, host: ChatCommandHost?, token: String) {
        clearText()
        val sid = st().sessionId
        viewModelScope.launch {
            if (arg.isEmpty()) { needChat(host, token)?.trash(); return@launch }
            var rows: List<dev.outis.app.feature.chat.list.ChatRow> = emptyList()
            if (!guarded("Chats are still loading; try again.") { rows = listApi.sessions() }) return@launch
            if (arg.equals("all", true)) {
                if (rows.isEmpty()) { say("No chats to delete"); return@launch }
                val kept = rows.count { it.pinned }
                val moved = rows.filterNot { it.pinned }.filter { r -> soft { cmdApi.trashChat(r.id) } != null }.map { it.id }
                var msg = "Moved ${moved.size} chat${if (moved.size != 1) "s" else ""} to the Trash"
                if (kept > 0) msg += ", kept $kept favourite${if (kept != 1) "s" else ""}"
                say(msg, if (moved.isNotEmpty()) "Undo" else null) { viewModelScope.launch { moved.forEach { soft { cmdApi.restoreChat(it) } }; say("Restored ${moved.size} chats") } }
                return@launch
            }
            val target = dev.outis.app.feature.chat.list.ChatListLogic.findByName(rows, arg)
            if (target == null) { say("No chat to delete"); return@launch }
            if (target.pinned) { say("Unfavourite the chat before deleting it"); return@launch }
            if (target.id == sid && host != null) { host.trash(); return@launch }
            if (guarded("Delete failed") { cmdApi.trashChat(target.id) }) {
                say("Moved \"${target.name}\" to the Trash", "Undo") { viewModelScope.launch { if (guarded("Undo failed") { cmdApi.restoreChat(target.id) }) say("Restored") } }
            }
        }
    }

    /** `/theme save <name>` (`_cmdTheme`): the current look saved as a custom theme, then applied. */
    private fun saveTheme(raw: String) {
        val repo = dev.outis.app.feature.theme.ThemeRepository.get(appContext)
        val P = dev.outis.app.feature.theme.ThemePresets
        val name = P.slug(raw)
        val customs = repo.customsRaw.value
        val problem = P.nameProblem(name, customs, except = repo.activeName())
        if (problem.isNotEmpty()) { say(problem); return }
        if (!customs.containsKey(name) && customs.size >= P.MAX_PRESETS) { say("Max custom themes reached. Delete one first."); return }
        val rec = repo.record.value ?: dev.outis.app.feature.theme.ThemeCatalog.builtIn(dev.outis.app.feature.theme.ThemeCatalog.DEFAULT)?.let { b ->
            kotlinx.serialization.json.JsonObject(mapOf("name" to JsonPrimitive(b.name), "colors" to b.colors))
        }
        val entry = P.entryFromTheme(rec).getOrElse { say("Theme not saved: ${it.userText()}"); return }
        val withId = kotlinx.serialization.json.JsonObject(entry + ("id" to JsonPrimitive(P.newId())))
        viewModelScope.launch {
            repo.saveCustoms(P.with(customs, name, withId)).onFailure { say("Theme not saved: ${it.userText()}"); return@launch }
            val choice = repo.customs.value.firstOrNull { it.name == name }
            if (choice != null) repo.pick(choice)
            say("Custom theme \"$name\" saved")
        }
    }

    /** `/theme delete <name|all>` with one Undo, as the web's `deleteCustomThemesWithUndo`. */
    private fun deleteThemes(raw: String) {
        val repo = dev.outis.app.feature.theme.ThemeRepository.get(appContext)
        val P = dev.outis.app.feature.theme.ThemePresets
        val before = repo.customsRaw.value
        val key = raw.lowercase().replace(Regex("""\s+"""), "-")
        val names = if (key == "all") before.keys.toList() else listOf(key)
        if (key == "all" && names.isEmpty()) { say("No custom themes to delete"); return }
        if (key != "all" && !before.containsKey(key)) { say("No custom theme \"$key\""); return }
        viewModelScope.launch {
            var next = before
            names.forEach { next = P.without(next, it) }
            repo.saveCustoms(next).onFailure { say("Not deleted: ${it.userText()}"); return@launch }
            val label = if (key == "all") "Deleted ${names.size} custom theme${if (names.size != 1) "s" else ""}" else "Theme \"$key\" deleted"
            say(label, "Undo") { viewModelScope.launch { repo.saveCustoms(before) } }
        }
    }

    /**
     * Starts a housekeeping run with [params] and follows it (data/housekeepingRuns.js `runHousekeeping`: 1.5 s polls,
     * 15 min); the finished run opens its after-action sheet with Undo unless [sheet] is false (a chat-tied run
     * whose card shows under the chat).
     */
    private fun housekeeping(action: String, params: Map<String, String>, sheet: Boolean = true) {
        viewModelScope.launch {
            var r: dev.outis.app.feature.memory.HousekeepingRun? = null
            if (!guarded("Could not start") { r = cmdApi.runHousekeeping(action, params) }) return@launch
            val run = r ?: run { say("Still running; see Automations > Activity."); return@launch }
            when {
                run.nothingChanged -> say(if (!run.result.isNullOrBlank()) run.result else "${run.automationName.ifBlank { "Tidy" }}: nothing to change.")
                sheet -> _state.update { it.copy(run = run) }
                else -> say(run.headline + if (run.summary.isNotBlank()) ": ${run.summary}" else "")
            }
        }
    }

    fun undoRun() {
        val r = st().run ?: return
        viewModelScope.launch { var n: dev.outis.app.feature.memory.HousekeepingRun? = null; if (guarded("Undo failed") { n = hkApi.undo(r.id) }) _state.update { it.copy(run = n ?: r) } }
    }

    fun undoRunStep(step: Int) {
        val r = st().run ?: return
        viewModelScope.launch { var n: dev.outis.app.feature.memory.HousekeepingRun? = null; if (guarded("Undo failed") { n = hkApi.undoStep(r.id, step) }) _state.update { it.copy(run = n ?: r) } }
    }

    /** `/skills list | search q | view name | use name request` (`_cmdSkills`). */
    private fun runSkills(arg: String, onSend: (TurnRequest) -> Unit) {
        val words = arg.split(Regex("""\s+""")).filter { it.isNotEmpty() }
        val sub = (words.firstOrNull() ?: "list").lowercase()
        val rest = words.drop(1)
        clearText()
        viewModelScope.launch {
            when (sub) {
                "list", "ls" -> {
                    var sk: List<SlashCommand> = emptyList()
                    if (!guarded("Could not load skills") { sk = api.skillCatalog() }) return@launch
                    _state.update { it.copy(skills = sk) }
                    if (sk.isEmpty()) say("No published skills available for slash commands.")
                    else reply("Skills", sk.map { it.token.padEnd(24) + it.help })
                }
                "search", "find" -> {
                    val q = rest.joinToString(" ").trim()
                    if (q.isEmpty()) { say("Usage: /skills search query"); return@launch }
                    var hits: List<Pair<String, String>> = emptyList()
                    if (!guarded("Skill search failed.") { hits = cmdApi.searchSkills(q) }) return@launch
                    if (hits.isEmpty()) say("No skills found for \"$q\".") else reply("Skills matching \"$q\"", hits.map { it.first.padEnd(24) + it.second })
                }
                "view", "cat", "show" -> {
                    val name = rest.firstOrNull().orEmpty()
                    if (name.isEmpty()) { say("Usage: /skills view name"); return@launch }
                    var md = ""
                    if (guarded("Skill \"$name\" was not found.") { md = cmdApi.skillMarkdown(name) }) reply(name, md.lines())
                }
                "use", "run" -> {
                    val name = rest.firstOrNull().orEmpty()
                    if (name.isEmpty()) { say("Usage: /skills use name request"); return@launch }
                    var msg: String? = null
                    if (guarded("Skill failed") { msg = api.invokeSkill(name, rest.drop(1).joinToString(" ")) }) msg?.takeIf { it.isNotBlank() }?.let { setText(it); send(onSend) }
                }
                else -> say("Usage: /skills list | search query | view name | use name request")
            }
        }
    }

    /** `/refine <skill> [focus]` (skills/actions.js:69 `updateSkill`): a draft card, or "unchanged". */
    fun refineSkill(name: String, focus: String) {
        val sid = st().sessionId ?: return
        _state.update { it.copy(skillPick = null) }
        say("Reviewing $name…")
        viewModelScope.launch {
            var out: kotlinx.serialization.json.JsonObject? = null
            if (!guarded("No update proposed") { out = cmdApi.refine(sid, name, focus) }) return@launch
            val o = out ?: return@launch
            val unchanged = o.str("unchanged")
            val d = o["draft"].obj()
            when {
                unchanged != null -> say(unchanged)
                d != null -> _state.update { it.copy(draft = d, notice = null) }
                else -> say("No update proposed")
            }
        }
    }

    /**
     * `/setup [host|local|cloud|email|mcp|ticktick]` (`_cmdSetup`): the matching Settings page. The web runs a guided
     * set-up flow there (wizards section 6).
     */
    private fun runSetup(arg: String, onOpenFeature: ((String, String?) -> Unit)?, token: String, onOpenWeb: () -> Unit) {
        val raw = arg.trim().lowercase().replace('-', '_').substringBefore(' ')
        val wizard = when (raw) {
            "" -> { dev.outis.app.feature.wizards.Wizards.picker("setup"); return }
            "host", "model_host", "local", "server", "cloud", "api", "model" -> { openFeature("settings", "hosts", onOpenFeature, token, onOpenWeb); return }
            "email", "email_account", "mail", "account" -> "email_account"
            "mcp", "tools", "tool_server", "mcp_server" -> "mcp_server"
            "ticktick", "tick_tick", "tasks" -> "ticktick"
            else -> { say("Usage: /setup [name]. Set up: host, local, cloud, email, mcp, ticktick"); return }
        }
        dev.outis.app.feature.wizards.Wizards.open(wizard)
    }

    /**
     * `/wizard [name] [text]` (chat/slashCommands.js:1245-1271 `_cmdWizard`): no name opens the picker; a create
     * wizard opens in the native runner (feature/wizards); a set-up name says to use /setup.
     */
    private fun runWizard(arg: String) {
        if (arg.isBlank()) { dev.outis.app.feature.wizards.Wizards.picker("create"); return }
        viewModelScope.launch {
            val all = soft { dev.outis.app.feature.wizards.WizardApi(c.api).list() }
            if (all == null) { say("The wizards could not be loaded."); return@launch }
            when (val r = dev.outis.app.feature.wizards.Wizards.slash(arg, all)) {
                is dev.outis.app.feature.wizards.Wizards.Slash.Picker -> dev.outis.app.feature.wizards.Wizards.picker("create")
                is dev.outis.app.feature.wizards.Wizards.Slash.Start -> dev.outis.app.feature.wizards.Wizards.open(r.id, text = r.text)
                is dev.outis.app.feature.wizards.Wizards.Slash.Say -> say(r.text)
            }
        }
    }

    /** A chat wizard's kickoff, sent at once in its new chat (chatWizard.js:143 `sendKeepingDraft`). */
    fun sendKickoff(text: String, onSend: (TurnRequest) -> Unit, goal: Boolean = false) {
        if (goal && st().planState != PlanState.GOAL) setType(PlanState.GOAL)
        setText(text)
        send(onSend)
    }

    /** `/probe [endpoint]` (`_cmdProbe`): every model's answer time, streamed into the reply. */
    private fun probe(arg: String) {
        viewModelScope.launch {
            var endpointId: String? = null
            if (arg.isNotBlank()) {
                val eps = soft { cmdApi.endpoints() }.orEmpty()
                val hit = eps.firstOrNull { it.second.equals(arg, true) } ?: eps.firstOrNull { it.second.contains(arg, true) }
                if (hit == null) { say("No endpoint matching \"$arg\". Run /ping to see endpoints."); return@launch }
                endpointId = hit.first
            }
            val lines = mutableListOf("Probing models... this may take a while.")
            reply("Probe", lines.toList(), busy = true)
            var total = 0; var ok = 0
            try {
                cmdApi.probe(endpointId).collect { m ->
                    val d = attempt { kotlinx.serialization.json.Json.parseToJsonElement(m.data) }.getOrNull().obj() ?: return@collect
                    if (d.str("type") == "probe_done") {
                        total = (d["total"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0
                        ok = (d["ok"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0
                    }
                    probeLine(d)?.let { lines += it; reply("Probe", lines.toList(), busy = true) }
                }
                val pct = if (total > 0) ok * 100 / total else 0
                lines += ""; lines += "$ok/$total models responding ($pct%)"
                reply("Probe", lines.toList())
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                lines += "Failed to probe: ${errText(e) ?: "error"}"
                reply("Probe", lines.toList())
            }
        }
    }

    /** Messages > Rewind (chat/slashCommands.js:1312 `_rewindTo`): drop the message and everything after; its text goes back into the box. */
    fun rewindTo(host: ChatCommandHost, item: dev.outis.app.feature.chat.ChatItem.User) {
        val sid = st().sessionId ?: return
        if (host.running) { say("An answer is still running; stop it first."); return }
        val dbId = item.dbId ?: run { say("This message is not saved yet."); return }
        _state.update { it.copy(messages = false) }
        viewModelScope.launch {
            var token: String? = null
            if (!guarded("Rewind failed") { token = cmdApi.truncate(sid, dbId) }) return@launch
            host.reload()
            setText(item.text)
            saveDraftSoon()
            val t = token
            say("Rewound the chat", if (t != null) "Undo" else null) {
                viewModelScope.launch {
                    if (t != null && guarded("Undo failed") { cmdApi.untruncate(sid, t) }) {
                        if (st().field.text.trim() == item.text.trim()) clearText()
                        host.reload()
                        say("Restored")
                    }
                }
            }
        }
    }

    fun retryFrom(host: ChatCommandHost, item: dev.outis.app.feature.chat.ChatItem.User) {
        if (host.running) { say("An answer is still running; stop it first."); return }
        _state.update { it.copy(messages = false) }
        host.resend(item)
    }

    private fun onOff(b: Boolean) = if (b) "on" else "off"

    /** A toggle command flips unless its `on` / `off` argument already holds. */
    private fun wants(arg: String, now: Boolean): Boolean = when (arg.trim().lowercase()) { "on" -> !now; "off" -> now; else -> true }

    /** `/todo` (chat/slashCommands.js:1086-1118): `list` / `open` open Tasks; anything else is a task, a leading time dates it. */
    private fun runTodo(arg: String, onOpenFeature: ((String, String?) -> Unit)?, token: String, onOpenWeb: () -> Unit) {
        val words = arg.split(Regex("""\s+""")).filter { it.isNotEmpty() }
        val sub = words.firstOrNull()?.lowercase()
        if ((sub == "open" && words.size == 1) || sub == "list" || sub == "ls") { clearText(); openFeature("tasks", null, onOpenFeature, token, onOpenWeb); return }
        val rest = (if (sub == "add") words.drop(1) else words).joinToString(" ").trim()
        if (rest.isEmpty()) { say("Usage: /todo Your task · /todo tomorrow 14:00 Team call · /todo list"); return }
        val body = TodoSpec.parse(rest)
        val (title, content) = QuickShape.of(body.text)
        clearText()
        viewModelScope.launch {
            if (guarded("Failed to add task") { api.addTodo(title, content, body.fields) }) {
                say("Task added: $title" + if (body.whenLabel.isNotEmpty()) " (${body.whenLabel})" else "")
            }
        }
    }

    /** `/theme <name>`: a built-in or saved theme, applied as the Theme screen does (static/js/chat/slashCommands.js:718-790). */
    private fun applyTheme(name: String) {
        val repo = dev.outis.app.feature.theme.ThemeRepository.get(appContext)
        val key = name.trim().lowercase().replace(Regex("""\s+"""), "-")
        val choice = dev.outis.app.feature.theme.ThemeCatalog.builtIn(key) ?: repo.customs.value.firstOrNull { it.name.equals(key, ignoreCase = true) }
        if (choice == null) {
            val names = dev.outis.app.feature.theme.ThemeCatalog.builtIns.map { it.name } + repo.customs.value.map { it.name }
            say("Unknown theme \"$name\". Available: ${names.joinToString(", ")}")
            return
        }
        viewModelScope.launch {
            repo.pick(choice).onSuccess { say("Theme: ${choice.label}") }.onFailure { e -> say("Theme not saved: ${e.userText()}") }
        }
    }

    // ── /t templates ────────────────────────────────────────────────

    fun openTemplates() {
        _state.update { it.copy(templates = TemplatePicker()) }
        viewModelScope.launch {
            try {
                val (list, folder) = api.templates()
                _state.update { it.copy(templates = it.templates?.copy(loading = false, items = list, folder = folder)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { it.copy(templates = it.templates?.copy(loading = false, error = errText(e) ?: "Could not load templates")) }
            }
        }
    }

    fun closeTemplates() = _state.update { it.copy(templates = null) }

    /** Fills template [name] into the box for review; nothing is sent (vault/promptTemplates.js `useTemplate`). */
    fun useTemplate(name: String, args: String) {
        _state.update { it.copy(templates = null) }
        viewModelScope.launch {
            var out: FilledTemplate? = null
            if (!guarded("Template") { out = api.fillTemplate(name, args, java.time.LocalDate.now().toString()) }) return@launch
            val f = out ?: return@launch
            setText(f.text)
            saveDraftSoon()
            val notes = listOfNotNull(
                "The agent wrote this template last; read it before sending.".takeIf { f.byAgent },
                f.missing.takeIf { it.isNotEmpty() }?.let { m -> "Fill in: " + m.joinToString(", ") { "{{$it}}" } },
            )
            if (notes.isNotEmpty()) say(notes.joinToString(" "))
        }
    }

    private fun setText(t: String) = _state.update { it.copy(field = TextFieldValue(t, TextRange(t.length)), mentions = emptyList(), armed = null, popup = null) }

    private fun clearText() {
        _state.update { it.copy(field = TextFieldValue(""), mentions = emptyList(), armed = null, popup = null) }
        val key = st().sessionId ?: "new"
        draftJob?.cancel()
        pendingDraft = null
        viewModelScope.launch { store.setDraft(key, "") }
    }

    /** Builds the turn for [text] from the composer's current choices. */
    fun buildRequest(text: String, withChips: Boolean = true): TurnRequest {
        val s = st()
        val inputs = SendInputs(
            personaId = s.personaId,
            agentMode = s.agentMode,
            planState = s.planState,
            toggles = ToolToggles(web = s.web, shell = s.toggles.shell),
            privileges = s.privileges,
            incognito = IncognitoChats.contains(s.sessionId),
            workspace = s.workspace,
            refs = if (withChips) s.refs else emptyList(),
            model = s.model.takeIf { s.modelPicked },
            thinkingForNewChat = s.thinking.takeIf { s.sessionId == null },
        )
        val (enabled, pre, suf) = s.inject
        // Chat Overrides inject is applied in the client, into the text (static/js/chat/index.js:2741-2744).
        val message = if (enabled && (pre.isNotBlank() || suf.isNotBlank())) listOf(pre, text, suf).filter { it.isNotBlank() }.joinToString(" ") else text
        return TurnRequest(
            message = message,
            agentMode = TurnFields.effectiveAgent(inputs),
            planState = TurnFields.effectivePlan(inputs),
            typeStored = s.sessionId != null && !typeSaving && typeUnsaved != s.sessionId,
            newApproval = s.chatType.approval.takeIf { s.sessionId == null && s.chatType.approvalSet },
            attachmentIds = if (withChips) s.uploads.mapNotNull { it.id } else emptyList(),
            fields = TurnFields.build(inputs) +
                (if (withChips) s.uploads.filter { it.key in s.fullSize && canSendFull(it) }.mapNotNull { it.id }
                .takeIf { it.isNotEmpty() }?.let { ids -> mapOf("attachments_original" to kotlinx.serialization.json.JsonArray(ids.map(::JsonPrimitive)).toString()) } else null).orEmpty(),
        )
    }

    /**
     * Send later (web chat/sendLater.js): queues the composer's message with this turn's choices for this chat
     * ([newChat] false; needs a started chat) or a new chat made with the composer's model, starting at [start].
     * Files go only with this chat. The text and chips clear once queued; [onQueued] gets the toast text.
     */
    fun sendLater(newChat: Boolean, start: dev.outis.app.feature.automations.QueueStart, onQueued: (String) -> Unit = {}) {
        val s = st()
        val text = Mentions.expand(s.field.text, s.mentions).trim()
        if (text.isEmpty()) { say("Write the message first."); return }
        start.problem()?.let { say(it); return }
        if (IncognitoChats.contains(s.sessionId)) { say("A Nobody chat can't queue messages."); return }
        val here = s.sessionId
        if (!newChat && here == null) { say("This chat has not started yet; queue it as a new chat."); return }
        val req = buildRequest(text)
        if (newChat && req.attachmentIds.isNotEmpty()) { say("Files go only with In this chat: queue it here or remove them."); return }
        viewModelScope.launch {
            try {
                val sid = if (newChat) {
                    val m = s.model
                    val def = if (m != null) dev.outis.app.core.network.DefaultChat(m.endpointId, m.endpointUrl, m.model) else c.api.defaultChat()
                    if (def.model.isNullOrBlank() || def.endpointUrl.isNullOrBlank()) { say("Pick a model for the new chat first."); return@launch }
                    c.api.createSession(text.lineSequence().first().take(60).ifBlank { "Queued chat" }, def).id
                } else here!!
                val out = dev.outis.app.feature.automations.AutomationsApi(c.api)
                    .addQueued(sid, if (newChat) "new" else "followup", req.message, SendLater.request(req), start)
                clearText()
                _state.update { it.copy(refs = emptyList(), uploads = emptyList(), fullSize = emptySet()) }
                val starts = (out["item"] as? kotlinx.serialization.json.JsonObject)?.get("start_text")?.let { (it as? JsonPrimitive)?.content }
                val msg = "Queued${if (newChat) " as a new chat" else ""}: starts ${starts?.takeIf { it.isNotBlank() } ?: "later"}."
                say(msg)
                dev.outis.app.feature.chat.list.ChatListRefresh.requests.tryEmit(Unit)
                onQueued(msg)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                say(e.userText("Not queued."))
            }
        }
    }

    /** true = the screen holds this send (an ended run); the box keeps it until [clearHeldSend]. */
    var holdSend: ((TurnRequest) -> Boolean)? = null

    /** A held send went out (an option picked and it succeeded): clear the box as a normal send does. */
    fun clearHeldSend() = afterSend(st())

    private fun send(onSend: (TurnRequest) -> Unit) {
        val s = st()
        val text = Mentions.expand(s.field.text, s.mentions).trim()
        val req = buildRequest(text)
        if (holdSend?.invoke(req) == true) return
        lastSent = req.message.trim() to s
        onSend(req)
        afterSend(s)
    }

    /** The last message and the box it came from, in memory only. */
    private var lastSent: Pair<String, ComposerState>? = null

    /** A message that was not sent goes back into the box, above anything typed since, or to the draft of its own chat. */
    private fun giveBack(sid: String, msg: String) {
        val was = lastSent?.takeIf { it.first == msg }?.second
        if (was != null) lastSent = null
        val now = st()
        val sameBox = now.sessionId.orEmpty() == sid || (now.sessionId == null && was != null && was.sessionId == null)
        if (!sameBox) {
            c.appScope.launch { store.setDraft(sid.ifEmpty { "new" }, SteerQueueState.intoComposer(listOf(SteerItem("x", msg)), store.draft(sid.ifEmpty { "new" }))) }
            return
        }
        if (was != null) _state.update { s ->
            s.copy(refs = (was.refs + s.refs).distinct(), uploads = (was.uploads + s.uploads).distinct(), fullSize = was.fullSize + s.fullSize)
        }
        if (was != null && now.field.text.isBlank()) {
            _state.update { it.copy(field = was.field, mentions = was.mentions) }
            saveDraftSoon()
        } else if (msg.isNotEmpty()) {
            val next = SteerQueueState.intoComposer(listOf(SteerItem("x", msg)), now.field.text)
            onField(TextFieldValue(next, TextRange(next.length)))
        }
    }

    private fun afterSend(s: ComposerState) {
        if (!IncognitoChats.contains(s.sessionId)) viewModelScope.launch {
            store.pushRecentMessage(s.field.text)
            _state.update { it.copy(recentMessages = store.recentMessages()) }
        }
        clearText()
        _state.update { it.copy(refs = emptyList(), uploads = emptyList(), fullSize = emptySet(), modelPicked = it.modelPicked && it.sessionId == null) }
    }
}

/** Commands that send a message or change what the chat does next: not during a turn. */
private val SENDING_COMMANDS = setOf(NativeCmd.PLAN, NativeCmd.ASK, NativeCmd.GOAL, NativeCmd.RESEARCH, NativeCmd.SEARCH, NativeCmd.SKILLS)
