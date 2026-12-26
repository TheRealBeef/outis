package dev.outis.app.core.network

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ServerUrlTest {
    private fun invalid(input: String) = ServerUrl.normalise(input) is ServerUrl.Result.Invalid

    @Test fun rejectsUserInfo() = assertTrue(invalid("http://u:p@x"))

    @Test fun warnsOnlyForPublicHttp() {
        assertTrue(ServerUrl.needsHttpWarning("http://outis.example.com"))
        assertFalse(ServerUrl.needsHttpWarning("http://100.100.1.1:7011"))
        assertFalse(ServerUrl.needsHttpWarning("https://outis.example.com"))
        assertFalse(ServerUrl.needsHttpWarning("http://192.168.0.4"))
    }
}
