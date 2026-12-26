package dev.outis.app.feature.trust

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/** Words the web uses for an item; kept pure so they are testable. */
object TrustText {
    /** trust/review.js:173-182. */
    fun ago(iso: String?, now: Long = System.currentTimeMillis()): String {
        val t = parseTrustTime(iso) ?: return ""
        val days = Math.floorDiv(now - t, 86_400_000L)
        return when {
            days < 1 -> "today"
            days == 1L -> "yesterday"
            days < 30 -> "$days days ago"
            else -> dev.outis.app.core.ui.DateText.date(Instant.ofEpochMilli(t))
        }
    }

    /** trust/review.js:567-570. */
    fun originWords(kind: String?, value: String?): String {
        val v = value.orEmpty()
        return when (kind) {
            "domain" -> "from $v"
            "sender" -> "mail from $v"
            "import" -> when (v) { "import" -> "from imports"; "upload" -> "from uploaded documents"; else -> "imported ($v)" }
            "file" -> "uploads ($v)"
            "chat" -> "chats that read $v"
            "source" -> "labelled \"$v\""
            else -> v
        }
    }

    /** Provenance with chat names instead of ids (trust/review.js:526-532). */
    fun provenance(it: TrustItem): String {
        var p = it.provenance
        val names = it.chatNames.toMutableMap()
        if (it.chat != null && it.chatName != null) names[it.chat] = it.chatName
        for ((id, name) in names) p = p.replace("chat $id", "chat \"$name\"")
        return p
    }

    /** Row risk chip words (trust/review.js:508-514); null = no chip. */
    fun riskChip(r: TrustRisk?): String? = when {
        r == null -> "scanning"
        r.unread -> null
        r.level == "none" -> "no scan hits"
        r.level == "high" -> "high risk"
        else -> "check"
    }

    /** Advice chip words (trust/review.js:516-521). */
    fun adviceChip(a: TrustAdvice?): String? = when {
        a == null -> null
        a.clean -> "model: clean"
        else -> "model: ${a.n} finding${if (a.n == 1) "" else "s"}"
    }

    /** Queue words of a kept row (trust/review.js:548). */
    fun queueWords(q: TrustQueueState?): String? = when (q?.action) {
        null -> null
        "snoozed" -> "snoozed until " + (parseTrustTime(q.until)?.let { dev.outis.app.core.ui.DateText.date(Instant.ofEpochMilli(it)) } ?: "later")
        "dismissed" -> "dismissed (stale)"
        else -> "kept untrusted"
    }

    /** Verb of a "Trusted by you" row (trust/review.js:654). */
    fun markVerb(m: TrustMarkView): String = when (m.action) {
        "untrusted" -> "Marked untrusted"
        "cleared" -> "Outside-content mark cleared"
        "checked" -> "Marked reviewed"
        else -> "Marked trusted"
    }

    /** Button of a "Trusted by you" row (trust/review.js:651, 661). */
    fun unmarkLabel(m: TrustMarkView): String = when (m.action) {
        "untrusted" -> "Undo"
        "cleared" -> "Put mark back"
        else -> "Mark untrusted"
    }

    /** Toast after marking (trust/review.js:1033-1035). */
    fun markedToast(items: List<TrustItem>, marked: Int, failed: List<TrustFailure>): String {
        val msg = if (marked == 1) {
            if (items.size == 1 && items[0].store == "chat") "Outside-content mark cleared" else "Marked trusted"
        } else {
            "$marked items marked trusted"
        }
        return if (failed.isNotEmpty()) "$msg; ${failed.size} not marked (${failed[0].error})" else msg
    }

    /** Confirm text (trust/review.js:996-998). */
    fun confirmText(n: Int): String = if (n == 1) {
        "You checked this text and found nothing harmful. Reading it will count as reading your own data. Any later change by someone other than you drops the mark."
    } else {
        "These $n items will count as your own data. Any later change by someone other than you drops a mark."
    }

    const val CHAT_NOTE = "Clearing a chat's outside-content mark treats what it read so far as your own: later turns start without the hold, and \"Allow for this chat\" works again. A turn whose context still carries an earlier outside result asks first for that turn. Reading outside content again marks it again."

    const val CHAT_DETAIL_NOTE = "Clearing the mark lets later turns in this chat start without the outside-content hold and treats what the chat read so far as your own. A turn whose context still carries an earlier outside result (its tool trail) asks first for that turn. Reading outside content again marks the chat again. You can undo this."

    /**
     * Splits a scan preview into plain and hidden runs: the server wraps invisible characters in
     * `⟦...⟧` (src/trust/scan.py:189-195; web MARK_RE, trust/review.js:46).
     */
    fun previewRuns(text: String): List<Pair<String, Boolean>> {
        val out = mutableListOf<Pair<String, Boolean>>()
        val re = Regex("⟦([^⟧]{1,400})⟧")
        var last = 0
        for (m in re.findAll(text)) {
            if (m.range.first > last) out += text.substring(last, m.range.first) to false
            out += m.groupValues[1] to true
            last = m.range.last + 1
        }
        if (last < text.length) out += text.substring(last) to false
        return out
    }

    /** `ctx.arg` for Trust: the item key `store:id` (store is one of [TRUST_STORE_ORDER]). */
    fun parseArg(arg: String?): Pair<String, String>? {
        if (arg.isNullOrBlank()) return null
        val i = arg.indexOf(':')
        if (i <= 0 || i == arg.length - 1) return null
        val store = arg.substring(0, i)
        if (store !in TRUST_STORE_ORDER) return null
        return store to arg.substring(i + 1)
    }
}

/** Where "Open" goes for an item: another feature with an arg, a chat, or a server path in the browser. */
sealed interface TrustOpenTarget {
    data class Feature(val key: String, val arg: String?) : TrustOpenTarget
    data class Chat(val sessionId: String) : TrustOpenTarget
    data class Web(val path: String) : TrustOpenTarget
}

/** Mirrors the web's `_openInStore` (trust/review.js:927-953) with the app's feature keys (feature/shell/Features.kt). */
fun openTarget(it: TrustItem): TrustOpenTarget = when (it.store) {
    "wiki", "notes" -> TrustOpenTarget.Feature("notes", it.path ?: it.id)
    "research" -> if (it.id.startsWith("rp-")) TrustOpenTarget.Feature("research", it.id) else TrustOpenTarget.Feature("library", it.id)
    "document" -> TrustOpenTarget.Feature("library", it.id)
    "memory" -> TrustOpenTarget.Feature("memory", it.id)
    "entity" -> TrustOpenTarget.Feature("entities", it.id)
    "skill" -> TrustOpenTarget.Feature("skills", it.id)
    "chat" -> TrustOpenTarget.Chat(it.id)
    "workspace" -> TrustOpenTarget.Feature("workspace", it.path)
    "gallery" -> TrustOpenTarget.Feature("gallery", it.id)
    "upload" -> TrustOpenTarget.Web("/api/upload/" + java.net.URLEncoder.encode(it.id, "UTF-8").replace("+", "%20"))
    else -> TrustOpenTarget.Web("/")
}
