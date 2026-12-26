package dev.outis.app.feature.chat.render

import org.junit.Assert.assertTrue
import org.junit.Test

class ExternalLinksTest {
    private val base = "https://outis.home.example"
    @Test fun offServerLinksAsk() {
        assertTrue(ExternalLinks.asks("https://evil.example/x", base))
        assertTrue(ExternalLinks.asks("//evil.example/x", base))
        assertTrue(ExternalLinks.asks("mailto:me@mail.example", base))
        assertTrue(ExternalLinks.asks("https://evil.example/x", null))
    }
}
