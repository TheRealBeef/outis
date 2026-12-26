package dev.outis.app.feature.research

import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import android.annotation.SuppressLint
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import dev.outis.app.core.network.ApiException
import dev.outis.app.feature.library.RichImages
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.openInBrowser
import io.ktor.client.statement.readRawBytes
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import java.io.ByteArrayInputStream

/** The Visual report of a run (`GET /api/research/report/{sid}`, src/research/routes.py:371; the web's "Visual"
 * button opens the same page). The app fetches the HTML through its own signed-in client and shows it in a
 * WebView with no cookies, no file / content access and no navigation (links open in the browser). The report's
 * own script (static/js/research/visualReport.js; its content is sanitised server-side) runs for the TOC, charts
 * and export; its "hide image" buttons need the web session and do nothing here. The page loads under the
 * editor's fake origin so that script and a draft's stored images (`/api/research/projects/{id}/images/{name}`)
 * are fetched through the signed-in client ([RichImages.reportPath]); other https images load as before.  a
 * draft's page is its document as edited (`?app=1`: without the in-page "Rewrite as", which is the topic's
 * Output button here). */

@SuppressLint("SetJavaScriptEnabled")
@Composable
internal fun VisualReportScreen(
    ctx: FeatureContext, sessionId: String, title: String, onBack: () -> Unit,
    load: suspend (TopicApi) -> String = { it.reportHtml(sessionId) },
) {
    val tapi = remember { TopicApi(ctx.container.api) }
    val context = LocalContext.current
    var html by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var attempt by remember { mutableIntStateOf(0) }
    LaunchedEffect(sessionId, attempt) {
        error = null
        try { html = load(tapi) } catch (e: ApiException) {
            error = if (e.status == 404) "No visual report available for this research." else e.userText()
        } catch (e: Exception) { error = e.userText() }
    }
    val bg = MaterialTheme.colorScheme.background
    Scaffold(topBar = { OutisTopBar(title, onBack = onBack) }, containerColor = bg) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when {
                error != null -> ErrorState(error!!, onRetry = { attempt++ })
                html == null -> LoadingState()
                else -> AndroidView(
                    modifier = Modifier.fillMaxSize().background(bg),
                    factory = { c ->
                        WebView(c).apply {
                            settings.javaScriptEnabled = true
                            settings.allowFileAccess = false
                            settings.allowContentAccess = false
                            webViewClient = object : WebViewClient() {
                                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                                    val u = request.url.toString()
                                    if (u.startsWith(RichImages.DOC_BASE)) return true
                                    if (u.startsWith("http://") || u.startsWith("https://")) openInBrowser(context, u)
                                    return true
                                }

                                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                                    val u = request.url.toString()
                                    val path = RichImages.reportPath(u)
                                    if (path == null) return if (u.startsWith(RichImages.DOC_BASE)) RichImages.empty() else null
                                    return dev.outis.app.core.ui.attemptBlocking {
                                        runBlocking { withTimeout(20_000) { ctx.container.api.get(path).let { it.readRawBytes() to (it.headers["Content-Type"] ?: "application/octet-stream") } } }
                                    }.map { (bytes, type) -> WebResourceResponse(type.substringBefore(';').trim(), "utf-8", ByteArrayInputStream(bytes)) }
                                        .getOrElse { RichImages.empty() }
                                }
                            }
                        }
                    },
                    update = { wv -> if (wv.tag != html) { wv.tag = html; wv.loadDataWithBaseURL(RichImages.DOC_BASE, html!!, "text/html", "utf-8", null) } },
                )
            }
        }
    }
}
