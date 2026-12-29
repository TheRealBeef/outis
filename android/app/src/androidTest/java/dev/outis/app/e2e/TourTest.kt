package dev.outis.app.e2e

import android.util.Log
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.longClick
import org.junit.Test

/**
 * The screenshot tour for design review: visits every screen and state the design system touches and
 * saves `tour__<area>_<state>.png` (dark theme; `tour__light_*` for a few key screens in the light theme).
 * Reviewers compare them with the PNGs in `android/design/web-ref/` (the web at phone width; not in
 * git, written by `android/design/web_ref.py`).
 *
 * It only captures. Every step is guarded: a missing element skips that step with a line in
 * `tour__NOTES.txt` (next to the screenshots) instead of failing. Opt-in: `e2e/run.sh --only TourTest`.
 */
class TourTest : E2eTest() {

    // Sign-in runs guarded in each test, so even that never fails the tour.
    override val needsSignIn: Boolean = false

    private val chatsDrawerButton =
        hasContentDescription("Chats") and hasClickAction() and !SemanticsMatcher.keyIsDefined(SemanticsProperties.Selected)

    /** Runs [block]; any failure becomes a note and the tour goes on. */
    private fun step(name: String, block: () -> Unit) {
        try {
            block()
        } catch (t: Throwable) {
            val why = (t.message ?: t.javaClass.simpleName).lineSequence().firstOrNull().orEmpty().take(200)
            Log.w(TAG, "tour: skipped $name: $why")
            Shots.note(NOTES, "SKIP $name: $why")
        }
    }

    /** Saves `tour__<area>_<state>.png`. */
    private fun cap(area: String, state: String) {
        rule.waitForIdleSafe()
        Thread.sleep(600)
        val clean = { s: String -> s.replace(Regex("[^A-Za-z0-9-]+"), "-").trim('-').lowercase() }
        Shots.captureAs("tour__${clean(area)}_${clean(state)}.png")
    }

    private fun begin() {
        step("sign-in") { rule.signIn() }
    }

    /** Back to the shell's tabs (closing sheets and pushed screens). */
    private fun home() {
        repeat(6) {
            if (!overlayOpen() && rule.inShell() && !rule.exists(hasContentDescription("Back") and hasClickAction())) return
            device.pressBack()
            rule.waitForIdleSafe()
        }
        if (!rule.inShell()) relaunchApp()
    }

    /**
     * A sheet, dialog or menu is open: each is its own window, so Compose sees more than one root (the shell's
     * tab bar is still found under a sheet, so inShell() alone misses it).
     */
    private fun overlayOpen(): Boolean = try {
        rule.onAllNodes(isRoot()).fetchSemanticsNodes(atLeastOneRootRequired = false).size > 1
    } catch (_: Throwable) {
        false
    }

    /**
     * Settings draws its Server card and pages only once they load; until then a scroll finds nothing
     * and a row below the fold never comes on screen (the "settings users" skip).
     */
    private fun settingsLoaded() = rule.waitFor(hasText(" setting", substring = true) and hasClickAction(), LONG)

    /** The seeded hello chat on screen with its right drawer closed (a step before may have left either). */
    private fun ensureHelloChat() {
        if (rule.exists(hasText("Background") and hasClickAction())) { device.pressBack(); rule.waitForIdleSafe() }
        if (rule.exists(hasContentDescription("More actions") and hasClickAction()) && rule.exists(hasText("Lime", substring = true))) return
        home(); rule.openTab("Chats")
        rule.click(chatsDrawerButton, SHORT)
        rule.clickText("E2E Hello chat", timeoutMs = LONG)
        rule.waitText("Lime", substring = true, timeoutMs = LONG)
        rule.hideKeyboard()
    }

    private fun more(label: String) {
        home()
        rule.openTab("More")
        rule.waitText("Library", timeoutMs = SHORT)
        rule.scrollTo(hasText(label) and hasClickAction())
        rule.click(hasText(label) and hasClickAction(), SHORT)
        rule.waitForIdleSafe()
    }

    // ── tabs ────────────────────────────────────────────────────────

    @Test
    fun tabs() {
        begin()
        step("tab chats") { home(); rule.openTab("Chats"); rule.waitFor(hasContentDescription("New chat"), SHORT); cap("tab", "chats") }
        step("tab today") {
            home(); rule.openTab("Today"); rule.waitText("Needs you", timeoutMs = LONG); cap("today", "top")
            rule.scrollTo(hasText("E2E due today")); cap("today", "tasks")
            rule.scrollTo(hasText("Recent chats")); cap("today", "scrolled")
        }
        step("today edit") {
            home(); rule.openTab("Today"); rule.waitText("Needs you", timeoutMs = LONG)
            rule.clickDesc("Edit the dashboard", SHORT); rule.waitText("Edit Today", timeoutMs = SHORT); cap("today", "edit")
            rule.click(hasText("Weather") and hasClickAction(), SHORT); rule.waitText("City", timeoutMs = SHORT); cap("today", "edit-weather")
            device.pressBack()
        }
        step("tab tasks") { home(); rule.openTab("Tasks"); rule.waitDesc("Add task", LONG); cap("tasks", "list") }
        step("tab wiki") { home(); rule.openTab("Wiki"); rule.waitText("Wiki", timeoutMs = LONG); cap("tab", "wiki") }
        step("tab more") { home(); rule.openTab("More"); rule.waitText("Library", timeoutMs = SHORT); cap("more", "list") }
        step("more scrolled") { rule.scrollTo(hasText("Notifications") and hasClickAction()); cap("more", "list-end") }
        step("more edit") {
            home(); rule.openTab("More"); rule.waitText("Library", timeoutMs = SHORT)
            rule.clickDesc("Edit More", SHORT); rule.waitText("Edit More", timeoutMs = SHORT); cap("more", "edit"); device.pressBack()
        }
        step("lookout") {
            more("Lookout"); rule.waitText("Looking at", substring = true, timeoutMs = LONG); cap("lookout", "review")
            rule.click(hasText("Tasks") and hasClickAction(), SHORT); rule.waitText("Review", timeoutMs = SHORT); cap("lookout", "pane")
        }
        step("palette quick add") {
            home(); rule.openTab("More")
            rule.click(hasContentDescription("Search") and hasClickAction(), SHORT)
            rule.typeInto("Buy milk"); Thread.sleep(800); rule.hideKeyboard()
            rule.waitText("Add as", timeoutMs = SHORT); cap("palette", "quick-add")
        }
        step("palette close") { if (rule.exists(hasContentDescription("Close") and hasClickAction())) rule.clickDesc("Close", SHORT) }
        step("palette") {
            home()
            rule.openTab("More")
            rule.click(hasContentDescription("Search") and hasClickAction(), SHORT)
            rule.waitText("Search chats, notes, tasks, windows", timeoutMs = SHORT)
            cap("palette", "empty")
            rule.typeInto("Ta")
            Thread.sleep(800)
            rule.hideKeyboard()
            cap("palette", "results")
        }
    }

    // ── chat ────────────────────────────────────────────────────────

    @Test
    fun chat() {
        begin()
        step("chat list") {
            home(); rule.openTab("Chats")
            rule.click(chatsDrawerButton, SHORT)
            rule.waitText("E2E Hello chat", timeoutMs = LONG)
            cap("chat", "list")
        }
        step("chat row sheet") {
            rule.node(hasText("E2E Seeded chat") and hasClickAction()).performTouchInput { longClick() }
            rule.waitText("Rename", timeoutMs = SHORT)
            cap("sheet", "chat-actions")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("chat messages") {
            if (!rule.exists(hasText("E2E Hello chat") and hasClickAction())) rule.click(chatsDrawerButton, SHORT)
            rule.clickText("E2E Hello chat", timeoutMs = LONG)
            rule.waitText("Lime", substring = true, timeoutMs = LONG)
            rule.hideKeyboard()
            cap("chat", "messages")
            rule.scrollTo(hasText("fake model", substring = true))
            cap("chat", "messages-top")
        }
        step("composer closed") { rule.hideKeyboard(); cap("composer", "closed") }
        step("composer popup") {
            val field = rule.node(hasSetTextAction(), rule.textFields().size - 1)
            field.performTextReplacement("")
            field.performTextInput("#")
            field.performTextInput("E2E")
            rule.waitText("Wiki, tasks, documents", timeoutMs = SHORT)
            Thread.sleep(800)
            cap("composer", "popup")
            rule.node(hasSetTextAction(), rule.textFields().size - 1).performTextReplacement("")
            rule.hideKeyboard()
        }
        step("composer plus") {
            rule.click(hasContentDescription("More tools") and hasClickAction(), SHORT)
            rule.waitText("Paste image", timeoutMs = SHORT)
            cap("composer", "plus")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("composer slash") {
            val field = rule.node(hasSetTextAction(), rule.textFields().size - 1)
            field.performTextReplacement("")
            field.performTextInput("/")
            rule.waitText("/chats", timeoutMs = SHORT)
            Thread.sleep(400)
            cap("composer", "slash")
            rule.node(hasSetTextAction(), rule.textFields().size - 1).performTextReplacement("")
            rule.hideKeyboard()
        }
        step("persona sheet") {
            val persona = (hasText("Generalist") or hasText("Persona")) and hasClickAction()
            rule.scrollTo(persona)
            rule.click(persona, SHORT)
            rule.waitText("Researcher", timeoutMs = SHORT)
            cap("sheet", "persona")
            device.pressBack()
        }
        step("model sheet") {
            val model = (hasText("fake-e2e", substring = true) or hasText("Model")) and hasClickAction()
            rule.scrollTo(model)
            rule.click(model, SHORT)
            rule.waitFor(hasText("Search models") or hasText("Refresh models") or hasContentDescription("Refresh models"), SHORT)
            cap("sheet", "model")
            device.pressBack()
        }
        step("chat drawer") {
            rule.click(hasContentDescription("Plan, Lookout and Background") and hasClickAction(), SHORT)
            rule.waitText("Lookout", timeoutMs = SHORT)
            for (t in listOf("Plan", "Lookout", "Background")) {
                step("chat drawer $t") { rule.click(hasText(t) and hasClickAction(), SHORT); cap("chat", "drawer-$t") }
            }
            device.pressBack()
        }
        step("message stats") {
            ensureHelloChat()
            val stats = hasContentDescription("Message stats", substring = true) and hasClickAction()
            rule.scrollTo(stats)
            rule.click(stats, SHORT)
            rule.waitText("Message stats", timeoutMs = SHORT)
            cap("sheet", "message-stats")
            device.pressBack()
        }
        step("answer more") {
            ensureHelloChat()
            val more = hasContentDescription("More actions") and hasClickAction() and !hasText("More")
            rule.scrollTo(hasContentDescription("Regenerate") and hasClickAction())
            rule.waitFor(more, SHORT)
            rule.click(more, SHORT, index = rule.visible(more).size - 1)
            rule.waitText("Save to wiki", timeoutMs = SHORT)
            cap("sheet", "answer-more")
            device.pressBack()
        }
        step("chat menu") {
            ensureHelloChat()
            rule.click(hasContentDescription("More actions") and hasClickAction(), SHORT)
            rule.waitText("Export as Markdown", timeoutMs = SHORT)
            cap("sheet", "chat-menu")
            device.pressBack()
        }
        step("archived chats") {
            home(); rule.openTab("Chats")
            rule.click(chatsDrawerButton, SHORT)
            rule.click(hasContentDescription("Chat list options") and hasClickAction(), SHORT)
            rule.clickText("Archived chats", timeoutMs = SHORT)
            rule.waitFor(hasText("Restore") or hasText("Nothing archived yet.") or hasText("Nothing archived matches."), LONG)
            cap("chat", "archived")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("manage chats") {
            home(); rule.openTab("Chats")
            rule.click(chatsDrawerButton, SHORT)
            rule.click(hasContentDescription("Chat list options") and hasClickAction(), SHORT)
            rule.clickText("Manage chats", timeoutMs = SHORT)
            rule.waitText("Most messages", timeoutMs = SHORT)
            cap("chat", "manage")
            rule.click(hasContentDescription("Back") and hasClickAction(), SHORT)
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("persona editor") {
            home(); rule.openTab("Chats")
            rule.click(hasContentDescription("New chat") and hasClickAction(), SHORT)
            rule.clickText("Generalist", substring = true, timeoutMs = SHORT)
            rule.clickText("Edit personas…", timeoutMs = SHORT)
            rule.waitText("Tone and instructions", timeoutMs = LONG)
            cap("chat", "persona-editor")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("wizard picker") {
            home(); rule.openTab("Chats")
            rule.click(hasContentDescription("New chat") and hasClickAction(), SHORT)
            val field = rule.node(hasSetTextAction(), rule.textFields().size - 1)
            field.performTextReplacement("/wizard")
            rule.click(hasContentDescription("Send") and hasClickAction(), SHORT)
            rule.waitText("Create", timeoutMs = LONG, ignoreCase = true)
            rule.hideKeyboard()
            cap("wizard", "picker")
            step("wizard runner") {
                rule.clickText("New persona", timeoutMs = SHORT)
                rule.waitText("Step 1 of", substring = true, timeoutMs = LONG)
                cap("wizard", "step1")
                rule.node(hasSetTextAction(), 0).performTextInput("E2E guided")
                rule.hideKeyboard()
                rule.click(hasText("Next") and hasClickAction(), SHORT)
                rule.waitText("Step 2 of", substring = true, timeoutMs = SHORT)
                cap("wizard", "step2")
                device.pressBack()
                device.pressBack()
                rule.waitText("Discard answers", timeoutMs = SHORT)
                cap("wizard", "discard")
                rule.clickText("Discard", timeoutMs = SHORT)
            }
            rule.waitForIdleSafe()
        }
        step("wizard close") {
            repeat(3) { if (rule.exists(hasText("Wizards"))) { device.pressBack(); rule.waitForIdleSafe() } }
        }
        step("new chat") {
            home(); rule.openTab("Chats")
            rule.click(hasContentDescription("New chat") and hasClickAction(), SHORT)
            rule.waitFor(hasSetTextAction(), SHORT)
            rule.hideKeyboard()
            cap("chat", "new")
        }
    }

    // ── tasks / notes ───────────────────────────────────────────────

    @Test
    fun tasksAndCalendar() {
        begin()
        step("tasks list") { home(); rule.openTab("Tasks"); rule.waitText("E2E due today", timeoutMs = LONG); cap("tasks", "today") }
        step("tasks drawer") {
            rule.clickDesc("Lists", SHORT)
            rule.waitText("Next 7 days", timeoutMs = SHORT)
            cap("tasks", "drawer")
            step("tasks new list") {
                rule.clickDesc("New list", SHORT)
                rule.waitText("Create", timeoutMs = SHORT)
                rule.hideKeyboard()
                cap("dialog", "task-new-list")
                rule.click(hasText("Cancel") and hasClickAction(), SHORT)
            }
            step("tasks inbox") {
                rule.click(hasText("Inbox") and hasClickAction() and !hasText("E2E", substring = true), SHORT)
                rule.waitText("E2E due today", timeoutMs = SHORT)
                Thread.sleep(500)
                cap("tasks", "inbox")
            }
            home(); rule.openTab("Tasks")
        }
        step("tasks ticktick") {
            rule.click(hasContentDescription("TickTick sync") and hasClickAction(), SHORT)
            rule.waitText("Sync every", timeoutMs = SHORT)
            cap("sheet", "tasks-ticktick")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("task row actions") {
            rule.waitText("E2E edit me", timeoutMs = LONG)
            rule.node(hasText("E2E edit me")).performTouchInput { longClick() }
            rule.waitText("Duplicate", timeoutMs = SHORT)
            cap("sheet", "automation-row-actions")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("task detail") {
            rule.clickText("E2E edit me", timeoutMs = LONG)
            rule.waitText("Priority", timeoutMs = LONG)
            rule.hideKeyboard()
            cap("tasks", "detail")
            step("task detail date") {
                rule.click(hasText("Date") and hasClickAction(), SHORT)
                rule.waitText("Next week", timeoutMs = SHORT)
                cap("sheet", "task-date")
                rule.click(hasText("Cancel") and hasClickAction(), SHORT)
            }
            step("task detail reminders") {
                rule.click(hasText("Reminders") and hasClickAction(), SHORT)
                rule.waitText("Add this reminder", timeoutMs = SHORT)
                cap("sheet", "task-reminders")
                device.pressBack()
                rule.waitForIdleSafe()
            }
            step("task detail end") { rule.scrollTo(hasText("Add subtask")); cap("tasks", "detail-end") }
            if (rule.exists(hasContentDescription("Close") and hasClickAction())) rule.clickDesc("Close", SHORT) else device.pressBack()
        }
        step("task quick add") {
            rule.clickDesc("Add task", SHORT)
            rule.typeInto("Tour quick add tomorrow 9am", label = "Add task")
            rule.hideKeyboard()
            cap("tasks", "quick-add")
            rule.node(hasSetTextAction() and hasText("Tour quick add tomorrow 9am")).performTextReplacement("")
            rule.hideKeyboard()
        }
        step("task completed section") {
            rule.scrollTo(hasText("COMPLETED"))
            rule.click(hasText("COMPLETED"), SHORT)
            Thread.sleep(800)
            cap("tasks", "completed-section")
        }
        step("calendar") {
            home(); rule.openTab("Tasks")
            rule.click(hasContentDescription("Calendar") and hasClickAction(), SHORT)
            rule.waitDesc("Previous", LONG)
            cap("calendar", "default")
            for (view in listOf("Month", "Day", "Week", "Agenda")) {
                step("calendar $view") {
                    val current = listOf("Agenda", "Day", "Week", "Month", "Year").firstOrNull { rule.exists(hasText(it) and hasClickAction()) }
                        ?: throw AssertionError("calendar view button not found")
                    if (current != view) {
                        rule.click(hasText(current) and hasClickAction())
                        rule.click(hasText(view) and hasClickAction(), SHORT)
                    }
                    rule.waitText(view, timeoutMs = SHORT)
                    Thread.sleep(800)
                    cap("calendar", view)
                }
            }
            step("calendar Year") {
                val current = listOf("Agenda", "Day", "Week", "Month", "Year").firstOrNull { rule.exists(hasText(it) and hasClickAction()) }
                    ?: throw AssertionError("calendar view button not found")
                rule.click(hasText(current) and hasClickAction())
                rule.click(hasText("Year") and hasClickAction(), SHORT)
                Thread.sleep(800)
                cap("calendar", "Year")
                rule.click(hasText("Year") and hasClickAction())
                rule.click(hasText("Month") and hasClickAction(), SHORT)
            }
            step("calendar unscheduled") {
                rule.click(hasText("Unscheduled") and hasClickAction(), SHORT)
                rule.waitText("All lists", timeoutMs = SHORT)
                cap("calendar", "unscheduled")
                rule.click(hasContentDescription("Close Unscheduled"), SHORT)
            }
            step("calendar search") {
                rule.click(hasText("Search") and hasClickAction(), SHORT)
                Thread.sleep(500)
                cap("calendar", "search")
                rule.click(hasText("Search") and hasClickAction(), SHORT)
            }
            step("calendar filters") {
                rule.click(hasText("Filters") and hasClickAction(), SHORT)
                rule.waitText("Tasks", timeoutMs = SHORT)
                cap("sheet", "calendar-filters")
                device.pressBack()
                rule.waitForIdleSafe()
            }
            step("calendar settings") {
                rule.scrollTo(hasText("Calendars") and hasClickAction())
                rule.click(hasText("Calendars") and hasClickAction(), SHORT)
                rule.waitText("Import .ics", timeoutMs = SHORT)
                cap("sheet", "calendar-settings")
                device.pressBack()
                rule.waitForIdleSafe()
            }
            step("calendar event") {
                rule.hideKeyboard()
                rule.scrollTo(hasText("E2E meeting", substring = true))
                rule.clickText("E2E meeting", substring = true, timeoutMs = LONG)
                rule.waitText("Open task", timeoutMs = SHORT)
                cap("sheet", "calendar-event")
                device.pressBack()
                rule.waitForIdleSafe()
            }
        }
    }

    @Test
    fun wiki() {
        begin()
        step("wiki home") {
            home(); rule.openTab("Wiki")
            Thread.sleep(800)
            cap("wiki", "list")
            rule.clickText("E2E Home", substring = true, timeoutMs = LONG)
            rule.waitDesc("Edit", LONG)
            cap("wiki", "page")
        }
        step("wiki properties open") {
            rule.click(hasContentDescription("Expand") and hasClickAction(), SHORT)
            rule.waitText("Edit properties", timeoutMs = SHORT)
            cap("wiki", "page-properties")
        }
        step("wiki outline") {
            rule.clickDesc("Outline", SHORT)
            rule.waitText("Outline", timeoutMs = SHORT)
            Thread.sleep(400)
            cap("wiki", "outline")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("wiki editor") {
            rule.clickDesc("Edit", SHORT)
            rule.waitDesc("Save", LONG)
            rule.hideKeyboard()
            cap("wiki", "editor")
            if (rule.exists(hasContentDescription("Live preview") and hasClickAction())) {
                rule.clickDesc("Live preview", SHORT)
                Thread.sleep(800)
                cap("wiki", "editor-preview")
            }
            rule.clickDesc("Back", SHORT)
            rule.waitForIdleSafe()
        }
        step("wiki graph") {
            val notTab = !hasText("More")
            rule.click(hasContentDescription("More actions") and hasClickAction() and notTab, SHORT)
            rule.click(hasText("Graph") and hasClickAction(), SHORT)
            rule.waitDesc("Reset filters", LONG)
            Thread.sleep(1500)
            cap("wiki", "graph")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("wiki tools") {
            home(); rule.openTab("Wiki")
            Thread.sleep(800)
            rule.click(hasContentDescription("More actions") and hasClickAction() and !hasText("More"), SHORT)
            rule.waitText("Review…", timeoutMs = SHORT)
            cap("wiki", "tools-menu")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("wiki template picker") {
            home(); rule.openTab("Wiki")
            rule.clickDesc("New page", LONG)
            rule.click(hasText("From template") and hasClickAction(), SHORT)
            rule.waitText("New page from template", timeoutMs = SHORT)
            Thread.sleep(800)
            cap("wiki", "template-picker")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("wiki drawer") {
            rule.clickDesc("Folders", SHORT)
            rule.waitText("All pages", timeoutMs = SHORT)
            cap("wiki", "drawer")
            device.pressBack()
            rule.waitForIdleSafe()
        }
        step("wiki daily note") {
            rule.clickDesc("Today's note", SHORT)
            rule.waitDesc("Edit", LONG)
            cap("wiki", "daily")
        }
    }

    // ── more ────────────────────────────────────────────────────────

    /** More features: (label, seeded item to open or null, text the item's screen shows). */
    private val features = listOf(
        Triple("Email", null, null),
        Triple("Library", "E2E Document", "Some text."),
        Triple("Research", null, null),
        Triple("Projects", "E2E Project", "Main document"),
        Triple("Memory", "green tea", "Edit memory"),
        Triple("Skills", null, null),
        Triple("Entities", "E2E Person", null),
        Triple("Automations", "E2E Automation", null),
        Triple("Trust", null, null),
        Triple("Workspace", "Shared", "e2e-readme.md"),
        Triple("Gallery", null, null),
        Triple("Keys", "E2E_SEED_KEY", "Reveal"),
        Triple("Archive & Trash", null, null),
        Triple("Running", null, null),
        Triple("Theme", null, null),
    )

    /** Extra screens per More feature (B5): sheets, tabs and sub-screens, each guarded. */
    private fun moreExtras(label: String) {
        val back = { if (rule.exists(hasContentDescription("Back") and hasClickAction())) rule.clickDesc("Back", SHORT) else device.pressBack() }
        when (label) {
            "Library" -> {
                step("Library doc sheet") {
                    more("Library"); rule.waitText("E2E Document", timeoutMs = LONG)
                    rule.click(hasContentDescription("More actions") and hasClickAction(), SHORT)
                    rule.waitText("Send to wiki", timeoutMs = SHORT); cap(label, "doc-sheet"); device.pressBack()
                }
                step("Library delete toast") {
                    more("Library"); rule.waitText("E2E Document", timeoutMs = LONG)
                    rule.click(hasContentDescription("More actions") and hasClickAction(), SHORT)
                    rule.clickText("Move to Trash", timeoutMs = SHORT); rule.waitText("Open Trash", timeoutMs = SHORT)
                    cap(label, "delete-toast"); rule.clickText("Undo", timeoutMs = SHORT); Thread.sleep(1_000)
                }
                step("Library archive") { more("Library"); rule.clickDesc("Archive & Trash", LONG); rule.clickText("Archive", timeoutMs = LONG); Thread.sleep(1_500); cap(label, "archive") }
                step("Library trash") { rule.clickText("Trash", timeoutMs = SHORT); Thread.sleep(1_500); cap(label, "trash") }
                step("Library select") {
                    more("Library"); rule.waitText("E2E Document", timeoutMs = LONG)
                    rule.clickText("Select", timeoutMs = SHORT); Thread.sleep(800); cap(label, "select"); rule.clickText("Cancel select", timeoutMs = SHORT)
                }
                step("Library templates") { rule.clickText("Templates", timeoutMs = SHORT); Thread.sleep(1_500); cap(label, "templates"); device.pressBack() }
                step("Library editor") {
                    rule.clickText("E2E Document", timeoutMs = LONG); rule.waitText("Some text.", substring = true, timeoutMs = LONG)
                    rule.clickDesc("Edit", SHORT); Thread.sleep(1_000); cap(label, "editor")
                    rule.clickDesc("Find and replace", SHORT); Thread.sleep(500); cap(label, "find")
                    rule.clickDesc("More actions", SHORT); rule.waitText("Word count", timeoutMs = SHORT); cap(label, "doc-more"); device.pressBack()
                    rule.clickDesc("Done", SHORT); Thread.sleep(800); back()
                }
            }
            "Research" -> {
                step("Research runs") { rule.clickText("Runs", timeoutMs = SHORT); Thread.sleep(1_500); cap(label, "runs") }
                step("Research output") {
                    rule.clickText("New", timeoutMs = SHORT); rule.clickText("Show", timeoutMs = SHORT); Thread.sleep(1_000); cap(label, "output")
                }
                step("Research guided") {
                    rule.scrollTo(hasText("New (guided)")); rule.clickText("New (guided)", timeoutMs = SHORT)
                    rule.waitText("Question", timeoutMs = SHORT); cap(label, "guided"); back()
                }
            }
            "Projects" -> {
                step("Projects files") { rule.clickText("Files", timeoutMs = SHORT); Thread.sleep(1_000); cap(label, "files") }
                step("Projects chats") {
                    rule.clickText("Chats", timeoutMs = SHORT); Thread.sleep(1_000); cap(label, "chats")
                    rule.clickText("Add a chat…", substring = true, timeoutMs = SHORT); Thread.sleep(1_000); cap(label, "add-chat"); device.pressBack()
                }
            }
            "Memory" -> {
                step("Memory select") {
                    more("Memory"); rule.clickText("Select", timeoutMs = LONG); rule.waitText("Cancel", timeoutMs = SHORT)
                    cap(label, "select"); rule.clickText("Cancel", timeoutMs = SHORT)
                }
                step("Memory add tab") { rule.clickText("Add", timeoutMs = SHORT); rule.waitText("Import", timeoutMs = SHORT); cap(label, "add") }
                step("Memory settings") {
                    rule.clickDesc("Memory settings", SHORT); rule.waitText("Memory settings", timeoutMs = SHORT); cap(label, "settings"); device.pressBack()
                }
            }
            "Skills" -> {
                step("Skills add") {
                    more("Skills"); rule.clickText("Add", timeoutMs = LONG); rule.waitText("Import URL", substring = true, timeoutMs = SHORT); cap(label, "add")
                    rule.clickText("New skill", timeoutMs = SHORT); rule.waitText("Markdown", timeoutMs = SHORT); cap(label, "new-form"); back()
                }
                step("Skills settings") {
                    more("Skills"); rule.clickDesc("Skills settings", LONG); rule.waitText("Auto-approve skills", timeoutMs = SHORT)
                    cap(label, "settings"); device.pressBack()
                }
                step("Skills select") {
                    more("Skills"); rule.clickText("Select", timeoutMs = LONG); rule.waitText("Move non-passing to Trash", timeoutMs = SHORT)
                    cap(label, "select"); rule.clickText("Cancel", timeoutMs = SHORT)
                }
            }
            "Trust" -> {
                step("Trust new memories") { more("Trust"); rule.clickText("New memories", timeoutMs = LONG); Thread.sleep(1_500); cap(label, "new-memories"); back() }
                step("Trust rules") { more("Trust"); rule.clickText("Rules", timeoutMs = LONG); Thread.sleep(1_500); cap(label, "rules"); back() }
                step("Trust more sheet") {
                    more("Trust"); rule.clickDesc("More actions", LONG); rule.waitText("Group by origin", timeoutMs = SHORT)
                    cap(label, "more-sheet"); device.pressBack()
                }
            }
            "Entities" -> {
                step("Entities export sheet") {
                    more("Entities"); rule.clickDesc("More actions", LONG); rule.waitText("Export / import", timeoutMs = SHORT)
                    cap(label, "export-sheet"); device.pressBack()
                }
                step("Entities phone contacts") {
                    more("Entities"); rule.clickDesc("More actions", LONG); rule.clickText("Phone contacts (CardDAV)…", timeoutMs = SHORT)
                    rule.waitText("New phone password", timeoutMs = SHORT); cap(label, "phone-contacts"); device.pressBack()
                }
            }
            "Workspace" -> {
                step("Workspace select") {
                    more("Workspace"); rule.clickDesc("Select", LONG); rule.waitText("Cancel", timeoutMs = SHORT); cap(label, "select")
                    rule.clickText("Cancel", timeoutMs = SHORT)
                }
            }
            "Automations" -> {
                step("Automations templates") {
                    more("Automations"); rule.clickText("New automation", timeoutMs = LONG); rule.waitText("Blank form", timeoutMs = SHORT)
                    cap(label, "new-sheet")
                    rule.clickText("From a template", timeoutMs = SHORT); rule.waitText("What should it help with?", timeoutMs = LONG, ignoreCase = true)
                    cap(label, "templates"); back()
                }
                step("Automations activity") { more("Automations"); rule.clickDesc("Activity", LONG); Thread.sleep(1_500); cap(label, "activity") }
                step("Automations blank form") {
                    more("Automations"); rule.click(hasText("Automations") and hasClickAction(), LONG); rule.clickText("New automation", timeoutMs = LONG); rule.clickText("Blank form", timeoutMs = SHORT)
                    rule.waitText("Draft with AI", timeoutMs = LONG); Thread.sleep(500); cap(label, "form"); back()
                }
                step("Automations form delivery") {
                    more("Automations"); rule.click(hasText("Automations") and hasClickAction(), LONG); rule.clickText("New automation", timeoutMs = LONG); rule.clickText("Blank form", timeoutMs = SHORT)
                    rule.waitText("Draft with AI", timeoutMs = LONG); rule.scrollTo(hasText("Delivery", ignoreCase = true)); Thread.sleep(500); cap(label, "form-delivery"); back()
                }
                step("Automations review for updates") {
                    more("Automations"); rule.clickDesc("More actions", LONG); rule.clickText("Review for updates", timeoutMs = SHORT)
                    rule.waitText("Start review", timeoutMs = LONG); cap(label, "review"); back()
                }
            }
            "Keys" -> {
                step("Keys trash") { more("Keys"); rule.clickText("Trash", timeoutMs = LONG); Thread.sleep(1_000); cap(label, "trash") }
                step("Keys audit") { rule.clickText("Audit log", timeoutMs = SHORT); Thread.sleep(1_000); cap(label, "audit") }
            }
            "Gallery" -> {
                step("Gallery filters") {
                    more("Gallery"); rule.clickText("Filters", timeoutMs = LONG); rule.waitText("Source and order", timeoutMs = SHORT)
                    cap(label, "filters"); device.pressBack()
                }
                step("Gallery albums") { rule.clickText("Albums", timeoutMs = SHORT); Thread.sleep(1_000); cap(label, "albums") }
                step("Gallery create") {
                    rule.clickText("Create", timeoutMs = SHORT); rule.waitText("Pick a template", timeoutMs = SHORT); cap(label, "create")
                    rule.clickText("Pick a template", timeoutMs = SHORT); Thread.sleep(1_500); cap(label, "templates"); device.pressBack()
                }
                step("Gallery AI tagging") { rule.clickText("AI tagging", timeoutMs = SHORT); rule.waitText("Start AI tag", timeoutMs = SHORT); cap(label, "tagging") }
            }
            "Archive & Trash" -> {
                step("Trash sheet") {
                    more("Archive & Trash"); rule.clickText("Trash", timeoutMs = SHORT); Thread.sleep(1_500)
                    val row = hasText("days left", substring = true) and hasClickAction()
                    if (!rule.exists(row)) throw AssertionError("trash is empty in the seed")
                    rule.click(row, SHORT); rule.waitText("Delete forever", timeoutMs = SHORT); cap(label, "sheet"); device.pressBack()
                }
                step("Trash empty confirm") {
                    more("Archive & Trash"); rule.clickText("Trash", timeoutMs = SHORT); Thread.sleep(1_500)
                    if (!rule.exists(hasText("Empty trash") and hasClickAction())) throw AssertionError("trash is empty in the seed")
                    rule.clickText("Empty trash", timeoutMs = LONG); Thread.sleep(800); cap(label, "empty-confirm")
                    rule.clickText("Cancel", timeoutMs = SHORT)
                }
            }
        }
    }

    @Test
    fun moreFeatures() {
        begin()
        for ((label, item, detail) in features) {
            step("$label list") {
                more(label)
                Thread.sleep(1_500)
                cap(label, "list")
            }
            if (item != null) {
                step("$label item") {
                    rule.scrollTo(hasText(item, substring = true))
                    rule.clickText(item, substring = true, timeoutMs = LONG)
                    if (detail != null) rule.waitText(detail, substring = true, timeoutMs = LONG) else Thread.sleep(1_500)
                    rule.hideKeyboard()
                    cap(label, "item")
                }
            }
            if (label == "Research") step("Research topics") { rule.clickText("Topics", timeoutMs = SHORT); cap(label, "topics") }
            moreExtras(label)
            if (label == "Email") step("Email settings") {
                rule.clickDesc("Email settings", SHORT)
                rule.waitText("Newsletter Unsubscribe", timeoutMs = LONG)
                runCatching { rule.waitText("No mail account yet.", timeoutMs = LONG) }
                runCatching { rule.waitText("No email rules yet.", timeoutMs = LONG) }
                cap(label, "settings")
                rule.clickText("Scheduled", timeoutMs = SHORT)
                Thread.sleep(1_500)
                cap(label, "scheduled")
                rule.clickDesc("Back", SHORT)
                rule.clickText("Newsletter Unsubscribe", timeoutMs = SHORT)
                Thread.sleep(2_000)
                cap(label, "unsubscribe")
                rule.clickDesc("Back", SHORT)
                rule.clickDesc("Back", SHORT)
            }
            if (label == "Email") step("Email account wizard") {
                rule.clickDesc("Email settings", SHORT)
                rule.clickText("Add account", timeoutMs = LONG)
                rule.waitText("Which provider?", timeoutMs = LONG, ignoreCase = true)
                cap(label, "account-wizard")
                device.pressBack()
                rule.waitForIdleSafe()
                rule.clickDesc("Back", SHORT)
            }
            if (label == "Email") step("Email reader") {
                val msg = hasText("E2E", substring = true) and hasClickAction()
                if (!rule.exists(msg)) throw AssertionError("no message to open (no mail account in the seed)")
                rule.click(msg, SHORT)
                Thread.sleep(1_000)
                cap(label, "reader")
            }
        }
    }

    // ── settings ────────────────────────────────────────────────────

    @Test
    fun settingsPages() {
        begin()
        step("settings home") { more("Settings"); rule.waitText("This device", substring = true, timeoutMs = LONG, ignoreCase = true); cap("settings", "home") }
        step("settings home end") { rule.scrollTo(hasText("API level", substring = true)); cap("settings", "home-end") }
        step("settings search") {
            rule.typeInto("theme", label = "Search settings")
            Thread.sleep(800)
            rule.hideKeyboard()
            cap("settings", "search")
            rule.typeInto("", label = "theme")
        }
        step("settings app") {
            more("Settings")
            rule.clickText("App", timeoutMs = LONG)
            rule.waitText("Server URLs", substring = true, timeoutMs = SHORT, ignoreCase = true)
            cap("settings", "app")
            rule.scrollTo(hasText("Stay connected", substring = true, ignoreCase = true)); cap("settings", "app-connection")
            rule.scrollTo(hasText("Export logs")); cap("settings", "app-end")
        }
        step("settings account") {
            more("Settings")
            rule.click(hasText("Account") and hasClickAction(), SHORT)
            rule.waitText("Devices", substring = true, timeoutMs = LONG, ignoreCase = true)
            Thread.sleep(1_000)
            cap("settings", "account")
            rule.scrollTo(hasText("Sign out and change server")); cap("settings", "account-end")
        }
        step("settings server page") {
            more("Settings")
            val page = hasText(" settings", substring = true) and hasClickAction()
            rule.scrollTo(page)
            rule.click(page, LONG)
            Thread.sleep(1_000)
            cap("settings", "server-page")
        }
        step("settings edit dialog") {
            val row = hasClickAction() and SemanticsMatcher.keyIsDefined(SemanticsProperties.Text) and
                !SemanticsMatcher.keyIsDefined(SemanticsProperties.ToggleableState) and !hasContentDescription("Back")
            val sorted = rule.visible(row).sortedBy { it.boundsInWindow.top }
            val i = sorted.indexOfFirst { it.boundsInWindow.top > 300f }
            if (i < 0) throw AssertionError("no editable row")
            rule.node(row, i).performClick()
            Thread.sleep(800)
            cap("settings", "edit-dialog")
            device.pressBack()
        }
        step("settings preferences") {
            more("Settings")
            rule.scrollTo(hasText("Your preferences") and hasClickAction())
            rule.clickText("Your preferences", timeoutMs = SHORT)
            rule.waitText("Include memories in chat context", timeoutMs = LONG)
            cap("settings", "preferences")
            rule.scrollTo(hasText("Week starts on", substring = true)); cap("settings", "preferences-end")
        }
        step("settings server notifications") {
            more("Settings")
            val page = hasText("Notifications") and hasClickAction()
            settingsLoaded()
            rule.scrollTo(page); rule.click(page, LONG)
            rule.waitText("Channels", timeoutMs = LONG, ignoreCase = true)
            cap("settings", "server-notifications")
            rule.scrollTo(hasText("Notification log", substring = true)); cap("settings", "server-notifications-log")
        }
        step("settings change password") {
            more("Settings")
            rule.click(hasText("Account") and hasClickAction(), SHORT)
            rule.scrollTo(hasText("Update password", substring = true)); cap("settings", "change-password")
        }
        listOf(
            "Set up" to "setup", "Hosts" to "hosts", "Models" to "models", "Roles" to "roles", "Tools" to "tools",
            "System prompt" to "prompt", "Decision log" to "decisions", "Personas" to "personas", "Integrations" to "integrations",
            "Users" to "users", "API tokens & webhooks" to "tokens", "Data" to "data", "Terminal logs" to "logs",
            "TickTick" to "ticktick",
        ).forEach { (label, key) ->
            step("settings $key") {
                more("Settings")
                val row = hasText(label) and hasClickAction()
                settingsLoaded()
                rule.scrollTo(row); rule.click(row, LONG)
                Thread.sleep(1_500)
                cap("settings", key)
            }
        }
        step("theme colours") {
            more("Theme")
            rule.scrollTo(hasText("Edit colours") and hasClickAction())
            rule.clickText("Edit colours", timeoutMs = SHORT)
            rule.waitText("Base colours", substring = true, timeoutMs = SHORT, ignoreCase = true)
            cap("theme", "colours")
            device.pressBack()
            rule.scrollTo(hasText("Style") ); cap("theme", "style")
        }
        step("notifications center") {
            more("Notifications")
            rule.waitText("Your recent actions", timeoutMs = SHORT); cap("notifications", "feed")
            rule.click(hasText("Your recent actions") and hasClickAction(), SHORT); cap("notifications", "toasts")
        }
        step("trash tidy menu") {
            more("Archive & Trash"); rule.clickDesc("More actions", SHORT); rule.waitText("Tidy library documents", timeoutMs = SHORT); cap("trash", "menu"); device.pressBack()
        }
        step("notifications") {
            more("Notifications")
            rule.clickDesc("Phone notifications", SHORT)
            rule.waitText("Permission", substring = true, timeoutMs = SHORT, ignoreCase = true)
            cap("settings", "notifications")
            rule.scrollTo(hasText("Check now")); Thread.sleep(500); cap("settings", "notifications-end")
        }
    }

    // ── light ───────────────────────────────────────────────────────

    @Test
    fun lightTheme() {
        begin()
        var switched = false
        step("light switch") {
            more("Theme")
            rule.waitText("Built-in", timeoutMs = LONG, ignoreCase = true)
            rule.scrollTo(hasText("Light") and hasClickAction())
            rule.click(hasText("Light") and hasClickAction(), SHORT)
            Thread.sleep(1_500)
            switched = true
            cap("light", "theme")
        }
        if (switched) {
            step("light more") { home(); rule.openTab("More"); rule.waitText("Library", timeoutMs = SHORT); cap("light", "more") }
            step("light today") { home(); rule.openTab("Today"); rule.waitText("Needs you", timeoutMs = LONG); cap("light", "today") }
            step("light tasks") { home(); rule.openTab("Tasks"); rule.waitDesc("Add task", LONG); cap("light", "tasks") }
            step("light chat") {
                home(); rule.openTab("Chats")
                rule.click(chatsDrawerButton, SHORT)
                rule.clickText("E2E Hello chat", timeoutMs = LONG)
                rule.waitText("Lime", substring = true, timeoutMs = LONG)
                rule.hideKeyboard()
                cap("light", "chat")
            }
            step("light settings") { more("Settings"); rule.waitText("This device", substring = true, timeoutMs = LONG, ignoreCase = true); cap("light", "settings") }
            step("light settings app") { rule.clickText("App", timeoutMs = LONG); Thread.sleep(800); cap("light", "settings-app") }
        }
        step("restore theme") {
            more("Theme")
            rule.waitText("Built-in", timeoutMs = LONG, ignoreCase = true)
            rule.scrollTo(hasText("Real Beef") and hasClickAction())
            rule.click(hasText("Real Beef") and hasClickAction(), SHORT)
            Thread.sleep(1_000)
        }
    }

    private companion object {
        const val NOTES = "tour__NOTES.txt"
    }
}
