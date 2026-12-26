package dev.outis.app.feature.vault

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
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

    @Test fun hideAndNewRequestWipe() {
        reveal()
        val first = m.state as RevealState.Shown
        m.request("OTHER")
        assertNull(first.value)
        reveal("X", "1")
        val second = m.state as RevealState.Shown
        m.hide()
        assertNull(second.value)
    }

    @Test fun noSkippingSteps() {
        m.authenticated("A")
        assertEquals(RevealState.Hidden, m.state)
        m.fetched("A", "v")
        assertEquals(RevealState.Hidden, m.state)
        m.request("A")
        m.authenticated("A")
        assertEquals(RevealState.Confirming("A"), m.state)
        m.confirm(); m.authenticated("B")
        assertEquals(RevealState.Authenticating("A"), m.state)
        m.authenticated("A"); m.fetched("B", "x")
        assertEquals(RevealState.Fetching("A"), m.state)
    }

    @Test fun expiresAfterTtl() {
        reveal()
        val shown = m.state as RevealState.Shown
        now += 29_000
        assertFalse(m.expire(30_000))
        assertTrue(m.state is RevealState.Shown)
        now += 2_000
        assertTrue(m.expire(30_000))
        assertNull(shown.value)
        assertEquals(RevealState.Hidden, m.state)
    }

    @Test fun valueNeverInToString() {
        reveal(value = "hunter2")
        assertFalse(m.state.toString().contains("hunter2"))
    }
}
