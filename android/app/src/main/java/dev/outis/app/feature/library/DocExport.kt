package dev.outis.app.feature.library

import android.content.Context
import android.print.PrintAttributes
import android.print.PrintManager
import android.webkit.WebView
import android.webkit.WebViewClient
import dev.outis.app.core.network.OutisApi
import io.ktor.client.statement.bodyAsChannel
import io.ktor.utils.io.jvm.javaio.copyTo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonElement
import org.intellij.markdown.flavours.gfm.GFMFlavourDescriptor
import org.intellij.markdown.html.HtmlGenerator
import org.intellij.markdown.parser.MarkdownParser
import java.io.File

/** Format conversions and file exports of a document (documents/index.js export menu, around 15895-15985). */
object DocExport {
    private val UPLOAD_MARKER = Regex("""^\s*<!--\s*(?:pdf|pdf_form|docx)_source\s+upload_id="[^"]+"[^>]*-->\s*""", RegexOption.IGNORE_CASE)

    /** The document's text without the hidden original-file pointer (documents/index.js:16886 exportAsDocx). */
    fun withoutMarker(content: String): String = content.replace(UPLOAD_MARKER, "")

    /** Markdown -> HTML (GFM), for HTML export, Word / PDF rendering and Convert to Rich Text. */
    fun markdownToHtml(md: String): String {
        val flavour = GFMFlavourDescriptor()
        val tree = MarkdownParser(flavour).buildMarkdownTreeFromString(md)
        return HtmlGenerator(md, tree, flavour).generateHtml().removePrefix("<body>").removeSuffix("</body>")
    }

    /**
     * The HTML a PDF / Word / print render uses for [d] (documents/index.js `_renderedHtmlForPdf`): rich text as
     * stored, or rendered as Markdown when it holds no tags; Markdown rendered; plain text (`text`, `email`)
     * and code as `<pre>`. The server sanitises it either way (src/documents/docx_export.py, print-pdf).
     */
    fun bodyHtml(d: Doc, liveContent: String = d.content): String {
        val lang = d.language?.lowercase().orEmpty()
        return when {
            DocKinds.isHtml(lang) -> if (liveContent.isBlank() || TAG.containsMatchIn(liveContent)) liveContent else markdownToHtml(liveContent)
            lang.isEmpty() || lang == "markdown" || lang == "md" -> markdownToHtml(withoutMarker(liveContent))
            else -> "<pre>" + escape(withoutMarker(liveContent)) + "</pre>"
        }
    }

    /** documents/index.js `_richTextContentToHtml`: rich content with any tag is HTML, otherwise Markdown. */
    private val TAG = Regex("""</?[a-z][^>]*>""", RegexOption.IGNORE_CASE)

    fun escape(s: String) = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    /** A full standalone page around [body] (Export HTML, print). */
    fun page(title: String, body: String): String =
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>${escape(title)}</title>" +
            "<style>body{font-family:sans-serif;max-width:820px;margin:24px auto;padding:0 16px;line-height:1.5}" +
            "img{max-width:100%}pre{white-space:pre-wrap}table{border-collapse:collapse}td,th{border:1px solid #999;padding:4px 8px}</style>" +
            "</head><body>$body</body></html>"

    /** Rich text (HTML) -> Markdown, the common blocks (Export Markdown (.md) of a rich document, documents/index.js exportRichAsMarkdown). */
    fun htmlToMarkdown(html: String): String {
        var s = html.replace(Regex("""\r?\n"""), " ")
        fun rep(re: String, f: (MatchResult) -> String) { s = Regex(re, setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).replace(s, f) }
        rep("""<pre[^>]*>(.*?)</pre>""") { "\n\n```\n" + DocText.stripTags(it.groupValues[1].replace(Regex("(?i)<br\\s*/?>"), "\n")) + "\n```\n\n" }
        for (n in 1..6) rep("""<h$n[^>]*>(.*?)</h$n>""") { "\n\n" + "#".repeat(n) + " " + it.groupValues[1].trim() + "\n\n" }
        rep("""<(strong|b)\b[^>]*>(.*?)</\1>""") { "**" + it.groupValues[2] + "**" }
        rep("""<(em|i)\b[^>]*>(.*?)</\1>""") { "_" + it.groupValues[2] + "_" }
        rep("""<(s|strike|del)\b[^>]*>(.*?)</\1>""") { "~~" + it.groupValues[2] + "~~" }
        rep("""<code[^>]*>(.*?)</code>""") { "`" + it.groupValues[1] + "`" }
        rep("""<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>""") { "[" + it.groupValues[2] + "](" + it.groupValues[1] + ")" }
        rep("""<img\b[^>]*src="([^"]*)"[^>]*?(?:alt="([^"]*)")?[^>]*>""") { "![" + it.groupValues[2] + "](" + it.groupValues[1] + ")" }
        rep("""<blockquote[^>]*>(.*?)</blockquote>""") { "\n\n> " + DocText.stripTags(it.groupValues[1]).trim() + "\n\n" }
        rep("""<ol[^>]*>(.*?)</ol>""") { m ->
            var i = 0
            "\n\n" + Regex("(?is)<li[^>]*>(.*?)</li>").findAll(m.groupValues[1]).joinToString("\n") { "${++i}. " + it.groupValues[1].trim() } + "\n\n"
        }
        rep("""<ul[^>]*>(.*?)</ul>""") { m ->
            "\n\n" + Regex("(?is)<li[^>]*>(.*?)</li>").findAll(m.groupValues[1]).joinToString("\n") { "- " + it.groupValues[1].trim() } + "\n\n"
        }
        rep("""<tr[^>]*>(.*?)</tr>""") { m ->
            "| " + Regex("(?is)<t[hd][^>]*>(.*?)</t[hd]>").findAll(m.groupValues[1]).joinToString(" | ") { DocText.stripTags(it.groupValues[1]).trim() } + " |\n"
        }
        rep("""<hr[^>]*>""") { "\n\n---\n\n" }
        rep("""<br\s*/?>""") { "  \n" }
        rep("""</p>|</div>""") { "\n\n" }
        s = DocText.stripTags(s)
        return s.lines().joinToString("\n") { it.trimEnd() }.replace(Regex("\n{3,}"), "\n\n").trim() + "\n"
    }

    /** Writes [text] to `cache/share/<name>`. */
    suspend fun cacheText(context: Context, name: String, text: String): File = withContext(Dispatchers.IO) {
        File(File(context.cacheDir, "share").apply { mkdirs() }, dev.outis.app.feature.workspace.ui.cacheName(name)).apply { writeText(text) }
    }

    /** A JSON POST whose answer is a file (print-pdf, export-docx, export-zip), saved to `cache/share/<name>`. */
    suspend fun postToCache(context: Context, api: OutisApi, path: String, body: JsonElement, name: String): File {
        val file = File(File(context.cacheDir, "share").apply { mkdirs() }, dev.outis.app.feature.workspace.ui.cacheName(name))
        val resp = api.send(io.ktor.http.HttpMethod.Post, path, body, timeoutMs = 180_000)
        withContext(Dispatchers.IO) { file.outputStream().use { out -> resp.bodyAsChannel().copyTo(out) } }
        return file
    }

    fun baseName(title: String) = title.trim().ifBlank { "document" }.replace('/', '_')

    /** Print / save PDF with the Android print framework (documents/index.js exportAsPdf uses window.print). */
    fun print(context: Context, title: String, html: String) {
        val wv = WebView(context)
        wv.settings.javaScriptEnabled = false
        wv.settings.blockNetworkLoads = true
        wv.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String?) {
                val pm = context.getSystemService(Context.PRINT_SERVICE) as PrintManager
                pm.print(baseName(title), view.createPrintDocumentAdapter(baseName(title)), PrintAttributes.Builder().build())
            }
        }
        wv.loadDataWithBaseURL(null, page(title, html), "text/html", "utf-8", null)
    }

    /** Page sizes and margins of Download PDF… (app spec `documents`: DOC_PDF_PAGE_SIZES, DOC_PDF_MARGIN_MM_RANGE). */
    val PAGE_SIZES: List<String> get() = dev.outis.app.core.network.AppSpecs.current.pdfPageSizes
    val MARGINS: List<Int> get() = margins(dev.outis.app.core.network.AppSpecs.current.pdfMarginMm)
    val DEFAULT_MARGIN: Int get() = dev.outis.app.core.network.AppSpecs.current.pdfMarginMm.third

    /** Margin choices across the served range (min, max, default): 5 mm steps, plus both ends and the default. */
    fun margins(range: Triple<Int, Int, Int>): List<Int> {
        val (lo, hi, d) = range
        if (hi < lo) return listOf(d)
        val steps = ((lo + 4) / 5 * 5..hi step 5).toList()
        return (steps + lo + hi + d).filter { it in lo..hi }.distinct().sorted()
    }
}
