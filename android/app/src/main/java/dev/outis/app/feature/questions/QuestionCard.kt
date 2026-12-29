package dev.outis.app.feature.questions

import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.descriptors.buildClassSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonEncoder
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put


/** One "You said" row (`answer.shown`). */
data class QShown(val id: String, val question: String, val answer: String)

/** A settled card's `answer`: [skip] = a scoping round left to the agent. */
data class QAnswer(val text: String = "", val shown: List<QShown> = emptyList(), val via: String = "", val skip: Boolean = false)

/** status: open | answered | dismissed | closed; scope: chat | project; source: ask_user | walk; asker: agent | walk; [runId] = asked by a review or Restructure run. */
@Serializable(with = QuestionCardSerializer::class)
data class QuestionCard(
    val id: String,
    val status: String = "open",
    val blocking: Boolean = true,
    val scope: String = "chat",
    val source: String = "ask_user",
    val sessionId: String? = null,
    val projectId: String? = null,
    val runId: String? = null,
    val workerId: String? = null,
    val asker: String = "agent",
    val askerLabel: String = "",
    val title: String = "",
    val layout: String = "stack",
    val questions: List<QItem> = emptyList(),
    val page: String? = null,
    val scoping: Boolean = false,
    val round: Int = 0,
    val answer: QAnswer? = null,
    val closedReason: String = "",
    val createdAt: String? = null,
    val answeredAt: String? = null,
    val readAt: String? = null,
) {
    val isOpen: Boolean get() = status == "open"
    /** Skip leaves it to the agent's assumptions. */
    val skips: Boolean get() = scoping && asker == "agent"
}

/** Pure card rules: parse (server card, chat payload), states, request bodies. */
object QuestionCards {
    const val VIA = "android"
    /** Chat send form field that ties a message to its card (server src/chat/turn/prepare.py). */
    const val CHAT_FIELD = "question_id"
    /** Needs-you source of question cards. */
    const val NEEDS_SOURCE = "questions"
    /** Live area pinged on every card change. */
    const val LIVE_AREA = "questions"

    private fun answerOf(e: JsonElement?, qs: List<QItem>): QAnswer? {
        val o = e?.obj() ?: return null
        val byId = qs.associateBy { it.id }
        val shown = o.a("shown").mapNotNull { it.obj() }.map { QShown(it.s("id").orEmpty(), it.s("question").orEmpty(), it.s("answer").orEmpty()) }
            .ifEmpty {
                o.a("answers").mapNotNull { it.obj() }.map { r ->
                    val q = byId[r.s("id")]
                    val v = r["value"]?.takeUnless { it is JsonNull }
                    val note = r.s("note").orEmpty()
                    QShown(r.s("id").orEmpty(), r.s("question") ?: q?.question.orEmpty(),
                        if (QuestionForm.isEmpty(v)) "" else QuestionForm.answerText(r.s("kind") ?: q?.kind, q?.unit, v) + (if (note.isNotBlank()) " (note: $note)" else ""))
                }
            }
        return QAnswer(o.s("text").orEmpty(), shown, o.s("via").orEmpty(), o.b("skip"))
    }

    /** One question from a bare `question` (+ `options`, `multi`): older payloads without a form. */
    private fun single(text: String, o: JsonObject): List<QItem> {
        if (text.isBlank()) return emptyList()
        val opts = o.a("options").mapNotNull(QuestionForm::option)
        val kind = if (opts.isEmpty()) "text" else if (o.b("multi")) "multi" else "single"
        return listOf(QItem("q1", text, kind, options = opts, about = QuestionForm.about(o.o("about")), excerpt = o.s("excerpt").orEmpty()))
    }

    /** A server card (`GET /api/questions`, run view `waiting`, Needs you item `question`). */
    fun parse(o: JsonObject?): QuestionCard? {
        o ?: return null
        val id = o.s("id")?.takeIf { it.isNotBlank() } ?: return null
        val title = o.s("title") ?: o.s("text") ?: ""
        val qs = QuestionForm.questions(o).ifEmpty { single(title, o) }
        return QuestionCard(
            id = id, status = o.s("status") ?: "open", blocking = o["blocking"]?.let { o.b("blocking") } ?: true,
            scope = o.s("scope") ?: "chat", source = o.s("source") ?: "ask_user",
            sessionId = o.s("session_id"), projectId = o.s("project_id"), runId = o.s("run_id"), workerId = o.s("worker_id"),
            asker = o.s("asker") ?: "agent", askerLabel = o.s("asker_label").orEmpty(),
            title = title.ifBlank { qs.firstOrNull()?.question.orEmpty() }, layout = o.s("layout") ?: "stack", questions = qs,
            page = o.s("page")?.takeIf { it.isNotBlank() }, scoping = o.b("scoping"), round = o.i("round") ?: 0,
            answer = answerOf(o["answer"], qs), closedReason = o.s("closed_reason").orEmpty(),
            createdAt = o.s("created_at"), answeredAt = o.s("answered_at"), readAt = o.s("read_at"),
        )
    }

    /** `{questions: [card]}`. */
    fun list(o: JsonObject?): List<QuestionCard> = o.a("questions").mapNotNull { parse(it.obj()) }

    /**
     * The chat's ask_user payload (tool event / live event): `{question, questions, layout, question_id, blocking, scope,
     * asker_label?}`. [laterUser] guesses an older card's state until the server card is read (no id: the only truth).
     */
    fun fromAsk(d: JsonObject, sessionId: String? = null, laterUser: Boolean = false): QuestionCard? {
        val title = d.s("question") ?: d.s("title") ?: return null
        val qs = QuestionForm.questions(d).ifEmpty { single(title, d) }
        if (qs.isEmpty()) return null
        val blocking = d["blocking"]?.let { d.b("blocking") } ?: true
        val id = d.s("question_id").orEmpty()
        val settled = d.b("resolved") || (laterUser && (id.isBlank() || blocking))
        return QuestionCard(
            id = id, status = if (settled) "answered" else "open", blocking = blocking, scope = d.s("scope") ?: "chat",
            sessionId = sessionId, askerLabel = d.s("asker_label").orEmpty(), title = title,
            layout = d.s("layout") ?: "stack", questions = qs,
        )
    }

    /** Line above the title: who asks, and the round. */
    fun askerLine(c: QuestionCard): String {
        val who = c.askerLabel.ifBlank {
            if (c.asker == "walk") "Review walk" else ""
        }
        val round = if (c.scoping && c.round > 1) "round ${c.round}" else ""
        return listOf(who, round).filter { it.isNotBlank() }.joinToString(" · ")
    }

    /** The title is shown apart from the questions unless the first question says it already. */
    fun showTitle(c: QuestionCard): Boolean = c.title.isNotBlank() && c.questions.firstOrNull()?.question?.trim() != c.title.trim()

    /** One line for a settled card that has no rows: "Skipped", "Closed: <reason>"; null otherwise. */
    fun settledLine(c: QuestionCard): String? = when (c.status) {
        "dismissed" -> if (c.answer?.skip == true && c.scoping) "Skipped: left to the agent" else "Skipped"
        "closed" -> if (c.closedReason.isNotBlank()) "Closed: ${c.closedReason}" else "Closed"
        "answered" -> if (youSaid(c).isEmpty()) "Answered" else null
        else -> null
    }

    /** "You said" rows: the server's `shown`, else the typed reply against the first question. */
    fun youSaid(c: QuestionCard): List<QShown> {
        val a = c.answer ?: return emptyList()
        if (a.shown.isNotEmpty()) return a.shown
        if (a.text.isNotBlank()) return listOf(QShown(c.questions.firstOrNull()?.id.orEmpty(), c.title, a.text))
        return emptyList()
    }

    /** Answered, not yet read by the asker's next turn ("Sent"). */
    fun isSent(c: QuestionCard): Boolean = c.status == "answered" && c.readAt == null && !c.runId.isNullOrEmpty()

    const val SENT_NOTE = "Sent: read on the next turn"

    // ── requests ────────────────────────────────────────────────────

    /** `POST /api/questions/{id}/answer` from the form. */
    fun answerBody(answers: QAnswers): JsonObject = buildJsonObject {
        put("answers", buildJsonObject {
            answers.forEach { (id, vn) ->
                put(id, buildJsonObject {
                    put("value", vn.first ?: JsonNull)
                    if (vn.second.isNotBlank()) put("note", vn.second.trim())
                })
            }
        })
        put("via", VIA)
    }

    /** `POST /api/questions/{id}/answer` from a typed reply. */
    fun textBody(text: String): JsonObject = buildJsonObject { put("text", text.trim()); put("via", VIA) }

    /** `POST /api/questions/{id}/dismiss`; [skip] = the agent goes on its assumptions. */
    fun dismissBody(skip: Boolean): JsonObject = buildJsonObject { put("via", VIA); if (skip) put("skip", true) }

    /** Chat send fields of an answer typed (or formed) in the asking chat. */
    fun chatFields(id: String): Map<String, String> = if (id.isBlank()) emptyMap() else mapOf(CHAT_FIELD to id)

    /** The card as answered right away (the server card replaces it on the next read). */
    fun localAnswered(c: QuestionCard, answers: QAnswers): QuestionCard = c.copy(
        status = "answered",
        answer = QAnswer(shown = c.questions.map { q ->
            val (v, note) = answers[q.id] ?: (null to "")
            QShown(q.id, q.question, if (QuestionForm.isEmpty(v)) "" else QuestionForm.answerText(q.kind, q.unit, v) + (if (note.isNotBlank()) " (note: ${note.trim()})" else ""))
        }, via = VIA),
    )

    fun localDismissed(c: QuestionCard, skip: Boolean): QuestionCard = c.copy(status = "dismissed", answer = QAnswer(skip = skip, via = VIA))

    /** Composer reply chip: the newest open card asked in [sessionId], unless its chip was removed. */
    fun replyChip(cards: Collection<QuestionCard>, sessionId: String?, removed: Set<String>): QuestionCard? =
        cards.filter { it.isOpen && it.sessionId == sessionId && sessionId != null && it.id !in removed }.maxByOrNull { it.createdAt.orEmpty() }

    fun chipLabel(c: QuestionCard): String = "Answer: " + c.title.let { if (it.length > 60) it.take(59) + "…" else it }

    /** Overview lists: open first, then unread answers; settled scoping rounds under "Earlier rounds". */
    fun open(cs: List<QuestionCard>): List<QuestionCard> = cs.filter { it.isOpen }
    fun sent(cs: List<QuestionCard>): List<QuestionCard> = cs.filter(::isSent)
    fun earlier(cs: List<QuestionCard>): List<QuestionCard> = cs.filter { it.scoping && !it.isOpen && !isSent(it) }

    /** The review walk's cards about [page] (a batched card: any question's item). */
    fun forPage(cs: List<QuestionCard>, page: String): List<QuestionCard> =
        cs.filter { it.source == "walk" && (it.page == page || it.questions.any { q -> q.item == page }) }

    fun roundSummary(c: QuestionCard): String {
        val n = c.questions.size
        val said = youSaid(c).count { it.answer.isNotBlank() }
        return (if (c.round > 0) "Round ${c.round} · " else "") + "$n question${if (n == 1) "" else "s"} · " +
            (if (c.status == "answered") "$said answered" else settledLine(c).orEmpty().lowercase())
    }
}

/** Run views and roles carry cards as JSON objects; decoded through [QuestionCards.parse]. */
object QuestionCardSerializer : KSerializer<QuestionCard> {
    override val descriptor: SerialDescriptor = buildClassSerialDescriptor("dev.outis.app.QuestionCard")

    override fun deserialize(decoder: Decoder): QuestionCard {
        val e = (decoder as JsonDecoder).decodeJsonElement()
        return QuestionCards.parse(e as? JsonObject) ?: QuestionCard(id = "", title = (e as? JsonPrimitive)?.contentOrNull.orEmpty())
    }

    override fun serialize(encoder: Encoder, value: QuestionCard) {
        (encoder as JsonEncoder).encodeJsonElement(buildJsonObject {
            put("id", value.id); put("status", value.status); put("blocking", value.blocking); put("scope", value.scope)
            put("source", value.source); value.sessionId?.let { put("session_id", it) }; value.projectId?.let { put("project_id", it) }
            put("asker", value.asker); put("asker_label", value.askerLabel); put("title", value.title); put("layout", value.layout)
            put("scoping", value.scoping); put("round", value.round); put("closed_reason", value.closedReason)
            value.readAt?.let { put("read_at", it) }
        })
    }
}
