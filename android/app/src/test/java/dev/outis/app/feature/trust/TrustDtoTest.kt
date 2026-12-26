package dev.outis.app.feature.trust

import org.junit.Assert.assertEquals
import org.junit.Test

class TrustDtoTest {

    @Test
    fun refsBodyCarriesFingerprint() {
        val item = TrustItem(store = "memory", id = "42", fp = "def")
        assertEquals("""{"items":[{"store":"memory","id":"42","fp":"def"}]}""", TrustApi.refsBody(listOf(item)).toString())
    }
}
