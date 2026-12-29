package dev.outis.app.feature.vault

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class VaultRevealMachineTest {
    private var now = 1_000L
    private val m = VaultRevealMachine { now }

    private fun reveal(name: String = "GITHUB_TOKEN", value: String = "ghp_secret") {
        m.request(name); m.confirm(); m.authenticated(name); m.fetched(name, value)
    }

    @Test fun leaveWipesValue() {
        reveal()
        val shown = m.state as RevealState.Shown
        m.leave()
        assertEquals(RevealState.Hidden, m.state)
        assertNull(shown.value)
        assertNull(m.valueFor("GITHUB_TOKEN"))
    }

    @Test fun valueNeverInToString() {
        reveal(value = "hunter2")
        assertFalse(m.state.toString().contains("hunter2"))
    }
}
