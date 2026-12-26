package dev.outis.app.feature.notes

import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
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

    @Test fun diffKeepsTypesAndReportsRemovals() {
        val rows = Frontmatter.rows(fm).filter { it.key != "draft" }.map {
            when (it.key) {
                "tags" -> it.copy(text = "kotlin, #compose")
                "count" -> it.copy(text = "4")
                "reviewed" -> it.copy(text = "2026-12-01")
                else -> it
            }
        } + Frontmatter.Row("status", "true") + Frontmatter.Row("bad key", "x")
        val d = Frontmatter.diff(fm, rows)
        assertEquals(JsonArray(listOf(JsonPrimitive("kotlin"), JsonPrimitive("compose"))), d.set["tags"])
        assertEquals(JsonPrimitive(4L), d.set["count"])
        assertEquals(JsonPrimitive("2026-12-01"), d.set["reviewed"])
        assertEquals(JsonPrimitive(true), d.set["status"])
        assertNull(d.set["bad key"])
        assertEquals(listOf("draft"), d.remove)
        val after = Frontmatter.apply(fm, d)
        assertEquals("abc", (after["id"] as JsonPrimitive).content)
        assertTrue(Frontmatter.diff(after, Frontmatter.rows(after)).isEmpty)
    }

    @Test fun splitAndJoinRoundTrip() {
        val text = "---\nid: abc\ntags: [a, b]\n---\n# Title\n\nBody\n"
        val (fmText, body) = Frontmatter.split(text)
        assertEquals("id: abc\ntags: [a, b]", fmText)
        assertEquals("# Title\n\nBody\n", body)
        assertEquals(text, Frontmatter.join(fmText, body))
        assertEquals(null to "no fm\n", Frontmatter.split("no fm\n"))
        assertEquals("plain\n", Frontmatter.join(null, "plain"))
        assertEquals(null to "---\nunclosed", Frontmatter.split("---\nunclosed"))
    }
}
