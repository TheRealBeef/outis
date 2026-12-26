package dev.outis.app.e2e

import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import org.junit.Test

/** Wiki review: the seeded "E2E Area/E2E Reviewed" page (reviewed, monthly, needs more, two to-dos):
 *  the property card's review rows, then the wiki's Review… dialog. Screenshots for the visual check. */
class ReviewTest : E2eTest() {

    private fun openWiki() {
        rule.openTab("Wiki")
    }

    @Test
    fun cardReviewRowsAndReviewDialog() {
        openWiki()
        rule.clickText("E2E Area", substring = true, timeoutMs = LONG)
        rule.clickText("E2E Reviewed", substring = true, timeoutMs = LONG)
        rule.waitText("Reviewed ", substring = true, timeoutMs = LONG)
        rule.waitText("find the manual", substring = true, timeoutMs = LONG)
        rule.waitText("no install date", substring = true, timeoutMs = SHORT)
        shot("card-review")
        rule.back()
        rule.click(hasContentDescription("More actions") and hasClickAction() and notTab, SHORT)
        rule.click(hasText("Review…") and hasClickAction(), SHORT)
        rule.waitText("Start review", timeoutMs = LONG)
        shot("review-dialog")
    }
}
