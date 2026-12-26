---
area: context
title: Context and compaction
summary: "Context fill (header pill, message rings, What the model saw) and summarizing older turns: auto compaction, /compact, editable /recap cards; plus /usage."
---
# Context and compaction

Context fill (header pill, message rings, What the model saw) and summarizing older turns: auto compaction, /compact, editable /recap cards; plus /usage.

## What it is

- Context = full prompt of a turn: system prompt, tool schemas, injected context (memories, references, Lookout notes, date...), compaction summary, chat messages.
- Compaction: older turns replaced by a summary; recent tail kept verbatim. Originals archived, not deleted.
- Three kinds, shown on the in-chat marker: Context summarized (auto), Context compacted (`/compact`), Recap in use (`/recap` card used as context).
- Summary model: Utility model if set, else the chat's ([[Manual/Model hosts]]).
- Summary content: dated "done" lines (finished actions not redone), the open ask, your rules verbatim, object states.

## Where in the UI

- Chat header: context pill (ring + %). Green, orange from 70%, red from 85%. Hover: used / window tokens, breakdown (System prompt, Tool schemas (N), Injected context with its parts: always on, memories, wiki sections, skills, entities, related, other; Summary, Chat) and basis (last prompt sent / adjusted, dated; or estimate). Tool schemas = definitions, not results (counted under Chat). Click: Chat Context popup.
- Chat Context popup: Used, Usage, Window model, Messages, breakdown; per-chat toggles Memory extraction, Memory injection, Skills in this chat (skills index and matching how-tos); Thinking (= composer chip, [[Manual/Model hosts#Thinking]]); slider Temperature; Auto compact (50-95%, global, read-only for non-admins); Compact button.
- Answer footer: ring with % (click: Model, Usage, Window; Compact context from 70%) and What the model saw (layers icon).
- Recap card pinned above chat; summary marker = collapsed line where compacted turns were; compaction divider = dashed "Context compacted" line where each compaction happened.

## What you can do

### Auto compaction

- Runs when the full prompt reaches `auto_compact_threshold_percent` of the window (default 85%) on any window size; after an answer it runs ahead of time in the background within 5 points of that (from 80%), and inside a running turn it waits until 5 points past it. Sooner only with a Fixed input budget or on a small window: 10 points before that limit. Settings > Agent Tools > Context shows the real start. Checked again on the prompt as assembled.
- Frees room in order: oldest tool results (one-line digest), then oldest call args (enough only 10% under the threshold), then a summary of old turns (from originals, not digests). Switches per step: [[Manual/Context settings]].
- Old part too big for the summary model's window: overlapping chunks (two = first 60% + last 60%), each leaving the summary its output room, then merged; exact values, paths, ids kept. Never fails the turn.
- One message started a long run (many tool rounds, loop hops, wakeups) bigger than the kept tail: the run itself is cut between rounds. Your message stays verbatim, the newest rounds stay, the middle ones become the summary's Current Task Progress (done, results, decisions, open problems), so the agent carries on instead of restarting. A tool call never parted from its results.
- Last resort (agent input budget): digests first, then whole oldest turns dropped, never half a turn.
- The summary ends with "### User's own words": every message you typed in the folded turns, word for word with its message id (oldest first; over 24,000 chars your first message and the newest that fit; one over 4,000 chars cut in the middle, read_chat has it whole). Not added when the summary failed.
- The summary is checked before it replaces the turns: empty, cut off, far too long, missing its User Goal / Open Ask sections, copying the chat instead of summarising, or continuing the chat with a tool call (retried with a nudge). Each summary call gets 3 tries.
- Tool results never push one step past the threshold: when little room is left they are saved to files with a shorter preview ([[Manual/Files and shell#Oversized tool output]]).
- Summary failed all 3 tries: nothing is changed while the chat still fits; the next round tries again, then the model cools down 1 min / 5 min / 15 min. Chat no longer fits: the folded turns are saved to `Chats/<chat>/History/history-<time>.md` and summarised from that file in parts ("Compacting from the saved history: part 2 of 5"). A part that still fails is named in the summary by its lines in the file (the agent can read or grep it) and is tried again at the next compaction.

### Compact now

- `/compact` or Compact button: summarize all but a short recent tail (about 10%). Reply: "Summarized N older messages, kept M". Long run after one message: same cut as auto, between finished turns (each loop hop / wakeup turn is one; a turn's own rounds stay whole once saved).
- Nothing to compact says why: "the context is only N tokens (M% full)", "everything since your last message is a single tool round" or "... is one saved agent turn, which stays whole".

### Recap card

- `/recap [focus]`: recap card of the whole chat; nothing changes yet. Needs 2+ messages, no running answer.
- Card buttons: Use as context (replaces covered turns, archives them), Edit (inline, Save / Cancel), Collapse / Expand, Dismiss.
- A new `/recap` replaces the draft; card returns on reopen until used/dismissed.
- Recap and /compact: summary model fails = error, nothing changed.

### Compaction marker

- Every compaction (auto, `/compact` / Compact button, recap Use as context) saves a divider where it happened: before the message of the turn it ran for, else after the last answer. Kept on reload and through later compactions (a log); never sent to the model. Auto mid-turn: shows live, chat stays scrolled where it was.
- Divider line: Context compacted, kind (Auto / Manual / Recap), time, messages folded, tokens before -> after (% of window). Phone: kind and time only.
- Click / Enter / Space expands (Enter again collapses): Auto / Manual compaction + date; Messages before -> after (N folded); Tokens before -> after of the window (%); Written by <model>; "Compacted from the saved history <file>" when the chat was summarised from its saved file. Then the handoff document: summary the model got in place of the folded messages, Markdown, scrolls inside (max half the screen). Copy = its text. Show / Hide folded messages: the archived originals, read-only, with tools used.
- Summary marker (top, where folded turns were): summary the model reads now, note "archived, not deleted", same figures (compactions since this feature), Copy, Edit (marker shows "edited"; the divider keeps the text as written), Show / Hide folded messages.
- Cheap pass only (old tool results to digests, no summary) changes the prompt, not the chat: no divider.

### Turn status line

- Under the last message while running: spinner, activity ("Thinking", "Running bash (12 s)", "Checking bash" = approval review, "Lookout checking", "Queued: model busy", "Waking model server"), elapsed, Stop (if this tab can; Tab reaches it; focus stays there while running, then the message box). Also messenger popup, list dot tooltip.
- No output 20 s: "Still working, no output for N s". No heartbeat 35 s: asks the server.
- Ends: Stopped, Error, Ended (end unknown: restart), "Waiting for your approval" / "... answer" (also on opening a chat with an open card; another chat's row gets the dot).
- Ended turn: "Finished at 14:05" (24-hour clock in your time zone; "16 Oct, 14:05" other days) under the reply / Stopped / Error line. Latest turn only, kept on reload (error with no reply: Error line + reason), not slash replies.

### Stopped turns

- Stop (send button while running) saves the turn as it stood: step text, tool cards + results, thinking, Lookout notes. "[Message interrupted]" + Resume; nothing yet = "[Cancelled by user]". Kept on reload.
- Later turns: model reads "[Stopped by user mid-turn. Done before stop: R1 <tool> "<command>" -> exit 0 ...]" on that answer, plus the tool results whole as outside data. Cut-off calls and maybe-run effects (unconfirmed send, write) named so the agent checks first; tool grants left out.
- Call stopped during approval review keeps its card: "stopped before it ran" (model reads "... (not executed)").
- To drop a stopped turn's results: edit your earlier message, don't send a new one.
- Resume of a stopped tool turn answers below it (both kept); a text-only one is merged.

### Earlier turns' tool work

- Append-only, every host: an earlier turn goes back exactly as it was sent: its context block ("[Outis context for turn N ...]": recall, rules changes, date; read as of that turn), your message, every step and result, the answer. Nothing already sent is rewritten (earlier results and images stay too), so the next message starts at once; only compaction rewrites. The always-on rules stay the same for the whole chat; a rule saved later arrives once as a "changed since" note in that turn's block. Outside results arm the approval gate.
- Thinking: the model's Keep earlier thinking ([[Manual/Model hosts#Thinking]]) decides: on, every step and answer keeps its thinking exactly; off, thinking never goes back (NInfer: the template drops it from earlier turns). Without a setting: on where the server takes it back (local, OpenAI-compatible, DeepSeek, Ollama), off elsewhere (OpenAI, Anthropic, ...).
- Turns saved before this or too big to save (over 1,000,000 chars) come back as a record: "[Outis note] Tool calls made before the next answer: R1 "<step text>" R1 <tool> "<args>" -> exit 0 ..." plus every result as outside data, verbatim, no thinking; fluff dropped (tool grants, repeats "result same as R2", bare "ok", progress redraws, nested outside-data headers); written files show path + what changed. A stopped turn has its stop line instead. Off switch: [[Manual/Context settings#Tool results]].
- Pill: Chat, "Of it, earlier work", "Of that, thinking". What the model saw: "Earlier work". Compaction folds a turn with its answer.

### Messages during a turn

- Enter while an answer runs queues the text as a chip (server-side per chat, max `CHAT_STEER_MAX_ITEMS` 10, `CHAT_STEER_TEXT_MAX` 8000 chars, no attachments). Chip: pencil = edit in place (Enter saves, Esc cancels), x = remove (Undo toast requeues it; answer ended or queue refuses: into message box), click = Stop and send now.
- Next step (after the running tool returns): agent gets all waiting chips as one message from you, overriding earlier steps. Chips become "During the turn" bubbles there; kept after reload and in later prompts. Same-step Lookout notes come after them.
- Queued after the last step: sent as your next message when the answer ends. An open approval, question or proposed plan card holds them ("Waits for your answer"), so a queued "no" never answers it; an approved tool's continuation takes them, Drop on the plan card sends them.
- Stop: untaken chips go back to the message box, one per line, unsent; queued toast goes (switched chats meanwhile: "Back to your box" chips there until you open it; never read by the agent). Taken ones stay on the stopped turn.
- Chat trashed: queue goes with it; Restore returns it.
- Turn fails after taking chips (no answer saved): chips requeued, sent next.
- Browser user only: API tokens and agent tools cannot queue.

### What the model saw

- Footer button: each part of the request behind the answer, in order: source (Outis, Persona, Tool schemas, Memory, Skills, Lookout, Compaction, Attached, Chat, You, Tool results, Not sent...), size, preview. Full text on demand (owner only).

### Usage

- `/usage` (alias `/cost`): chat name, model, messages, recorded tokens, est. local cost. No provider quota.

## Agent tools

None of its own. `search_chats` and `read_chat` find and read turns compacted away: [[Manual/Reference/Tools#search_chats]], [[Manual/Reference/Tools#read_chat]].

## Settings

Settings > Agent Tools > Context; all in [[Manual/Reference/Settings#Context]]. Other limits: [[Manual/Context settings]].

- `auto_compact_threshold_percent`: Auto-compact at (% of context), 50-95, default 85. Also in the Context popup; out of range refused, never clamped.
- `compaction_summary_max_percent`: Summary may use up to (% of context), 2-25, default 15. Summary sized ~20% of what it replaces, min 1500 tokens, max 16000 and this %.
- `auto_compact_summary_timeout`: Compaction summary timeout (s), 10-900, default 180.
- `prompt_manifest` (Record what the model saw, Agent card): default on; off = no What the model saw list. Agent can't change it.
- `agent_time_ledger` (Record where agent time goes, Context card): default on; times model calls, tools, approvals and waits (no message text) for the "Where agent time went" breakdown. Off = nothing recorded.

## Automations

None.

## Tips & limits

- Slow local summary model: raise timeout or set Utility model.
- Before a chat's first turn the pill estimates (system prompt from your last turn anywhere, tool schemas = the base offer, ~2k; other chats' grants never count). One message gives the exact figure.
- When tool schemas and system prompt nearly fill the threshold alone, compaction repeats only after messages grew 10% of the window (pill hover breakdown).

## See also

- [[Manual/Chat and personas]]: chats, agent loop
- [[Manual/Model hosts]]: Utility model, context windows
- [[Manual/Memory]]: memory injection
- [[Manual/Lookout]]: Lookout notes in context
