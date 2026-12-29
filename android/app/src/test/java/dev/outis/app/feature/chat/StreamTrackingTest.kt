package dev.outis.app.feature.chat

import org.junit.Assert.assertEquals
import org.junit.Test

class StreamTrackingTest {
    @Test fun aNewRunDropsTheOldSeq() {
        val c = RunCursor()
        c.started("r1"); c.seq("9")
        c.started("r2")
        assertEquals(null to null, c.resumeParams(true))
        assertEquals("r2", c.runId)
    }
}
