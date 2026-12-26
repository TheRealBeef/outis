package dev.outis.app.feature.notes

/**
 * A page body cut into blocks for the reading view, outside code fences: Markdown runs (a heading
 * starts a new run, so the outline can jump to it), whole-line embeds (`![[img.png]]`,
 * `![[Page#Section]]`), Obsidian callouts (`> [!tip] Title` + quoted lines) and, last, the
 * footnotes (`[^1]: text` lines). [Md.start] / [Callout.start] are offsets in the body (task ticks).
 */
sealed interface PageBlock {
    data class Md(val text: String, val start: Int = 0) : PageBlock
    data class EmbedLine(val raw: String, val link: WikiLink) : PageBlock
    data class Callout(val callout: CalloutSpec, val raw: String, val start: Int = 0) : PageBlock
    data class Notes(val notes: List<Footnotes.Note>) : PageBlock
    /** A linked page's outline line under an MOC line; read-only, not page text ([MocDecor]). */
    data class MocOutline(val text: String) : PageBlock
    /** A ```query fence (src/vault/query_block.py), drawn as a live table; [raw] = the whole fence. */
    data class Query(val raw: String, val start: Int = 0) : PageBlock

    companion object {
        private val FENCE = Regex("""^\s*(```|~~~)""")
        private val HEADING = Regex("""^#{1,6}\s+\S""")
        private val QUERY_FENCE = Regex("""^\s*(```|~~~)\s*query\b""")

        fun split(body: String): List<PageBlock> {
            val out = ArrayList<PageBlock>()
            val run = StringBuilder()
            var runStart = 0
            var inFence = false
            var offset = 0
            fun flush() {
                if (run.isNotEmpty()) { out += Md(run.toString().trimEnd('\n'), runStart); run.clear() }
            }
            val lines = body.split('\n')
            val notes = ArrayList<Footnotes.Note>()
            var i = 0
            while (i < lines.size) {
                val line = lines[i]
                val lineStart = offset
                offset += line.length + 1
                if (!inFence && QUERY_FENCE.containsMatchIn(line)) {
                    val mark = QUERY_FENCE.find(line)!!.groupValues[1]
                    val close = (i + 1 until lines.size).firstOrNull { lines[it].trimStart().startsWith(mark) && lines[it].trim().trimStart(mark[0]).isEmpty() }
                    if (close != null) {
                        flush()
                        val raw = lines.subList(i, close + 1).joinToString("\n")
                        out += Query(raw, lineStart)
                        offset = lineStart + raw.length + 1
                        i = close + 1; continue
                    }
                }
                if (FENCE.containsMatchIn(line)) inFence = !inFence
                else if (!inFence) {
                    val embed = WikiLinks.wholeLineEmbed(line)
                    if (embed != null) {
                        flush()
                        out += EmbedLine(line.trim().removePrefix("![[").removeSuffix("]]"), embed)
                        i++; continue
                    }
                    val c = Callouts.parse(line)
                    if (c != null) {
                        flush()
                        var j = i + 1
                        var end = offset
                        while (j < lines.size && lines[j].trimStart().startsWith(">")) { end += lines[j].length + 1; j++ }
                        val raw = lines.subList(i, j).joinToString("\n")
                        out += Callout(Callouts.parse(raw)!!, raw, lineStart)
                        offset = end
                        i = j; continue
                    }
                    val fn = Footnotes.def(line)
                    if (fn != null) { flush(); notes += fn; i++; continue }
                    if (HEADING.containsMatchIn(line)) flush()
                }
                if (run.isEmpty()) runStart = lineStart
                run.append(line).append('\n')
                i++
            }
            flush()
            if (notes.isNotEmpty()) out += Notes(notes)
            return out.filter { it !is Md || it.text.isNotBlank() }
        }
    }
}

/** MOC page (frontmatter moc: true): each list line whose first [[link]] has an outline line (description, what
 * the page holds, updated date; never its values; server vault/moc.py link_outlines, web vault/editor.js
 * mocLineSummaries) is followed by a [PageBlock.MocOutline]. Md blocks are cut after such lines; offsets stay
 * body offsets (ticks). */
object MocDecor {
    /** A piece of an outline line: plain text or an `[[entity]]` link (tappable, opens the page). */
    sealed interface Part {
        data class Plain(val text: String) : Part
        data class Link(val target: String, val label: String) : Part
    }

    private val WIKI = Regex("""\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?]]""")

    /** [text] as plain / link parts (web vault/editor.js mocLineParts). */
    fun parts(text: String): List<Part> {
        val out = ArrayList<Part>()
        var at = 0
        for (m in WIKI.findAll(text)) {
            if (m.range.first > at) out += Part.Plain(text.substring(at, m.range.first))
            val target = m.groupValues[1].trim()
            out += Part.Link(target, m.groupValues[2].trim().ifEmpty { target })
            at = m.range.last + 1
        }
        if (at < text.length) out += Part.Plain(text.substring(at))
        return out
    }

    private val ITEM = Regex("""^\s*(?:[-*+]|\d+[.)])\s+""")
    private val LINK = Regex("""(?<!!)\[\[([^\]|#]+)""")
    private val FENCE = Regex("""^\s*(```|~~~)""")

    fun summaryOf(line: String, sums: Map<String, String>): String? {
        if (!ITEM.containsMatchIn(line)) return null
        val t = LINK.find(line)?.groupValues?.get(1)?.trim()?.lowercase() ?: return null
        return sums[t]?.takeIf { it.isNotBlank() }
    }

    fun apply(blocks: List<PageBlock>, sums: Map<String, String>): List<PageBlock> {
        if (sums.isEmpty()) return blocks
        val out = ArrayList<PageBlock>()
        for (b in blocks) {
            if (b !is PageBlock.Md) { out += b; continue }
            val lines = b.text.split('\n')
            var fence = false
            var from = 0
            var fromOffset = b.start
            var offset = b.start
            lines.forEachIndexed { i, line ->
                val next = offset + line.length + 1
                if (FENCE.containsMatchIn(line)) fence = !fence
                else if (!fence) summaryOf(line, sums)?.let { s ->
                    out += PageBlock.Md(lines.subList(from, i + 1).joinToString("\n"), fromOffset)
                    out += PageBlock.MocOutline(s)
                    from = i + 1
                    fromOffset = next
                }
                offset = next
            }
            if (from == 0) out += b
            else if (from < lines.size) {
                val rest = lines.subList(from, lines.size).joinToString("\n")
                if (rest.isNotBlank()) out += PageBlock.Md(rest, fromOffset)
            }
        }
        return out
    }
}
