package dev.outis.app.core.network

import dev.outis.app.core.ui.attempt
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull

/**
 * Events of the `/api/chat_stream` and `/api/chat/resume/{sid}` SSE stream.
 *
 * Wire format (src/chat/routes/chat.py, src/agent/runs.py:244-304, consumer static/js/chat/index.js:4122-5690):
 * - `data: {"delta":"..."}` text; `{"delta":"...","thinking":true}` reasoning (src/models/llm_core.py:4656);
 *   `render_owner:"streamed"` + `replacement_scope:"turn"` resets the answer buffer (chat/index.js:4366).
 * - `data: {"type":"...", ...}` typed events (list at src/agent/loop.py:14356-14363).
 * - `event: error` + `data: {...}` errors; any JSON with `status >= 400` is an error too (chat/index.js:4088).
 * - `data: [DONE]` ends the stream. `: heartbeat` comments are dropped by [SseParser].
 *
 * Card events keep their raw `data` object ([CardEvent]); feature/chat/cards parses them.
 * Unknown types become [Unknown]: card-like ones ([isCardLike]) show a "needs a newer app" row,
 * the others are ignored (logged at debug), never a crash.
 */
sealed interface StreamEvent {
    /** Client-side: the HTTP response arrived; [runId] is the `X-Outis-Run-Id` header (needed for Stop); [stored] = the message is in the chat. */
    data class Started(val runId: String?, val stored: Boolean = runId != null) : StreamEvent
    data class Delta(val text: String, val thinking: Boolean, val resetsTurn: Boolean) : StreamEvent
    data class TurnMode(val mode: String?) : StreamEvent
    /** `tool_start`, or `tool_pending` (a call shown while its approval is checked, chat/index.js:4238). */
    data class ToolStart(
        val tool: String,
        val command: String?,
        val round: Int?,
        val callId: String?,
        val pending: Boolean = false,
        val describe: String? = null,
    ) : StreamEvent
    /** `tool_review {review}`: reviewer verdict before the call runs (chat/index.js:5234). */
    data class ToolReview(val action: String?, val words: String) : StreamEvent
    /** `tool_progress {tail, message, step, total}` (chat/index.js:5187). */
    data class ToolProgress(val tail: String?, val message: String?) : StreamEvent
    data class ToolOutput(
        val tool: String,
        val command: String?,
        val output: String?,
        val exitCode: Int?,
        val held: Boolean,
        val blocked: Boolean,
        val describe: String?,
        val round: Int?,
        val diff: String? = null,
        val callId: String? = null,
        /** The whole event: carries `ask_user`, `draft`, `plan_card`, `plan_change`, `image_url`, `outside_content`. */
        val raw: JsonObject = JsonObject(emptyMap()),
    ) : StreamEvent {
        val ok: Boolean get() = !blocked && (exitCode == null || exitCode == 0)
        val outsideContent: Boolean get() = raw.bool("outside_content") == true
    }
    /** [cutAnswer]: the round goes on with an answer cut at the output limit (src/constants.py LENGTH_CONTINUE_STAGE). */
    data class AgentStep(val round: Int?, val cutAnswer: Boolean = false) : StreamEvent
    /** Replaces the visible answer text of the turn (src/agent/loop.py:17320); `cut_off` (src/agent/completion.py:718). */
    data class FinalResponse(val content: String, val cutOff: Boolean = false) : StreamEvent
    /** [action] "run_anyway" = a KV admission wait the user may skip (src/models/kv_admission.py). */
    data class TurnStatus(val state: String?, val label: String?, val action: String? = null) : StreamEvent
    /** DB id of the saved assistant row (src/chat/routes/chat.py:3771). */
    data class MessageSaved(val id: String?) : StreamEvent
    /** `chat_terminal` / `agent_terminal` (src/chat/routes/chat.py:3772): failure info when `failed`; `data` is the metrics. */
    data class Terminal(val failed: Boolean, val message: String?, val data: JsonObject? = null) : StreamEvent
    /** `metrics {data}` (src/chat/routes/chat.py:3674): tokens, context_percent, cost_usd, ... */
    data class Metrics(val data: JsonObject) : StreamEvent
    /** `generated_image {url|image_url, image_prompt}` (src/agent/loop.py:23196). */
    data class GeneratedImage(val url: String, val prompt: String?) : StreamEvent
    data class WebSources(val items: List<JsonElement>) : StreamEvent
    data class MemoriesUsed(val items: List<JsonElement>) : StreamEvent
    /** `retract_round_text {text, round, current?, pending?}` (src/agent/loop.py:19752; chat/index.js:3172). */
    data class RetractRoundText(val text: String, val round: Int?, val current: Boolean, val pending: Boolean) : StreamEvent
    /** `round_text_masked {text, round}` (src/agent/loop.py, Vault propose as a text call): this round's text with the secret masked. */
    data class RoundTextMasked(val text: String, val round: Int?) : StreamEvent
    /** `rounds_exhausted {rounds}` (chat/index.js:4785): the step limit was hit; offer Continue. */
    data class RoundsExhausted(val rounds: Int?) : StreamEvent
    /** `server_check {notes:[{kind, label, detail, actions}]}` (chat/index.js:5044). */
    data class ServerCheck(val notes: List<JsonObject>) : StreamEvent
    /** A one-line notice: budget, agent guard, teacher takeover, skill saved, context trimmed, steer taken. */
    data class Notice(val kind: String, val text: String) : StreamEvent
    /**
     * Card and marker events, kept raw: `ask_user`, `draft_card`, `draft_resolved`, `plan_card`, `plan_update`,
     * `plan_change`, `persona_event`, `chat_type`, `card_resumed`, `card_resume_skipped`, `tool_approval_resolved`,
     * `compacted`, `lookout_note`, `continuation_started`, `attachments` (src/chat/routes/chat.py:4040-4067).
     */
    data class CardEvent(val type: String, val data: JsonObject, val raw: JsonObject) : StreamEvent
    data class Error(val status: Int?, val message: String) : StreamEvent
    data object Done : StreamEvent
    data class Unknown(val type: String, val raw: String) : StreamEvent

    companion object {
        val CARD_TYPES = setOf(
            "ask_user", "draft_card", "draft_resolved", "plan_card", "plan_update", "plan_change", "persona_event", "chat_type",
            "card_resumed", "card_resume_skipped", "tool_approval_resolved", "compacted", "lookout_note",
            "continuation_started", "attachments",
            // Drawn by feature/chat (LiveTurn): steer bubbles, injected context, document updates.
            "steer_taken", "injected_context", "doc_update", "doc_suggestions",
        )

        /**
         * Registered server events (src/agent/stream_events.py) the chat does not draw natively but the web
         * shows as a card or row: they get the "This item needs a newer app / Open in web" row
         * instead of being dropped. Everything else in the registry is handled ([decode],
         * [CARD_TYPES]) or diagnostics / live-only status the web does not show either.
         */
        val FALLBACK_TYPES = emptySet<String>()

        /** Research progress events: the chat draws its research jobs from `/api/research/chat-jobs` (cards/Research.kt). */
        val RESEARCH_TYPES = setOf("research_sources", "research_findings", "research_done")

        /** Types an older app must not drop silently: they would have asked or shown the user something. */
        fun isCardLike(type: String): Boolean =
            type !in RESEARCH_TYPES && (type in FALLBACK_TYPES || type.endsWith("_card") || type.contains("approval") || type.startsWith("ask_") ||
                type.startsWith("plan_") || type.startsWith("persona_") || type.startsWith("helper_") ||
                type.startsWith("draft_") || type.endsWith("_request") || type.endsWith("_question"))

        fun decode(msg: SseMessage): StreamEvent {
            val data = msg.data.trim()
            if (data == "[DONE]") return Done
            val obj = attempt { OutisJson.parseToJsonElement(data) as? JsonObject }.getOrNull()
            if (msg.event == "error") {
                return Error(obj?.int("status"), obj?.let(::errorText) ?: data.ifEmpty { "Stream error" })
            }
            if (obj == null) return Unknown(if (msg.event == "message") "non-json" else msg.event, data)
            val type = obj.str("type")
            val status = obj.int("status")
            if (status != null && status >= 400 && (type == null || type == "error")) {
                return Error(status, errorText(obj))
            }
            if (type == null || type == "delta") {
                if (obj.containsKey("delta")) {
                    return Delta(
                        text = obj.str("delta") ?: "",
                        thinking = obj.bool("thinking") == true,
                        resetsTurn = obj.bool("thinking") != true &&
                            obj.str("render_owner") == "streamed" && obj.str("replacement_scope") == "turn",
                    )
                }
                if (type == null) {
                    if (obj.containsKey("error")) return Error(status, errorText(obj))
                    return Unknown("untyped", data)
                }
            }
            if (type in CARD_TYPES) {
                val d = (obj["data"] as? JsonObject) ?: obj
                return CardEvent(type!!, d, obj)
            }
            return when (type) {
                "error" -> Error(status, errorText(obj))
                "turn_mode" -> TurnMode(obj.str("mode"))
                "tool_start", "tool_pending" -> ToolStart(
                    tool = obj.str("tool") ?: "tool",
                    command = obj.str("command"),
                    round = obj.int("round"),
                    callId = obj.str("call_id") ?: obj.str("tool_call_id"),
                    pending = type == "tool_pending",
                    describe = describeText(obj),
                )
                "tool_review" -> {
                    val r = obj["review"] as? JsonObject
                    val action = r?.str("action")
                    ToolReview(
                        action,
                        when (action) {
                            "run" -> "auto-approved"
                            "user" -> "waiting for you"
                            "deny", "block" -> "blocked by reviewer"
                            null -> "checking"
                            else -> action
                        },
                    )
                }
                "tool_progress" -> ToolProgress(obj.str("tail"), obj.str("message"))
                "tool_output" -> ToolOutput(
                    tool = obj.str("tool") ?: "tool",
                    command = obj.str("command"),
                    output = obj.str("output"),
                    exitCode = obj.int("exit_code"),
                    held = obj.bool("held") == true,
                    blocked = obj.bool("blocked") == true,
                    describe = describeText(obj),
                    round = obj.int("round"),
                    diff = (obj["diff"] as? JsonObject)?.str("text"),
                    callId = obj.str("call_id") ?: obj.str("tool_call_id"),
                    raw = obj,
                )
                "agent_step" -> AgentStep(obj.int("round"), obj.str("stage") == "length_continue")
                "final_response" -> FinalResponse(obj.str("content") ?: obj.str("delta") ?: "", obj.bool("cut_off") == true)
                "turn_status" -> TurnStatus(obj.str("state"), obj.str("label"), obj.str("action"))
                "lookout_wait" -> TurnStatus("lookout", obj.str("label") ?: "Lookout checking")
                "agent_prep" -> TurnStatus("prep", "Preparing agent")
                "message_saved" -> MessageSaved(obj.str("id"))
                "metrics" -> (obj["data"] as? JsonObject)?.let(::Metrics) ?: Unknown(type, data)
                "chat_terminal", "agent_terminal" -> {
                    val d = obj["data"] as? JsonObject
                    val failed = d?.bool("failed") == true
                    val failure = d?.get("failure") as? JsonObject
                    Terminal(failed, failure?.str("message"), d)
                }
                "generated_image" -> (obj.str("image_url") ?: obj.str("url"))?.let { GeneratedImage(it, obj.str("image_prompt")) } ?: Unknown(type, data)
                "web_sources" -> WebSources((obj["data"] as? JsonArray).orEmpty())
                "memories_used" -> MemoriesUsed((obj["data"] as? JsonArray).orEmpty())
                "round_text_masked" -> RoundTextMasked(obj.str("text").orEmpty(), obj.int("round"))
                "retract_round_text" -> RetractRoundText(obj.str("text").orEmpty(), obj.int("round"), obj.bool("current") == true, obj.bool("pending") == true)
                "rounds_exhausted" -> RoundsExhausted(obj.int("rounds"))
                "server_check" -> ServerCheck((obj["notes"] as? JsonArray).orEmpty().mapNotNull { it as? JsonObject })
                "budget_exceeded" -> Notice(type, "Tool budget reached (${obj.str("used") ?: "?"}/${obj.str("limit") ?: "?"} calls). Agent stopped.")
                "loop_breaker_triggered", "intent_nudge_exhausted" -> Notice(type, "Agent guard: ${obj.str("message") ?: obj.str("reason") ?: "internal stop"}")
                "teacher_takeover" -> Notice(type, "Teacher takeover: escalating to ${obj.str("teacher_model") ?: "teacher"}")
                "skill_saved" -> Notice(type, "Skill learned: ${obj.str("name").orEmpty()}")
                "escalation_failed" -> Notice(type, "Teacher could not solve it: ${obj.str("reason").orEmpty()}")
                "skill_save_failed" -> Notice(type, "Skill not saved: ${obj.str("reason").orEmpty()}")
                "context_trimmed" -> Notice(type, "Context trimmed for this model")
                "completion_blocked" -> Notice(type, "Not finished yet: the agent keeps working" + (obj.str("reason")?.let { " ($it)" } ?: ""))
                "tool_retry_blocked" -> Notice(type, "Repeated failing call refused: ${obj.str("tool") ?: "tool"}" + (obj.str("reason")?.let { " ($it)" } ?: ""))
                "workspace_rejected" -> Notice(type, "Workspace refused: " + ((obj["data"] as? JsonObject)?.str("path") ?: "not available"))
                else -> Unknown(type!!, data)
            }
        }

        private fun errorText(o: JsonObject): String =
            o.str("user_reason") ?: o.str("error") ?: o.str("text") ?: o.str("message")
                ?: (o["detail"]?.let { d -> (d as? JsonObject)?.let { it.str("message") ?: it.str("error") } ?: d.asText() })
                ?: "Request failed"
    }
}

internal fun JsonElement.asText(): String? = when (this) {
    is JsonNull -> null
    is JsonPrimitive -> contentOrNull
    else -> toString()
}

internal fun JsonObject.str(key: String): String? = this[key]?.asText()

/**
 * A tool event's plain-words line: `describe` as text or src/tools/describe.py's `{asked}` object.
 * Not `desc`: that is the loop's status line ("x: APPROVAL REQUIRED"), which the web never shows.
 */
internal fun describeText(obj: JsonObject): String? = when (val d = obj["describe"]) {
    is JsonPrimitive -> d.contentOrNull
    is JsonObject -> d.str("asked")
    else -> null
}?.takeIf { it.isNotBlank() }

internal fun JsonObject.int(key: String): Int? {
    val p = this[key] as? JsonPrimitive ?: return null
    return p.intOrNull ?: p.contentOrNull?.toDoubleOrNull()?.toInt()
}

internal fun JsonObject.bool(key: String): Boolean? {
    val p = this[key] as? JsonPrimitive ?: return null
    return p.booleanOrNull ?: when (p.contentOrNull?.lowercase()) {
        "true", "1" -> true
        "false", "0" -> false
        else -> null
    }
}

/** Typed accessors for loosely typed JSON fields in DTOs. */
fun JsonElement?.textOrNull(): String? = this?.asText()
fun JsonElement?.intOrNullLoose(): Int? =
    (this as? JsonPrimitive)?.let { it.intOrNull ?: it.contentOrNull?.toDoubleOrNull()?.toInt() }
fun JsonElement?.boolLoose(): Boolean =
    (this as? JsonPrimitive)?.let { it.booleanOrNull ?: (it.contentOrNull == "true") } ?: false


/** A stream event with its SSE `id:` (null when the server sent none), for `resume?after=`. */
data class SeqEvent(val event: StreamEvent, val seq: String? = null)
