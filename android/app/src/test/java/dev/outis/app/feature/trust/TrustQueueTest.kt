package dev.outis.app.feature.trust

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.OffsetDateTime

class TrustQueueTest {
    private val now = OffsetDateTime.parse("2026-10-21T12:00:00Z").toInstant().toEpochMilli()

    private fun item(store: String, id: String, daysAgo: Long = 1, risk: TrustRisk? = TrustRisk(level = "none"),
                     queue: TrustQueueState? = null, advice: TrustAdvice? = null, stale: Boolean = false, title: String = "$store $id") =
        TrustItem(
            store = store, id = id, title = title, fp = "fp$id",
            at = OffsetDateTime.parse("2026-10-21T12:00:00Z").minusDays(daysAgo).toString(),
            risk = risk, queue = queue, advice = advice, stale = stale,
        )

    private val items = listOf(
        item("memory", "1"),
        item("memory", "2", daysAgo = 40, risk = TrustRisk(level = "high", score = 9, why = "1 agent-aimed line")),
        item("chat", "3", stale = true),
        item("wiki", "4", advice = TrustAdvice(clean = true)),
        item("wiki", "5", queue = TrustQueueState("kept", "mk5")),
    )

    @Test
    fun ticksSurviveViewChangeButBulkActsOnShownOnly() {
        var q = TrustQueue().withItems(items).copy(view = "memory").selectAllShown(true, now)
        q = q.copy(view = "chat")
        assertEquals(setOf("memory:1", "memory:2"), q.selected)
        assertTrue(q.chosen(now).isEmpty())
        assertEquals(SelectAllState.NONE, q.selectAllState(now))
        q = q.selectAllShown(true, now)
        assertEquals(setOf("memory:1", "memory:2", "chat:3"), q.selected)
        q = q.copy(view = TrustQueue.VIEW_ALL)
        assertEquals(3, q.chosen(now).size)
        q = q.selectAllShown(false, now)
        assertTrue(q.selected.isEmpty())
    }

    @Test
    fun reloadPrunesTicksOfGoneItemsAndActionUnselects() {
        var q = TrustQueue().withItems(items).selectAllShown(true, now)
        assertEquals(4, q.selected.size)
        q = q.withItems(items.filter { it.id != "1" })
        assertTrue("memory:1" !in q.selected)
        assertEquals(3, q.selected.size)
        q = q.unselect(listOf(items[1]))
        assertEquals(setOf("chat:3", "wiki:4"), q.selected)
    }
}
