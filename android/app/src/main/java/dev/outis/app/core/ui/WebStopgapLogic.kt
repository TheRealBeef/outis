package dev.outis.app.core.ui

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.net.URI

/**
 * `POST /api/auth/device/web-session` answer: a browser session cookie minted for this device
 * (offered when `/api/version` features contains [WebStopgapLogic.FEATURE]).
 */
@Serializable
data class WebSession(
    @SerialName("cookie_name") val cookieName: String = "",
    val value: String = "",
    @SerialName("max_age") val maxAge: Long? = null,
)

/** Pure helpers for the web stopgap (JVM-testable; no Android types). */
object WebStopgapLogic {
    const val FEATURE = "web_session"
    const val PATH = "/api/auth/device/web-session"

    /** `scheme://host[:port]` of [url], lower-cased, default ports dropped; null if not http(s). */
    fun origin(url: String): String? {
        val u = attempt { URI(url.trim()) }.getOrNull() ?: return null
        val scheme = u.scheme?.lowercase() ?: return null
        if (scheme != "http" && scheme != "https") return null
        val host = u.host?.lowercase() ?: return null
        val port = when {
            u.port == -1 -> ""
            scheme == "http" && u.port == 80 -> ""
            scheme == "https" && u.port == 443 -> ""
            else -> ":${u.port}"
        }
        return "$scheme://$host$port"
    }

    fun sameOrigin(base: String, url: String): Boolean {
        val a = origin(base) ?: return false
        return a == origin(url)
    }

    /** Schemes the WebView handles itself, never sent to another app. */
    fun isInternalScheme(url: String): Boolean {
        val s = url.substringBefore(':').lowercase()
        return s == "about" || s == "blob" || s == "data" || s == "javascript"
    }

    /** `<server>/<path>`: [path] may start with `/`, `#` or `?`, or be empty. */
    fun join(base: String, path: String): String {
        val b = base.trimEnd('/')
        val p = path.trim()
        return when {
            p.isEmpty() -> "$b/"
            p.startsWith("/") -> b + p
            p.startsWith("#") || p.startsWith("?") -> "$b/$p"
            else -> "$b/$p"
        }
    }

    /**
     * The `Set-Cookie`-style string for `CookieManager.setCookie(origin, ...)`.
     * Secure only for https (an http tailnet server would never get it back otherwise).
     * Returns null for a malformed answer (empty name, or a name / value that would split the header).
     */
    fun cookieString(serverUrl: String, s: WebSession): String? {
        if (s.cookieName.isBlank() || s.value.isEmpty()) return null
        val bad = charArrayOf(';', ',', '\r', '\n', ' ', '=')
        if (s.cookieName.any { it in bad }) return null
        if (s.value.any { it == ';' || it == '\r' || it == '\n' }) return null
        val https = serverUrl.trim().lowercase().startsWith("https://")
        return buildString {
            append(s.cookieName).append('=').append(s.value)
            append("; Path=/")
            s.maxAge?.takeIf { it > 0 }?.let { append("; Max-Age=").append(it) }
            append("; HttpOnly; SameSite=Lax")
            if (https) append("; Secure")
        }
    }
}
