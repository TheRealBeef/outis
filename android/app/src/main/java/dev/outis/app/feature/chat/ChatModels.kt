package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.HistoryMessage
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.StreamEvent
import dev.outis.app.core.network.textOrNull
import dev.outis.app.feature.chat.cards.Card
import dev.outis.app.feature.chat.cards.CardParser
import dev.outis.app.feature.chat.render.VISUAL_MAKERS
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull

/** A piece of an assistant reply, in the order it happened. */
sealed interface Block {
    data class Text(val markdown: String) : Block
    data class Thinking(val text: String, val seconds: String? = null) : Block
    data class Tool(
        val name: String,
        val label: String?,
        val output: String?,
        val state: ToolState,
        /** What was run (command / arguments), shown in the details sheet. */
        val input: String? = null,
        /** Unified diff text of a write (tool_output `diff.text`). */
        val diff: String? = null,
        /** Verdict words, e.g. "auto-approved", "blocked by reviewer". */
        val verdict: String? = null,
        val callId: String? = null,
        /** `ask_user.approval_id` of a call held on an approval card; its row follows the answer. */
        val approvalId: String? = null,
        /** The whole tool event: review panel, `describe`, screenshot, Undo, the item it touched. */
        val raw: JsonObject? = null,
    ) : Block
    data class Image(
        val url: String,
        val prompt: String?,
        /** Gallery id (`image_id`): Open in gallery, Delete. */
        val imageId: String? = null,
        val model: String? = null,
        val size: String? = null,
        val quality: String? = null,
    ) : Block
    /** A message you sent while the agent worked, at the step it reached the agent (chat/renderer.js:509 buildSteerBubble). */
    data class Steer(val text: String, val id: String?,
                     /** `meta.question_answers`: answered from a question card (web answerBubble.js). */
                     val questionAnswers: dev.outis.app.feature.projects.QuestionAnswers? = null) : Block
    /** A one-line notice inside the turn (agent guard, budget, Server check, Lookout note). */
    data class Note(
        val text: String,
        val kind: String,
        val detail: String? = null,
        val retry: Boolean = false,
        /** Server check items (`{text, args, result, why, call_id, mark}`, chat/renderer.js:4036 serverCheckNode). */
        val items: List<JsonObject> = emptyList(),
        /** The Server check note's own kind (`unverified_claims`, `cut_off`, ...). */
        val checkKind: String? = null,
    ) : Block
}

enum class ToolState { RUNNING, DONE, FAILED, HELD }

data class Attachment(val id: String?, val name: String, val mime: String?, val size: Long? = null, val visionModel: String? = null) {
    val isImage: Boolean get() = mime?.startsWith("image/") == true ||
        Regex("\\.(png|jpe?g|gif|webp|bmp)$", RegexOption.IGNORE_CASE).containsMatchIn(name)
}

data class Source(val title: String, val url: String?, val summary: String? = null) {
    /** chat/renderer.js buildSourcesBox: the host without "www.". */
    val domain: String get() = url?.let { attempt { java.net.URI(it).host?.removePrefix("www.") }.getOrNull() ?: it }.orEmpty()
}

/**
 * Context given to the model with a message (`metadata.injected_context` on the user row) or during an answer
 * (`metadata.lookout_notes`, live): one collapsed line, label · sender · preview (chat/renderer.js:546 buildInjectedContextNode).
 */
data class InjectedLine(val label: String, val sender: String, val text: String, val meta: String, val lookout: Boolean) {
    companion object {
        private val senders = mapOf("you" to "sent by you", "lookout" to "sent by Lookout", "answer" to "Lookout\u2019s answer, sent by you")

        fun of(o: JsonObject, live: Boolean): InjectedLine? {
            val text = o.s("text")?.takeIf { it.isNotEmpty() } ?: return null
            val round = o.i("round")?.takeIf { it > 0 } ?: 0
            val closing = o.b("closing")
            val after = o.i("after")?.takeIf { it > 0 }
            val sender = when {
                closing -> "after the answer"
                live -> if (round > 0) "at round $round" else "during the turn"
                after != null -> "on the previous answer (turn $after)"
                else -> senders[o.s("sender")].orEmpty()
            }
            val liveMeta = when {
                closing -> "Given to the agent after it wrote this answer (one closing round)"
                round == 1 -> "Given to the agent before its first step (round 1)"
                round > 0 -> "Given to the agent at round $round of this answer"
                else -> "Given to the agent at a step of this answer"
            }
            val size = o.i("size") ?: text.length
            return InjectedLine(o.s("label") ?: "Context", sender, text, (if (live) liveMeta else "Given to the model with this message") + " \u00b7 $size characters", o.s("source") == "lookout")
        }

        fun list(items: List<JsonElement>, live: Boolean): List<InjectedLine> = items.mapNotNull { it.obj()?.let { o -> of(o, live) } }
    }
}

/** The muted line above a turn the agent continued by itself (chat/renderer.js:481 buildContinuationLine). */
fun continuationText(c: JsonObject): String {
    if (c.s("origin") in setOf("guided", "question")) return "Started by you"
    val origin = when (c.s("origin")) {
        "plan" -> "with the approved plan"
        "helper" -> "after a helper finished"
        else -> c.s("trigger") ?: "by itself"
    }
    val k = c.i("loop_k") ?: 0
    val n = c.i("loop_n") ?: 0
    val note = c.s("note")?.trim().orEmpty()
    return "Continued $origin" + (if (k > 0 && n > 0) " \u00b7 $k of $n" else "") + if (note.isNotEmpty() && c.s("origin") == "agent") " \u2014 \u201c$note\u201d" else ""
}

/** Footer facts of a saved answer (metadata keys: chat/renderer.js:3083 displayMetrics, chat/turnStatus.js:549). */
data class AnswerMeta(
    val finishedAt: String? = null,
    val model: String? = null,
    val contextPercent: Double? = null,
    val contextLength: Int? = null,
    val requestTokens: Int? = null,
    val outputTokens: Int? = null,
    val costUsd: Double? = null,
    /** `metadata.prompt_manifest`: "What the model saw" (static/js/agent/promptManifestView.js:25). */
    val manifest: JsonObject? = null,
    val webSources: List<Source> = emptyList(),
    val memories: List<String> = emptyList(),
    /** `memories_used` with their type (profile / recalled), chat/renderer.js:2893. */
    val usedMemories: List<dev.outis.app.feature.chat.render.UsedMemory> = emptyList(),
    /** `research_sources` / `research_findings` (chat/renderer.js:4856-4862). */
    val researchSources: List<Source> = emptyList(),
    val findings: List<Source> = emptyList(),
    /** `metadata.persona` (agent/personaChooser.js `_decorate`: a label when it differs from the previous answer's). */
    val personaId: String? = null,
    val personaName: String? = null,
    /** `metadata.edited`: "[Message edited]" (chat/renderer.js:4940). */
    val edited: Boolean = false,
    /** A Server check `cut_off` note offering "continue" (src/tools/runtime/server_check.py:766). */
    val cutOff: Boolean = false,
    val cancelled: Boolean = false,
    /** Outis restarted in the middle of this answer. */
    val cutByRestart: Boolean = false,
    val resumed: Boolean = false,
    val toolSchemaNames: List<String> = emptyList(),
    val requestedModel: String? = null,
    val endpointId: String? = null,
    val endpointLabel: String? = null,
    val requestedEndpointId: String? = null,
    val requestedEndpointLabel: String? = null,
    /** BRAND_NAME label (`source == "slash"` or a compacted row, chat/renderer.js:4772). */
    val brandLabel: Boolean = false,
    val research: Boolean = false,
    val groupModel: String? = null,
    val responseTime: Double? = null,
    val tokensPerSecond: Double? = null,
    val tpsComputed: Boolean = false,
    val ttft: Double? = null,
    val inputTokens: Int? = null,
    val estimated: Boolean = false,
    val prepTime: Double? = null,
    val modelWaitTime: Double? = null,
    val toolSchemaCount: Int? = null,
    val agentRounds: Int? = null,
    val toolCalls: Int? = null,
    val prepBreakdown: List<Pair<String, Double>> = emptyList(),
)

/** A context ref sent with a user message: `metadata.refs = [{kind, id, label}]` (src/agent/context/refs.py:35-54). */
data class SentRef(val kind: String, val id: String, val label: String)

sealed interface ChatItem {
    val key: String

    data class User(
        override val key: String,
        val text: String,
        val attachments: List<Attachment>,
        val dbId: String? = null,
        val turnEndError: String? = null,
        /** `metadata.timestamp` (chat/renderer.js:1926 roleTimestamp). */
        val timestamp: String? = null,
        /** `interaction_mode` / `mode`: agent, chat or research (chat/renderer.js:1943 userModePill). */
        val mode: String? = null,
        val autoEscalated: Boolean = false,
        /** "Automation prompt" instead of "You" (automation_run / source cron, chat/renderer.js:4790). */
        val automationPrompt: Boolean = false,
        val refs: List<SentRef> = emptyList(),
        /** `metadata.injected_context`: what the model was given with this message. */
        val injected: List<InjectedLine> = emptyList(),
        /** `metadata.question_answers`: answered from a question card, shown instead of [text]. */
        val questionAnswers: dev.outis.app.feature.projects.QuestionAnswers? = null,
    ) : ChatItem

    data class Assistant(
        override val key: String,
        val blocks: List<Block>,
        val stopped: Boolean = false,
        val dbId: String? = null,
        val meta: AnswerMeta = AnswerMeta(),
        /** `metadata.lookout_notes`: Lookout notes given during this answer, shown above it. */
        val lookoutNotes: List<InjectedLine> = emptyList(),
        /** `metadata.continuation`: "Continued by itself ..." above the turn. */
        val continuation: String? = null,
        /** A persona label: this answer's persona differs from the previous answer's. */
        val personaTag: String? = null,
        /** The answer ended with `[[needs-tools]]` (stripped from the text). */
        val needsTools: Boolean = false,
    ) : ChatItem

    data class System(override val key: String, val text: String) : ChatItem

    /** Compaction marker (`compacted` / `compaction_event`) or a persona handoff (`handoff`) system row. */
    data class Marker(override val key: String, val kind: String, val text: String, val meta: JsonObject, val dbId: String?) : ChatItem

    data class CardItem(override val key: String, val card: Card) : ChatItem
}

/**
 * Leading `<think>...</think>` blocks the server left inside a text (history rows whose reply would
 * otherwise be empty, src/chat/request.py:1644-1651; agent round texts). Only the well-formed
 * leading case is split; the full tag zoo is server-side normalisation (design §2.3). Kept as the
 * fallback until the server advertises `thinking_split`.
 */
object ThinkSplit {
    private val open = Regex("^\\s*<think(?:\\s+time=\"([^\"]*)\")?>", RegexOption.IGNORE_CASE)

    data class Result(val thinking: List<Pair<String, String?>>, val rest: String)

    fun split(text: String): Result {
        var s = text
        val found = mutableListOf<Pair<String, String?>>()
        while (true) {
            val m = open.find(s) ?: break
            val close = s.indexOf("</think>", m.range.last + 1, ignoreCase = true)
            if (close < 0) {
                found += s.substring(m.range.last + 1).trim() to m.groupValues[1].ifEmpty { null }
                s = ""
                break
            }
            found += s.substring(m.range.last + 1, close).trim() to m.groupValues[1].ifEmpty { null }
            s = s.substring(close + "</think>".length)
        }
        return Result(found.filter { it.first.isNotEmpty() }, s.trimStart())
    }
}

/** Lookout closing-round markers (server `LOOKOUT_FOLLOWUP_MARK` / `LOOKOUT_NOOP_TOKEN`): never shown, live or saved. */
object LookoutMarks {
    private val re = Regex("\\[\\[(?:no-)?follow-up]][ \\t]*", RegexOption.IGNORE_CASE)

    fun strip(text: String): String = if (!text.contains("[[")) text else re.replace(text, "").trim()
}

/** One saved message, read loosely: `{role, content, metadata}` (src/chat/routes/history.py:400-413). */
data class HistoryRow(val role: String, val content: String, val meta: JsonObject) {
    val dbId: String? get() = meta.s("_db_id")

    companion object {
        fun from(m: HistoryMessage): HistoryRow {
            val meta = m.metadata?.let { attempt { OutisJson.encodeToJsonElement(dev.outis.app.core.network.HistoryMetadata.serializer(), it) as JsonObject }.getOrNull() }
            return HistoryRow(m.role, contentText(m.content), meta ?: JsonObject(emptyMap()))
        }

        fun from(o: JsonObject): HistoryRow = HistoryRow(o.s("role") ?: "", contentText(o["content"]), o.o("metadata") ?: JsonObject(emptyMap()))

        /** Content is a string, null, or (rarely) a list of parts; flatten to text. */
        fun contentText(c: JsonElement?): String = when (c) {
            null -> ""
            is JsonPrimitive -> c.textOrNull().orEmpty()
            is JsonArray -> c.joinToString("\n") { part ->
                (part as? JsonObject)?.get("text")?.textOrNull() ?: (part as? JsonPrimitive)?.textOrNull().orEmpty()
            }
            else -> c.toString()
        }
    }
}

/** A page of `GET /api/history/{id}?limit=&offset=`, kept loose so new metadata keys reach the mapper. */
data class HistoryChunk(
    val rows: List<HistoryRow>,
    val offset: Int,
    val total: Int,
    val hasMoreBefore: Boolean,
    val name: String?,
) {
    companion object {
        fun parse(o: JsonObject): HistoryChunk = HistoryChunk(
            rows = o.a("history").mapNotNull { it.obj()?.let(HistoryRow::from) },
            offset = o.i("offset") ?: 0,
            total = o.i("total") ?: 0,
            hasMoreBefore = o.b("has_more_before"),
            name = o.s("name"),
        )
    }
}

/**
 * Upward paging, as the web does (static/js/chat/sessions.js:267-312): the older page is
 * `offset' = max(0, offset - limit)`, `limit' = offset - offset'`, and goes above the loaded rows.
 */
object HistoryPaging {
    fun olderRequest(offset: Int, limit: Int): Pair<Int, Int>? {
        if (offset <= 0) return null
        val next = maxOf(0, offset - limit)
        return next to (offset - next)
    }

    /** Older rows go first; a row already loaded (same `_db_id`) is not repeated. */
    fun merge(older: List<HistoryRow>, loaded: List<HistoryRow>): List<HistoryRow> {
        val have = loaded.mapNotNull { it.dbId }.toHashSet()
        return older.filter { it.dbId == null || it.dbId !in have } + loaded
    }
}

object HistoryMapper {

    fun map(messages: List<HistoryMessage>): List<ChatItem> = mapRows(messages.map(HistoryRow::from))

    /** The model's own marker asking for a tool persona (agent/personaChooser.js:19). */
    const val NEEDS_TOOLS = "[[needs-tools]]"

    fun mapRows(rows: List<HistoryRow>): List<ChatItem> {
        val out = mutableListOf<ChatItem>()
        var prevPersona: String? = null
        rows.forEachIndexed { i, r ->
            val key = r.dbId ?: "h$i"
            when (r.role) {
                "user" -> out += ChatItem.User(
                    key, r.content, attachments(r.meta), r.dbId,
                    turnEndError = if (r.meta.s("turn_end") == "error") r.meta.s("turn_end_error") ?: "The turn failed" else null,
                    timestamp = r.meta.s("timestamp"),
                    mode = (r.meta.s("interaction_mode") ?: r.meta.s("mode"))?.lowercase()?.takeIf { it in setOf("agent", "chat", "research") },
                    autoEscalated = r.meta.b("auto_escalated"),
                    automationPrompt = r.meta.containsKey("automation_run") && r.meta["automation_run"] !is kotlinx.serialization.json.JsonNull || r.meta.s("source") == "cron",
                    refs = refs(r.meta),
                    injected = InjectedLine.list(r.meta.a("injected_context"), live = false),
                    questionAnswers = dev.outis.app.feature.projects.QuestionAnswers.parse(r.meta),
                )
                "assistant" -> {
                    val meta = answerMeta(r.meta)
                    val blocks = assistantBlocks(r)
                    val needsTools = blocks.any { it is Block.Text && it.markdown.contains(NEEDS_TOOLS) }
                    val pid = meta.personaId
                    val tag = if (pid != null && prevPersona != null && pid != prevPersona) meta.personaName ?: pid.removePrefix("persona:") else null
                    if (pid != null) prevPersona = pid
                    out += ChatItem.Assistant(
                        key, if (needsTools) blocks.map { if (it is Block.Text) Block.Text(it.markdown.replace(NEEDS_TOOLS, "").trimEnd()) else it } else blocks,
                        stopped = r.meta.b("stopped"), dbId = r.dbId, meta = meta,
                        lookoutNotes = InjectedLine.list(r.meta.a("lookout_notes"), live = true),
                        continuation = r.meta.o("continuation")?.let(::continuationText),
                        personaTag = tag,
                        needsTools = needsTools,
                    )
                    val laterUser = rows.drop(i + 1).any { it.role == "user" }
                    CardParser.fromToolEvents(r.meta.a("tool_events").mapNotNull { it.obj() }, laterUser).forEach { c ->
                        out += ChatItem.CardItem("$key-card-${c.key}", c)
                    }
                }
                "system" -> marker(key, r)?.let { out += it } ?: run {
                    if (r.content.isNotBlank()) out += ChatItem.System(key, r.content)
                }
            }
        }
        return latestStudioCards(out)
    }

    /** One storyboard / timeline card per board in the chat: the one at the turn that last showed it (as the web). */
    fun latestStudioCards(items: List<ChatItem>): List<ChatItem> {
        val last = HashMap<String, Int>()
        items.forEachIndexed { i, it -> ((it as? ChatItem.CardItem)?.card as? Card.Studio)?.let { c -> last[c.key] = i } }
        if (last.isEmpty()) return items
        return items.filterIndexed { i, it -> ((it as? ChatItem.CardItem)?.card as? Card.Studio)?.let { c -> last[c.key] == i } ?: true }
    }

    /** LazyColumn keys must be unique (a repeat crashes the chat): a repeated key gets `#n`. */
    fun uniqueKeys(items: List<ChatItem>): List<ChatItem> {
        val seen = HashMap<String, Int>()
        return items.map { item ->
            val n = seen.merge(item.key, 1, Int::plus)!!
            if (n == 1) item else withKey(item, "${item.key}#$n")
        }
    }

    private fun withKey(item: ChatItem, key: String): ChatItem = when (item) {
        is ChatItem.User -> item.copy(key = key)
        is ChatItem.Assistant -> item.copy(key = key)
        is ChatItem.System -> item.copy(key = key)
        is ChatItem.Marker -> item.copy(key = key)
        is ChatItem.CardItem -> item.copy(key = key)
    }

    private fun marker(key: String, r: HistoryRow): ChatItem? {
        val m = r.meta
        return when {
            m.o("chat_type") != null -> CardParser.chatType(m.o("chat_type")!!, r.dbId)?.let { ChatItem.CardItem(key, it) }
            m.o("handoff") != null -> ChatItem.Marker(key, "handoff", r.content, m, r.dbId)
            m.b("compacted") || m.containsKey("compaction_event") -> ChatItem.Marker(key, "compaction", r.content, m, r.dbId)
            else -> null
        }
    }

    fun attachments(meta: JsonObject): List<Attachment> = meta.a("attachments").mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        Attachment(o.s("id"), o.s("name") ?: "file", o.s("mime"), (o["size"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toLong(), o.s("vision_model"))
    }

    fun refs(meta: JsonObject): List<SentRef> = meta.a("refs").mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        val id = o.s("id") ?: return@mapNotNull null
        SentRef(o.s("kind") ?: "note", id, o.s("label")?.takeIf { it.isNotBlank() } ?: id)
    }

    fun answerMeta(m: JsonObject): AnswerMeta {
        fun d(k: String) = (m[k] as? JsonPrimitive)?.let { it.doubleOrNull ?: it.contentOrNull?.toDoubleOrNull() }
        val sc = m.a("server_check").mapNotNull { it.obj() }
        return AnswerMeta(
            finishedAt = m.s("timestamp"),
            model = m.s("model") ?: m.s("actual_model"),
            contextPercent = d("context_percent"),
            contextLength = m.i("context_length"),
            requestTokens = m.i("request_context_tokens") ?: m.i("input_tokens"),
            outputTokens = m.i("output_tokens"),
            costUsd = d("cost_usd"),
            manifest = m.o("prompt_manifest")?.takeIf { it.a("parts").isNotEmpty() },
            webSources = sources(m.a("web_sources")),
            memories = m.a("memories_used").mapNotNull { e ->
                val o = e.obj() ?: return@mapNotNull (e as? JsonPrimitive)?.contentOrNull
                o.s("text") ?: o.s("content") ?: o.s("title") ?: o.s("id")
            },
            usedMemories = usedMemories(m.a("memories_used")),
            researchSources = sources(m.a("research_sources")),
            findings = sources(m.a("research_findings")),
            personaId = m.o("persona").s("id"),
            personaName = m.o("persona").s("name"),
            edited = m.b("edited"),
            cutOff = sc.any { it.s("kind") == "cut_off" && it.a("actions").any { a -> (a as? JsonPrimitive)?.contentOrNull == "continue" } },
            cancelled = m.b("cancelled"),
            cutByRestart = m.s("stopped_by") == "restart",
            resumed = m.b("resumed"),
            toolSchemaNames = m.a("tool_schema_names").mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
            requestedModel = m.s("requested_model") ?: m.s("selected_model"),
            endpointId = m.s("endpoint_id"),
            endpointLabel = m.s("endpoint_label"),
            requestedEndpointId = m.s("requested_endpoint_id"),
            requestedEndpointLabel = m.s("requested_endpoint_label"),
            brandLabel = m.s("source") == "slash" || m.b("compacted"),
            research = m.b("research") || m.b("research_clarification"),
            groupModel = m.s("group_model"),
            responseTime = d("response_time"),
            tokensPerSecond = d("tokens_per_second"),
            tpsComputed = m.s("tps_source") == "computed",
            ttft = d("client_ttft") ?: d("time_to_first_token"),
            inputTokens = m.i("input_tokens"),
            estimated = m.containsKey("usage_source") && m.s("usage_source") != "real",
            prepTime = d("agent_prep_time"),
            modelWaitTime = d("agent_model_wait_time"),
            toolSchemaCount = m.i("tool_schema_count"),
            agentRounds = m.i("agent_rounds"),
            toolCalls = m.i("tool_calls"),
            prepBreakdown = m.o("agent_prep_breakdown")?.entries?.mapNotNull { (k, v) ->
                (v as? JsonPrimitive)?.doubleOrNull?.let { k.replace('_', ' ') to it }
            }.orEmpty(),
        )
    }

    fun sources(list: List<JsonElement>): List<Source> = list.mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        val url = o.s("url") ?: o.s("link") ?: o.s("href")
        Source(o.s("title") ?: o.s("name") ?: url ?: return@mapNotNull null, url, o.s("summary"))
    }

    fun usedMemories(list: List<JsonElement>): List<dev.outis.app.feature.chat.render.UsedMemory> = list.mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull (e as? JsonPrimitive)?.contentOrNull?.let { dev.outis.app.feature.chat.render.UsedMemory("recalled", it) }
        val t = o.s("text") ?: o.s("content") ?: o.s("title") ?: return@mapNotNull null
        dev.outis.app.feature.chat.render.UsedMemory(o.s("type") ?: "recalled", t)
    }

    /**
     * Port of the saved-reply layout in static/js/chat/renderer.js:4413-4620, simplified: round texts
     * with the tool rows of each round after them; the saved content replaces the last non-empty round
     * text; `metadata.thinking` goes first; generated images follow their round.
     */
    /** A steer item (`steer_messages[i]`, `steer_taken` items): text, id, its `meta` answers. */
    fun steerBlock(o: JsonObject): Block.Steer =
        Block.Steer(o.s("text").orEmpty(), o.s("id"), dev.outis.app.feature.projects.QuestionAnswers.parse(o.o("meta")))

    fun assistantBlocks(r: HistoryRow): List<Block> {
        val md = r.meta
        val content = r.content
        val out = mutableListOf<Block>()
        val roundThinking = md.a("round_thinking").map { (it as? JsonPrimitive)?.contentOrNull.orEmpty() }
        val perRound = roundThinking.any { it.isNotBlank() }
        if (!perRound) md.s("thinking")?.takeIf { it.isNotBlank() }?.let { out += Block.Thinking(it.trim(), md.s("thinking_time")) }
        val toolEvents = md.a("tool_events").mapNotNull { it.obj() }
        val roundTexts = md.a("round_texts").map { (it as? JsonPrimitive)?.contentOrNull.orEmpty() }.toMutableList()
        val multi = toolEvents.isNotEmpty() || roundTexts.size > 1
        val steers = md.a("steer_messages").mapNotNull { it.obj() }.filter { !it.s("text").isNullOrBlank() }
            .groupBy { (it.i("round") ?: 1).coerceAtLeast(1) }.toSortedMap().toMutableMap()
        fun steerUpTo(r: Int) {
            steers.keys.filter { it <= r }.sorted().forEach { k -> steers.remove(k)?.forEach { out += steerBlock(it) } }
        }
        if (!multi) {
            steerUpTo(Int.MAX_VALUE)
            if (perRound) roundThinking.filter { it.isNotBlank() }.forEach { out += Block.Thinking(it.trim(), md.s("thinking_time")) }
            addText(out, content)
            serverCheckNotes(md, out)
            return out
        }
        if (content.isNotBlank()) {
            val last = roundTexts.indexOfLast { it.isNotBlank() }
            if (last >= 0) roundTexts[last] = content else roundTexts += content
        }
        val byRound = toolEvents.groupBy { it.i("round") ?: 1 }
        val maxRound = maxOf(byRound.keys.maxOrNull() ?: 0, roundTexts.size, if (perRound) roundThinking.size else 0)
        val first = if (byRound[0].isNullOrEmpty()) 1 else 0
        for (round in first..maxRound) {
            steerUpTo(round)
            if (round >= 1 && perRound) roundThinking.getOrNull(round - 1)?.takeIf { it.isNotBlank() }?.let { out += Block.Thinking(it.trim(), null) }
            if (round >= 1) roundTexts.getOrNull(round - 1)?.let { addText(out, it) }
            byRound[round]?.forEach { ev ->
                out += toolBlock(ev)
                imageOf(ev)?.let { out += it }
            }
        }
        steerUpTo(Int.MAX_VALUE)
        serverCheckNotes(md, out)
        return out
    }

    /** Server check notes (chat/renderer.js:4036 serverCheckNode); `actions: ["retry"]` gets a Retry button. */
    fun serverCheckNote(n: JsonObject): Block.Note? = n.s("label")?.let {
        Block.Note(
            it, "server_check", n.s("detail"), retry = n.a("actions").any { a -> (a as? JsonPrimitive)?.contentOrNull == "retry" },
            items = n.a("items").mapNotNull { e -> e.obj() ?: (e as? JsonPrimitive)?.contentOrNull?.let { t -> JsonObject(mapOf("text" to JsonPrimitive(t))) } },
            checkKind = n.s("kind"),
        )
    }

    private fun serverCheckNotes(md: JsonObject, out: MutableList<Block>) {
        md.a("server_check").mapNotNull { it.obj() }.forEach { n -> serverCheckNote(n)?.let { out += it } }
    }

    private fun addText(out: MutableList<Block>, text: String) {
        val split = ThinkSplit.split(text)
        split.thinking.forEach { (t, secs) -> out += Block.Thinking(t, secs) }
        if (split.rest.isNotBlank()) out += Block.Text(split.rest.trim())
    }

    /** generatedImageResult (static/js/chat/generatedImageResult.js:2-13). */
    fun imageOf(ev: JsonObject): Block.Image? {
        if (ev.containsKey("error") && ev["error"] !is kotlinx.serialization.json.JsonNull) return null
        val exit = ev.i("exit_code")
        if (exit != null && exit != 0) return null
        fun img(o: JsonObject, url: String) = Block.Image(url, o.s("image_prompt"), o.s("image_id"), o.s("image_model") ?: o.s("model"), o.s("image_size") ?: o.s("size"), o.s("image_quality") ?: o.s("quality"))
        ev.s("image_url")?.let { return img(ev, it) }
        if (ev.s("tool") !in setOf("generate_image", "edit_image") + VISUAL_MAKERS) return null
        val res = attempt { OutisJson.parseToJsonElement(ev.s("output") ?: return null) as? JsonObject }.getOrNull() ?: return null
        val url = res.s("image_url") ?: return null
        return img(res, url)
    }

    fun toolBlock(ev: JsonObject): Block.Tool {
        val status = toolStatus(ev)
        return Block.Tool(
            name = ev.s("tool") ?: "tool",
            label = toolLabel(ev),
            output = ev.s("output"),
            state = status.state,
            input = ev.s("command") ?: ev.o("args")?.toString() ?: ev.o("arguments")?.toString(),
            diff = ev.o("diff")?.s("text"),
            verdict = status.text,
            callId = ev.s("call_id"),
            approvalId = ev.o("ask_user")?.takeIf { it.s("kind") == "tool_approval" }?.s("approval_id"),
            raw = ev,
        )
    }

    /**
     * The row's plain-words line: `describe` (a string, or src/tools/describe.py's `{asked}` object,
     * chat/renderer.js toolDescribeParts), else the command. Never `desc`: that is the loop's status
     * line ("change_task: APPROVAL REQUIRED", src/agent/loop.py), which the web does not show.
     */
    fun toolLabel(ev: JsonObject): String? =
        ev.s("describe")?.takeIf { it.isNotBlank() }
            ?: ev.o("describe")?.s("asked")?.takeIf { it.isNotBlank() }
            ?: ev.s("command")?.takeIf { it.isNotBlank() }

    data class ToolStatus(val state: ToolState, val text: String)

    private fun resolvedOf(ask: JsonObject?): String? =
        ask?.s("resolved")?.takeIf { it.isNotBlank() && it != "false" }

    /** A call held for an approval card, not yet answered (chat/renderer.js `_needsApproval`). */
    fun needsApproval(ev: JsonObject): Boolean {
        val ask = ev.o("ask_user")
        if (resolvedOf(ask) != null) return false
        return ev.b("approval_required") || ask.s("kind") == "tool_approval"
    }

    private val reviewSuffix = mapOf(
        "run" to "auto-approved",
        "ask" to "flagged by review",
        "failed" to "review unavailable",
        "block" to "by reviewer",
        "blocked_list" to "hard rule",
        "fix" to "by reviewer",
        "user" to "approved by you",
        "rule" to "remembered approval",
        "rule_deny" to "you denied (remembered)",
        "grant" to "allowed in this chat",
    )

    /**
     * Row state and verdict words, as the web's `toolStatus` (chat/renderer.js): a call held on an
     * approval card reads "needs approval" (not "done") until answered, then "approved by you ·
     * done" or "denied by you".
     */
    fun toolStatus(ev: JsonObject): ToolStatus {
        val exit = ev.i("exit_code")
        val ok = !ev.b("blocked") && (exit == null || exit == 0)
        if (ev.b("held")) return ToolStatus(ToolState.HELD, "waits for a plan")
        val ask = ev.o("ask_user")
        val answer = if (ask.s("kind") == "tool_approval") resolvedOf(ask) else null
        if (answer == "deny") return ToolStatus(ToolState.FAILED, "denied by you")
        if (answer != null) {
            return when {
                !ev.b("approved") -> ToolStatus(ToolState.DONE, "approved by you")
                ok -> ToolStatus(ToolState.DONE, "approved by you · done")
                else -> ToolStatus(ToolState.FAILED, "approved by you · failed")
            }
        }
        if (ev.b("stopped")) return ToolStatus(ToolState.FAILED, if (ev.b("not_run")) "stopped before it ran" else "stopped")
        if (ev.b("not_run")) return ToolStatus(ToolState.HELD, "not run · batch stopped at approval")
        if (ev.b("unrunnable")) return ToolStatus(ToolState.FAILED, "blocked · can't run in this chat")
        val review = ev.o("review")
        val action = if (review.b("failed")) "failed" else review.s("action").orEmpty()
        val (state, text) = when {
            needsApproval(ev) || action == "ask" || action == "failed" -> ToolState.HELD to "needs approval"
            action == "block" || action == "blocked_list" || action == "rule_deny" -> ToolState.FAILED to "blocked"
            action == "fix" -> ToolState.FAILED to "sent back"
            ok -> ToolState.DONE to "done"
            else -> ToolState.FAILED to "failed"
        }
        val suffix = reviewSuffix[action]
        return ToolStatus(state, if (suffix != null) "$text · $suffix" else text)
    }

    /** Verdict words for a tool row (see [toolStatus]). */
    fun verdictText(ev: JsonObject): String = toolStatus(ev).text

    /** A held row after its card is answered here, before the history reload brings the saved answer. */
    fun answered(t: Block.Tool, decision: String): Block.Tool =
        if (decision == "deny") t.copy(state = ToolState.FAILED, verdict = "denied by you")
        else t.copy(state = ToolState.DONE, verdict = "approved by you")
}

/**
 * Builds the live reply from stream events. Mirrors chat/index.js: thinking deltas open a thinking block,
 * text deltas extend the current text block, `agent_step` starts a new part (a cut answer goes on in its own), `final_response`
 * replaces the answer text, a `replacement_scope:"turn"` delta clears it, `retract_round_text` drops
 * a refused round's prose (keeping its tool rows).
 * Cards and markers met during the turn are collected in [cards] (rendered below the reply).
 */
class LiveTurn {
    private val list = mutableListOf<Block>()
    /** Text of the open last Text/Thinking block while deltas extend it; no per-delta string copy. */
    private var tail: StringBuilder? = null
    /** Current blocks (open block written back first). */
    val blocks: MutableList<Block> get() { settle(); return list }
    val cards = mutableListOf<Card>()
    var statusLabel: String? = null
        private set
    /** The line's wait may be skipped (Run anyway). */
    var runAnyway: Boolean = false
        private set
    var error: String? = null
        private set
    var savedId: String? = null
        private set
    var metrics: JsonObject? = null
        private set
    var webSources: List<Source> = emptyList()
        private set
    var memories: List<String> = emptyList()
        private set
    var usedMemories: List<dev.outis.app.feature.chat.render.UsedMemory> = emptyList()
        private set
    /** `injected_context`: what went to the model with the message just sent (shown under it). */
    var injected: List<InjectedLine> = emptyList()
        private set
    /** `lookout_note`s of this turn, shown above the answer as Lookout lines. */
    val lookoutNotes = mutableListOf<InjectedLine>()
    var roundsExhausted: Int? = null
        private set
    var cutOff: Boolean = false
        private set
    /** Unknown card-like events: shown as "needs a newer app" rows. */
    val unknownCards = mutableListOf<String>()
    private var newRound = false
    /** Where the open part begins in [list]: one part = one saved round text. */
    private var partStart = 0
    private var cutAnswer = false
    private var pendingRetract: String? = null
    private var pendingToolIdx: Int? = null

    fun apply(ev: StreamEvent): Boolean {
        if (ev !is StreamEvent.Delta) settle()
        when (ev) {
            is StreamEvent.Delta -> {
                if (ev.resetsTurn) {
                    settle()
                    list.removeAll { it is Block.Text }
                }
                if (ev.text.isEmpty()) return ev.resetsTurn
                if (newRound) { settle(); partStart = list.size }
                if (ev.thinking) {
                    if (list.lastOrNull() is Block.Thinking && !newRound) extend(ev.text)
                    else { settle(); list += Block.Thinking(ev.text) }
                } else {
                    pendingRetract?.let { t ->
                        settle()
                        removeText(t)
                        pendingRetract = null
                    }
                    if (cutAnswer) reopenCutAnswer()
                    if (list.lastOrNull() is Block.Text && !newRound) extend(ev.text)
                    else { settle(); list += Block.Text(ev.text) }
                }
                newRound = false
            }
            is StreamEvent.ToolStart -> {
                val reuse = pendingToolIdx?.takeIf { i -> !ev.pending && (list.getOrNull(i) as? Block.Tool)?.name == ev.tool }
                if (reuse != null) {
                    pendingToolIdx = null
                } else {
                    list += Block.Tool(ev.tool, ev.describe ?: ev.command, null, ToolState.RUNNING, input = ev.command, verdict = if (ev.pending) "checking" else null, callId = ev.callId)
                    pendingToolIdx = if (ev.pending) list.lastIndex else null
                }
                newRound = true
            }
            is StreamEvent.ToolReview -> {
                val idx = list.indexOfLast { it is Block.Tool && it.state == ToolState.RUNNING }
                if (idx >= 0) list[idx] = (list[idx] as Block.Tool).copy(verdict = ev.words)
            }
            is StreamEvent.ToolProgress -> {
                val idx = list.indexOfLast { it is Block.Tool && it.state == ToolState.RUNNING }
                if (idx >= 0 && !ev.tail.isNullOrBlank()) list[idx] = (list[idx] as Block.Tool).copy(output = ev.tail)
            }
            is StreamEvent.ToolOutput -> {
                val status = HistoryMapper.toolStatus(ev.raw)
                val idx = list.indexOfLast { it is Block.Tool && it.name == ev.tool && it.state == ToolState.RUNNING }
                val row = Block.Tool(
                    ev.tool, ev.describe ?: ev.command, ev.output, status.state,
                    input = ev.command, diff = ev.diff, verdict = status.text, callId = ev.callId,
                    approvalId = ev.raw.o("ask_user")?.takeIf { it.s("kind") == "tool_approval" }?.s("approval_id"),
                    raw = ev.raw,
                )
                if (idx >= 0) {
                    val old = list[idx] as Block.Tool
                    list[idx] = row.copy(label = row.label ?: old.label, input = row.input ?: old.input)
                } else {
                    list += row
                }
                HistoryMapper.imageOf(ev.raw)?.let { img -> if (list.none { it is Block.Image && it.url == img.url }) list += img }
                CardParser.fromToolEvents(listOf(ev.raw), laterUser = false).forEach(::addCard)
                newRound = true
            }
            is StreamEvent.GeneratedImage -> if (list.none { it is Block.Image && it.url == ev.url }) list += Block.Image(ev.url, ev.prompt)
            is StreamEvent.AgentStep -> if (ev.cutAnswer) cutAnswer = true else newRound = true
            is StreamEvent.FinalResponse -> {
                val idx = list.indexOfLast { it is Block.Text }
                if (ev.content.isNotBlank()) {
                    if (idx >= 0) list[idx] = Block.Text(ev.content) else list += Block.Text(ev.content)
                }
                if (ev.cutOff) cutOff = true
            }
            is StreamEvent.RetractRoundText -> {
                if (ev.current) {
                    val idx = list.indexOfLast { it is Block.Text }
                    if (idx >= 0 && sameProse((list[idx] as Block.Text).markdown, ev.text)) list.removeAt(idx)
                } else if (ev.pending) {
                    pendingRetract = ev.text
                } else {
                    removeText(ev.text)
                }
            }
            is StreamEvent.RoundTextMasked -> {
                val idx = list.indexOfLast { it is Block.Text }
                val text = ThinkSplit.split(ev.text).rest.trim()
                if (idx >= 0) {
                    list[idx] = Block.Text(text)
                    for (i in idx - 1 downTo partStart.coerceAtLeast(0)) if (list[i] is Block.Text) list.removeAt(i)
                } else if (text.isNotEmpty()) {
                    list += Block.Text(text)
                }
            }
            // Heartbeats carry an empty label while nothing waits: fall back to "Working", never a blank line.
            is StreamEvent.TurnStatus -> {
                statusLabel = ev.label?.ifBlank { null }
                runAnyway = ev.state == "cache_wait" && ev.action == "run_anyway"
            }
            is StreamEvent.Error -> error = ev.message
            is StreamEvent.Terminal -> {
                if (ev.failed) error = ev.message ?: "The turn failed"
                ev.data?.let { metrics = it }
            }
            is StreamEvent.Metrics -> metrics = ev.data
            is StreamEvent.MessageSaved -> savedId = ev.id
            is StreamEvent.WebSources -> webSources = HistoryMapper.sources(ev.items)
            is StreamEvent.MemoriesUsed -> {
                memories = ev.items.mapNotNull { e -> e.obj()?.let { it.s("text") ?: it.s("content") ?: it.s("title") } }
                usedMemories = HistoryMapper.usedMemories(ev.items)
            }
            is StreamEvent.Notice -> list += Block.Note(ev.text, ev.kind)
            is StreamEvent.RoundsExhausted -> roundsExhausted = ev.rounds ?: 0
            is StreamEvent.ServerCheck -> {
                ev.notes.forEach { n -> HistoryMapper.serverCheckNote(n)?.let { list += it } }
                if (ev.notes.any { it.s("kind") == "cut_off" }) cutOff = true
            }
            is StreamEvent.CardEvent -> when (ev.type) {
                "steer_taken" -> ev.raw.a("items").mapNotNull { it.obj() }.filter { !it.s("text").isNullOrBlank() }.forEach { item ->
                    val id = item.s("id")
                    if (id == null || list.none { it is Block.Steer && it.id == id }) list += HistoryMapper.steerBlock(item)
                    newRound = true
                }
                "injected_context" -> injected = InjectedLine.list(ev.raw.a("data"), live = false)
                "lookout_note" -> lookoutNotes += InjectedLine.list(ev.raw.a("data"), live = true)
                else -> CardParser.fromEvent(ev)?.let(::addCard) ?: return false
            }
            is StreamEvent.Unknown -> {
                if (StreamEvent.isCardLike(ev.type)) unknownCards += ev.type else return false
            }
            else -> return false
        }
        return true
    }

    /** Reasoning between the two halves of a cut answer goes above it, as in the saved reply. */
    private fun reopenCutAnswer() {
        cutAnswer = false
        settle()
        val at = list.indexOfLast { it is Block.Text }
        if (at < partStart || at == list.lastIndex || list.drop(at + 1).any { it !is Block.Thinking }) return
        list += list.removeAt(at)
    }

    private fun extend(text: String) {
        val sb = tail ?: when (val l = list.last()) {
            is Block.Text -> StringBuilder(l.markdown)
            is Block.Thinking -> StringBuilder(l.text)
            else -> error("no open text block")
        }.also { tail = it }
        sb.append(text)
    }

    /** Write the open block's text back into [list]; the next delta reopens it. */
    private fun settle() {
        val sb = tail ?: return
        tail = null
        list[list.lastIndex] = when (val l = list.last()) {
            is Block.Thinking -> l.copy(text = sb.toString())
            else -> Block.Text(sb.toString())
        }
    }

    private fun addCard(c: Card) {
        val i = cards.indexOfFirst { it.key == c.key }
        if (i >= 0) cards[i] = c else cards += c
    }

    private fun removeText(text: String) {
        val idx = list.indexOfFirst { it is Block.Text && sameProse(it.markdown, text) }
        if (idx >= 0) list.removeAt(idx)
    }

    fun reset() {
        tail = null
        list.clear()
        cards.clear()
        unknownCards.clear()
        statusLabel = null
        runAnyway = false
        error = null
        savedId = null
        metrics = null
        webSources = emptyList()
        memories = emptyList()
        usedMemories = emptyList()
        injected = emptyList()
        lookoutNotes.clear()
        roundsExhausted = null
        cutOff = false
        newRound = false
        partStart = 0
        cutAnswer = false
        pendingRetract = null
        pendingToolIdx = null
    }

    companion object {
        /** chat/index.js sameProse: whitespace-insensitive comparison of round prose. */
        fun sameProse(a: String, b: String): Boolean = norm(ThinkSplit.split(a).rest) == norm(ThinkSplit.split(b).rest)
        private val WS_RE = Regex("\\s+")
        private fun norm(s: String) = s.replace(WS_RE, " ").trim()
    }
}

/** [this] with the live turn's current blocks, cards and status (one publish of the streamed reply). */
fun ChatState.withLive(live: LiveTurn, now: Long): ChatState {
    val injected = live.injected
    val items = if (injected.isNotEmpty()) {
        val idx = items.indexOfLast { x -> x is ChatItem.User }
        if (idx >= 0 && (items[idx] as ChatItem.User).injected.isEmpty()) items.toMutableList().also { l -> l[idx] = (l[idx] as ChatItem.User).copy(injected = injected) } else items
    } else items
    val blocks = live.blocks
    val grew = blocks.size != this.live.size || blocks.lastOrNull() != this.live.lastOrNull()
    return copy(
        items = items,
        liveLookout = live.lookoutNotes.toList(),
        liveOutputAt = if (grew) now else liveOutputAt,
        live = blocks.normalisedForDisplay(),
        liveCards = live.cards.toList(),
        unknownCards = live.unknownCards.toList(),
        liveStatus = live.statusLabel,
        liveRunAnyway = live.runAnyway,
        roundsExhausted = live.roundsExhausted,
        error = live.error ?: error,
    )
}

/** Display blocks of a live turn: split leading `<think>` in text deltas the same way as history. */
fun List<Block>.normalisedForDisplay(): List<Block> = flatMap { b ->
    if (b is Block.Text && startsWithThink(b.markdown)) {
        val s = ThinkSplit.split(b.markdown)
        s.thinking.map { Block.Thinking(it.first, it.second) } + listOfNotNull(s.rest.takeIf { it.isNotBlank() }?.let(Block::Text))
    } else {
        listOf(b)
    }
}

private fun startsWithThink(s: String): Boolean {
    val i = s.indexOfFirst { !it.isWhitespace() }
    return i >= 0 && s.regionMatches(i, "<think", 0, 6, ignoreCase = true)
}

/** Plain transcript for "Copy chat" (the web joins "You: ..." / "AI: ..." with blank lines, chat/sessions.js:1158-1193). */
fun transcriptText(items: List<ChatItem>): String = items.mapNotNull { item ->
    when (item) {
        is ChatItem.User -> "You: ${item.text}"
        is ChatItem.Assistant -> item.blocks.filterIsInstance<Block.Text>().joinToString("\n\n") { LookoutMarks.strip(it.markdown) }.takeIf { it.isNotBlank() }?.let { "AI: $it" }
        else -> null
    }
}.joinToString("\n\n")

/**
 * Copy chat from a `GET /api/history/{sid}?text_only=true` body (role + content only). Same as the full read
 * except multi-round answers: only the saved final text, not the round texts between tool calls (as the web).
 */
fun copyTranscript(history: JsonObject): String = transcriptText(HistoryMapper.mapRows(HistoryChunk.parse(history).rows))

/** The answer text of an assistant item (Copy, Rewrite). */
fun ChatItem.Assistant.answerText(): String = blocks.filterIsInstance<Block.Text>().joinToString("\n\n") { LookoutMarks.strip(it.markdown) }

/** The answer header's model label, as the web (static/js/chat/renderer.js:1424-1500, 4772-4811). */
object ModelLabels {
    const val BRAND = "Outis"

    /** chat/renderer.js:1424 shortModel. */
    fun short(name: String?): String {
        if (name.isNullOrBlank()) return BRAND
        var s = name.substringAfterLast('/')
        s = s.replace(Regex("\\.gguf$", RegexOption.IGNORE_CASE), "")
        s = s.replace(Regex("-0000\\d-of-\\d+$"), "")
        s = s.replace(Regex("[-_](Q\\d[_A-Z\\d]*|F16|F32|BF16|fp16|fp32)$", RegexOption.IGNORE_CASE), "")
        if (s.length > 25) {
            s = Regex("^(.+?-\\d+[BbMm])").find(s)?.groupValues?.get(1) ?: (s.take(22) + "\u2026")
        }
        return s
    }

    fun same(a: String?, b: String?): Boolean {
        val x = a?.trim().orEmpty()
        val y = b?.trim().orEmpty()
        if (x.isEmpty() || y.isEmpty()) return false
        return x.equals(y, ignoreCase = true) || short(x).equals(short(y), ignoreCase = true)
    }

    private fun ep(label: String?): String {
        val v = label?.trim().orEmpty()
        return if (v.length > 18) v.take(17) + "\u2026" else v
    }

    /** chat/renderer.js:1462 modelRouteLabel. */
    fun route(requested: String?, actual: String?, reqLabel: String?, actLabel: String?, reqId: String?, actId: String?): String {
        val r = requested?.trim().orEmpty()
        val a = actual?.trim()?.ifEmpty { null } ?: r
        val reqRoute = (reqId ?: reqLabel)?.trim().orEmpty()
        val actRoute = (actId ?: actLabel)?.trim().orEmpty()
        val changed = actRoute.isNotEmpty() && reqRoute.isNotEmpty() && actRoute != reqRoute
        if (r.isEmpty() || same(r, a)) {
            val m = short(a.ifEmpty { r })
            if (!changed) return m
            return "$m (${ep(reqLabel ?: "Selected route")} -> ${ep(actLabel ?: actId)})"
        }
        return short(r) + " -> " + short(a)
    }

    /** The label on an answer (chat/renderer.js:4772-4795). */
    fun answer(m: AnswerMeta, persona: String? = null): String {
        m.groupModel?.takeIf { it.isNotBlank() }?.let { return it }
        if (m.brandLabel) return BRAND
        if (m.model.isNullOrBlank() && m.requestedModel.isNullOrBlank() && !persona.isNullOrBlank()) return persona
        val base = route(m.requestedModel ?: m.model, m.model ?: m.requestedModel, m.requestedEndpointLabel, m.endpointLabel ?: m.requestedEndpointLabel, m.requestedEndpointId, m.endpointId)
        return if (m.research) "$base (Research)" else base
    }

    /** chat/renderer.js:1523 modelColor: the hue of a string hash. */
    fun hue(name: String?): Float? {
        if (name.isNullOrBlank()) return null
        var h = 0
        for (ch in name.lowercase()) h = (h shl 5) - h + ch.code
        return (((h % 360) + 360) % 360).toFloat()
    }
}

/** "Message stats" (static/js/chat/renderer.js:3080-3197): the footer label and the popup rows. */
object MessageStats {
    private fun f3(d: Double) = "%.3f".format(java.util.Locale.ROOT, d)
    private fun tokens(n: Int, est: Boolean) = (if (est) "~" else "") + "%,d".format(java.util.Locale.ROOT, n) + " tokens"

    fun cost(c: Double): String = "$" + if (c < 0.01) "%.4f".format(java.util.Locale.ROOT, c) else "%.3f".format(java.util.Locale.ROOT, c)

    fun hasAny(m: AnswerMeta): Boolean =
        m.responseTime != null || m.inputTokens != null || m.outputTokens != null || m.tokensPerSecond != null || (m.contextPercent ?: 0.0) > 0

    /** tok/s, else the cost, else the time (chat/renderer.js:3115-3128). */
    fun footerLabel(m: AnswerMeta): String? {
        if (!hasAny(m)) return null
        m.tokensPerSecond?.takeIf { m.outputTokens != 0 }?.let { return "%.2f tok/s".format(java.util.Locale.ROOT, it) }
        m.costUsd?.takeIf { it > 0 }?.let { return cost(it) }
        m.responseTime?.let { return f3(it) + "s" }
        return null
    }

    /** The popup's rows in the web's order; empty strings are section breaks. */
    fun rows(m: AnswerMeta, sessionCost: Double?): List<Pair<String, String>> {
        val out = mutableListOf<Pair<String, String>>()
        out += "Model" to (m.model ?: m.requestedModel ?: "Unknown").substringAfterLast('/')
        m.inputTokens?.let { out += "Input" to tokens(it, m.estimated) }
        m.outputTokens?.let { out += "Output" to tokens(it, m.estimated) }
        if (m.inputTokens != null || m.outputTokens != null) out += "Total" to tokens((m.inputTokens ?: 0) + (m.outputTokens ?: 0), m.estimated)
        out += "" to ""
        out += (if (m.tpsComputed) "Speed (wall)" else "Speed") to (m.tokensPerSecond?.let { "%.2f tok/s".format(java.util.Locale.ROOT, it) } ?: "n/a")
        m.responseTime?.let { out += "Time" to f3(it) + "s" }
        m.prepTime?.let { out += "Prep" to f3(it) + "s" }
        m.modelWaitTime?.let { out += "Model wait" to f3(it) + "s" }
        m.ttft?.let { out += "TTFT" to f3(it) + "s" }
        out += "" to ""
        m.toolSchemaCount?.let { out += "Tool schemas" to it.toString() }
        m.agentRounds?.let { out += "Agent rounds" to it.toString() }
        m.toolCalls?.let { out += "Tool calls" to it.toString() }
        m.costUsd?.takeIf { it > 0 }?.let { c ->
            out += "Cost" to cost(c)
            sessionCost?.takeIf { it > 0 }?.let { out += "Session" to cost(it) }
        }
        if (m.prepBreakdown.isNotEmpty()) {
            out += "" to ""
            m.prepBreakdown.forEach { (k, v) -> out += k to f3(v) + "s" }
        }
        // Drop empty / doubled section breaks.
        return out.filterIndexed { i, p -> p.first.isNotEmpty() || (i > 0 && out[i - 1].first.isNotEmpty() && i < out.lastIndex) }
    }
}

/**
 * The sentences an `unverified_claims` note names (`items[].mark`, chat/renderer.js `_claimMarks` / markUnverifiedClaim):
 * each first match in the answer text gets an "(unverified)" mark after it. Whitespace-insensitive; code is not scanned.
 */
object ClaimMarks {
    fun marks(blocks: List<Block>): List<String> = blocks.filterIsInstance<Block.Note>().filter { it.checkKind == "unverified_claims" }
        .flatMap { n -> n.items.mapNotNull { it.s("mark")?.trim()?.takeIf { m -> m.isNotEmpty() } } }

    fun apply(md: String, marks: List<String>): String {
        var out = md
        for (m in marks) {
            val words = m.split(Regex("\\s+")).filter { it.isNotEmpty() }.map(Regex::escape)
            if (words.isEmpty()) continue
            val re = Regex(words.joinToString("\\s+"))
            val hit = re.find(out) ?: continue
            out = out.substring(0, hit.range.last + 1) + " *(unverified)*" + out.substring(hit.range.last + 1)
        }
        return out
    }
}
