package dev.outis.app.core.platform.events

import dev.outis.app.core.platform.events.LiveRefresh.coalesced
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.delay
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class LiveRefreshTest {
    @Test fun steadyPingsStillReload() = runTest {
        // Pings every 250 ms for 2 s never starve the reload (no plain debounce).
        val out = flow { repeat(8) { emit(it); delay(250) } }.coalesced(400).toList()
        assertTrue("got ${out.size}", out.size in 3..5)
    }
}
