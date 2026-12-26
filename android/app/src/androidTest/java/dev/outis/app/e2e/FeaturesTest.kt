package dev.outis.app.e2e

import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import org.junit.Assert.assertFalse
import org.junit.Test

/**
 * The More features: each opens, shows the seeded item (or its empty state) with no error line,
 * and opens that item where one was seeded. One test per feature, so one failure stays alone.
 */
class FeaturesTest : E2eTest() {

    private fun open(label: String) {
        rule.openTab("More")
        rule.waitText("Library")
        rule.scrollTo(hasText(label) and hasClickAction())
        rule.click(hasText(label) and hasClickAction())
    }

    /** Waits for [ready], screenshots, and fails if an error line with Retry is showing. */
    private fun loaded(name: String, ready: SemanticsMatcher) {
        rule.waitFor(ready, LONG)
        Thread.sleep(1_000)
        shot(name)
        assertFalse("$name shows an error line (Retry)", rule.exists(hasText("Retry") and hasClickAction()))
    }

    private fun openItem(name: String, item: String, detail: SemanticsMatcher) {
        rule.scrollTo(hasText(item, substring = true))
        rule.clickText(item, substring = true, timeoutMs = LONG)
        rule.waitFor(detail, LONG)
        shot("$name-item")
    }

    @Test fun research() {
        open("Research")
        loaded("research", hasText("Topics"))
        rule.clickText("Topics")
        loaded("research-topics", hasText("No research yet", substring = true) or hasText("Research", substring = true))
    }

    @Test fun memory() {
        open("Memory")
        loaded("memory", hasText("green tea", substring = true))
        openItem("memory", "green tea", hasText("Edit memory"))
    }

    @Test fun skills() {
        open("Skills")
        loaded("skills", hasText("All") or hasText("No skills yet."))
    }

    @Test fun entities() {
        open("Entities")
        loaded("entities", hasText("E2E Person"))
        openItem("entities", "E2E Person", hasText("Add a fact") or hasText("No facts yet."))
    }

    @Test fun trust() {
        open("Trust")
        loaded("trust", hasText("To review", substring = true) or hasText("Nothing to review", substring = true))
    }

    @Test fun automations() {
        open("Automations")
        loaded("automations", hasText("E2E Automation"))
        openItem("automations", "E2E Automation", hasText("Say hello", substring = true) or hasText("E2E Automation"))
    }

    @Test fun projects() {
        open("Projects")
        loaded("projects", hasText("E2E Project"))
        openItem("projects", "E2E Project", hasText("Main document"))
    }

    @Test fun workspace() {
        open("Workspace")
        loaded("workspace", hasText("Shared"))
        rule.clickText("Shared")
        rule.waitText("e2e-readme.md", timeoutMs = LONG)
        shot("workspace-shared")
        openItem("workspace", "e2e-readme.md", hasText("Hello from the seed", substring = true))
    }

    @Test fun library() {
        open("Library")
        loaded("library", hasText("E2E Document"))
        openItem("library", "E2E Document", hasText("Some text.", substring = true))
    }

    @Test fun gallery() {
        open("Gallery")
        loaded("gallery", hasText("No photos here", substring = true) or hasText("All"))
    }

    @Test fun vault() {
        open("Keys")
        loaded("vault", hasText("E2E_SEED_KEY"))
        openItem("vault", "E2E_SEED_KEY", hasText("Reveal"))
    }

    @Test fun email() {
        open("Email")
        loaded("email", hasText("No mail account yet", substring = true) or hasText("Open in web"))
    }
}
