---
area: plans
title: Plans and checklists
size_goal_exceeded: what a chat does (Auto, Ask, Plan, Goal, Research), plans and goals read best on one page
summary: "What a chat does (Auto, Ask, Plan, Goal, Research) and its plans: in Plan the agent looks things up read-only, asks its questions, and proposes a plan kept with the chat (and as a note in Plans/); you or auto-review approve it (the reviewer holds a risky step you did not ask for), edit or drop it; the plan tab and the Plan window show its steps live."
---
# Plans and checklists

What a chat does (Auto, Ask, Plan, Goal, Research) and its plans: in Plan the agent looks things up read-only, asks its questions, and proposes a plan kept with the chat (and as a note in Plans/); you or auto-review approve it (the reviewer holds a risky step you did not ask for), edit or drop it; the plan tab and the Plan window show its steps live.

## What it is

- What a chat does: the button beside the persona, "What should this chat do?". Kept per chat, the same on every device:
  - Auto (default): the agent picks what fits. For long or many-part work it can switch the chat to Plan or Goal, or start research, by itself; a line in the chat says so, with Undo ([[#The agent switches]]).
  - Ask: only looks and answers; changes nothing ([[#Ask]]).
  - Plan: makes a plan before it changes anything ([[#Plan mode]]).
  - Goal: your next message is the goal; the chat keeps working until it is done and checked ([[#Goal]]).
  - Research: your next message is the question; a research run reads many sources and writes a report ([[Manual/Research]]). The chat is then on Auto again.
- Plan mode: how a Plan chat reads your message. The agent may use every read action of every enabled tool, reviewed shell for looking around, and drafts ([[#Plan mode]]); other writes and sends are refused. It ends with a plan card. Nothing changes until the plan is approved.
- Questions: the agent asks on question cards (`ask_user`) and waits; the plan comes after your answers.
- Plan first (setting Plan cards): a short or obvious request needs no plan (`propose_plan` `not_needed`); that covers 2 changes (plan ticks and failed calls don't count); a third is held until it proposes a plan (a second `not_needed` gives no more).
- Plan card: plan proposed by `propose_plan`. Steps (with tools), Risks. Kept with the chat: deleting the chat removes its plans.
- Who approves a plan: under Plan two small choices set it for this chat, "Ask me first" (you) or "Auto-review" (the reviewer; the plan then runs on by itself). Not chosen: the approval mode decides ([[Manual/Safety and approvals]]). In a Goal you set, auto-review approves. The reviewer approves a plan unless a step is destructive and you did not ask for it, or can't be undone (a permanent delete or overwrite outside Trash / history, mail or messages, payments, other people's data, permissions or credentials). Approved: "Approved by auto-review: <reason>" on the card; it starts by itself. Held: "Auto-review held this plan for you: <reason>" on the card and in Needs you; it waits for you, whatever you chose.
- Plan note: every plan has a file, `Plans/<title> <chat id>.md` in the wiki folder (kept out of the wiki's views): title, Goal, Steps as a checklist (`- [x] step  (tools: ...)`, each step's result as `  > ...` lines under it), Risks, Notes (`- ...`), Added along the way. Rewritten after every change (History keeps each version). Edit it with **Edit** in the Plan window (or Obsidian): tick, add, remove, reorder or reword steps, edit or clear a step's `>` lines, edit / add / delete Notes bullets and Risks, edit, tick (`[issue, done]`), add or delete Added along the way lines, delete a step's `(tools: ...)` to clear them, change the title (the `#` line) or Goal; the plan follows, and the agent's next step works from your version. Any other line under Added along the way becomes a plan note. An approved plan stays approved; ticking every step finishes it. The agent cannot write the note; it changes the plan only with its planning tools (`update_steps`, `log_plan_item`, `update_acceptance`). Deleting the note leaves the plan (the next change rewrites it).
- Status: Proposed > Approved > Done, or Dropped. All steps ticked = Done.
- Plan that waits for your Start: ask any chat for one, for long or hard-to-undo work ("plan it and wait for my Start"). The card shows the plan (goal, done when, scope, constraints, assumptions, risks); with Start, Edit, Drop and "See the proposal" when it belongs to a review; until you press Start only reading runs, in the chat and its helpers. Ask for changes in the chat. Reviews and the wiki Restructure always work this way. A row the agent takes out of a Restructure's table after Start without doing it stays shown as taken out, and the goal check sees it.
- Active plan: the chat's one approved plan. Every agent turn there carries it as ACTIVE PLAN (read fresh, your edits included), so long work survives history trimming. Approving another plan drops the old one.
- Own checklist: with no approved plan, `update_steps` starts the agent's own checklist for the chat (in the plan tab, pinned into later turns like a plan); not your tasks.
- Step results: the agent records what a step came to (the answer, a TLDR of what was done, `[[links]]`, URLs, workspace paths), shown under the step; several over time are listed in order, each with its time. Plan notes: findings, decisions or a summary about the whole plan, in the plan's Notes. Records, not proposals: no buttons; kept whole (folded past three lines); "after outside content" as a small tag when that turn had read some (the text then reaches later turns as outside data).

## Where in the UI

- Composer: the button next to the persona chip shows the current choice (icon and name). Click opens the box "What should this chat do?": arrow keys move, Enter picks, Esc closes. Shift+Tab in the message box (plain Tab moves focus) or, on a phone, a swipe on the composer steps to the next choice (a swipe to the right: the one before). A choice made on one device shows on the others at once. While a goal runs the box shows only the goal: its text, the turn, helpers at work, Pause and Stop; your next message steers it. In a Nobody chat only Auto can be picked: there are no tools, and nothing is saved that a goal or a report could go on from; the other rows say why.
- Chat: plan card (thin accent on its left edge). Proposed: Approve and run, Edit, Drop (held by auto-review: its reason above the buttons). Approved: the auto-review line when it approved, Edit, Drop, progress line "Running: N of M steps done" with Open in the plan tab.
- Plan tab: first of the tabs on the composer's top edge (left, then Background and Continues), while the chat has a plan: icon, n/m, a dot per step (done green, current accented, pulsing while the agent works; scrolls to the current one), open added items per kind. On the messenger popup / pinned chat it is a vertical strip on its edge. Shows the approved plan, else the newest proposed, else the newest done. Click (or Enter): the plan opens upwards over the chat; click again, outside, the down arrow or Esc tucks it.
- Beside the chat: when the centred chat leaves a free gutter on its left (no dock area or window) wide enough, the opened plan sits there, level with the composer, covering nothing; else the right gutter, unless the Lookout popup is in it. When that room goes it slides back over the composer. Never on a phone.
- The plan (plan rail and Plan window): title, status; progress ("Step 3 of 5 · this step 45 s · 4 min", "Done · 5 steps · 12 min"; the clock counts only while something runs for the chat (a turn, helper, continuation or goal turn) and otherwise reads "Not running" with the time it stopped) with a bar; run controls (Running + Stop; Continues automatically + Stop; Paused + Continue; Stopped + Continue automatically; Checking + Stop); a change waiting for your approval; Changed since you last looked; the check's outcome; the steps (current accented, done struck through), each with its result and, when done, what its run changed (pages with Changes to their History, documents, workspace files with Diff); Notes; Added along the way; Edit, Drop (done: Hide), Show card (proposed); History. Edit in the note or on the card.
- Plan window: the side-panel button in the plan's head, the Plan row in Tools, `/open plan` Ctrl+K or shortcut `open_plan` ([[Manual/Reference/Shortcuts]], unbound by default) open the same plan as a tool window you can dock beside the chat (dock areas, stripes). It follows the open chat ("No plan in this chat yet" without one) and updates live.
- Phone: the same tab opens the plan as a bottom sheet.
- The planning tools' icon (`update_steps`, `log_plan_item`, `update_acceptance`, `report_plan_check`; `update_plan` in older chats) "Show plan" opens the plan.
- Settings > Agent Tools > Agent: Plan cards. Settings > Security > Approve: Plan edits ask; Steps added after outside content (Advanced).

## What you can do

### Plan mode

- `/plan [plan|auto|off|ask|goal|research] [request]` ([[Manual/Reference/Slash commands#/plan]]): sets what the chat does (none = Plan; off = Auto) and sends the request; other words = the request, in Plan. `/ask`, `/goal` and `/research` with your text do the same for theirs.
- Picking a persona that plans first sets Plan in a chat on Auto; leaving it goes back to Auto. Plan stays chosen after a plan is approved: while that plan is carried out nothing is held back, and the next request after it is planned again.
- Planner persona always plans (the other choices are off). Sysadmin / Coder starts with Plan ([[Manual/Chat and personas#Pick a persona]]).
- Plan mode forces agent mode; of MCP servers, only the tools a server you trust marks read-only run ([[Manual/Integrations and skills#Connect MCP servers to a chat]]).
- What Plan mode allows: reads of every enabled tool (list, search, view), web search and reading pages, your mail read-only, questions on cards (`ask_user`), asking for more tools, the chat's own plan (`propose_plan`), helpers.
- Shell and scripts (`bash`, `python`, and `host_shell` on top of its own host approval): allowed, but auto-review checks every call: looking around, measuring or a quick try-out runs; anything that starts the work (changing project files, installing, deploying, editing app data) is refused with the reviewer's reason ("Plan mode: this looks like implementation: ..."). In Manual approval mode you approve each call.
- Drafts: the agent may create and edit wiki pages only in `Plan drafts/<chat id>/` (e.g. options to compare); any other page or data stays read-only ("Plan mode: drafts only under ...").
- A helper started in Plan mode keeps Plan mode's tools for its whole life ("Plan mode" on its card); what it would change goes in its report. Writing work needs a turn outside Plan mode.

### Ask

- The server refuses every change: writes, sends, new plans, goals, wakeups, automations and MCP tools that change things. Reads of every enabled tool, web search and questions work; so do the tools an MCP server you trust marks read-only ("how many guests tomorrow?"). Nothing runs on a server you do not trust, whatever it says about its tools.
- Shell: plain lookups only (`ls`, `cat`, `head`, `tail`, `find`, `rg`, `grep`, `wc`, `stat`, `git status` / `log` / `diff`); anything else is refused, never asked for.
- Helpers started here only read, too ("Ask" on their card). A refused call says why and that you can pick another type.
- An approval card from before you picked Ask (or Plan) still works: Allow runs exactly that one call, Deny runs nothing; what the agent does next only reads. A message queued before you picked it only reads, too.

### The agent switches

- Only in a chat on Auto, from your own request: "Switched to Goal: ..." with Undo. Undo of a goal stops it; work already done stays. Undo of a plan drops it, of research stops the run. After an Undo the agent only suggests in that chat. A type you picked since stays. Once the plan is approved or dropped, or the goal or research is over, Undo goes and the line says so, on every device.
- You picked a type, or this chat has read outside content (web, mail): the agent can't switch; it may suggest one, "Goal may fit better: ..." with a button. Nothing happens until you press it.
- A switch gives no new rights: approvals and who approves a plan stay as they were.

### Goal

- The chat's run-until-met objective (`update_goal`); an aim to keep in mind is a target memory (lands in `## Goals`): [[Manual/Memory]].
- Pick Goal: the next message you send is the chat's goal. The agent works on it turn after turn: after each turn ends the server starts the next one by itself ("Continued toward the goal"), until a checker confirms the goal is met, a progress review pauses it or you stop it. Plans the agent proposes meanwhile go to auto-review (a goal the agent started itself: the approval mode decides).
- The agent keeps its progress with `update_goal` (done / total, what remains, what's next). Every turn starts with that progress pinned, e.g. `Goal: "..." · 340/1200 · turn 14 · remaining … · next …`, so it survives long chats.
- Done: the agent claims it with evidence; a separate checker (the approval reviewer's model) compares the claim and the turn's work with your goal. The claim is refused while plan steps, items of a review or rows of a Restructure's table are open; the checker also gets Outis's own count of what was done. Not met: its reason goes into the next turn and the work goes on. Met: a summary card in the chat and a notification (Settings > Notifications, "Chat goals").
- Goal tab on the composer's top edge: "Goal · 340/1200 · 14 turns"; click it for the goal, progress, the checker's last "not met" reason, Pause (the running turn ends, helpers hold at their next step; Continue goes on) and Stop (ends the goal and the running turn). The same buttons are in the box of the button beside the persona. Stop this chat, or Cancel on its next turn, also end it; picking another type does not. Writing in the chat does not: your message steers, then the goal goes on. A new goal: Stop, then pick Goal again.
- No turn or time limit. After 25 runs in a row without you (`autonomous_run_check`, Settings > Agent Tools > Long runs) a progress review checks the work: it goes on, goes on with a hint, or pauses and asks you ([[Manual/Continuations and helpers]]). Every turn keeps the steps-per-turn cap. `goal_max_idle` (3): after that many turns whose progress did not change, the next turn gets a strong note and the Lookout looks; it never stops the goal.
- A held call in a goal turn works as in any continued turn: auto-review decides; a call it holds is a timed Allow / Deny card, denied when unanswered, and the goal carries on ([[Manual/Continuations and helpers]]).
- After a restart the goal pauses; Continue (Goal tab, Background tab or Needs you) goes on. Dropping a plan of the goal pauses it too: write what to change, or Continue.
- The goal is met only once its helpers are done. A new chat starts on Auto.

### Approve, edit, drop

- Auto-review approved it: nothing to press; it starts after the turn that proposed it. Edit, Drop or the plan's Stop still work.
- Approve and run (a plan waiting for you): marks approved (the chat's active plan), switches to Agent, sends "Carry out the approved plan". It then continues by itself, one step per turn (plan: "Continues automatically", Stop); a step marked Helper in the editor runs as a helper ([[Manual/Continuations and helpers]]).
- Exact "yes" / "no" message, or Enter in empty box (approve), answers the newest proposed card if no message of yours came after it.
- Carried out by (card): the persona the agent picked for the work (e.g. Animator for an animation). Change it with the picker before you approve ("Keep <current>" = no switch). Approving switches the chat to it, with the usual handoff card and Undo, so the run and the steps after it go as that persona. Auto-review approval: switches with persona switching Automatically, shows a "Switch to X?" chip with Suggest. Persona switching Off: plans name no persona.
- Edit (card): inline editor. Change title, goal and step text; tick steps; move steps up / down; remove; Add step (Enter in a step adds one below). Save or Cancel (Esc). Edits reach the agent's next turn. If the agent ticks the plan while you edit, Save is refused ("Plan changed by the agent", nothing lost): Reload shows the current plan.
- Drop: marks dropped; it stops being the active plan.
- Edit (card, plan view, Plan window; a plan picked in Ctrl+K): the plan's Markdown, edited in the Plan window. Saving is the plan's edit (above).

### Follow progress

- Agent ticks steps by number with `update_steps`, each with its result; card, tab, plan view, Plan window and the note update live (also from helpers, other tabs and devices). The current step is the first open one. Up-to-date check: when a working turn is about to end with nothing set to continue it (in a goal chat: once the agent claims the goal), the agent gets one note to tick each step it finished and log blockers or workarounds, also after a tick that turn. Nothing ticks steps by itself.
- Check (setting Check a finished plan, on; in a goal chat the goal's check is the only one): the agent's last tick makes the plan "Checking"; one short turn, read-only until its verdict, checks the goal against what each step changed, your messages since you approved the plan (a later choice wins), the step results and notes against what it reads now, and the Gallery items made or replaced. Passed: Done + note. Failed: the steps to redo reopen ("check failed") and the same turn redoes them with a step's tools; ticked again, the check runs again. A plan is done only when its check passes: a failed check never ends it. If a check fails again with nothing changed since the last one, the plan stays open and pauses: the agent says which points are not met and what blocks them; continue it or accept a point as it is. Stop or no verdict leaves it open and paused ("Check stopped" / "Not checked", last step reopened): continue it. Your ticks never check.
- Your edit wins: an `update_steps` call sent before the agent saw your edit is not saved; the agent gets your version back and works from it.
- Ticks, new steps, rewordings, removed and reordered steps save at once (default): the plan shows "Step change" with the diff, the changed steps are marked changed, and Undo puts the earlier steps back while nothing changed since; the plan note keeps its history. Steps added or reworded after outside content in the chat (untrusted sources: web, mail, MCP; also earlier turns) are marked "after outside content". Settings Plan edits ask (Always / Only after outside content) and Steps added after outside content (Ask) bring back the plan change card: Approve applies it (Undo while unchanged); Reject keeps the old plan. Either answer continues the turn (also from Needs you) and never marks the chat as outside content.
- While a change waits: a pulsing dot on the plan tab, "Plan change waiting for you" + Review above the composer, and a Needs you entry.

### Acceptance points

- What you will check the result against: the agent writes each requirement, limit, order or look you ask for (and each later correction) as a point on the plan, or on a checklist of its own when there is no plan. They show under the steps as Acceptance with "2 of 5 met", and on the plan card.
- When you state none (or leave the obvious ones unsaid), the agent drafts 2-5 ("proposed by the agent"): what you will look at, the defaults it picked. Each point is one checkable claim about the result, in your words; the plan's auto-review flags a point that bundles claims, repeats another or is about the process, for the agent to fix. It asks first (one card) only what changes the result and has no sensible default. Keep (pin) or Edit makes a proposed point yours; Remove drops it. The agent may reword or drop its own proposed points, never yours. Proposed points are checked like the others.
- A point counts as met only with evidence: the id of a tool result that saw the current result (a read, test run, search, render or look at frames). Alt text, the spec and the agent's notes never count. When the file is rendered again, points that relied on the old file reopen ("reopened" with the reason) and the agent must say so in its answer.
- Before a working turn's answer goes out, open points come back to the agent once: it checks them or says which are not verified. The plan check cannot pass while a point lacks current evidence.
- Yours to change: Add point, Edit, Remove, Keep (proposed points), Mark met (your own check counts), Accept as it is (waived by you: the point no longer holds up the answer or the check) and Not checked yet. When you accept a point as it is in an answer to the agent's question, the agent records it waived with that question card as the evidence.
- After you approve a plan (or pick an answer the agent marked as "go ahead"), the next turn must do the step or name what blocks it: a question or a new plan first, a turn with no change, or many reads without a change each get one reminder. A question card pauses the plan's automatic continuation until you answer.

### Changed since you looked

- Any change you did not make (ticks, new or changed steps, added or resolved items, an approved change) puts a dot on the plan tab.
- Open the plan: "Changed since you last looked" with counts and What changed (the step diff, ticks, items); changed steps and items carry a chip (new, changed, moved, done, reopened, resolved). Opening marks it seen; the chips go when you tuck it away. Your own edits never count.
- Hover a step or item: the turn it was added / changed / done in.
- Away (no Outis tab showing that chat for 90 s; a restart keeps who was watching): only a change waiting for your approval sends a notice (Settings > Notifications, source "A plan change waits for your approval while you are away"); ordinary edits and ticks send none and stay marked changed in the chat.

### Added along the way

- The agent adds items to the plan as it works, no approval card: Issue (a problem it hit), Workaround (what it did instead), To do (left for later or for you). (Its notes are step results and plan Notes, above.) Each shows its icon and label, its step (also a mark on that step), and "after outside content" when that turn had read some (never the skills list; later turns keep the outside-content checks until you remove it).
- On the plan card, the plan view (counts per kind; each item a line with its kind, step and buttons, its text full width below; always shown), the plan tab (one marker per kind with its open count), History and the note. They follow their step when steps move.
- The agent can resolve its own items and correct its own items, notes and results (never yours, never steps). Resolve / Reopen (tick) and Remove (x) are yours; Remove has Undo.
- History (plan view): every approval, tick, edit, step change and added / resolved / removed item, newest first, with who and when.
- Items reach the agent's next turn with the plan; marked items and steps go as outside data, not plan rules. Also added once a plan is done (leftovers). The skill review (issues, workarounds) and Lookout lesson cards (such an item in the reviewed turns = went wrong) never get marked ones.

## Agent tools

- `propose_plan` ([[Manual/Reference/Tools#propose_plan]]): `title`, `goal`, `steps` (each with tools), `risks`, `acceptance` (your acceptance points), `proposed_acceptance` (points the agent drafted when you stated none), `persona` (who carries it out; switched to on approval; unknown or chat-only personas refused, naming the choices). Keeps the plan with the chat, shows card, ends turn; with auto-review the reviewer approves or holds it first. Refused in Ask. Max 30 steps. Open questions go to `ask_user` first (a call with `questions` is refused). Available in Plan mode; outside it only as Plan cards setting allows, agent mode only.
- `update_goal` ([[Manual/Reference/Tools#update_goal]]), `start` = the goal, to start one (Auto chats; else it is only suggested); in a running goal: `done`, `total` (numbers), `remaining`, `next` (send what changed); `claim_met: true` + `evidence` = done, checked after the turn.
- The agent's planning tools (no `action` field: the fields sent say what to do; a wrong shape gets an error naming the right call, nothing is changed; `update_plan` of older versions is gone and a call to it runs nothing):
  - `update_steps` ([[Manual/Reference/Tools#update_steps]]), no card unless steps reshape: `step` + `done: true` ticks (false reopens; + `result` = what the step came to); `step` + `result` = a result without a tick; `steps` = the whole step list in order, to revise the steps or start its own checklist (unchanged steps keep their ticks and results). Sent together, the list is saved first, then the tick, and the result says so. Steps are fixed during the plan check.
  - `log_plan_item` ([[Manual/Reference/Tools#log_plan_item]]): `kind` issue / workaround / todo / note + `text` (+ `step`) adds an item or plan note; `id` + `resolved` closes or reopens one (+ `text` = how); `id` + `text` corrects the agent's own note, result or item.
  - `update_acceptance` ([[Manual/Reference/Tools#update_acceptance]]): `acceptance` records your stated points (`correction: true` after a correction), `proposed_acceptance` its own drafts; `ticks` [{`item`, `met: true`, `evidence` (ids from results)}] ticks, `met: false` + `note` marks one not met, `waived: true` + `evidence: [uq-...]` (your answered question card) records that you accepted it as it is; `reword` and `remove` change or drop its own points only.
  - `report_plan_check` ([[Manual/Reference/Tools#report_plan_check]]), in the check turn only: `passed` + `note`; failed: `redo_steps` (reopened) and `reopen_points`.

## Settings

All in [[Manual/Reference/Settings#Agent loop]].

- `plan_cards_mode` (Plan cards), outside Plan mode:
  - `first_and_big` (default, "First message and big tasks"): first request: short plan unless short or obvious; later, big only. Reads never wait (read tools, list / search, shell lookups: `ls`, `rg`, `find … 2>/dev/null`, `git status`); draft cards and wizard chats aren't held; a held call shows "waits for a plan", not failed.
  - `big` ("Big tasks"): 3+ steps that change things.
  - `always` ("Before any change").
  - `off` ("Only in a Plan chat").
- A chat on Plan always makes a plan, whatever the setting.
- Who approves: the choice under Plan; a Goal you set = auto-review; else the approval mode. Reviews: Settings > Security > Approval log (tool `propose_plan`).
- `plan_edits_ask` (Plan edits ask): `never` (default: rewording / reordering / removing steps applies at once, shown changed, Undo), `always` (a plan change card) or `outside` ("Only after outside content": the card only after the turn read outside content).
- `plan_outside_adds` (Steps added after outside content): `direct` (default: added at once, marked) or `ask` (a plan change card).
- `plan_verify` (Check a finished plan): on (default) or off (`report_plan_check`: `passed`, `note`, `redo_steps`, `reopen_points`).

## Automations

None.

## Tips & limits

- Plan text pinned into a turn capped at 8192 chars (each step result there: its first 400 chars, ending "… (full result in the plan note)" when cut; the plan keeps it whole). Results and notes keep their lines and indentation (code, nested lists; in the note each result line has its own `>`). Storage guards only: 100000 chars per item / note added and per step result (all of it; past it the text ends in "[cut: N more characters]"), 120 live items per plan.
- Plan files live in `Plans/`, behind the scenes: the Wiki tree and graph hide `Plans/` (Internal folders shows it), and wiki search, tags, backlinks, `find_wiki` search / list / map / graph / lint, Tidy / Organise and the structure / filing wizards leave them out. Edit, Ctrl+K and `find_wiki` with `folder: Plans` still reach them; `[[links]]` to them work.
- Plans travel with Chats in Settings > Data export, backup and Reset.
- The agent's own checklist is turn scratch; real to-dos go through `change_task` ([[Manual/Tasks and calendar]]).

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Chat and personas]]: personas, Plan chip
- [[Manual/Safety and approvals]]: approvals while running
- [[Manual/Wiki]]: plan notes (Plans/)
