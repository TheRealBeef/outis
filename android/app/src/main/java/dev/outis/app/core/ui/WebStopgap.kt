package dev.outis.app.core.ui

import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import android.annotation.SuppressLint
import android.app.Activity
import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTopBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import dev.outis.app.AppContainer
import dev.outis.app.OutisApp
import dev.outis.app.openInBrowser
import io.ktor.client.call.body
import io.ktor.client.statement.bodyAsText
import kotlin.coroutines.resume
import kotlinx.coroutines.suspendCancellableCoroutine

/** Where the stopgap stands: minting the cookie, showing the page, sent to the browser, or failed. */
private sealed interface StopgapState {
    data object Loading : StopgapState
    data class Ready(val url: String, val origin: String) : StopgapState
    data class External(val url: String) : StopgapState
    data class Failed(val url: String?, val message: String) : StopgapState
}

/**
 * Authenticates the WebView as this device: when the server offers `web_session`
 * (`/api/version` features), mints a cookie via `POST /api/auth/device/web-session`
 * ({cookie_name, value, max_age}) and stores it for the server origin.
 * Returns the URL to load, or [StopgapState.External] when the server has no such endpoint.
 */
private suspend fun prepare(container: AppContainer, path: String): StopgapState {
    val base = container.api.baseUrlNow() ?: return StopgapState.Failed(null, "No server configured")
    val url = WebStopgapLogic.join(base, path)
    val origin = WebStopgapLogic.origin(base) ?: return StopgapState.Failed(url, "Bad server address")
    return try {
        if (WebStopgapLogic.FEATURE !in container.api.serverFeatures()) return StopgapState.External(url)
        val session = container.api.postJson(WebStopgapLogic.PATH).decode(WebSession.serializer())
        val cookie = WebStopgapLogic.cookieString(base, session)
            ?: return StopgapState.Failed(url, "The server sent an unusable web session")
        val cm = CookieManager.getInstance()
        cm.setAcceptCookie(true)
        suspendCancellableCoroutine { cont -> cm.setCookie(origin, cookie) { cont.resume(Unit) } }
        cm.flush()
        StopgapState.Ready(url, origin)
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        StopgapState.Failed(url, e.userText("Could not open the web page"))
    }
}

/** An Outis web page inside the app, signed in as this device. [path] is relative to the server (e.g.
 * `/#document-12`, `/?open=gallery`). JavaScript is on (it is the Outis web app); links off the server origin
 * open in the browser; downloads go to DownloadManager with the session cookie; Back walks the WebView history
 * first. */
@OptIn(ExperimentalMaterial3Api::class)
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun WebStopgapScreen(container: AppContainer, path: String, title: String, onBack: () -> Unit) {
    val context = LocalContext.current
    var state by remember(path) { mutableStateOf<StopgapState>(StopgapState.Loading) }
    var attempt by remember { mutableIntStateOf(0) }
    var progress by remember { mutableIntStateOf(0) }
    var readyUrl by rememberSaveable(path) { mutableStateOf<String?>(null) }
    var readyOrigin by rememberSaveable(path) { mutableStateOf<String?>(null) }
    val holder = rememberSaveable(path, saver = WebHolder.Saver) { WebHolder() }
    var webView by holder::view
    var fileCallback by remember { mutableStateOf<ValueCallback<Array<Uri>>?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris ->
        fileCallback?.onReceiveValue(uris.toTypedArray())
        fileCallback = null
    }

    LaunchedEffect(path, attempt) {
        val keptUrl = readyUrl
        val keptOrigin = readyOrigin
        if (attempt == 0 && keptUrl != null && keptOrigin != null) {
            state = StopgapState.Ready(keptUrl, keptOrigin)
            return@LaunchedEffect
        }
        state = StopgapState.Loading
        state = prepare(container, path)
        (state as? StopgapState.Ready)?.let { readyUrl = it.url; readyOrigin = it.origin }
        (state as? StopgapState.External)?.let {
            openInBrowser(context, it.url)
            onBack()
        }
    }

    BackHandler {
        val wv = webView
        if (wv != null && wv.canGoBack()) wv.goBack() else onBack()
    }

    DisposableEffect(Unit) {
        onDispose {
            fileCallback?.onReceiveValue(null)
            webView?.apply { stopLoading(); destroy() }
            webView = null
        }
    }

    Scaffold(
        topBar = {
            OutisTopBar(title, onBack = onBack, accentTitle = false) {
                val s = state
                if (s is StopgapState.Ready) {
                    OutisIconButton(OutisIcons.Refresh, "Reload", onClick = { webView?.reload() })
                    OutisIconButton(OutisIcons.OpenExternal, "Open in browser", onClick = { openInBrowser(context, webView?.url ?: s.url) })
                }
            }
        },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad).background(MaterialTheme.colorScheme.background)) {
            when (val s = state) {
                StopgapState.Loading, is StopgapState.External -> CircularProgressIndicator(Modifier.align(Alignment.Center))
                is StopgapState.Failed -> Column(
                    Modifier.fillMaxSize().padding(24.dp),
                    verticalArrangement = Arrangement.Center,
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text("Could not open the web page", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(6.dp))
                    Text(s.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                    Spacer(Modifier.height(16.dp))
                    GhostButton("Retry", onClick = { attempt++ })
                    if (s.url != null) {
                        Spacer(Modifier.height(8.dp))
                        GhostButton("Open in browser", onClick = { openInBrowser(context, s.url) })
                    }
                }
                is StopgapState.Ready -> {
                    AndroidView(
                        modifier = Modifier.fillMaxSize(),
                        factory = { ctx ->
                            WebView(ctx).apply {
                                settings.javaScriptEnabled = true
                                settings.domStorageEnabled = true
                                settings.allowFileAccess = false
                                settings.allowContentAccess = false
                                settings.setSupportMultipleWindows(false)
                                settings.mediaPlaybackRequiresUserGesture = true
                                CookieManager.getInstance().setAcceptThirdPartyCookies(this, false)
                                webViewClient = object : WebViewClient() {
                                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                                        val target = request.url.toString()
                                        if (WebStopgapLogic.isInternalScheme(target)) return false
                                        if (WebStopgapLogic.sameOrigin(s.origin, target)) return false
                                        openExternal(ctx, target)
                                        return true
                                    }
                                }
                                webChromeClient = object : WebChromeClient() {
                                    override fun onProgressChanged(view: WebView, newProgress: Int) {
                                        progress = newProgress
                                    }

                                    override fun onShowFileChooser(
                                        view: WebView,
                                        callback: ValueCallback<Array<Uri>>,
                                        params: FileChooserParams,
                                    ): Boolean {
                                        fileCallback?.onReceiveValue(null)
                                        fileCallback = callback
                                        val mime = params.acceptTypes.firstOrNull { it.isNotBlank() } ?: "*/*"
                                        return dev.outis.app.core.ui.attempt { picker.launch(mime) }.isSuccess
                                    }
                                }
                                setDownloadListener { url, userAgent, disposition, mime, _ ->
                                    startDownload(ctx, url, userAgent, disposition, mime)
                                }
                                val kept = holder.restored
                                holder.restored = null
                                if (kept == null || restoreState(kept) == null) loadUrl(s.url)
                                webView = this
                            }
                        },
                    )
                    if (progress in 1..99) {
                        LinearProgressIndicator(progress = { progress / 100f }, modifier = Modifier.fillMaxWidth().align(Alignment.TopCenter))
                    }
                }
            }
        }
    }
}

/** The live WebView of a stopgap screen; its saved form is the WebView's own state bundle. */
private class WebHolder {
    var view by mutableStateOf<WebView?>(null)
    var restored: Bundle? = null

    companion object {
        val Saver = androidx.compose.runtime.saveable.Saver<WebHolder, Bundle>(
            save = { h -> h.view?.let { v -> Bundle().also { v.saveState(it) } } ?: h.restored },
            restore = { b -> WebHolder().apply { restored = b } },
        )
    }
}

private fun openExternal(context: Context, url: String) {
    val scheme = url.substringBefore(':').lowercase()
    if (scheme == "http" || scheme == "https") {
        openInBrowser(context, url)
    } else {
        dev.outis.app.core.ui.attempt { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    }
}

private fun startDownload(context: Context, url: String, userAgent: String?, disposition: String?, mime: String?) {
    val scheme = url.substringBefore(':').lowercase()
    if (scheme != "http" && scheme != "https") {
        Toast.makeText(context, "This download can only be saved from the browser", Toast.LENGTH_SHORT).show()
        return
    }
    dev.outis.app.core.ui.attempt {
        val name = URLUtil.guessFileName(url, disposition, mime)
        val req = DownloadManager.Request(Uri.parse(url))
            .setMimeType(mime)
            .setTitle(name)
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
        CookieManager.getInstance().getCookie(url)?.let { req.addRequestHeader("Cookie", it) }
        if (!userAgent.isNullOrBlank()) req.addRequestHeader("User-Agent", userAgent)
        (context.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager).enqueue(req)
        Toast.makeText(context, "Downloading $name", Toast.LENGTH_SHORT).show()
    }.onFailure {
        Toast.makeText(context, "Download failed: ${it.userText()}", Toast.LENGTH_SHORT).show()
    }
}

/**
 * Simple entry point: opens [path] in a full-screen [WebStopgapActivity] (no nav graph needed).
 * Use [WebStopgapScreen] instead to keep it inside a feature's own navigation.
 */
fun openWebStopgap(context: Context, path: String, title: String = "Outis") {
    val i = Intent(context, WebStopgapActivity::class.java)
        .putExtra(WebStopgapActivity.EXTRA_PATH, path)
        .putExtra(WebStopgapActivity.EXTRA_TITLE, title)
    if (context !is Activity) i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    context.startActivity(i)
}

/** Hosts [WebStopgapScreen] for [openWebStopgap]. */
class WebStopgapActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val container = (application as OutisApp).container
        val path = intent.getStringExtra(EXTRA_PATH).orEmpty()
        val title = intent.getStringExtra(EXTRA_TITLE) ?: "Outis"
        setContent {
            OutisTheme {
                WebStopgapScreen(container, path, title, onBack = { finish() })
            }
        }
    }

    companion object {
        const val EXTRA_PATH = "path"
        const val EXTRA_TITLE = "title"
    }
}
