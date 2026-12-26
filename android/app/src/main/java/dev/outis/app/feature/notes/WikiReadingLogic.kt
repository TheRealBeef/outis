package dev.outis.app.feature.notes

/** One Obsidian callout (vault/editor.js parseCallout): `> [!type][+-] Title` and its quoted body. */
data class CalloutSpec(val type: String, val family: String, val fold: Char?, val title: String, val body: String)

/** Callout parsing, a port of static/js/vault/editor.js `parseCallout` / `CALLOUT_FAMILY`. */
object Callouts {
    val RE = Regex("""^\s*>\s?\[!([\w-]+)]([+-]?)[ \t]*(.*)$""")
    private val FAMILY = mapOf(
        "note" to "note", "abstract" to "note", "summary" to "note", "tldr" to "note", "todo" to "success", "example" to "list",
        "info" to "info", "tip" to "tip", "hint" to "tip", "important" to "tip", "success" to "success", "check" to "success", "done" to "success",
        "question" to "question", "help" to "question", "faq" to "question", "warning" to "warning", "caution" to "warning", "attention" to "warning",
        "failure" to "danger", "fail" to "danger", "missing" to "danger", "danger" to "danger", "error" to "danger", "bug" to "danger",
        "quote" to "quote", "cite" to "quote",
    )

    /** The callout of [src] (its first line `> [!type]`), or null. */
    fun parse(src: String): CalloutSpec? {
        val lines = src.split('\n')
        val m = RE.find(lines.first()) ?: return null
        val type = m.groupValues[1].lowercase()
        return CalloutSpec(
            type = type,
            family = FAMILY[type] ?: "note",
            fold = m.groupValues[2].firstOrNull(),
            title = m.groupValues[3].trim().ifEmpty { type.replaceFirstChar { it.uppercase() } },
            body = lines.drop(1).joinToString("\n") { it.replace(Regex("""^\s*>\s?"""), "") },
        )
    }
}

/** Headings of a page outside code fences (vault/editor.js `pageHeadings`), for the outline sheet. */
object PageOutline {
    data class Heading(val level: Int, val text: String, val offset: Int)
    private val FENCE = Regex("""^\s*(`{3,}|~{3,})""")
    private val H = Regex("""^(#{1,6})\s+(.+?)\s*#*\s*$""")
    private val LINK = Regex("""\[\[([^\]|]*\|)?([^\]]*)]]""")

    fun headings(body: String): List<Heading> {
        val out = ArrayList<Heading>()
        var fence: Char? = null
        var pos = 0
        for (line in body.split('\n')) {
            val f = FENCE.find(line)
            if (f != null) {
                val ch = f.groupValues[1][0]
                fence = if (fence == null) ch else if (fence == ch) null else fence
            } else if (fence == null) {
                H.find(line)?.let { m -> out += Heading(m.groupValues[1].length, LINK.replace(m.groupValues[2]) { it.groupValues[2] }, pos) }
            }
            pos += line.length + 1
        }
        return out
    }
}

/** Footnotes: `[^id]` references and `[^id]: text` notes (the web raises a reference and jumps to its note). */
object Footnotes {
    data class Note(val id: String, val text: String)
    const val SCHEME = "outis-fn:"
    private val DEF = Regex("""^\[\^([^\]\s]+)]:\s?(.*)$""")
    private val REF = Regex("""\[\^([^\]\s]+)](?!:)""")
    private val SUP = mapOf('0' to '⁰', '1' to '¹', '2' to '²', '3' to '³', '4' to '⁴', '5' to '⁵', '6' to '⁶', '7' to '⁷', '8' to '⁸', '9' to '⁹')

    fun def(line: String): Note? = DEF.find(line)?.let { Note(it.groupValues[1], it.groupValues[2]) }

    /** What a reference shows: superscript digits, else `[id]`. */
    fun mark(id: String): String = if (id.all { it.isDigit() }) id.map { SUP.getValue(it) }.joinToString("") else "[$id]"

    /** Markdown with each reference as a `[¹](outis-fn:1)` link (code spans and fences left alone). */
    fun refsToLinks(md: String): String {
        val code = WikiLinks.codeRanges(md)
        return REF.replace(md) { m ->
            if (code.any { m.range.first in it }) m.value else "[${mark(m.groupValues[1])}]($SCHEME${m.groupValues[1]})"
        }
    }

    fun fromUri(uri: String): String? = if (uri.startsWith(SCHEME)) uri.removePrefix(SCHEME) else null
}

/** Task boxes (`- [ ]` / `- [x]`) of Markdown text: ticking one in the reading view flips it in the body. */
object Tasks {
    private val TASK = Regex("""(?m)^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+\[([ xX])]""")
    private val QUOTED = Regex("""(?m)^[ \t]*(?:>[ \t]?)+[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+\[([ xX])]""")

    /** Offsets of the mark character (inside `[ ]`) of each task, in order, outside code fences; [quoted]: lines under `>`. */
    fun marks(text: String, quoted: Boolean = false): List<Int> {
        val code = WikiLinks.codeRanges(text)
        return (if (quoted) QUOTED else TASK).findAll(text).map { it.groups[1]!!.range.first }.filter { o -> code.none { o in it } }.toList()
    }

    /** [body] with the task mark at [markOffset] flipped (` ` <-> `x`); unchanged when it is not a mark. */
    fun toggle(body: String, markOffset: Int): String {
        if (markOffset !in body.indices) return body
        val ch = body[markOffset]
        val next = when (ch) { ' ' -> 'x'; 'x', 'X' -> ' '; else -> return body }
        return body.substring(0, markOffset) + next + body.substring(markOffset + 1)
    }
}

/** Folding a heading's section in the page view (the web's fold arrows); blocks start at headings (PageBlock.split). */
object Folds {
    private val H = Regex("""^(#{1,6})\s+\S""")

    /** The heading level a Markdown block starts with, else null. */
    fun level(b: PageBlock): Int? = (b as? PageBlock.Md)?.text?.lineSequence()?.firstOrNull()?.let { H.find(it)?.groupValues?.get(1)?.length }

    /** A heading block cut into its heading line and the rest (offsets kept for ticks). */
    fun split(b: PageBlock.Md): Pair<PageBlock.Md, PageBlock.Md?> {
        val nl = b.text.indexOf('\n')
        if (nl < 0) return b to null
        val rest = b.text.substring(nl + 1)
        return PageBlock.Md(b.text.substring(0, nl), b.start) to rest.takeIf { it.isNotBlank() }?.let { PageBlock.Md(it, b.start + nl + 1) }
    }

    /** Fold all = every heading block's start (a folded parent hides the rest). */
    fun allStarts(blocks: List<PageBlock>): Set<Int> =
        blocks.mapNotNull { b -> (b as? PageBlock.Md)?.takeIf { level(it) != null }?.start }.toSet()

    /** Which blocks a folded heading hides: those after it up to the next heading of its level or higher. [folded] = block indexes. */
    fun hidden(levels: List<Int?>, folded: Set<Int>): BooleanArray {
        val out = BooleanArray(levels.size)
        var foldLevel: Int? = null
        for (i in levels.indices) {
            val l = levels[i]
            if (foldLevel != null && l != null && l <= foldLevel) foldLevel = null
            if (foldLevel != null) { out[i] = true; continue }
            if (l != null && i in folded) foldLevel = l
        }
        return out
    }
}

/** Folded headings per page while the app runs (by block start offset). */
object PageFolds {
    private val at = HashMap<String, Set<Int>>()
    fun get(path: String): Set<Int> = at[path].orEmpty()
    fun put(path: String, starts: Set<Int>) { at[path] = starts }
}

/** Inline unconfirmed claims `{?claim?}` (src/vault/unconfirmed.py MARK_RE; knowledge.md "Wiki review"). */
object Unconfirmed {
    const val SCHEME = "outis-uc:"
    private val MARK = Regex("""\{\?(?!\s)([^\n{}]*?\S)\?}""")

    /** The claims, in page order (code spans and fences left alone). */
    fun claims(md: String): List<String> {
        val code = WikiLinks.codeRanges(md)
        return MARK.findAll(md).filter { m -> code.none { m.range.first in it } }.map { it.groupValues[1] }.toList()
    }

    /** Markdown with each claim as a link (drawn marked) followed by an italic "(unconfirmed)" label. */
    fun toLinks(md: String): String {
        val code = WikiLinks.codeRanges(md)
        var n = 0
        return MARK.replace(md) { m ->
            if (code.any { m.range.first in it }) m.value
            else { n += 1; "[${m.groupValues[1].replace("]", "\\]")}]($SCHEME$n) _(unconfirmed)_" }
        }
    }

    fun isUri(uri: String): Boolean = uri.startsWith(SCHEME)
}
