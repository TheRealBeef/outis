package dev.outis.app.core.network

import io.ktor.client.HttpClient
import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.http.HttpStatusCode
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertTrue
import org.junit.Test

/** OutisApi against a mock engine. */
class OutisApiRequestTest {
    @Test fun formUnauthorizedSignsOut() = runTest {
        var signedOut = false
        val engine = MockEngine { respond("", HttpStatusCode.Unauthorized) }
        val a = OutisApi(HttpClient(engine) { expectSuccess = false; installOutisPlugins() }, { "http://srv" }, { "tok" }, { signedOut = true })
        val e = runCatching { a.putForm("/api/memory/m1", mapOf("text" to "x")) }.exceptionOrNull()
        assertTrue(e is SignedOutException)
        assertTrue(signedOut)
    }
}
