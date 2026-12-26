package dev.outis.app.core.ui

import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import java.net.URLEncoder

/** Tell / Ask on items (web ui/widgets/itemTalk.js, server src/items/talk.py): models, parsing, state. */

data class TalkChange(val field: String, val label: String, val old: String, val new: String)
data class TalkQuestion(val id: String, val text: String, val options: List<String>)
data class TalkExchange(
    val id: String,
    val text: String,
    val changes: List<TalkChange>,
    val refused: List<String>,
    val questions: List<TalkQuestion>,
    val note: String,
    val canUndo: Boolean,
    val undone: Boolean,
    val error: String?,
)

/** An interview ("Tune with questions"): finished, and the closing summary. */
data class TalkInterview(val done: Boolean, val summary: String) {
    val lines: List<String> get() = summary.lines().map { it.trim() }.filter { it.isNotEmpty() }
}

/** A round's answer: its exchange (null when every question was skipped), the open questions, the interview. */
data class TalkResult(val exchange: TalkExchange?, val questions: List<TalkQuestion>, val interview: TalkInterview? = null)

/** GET view: the last exchange, open questions, read-only reason, the interview. */
data class TalkView(val last: TalkExchange?, val questions: List<TalkQuestion>, val readOnly: String?, val interview: TalkInterview? = null)

sealed interface TalkEvent {
    data class Status(val label: String) : TalkEvent
    data class Done(val result: TalkResult) : TalkEvent
    data class Failed(val message: String) : TalkEvent
    data object Other : TalkEvent
}

data class TalkState(
    val input: String = "",
    val busy: Boolean = false,
    val status: String? = null,
    val last: TalkExchange? = null,
    val questions: List<TalkQuestion> = emptyList(),
    val error: String? = null,
    val readOnly: String? = null,
    val interview: TalkInterview? = null,
)

object ItemTalk {
    const val THINKING = "Thinking"

    private fun JsonObject.s(k: String): String = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull.orEmpty()
    private fun JsonObject.b(k: String): Boolean = (this[k] as? JsonPrimitive)?.booleanOrNull ?: false
    private fun JsonObject.arr(k: String): List<JsonObject> = (this[k] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()

    /** Field value for display (server talk.show): empty, yes / no, lists joined, edits as find -> replace; 120 chars. */
    fun show(v: JsonElement?): String {
        val out = when (v) {
            null, JsonNull -> ""
            is JsonPrimitive -> v.booleanOrNull?.let { if (it) "yes" else "no" } ?: v.contentOrNull.orEmpty()
            is JsonArray -> v.joinToString(if (v.firstOrNull() is JsonObject) "; " else ", ") { e ->
                if (e is JsonObject) "${e.s("find")} -> ${e.s("replace")}" else show(e)
            }
            is JsonObject -> v.toString()
        }
        return if (out.isEmpty()) "(empty)" else out.take(120)
    }

    fun question(o: JsonObject) = TalkQuestion(o.s("id"), o.s("text"),
        (o["options"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty())

    fun exchange(o: JsonObject) = TalkExchange(
        id = o.s("id"),
        text = o.s("text"),
        changes = o.arr("changes").map { c -> TalkChange(c.s("field"), c.s("label").ifBlank { c.s("field") }, show(c["old"]), show(c["new"])) },
        refused = o.arr("refused").map { r -> "${r.s("field")}: ${r.s("why")}" },
        questions = o.arr("questions").map(::question),
        note = o.s("note"),
        canUndo = o.b("can_undo"),
        undone = o.b("undone"),
        error = o.s("error").ifBlank { null },
    )

    fun interview(o: JsonObject?): TalkInterview? = o?.let { TalkInterview(it.b("done"), it.s("summary")) }

    fun result(o: JsonObject) = TalkResult((o["exchange"] as? JsonObject)?.let(::exchange), o.arr("questions").map(::question),
        interview(o["interview"] as? JsonObject))

    fun view(o: JsonObject) = TalkView(
        last = o.arr("thread").lastOrNull()?.let(::exchange),
        questions = o.arr("questions").map(::question),
        readOnly = o.s("read_only").ifBlank { null },
        interview = interview(o["interview"] as? JsonObject),
    )

    /** One SSE `data:` payload -> event. */
    fun event(data: String): TalkEvent {
        val o = attempt { OutisJson.parseToJsonElement(data) as? JsonObject }.getOrNull() ?: return TalkEvent.Other
        return when (o.s("type")) {
            "status" -> o.s("label").takeIf { it.isNotBlank() }?.let { TalkEvent.Status(it) } ?: TalkEvent.Other
            "done" -> TalkEvent.Done(result(o))
            "error" -> TalkEvent.Failed(o.s("message").ifBlank { "Could not update the item." })
            else -> TalkEvent.Other
        }
    }

    /** "Updated: Phone → +48 600; City → Kraków" (web itemTalk.js summary). */
    fun summary(ex: TalkExchange): String =
        if (ex.changes.isEmpty()) "" else (if (ex.undone) "Undone: " else "Updated: ") +
            ex.changes.joinToString("; ") { "${it.label} → ${it.new}" }

    fun path(type: String, id: String): String =
        "/api/items/$type/" + URLEncoder.encode(id, "UTF-8").replace("+", "%20") + "/talk"

    fun body(text: String, answers: List<Pair<String, String?>>, interview: Boolean = false): JsonObject = buildJsonObject {
        if (text.isNotBlank()) put("text", text.trim())
        if (interview) put("interview", true)
        if (answers.isNotEmpty()) put("answers", buildJsonArray {
            answers.forEach { (id, a) -> add(buildJsonObject { put("id", id); if (a == null) put("skip", true) else put("text", a) }) }
        })
    }


    fun started(s: TalkState) = s.copy(busy = true, status = THINKING, error = null)
    fun status(s: TalkState, label: String) = s.copy(status = label)
    fun done(s: TalkState, r: TalkResult) = s.copy(busy = false, status = null, input = if (r.exchange?.error == null) "" else s.input,
        last = r.exchange ?: s.last, questions = r.questions, interview = if (r.exchange != null) r.interview else s.interview)
    fun failed(s: TalkState, message: String) = s.copy(busy = false, status = null, error = message)
    fun undone(s: TalkState, ex: TalkExchange) = s.copy(last = ex, error = null)
    fun loaded(s: TalkState, v: TalkView) = s.copy(last = v.last, questions = v.questions, readOnly = v.readOnly, interview = v.interview)

    /** Interview finished: show the summary and Try it (not while a round runs). */
    fun showSummary(s: TalkState): Boolean = s.interview?.done == true && !s.busy


    suspend fun load(api: OutisApi, type: String, id: String): TalkView =
        view(api.get(path(type, id)).jsonElement() as JsonObject)

    fun send(api: OutisApi, type: String, id: String, text: String, answers: List<Pair<String, String?>> = emptyList(),
             interview: Boolean = false): Flow<TalkEvent> =
        api.postJsonSse(path(type, id), body(text, answers, interview)).map { event(it.data) }

    suspend fun undo(api: OutisApi, type: String, id: String, exchange: String): TalkExchange? {
        val o = api.postJson(path(type, id) + "/undo", buildJsonObject { put("exchange", exchange) }).jsonElement() as? JsonObject
        return (o?.get("exchange") as? JsonObject)?.let(::exchange)
    }

    suspend fun clear(api: OutisApi, type: String, id: String) { api.delete(path(type, id)) }
}
