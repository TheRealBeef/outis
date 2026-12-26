---
area: project-progress
title: Project progress
summary: "Following a project lead's run at a glance: its run state and questions, the Overview's progress bar and summary, Now, Since you last looked, compact steps and plan changes to approve; the Plan tab's Tree and Board, filters, step panel (steer or stop a worker), worker messages and outputs."
---
# Project progress

Following a project lead's run at a glance: its run state and questions, the Overview's progress bar and summary, Now, Since you last looked, compact steps and plan changes to approve; the Plan tab's Tree and Board, filters, step panel (steer or stop a worker), worker messages and outputs.

## What it is

Everything here is read from the run itself (steps, workers, their plans and what they wrote); no model is asked. It updates live while you watch. The lead and its workers: [[Manual/Projects#Project lead]].

## Where in the UI

- Projects window > a project > **Overview** and **Plan** while a lead runs (and after, for its last run); a review project also has **Review** (the walk). Android: Projects > the same tabs.

## What you can do

### Plain words

Steps and workers say where they are in the same words everywhere (Overview, Plan tab, the project strip, the Projects menu, the lead chat's plan, Android):

- **to do**: not started. **waiting to start**: its worker waits for a free model slot.
- **in progress**: a worker works on it. **being checked**: the worker finished; the lead compares its report with the done-check.
- **needs you**: a worker waits for your answer on a card in its chat (open its chat).
- **stuck**: every worker of the step ended without a result; the lead decides what next.
- **done**, **failed** (a worker hit its limits), **stopped**.

### Run state

The same badge and one action on the Overview, the lead chat's strip, its Goal tab, Needs you and the phone:

- **Running** / **Sleeping** (between turns, or waiting for its workers): **Pause**.
- **Paused · by you**: **Resume**. Pause holds everything: a turn running now finishes its step, nothing new starts, your messages wait.
- **Paused · hours / turns / chats limit reached**: **Reset & resume** opens a small form in place: hours worked, turns and chats all count afresh from now (a fresh window, so another near-full count doesn't pause it again at once), and you may raise any limit in the same step. Raising a limit above what is used, without the reset, also resumes.
- **Paused · model host unavailable** (a turn failed twice): resumes by itself once the host answers again (checked every minute), or **Resume**.
- **Paused · after restart**: **Resume** continues the lead and its workers together.
- **Waiting on you**: a question with no worker at work (**Answer** opens it; walk questions open the Review tab), or a proposal waiting for **Start**.
- **Waiting for you**, with what the lead waits for: it chose to wait (you asked it to hold on, or it needs something from you). Nothing goes on until you write in its chat, answer, press **Resume**, or the time it set comes.
- **Ended · goal met** / **Ended · stopped by you**: **Hand off again** (a new run), with **Restart** beside it (after a confirm; not while its chat leads another run): the same run reopens with its goal, brief and plan, counts start afresh, workers its end stopped queue again and the lead picks up where it ended (after a met goal it judges what is left and claims the goal again only with new evidence). Only a met goal and **Stop run** (behind a confirm) end a run; archiving the project pauses it (Resume after Restore).

- Hours count working time only: not paused, not waiting on you. In a review, your walk answers don't count as turns ("N walk turns not counted").
- In the lead chat and worker chats the chat's own controls act on the **current turn only**: composer Stop, the Plan control, the Goal tab's **Stop turn**, a Continues **Cancel** and Background's Stop this chat; the run goes on. Ending the run is only **Stop run**.
- Chats running at once follow the model host's slots, one kept for Lookout and the lead (remote APIs: 3); the rest wait for a slot, and the lead's next turn goes first. A finished worker's step shows **being checked** until the lead compares its report with the done-check and ticks it (or sends it back).
- The lead sleeps while workers work or questions wait; their news or your message wakes it.

### Questions and messages

- **Message the lead** (Overview, Review tab, or its chat): reaches it at its next step, or starts a turn; while the run is paused it waits for Resume. Typing in a paused lead chat asks first: **Resume the run and send** or **Send as a plain message** (it waits in the chat until Resume); a limit pause offers **Reset & resume, then send**; in an ended one: **Restart the run and send** (your message goes to the lead of the reopened run), **Hand off again** (your message is the new goal) or **Send as a plain message**. **Waiting on you**: questions asked without stopping (the lead's, a worker's that only you can answer, or a chat's in the project); each is the same card you see in the chat that asked it, in Needs you and in the lead chat, and answering it in any of those places answers it everywhere. Answer, Dismiss, or **Skip all** on the lead's first questions; a question still open when the run ends shows as closed. In the Review tab a page's checks are its questions, beside the page.
- One question card everywhere (Overview, strip, Needs you, phone): its subject, a folded quote, answer chips; Done per question, then **Send answers**. A sent answer shows "You said … Sent: the lead reads it next" until its next turn, and stays in the lead chat as an **Answered** block.

### Overview

- **Run line**: the goal, hours worked (not paused, not waiting on you), turns and chats used, and the run's state badge with its one action (Pause, Resume, Reset & resume, Start, Answer, Hand off again, with Restart beside an ended run's; [[Manual/Projects#Project lead]]). **Stop run** sits beside Report now and asks first.
- **Progress bar and summary**, e.g. "2 steps in progress, 1 waiting to start, 1 done · 1 question for you". Each lead step counts the same; a ticked step is full; a step whose workers keep their own checklist fills with it up to nine tenths (the lead's tick is the rest); a step being checked counts nine tenths.
- **Now**: each step in progress, being checked or needing you, with its workers by name, their latest line, their checklist count ("12 of 40") and when they last moved. Click a row for its step panel.
- **Since you last looked** (highlighted): steps done, workers finished, the report and new outputs since your last visit. It counts as seen once the Overview has been on screen for 8 seconds (what you saw stays listed until you leave the tab), or at once with **Mark seen**. The mark is kept per project on the server, so another device shows the same.
- **A plan change waits for you** shows only when a change is really waiting (most are approved by auto-review): the steps added, removed or reworded, with **Approve** / **Reject** right there (same as the card in the chat).
- **Plan**: the open steps with a small bar of their workers' checklists, the worker names with a state dot (click to open the chat), "also worked on by …" when a worker shown under another step helps here, and when the step last moved; done steps are folded into "N done". A step opens the Plan tab there with its panel.
- **Outputs**: how many things the workers produced so far, with **Show**.
- **Morning report** (08:00, your zone or the fixed automation time zone, and when the run ends): steps done, pages and files the workers changed (Undo in each page's History), what is blocked or waiting on you, what comes next; on the Overview. Only the run-end report is also a notification (source "Project leads").
- A review run at work: while you walk its pages the summary shows the walk ("Page 4 of 12 · 3 checked …") and the step indicator says "Walking the pages with you", not the plan's step; **Review tab** opens the walk.

### Review tab

- The current page (unconfirmed claims marked) beside its questions; phone: the page first, its questions under it. **Back** / **Skip** / **Next** move the walk; only the lead's own mark of the page moves it on (a worker's never does). The run's badge on top is the one Pause.
- The ripple card (the same fix on other pages, ticked by the lead): untick any, **Apply ticked** or **Dismiss**.
- **Message the lead**: your words about the page or the walk; your answers during the walk don't count against the run's turns.

### Plan tab

- **Tree** or **Board** (remembered per project). Tree: the lead plan with each worker under its step and its own plan nested ([[Manual/Projects#Where in the UI]]). Board: columns **To do** (to do, waiting to start), **In progress** (in progress, needs you, stuck), **Being checked**, **Done** (done, failed, stopped); a card is a lead step with its workers, or a worker outside the plan ("Other work"). Phone: the columns stack.
- **Filters**: **Hide done**, **Needs you or stuck**, and one chip per worker (only that worker's steps and outputs).
- **Step panel** (click a step or card; phone: a full screen): the done-check, the full result, each worker with its latest lines, turns and time used, its result, and **Open chat**, **Steer this worker** (your words reach it at its next step, or start its next turn) and **Stop**; then what the step produced.
- **Outputs**: files written, wiki pages changed and documents created by the workers, newest first, each with its worker; the first 20, **Show more** for the rest. A page opens in the wiki (its History has Undo), a file in the Files tab, a document in the Library.

### Worker messages

- A worker that misses something in its brief, finds a problem or has news for the lead writes to it (`lead_workers message_lead`); the lead answers with `reply` (or `steer`). With `wait` the worker pauses ("Waiting for the lead") until the answer comes; a lead that has not answered after 20 minutes is reminded once.
- The worker chat's project strip shows the exchange ("To the lead:", "From the lead:") in place of "Lead said"; the step panel lists each worker's messages. Android: the same; several fold to the latest exchange, tap to see all.
- Each worker message counts as a run turn; at most 5 unread per worker. Workers never ask Lookout or you about run matters: they read their run with `lead_workers brief` / `proposal` and write to the lead.

## Agent tools

- None of its own: the lead's `lead_workers` and its workers' plans make what shows here ([[Manual/Projects#Project lead]]).
- A worker's `lead_workers`: `brief` (its run's brief, its own goal and its part of the move table), `proposal folder=` (the move table under a folder), `message_lead` (`message`, `wait`).

## Settings

- None of its own; the run's limits are the lead's ([[Manual/Projects#Settings]]).

## Automations

- None of its own. The lead's run-end report is a notification; its morning report shows on the Overview ([[Manual/Projects#Project lead]]).

## Tips & limits

- Steer a worker only for a quick correction; bigger changes go to the lead (**Message the lead**), which keeps the plan in step.
- A queued or ended worker can't be steered from the panel; ask the lead to reopen it.
- Android: the same Overview and Plan tab; the board is a list of columns and the panel a full sheet.

## See also

- [[Manual/Projects]]: projects, Hand off, the lead
- [[Manual/Plans and checklists]]: plans, changes, goals
