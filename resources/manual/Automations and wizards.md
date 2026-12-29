---
area: automations
title: Automations and wizards
summary: "Automations run a prompt, research or built-in action unattended, on a schedule, app event or webhook, and deliver the result; wizards set things up step by step."
---
# Automations and wizards

Automations run a prompt, research or built-in action unattended, on a schedule, app event or webhook, and deliver the result; wizards set things up step by step.

## What it is

- Automation = saved job: Type (Prompt / Research / Action) + Trigger (Schedule / Event / Webhook) + Delivery. Runs without you; result kept in run history.
- Prompt type: agent runs prompt with only the tools ticked under "What it can use". Research: research run ([[Manual/Research]]). Action: built-in action, some model-free.
- To-dos and reminders are tasks.
- Built-in automations: every owner gets them, listed apart. One **Housekeeping** (daily 03:15) and one **Email: Inbox assistant** (hourly, paused; listed once a mail account is set up) with Options: [[#Built-in options]].
- **Daily | Weekly** on a built-in's row (Organise: Tidy, Lookout: System Review, Automations: Suggestions, Skills Tidy, Answer checks): one click, same time of day. A schedule you set yourself shows as **Custom**. On Android: the row's menu.
- Jobs that only a button or command starts (each window's Tidy, `/file`, Save to wiki, bulk changes, memory extraction) are not listed; their runs, with Undo, are in Activity.
- Categories (one each): Briefings, Email, Knowledge (wiki, memory, skills), Monitoring (watches, alerts), Housekeeping, Sync, Backups, Custom (default for yours; pick another in the form).
- Wizards: guided flows (dialog or assistant chat): [[Manual/Wizards]].

## Where in the UI

- Automations stripe icon (or `/open automations`, address `/automations`; shortcut `open_automations`, unbound). Tabs: Automations, Activity. `/tasks` opens Tasks.
- Sub-bar: zone clock, New automation (From a template, With the assistant, Blank form), More: Pause / Resume all, Review for updates, Automation settings.
- List: scope chips Mine / Built-in; status chips (All, Active, Paused, Done, Needs attention); category and #tag chips with counts (click again: clear); search (name, prompt, tags); sort; Select (bulk Pause/Resume/Delete, one Undo toast). Rows grouped under category headers (none while a category chip is on). Built-ins in a collapsed "Built-in" group. Needs attention covers both. Failed run: Dismiss (detail or row menu) clears it here and from Running > Activity New; history keeps it. A failure streak sends one Automation failures notification.
- Row menu (kebab): Open, Run now, Edit, Pause / Resume, Open chat, Select, Duplicate, Revert to default (modified built-in), Clear cache, Delete (to Trash, Undo). Restoring a deleted built-in replaces its fresh copy.
- Detail: Run now, Pause/Resume, Edit, Open chat (`[Automation] <name>`), kebab; schedule, webhook, held calls, remembered approvals, runs, Clear old runs.
- Activity: all runs; search, Skipped, Group, Select, Clear old runs, Audit.

## What you can do

### New automation form

- Blank form: "Draft with AI": one-line description fills form.
- Fields: Name, Category (empty = Custom, actions by their kind; built-ins keep theirs), Tags (max 8), Type, Prompt, Model, Persona, Action (Options for Housekeeping / Inbox assistant).
- Detail view **Tell or ask**: rename, reschedule ("weekdays 7:30"), category, tags, use memories, in words; saved at once with Undo. The prompt is changed in Edit (its tools are sealed there).
- "What it can use": tool families (Built-in, Services (MCP), Integrations); none ticked = answers only. Other tools asked for: Review or Refuse. "Use relevant memories".
- A call the automation was not given is refused with a sentence naming the tool, its family and where to add it (Automations > <name> > Edit > What it can use); the run's failure line shows the same. "Switched off ... Settings > Agent Tools" appears only when such a switch (or the user's privileges) really is off; a tool that was off in the chat that made the automation reads "was off in the chat turn that created it" (re-save to renew). An offline MCP server is mentioned to the run only when its own tools use that server (a picked MCP family counts while the server is down). An answer that stopped at the model's output limit ends with "[Cut off here: ...]".
- Research type: report Preset, Format, Length, Synthesis, Citations.
- Test run (once, unsaved; "Also deliver" sends it too), Cancel, Create / Save.

### Schedules

- One phrase, 24-hour clock, device zone (or fixed zone): `in 15m`, `tomorrow 09:00`, `once 2026-10-10 09:00`, `daily 07:30`, `every weekday 07:00`, `every mon,fri 14:00`, `monthly 1 09:00`, `first monday of the month 09:00`, `every 30m`, `cron: 0 7 * * 1-5` (cron 0 = Sunday). Live preview + schedule builder under the field.

### Event and webhook triggers

- Event: after every N of `session_created`, `message_sent`, `document_created`, `memory_added`, `research_completed`, `email_received`, `skill_added`, `todo_completed`, `todo_overdue`, `todo_moved` (to another list or board section); filters: email sender / subject, tasks list / tag / title (`todo_moved` also the section it went to). Event details reach the run as outside data.
- Webhook: detail shows URL, Copy, Regenerate, "Send test payload". POST body (max 64 KB; run sees 8,000 chars) reaches run as outside data. Anyone with the URL can trigger it.

### Change checks

- "Only run when this changes" (Prompt type): a web page (URL + optional selector, JSON path, regex) or a script's output (sandbox, needs shell tools, reviewed on save).
- Then: run the AI with the change / send the new value / send only the diff (last two: no model). First run sets baseline; "Check now" shows the value.

### Delivery

- Results (default: the result waits in Activity, under New until you open it), Automation chat (its own `[Automation]` chat, to reply there), Notify me (Settings > Notifications), Outis app, Email me, Document or wiki page (dated section or new one per run; daily note), Chat it was made in, Nowhere, "Advanced: send via tool" (MCP tool). Only Automation chat writes a chat; every other choice also keeps the result in the inbox.
- "Also save to a document or the wiki" (`save_to`); "Also notify in the browser"; "Show results as New".
- Runs call `set_delivery`: `quiet` = nothing sent or saved; `push` = heading and priority on the Outis app. Every run has it (also one made from a chat, where it is off); Settings > Agent Tools > "Run delivery (automations)" turns it off for all runs.
- Each run is offered only tools it was given: the "Tools" line the assistant shows on create (unpinned: also "Reviewed each call", picked per run by the prompt), plus `set_delivery`, `send_user` and the planning tools.

### Messages

- A Prompt run sends what you should see with `send_user` (markdown; one message per call); that is its result everywhere (Activity, notification, Home, phone), and each message is kept in Messages (top bar; reply there too). Its other text stays folded as "Run log". No call: "No message sent" with its text folded.
- Chats can send you one too (`send_user`: finished work, a result you asked for), notified. Pictures and questions: [[Manual/Phone and push#Questions in messages]].
- Links show their full address (`[text](url)` reads "text (url)"); only http / https open (new tab).
- Reply under a message (also Reply on its notification, or the phone): the automation answers there with its own tools. A call held while it answers is the reply's: Approve answers that reply again (no new run).
- "Keep past runs in context": each run sees the last N runs' messages and your replies.
- "Tasks as input": a Tasks saved filter; each run gets its tasks with ids (tool arg `task_filter`).

### Advanced

- Retries on failure (default 2), Wait between retries (5, 15 min), Max follow-up runs (10), Then run (chain another).

### Runs and approvals

- Run row: error, output, Changes (linked when the change has a place in the app: documents, wiki pages, notes, tasks, automations, chats, events, entities; "deleted" when gone; Diff for document / wiki text; none: "No changes"), Undo this run, Retry, Open in chat, Visual report (research), Copy. Running: Stop; waiting: Run anyway.
- Changes cover the whole run: also a run that failed, hit its time limit or was stopped; a call that failed in a way that may still have gone through ("uncertain"); what its helpers changed (also a helper that finishes after the run); and its delivery (a section or document saved, a wiki page, a chat post, an email sent). Each run has its own page history, so another run of the automation or your own edits in its chat never show up as its changes.
- Undo this run on a Prompt run: shown when at least one change has an undo. Newest first: document back to its text before the run (new version, history kept; one the run made goes to the Trash; also a delivered section), wiki / notes / memory pages back via page history (memory pins too), bulk moves back, task / automation changes by their inverse call, a deleted task or automation back from the Trash, an edited automation back to its old settings, email read / unread back, settings back to their old values. Each line: undone, "changed since — skipped" (edited after the run: left alone), "can't be undone" (email sent, chat post, shell, files, an uncertain call), failed. Kept on the run, item by item. Failed items: the button turns into Retry undo (only those run again; undone ones stay undone). Changes past the record limit are counted as "not recorded".
- Activity (top bar Running > Activity tab) is the inbox: it lists automation runs and chat work that ended (a helper finished, stopped or failed; a goal met, stopped or ended at a limit; a plan done; a research run ended). Chips: New (not opened yet), All, Outputs, Failures, Background (built-in jobs: each window's Tidy, cards, harvest, wiki enrich, System review, memory extraction, Bulk changes), Chats (the chat work that ended), Notifications. "Since 14:05 · 3 new · Mark all read" on top (Undo right after). Output readable inline (click a run: also marks it seen; click a chat ending: opens its chat, project or research run), Group by automation, Run details (the run in its automation, with Changes and Undo). A phone or desktop notification opens the run. The Activity tab shows how many are new and the Running button a green dot while anything is new.
- Audit: "Needs attention" lists failing or overdue automations with Acknowledge / Acknowledge all (Undo). Acknowledged ones drop off until they fail or are overdue again; held calls stay until you answer them.
- Results are not in Needs you (Needs you lists only decisions): every finished model run of the last 7 days and every failure is New in Running > Activity until opened (skipped "nothing to do" runs and held runs are not listed; held runs are under Automation calls to approve in Needs you); a retried run is one entry (its last attempt); built-in housekeeping actions only when they changed something or failed. "Not delivered": the result did not reach its target. Per automation, "Show results as New" off keeps its runs out of New.
- Restart mid-run: `aborted`; webhook / event runs rerun, scheduled ones wait ([[Manual/Automation scheduler#Restarts]]).
- Held call (tool outside its set): Approve once / and remember, Always allow here, Deny and remember; remembered ones listed with Remove ([[Manual/Safety and approvals]]).

### Run steps

- Open a run (detail Runs, Activity, Needs you, or "Open in Automations" on a Tidy / Harvest popup): **Steps** lists what it did, oldest first: time since start, an icon per kind, what, counts, how long.
- Kinds: stage (a part of the job, e.g. "Lift: rules trim" with 12 lines checked, 3 questions; nested parts indented), model call (purpose, model, tokens in / out, time; calls in a row fold into "N model calls", click to open), tool call (Prompt runs: tool, short arguments, failed or not, time), change (what it wrote, with a link to the page or chat and its own Undo where the run has one), warning, error.
- Errors only: just the warnings, errors and failed calls.
- While a run is running, its steps grow live (the running part shows a spinner and time so far).
- No prompts or replies are kept, only these lines. Model calls are listed while "Record where agent time goes" (`agent_time_ledger`, on by default) is on. Very long runs list the first 400 steps; the rest are counted. Steps are kept as long as the run (run history settings).
- Phone app: the run screen shows the same Steps list.

### Starters

- New automation > From a template: gallery by the same categories. Pick, answer missing details, then "Open in the form" or continue in wizard chat. **Daily brief** and **Weekly review** take sections (agenda, overdue, birthdays, habits, page of the day, on this day, weather; week ahead, done, reading list, maintenance, old pages). List: [[Manual/Reference/Wizards#Automation starters]].

### Automation wizard

- `/wizard automation` (no text = starter gallery first) or New automation > With the assistant. Chat asks Trigger, Sources, Delivery, then creates it (card: Open, Edit, Undo). x on composer chip ends it. All: [[Manual/Wizards]].

### Review for updates and audit

- Review for updates: background review proposes updated versions using current tools; one draft card each (Save / Edit / Skip). Reviewer may add needed tool families; card lists them, Save grants them. One made from a removed starter gets the Daily brief / Weekly review form. Cost estimate before Start.
- Audit (Running > Activity): last 7 days, failures, overdue, held approvals, always-quiet ones. Weekly audit also automatic.
- Weekly `suggest_automations`: a chat request you repeat at set times becomes a Needs you card (Create / Edit / Dismiss).

## Agent tools

- Six tools, each with only its own parameters ([[Manual/Reference/Tools#save_automation]]):
  - `find_automations`: `list`, `get`, `versions`, `audit`, `starters`.
  - `save_automation`: `preview`, `create`, `edit` (saved at once, with a card). One when key (`when`, `watch`, `on`, `on_files`, `expect`, `webhook`), one what-runs key (`prompt`, `research`, `builtin`); edit changes only the keys given. `starter` + `fill`.
  - `automation_settings`: checks, memory, window, batching, retries, lessons, tags, category.
  - `control_automation`: `run_now`, `test`, `pause`, `resume`, `delete` (Trash), `rollback`, `review_updates`; `ids` for many.
  - `overnight_queue`: `list`, `add`, `cancel`. `continue_later`: only inside a run.

## Settings

- Settings > Automations (`task_*`; never the agent): [[Manual/Reference/Settings#Automations]]; defaults: [[Manual/Automation scheduler#Settings]].
- Where failure / approval / audit alerts and "Notify me" results go: Settings > Notifications ([[Manual/Phone and push#Notifications page]]).

## Automations

### Built-in options

- `housekeeping`: empty chats, junk documents, old research, archived chats and uploads to Trash, Trash purge; admin also broken research files, projects lifecycle, draft cards, ownerless data. Library / Research / Trash buttons run one option.
- `email_assistant`: summaries, tags and urgent alerts, calendar events, reply drafts, translations; Email account.
- The old separate built-ins hand over their on/off state and runs once, then go to the Trash (one notice).

### Actions

- `notify`: Remind me; text sent as written, no model.
- `daily_brief`: today's calendar, unread mail, open todos.
- `ssh_command`: admin only; command locally or `ssh host`, 120 s.
- `run_script`: admin only; script locally or on `OUTIS_SCRIPT_HOST`, 300 s; in the sandbox when one is set.
- All actions and seeded built-ins: [[Manual/Reference/Automations built-ins]]. Wizard `automation`: [[Manual/Reference/Wizards#automation]].

## Tips & limits

- Prompt = the work only, not how to send it. Watchers: "nothing new: set_delivery quiet".
- Each run sees only its tool families; outside calls held or blocked.
- A run's own event never re-triggers it; chains stop at 10 hops.
- No model: runs fail (warning links to Settings > Roles).
- Daily check-in: no model = action `daily_brief`; with one = the Daily brief starter.

## See also

- [[Manual/Tasks and calendar]]: to-dos, reminders
- [[Manual/Web search and watch]]: page, feed, price, release watches
- [[Manual/Research]]: research automations, topic watches
- [[Manual/Automation scheduler]]: slots, timeouts, restarts
- [[Manual/Safety and approvals]]: held calls
