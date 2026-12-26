package dev.outis.app.feature.library

import dev.outis.app.core.network.decode

/**
 * Pure text helpers of the native document editor (outline, stats, find / replace, doc links, CSV, change review),
 * each mirroring one web module so they are unit-tested on the JVM.
 */
object DocText {

    // ── Outline (static/js/documents/outline.js parseMarkdownOutline) ───

    data class Heading(val level: Int, val text: String, val start: Int, val line: Int)

    private val ATX = Regex("""^ {0,3}(#{1,6})[\t ]+(.+?)\s*$""")
    private val SETEXT = Regex("""^ {0,3}(=+|-+)[\t ]*$""")
    private val FENCE = Regex("""^ {0,3}(`{3,}|~{3,})""")
    private val THEMATIC = Regex("""^ {0,3}(?:[-*_][\t ]*){3,}$""")

    private fun cleanLabel(v: String): String = v
        .replace(Regex("""!\[([^\]]*)\]\([^)]*\)"""), "$1")
        .replace(Regex("""\[([^\]]+)\]\([^)]*\)"""), "$1")
        .replace(Regex("""[*_~`]+"""), "")
        .replace(Regex("""\s+"""), " ")
        .trim()

    /** Headings of a Markdown source with their character offsets (code fences skipped). */
    fun outline(source: String): List<Heading> {
        val lines = source.replace("\r\n", "\n").replace('\r', '\n').split('\n')
        val offsets = IntArray(lines.size)
        var off = 0
        lines.forEachIndexed { i, l -> offsets[i] = off; off += l.length + 1 }
        val out = mutableListOf<Heading>()
        var fence: Char? = null
        for ((i, line) in lines.withIndex()) {
            val fm = FENCE.find(line)
            if (fm != null) {
                val mark = fm.groupValues[1][0]
                if (fence == null) fence = mark else if (fence == mark) fence = null
                continue
            }
            if (fence != null) continue
            val atx = ATX.find(line)
            if (atx != null) {
                val label = cleanLabel(atx.groupValues[2].replace(Regex("""[\t ]+#+[\t ]*$"""), ""))
                if (label.isNotEmpty()) out += Heading(atx.groupValues[1].length, label, offsets[i], i)
                continue
            }
            val st = SETEXT.find(line)
            if (st != null && i > 0) {
                val prev = lines[i - 1]
                val label = cleanLabel(prev.trim())
                if (label.isNotEmpty() && !THEMATIC.matches(prev) && out.lastOrNull()?.line != i - 1) {
                    out += Heading(if (st.groupValues[1][0] == '=') 1 else 2, label, offsets[i - 1], i - 1)
                }
            }
        }
        return out
    }

    private val HTML_HEADING = Regex("""<h([1-6])[^>]*>(.*?)</h\1>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))

    /** Headings of a rich-text (HTML) document, in order; [Heading.start] is their index. */
    fun htmlOutline(html: String): List<Heading> = HTML_HEADING.findAll(html).mapIndexedNotNull { i, m ->
        val t = stripTags(m.groupValues[2]).trim()
        if (t.isEmpty()) null else Heading(m.groupValues[1].toInt(), t, i, i)
    }.toList()

    // ── Stats (static/js/documents/stats.js getDocumentStats) ───────

    data class Stats(val words: Int, val characters: Int, val charactersNoSpaces: Int, val lines: Int, val readingMinutes: Int)

    private val WORD = Regex("""[\p{L}\p{N}\p{M}]+(?:['’][\p{L}\p{N}\p{M}]+)*""")

    fun stats(value: String): Stats {
        val text = value.replace("\r\n", "\n").replace('\r', '\n')
        val words = if (text.isBlank()) 0 else WORD.findAll(text).count()
        val chars = text.codePointCount(0, text.length)
        val noSpace = text.replace(Regex("""\s"""), "").let { it.codePointCount(0, it.length) }
        val lineText = text.trimEnd('\n')
        val lines = if (lineText.isEmpty()) 0 else lineText.split('\n').size
        return Stats(words, chars, noSpace, lines, if (words > 0) maxOf(1, (words + 224) / 225) else 0)
    }

    /** "1,234 words · 6,789 characters · 5 min read" (the web's stats popover, in one line). */
    fun statsLine(s: Stats): String {
        fun n(v: Int) = "%,d".format(v)
        return listOf(
            "${n(s.words)} word${if (s.words == 1) "" else "s"}",
            "${n(s.characters)} characters",
            "${n(s.charactersNoSpaces)} without spaces",
            "${n(s.lines)} line${if (s.lines == 1) "" else "s"}",
            if (s.readingMinutes > 0) "${s.readingMinutes} min read" else null,
        ).filterNotNull().joinToString(" · ")
    }

    // ── Find / Replace ──────────────────────────────────────────────

    /** Start offsets of every match of [query] in [text] (plain text, optionally case-sensitive). */
    fun find(text: String, query: String, matchCase: Boolean): List<Int> {
        if (query.isEmpty()) return emptyList()
        val out = mutableListOf<Int>()
        var i = text.indexOf(query, 0, ignoreCase = !matchCase)
        while (i >= 0) { out += i; i = text.indexOf(query, i + query.length, ignoreCase = !matchCase) }
        return out
    }

    fun replaceAt(text: String, at: Int, query: String, replacement: String, matchCase: Boolean): String? {
        if (at < 0 || at + query.length > text.length) return null
        if (!text.regionMatches(at, query, 0, query.length, ignoreCase = !matchCase)) return null
        return text.substring(0, at) + replacement + text.substring(at + query.length)
    }

    /** Replace all; returns (new text, count). */
    fun replaceAll(text: String, query: String, replacement: String, matchCase: Boolean): Pair<String, Int> {
        val hits = find(text, query, matchCase)
        if (hits.isEmpty()) return text to 0
        val sb = StringBuilder()
        var last = 0
        hits.forEach { h -> sb.append(text, last, h).append(replacement); last = h + query.length }
        sb.append(text, last, text.length)
        return sb.toString() to hits.size
    }

    // ── [[doc:Title]] links (documents/index.js doc links; /api/documents/resolve) ───

    private val DOC_LINK = Regex("""\[\[doc:([^\]|]+)(?:\|([^\]]+))?]]""")
    const val DOC_SCHEME = "outis-doc:"

    fun docLinkTitles(markdown: String): List<String> =
        DOC_LINK.findAll(markdown).map { it.groupValues[1].trim().replace(Regex("""\s+"""), " ") }.filter { it.isNotEmpty() }.distinct().toList()

    /** `[[doc:Title|label]]` -> a Markdown link `[label](outis-doc:<encoded title>)` the viewer routes in-app. */
    fun linkDocRefs(markdown: String): String = DOC_LINK.replace(markdown) { m ->
        val title = m.groupValues[1].trim().replace(Regex("""\s+"""), " ")
        val label = m.groupValues[2].trim().ifEmpty { title }.replace("]", "\\]")
        "[$label]($DOC_SCHEME${java.net.URLEncoder.encode(title, "UTF-8").replace("+", "%20")})"
    }

    fun docLinkTitle(uri: String): String? =
        uri.takeIf { it.startsWith(DOC_SCHEME) }?.removePrefix(DOC_SCHEME)?.let { java.net.URLDecoder.decode(it, "UTF-8") }

    // ── CSV (documents/index.js parseCSV) ───────────────────────────

    fun parseCsv(text: String, max: Int = 500): List<List<String>> {
        val rows = mutableListOf<List<String>>()
        var row = mutableListOf<String>()
        val cell = StringBuilder()
        var quoted = false
        var i = 0
        while (i < text.length && rows.size < max) {
            val c = text[i]
            if (quoted) {
                if (c == '"') { if (i + 1 < text.length && text[i + 1] == '"') { cell.append('"'); i++ } else quoted = false }
                else cell.append(c)
            } else when (c) {
                '"' -> quoted = true
                ',' -> { row += cell.toString(); cell.clear() }
                '\r' -> {}
                '\n' -> { row += cell.toString(); cell.clear(); rows += row; row = mutableListOf() }
                else -> cell.append(c)
            }
            i++
        }
        if (cell.isNotEmpty() || row.isNotEmpty()) { row += cell.toString(); rows += row }
        return rows
    }

    // ── Change review: hunks between two texts, accept / reject each ───

    /** One changed block: [removed] lines of the old text replaced by [added] lines. */
    data class Hunk(val index: Int, val removed: List<String>, val added: List<String>)

    sealed interface Part {
        data class Same(val lines: List<String>) : Part
        data class Change(val hunk: Hunk) : Part
    }

    /** [old] -> [new] as unchanged runs and hunks; null when too big to diff. */
    fun parts(old: String, new: String): List<Part>? {
        val lines = LineDiff.diff(old, new) ?: return null
        val out = mutableListOf<Part>()
        var same = mutableListOf<String>()
        var rem = mutableListOf<String>()
        var add = mutableListOf<String>()
        var n = 0
        fun flushChange() { if (rem.isNotEmpty() || add.isNotEmpty()) { out += Part.Change(Hunk(n++, rem, add)); rem = mutableListOf(); add = mutableListOf() } }
        fun flushSame() { if (same.isNotEmpty()) { out += Part.Same(same); same = mutableListOf() } }
        for (l in lines) when (l.op) {
            LineDiff.Op.SAME -> { flushChange(); same += l.text }
            LineDiff.Op.REMOVED -> { flushSame(); rem += l.text }
            LineDiff.Op.ADDED -> { flushSame(); add += l.text }
        }
        flushChange(); flushSame()
        return out
    }

    /** The text after review: a hunk in [rejected] keeps the old lines, every other hunk the new ones. */
    fun apply(parts: List<Part>, rejected: Set<Int>): String = parts.flatMap { p ->
        when (p) {
            is Part.Same -> p.lines
            is Part.Change -> if (p.hunk.index in rejected) p.hunk.removed else p.hunk.added
        }
    }.joinToString("\n")

    // ── misc ────────────────────────────────────────────────────────

    fun stripTags(html: String): String = html.replace(Regex("""<[^>]*>"""), "")
        .replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&#39;", "'")

    /** A title not in [taken]: "Notes", then "Notes (2)", "Notes (3)" (documents/library.js:1500 dedupe). */
    fun uniqueTitle(base: String, taken: Set<String>): String {
        if (base !in taken) return base
        val root = base.replace(Regex("""\s*\(\d+\)$"""), "")
        var n = 2
        while ("$root ($n)" in taken) n++
        return "$root ($n)"
    }

    /** Where a document lives, for the editor header (documents/index.js header: Library / Research / chat). */
    fun originLine(area: String?, researchKind: String?, sessionName: String?, sessionLinked: Boolean): String {
        val place = when {
            !researchKind.isNullOrBlank() || area == "research" -> "Research"
            area == "email" -> "Email draft"
            else -> "Library"
        }
        return when {
            sessionLinked && !sessionName.isNullOrBlank() -> "$place · in chat \"$sessionName\""
            sessionLinked -> "$place · linked to a chat"
            else -> place
        }
    }

    /** Writing tools (documents/index.js:11343 `_AI_WRITING_ACTIONS`), labels as the web's menu. */
    enum class Writing(val label: String, val prompt: String) {
        Proofread("Spelling & grammar", "Fix spelling and grammar in the open document. Apply corrections directly using targeted edits. Preserve the meaning, voice, and formatting; do not rewrite for style. Keep already-correct sentences unchanged. Use each affected paragraph as an exact unique FIND anchor and change only the spelling or grammar errors in its replacement. Check every paragraph, including repeated errors. Do not just list corrections in chat."),
        Improve("Suggest improvements", "Review the open document and create inline suggestions for clarity, wording, structure, and readability. Do not apply changes."),
        Concise("Make more concise", "Make the open document more concise by proposing one concrete, shorter replacement per affected paragraph. Each REPLACE must actually shorten the prose, not merely correct spelling or grammar. Each FIND must quote the entire original paragraph exactly, including any HTML tags. Keep distinct paragraphs separate and preserve their facts and meaning. Create inline suggestions only; do not apply changes."),
        Style("Match my writing style", "Rewrite the open document to match my configured Writing Style setting. Preserve the meaning and create inline suggestions only; do not apply changes."),
        Sources("Check sources", "Check factual claims in the open document using web research. For each claim, verify it, suggest a source link/citation when valid, or clearly mark it as unverified when you cannot find reliable evidence. Create inline suggestions only; do not apply changes."),
    }

    /** The scoped prompt (documents/index.js:11499-11504). */
    fun writingPrompt(action: Writing, selected: String?, style: String?): String {
        val styleCtx = style?.takeIf { it.isNotBlank() }?.let { "\n\nUse this configured writing style as the source of truth:\n---\n${it.take(8000)}\n---" }.orEmpty()
        return if (!selected.isNullOrBlank()) {
            "${action.prompt}$styleCtx\n\nImportant scope: work only on this selected passage and do not change or suggest changes elsewhere in the document. " +
                "Use the exact matching text from the active document as the FIND target even if the editor stores formatting markup around it. Selected passage:\n---\n${selected.take(12000)}\n---"
        } else "${action.prompt}$styleCtx\n\nThere is no text selection, so work on the whole open document."
    }
}
