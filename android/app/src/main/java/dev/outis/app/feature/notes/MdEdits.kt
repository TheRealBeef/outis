package dev.outis.app.feature.notes

/** Editor text plus selection (start <= end), independent of Compose so the toolbar logic is testable. */
data class MdText(val text: String, val start: Int, val end: Int = start) {
    init { require(start in 0..end && end <= text.length) { "bad selection $start..$end in ${text.length}" } }
    val selected: String get() = text.substring(start, end)
}

/** The toolbar's Markdown edits. Each takes the current text + selection and returns the new one. */
object MdEdits {
    /** Bold / italic / code: wrap the selection (or insert an empty pair at the cursor); a wrapped selection unwraps. */
    fun wrap(t: MdText, mark: String): MdText {
        val s = t.text
        val before = s.substring(0, t.start)
        val after = s.substring(t.end)
        if (before.endsWith(mark) && after.startsWith(mark) && (mark != "*" || !(before.endsWith("**") && after.startsWith("**")))) {
            val nb = before.dropLast(mark.length)
            return MdText(nb + t.selected + after.drop(mark.length), nb.length, nb.length + t.selected.length)
        }
        val sel = t.selected
        if (sel.length >= 2 * mark.length && sel.startsWith(mark) && sel.endsWith(mark)) {
            val inner = sel.substring(mark.length, sel.length - mark.length)
            return MdText(before + inner + after, t.start, t.start + inner.length)
        }
        return MdText(before + mark + sel + mark + after, t.start + mark.length, t.start + mark.length + sel.length)
    }

    fun bold(t: MdText) = wrap(t, "**")
    fun italic(t: MdText) = wrap(t, "*")

    private fun lineStart(s: String, i: Int) = if (i == 0) 0 else s.lastIndexOf('\n', i - 1) + 1
    private fun lineEnd(s: String, i: Int) = s.indexOf('\n', i).let { if (it < 0) s.length else it }

    /** Apply [f] to every line the selection touches; the selection follows the edited lines. */
    private fun mapLines(t: MdText, f: (List<String>) -> List<String>): MdText {
        val s = t.text
        val ls = lineStart(s, t.start)
        val le = lineEnd(s, if (t.end > t.start && t.end > 0 && s[t.end - 1] == '\n') t.end - 1 else t.end)
        val lines = s.substring(ls, le).split('\n')
        val out = f(lines).joinToString("\n")
        val ns = s.substring(0, ls) + out + s.substring(le)
        return if (t.start == t.end && lines.size == 1) {
            val delta = out.length - (le - ls)
            val c = (t.start + delta).coerceIn(ls, ls + out.length)
            MdText(ns, c)
        } else MdText(ns, ls, ls + out.length)
    }

    private val LIST_MARK = Regex("""^(\s*)([-*+] \[[ xX]] |[-*+] |\d+[.)] )""")

    /** Toggle a line prefix (`- `, `- [ ] `, `1. `): lines all having it lose it; otherwise each gets it (replacing another list mark). */
    fun togglePrefix(t: MdText, prefix: String): MdText = mapLines(t) { lines ->
        val all = lines.filter { it.isNotBlank() }.ifEmpty { lines }.all { LIST_MARK.find(it)?.groupValues?.get(2) == prefix }
        lines.map { line ->
            val m = LIST_MARK.find(line)
            when {
                all && m != null -> m.groupValues[1] + line.substring(m.range.last + 1)
                line.isBlank() && lines.size > 1 -> line
                m != null -> m.groupValues[1] + prefix + line.substring(m.range.last + 1)
                else -> line.takeWhile { it == ' ' || it == '\t' } + prefix + line.trimStart(' ', '\t')
            }
        }
    }

    fun bullet(t: MdText) = togglePrefix(t, "- ")
    fun checkbox(t: MdText) = togglePrefix(t, "- [ ] ")
    fun numbered(t: MdText) = togglePrefix(t, "1. ")

    private val HEADING = Regex("""^(#{1,6}) """)

    /** Heading: none -> `# ` -> `## ` -> `### ` -> none, on the cursor's line(s). */
    fun heading(t: MdText): MdText = mapLines(t) { lines ->
        lines.map { line ->
            val m = HEADING.find(line)
            val level = m?.groupValues?.get(1)?.length ?: 0
            val rest = if (m != null) line.substring(m.range.last + 1) else line
            if (level >= 3) rest else "#".repeat(level + 1) + " " + rest
        }
    }

    /** `[text](url)`: the selection becomes the text and `url` is selected for typing. */
    fun link(t: MdText, url: String = "https://"): MdText {
        val text = t.selected.ifEmpty { "text" }
        val before = t.text.substring(0, t.start)
        val ins = "[$text]($url)"
        val urlStart = before.length + text.length + 3
        return MdText(before + ins + t.text.substring(t.end), urlStart, urlStart + url.length)
    }

    /** `[[` + `]]` around the selection; with no selection the cursor sits inside, so completion starts. */
    fun wikilink(t: MdText): MdText {
        val before = t.text.substring(0, t.start)
        val sel = t.selected
        return MdText(before + "[[" + sel + "]]" + t.text.substring(t.end), before.length + 2, before.length + 2 + sel.length)
    }

    /** `#` at the cursor (a space first when the previous character is not whitespace). */
    fun tag(t: MdText): MdText {
        val before = t.text.substring(0, t.start)
        val pad = if (before.isNotEmpty() && !before.last().isWhitespace()) " " else ""
        val ins = "$pad#"
        return MdText(before + ins + t.text.substring(t.end), before.length + ins.length)
    }

    /** Enter in a list line continues the list (`- [ ] ` after a ticked item), or ends it on an empty item. */
    fun continueList(prevLine: String): String? {
        val m = LIST_MARK.find(prevLine) ?: return null
        val mark = m.groupValues[2]
        val next = when {
            mark.contains('[') -> mark.substring(0, 2) + "[ ] "
            // A number too long for an Int ("99999999999.") is not continued rather than crashing.
            mark[0].isDigit() -> (mark.takeWhile { it.isDigit() }.toIntOrNull() ?: return null).plus(1).toString() + mark.dropWhile { it.isDigit() }
            else -> mark
        }
        return m.groupValues[1] + next
    }

    /** [line] on its own line at the cursor (the Gallery insert, vault/editor.js `_vaultInsertImage`). */
    fun insertLine(t: MdText, line: String): MdText {
        val before = t.text.substring(0, t.start)
        val after = t.text.substring(t.end)
        val lead = if (before.isEmpty() || before.endsWith("\n")) "" else "\n"
        val trail = if (after.startsWith("\n")) "" else "\n"
        val head = before + lead + line
        return MdText(head + trail + after, head.length + trail.length)
    }

    // ── completion ──────────────────────────────────────────────────

    /** An open `[[query` before the cursor (no `]]` or newline after the `[[`), as (query start, query). */
    fun linkQuery(t: MdText): Pair<Int, String>? {
        if (t.start != t.end) return null
        val before = t.text.substring(0, t.start)
        val open = before.lastIndexOf("[[")
        if (open < 0) return null
        val q = before.substring(open + 2)
        if ("]]" in q || '\n' in q || '[' in q || q.length > 80) return null
        return open + 2 to q
    }

    /** A `#tag` being typed at the cursor (after whitespace or line start), as (query start, query). */
    fun tagQuery(t: MdText): Pair<Int, String>? {
        if (t.start != t.end) return null
        val before = t.text.substring(0, t.start)
        val m = Regex("""(?:^|\s)#([A-Za-z][\w/-]*)?$""").find(before) ?: return null
        val q = m.groupValues[1]
        return (t.start - q.length) to q
    }

    /** Replace the query at [from]..cursor with [value] and close the link (`]]`) if it is not closed yet. */
    fun completeLink(t: MdText, from: Int, value: String): MdText {
        val after = t.text.substring(t.end)
        val close = if (after.startsWith("]]")) "" else "]]"
        val head = t.text.substring(0, from) + value
        return MdText(head + close + after, head.length + 2)
    }

    fun completeTag(t: MdText, from: Int, value: String): MdText {
        val head = t.text.substring(0, from) + value
        val after = t.text.substring(t.end)
        val pad = if (after.startsWith(" ")) "" else " "
        return MdText(head + pad + after, head.length + pad.length)
    }

    /** Page titles matching a `[[` query: prefix matches first, then substring, by path. */
    fun suggest(names: List<NameEntry>, q: String, limit: Int = 8): List<NameEntry> {
        val ql = q.trim().lowercase()
        if (ql.isEmpty()) return names.take(limit)
        return names.mapNotNull { n ->
            val hay = listOf(n.title) + n.aliases
            when {
                hay.any { it.lowercase().startsWith(ql) } -> 0 to n
                hay.any { ql in it.lowercase() } || ql in n.path.lowercase() -> 1 to n
                else -> null
            }
        }.sortedWith(compareBy({ it.first }, { it.second.path.length })).take(limit).map { it.second }
    }
}

/**
 * The `[[` completion list as the web builds it (`vault/editor.js` `_completions` wiki): pages (by title, or by vault path
 * when two pages share a title), each alias as its own option inserting `Title|alias`, entities (`@name`) and documents
 * (`doc:Title`). Matches the query by prefix first, then substring; pages before aliases, entities, docs.
 */
data class LinkOption(val label: String, val insert: String, val kind: String)

fun MdEdits.linkOptions(
    pages: List<NameEntry>, entities: List<NameEntry>, docs: List<String>, q: String, limit: Int = 10,
): List<LinkOption> {
    val ql = q.trim().lowercase()
    fun rank(label: String): Int? = when {
        ql.isEmpty() || label.lowercase().startsWith(ql) -> 0
        ql in label.lowercase() -> 1
        else -> null
    }
    val all = mutableListOf<Triple<Int, Int, LinkOption>>()
    pages.forEach { p ->
        val value = if (pages.count { it.title.equals(p.title, true) } > 1) p.path.removeSuffix(".md") else p.title
        (rank(p.title) ?: if (ql.isNotEmpty() && ql in p.path.lowercase()) 1 else null)
            ?.let { all += Triple(it, 0, LinkOption(value, value, "page")) }
        p.aliases.forEach { a -> rank(a)?.let { all += Triple(it, 1, LinkOption("$a  (alias of ${p.title})", "${p.title}|$a", "alias")) } }
    }
    entities.filter { e -> pages.none { it.title.equals(e.title, true) } }.forEach { e ->
        (listOf(e.title) + e.aliases).mapNotNull { rank(it) }.minOrNull()?.let { all += Triple(it, 2, LinkOption("@${e.title}", e.title, "entity")) }
    }
    val dq = ql.removePrefix("doc:").trim()
    docs.forEach { d ->
        val r = when {
            dq.isEmpty() -> if (ql.startsWith("doc:") || ql.isEmpty()) 0 else null
            d.lowercase().startsWith(dq) -> 0
            dq in d.lowercase() -> 1
            else -> null
        }
        r?.let { all += Triple(it, 3, LinkOption("doc:$d", "doc:$d", "doc")) }
    }
    val docOnly = ql.startsWith("doc:")
    return all.filter { !docOnly || it.third.kind == "doc" }
        .sortedWith(compareBy({ it.first }, { it.second }, { it.third.label.length })).map { it.third }
        .distinctBy { it.insert }.take(limit)
}

/** A `[[` completion entry (GET /api/vault/names `pages`, vault_editor.names). */
data class NameEntry(val title: String, val path: String, val aliases: List<String> = emptyList())

/** Undo / redo over [MdText] snapshots. Typing within [mergeMs] of the last change is one step. */
class EditHistory(initial: MdText, private val max: Int = 200, private val mergeMs: Long = 800) {
    private val undo = ArrayDeque<MdText>()
    private val redo = ArrayDeque<MdText>()
    var current: MdText = initial
        private set
    private var lastAt = 0L

    val canUndo get() = undo.isNotEmpty()
    val canRedo get() = redo.isNotEmpty()

    /** Record a change; [discrete] (a toolbar edit) always starts a new step. */
    fun record(next: MdText, now: Long = System.currentTimeMillis(), discrete: Boolean = false) {
        if (next.text == current.text) { current = next; return }
        if (discrete || undo.isEmpty() || now - lastAt > mergeMs) {
            undo.addLast(current)
            if (undo.size > max) undo.removeFirst()
        }
        redo.clear()
        current = next
        lastAt = if (discrete) 0L else now
    }

    fun undo(): MdText? {
        val prev = undo.removeLastOrNull() ?: return null
        redo.addLast(current)
        current = prev
        lastAt = 0L
        return prev
    }

    fun redo(): MdText? {
        val next = redo.removeLastOrNull() ?: return null
        undo.addLast(current)
        current = next
        lastAt = 0L
        return next
    }

    fun reset(t: MdText) { undo.clear(); redo.clear(); current = t; lastAt = 0L }
}
