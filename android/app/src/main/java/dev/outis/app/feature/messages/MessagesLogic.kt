package dev.outis.app.feature.messages

import dev.outis.app.core.platform.events.NotifyText
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.RelTime
import java.time.LocalDate
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.time.ZoneId

/** Pure rules of the Messages screen. */
object MessagesLogic {
    const val PAGE_SIZE = 30
    const val PREVIEW_CHARS = 160
    const val KIND_AUTOMATION = "automation"
    const val KIND_CHAT = "chat"

    private val FENCE = Regex("(?s)```.*?```")
    private val TABLE_RULE = Regex("(?m)^\\s*\\|?(?:\\s*:?-{2,}:?\\s*\\|)+\\s*$")
    private const val PREVIEW_LINES = 8

    /**
     * Plain text for a list row, as the web's (automations/util.js `plainText`): markdown marks, code blocks and
     * table rules dropped, cells spaced, lines kept apart by " · " (the server's `summary_text` reading otherwise).
     */
    fun preview(body: String, maxChars: Int = PREVIEW_CHARS, maxLines: Int = PREVIEW_LINES): String {
        val clean = TABLE_RULE.replace(FENCE.replace(body, " "), " ").replace('|', ' ')
        return NotifyText.summary(clean, maxChars = maxChars, maxLines = maxLines).split('\n')
            .map { it.removePrefix("- ").trim() }.filter { it.isNotEmpty() }.joinToString(" \u00b7 ")
    }

    /** Who sent it: the source name, else the kind's word. */
    fun sourceLabel(m: UserMessage): String = m.sourceName.trim().ifEmpty {
        when (m.sourceKind) { KIND_AUTOMATION -> "Automation"; KIND_CHAT -> "Chat"; else -> "Outis" }
    }

    /** A picture's first look: an animation or SVG on the wiki file route shows the server's still (`thumb=1`,
     * the poster frame; Coil has no SVG decoder); other pictures as they are. */
    fun stillUrl(p: MessagePicture): String {
        val vault = p.url.startsWith("/api/vault/file?")
        return if (vault && (p.animated || p.format.equals("svg", ignoreCase = true)) && "thumb=" !in p.url) "${p.url}&thumb=1" else p.url
    }


    /** One checklist entry's answer while the form is open: state `done` / `not_done` / `snooze` ("" = none). */
    data class EntryAnswer(val state: String = "", val date: String = "", val note: String = "")

    private val DATE = Regex("""^\d{4}-\d{2}-\d{2}$""")

    /** What blocks Submit ("" = fine): an unanswered required question, a snooze without a date. */
    fun formError(qs: List<MessageQuestion>, values: Map<String, String>, multi: Map<String, Set<String>>,
                  checks: Map<String, Map<String, EntryAnswer>>): String {
        qs.forEachIndexed { i, q ->
            if (q.kind == "checklist") {
                val bad = q.entries.firstOrNull { e -> checks[q.id]?.get(e.id)?.let { it.state == "snooze" && !DATE.matches(it.date) } == true }
                if (bad != null) return "Pick a date (YYYY-MM-DD) to snooze “${bad.label}” to."
            } else if (q.required) {
                val empty = if (isMulti(q)) multi[q.id].isNullOrEmpty() else values[q.id].isNullOrBlank()
                if (empty) return "Answer Q${i + 1} first: ${q.question}"
            }
        }
        return ""
    }

    fun isMulti(q: MessageQuestion) = q.kind == "multi" || (q.kind == "cards" && q.multi)

    /** The rows `POST /api/messages/{id}/answer` takes. */
    fun answerRows(qs: List<MessageQuestion>, values: Map<String, String>, multi: Map<String, Set<String>>,
                   checks: Map<String, Map<String, EntryAnswer>>): JsonArray = buildJsonArray {
        for (q in qs) add(buildJsonObject {
            put("id", q.id)
            when {
                q.kind == "checklist" -> put("value", buildJsonArray {
                    for (e in q.entries) {
                        val a = checks[q.id]?.get(e.id) ?: continue
                        if (a.state.isBlank()) continue
                        add(buildJsonObject {
                            put("id", e.id); put("state", a.state)
                            if (a.state == "snooze") put("date", a.date.trim())
                            if (a.note.isNotBlank()) put("note", a.note.trim())
                        })
                    }
                })
                isMulti(q) -> put("value", buildJsonArray { q.options.map { it.label }.filter { it in multi[q.id].orEmpty() }.forEach { add(JsonPrimitive(it)) } })
                else -> values[q.id]?.takeIf { it.isNotBlank() }?.let { v ->
                    if (q.kind == "number") v.toDoubleOrNull()?.let { put("value", JsonPrimitive(it)) } ?: put("value", v) else put("value", v)
                }
            }
        })
    }

    /** Answered: one (question, answer) line per question, checklist entries in words. */
    fun summaryLines(answers: List<MessageAnswer>): List<Pair<String, String>> = answers.mapIndexed { i, a ->
        val v = a.value
        val text = when {
            v == null || v is JsonNull -> "(skipped)"
            v is JsonArray && v.firstOrNull() is JsonObject -> v.mapNotNull { it as? JsonObject }.joinToString("; ") { e ->
                val st = e["state"]?.jsonPrimitive?.contentOrNull
                val what = when (st) { "done" -> "done"; "not_done" -> "not done"; "snooze" -> "snooze to ${e["date"]?.jsonPrimitive?.contentOrNull.orEmpty()}"; else -> "no answer" }
                val note = e["note"]?.jsonPrimitive?.contentOrNull?.let { " (note: $it)" }.orEmpty()
                "${e["label"]?.jsonPrimitive?.contentOrNull.orEmpty()}: $what$note"
            }
            v is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.joinToString(", ")
            v is JsonPrimitive -> v.contentOrNull ?: "(skipped)"
            else -> v.toString()
        }
        "Q${i + 1} ${a.question}" to (text + (a.note?.takeIf { it.isNotBlank() }?.let { " (note: $it)" } ?: ""))
    }

    /** The chat a chat message came from (null for automation messages). */
    fun chatId(m: UserMessage): String? = m.sourceId?.takeIf { m.sourceKind == KIND_CHAT && it.isNotBlank() }

    /** Automations arg that opens the run screen (`run:<id>`, AutomationsArg), else the automation. */
    fun automationArg(m: UserMessage): String? {
        if (m.sourceKind != KIND_AUTOMATION) return null
        m.runId?.takeIf { it.isNotBlank() }?.let { return "run:$it" }
        return m.sourceId?.takeIf { it.isNotBlank() }
    }

    /** True while the automation is still answering the last reply. */
    fun replyPending(thread: List<MessageThreadEntry>): Boolean = thread.any { it.role != "user" && it.status == "pending" }

    /** Next page appended, ids already shown kept once (a new message can shift the server's pages). */
    fun append(shown: List<UserMessage>, page: List<UserMessage>): List<UserMessage> {
        val seen = shown.mapTo(HashSet()) { it.id }
        return shown + page.filter { seen.add(it.id) }
    }

    /** [list] with message [id] marked read / unread. */
    fun withRead(list: List<UserMessage>, id: String, read: Boolean): List<UserMessage> =
        list.map { if (it.id == id) it.copy(read = read) else it }

    /** All read (Mark all read). */
    fun allRead(list: List<UserMessage>): List<UserMessage> = list.map { if (it.read) it else it.copy(read = true) }

    /**
     * Unread count after message [m] turns [read]. Archived messages are not counted by the server
     * (`unread_count`), so their changes leave it alone. Never below 0.
     */
    fun unreadAfter(count: Int, m: UserMessage, read: Boolean): Int = when {
        m.archived || m.read == read -> count
        read -> (count - 1).coerceAtLeast(0)
        else -> count + 1
    }

    /** Unread count after [m] moves to / from the archive. */
    fun unreadAfterArchive(count: Int, m: UserMessage, archived: Boolean): Int = when {
        m.read || m.archived == archived -> count
        archived -> (count - 1).coerceAtLeast(0)
        else -> count + 1
    }

    /** Unread count after [m] is deleted. */
    fun unreadAfterDelete(count: Int, m: UserMessage): Int =
        if (!m.read && !m.archived) (count - 1).coerceAtLeast(0) else count

    /** Day heading of a message: "Today", "Yesterday", else `16 Nov 2026`; "Earlier" without a time. */
    fun dayLabel(createdAt: String?, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String {
        val day = RelTime.parse(createdAt)?.atZone(zone)?.toLocalDate() ?: return "Earlier"
        return when (day) {
            today -> "Today"
            today.minusDays(1) -> "Yesterday"
            else -> DateText.date(day)
        }
    }

    /** Messages under day headings, newest first (list order kept). */
    fun groups(list: List<UserMessage>, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): List<Pair<String, List<UserMessage>>> {
        val out = LinkedHashMap<String, MutableList<UserMessage>>()
        for (m in list) out.getOrPut(dayLabel(m.createdAt, today, zone)) { mutableListOf() }.add(m)
        return out.map { (k, v) -> k to v.toList() }
    }

    /** Row time: `14:05` today, else `16 Nov`/`16 Nov 2026` (DateText). */
    fun rowTime(createdAt: String?, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String {
        val t = RelTime.parse(createdAt)?.atZone(zone) ?: return ""
        return if (t.toLocalDate() == today) DateText.time(t) else DateText.shortDate(t.toLocalDate(), today)
    }

    /** Detail time: `16 Nov 2026, 14:05`. */
    fun fullTime(createdAt: String?, zone: ZoneId = ZoneId.systemDefault()): String =
        RelTime.parse(createdAt)?.let { DateText.dateTime(it, zone) } ?: ""

    /** Words of the Delete confirm (no Trash for messages). */
    const val DELETE_TITLE = "Delete message"
    const val DELETE_TEXT = "Delete this message for good? Archive keeps it out of the way instead."
}
