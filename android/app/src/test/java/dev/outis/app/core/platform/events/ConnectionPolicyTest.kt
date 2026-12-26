package dev.outis.app.core.platform.events

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ConnectionPolicyTest {
    private val p = ConnectionPolicy()
    private val on = ConnectionConditions(signedIn = true, hasNetwork = true, screenOn = true, networkKey = 1)

    @Test fun neverDialsWithoutNetworkOrSignIn() {
        assertFalse(p.shouldConnect(on.copy(hasNetwork = false)))
        assertFalse(p.shouldConnect(on.copy(signedIn = false)))
        assertFalse(p.wantsService(on.copy(signedIn = false)))
        assertFalse(p.wantsService(on.copy(pausedByUser = true)))
        assertEquals("Waiting for a network", p.pauseReason(on.copy(hasNetwork = false)))
    }

    @Test fun tailnetServerNeedsVpn() {
        val tail = on.copy(serverOnTailnet = true)
        assertFalse(p.shouldConnect(tail.copy(vpnUp = false)))
        assertEquals("Waiting for Tailscale", p.pauseReason(tail.copy(vpnUp = false)))
        assertTrue(p.shouldConnect(tail.copy(vpnUp = true)))
        assertNull(p.pauseReason(tail.copy(vpnUp = true)))
        assertTrue(ConnectionPolicy.isTailnet("https://outis-host.tail1234.ts.net"))
        assertTrue(ConnectionPolicy.isTailnet("http://100.101.2.3:7011"))
        assertFalse(ConnectionPolicy.isTailnet("http://192.168.1.5:7011"))
        assertFalse(ConnectionPolicy.isTailnet("https://outis.example.com"))
        assertFalse(ConnectionPolicy.isTailnet(null))
    }
}
