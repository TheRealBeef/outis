---
area: lists
title: Lists
summary: "Lists for tasks (the calendar's items too): colour, icon, folders, sections, order, archive, delete with its tasks, smart lists, list filter and picker in Tasks and Calendar; the same lists as TickTick when connected."
---
# Lists

Lists for tasks (the calendar's items too): colour, icon, folders, sections, order, archive, delete with its tasks, smart lists, list filter and picker in Tasks and Calendar; the same lists as TickTick when connected.

## What it is

- Every task is in one list (Inbox by default). Dated tasks are the calendar's items, so a list holds your to-dos and your appointments alike.
- Works without TickTick: lists live in Outis. TickTick connected: they are the same lists as TickTick's, both ways ([[Manual/TickTick sync#Lists]]).
- A list has: name, colour, icon, folder, sections (board columns), place in the order, archived or not, kind (tasks or notes). Notes lists hold TickTick notes (no dates).
- Smart lists (fixed): Today (incl. overdue), Tomorrow, Next 7 days, Inbox, All, Completed, Notes.
- Subscribed calendars (CalDAV, `.ics`) are not lists: they have their own chips in the Calendar.

## Where in the UI

- Tasks panel, left column: smart lists, **Lists** (folders, then loose lists, each with icon or colour dot and open count), **New list**, **Archived** (folded), Tags.
- List menu (the `...` on a list row): Rename, Move up / Move down, Color, **Icon…**, Archive / Unarchive, Show as board / Show as list, Move to folder, New folder…, Delete.
- Calendar: list chips in the filter row; the task form's **List** select; Quick add row: list button at the right end.

## What you can do

### Make and arrange lists

- **New list**: name, then Tasks or Notes. **New folder** (folder icon by **Lists**). Delete folder: lists stay; Undo puts the folder back in its place with its lists.
- Drag a list to reorder, or onto a folder header to move it in. Move up / Move down in the list menu.
- **Icon…**: grid of monochrome icons (shown in the list colour); "No icon (dot)" goes back to the dot. Icons stay in Outis (TickTick's API has no list icon).
- Archive: the list leaves the nav and pickers, its tasks stay. **Archived** group at the bottom shows archived lists; open one, list menu > **Unarchive**.

### Delete a list

- Delete asks first: "Delete list X and its N tasks?" (open, done and notes counted). **Move to Trash** moves the list and all its tasks, dated ones included, to the Trash, as TickTick deletes them; with TickTick connected the list and its tasks are deleted there too. Undo or the Trash brings them back here ([[Manual/Safety and approvals#Trash and Undo]]).
- The Inbox can't be deleted.

### Sections

- Show as board: sections are columns. **Add section**, section menu Rename / Move left / Move right / Delete section (tasks stay; no confirm, Undo brings the same section back in its place with its open and done tasks). Drag a task between sections. TickTick-synced sections can't be deleted here.

### Calendar list filter

- List chip: click = show only that list's dated tasks; click again = all. Shift / Ctrl+click toggles one list. Subscribed calendars have their own chips.
- Showing one list also tells the Lookout popup which list you are looking at (it then reads that list's agenda and unscheduled tasks).

### Pick a list on the calendar

- Task form > **List**: any open task list. Editing moves the task to another list.
- New task from the calendar: the list starts as the Quick add list chip, else the one list the filter shows, else the Inbox.
- Quick add: list button at the right of the field > pick a list. It shows as a chip with × (removes it); the next Quick add tasks go into that list until removed.

## Agent tools

- `list` on `change_task` `add` / `update` and on `find_tasks` reads (incl. `agenda` and `unscheduled`); `find_tasks` `lists` names every list (archived ones marked). [[Manual/Tasks and calendar#find_tasks]]
- `organise_tasks`: `create_list` (`name`, `color`), `update_list` (`list`, `new_name`, `archived`, `color`), `delete_list` (`list`; first answers what it deletes, `confirm=true` after the user agrees). [[Manual/Tasks and calendar#organise_tasks]]
- `find_tasks` `agenda` with `list`: only that list's dated tasks.
- Lists are named by name; an unknown name is an error, not a new list.

## Settings

None.

## Automations

None.

## Tips & limits

- Tags filter tasks; the entity filter in Tasks shows linked tasks only.
- A list made, renamed, recoloured, archived or deleted in Tasks shows in an open Calendar straight away.

## See also

- [[Manual/Tasks and calendar]]: Tasks panel, Calendar, reminders
- [[Manual/TickTick sync]]: lists with TickTick
- [[Manual/Lookout]]: pane-aware helper
