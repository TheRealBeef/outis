package dev.outis.app.e2e

import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import org.json.JSONObject
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runners.MethodSorters

/**
 * First run, from a clean app (run.sh runs `pm clear` before this class): server address,
 * probe, login. The steps keep their state (DataStore) between methods, so they run in name
 * order; each one also copes with starting a step early (e.g. run alone).
 */
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class OnboardingTest : E2eTest() {
    override val needsSignIn = false

    @Test
    fun a_badUrlShowsError() {
        if (rule.inShell()) return
        rule.waitFor(hasText("Check server"))
        shot("server-screen")
        rule.typeInto("http://bad host", label = "Server address")
        rule.click(hasText("Check server") and hasClickAction(), SHORT)
        rule.waitText("The address cannot contain spaces", timeoutMs = SHORT)
        shot("invalid-address")
        rule.enterServer("http://127.0.0.1:1")
        rule.waitText("Can't reach server", substring = true, timeoutMs = LONG)
        shot("unreachable")
    }

    @Test
    fun b_realUrlShowsServerNameAndVersion() {
        if (rule.inShell()) return
        if (rule.exists(hasText("Sign in") and hasClickAction())) rule.clickText("Change server")
        val v = JSONObject(serverGet("/api/version"))
        val title = "${v.optString("name", "Outis")} ${v.getString("version")}"
        rule.enterServer(E2eArgs.serverUrl)
        rule.waitText(title, timeoutMs = LONG)
        rule.waitText("HTTP on a private network", timeoutMs = SHORT)
        shot("server-found")
        rule.click(hasText("Continue") and hasClickAction())
        rule.waitFor(hasText("Sign in") and hasClickAction())
        shot("login-screen")
    }

    @Test
    fun c_wrongPasswordShowsError() {
        if (rule.inShell()) return
        if (rule.exists(hasText("Check server"))) {
            rule.enterServer(E2eArgs.serverUrl)
            rule.click(hasText("Continue") and hasClickAction())
        }
        rule.login(E2eArgs.username, "wrong-password-123")
        rule.waitText("Invalid credentials", substring = true, timeoutMs = LONG)
        shot("wrong-password")
    }

    @Test
    fun d_rightPasswordLandsOnChats() {
        rule.signIn()
        rule.waitFor(tab("Chats"))
        rule.waitFor(tab("More"))
        shot("signed-in")
    }
}
