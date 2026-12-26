package dev.outis.app.feature.email

import android.annotation.SuppressLint
import android.graphics.Color
import android.view.ViewGroup
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import java.io.ByteArrayInputStream

/** What the interceptor needs; updated before each load. */
private class HtmlPolicyHolder {
    @Volatile var remoteAllowed = false
    @Volatile var inlineAllowed = false
    @Volatile var loadedKey: String? = null
    var uid = ""
    var folder = "INBOX"
    var accountId: String? = null
}

private fun empty() = WebResourceResponse("text/plain", "utf-8", ByteArrayInputStream(ByteArray(0)))

/**
 * HTML mail in a sandboxed WebView, the native twin of the web's sandboxed `srcdoc` preview:
 * JavaScript, file and content access off; the document loads under a fake origin; every
 * subresource goes through [ImagePolicy.decide] in `shouldInterceptRequest` (remote blocked
 * unless [remoteAllowed]; `cid:` images served from `/api/email/inline-image`). Link taps go to
 * [onLink] and never navigate the view.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun EmailHtmlView(
    html: String,
    uid: String,
    folder: String,
    accountId: String?,
    remoteAllowed: Boolean,
    inlineAllowed: Boolean,
    api: EmailApi,
    onLink: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val holder = remember { HtmlPolicyHolder() }
    AndroidView(
        modifier = modifier,
        factory = { context ->
            WebView(context).apply {
                layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                setBackgroundColor(Color.WHITE)
                isVerticalScrollBarEnabled = false
                settings.apply {
                    javaScriptEnabled = false
                    javaScriptCanOpenWindowsAutomatically = false
                    allowFileAccess = false
                    allowContentAccess = false
                    domStorageEnabled = false
                    setGeolocationEnabled(false)
                    setSupportMultipleWindows(false)
                    loadWithOverviewMode = true
                    useWideViewPort = false
                    builtInZoomControls = true
                    displayZoomControls = false
                    mediaPlaybackRequiresUserGesture = true
                }
                webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                        if (request.isForMainFrame || request.hasGesture()) onLink(request.url.toString())
                        return true
                    }

                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                        return when (val d = ImagePolicy.decide(request.url.toString(), holder.remoteAllowed, holder.inlineAllowed)) {
                            ImagePolicy.Decision.PassThrough -> null
                            ImagePolicy.Decision.Block -> empty()
                            is ImagePolicy.Decision.Inline -> dev.outis.app.core.ui.attemptBlocking {
                                runBlocking {
                                    withTimeout(20_000) { api.inlineImage(holder.uid, d.cid, holder.folder, holder.accountId) }
                                }
                            }.map { (bytes, type) ->
                                WebResourceResponse(type.substringBefore(';'), null, ByteArrayInputStream(bytes))
                            }.getOrElse { empty() }
                        }
                    }
                }
            }
        },
        update = { view ->
            holder.remoteAllowed = remoteAllowed
            holder.inlineAllowed = inlineAllowed
            holder.uid = uid
            holder.folder = folder
            holder.accountId = accountId
            val key = "${html.hashCode()}|$uid|$remoteAllowed|$inlineAllowed"
            if (holder.loadedKey != key) {
                holder.loadedKey = key
                view.loadDataWithBaseURL(ImagePolicy.DOC_BASE, ImagePolicy.wrap(html), "text/html", "utf-8", null)
            }
        },
        onRelease = { it.stopLoading(); it.destroy() },
    )
}
