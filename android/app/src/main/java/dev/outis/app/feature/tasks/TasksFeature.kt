package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import java.time.LocalDate

/** Tasks + Calendar: TickTick-style tasks; the Calendar is a view of them. */
val tasksFeature = FeatureEntry(
    key = "tasks",
    label = "Tasks",
    icon = OutisIcons.Tasks,
    content = { ctx -> TasksRoot(ctx) },
)

/**
 * How other code opens this tab (reminder notifications, deep links, other features). The arg of
 * `openFeature("tasks", arg)` is:
 * - a todo id (`"<id>"`, also `"#todo-<id>"` / `"todo-<id>"` as chat links write it): opens that task's detail;
 * - `"calendar"`: the Calendar at today; `"calendar:<yyyy-mm-dd>"`: the Calendar at that date;
 * - `"calendar:event:<uid>"`: the Calendar at that event's day with its sheet open (Today's "Next
 *   events", the Today widget, `#event-<uid>` links);
 * - `"new:<title>"`: the Tasks list with the quick-add bar holding that title (not saved until the user adds it).
 */
object TasksNav {
    const val FEATURE_KEY = "tasks"

    fun taskArg(id: String): String = id
    fun calendarArg(date: LocalDate? = null): String = if (date == null) "calendar" else "calendar:$date"
    fun eventArg(uid: String): String = dev.outis.app.core.platform.DeepLinks.eventArg(uid)

    /** Opens a task's detail on the Tasks tab. */
    fun openTask(ctx: FeatureContext, id: String) = ctx.openFeature(FEATURE_KEY, taskArg(id))

    /** Opens the Calendar (optionally at a date) on the Tasks tab. */
    fun openCalendar(ctx: FeatureContext, date: LocalDate? = null) = ctx.openFeature(FEATURE_KEY, calendarArg(date))

    /** Arg that opens Tasks with the quick-add bar prefilled with [title]. */
    fun quickAddArg(title: String): String = "new:$title"
}
