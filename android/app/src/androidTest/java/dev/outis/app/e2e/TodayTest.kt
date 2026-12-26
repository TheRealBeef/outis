package dev.outis.app.e2e

import androidx.compose.ui.test.hasText
import org.junit.Test

/** Today: the cards with the seeded tasks. */
class TodayTest : E2eTest() {
    @Test
    fun cardsRenderWithSeededData() {
        rule.openTab("Today")
        rule.waitText("Needs you", timeoutMs = LONG)
        rule.waitText("AGENDA", timeoutMs = LONG)
        shot("today-top")
        rule.scrollTo(hasText("E2E due today"))
        rule.waitText("E2E due today", timeoutMs = LONG)
        rule.waitFor(androidx.compose.ui.test.hasContentDescription("Complete E2E due today"), SHORT)
        shot("today-tasks")
        rule.scrollTo(hasText("Recent chats"))
        shot("today-more")
    }
}
