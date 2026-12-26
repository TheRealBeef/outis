package dev.outis.app.feature.notes

import dev.outis.app.core.network.ApiException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ConflictLogicTest {
    @Test fun only409IsAConflict() {
        assertTrue(ConflictLogic.isConflict(ApiException(409, "The page changed on disk since you opened it.")))
        assertFalse(ConflictLogic.isConflict(ApiException(400, "bad")))
        assertFalse(ConflictLogic.isConflict(IllegalStateException()))
    }

    @Test fun conflictHoldsBothVersions() {
        val disk = VaultPage(path = "A.md", body = "disk text", hash = "h2")
        val c = PageConflict("my text", disk)
        assertEquals(setOf(DiffLine.Side.MINE, DiffLine.Side.DISK), c.diff.map { it.side }.toSet())
    }
}
