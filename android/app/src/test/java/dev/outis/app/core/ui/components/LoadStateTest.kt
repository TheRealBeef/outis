package dev.outis.app.core.ui.components

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class LoadStateTest {

    @Test fun aFailedReloadKeepsTheLastDataButShowsTheError() = runTest {
        val st = LoadState<String>()
        st.run { "a" }
        st.run { throw IllegalStateException("boom") }
        assertTrue(st.state is Load.Err)
        assertEquals("a", st.data)
        assertTrue(!st.error.isNullOrBlank())
    }

    @Test fun aLoudReloadWinsOverAPendingQuietOne() = runTest {
        val st = LoadState<String>()
        st.run { "a" }
        st.reload(quiet = true)
        st.reload()
        var spinning = false
        st.run { spinning = st.loading; throw IllegalStateException("boom") }
        assertTrue(spinning)
        assertTrue(st.state is Load.Err)
    }

    @Test fun aKeyChangeDropsTheOldKeysDataAndHoldsThePollUntilTheNewReadLands() = runTest {
        val st = LoadState<String>()
        assertFalse(st.keysChanged(listOf(0)))
        st.run { "tab0-rows" }
        assertFalse(st.keysChanged(listOf(0)))
        val g = st.generation
        assertTrue(st.keysChanged(listOf(1)))
        assertEquals(Load.Loading, st.state)
        assertNull(st.data)
        assertEquals(g + 1, st.generation)
        assertTrue(st.landed != st.generation)
        val j = launch { st.run { kotlinx.coroutines.delay(5_000); throw IllegalStateException("offline") } }
        runCurrent()
        assertTrue(st.loading)
        advanceTimeBy(6_000); j.join()
        assertTrue(st.state is Load.Err)
        assertNull(st.data)
        assertEquals(st.generation, st.landed)
    }

    @Test fun nudgesDoNotCancelAReadInFlightAndRunOnceAfterIt() = runTest {
        val st = LoadState<Int>()
        st.run { 1 }
        st.nudge()
        val g = st.generation
        var reads = 0
        val first = launch { st.run { kotlinx.coroutines.delay(1_000); ++reads } }
        runCurrent()
        repeat(5) { st.nudge() }
        assertEquals(g, st.generation)
        advanceTimeBy(1_001); first.join()
        assertEquals(1, reads)
        assertEquals(g + 1, st.generation)
        st.run { throw IllegalStateException("boom") }
        assertEquals(Load.Ok(1), st.state)
    }
}
