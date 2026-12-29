package dev.outis.app.feature.notes

import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertTrue
import org.junit.Test

class FrontmatterTest {
    private val fm = OutisJson.parseToJsonElement(
        """{"id":"abc","type":"howto","tags":["kotlin","android"],"reviewed":"2026-11-01","reviewed_hash":"h1","count":3,"draft":false,"meta":{"a":1}}""",
    ) as JsonObject

    @Test fun unchangedRowsRoundTripToAnEmptyDiff() {
        val d = Frontmatter.diff(fm, Frontmatter.rows(fm))
        assertTrue(d.toString(), d.isEmpty)
    }
}
