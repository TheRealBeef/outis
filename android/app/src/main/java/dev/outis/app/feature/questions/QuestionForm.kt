package dev.outis.app.feature.questions

import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import dev.outis.app.core.ui.attempt
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.put


data class QOption(val label: String, val value: String? = null, val description: String? = null, val preview: String? = null)

/** What a question is about: page | folder | term | area; a page / folder has a [path]. */
data class QAbout(val kind: String, val label: String, val path: String = "")

/** One question of a card. */
data class QItem(
    val id: String,
    val question: String,
    val kind: String = "text",
    val required: Boolean = true,
    val allowNote: Boolean = true,
    val options: List<QOption> = emptyList(),
    val multi: Boolean = false,
    val min: Double? = null,
    val max: Double? = null,
    val unit: String? = null,
    val placeholder: String? = null,
    val default: JsonElement? = null,
    val secret: Boolean = false,
    val about: QAbout? = null,
    val excerpt: String = "",
    val item: String = "",
) {
    val isMulti: Boolean get() = kind == "multi" || (kind == "cards" && multi)
}

/** A question id -> (value, note) answer map, as the form fills it. */
typealias QAnswers = Map<String, Pair<JsonElement?, String>>

/**
 * Pure form rules: parse, initial values, validation, the answer text (`Qn <question>: <answer>` lines plus
 * an `ask-answers` JSON fence, web formatAskAnswers / server form.format_answers) and the bubble's fence strip.
 */
object QuestionForm {
    const val FENCE = "ask-answers"

    private fun flag(o: JsonObject, k: String, default: Boolean): Boolean {
        val p = o[k] as? JsonPrimitive ?: return default
        if (p is JsonNull) return default
        return p.contentOrNull?.lowercase() !in setOf("false", "0", "no")
    }

    fun option(e: JsonElement): QOption? = when (e) {
        is JsonPrimitive -> e.contentOrNull?.takeIf { it.isNotBlank() }?.let { QOption(it, it) }
        else -> e.obj()?.let { o -> (o.s("label") ?: o.s("value"))?.let { QOption(it, o.s("value"), o.s("description"), o.s("preview")) } }
    }

    fun about(o: JsonObject?): QAbout? {
        o ?: return null
        val path = o.s("path").orEmpty()
        val label = o.s("label").orEmpty().ifBlank { path.substringAfterLast('/') }
        if (label.isBlank() && path.isBlank()) return null
        return QAbout(o.s("kind").orEmpty().ifBlank { if (path.endsWith(".md")) "page" else if (path.isNotBlank()) "folder" else "term" }, label, path)
    }

    fun item(o: JsonObject): QItem? {
        val id = o.s("id") ?: return null
        val q = o.s("question") ?: o.s("text") ?: return null
        fun d(k: String) = (o[k] as? JsonPrimitive)?.doubleOrNull
        return QItem(
            id = id, question = q, kind = o.s("kind") ?: "text",
            required = flag(o, "required", true), allowNote = flag(o, "allow_note", true),
            options = o.a("options").mapNotNull(::option),
            multi = o.b("multi"), min = d("min"), max = d("max"), unit = o.s("unit"), placeholder = o.s("placeholder"),
            default = o["default"]?.takeIf { it !is JsonNull }, secret = o.b("secret"),
            about = about(o.o("about")), excerpt = o.s("excerpt").orEmpty(), item = o.s("item").orEmpty(),
        )
    }

    fun questions(payload: JsonObject): List<QItem> = payload.a("questions").mapNotNull { it.obj()?.let(::item) }

    /** "steps" shows one question at a time. */
    fun steps(layout: String?, n: Int): Boolean = layout == "steps" && n > 1

    fun initial(q: QItem): JsonElement? {
        val d = q.default
        if (d != null) {
            if (q.isMulti) return if (d is JsonArray) d else buildJsonArray { add(d) }
            if (q.kind == "rank") return d as? JsonArray
            return d
        }
        if (q.kind == "rank") return buildJsonArray { q.options.forEach { add(JsonPrimitive(it.label)) } }
        if (q.isMulti) return JsonArray(emptyList())
        return null
    }

    fun isEmpty(v: JsonElement?): Boolean = v == null || v is JsonNull ||
        (v is JsonPrimitive && v.isString && v.content.isEmpty()) || (v is JsonArray && v.isEmpty())

    private fun oneLine(s: String?) = s.orEmpty().replace(Regex("\\s+"), " ").trim()

    private fun prim(v: JsonElement): String = (v as? JsonPrimitive)?.contentOrNull ?: v.toString()

    fun answerText(kind: String?, unit: String?, v: JsonElement?): String {
        if (v == null || isEmpty(v)) return "(skipped)"
        if (v is JsonArray) {
            return if (kind == "rank") v.mapIndexed { i, x -> "${i + 1}. ${oneLine(prim(x))}" }.joinToString(", ")
            else v.joinToString(", ") { oneLine(prim(it)) }
        }
        val s = prim(v)
        if (kind == "number") return if (unit != null) "$s $unit" else s
        if (kind == "datetime") return s.replaceFirst('T', ' ')
        return oneLine(s)
    }

    /** The answer as the asking chat's message (lines + fence). */
    fun format(questions: List<QItem>, answers: QAnswers): String {
        val lines = mutableListOf<String>()
        val rows = buildJsonArray {
            questions.forEachIndexed { i, q ->
                val (raw, noteRaw) = answers[q.id] ?: (null to "")
                val value = raw?.takeUnless { isEmpty(it) }
                val note = oneLine(noteRaw)
                lines += "Q${i + 1} ${oneLine(q.question)}: ${answerText(q.kind, q.unit, value)}" + (if (note.isNotEmpty()) " (note: $note)" else "")
                add(buildJsonObject {
                    put("id", q.id); put("question", q.question); put("kind", q.kind)
                    put("value", value ?: JsonNull)
                    if (note.isNotEmpty()) put("note", note)
                })
            }
        }
        val json = OutisJson.encodeToString(JsonElement.serializer(), buildJsonObject { put("answers", rows) }).replace("`", "\\u0060")
        return lines.joinToString("\n") + "\n\n```$FENCE\n$json\n```"
    }

    private val fenceRe = Regex("\\n*```$FENCE[ \\t]*\\n([\\s\\S]*?)\\n```[ \\t]*")

    /** What a user bubble shows for a sent form: the fence goes only when it is the one block at the end and mirrors the lines. */
    fun stripAnswersJson(text: String): String {
        if (!text.contains("```$FENCE")) return text
        val ms = fenceRe.findAll(text).toList()
        if (ms.size != 1) return text
        val m = ms[0]
        if (text.substring(m.range.last + 1).isNotBlank()) return text
        val shown = text.substring(0, m.range.first).trim()
        val data = attempt { OutisJson.parseToJsonElement(m.groupValues[1]) as? JsonObject }.getOrNull() ?: return text
        if (data.keys != setOf("answers")) return text
        val rows = (data["answers"] as? JsonArray)?.map { it as? JsonObject ?: return text } ?: return text
        val lines = shown.split('\n')
        if (rows.isEmpty() || rows.size != lines.size) return text
        val ok = rows.withIndex().all { (i, row) ->
            if (row.keys.any { it !in setOf("id", "question", "kind", "value", "note") }) return@all false
            val prefix = "Q${i + 1} ${oneLine(row.s("question"))}: "
            val line = lines[i]
            if (!line.startsWith(prefix)) return@all false
            val note = row.s("note")?.let(::oneLine).orEmpty()
            val suffix = if (note.isNotEmpty()) " (note: $note)" else ""
            if (!line.endsWith(suffix)) return@all false
            val answer = line.substring(prefix.length, line.length - suffix.length)
            val want = answerText(row.s("kind"), null, row["value"]?.takeUnless { it is JsonNull })
            answer == want || (row.s("kind") == "number" && answer.startsWith(want))
        }
        return if (ok) shown else text
    }

    fun error(q: QItem, v: JsonElement?): String? {
        if (q.required && isEmpty(v)) return "Answer this one to go on."
        if (q.kind == "number" && !isEmpty(v)) {
            val n = (v as? JsonPrimitive)?.doubleOrNull ?: return "Enter a number."
            if (q.min != null && n < q.min) return "At least ${num(q.min)}."
            if (q.max != null && n > q.max) return "At most ${num(q.max)}."
        }
        return null
    }

    private fun num(d: Double) = if (d % 1.0 == 0.0) d.toLong().toString() else d.toString()

    fun aboutWord(kind: String): String = when (kind) {
        "page" -> "Page"; "folder" -> "Folder"; "term" -> "Term"; "area" -> "Area"; else -> "About"
    }

    fun excerptPreview(text: String): String = text.lineSequence().firstOrNull { it.isNotBlank() }?.trim().orEmpty()

    // ── schedule ────────────────────────────────────────────────────
    val DAYS = listOf("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    val PRESETS = listOf("daily" to "Every day", "weekdays" to "Weekdays", "weekly" to "Weekly", "monthly" to "Monthly", "hours" to "Every few hours", "once" to "Once", "custom" to "Custom")

    data class Sched(val preset: String = "daily", val time: String = "07:00", val days: List<String> = listOf("mon"), val day: Int = 1, val hours: Int = 6, val date: String = "", val text: String = "")

    fun parseSchedule(text: String?): Sched {
        val t = text.orEmpty().trim().lowercase().replace(Regex("\\s+"), " ")
        val base = Sched()
        if (t.isEmpty()) return base
        Regex("^(?:daily|every day) (\\d\\d:\\d\\d)$").find(t)?.let { return base.copy(preset = "daily", time = it.groupValues[1]) }
        Regex("^every weekdays? (\\d\\d:\\d\\d)$").find(t)?.let { return base.copy(preset = "weekdays", time = it.groupValues[1]) }
        Regex("^(?:every|weekly) ([a-z]{3}(?:,[a-z]{3})*) (\\d\\d:\\d\\d)$").find(t)?.let { m ->
            val days = m.groupValues[1].split(',').filter { it in DAYS }
            if (days.isNotEmpty()) return base.copy(preset = "weekly", days = days, time = m.groupValues[2])
        }
        Regex("^monthly (\\d{1,2}) (\\d\\d:\\d\\d)$").find(t)?.let { return base.copy(preset = "monthly", day = it.groupValues[1].toInt(), time = it.groupValues[2]) }
        Regex("^every (\\d{1,2})h$").find(t)?.let { return base.copy(preset = "hours", hours = it.groupValues[1].toInt()) }
        Regex("^(?:once )?(\\d{4}-\\d\\d-\\d\\d)[ t](\\d\\d:\\d\\d)$").find(t)?.let { return base.copy(preset = "once", date = it.groupValues[1], time = it.groupValues[2]) }
        return base.copy(preset = "custom", text = text.orEmpty().trim())
    }

    private val clock = Regex("^([01]\\d|2[0-3]):[0-5]\\d$")

    fun schedulePhrase(s: Sched): String {
        val time = s.time.takeIf { clock.matches(it) }.orEmpty()
        return when (s.preset) {
            "daily" -> if (time.isNotEmpty()) "daily $time" else ""
            "weekdays" -> if (time.isNotEmpty()) "every weekday $time" else ""
            "weekly" -> DAYS.filter { it in s.days }.let { d -> if (time.isNotEmpty() && d.isNotEmpty()) "every ${d.joinToString(",")} $time" else "" }
            "monthly" -> if (time.isNotEmpty() && s.day in 1..31) "monthly ${s.day} $time" else ""
            "hours" -> if (s.hours in 1..23) "every ${s.hours}h" else ""
            "once" -> if (time.isNotEmpty() && Regex("^\\d{4}-\\d\\d-\\d\\d$").matches(s.date)) "${s.date} $time" else ""
            else -> s.text.trim()
        }
    }
}
