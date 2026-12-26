package dev.outis.app.core.network

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SharedReadTest {

    @Test fun failureIsNotKept() = runTest {
        val r = SharedRead<String>(5_000)
        val e = runCatching { r.get { error("down") } }.exceptionOrNull()
        assertTrue(e is IllegalStateException)
        assertEquals("ok", r.get { "ok" })
    }

    @Test fun aWriteDuringTheReadIsNotKeptStale() = runTest {
        val r = SharedRead<String>(5_000)
        assertEquals("old", r.get { r.invalidate(); "old" })
        assertNull(r.peek())
    }
}
