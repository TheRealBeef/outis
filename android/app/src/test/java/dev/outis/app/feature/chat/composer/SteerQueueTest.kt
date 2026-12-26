package dev.outis.app.feature.chat.composer

import org.junit.Assert.assertEquals
import org.junit.Test

class SteerQueueTest {
    private fun q(vararg items: SteerItem) = SteerQueueState(items.toList())

    @Test fun takenItemsAreNotDrained() {
        assertEquals(DrainAction.NOTHING, q(SteerItem("s1", "a", status = "taken")).drainAction(false))
        assertEquals(DrainAction.NOTHING, q().drainAction(false))
    }

    @Test fun aDrainThatCannotSendKeepsEveryClaimedItem() {
        val claimed = listOf(SteerItem("s1", "first"), SteerItem("s2", " "), SteerItem("s3", "second"))
        val sent = mutableListOf<String>()
        assertEquals(emptyList<SteerItem>(), SteerQueueState.drainSend(claimed) { sent.add(it); true })
        assertEquals(listOf("first\n\nsecond"), sent)
        assertEquals(listOf("s1", "s3"), SteerQueueState.drainSend(claimed) { false }.map { it.id })
        assertEquals(emptyList<SteerItem>(), SteerQueueState.drainSend(listOf(SteerItem("x", "  "))) { error("not called") })
    }
}
