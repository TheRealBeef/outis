package dev.outis.app.feature.today

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

// ── Needs you > Answered (GET /api/items/answers; server src/items/answer_queue.py `public`) ───

/** One change an answer made: label, detail (before -> after for edits and removes), the item it opened. */
data class AnswerChange(val label: String, val detail: String, val state: String, val itemType: String,
                        val itemId: String, val itemTitle: String, val error: String = "")

/** A clarification intake came back with (one, on the row, never a new card). */
data class AnswerClarify(val text: String, val options: List<String>)

/** One answer to an entity / item question: queued -> working -> applied | needs_you | failed | undone | closed. */
data class KnowledgeAnswer(
    val id: String,
    val question: String,
    val title: String,
    val answer: String,
    val adjust: List<String>,
    val status: String,
    val attempts: Int,
    val error: String,
    val note: String,
    val canUndo: Boolean,
    val changes: List<AnswerChange>,
    val clarify: AnswerClarify?,
    /** Needs you / failed: Dismiss takes it off Needs you (nothing undone). */
    val canDismiss: Boolean = false,
    /** Closed from needs you / failed: Reopen puts it back. */
    val canReopen: Boolean = false,
    /** Why a closed answer closed (server words). */
    val closed: String = "",
)

data class AnswersList(val answers: List<KnowledgeAnswer>, val attention: Int, val working: Int,
                       /** Answered questions of chats and projects, newest first. */
                       val questions: List<dev.outis.app.feature.questions.QuestionCard> = emptyList())

object Answers {
    const val SOURCE = "knowledge_answers"
    /** Longest answer the server takes (src/constants.py KNOWLEDGE_ANSWER_CHARS). */
    const val CHARS = 4000
    private val WORDS = mapOf("queued" to "Queued", "working" to "Working", "applied" to "Applied",
        "needs_you" to "Needs you", "failed" to "Failed", "undone" to "Undone", "closed" to "Closed")

    fun word(status: String): String = WORDS[status] ?: status

    /** Still being worked on (the list polls while any is). */
    fun open(a: KnowledgeAnswer): Boolean = a.status == "queued" || a.status == "working"

    /** The line under a queued / working answer. */
    fun waitText(a: KnowledgeAnswer): String = when {
        a.status == "working" -> "Outis is taking it in…"
        a.attempts > 0 -> "Trying again soon (${a.error.ifBlank { "the model did not answer" }})"
        else -> "Waiting its turn…"
    }

    /** Adjust: on a settled answer without a clarification waiting. */
    fun canAdjust(a: KnowledgeAnswer): Boolean = a.status in setOf("applied", "needs_you", "undone", "closed") && clarifyWaits(a) == null

    /** The clarification still waiting (a closed answer's waits no more). */
    fun clarifyWaits(a: KnowledgeAnswer): AnswerClarify? = a.clarify?.takeIf { a.status == "needs_you" }

    /** A question's answer reply (`POST .../answer`): "Sent" (queued) or what it saved (a plain option). */
    fun sentText(reply: JsonObject?): String {
        val status = reply?.s("status")
        if (status != "applied") return "Sent"
        val labels = ((reply["answer"] as? JsonObject)?.get("changes") as? JsonArray).orEmpty()
            .mapNotNull { (it as? JsonObject)?.s("label")?.takeIf(String::isNotBlank) }
        return if (labels.isEmpty()) "Saved" else "Saved: " + labels.joinToString("; ").take(160)
    }

    /** The applied answer's id when its reply can be undone (toast Undo). */
    fun undoId(reply: JsonObject?): String? {
        if (reply?.s("status") != "applied") return null
        val a = reply["answer"] as? JsonObject ?: return null
        if ((a["can_undo"] as? JsonPrimitive)?.booleanOrNull != true) return null
        return a.s("id")?.takeIf(String::isNotBlank)
    }

    private fun change(o: JsonObject): AnswerChange {
        val item = o["item"] as? JsonObject
        return AnswerChange(o.s("label").orEmpty(), o.s("detail").orEmpty(), o.s("state").orEmpty(),
            item?.s("type").orEmpty(), item?.s("id").orEmpty(), item?.s("title").orEmpty(), o.s("error").orEmpty())
    }

    fun parse(o: JsonObject?): KnowledgeAnswer? {
        val id = o?.s("id")?.takeIf(String::isNotBlank) ?: return null
        val c = o["clarify"] as? JsonObject
        return KnowledgeAnswer(
            id = id,
            question = o.s("question").orEmpty(),
            title = o.s("title").orEmpty(),
            answer = o.s("answer").orEmpty(),
            adjust = (o["adjust"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
            status = o.s("status").orEmpty(),
            attempts = o.i("attempts") ?: 0,
            error = o.s("error").orEmpty(),
            note = o.s("note").orEmpty(),
            canUndo = (o["can_undo"] as? JsonPrimitive)?.booleanOrNull == true,
            canDismiss = (o["can_dismiss"] as? JsonPrimitive)?.booleanOrNull == true,
            canReopen = (o["can_reopen"] as? JsonPrimitive)?.booleanOrNull == true,
            closed = o.s("closed").orEmpty(),
            changes = (o["changes"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.let { x -> change(x) } },
            clarify = c?.s("text")?.takeIf(String::isNotBlank)?.let { t ->
                AnswerClarify(t, (c["options"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull })
            },
        )
    }

    fun parseList(o: JsonObject?): AnswersList = AnswersList(
        (o?.get("answers") as? JsonArray).orEmpty().mapNotNull { parse(it as? JsonObject) },
        o?.i("attention") ?: 0, o?.i("working") ?: 0)

    /** Feature key + arg that opens a changed item (entities, memory, notes); null = none in the app. */
    fun openTarget(ch: AnswerChange): Pair<String, String>? = when {
        ch.itemId.isBlank() -> null
        ch.itemType == "entity" -> "entities" to ch.itemId
        ch.itemType == "memory" -> "memory" to ch.itemId
        ch.itemType == "wiki" -> "notes" to ch.itemId
        else -> null
    }
}
