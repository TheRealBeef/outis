package dev.outis.app.core.platform.events

import dev.outis.app.core.platform.ServerFeatures
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Which notifications to post (pure; EventRulesTest). */
object NotifyRules {
    /** Feed kinds the app shows on screen (Today's Needs you, the chat's cards). */
    val IN_APP_KINDS = setOf("approval", "tool_approval", "ask_user", "question", "plan")
    /** Sources the app shows on screen (src/constants.py APP_SHOWN_SOURCES). */
    val IN_APP_SOURCES = setOf("approvals", "plan_changes", "waiting_for_you")

    /** Where an event goes: - [Delivery.SEEN]: `quiet` (the web toasts it on a focused desktop window), or the
     * app is in the [foreground] with that chat on screen ([visibleChat], set while ChatScreen is resumed); -
     * [Delivery.IN_APP]: the app is in the foreground on another screen and the shell can show it at once
     * ([alertHost]: its snackbar with Open stays until answered or dismissed): approvals, questions, plan
     * changes; - [Delivery.NOTIFY]: everything else, and everything while the app is in the background. A SEEN /
     * IN_APP id is still marked seen and live state still updates (EventDispatcher.handle). */
    fun delivery(event: AppEvent, visibleChat: String?, foreground: Boolean, alertHost: Boolean): Delivery = when {
        event.quiet -> Delivery.SEEN
        !foreground -> Delivery.NOTIFY
        visibleChat != null && event !is AppEvent.Session && event.chat == visibleChat -> Delivery.SEEN
        alertHost && shownInApp(event) -> Delivery.IN_APP
        else -> Delivery.NOTIFY
    }

    /** The in-app alert line for [delivery] IN_APP (the shell's snackbar, with Open). */
    fun alertText(event: AppEvent): String = when (event) {
        is AppEvent.Approval -> "Approval needed: " + event.title
        is AppEvent.AskUser -> "Question: " + NotifyText.summary(event.question, maxChars = 120, maxLines = 1).ifBlank { event.title ?: "Outis asks" }
        is AppEvent.Notification -> event.item.title + (NotifyText.summary(event.item.shortText, maxChars = 100, maxLines = 1).takeIf { it.isNotBlank() }?.let { ": $it" } ?: "")
        else -> ""
    }

    /** The app's own screens show this one (approval / question / plan). */
    fun shownInApp(event: AppEvent): Boolean = when (event) {
        is AppEvent.Approval, is AppEvent.AskUser -> true
        is AppEvent.Notification -> event.item.kind in IN_APP_KINDS || event.item.source in IN_APP_SOURCES
        else -> false
    }

    /** Events that become a notification at all (sessions and pings only update live state). */
    fun notifies(event: AppEvent): Boolean = when (event) {
        is AppEvent.Notification, is AppEvent.Message, is AppEvent.Approval, is AppEvent.AskUser -> true
        else -> false
    }

    /**
     * `POST /api/events/presence` after a change of (foreground, connected): the value to report, or null.
     * Reports only while the stream is connected (the server forgets a device whose stream closed): on
     * coming to the foreground, on a (re)connect while in the foreground, and on going to the background.
     */
    fun presenceReport(prev: Pair<Boolean, Boolean>?, now: Pair<Boolean, Boolean>): Boolean? {
        val (fg, connected) = now
        if (!connected) return null
        val wasReported = prev != null && prev.first && prev.second
        return when {
            fg && !wasReported -> true
            !fg && wasReported -> false
            else -> null
        }
    }
}

/** Notification text (pure; EventRulesTest). */
object NotifyText {
    const val MAX_CHARS = 280
    const val MAX_LINES = 5
    private val head = Regex("^\\s{0,3}(#{1,6}\\s+|>\\s?)")
    private val bullet = Regex("^\\s*([-*+]|\\d+[.)])\\s+")
    private val rule = Regex("^\\s*([-*_]\\s*){3,}$")
    private val link = Regex("!?\\[([^\\]]*)]\\([^)]*\\)")
    private val marks = Regex("(\\*\\*|__|`+|~~)")
    private val think = Regex("(?s)<think>.*?</think>")

    /**
     * A short reading of [text] for the shade, the same as the server's `summary_text`: markdown marks dropped,
     * blank lines and rules skipped, at most [maxLines] whole lines and [maxChars] characters, a long line cut at a
     * word; "…" when more follows (the tap opens the full text).
     */
    fun summary(text: String?, maxChars: Int = MAX_CHARS, maxLines: Int = MAX_LINES): String {
        val rows = think.replace(text.orEmpty(), "").replace("\r", "").split('\n').mapNotNull { raw ->
            if (rule.matches(raw)) return@mapNotNull null
            val isBullet = bullet.containsMatchIn(raw)
            val line = marks.replace(link.replace(bullet.replace(head.replace(raw, ""), ""), "$1"), "")
                .split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")
            if (line.isEmpty()) null else (if (isBullet) "- " else "") + line
        }
        val out = mutableListOf<String>()
        var used = 0
        var more = false
        for (line in rows) {
            val room = maxChars - used - (if (out.isEmpty()) 0 else 1)
            if (out.size >= maxLines || room <= 0) { more = true; break }
            if (line.length > room) {
                var cut = line.take(room)
                val space = cut.trimEnd().lastIndexOf(' ')
                if (space >= room / 2) cut = cut.take(space)
                cut = cut.trimEnd(' ', ',', ';', ':', '-')
                if (cut.isNotEmpty()) out.add(cut)
                more = true
                break
            }
            used += line.length + (if (out.isEmpty()) 0 else 1)
            out.add(line)
        }
        val s = out.joinToString("\n")
        return if (more) s.trimEnd(' ', '.') + "…" else s
    }
}

enum class Delivery { NOTIFY, SEEN, IN_APP }

/** What a notification can do, given the server's `/api/version` features (pure; the fallbacks). */
data class EventCapabilities(val features: Set<String>) {
    /** The live connection exists; without it the app only polls the feed. */
    val stream: Boolean get() = ServerFeatures.EVENTS_STREAM in features
    /** Inline reply / option buttons post `POST /api/chat/{id}/reply`; without it they open the chat. */
    val reply: Boolean get() = ServerFeatures.CHAT_REPLY in features
    /** Approval buttons post `/api/approvals/{id}/decide`; without it the `/api/chat_stream` continuation. */
    val decide: Boolean get() = ServerFeatures.APPROVAL_DECIDE in features
    /** `POST /api/notifications/feed/read` exists. */
    val markRead: Boolean get() = ServerFeatures.APP_CHANNEL in features || stream

    /**
     * How an approval is answered from a notification. A feed item's `item_id` is the `tool_approval_id`,
     * the same id `decide` takes, so both kinds use `decide` when the server has it.
     */
    fun approvalRoute(a: AppEvent.Approval): ApprovalRoute = when {
        decide -> ApprovalRoute.DECIDE
        !a.chatId.isNullOrBlank() -> ApprovalRoute.CHAT_STREAM
        else -> ApprovalRoute.OPEN_APP
    }
}

enum class ApprovalRoute { DECIDE, CHAT_STREAM, OPEN_APP }

/** Approval decisions; button words = app spec `approvals.answers` (src/constants.py APPROVAL_ANSWER_LABELS). */
enum class Decision(val wire: String, private val fallback: String, val done: String) {
    ALLOW_ONCE("approve_task", "Allow this time", "Allowed"),
    ALLOW_CHAT("approve", "Allow for this chat", "Allowed for this chat"),
    DENY("deny", "Deny", "Denied"),
    ;

    val label: String get() = dev.outis.app.core.network.AppSpecs.current.approvalLabel(wire, fallback)

    companion object {
        fun from(wire: String?): Decision? = entries.firstOrNull { it.wire == wire }
    }
}

/** A request the action worker sends (pure; built and checked in EventRulesTest). */
data class ApiRequest(val path: String, val json: JsonObject)

object EventRequests {
    /** `POST /api/chat/{chat_id}/reply {text}` -> `{ok, run_id?}`. */
    fun reply(chatId: String, text: String): ApiRequest =
        ApiRequest("/api/chat/${seg(chatId)}/reply", buildJsonObject { put("text", text) })

    /** A notification answer: the question card's own answer (`POST /api/questions/{id}/answer {text, via}`; the
     *  server settles the card everywhere and delivers it to the chat), else a plain chat reply. */
    fun answer(chatId: String, text: String, questionId: String?): ApiRequest =
        if (questionId.isNullOrBlank()) reply(chatId, text)
        else ApiRequest("/api/questions/${seg(questionId)}/answer", buildJsonObject { put("text", text); put("via", "android") })

    /** `POST /api/approvals/{approval_id}/decide {decision, reason?}` -> `{ok}`. */
    fun decide(approvalId: String, decision: Decision, reason: String?): ApiRequest =
        ApiRequest("/api/approvals/${seg(approvalId)}/decide", buildJsonObject {
            put("decision", decision.wire)
            reason?.trim()?.takeIf { it.isNotEmpty() }?.let { put("reason", it) }
        })

    /** `POST /api/notifications/feed/read {ids}`. */
    fun markRead(ids: Collection<String>): ApiRequest =
        ApiRequest("/api/notifications/feed/read", buildJsonObject { put("ids", JsonArray(ids.map { JsonPrimitive(it) })) })

    /**
     * Older servers: the chat card's continuation, multipart on `/api/chat_stream`
     * (static/js/chat/index.js:2746-2757; src/chat/routes/chat.py:2350 takes approve / approve_task / deny).
     * The server reads a missing `allow_bash` / `allow_web_search` as allowed, so both are always sent:
     * false unless the user's stored `tool_toggles` ([web] = `web_agent`, [shell] = `bash_agent`) say true.
     */
    fun chatStreamApproval(
        sessionId: String,
        approvalId: String,
        decision: Decision,
        reason: String?,
        web: Boolean = false,
        shell: Boolean = false,
    ): Map<String, String> =
        linkedMapOf(
            "message" to "",
            "session" to sessionId,
            "tool_approval_id" to approvalId,
            "tool_approval_decision" to decision.wire,
            "mode" to "agent",
            "allow_web_search" to web.toString(),
            "allow_bash" to shell.toString(),
            "client_runtime_context" to buildJsonObject { put("surface", "outis-android") }.toString(),
        ).apply { reason?.trim()?.takeIf { it.isNotEmpty() }?.let { put("tool_approval_reason", it) } }

    private fun seg(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
}

/**
 * Small LRU of feed ids already notified, so the stream, the poll and a reconnect replay never notify
 * one id twice. Serialised as a newline-separated list (oldest first) in ShellPrefs.
 */
class SeenIds(private val capacity: Int = 256, initial: List<String> = emptyList()) {
    private val ids = LinkedHashSet<String>()

    init {
        initial.forEach { add(it) }
    }

    operator fun contains(id: String): Boolean = id in ids

    /** Adds [id]; returns false when it was already seen (then it moves to the newest end). */
    fun add(id: String): Boolean {
        val fresh = ids.remove(id).not()
        ids.add(id)
        while (ids.size > capacity) ids.remove(ids.first())
        return fresh
    }

    val size: Int get() = ids.size
    fun encode(): String = ids.joinToString("\n")

    companion object {
        fun decode(raw: String?, capacity: Int = 256) = SeenIds(capacity, raw?.split('\n')?.filter { it.isNotBlank() }.orEmpty())
    }
}
