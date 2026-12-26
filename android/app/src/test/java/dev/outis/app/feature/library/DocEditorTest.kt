package dev.outis.app.feature.library

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class DocEditorTest {

    @Test fun pdfAnnotationsRoundTrip() {
        val md = "# Form\n\ntext\n"
        val a = PdfLogic.place("text", 1, 50.0, 10.0, "ann-1").copy(value = "Hello\nthere")
        val out = PdfLogic.write(md, listOf(a))
        assertTrue(out.contains("## Annotations"))
        val back = PdfLogic.parse(out).single()
        assertEquals("Hello\nthere", back.value)
        assertEquals(50.0, back.x, 0.001)
        assertEquals(md.trimEnd() + "\n", PdfLogic.write(out, emptyList()).trimEnd() + "\n")
        val c = PdfLogic.place("check", 2, 1.0, 99.0, "ann-2")
        assertEquals(0.0, c.x, 0.001); assertEquals(97.5, c.y, 0.001); assertEquals("✓", c.value)
    }
}
