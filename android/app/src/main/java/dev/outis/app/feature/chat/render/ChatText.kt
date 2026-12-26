package dev.outis.app.feature.chat.render

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/**
 * The in-app item a tool row opens (static/js/chat/renderer.js:697 getToolActionTarget): a web hash
 * (`#note-<id>`, `#plan`, ...) that the chat's link handler routes, or an external URL (fetched page).
 */
data class ToolTarget(val href: String, val title: String, val external: Boolean = false)

/** Visual tools that make an image (toolCards.js _VISUAL_MAKERS); make_visual = saved history. */
val VISUAL_MAKERS = setOf("make_visual", "make_graphic", "draw_custom", "animate_puppets")

object ToolTargets {
    private val calendarReadActions = setOf("agenda", "calendar", "schedule", "calendars")
    private val safeId = Regex("^[A-Za-z0-9_.:@-]{2,160}$")

    private data class Def(val test: Regex, val kind: String, val title: String, val fields: List<String>, val fallback: String)

    private val defs = listOf(
        Def(Regex("(?:^|__)manage_memory$|^(?:save_memory|search_memory)$"), "memory", "Open memory", listOf("memory_id", "id"), "memory"),
        Def(Regex("(?:^|__)(?:manage_wiki|find_wiki|write_wiki|organise_wiki|file_to_wiki|wiki_canvas)$"), "note", "Open wiki page", listOf("note_id", "id"), "notes"),
        Def(Regex("(?:^|__)(?:find|save|control)_automations?$"), "automation", "Open automation", listOf("automation_id", "id"), "automations"),
        Def(Regex("(?:^|__)manage_documents$|^(?:create|update|edit)_document$"), "document", "Open document", listOf("doc_id", "document_id", "id"), "documents"),
        Def(Regex("(?:^|__)manage_skills$"), "skill", "Open skill", listOf("skill_name", "name", "skill_id"), "skills"),
        Def(Regex("(?:^|__)manage_research$|^trigger_research$"), "research", "Open research", listOf("research_session_id", "session_id", "research_id", "id"), "research"),
    )

    private fun args(command: String?): JsonObject? =
        attempt { OutisJson.parseToJsonElement(command ?: "{}") as? JsonObject }.getOrNull()

    private fun field(o: JsonObject?, k: String): String? = (o?.get(k) as? JsonPrimitive)?.contentOrNull

    private fun target(kind: String, id: String?, title: String): ToolTarget? {
        val v = id?.trim().orEmpty()
        return if (safeId.matches(v)) ToolTarget("#$kind-$v", title) else null
    }

    private fun hashFrom(text: String, kind: String): String? =
        Regex("#$kind-([A-Za-z0-9_.:@-]+)").find(text)?.groupValues?.get(1)?.takeIf { safeId.matches(it) }

    private fun outputText(ev: JsonObject): String =
        listOf("output", "response", "results", "content", "anchor").mapNotNull { k ->
            ev[k]?.let { (it as? JsonPrimitive)?.contentOrNull ?: it.toString() }
        }.joinToString("\n")

    /** web_fetch's URL (chat/renderer.js `_webFetchUrlFromCommand`), only http(s). */
    fun fetchUrl(command: String?): String? {
        val raw = command?.trim().orEmpty()
        if (raw.isEmpty()) return null
        val u = args(raw)?.let { field(it, "url") } ?: raw.split(Regex("\\s+")).first()
        val full = if (u.contains("://")) u else "https://$u"
        return full.takeIf { it.startsWith("http://") || it.startsWith("https://") }
    }

    private val calendarReadTools = listOf("find_tasks", "manage_tasks")

    fun isCalendarRead(tool: String, a: JsonObject?): Boolean {
        val lower = tool.lowercase()
        if (calendarReadTools.none { lower == it || lower.endsWith("__$it") }) return false
        return field(a, "action")?.lowercase() in calendarReadActions
    }

    private val planTools = listOf("update_steps", "log_plan_item", "update_acceptance", "report_plan_check", "update_plan")

    /** [ev] is the saved tool event (`tool`, `command`, `output`, ids). */
    fun of(ev: JsonObject): ToolTarget? {
        val tool = ev.s("tool").orEmpty()
        val lower = tool.lowercase()
        val command = ev.s("command")
        val a = args(command)
        val out = outputText(ev)
        if (planTools.any { lower == it || lower.endsWith(it) }) return ToolTarget("#plan", "Show plan")
        if (lower == "web_search" || lower.endsWith("web_search") || lower.contains("__web_search")) return null
        if (lower == "web_fetch" || lower.endsWith("web_fetch") || lower.contains("__web_fetch")) {
            return fetchUrl(command)?.let { ToolTarget(it, "Open fetched page", external = true) }
        }
        if (isCalendarRead(lower, a)) {
            val uid = ev.s("uid") ?: ev.a("events").singleOrNull()?.obj()?.s("uid")
                ?: Regex("#event-([A-Za-z0-9_.:-]+)").find("${command.orEmpty()}\n${ev.s("output").orEmpty()}\n${ev.s("anchor").orEmpty()}")?.groupValues?.get(1)
            uid?.let { target("event", it, "Open calendar event") }?.let { return it }
            val start = field(a, "start")?.take(10).orEmpty()
            return if (Regex("^\\d{4}-\\d{2}(?:-\\d{2})?$").matches(start)) ToolTarget("#event-$start", "Open calendar range")
            else ToolTarget("#calendar", "Open calendar")
        }
        defs.firstOrNull { it.test.containsMatchIn(lower) }?.let { d ->
            for (f in d.fields) {
                val cand = ev[f]?.let { (it as? JsonPrimitive)?.contentOrNull } ?: field(a, f)
                target(d.kind, cand, d.title)?.let { return it }
            }
            hashFrom(out, d.kind)?.let { h -> target(d.kind, h, d.title)?.let { return it } }
            when (d.kind) {
                "automation" -> Regex("\\(([0-9a-f]{8}-[0-9a-f-]{27,})\\)", RegexOption.IGNORE_CASE).find(out)?.let { m -> target("automation", m.groupValues[1], d.title)?.let { return it } }
                "note" -> Regex("[-*]\\s*\\[([A-Za-z0-9_.:@-]{2,160})]\\s+\\*\\*").find(out)?.let { m -> target("note", m.groupValues[1], d.title)?.let { return it } }
                "memory" -> Regex("`([A-Za-z0-9_-]{4,160})`").find(out)?.let { m -> target("memory", m.groupValues[1], d.title)?.let { return it } }
            }
            return ToolTarget("#${d.fallback}", "Open ${d.fallback}")
        }
        if (lower.contains("read_email") || lower.endsWith("email")) {
            val uid = ev.s("uid") ?: field(a, "uid")
            if (uid != null && Regex("^\\d+$").matches(uid)) {
                val folder = (ev.s("folder") ?: field(a, "folder"))?.ifBlank { null } ?: "INBOX"
                val account = ev.s("account_id") ?: ev.s("account") ?: field(a, "account_id") ?: field(a, "account") ?: ""
                fun clean(v: String) = v.replace(Regex("[^A-Za-z0-9_.@-]"), "_")
                return target("email", listOf(clean(folder), uid, clean(account)).filter { it.isNotEmpty() }.joinToString(":"), "Open email")
            }
            return target("email", hashFrom(out, "email"), "Open email")
        }
        if (lower == "generate_image" || lower.endsWith("image_gen") || lower in VISUAL_MAKERS) {
            return target("image", ev.s("image_id") ?: field(a, "image_id"), "Open image")
        }
        if (lower == "manage_session" || lower.endsWith("manage_session")) {
            return target("session", ev.s("session_id") ?: field(a, "session_id") ?: hashFrom(out, "session"), "Open session")
        }
        return null
    }
}

/** One labelled line of a tool's review panel (chat/renderer.js:326 toolReviewHtml). */
data class ReviewPanel(val summary: String, val asked: String, val args: List<Pair<String, String>>, val why: List<String>, val decided: String, val meta: List<String>, val after: String)

object ToolReview {
    private val verdict = mapOf(
        "run" to "allowed", "user" to "allowed", "rule" to "allowed", "grant" to "allowed", "ask" to "held for you", "failed" to "held for you",
        "block" to "refused", "blocked_list" to "refused", "rule_deny" to "refused", "fix" to "sent back",
    )
    private val risk = mapOf(
        "low" to "low (read-only or routine, easy to undo)",
        "high" to "high (serious but limited harm possible)",
        "too_destructive" to "too destructive (catastrophic, never runs)",
    )
    private val auth = mapOf(
        "explicitly_yes" to "you asked for this (explicitly_yes)",
        "neutral" to "you did not mention this (neutral)",
        "explicitly_no" to "you said not to (explicitly_no)",
    )

    private fun source(review: JsonObject, action: String): String = when {
        action == "blocked_list" -> "Blocked list"
        action == "user" -> "Your approval"
        (action == "rule" || action == "rule_deny") && !review.b("reviewed") -> "Trust rule"
        action == "grant" && !review.b("reviewed") -> "Allowed in this chat"
        action == "block" && review.s("model") == null -> "Automation setting"
        else -> "Auto-review"
    }

    private fun text(v: kotlinx.serialization.json.JsonElement?): String = (v as? JsonPrimitive)?.contentOrNull ?: v?.toString().orEmpty()

    /** chat/renderer.js `_reviewCall`: the server's `review.call`, else parsed from the command. */
    private fun call(ev: JsonObject, review: JsonObject): Triple<String, List<Pair<String, String>>, Pair<String, String>?> {
        val c = review.o("call")
        if (c != null) {
            val args = c.a("args").mapNotNull { e -> (e as? JsonArray)?.takeIf { it.size >= 2 }?.let { text(it[0]) to text(it[1]) } }
            val target = c.s("target")?.let { (c.s("target_key") ?: "") to it }
            return Triple(c.s("title") ?: ev.s("tool") ?: "tool", args, target)
        }
        val tool = ev.s("tool") ?: "tool"
        val words = if (tool.startsWith("mcp__")) tool.split("__").drop(2).joinToString(" ") else tool
        val title = words.replace('_', ' ').replaceFirstChar { it.uppercase() }
        val cmd = ev.s("command")
        val parsed = attempt { OutisJson.parseToJsonElement(cmd ?: "") as? JsonObject }.getOrNull()
        val args = parsed?.entries?.filter { (_, v) -> !(v is JsonPrimitive && v.contentOrNull.isNullOrEmpty()) && !(v is JsonArray && v.isEmpty()) }
            ?.take(12)?.map { (k, v) -> k to text(v) }
            ?: listOfNotNull(cmd?.takeIf { it.isNotBlank() }?.let { "input" to it })
        val keys = listOf("to", "recipient", "recipients", "title", "name", "summary", "subject", "path", "file", "url", "query", "command", "id", "input")
        val found = keys.firstOrNull { k -> args.any { it.first == k && it.second.isNotEmpty() } }
        val target = found?.let { k -> k to args.first { it.first == k }.second.replace(Regex("\\s+"), " ").take(80) }
        return Triple(title, args, target)
    }

    fun panel(ev: JsonObject): ReviewPanel? {
        val review = ev.o("review") ?: return null
        val action = if (review.b("failed")) "failed" else review.s("action").orEmpty()
        val v = verdict[action] ?: action.ifEmpty { "checked" }
        val (title, args, target) = call(ev, review)
        val tgt = target?.let { (k, t) -> (if (k in setOf("to", "recipient", "recipients")) " to " else " · ") + t }.orEmpty()
        val why = listOfNotNull(
            review.o("call").s("request")?.let { "You asked: “$it”" },
            review.o("call").s("intent")?.let { "Agent said: “$it”" },
        )
        val said = when {
            action == "failed" -> "The reviewer gave no usable answer, so the call waits for you."
            review.s("reason") != null && review.s("reason") != "ok" -> review.s("reason")!!
            action == "run" -> "Looks fine to run."
            else -> ""
        }
        val meta = listOfNotNull(
            review.s("risk")?.let { "Risk: " + (risk[it] ?: it) },
            review.s("authorization")?.let { "Your request: " + (auth[it] ?: it) },
            review.s("held")?.let { (if (action == "blocked_list") "Rule: " else "Checked because: ") + it },
            review.s("model")?.let { "Reviewer: $it" + (review.s("seconds")?.let { s -> " · $s s" } ?: "") },
        )
        return ReviewPanel(
            summary = "${source(review, action)} $v: $title$tgt",
            asked = "$title (${ev.s("tool").orEmpty()})",
            args = args,
            why = why,
            decided = v.replaceFirstChar { it.uppercase() } + "." + if (said.isNotEmpty()) " $said" else "",
            meta = meta,
            after = outcome(ev, action),
        )
    }

    private fun outcome(ev: JsonObject, action0: String): String {
        val ask = ev.o("ask_user")
        val answer = ask?.takeIf { it.s("kind") == "tool_approval" }?.s("resolved")?.takeIf { it.isNotBlank() && it != "false" }
        if (answer == "deny") return "Did not run: you denied it."
        if (answer != null && !ev.b("approved")) return "Approved by you."
        val action = if (answer != null) "user" else action0
        if (action == "ask" || action == "failed" || (answer == null && (ev.b("approval_required") || ask.s("kind") == "tool_approval"))) return "Did not run: waiting for your approval."
        if (action == "fix") return "Did not run: sent back to the agent to fix the call."
        if (action in setOf("block", "blocked_list", "rule_deny")) return "Did not run."
        if (!ev.containsKey("exit_code") && !ev.containsKey("output") && !ev.containsKey("error")) return ""
        val exit = ev.i("exit_code")
        val ok = exit == null || exit == 0
        val raw = ((if (ok) ev.s("output") else ev.s("error") ?: ev.s("output")) ?: "").replace(Regex("\\s+"), " ").trim()
        val preview = if (raw.length > 200) raw.take(199) + "…" else raw
        return (if (ok) "Ran: done." else "Ran: failed.") + if (preview.isNotEmpty()) " $preview" else ""
    }
}

/** A `describe` link (src/tools/describe.py): `{href, label}`. In-app hashes route; http(s) opens outside. */
data class DescribeLink(val href: String, val label: String)

/** The plain-words parts of a tool event (chat/renderer.js `toolDescribeParts`). */
data class Describe(
    val asked: String,
    val links: List<DescribeLink>,
    val headline: String?,
    val found: List<DescribeLink>,
    val lines: List<String>,
    val chars: Int?,
    val args: List<Pair<String, String>>,
    /** A bulk / move run's Undo (`result.undo.run`, `bulk-<12 hex>`). */
    val undoRun: String?,
    val failed: Boolean,
)

object Describes {
    private val inApp = Regex("^#(?:session|note|email|event|document|automation|todo|memory|skill|research|entity)-[A-Za-z0-9_.:@%-]+$|^#open=(?:library|notes)&[A-Za-z0-9_.:@%=&+~-]+$")
    private val bulkRun = Regex("^bulk-[0-9a-f]{12}$")

    private fun links(list: List<kotlinx.serialization.json.JsonElement>): List<DescribeLink> = list.mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        val href = o.s("href").orEmpty()
        val label = o.s("label") ?: href
        when {
            inApp.matches(href) -> DescribeLink(href, label)
            href.startsWith("http://") || href.startsWith("https://") -> DescribeLink(href, label)
            else -> null
        }
    }

    fun of(ev: JsonObject): Describe? {
        val d = ev.o("describe") ?: return null
        val asked = d.s("asked")?.takeIf { it.isNotBlank() } ?: return null
        val res = d.o("result")
        return Describe(
            asked = asked,
            links = links(d.a("links")),
            headline = res.s("headline"),
            found = links(res.a("links")),
            lines = res.a("lines").mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
            chars = res.i("chars"),
            args = d.a("args").mapNotNull { e -> (e as? JsonArray)?.takeIf { it.size >= 2 }?.let { ((it[0] as? JsonPrimitive)?.contentOrNull ?: "") to ((it[1] as? JsonPrimitive)?.contentOrNull ?: it[1].toString()) } },
            undoRun = res.o("undo").s("run")?.takeIf { bulkRun.matches(it) },
            failed = res.b("failed"),
        )
    }

    private val mdLink = Regex("\\[([^\\]\\n]+)]\\(([^)\\s]+)\\)")
    private val idSuffix = Regex("\\s*\\(id:\\s*[A-Za-z0-9_.:@-]+\\)")

    /**
     * A result headline / line as plain text with its links: the server copies the tool's Markdown
     * (`- [Title](#todo-…) · date (id: …)`), so the list marker, `**` and the `(id: …)` tail go and each
     * `[label](href)` becomes [label] linked to href (the web shows these as link text, not source).
     */
    fun inline(line: String): Pair<String, List<Pair<IntRange, String>>> {
        val s = idSuffix.replace(line.trim().removePrefix("- ").removePrefix("* ").trimStart(), "").replace("**", "")
        val sb = StringBuilder()
        val links = mutableListOf<Pair<IntRange, String>>()
        var last = 0
        for (m in mdLink.findAll(s)) {
            sb.append(s, last, m.range.first)
            val start = sb.length
            sb.append(m.groupValues[1])
            links += (start until sb.length) to m.groupValues[2]
            last = m.range.last + 1
        }
        sb.append(s.substring(last))
        return sb.toString().trimEnd() to links
    }

    /** chat/renderer.js `safeToolScreenshotSrc`: only inline base64 images. */
    fun screenshotBase64(ev: JsonObject): Pair<String, String>? {
        val src = ev.s("screenshot")?.trim().orEmpty()
        val m = Regex("^data:image/(png|jpe?g|gif|webp);base64,([A-Za-z0-9+/=\\s]+)$", RegexOption.IGNORE_CASE).find(src) ?: return null
        return m.groupValues[1] to m.groupValues[2].replace(Regex("\\s"), "")
    }

    /** The Undo result line (chat/renderer.js `_wireToolUndo`). */
    fun undoResult(out: JsonObject): Pair<String, String> {
        val u = out.o("undo")
        val n = u.i("undone") ?: 0
        val c = u.i("conflicts") ?: 0
        val left = if (c > 0) " $c changed since and ${if (c == 1) "was" else "were"} left as ${if (c == 1) "it is" else "they are"}." else ""
        return if (n > 0) "Undone" to "Put back $n item${if (n == 1) "" else "s"}.$left" else "Nothing put back" to "Nothing put back: it changed again since."
    }
}

/**
 * The web's sensitive-info blur (static/js/chat/censor.js): the same patterns, applied to the Markdown outside code.
 * A match becomes a link `[•••• (label)](outis-reveal:N)` that the answer's link handler
 * toggles; revealed matches stay as written.
 */
object Censor {
    data class Match(val range: IntRange, val label: String)

    private val patterns = listOf(
        Regex("\\b[a-zA-Z0-9._%+\\-]+@[a-zA-Z0-9.\\-]+\\.[a-zA-Z]{2,}\\b") to "email",
        Regex("\\b(sk-[a-zA-Z0-9]{20,}|pk-[a-zA-Z0-9]{20,}|ghp_[a-zA-Z0-9]{36,}|gho_[a-zA-Z0-9]{36,}|glpat-[a-zA-Z0-9\\-_]{20,}|xox[bpras]-[a-zA-Z0-9\\-]{10,}|npm_[a-zA-Z0-9]{36,}|AKIA[A-Z0-9]{12,})\\b") to "api-key",
        Regex("Bearer\\s+[A-Za-z0-9._\\-]{20,}") to "token",
        Regex("(?:password|passwd|secret|api[_\\-]?key|access[_\\-]?token|auth[_\\-]?token|private[_\\-]?key|client[_\\-]?secret)\\s*[:=]\\s*[\"']?[^\\s\"'<]{4,}[\"']?", RegexOption.IGNORE_CASE) to "credential",
        Regex("(?:password|passwd|secret|api[_\\-]?key|access[_\\-]?token|auth[_\\-]?token|private[_\\-]?key|client[_\\-]?secret)\\s{2,}[^\\s<]{4,}", RegexOption.IGNORE_CASE) to "credential",
        Regex("-----BEGIN\\s[\\w\\s]*PRIVATE KEY-----[\\s\\S]*?-----END\\s[\\w\\s]*PRIVATE KEY-----") to "private-key",
        Regex("\\b[0-9a-f]{32,}\\b", RegexOption.IGNORE_CASE) to "hash",
        Regex("\\beyJ[A-Za-z0-9_\\-]{10,}\\.eyJ[A-Za-z0-9_\\-]{10,}\\.[A-Za-z0-9_\\-]{10,}\\b") to "jwt",
        Regex("\\b(?:10\\.\\d{1,3}|172\\.(?:1[6-9]|2\\d|3[01])|192\\.168)\\.\\d{1,3}\\.\\d{1,3}(?::\\d+)?\\b") to "internal-ip",
    )

    /** Non-overlapping matches in [text], first pattern wins. */
    fun matches(text: String): List<Match> {
        val out = mutableListOf<Match>()
        for ((re, label) in patterns) {
            re.findAll(text).forEach { m -> if (out.none { it.range.first <= m.range.last && m.range.first <= it.range.last }) out += Match(m.range, label) }
        }
        return out.sortedBy { it.range.first }
    }

    private val skip = Regex("(```[\\s\\S]*?(?:```|$)|`[^`\n]*`|]\\([^)\\s]*\\))")

    /** [md] with every match outside code replaced by a reveal link; [revealed] indexes stay as written. */
    fun apply(md: String, revealed: Set<Int>): String {
        val sb = StringBuilder()
        var idx = 0
        val parts = skip.split(md).let { prose ->
            val codes = skip.findAll(md).map { it.value }.toList()
            prose.mapIndexed { i, p -> p to codes.getOrNull(i) }
        }
        for ((prose, code) in parts) {
            var last = 0
            for (m in matches(prose)) {
                sb.append(prose, last, m.range.first)
                val raw = prose.substring(m.range)
                sb.append(if (idx in revealed) raw else "[•••• (${m.label})](outis-reveal:$idx)")
                idx++
                last = m.range.last + 1
            }
            sb.append(prose.substring(last))
            code?.let(sb::append)
        }
        return sb.toString()
    }
}

/**
 * The server's long-list overflow (src/agent/loop.py: `<!-- ody-more-<kind>:<id>\n...\n-->` then
 * `[...and N more <kind>](#<kind>-more-<id>)`, web ui/widgets/markdown.js:1604): the link toggles the hidden rows in place.
 */
object MoreLists {
    private val comment = Regex("<!-- ody-more-(notes|skills|memories|events|sessions):([A-Za-z0-9_-]{6,40})\\n([\\s\\S]*?)\\n-->\\n?")
    val href = Regex("^#(notes|skills|memories|events|sessions)-more-([A-Za-z0-9_-]{6,40})$")

    fun apply(md: String, open: Set<String>): String {
        if (!md.contains("<!-- ody-more-")) return md
        val payloads = comment.findAll(md).associate { it.groupValues[2] to it.groupValues[3] }
        var out = comment.replace(md, "")
        for ((id, text) in payloads) {
            if (id !in open) continue
            val link = Regex("\\[([^\\]]*)]\\(#(notes|skills|memories|events|sessions)-more-${Regex.escape(id)}\\)")
            out = link.replace(out) { m -> "\n" + text + "\n\n[Show less](#${m.groupValues[2]}-more-$id)" }
        }
        return out
    }

    fun idOf(link: String): String? = href.find(link)?.groupValues?.get(2)
}

/** Memories used by an answer (`metadata.memories_used`: `{type: profile|recalled, text}`, chat/renderer.js:2893). */
data class UsedMemory(val type: String, val text: String)

object UsedMemories {
    fun label(list: List<UsedMemory>): String {
        val profile = list.count { it.type == "profile" }
        val recalled = list.count { it.type == "recalled" }
        return listOfNotNull(profile.takeIf { it > 0 }?.let { "$it profile" }, recalled.takeIf { it > 0 }?.let { "$it recalled" })
            .joinToString(", ").ifEmpty { "${list.size} memories" }
    }
}

/** Image pricing (chat/renderer.js:1418 IMAGE_PRICING, getImageCost). */
object ImageCost {
    private val pricing = mapOf(
        "gpt-image-1.5" to mapOf("low" to listOf(0.009, 0.013, 0.013), "medium" to listOf(0.034, 0.05, 0.05), "high" to listOf(0.133, 0.2, 0.2)),
        "gpt-image-1" to mapOf("low" to listOf(0.011, 0.016, 0.016), "medium" to listOf(0.042, 0.063, 0.063), "high" to listOf(0.167, 0.25, 0.25)),
        "gpt-image-1-mini" to mapOf("low" to listOf(0.005, 0.006, 0.006), "medium" to listOf(0.011, 0.015, 0.015), "high" to listOf(0.036, 0.052, 0.052)),
    )
    private val sizes = listOf("1024x1024", "1024x1536", "1536x1024")

    fun cost(model: String?, quality: String?, size: String?): Double? {
        val m = model?.lowercase() ?: return null
        val (_, quals) = pricing.entries.firstOrNull { m.contains(it.key) } ?: return null
        val q = quals[(quality ?: "medium").lowercase()] ?: quals["medium"] ?: return null
        val i = sizes.indexOf(size).takeIf { it >= 0 } ?: 0
        return q[i]
    }

    /** The image footer line: model · size · quality · cost (chat/renderer.js:2671). */
    fun line(model: String?, size: String?, quality: String?, animated: Boolean = false): String? {
        val parts = listOfNotNull(ImageLabel.of(model, animated), size, quality).filter { it.isNotBlank() } +
            listOfNotNull(cost(model, quality, size)?.let { c -> "$" + if (c < 0.01) "%.4f".format(java.util.Locale.ROOT, c) else "%.3f".format(java.util.Locale.ROOT, c) })
        return parts.joinToString(" · ").ifEmpty { null }
    }
}

/** People-facing name of an image's `model` tag (src/gallery/visuals/catalog.py source_label; web ui/widgets/imageLabel.js). */
object ImageLabel {
    val visual = mapOf(
        "figure" to "Key figure", "figures" to "Figure set", "compare" to "Comparison", "ranking" to "Ranking",
        "steps" to "Steps", "timeline" to "Timeline", "breakdown" to "Breakdown", "trend" to "Trend",
        "change" to "Before and after", "tradeoff" to "Trade-off", "definition" to "Definition", "quote" to "Quote",
        "callout" to "Callout", "profile" to "Profile", "matrix" to "2x2 matrix", "outline" to "Outline",
        "relations" to "Relations", "checklist" to "Checklist", "digest" to "Table digest", "cover" to "Cover",
        "flowchart" to "Flowchart", "sequence" to "Sequence diagram", "mindmap" to "Mind map", "tree" to "Org chart / tree",
        "network" to "Network graph", "bar" to "Bar chart", "line" to "Line chart", "pie" to "Pie / donut",
        "scatter" to "Scatter plot", "table" to "Table", "code" to "QR / barcode", "scene" to "Drawing", "svg" to "SVG drawing", "frames" to "Workspace image",
        "mermaid" to "Mermaid diagram", "recipe" to "Animation", "transfer" to "Animation", "cycle" to "Animation",
        "before_after" to "Animation", "counter" to "Animation", "progress" to "Animation", "field" to "Animation",
        "particles" to "Animation", "annotate" to "Animation",
        "title_card" to "Title card", "lower_third" to "Name strap", "end_card" to "End card", "bumper" to "Bumper", "cutout" to "Cutout animation",
    )
    private val edit = mapOf("upscale" to "Upscaled", "rembg" to "Background removed")
    private val source = mapOf("imported" to "Imported", "chat-upload" to "Chat upload")

    fun of(model: String?, animated: Boolean = false): String {
        val m = model?.trim().orEmpty()
        if (m.isEmpty()) return ""
        source[m]?.let { return it }
        val head = m.substringBefore(':')
        val kind = if (':' in m) m.substringAfter(':') else ""
        if (head == "make_visual" && kind.isNotEmpty()) {
            if (animated && (kind == "scene" || kind == "svg" || kind == "frames")) return "Animation"
            return visual[kind] ?: kind.replace('_', ' ').replaceFirstChar { it.uppercase() }
        }
        if (head == "edit_image" && kind.isNotEmpty()) return edit[kind] ?: "Edited"
        return m.substringAfterLast('/')
    }
}

/** Entity mentions (ui/widgets/markdown.js:1036): `@[Name](entity:<id>)` becomes the entity chip link `[@Name](#entity-<id>)`. */
object EntityMentions {
    private val mention = Regex("@\\[([^\\]\n]{1,200})]\\(entity:([A-Za-z0-9_.:%-]{1,240})\\)")
    fun apply(md: String): String = if (!md.contains("](entity:")) md else mention.replace(md) { "[@${it.groupValues[1]}](#entity-${it.groupValues[2]})" }
    fun has(text: String) = mention.containsMatchIn(text)
}

/**
 * Off-server links tapped in chat ask first (the web shows the host after the link text,
 * ui/widgets/markdown.js `linkHostSuffix`).
 */
object ExternalLinks {
    /** Hostname of [url] without `www.`, lower-cased; the mail domain for `mailto:`; null when none. */
    fun host(url: String): String? {
        val u = url.trim()
        if (u.startsWith("mailto:", ignoreCase = true)) {
            return u.substringAfter(':').substringBefore('?').substringAfterLast('@', "").lowercase().ifBlank { null }
        }
        val h = attempt { java.net.URI(u).host }.getOrNull() ?: return null
        return h.lowercase().removePrefix("www.").ifBlank { null }
    }

    /** True when [url] (already absolute) leaves the app: another host than [baseUrl]'s, or a non-web scheme. */
    fun asks(url: String, baseUrl: String?): Boolean {
        val u = url.trim().let { if (it.startsWith("//")) "https:$it" else it }
        if (u.isEmpty() || u.startsWith("#") || u.startsWith("/")) return false
        val scheme = Regex("^([A-Za-z][A-Za-z0-9+.-]*):").find(u)?.groupValues?.get(1)?.lowercase() ?: return false
        if (scheme != "http" && scheme != "https") return true
        val server = baseUrl?.let { host(it) }
        return server == null || host(u) != server
    }
}
