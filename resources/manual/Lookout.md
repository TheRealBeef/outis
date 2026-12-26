---
area: lookout
title: Lookout
summary: "Lookout: a read-only second model that reviews a chat or the focused window and offers suggestions (tips for the agent, memories, tasks, persona, filing); nothing runs without your click."
---
# Lookout

Lookout: a read-only second model that reviews a chat or the focused window and offers suggestions (tips for the agent, memories, tasks, persona, filing); nothing runs without your click.

## What it is

- Side reviewer (cow avatar): reads new messages, looks things up, gives suggestions and a short opinion.
- Tools: `search_chats`, `read_chat`, `find_wiki`, `manage_memory`, `find_tasks`, `manage_skills`, `manage_documents`, `find_entities`, `resolve_entity` (read actions only), the chat's files (`read_file` paged, `grep`, `glob`, `ls`) when asked from a chat turn, plus `web_search` / `web_fetch` unless web disabled. Every write refused. Asked by the agent (`ask_lookout`), it reads what the turn may read, never more.
- Its view of the chat is shortened; each cut is marked "[view cut: ...]" (only its view, not the page or answer), and it reads a page before calling it truncated. A long answer ends with "answer cut here".
- Effects only by your click. Exception: "Lookout may tell the agent directly" on = tips and checks go to the agent as advisory notes (next message or during the turn).
- One popup: on the chat it lists this chat's suggestions; on any other window, a view of that window.
- Model: Lookout role, else Utility, else the chat's model. Budgets: [[Manual/Lookout settings]].
- What it knows before looking anything up: your user page summary and standing rules (the Rules page, then the chat's project rules; trusted text only); then the memories that match the conversation (same ranking as the agent's), the best matching wiki pages (search rank, each tagged with how it matched: meaning, page name, every word, words only) and manual sections (search rank; manual search is by words only). Only your own items; it is told these may be loosely related and to ignore the rest.

## Where in the UI

- Chat: a cow tab on the top edge of the message box (right end, like the plan tab on the left); count = new suggestions, and the cow pulses gently in colour while there are some; one nod per new card, no popups; when Lookout sends something to a chat (Send to chat, Send to agent, a note it queues by itself, a live note to the running turn) the cow leans in and a dot leaves the tab. Click = Lookout popup on the chat. A wide window with free room right of the centred chat (no dock area there): the popup sits there, beside the chat, its bottom level with the composer's; it slides back over the chat when that room goes (only the left free: there, unless the plan is open in it). Never on a phone.
- Review running: the cow looks left and right and turns once now and then (cow tab, top bar icon; reduced motion: a slow pulse, no turns, nods or flying dot) + status on cow, popup, status line ("Checking your message", "Reviewing this turn", "Looking over the chat", "Taking in Lookout's note"); gone when done. Failed review: the popup says so (reason: Lookout log).
- On the chat: "Looking at: Chat" chip, Review, Lookout's opinion, Mute for this chat / Unmute, the cards, "Ask about Chat..." box. Cards act on and send to this chat only (other chats: read-only context).
- On another window: the top bar's Lookout (cow) button, `/open lookout` or shortcut `open_lookout` (unbound). Popup; "Open as window" docks right, "Back to popup" floats.
- Delivered notes: collapsed "Lookout note" lines under your message: "sent by you", "sent by Lookout", "Lookout's answer, sent by you"; above an answer: "during the turn".
- Settings > Lookout (gear in the popup's header): [[Manual/Lookout settings]].

## What you can do

- `/lookout [question]`: [[Manual/Reference/Slash commands#/lookout]]

### Automatic reviews

- Every N new user messages (`lookout_every` 1-5, default 1; Off = Review only), from the save of your message, on a free model slot (none free = waits): [[Manual/Lookout settings#When it runs]].
- Skipped: Lookout off, Nobody mode, empty chat, muted, persona Lookout = off, a review running.
- Persona override: Lookout setting / Off / every 1-5 messages ([[Manual/Chat and personas#Edit personas]]).

### Notes during a turn

- Tip found while the agent works (`lookout_interrupt`, with tell-agent on): reaches the agent at its next step (after a tool result, never mid-answer) as Lookout's advice, not your instruction. Max "Notes per answer" (`lookout_interrupts_per_turn`, default 2).
- During the final answer: one short closing round (agent adds a follow-up only if needed). No round or note left, or not live by setting: checked at the save; covered by the answer = marked addressed, else a note "on your previous answer (turn N, time)" with your next message (chip, x drops it); a newer message first marks it overtaken. Addressed or overtaken notes still reach the agent, as one short summary line each with your next message; the card says why.
- A second review at step 3 sees the agent's tool calls so far (catches drift); later steps that wrote, rendered, saved or sent something get another look (a few steps apart, at most 4 per answer, only with a free model slot); optional quick check before the first answer ([[Manual/Lookout settings#When it runs]]).
- Notes can land a few steps (or a turn) after Lookout looked, so they are written as flags for what comes next ("before the next render, check ...", "if not done yet, ..."), never orders to apply or revert something. Each says what it was based on and when Lookout looked; your latest message and the current state win over any note. Lookout never approves or blocks anything: approvals come from auto-review or you ([[Manual/Safety and approvals]]), plans from the plan reviewer.
- After an answer with tool calls (or a long one), once the chat has been idle a few seconds and a model slot is free, Lookout reviews the finished turn, so its notes reach the agent at the start of your next message, before its first step. Your message cancels a review still waiting or running (the message's own review then covers it). Not when Lookout reviews only every 2-5 messages, the chat is muted, or Outis is paused.
- Each review sees what the agent did since its last look (steps and their results, Gallery items made or replaced, plan changes, your latest message) and what the agent did after each earlier note, and is asked to raise only what is still open: one note per next action, naming the check to do before it.
- A note that lands after newer steps or a newer message carries a "Checked at delivery" line: the steps since, plus (with a free model slot, a few seconds at most) still relevant / partly addressed / addressed since / superseded by your latest message. The note itself is never removed for it.
- An open Lookout popup follows the answer live. Above the answer a "Lookout note ... at round N" line, cow nudge, toast. The agent may ignore it but says so.
- Lookout is a trusted source by default (Settings > Security > Trust): its tips and answers don't arm the agent's gate. Set Untrusted: outside content in the chat, a memory from it that Lookout was shown, or a Lookout read of web / mail makes them outside content.

### Chat suggestion cards

| Card | Button | Effect |
|---|---|---|
| Tip for the agent | Send to agent | note with next message |
| Worth checking | Ask agent to check | note: check before relying |
| Memory | none | saved by Lookout itself (dedupe; outside content stays outside): a durable line on any subject (you, your things, places, projects, topics, tools, Outis), with its page as subject; listed as Saved with Open / Undo |
| Skill | Use skill | note: use that skill |
| Persona | Switch | switches chat persona |
| Wiki | File chat | files chat into wiki |
| Task | none | created by Lookout itself; listed as Created with Open / Undo (several from one review: one entry, one Undo for all; also in Tasks > Recent changes). A card it could not create stays with Create task (title editable, list picker: the list Lookout proposed from yours, Inbox among them) |
| Answer | Send to agent | your question + answer as note |
| Lesson | none (Save only from outside content, not to memory) | saved by Lookout itself: memory / entity fact / wiki edit, listed as Saved with Open / Undo, or a skill update for review |

A tip or check about how to do or verify something names a documented route from Lookout's capability map (render report + a look to verify a visual, change the call and render again to change it, never edit a generated file); the note shows the manual section. A made-up route drops the card. Lookout leaves out memories about how tools behave and about this chat's work.

- Dismiss on every card (Undo toast); never proposed again.
- Wording follows the note's state: "I'd like to tell the agent", "I'll tell the agent (queued)" (x = Don't send), "I told the agent" (one line, last 4 kept), "Withdrawn: <reason>" (one line, Undo). Click opens, Minimize folds.
- Task (one Lookout could not create), persona, wiki cards: also Send to agent (this chat).
- Right-click / long-press a card: same buttons as a menu.
- Up to 5 suggestions per review.
- A card about something in the app can link to it: Open page / task / automation / document / entity / memory / chat / project / note, Open in Settings. Links only to items that exist and are yours. A wiki link also has Edit: the page opens in the wiki editor ready to type, even when you keep pages in reading view. `[[Page]]` in a card's text opens the wiki page.
- One tap with Confirm: an automation link adds Run now..., an open task Mark done...: "Will run:" first, then Confirm / Cancel; nothing runs before. Same rules as window actions (off in [[Manual/Lookout settings#Actions on windows]] = no button).

### Lessons and claim checks

- Lesson (after a turn, `lookout_lessons`): one exact change (diff for wiki / skill); its lead names the kind: Went wrong (a fix), Pattern noticed, Worked well, Your preference, Shortcut (older cards: Lesson). Checked against its store first; repeats only for the same target (not undone; drops logged). Lookout saves it itself (a Saved line with Open / Undo; the Rules page marks a rule it found as inferred); a skill change becomes an update in Review for updates (none if the post-use review has one). From outside content: a memory is saved as outside content (never always on until trusted); a wiki, entity or skill lesson stays a card with Save.
- "Agent promised X but didn't": after the turn. Lookup first (page, note, doc, task, automation, file in the chat's workspace; creates nothing); else a write call naming X counts (search/read don't). Found = no card (open one withdrawn, its note pulled); not checkable = "Couldn't confirm: <X> the agent mentioned".

### Review, Ask, Mute

- Review (or `/lookout`): one review, opinion + cards, at once; ignores every-N counter and mute. Not in Nobody mode.
- Ask box on the chat (or `/lookout question`): one question, answer as Answer card. Max 1000 chars question, 3000 answer.
- Mute for this chat: no automatic reviews there; Review still works.

### Window view

- "Looking at: <window>" chip follows focused window; click to pick another open window (list: [[Manual/Lookout settings#When it runs]]; always System review: [[Manual/System review]]; its issues each have Clear, which keeps one out of later reviews: [[Manual/System review#Clear an issue]]).
- Review: view of the window plus up to 4 cards: Tip, You can (pointer), Suggested action. Latest look comes back after reload.
- Ask about <window>: a question on that window.
- Suggested action: Run... shows "Will run:" tool and arguments, then Confirm / Cancel. Runs once, as you, via the normal tool path; warns when based on outside content.
- Actions allowed per area (narrow them in [[Manual/Lookout settings#Actions on windows]]), never delete, never send mail. E.g. task add/complete, email archive, automation pause, memory add, one setting (never protected ones).
- Wiki page: a "You can" card may have Tidy around this page: an Organise run over the open page and nearby pages, each change undoable in Activity ([[Manual/Organise]]).
- Settings window: Lookout reads the keys of the page you have open. A setting change card names setting, old -> new; Run... opens Settings at that field first ([[Manual/Lookout settings#Settings cards (Lookout on Settings)]]). A "You can" card that names a setting has Open in Settings.

### Send to chat

- Button Send to chat... on window cards and under the window view / answer (not on the chat's own cards). Once sent: one "Sent to chat" line (click: "Sent to <chat>"), no second Send; x on its chip offers it again.
- Chat picker: New chat, This chat, open and recent chats, search; never incognito ones.
- Queued as a Lookout note in that chat, sent once with your next message there; nothing runs by itself.
- Queued notes show as Lookout chips above the message box (also chat-card tips and automatic notes). x on chip = note dropped; the chat card it came from comes back.
- Note keeps the outside-content flag; it arms the agent's gate only with Lookout set Untrusted.
- Your chats only.

## Agent tools

- `ask_lookout` ([[Manual/Reference/Tools#ask_lookout]]): agent asks Lookout a question, waits (up to ~2 min). Answer framed untrusted: verify, never authorizes action. A second opinion, not an errand runner: Lookout (and the Teacher) see the agent's own tool list and answer "use your tool X" instead of fetching for it; a project worker is pointed at `lead_workers brief` / `proposal` / `message_lead`. Interactive chat turns only, Lookout on, not Nobody mode; not in sub-agents, automations or Lookout.
- `ask_lookout` with `escalate` on: asks the larger Teacher role model instead (works with Lookout off; needs `teacher_model`); may return a reusable skill ([[Manual/Sub-agents and sessions#Ask the teacher]]).

## Settings

- `lookout_mode`, `lookout_every`, `lookout_tell_agent`: [[Manual/Reference/Settings#Lookout]]
- `lookout_endpoint_id`, `lookout_model` (Lookout role, Settings > Roles, admin): [[Manual/Reference/Settings#Roles]]
- Defaults: on (off hides the cow, disables `ask_lookout`), every message, may tell the agent directly (off: tips wait as cards).

## Automations

None; Lookout never runs in automations.

## Tips & limits

- Review: 8 read-only rounds, 16 tool calls, 240 s timeout by default; tool results follow the agent's result size for the Lookout model's window; window reads up to 32,000 chars each, 64,000 together ([[Manual/Lookout settings#Model and limits]]), last 24 messages, 24000 chars of transcript. Window look 150 s, one per user at once.
- Context it starts with: up to 10,000 chars of memories (summary and rules at most 40%), 5 wiki pages (6,000 chars), 3 manual sections (4,000 chars); the quick check before the first answer gets 2,500 chars of memories and 2 wiki pages. Loading takes at most 8 s (quick check 1.5 s), else Lookout goes on without it.
- Keeps last 60 suggestions per chat.

## See also

- [[Manual/Lookout settings]]: feedback types, triggers, instructions, log
- [[Manual/System review]]: weekly review of the whole app, Review now
- [[Manual/Chat and personas]]: personas, per-persona Lookout
- [[Manual/Model hosts]]: Lookout role
- [[Manual/Safety and approvals]]: untrusted content, approvals
