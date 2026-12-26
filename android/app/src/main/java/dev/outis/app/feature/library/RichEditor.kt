package dev.outis.app.feature.library

import android.annotation.SuppressLint
import android.os.Handler
import android.os.Looper
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.Toolbar
import dev.outis.app.core.ui.toHex
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import java.io.ByteArrayInputStream

/**
 * Handle to the rich-text editing surface: formatting commands, undo / redo, find / replace, the selection.
 * The web's rich editor is a contenteditable with a toolbar (static/js/documents/index.js rich toolbar); this is the same
 * idea on the phone: a local contenteditable page (no server page, no network) driven by a native toolbar.
 */
class RichEditorHandle {
    internal var web: WebView? = null
    /** The last selected plain text (for Comment and Writing tools). */
    @Volatile var selection: String = ""
        internal set

    fun exec(cmd: String, arg: String? = null) = js("ed.exec(${q(cmd)}, ${if (arg == null) "null" else q(arg)})")
    fun block(tag: String) = exec("formatBlock", tag)
    fun insertHtml(html: String) = exec("insertHTML", html)
    fun undo() = exec("undo")
    fun redo() = exec("redo")
    /** Replace every text match (outside tags) of [find]; answers the count through [onCount]. */
    fun replaceAll(find: String, replacement: String, matchCase: Boolean, onCount: (Int) -> Unit) {
        web?.evaluateJavascript("ed.replaceAll(${q(find)}, ${q(replacement)}, $matchCase)") { r -> onCount(r?.toIntOrNull() ?: 0) }
    }
    fun find(query: String) { web?.findAllAsync(query) }
    fun findNext(forward: Boolean) { web?.findNext(forward) }
    fun clearFind() { web?.clearMatches() }
    /** Scroll to the [index]-th heading (the outline). */
    fun scrollToHeading(index: Int) = js("ed.heading($index)")

    /** Size class suffix of [RichImageLogic.SIZES] ("auto" = none). */
    fun imageSize(size: String) = js("ed.imgClass('richtext-image-size-', ${q(if (size == "auto") "" else "richtext-image-size-$size")})")
    fun imageAlign(align: String) = js("ed.imgClass('richtext-image-align-', ${q("richtext-image-align-$align")})")
    fun imageRemove() = js("ed.imgRemove()")
    /** [payload] = [RichImageLogic.swapPayload]: src, alt and the credit caption replaced together. */
    fun imageSwap(payload: String) = js("ed.imgSwap(${q(payload)})")
    fun imageDeselect() = js("ed.imgDeselect()")

    private fun js(s: String) { web?.evaluateJavascript(s, null) }
    private fun q(s: String) = JSONObject.quote(s)
}

/** The editing page. The document HTML goes in through a sanitiser (no scripts, frames, event handlers or
 * `javascript:` links) under a nonce CSP, so a document's own markup can never run code or reach the JS bridge.
 * The page loads under a fake origin ([RichImages.DOC_BASE]) and every subresource goes through
 * `shouldInterceptRequest`: an Outis research image (`/api/research/projects/{id}/images/{name}`,  research
 * images) is fetched with the app's session through [loadImage]; everything else gets an empty answer (remote
 * images show their alt text while editing). */
@SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
@Composable
fun RichEditor(
    html: String,
    onChange: (String) -> Unit,
    handle: RichEditorHandle,
    onLink: () -> Unit,
    modifier: Modifier = Modifier,
    loadImage: (suspend (String) -> Pair<ByteArray, String>)? = null,
    research: Boolean = false,
    onImage: ((RichImageTap) -> Unit)? = null,
) {
    val images = rememberUpdatedState(loadImage)
    val imageTap = rememberUpdatedState(onImage)
    val change = rememberUpdatedState(onChange)
    val scheme = MaterialTheme.colorScheme
    val researchCss = if (research) researchDocCss(scheme, "#ed") else ""
    val page = remember(scheme, researchCss) { RichPage.build(scheme.background.toHex(), scheme.onBackground.toHex(), scheme.primary.toHex(), scheme.outline.toHex(), researchCss) }
    val main = remember { Handler(Looper.getMainLooper()) }
    Column(modifier.fillMaxSize()) {
        AndroidView(
            modifier = Modifier.weight(1f).fillMaxWidth().background(scheme.background),
            factory = { c ->
                WebView(c).apply {
                    settings.javaScriptEnabled = true
                    settings.blockNetworkLoads = false
                    settings.allowFileAccess = false
                    settings.allowContentAccess = false
                    settings.domStorageEnabled = false
                    addJavascriptInterface(object {
                        @JavascriptInterface fun input(h: String) { main.post { change.value(h) } }
                        @JavascriptInterface fun select(t: String) { handle.selection = t }
                        @JavascriptInterface fun image(j: String) { RichImageLogic.tap(j)?.let { t -> main.post { imageTap.value?.invoke(t) } } }
                    }, "OutisRich")
                    webViewClient = object : WebViewClient() {
                        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
                        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                            val path = RichImages.serverPath(request.url.toString())
                            val load = images.value
                            if (path == null || load == null) return RichImages.empty()
                            return dev.outis.app.core.ui.attemptBlocking { runBlocking { withTimeout(20_000) { load(path) } } }
                                .map { (bytes, type) -> WebResourceResponse(type.substringBefore(';').trim(), null, ByteArrayInputStream(bytes)) }
                                .getOrElse { RichImages.empty() }
                        }
                        override fun onPageFinished(view: WebView, url: String?) {
                            view.evaluateJavascript("ed.load(${JSONObject.quote(html)})", null)
                        }
                    }
                    loadDataWithBaseURL(RichImages.DOC_BASE, page, "text/html", "utf-8", null)
                    handle.web = this
                }
            },
        )
        RichToolbar(handle, onLink)
    }
    DisposableEffect(Unit) { onDispose { handle.web?.let { it.removeJavascriptInterface("OutisRich"); it.destroy() }; handle.web = null } }
}

/** Which editor subresources are Outis images. A research draft references its stored images same-origin
 * (`/api/research/projects/{id}/images/{name}`); in the editor they resolve against [DOC_BASE] and are fetched
 * from the server with the app's session. Nothing else is ever loaded. */
internal object RichImages {
    const val ORIGIN = "https://outis-doc.invalid"
    const val DOC_BASE = "$ORIGIN/"
    private val PATH = Regex("""^/api/research/projects/[A-Za-z0-9-]{1,128}/images/[0-9a-f]{32}\.(?:jpg|png|webp)$""")

    /** The server path to fetch for [url], or null (blocked). */
    fun serverPath(url: String): String? {
        val u = url.trim()
        if (!u.startsWith(DOC_BASE)) return null
        val path = "/" + u.removePrefix(DOC_BASE)
        return if (PATH.matches(path)) path else null
    }

    /**
     * The visual report page (feature/research/ResearchReport.kt): research images, the report's own script and
     * the server's Mermaid (the script loads it for draft charts, [mermaidPath]).
     */
    const val REPORT_SCRIPT = "/static/js/research/visualReport.js"
    fun reportPath(url: String): String? {
        val u = url.trim()
        if (u == DOC_BASE + REPORT_SCRIPT.removePrefix("/")) return REPORT_SCRIPT
        return mermaidPath(u)
    }

    fun empty() = WebResourceResponse("text/plain", "utf-8", ByteArrayInputStream(ByteArray(0)))

    /** A read-only research draft's charts (`<pre class="mermaid">`, src/research/synth.py `draft_html`) are
     * drawn by the server's Mermaid, the only script loaded (CSP + [mermaidPath]); the draft HTML itself is
     * sanitised on the server. */
    const val MERMAID_SCRIPT = "/static/lib/mermaid.min.js"
    fun mermaidPath(url: String): String? {
        val u = url.trim()
        if (u == DOC_BASE + MERMAID_SCRIPT.removePrefix("/")) return MERMAID_SCRIPT
        return serverPath(u)
    }

    fun hasMermaid(html: String): Boolean = html.contains("<pre class=\"mermaid\"")

    /** [html] with the CSP, the viewer's colours and the Mermaid run (nonce'd inline script). */
    fun withMermaid(html: String, bg: String, fg: String, link: String, dark: Boolean, extraCss: String = ""): String {
        val nonce = java.util.UUID.randomUUID().toString().replace("-", "")
        return """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src $ORIGIN data:; style-src 'unsafe-inline'; script-src ${DOC_BASE}${MERMAID_SCRIPT.removePrefix("/")} 'nonce-$nonce'">""" +
            "<style>body{background:$bg;color:$fg;font-family:sans-serif;padding:12px;word-wrap:break-word}a{color:$link}" +
            "img{max-width:100%}pre.mermaid{text-align:center;background:none}pre.mermaid svg{max-width:100%;height:auto}$extraCss</style>" +
            html +
            """<script src="${MERMAID_SCRIPT.removePrefix("/")}"></script>""" +
            """<script nonce="$nonce">try{mermaid.initialize({startOnLoad:false,theme:'${if (dark) "dark" else "default"}',securityLevel:'strict'});""" +
            """mermaid.run({querySelector:'pre.mermaid'}).catch(function(){});}catch(e){}</script>"""
    }
}

/** The formatting row above the keyboard (bold … table), as the web's rich toolbar groups. */
@Composable
private fun RichToolbar(h: RichEditorHandle, onLink: () -> Unit) {
    Toolbar(scroll = true, background = MaterialTheme.colorScheme.card) {
        Pill("B", onClick = { h.exec("bold") })
        Pill("I", onClick = { h.exec("italic") })
        Pill("U", onClick = { h.exec("underline") })
        Pill("S", onClick = { h.exec("strikeThrough") })
        Pill("H1", onClick = { h.block("h1") })
        Pill("H2", onClick = { h.block("h2") })
        Pill("H3", onClick = { h.block("h3") })
        Pill("Text", onClick = { h.block("p") })
        Pill("List", onClick = { h.exec("insertUnorderedList") })
        Pill("1.", onClick = { h.exec("insertOrderedList") })
        Pill("Quote", onClick = { h.block("blockquote") })
        Pill("Code", onClick = { h.block("pre") })
        Pill("Link", onClick = onLink)
        Pill("Table", onClick = { h.insertHtml(RichPage.TABLE) })
        Pill("Line", onClick = { h.exec("insertHorizontalRule") })
        Pill("Clear", onClick = { h.exec("removeFormat") })
    }
}

/** The research document look in the app theme, for the read-only viewer ([SandboxedHtml]) and the rich editor
 * ([RichPage]). Same rules as the web's `.research-doc` (static/css/17-research.css) and
 * src/research/doc_look.py `research_css`: reading measure, heading rhythm, lead / callout boxes, citation
 * superscripts, zebra tables that scroll sideways, figures, Mermaid and sources. Markup (classes):
 * src/research/doc_look.py `decorate`. */
internal object ResearchDocCss {
    /** Hex colours: fg, bg, muted, accent, line, soft, warn, ok, note (+ the 8% washes lead_bg, warn_bg, ok_bg, note_bg). */
    fun css(c: Map<String, String>, scope: String = "body"): String {
        val s = "$scope "
        return "$scope{line-height:1.7;font-size:16px;max-width:44rem;margin:0 auto}" +
            "${s}h1,${s}h2,${s}h3{line-height:1.28;color:${c["fg"]}}" +
            "${s}h1{font-size:1.7em;margin:0 0 .5em}" +
            "${s}h2{font-size:1.28em;font-weight:650;margin:1.9em 0 .6em;padding-bottom:.3em;border-bottom:1px solid ${c["line"]}}" +
            "${s}h3{font-size:1.08em;margin:1.5em 0 .4em}" +
            "${s}p{margin:.6em 0 .9em}${s}li{margin:.3em 0}${s}a{text-decoration:none}" +
            "${s}blockquote{margin:1.2em 0;padding:.2em 0 .2em 1em;border-left:3px solid ${c["accent"]};color:${c["muted"]};font-style:italic}" +
            "${s}sup.cite{font-size:.68em;line-height:0;margin-left:.1em}" +
            "${s}sup.cite a{display:inline-block;min-width:1.35em;padding:0 .25em;border-radius:99px;background:${c["lead_bg"]};color:${c["fg"]};text-align:center}" +
            "${s}.lead,${s}.callout{margin:1.3em 0 1.6em;padding:.5em 1em .3em;border:1px solid ${c["line"]};border-left:4px solid ${c["accent"]};border-radius:8px;background:${c["lead_bg"]}}" +
            "${s}.callout-uncertain{border-left-color:${c["warn"]};background:${c["warn_bg"]}}" +
            "${s}.callout-bottom-line{border-left-color:${c["ok"]};background:${c["ok_bg"]}}" +
            "${s}.callout-note{border-left-color:${c["note"]};background:${c["note_bg"]}}" +
            "${s}.lead>h2,${s}.callout>h2{margin:.3em 0 .4em;padding:0;border:0;font-size:.78em;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:${c["accent"]}}" +
            "${s}.callout-uncertain>h2{color:${c["warn"]}}${s}.callout-bottom-line>h2{color:${c["ok"]}}${s}.callout-note>h2{color:${c["note"]}}" +
            "${s}.lead ul,${s}.callout ul{padding-left:1.3em}" +
            "${s}.table-wrap{margin:1.2em 0;overflow-x:auto;border:1px solid ${c["line"]};border-radius:8px}" +
            "${s}.table-wrap>table{margin:0;width:100%;min-width:max-content;border-collapse:collapse;font-size:.9em;line-height:1.5}" +
            "${s}.table-wrap th,${s}.table-wrap td{border:0;border-bottom:1px solid ${c["line"]};padding:7px 10px;text-align:left;vertical-align:top;max-width:18rem}" +
            "${s}.table-wrap th{background:${c["soft"]};white-space:nowrap;font-size:.86em;border-bottom-width:2px}" +
            "${s}.table-wrap tbody tr:nth-child(even) td{background:${c["lead_bg"]}}" +
            "${s}.table-wrap tbody tr:last-child td{border-bottom:0}" +
            "${s}figure{margin:1.4em 0}${s}figure img{display:block;width:100%;max-width:100%;height:auto;max-height:30rem;object-fit:contain;border-radius:8px;border:1px solid ${c["line"]}}" +
            // Charts are stored PNGs (src/research/charts.py): never cropped or stretched (17-research.css
            // img.richtext-image).
            "${s}img.richtext-image{max-width:100%;height:auto;object-fit:contain}" +
            "${s}figcaption,${s}.richtext-image-caption{margin-top:.45em;color:${c["muted"]};font-size:.82em;text-align:center}" +
            "${s}pre.mermaid{margin:1.3em 0;padding:12px;border:1px solid ${c["line"]};border-radius:8px;background:${c["soft"]};text-align:center;overflow-x:auto}" +
            "${s}pre.mermaid svg{max-width:100%;height:auto}" +
            "${s}.sources{padding-left:1.6em;font-size:.86em;line-height:1.55;color:${c["muted"]}}${s}.sources li{margin:.45em 0}${s}.sources a{color:${c["fg"]}}" +
            "${s}.card{margin:1.4em 0;padding:.75em 1.1em;border:1px solid ${c["line"]};border-radius:8px;background:${c["soft"]}}" +
            "${s}.card p{margin:.3em 0}${s}.card ul{margin:.3em 0}" +
            "${s}.card-title{margin:0 0 .45em;font-size:.78em;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:${c["muted"]}}" +
            "${s}.card-cols{display:flex;flex-wrap:wrap;gap:.75em 1.5em}${s}.stat{flex:1 1 9em;min-width:0}${s}.card-col{flex:1 1 12em;min-width:0}${s}.card-col ul{padding-left:1.2em}" +
            "${s}.stat-value{margin:0;font-size:2em;font-weight:700;line-height:1.1;color:${c["fg"]}}" +
            "${s}.stat-label{margin:.2em 0 0;font-size:.86em;line-height:1.4;color:${c["muted"]}}" +
            "${s}.card-term{margin:0 0 .25em;font-weight:700;font-size:1.05em;color:${c["fg"]}}${s}.card-col-title{margin:0 0 .3em;font-weight:700;color:${c["fg"]}}" +
            "${s}.card-quote{padding:.25em 0 .25em 1.25em;border:0;border-left:3px solid ${c["accent"]};border-radius:0;background:transparent}" +
            "${s}.card-quote blockquote{margin:0;padding:0;border:0;font-size:1.12em;line-height:1.5;color:${c["fg"]}}" +
            "${s}.quote-by{margin:.45em 0 0;font-size:.84em;color:${c["muted"]}}" +
            "${s}.card-note{border-left:4px solid ${c["muted"]}}" +
            // bottom_line / uncertain carry `card card-callout callout callout-*` (src/research/cards.py:269): the
            // .card rules come after .callout, so the card box wins and .card.callout-* sets the bar.
            "${s}.card.callout-bottom-line{border-left:4px solid ${c["ok"]};background:${c["ok_bg"]}}${s}.callout-bottom-line .card-title{color:${c["ok"]}}" +
            "${s}.card.callout-uncertain{border-left:4px solid ${c["warn"]};background:${c["warn_bg"]}}${s}.callout-uncertain .card-title{color:${c["warn"]}}" +
            "${s}.card-timeline ul{list-style:none;margin:.3em 0 .1em .3em;padding:0 0 0 1em;border-left:2px solid ${c["line"]}}" +
            "${s}.card-timeline li{position:relative;margin:.5em 0}" +
            "${s}.card-timeline li:before{content:'';position:absolute;left:-1.42em;top:.55em;width:.55em;height:.55em;border-radius:50%;background:${c["accent"]}}" +
            "${s}.card-timeline li>strong:first-child{margin-right:.35em;color:${c["accent"]}}" +
            "${s}.card-takeaways ul,${s}.card-facts ul{list-style:none;padding-left:0}" +
            "${s}.card-takeaways li{position:relative;padding-left:1.5em;margin:.4em 0}" +
            "${s}.card-takeaways li:before{content:'';position:absolute;left:.3em;top:.35em;width:.32em;height:.62em;border:solid ${c["ok"]};border-width:0 2px 2px 0;transform:rotate(45deg)}" +
            "${s}.card-facts li{margin:0;padding:.35em 0;border-bottom:1px solid ${c["line"]}}${s}.card-facts li:last-child{border-bottom:0}" +
            "${s}.card-facts li>strong:first-child{margin-right:.25em}"
    }
}

/** [ResearchDocCss] in the current Material theme (washes mixed over the background, no CSS color-mix needed). */
internal fun researchDocCss(scheme: androidx.compose.material3.ColorScheme, scope: String = "body"): String {
    val bg = scheme.background
    fun wash(c: androidx.compose.ui.graphics.Color, t: Float) = androidx.compose.ui.graphics.lerp(bg, c, t).toHex()
    val note = androidx.compose.ui.graphics.Color(0xFF3B82F6)
    return ResearchDocCss.css(mapOf(
        "fg" to scheme.onBackground.toHex(), "bg" to bg.toHex(), "muted" to scheme.muted.toHex(),
        "accent" to scheme.primary.toHex(), "line" to scheme.divider.toHex(), "soft" to scheme.card.toHex(),
        "warn" to scheme.warn.toHex(), "ok" to scheme.success.toHex(), "note" to note.toHex(),
        "lead_bg" to wash(scheme.primary, 0.08f), "warn_bg" to wash(scheme.warn, 0.09f),
        "ok_bg" to wash(scheme.success, 0.08f), "note_bg" to wash(note, 0.09f),
    ), scope)
}

/** The local page: sanitiser, commands, input bridge (pure string, kept small). */
internal object RichPage {
    const val TABLE = "<table><tbody><tr><td>&nbsp;</td><td>&nbsp;</td></tr><tr><td>&nbsp;</td><td>&nbsp;</td></tr></tbody></table><p></p>"

    fun build(bg: String, fg: String, accent: String, border: String, researchCss: String = ""): String {
        val nonce = java.util.UUID.randomUUID().toString().replace("-", "")
        return """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: ${RichImages.ORIGIN}; style-src 'unsafe-inline'; script-src 'nonce-$nonce'">
<style>
html,body{margin:0;background:$bg;color:$fg;font-family:sans-serif;font-size:16px;line-height:1.5}
#ed{min-height:100vh;padding:12px 16px 40vh;outline:none;word-wrap:break-word}
a{color:$accent} img{max-width:100%} blockquote{border-left:3px solid $border;margin:0;padding-left:12px}
pre{white-space:pre-wrap;border:1px solid $border;padding:8px;border-radius:6px}
table{border-collapse:collapse} td,th{border:1px solid $border;padding:4px 8px;min-width:40px}
img[data-ed-sel]{outline:2px solid $accent;outline-offset:2px}
img.richtext-image{display:block;height:auto;margin:1em 0} figure.richtext-image{margin:1em 0}
img.richtext-image-size-100{width:100%} img.richtext-image-size-60{width:60%} img.richtext-image-size-35{width:35%}
img[class*="richtext-image-align-"]{display:block}
img.richtext-image-align-left{margin-left:0;margin-right:auto} img.richtext-image-align-center{margin-left:auto;margin-right:auto} img.richtext-image-align-right{margin-left:auto;margin-right:0}
.richtext-image-caption{margin-top:.45em;font-size:.84em;text-align:center;opacity:.8}
$researchCss
</style></head><body><div id="ed" contenteditable="true"></div>
<script nonce="$nonce">
(function(){
var el=document.getElementById('ed'),t=null;
var BAD=/^(script|iframe|object|embed|frame|frameset|link|meta|base|form|style)$/i;
function clean(node){
  var kids=Array.prototype.slice.call(node.childNodes);
  kids.forEach(function(k){
    if(k.nodeType===1){
      if(BAD.test(k.tagName)){k.remove();return;}
      Array.prototype.slice.call(k.attributes).forEach(function(a){
        var n=a.name.toLowerCase(),v=(a.value||'').trim().toLowerCase();
        if(n.indexOf('on')===0||((n==='href'||n==='src'||n==='xlink:href'||n==='action')&&v.indexOf('javascript:')===0))k.removeAttribute(a.name);
      });
      clean(k);
    }else if(k.nodeType===8){k.remove();}
  });
}
function emit(){clearTimeout(t);t=setTimeout(function(){OutisRich.input(el.innerHTML.replace(/ data-ed-sel=""/g,''));},250);}
var sel=null;
function unsel(){if(sel)sel.removeAttribute('data-ed-sel');sel=null;}
function mark(i){unsel();sel=i;i.setAttribute('data-ed-sel','');}
function figOf(i){var f=i.closest('figure.richtext-image');return f&&el.contains(f)?f:null;}
function put(target,repl){
  [repl].concat(Array.prototype.slice.call(repl.querySelectorAll('[data-ed-sel]'))).forEach(function(n){n.removeAttribute('data-ed-sel');});
  var tok='t'+Date.now(),img=repl.tagName==='IMG'?repl:repl.querySelector('img');if(img)img.setAttribute('data-ed-tok',tok);
  el.focus();var r=document.createRange();r.selectNode(target);var s=window.getSelection();s.removeAllRanges();s.addRange(r);
  document.execCommand('insertHTML',false,repl.outerHTML);
  var n=el.querySelector('[data-ed-tok="'+tok+'"]');sel=null;if(n){n.removeAttribute('data-ed-tok');mark(n);}
  emit();}
function withImg(newImg){var f=figOf(sel),target=f||sel,repl=newImg;if(f){repl=f.cloneNode(true);var ci=repl.querySelector('img');if(ci)ci.replaceWith(newImg);else repl.prepend(newImg);}put(target,repl);}
window.ed={
  load:function(h){var d=new DOMParser().parseFromString('<body>'+h+'</body>','text/html');clean(d.body);el.innerHTML=d.body.innerHTML;},
  exec:function(c,a){el.focus();
    if(c==='createLink'&&(!a||/^\s*javascript:/i.test(a)))return;
    if(c==='insertHTML'){var d=new DOMParser().parseFromString('<body>'+a+'</body>','text/html');clean(d.body);document.execCommand('insertHTML',false,d.body.innerHTML);}
    else document.execCommand(c,false,a);
    emit();},
  replaceAll:function(f,r,mc){if(!f)return 0;var n=0,w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT),nodes=[];
    while(w.nextNode())nodes.push(w.currentNode);
    var esc=f.replace(/[.*+?^${'$'}{}()|[\]\\]/g,'\\$&'),re=new RegExp(esc,mc?'g':'gi');
    nodes.forEach(function(x){var s=x.nodeValue,m=s.match(re);if(m){n+=m.length;x.nodeValue=s.replace(re,function(){return r;});}});
    if(n)emit();return n;},
  heading:function(i){var hs=el.querySelectorAll('h1,h2,h3,h4,h5,h6');if(hs[i])hs[i].scrollIntoView({block:'start'});},
  imgClass:function(prefix,cls){if(!sel||!sel.isConnected)return;var c=sel.cloneNode(true);
    Array.prototype.slice.call(c.classList).forEach(function(n){if(n.indexOf(prefix)===0)c.classList.remove(n);});
    if(cls)c.classList.add(cls);withImg(c);},
  imgRemove:function(){if(!sel||!sel.isConnected)return;el.focus();var r=document.createRange();r.selectNode(sel);var s=window.getSelection();s.removeAllRanges();s.addRange(r);
    document.execCommand('delete');sel=null;emit();},
  imgDeselect:function(){unsel();},
  imgSwap:function(j){if(!sel||!sel.isConnected)return;var o=JSON.parse(j),ni=sel.cloneNode(true);
    ni.setAttribute('src',o.src);ni.alt=o.alt||'';
    var f=figOf(sel),fig=f?f.cloneNode(true):document.createElement('figure');fig.classList.add('richtext-image');
    var ci=fig.querySelector('img');if(ci)ci.replaceWith(ni);else fig.prepend(ni);
    Array.prototype.slice.call(fig.children).forEach(function(c){if(c.tagName==='FIGCAPTION'||c.classList.contains('richtext-image-caption'))c.remove();});
    if(o.caption||o.page){var cap=document.createElement('div');cap.className='richtext-image-caption';cap.setAttribute('role','note');
      cap.setAttribute('aria-label','Image caption');cap.setAttribute('contenteditable','false');
      if(o.caption)cap.append(document.createTextNode(o.caption));
      if(o.page&&/^https?:\/\//i.test(o.page)){var a=document.createElement('a');a.href=o.page;a.textContent=o.host||o.page;
        if(o.caption)cap.append(document.createTextNode(' ('),a,document.createTextNode(')'));else cap.append(a);}
      fig.appendChild(cap);}
    put(f||sel,fig);}
};
el.addEventListener('click',function(e){var i=e.target;
  if(i&&i.tagName==='IMG'&&el.contains(i)){mark(i);OutisRich.image(JSON.stringify({src:i.getAttribute('src')||'',alt:i.getAttribute('alt')||'',cls:i.getAttribute('class')||''}));}
  else unsel();});
el.addEventListener('input',emit);
document.addEventListener('selectionchange',function(){var s=window.getSelection();OutisRich.select(s?s.toString():'');});
})();
</script></body></html>"""
    }
}
