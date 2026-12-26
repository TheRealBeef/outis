---
area: ticktick
title: TickTick sync
summary: "TickTick integration: optional two-way sync of Tasks with TickTick (connect, what syncs, lists, conflicts, offline changes) and api_call access with the same token."
---
# TickTick sync

TickTick integration: optional two-way sync of Tasks with TickTick (connect, what syncs, lists, conflicts, offline changes) and api_call access with the same token.

## What it is

- An integration, like email or CalDAV: Tasks are Outis's own and need no TickTick. Connected, TickTick syncs them; disconnected, nothing changes in Outis.
- Outis keeps the one copy: Tasks live in Outis; agent, Lookout, Quick Add, automations and the UI read and change only that copy.
- Like TickTick, the only item is the task: the Calendar's items are dated tasks, so the sync is plain task sync. TickTick has no events either; its "subscribed calendars" (Google, Outlook, CalDAV) are separate there, as Outis's subscribed calendars are here.
- TickTick connected: the sync pushes local changes and pulls TickTick's, both ways; besides it only `api_call` (integration `ticktick`) talks to TickTick.
- Not connected: Tasks and Calendar work fully on their own.

## Where in the UI

- Settings > Integrations: a **TickTick** row in the list while connected (status, last sync; click = its card, trash = **Disconnect**) and the TickTick card (**Set up…**, API token, **Connect**, Sync every, **Sync now**, last sync). Task reminders: Settings > Notifications.
- Tasks panel (connected only): header **Sync** and sync state, row icons "Waiting to sync" / "Not synced: <error>", conflict banner in the detail panel, TickTick comments. Not connected: no banner; the panel is complete on its own.

## What you can do

### Connect

- Set-up flow `ticktick` (**Set up…** on the card, Settings > Integrations > **Add…** > TickTick, `/setup tasks`), or the card on Settings > Integrations: paste API token (TickTick > Settings > Account > API Token; stored encrypted) > **Connect** (first sync runs). Connected: **Replace token**, **Disconnect**.
- **Undo disconnect**: the token is kept 15 min after Disconnect (`TICKTICK_DISCONNECT_UNDO_MINUTES`), then deleted.
- Sync every: Manual only, 1, 2, 5, 10, 15, 30, 60 min (default 2, the set-up flow too). A change made in Outis is pushed right away too.

### What syncs

- Every list, folder, section, tag, task, subtask, checklist and TickTick note.
- A task's dates: start (`startDate`), due (`dueDate`; start to due is its time span), all-day (`isAllDay`), timezone (`timeZone`), repeat (`repeatFlag` RRULE), reminders, priority, tags. Moving or resizing a task on the Outis calendar changes them in TickTick; a time set in TickTick shows on the Outis calendar.
- A task without a date stays undated on both sides (no 1970 placeholder date). Tasks that got a 1970 date from earlier syncs lose it at the next sync, here and in TickTick.
- A task TickTick would misfile is not sent: no list (it would land in TickTick's Inbox), its list in the Trash, or a date that is a typo (outside 1900-2999, or the 1970 no-date value). Its row shows "Not synced: Not sent to TickTick: <reason>"; fix it and the next sync sends it.
- Not synced: subscribed calendars (CalDAV, `.ics`; read-only in Outis), list icons.

### Lists

- Our lists are TickTick's lists: made, renamed, recoloured, archived, moved to a folder or deleted on either side shows on the other. Folders and sections sync too.
- Lists are matched by TickTick's id, not their name: a rename keeps every task in the list.
- Deleting a list (after its confirmation) deletes its tasks here and in TickTick.
- Details: [[Manual/Lists]].

### Deleting

- Deleted here: goes to the Trash here and to TickTick's trash at the next sync. If TickTick still lists it unchanged, the delete is sent again (3 tries), then the task comes back here with a note.
- Deleted in TickTick: goes to the Trash here (Restore sends it back to TickTick as a new task). Only when sure: a list that failed to load, a list you can't read, an archived list, a network error or a failed lookup never delete anything.
- Restored in TickTick: comes back here.
- Completed tasks deleted in TickTick (clean-outs): found by a once-a-day check of done tasks, then moved to the Trash here.
- Any number at once moves by itself (a big clean-out is spread over a few syncs); one notification says "Moved N tasks to Trash: deleted in TickTick" and opens the Trash. Restore from there if it was a mistake.

### Conflicts

- Same field changed on both sides between syncs: later write wins (Outis edit time vs TickTick's modified time; TickTick when unknown).
- Deleted on one side, changed on the other: the changed side wins. Edited here after a TickTick delete = your version stays and goes back to TickTick (its list deleted there = kept in the Inbox); changed in TickTick after a delete here = TickTick's version comes back.
- Tasks detail panel banner names the fields and shows the losing values (or which side deleted); **Dismiss**.

### Offline

- TickTick unreachable: changes wait ("Waiting to sync"), retried every sync. A create that may have gone through is matched by title before resending: no duplicates.

## Agent tools

- `find_tasks` reads (`agenda` reads the calendar with the subscribed calendars), `change_task` changes one task, `organise_tasks` lists, templates and many at once (the calendar's items are tasks too); writes go local first, then sync. A new task needs a list named (the Inbox only when you ask for it); an unknown list, an unreadable date or a misspelled parameter is refused so the agent resends it, never saved half right. [[Manual/Tasks and calendar#change_task]]
- `api_call` with integration `ticktick` (only while connected, per user, same token): the TickTick Open API v1 for what the task tools lack, e.g. `GET /project`. Gated like any integration call; results are the TickTick trust source.
- Never TickTick MCP tools for tasks.

## Settings

- Token and interval: per user, TickTick card on Settings > Integrations (not settings keys). "Task reminders" (Settings > Notifications, `notify_sources`) default to automatic: off while connected (TickTick notifies), on while not.
- `OUTIS_TICKTICK_SYNC=0` (server env): no background pull automation is seeded; task reminders still run. [[Manual/Reference/Env vars]]

## Automations

- `ticktick_sync`: "TickTick Sync", seeded when TickTick is connected, paused on Disconnect (a run without a token is a quiet no-op); schedule follows Sync every. [[Manual/Reference/Automations built-ins#ticktick_sync]]
- Wizard `ticktick`: Token > Sync > Review. [[Manual/Reference/Wizards#ticktick]]

## Tips & limits

- TickTick API can't delete synced sections; delete in TickTick.
- A repeating task completed in TickTick moves to its next date.
- TickTick titles/notes: data for the agent; a trusted source by default (Settings > Security > Trust).
- During a data reset or import the sync waits (a quiet skip, not a failure) and runs right after.

## See also

- [[Manual/Tasks and calendar]]: Tasks panel, Calendar, reminders
- [[Manual/Lists]]: lists, icons, archive, list filter
- [[Manual/Automations and wizards]]: scheduled work vs tasks
- [[Manual/Integrations and skills]]: other connections
