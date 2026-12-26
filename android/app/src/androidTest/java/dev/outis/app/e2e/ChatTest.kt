package dev.outis.app.e2e

import android.content.ClipboardManager
import android.content.Context
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.hasScrollAction
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Chat against the fake model (e2e/fake_llm.py): its replies are picked by the message
 * ("hello", "think", "tool", "approve", "slow").
 */
class ChatTest : E2eTest() {

    private val composer get() = hasSetTextAction()
    private val send = hasContentDescription("Send") and hasClickAction()
    private val stop = hasContentDescription("Stop") and hasClickAction()

    /** The chat top bar's drawer button, not the bottom tab of the same name. */
    private val chatsDrawerButton =
        hasContentDescription("Chats") and hasClickAction() and !SemanticsMatcher.keyIsDefined(SemanticsProperties.Selected)

    private fun newChat() {
        rule.openTab("Chats")
        rule.click(hasContentDescription("New chat") and hasClickAction())
        rule.waitText("New chat", timeoutMs = SHORT)
        rule.waitFor(composer)
    }

    private fun sendMessage(text: String) {
        val fields = rule.textFields()
        assertTrue("no composer text field", fields.isNotEmpty())
        rule.node(composer, fields.size - 1).performTextReplacement(text)
        rule.click(send, SHORT)
    }

    @Test
    fun helloStreamsMarkdownTableAndCode() {
        newChat()
        shot("new-chat")
        sendMessage("hello")
        rule.waitText("Lime", substring = true, timeoutMs = LONG)
        rule.waitText("Apple", substring = true)
        shot("reply-end")
        rule.scrollTo(hasText("fake model", substring = true))
        rule.waitText("fake model", substring = true, timeoutMs = SHORT)
        rule.waitText("def greet", substring = true, timeoutMs = SHORT)
        shot("hello-rendered")
        copyCodeBlock()
    }

    /**
     * The code block's header (MessageViews CodeBlockWithHeader) has the language and a copy
     * button labelled "Copy code". The clipboard is read on the main thread while the app has
     * focus (since API 29 only the focused app may read it).
     */
    private fun copyCodeBlock() {
        val copy = hasContentDescription("Copy code") and hasClickAction()
        rule.scrollTo(copy)
        rule.clickScrolled(copy, SHORT)
        var clip = ""
        try {
            rule.waitUntil(SHORT) {
                instrumentation.runOnMainSync {
                    val cm = targetContext.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    clip = cm.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(targetContext)?.toString().orEmpty()
                }
                clip.contains("def greet")
            }
        } catch (_: Throwable) {
        }
        shot("code-copied")
        assertTrue("clipboard should hold the code, got: ${clip.take(80)}", clip.contains("def greet"))
    }

    @Test
    fun thinkShowsCollapsibleThinking() {
        newChat()
        sendMessage("think")
        rule.waitText("answer is 4", substring = true)
        val thinking = hasText("Thinking", substring = true) or hasText("Thought for", substring = true)
        rule.waitFor(thinking)
        shot("thinking-collapsed")
        rule.click(hasText("Thinking") or hasText("Thought for", substring = true))
        rule.waitText("step by step", substring = true, timeoutMs = SHORT)
        shot("thinking-open")
    }

    @Test
    fun toolRowOpensSheet() {
        newChat()
        sendMessage("tool")
        rule.waitText("Tool finished", substring = true)
        val row = hasText("find_tasks", substring = true)
        rule.waitFor(row)
        shot("tool-rows")
        rule.click(row)
        rule.waitFor(hasText("Input") or hasText("Output") or hasText("Raw result") or hasText("Arguments", ignoreCase = true), SHORT)
        shot("tool-sheet")
        device.pressBack()
    }

    @Test
    fun approveCardAllowThisTimeResumes() {
        newChat()
        sendMessage("approve")
        rule.waitText("Allow this time", timeoutMs = LONG)
        shot("approval-card")
        rule.clickScrolled(hasText("Allow this time") and hasClickAction())
        rule.waitText("Added E2E approved task", substring = true, timeoutMs = LONG)
        shot("approval-resumed")
    }

    @Test
    fun slowThenStopKeepsPartialReply() {
        newChat()
        sendMessage("slow")
        rule.waitText("word3", substring = true, timeoutMs = LONG)
        rule.click(stop, SHORT)
        shot("stopped")
        rule.waitGone(stop, SHORT)
        // The fake model would reach word40 at 8 s; give it longer, then check it never came.
        Thread.sleep(10_000)
        assertTrue("partial reply kept", rule.exists(hasText("word1", substring = true)) ||
            rule.exists(hasText("word1", substring = true), unmerged = true))
        assertFalse("reply should have stopped", rule.exists(hasText("word40", substring = true)) ||
            rule.exists(hasText("word40", substring = true), unmerged = true))
        shot("partial-kept")
    }

    @Test
    fun slowThenHomeAndBackReattaches() {
        newChat()
        sendMessage("slow")
        rule.waitText("word2", substring = true, timeoutMs = LONG)
        device.pressHome()
        Thread.sleep(2_000)
        relaunchApp()
        rule.waitText("word40", substring = true, timeoutMs = LONG)
        shot("reattached")
    }

    @Test
    fun chatListRenameDeleteUndo() {
        rule.openTab("Chats")
        rule.click(chatsDrawerButton)
        rule.waitText("E2E Seeded chat", timeoutMs = LONG)
        shot("chat-list")
        rule.node(hasText("E2E Seeded chat")).performTouchInput { longClick() }
        rule.clickText("Rename", timeoutMs = SHORT)
        rule.waitText("Rename chat", timeoutMs = SHORT)
        rule.node(hasSetTextAction()).performTextReplacement("E2E Renamed chat")
        rule.click(hasText("Save") and hasClickAction(), SHORT)
        rule.waitText("E2E Renamed chat", timeoutMs = LONG)
        shot("renamed")
        rule.node(hasText("E2E Renamed chat")).performTouchInput { longClick() }
        rule.waitText("Move to folder", timeoutMs = SHORT)
        rule.scrollTo(hasText("Move to Trash") and hasClickAction())
        rule.click(hasText("Move to Trash") and hasClickAction(), SHORT)
        rule.waitText("Chat moved to Trash", substring = true, timeoutMs = SHORT)
        shot("deleted")
        rule.click(hasText("Undo") and hasClickAction(), SHORT)
        rule.waitText("E2E Renamed chat", timeoutMs = LONG)
        shot("undone")
        rule.node(hasText("E2E Renamed chat")).performTouchInput { longClick() }
        rule.clickText("Rename", timeoutMs = SHORT)
        rule.node(hasSetTextAction()).performTextReplacement("E2E Seeded chat")
        rule.click(hasText("Save") and hasClickAction(), SHORT)
    }

    /** Scrolls a horizontally scrolling row (the chat header's pills) to [m]. */
    private fun toolbarTo(m: SemanticsMatcher) {
        if (rule.exists(m)) return
        val rows = rule.onAllNodes(hasScrollAction()).fetchSemanticsNodes()
        for (i in rows.indices.reversed()) {
            try {
                rule.onAllNodes(hasScrollAction())[i].performScrollToNode(m)
                if (rule.exists(m)) return
            } catch (_: Throwable) {
            }
        }
    }

    @Test
    fun composerModelPersonaPlanAndTriggers() {
        newChat()
        val model = (hasText("fake-e2e", substring = true) or hasText("Model")) and hasClickAction()
        toolbarTo(model)
        rule.click(model)
        rule.waitFor(hasText("Search models") or hasText("Refresh models") or hasContentDescription("Refresh models"), SHORT)
        shot("model-sheet")
        device.pressBack()
        rule.waitGone(hasText("Search models"), SHORT)

        val persona = (hasText("Generalist") or hasText("Persona")) and hasClickAction()
        rule.click(persona)
        rule.waitText("Plan first", timeoutMs = SHORT)
        shot("persona-sheet")
        device.pressBack()

        val plan = hasText("Plan") and hasClickAction()
        fun planState() = rule.node(plan).fetchSemanticsNode().config.getOrNull(SemanticsProperties.ToggleableState)
            ?: rule.node(plan).fetchSemanticsNode().config.getOrNull(SemanticsProperties.Selected)
        val before = planState()
        rule.click(plan)
        val after = planState()
        shot("plan-toggled")
        if (before != null && after != null) assertTrue("Plan should toggle", before != after)
        rule.click(plan)

        rule.click(hasContentDescription("More tools") and hasClickAction(), SHORT)
        rule.waitText("Paste image", timeoutMs = SHORT)
        shot("plus-popup")
        device.pressBack()
        rule.waitGone(hasText("Paste image"), SHORT)

        // Trigger popup on '#': only a typed '#' arms it (a pasted or replaced text never does), so the '#' goes
        // in as its own keystroke, then the query as one committed word.
        val field = rule.node(composer, rule.textFields().size - 1)
        field.performTextReplacement("")
        field.performTextInput("#")
        field.performTextInput("E2E")
        rule.waitText("Wiki, tasks, documents", timeoutMs = SHORT)
        rule.waitText("E2E", substring = true, timeoutMs = LONG)
        shot("hash-popup")
        rule.node(composer, rule.textFields().size - 1).performTextReplacement("")
        rule.node(composer, rule.textFields().size - 1).performTextInput("/")
        rule.waitText("/chats", timeoutMs = SHORT)
        shot("slash-popup")
        rule.node(composer, rule.textFields().size - 1).performTextReplacement("/nosuchcommand")
        rule.click(send, SHORT)
        rule.waitText("Unknown command /nosuchcommand", timeoutMs = SHORT)
        rule.node(composer, rule.textFields().size - 1).performTextReplacement("")
    }

    @Test
    fun archivedChatsView() {
        rule.openTab("Chats")
        rule.click(chatsDrawerButton)
        rule.click(hasContentDescription("Chat list options") and hasClickAction(), LONG)
        rule.clickText("Archived chats", timeoutMs = SHORT)
        rule.waitFor(hasText("Restore") or hasText("Nothing archived yet.") or hasText("Nothing archived matches."), LONG)
        shot("archived")
        device.pressBack()
    }

    @Test
    fun rightDrawerTabs() {
        rule.openTab("Chats")
        rule.click(chatsDrawerButton)
        rule.clickText("E2E Hello chat", timeoutMs = LONG)
        rule.click(hasContentDescription("Plan, Lookout and Background") and hasClickAction())
        rule.waitText("Lookout", timeoutMs = SHORT)
        for (t in listOf("Plan", "Lookout", "Background")) {
            rule.click(hasText(t) and hasClickAction(), SHORT)
            shot("drawer-$t")
        }
        device.pressBack()
    }
}
