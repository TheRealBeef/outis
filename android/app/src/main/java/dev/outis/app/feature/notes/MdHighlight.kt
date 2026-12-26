package dev.outis.app.feature.notes

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.OffsetMapping
import androidx.compose.ui.text.input.TransformedText
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.sp

/** One styled range of the editor text (offsets into the raw text). */
data class MdSpan(val start: Int, val end: Int, val kind: Kind) {
    enum class Kind { Heading, Bold, Italic, Code, Link, Tag, Mark }
}

/**
 * The page editor's live preview (vault/editor.js CodeMirror: rendered, with the raw Markdown on the cursor line): the
 * text stays as typed, but headings, **bold**, *italic*, `code`, [[links]] and #tags are styled, and their marks are
 * muted on every line but the cursor's. Pure range finding here (unit-tested); [MdHighlight] applies the styles.
 */
object MdLive {
    private val HEADING = Regex("""^(#{1,6})\s.*$""", RegexOption.MULTILINE)
    private val BOLD = Regex("""\*\*([^*\n]+)\*\*""")
    private val ITALIC = Regex("""(?<![*\w])\*([^*\n]+)\*(?!\*)""")
    private val CODE = Regex("""`[^`\n]+`""")
    private val TAG = Regex("""(?:^|(?<=\s))#[A-Za-z][\w/-]*""")
    private val TASK = Regex("""^\s*[-*+] \[[ xX]]""", RegexOption.MULTILINE)
    private val FENCE = Regex("""^\s*(```|~~~)""")

    fun spans(text: String, cursor: Int): List<MdSpan> {
        val out = ArrayList<MdSpan>()
        val lineStart = text.lastIndexOf('\n', (cursor - 1).coerceAtLeast(0)).let { if (cursor == 0) 0 else it + 1 }
        val lineEnd = text.indexOf('\n', cursor).let { if (it < 0) text.length else it }
        fun onCursorLine(a: Int) = a in lineStart..lineEnd
        val code = WikiLinks.codeRanges(text)
        fun inCode(a: Int) = code.any { a in it }
        for (m in HEADING.findAll(text)) {
            if (inCode(m.range.first)) continue
            out += MdSpan(m.range.first, m.range.last + 1, MdSpan.Kind.Heading)
            if (!onCursorLine(m.range.first)) out += MdSpan(m.range.first, m.range.first + m.groupValues[1].length, MdSpan.Kind.Mark)
        }
        for (m in BOLD.findAll(text)) {
            if (inCode(m.range.first)) continue
            out += MdSpan(m.range.first, m.range.last + 1, MdSpan.Kind.Bold)
            if (!onCursorLine(m.range.first)) { out += MdSpan(m.range.first, m.range.first + 2, MdSpan.Kind.Mark); out += MdSpan(m.range.last - 1, m.range.last + 1, MdSpan.Kind.Mark) }
        }
        for (m in ITALIC.findAll(text)) {
            if (inCode(m.range.first)) continue
            out += MdSpan(m.range.first, m.range.last + 1, MdSpan.Kind.Italic)
            if (!onCursorLine(m.range.first)) { out += MdSpan(m.range.first, m.range.first + 1, MdSpan.Kind.Mark); out += MdSpan(m.range.last, m.range.last + 1, MdSpan.Kind.Mark) }
        }
        for (m in CODE.findAll(text)) out += MdSpan(m.range.first, m.range.last + 1, MdSpan.Kind.Code)
        var offset = 0
        var fence = -1
        for (line in text.split('\n')) {
            if (FENCE.containsMatchIn(line)) { if (fence < 0) fence = offset else { out += MdSpan(fence, offset + line.length, MdSpan.Kind.Code); fence = -1 } }
            offset += line.length + 1
        }
        for (l in WikiLinks.parse(text, samePage = true)) {
            out += MdSpan(l.start, l.end, MdSpan.Kind.Link)
            if (!onCursorLine(l.start)) {
                val open = if (l.embed) 3 else 2
                out += MdSpan(l.start, l.start + open, MdSpan.Kind.Mark)
                out += MdSpan(l.end - 2, l.end, MdSpan.Kind.Mark)
            }
        }
        for (m in TAG.findAll(text)) if (!inCode(m.range.first) && text.getOrNull(m.range.first + 1) != ' ') {
            if (out.none { it.kind == MdSpan.Kind.Heading && m.range.first == it.start }) out += MdSpan(m.range.first, m.range.last + 1, MdSpan.Kind.Tag)
        }
        for (m in TASK.findAll(text)) if (!inCode(m.range.first)) out += MdSpan(m.range.first, m.range.last + 1, MdSpan.Kind.Mark)
        return out.filter { it.start < it.end && it.end <= text.length }
    }
}

/** Applies [MdLive.spans] as styles; the text and offsets do not change (identity mapping). */
class MdHighlight(private val cursor: Int, private val accent: Color, private val muted: Color, private val codeBg: Color) : VisualTransformation {
    override fun filter(text: AnnotatedString): TransformedText {
        val b = AnnotatedString.Builder(text)
        for (s in MdLive.spans(text.text, cursor.coerceIn(0, text.length))) {
            val style = when (s.kind) {
                MdSpan.Kind.Heading -> SpanStyle(fontWeight = FontWeight.Bold, color = accent, fontSize = 17.sp)
                MdSpan.Kind.Bold -> SpanStyle(fontWeight = FontWeight.Bold)
                MdSpan.Kind.Italic -> SpanStyle(fontStyle = FontStyle.Italic)
                MdSpan.Kind.Code -> SpanStyle(background = codeBg)
                MdSpan.Kind.Link -> SpanStyle(color = accent)
                MdSpan.Kind.Tag -> SpanStyle(color = accent)
                MdSpan.Kind.Mark -> SpanStyle(color = muted)
            }
            b.addStyle(style, s.start, s.end)
        }
        return TransformedText(b.toAnnotatedString(), OffsetMapping.Identity)
    }

    override fun equals(other: Any?) = other is MdHighlight && other.cursor == cursor && other.accent == accent
    override fun hashCode() = cursor * 31 + accent.hashCode()
}
