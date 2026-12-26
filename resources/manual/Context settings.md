---
area: context-settings
title: Context settings
summary: "Settings > Agent Tools > Context: input budget, trimming, compaction, tool results and injected knowledge, each with what it gains and costs; it shows the output caps set per model."
---
# Context settings

Settings > Agent Tools > Context: input budget, trimming, compaction, tool results and injected knowledge, each with what it gains and costs; it shows the output caps set per model.

## What it is

- One card for every limit on what the model sees each step (agent and chat). Defaults = built-in values: nothing changes until you change one. Read at use time, no restart.
- Order when a step does not fit: fold older tool results to digests, cut the system prompt, drop oldest turns whole (recent messages kept), shrink this turn's tool results. Compaction (summary) runs before that at the threshold: [[Manual/Context and compaction#Auto compaction]].
- Every field = normal setting: reset via Changed > Context ([[Manual/Settings overview#Changed and reset]]); bounds enforced, out of range refused.

## Where in the UI

- Settings > Agent Tools > Context. Top line: figures for your default model (window, input budget auto / set / off, compaction start, largest summary, recent part kept, local reply budget). Below it, Output caps: Auto 48k agent rounds and 8k side jobs on local hosts, read-only here (a model can also be set to No cap); Set per model opens the chat's model tab in the Models window (Max output tokens). Groups: Budget, Trimming, Compaction, Tool results, Memory and knowledge, Output. Each row: what you gain, what you lose.
- Auto-compact threshold also in the chat's Context popup.

## What you can do

### Budget

- Input token budget (`agent_input_token_budget_mode`): Auto (default: 5 points past Auto-compact at, so 90% of the window: old turns are cut only when a summary did not help; window unknown = 16000 for chat history, with system prompt, date/time, skills index, notes and tools never cut) / Fixed (`agent_input_token_budget`, 48000: steady cost, less context on big windows) / Off (no budget trim, prompt may overflow at host).
- `context_small_window_tokens` (8192, 0 = off) + `context_small_window_input_percent` (40): small windows fill at most this share (min 1200 tokens, reply reserve 1024). Off = more input, overflow risk (small servers count tokens high).

### Trimming

- `context_fold_old_results` (on): older tool results become one-line digests before turns drop. Off = whole turns dropped sooner; on = model sees "pruned" lines (read_chat has originals).
- `context_system_prompt_keep_chars` (20000): system prompt cut length (end directives kept).
- `context_skills_pointer` (on): skills index swapped for names-only pointer when tight. Off = index cut with the rest.

### Compaction

- `context_auto_compact` (on): summary of older turns at the threshold. Off = no summary calls; old turns only folded or dropped whole (gist lost).
- `context_compact_cheap_pass` (Compaction: fold first, summarise only if needed; off): fold results / args first, no summary when enough. Off = every compaction a summary.
- `context_compact_keep_recent_percent` (30): recent part kept word for word. Higher = exact recent history, compaction more often.
- Threshold, summary size, timeout: [[Manual/Context and compaction#Settings]].

### Tool results

- `context_tool_output_chars` (0 = auto): one tool result (any tool; MCP half). Auto = 100,000 chars on 200k+ windows, else 15% of the window (min 8,000 when it fits; never over 25% of the window after the system prompt). Over it: saved to a file, the agent gets start + end + path and reads parts with sed / grep / `read_file` ([[Manual/Files and shell#Oversized tool output]]). Higher = fewer re-reads, one result fills more of the window.
- `context_tool_step_chars` (0 = auto): all results of one step; over it the largest are saved first. Auto = 200,000, else 30% of the window (min 16,000 when it fits; never over 50%).
- `context_read_chars` (0 = auto): one `read_file` / document read page (never saved to a file). Auto = like the result size.
- `context_digest_chars` (4000): older results longer than this fold to a digest.
- `context_repeat_refs` (on) + `context_repeat_ref_min_chars` (300): a wiki read whose result is still verbatim in context answers with a pointer. Off = same text sent again.
- `context_earlier_work` (on): earlier turns come back exactly as sent: context, calls, results, thinking where the model keeps it ([[Manual/Context and compaction#Earlier turns' tool work]]). Off = answers only: fewer tokens, agent may redo work, each turn re-reads the previous one.
- Earlier thinking: one switch per model, Keep earlier thinking in the Models window ([[Manual/Model hosts#Thinking]]).

### Memory and knowledge

- Recall (memories, wiki pages, @-entities, related links) has no size setting: relevance picks, a fixed budget of about 3,000 tokens per turn caps it; over that the whole recall goes to a file in the chat folder and the best part stays inline. Each turn's recall stays with that turn.
- `context_project_doc_chars` (0 = auto: 6% of the model window, 20,000-500,000 chars; unknown window 20,000): the project page's Goals, its Log and PROJECT.md text per project-chat turn (each); over it a pointer (the Log keeps its newest lines).
- `context_ref_max_chars` / `context_ref_total_chars` (0 = auto: all references of a turn share half the model window, one may use all of it; unknown window 100,000 / 200,000): /attach references, one / all per turn.
- Shown read-only, set elsewhere: skills per request (Settings > Memory & Skills), entities on/off (Settings > Memory & Skills > Entities), full tool descriptions, max steps, tool call limit (Settings > Agent Tools > Agent).

### Output

- Output caps are set on each model's tab, cache waiting on each host's Server tab, in the Models window (the card links there; see Model hosts > Model settings).

## Agent tools

None of its own. The agent may change these with `manage_settings` (aliases "auto compact", "earlier work", "tool output cap").

## Settings

All on [[Manual/Reference/Settings#Context]].

## Automations

None.

## Tips & limits

- Small local model overflowing: lower `context_small_window_input_percent` or raise `context_small_window_tokens`.
- Long agent tasks forgetting steps: keep `context_earlier_work` and `context_fold_old_results` on; raise `context_digest_chars`.
- Cost first: budget Fixed (`agent_input_token_budget_mode`) with a low `agent_input_token_budget`, lower `context_tool_output_chars`.
- No chat history message cap: compaction and trimming are the limits. Tool results, reads and web output follow the three tool sizes above.

## See also

- [[Manual/Context and compaction]]: compaction, recap, what the model saw
- [[Manual/Chat and personas]]: agent loop
- [[Manual/Model hosts]]: context windows, Utility model
- [[Manual/Memory]]: memory injection
