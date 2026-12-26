package dev.outis.app.feature.chat.render

import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.GhostButton
import android.annotation.SuppressLint
import android.webkit.JavascriptInterface
import android.webkit.WebView
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.border
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.codeBg
import dev.outis.app.openInBrowser

/** KaTeX and Mermaid are served by the Outis server under /static/lib (auth-exempt, app.py:335). */
private const val KATEX_JS = "/static/lib/katex/katex.min.js"
private const val KATEX_CSS = "/static/lib/katex/katex.min.css"
private const val MERMAID_JS = "/static/lib/mermaid.min.js"

private fun hex(c: androidx.compose.ui.graphics.Color): String = String.format("#%06X", 0xFFFFFF and c.toArgb())

private fun jsString(s: String): String = buildString {
    append('"')
    s.forEach { ch ->
        when (ch) {
            '\\' -> append("\\\\")
            '"' -> append("\\\"")
            '\n' -> append("\\n")
            '\r' -> Unit
            '<' -> append("\\u003c")
            ' ' -> append("\\u2028")
            ' ' -> append("\\u2029")
            else -> append(ch)
        }
    }
    append('"')
}

/** The bridge reports to whichever block the (reused) WebView shows now. */
private class HeightBridge {
    @Volatile var onHeight: (Int) -> Unit = {}

    @JavascriptInterface
    fun height(px: Int) = onHeight(px)
}

/** A math WebView with its own bridge, so a reused view reports to the block it shows now. */
@SuppressLint("SetJavaScriptEnabled", "ViewConstructor")
private class MathWebView(ctx: android.content.Context) : WebView(ctx) {
    val bridge = HeightBridge()
    var shown: String? = null

    init {
        setBackgroundColor(0)
        settings.javaScriptEnabled = true
        isVerticalScrollBarEnabled = false
        addJavascriptInterface(bridge, "OutisBridge")
    }
}

/** Typeset heights by (tex, colour): a block scrolled back into view gets its size at once. */
private object MathHeights {
    private val cache = object : LinkedHashMap<String, Int>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Int>?) = size > 256
    }
    @Synchronized fun get(k: String): Int? = cache[k]
    @Synchronized fun put(k: String, v: Int) { cache[k] = v }
}

/**
 * One display-math block, typeset by KaTeX in a small WebView sized to its content. In the chat's
 * LazyColumn the WebView is reused for the next math block ([AndroidView] onReset) and destroyed when
 * the list drops it (onRelease), so scrolling does not leak one WebView per block.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun MathBlock(tex: String) {
    val base = LocalChatEnv.current.baseUrl
    if (base == null) {
        MathFallback(tex, null)
        return
    }
    val fg = hex(MaterialTheme.colorScheme.onBackground)
    val key = "$fg|$tex"
    var heightCss by remember(key) { mutableIntStateOf(MathHeights.get(key) ?: 0) }
    var failed by remember(key) { mutableStateOf(false) }
    if (failed) {
        MathFallback(tex, base)
        return
    }
    val html = """
        <!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
        <link rel="stylesheet" href="$KATEX_CSS">
        <style>html,body{margin:0;padding:0;background:transparent;color:$fg;overflow-x:auto;overflow-y:hidden}
        #m{padding:4px 0}</style></head><body><div id="m"></div>
        <script src="$KATEX_JS"></script>
        <script>
          try { katex.render(${jsString(tex)}, document.getElementById('m'), {displayMode:true, throwOnError:false}); }
          catch(e) { OutisBridge.height(-1); }
          function report(){ OutisBridge.height(Math.ceil(document.getElementById('m').getBoundingClientRect().height)); }
          window.onload = report; setTimeout(report, 300);
        </script></body></html>
    """.trimIndent()
    AndroidView(
        factory = { ctx -> MathWebView(ctx) },
        update = { view ->
            view.bridge.onHeight = { px ->
                view.post {
                    if (px < 0) failed = true
                    else if (px > 0) { heightCss = px; MathHeights.put(key, px) }
                }
            }
            if (view.shown != key) {
                view.shown = key
                view.loadDataWithBaseURL(base, html, "text/html", "utf-8", null)
            }
        },
        onReset = { view -> view.shown = null; view.bridge.onHeight = {} },
        onRelease = { view -> view.stopLoading(); view.destroy() },
        modifier = Modifier.fillMaxWidth().height(if (heightCss > 0) heightCss.dp else 48.dp),
    )
}

@Composable
private fun MathFallback(tex: String, base: String?) {
    val ctx = LocalContext.current
    Column(
        Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, RoundedCornerShape(6.dp)).padding(8.dp),
    ) {
        Text(
            tex,
            style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
            modifier = Modifier.horizontalScroll(rememberScrollState()),
        )
        if (base != null) {
            GhostButton("Open in web", onClick = { openInBrowser(ctx, base) }, small = true)
        }
    }
}

/**
 * A Mermaid fence, drawn inline like the web (ui/widgets/markdown.js:1380) in a WebView sized to the diagram; tap the
 * header's expand button for a zoomable full-screen view.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun MermaidBlock(source: String) {
    val base = LocalChatEnv.current.baseUrl
    var open by remember { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    val bg = hex(c.surfaceVariant)
    val fg = hex(c.onBackground)
    val key = "$fg|$source"
    var heightCss by remember(key) { mutableIntStateOf(MathHeights.get("mm|$key") ?: 0) }
    Column(
        Modifier.fillMaxWidth().clip(dev.outis.app.core.ui.OutisShapes.control)
            .border(dev.outis.app.core.ui.Borders.width, c.outline, dev.outis.app.core.ui.OutisShapes.control),
    ) {
        Row(Modifier.fillMaxWidth().padding(start = dev.outis.app.core.ui.Space.md), verticalAlignment = Alignment.CenterVertically) {
            Text("DIAGRAM", style = dev.outis.app.core.ui.OutisText.badge, color = c.onSurfaceVariant, modifier = Modifier.weight(1f))
            dev.outis.app.core.ui.components.OutisIconButton(dev.outis.app.core.ui.OutisIcons.OpenExternal, "View diagram full screen", onClick = { open = true }, size = dev.outis.app.core.ui.Dimens.controlSmall, tint = c.onSurfaceVariant)
        }
        if (base == null) {
            Text(source, Modifier.padding(dev.outis.app.core.ui.Space.sm), style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode))
        } else {
            val html = """
                <!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
                <style>html,body{margin:0;padding:0;background:$bg;color:$fg;font-family:monospace;overflow:hidden}
                #d{padding:8px;display:flex;justify-content:center}#d svg{max-width:100%;height:auto}</style></head>
                <body><pre class="mermaid" id="d"></pre>
                <script src="$MERMAID_JS"></script>
                <script>
                  function report(){ OutisBridge.height(Math.ceil(document.body.getBoundingClientRect().height)); }
                  document.getElementById('d').textContent = ${jsString(source)};
                  mermaid.initialize({startOnLoad:false, theme:'dark', securityLevel:'strict'});
                  mermaid.run({nodes:[document.getElementById('d')]}).then(report).catch(function(e){
                    document.body.insertAdjacentText('beforeend', 'Could not draw this diagram: ' + e); report();
                  });
                  setTimeout(report, 800);
                </script></body></html>
            """.trimIndent()
            AndroidView(
                factory = { ctx -> MathWebView(ctx) },
                update = { view ->
                    view.bridge.onHeight = { px -> view.post { if (px > 0) { heightCss = px; MathHeights.put("mm|$key", px) } } }
                    if (view.shown != key) {
                        view.shown = key
                        view.loadDataWithBaseURL(base, html, "text/html", "utf-8", null)
                    }
                },
                onReset = { view -> view.shown = null; view.bridge.onHeight = {} },
                onRelease = { view -> view.stopLoading(); view.destroy() },
                modifier = Modifier.fillMaxWidth().height(if (heightCss > 0) minOf(heightCss, 900).dp else 120.dp),
            )
        }
    }
    if (open) MermaidDialog(source) { open = false }
}

/**
 * An SVG "Visual explanation" (fenced ```svg or raw `<svg>`, ui/widgets/markdown.js:886): a WebView with scripts off and a
 * CSP that blocks every load, so the figure cannot fetch or run anything.
 */
@Composable
fun SvgBlock(svg: String) {
    val c = MaterialTheme.colorScheme
    val bg = hex(c.background)
    val fg = hex(c.onBackground)
    val ratio = remember(svg) { SvgParts.ratio(svg) }
    val title = remember(svg) { SvgParts.title(svg) }
    val csp = "default-src 'none'; img-src 'none'; media-src 'none'; font-src 'none'; style-src 'unsafe-inline'"
    val html = "<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">" +
        "<meta http-equiv=\"Content-Security-Policy\" content=\"$csp\"><style>:root{--bg:$bg;--fg:$fg}html,body{margin:0;height:100%;background:$bg;color:$fg;overflow:hidden}" +
        "body{display:grid;place-items:center}svg{display:block;width:100%;height:100%;max-width:100%}</style></head><body>${SvgParts.clean(svg)}</body></html>"
    Column(Modifier.fillMaxWidth().semantics { contentDescription = title }) {
        AndroidView(
            factory = { ctx -> WebView(ctx).apply { setBackgroundColor(0); settings.javaScriptEnabled = false; settings.allowFileAccess = false; isVerticalScrollBarEnabled = false } },
            update = { v -> if (v.tag != html) { v.tag = html; v.loadDataWithBaseURL(null, html, "text/html", "utf-8", null) } },
            onRelease = { it.stopLoading(); it.destroy() },
            modifier = Modifier.fillMaxWidth().aspectRatio(ratio).clip(dev.outis.app.core.ui.OutisShapes.control),
        )
        Text(title, style = dev.outis.app.core.ui.OutisText.meta, color = c.onSurfaceVariant, modifier = Modifier.padding(top = dev.outis.app.core.ui.Space.xs))
    }
}

/** SVG helpers (ui/widgets/markdown.js:850-890): title, aspect ratio from viewBox / width-height, scripts and handlers removed. */
object SvgParts {
    fun title(svg: String): String = Regex("<title(?:\\s[^<>]*)?>([^<>]*)</title\\s*>", RegexOption.IGNORE_CASE).find(svg)?.groupValues?.get(1)?.trim()?.ifEmpty { null } ?: "Visual explanation"

    fun ratio(svg: String): Float {
        val vb = Regex("viewBox\\s*=\\s*[\"']\\s*[-\\d.]+[\\s,]+[-\\d.]+[\\s,]+([\\d.]+)[\\s,]+([\\d.]+)", RegexOption.IGNORE_CASE).find(svg)
        val (w, h) = vb?.let { it.groupValues[1].toFloatOrNull() to it.groupValues[2].toFloatOrNull() }
            ?: (Regex("\\swidth\\s*=\\s*[\"']([\\d.]+)").find(svg)?.groupValues?.get(1)?.toFloatOrNull() to Regex("\\sheight\\s*=\\s*[\"']([\\d.]+)").find(svg)?.groupValues?.get(1)?.toFloatOrNull())
        return if (w != null && h != null && w > 0 && h > 0) (w / h).coerceIn(0.4f, 3f) else 16f / 9f
    }

    fun clean(svg: String): String = svg
        .replace(Regex("<script[\\s\\S]*?</script\\s*>", RegexOption.IGNORE_CASE), "")
        .replace(Regex("\\son[a-z]+\\s*=\\s*(\"[^\"]*\"|'[^']*')", RegexOption.IGNORE_CASE), "")
        .replace(Regex("<foreignObject[\\s\\S]*?</foreignObject\\s*>", RegexOption.IGNORE_CASE), "")
}

/** The result of a code Run. */
data class RunResult(val text: String, val error: Boolean, val exit: Int? = null)

/**
 * Runs JavaScript in a throw-away WebView with no server origin, collecting console output (chat/codeRunner.js:255
 * runJavaScript ran it in a sandboxed iframe). Ends after [timeoutMs].
 */
@SuppressLint("SetJavaScriptEnabled")
suspend fun runJavaScript(ctx: android.content.Context, code: String, timeoutMs: Long = 10_000): RunResult =
    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) {
        val done = kotlinx.coroutines.CompletableDeferred<RunResult>()
        val out = StringBuilder()
        val view = WebView(ctx)
        val bridge = object {
            @JavascriptInterface fun log(s: String) { synchronized(out) { out.append(s).append('\n') } }
            @JavascriptInterface fun end(err: String?) {
                val text = synchronized(out) { out.toString().trimEnd() }
                done.complete(if (err != null) RunResult((if (text.isNotEmpty()) "$text\n" else "") + err, true) else RunResult(text.ifEmpty { "(no output)" }, false))
            }
        }
        view.settings.javaScriptEnabled = true
        view.addJavascriptInterface(bridge, "OutisRun")
        val html = "<!doctype html><html><body><script>" +
            "(function(){function f(a){return Array.prototype.map.call(a,function(x){try{return typeof x==='string'?x:JSON.stringify(x)}catch(e){return String(x)}}).join(' ')}" +
            "console.log=function(){OutisRun.log(f(arguments))};console.info=console.log;console.warn=console.log;console.error=function(){OutisRun.log(f(arguments))};" +
            "try{var r=(0,eval)(${jsString(code)});if(r!==undefined)OutisRun.log(f([r]));OutisRun.end(null)}catch(e){OutisRun.end(String(e))}})();" +
            "</script></body></html>"
        view.loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
        val r = kotlinx.coroutines.withTimeoutOrNull(timeoutMs) { done.await() } ?: RunResult(synchronized(out) { out.toString().trimEnd() } + "\nStopped after ${timeoutMs / 1000} s.", true)
        view.stopLoading()
        view.destroy()
        r
    }

/** HTML code's Run: a full-screen preview window (chat/codeRunner.js:367 runHTML opened a popup), no server origin. */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun HtmlPreviewDialog(code: String, onClose: () -> Unit) {
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize()) {
                OutisTopBar("HTML preview", onBack = onClose)
                AndroidView(
                    factory = { ctx ->
                        WebView(ctx).apply {
                            settings.javaScriptEnabled = true
                            settings.allowFileAccess = false
                            settings.builtInZoomControls = true
                            settings.displayZoomControls = false
                            loadDataWithBaseURL(null, code, "text/html", "utf-8", null)
                        }
                    },
                    onRelease = { it.stopLoading(); it.destroy() },
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun MermaidDialog(source: String, onClose: () -> Unit) {
    val base = LocalChatEnv.current.baseUrl
    val bg = hex(MaterialTheme.colorScheme.background)
    val fg = hex(MaterialTheme.colorScheme.onBackground)
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                    OutisIconButton(OutisIcons.Back, "Close", onClick = onClose)
                    Text("Diagram", style = MaterialTheme.typography.titleMedium)
                }
                if (base == null) {
                    Text(source, Modifier.padding(16.dp), style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode))
                } else {
                    val html = """
                        <!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=5">
                        <style>body{margin:0;padding:12px;background:$bg;color:$fg;font-family:monospace}</style></head>
                        <body><pre class="mermaid" id="d"></pre>
                        <script src="$MERMAID_JS"></script>
                        <script>
                          document.getElementById('d').textContent = ${jsString(source)};
                          mermaid.initialize({startOnLoad:false, theme:'dark', securityLevel:'strict'});
                          mermaid.run({nodes:[document.getElementById('d')]}).catch(function(e){
                            document.body.insertAdjacentText('beforeend', 'Could not draw this diagram: ' + e);
                          });
                        </script></body></html>
                    """.trimIndent()
                    AndroidView(
                        factory = { ctx ->
                            WebView(ctx).apply {
                                setBackgroundColor(0)
                                settings.javaScriptEnabled = true
                                settings.builtInZoomControls = true
                                settings.displayZoomControls = false
                                loadDataWithBaseURL(base, html, "text/html", "utf-8", null)
                            }
                        },
                        onRelease = { it.stopLoading(); it.destroy() },
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            }
        }
    }
}
