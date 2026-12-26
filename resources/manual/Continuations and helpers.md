---
area: continuations
title: Continuations and helpers
summary: "The agent working on its own: helpers (background sub-agents) beside the chat, pre-armed loops and wakeups that continue the chat after its turn or an event, and approved plans that continue by themselves."
---
# Continuations and helpers

The agent working on its own: helpers (background sub-agents) beside the chat, pre-armed loops and wakeups that continue the chat after its turn or an event, and approved plans that continue by themselves.

## What it is

- Helper: a sub-agent the agent starts with `delegate_task` for a step with many reads, searches or tool calls (research, a file or log sweep, a long tool chain). Own context (only its task), own step budget, starts with the tools the agent named; it asks for more with `request_tools` like the chat does (any tool the chat's turn may use, so not ones you switched off; the same approvals and review apply). Runs in the background while the chat goes on; its result comes back to the chat by itself. Helpers never start helpers or ask you questions; only a card that always asks can pause one (below).
- Loop (the one way the agent keeps going): a turn ends the work unless the agent armed the next one. When the work needs more turns, the agent estimates how many and arms a loop (`schedule_wakeup` `when` turn_end, `repeat` N, at most `wakeup_loop_max`, 10), without asking you: N continuation turns run one after another, each right after the previous one ends. Each continued turn is told "Continuation k of n"; the last one is reminded to re-arm if work remains (a new `repeat` replaces what is left) or to wrap up. Done early, the agent cancels the rest. Every continuation counts against the daily wakeups.
- Wakeup on an event: the agent continues the chat once when helpers finish, when a background job finishes, when a workspace file changes, when an approval card is answered, when an automation runs or an event happens, or at a time. A background job's own follow-up reply comes first; a wakeup on that job fires after it.
- Approved plan: carried out one step per turn by a loop of its open steps, armed by itself ([[Manual/Plans and checklists]]). If you ask about something else in between, the plan does not go on by itself after that answer: the agent may continue it, or you press Continue in the plan ("Paused · Continue").
- Every message gets up to `agent_max_rounds` steps (200).
- Continued turns, helpers and a background job's follow-up get their tools as a chat turn does: `request_tools` grants what the chat may use (grants made in a continued turn or follow-up stay for the chat; a helper's for its own run). Your Settings > Agent Tools switches always apply. What the turn that armed them could not do (a composer toggle, plan mode, an API token) stays off; what that turn only turned off for itself (proposing plans with plan cards off, a helper's questions) does not carry over.

## Where in the UI

### Helpers

- Names: a helper is named after its goal ("Check wiki links", "Re-test feeds"): the name the agent gave it, else the first words of its task. The name shows on its card, its sub-chat and Needs you; the agent can still refer to it as #1.
- Each helper is a one-line card in the chat right under the call that started it: its name, status (queued, running, waiting for you, done, stopped, failed, interrupted), steps used, time; Open, x (stop) or Retry. A finished helper shows two lines of its report under it; click the line for its last steps while it runs, or its whole report once it is done. Queued = waiting for a free model slot (its place in line shows).
- Three or more helpers started in one turn share one block: a header ("6 helpers · 1 needs you · 1 failed · 2 running ...") and one line each, the ones that need you or failed first, then running, queued and finished. An approval stays open under its line; a finished line opens to two lines of its report. Once all are done and their results reached the chat, the block folds to its header (click it to see all).
- x on a running or queued card: stop it now. It keeps what it did; the partial result goes to the agent.
- Open: the helper as a sub-chat in a card over the chat (the chat dimmed behind it), with a title bar "<chat> › <name>", its state, step count, time and Stop, and a top edge in its state colour. The brief the agent wrote is the first message; its messages (a lighter style with the helper icon, so it reads as a different speaker), thinking and tool calls (the chat's tool rows, same labels, open the same way), updating live as it works without redrawing; the result the agent got is at the end. A box at the bottom sends it a message; it reads it at its next step. Back, Esc or a click beside the card returns to the chat. On a phone the card takes the chat area with a small margin.
- Every helper ends with a report (Findings / Evidence / Not done). If it stops without one (an empty last message, only thinking, out of steps or time), Outis asks it once more for the report without tools; if that fails too, the result lists its steps and their results, marked as written by Outis. Its result is never empty.
- A helper whose call needs a card that always asks (a run outside the sandbox in manual mode, Keys use, a package install) shows that approval card inside its own card, labelled "<name> wants to run ...". Allow or Deny there; it waits until then. The same card is in Needs you; answered there, the helper goes on with or without that call; its result comes to the chat when it finishes.
- A host with one model slot runs a helper while the chat's turn waits ("main agent waits for its result"; also with `wait` true); with more slots helpers run beside the chat. A helper waiting for your approval holds no model slot; if the chat's turn was waiting for it, the turn goes on and the result comes later.
- Retry on a failed, stopped or interrupted card: the agent starts that helper again with the same brief.
- A helper never gets more than the turn that started it: started in Plan mode, it has Plan mode's tools (the card says "Plan mode"); started after outside content, its changes are reviewed; tools you switched off stay off. Helpers can't start helpers.

### Loops and wakeups

- Continues tab: a clock tab on the top edge of the message box, after the plan and Background tabs, while a loop or wakeup waits: "3 of 5 left" (a loop), "at 14:20", "when the helpers finish", "plan check" (+N when more wait; on a phone the clock and a count). Hover: each one with the agent's note. Click it for the list: each continuation ("Continues · 3 of 5 left", the note, who asked) with Cancel (a loop: all that is left of it); Undo on the toast brings it back.
- A turn the agent continued by itself starts with a line "Continued after this turn · 2 of 5" (or "Continued with the approved plan", "... when helper #1 finishes") with its note, instead of your message.
- Automations window, Wakeups group: every waiting wakeup and loop in all chats; Cancel, Open chat.

### Background tab

- On the top edge of the message box, after the plan tab, while helpers or background jobs run or chats are queued: "1 helper", "1 job", "2 running", "3 queued", "Needs you", "Paused" (a small spinner while something works; on a phone the icon and a count; "Needs you" turns it red). Click it for the list (it scrolls when long; helpers that need you or failed come first, then running ones, then finished ones; only one of the plan, Background and Continues lists is open at a time): each helper (name, state, step, Open, Stop), each background job (a shell command the agent left running, with its time and how it ended; a chat research run with its stage and Open), your queued chats from every chat (running one first, then in queue order: chat, new chat or follow-up, running / queued and when it starts / paused, Open chat, Cancel; Queue opens Automations > Queue), Stop this chat (the running turn, helpers, wakeups and loops, a plan check; nothing new starts until you write again) and Stop all chats. A finished helper leaves the list once its result reached the chat, a shell job ten minutes after it ended; no tab when nothing runs.
- The tabs follow the chat live: work started or finished by a helper, another tab or your phone shows within a few seconds, without a reload.
- A note "Looks like no progress ..." in that list (the tab gets a warning edge): the agent got that note too; nothing was stopped by it.
- Needs you lists a helper waiting for you as its approval ("Helper #1: allow X?"); Running shows running helpers, wakeups and loops in all chats.

## What you can do

### Keep the agent working

- Ask for the work: the agent judges how many turns it needs and keeps itself going (a loop, re-armed on its last turn) until it is done, within the limits below.
- Write in the chat any time: your message is the next turn; what is left of a loop and wakeups waiting for the end of the earlier turn are dropped (the agent answers you and arms a new loop if work remains).

### Steer and stop

- A helper: Open, write a message; or x to stop it.
- A loop or wakeup: Cancel in the Continues tab. Everything in a chat: Stop this chat there. All chats: Stop all chats there.

## Agent tools

- `delegate_task`: [[Manual/Reference/Tools#delegate_task]]
  - `action` spawn (default) | status | wait | stop | result | retry; `task`, `context`, `tools` (its first tools, from its own; the helper requests others with `request_tools`), `plan_step`, `name` (2-5 words, the goal), `model` `default` / `fast`, `max_rounds`, `wait` true = the same helper (card, Stop, approvals) but the call returns its result, `helper` "#1".
  - In an automation run a helper works under the automation's own permissions and limits, with the tools it was given (no `request_tools`); the run waits for it, and its changes show in the run's Changes.
- `schedule_wakeup`: [[Manual/Reference/Tools#schedule_wakeup]]
  - `action` add (default) | cancel | list; `when` (default `turn_end`), `repeat` (turn_end: required, the turns still needed, clamped to `wakeup_loop_max` and the wakeups left today), `note`, `id`. `cancel` without `id` ends the loop and every waiting wakeup of the chat.
- Each step the agent gets a short [Background] note with its helpers, wakeups and loops, so it never needs ids; a continued turn also gets "Continuation k of n" (or "Single continuation") with what to do next.

## Settings

Settings > Agent Tools > Long runs:
- `wakeup_loop_max` (10: the most continuation turns one loop arms), `wakeup_max_pending` (3), `wakeup_max_per_day` (24, 0 = off), `wakeup_max_idle` (3), `wakeup_min_delay_minutes` (1), `wakeup_lookout_watch` (on).
- `helper_max_parallel` (3 per chat, 0 = off), `helper_max_per_day` (20), `helper_max_rounds` (30), `helper_timeout_minutes` (30).
- Steps per message: `agent_max_rounds` (200) on Settings > Agent Tools > Agent.
- `model_share_helpers`, `model_share_helpers_leave`: how helpers share a local model host (Settings > Roles > Model sharing, [[Manual/Model hosts]]).
- Notices: "Continuations and helpers" on Settings > Notifications ([[Manual/Phone and push]]).

## Automations

- Wakeups are not automations (nothing to edit; they continue a chat). A recurring job is an automation ([[Manual/Automations and wizards]]); an automation's own run continues later with `continue_later`.

## Send later and the chat queue

- Send later: the clock button next to Send (shown once you type). Pick where the message goes, **In this chat** (a follow-up) or **As a new chat** (made now with the current model; persona, Plan state, Web / shell switches, files and references go with it), and when it starts: **After a chat finishes** (default: the chat running now), **At a time** (your time zone) or **When the queue is free**.
- Queued chats run one at a time, in the queue's order, so model slots stay free for you and Lookout. One counts as running from its first turn until its chat is idle: no turn, helper, wakeup, loop, plan loop or goal check left. A card that waits for you ends it as "Needs you" and the queue moves on; a failure is marked and the queue moves on too.
- A follow-up never interrupts a running turn: it starts after that turn (and anything continuing it) ends. The composer shows a chip while the chat has queued items; click it for the queue. The Background tab lists the whole queue too, with Open chat and Cancel.
- Automations > Queue: the list in order (drag, or Up / Down), Edit message and start, Run now (skips its condition and a pause), Remove, Stop the running one, Open chat, recent finished ones with Run again. Pause queue / Resume queue; "Start queue at" a time (once: nothing starts before it); Digest when the queue is through or at a daily time.
- Digest: one notification (source "Chat queue", Settings > Notifications) and an entry in the notification list: what ran, finished, failed, needs you. The last digest also shows at the bottom of the Queue tab.
- A queued turn is your message, sent later: it runs with the tools you had when you queued it and no more than you have now. Approvals: auto-review decides; a call it holds is the timed Allow / Deny card (unanswered: denied, the turn carries on without it); cards that always ask wait for you (the item ends as "Needs you").
- After a restart the item that was running is marked Interrupted and the queue is paused; Resume queue (or Run again) when you want it to go on.

## Tips & limits

- Plans: with auto-review (the approval mode, or the Plan button green) a plan the agent proposes is approved by the reviewer and runs (a continued turn keeps the chat's Plan state); one it holds (an unrequested destructive step, a risk that can't be undone) waits for you on its card and in Needs you, and the run waits only on that plan ([[Manual/Plans and checklists#Approve, edit, drop]]).
- Approvals in a continued turn or a helper: auto-review decides. A call it holds is an Allow / Deny card with a deadline (`approval_card_timeout_minutes`, 10); unanswered it is denied with the reviewer's reason and the loop carries on without it. An automation's helper denies it at once. Cards that always ask wait for you, with a notice. Manual approval mode: cards as usual ([[Manual/Safety and approvals]]).
- Hard limits are only the settings above; reaching one ends cleanly with a line in the chat. "No progress" notes are guesses: they never stop anything; Lookout (`wakeup_lookout_watch`) or you decide. A card that waits for you ends a loop; the agent re-arms after your answer if work remains. Lookout can message a helper or stop work it finds stuck, with a line in the chat; write to resume.
- Helpers and wakeups only in agent chats, never in a chat-mode persona, a chat in the Trash or an archived project. A deleted or trashed chat takes them with it.
- A continued turn never gets more permissions than the turn that asked for it, nor than the chat has now.
- After a restart a loop waits for you: the Background tab says "Paused"; its list has "Paused after restart" with Resume. Resume continues what the restart cut off (the loop from the turn it was on, waiting continuations, interrupted helpers' results); writing in the chat drops the cut-off turn's continuation instead. Time wakeups missed by more than the catch-up window are marked missed; interrupted helpers show their partial steps and Retry.
- A wakeup never interrupts your own message: if you write first, it waits until your turn ends.

## See also

- [[Manual/Sub-agents and sessions]]: other models, the teacher, chats as tools
- [[Manual/Plans and checklists]]: plans that continue by themselves, steps run by helpers
- [[Manual/Safety and approvals]]: auto-review, cards that always ask
- [[Manual/Manual]]: all areas
