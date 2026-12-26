package dev.outis.app.feature.automations

import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import kotlinx.serialization.json.JsonObject

/**
 * Automation messages (send_user) and replies with links shown as their real address
 * (web static/js/automations/messageText.js, server src/automations/messages.py):
 * `[text](url)` -> "text (url)" with only the URL clickable, bare URLs clickable, http / https only,
 * images never loaded ("Image: alt (url)"). Light markdown: headings lose their #, list dashes become bullets,
 * ** / __ / ` markers dropped.
 */
internal object MessageLinks {
    data class Parsed(val text: String, val links: List<Pair<IntRange, String>>)

    private val SAFE = Regex("^https?://[^\\s<>\"']+$", RegexOption.IGNORE_CASE)
    private val LINK = Regex("(!?)\\[([^\\]\\n]*)]\\(\\s*<?([^\\s()<>]*(?:\\([^\\s()<>]*\\)[^\\s()<>]*)*)>?(?:\\s+\"[^\"\\n]*\")?\\s*\\)")
    private val AUTO = Regex("<(https?://[^\\s<>]+)>")
    private val BARE = Regex("https?://[^\\s<>\"'`]+")

    /** http(s) URL as written, else null. */
    fun safeUrl(raw: String): String? {
        val u = raw.trim()
        if (!SAFE.matches(u)) return null
        return try { java.net.URI(u).let { if (it.scheme.lowercase() in setOf("http", "https") && !it.host.isNullOrEmpty()) u else null } } catch (_: Exception) { null }
    }

    private fun trimBare(u: String): String {
        var url = u
        while (url.isNotEmpty()) {
            val last = url.last()
            if (last in ".,;:!?'\"*_") { url = url.dropLast(1); continue }
            if (last == ')' && url.count { it == '(' } < url.count { it == ')' }) { url = url.dropLast(1); continue }
            break
        }
        return url
    }

    private fun lineMarkup(line: String): String {
        val heading = Regex("^\\s{0,3}#{1,6}\\s+").find(line)
        if (heading != null) return line.substring(heading.range.last + 1)
        val bullet = Regex("^(\\s*)[-*+]\\s+").find(line)
        if (bullet != null) return bullet.groupValues[1] + "\u2022 " + line.substring(bullet.range.last + 1)
        return line
    }

    /** Display text and the URL ranges in it. */
    fun parse(src: String): Parsed {
        val out = StringBuilder()
        val links = mutableListOf<Pair<IntRange, String>>()
        fun url(u: String) {
            val start = out.length
            out.append(u)
            links += (start until out.length) to u
        }
        fun plain(t: String) { out.append(t.replace("**", "").replace("__", "").replace("`", "")) }
        var inCode = false
        src.replace("\r\n", "\n").split("\n").forEachIndexed { n, raw ->
            if (n > 0) out.append('\n')
            if (raw.trim().startsWith("```") || raw.trim().startsWith("~~~")) { inCode = !inCode; return@forEachIndexed }
            if (inCode) { out.append(raw); return@forEachIndexed }
            val line = lineMarkup(raw)
            var i = 0
            while (i < line.length) {
                val c = line[i]
                if (c == '[' || (c == '!' && line.getOrNull(i + 1) == '[')) {
                    val m = LINK.matchAt(line, i)
                    if (m != null) {
                        val label = m.groupValues[2].trim()
                        val shown = if (m.groupValues[1].isNotEmpty()) (if (label.isNotEmpty()) "Image: $label" else "Image") else label
                        val safe = safeUrl(m.groupValues[3])
                        if (safe != null) {
                            if (shown.isNotEmpty() && shown != safe) { plain(shown); out.append(" (") ; url(safe); out.append(')') } else url(safe)
                        } else out.append(if (shown.isNotEmpty()) "$shown (${m.groupValues[3]})" else m.groupValues[3])
                        i = m.range.last + 1
                        continue
                    }
                }
                if (c == '<') {
                    val m = AUTO.matchAt(line, i)
                    if (m != null && safeUrl(m.groupValues[1]) != null) { url(m.groupValues[1]); i = m.range.last + 1; continue }
                }
                if ((c == 'h' || c == 'H') && (i == 0 || !(line[i - 1].isLetterOrDigit() || line[i - 1] == '/' || line[i - 1] == '_'))) {
                    val m = BARE.matchAt(line, i)
                    if (m != null) {
                        val u = trimBare(m.value)
                        if (safeUrl(u) != null) { url(u); i += u.length; continue }
                    }
                }
                val next = (i + 1 until line.length).firstOrNull { line[it] in "[!<hH" } ?: line.length
                plain(line.substring(i, next))
                i = next
            }
        }
        return Parsed(out.toString(), links)
    }
}

/** One message / reply entry of a run (details.messages / details.thread). */
internal data class AutoMessage(
    val role: String, val text: String, val at: String?, val status: String = "done",
    val noMessage: Boolean = false, val answer: String? = null,
)

/** A run's message area: sent messages, folded run text, reply thread. */
internal data class RunMessages(
    val messages: List<AutoMessage>, val answer: String?, val noMessage: Boolean, val thread: List<AutoMessage>,
) {
    val hasArea: Boolean get() = messages.isNotEmpty() || noMessage || thread.isNotEmpty()
    val pending: Boolean get() = thread.any { it.status == "pending" }

    companion object {
        fun of(details: JsonObject?): RunMessages {
            val msgs = details.ja("messages").mapNotNull { (it as? JsonObject)?.let { o ->
                o.js("text")?.takeIf { t -> t.isNotBlank() }?.let { t -> AutoMessage("agent", t, o.js("at")) } } }
            val thread = details.ja("thread").mapNotNull { (it as? JsonObject)?.let { o ->
                AutoMessage(o.js("role") ?: "agent", o.js("text").orEmpty(), o.js("at"), o.js("status") ?: "done",
                    o.jb("no_message"), o.js("answer")?.takeIf { a -> a.isNotBlank() }) } }
            return RunMessages(msgs, details.js("answer")?.takeIf { it.isNotBlank() }, details.jb("no_message"), thread)
        }

        /** Model run that finished and has a message area (web runMessages.js `hasMessageArea`). */
        fun shown(r: AutomationRun, type: String?): RunMessages? {
            if ((type ?: r.automationType ?: "llm") != "llm" || RunLogic.running(r)) return null
            return of(r.details).takeIf { it.hasArea }
        }
    }
}

/** Message text with clickable URLs (shown as written). */
@Composable
internal fun MessageText(text: String, modifier: Modifier = Modifier) {
    val parsed = remember(text) { MessageLinks.parse(text) }
    val linkStyle = TextLinkStyles(SpanStyle(color = MaterialTheme.colorScheme.primary))
    val annotated = remember(parsed, linkStyle) {
        buildAnnotatedString {
            append(parsed.text)
            parsed.links.forEach { (r, href) -> addLink(LinkAnnotation.Url(href, linkStyle), r.first, r.last + 1) }
        }
    }
    SelectionContainer(modifier) { Text(annotated, style = MaterialTheme.typography.bodyMedium) }
}
