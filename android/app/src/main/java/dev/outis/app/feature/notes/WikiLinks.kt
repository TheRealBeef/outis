package dev.outis.app.feature.notes

import dev.outis.app.core.network.decode
import java.net.URLDecoder
import java.net.URLEncoder

/** One `[[target#heading|alias]]` (or `![[...]]` embed) in a page body; [start]/[end] are offsets in the body. */
data class WikiLink(
    val target: String,
    val heading: String?,
    val alias: String?,
    val embed: Boolean,
    val start: Int,
    val end: Int,
) {
    /** What the reader sees: the alias, else `target > heading`, else the target. */
    val label: String get() = alias ?: if (heading != null) (if (target.isEmpty()) heading else "$target > $heading") else target
}

/**
 * Wikilink parsing, a port of src/vault/store.py `_LINK_RE` (l.42), `split_link` (l.451) and
 * `parse_links` (l.460): every `[[...]]` outside fenced and inline code is a link.
 */
object WikiLinks {
    val LINK_RE = Regex("""(!?)\[\[([^\[\]\n]+?)]]""")
    private val FENCE = Regex("""^\s*(```|~~~)""")
    private val INLINE_CODE = Regex("`[^`\n]*`")
    const val SCHEME = "outis-wiki:"

    /** (target, heading, alias), stripped; `\|` (escaped pipe in a table) separates the alias too. */
    fun split(inner: String): Triple<String, String, String> {
        var target = inner.substringBefore('|')
        val alias = if ('|' in inner) inner.substringAfter('|') else ""
        if (target.endsWith("\\")) target = target.dropLast(1)
        val heading = if ('#' in target) target.substringAfter('#') else ""
        target = target.substringBefore('#')
        return Triple(target.trim(), heading.trim(), alias.trim())
    }

    /** Ranges of the body that are code (fenced blocks and inline spans): links there are text. */
    fun codeRanges(body: String): List<IntRange> {
        val out = ArrayList<IntRange>()
        var offset = 0
        var fenceStart = -1
        for (line in body.split('\n')) {
            val lineEnd = offset + line.length
            if (FENCE.containsMatchIn(line)) {
                if (fenceStart < 0) fenceStart = offset else {
                    out += fenceStart..lineEnd
                    fenceStart = -1
                }
            } else if (fenceStart < 0) {
                INLINE_CODE.findAll(line).forEach { out += (offset + it.range.first)..(offset + it.range.last) }
            }
            offset = lineEnd + 1
        }
        if (fenceStart >= 0) out += fenceStart..body.length
        return out
    }

    fun parse(body: String): List<WikiLink> = parse(body, samePage = false)

    /** [samePage]: also `[[#Heading]]` links to a heading of this page (target ""), which the server's parse_links drops. */
    fun parse(body: String, samePage: Boolean): List<WikiLink> {
        val code = codeRanges(body)
        return LINK_RE.findAll(body).mapNotNull { m ->
            if (code.any { m.range.first in it }) return@mapNotNull null
            val (t, h, a) = split(m.groupValues[2])
            if (t.isEmpty() && (!samePage || h.isEmpty() || m.groupValues[1] == "!")) null
            else WikiLink(t, h.ifEmpty { null }, a.ifEmpty { null }, m.groupValues[1] == "!", m.range.first, m.range.last + 1)
        }.toList()
    }

    /** The index of the first Markdown block of [blocks] holding heading [h] (`# H` .. `###### H`), for `[[#H]]` jumps;
     *  `^id` = the block carrying that block id. */
    fun headingBlock(blocks: List<String>, h: String): Int {
        if (h.trim().startsWith("^")) {
            val id = h.trim().drop(1).lowercase()
            return blocks.indexOfFirst { b -> b.lineSequence().any { BLOCK_END.find(it)?.groupValues?.get(1)?.lowercase() == id } }
        }
        val want = h.trim().lowercase()
        return blocks.indexOfFirst { b -> b.lineSequence().any { line -> Regex("""^#{1,6}\s+(.+?)\s*#*\s*$""").find(line.trim())?.groupValues?.get(1)?.trim()?.lowercase() == want } }
    }

    private val BLOCK_END = Regex("""(?:^|\s)\^([A-Za-z0-9][A-Za-z0-9-]*)\s*$""")
    private val LIST_ITEM = Regex("""^(\s*)(?:[-*+]|\d{1,9}[.)])\s""")

    /** Text of block `^id` in [body] (server vault/extras._block): the line ending in `^id` with its paragraph,
     *  a list item with its deeper lines, a lone `^id` line = the block above it; null when absent. */
    fun blockText(body: String, id: String): String? {
        val want = id.trim().removePrefix("^").lowercase()
        if (want.isEmpty()) return null
        val lines = body.split("\n")
        var fence = false
        for ((i, line) in lines.withIndex()) {
            if (FENCE.containsMatchIn(line)) { fence = !fence; continue }
            if (fence) continue
            val m = BLOCK_END.find(line) ?: continue
            if (m.groupValues[1].lowercase() != want) continue
            if (line.trim() == "^" + m.groupValues[1]) {
                var end = i - 1
                while (end >= 0 && lines[end].isBlank()) end--
                if (end < 0) return ""
                var start = end
                while (start > 0 && lines[start - 1].isNotBlank()) start--
                return lines.subList(start, end + 1).joinToString("\n").trimEnd()
            }
            val own = line.substring(0, m.range.first).trimEnd()
            LIST_ITEM.find(line)?.let { item ->
                val ind = item.groupValues[1].length
                val kids = lines.drop(i + 1).takeWhile { it.isNotBlank() && it.length - it.trimStart().length > ind }
                return (listOf(own) + kids).joinToString("\n").trimEnd()
            }
            var start = i
            while (start > 0 && lines[start - 1].isNotBlank() && !lines[start - 1].trimStart().startsWith("#")) start--
            return (lines.subList(start, i) + own).joinToString("\n").trimEnd()
        }
        return null
    }

    fun uri(target: String, heading: String? = null): String =
        SCHEME + URLEncoder.encode(target + (heading?.let { "#$it" } ?: ""), "UTF-8").replace("+", "%20")

    /** (target, heading) of an [uri] link, or null for any other URL. */
    fun fromUri(uri: String): Pair<String, String?>? {
        if (!uri.startsWith(SCHEME)) return null
        val raw = URLDecoder.decode(uri.removePrefix(SCHEME), "UTF-8")
        val t = raw.substringBefore('#')
        val h = if ('#' in raw) raw.substringAfter('#').ifBlank { null } else null
        return t to h
    }

    private fun mdEscape(s: String) = s.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")

    /**
     * The body as plain Markdown for the renderer: each link becomes `[label](outis-wiki:target)`;
     * an unresolved one (by [resolved]) gets a trailing `?` mark so it reads as "not written yet".
     * Embeds stay as text here; the page view renders whole-line embeds natively.
     */
    fun toMarkdown(body: String, resolved: (WikiLink) -> Boolean = { true }): String {
        val links = parse(body, samePage = true)
        if (links.isEmpty()) return body
        val sb = StringBuilder()
        var at = 0
        for (l in links) {
            sb.append(body, at, l.start)
            // A no-break space: the "not written yet" mark never wraps away from its link.
            val label = mdEscape(l.label) + if (resolved(l)) "" else "\u00A0?"
            sb.append('[').append(label).append("](").append(uri(l.target, l.heading)).append(')')
            at = l.end
        }
        sb.append(body, at, body.length)
        return sb.toString()
    }

    /** A line that is only one embed (`![[x]]`): rendered as an image / embedded page block. */
    fun wholeLineEmbed(line: String): WikiLink? {
        val t = line.trim()
        val m = LINK_RE.matchEntire(t) ?: return null
        if (m.groupValues[1] != "!") return null
        val (tg, h, a) = split(m.groupValues[2])
        return if (tg.isEmpty()) null else WikiLink(tg, h.ifEmpty { null }, a.ifEmpty { null }, true, 0, t.length)
    }
}

/**
 * Obsidian link resolution, a port of src/vault/store.py `resolve_candidates` (l.802): a path
 * target names one page by path suffix; a bare name matches page stems (the linking page's own
 * folder first, then outside the tool folders, then shallowest / shortest path), then aliases.
 */
class WikiResolver(pages: List<Page>) {
    data class Page(val id: String, val path: String, val aliases: List<String> = emptyList())

    private val bySuffix = HashMap<String, MutableList<Page>>()
    private val byStem = HashMap<String, MutableList<Page>>()
    private val byAlias = HashMap<String, MutableList<Page>>()

    init {
        for (p in pages) {
            val parts = noExt(p.path).lowercase().split('/')
            for (i in parts.indices) bySuffix.getOrPut(parts.subList(i, parts.size).joinToString("/")) { mutableListOf() } += p
            byStem.getOrPut(stem(p.path).lowercase()) { mutableListOf() } += p
            p.aliases.map { it.lowercase() }.toSet().forEach { byAlias.getOrPut(it) { mutableListOf() } += p }
        }
    }

    fun candidates(target: String, source: String = ""): List<Page> {
        var t = target.trim().replace('\\', '/')
        if (t.lowercase().endsWith(".md")) t = t.dropLast(3)
        if (t.isEmpty()) return emptyList()
        val base = t.substringAfterLast('/')
        if ('.' in base && base.substringAfterLast('.').lowercase() in MEDIA_EXT) return emptyList()
        val tl = t.lowercase()
        val home = if (source.isNotEmpty()) folderOf(source) else null
        val tools = TOOL_FOLDERS
        fun order(c: List<Page>) = c.sortedWith(
            compareBy<Page>(
                { home != null && folderOf(it.path) != home },
                { it.path.substringBefore('/') in tools && '/' in it.path },
                { it.path.count { ch -> ch == '/' } },
                { it.path.length },
                { it.path },
            ),
        )
        if ('/' in t) {
            val key = tl.trimStart('/')
            val cands = order(bySuffix[key].orEmpty())
            val exact = cands.filter { noExt(it.path).lowercase() == key }
            return if (exact.isNotEmpty() || tl.startsWith("/")) exact else cands
        }
        val stems = order(byStem[tl].orEmpty())
        val seen = stems.map { it.id }.toSet()
        return stems + order(byAlias[tl].orEmpty()).filter { it.id !in seen }
    }

    fun resolve(target: String, source: String = ""): Page? = candidates(target, source).firstOrNull()

    companion object {
        /** src/constants.py VAULT_TOOL_FOLDERS, from GET /api/app/spec (fallback: [dev.outis.app.core.network.AppSpec.FALLBACK]). */
        val TOOL_FOLDERS: Set<String> get() = dev.outis.app.core.network.AppSpecs.current.wikiToolFolders
        val MEDIA_EXT = setOf("png", "jpg", "jpeg", "gif", "webp", "svg", "pdf", "mp3", "mp4", "canvas", "m4v", "mov", "webm", "mkv")
        val IMAGE_EXT = setOf("png", "jpg", "jpeg", "gif", "webp")
        fun noExt(p: String) = if (p.lowercase().endsWith(".md")) p.dropLast(3) else p
        fun stem(p: String) = noExt(p.substringAfterLast('/'))
        fun folderOf(p: String) = if ('/' in p) p.substringBeforeLast('/').lowercase() else ""
    }
}
