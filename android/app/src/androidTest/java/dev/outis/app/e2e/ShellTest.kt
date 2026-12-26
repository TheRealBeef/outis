package dev.outis.app.e2e

import android.annotation.SuppressLint
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import org.junit.Assume.assumeTrue
import org.junit.Test

/** Bottom tabs, the More list, the command palette and the "can't reach" banner. */
class ShellTest : E2eTest() {

    /** Every More entry (Features.kt order) with something its screen shows once open. */
    private val moreEntries = listOf(
        "Email", "Library", "Research", "Projects", "Memory", "Skills", "Entities", "Automations",
        "Trust", "Lookout", "Workspace", "Gallery", "Keys", "Theme", "Settings", "Notifications",
    )

    @Test
    fun eachTabOpens() {
        rule.openTab("Today")
        rule.waitText("Needs you", timeoutMs = LONG)
        shot("tab-today")
        rule.openTab("Tasks")
        rule.waitDesc("Add task")
        shot("tab-tasks")
        rule.openTab("Wiki")
        rule.waitText("Wiki")
        shot("tab-wiki")
        rule.openTab("More")
        rule.waitText("Library")
        shot("tab-more")
        rule.openTab("Chats")
        rule.waitFor(hasContentDescription("New chat"))
        shot("tab-chats")
    }

    @Test
    fun moreListsEveryFeatureAndEachOpens() {
        rule.openTab("More")
        rule.waitText("Library")
        val crashes = mutableListOf<String>()
        for (label in moreEntries) {
            rule.scrollTo(hasText(label) and hasClickAction())
            rule.waitFor(hasText(label) and hasClickAction(), SHORT)
            rule.click(hasText(label) and hasClickAction(), SHORT)
            rule.waitGone(hasText("More") and !SemanticsMatcher.keyIsDefined(SemanticsProperties.Selected), LONG, unmergedToo = false)
            Thread.sleep(1_500)
            shot("more-$label")
            if (!rule.inShell() && rule.exists(hasText("Check server"))) crashes += label
            rule.back()
            if (!rule.exists(tab("More"))) device.pressBack()
            rule.waitText("Library", timeoutMs = LONG)
        }
        if (crashes.isNotEmpty()) throw AssertionError("app restarted after opening: $crashes")
    }

    @SuppressLint("InternalInsetResource", "DiscouragedApi")
    @Test
    fun commandPaletteByPullDown() {
        rule.openTab("Chats")
        rule.waitFor(hasContentDescription("New chat"))
        val res = targetContext.resources
        val id = res.getIdentifier("status_bar_height", "dimen", "android")
        val statusBar = if (id > 0) res.getDimensionPixelSize(id) else 80
        val x = device.displayWidth / 2
        val y0 = statusBar + 30
        device.swipe(x, y0, x, y0 + (device.displayHeight * 0.45).toInt(), 60)
        rule.waitText("Search chats, notes, tasks, windows", timeoutMs = SHORT)
        shot("palette")
        rule.typeInto("Tasks")
        rule.waitText("Windows", timeoutMs = SHORT, ignoreCase = true)
        shot("palette-search")
        device.pressBack()
        if (rule.exists(hasText("Search chats, notes, tasks, windows"))) device.pressBack()
    }

    @Test
    fun serverUnreachableBanner() {
        assumeTrue("needs the host control server (run.sh)", E2eArgs.controlUrl != null)
        rule.openTab("Chats")
        rule.waitFor(hasContentDescription("New chat"))
        try {
            check(control("/reverse/off")) { "control server could not remove adb reverse" }
            device.pressHome()
            Thread.sleep(1_000)
            relaunchApp()
            rule.waitText("Can't reach", substring = true, timeoutMs = LONG)
            shot("banner")
        } finally {
            control("/reverse/on")
        }
        rule.click(hasText("Retry") and hasClickAction(), SHORT)
        rule.waitGone(hasText("is Tailscale on?", substring = true), LONG)
        shot("banner-gone")
    }
}
