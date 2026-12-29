---
area: tasks
title: Tasks and calendar
summary: "Tasks window (lists, dates, time spans, repeats, checklists; optional TickTick sync); its Calendar view shows dated tasks plus read-only subscribed calendars; reminder delivery."
size_goal_exceeded: "the window (boards, folders, filters) and its agent tools read best on one page."
---
# Tasks and calendar

Tasks window (lists, dates, time spans, repeats, checklists; optional TickTick sync); its Calendar view shows dated tasks plus read-only subscribed calendars; reminder delivery.

## What it is

- **One item type, like TickTick**: everything you plan is a task. A task may have no date (unscheduled), a date (all-day, one or more days), a time, or a time span (start to due: a meeting 15:00-16:00). There are no separate Outis events.
- **Tasks**: lists, folders, sections, subtasks, checklists, notes lists. Stored in Outis, complete on their own; the optional TickTick integration (Settings > Integrations) syncs both ways.
- **Calendar**: a view of the Tasks window (not a window of its own); shows your dated tasks on its timeline and all-day bar, plus **subscribed calendars** (CalDAV accounts, imported `.ics` files, holidays / birthdays feeds): a separate read-only layer.
- **Reminders**: on tasks (`15m before`, `at time`, all-day `9:00`); delivery: [[#Reminder delivery]].

## Where in the UI

- Tasks stripe icon (shortcut `open_tasks`, Ctrl+Alt+C): the left column has **Calendar** first, then the smart lists (Today, Tomorrow, Next 7 days, Inbox, All, Completed, Notes), your lists and folders; the list views have a quick-add row and a detail panel. It reopens on the view you left.
- Header (TickTick connected only): sync state ("Synced ..." / "Sync error"), **Sync**.
- **Calendar** view (left column > Calendar, `/open calendar`, the `/calendar` address): Week / Month / Year / Agenda, Quick add, filter chips (lists, subscribed calendars), toolbar **Unscheduled** (a panel of undated tasks; a sheet at phone width). Esc closes its inner layers, then the window.
- Calendar Settings (the gear in the Calendar toolbar): subscribed calendars (rename, colour, remove), **Import .ics**, Export, Week starts on, **Sync now** (CalDAV).
- The window's gear: [[#Settings]].
- Chat `#todo-<id>` links open the task; `#event-<uid>` opens a subscribed event on the calendar.

## What you can do

- Commands ([[Manual/Reference/Slash commands]]): `/todo`, `/open tasks`, `/open calendar`. Shortcut `open_tasks`: [[Manual/Reference/Shortcuts]].

### Coming up

- Today, Tomorrow and Next 7 days show a **Coming up** section above the tasks: open goals and deadlines from the Timelines of your entities, projects and wiki pages (the next 30 days, overdue ones first with an Overdue chip). A row opens what it belongs to. It folds (remembered); hidden while you search or filter by an entity, or when empty.
- Home's **Coming up** card lists the same entries; its **Show all** opens Tasks on Today with this section open. Add or change goals and deadlines on the subject's Timeline tab ([[Manual/Entities#Timeline view]]).

### Slash commands

- `/todo` (alias `/td`): adds a task to the Inbox; no model call. Saves like Ctrl+Alt+A's **Task** chip (title cut to 80 characters, full text in the notes). A leading time spec dates it: `tomorrow 14:00 Team call`, `today 9am ...`, `in 30m ...`, `2026-04-20 15:00 ...`, bare `9pm ...` make a 1 h timed task; `today ...`, `tomorrow ...` or `2026-04-20 ...` an all-day one. Anything else is the title. `/todo list` lists up to 30 open tasks; `/todo open` opens the window.

### Tasks: add and edit

- Quick-add: title, optional date, Enter. Lands in the current list (Inbox from smart lists). Typed tokens become removable chips after a space: `#tag`, `~List` (spaces as `-`; a unique start is enough), `!high` / `!medium` / `!low`; a token still at the end on Enter becomes a chip first (Enter again saves); unknown words stay in the title; Backspace in the empty field removes the last chip. The Calendar's quick add takes the same tokens.
- Detail panel: title, done toggle, start and due (date + time; clear buttons), all-day, Repeat (presets, `every 2 weeks`, `every mon,fri`, `RRULE:...`), Repeat from, reminders, Priority, List, Section, tags, Notes, checklist, subtasks, comments.
- **Tell or ask** on top of the detail panel: "high priority, due Friday 15:00" sets the fields (Undo; listed in Recent changes); unclear = a question first.
- Complete: checkbox or Space; toast with **Undo** (5 s). Right-click a row: Today / Tomorrow / Next week / Pick date… / Clear date, Priority, Move to list…, Tags…, Duplicate, Pin to top, Select, Delete.
- Detail panel, Outis only (TickTick keeps them as ids in the task's notes block): **Project** (links the task to a project; the project's **Tasks** tab lists them, adds new ones and has a **board**: lanes by status, section, list, priority or date, drag with Undo), **Estimate** (`45m`, `1h30m`), **Waiting for** (other tasks this one is blocked by; a blocked row is dimmed and names its blocker; a loop is refused).
- **Attachments** (detail panel, Outis only): **Attach** links a workspace file, a wiki page or an email (search each tab); a chip opens it in its window; × removes the link (Undo). Nothing is copied.
- Detail `⋯`: **Duplicate** (an open copy with subtasks, checklist unticked, same list, dates and links; the copy opens; Undo trashes it) and **Save as template…**.
- **Templates**: the quick add's template button: **New task from template** (lands in the current list, else the template's) or **New list from template** (sections and open tasks; Undo moves the new list to the Trash); **Manage templates…** renames or deletes (Undo). A list's `⋯` menu: **Save as template…**, **Add from template…**. Templates hold no dates.

### Tasks: views and many at once

- **Board**: the toolbar's board button (any task view). **Group by**: section (a list's default), status, priority, date, list (smart views' default), tag, source or **Eisenhower matrix** (urgent = due by tomorrow; important = high, medium). Dropping a card sets that field with **Undo** (Overdue and source lanes take no drops); kept per view in this browser. `/open tasks?view=board` (or `matrix`, `gantt`, `list`) opens it so.
- **Timeline**: the toolbar's timeline button: a bar per dated task (start to due), grouped by list. Drag a bar to move it, an end to change that date; keys: Left / Right move a day, Shift+Left / Shift+Right change its end; each with **Undo**. A list keeps it as TickTick's "Timeline" view mode; the phone app shows read-only bars.
- **Sort and group** (list views, the sliders button): sort by date, manual order (the board's order), priority, title or newest; group by none, list, priority or date. Kept per view in this browser. **Pinned** tasks (row menu > Pin to top) stay first in every sort; pins are Outis only.
- **Select** (toolbar button, row menu > Select, Ctrl / Cmd-click, Shift-click for a range): a row's box, a click on the row or Space picks it; a bar acts on all of them at once: Complete, Won't do, Move to list, Priority, Add tag, Due, Duplicate, Trash. One toast **Undo** puts the whole change back.
- **Stats** (left column, after the views): tasks completed today and in 7 days, current and best streak (days in a row with a completion), open and overdue; a year heatmap of completions per day (TickTick completions count once synced); per list open / overdue / done (a row opens the list).
- **Filters** (left column, under the tags): a saved smart list of lists, tags, priority, date, source and status (open / done / Won't do). **+** makes one; `⋯` edits, deletes (Undo) or **Show on Home** (a Home card). It shows as a list or a board and feeds automations (**Tasks as input**). The agent reads one with `find_tasks filter` and its name.
- **Plan my day** (Today's toolbar): the Utility model orders today's and overdue tasks into a draft card (times, a reason each). **Apply** sets the starts (length = estimate, own span or 30 min; overdue untimed ones move to today; repeats stay); one **Undo** (also under Recent changes); **Dismiss** drops it.
- Delete: no confirm; to the Trash, toast **Undo** ([[Manual/Safety and approvals#Trash and Undo]]).

### Calendar: your tasks

- A timed task shows from its start to its due; a task with only a due time is a point; all-day tasks sit on the all-day bar (start day to due day, both included).
- Click a task: the task editor opens inside the Calendar view (same fields); back arrow or Esc returns.
- Drag a task to move it (its length stays). Week: drag a block's top / bottom edge to change its start / end; drop it on a time slot to time it, on the all-day bar to make it all-day. Month and the all-day bar: drag an all-day task's left / right edge to change its first / last day.
- **Unscheduled** panel: undated tasks (filter by list, tag, search). Drag one onto a day (all-day) or a Week slot (1 h); drag a dated task onto the panel to clear its date. Keyboard: Enter, or **Schedule…** / **Clear date** in a task's `⋮` menu; phone: tap, then pick day, time and length.
- Quick add: free text ("lunch with sara friday 1pm downtown"), Enter: a utility model reads it and adds the task (a place goes into the notes); no date = unscheduled.
- **+ New** (or a second click on a day, a drag over Week hours): a new-task form (days, times or all day, repeat, reminder, notes, list).
- Repeating tasks show every occurrence; completing one rolls the task to the next date.

### Calendar: filters

- List chips (that list's dated tasks; [[Manual/Lists#Calendar list filter]]): click = show only that list; click again = all; Shift/Ctrl+click toggles one.
- Subscribed calendars: one on/off chip each, plus **Tasks** (all your tasks).

### Calendar: subscribed calendars

- CalDAV (Settings > Integrations) and imported `.ics` files are read-only here: never changed, nothing written back. Each has its own chip and colour; a click shows its details (read-only), it cannot be dragged.
- Not loadable: your tasks still show, with a **Retry** notice.
- Calendar Settings > **Import .ics** adds a read-only calendar from a file; Export downloads one as `.ics`; remove drops its events (a CalDAV one returns on the next sync while its account stays).

### Lists

- Lists, folders, sections, archive, list filter, delete with its tasks (asks first with the count): [[Manual/Lists]].

### TickTick sync

- Optional integration, both ways: lists and tasks, dated ones with their start, due, all-day and timezone: [[Manual/TickTick sync]].

### Reminder delivery

- Task reminders: Outis sends each once on the channels of Settings > Notifications ([[Manual/Phone and push#Notifications page]]). "Task reminders" box (Settings > Notifications): automatic = on until TickTick is connected (its apps notify then); ticking overrides; **Reset to automatic** undoes that. Admin / single-user only. An all-day task without its own time zone reminds in yours.
- Tasks are the only reminders: wiki pages carry no due date or reminder.

## Agent tools

### find_tasks

- `find_tasks` ([[Manual/Reference/Tools#find_tasks]]): reads, nothing changes. `today` (incl. overdue; the default), `tomorrow`, `upcoming` (`days`), `overdue`, `inbox`, `all`, `list`, `search` (`query`), `completed`, `notes`, `unscheduled`, `lists` (every list, archived ones marked), `view` (`id`), `agenda`, `calendars`, `filter` (`name` = a saved filter), `templates`. `tag` narrows reads.
- Calendar reads: `agenda` (the calendar for `start`..`end` or `days`: dated tasks as `#todo-` links plus subscribed events as `#event-` links, read-only; `query`, `calendar` = one subscribed calendar, `list` = one list's dated tasks) and `calendars` (the subscribed CalDAV / .ics calendars).

### change_task

- `change_task` ([[Manual/Reference/Tools#change_task]]): one task (or each of `ids` / `items`). `add`, `update`, `complete`, `wont_do` (Won't do), `reopen`, `delete` (to Trash), `duplicate` (`id` / `ids`), `check_item` / `uncheck_item`, `attach` / `detach` (`ref_kind` file / page / email, `ref`). `add` with `template` (a saved template's name; `list`, `title`, `due`).
- Outis-only task data on `add` / `update`: `project` (name or id, `''` unlinks), `blocked_by` (task ids or exact titles, `[]` clears), `estimate` (`45m`, `''` clears).
- Many in one call: `add` `items` ([{title, due, subtasks, ...}]; `parent` / `blocked_by` may name a task of the call), `update` `items` ([{id, column, ...}], e.g. moving tasks on a board), `complete` / `wont_do` / `reopen` / `delete` `ids`; per-item results, one `undo` id.
- Dates: `start`, `due` (the span's end), `duration` (`30m`, `1h30m`, `2d`), `all_day`; user's words or ISO in the user's timezone; a date without a time is all-day. On update a new `start` alone moves the task (keeps its length), `due` alone moves its end, `start=''` and `due=''` unschedule it.
- Missing date or time: the agent asks once, never guesses.

### organise_tasks

- `organise_tasks` ([[Manual/Reference/Tools#organise_tasks]]): lists, templates and many tasks at once. `bulk_update` (`ids` or a `filter`; `dry_run` first shows what would change), `create_list` (`name`, `color`, `sections`, `view`, `folder`), `update_list` (`new_name`, `archived`, `color`, `sections`, `remove_sections`, `view`, `folder`), `delete_list` (first returns what it deletes; `confirm=true` after the user agrees), `save_template` (`id` or `list`, `name`), `delete_template`.
- Boards: `sections` is the list's sections in order. Missing ones are made, `{name, new_name}` renames one, ones left out stay after them; `view=board` opens the list as a board. Removing a section keeps its tasks; one TickTick already has is deleted in TickTick.
- Folders: `folder` puts a list in one (made when new, `''` = none); `update_folder` renames, `delete_folder` keeps its lists. Filters: `save_filter` (`name`, `where`: lists, tags, priority, due, status, sources), `delete_filter`.
- `plan_day` (`steps`: today's tasks in order, with times): sets their times today; overdue ones without a time move to today; repeating ones stay. All of these have one Undo.
- A sibling's action (e.g. `add` on `find_tasks`) is refused with the right tool and an example call; nothing runs.

### time_calc

- `time_calc` ([[Manual/Reference/Tools#time_calc]]): exact date and time math, read-only, no model. `op`: `convert` (`tz_from` to `tz_to`), `diff`, `add` (`3d 4h`, `-2w`, `1 month`; days keep the wall clock across DST), `business_days`, `next_occurrences` (`rrule` or a schedule phrase), `week` (ISO week). Zones: IANA, `UTC`, `+05:30`; default the browser's zone. Always offered.

## Settings

- No Tasks page in Settings: **Task reminders** on Settings > Notifications ([[#Reminder delivery]]); **Agent changes to tasks** on Settings > Security > Approve; **Week starts on** in the Calendar view's settings (this browser); TickTick (token, Sync every) and CalDAV on Settings > Integrations.
- Channels and the reminders box: `notify_channels`, `notify_sources` ([[Manual/Reference/Settings#Notifications]]); agent changes: `draft_cards_mode` ([[Manual/Reference/Settings#Approve]])

## Automations

- TickTick Sync automation and wizard: [[Manual/TickTick sync#Automations]]
- The Inbox assistant's Calendar events option (`email_assistant`, Email area) adds booking / meeting confirmations and calendar invitations from mail as dated tasks; a cancelled invitation deletes its task: [[Manual/Email#Automations]].
- Background jobs (the Inbox assistant's Calendar events and invitations, starred email -> tasks, research follow-ups, Lookout) change tasks on their own. Each run is under **Recent changes** (foot of the list column) with one **Undo**: added tasks go to the Trash, deleted ones come back, changed ones get old values; a task you edited since is kept and named. The job's result line points there too.
- `todo_moved` fires when a task moves to another list or board section (any way: drag, detail, agent, TickTick); filters list (where it went), tag, title, `column` (the section it went to).
- The `overdue` view and Today's overdue part list every open task whose day has passed, also one planned with a start and end time; only yearly all-day items (birthday, anniversary) are left out. `todo_overdue` triggers fire for deadlines only, not when a timed span simply ends.

## Tips & limits

- Tasks have no per-occurrence exceptions: a changed occurrence from an invitation becomes its own one-off task; the series keeps that date.
- Task reminder older than 15 min when first seen (Outis was down) is skipped.
- Settings > Data: the **Tasks and calendar** part holds your tasks, lists and subscribed calendars (export / import / reset: [[Manual/Data and backups]]).
- TickTick and subscribed events: data for the agent, trusted by default (Settings > Security).

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Lists]]: lists, delete with tasks
- [[Manual/TickTick sync]]: two-way sync of tasks
- [[Manual/Automations and wizards]]: scheduled work vs tasks
- [[Manual/Email]]: invitations and bookings from mail
- [[Manual/Phone and push]]: Settings > Notifications
