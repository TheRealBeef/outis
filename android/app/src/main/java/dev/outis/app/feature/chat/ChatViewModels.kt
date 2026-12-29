package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.ChatSend
import dev.outis.app.core.network.PlanState
import dev.outis.app.feature.chat.composer.ChatTypeView
import dev.outis.app.feature.chat.composer.ChatTypes
import dev.outis.app.core.network.SeqEvent
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.network.StreamEvent
import dev.outis.app.feature.chat.cards.Card
import dev.outis.app.feature.chat.cards.CardActions
import dev.outis.app.feature.chat.cards.CardChangedException
import dev.outis.app.feature.chat.cards.CardParser
import dev.outis.app.feature.chat.cards.CardResume
import dev.outis.app.feature.chat.cards.CardsApi
import dev.outis.app.feature.chat.cards.PendingCardState
import dev.outis.app.feature.chat.cards.PlanCalls
import dev.outis.app.feature.chat.composer.TurnRequest
import dev.outis.app.feature.chat.drawer.DrawerApi
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import java.time.LocalTime
import java.time.format.DateTimeFormatter

data class ChatState(
    val sessionId: String?,
    val title: String? = null,
    val items: List<ChatItem> = emptyList(),
    val loading: Boolean = false,
    val loadingOlder: Boolean = false,
    /** A turn is running on the server and this screen is attached to it. */
    val running: Boolean = false,
    val live: List<Block> = emptyList(),
    /** Cards met in the live turn, and those the reloaded history did not carry (persona, lines). */
    val liveCards: List<Card> = emptyList(),
    /** This chat's question cards from the server, by id: the state every question card shows. */
    val questions: Map<String, dev.outis.app.feature.questions.QuestionCard> = emptyMap(),
    /** Reply chips the user removed (by card id): sends go without `question_id`. */
    val questionChipOff: Set<String> = emptySet(),
    val liveStatus: String? = null,
    /** The live line waits for another chat's model cache; Run anyway skips it. */
    val liveRunAnyway: Boolean = false,
    val unknownCards: List<String> = emptyList(),
    val roundsExhausted: Int? = null,
    val error: String? = null,
    val agentMode: Boolean = false,
    val hasMoreBefore: Boolean = false,
    val persona: String? = null,
    val contextPercent: Double? = null,
    val contextUsed: Int? = null,
    val contextLength: Int? = null,
    /** `/api/session/{sid}/context` messages + model (the context pill's popup, chat/index.js:369-390). */
    val contextMessages: Int? = null,
    val contextModel: String? = null,
    val costUsd: Double? = null,
    /** Tools granted in this chat (`GET /api/session/{sid}/tool-grants`, trust/grants.js): the footer wrench. */
    val grants: List<ToolGrant> = emptyList(),
    /** Research jobs of this chat (`/api/research/chat-jobs/{sid}`), drawn as cards. */
    val researchJobs: List<JsonObject> = emptyList(),
    /** What goes on beside the answer, and what holds it (`/api/autonomy/chat/{sid}`). */
    val work: ChatWork = ChatWork(),
    /** A message delete that can still be undone on the server (10 min, src/chat/message_undo.py). */
    val deleteUndo: DeleteUndo? = null,
    val helpers: List<JsonObject> = emptyList(),
    val wakeups: List<JsonObject> = emptyList(),
    /** The chat's active goal (`goal` of `/api/autonomy/chat/{sid}`): the Goal chip and drawer tab. */
    val goal: GoalView? = null,
    /** This chat's Send later items (`queued` of the autonomy snapshot, src/agent/chat_queue.py `for_chat`). */
    val queued: List<JsonObject> = emptyList(),
    val planWaiting: Boolean = false,
    /** The chat turn's status record (`turn` of the autonomy snapshot): live line, end line, phase. */
    val turn: dev.outis.app.feature.status.StatusRecord? = null,
    /** Every status record of this chat (`statuses`): Background chip, Goal, plan and research words. */
    val statuses: List<dev.outis.app.feature.status.StatusRecord> = emptyList(),
    val outsideContent: Boolean = false,
    val outsideSources: List<String> = emptyList(),
    val recap: JsonObject? = null,
    /** A recap is being written (`/recap`, the chat menu's "Write a recap"). */
    val recapBusy: Boolean = false,
    /** The current persona answers in chat mode (agent/personaChooser.js `current().mode`). */
    val personaChatMode: Boolean = false,
    /** Read aloud is offered (tts_enabled and the service ready) and which answer is read. */
    val ttsAvailable: Boolean = false,
    val speakingKey: String? = null,
    val speakingPaused: Boolean = false,
    /** Sensitive-info blur, this device's switch (chat/censor.js pref). */
    val censor: Boolean = false,
    /** `branch-info`: this chat was branched from another ("Branched from X"). */
    val branchOf: JsonObject? = null,
    /** The whole `/api/session/{sid}/context` read (the context popup: breakdown, switches, generation). */
    val contextData: JsonObject? = null,
    /** Wiki and Tidy runs started from this chat, oldest first (sandbox/notebookJobs.js refreshChat). */
    val runs: List<JsonObject> = emptyList(),
    /** Lookout notes of the live turn, above the live answer. */
    val liveLookout: List<InjectedLine> = emptyList(),
    /** When the live turn started and last showed output (elapsed / "no output for N s", chat/turnStatus.js). */
    val liveStartedAt: Long? = null,
    val liveOutputAt: Long? = null,
    /** The last turn ended: "stopped", "error" or null (chat/turnStatus.js end states). */
    val endState: String? = null,
    /** The chat's current plan (`/api/plans` `current`): the header's plan tab (plans/rail.js). */
    val currentPlan: JsonObject? = null,
    /** A group chat (GroupChat.kt): its participants, and their live answers while a message goes round. */
    val group: GroupState? = null,
    val groupLive: List<GroupLive> = emptyList(),
    /** Lookout: new cards and whether it reviews now (the header's Lookout badge, lookout/index.js). */
    val lookoutNew: Int = 0,
    val lookoutReviewing: Boolean = false,
) : PendingCardState {
    /** The card waiting for the user, newest first (the composer shows "Answer the card above"). */
    override val pendingCard: Card?
        get() = (liveCards.asReversed().asSequence().map(::resolve).firstOrNull { it.pending })
            ?: items.asReversed().asSequence().filterIsInstance<ChatItem.CardItem>().map { resolve(it.card) }.firstOrNull { it.pending }

    /** A question card with the server's state (the payload's until read). */
    fun resolve(card: Card): Card = if (card is Card.Question) questions[card.q.id]?.let { Card.Question(it) } ?: card else card

    /** The composer's "Answer: <title>" chip: the newest open card asked here, unless removed. */
    val replyQuestion: dev.outis.app.feature.questions.QuestionCard?
        get() = dev.outis.app.feature.questions.QuestionCards.replyChip(questions.values, sessionId, questionChipOff)

    val latestAssistantKey: String? get() = items.lastOrNull { it is ChatItem.Assistant }?.key

    /** The last user message (Retry of a failed turn targets it). */
    val latestUserKey: String? get() = items.lastOrNull { it is ChatItem.User }?.key
}

/** One granted tool (src/trust/chat_grants.py:485-493). */
data class ToolGrant(val name: String, val label: String, val active: Boolean)

/** The undo token of a message delete and when the server forgets it (MESSAGE_UNDO_SECONDS = 600). */
data class DeleteUndo(val token: String, val count: Int, val untilMs: Long)

/** One-shot UI effects. */
sealed interface ChatEffect {
    /** [trashSource] set = a delete toast with "Open Trash" (data/trash.js `undoToast`). */
    data class Snack(val text: String, val action: String? = null, val onAction: (() -> Unit)? = null, val trashSource: String? = null) : ChatEffect
    data class OpenChat(val sessionId: String?) : ChatEffect
    data class OpenFeature(val key: String, val arg: String?) : ChatEffect
    data class OpenWeb(val path: String) : ChatEffect
    data class Copy(val text: String) : ChatEffect
    /** Opens the chat's right drawer at a tab ("plan", "lookout", "background"). */
    data class OpenDrawer(val tab: String) : ChatEffect
    /** Prints the chat (the web's "PDF", app.js:657 window.print): an HTML export through Android printing. */
    data class Print(val title: String, val html: String) : ChatEffect
    /** Scrolls the transcript to an item (Your messages' Jump). */
    data class ScrollTo(val key: String) : ChatEffect
    /** Shares text (Markdown export) through the system sheet. */
    data class Share(val title: String, val text: String) : ChatEffect
}

/**
 * One chat. The server run is the truth (design §4.3): leaving the screen cancels only this client's
 * read of the stream; on return [reattachIfRunning] checks `stream_status` and replays via `resume`.
 */
class ChatViewModel(
    private val c: AppContainer,
    initialSessionId: String?,
    private val onSessionCreated: (String) -> Unit,
) : ViewModel(), CardActions {
    private val _state = MutableStateFlow(ChatState(sessionId = initialSessionId))
    val state: StateFlow<ChatState> = _state.asStateFlow()
    private val _effects = MutableSharedFlow<ChatEffect>(extraBufferCapacity = 16)
    val effects: SharedFlow<ChatEffect> = _effects

    val api get() = c.api
    private val actionsApi = ChatActionsApi(c.api)
    private val cardsApi = CardsApi(c.api)
    private val drawerApi = DrawerApi(c.api)
    private val endpoints = ChatEndpoints(c.api)
    private val extras = ChatExtrasApi(c.api)
    private val runsApi = dev.outis.app.feature.chat.cards.RunsApi(c.api)
    private val questionsApi = dev.outis.app.feature.questions.QuestionsApi(c.api)
    private val tts = ChatTts(c.appContext)
    private var ttsAv: ChatTts.Availability? = null

    private var streamJob: Job? = null
    private var pollJob: Job? = null
    /** Run id + last SSE seq, kept together for `resume` (cleared when the turn ends). */
    private val cursor = RunCursor()
    /** When the current stream read last got anything (elapsed ms); a quiet read is restarted. */
    @Volatile private var lastEventAt = 0L
    /** Stream errors in a row, for the reattach backoff. */
    private var streamFailures = 0
    /** The composer's current form fields ([setComposerFields]), used by every send this VM starts. */
    private var composerFields: Map<String, String> = emptyMap()
    private val live = LiveTurn()
    /** Batches [publishLive] per frame while a stream is read (null between reads). */
    private var liveFrame: FrameBatch? = null
    private var rows: List<HistoryRow> = emptyList()
    private var offset = 0
    /** After a Continue turn, merge the reply into the cut-off answer (src/chat/routes/history.py:935). */
    private var mergeAfterTurn = false

    private val undoPrefs = c.appContext.getSharedPreferences("outis_chat_undo", android.content.Context.MODE_PRIVATE)
    private val viewPrefs = c.appContext.getSharedPreferences("outis_chat_view", android.content.Context.MODE_PRIVATE)

    init {
        initialSessionId?.let { sid -> _state.update { it.copy(deleteUndo = readDeleteUndo(sid)) } }
        _state.update { it.copy(group = GroupStore.get(c.appContext, initialSessionId)) }
        ChatDisplayPrefs.loadLocal(c.appContext)
        viewModelScope.launch { ChatDisplayPrefs.values.collect { v -> _state.update { it.copy(censor = v.blur) } } }
        viewModelScope.launch { ChatDisplayPrefs.refresh(c.appContext, c.api) }
        viewModelScope.launch { tts.speaking.collect { k -> _state.update { it.copy(speakingKey = k) } } }
        viewModelScope.launch { tts.paused.collect { p -> _state.update { it.copy(speakingPaused = p) } } }
        if (initialSessionId != null) {
            viewModelScope.launch {
                loadHistory()
                reattachIfRunning()
                refreshSideFacts()
                refreshQuestions()
                PendingChatSends.take(initialSessionId)?.let { p -> sendInternal(p.text, p.agentMode, null, p.attachmentIds, vmFields(), showBubble = true) }
            }
        }
        viewModelScope.launch {
            dev.outis.app.core.platform.events.LiveEvents.messages.collectLatest { e ->
                val sid = _state.value.sessionId ?: return@collectLatest
                if (e.chat != sid || streamJob?.isActive == true) return@collectLatest
                delay(300)
                loadHistory()
                reattachIfRunning()
                refreshQuestions()
            }
        }
        viewModelScope.launch {
            dev.outis.app.core.platform.events.LiveEvents.areas.collectLatest { e ->
                if (e.area != dev.outis.app.feature.questions.QuestionCards.LIVE_AREA && e.area != "*") return@collectLatest
                delay(300)
                refreshQuestions()
            }
        }
    }

    fun setAgentMode(on: Boolean) = _state.update { it.copy(agentMode = on) }

    /**
     * The composer pushes its current fields (Web / Shell toggles, persona, workspace, model) whenever
     * they change, so sends started here (resend, Continue, card answers) honour them too.
     */
    fun setComposerFields(fields: Map<String, String>) { composerFields = fields }

    private fun vmFields(extra: Map<String, String> = emptyMap()) = VmSendFields.merge(composerFields, extra)

    fun dismissError() = _state.update { it.copy(error = null) }

    private fun effect(e: ChatEffect) { _effects.tryEmit(e) }
    private fun snack(t: String, action: String? = null, onAction: (() -> Unit)? = null) = effect(ChatEffect.Snack(t, action, onAction))
    private fun trashSnack(t: String, source: String, undo: Boolean, onUndo: () -> Unit) = effect(ChatEffect.Snack(t, if (undo) "Undo" else null, onUndo, source))

    /** Runs [block]; failures become the error line (a 401 is already handled by the API). */
    private fun launchSafe(what: String, block: suspend () -> Unit) {
        viewModelScope.launch {
            try {
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SignedOutException) {
                Unit
            } catch (e: Exception) {
                _state.update { it.copy(error = "$what: ${e.userText()}") }
            }
        }
    }

    // ── history ─────────────────────────────────────────────────────

    /**
     * `thinking=split` when the server has `thinking_split` (design §2.3): assistant rows come with
     * `content` free of think tags, `metadata.thinking` and per-round `metadata.round_thinking`.
     */
    private suspend fun thinkingParam(): String? = "split".takeIf { "thinking_split" in c.api.serverFeatures() }

    private suspend fun fetchPage(sid: String, limit: Int, off: Int?): HistoryChunk {
        val resp = c.api.get("/api/history/$sid", mapOf("limit" to limit, "offset" to off, "thinking" to thinkingParam()))
        return withContext(Dispatchers.Default) {
            val body = resp.jsonOrEmpty()
            if (body.b("incognito")) dev.outis.app.feature.chat.list.IncognitoChats.mark(listOf(sid))
            HistoryChunk.parse(body)
        }
    }

    /** `GET /api/history/{id}?limit=N` (src/chat/routes/history.py:415): newest page. */
    private suspend fun loadHistory() {
        val sid = _state.value.sessionId ?: return
        _state.update { it.copy(loading = it.items.isEmpty()) }
        try {
            val want = (rows.size + 4).coerceIn(HISTORY_PAGE, MAX_PAGE)
            val page = fetchPage(sid, want, null)
            rows = page.rows
            offset = page.offset
            publishRows(page.hasMoreBefore, page.name)
        } catch (e: CancellationException) {
            throw e
        } catch (e: SignedOutException) {
            _state.update { it.copy(loading = false) }
        } catch (e: Exception) {
            _state.update { it.copy(loading = false, error = "Could not load the chat: ${e.userText()}") }
        }
    }

    /** Bumped per publish: a slower mapping of older rows never overwrites a newer one. */
    private var publishGen = 0

    private suspend fun publishRows(hasMoreBefore: Boolean, name: String?) {
        val gen = ++publishGen
        val snapshot = rows
        val (items, cost) = withContext(Dispatchers.Default) {
            val items = HistoryMapper.mapRows(snapshot)
            items to items.filterIsInstance<ChatItem.Assistant>().mapNotNull { it.meta.costUsd }.takeIf { it.isNotEmpty() }?.sum()
        }
        if (gen != publishGen) return
        _state.update { s ->
            val have = items.filterIsInstance<ChatItem.CardItem>().map { it.card.key }.toSet()
            s.copy(
                items = items,
                title = name ?: s.title,
                loading = false,
                hasMoreBefore = hasMoreBefore,
                costUsd = if (s.contextData?.containsKey("cost_usd") == true) s.costUsd else cost ?: s.costUsd,
                liveCards = if (s.running) s.liveCards else s.liveCards.filter { it.key !in have },
            )
        }
    }

    /** Paging upward (`has_more_before`), as the web does (static/js/chat/sessions.js:267-312). */
    fun loadOlder() {
        val sid = _state.value.sessionId ?: return
        if (_state.value.loadingOlder || !_state.value.hasMoreBefore) return
        val (off, lim) = HistoryPaging.olderRequest(offset, HISTORY_PAGE) ?: return
        _state.update { it.copy(loadingOlder = true) }
        viewModelScope.launch {
            try {
                val page = fetchPage(sid, lim, off)
                rows = HistoryPaging.merge(page.rows, rows)
                offset = page.offset
                publishRows(page.hasMoreBefore, null)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { it.copy(error = "Could not load older messages: ${e.userText()}") }
            } finally {
                _state.update { it.copy(loadingOlder = false) }
            }
        }
    }

    /** Reload the transcript from the server (the composer's `/messages` Rewind, ChatCommandHost.reload). */
    fun reloadHistory() { viewModelScope.launch { loadHistory() } }

    /** Context pill, persona, pinned tools, outside content, recap: each a best-effort read. */
    fun refreshSideFacts() {
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            attempt { actionsApi.context(sid) }.getOrNull()?.let { ctx ->
                _state.update {
                    it.copy(
                        contextPercent = (ctx["context_percent"] as? JsonPrimitive)?.doubleOrNull ?: it.contextPercent,
                        contextUsed = ctx.i("used_tokens"),
                        contextLength = ctx.i("context_length"),
                        contextMessages = ctx.i("messages"),
                        contextModel = ctx.s("model"),
                        contextData = ctx,
                        costUsd = (ctx["cost_usd"] as? JsonPrimitive)?.doubleOrNull?.takeIf { c -> c > 0 } ?: it.costUsd,
                    )
                }
            }
            attempt { drawerApi.personas(sid) }.getOrNull()?.let { p ->
                val cur = p.s("current")?.removePrefix("persona:")
                val po = p.a("personas").mapNotNull { it.obj() }.firstOrNull { it.s("id") == cur }
                _state.update { it.copy(persona = po?.s("name") ?: cur, personaChatMode = po?.s("mode") == "chat") }
            }
            attempt { actionsApi.toolGrants(sid) }.getOrNull()?.let { g ->
                _state.update { s ->
                    s.copy(grants = g.a("tools").mapNotNull { it.obj() }.mapNotNull { t ->
                        val name = t.s("name") ?: return@mapNotNull null
                        ToolGrant(name, t.s("label") ?: name, !t.containsKey("active") || t.b("active"))
                    })
                }
            }
            refreshOutside()
            attempt { cardsApi.summaries(sid) }.getOrNull()?.let { r -> _state.update { it.copy(recap = r.o("draft")) } }
            attempt { extras.branchInfo(sid) }.onSuccess { b -> _state.update { it.copy(branchOf = b) } }
            refreshHeaderTabs(sid)
            if (ttsAv == null) ttsAv = attempt { tts.availability(c.api) }.getOrNull()
            _state.update { it.copy(ttsAvailable = ttsAv?.available == true) }
        }
    }

    private suspend fun refreshOutside() {
        val sid = _state.value.sessionId ?: return
        attempt { cardsApi.outsideContent(sid) }.getOrNull()?.let { o ->
            _state.update { s -> s.copy(outsideContent = o.b("outside_content") && !dev.outis.app.feature.chat.list.IncognitoChats.contains(sid), outsideSources = o.a("sources").mapNotNull { (it as? JsonPrimitive)?.contentOrNull }) }
        }
    }

    /**
     * Helper cards and loop chips come from `GET /api/autonomy/chat/{sid}` (no SSE event), polled like the
     * web (static/js/chat/autonomy.js: every 3 s while busy, 15 s when idle). Runs while the screen is visible.
     */
    fun startPolling() {
        if (pollJob?.isActive == true) return
        pollJob = viewModelScope.launch {
            androidx.lifecycle.ProcessLifecycleOwner.get().lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) {
            launch {
                dev.outis.app.feature.chat.drawer.HeaderFeed.updates.collect { u ->
                    if (u.sid != _state.value.sessionId) return@collect
                    when (u.kind) {
                        dev.outis.app.feature.chat.drawer.HeaderFeed.PLANS -> applyHeaderPlans(u.body)
                        dev.outis.app.feature.chat.drawer.HeaderFeed.LOOKOUT -> applyHeaderLookout(u.body)
                    }
                }
            }
            while (isActive) {
                val sid = _state.value.sessionId
                var busy = _state.value.running
                if (sid != null) {
                    val asked = now()
                    attempt { endpoints.autonomyChat(sid) }.getOrNull()?.let { snap ->
                        ChatTypeView.from(snap.o("chat_type"))?.let { type ->
                            ChatTypes.snapshots.tryEmit(ChatTypes.Snapshot(sid, type, asked))
                            shownCards().filterIsInstance<Card.ChatType>().forEach { c ->
                                val done = type.lines[c.markerId]
                                if (c.done == null && done != null) {
                                    replaceCard(c.copy(done = done))
                                    if (c.to == dev.outis.app.core.network.PlanState.PLAN) refreshPlanCards(shownCards().filterIsInstance<Card.Plan>().filter { it.status == "proposed" })
                                }
                            }
                        }
                        dev.outis.app.feature.chat.drawer.HeaderFeed.put(dev.outis.app.feature.chat.drawer.HeaderFeed.AUTONOMY, sid, snap, android.os.SystemClock.elapsedRealtime())
                        val helpers = snap.a("helpers").mapNotNull { it.obj() }
                        val goal = GoalView.from(snap)
                        busy = busy || snap.b("run_active") || goal != null || helpers.any { it.s("status") in dev.outis.app.feature.chat.cards.HELPER_LIVE }
                        _state.update {
                            it.copy(
                                helpers = helpers, wakeups = snap.a("wakeups").mapNotNull { w -> w.obj() }, goal = goal,
                                queued = snap.a("queued").mapNotNull { q -> q.obj() }, planWaiting = snap.b("plan_waiting"),
                                work = ChatWork.from(snap),
                                turn = dev.outis.app.feature.status.StatusRecord.from(snap.o("turn")),
                                statuses = dev.outis.app.feature.status.StatusRecord.list(snap["statuses"]),
                            )
                        }
                        if (snap.b("run_active") && streamJob?.isActive != true) reattachIfRunning()
                    }
                }
                if (sid != null) busy = refreshRuns(sid) || busy
                if (sid != null) refreshHeaderTabs(sid)
                if (sid != null) {
                    attempt { actionsApi.researchJobs(sid) }.getOrNull()?.let { r ->
                        val jobs = dev.outis.app.feature.chat.cards.ResearchJobs.visible(r.a("jobs").mapNotNull { it.obj() })
                        val delivered = jobs.any { it.s("status") == "delivered" } && _state.value.researchJobs.any { it.s("status") != "delivered" && jobs.firstOrNull { j -> j.s("id") == it.s("id") }?.s("status") == "delivered" }
                        _state.update { it.copy(researchJobs = jobs) }
                        busy = busy || dev.outis.app.feature.chat.cards.ResearchJobs.anyRunning(jobs)
                        if (delivered && streamJob?.isActive != true) loadHistory()
                    }
                }
                val up = dev.outis.app.core.platform.events.LiveEvents.streamUp
                val wait = dev.outis.app.core.platform.events.PollPolicy.chatMs(busy, up)
                if (sid == null || !up) delay(wait)
                else kotlinx.coroutines.withTimeoutOrNull(wait) {
                    kotlinx.coroutines.flow.merge(
                        dev.outis.app.core.platform.events.LiveEvents.sessions.filter { it.chatId == sid },
                        dev.outis.app.core.platform.events.LiveEvents.messages.filter { it.chat == sid },
                        dev.outis.app.core.platform.events.LiveEvents.areas.filter { dev.outis.app.core.platform.events.LiveRefresh.touchesChat(it, sid) },
                    ).first()
                    delay(dev.outis.app.core.platform.events.LiveRefresh.WINDOW_MS)
                }
            }
            }
        }
    }

    /** The plan tab and the Lookout badge (plans/rail.js, lookout/index.js): the current plan and the count of new cards. */
    private suspend fun refreshHeaderTabs(sid: String) {
        val feed = dev.outis.app.feature.chat.drawer.HeaderFeed
        val now = android.os.SystemClock.elapsedRealtime()
        (feed.fresh(feed.PLANS, sid, now) ?: attempt { drawerApi.plans(sid) }.getOrNull())?.let { applyHeaderPlans(it) }
        (feed.fresh(feed.LOOKOUT, sid, now) ?: attempt { drawerApi.lookout(sid) }.getOrNull())?.let { applyHeaderLookout(it) }
    }

    private fun applyHeaderPlans(p: kotlinx.serialization.json.JsonObject) {
        val cur = p.o("current")?.takeIf { it.s("status") in setOf("proposed", "approved", "done") && !it.b("hidden") }
        _state.update { it.copy(currentPlan = cur) }
        val now = p.a("plans").mapNotNull { it.obj() }.associate { it.s("id") to it.s("status") }
        refreshPlanCards(shownCards().filterIsInstance<Card.Plan>().filter { now[it.planId] != null && now[it.planId] != it.status })
    }

    private fun refreshPlanCards(cards: List<Card.Plan>) {
        if (cards.isNotEmpty()) viewModelScope.launch {
            cards.forEach { c -> attempt { cardsApi.plan(c.planId) }.getOrNull()?.let(CardParser::plan)?.let(::replaceCard) }
        }
    }

    private fun shownCards(): List<Card> = _state.value.let { s -> s.items.mapNotNull { (it as? ChatItem.CardItem)?.card } + s.liveCards }

    private fun applyHeaderLookout(l: kotlinx.serialization.json.JsonObject) {
        val n = l.a("suggestions").mapNotNull { it.obj() }.count { (it.s("status") ?: "new") == "new" }
        _state.update { it.copy(lookoutNew = n, lookoutReviewing = l.b("running")) }
    }

    fun openChat(id: String) = effect(ChatEffect.OpenChat(id))

    /** Wiki and Tidy runs of this chat (sandbox/notebookJobs.js refreshChat); true while one is active. */
    private suspend fun refreshRuns(sid: String): Boolean {
        val nb = attempt { runsApi.notebookRuns(sid) }.getOrNull() ?: return false
        val hk = attempt { runsApi.housekeepingRuns(sid) }.getOrNull().orEmpty().map { JsonObject(it + ("_hk" to JsonPrimitive(true))) }
        val all = (nb + hk).sortedBy { it.s("started_at").orEmpty() }
        _state.update { it.copy(runs = all) }
        return all.any { it.s("status") in dev.outis.app.feature.chat.cards.RunWords.ACTIVE }
    }

    /** A run card changed (Undo, Dismiss): replace it, or drop a dismissed one; null re-reads. */
    fun runChanged(old: JsonObject, next: JsonObject?) {
        if (next == null) { _state.value.sessionId?.let { sid -> viewModelScope.launch { refreshRuns(sid) } }; return }
        _state.update { s ->
            s.copy(runs = if (next.b("_dismissed")) s.runs.filter { it.s("id") != old.s("id") }
            else s.runs.map { if (it.s("id") == old.s("id")) JsonObject(next + ("_hk" to JsonPrimitive(old.b("_hk")))) else it })
        }
    }

    fun stopPolling() {
        pollJob?.cancel()
        pollJob = null
    }

    // ── streaming ───────────────────────────────────────────────────

    /**
     * Called on open and whenever the screen comes back to the foreground. A read that is still
     * active but got nothing for [StreamWatch.STALE_AFTER_MS] is dropped and restarted. [force]:
     * after a stream error, from inside the failed read.
     */
    fun reattachIfRunning(force: Boolean = false) {
        val sid = _state.value.sessionId ?: return
        if (!force && streamJob?.isActive == true && !StreamWatch.isStale(lastEventAt, now())) return
        viewModelScope.launch {
            val status = attempt { c.api.streamStatus(sid) }.getOrNull()
            if (status == null) {
                if (force) _state.update { it.copy(running = false) }
                return@launch
            }
            dev.outis.app.feature.status.StatusRecord.from(status.record)?.let { r -> _state.update { it.copy(turn = r) } }
            if (status.isStreaming && status.preparing) {
                waitForPreparedRun(sid)
            } else if (status.isStreaming) {
                // With `resume_after` the server replays only what was missed of that run; otherwise it replays
                // the whole run buffer from the start, so the live turn is rebuilt from empty.
                val (after, run) = cursor.resumeParams("resume_after" in c.api.serverFeatures())
                runStream(c.api.resumeSeq(sid, after = after, runId = run), replay = true, keepLive = after != null)
            } else if (_state.value.running) {
                _state.update { it.copy(running = false, live = emptyList()) }
                cursor.clear()
                loadHistory()
            }
        }
    }

    private var prepJob: Job? = null

    /** Server still preparing the turn: poll `stream_status` (bounded) and follow the run once it exists. */
    private fun waitForPreparedRun(sid: String) {
        if (prepJob?.isActive == true) return
        _state.update { it.copy(running = true, liveStartedAt = it.liveStartedAt ?: System.currentTimeMillis()) }
        prepJob = viewModelScope.launch {
            repeat(PreparingWait.MAX_POLLS) {
                delay(PreparingWait.POLL_MS)
                if (_state.value.sessionId != sid || streamJob?.isActive == true) return@launch
                val st = attempt { c.api.streamStatus(sid) }.getOrNull() ?: return@repeat
                if (!(st.isStreaming && st.preparing)) {
                    reattachIfRunning(force = true)
                    return@launch
                }
            }
            if (_state.value.sessionId == sid && streamJob?.isActive != true) {
                _state.update { it.copy(running = false, live = emptyList()) }
                cursor.clear()
                loadHistory()
            }
        }
    }

    private fun now() = android.os.SystemClock.elapsedRealtime()

    /**
     * A composer send. The fields map onto the `/api/chat_stream` form (see [ChatSend], ChatForm). In a group chat the message goes round the group.
     * With the reply chip on, the message answers that card (`question_id`).
     */
    fun send(req: TurnRequest) {
        val g = _state.value.group
        if (g != null) { groupSend(g, req.message); return }
        val chip = _state.value.replyQuestion?.takeIf { req.message.isNotBlank() && !_state.value.running }
        val fields = if (chip != null) req.fields + dev.outis.app.feature.questions.QuestionCards.chatFields(chip.id) else req.fields
        sendInternal(req.message, req.agentMode, req.planState.takeUnless { req.typeStored }, req.attachmentIds, fields, showBubble = true, newApproval = req.newApproval)
        if (chip != null) viewModelScope.launch { delay(1500); refreshQuestions() }
    }

    /** `GET /api/questions?session_id=&status=all`: the cards' state (answered / dismissed / closed). */
    fun refreshQuestions() {
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            attempt { questionsApi.list(sessionId = sid, status = "all") }.getOrNull()?.let { list ->
                if (_state.value.sessionId == sid) _state.update { it.copy(questions = list.associateBy { q -> q.id }) }
            }
        }
    }

    /** The reply chip's ×: later sends are plain messages. */
    fun dropQuestionChip(id: String) = _state.update { it.copy(questionChipOff = it.questionChipOff + id) }

    private fun putQuestion(q: dev.outis.app.feature.questions.QuestionCard) {
        if (q.id.isNotBlank()) _state.update { it.copy(questions = it.questions + (q.id to q)) }
    }

    private var groupJob: Job? = null

    /** chat/group.js sendMessage: driven from this phone while the chat is open, as the web does while its tab is open. */
    private fun groupSend(g: GroupState, text: String) {
        val msg = text.trim()
        if (msg.isEmpty() || _state.value.running) return
        _state.update { it.copy(items = it.items + ChatItem.User("local-${System.nanoTime()}", msg, emptyList()), running = true, groupLive = emptyList(), error = null, liveStartedAt = System.currentTimeMillis(), liveOutputAt = System.currentTimeMillis()) }
        groupJob = viewModelScope.launch {
            try {
                runGroupTurn(GroupApi(c.api), g, msg) { i, live ->
                    _state.update { s ->
                        val list = s.groupLive.toMutableList()
                        while (list.size <= i) list += GroupLive(g.models[list.size].name, g.models[list.size].mid, "")
                        list[i] = live
                        s.copy(groupLive = list, liveOutputAt = System.currentTimeMillis())
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update { it.copy(error = "Group chat: ${e.userText()}") }
            } finally {
                _state.update { it.copy(running = false, liveStartedAt = null) }
                loadHistory()
                _state.update { it.copy(groupLive = emptyList()) }
            }
        }
    }

    /** A new group chat was made (GroupSetupSheet): remember it here and open it. */
    fun groupStarted(g: GroupState) {
        GroupStore.put(c.appContext, g)
        onSessionCreated(g.parent)
        effect(ChatEffect.OpenChat(g.parent))
    }

    /** Leave the group mode of this chat (the web's stopGroup): later messages go to the chat's own model. */
    fun leaveGroup() {
        val sid = _state.value.sessionId ?: return
        groupJob?.cancel()
        GroupStore.remove(c.appContext, sid)
        _state.update { it.copy(group = null) }
        snack("Group chat ended in this chat")
    }

    /** Kept for callers that only have text. */
    fun send(text: String) = send(TurnRequest(message = text, agentMode = _state.value.agentMode))

    /** [send] unless a turn already runs here; false = nothing sent (the caller keeps the text). */
    fun trySend(req: TurnRequest): Boolean {
        if (_state.value.running || (req.message.isBlank() && req.attachmentIds.isEmpty())) return false
        send(req)
        return true
    }

    private fun sendInternal(
        text: String,
        agentMode: Boolean,
        planState: PlanState?,
        attachmentIds: List<String>,
        fields: Map<String, String>,
        showBubble: Boolean,
        newApproval: String? = null,
    ) {
        val msg = text.trim()
        if ((msg.isEmpty() && attachmentIds.isEmpty() && fields.isEmpty()) || _state.value.running) return
        viewModelScope.launch {
            val sid = _state.value.sessionId ?: createSession()?.also { made ->
                if (newApproval != null && planState != null) attempt { dev.outis.app.feature.chat.composer.ComposerApi(c).setPlanState(made, planState, newApproval) }
            } ?: run { dev.outis.app.feature.chat.list.RefusedSends.events.tryEmit("" to msg); return@launch }
            val bubble = "local-${System.nanoTime()}"
            val id = dev.outis.app.feature.chat.list.RefusedSends.idFor(sid, msg)
            _state.update {
                it.copy(
                    items = if (showBubble && msg.isNotEmpty()) it.items + ChatItem.User(bubble, msg, emptyList()) else it.items,
                    error = null,
                    liveCards = emptyList(),
                    unknownCards = emptyList(),
                    roundsExhausted = null,
                )
            }
            val send = ChatSend(sessionId = sid, message = msg, agentMode = agentMode, planState = planState, attachmentIds = attachmentIds, fields = fields + ("client_message_id" to id))
            cursor.clear()
            runStream(c.api.chatStreamSeq(send), replay = false) { why -> takeBack(sid, msg, id, bubble, why, own = showBubble) }
        }
    }

    /** The send failed before the turn started ([why] = the server's words, null = the connection; [own] = the user wrote it). false = the server has the message. */
    private suspend fun takeBack(sid: String, msg: String, id: String, bubble: String, why: String?, own: Boolean): Boolean {
        var got = c.api.received(sid, id)
        if (got == false && why == null) { delay(RECEIVED_AGAIN_MS); got = c.api.received(sid, id) }
        if (got == true) { dev.outis.app.feature.chat.list.RefusedSends.arrived(sid); return false }
        dev.outis.app.feature.chat.list.RefusedSends.keep(sid, msg, id)
        val reason = why?.trimEnd('.') ?: if (got == null) "Outis can't be reached" else "the connection broke"
        refused(sid, msg, bubble, "Not sent: $reason." + if (own) " Your message is back in the box." else "", own)
        return true
    }

    /** Nothing was sent or stored: no bubble, the text goes back to the box. */
    private fun refused(sid: String, msg: String, bubble: String, why: String, own: Boolean) {
        _state.update { s ->
            s.copy(items = s.items.filterNot { it.key == bubble }, running = false, live = emptyList(), liveStatus = null, liveStartedAt = null,
                liveOutputAt = null, error = why)
        }
        if (own) dev.outis.app.feature.chat.list.RefusedSends.events.tryEmit(sid to msg) else mergeAfterTurn = false
    }

    private suspend fun createSession(): String? = try {
        val def = c.api.defaultChat()
        if (def.model.isNullOrBlank() && def.endpointId.isNullOrBlank() && def.endpointUrl.isNullOrBlank()) {
            _state.update { it.copy(error = "No default model is set on the server. Pick one in the web app first.") }
            null
        } else {
            val base = def.model.orEmpty().substringAfterLast('/').ifEmpty { "model" }
            val name = dev.outis.app.core.network.stampedChatName(base)
            val created = c.api.createSession(name, def, mcp = dev.outis.app.feature.chat.composer.ChatServers.takeNewChat())
            _state.update { it.copy(sessionId = created.id, title = created.name ?: name) }
            onSessionCreated(created.id)
            created.id
        }
    } catch (e: CancellationException) {
        throw e
    } catch (e: SignedOutException) {
        null
    } catch (e: Exception) {
        _state.update { it.copy(error = "Could not start a chat: ${e.userText()}") }
        null
    }

    private fun runStream(flow: Flow<SeqEvent>, replay: Boolean, keepLive: Boolean = false, unsent: (suspend (String?) -> Boolean)? = null) {
        streamJob?.cancel()
        liveFrame?.cancel()
        if (!keepLive) live.reset()
        _state.update { it.copy(running = true, live = if (keepLive) it.live else emptyList(), liveStatus = null, endState = null, liveStartedAt = it.liveStartedAt?.takeIf { keepLive } ?: System.currentTimeMillis(), liveOutputAt = System.currentTimeMillis()) }
        lastEventAt = now()
        streamJob = viewModelScope.launch {
            var sawDone = false
            var started = false
            var refusal: String? = null
            val frame = FrameBatch(this) { publishLive() }
            liveFrame = frame
            try {
                collectStream(flow, cursor) { ev ->
                    lastEventAt = now()
                    if (ev !is StreamEvent.Error) streamFailures = 0
                    when (ev) {
                        is StreamEvent.Started -> {
                            started = unsent == null || ev.stored
                            if (unsent != null && started) _state.value.sessionId?.let(dev.outis.app.feature.chat.list.RefusedSends::arrived)
                            cursor.started(ev.runId)
                        }
                        is StreamEvent.Done -> sawDone = true
                        is StreamEvent.Error -> if (!started && unsent != null) refusal = ev.message else if (live.apply(ev)) frame.mark()
                        is StreamEvent.CardEvent -> onCardEvent(ev)
                        // Not kept by the server: its words say why
                        is StreamEvent.FinalResponse -> if (!started && unsent != null) refusal = ev.content.removePrefix("Paused before sending: ")
                            else if (live.apply(ev)) frame.mark()
                        is StreamEvent.ToolOutput -> {
                            if (live.apply(ev)) frame.mark()
                            if (ev.outsideContent) viewModelScope.launch { refreshOutside() }
                        }
                        is StreamEvent.MessageSaved -> {
                            live.apply(ev)
                            viewModelScope.launch { refreshSideFacts() }
                        }
                        else -> if (live.apply(ev)) frame.mark()
                    }
                }
                frame.flush()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SignedOutException) {
                return@launch
            } catch (e: Exception) {
                frame.flush()
                if (!started && unsent?.invoke(null) == true) return@launch
                Log.d(TAG, "stream read ended: $e")
                streamFailures++
                delay(StreamBackoff.delayMs(streamFailures))
                reattachIfRunning(force = true)
                return@launch
            }
            val why = refusal ?: "the server did not keep it".takeIf { !started && unsent != null }
            if (why != null) {
                if (unsent?.invoke(why) != true) reattachIfRunning(force = true)
                return@launch
            }
            if (sawDone || !replay) finishTurn()
        }
    }

    private fun onCardEvent(ev: StreamEvent.CardEvent) {
        when (ev.type) {
            "compacted" -> {
                val m = ev.data.o("marker") ?: ev.raw.o("marker")
                if (m != null) {
                    val row = HistoryRow.from(m)
                    val key = row.dbId ?: "compact-${System.nanoTime()}"
                    _state.update { it.copy(items = it.items + ChatItem.Marker(key, "compaction", row.content, row.meta, row.dbId)) }
                } else {
                    snack("Context compacted — older messages summarized")
                }
            }
            "attachments" -> Unit
            else -> if (live.apply(ev)) liveFrame?.mark() ?: publishLive()
        }
    }

    private fun publishLive() {
        _state.update { it.withLive(live, System.currentTimeMillis()) }
    }

    /** After `[DONE]`, the saved message is the truth: reload history and drop the streamed render. */
    private suspend fun finishTurn() {
        if (mergeAfterTurn) {
            mergeAfterTurn = false
            _state.value.sessionId?.let { sid -> attempt { actionsApi.mergeLastAssistant(sid) } }
        }
        val keptCards = live.cards.toList()
        val failed = live.error != null
        loadHistory()
        _state.update { s ->
            val have = s.items.filterIsInstance<ChatItem.CardItem>().map { it.card.key }.toSet()
            val stopped = (s.items.lastOrNull { it is ChatItem.Assistant } as? ChatItem.Assistant)?.stopped == true
            s.copy(
                running = false,
                live = emptyList(),
                liveStatus = null,
                liveLookout = emptyList(),
                liveStartedAt = null,
                liveOutputAt = null,
                endState = if (failed) "error" else if (stopped) "stopped" else null,
                liveCards = keptCards.filter { it.key !in have },
            )
        }
        cursor.clear()
        refreshSideFacts()
        refreshQuestions()
    }

    /** Send a request held for another chat's model cache now (`POST /api/chat/run_anyway/{sid}`). */
    fun runAnyway() {
        val sid = _state.value.sessionId ?: return
        _state.update { it.copy(liveRunAnyway = false) }
        viewModelScope.launch {
            attempt { c.api.runAnyway(sid) }
                .onFailure { _state.update { s -> s.copy(error = "Run anyway failed: ${it.userText()}") } }
        }
    }

    fun stop() {
        if (groupJob?.isActive == true) { groupJob?.cancel(); return }
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            attempt { c.api.stop(sid, cursor.runId) }
                .onFailure { _state.update { s -> s.copy(error = "Stop failed: ${it.userText()}") } }
        }
    }

    // ── per-message actions ─────────────────────────────────────────

    private fun userBefore(key: String): ChatItem.User? {
        val idx = _state.value.items.indexOfFirst { it.key == key }
        return _state.value.items.take(maxOf(idx, 0)).lastOrNull { it is ChatItem.User } as? ChatItem.User
    }

    fun copy(text: String) = effect(ChatEffect.Copy(text))

    /** Regenerate the latest answer: truncate from its user message, then resend it (chat/index.js:7842-7929). */
    fun regenerate(item: ChatItem.Assistant) {
        val sid = _state.value.sessionId ?: return
        val user = userBefore(item.key) ?: return
        resendFrom(sid, user, user.text, "regenerate")
    }

    /** Resend a user message (chat/index.js:7757-7813). */
    fun resend(item: ChatItem.User) {
        val sid = _state.value.sessionId ?: return
        resendFrom(sid, item, item.text, "resend")
    }

    /** Edit and send: truncate this message and everything below, then send the new text (chat/index.js:7562-7702). */
    fun editAndSend(item: ChatItem.User, newText: String, keepAttachments: List<String>? = null) {
        val sid = _state.value.sessionId ?: return
        resendFrom(sid, item, newText, "edit", keepAttachments)
    }

    /**
     * The edit's Branch / New chat (chat/index.js:7728): a new chat with the history before this message (or an empty
     * one when it is the first), then the edited text is sent there; this chat keeps its later messages.
     */
    fun editAndBranch(item: ChatItem.User, newText: String, keepAttachments: List<String>) {
        val sid = _state.value.sessionId ?: return
        if (_state.value.running) return
        launchSafe("Could not branch") {
            val items = _state.value.items
            val idx = items.indexOfFirst { it.key == item.key }
            val prev = items.take(maxOf(idx, 0)).lastOrNull { it is ChatItem.User || it is ChatItem.Assistant }
            val out = if (prev == null) extras.branchEmpty(sid) else {
                val dbId = (prev as? ChatItem.Assistant)?.dbId ?: (prev as? ChatItem.User)?.dbId
                actionsApi.branch(sid, dbId, if (prev is ChatItem.User) "user" else "ai", items.drop(items.indexOf(prev) + 1).count { it is ChatItem.User })
            }
            val id = out.s("id") ?: run { snack("Branch failed"); return@launchSafe }
            PendingChatSends.put(id, PendingChatSends.Pending(newText, _state.value.agentMode, keepAttachments))
            snack("Branched: ${out.s("name") ?: "new chat"}")
            effect(ChatEffect.OpenChat(id))
        }
    }

    /** How many messages a resend/edit of [item] replaces ("Send replaces the N messages below"). */
    fun messagesBelow(item: ChatItem): Int {
        val items = _state.value.items
        val idx = items.indexOfFirst { it.key == item.key }
        return if (idx < 0) 0 else items.drop(idx + 1).count { it is ChatItem.User || it is ChatItem.Assistant }
    }

    private fun resendFrom(sid: String, user: ChatItem.User, text: String, reason: String, attachments: List<String>? = null) {
        if (_state.value.running) return
        launchSafe("Could not $reason") {
            val id = checkNotNull(user.dbId) { NOT_SAVED_YET }
            actionsApi.truncate(sid, id, reason)
            loadHistory()
            sendInternal(text, _state.value.agentMode, null, attachments ?: user.attachments.mapNotNull { it.id }, vmFields(), showBubble = true)
        }
    }

    /** Branch from here: `POST /api/session/{sid}/branch`, then open the new chat (static/js/chat/branch.js:47). */
    fun branch(item: ChatItem) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not branch") {
            val dbId = (item as? ChatItem.Assistant)?.dbId ?: (item as? ChatItem.User)?.dbId
            val items = _state.value.items
            val idx = items.indexOfFirst { it.key == item.key }
            val usersAfter = items.drop(idx + 1).count { it is ChatItem.User }
            val out = actionsApi.branch(sid, dbId, if (item is ChatItem.User) "user" else "ai", usersAfter)
            out.s("id")?.let { effect(ChatEffect.OpenChat(it)) } ?: snack("Branch failed")
        }
    }

    /** Rewrite shorter / Explain simpler on the latest answer (`POST /api/rewrite`, chat/index.js:8726-8766). */
    fun rewrite(item: ChatItem.Assistant, simpler: Boolean) {
        val sid = _state.value.sessionId ?: return
        if (item.key != _state.value.latestAssistantKey) return
        launchSafe("Rewrite failed") {
            _state.update { it.copy(liveStatus = if (simpler) "Explaining simpler" else "Rewriting shorter", running = true) }
            try {
                actionsApi.rewrite(sid, item.answerText(), if (simpler) EXPLAIN_SIMPLER else REWRITE_SHORTER)
            } finally {
                _state.update { it.copy(running = false, liveStatus = null) }
            }
            loadHistory()
        }
    }

    /**
     * Delete with Undo: an answer goes with its user message, a user message with the answers below it up to
     * the next user message (the web deletes the whole turn, chat/index.js:8470-8619).
     */
    fun delete(item: ChatItem) {
        val sid = _state.value.sessionId ?: return
        val items = _state.value.items
        val idx = items.indexOfFirst { it.key == item.key }
        if (idx < 0) return
        val ids = mutableListOf<String>()
        when (item) {
            is ChatItem.Assistant -> {
                userBefore(item.key)?.dbId?.let(ids::add)
                item.dbId?.let(ids::add)
            }
            is ChatItem.User -> {
                item.dbId?.let(ids::add)
                items.drop(idx + 1).takeWhile { it !is ChatItem.User }.filterIsInstance<ChatItem.Assistant>().mapNotNull { it.dbId }.forEach(ids::add)
            }
            else -> return
        }
        if (ids.isEmpty()) return
        if (_state.value.running) {
            snack("Wait for the reply to finish, or stop it first.")
            return
        }
        launchSafe("Delete failed") {
            val r = actionsApi.deleteMessages(sid, ids)
            loadHistory()
            val n = r.i("deleted") ?: ids.size
            val token = r.s("undo")
            if (token != null) {
                val u = DeleteUndo(token, n, System.currentTimeMillis() + DELETE_UNDO_MS)
                saveDeleteUndo(sid, u)
                _state.update { it.copy(deleteUndo = u) }
            }
            snack(if (n > 1) "$n messages deleted" else "Message deleted", if (token != null) "Undo" else null) { undoDelete() }
        }
    }

    /** `POST /api/session/{sid}/restore-messages {undo}`; 410 once the 10 minutes are over (src/chat/routes/history.py:740-780). */
    fun undoDelete() {
        val sid = _state.value.sessionId ?: return
        val u = _state.value.deleteUndo ?: return
        launchSafe("Could not restore") {
            try {
                actionsApi.restoreMessages(sid, u.token)
                snack("Restored")
            } catch (e: ApiException) {
                if (e.status == 410) snack("Too late to undo; the messages are gone.") else snack("Could not restore: ${e.userText()}")
            }
            saveDeleteUndo(sid, null)
            _state.update { it.copy(deleteUndo = null) }
            loadHistory()
        }
    }

    private fun readDeleteUndo(sid: String): DeleteUndo? {
        val raw = undoPrefs.getString(sid, null) ?: return null
        val parts = raw.split('|')
        val until = parts.getOrNull(2)?.toLongOrNull() ?: return null
        if (until <= System.currentTimeMillis()) { undoPrefs.edit().remove(sid).apply(); return null }
        return DeleteUndo(parts[0], parts.getOrNull(1)?.toIntOrNull() ?: 1, until)
    }

    private fun saveDeleteUndo(sid: String, u: DeleteUndo?) {
        undoPrefs.edit().apply { if (u == null) remove(sid) else putString(sid, "${u.token}|${u.count}|${u.untilMs}") }.apply()
    }

    /** "Undo delete" is offered only while the server still keeps the rows. */
    fun deleteUndoLive(): Boolean = (_state.value.deleteUndo?.untilMs ?: 0) > System.currentTimeMillis()

    /** Retry a failed turn: resend the user message before it (chat/renderer.js:4328 retryFailedTurn → chat/index.js:7760). */
    fun retry(item: ChatItem) {
        val user = when (item) {
            is ChatItem.User -> item
            else -> userBefore(item.key)
        } ?: return
        resend(user)
    }

    /** Save to wiki (chat/branch.js:60): `save-answer`, then "Saved to wiki: <title>" with Open. */
    fun saveToWiki(item: ChatItem.Assistant) {
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            try {
                val page = actionsApi.saveAnswer(sid, item.dbId, item.answerText()).o("page")
                val path = page.s("path")
                snack("Saved to wiki: ${page.s("title") ?: "page"}", if (path != null) "Open" else null) {
                    path?.let { effect(ChatEffect.OpenFeature("notes", it)) }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack("Save failed: ${e.userText()}")
            }
        }
    }

    /** Export as Markdown (`/api/session/{sid}/export?fmt=md`, the web's `/chats export`), shared as text. */
    fun exportMarkdown() {
        val sid = _state.value.sessionId ?: return
        launchSafe("Export failed") {
            effect(ChatEffect.Share(_state.value.title ?: "Chat", actionsApi.exportMarkdown(sid)))
        }
    }

    /** Remove one granted tool with Undo (trust/grants.js:41-66). */
    fun removeGrant(g: ToolGrant) {
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            val token = try {
                actionsApi.removeGrant(sid, g.name).s("undo_token")
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack("Could not remove ${g.label}"); return@launch
            }
            refreshSideFacts()
            snack("${g.label} no longer offered in this chat", if (token != null) "Undo" else null) { token?.let { restoreGrants(sid, listOf(it)) } }
        }
    }

    /** Remove all: one remove per tool, Undo restores newest first (trust/grants.js:271-300). */
    fun removeAllGrants() {
        val sid = _state.value.sessionId ?: return
        val list = _state.value.grants
        viewModelScope.launch {
            val tokens = mutableListOf<String>()
            try {
                list.forEach { g -> actionsApi.removeGrant(sid, g.name).s("undo_token")?.let(tokens::add) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack("Could not remove the tools")
            }
            refreshSideFacts()
            if (tokens.isNotEmpty()) {
                snack("${tokens.size} tool${if (tokens.size == 1) "" else "s"} no longer offered in this chat", "Undo") { restoreGrants(sid, tokens.asReversed()) }
            }
        }
    }

    private fun restoreGrants(sid: String, tokens: List<String>) {
        viewModelScope.launch {
            try {
                tokens.forEach { actionsApi.restoreGrant(sid, it) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiException) {
                snack(if (e.status == 404 || e.status == 409) "Nothing to undo: already put back or gone" else "Could not undo")
            } catch (e: Exception) {
                snack("Could not undo")
            }
            refreshSideFacts()
        }
    }

    /** The pause banner's Continue (chat/autonomy.js `resumeChat`). */
    fun goOn() {
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            try {
                actionsApi.resumeChat(sid)
                _state.update { it.copy(work = it.work.copy(pause = null, words = "")) }
                snack(GOES_ON)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack("$NOT_CONTINUED: ${e.userText()}")
            }
        }
    }

    /** Continue a cut-off or stopped answer (chat/renderer.js:4306 CONTINUE_TEXT, merge chat/index.js:5981). */
    fun continueAnswer() {
        mergeAfterTurn = true
        sendInternal(CONTINUE_TEXT, _state.value.agentMode, null, emptyList(), vmFields(), showBubble = false)
    }

    /** "Reached the N-step limit" Continue (chat/index.js:4785-4815): the web's exact text, user bubble hidden. */
    fun continueAfterStepLimit() {
        sendInternal(STEP_LIMIT_TEXT, true, null, emptyList(), vmFields(), showBubble = false)
    }

    /** Save as template with the name the user gave (vault/promptTemplates.js:151): "Saved: use it with /t <name>". */
    fun saveAsTemplate(item: ChatItem.User, name: String) = launchSafe("Could not save the template") {
        val title = name.trim().ifBlank { item.text.lineSequence().first().take(60).ifBlank { "Template" } }
        actionsApi.saveTemplate(title, item.text)
        snack("Saved: use it with /t $title")
    }

    /** One manifest part's full text (`GET /api/session/{sid}/prompt-part/{hash}`). */
    suspend fun promptPart(hash: String): String? {
        val sid = _state.value.sessionId ?: return null
        return attempt { actionsApi.promptPart(sid, hash).s("text") }.getOrNull()
    }

    // ── answer extras ───────────────────────────────────────────────

    /** Where an item sits for the branch-point APIs (chat/branch.js:34): its id, else anchor + users after it. */
    private fun point(item: ChatItem): Triple<String?, String, Int> {
        val items = _state.value.items
        val idx = items.indexOfFirst { it.key == item.key }
        val dbId = (item as? ChatItem.Assistant)?.dbId ?: (item as? ChatItem.User)?.dbId
        return Triple(dbId, if (item is ChatItem.User) "user" else "ai", items.drop(idx + 1).count { it is ChatItem.User })
    }

    /** Edit an answer's saved text (`/edit-message`, chat/index.js:8641): "Message edited". */
    fun editAnswer(item: ChatItem.Assistant, text: String) {
        val sid = _state.value.sessionId ?: return
        val id = item.dbId ?: run { snack("Cannot edit: message ID not found"); return }
        if (text == item.answerText()) return
        launchSafe("Edit failed") {
            extras.editMessage(sid, id, text)
            loadHistory()
            snack("Message edited")
        }
    }

    /** A card the chat shows until the reload brings it (a skill draft). */
    private fun addLiveCard(card: Card) = _state.update { s -> s.copy(liveCards = s.liveCards.filter { it.key != card.key } + card) }

    /** Save as skill (skills/actions.js:56): a skill draft from this exchange as a draft card. */
    fun saveAsSkill(item: ChatItem.Assistant) {
        val sid = _state.value.sessionId ?: return
        val (id, anchor, after) = point(item)
        snack("Drafting a skill from this answer\u2026")
        viewModelScope.launch {
            try {
                val d = extras.learnSkill(sid, id, anchor, after).o("draft")?.let(CardParser::draft)
                if (d != null) addLiveCard(d) else snack("No skill drafted")
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("No skill drafted: ${e.userText()}") }
        }
    }

    /** The "Update which skill?" list (skills/actions.js:89): used in this answer first. */
    suspend fun skillsForUpdate(item: ChatItem.Assistant): List<JsonObject>? {
        val sid = _state.value.sessionId ?: return null
        val (id, anchor, after) = point(item)
        return try {
            val skills = extras.skillsForAnswer(sid, id, anchor, after).a("skills").mapNotNull { it.obj() }
            if (skills.isEmpty()) { snack("You have no skills of your own yet; use Save as skill."); null } else skills.sortedByDescending { it.b("used") }
        } catch (e: CancellationException) { throw e } catch (e: Exception) { snack(e.userText("Could not list the skills")); null }
    }

    /** Update skill (skills/actions.js:69): the review's proposed changes as a draft card, or "unchanged". */
    fun updateSkill(item: ChatItem.Assistant, name: String, focus: String) {
        val sid = _state.value.sessionId ?: return
        val (id, anchor, after) = point(item)
        snack("Reviewing $name\u2026")
        viewModelScope.launch {
            try {
                val out = extras.refineSkill(sid, name, focus, id, anchor, after)
                out.s("unchanged")?.let { snack(it); return@launch }
                out.o("draft")?.let(CardParser::draft)?.let(::addLiveCard) ?: snack("No update proposed")
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("No update proposed: ${e.userText()}") }
        }
    }

    /** Read aloud / Stop (speech/tts.js). */
    fun readAloud(item: ChatItem.Assistant) {
        if (_state.value.speakingKey == item.key) { tts.stop(); return }
        viewModelScope.launch {
            val av = attempt { tts.availability(c.api) }.getOrNull()?.also { ttsAv = it } ?: ttsAv
                ?: run { snack("Read aloud failed: could not load the voice settings"); return@launch }
            try { tts.speak(c.api, item.key, item.answerText(), av, _state.value.sessionId) } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("Read aloud failed: ${e.userText()}") }
        }
    }

    /** Pause / Resume the answer being read. */
    fun pauseReading() {
        if (_state.value.speakingPaused) {
            val av = ttsAv ?: return
            viewModelScope.launch {
                try { tts.resume(c.api, av) } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("Read aloud failed: ${e.userText()}") }
            }
        } else tts.pause()
    }

    /** "Switch to Generalist (can use tools)" and other persona chips (agent/personaChooser.js select). */
    fun switchPersonaTo(personaId: String) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not switch") {
            val r = actionsApi.switchPersona(sid, personaId)
            _state.update { it.copy(persona = r.o("persona").s("name") ?: it.persona, personaChatMode = false) }
            loadHistory()
            refreshSideFacts()
        }
    }

    /** Undo of a persona handoff marker in the history (agent/personaChooser.js buildHandoffCard "Undo"). */
    fun undoHandoff(markerId: String) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not undo the switch") {
            val r = endpoints.undoHandoff(sid, markerId)
            _state.update { it.copy(persona = r.o("persona").s("name") ?: it.persona) }
            loadHistory()
            refreshSideFacts()
        }
    }

    /** "Attach image to new prompt" (chat/renderer.js:2543): the image as a new upload, a chip in the composer. */
    fun attachImage(b: Block.Image) {
        val sid = _state.value.sessionId
        viewModelScope.launch {
            try {
                val env = dev.outis.app.feature.chat.render.ChatEnv(c.api, c.api.baseUrlNow())
                val bytes = env.imageBytes(env.absolute(b.url)) ?: throw IllegalStateException("image not loaded")
                val mime = dev.outis.app.feature.chat.render.sniffMime(bytes)
                val base = (b.prompt ?: "generated-image").take(36).replace(Regex("[^a-zA-Z0-9_-]+"), "-").trim('-').ifEmpty { "generated-image" }
                val id = extras.uploadImage(sid, "$base.${mime.substringAfter('/').replace("jpeg", "jpg")}", mime, bytes) ?: throw IllegalStateException("no upload id")
                dev.outis.app.core.platform.ComposerPrefill.attachments.tryEmit(sid to listOf(id))
                snack("Image attached")
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("Could not attach image") }
        }
    }

    /** Delete image (chat/renderer.js "Delete image"): to Trash with Undo; a chat image without a gallery id just hides. */
    fun deleteImage(b: Block.Image) {
        val id = b.imageId ?: run { hideImage(b.url); return }
        viewModelScope.launch {
            try {
                val token = extras.deleteImage(id)
                hideImage(b.url)
                trashSnack("Image moved to Trash", "wiki_images", token != null) {
                    viewModelScope.launch { attempt { extras.restoreImage(token!!) }.onSuccess { loadHistory() }.onFailure { snack("Could not restore") } }
                }
            } catch (e: ApiException) {
                if (e.status == 404) hideImage(b.url) else snack("Delete failed")
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("Delete failed") }
        }
    }

    private fun hideImage(url: String) = _state.update { s ->
        s.copy(items = s.items.map { if (it is ChatItem.Assistant && it.blocks.any { b -> b is Block.Image && b.url == url }) it.copy(blocks = it.blocks.filterNot { b -> b is Block.Image && b.url == url }) else it })
    }

    /** Sensitive-info blur on this phone (chat/censor.js; default off). */
    fun setCensor(on: Boolean) = setDisplay { it.copy(blur = on) }

    /** Settings > Appearance's chat display switches, shared with the web (`web_view` pref, [ChatDisplayPrefs]). */
    fun setDisplay(change: (ChatDisplayPrefs.Values) -> ChatDisplayPrefs.Values) {
        viewModelScope.launch { ChatDisplayPrefs.set(c.appContext, c.api, change) }
    }

    /** "Write a recap" (`/recap [focus]`, chat/summaries.js runRecap). */
    fun writeRecap(focus: String = "") {
        val sid = _state.value.sessionId ?: return
        _state.update { it.copy(recapBusy = true) }
        viewModelScope.launch {
            try {
                val d = extras.recap(sid, focus).o("draft")
                _state.update { it.copy(recap = d ?: it.recap) }
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack(e.userText("No recap written")) }
            _state.update { it.copy(recapBusy = false) }
        }
    }

    /** Fork keeping the first [keep] messages (`/chats fork N`, chat/index.js:8103): opens the fork. */
    fun fork(keep: Int) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Fork failed") {
            val out = extras.fork(sid, keep.coerceAtLeast(0))
            onSessionCreated(sid)
            snack("Forked \u2192 ${out.s("name") ?: "new chat"}")
            out.s("id")?.let { effect(ChatEffect.OpenChat(it)) }
        }
    }

    /** The messages you sent here, oldest first (`/messages`; slash and "!" commands left out). */
    fun sentMessages(): List<ChatItem.User> =
        _state.value.items.filterIsInstance<ChatItem.User>().filter { !it.text.trimStart().startsWith("/") && !it.text.trimStart().startsWith("!") && it.text.isNotBlank() }

    /**
     * Rewind (`/undo`, `/messages`, chat/slashCommands.js:1312 `_rewindTo`): remove [user] and everything after it, its
     * text goes back into the composer, "Rewound the chat" with Undo.
     */
    fun rewindTo(user: ChatItem.User) {
        val sid = _state.value.sessionId ?: return
        if (_state.value.running) { snack("An answer is still running; stop it first."); return }
        launchSafe("Rewind failed") {
            val id = checkNotNull(user.dbId) { NOT_SAVED_YET }
            val token = extras.rewind(sid, id).s("undo_token")
            loadHistory()
            dev.outis.app.core.platform.ComposerPrefill.requests.tryEmit(sid to user.text)
            if (token != null) snack("Rewound the chat", "Undo") {
                launchSafe("Could not undo the rewind") {
                    extras.untruncate(sid, token)
                    loadHistory()
                    snack("Restored")
                }
            } else snack("Rewound the chat")
        }
    }

    fun jumpTo(key: String) = effect(ChatEffect.ScrollTo(key))

    /** Export as Markdown, JSON, plain text or HTML (`/chats export`, chat/slashCommands.js:497), shared as a file. */
    fun exportAs(fmt: String) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Export failed") {
            effect(ChatEffect.Share(_state.value.title ?: "Chat", extras.export(sid, fmt)))
        }
    }

    /** "PDF" in the chat menu: the HTML export, printed (save as PDF in Android's print dialog). */
    fun printChat() {
        val sid = _state.value.sessionId ?: return
        launchSafe("Print failed") { effect(ChatEffect.Print(_state.value.title ?: "Chat", extras.export(sid, "html"))) }
    }

    /** "File chat" (sandbox/notebookJobs.js:491 fileChat): a run of the wiki's File chats automation; its card shows below. */
    fun fileChat() {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not file the chat") {
            drawerApi.fileChat(sid)
            snack("Filing into the wiki; progress shows below the chat.")
            refreshRuns(sid)
        }
    }

    /** The context popup's per-chat switches (chat/index.js:594-690). */
    fun setChatSwitch(which: String, on: Boolean) {
        val sid = _state.value.sessionId ?: return
        val label = mapOf("memory-extraction" to "Memory extraction", "memory-injection" to "Memory injection", "skill-injection" to "Skills in this chat")[which] ?: which
        viewModelScope.launch {
            try {
                extras.setChatSwitch(sid, which, on)
                val key = which.replace('-', '_') + "_enabled"
                _state.update { s -> s.copy(contextData = s.contextData?.let { JsonObject(it + (key to JsonPrimitive(on))) }) }
                snack("$label ${if (on) "on" else "off"} for this chat")
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("Could not save ${label.lowercase()}: ${e.userText()}") }
        }
    }

    /** Temperature for this chat (chat/contextHeader.js `_saveChatGenerationSettings`); only the changed field is sent. */
    fun setGeneration(change: GenerationChange) {
        val sid = _state.value.sessionId ?: return
        viewModelScope.launch {
            try {
                val r = extras.setGeneration(sid, change)
                _state.update { s -> s.copy(contextData = (s.contextData ?: JsonObject(emptyMap())).let { JsonObject(it + r) }) }
            } catch (e: CancellationException) { throw e } catch (e: Exception) { snack("Could not save chat settings: ${e.userText()}") }
        }
    }

    override fun onCleared() {
        tts.shutdown()
        super.onCleared()
    }

    // ── chat menu ───────────────────────────────────────────────────

    fun rename(name: String) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not rename") {
            c.api.renameSession(sid, name.trim())?.let { snack(it) }
            _state.update { it.copy(title = name.trim()) }
            onSessionCreated(sid)
        }
    }

    fun compact() {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not compact") {
            val r = actionsApi.compact(sid)
            loadHistory()
            snack("Compacted ${r.i("summarized") ?: 0} messages")
        }
    }

    fun copyChat() {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not copy") {
            val resp = c.api.get("/api/history/$sid", mapOf("thinking" to thinkingParam(), "text_only" to "true"))
            effect(ChatEffect.Copy(withContext(Dispatchers.Default) { copyTranscript(resp.jsonOrEmpty()) }))
        }
    }

    /** Delete goes to Trash with Undo (src/data/routes/trash.py:58/66). */
    fun deleteChat() {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not delete the chat") {
            actionsApi.trash(sid)
            onSessionCreated(sid)
            effect(ChatEffect.OpenChat(null))
            trashSnack("Chat moved to Trash", "chats", true) {
                launchSafe("Could not restore") { actionsApi.untrash(sid); onSessionCreated(sid); effect(ChatEffect.OpenChat(sid)) }
            }
        }
    }

    fun cancelWakeup(w: JsonObject) {
        val sid = w.s("session_id") ?: _state.value.sessionId ?: return
        val wid = w.s("id") ?: return
        launchSafe("Could not cancel") {
            endpoints.cancelWakeup(sid, wid)
            _state.update { s -> s.copy(wakeups = s.wakeups.filter { it.s("id") != wid }) }
            snack("Loop cancelled", "Undo") { launchSafe("Could not restore") { endpoints.restoreWakeup(sid, wid) } }
        }
    }

    // ── recap card ──────────────────────────────────────────────────

    fun recapUse() = recap { sid, id ->
        val out = cardsApi.useSummary(sid, id)
        snack("Recap in use: ${out.i("summarized") ?: 0} earlier messages archived")
        loadHistory()
    }
    fun recapDismiss() = recap { sid, id -> cardsApi.dismissSummary(sid, id) }
    fun recapEdit(content: String) = recap { sid, id -> cardsApi.editSummary(sid, id, content) }

    private fun recap(block: suspend (String, String) -> Unit) {
        val sid = _state.value.sessionId ?: return
        val id = _state.value.recap?.s("id") ?: return
        launchSafe("Recap") {
            block(sid, id)
            _state.update { it.copy(recap = attempt { cardsApi.summaries(sid).o("draft") }.getOrNull()) }
        }
    }

    // ── cards (CardActions) ─────────────────────────────────────────

    private fun replaceCard(card: Card) {
        _state.update { s ->
            s.copy(
                items = s.items.map { if (it is ChatItem.CardItem && it.card.key == card.key) it.copy(card = card) else it },
                liveCards = s.liveCards.map { if (it.key == card.key) card else it },
            )
        }
    }

    /** The held tool row of an answered approval card stops reading "needs approval" right away. */
    private fun markHeldRows(approvalId: String, decision: String) {
        fun fix(blocks: List<Block>) = blocks.map { b ->
            if (b is Block.Tool && b.approvalId == approvalId && b.state == ToolState.HELD) HistoryMapper.answered(b, decision) else b
        }
        _state.update { s ->
            s.copy(
                items = s.items.map { if (it is ChatItem.Assistant && it.blocks.any { b -> b is Block.Tool && b.approvalId == approvalId }) it.copy(blocks = fix(it.blocks)) else it },
                live = fix(s.live),
            )
        }
    }

    /** Answers resume the turn through the chat_stream continuation (empty message, never "continue"). */
    private fun resumeTurn(fields: Map<String, String>) {
        val sid = _state.value.sessionId ?: return
        if (_state.value.running) {
            snack("A turn is running in this chat; answer the card when it ends.")
            return
        }
        _state.update { it.copy(liveCards = emptyList()) }
        // No plan_state: a resumed turn runs with the chat's stored state (sending one would overwrite it).
        val send = ChatSend(sessionId = sid, message = "", agentMode = true, fields = vmFields(fields))
        cursor.clear()
        runStream(c.api.chatStreamSeq(send), replay = false)
    }

    override fun approval(card: Card.Approval, decision: String, reason: String?) {
        replaceCard(card.copy(resolved = decision))
        markHeldRows(card.approvalId, decision)
        resumeTurn(CardResume.approvalFields(card.approvalId, decision, reason))
    }

    /**
     * A question card answered here: the formatted answer is this chat's message, tied by `question_id`; while the
     * turn runs, `POST /api/questions/{id}/answer` instead (the server steers it in).
     */
    override fun answerQuestion(card: dev.outis.app.feature.questions.QuestionCard, answers: dev.outis.app.feature.questions.QAnswers) {
        val qc = dev.outis.app.feature.questions.QuestionCards
        val running = _state.value.running
        if (!running || card.id.isBlank()) {
            putQuestion(qc.localAnswered(card, answers))
            sendInternal(dev.outis.app.feature.questions.QuestionForm.format(card.questions, answers), _state.value.agentMode, null, emptyList(),
                vmFields(qc.chatFields(card.id)), showBubble = true)
            return
        }
        viewModelScope.launch {
            try {
                questionsApi.answer(card.id, answers)?.let(::putQuestion)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack("Not answered: ${e.userText()}")
                refreshQuestions()
            }
        }
    }

    /** `POST /api/questions/{id}/dismiss`: the asker hears it as the user's message. */
    override fun dismissQuestion(card: dev.outis.app.feature.questions.QuestionCard, skip: Boolean) {
        if (card.id.isBlank()) return
        viewModelScope.launch {
            try {
                questionsApi.dismiss(card.id, skip)?.let(::putQuestion)
                delay(500)
                if (streamJob?.isActive != true) { loadHistory(); reattachIfRunning() }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack("Not dismissed: ${e.userText()}")
                refreshQuestions()
            }
        }
    }

    /** Sends [text] as the user's message (a rewrite card's request). */
    override fun answerForm(text: String) {
        sendInternal(text, _state.value.agentMode, null, emptyList(), vmFields(), showBubble = true)
    }

    override fun planNoteAction(planId: String, note: JsonObject, action: String, onPlan: (JsonObject) -> Unit) {
        val noteId = note.s("id") ?: return
        viewModelScope.launch {
            try {
                PlanCalls.noteAction(c.api, planId, noteId, action).o("plan")?.let(onPlan)
                if (action == "remove") {
                    snack("${PlanCalls.kindLabel(note.s("kind"))} removed from the plan", "Undo") {
                        viewModelScope.launch { attempt { PlanCalls.noteAction(c.api, planId, noteId, "restore") }.getOrNull()?.o("plan")?.let(onPlan) }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                snack(PlanCalls.errorText(e))
            }
        }
    }

    override fun openPlanPanel() = effect(ChatEffect.OpenDrawer("plan"))

    override fun personaSwitch(card: Card.Persona) {
        val sid = _state.value.sessionId ?: return
        val id = card.toId ?: return
        launchSafe("Could not switch") {
            val r = actionsApi.switchPersona(sid, id)
            _state.update { it.copy(persona = r.o("persona").s("name") ?: card.toName) }
            loadHistory()
        }
    }

    override fun draftResolve(card: Card.Draft, decision: String, args: JsonObject?, reason: String?, remember: String?) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not answer the card") {
            try {
                val next = cardsApi.resolveDraft(card.draftId, CardResume.draftResolveBody(sid, decision, card.digest, reason, args, remember))
                val parsed = CardParser.draft(next)
                if (parsed != null) replaceCard(parsed.copy(raw = JsonObject(parsed.raw + ("stale" to JsonPrimitive(false)))))
                next.s("error")?.let { snack(it) }
                if (CardResume.draftResumes(next.s("status"), parsed?.informational == true)) {
                    resumeTurn(CardResume.resumeFields("draft", card.draftId))
                }
            } catch (e: CardChangedException) {
                snack(e.userText("This card changed since you saw it: review it again."))
                refreshDraft(card)
            }
        }
    }

    override fun draftUndo(card: Card.Draft) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not undo") {
            cardsApi.undoDraft(card.draftId, sid).let { CardParser.draft(it) }?.let(::replaceCard) ?: refreshDraft(card)
        }
    }

    override fun refreshDraft(card: Card.Draft) {
        viewModelScope.launch {
            attempt { cardsApi.draft(card.draftId) }.getOrNull()?.let { CardParser.draft(it) }?.let(::replaceCard)
        }
    }

    /** Approve and run (plans/card.js:285-300): approve, switch to agent mode, send the web's carry-out message. */
    override fun planApprove(card: Card.Plan) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not approve the plan") {
            // its run starts it: goal, helpers and walk with it
            dev.outis.app.feature.projects.RunChats.get(sid)?.takeIf { card.brief }?.let { run ->
                dev.outis.app.feature.projects.RunApi(api).start(run.projectId)
                cardsApi.plan(card.planId).let(CardParser::plan)?.let(::replaceCard)
                return@launchSafe
            }
            val r = cardsApi.approvePlan(card.planId, sid)
            r.o("plan")?.let(CardParser::plan)?.let(::replaceCard)
            ChatTypes.changed.tryEmit(sid)
            val ev = r.o("persona_event")
            val planPersona = ev.o("persona").s("id")?.takeIf { ev.s("type") == "persona_switch" }
            _state.update { it.copy(agentMode = true, persona = if (planPersona != null) ev.o("persona").s("name") ?: it.persona else it.persona) }
            sendInternal(CardResume.carryOutPlanMessage(card.title), true, null, emptyList(),
                vmFields(planPersona?.let { mapOf("preset_id" to it) } ?: emptyMap()), showBubble = true)
        }
    }

    /** Edit opens the plan's page in the page editor; the host decides how (FeatureContext or the web). */
    override fun planEdit(card: Card.Plan) {
        launchSafe("Could not open the plan") {
            val path = card.notePath ?: cardsApi.planNote(card.planId).o("page").s("path")
            if (path != null) effect(ChatEffect.OpenFeature("notes", dev.outis.app.feature.notes.NotesTarget.editArg(path))) else snack("The plan can't be edited (is the wiki off?)")
        }
    }

    override fun planDrop(card: Card.Plan) = launchSafe("Could not drop the plan") {
        val r = cardsApi.dropPlan(card.planId)
        r.o("plan")?.let(CardParser::plan)?.let(::replaceCard)
        if (r.b("goal_paused")) snack("Plan dropped: the goal waits for you. Write what to change, or press Continue")
    }

    override fun planChange(card: Card.PlanChange, approve: Boolean, reason: String?) = launchSafe("Could not answer the plan change") {
        try {
            cardsApi.answerPlanChange(card.planId, CardResume.planChangeBody(card.changeId, approve, reason))
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            val stale = StaleCard.closeText(e) ?: throw e
            _state.update { StaleCard.drop(it, card.key) }
            snack(stale)
            return@launchSafe
        }
        replaceCard(card)
        resumeTurn(CardResume.resumeFields("plan_change", card.changeId))
    }

    override fun personaUndo(card: Card.Persona) {
        val sid = _state.value.sessionId ?: return
        val marker = card.markerId ?: return
        launchSafe("Could not undo the switch") {
            val r = endpoints.undoHandoff(sid, marker)
            _state.update { it.copy(persona = r.o("persona").s("name") ?: it.persona) }
            loadHistory()
        }
    }

    /** Undo of the agent's switch, or accepting its suggestion: the accepted type starts with the line's text. */
    override fun chatTypeLine(card: Card.ChatType) {
        val sid = _state.value.sessionId ?: return
        val marker = card.markerId ?: return
        launchSafe(if (card.suggested) "Could not switch" else "Could not undo the switch") {
            val r = try {
                api.postJson("/api/plans/state/$sid/lines/$marker/${if (card.suggested) "accept" else "undo"}").jsonOrEmpty()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // nothing left to undo: the line says so from now on
                if (!card.suggested && (e as? ApiException)?.status == 409) loadHistory()
                throw e
            }
            replaceCard(card.copy(done = r.o("line").s("done") ?: if (card.suggested) "accepted" else "undone"))
            ChatTypes.changed.tryEmit(sid)
            val send = r.s("send")?.takeIf { card.suggested && it.isNotBlank() }
            if (send == null) loadHistory()
            else if (_state.value.running) dev.outis.app.core.platform.ComposerPrefill.requests.tryEmit(sid to send)
            else sendInternal(send, true, null, emptyList(), vmFields(emptyMap()), showBubble = true)
        }
    }

    override fun openWeb(path: String) = effect(ChatEffect.OpenWeb(path))

    override fun openFeature(key: String, arg: String?) = effect(ChatEffect.OpenFeature(key, arg))

    /** Save as new version (agent/draftCard.js:426): `on_conflict: new_version` keeps both in the document's history. */
    override fun draftSaveNewVersion(card: Card.Draft) {
        val sid = _state.value.sessionId ?: return
        launchSafe("Could not save") {
            val next = cardsApi.resolveDraft(card.draftId, CardResume.draftResolveBody(sid, "save", card.digest, onConflict = "new_version"))
            CardParser.draft(next)?.let(::replaceCard)
            next.s("error")?.let { snack(it) }
            if (CardResume.draftResumes(next.s("status"), CardParser.draft(next)?.informational == true)) resumeTurn(CardResume.resumeFields("draft", card.draftId))
        }
    }

    companion object {
        private const val NOT_SAVED_YET = "This message is not saved yet. Reload the chat and try again."
        private const val TAG = "ChatViewModel"
        /** A cut request may still be on its way: asked again after this. */
        private const val RECEIVED_AGAIN_MS = 1000L
        const val HISTORY_PAGE = 30
        /** MESSAGE_UNDO_SECONDS (src/constants.py). */
        const val DELETE_UNDO_MS = 600_000L
        private const val MAX_PAGE = 100
        const val CONTINUE_TEXT = "Continue from where you left off."
        const val STEP_LIMIT_TEXT = "You hit the step limit before finishing — the task is not complete. Continue from exactly where you left off and keep going until it is done. Do NOT repeat work already done."
        const val REWRITE_SHORTER = "Rewrite your last response to be shorter and more concise. Keep the key information but cut the fluff."
        const val EXPLAIN_SIMPLER = "Explain your last response in simpler terms. Use plain language and short sentences."
        private const val CENSOR_KEY = "sensitive_blur"
    }
}

/** A decision card answered elsewhere (pure, JVM-tested): the server's stale 409 closes it instead of an error line. */
object StaleCard {
    /** The words a closing card shows ([dev.outis.app.core.network.Decisions]); null when [e] is not the stale answer. */
    fun closeText(e: Throwable?): String? =
        if (dev.outis.app.core.network.Decisions.isStale(e)) dev.outis.app.core.network.Decisions.staleText(e) else null

    /** [s] without the card [key] (history row and live card). */
    fun drop(s: ChatState, key: String): ChatState = s.copy(
        items = s.items.filterNot { it is ChatItem.CardItem && it.card.key == key },
        liveCards = s.liveCards.filterNot { it.key == key },
    )
}
