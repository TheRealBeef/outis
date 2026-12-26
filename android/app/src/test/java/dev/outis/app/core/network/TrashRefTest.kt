package dev.outis.app.core.network

import org.junit.Assert.assertEquals
import org.junit.Test

class TrashRefTest {
    @Test fun undoBodiesOfEveryFeatureDecodeToOneType() {
        @kotlinx.serialization.Serializable
        data class Deleted(val ok: Boolean = false, val undo: TrashRef? = null)
        val d = decodeText(Deleted.serializer(), """{"ok":true,"undo":{"source":"automations","id":"a 1"}}""")
        assertEquals(TrashRef("automations", "a 1"), d.undo)
        assertEquals(null, decodeText(Deleted.serializer(), "").undo)
    }
}
