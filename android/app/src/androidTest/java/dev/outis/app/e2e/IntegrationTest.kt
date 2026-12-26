package dev.outis.app.e2e

import android.content.ComponentName
import android.content.Intent
import android.net.Uri
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.test.uiautomator.By
import org.junit.Test

/** Android integration: share target, deep link, rotation. */
class IntegrationTest : E2eTest() {

    @Test
    fun shareTextToNewChatPrefillsComposer() {
        val text = "E2E shared text ${System.currentTimeMillis() % 100000}"
        val send = Intent(Intent.ACTION_SEND).apply {
            component = ComponentName(targetContext.packageName, "dev.outis.app.feature.share.ShareActivity")
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        targetContext.startActivity(send)
        // The share sheet is its own activity, driven with UiAutomator. Its Compose frames run on the test rule's
        // clock, which only advances while the rule waits: poll through rule.waitUntil, not device.wait (with that
        // the sheet never drew).
        try {
            rule.waitUntil(LONG) { device.hasObject(By.text("Share to Outis")) && device.hasObject(By.text("New chat")) }
        } catch (t: Throwable) {
            throw IllegalStateException("share sheet did not appear", t)
        }
        shot("share-sheet")
        val newChat = device.findObject(By.text("New chat")) ?: throw AssertionError("'New chat' option missing")
        newChat.click()
        try {
            rule.waitFor(hasSetTextAction() and hasText(text, substring = true), LONG)
            shot("composer-prefilled")
        } finally {
            relaunchApp()
        }
    }

    @Test
    fun deepLinkOpensCalendar() {
        val view = Intent(Intent.ACTION_VIEW, Uri.parse("outis://tasks/calendar")).apply {
            setPackage(targetContext.packageName)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        try {
            targetContext.startActivity(view)
            rule.waitText("Calendar", timeoutMs = LONG)
            rule.waitDesc("Previous", LONG)
            rule.waitFor(hasContentDescription("Task lists"), SHORT)
            shot("calendar-from-link")
        } finally {
            // MainActivity took the VIEW intent (setIntent); hand it the scenario's launch intent back, or the
            // test rule cannot close the activity.
            relaunchApp()
        }
    }

    @Test
    fun rotateChatScreenNoCrash() {
        rule.openTab("Chats")
        rule.waitFor(hasContentDescription("New chat"))
        try {
            device.setOrientationLeft()
            Thread.sleep(1_500)
            rule.waitFor(hasContentDescription("New chat"), LONG)
            shot("landscape")
            device.setOrientationNatural()
            Thread.sleep(1_500)
            rule.waitFor(hasContentDescription("New chat"), LONG)
            shot("portrait")
        } finally {
            device.setOrientationNatural()
            device.unfreezeRotation()
        }
    }
}
