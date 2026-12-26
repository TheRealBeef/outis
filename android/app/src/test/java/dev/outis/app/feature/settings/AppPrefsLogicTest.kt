package dev.outis.app.feature.settings

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AppPrefsLogicTest {

    // ── server URL failover order (Settings > App writes `server_urls`, core/platform picks) ───

    private val primary = "http://192.168.1.5:7011"

    @Test fun addingAnAlternateRefusesPlainHttpOffTheTailnet() {
        val existing = listOf(primary)
        assertTrue(AlternateUrls.check("192.168.1.9:7011", existing) is AlternateUrls.Check.Refused)
        assertTrue(AlternateUrls.check("http://outis.example.com", existing) is AlternateUrls.Check.Refused)
        assertEquals(AlternateUrls.Check.Ok("http://100.64.1.2:7011"), AlternateUrls.check("100.64.1.2:7011", existing))
        assertEquals(AlternateUrls.Check.Ok("https://outis.example.com"), AlternateUrls.check("outis.example.com/", existing))
        assertTrue(AlternateUrls.check("http://192.168.1.5:7011/", existing) is AlternateUrls.Check.Refused)
        assertTrue(AlternateUrls.check("", existing) is AlternateUrls.Check.Refused)
    }

    // ── nav slots ───────────────────────────────────────────────────
}
