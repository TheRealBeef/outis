package dev.outis.app.e2e

import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import org.junit.Test

/** The wiki, with the seeded pages "E2E Home" -> [[E2E Target]]. */
class NotesTest : E2eTest() {

    @Test
    fun wikiLinkEditSaveHistory() {
        rule.openTab("Wiki")
        rule.clickText("E2E Home", substring = true, timeoutMs = LONG)
        rule.waitDesc("Edit", LONG)
        shot("home-page")
        val link = hasText("E2E Target", substring = true) and !hasSetTextAction()
        rule.waitFor(link, LONG)
        rule.node(link).performClick()
        rule.waitText("This is the target page.", substring = true, timeoutMs = LONG)
        shot("target-page")

        rule.clickDesc("Edit")
        rule.waitFor(hasSetTextAction(), LONG)
        val stamp = "Edited by e2e ${System.currentTimeMillis() % 100000}"
        rule.node(hasSetTextAction(), rule.textFields().size - 1)
            .performTextReplacement("This is the target page.\n\n$stamp\n")
        rule.clickDesc("Save")
        rule.waitText("Saved", timeoutMs = LONG)
        shot("saved")
        rule.back()
        rule.waitText(stamp, substring = true, timeoutMs = LONG)
        shot("page-after-edit")

        rule.click(hasContentDescription("More actions") and hasClickAction() and notTab)
        rule.click(hasText("History") and hasClickAction(), SHORT)
        rule.waitText("History:", substring = true, timeoutMs = LONG)
        shot("history")
    }
}
