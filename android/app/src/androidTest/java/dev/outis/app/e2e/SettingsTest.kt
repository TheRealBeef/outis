package dev.outis.app.e2e

import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import org.junit.Assert.assertNotEquals
import org.junit.Test

/** Settings: search, a harmless app toggle, Account > Devices, Theme, the Git forge check. */
class SettingsTest : E2eTest() {

    private fun openFromMore(label: String) {
        rule.openTab("More")
        rule.waitText("Library")
        rule.scrollTo(hasText(label) and hasClickAction())
        rule.click(hasText(label) and hasClickAction())
    }

    private fun openSettings() {
        openFromMore("Settings")
        rule.waitText("Search settings", timeoutMs = LONG)
    }

    @Test
    fun listOpensAndSearchFilters() {
        openSettings()
        rule.waitText("Account", timeoutMs = LONG)
        shot("settings-root")
        rule.typeInto("theme", label = "Search settings")
        rule.waitText("Theme", timeoutMs = SHORT)
        rule.waitGone(hasText("Account") and hasClickAction(), SHORT)
        shot("search-theme")
        rule.typeInto("", label = "theme")
    }

    /** The switch on the same row as [label] (Your preferences rows). */
    private fun checkboxState(label: String): ToggleableState? {
        val row = rule.visible(hasText(label) and hasClickAction()).firstOrNull() ?: return null
        val y = row.boundsInWindow.center.y
        return rule.visible(SemanticsMatcher.keyIsDefined(SemanticsProperties.ToggleableState))
            .firstOrNull { it.boundsInWindow.center.y in (y - 30f)..(y + 30f) }
            ?.config?.getOrNull(SemanticsProperties.ToggleableState)
    }

    @Test
    fun toggleHarmlessSettingAndRevert() {
        openSettings()
        rule.clickText("Your preferences", timeoutMs = LONG)
        val row = hasText("Show count") and hasClickAction()
        rule.scrollTo(row)
        rule.waitFor(row, LONG)
        val before = checkboxState("Show count")
        shot("before")
        rule.click(row)
        rule.waitUntil(LONG) { checkboxState("Show count") != before }
        val after = checkboxState("Show count")
        shot("toggled")
        assertNotEquals("the Show count switch should change", before, after)
        rule.click(row)
        rule.waitUntil(LONG) { checkboxState("Show count") == before }
        shot("reverted")
    }

    @Test
    fun accountShowsDevicesWithThisDevice() {
        openSettings()
        rule.click(hasText("Account") and hasClickAction())
        rule.waitText("Devices", timeoutMs = LONG, ignoreCase = true)
        val me = hasText("(this device)", substring = true)
        rule.scrollTo(me)
        rule.waitFor(me, LONG)
        shot("devices")
    }

    /** Settings > Git forge shows the server's status lines (GET /api/settings/forge/status) on a fresh server
     * (no forge URL: no probe, so no network), checks again on the button, and again after a save of one of the
     * card's fields (Outis source repository), then the field goes back to its default. */
    @Test
    fun gitForgeStatusLinesFollowTheFields() {
        openSettings()
        val page = hasText("Git forge") and hasClickAction()
        rule.scrollTo(page)
        rule.click(page)
        rule.waitText("Proxy does not reach the forge", substring = true, timeoutMs = LONG)
        rule.waitForAny(hasText("Vault entry forgejo_token", substring = true), hasText("The Vault could not be read", substring = true), timeoutMs = SHORT)
        rule.waitText("Outis source: not set", timeoutMs = SHORT)
        shot("forge-status")
        rule.clickScrolled(hasText("Check again") and hasClickAction())
        rule.waitText("Outis source: not set", timeoutMs = LONG)

        val field = hasText("Outis source repository") and hasClickAction()
        rule.scrollTo(field)
        rule.click(field)
        rule.typeInto("me/outis")
        rule.clickText("Save")
        rule.waitText("Outis source: needs a forge URL for owner/repo", timeoutMs = LONG)
        shot("forge-status-after-save")

        rule.scrollTo(field)
        rule.click(field)
        rule.clickText("Reset to default")
        rule.waitText("Outis source: not set", timeoutMs = LONG)
    }

    @Test
    fun themePickAnotherThenBack() {
        openFromMore("Theme")
        rule.waitText("Built-in", timeoutMs = LONG, ignoreCase = true)
        shot("themes")
        rule.scrollTo(hasText("Light") and hasClickAction())
        rule.click(hasText("Light") and hasClickAction())
        Thread.sleep(1_000)
        shot("light")
        rule.scrollTo(hasText("Real Beef") and hasClickAction())
        rule.click(hasText("Real Beef") and hasClickAction())
        Thread.sleep(1_000)
        shot("real-beef")
    }
}
