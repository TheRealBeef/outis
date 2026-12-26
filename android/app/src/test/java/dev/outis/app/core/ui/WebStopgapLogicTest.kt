package dev.outis.app.core.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WebStopgapLogicTest {
    private val session = WebSession("outis_session", "abc.DEF-123_x", 604800)

    @Test fun httpsCookieIsSecure() = assertEquals(
        "outis_session=abc.DEF-123_x; Path=/; Max-Age=604800; HttpOnly; SameSite=Lax; Secure",
        WebStopgapLogic.cookieString("https://outis-host.tail1.ts.net", session),
    )

    @Test fun sameOrigin() {
        assertTrue(WebStopgapLogic.sameOrigin("https://h.ts.net", "https://h.ts.net/api/x?y=1"))
        assertFalse(WebStopgapLogic.sameOrigin("https://h.ts.net", "http://h.ts.net/"))
        assertFalse(WebStopgapLogic.sameOrigin("https://h.ts.net", "https://h.ts.net.evil.com/"))
        assertFalse(WebStopgapLogic.sameOrigin("https://h.ts.net", "https://h.ts.net:8443/"))
        assertFalse(WebStopgapLogic.sameOrigin("https://h.ts.net", "https://github.com/"))
    }
}
