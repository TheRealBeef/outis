package dev.outis.app.feature.chat.render

/**
 * Splits an answer into what the native Markdown renderer draws and what needs a WebView:
 * display math (`$$...$$`, `\[...\]`) and ```mermaid fences. Same delimiters as the web
 * (static/js/ui/widgets/markdown.js:985 mermaid fences, :1152-1165 display math). Text inside other code
 * fences is never split. Inline math (`$x$`, `\(x\)`) stays in the Markdown as written.
 */
sealed interface Segment {
    data class Markdown(val text: String) : Segment
    data class Math(val tex: String) : Segment
    data class Mermaid(val source: String) : Segment
    /** A fenced ```svg block or raw `<svg>...</svg>` in prose (ui/widgets/markdown.js:886 "Visual explanation"). */
    data class Svg(val svg: String) : Segment
    /** Pictures / video / audio by reference, consecutive ones together ([ChatMedia]). */
    data class Media(val items: List<MediaItem>) : Segment
}

object MarkdownSegments {
    private val fenceOpen = Regex("^(\\s{0,3})(`{3,}|~{3,})\\s*([^\\s`]*)")
    private val displayMath = Regex("\\$\\$([\\s\\S]+?)\\$\\$|\\\\\\[([\\s\\S]+?)\\\\\\]")

    fun split(md: String): List<Segment> {
        if (!ChatMedia.present(md) && !md.contains("$$") && !md.contains("\\[") && !md.contains("mermaid", ignoreCase = true) && !md.contains("<svg", ignoreCase = true) && !md.contains("```svg", ignoreCase = true)) {
            return listOf(Segment.Markdown(md))
        }
        val out = mutableListOf<Segment>()
        val prose = StringBuilder()
        val lines = md.split("\n")
        var i = 0
        fun flushProse() {
            if (prose.isEmpty()) return
            splitMedia(prose.toString(), out)
            prose.setLength(0)
        }
        while (i < lines.size) {
            val line = lines[i]
            val m = fenceOpen.find(line)
            if (m != null) {
                val fence = m.groupValues[2]
                val lang = m.groupValues[3].lowercase()
                var j = i + 1
                while (j < lines.size && !lines[j].trimStart().startsWith(fence)) j++
                val body = lines.subList(i + 1, minOf(j, lines.size)).joinToString("\n")
                flushProse()
                if (lang == "mermaid" && j < lines.size) {
                    out += Segment.Mermaid(body.trim())
                } else if (lang == "svg" && j < lines.size && body.contains("<svg", ignoreCase = true)) {
                    out += Segment.Svg(body.trim())
                } else {
                    // Any other fence (closed, or still streaming) stays Markdown and is never scanned for math.
                    val end = minOf(j, lines.lastIndex)
                    val fenced = lines.subList(i, end + 1).joinToString("\n") + if (end < lines.lastIndex) "\n" else ""
                    out.addAllMergingMarkdown(fenced)
                }
                i = j + 1
                continue
            }
            prose.append(line)
            if (i < lines.lastIndex) prose.append('\n')
            i++
        }
        flushProse()
        return out.filterNot { it is Segment.Markdown && it.text.isBlank() }
    }

    private val rawSvg = Regex("<svg(?=[\\s>/])[\\s\\S]*?</svg\\s*>", RegexOption.IGNORE_CASE)

    private fun splitMedia(text: String, out: MutableList<Segment>) {
        var at = 0
        if (ChatMedia.present(text)) for ((range, items) in ChatMedia.runs(text)) {
            splitMath(text.substring(at, range.first), out)
            out += Segment.Media(items)
            at = range.last + 1
        }
        splitMath(text.substring(at), out)
    }

    private fun splitMath(text: String, out: MutableList<Segment>) {
        if (text.contains("<svg", ignoreCase = true)) {
            var at = 0
            for (m in rawSvg.findAll(text)) {
                splitMathOnly(text.substring(at, m.range.first), out)
                out += Segment.Svg(m.value)
                at = m.range.last + 1
            }
            splitMathOnly(text.substring(at), out)
            return
        }
        splitMathOnly(text, out)
    }

    private fun splitMathOnly(text: String, out: MutableList<Segment>) {
        var last = 0
        for (m in displayMath.findAll(text)) {
            out.addAllMergingMarkdown(text.substring(last, m.range.first))
            val tex = (m.groups[1]?.value ?: m.groups[2]?.value).orEmpty().trim()
            if (tex.isNotEmpty()) out += Segment.Math(tex)
            last = m.range.last + 1
        }
        out.addAllMergingMarkdown(text.substring(last))
    }

    private fun MutableList<Segment>.addAllMergingMarkdown(text: String) {
        if (text.isEmpty()) return
        val prev = lastOrNull()
        if (prev is Segment.Markdown) this[lastIndex] = Segment.Markdown(prev.text + text)
        else this += Segment.Markdown(text)
    }
}
