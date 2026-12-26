---
area: hosts
title: Model hosts
size_goal_exceeded: "model server settings (presets, auto-fit, KV and cache options) joined a page already near the goal; hosts, models and roles read best as one page."
summary: "Where models come from and who does what, in three steps: Hosts (servers and cloud APIs), Models (which models the picker offers), Roles (main, utility, Lookout, approval reviewer, background, vision, image, research, teacher, embeddings)."
---
# Model hosts

Where models come from and who does what, in three steps: Hosts (servers and cloud APIs), Models (which models the picker offers), Roles (main, utility, Lookout, approval reviewer, background, vision, image, research, teacher, embeddings).

## What it is

- Endpoint: an OpenAI-compatible base URL (+ key). A host runs on a machine you run (LM Studio, llama.cpp, NInfer, Ollama, vLLM); a cloud API is a provider (OpenAI, Anthropic, DeepSeek, OpenRouter, Groq, Gemini, xAI, Mistral, Together, Fireworks, NVIDIA, ...). Image servers count as "other endpoints".
- Host health: Up, Waking, Down, Error, Not checked; models, context, slots. Load / unload / switch where the runtime allows.
- Roles: which model does which job (`<role>_endpoint_id` + `<role>_model`; embeddings in the embeddings file).
- No in-app model serving or download: servers run outside Outis.

## Where in the UI

Settings, Models group: Set up (first-run chain host > roles > integrations; [[Manual/Wizards]]), then three pages:

- Hosts: host cards (state, runtime, roles, loaded models, context, slots; Settings; Check; Disable / Enable; Delete). Header: Check now, Scan network, Add host. Below: Cloud APIs (+ other endpoints): Enable / Disable, Delete; Probe (re-test all), Clear offline, Add cloud API; Select (bulk delete).
- Models: the model settings. Top: Shown in pickers (per host or API: models on or off, All / None, Refresh; a row opens its tab; Featherless: catalog search). Below: hosts and APIs, then a tab strip per group: a local host's Server tab first, then one tab per shown model (see Model settings).
- Roles: per role host + model, the live chain (current step bold, unusable struck through), fallbacks, options.
- Composer picker: per-chat model; aliases, Recent, Favourites.

## What you can do

- Commands ([[Manual/Reference/Slash commands]]): `/setup host`, `/setup local`, `/setup cloud` (`/setup` alone lists all flows), `/model`, `/model list`, `/models`, `/ping`, `/probe [endpoint]`.

### Add a host or an API

- One flow, `model_host` ("Add a model host"), asks first: Model server or Cloud API. Tested before it is added.
- Model server: Settings > Hosts > Add host (or `/setup local`): Kind > Server > Token > Roles > Review, "Test and add". Scan network finds servers on the usual ports. "What does it serve?" Chat models or Image generation.
- Cloud API: Hosts > Cloud APIs > Add cloud API (or `/setup cloud`): Kind > Provider (the list above, Ollama Cloud, or Other with a base URL) + API key (stored encrypted) > Roles > Review.
- A step failing after the add offers "Remove what was saved".

### Check

- `/ping`: each endpoint up/down + latency. `/probe [name]`: tiny request per model; refreshes the list.
- `/model`: chat model + endpoint. `/models`: all.
- Hosts > Check now, Probe (every endpoint), Clear offline (drops offline APIs).

### Manage a host

- Host drawer (admin): a host card's Settings (Android: expands the card); `#open=host_settings&host=<id>` and a Server tab's Connection… land there. Name, Address, Token (New token, Remove); Keep awake (ping every minute), Unload when idle (minutes, 0 = never; NInfer needs Control port and Token); Machine (RAM free / total / pinned, last start's GPU need; control port only); Models it serves: Load / Unload / Switch, a name opens its tab. Advanced: Runtime (Detect or fixed), Control port, Token variable (env name starting `MODEL_HOST_` or ending `_MODEL_TOKEN`; a stored token wins), Wake proxy (slow answer = waking), Wake timeout (max 1800 s; 0 = `first_token_timeout_seconds`). Check asks the host now.
- Delete names the roles using it and unsets them.

### Keep thinking (NInfer)

- Run NInfer with `--preserve-thinking`. It reuses its cache only while a request begins exactly like the last. Server tab > Keep earlier thinking: Auto (on for NInfer) or On sends `preserve_thinking: true` and each finished agent turn back exactly as sent (tool rounds, results, thinking, answer), not summarised. Off: summaries, no field.
- Exact for turns saved while on and under 400000 characters. Older, stopped, failed, image and over-limit turns, and an edited user message, keep the summary. Compaction or a model switch costs the cache once. Log `[llm] cached=N/M` shows the hit.

### Model settings

- The Models window (admin; its own window, not a Settings page; Settings > Hosts links to it; links `#open=model_settings&model=<id>&endpoint=<id>`, or `&host=<id>` for a Server tab; on Android its Models screen sits in Settings). Its gear and "Settings > Hosts" link open Settings in front on Hosts; both windows stay open.
- Quick access: the Models stripe icon, `/open model_settings`, Ctrl+K "Models (chat's model)", shortcut `open_model_settings` (unbound) or `#open=model_settings` open the Models window on the tab of the model loaded now on the host that serves the open chat's model (nothing loaded: the chat's model; a cloud model: its own tab); with no chat model, the first host's loaded model, else its Server tab. Settings > Appearance > Windows hides its icon. Android: Ctrl+K / `/open model_settings` do the same. A model turned off leaves picker and roles; a hidden model keeps its tab while shown.
- Model tab (saved at once): Shown in pickers (read-only; Change… opens the Shown in pickers list at the top, which turns models on or off), Favourite (per account), Name (blank = id), Tools (schema profile: Auto, Regular tools, Outis compact, Tools off), Thinking (default for chats left on Default), Max output tokens (empty = Auto: agent steps 48k, compaction 12k, goal check and Lookout 6k, tool review 4k, other side jobs 8k, fitted to the window; a number caps every request; No cap: agent steps may fill the whole remaining context, side jobs keep Auto; on a local host it reserves the whole window, so other work on that host waits (best for single-agent use); a cut reply continues next step), Generation (temperature, top_p, top_k, min_p, penalties; empty = the server's own; a temperature chosen for a chat wins; side jobs keep their own), Parallel slots (local hosts; empty = what the host reports; a number is what Outis assumes for sharing, automations, Lookout and compaction), Roles line (Assign roles…), Server (its host's tab).
- Server tab (one per local host, shared by its models): the NInfer profile when the host has a control port (below); Chats (saved at once): Wait for room instead of dropping a cache (on: a request that won't fit the cache pool next to busy chats waits, FIFO, until it fits, Longest wait passes (300 s, 10-3600) or Run anyway; off: goes at once and may push another chat's cache out), Longest wait, Keep earlier thinking (NInfer only; Auto | On | Off), Max output tokens and parallel slots (links to each model's tab). Other local hosts also show Context window (0 = ask the server). Advanced: Effort levels the server accepts (empty = detect), Thinking on quick tool turns (local Qwen; Auto = off for quick email / notes / tasks turns), No user message straight after a tool result (Mistral on vLLM); without a profile also Cache memory for all chats (tokens; 0 = window, x slots on llama.cpp) and Largest image (tokens; 0 = send as given). On NInfer the context window and cache pool are the profile's Context window, the largest image its own field; a fixed context window set earlier shows as a warning with Clear.
- NInfer server (as a router, control endpoint port 1238 at the host's address with its token; behind a wake proxy the forwarded port): the server serves every model of its catalogue and loads the one a chat asks for (one at a time on the GPU). Picking a model of this host in a chat is enough: the first reply waits while it loads ("Loading <model>" on the status line; a sleeping model wakes in about 2 s). An asleep machine is not asked ("Wake and read").
  - Server tab (server-wide only): status ("running · qwen3.8-27b loaded · inkling-2-mini asleep"; while it restarts a working chip with the time so far and "about N s"), the engine build, **Models** and **Idle and loading · the whole server**: Sleep after idle (600 s), Unload after idle (900 s), Stop after idle (60 min), Models loaded at once (1), then Server presets and Chats.
  - Models: one state per model, read from the server: Loaded, Asleep, Loading… (time so far and what it waits for: "Qwen 3.8 goes to sleep first", "starting the server first"), Unloading…, Not loaded, File missing, Failed (the reason, in red; Load again), Cannot be served. Only valid actions show: Load or Wake, Sleep (GPU memory back now; the next request wakes it in about 2 s), Unload, Always start with this (every start loads this model; Start with last used undoes it), Settings = its tab.
  - Starts with: which model a start of the server loads. Last used (the default) is the model that served last, so a restart after a settings change, a wake or an auto-fit retry keeps what you were using; picking a model here (or Always start with this on its row) pins it. Changing it does not restart the server. A click shows the new state at once; the server's answer ends it.
  - A model's tab on this host: its state row with the same actions, its Outis settings, then **Server settings for this model**: Vision, Largest image (≈ W×H px, 32 px per token; up to 16384), Context window (slider, up to native), Concurrent requests, the room estimate (part by part); Advanced: KV cache mode, KV pool (0 = auto), KV headroom, Speculative decoding (per model family and file), Draft tokens, Adaptive draft width, Prefill chunk, Fast prefill, Vision tower, Past the native window (YaRN), Half-size state copies, Prompt cache (hybrid / catalog / own), Host cache, Keep the cache across restarts, GPU state snapshots, the catalog-only keys (dimmed "not used with these settings" unless the prompt cache is catalog), Structured output, Default thinking budget, Default reply length, History; then its Presets. Applying another model's settings also makes it the model the server starts with.
  - **Any change restarts the whole server**: Apply… lists each change ("Context window: 180,224 → 131,072") and says "Applying restarts the server (about N s)": N is the last restart measured in this browser for this host, else 60. Replies in progress on every model stop; new requests wait until it is back. Make several changes, then apply once. A refusal names the setting to change and shows on that field ("spec: dflash2 needs the artifact's dflash2 component").
  - The room estimate is the one check before Apply: Won't fit says by how much and the most context that fits ("Won't fit on the GPU by about 1,200 MiB. Lower the context window or concurrent requests (most context that fits: 213k) ...") and needs Apply anyway; Unknown lets Apply through. Pinned host RAM over the machine's safe share shows a warning under it. Test fit (on any model's tab, for that model) stops the server ~15-60 s and measures. A start that failed for another reason shows "did not start: <why>".
  - Forget fit history… (a model's tab > Advanced; Server tab > Advanced: Forget all fit history…) moves its measured starts, loads and test fits aside on the GPU machine: the room estimate relearns from the next starts (until then it shows engine figures). The toast's Undo puts them back.
  - Each row: label, value or field, button on one line; a short help line under it, longer detail under **More**. Roles lists the roles this model serves, including roles left on "Loaded model (primary host)" while it is loaded ("Lookout: follows loaded model").
  - Status: "Starting… loading the model", running, stopped. A change mid-start waits for one restart. "stopped: started too often": Start again.
- Idle: the engine puts a model to sleep after 10 min, unloads it after 15 min, and the GPU machine stops the server after 60 min without a request; with Control port set Outis reads the state first, so checks never wake or restart it.

### Server values are the models' defaults

- A model's tab on a local host without a server profile shows what it inherits from the Server tab: Context window ("inherits from server: 180k"; Change on Server opens the Server tab) and Parallel slots (empty = "inherits from server: 3 concurrent requests"). A number there overrides it for that model ("override: … (server: 3)"); Use server value clears the override.

### Saved presets

- A model's tab > Presets: the built-in Long context, Vision and Max context (values from the model's window and last start) and the model's saved presets. Apply… shows what changes, then applies with one restart. Edit fills the form with the preset's values ("Editing preset Long context"); Save preset keeps them, nothing is applied. An edited built-in shows "edited" and Reset to default. Save current… keeps this model's settings (the form as shown; with nothing changed, the configured values, never an auto-fit reduction) with its parallel slots and Max output tokens.
- Server tab > Server presets: the idle timers, models at once and the Chats and cache options under a name (on a host without a profile: its options). Apply (asks first), Rename, Delete. Presets belong to the host (admin settings).

### Auto-fit (NInfer)

- When a start does not fit GPU memory (the control endpoint's start record says it did not fit; for example another program took VRAM), Outis retries by itself up to 3 times: first 2 concurrent requests (only when above 2), then the context window 10% smaller, then 10% smaller again. Each try shows on the Server tab and in Running ("Fitting the model: try 2 of 3", "Retrying with 2 concurrent requests").
- Comes up: the Server tab says "running reduced: 162k context of 180k, …"; the configured values stay as set, the model tab's context line says it too. Try full size again writes them back and starts the server (it shrinks again if it still does not fit). Any change you apply ends the reduced state.
- Still does not fit after 3 tries, or fails for another reason: it stops, puts the configured values back and sends one notification (Settings > Notifications source "A model server did not fit after its automatic retries") saying what it tried. Change the settings, or free GPU memory and Start again. A start that failed for another reason (not memory) is never retried.

### Thinking

- Per chat: bulb chip by the persona chip = Chat context popup > Thinking. Default; Off; On (models with a switch: Qwen3, R1, Gemma, Kimi); Low ... Ultra where the route takes levels (tooltip: what it sends). Saved with the chat; hidden when the model has none.
- Default = Models > a model's Thinking (Auto, Off, On, level). Auto: provider default; DeepSeek V4 and Mistral get high; local Qwen routers follow the host's Thinking on quick tool turns.
- Sent as: OpenAI-style `reasoning_effort`; OpenRouter `reasoning.effort`; DeepSeek V4 high/max; Claude effort or budget; Ollama `think`; llama.cpp / vLLM / LM Studio `reasoning_effort` + template kwarg; NInfer low / medium / xhigh (High sends xhigh; Off: `enable_thinking: false`). Missing level: nearest below. Off: no level (Ollama `think: false`). A rejected level is mapped (high, max: xhigh; minimal: low) and retried once.
- Local support is asked of the server. Background calls send the level default unless thinking is off.
- Keep earlier thinking (Models > a local model's tab; NInfer also on the Server tab): On: earlier turns keep their thinking, the next turn reuses the cache, and the context fills sooner. Off: the template drops earlier thinking, so each new turn reprocesses the previous turn from its first thinking block; this saves context (other local servers: thinking is never sent back). Auto: NInfer = the Server tab; others = on where the server takes thinking back. Cloud models: on for DeepSeek, off for the rest.

### Assign roles

Each role picks a host + model, or stays on "Loaded model (primary host)": whatever model is loaded (or asleep, or being swapped in) on the primary host, so background work never makes the host swap models; nothing loaded = the host's startup model. Primary host: the row above the roles (Automatic = the first NInfer host; with none, pick a host or unset roles keep the fallbacks below; setting `primary_model_host`). The Status column shows what an unset role uses now ("Loaded: inkling-2-mini", "on gpu-host"). A role that needs something skips a loaded model lacking it and says why: Main, Background and Lookout need tools (Tools off on the model tab), Vision needs a model that sees images, Research a window of at least 32k. Image, Teacher and Embeddings never follow the loaded model.

| Role | Does | Unset, or the loaded model is unusable: falls back to |
|---|---|---|
| Main | new chats, the agent | its fallbacks, in order (none set: the chat says the host is down) |
| Utility | titles, summaries, tidy-ups, compaction | its fallbacks, then Main |
| Lookout | the side reviewer | Utility, Main, the chat's own model |
| Approval reviewer | rates held tool calls in Auto-review | its fallbacks, the chat's own model |
| Background | automations, background runs | Utility, Main |
| Vision | describes photos for models that cannot see (Off entry = off) | its fallbacks, a known vision model by name |
| Image | makes images (Off entry = off, the default) | a known image model by name |
| Research | research runs | Utility, Main |
| Teacher | stronger model the agent can ask | none (off when unset) |
| Embeddings | memory, document, wiki vectors | the built-in embedder |

- Chats and roles: a chat keeps its own model (the picker); sending to a model the router has not loaded swaps it. A role left on the loaded model never swaps: it uses what the host has (asleep wakes it; during a swap it waits for the new model). A role with an explicit pick asks for that model, which can swap a router. New chats with Main unset start on the loaded model. The image card offers the loaded model when Vision is unset and it sees images.
- Main fallbacks: Main row > + Add fallback, host + model, in try order (max 10). Used only when the chat's model is unavailable (busy, rate-limited, down) before any reply text; later failures stay errors. The reply names the model; users get only fallbacks on hosts they may use.
- Options: Vision Photo size; Advanced: Shrink on reject, Images per look, Video frames (per `inspect_media` call, 1-8), Ask about images (on: images for a model that cannot see them pause on a card to switch model, or go to the image fallback; off: sent as they are). An image fallback that is a server preset pauses new work everywhere, waits for other chats' turns to end (Running: Waiting for other chats to finish), switches the host, runs the message, switches back, then lifts the pause. Image Quality; Advanced: Find objects, Masks (Gallery's local Hugging Face models). Teacher: Ask the teacher automatically (a failed agent turn saves a "teacher-created" skill); Advanced: Self-check. Embeddings: Re-index now.
- Roles card, Advanced: Sharing a local host, one row per kind of work (approval reviewer, Lookout, background, helpers, automations) with Uses and Slots left for chat. Slots: what each host reports unless a model sets Parallel slots (Models window, the model's tab).
- Changing Embeddings asks, then re-indexes memories, documents, wiki sections and the tool index in one job (a Roles card shows each step: count, skipped, failed; wiki past its time cap = partial: Re-index again). Search is partial meanwhile.

## Agent tools

- `manage_models` ([[Manual/Reference/Tools#manage_models]]): Hosts / Models / Roles tabs. `models`: picker's list (models turned on, enabled hosts) with aliases and the roles each model serves; `filter` matches id, alias or host name. `hosts`: host or API, enabled model count, roles served. `roles`: configured and current model per role (read only; set in Settings > Roles). `add_host` (`base_url`, `name`, `api_key`; cloud API), `delete_host`, `enable`, `disable` (`host_id`). Non-admins: `models` only. Host changes are admin changes; deletes follow approval rules.
- `manage_settings` may set `default_model`, `task_model`, `research_model`, `vision_model`, `image_model`, `teacher_model` (a model on a known endpoint sets that endpoint); Utility and Lookout: Settings only. See [[Manual/Settings overview]].

## Settings

- `primary_model_host` (empty = Automatic), `default_endpoint_id`, `default_model`, `main_model_fallbacks`, `utility_endpoint_id`, `utility_model`, `utility_model_fallbacks`, `reviewer_endpoint_id`, `reviewer_model`, `reviewer_model_fallbacks`, `teacher_endpoint_id`, `teacher_model`, `teacher_enabled`, `teacher_tier2_enabled`: [[Manual/Reference/Settings#Roles]]
- Vision and image keys: [[Manual/Media and gallery]]. `task_*`: [[Manual/Automations and wizards]]. `research_*`: [[Manual/Research]]. Lookout: [[Manual/Lookout]].
- Env: `OUTIS_LOCAL_MODEL_GATE`, `OUTIS_MODEL_KEEPALIVE`: [[Manual/Reference/Env vars#Model routing and providers]].
- Hosts > Requests (Advanced): `first_token_timeout_seconds` (60; a silent local host is retried once after it, NInfer only if nothing came; 0 = off; never public APIs).
- Roles are global.

## Automations

- Flow `model_host`: [[Manual/Reference/Wizards#model_host]]: server (address, name, what it serves, runtime, wake proxy; token or token variable) or cloud API (provider, key, address for Other); roles + model; tests, then adds; Embeddings starts the re-index.
- An automation picks its model (form > Model) or uses the Automations & jobs role. Wake model: [[Manual/Automations and wizards#Settings]].

## Tips & limits

- Hosts, Models, Roles and `/ping`: admin only.
- Busy host (429/502/503/504): up to 3 attempts, waits its Retry-After (over 30 s = fail now) or a growing pause. Read timeout: no retry.
- Host tokens: stored encrypted, never shown again.
- Slot counts drive Roles > Advanced, Sharing a local host ([[Manual/Automation scheduler]]). Side calls use their own slot; local context is re-read every 30 s.
- Model missing from picker: Models > Shown in pickers > endpoint > on / Refresh, or `/probe`.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Lookout]]: Lookout model
- [[Manual/Sub-agents and sessions]]: other models, teacher
- [[Manual/Settings overview]]: Settings pages
- [[Manual/Automations and wizards]]: Automations & jobs role, model slots
