---
area: home
title: Home dashboard
summary: "The start page's widgets under the Outis logo: Needs you, Today, Coming up, Saved filter, Running, Projects, New in knowledge, Mail, Automations, Recent chats, Model hosts, Weather and Quick add; Edit mode shows, hides, reorders and resizes them; per-widget privacy (counts only)."
---
# Home dashboard

The start page's widgets under the Outis logo: Needs you, Today, Coming up, Saved filter, Running, Projects, New in knowledge, Mail, Automations, Recent chats, Model hosts, Weather and Quick add; Edit mode shows, hides, reorders and resizes them; per-widget privacy (counts only).

## What it is

- Widgets on the start page ("home"), under the logo, tip and Nobody button, above the message box. The page scrolls; the message box stays at the bottom.
- Home only: Outis opened at its address (no chat in it), **Home** in the top bar (phone: the Windows menu's first row) and in its Chats menu, the X on the chat's title, and the messenger's X ([[Manual/Windows and navigation]]). A plain **New Chat** keeps the bare logo screen.
- Home ends when you send a message or open a chat. Nobody mode does not change it.
- Small widgets take one column (stat boxes), large ones two (list boxes). Phone: one column.
- Layout is per user, saved on the server (preference `home_dashboard`) and in the browser for a fast first paint (that copy is per user too: another account signing in on this browser never sees your widgets or city).

## Where in the UI

- Top bar > **Home** (or Chats ▾ > **Home**).
- Dashboard header: **Edit** (pencil). In Edit mode: **Reset**, **Done**, and on a phone **Desktop order**.
- Each widget: icon, title, count, open button (Tasks, Running, Projects or Email window).
- Settings > Appearance: **Home Dashboard** switch (widgets on the start page).

## What you can do

### Widgets

- **Needs you**: decisions that wait for you (approvals, held automation calls, review cards, conflicts...), grouped by kind; a row opens where it lives. Sources: Memories to settle (conflicts and expired chat-only targets), Approvals waiting, Plans to approve, Draft cards to save, Proposed updates, Lookout cards (with `lookout_needs_you`), Automation calls to approve, Research waiting for you, Task sync conflicts, Emails to send (agent mail; opens Email > Scheduled), Review suggestions to run (System review action cards, one entry), Entity questions (answered right on the card: option buttons or a short answer, Skip, Decide later; [[Manual/Entities#Questions]]), Questions (the same card as in the chat or on the project's Overview, answered right here). Memories to settle is one entry too; approvals, held calls and waiting helpers drop out after the pending expiry (Settings > Security > Approve). Flagged Trust items are listed one by one (Outside content flagged); new entities are not: the Entities window shows what is new. Failed runs and results are in Running > Activity, projects about to be deleted send a notification. Same list as the top bar's Inbox, no extra polling.
- **Today**: one list of tasks and calendar events. Overdue tasks first, then a group per day (Today, Tomorrow, then the weekday and date): all-day events, then timed tasks and events by time, then tasks with no time. A task shows once. Circle = complete (toast with Undo); a task title opens the task, an event opens the Calendar on it. **Days ahead** (1-7) adds the next days. Foot: **Open Tasks** and **Today's note** (the wiki's daily page). Counts only: due today, overdue, events.
- **Running**: what is working now (the same records as the Running window), each with its state, steps and clock; a row opens the chat, project, research or automation it belongs to. Paused chats follow, each with why it stopped and **Continue**; the number on the card leaves them out. Counts only: running, paused, waiting for you.
- **Projects**: active projects, most recent activity first, with their chat count and whether a goal runs; a row opens the project. Counts only: active, running, waiting for you.
- **New in knowledge**: how many wiki pages, documents, memories and entities are new or changed since you last looked; a row opens that window. Counts only: the total.
- **Saved filter** (off by default): one Tasks saved filter's tasks (title = its name; tick to complete with Undo; **Open filter**). Turn it on from Tasks (a filter's `⋯` > **Show on Home**) or in Edit mode (options: Filter, Rows, Shows).
- **Quick add** (off by default; show it in Edit mode): a text box with **Note** and **Task** buttons. The first line is the title. The toast has Undo; the card shows **Open** for the item just added.
- **Mail**: unread and urgent counts, newest unread rows (from the local index, no mail server call). A row opens the message. Not shown without a mail account.
- **Recent chats**: newest chats with messages; not archived, trashed, Nobody, system or automation-run chats. A row opens the chat. Counts only: chats active today and this week.
- **Model hosts**: problems only (down, error, waking, all slots busy); a row opens Settings > Hosts for an admin; for anyone else it shows the host's status under the row (state, problem, answer time, loaded models; click again to close), since Hosts is admin-only. No problems: how many hosts answer (hosts not probed yet count as "not checked yet"). The number in the widget header = hosts that are up (answering), busy ones (all slots in use) and ones with another problem included; down, error, waking and not-checked-yet hosts are not counted.
- **Weather**: now plus 3 days for the city you set. Off until a city is set (**Set city**).

### Edit mode

- **Edit** shows tools on every widget: drag the card (or arrows) to move, grow/shrink = large/small, sliders = options, eye = hide/show.
- Hidden widgets stay listed in Edit mode, dimmed, and load nothing.
- Options: **Rows** (1-10; Mail 3, others 5), **Shows** Titles or **Counts only** (Needs you, Today, Running, Projects, New in knowledge, Mail, Automations, Recent chats), **Days ahead** (Today 1-7), **City** and **Units** (Weather, Metric or Imperial).
- **Reset**: back to the default layout; the toast's Undo restores the old one.
- Phone: moving a widget there starts a separate phone order; **Desktop order** drops it.

### Privacy

- **Counts only** shows numbers, no task titles, senders, subjects, chat names or item names, for a screen others can see.
- Weather sends only the city name to Open-Meteo (an outside service), at most once per 30 min per city (a failure is retried after 5 min). No city = no request.

## Agent tools

None. The agent has its own tools for the same data (`find_tasks`, calendar, email, `get_weather`); the dashboard is not visible to it.

## Settings

None in Settings. The layout is the per-user preference `home_dashboard`, changed only from Edit mode. Settings > Appearance hides the widgets.

## Automations

None.

## Tips & limits

- Widgets load when home shows and refresh on return to the tab after a minute; Today refreshes after any task change, here or elsewhere (the agent, a TickTick sync, another tab); while home shows, Today, Saved filter, Running, Projects, Automations and Coming up follow changes live; Needs you checks every 60 s. Running lists one row per piece of work, as the top bar's Running does.
- A hidden widget, a hidden dashboard or a background tab fetches nothing.
- Mail rows appear once the inbox has been indexed (open Email once).
- Very short windows (under 380 px high) hide the start page, as before.

## See also

- [[Manual/Windows and navigation]]
- [[Manual/Tasks and calendar]]
- [[Manual/Email]]
- [[Manual/Model hosts]]
- [[Manual/Web search and watch]]
