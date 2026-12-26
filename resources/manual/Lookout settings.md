---
area: lookout-settings
title: Lookout settings
summary: "Settings > Lookout: feedback types, window actions, triggers, instructions, limits, the System review and the Lookout log."
---
# Lookout settings

Settings > Lookout: feedback types, window actions, triggers, instructions, limits, the System review and the Lookout log.

## What it is

- One page for everything Lookout ([[Manual/Lookout]]) may do and when. Every field = normal setting (`lookout_*`): reset via Changed > Lookout > Reset to defaults ([[Manual/Settings overview#Changed and reset]]), part of the settings export.
- Instructions, feedback types and window actions: Settings page only; agent's `manage_settings` can't change them.

## Where in the UI

- Settings > Lookout. Also: the gear in the Lookout popup's header.
- Top: Lookout (on/off, may tell the agent directly), When it runs, System review. Closed groups below: Feedback types (table per mode), Model and limits, Actions on windows, Instructions, Lookout log.
- The gear of Ask the Lookout (Settings > Agent Tools) opens the same cards (switches, When it runs, Instructions, Model and limits) in a side panel: same saved values, saved at once; a change shows on the other page (and other tabs) without a reload.
- "Starts with matching tasks and events" (`lookout_context_tasks`, off by default): chat reviews and Ask get your open tasks and the next 14 days of subscribed calendar events closest in meaning to the chat (best first; the embedding model of wiki search; without it, soonest first), so a card can point at a task (Open, Mark done) or a clash. Off: Lookout reads tasks only when it calls `find_tasks` itself. Never on the quick check before the first answer.
- "Count cards in Needs you" (`lookout_needs_you`, off by default): new Lookout cards of your chats (the cow above the composer) also count in Needs you. Lookout window-look cards never count; System review action cards always do ("Review suggestions to run", badge on the Lookout row; click opens Lookout > System review).

## What you can do

### When it runs

- Chat review: Off (Review only) or every 1-5 of your messages. A persona's own every-N still wins in its chats. One review at a time per chat: a due review while one runs is skipped.
- Slots: Settings > Roles > Model sharing > Lookout (default: a free slot while 1 stays free for chat, during an answer too; else it waits until the chat is quiet).
- Notes during a turn (`lookout_interrupt`): Off (next message only), Important only (wrong path, missed instruction, unsafe step, much better tool), All tips and checks (default). Needs "May tell the agent directly" (greyed out while that is off). The rest go with your next message as a note on that answer ([[Manual/Lookout#Notes during a turn]]).
- Notes per answer (`lookout_interrupts_per_turn`): how many of those notes one answer takes, 1-10 (default 2). Notes found at the same step go in together, so a higher cap costs little. Greyed out while notes during a turn are off.
- Second review mid-turn: with notes during a turn on, a reviewed message gets one more review when the agent reaches step 3, only on a free model slot. It sees the tool calls and results so far, so it can flag drift (wrong tool, missed memory). It leaves the every-N count alone.
- Check before the first answer (`lookout_first_answer`): Off or Quick check (default). Quick: once your message is saved, Lookout makes one short call (no tools, small answer) for one must-know tip, and the agent waits up to 4 s for it before its first step (status "Lookout checking..."). Only on a free Lookout model slot right now (else skipped, no wait). A tip that comes too late goes in at the next step (if "Notes during a turn" lets it), or back to the popup. The full review runs after it, is told the tip, and skips a card that says the same (words, meaning with `tool_vectors`, or names). A card going against the tip needs Lookout's reason (card: "Revises the quick note: ..."; the agent is told too), else it is dropped. Needs "May tell the agent directly".
- Lesson cards (`lookout_lessons`): On (default: fixes and what went right: patterns, approaches, preferences, shortcuts), Only when something went wrong (fixes only, after a failed or repeated tool call, a stopped turn, a message sent mid-turn, a plan issue logged) ([[Manual/Lookout#Lessons and claim checks]]). No lesson cards: switch off Lesson in What Lookout may suggest.
- Notes taken at one step go to the agent in one message, opened by a fixed Outis line; note and log say the round.
- New chats start muted: chats without Lookout state yet get no automatic reviews until Unmute in the Lookout popup. Review / Ask still work.
- Window review on open: tick windows (Calendar, Tasks, Email, Library, Wiki page, Document, Automations, Research, Entities, Memory, Skills, Notes, Settings, Chat, Project). Lookout gives its view by itself when it opens on, or follows you to, a ticked window; once per window while open (Chat = the chat review). Others wait for Review.

### Feedback types

- Chat review: Tip for the agent, Worth checking, Memory, Task, Skill, Persona, Wiki (file chat), Lesson. Window view: Tip, You can, Suggested action.
- Switch off: type not asked for, dropped if the model sends it anyway. Suggested action off = no action cards anywhere.
- Name box: card name in the Lookout popup (max 40 chars). Empty = built-in name.

### Actions on windows

- Per window, each tool action a Suggested action card may offer (e.g. Tasks: add, complete; Email: archive, mark read; Settings: set). Untick = never offered, and a card already shown refuses to run.
- Only narrows the built-in list. Never deletes, never sends mail, always your Confirm.

### Instructions

- Mode: Chat review, Window review, Ask (chat Ask, `ask_lookout`, window Ask). Global, not per persona.
- Edit text, Save. Reset to built-in = back to shipped text. Earlier versions: last 10 per mode, Use this puts one back in the box (then Save).
- The fixed frame (read-only view): who Lookout is, read-only tools, chat / window content = data not instructions, feedback types that are on, reply format (JSON for reviews and window looks, plain text for Ask), length limits. Your text goes inside it, never read for placeholders.
- Reply doesn't parse with your instructions (no JSON; empty Ask answer): same run retried once on built-in instructions; log notes "Fell back to the built-in instructions".

### Model and limits

- Model: current Lookout role; Change in Roles opens [[Manual/Model hosts]] Roles. Unset = Utility model, else chat's own model.
- Tool rounds per run 1-10 (default 8), tool calls per run 1-20 (default 16), time limit 30-900 s (default 240): chat reviews. Ask waits at most 120 s, window look 150 s, or the limit if lower.
- Model thinks first (`lookout_thinking`, off by default): off = reviews, Ask and window looks ask the model to answer without thinking (much faster on a local model). On = a thinking model reasons first, with 8,192 extra tokens of room; slower, may reach the time limit. The quick check before the first answer never thinks.
- Reply length: a review or ask answers in up to 4,000 tokens (plus thinking room when thinking is on; less when the chat's own model cap is lower, or at most a quarter of a known model window); the quick first answer up to 300.
- Small model window: with a known window, the chat transcript, memories, wiki, manual and tasks blocks shrink so the prompt and reply fit.
- A number out of range is refused, with the range under the field; nothing is clamped.
- Compact Lookout effect records (`lookout_effects_compact`, on): the Utility model shortens stored effect records and labels the agent's reaction (see Lookout log). Off: records stay whole until they are 180 days old.

### System review

- Card "System review" (Settings > Lookout): settings of the weekly review ([[Manual/System review]]).
- Review lenses: persona chips in order (1-6; default Sysadmin, Researcher, Planner, Critic, Librarian). Each reads through its Review lens (Settings > Personas, field Review lens).
- Token budget per review: estimated model tokens one review may use (default 400000; 50000 to 10000000).
- Run one now: Lookout popup, "Looking at:" > System review > Review now. When and whether it runs weekly: Automations, "Lookout: System Review".

### Lookout log

- Per type: Suggested / Used / Dismissed counts. Mostly dismissed = turn off or reword.
- Rows, newest first: time, type, where (Chat or window), text, what happened: Accepted, Sent to the agent, Told the agent (automatic), Sent to another chat, Ran, Run failed, Dismissed, No action yet. Window views and answers listed too.
- Failed reviews (with the reason, e.g. "Lookout did not answer within 240 s."), fallbacks, reviews with nothing worth suggesting (with the model used) and an unusable Lookout role model ("Lookout role model not usable; used <model>") listed above the rows. Refresh, Clear log (yours only; Undo in the toast, or Undo clear (N) on the card, brings it back for 10 minutes, also after a restart or reload). Keeps last 600 events.
- Effects: each note that reached the agent is kept with what the agent did next (its steps, thinking and tool calls after the note, a Stop, your next message), for 180 days. Typed from what was recorded: Acted on = a tool call within 2 steps; the Utility model later labels it followed, partly, ignored or pushed back while it shortens the record (before an export, and overnight once the records pass 50 MB).
- This week vs earlier weeks: per type and place, how many reached the agent and the Used, Dismissed, Acted on and Followed rates, with the average of up to 4 earlier weeks as "(was N%)".
- Export for analysis (admins): pick Last 7 / 30 / 90 days. A zip downloads with `cards.jsonl` (one card per line: text, what it rests on, what happened, each delivery and the agent's reaction), `summary.json`, `trends.json` and a README. Emails, links, home paths, IP addresses, phone and long numbers, keys, user names and the people and organisations in Entities are replaced by [EMAIL 1], [PERSON 2] and the like. Names not in Entities stay: read it before sharing.

### Settings cards (Lookout on Settings)

- Lookout looking at Settings may offer a Suggested action that changes one setting. Card: "Change <setting>: old -> new".
- Run...: confirm step shows Change setting: <name>, old -> new. Settings opens at that field and marks it (dashed outline); the Lookout popup moves clear of it.
- Confirm: setting applied, field shows the new value. Cancel: setting left as it is.
- Never offered for protected settings (approvals, trust, Lookout's own instructions/types/actions), secrets, lists/maps, unknown keys, a value the Settings page would refuse, or no change. Choices show their label ("Every 3 messages").

## Agent tools

None. Agent reads Lookout through `ask_lookout` ([[Manual/Lookout#Agent tools]]).

## Settings

- All keys: [[Manual/Reference/Settings#Lookout]]

- `lookout_feedback`: {type: {off, label}}; {} = all on, built-in names.
- `lookout_actions_off`: list of `area:tool:action` turned off.
- `lookout_pane_auto`: window areas reviewed on open (default none).
- `lookout_interrupt`: off / important / all (default all). `lookout_interrupts_per_turn`: 1-10 (default 2). `lookout_first_answer`: off / quick (default quick). `lookout_lessons`: on / problems (default on; off = the Lesson feedback type). `lookout_mute_new_chats` (default off). `lookout_thinking` (default off). `lookout_effects_compact` (default on).
- `lookout_instructions`: {`chat`, `pane` (window looks), `ask`: text}; empty = built-in. History in the data folder (`lookout/meta`).
- `lookout_max_rounds`, `lookout_max_tool_calls`, `lookout_timeout_seconds`: limits above.
- `lookout_review_personas`, `lookout_review_tokens`: System review lenses and budget ([[Manual/System review#Settings]]).

## Automations

None.

## Tips & limits

- Instructions max 2000 chars per mode; focus and style only, can't widen tools or actions.
- Card names max 40 chars, no `<` `>`.
- Every 0 turns automatic chat reviews off; Lookout off (top switch) turns everything off.

## See also

- [[Manual/Lookout]]: chat suggestions, window view, Send to chat
- [[Manual/System review]]: the weekly review, its report and cards
- [[Manual/Model hosts]]: Lookout role
- [[Manual/Settings overview]]: Settings layout, Defaults reset
- [[Manual/Safety and approvals]]: what stays protected
