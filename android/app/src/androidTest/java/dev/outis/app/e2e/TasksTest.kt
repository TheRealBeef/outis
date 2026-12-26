package dev.outis.app.e2e

import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performTextReplacement
import androidx.test.uiautomator.By
import org.junit.Test

/** Tasks against the seeded items (e2e/seed.py): due today, overdue, a checklist, a timed one. */
class TasksTest : E2eTest() {

    private fun openTasks() {
        rule.openTab("Tasks")
        rule.waitDesc("Add task")
    }

    @Test
    fun seededTasksShown() {
        openTasks()
        rule.waitText("E2E due today", timeoutMs = LONG)
        rule.waitText("E2E overdue")
        rule.waitText("E2E checklist")
        rule.waitText("OVERDUE")
        shot("today-view")
    }

    @Test
    fun swipeCompletesThenUndo() {
        openTasks()
        rule.waitText("E2E swipe me", timeoutMs = LONG)
        val o = device.findObject(By.text("E2E swipe me")) ?: throw AssertionError("row not found by UiAutomator")
        val b = o.visibleBounds
        device.swipe(maxOf(b.left - 40, 20), b.centerY(), device.displayWidth - 20, b.centerY(), 25)
        rule.waitText("Completed", substring = true, timeoutMs = SHORT)
        shot("completed-snackbar")
        rule.click(hasText("Undo") and hasClickAction(), SHORT)
        rule.waitText("E2E swipe me", timeoutMs = LONG)
        shot("undone")
    }

    @Test
    fun quickAddCreatesTask() {
        openTasks()
        rule.clickDesc("Add task")
        rule.typeInto("E2E quick added", label = "Add task")
        shot("quick-add")
        rule.click(hasContentDescription("Add task") and hasClickAction(), SHORT)
        Thread.sleep(1500)
        if (rule.exists(hasContentDescription("Remove", substring = true) and hasClickAction())) {
            shot("quick-add-chip")
            rule.click(hasContentDescription("Add task") and hasClickAction(), SHORT)
        }
        rule.waitText("Task added", timeoutMs = LONG)
        // Quick add from the Today view pre-sets the date to today (the "Today" chip), so the new task shows in
        // this view. (Task rows carry their list name, so a "Inbox" text match would hit a row, not the lists
        // drawer.) The TickTick banner and sections push the new row below the fold: scroll to it.
        rule.waitUntil(LONG) { rule.scrollTo(hasText("E2E quick added")); rule.exists(hasText("E2E quick added")) }
        rule.waitText("E2E quick added", timeoutMs = SHORT)
        shot("in-today")
    }

    @Test
    fun detailSheetEditSaves() {
        openTasks()
        rule.clickText("E2E edit me", timeoutMs = LONG)
        rule.waitText("Priority", timeoutMs = LONG)
        shot("detail")
        val title = hasSetTextAction() and hasText("E2E edit me")
        rule.waitFor(title, SHORT)
        rule.node(title).performTextReplacement("E2E edited")
        rule.node(hasSetTextAction() and hasText("E2E edited")).performImeAction()
        rule.clickDesc("Close", SHORT)
        rule.waitText("E2E edited", timeoutMs = LONG)
        shot("edited")
        rule.clickText("E2E edited")
        rule.waitFor(hasSetTextAction() and hasText("E2E edited"), LONG)
        rule.node(hasSetTextAction() and hasText("E2E edited")).performTextReplacement("E2E edit me")
        rule.node(hasSetTextAction() and hasText("E2E edit me")).performImeAction()
        rule.clickDesc("Close", SHORT)
    }

    @Test
    fun calendarAgendaWeekMonth() {
        openTasks()
        rule.click(hasContentDescription("Calendar") and hasClickAction())
        rule.waitText("Calendar", timeoutMs = LONG)
        rule.waitDesc("Previous", LONG)
        shot("calendar-default")
        for (view in listOf("Agenda", "Week", "Month", "Agenda")) {
            val current = listOf("Agenda", "Day", "Week", "Month", "Year").firstOrNull {
                rule.exists(hasText(it) and hasClickAction())
            } ?: throw AssertionError("calendar view button not found")
            if (current != view) {
                rule.click(hasText(current) and hasClickAction())
                rule.click(hasText(view) and hasClickAction(), SHORT)
            }
            rule.waitText(view, timeoutMs = SHORT)
            Thread.sleep(800)
            shot("calendar-$view")
        }
        rule.waitText("E2E meeting", substring = true, timeoutMs = LONG)
        shot("agenda-meeting")
    }

    @Test
    fun completedShowMorePages() {
        openTasks()
        if (rule.exists(hasContentDescription("Lists") and hasClickAction())) rule.clickDesc("Lists")
        rule.clickScrolled(hasText("E2E Done list") and hasClickAction())
        rule.click(hasText("COMPLETED", substring = true) and hasClickAction(), LONG)
        rule.waitText("E2E done 54", timeoutMs = LONG)
        rule.scrollTo(hasText("Show more") and hasClickAction())
        rule.waitFor(hasText("Show more") and hasClickAction(), SHORT)
        shot("completed-first-page")
        rule.click(hasText("Show more") and hasClickAction(), SHORT)
        rule.waitUntil(LONG) { rule.scrollTo(hasText("E2E done 00")); rule.exists(hasText("E2E done 00")) }
        rule.waitGone(hasText("Show more") and hasClickAction(), LONG)
        shot("completed-all")
    }
}
