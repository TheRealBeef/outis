package dev.outis.app.core.network

import io.ktor.client.HttpClient
import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.client.plugins.HttpTimeoutCapability
import io.ktor.client.plugins.HttpTimeoutConfig
import io.ktor.client.request.HttpRequestData
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.headersOf
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Requests as OutisApi builds them, against a mock engine: query parameters and per-request timeouts. */
class OutisApiRequestTest {
    private val seen = mutableListOf<HttpRequestData>()

    private fun api(body: String = "{}", status: HttpStatusCode = HttpStatusCode.OK): OutisApi {
        val engine = MockEngine { req ->
            seen += req
            respond(body, status, headersOf(HttpHeaders.ContentType, if (req.url.encodedPath.contains("stream") || req.url.encodedPath.contains("resume")) "text/event-stream" else "application/json"))
        }
        val http = HttpClient(engine) { expectSuccess = false; installOutisPlugins() }
        return OutisApi(http, baseUrl = { "http://srv" }, token = { "tok" }, onUnauthorized = {})
    }

    private fun HttpRequestData.timeouts(): HttpTimeoutConfig? = getCapabilityOrNull(HttpTimeoutCapability)

    @Test fun resumeSendsRunIdWithAfter() = runTest {
        api("data: [DONE]\n\n").resume("s1", after = "42", runId = "run-7").toList()
        val q = seen.single().url.parameters
        assertEquals("42", q["after"])
        assertEquals("run-7", q["run_id"])
        assertEquals(HttpTimeouts.STREAM_SOCKET_MS, seen.single().timeouts()!!.socketTimeoutMillis)
    }

    @Test fun formUnauthorizedSignsOut() = runTest {
        var signedOut = false
        val engine = MockEngine { respond("", HttpStatusCode.Unauthorized) }
        val a = OutisApi(HttpClient(engine) { expectSuccess = false; installOutisPlugins() }, { "http://srv" }, { "tok" }, { signedOut = true })
        val e = runCatching { a.putForm("/api/memory/m1", mapOf("text" to "x")) }.exceptionOrNull()
        assertTrue(e is SignedOutException)
        assertTrue(signedOut)
    }
}
