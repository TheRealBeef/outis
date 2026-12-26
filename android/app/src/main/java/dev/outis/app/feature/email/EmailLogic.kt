package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import java.net.URLDecoder
import java.net.URLEncoder

/** One recipient chip. */
data class Recipient(val name: String, val address: String) {
    /** The header form the server takes: `"Name" <a@b>` when the name needs quoting, else `Name <a@b>`. */
    val header: String
        get() = when {
            name.isBlank() || name.equals(address, ignoreCase = true) -> address
            name.any { it in ",;<>\"@" } -> "\"${name.replace("\"", "")}\" <$address>"
            else -> "$name <$address>"
        }
    val label: String get() = name.ifBlank { address }
}

/**
 * Recipient chip parsing. Address validation only: a token becomes a chip when it is an email
 * address (bare, `<a@b>`, or `Name <a@b>`); anything else stays an invalid chip the user fixes.
 * No free-text intent parsing.
 */
object Recipients {
    private val ADDR = Regex("""^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$""")
    private val ANGLE = Regex("""^(.*?)<\s*([^<>]+?)\s*>\s*$""")

    fun isValidAddress(addr: String): Boolean {
        val a = addr.trim()
        if (a.length > 254 || a.contains("..")) return false
        val at = a.lastIndexOf('@')
        if (at < 1 || at > 64) return false
        return ADDR.matches(a)
    }

    /** Lower-cased bare address of `Name <a@b>` or `a@b` (static/js/mail/replyRecipients.js:6-9). */
    fun extractEmail(addr: String): String {
        val m = Regex("<([^>]+)>").find(addr)
        return (m?.groupValues?.get(1) ?: addr).trim().lowercase()
    }

    /** One token -> recipient, or null when it is not a valid address. */
    fun parseToken(token: String): Recipient? {
        val t = token.trim().trim(',', ';').trim()
        if (t.isEmpty()) return null
        val m = ANGLE.find(t)
        if (m != null) {
            val addr = m.groupValues[2].trim()
            if (!isValidAddress(addr)) return null
            val name = m.groupValues[1].trim().trim('"', '\'').trim()
            return Recipient(name, addr)
        }
        val bare = t.removePrefix("mailto:")
        return if (isValidAddress(bare)) Recipient("", bare) else null
    }

    /** Splits a header list on `,` / `;` outside quotes and angle brackets. */
    fun split(field: String): List<String> {
        val out = mutableListOf<String>()
        val cur = StringBuilder()
        var inQuote = false
        var inAngle = false
        for (c in field) {
            when {
                c == '"' -> { inQuote = !inQuote; cur.append(c) }
                c == '<' && !inQuote -> { inAngle = true; cur.append(c) }
                c == '>' && !inQuote -> { inAngle = false; cur.append(c) }
                (c == ',' || c == ';') && !inQuote && !inAngle -> {
                    if (cur.isNotBlank()) out += cur.toString().trim()
                    cur.clear()
                }
                else -> cur.append(c)
            }
        }
        if (cur.isNotBlank()) out += cur.toString().trim()
        return out
    }

    /** Parsed chips plus the tokens that are not addresses. */
    data class Parsed(val valid: List<Recipient>, val invalid: List<String>)

    fun parse(field: String): Parsed {
        val valid = mutableListOf<Recipient>()
        val invalid = mutableListOf<String>()
        val seen = HashSet<String>()
        for (tok in split(field)) {
            val r = parseToken(tok)
            if (r == null) invalid += tok
            else if (seen.add(r.address.lowercase())) valid += r
        }
        return Parsed(valid, invalid)
    }

    /** True when the typed text ends with a separator, i.e. the token before it should become a chip. */
    fun endsWithSeparator(text: String): Boolean = text.endsWith(",") || text.endsWith(";")

    fun join(list: List<Recipient>): String = list.joinToString(", ") { it.header }
}

/** Reply / forward bodies and recipients, as the web builds them (static/js/mail/inbox.js:1113-1233). */
object Quoting {
    const val REPLY_SEPARATOR = "---------- Previous message ----------"
    const val FORWARD_SEPARATOR = "---------- Forwarded message ----------"

    enum class Mode { NEW, REPLY, REPLY_ALL, FORWARD }

    /** `Re: ` / `Fwd: ` without doubling an existing prefix (mail/inbox.js:1145-1148). */
    fun subjectFor(mode: Mode, subject: String): String {
        val base = subject.trim()
        return when (mode) {
            Mode.REPLY, Mode.REPLY_ALL -> if (Regex("^re\\s*:", RegexOption.IGNORE_CASE).containsMatchIn(base)) base else "Re: $base"
            Mode.FORWARD -> if (Regex("^fwd?\\s*:", RegexOption.IGNORE_CASE).containsMatchIn(base)) base else "Fwd: $base"
            Mode.NEW -> base
        }
    }

    fun quoteLines(body: String): String = body.split("\n").joinToString("\n") { "> $it" }

    /** The quoted history appended under a reply (mail/inbox.js:1231). */
    fun replyQuote(niceDate: String, fromName: String, fromAddress: String, body: String): String =
        "$REPLY_SEPARATOR\nOn $niceDate, $fromName <$fromAddress> wrote:\n${quoteLines(body)}"

    /** The forwarded block (mail/inbox.js:1211-1217). */
    fun forwardBlock(niceDate: String, fromName: String, fromAddress: String, subject: String, to: String, body: String): String = buildString {
        append(FORWARD_SEPARATOR).append('\n')
        append("From: $fromName <$fromAddress>\n")
        append("Date: $niceDate\n")
        append("Subject: $subject\n")
        if (to.isNotBlank()) append("To: $to\n")
        append('\n').append(body)
    }

    /** Body sent to the server: the user's text, then the collapsed history. */
    fun composeBody(userText: String, quote: String): String {
        val u = userText.trimEnd()
        return if (quote.isBlank()) u else if (u.isEmpty()) quote else "$u\n\n$quote"
    }

    /** HTML-only mail -> text for quoting (mail/inbox.js:1192-1207). */
    fun htmlToText(html: String): String = html
        .replace(Regex("<style[\\s\\S]*?</style>", RegexOption.IGNORE_CASE), "")
        .replace(Regex("<script[\\s\\S]*?</script>", RegexOption.IGNORE_CASE), "")
        .replace(Regex("<br\\s*/?>", RegexOption.IGNORE_CASE), "\n")
        .replace(Regex("</p>", RegexOption.IGNORE_CASE), "\n\n")
        .replace(Regex("<[^>]+>"), "")
        .replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", "\"")
        .replace(Regex("\n{3,}"), "\n\n")
        .trim()

    fun originalText(body: String?, bodyHtml: String?): String =
        if (!body.isNullOrEmpty()) body else if (!bodyHtml.isNullOrEmpty()) htmlToText(bodyHtml) else ""

    /** `References` for a reply (mail/inbox.js:1153). */
    fun references(existing: String, messageId: String): String =
        if (existing.isBlank()) messageId else "$existing $messageId"

    /**
     * To / Cc for a reply (mail/inbox.js:1118-1143, replyRecipients.js:20-27). [mine] is every
     * configured account address; a reply from Sent goes back to the original recipients.
     */
    fun replyRecipients(mode: Mode, from: String, to: String, cc: String, mine: Collection<String>): Pair<String, String> {
        val me = mine.map { it.trim().lowercase() }.filter { it.isNotEmpty() }.toSet()
        fun without(s: String) = Recipients.split(s).filter { Recipients.extractEmail(it) !in me }
        val fromIsMe = Recipients.extractEmail(from) in me
        val toW = without(to)
        val ccW = without(cc)
        return when (mode) {
            Mode.FORWARD, Mode.NEW -> "" to ""
            Mode.REPLY -> (if (fromIsMe) toW.joinToString(", ").ifBlank { ccW.firstOrNull() ?: from } else from) to ""
            Mode.REPLY_ALL -> if (fromIsMe) {
                val t = toW.joinToString(", ").ifBlank { ccW.firstOrNull() ?: from }
                val toSet = toW.map(Recipients::extractEmail).toSet()
                t to ccW.filter { Recipients.extractEmail(it) !in toSet }.joinToString(", ")
            } else {
                from to (toW + ccW).filter { Recipients.extractEmail(it) != Recipients.extractEmail(from) }.joinToString(", ")
            }
        }
    }

    /** Whether Reply all differs from Reply (reader.js `_hasMultipleRecipients`). */
    fun hasMultipleRecipients(to: String, cc: String): Boolean = Recipients.split(to).size + Recipients.split(cc).size > 1

    /** Drops a re-quoted history the model added to an AI reply (static/js/documents/index.js:6919-6924). */
    fun cleanAiReply(text: String): String =
        text.replace(Regex("\\n*On\\b[\\s\\S]*?\\bwrote:[\\s\\S]*$"), "").trim()

    /**
     * Reader display of plain mail: the text up to the first quoted-history marker (our separators, an
     * `On ... wrote:` attribution line, or a trailing run of `>` lines), and the rest folded.
     */
    fun splitQuoted(text: String): Pair<String, String?> {
        val lines = text.split("\n")
        var cut = -1
        for ((i, raw) in lines.withIndex()) {
            val l = raw.trim()
            if (l == REPLY_SEPARATOR ||
                Regex("^On .{1,700} wrote:$", RegexOption.IGNORE_CASE).matches(l) ||
                Regex("^-{2,}\\s*Original Message\\s*-{2,}$", RegexOption.IGNORE_CASE).matches(l)
            ) { cut = i; break }
        }
        if (cut < 0) {
            var start = lines.size
            for (i in lines.indices.reversed()) {
                val l = lines[i].trim()
                if (l.startsWith(">") || l.isEmpty()) start = i else break
            }
            while (start < lines.size && lines[start].isBlank()) start++
            if (start < lines.size && lines.subList(start, lines.size).any { it.trim().startsWith(">") }) cut = start
        }
        if (cut <= 0) return text to null
        val main = lines.subList(0, cut).joinToString("\n").trimEnd()
        if (main.isBlank()) return text to null
        return main to lines.subList(cut, lines.size).joinToString("\n")
    }
}

/**
 * Remote-content policy for the sandboxed HTML reader (mirrors the web's blocked remote images,
 * static/js/mail/bodyRender.js:200-300). Every subresource the WebView asks for goes
 * through [decide]; JavaScript and file access are off anyway.
 */
object ImagePolicy {
    /** Fake origin the message document is loaded under; nothing is ever fetched from it. */
    const val DOC_BASE = "https://outis-mail.invalid/"
    /** `cid:` images are rewritten to this host and served from `/api/email/inline-image/{uid}`. */
    const val CID_HOST = "outis-cid.invalid"

    sealed interface Decision {
        /** Let the WebView fetch it itself (remote images the user allowed). */
        data object PassThrough : Decision
        /** Serve this inline MIME part from the server. */
        data class Inline(val cid: String) : Decision
        /** Answer with an empty response. */
        data object Block : Decision
    }

    fun decide(url: String, remoteAllowed: Boolean, inlineAllowed: Boolean): Decision {
        val u = url.trim()
        val lower = u.lowercase()
        if (lower.startsWith("https://$CID_HOST/")) {
            if (!inlineAllowed) return Decision.Block
            val cid = attempt { URLDecoder.decode(u.substring("https://$CID_HOST/".length), "UTF-8") }.getOrNull()
            return if (cid.isNullOrBlank()) Decision.Block else Decision.Inline(cid)
        }
        if (lower.startsWith(DOC_BASE)) return Decision.Block
        if (lower.startsWith("cid:")) {
            if (!inlineAllowed) return Decision.Block
            val cid = u.substring(4).trim().trim('<', '>')
            return if (cid.isBlank()) Decision.Block else Decision.Inline(cid)
        }
        if (lower.startsWith("http://") || lower.startsWith("https://")) {
            return if (remoteAllowed) Decision.PassThrough else Decision.Block
        }
        // data: URIs never reach the interceptor; file:, content:, javascript: and the rest are refused.
        return Decision.Block
    }

    private val CID_ATTR = Regex("""(["'(])\s*cid:<?([^"')\s<>]+)>?""", RegexOption.IGNORE_CASE)

    /** Rewrites `cid:` references to [CID_HOST] so the interceptor sees them as https requests. */
    fun rewriteCid(html: String): String = CID_ATTR.replace(html) { m ->
        val cid = m.groupValues[2].trim('<', '>')
        m.groupValues[1] + "https://$CID_HOST/" + URLEncoder.encode(cid, "UTF-8")
    }

    private val REMOTE_REF = Regex(
        """(?:\bsrc\s*=\s*["']?\s*https?:|\bbackground\s*=\s*["']?\s*https?:|url\(\s*["']?\s*https?:|\bsrcset\s*=\s*["'][^"']*https?:|<link[^>]+href\s*=\s*["']?\s*https?:)""",
        RegexOption.IGNORE_CASE,
    )
    private val CID_REF = Regex("""cid:""", RegexOption.IGNORE_CASE)

    /** Whether the "Load images" bar is worth showing: the message references remote content. */
    fun hasRemoteContent(html: String): Boolean = REMOTE_REF.containsMatchIn(html)

    fun hasInlineImages(html: String): Boolean = CID_REF.containsMatchIn(html)

    /** The document the WebView loads: phone viewport, images fit the width, then the message. */
    fun wrap(html: String): String = """
        <!doctype html><html><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>html,body{margin:0;padding:8px;background:#fff;color:#111;word-wrap:break-word;overflow-wrap:anywhere}
        img{max-width:100%!important;height:auto!important}table{max-width:100%!important}pre{white-space:pre-wrap}</style>
        </head><body>${rewriteCid(html)}</body></html>
    """.trimIndent()
}

/**
 * What `ctx.arg` opens in Email. Formats:
 * - `email:<Message-ID>` (a harvest / Activity back link): resolved with `GET /api/email/locate`.
 * - `<folder>:<uid>` (the web's `#email=<folder>:<uid>` hash, static/js/mail/shared.js:69): default account.
 * - `<account_id>::<folder>:<uid>`: that account.
 * The uid is the part after the last `:`, so folder names with `:` or `/` work.
 */
sealed interface EmailTarget {
    data class MessageRef(val ref: String) : EmailTarget
    data class Location(val accountId: String?, val folder: String, val uid: String) : EmailTarget
    /** `oauth/<status>`: the Google sign-in came back (src/mail/routes.py `_app_return_page`); status `ok` or an error code. */
    data class OAuthDone(val status: String) : EmailTarget {
        val ok: Boolean get() = status == "ok"
        /** The web's toast wording (static/js/settings/oauthReturn.js:28-29). */
        val message: String get() = if (ok) "Google account connected: email is ready" else "Google sign-in failed: $status"
    }

    /** `accounts/new` / `accounts/<id>`: the add / edit account form (Settings > Integrations Add… / Edit). */
    data class AccountForm(val id: String?) : EmailTarget
    /** `settings`: Email settings (accounts, which account the preferences apply to, rules). */
    data object SettingsPage : EmailTarget
    /** `doc:<id>`: an email-draft document from the Library, opened in the composer. */
    data class DocDraft(val docId: String) : EmailTarget
    /** `scheduled` (the web's `#email=__scheduled__`): Scheduled. */
    data object ScheduledPage : EmailTarget

    companion object {
        /** `GET /api/email/locate` reply `{account_id, folder, uid}` -> where to open. */
        fun locationOf(o: kotlinx.serialization.json.JsonObject): Location {
            fun v(k: String) = (o[k] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
            return Location(v("account_id").ifBlank { null }, v("folder").ifBlank { "INBOX" }, v("uid"))
        }

        fun parse(arg: String?): EmailTarget? {
            val a = arg?.trim().orEmpty()
            if (a.isEmpty()) return null
            if (a.startsWith("email:")) return MessageRef(a)
            if (a == "settings") return SettingsPage
            if (a.startsWith("doc:") && a.length > 4) return DocDraft(a.removePrefix("doc:"))
            if (a == "scheduled") return ScheduledPage
            if (a.startsWith("accounts/")) return AccountForm(a.removePrefix("accounts/").takeUnless { it.isBlank() || it == "new" })
            if (a.startsWith("oauth/")) return OAuthDone(a.removePrefix("oauth/").substringBefore('/').ifBlank { "unknown" })
            val (account, rest) = a.indexOf("::").let { i -> if (i > 0) a.substring(0, i) to a.substring(i + 2) else null to a }
            val colon = rest.lastIndexOf(':')
            if (colon <= 0 || colon == rest.length - 1) return null
            val uid = rest.substring(colon + 1).trim()
            if (!uid.all { it.isDigit() }) return null
            return Location(account?.ifBlank { null }, rest.substring(0, colon), uid)
        }

        fun format(accountId: String?, folder: String, uid: String): String =
            (if (accountId.isNullOrBlank()) "" else "$accountId::") + "$folder:$uid"
    }
}

/**
 * An email draft as a Library document (`language: "email"`): header lines, `---`, then the body
 * (static/js/documents/index.js:3418 `_buildEmailContent`, 3430 `_looksLikeWrappedEmailContent`).
 */
object EmailDoc {
    data class Parsed(
        val to: String = "", val cc: String = "", val bcc: String = "", val subject: String = "",
        val inReplyTo: String? = null, val references: String? = null,
        val sourceUid: String? = null, val sourceFolder: String? = null, val body: String = "",
    )

    fun build(m: OutgoingMail): String {
        val h = StringBuilder("To: ${m.to}")
        if (m.cc.isNotBlank()) h.append("\nCc: ${m.cc}")
        if (m.bcc.isNotBlank()) h.append("\nBcc: ${m.bcc}")
        h.append("\nSubject: ${m.subject}")
        m.inReplyTo?.takeIf { it.isNotBlank() }?.let { h.append("\nIn-Reply-To: $it") }
        m.references?.takeIf { it.isNotBlank() }?.let { h.append("\nReferences: $it") }
        m.sourceUid?.takeIf { it.isNotBlank() }?.let { h.append("\nX-Source-UID: $it") }
        m.sourceFolder?.takeIf { it.isNotBlank() }?.let { h.append("\nX-Source-Folder: $it") }
        return h.append("\n---\n").append(m.body).toString()
    }

    private val HEADER = Regex("^(To|Cc|Bcc|Subject|In-Reply-To|References|X-Source-UID|X-Source-Folder):\\s*(.*)$", RegexOption.IGNORE_CASE)

    /** The header block before the first `---` line; content without one is all body. */
    fun parse(content: String): Parsed {
        val text = content.replace("\r\n", "\n")
        val lines = text.split('\n')
        val sep = lines.indexOfFirst { it.trim() == "---" }
        if (sep < 0 || lines.take(sep).none { HEADER.matches(it.trim()) }) return Parsed(body = text)
        val f = HashMap<String, String>()
        lines.take(sep).forEach { l -> HEADER.matchEntire(l.trim())?.let { f[it.groupValues[1].lowercase()] = it.groupValues[2].trim() } }
        return Parsed(
            to = f["to"].orEmpty(), cc = f["cc"].orEmpty(), bcc = f["bcc"].orEmpty(), subject = f["subject"].orEmpty(),
            inReplyTo = f["in-reply-to"]?.ifBlank { null }, references = f["references"]?.ifBlank { null },
            sourceUid = f["x-source-uid"]?.ifBlank { null }, sourceFolder = f["x-source-folder"]?.ifBlank { null },
            body = lines.drop(sep + 1).joinToString("\n"),
        )
    }
}

/** Unified inbox: one page from each account, newest first, no duplicate rows. */
object UnifiedInbox {
    fun merge(pages: List<List<MailItem>>): List<MailItem> {
        val seen = HashSet<String>()
        return pages.flatten().sortedByDescending { it.row.dateEpoch }.filter { seen.add(it.key) }
    }
}

/** Visible tag labels: GET /api/app/spec `email.tags` (src/constants.py EMAIL_VISIBLE_TAGS). */
object EmailTags {
    val labels: Map<String, String> get() = dev.outis.app.core.network.AppSpecs.current.emailTags
    fun label(tag: String): String = labels[tag] ?: tag.replace('-', ' ').replaceFirstChar { it.uppercase() }
}

/** The list filters: GET /api/app/spec `email.filters` (server src/mail/routes.py filter handling). */
val EMAIL_FILTERS: List<Pair<String, String>> get() = dev.outis.app.core.network.AppSpecs.current.emailFilters

/** Email automations shown under Rules: event rules plus the email built-ins (manual Email.md "Rules"). */
val EMAIL_BUILTIN_ACTIONS = setOf("email_assistant", "learn_sender_signatures", "email_starred_tasks")

fun isEmailRule(a: AutomationRow): Boolean =
    a.triggerEvent == "email_received" || (a.action != null && a.action in EMAIL_BUILTIN_ACTIONS)

/** Attachments worth listing: real files, not inline logos (src/mail/route_helpers.py:1690-1700). */
fun visibleAttachments(list: List<EmailAttachment>): List<EmailAttachment> = list.filter { a ->
    if (a.isInline && a.contentId.isNotBlank() && a.contentType.startsWith("image/")) return@filter false
    val n = a.filename.lowercase()
    !(Regex("^image\\d{3,}\\.(png|jpe?g|gif)$").matches(n) ||
        Regex("^(signature|logo|sig|footer|banner)[-_\\d]*\\.(png|jpe?g|gif|svg)$").matches(n))
}

/** "Remind me" times, computed on the phone as the web does (static/js/mail/aiReply.js:305-371). */
object ReplyReminder {
    /** Later today = 18:00, or now + 3 h when 18:00 is less than an hour away (or past). */
    fun laterToday(now: java.time.LocalDateTime): java.time.LocalDateTime {
        val six = now.toLocalDate().atTime(18, 0)
        return if (java.time.Duration.between(now, six).toMinutes() < 60) now.plusHours(3).withSecond(0).withNano(0) else six
    }

    fun tomorrow(now: java.time.LocalDateTime): java.time.LocalDateTime = now.toLocalDate().plusDays(1).atTime(8, 0)

    /** Next Monday 08:00; on a Monday, the Monday after (`(8 - getDay()) % 7 || 7`). */
    fun nextWeek(now: java.time.LocalDateTime): java.time.LocalDateTime {
        val jsDay = now.dayOfWeek.value % 7
        val ahead = ((8 - jsDay) % 7).let { if (it == 0) 7 else it }
        return now.toLocalDate().plusDays(ahead.toLong()).atTime(8, 0)
    }

    /** The task body of mail/shared.js `createReplyReminder`: local `due` without a zone. */
    fun body(subject: String, from: String, folder: String, uid: String, base: String, due: java.time.LocalDateTime): kotlinx.serialization.json.JsonObject {
        val lines = mutableListOf("From: ${from.ifBlank { "someone" }}", "", "Remember to reply to this email.")
        if (uid.isNotBlank()) lines += listOf("", "Open email: ${base.trimEnd('/')}/#email=${java.net.URLEncoder.encode(folder, "UTF-8").replace("+", "%20")}:$uid")
        return kotlinx.serialization.json.buildJsonObject {
            put("title", kotlinx.serialization.json.JsonPrimitive("Reply: ${subject.ifBlank { "(no subject)" }}"))
            put("content", kotlinx.serialization.json.JsonPrimitive(lines.joinToString("\n")))
            put("due", kotlinx.serialization.json.JsonPrimitive(due.format(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm"))))
            put("reminders", kotlinx.serialization.json.JsonArray(listOf(kotlinx.serialization.json.JsonPrimitive("at time"))))
            put("tags", kotlinx.serialization.json.JsonArray(listOf(kotlinx.serialization.json.JsonPrimitive("email"))))
        }
    }
}

/**
 * The send-time "No attachments found" check (static/js/documents/index.js:6251-6292, 6413-6418): the user's own words
 * (quoted history removed) mention an attachment while nothing is attached. It only asks ("Go back" / "Send
 * anyway"); nothing acts on the words, so it is a confirm prompt, not a text trigger.
 */
object MissingAttachment {
    private val WORDS = Regex(
        """\b(attach(ed|ment|ments|ing)?|enclosed|enclosing|PFA|find attached|see attached|ci-joint|en pi[eè]ce jointe|ajout[eé]|joint|jointe|anbei|im Anhang|beigef[uü]gt|添付|fichier joint)\b""",
        RegexOption.IGNORE_CASE,
    )

    fun mentions(ownText: String): Boolean = WORDS.containsMatchIn(Quoting.splitQuoted(ownText).first)

    fun shouldWarn(ownText: String, attachments: Int): Boolean = attachments == 0 && mentions(ownText)
}

/** Previous / next message in the list the reader was opened from (index.js `_findSiblingEmailCard`, list order). */
object Siblings {
    fun of(items: List<MailItem>, key: String): Pair<MailItem?, MailItem?> {
        val i = items.indexOfFirst { it.key == key }
        if (i < 0) return null to null
        return items.getOrNull(i - 1) to items.getOrNull(i + 1)
    }
}

/** The avatar letter of a sender (first letter of the name, else of the address). */
fun senderInitial(name: String, address: String): String =
    (name.trim().ifBlank { address.trim() }).firstOrNull { it.isLetterOrDigit() }?.uppercaseChar()?.toString() ?: "?"

/**
 * Auto Reply (mail/settingsPage.js): the config keys of `GET /api/email/config` (src/mail/routes.py:7081-7090),
 * "active now" as `_isAutoReplyActiveForCurrentAccount` (settingsPage.js:229-239) and the away-period task
 * (`_autoReplyCalendarPayload`, settingsPage.js:160-171).
 */
object AutoReply {
    const val DEFAULT_SUBJECT = "(Away) {subject}"
    const val DEFAULT_MESSAGE = "Thanks for your email. I'm away and may be slower to reply."
    const val MARKER = "Outis email auto reply - account:"
    /** Legacy Odysseus name, as the web finder accepts both (settingsPage.js:141-144). */
    const val LEGACY_MARKER = "Odysseus email auto reply - account:"
    const val MARKER_QUERY = "email auto reply - account:"
    /** "Send to same sender" choices (settingsPage.js:312-317). */
    val COOLDOWNS = listOf("period" to "Once while active", "1d" to "Every day", "3d" to "Every 3 days", "7d" to "Every 7 days")

    data class Config(
        val enabled: Boolean = false,
        val start: String = "",
        val end: String = "",
        val subject: String = DEFAULT_SUBJECT,
        val message: String = "",
        val cooldown: String = "period",
        val scope: String = "all",
        val accountId: String = "",
        val pauseNotifications: Boolean = false,
        /** Skip no-reply / list / bulk senders (server default on). */
        val excludeAutomated: Boolean = true,
    )

    fun parse(cfg: Map<String, String>): Config = Config(
        enabled = cfg["email_auto_reply"] == "true",
        start = cfg["email_auto_reply_start"].orEmpty(),
        end = cfg["email_auto_reply_end"].orEmpty(),
        subject = cfg["email_auto_reply_subject"]?.ifBlank { null } ?: DEFAULT_SUBJECT,
        message = cfg["email_auto_reply_message"].orEmpty(),
        cooldown = cfg["email_auto_reply_cooldown"]?.ifBlank { null } ?: "period",
        scope = cfg["email_auto_reply_scope"]?.ifBlank { null } ?: "all",
        accountId = cfg["email_auto_reply_account_id"].orEmpty(),
        pauseNotifications = cfg["email_auto_reply_pause_notifications"] == "true",
        excludeAutomated = cfg["email_auto_reply_exclude_automated"] != "false",
    )

    /** The `YYYY-MM-DD` head of a stored date, or "" (`_autoReplyDateValue`). */
    fun dateValue(s: String): String = Regex("^(\\d{4}-\\d{2}-\\d{2})").find(s.trim())?.groupValues?.get(1).orEmpty()

    fun isActive(c: Config, currentAccount: String?, today: java.time.LocalDate): Boolean {
        if (!c.enabled) return false
        if (c.scope == "account" && c.accountId.isNotBlank() && c.accountId != currentAccount.orEmpty()) return false
        val t = today.toString()
        val start = dateValue(c.start)
        val end = dateValue(c.end)
        if (start.isNotEmpty() && t < start) return false
        if (end.isNotEmpty() && t > end) return false
        return true
    }

    fun marker(accountId: String): String = MARKER + accountId

    /** The all-day away task: start = first day, due = last day (never before start). */
    fun calendarTask(c: Config, accountId: String, today: java.time.LocalDate): Map<String, Any> {
        val start = dateValue(c.start).ifEmpty { today.toString() }
        var end = dateValue(c.end).ifEmpty { start }
        if (end < start) end = start
        return mapOf("title" to "Email Auto Reply (away)", "start" to start, "due" to end, "all_day" to true, "content" to marker(accountId))
    }

    /** True when [content] is this account's away task (either marker). */
    fun isAwayTask(content: String, accountId: String): Boolean =
        content.startsWith(MARKER + accountId) || content.startsWith(LEGACY_MARKER + accountId)
}

/** Provider presets of the account form and wizard: GET /api/app/spec `email.presets` (src/constants.py EMAIL_PROVIDER_PRESETS). */
object AccountPresets {
    val all: List<dev.outis.app.core.network.AppSpec.EmailPreset> get() = dev.outis.app.core.network.AppSpecs.current.emailPresets

    /** The note banner text: "Title: body". */
    fun noteText(p: dev.outis.app.core.network.AppSpec.EmailPreset): String? = p.note?.let { n -> "${n.title}: ${n.body}" }

    /** SMTP security from the port when the account has none (`_smtpSecurity`, settings/index.js:1708). */
    fun smtpSecurityFor(port: Int): String = if (port == 587) "starttls" else "ssl"

    /** The web's test result line (settings/index.js:2117-2121): which half failed. */
    fun testMessage(o: Map<String, Pair<Boolean, String?>>, sendOnly: Boolean): String {
        val imap = o["imap"]; val smtp = o["smtp"]
        val i = if (sendOnly) (if (smtp != null) "" else "Need an IMAP or SMTP server") else if (imap?.first == true) "IMAP ok" else "IMAP: ${imap?.second ?: "fail"}"
        val s = smtp?.let { if (it.first) " · SMTP ok" else "${if (i.isNotEmpty()) " · " else ""}SMTP: ${it.second ?: "fail"}" }.orEmpty()
        return i + s
    }
}

/** Sender signature fold for plain-text bodies: `_looksLikeSignature` (mail/signatureFold.js:33-60) plus the `-- ` delimiter. */
object SignatureFold {
    private val SIG_TELLS = listOf(
        Regex("\\bregistered\\s+in\\b", RegexOption.IGNORE_CASE),
        Regex("\\blimited\\s+liability\\s+partnership\\b", RegexOption.IGNORE_CASE),
        Regex("\\b(Pte\\.?\\s*Ltd|GmbH|S\\.A\\.|S\\.A\\.S|LLC|LLP|Inc\\.?)(?!\\w)"),
        Regex("\\bintended\\s+solely\\s+for\\b", RegexOption.IGNORE_CASE),
        Regex("\\bconfidential(?:ity)?\\s+(?:notice|information)\\b", RegexOption.IGNORE_CASE),
        Regex("\\b(?:disclaimer|please\\s+(?:notify|delete))\\b", RegexOption.IGNORE_CASE),
        Regex("\\bunsubscribe\\b", RegexOption.IGNORE_CASE),
        Regex("\\bUEN\\b\\s*\\w", RegexOption.IGNORE_CASE),
        Regex("\\+\\d[\\d\\s().-]{6,}\\b"),
    )
    private val PRIOR_TELLS = listOf(
        Regex("\\bHi\\s+[A-Z][a-z]+\\b"), Regex("\\bDear\\s+[A-Z][a-z]+\\b"), Regex("\\bRegards\\b", RegexOption.IGNORE_CASE), Regex("\\?\\s*$"),
    )

    fun looksLikeSignature(text: String): Boolean {
        val t = text.replace(Regex("\\s+"), " ").trim()
        if (t.isEmpty()) return false
        val score = SIG_TELLS.count { it.containsMatchIn(t) }
        val prior = PRIOR_TELLS.count { it.containsMatchIn(t) }
        return score >= 3 && prior <= 1
    }

    /** (body, signature or null): a `-- ` delimiter line, else trailing paragraphs that read as a signature / disclaimer. */
    fun split(body: String): Pair<String, String?> {
        val lines = body.lines()
        val delim = lines.indexOfLast { it == "-- " || it == "--" }
        if (delim > 0 && lines.size - delim <= 30) {
            val sig = lines.drop(delim + 1).joinToString("\n").trim()
            if (sig.isNotEmpty()) return lines.take(delim).joinToString("\n").trimEnd() to sig
        }
        val paras = body.trimEnd().split(Regex("\\n\\s*\\n"))
        if (paras.size < 2) return body to null
        var cut = paras.size
        while (cut > 1 && looksLikeSignature(paras.subList(cut - 1, paras.size).joinToString("\n\n"))) cut--
        if (cut == paras.size) return body to null
        // Keep growing only while the tail still reads as a signature; the first paragraph never folds.
        return paras.take(cut).joinToString("\n\n") to paras.drop(cut).joinToString("\n\n")
    }
}
