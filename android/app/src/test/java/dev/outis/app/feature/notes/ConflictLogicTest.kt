package dev.outis.app.feature.notes

import org.junit.Assert.assertEquals
import org.junit.Test

class ConflictLogicTest {
    @Test fun conflictHoldsBothVersions() {
        val disk = VaultPage(path = "A.md", body = "disk text", hash = "h2")
        val c = PageConflict("my text", disk)
        assertEquals(setOf(DiffLine.Side.MINE, DiffLine.Side.DISK), c.diff.map { it.side }.toSet())
    }
}
