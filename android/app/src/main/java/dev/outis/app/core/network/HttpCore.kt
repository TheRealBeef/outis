package dev.outis.app.core.network

import dev.outis.app.BuildConfig
import io.ktor.client.HttpClient
import io.ktor.client.HttpClientConfig
import io.ktor.client.engine.okhttp.OkHttp
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.plugins.contentnegotiation.ContentNegotiation
import io.ktor.client.plugins.defaultRequest
import io.ktor.client.plugins.timeout
import io.ktor.client.request.HttpRequestBuilder
import io.ktor.client.request.header
import io.ktor.http.HttpHeaders
import io.ktor.serialization.kotlinx.json.json
import kotlinx.serialization.json.Json
import java.time.ZoneId
import java.time.ZonedDateTime
import java.util.concurrent.TimeUnit

val OutisJson: Json = Json {
    ignoreUnknownKeys = true
    isLenient = true
    explicitNulls = false
    encodeDefaults = true
    coerceInputValues = true
}

const val USER_AGENT_PREFIX = "OutisAndroid/"

fun userAgent(): String = USER_AGENT_PREFIX + BuildConfig.VERSION_NAME

object TimeZoneHeaders {
    fun name(): String = ZoneId.systemDefault().id

    /**
     * Same value and sign as the web: `-new Date().getTimezoneOffset()` (static/js/chat/index.js:3025),
     * i.e. minutes EAST of UTC, so CEST (UTC+2) sends 120. Server: src/chat/routes/chat.py
     * `_set_user_time_from_request` / src/settings/user_time.py (accepts +-840; a valid X-TZ-Name wins).
     */
    fun offsetMinutes(): Int = ZonedDateTime.now().offset.totalSeconds / 60
}

/**
 * Timeouts of the shared client. Every request gets the REST defaults ([REST_REQUEST_MS] for the
 * whole call, [REST_SOCKET_MS] of silence); streams and uploads override them per request with
 * Ktor's `timeout {}` (see [OutisApi.stream], [OutisApi.uploadForm]).
 */
object HttpTimeouts {
    const val CONNECT_MS = 10_000L
    const val REST_REQUEST_MS = 60_000L
    const val REST_SOCKET_MS = 30_000L
    /** Server-run work answered in one response (rewrite, compact): the model may think for minutes. */
    const val LONG_CALL_MS = 300_000L
    /**
     * A chat / SSE stream: no limit on the whole call, but at most this much silence. The server sends
     * `: heartbeat` about every 10 s (src/agent/runs.py), so 45 s of nothing means the link is dead.
     */
    const val STREAM_SOCKET_MS = 45_000L
    /** Uploads: the server may process the file (transcribe, extract) before it answers. */
    const val UPLOAD_SOCKET_MS = 120_000L
    /** Pass as a stream's socket timeout to wait forever (a caller with its own watchdog). */
    const val INFINITE: Long = Long.MAX_VALUE
}

/**
 * Builds the shared Ktor client. Never sends an Origin header: the server's CSRF check treats a
 * request without cookies as non-browser, and the device token travels in Authorization.
 */
fun buildHttpClient(): HttpClient = HttpClient(OkHttp) {
    expectSuccess = false
    engine {
        config {
            connectTimeout(HttpTimeouts.CONNECT_MS, TimeUnit.MILLISECONDS)
            readTimeout(0, TimeUnit.SECONDS)
            retryOnConnectionFailure(true)
            followRedirects(true)
        }
    }
    installOutisPlugins()
}

/** JSON, the REST timeouts and the user agent; shared by [buildHttpClient] and the unit tests' mock client. */
fun HttpClientConfig<*>.installOutisPlugins() {
    install(ContentNegotiation) { json(OutisJson) }
    install(HttpTimeout) {
        connectTimeoutMillis = HttpTimeouts.CONNECT_MS
        requestTimeoutMillis = HttpTimeouts.REST_REQUEST_MS
        socketTimeoutMillis = HttpTimeouts.REST_SOCKET_MS
    }
    defaultRequest {
        header(HttpHeaders.UserAgent, userAgent())
        header("X-TZ-Name", TimeZoneHeaders.name())
        header("X-TZ-Offset", TimeZoneHeaders.offsetMinutes().toString())
    }
}

/**
 * Per-request timeouts for a stream: no request limit, [socketMs] of silence at most
 * ([HttpTimeouts.INFINITE] = none).
 */
fun HttpRequestBuilder.streamTimeout(socketMs: Long = HttpTimeouts.STREAM_SOCKET_MS) {
    timeout {
        requestTimeoutMillis = HttpTimeouts.INFINITE
        socketTimeoutMillis = socketMs
    }
}

/** A one-response call that may take long on the server ([HttpTimeouts.LONG_CALL_MS]). */
fun HttpRequestBuilder.longCallTimeout(ms: Long = HttpTimeouts.LONG_CALL_MS) {
    timeout {
        requestTimeoutMillis = ms
        socketTimeoutMillis = ms
    }
}

fun HttpRequestBuilder.outisHeaders(token: String?) {
    if (!token.isNullOrBlank()) header(HttpHeaders.Authorization, "Device $token")
    header("X-TZ-Name", TimeZoneHeaders.name())
    header("X-TZ-Offset", TimeZoneHeaders.offsetMinutes().toString())
    headers.remove(HttpHeaders.Origin)
}
