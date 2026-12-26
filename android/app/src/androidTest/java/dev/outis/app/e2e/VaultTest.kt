package dev.outis.app.e2e

import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import org.junit.Assume.assumeTrue
import org.junit.Test

/** Vault: add an entry. Reveal needs a biometric / screen lock on the emulator, so it is skipped. */
class VaultTest : E2eTest() {

    private fun openVault() {
        rule.openTab("More")
        rule.waitText("Library")
        rule.scrollTo(hasText("Keys") and hasClickAction())
        rule.click(hasText("Keys") and hasClickAction())
        rule.waitDesc("Add entry", LONG)
    }

    @Test
    fun addEntry() {
        openVault()
        val name = "E2E_UI_KEY_${System.currentTimeMillis() % 100000}"
        rule.clickDesc("Add entry")
        rule.waitText("New Vault entry", timeoutMs = SHORT)
        rule.typeInto(name, label = "Name", index = 0)
        rule.typeInto("not-a-real-secret", label = "Value", index = 1)
        // An entry needs a tool scope (the server refuses none; Save stays off until one is on). The scope chip
        // (selectable), not a list row behind the sheet that names its scopes.
        val shellChip = hasText("shell") and hasClickAction() and SemanticsMatcher.keyIsDefined(SemanticsProperties.Selected)
        rule.scrollTo(shellChip)
        rule.click(shellChip, SHORT)
        shot("form")
        rule.scrollTo(hasText("Save") and hasClickAction())
        rule.click(hasText("Save") and hasClickAction(), SHORT)
        rule.waitGone(hasText("New Vault entry"), LONG)
        rule.waitFor(hasText(name) and !hasSetTextAction(), LONG)
        shot("added")
    }

    @Test
    fun revealSkipped() {
        assumeTrue("reveal needs BiometricPrompt; enrol a fingerprint and use `adb -e emu finger touch 1`", false)
    }
}
