package dev.outis.app.core.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AuthImagesTest {
    private val base = "https://outis-host.tail1.ts.net"

    @Test fun dataUrisPassAndOtherHostsAreNotFetched() {
        assertEquals("data:image/png;base64,AAAA", AuthImages.model("data:image/png;base64,AAAA", base))
        assertNull(AuthImages.model("https://evil.example/x.png", base))
        assertNull(AuthImages.model("//evil.example/x.png", base))
        assertNull(AuthImages.model("https://outis-host.tail1.ts.net.evil.example/x.png", base))
    }
}
