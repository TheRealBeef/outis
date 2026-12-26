package dev.outis.app.e2e

import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import org.junit.Test

/** Settings > Models (a host's Server page, a page per model) against the fake NInfer control endpoint
 * (e2e/fake_llm.py `/control/profile`, seeded control port on the fake host, e2e/seed.py `model_control`). */
class ModelSettingsTest : E2eTest() {

    private fun openSettings() {
        rule.openTab("More")
        rule.waitText("Library")
        rule.scrollTo(hasText("Settings") and hasClickAction())
        rule.click(hasText("Settings") and hasClickAction())
        rule.waitText("Search settings", timeoutMs = LONG)
    }

    /** The Server page: status line, the host's models, the last start; no per-model fields. */
    private fun waitServer() {
        rule.waitText("running", substring = true, timeoutMs = LONG)
        rule.waitText("Last start", timeoutMs = LONG, ignoreCase = true)
    }

    /** The header Vision switch is gone: Vision is a model's own setting. */
    private val visionNow = SemanticsMatcher.expectValue(SemanticsProperties.ContentDescription, listOf("Vision now"))

    @Test
    fun hostDrawerModelOpensItsPageAndServerComesBack() {
        openSettings()
        val hosts = hasText("Hosts") and hasClickAction()
        rule.scrollTo(hosts)
        rule.click(hosts, LONG)
        val settings = hasText("Settings") and hasClickAction()
        rule.waitFor(settings, LONG)
        rule.click(settings)
        rule.waitText("Models it serves", timeoutMs = LONG, ignoreCase = true)
        shot("hosts-card")
        val model = hasText("loaded") and hasClickAction()
        rule.scrollTo(model)
        rule.click(model, LONG)
        rule.waitText("Shown in pickers", timeoutMs = LONG, ignoreCase = true)
        shot("model-page")
        val server = hasText("Server ·", substring = true) and hasClickAction()
        rule.scrollTo(server)
        rule.click(server, LONG)
        waitServer()
        rule.waitGone(visionNow, SHORT)
        rule.waitGone(hasText("Context window", substring = true), SHORT)
        shot("server-page")
        rule.scrollTo(hasText("fake-e2e-kimi-k3"))
        rule.waitText("fake-e2e-kimi-k3", timeoutMs = SHORT)
        shot("server-page-models")
        val advanced = hasText("Advanced", ignoreCase = true) and hasClickAction()
        rule.scrollTo(advanced)
        rule.click(advanced, LONG)
        rule.scrollTo(hasText("Requests", ignoreCase = true))
        rule.waitText("Requests", timeoutMs = SHORT, ignoreCase = true)
        shot("server-advanced")
    }
}
