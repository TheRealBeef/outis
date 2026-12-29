---
area: automation-runs
title: Automation scheduler
summary: "When automations run: model slots, chat priority, timeouts, missed runs, retries, restarts mid-run, scheduler settings."
---
# Automation scheduler

When automations run: model slots, chat priority, timeouts, missed runs, retries, restarts mid-run, scheduler settings.

## What it is

- Background scheduler that starts due automations, waits for a free model slot, enforces timeouts and records every run in run history.
- Making and editing automations: [[Manual/Automations and wizards]].

## Where in the UI

- Settings > Automations: scheduler settings (timezone, timeouts, audit); alerts on Settings > Notifications. Chat priority: Settings > Roles > Model sharing.
- Automations panel sub-bar, More menu (kebab): Pause all / Resume all. Running > Activity (top bar): every run with its status and error.
- Clear old runs: automation detail (Runs header) or Running > Activity (toolbar; right-click a run or group). Older than N days (30) or all but the last N (20); counted first. The latest run always stays (and a dismissed failure newer than the last good run). Cleared runs go to the Trash as one entry ("N runs of <name>"): Undo or Restore. "Clear all <status> runs" and the hidden-skipped hint's "Clear them" follow the same keep rule. Deleting the automation drops its cleared runs too.
- Delete an automation (row, detail menu, bulk Select > Delete, or the agent): it goes to the Trash with its runs (Undo in the toast, or Restore in Library > Trash). Restored, it keeps its id and chains; an active one gets its next run recomputed (paused when none is left). A run that was running or queued at delete comes back as aborted ("Interrupted: automation deleted while running"). An automation whose own run deletes it finishes that run first (answer and notification kept), then goes to the Trash.

## What you can do

### Automation chats

- Each agent / research automation keeps its own chat (`[Automation] <name>`, `[Research] <name>`) in the Automations folder. It is not in the Chats list: open it from the automation (row menu > **Open chat**) or find it by search (Ctrl+E). It can't be moved out of that folder, also after its automation is deleted; rename, archive or delete it by right-click in the search. No other chat can be moved in (the server refuses it, and a refused change also leaves the name you sent unchanged). Organise leaves these chats alone and never files other chats there. Delivery to one of your chats (`chat:` / this chat) posts into that chat and leaves it where it is.
- Saved chat deleted or in the Trash: the next run makes a new one in the Automations folder (delivery does not fail).
- In the chat, each run's prompt is labelled "Automation prompt"; what you type there is "You". Runs never read the chat.
- The chat is also where you adjust the automation: "Adjust" on the automation or on one of its runs opens it (from a run, with a line naming that run). Each turn there sees the automation's instructions, lessons, recent versions and recent runs with your feedback; ask about it or say what to change, and the agent edits it with `save_automation` or `automation_settings` (a new version, shown as a change card with Undo).
- "Save my replies to a wiki page" (editor): each reply on a run is added, dated, with the question it answered (starters Daily work check-in / Weekly work report). "Gather related knowledge": matching wiki pages, entities and memories go into each run (kept short).

### Model sharing

Settings > Roles > Model sharing: how work besides your chat uses a local host's parallel slots (cloud APIs never wait). One choice each for the approval reviewer, Lookout, background work (titles, memory / entity / skill extraction, Tidy perspectives) and Automations:

- Wait until the model is idle: never slows your chat; may start late.
- Use a free slot (leave N for chat): starts at once while N slots stay free, else waits. N = 0 takes any free slot (fastest; your next message may wait). A single-slot host has none to spare.
- Run anyway (queue on the server): sends at once; the server queues it.
- Automations also: Wait until idle, stop when I use Outis (upstream).

Defaults (useful on a 2-slot host): reviewer free slot, leave 0 (the agent turn waits for it anyway); Lookout and background work free slot, leave 1; Automations wait until idle. Slot counts come from each host (Settings > Hosts: the llama.cpp slot list, the LM Studio parallel setting, NInfer lanes); a model's Parallel slots (Models window, its tab) overrides that for the model. Ask Lookout, Review now and Run now always start at once.

### Restarts

- Outis restarted while a run was running or queued: on the next start the run is marked `aborted` with "Server restarted while automation was running" (or "queued"). Finished runs are untouched; `aborted` does not count as the automation failing.
- Webhook / event automation cut off with its trigger data, or with triggers that arrived while busy: gets a fresh run about a minute after start.
- Scheduled automation: not rerun at start; waits for its next schedule (Run now to catch up).

### Retries

- Failed run retried per automation (Advanced > Retries on failure, default 2; Wait between retries) while `automation_retries_enabled` is on (Settings > Automations > Retry failed runs). A run that already changed something is never repeated. Still failing after the last retry: failure notification on the Settings > Notifications channels ("Automation failures" box).

### Overnight queue

- Heavy work runs one job at a time while Outis is idle inside the overnight window (Settings > Automations: window, idle minutes, morning card time, model swaps). Back at the keyboard (you send, save or change something) = the job stops and continues later from where it stopped; a page left open does not stop it.
- Night built-ins (Skills Tidy, Organise: Cards / Harvest / Tidy, Wiki: File chats, System Review, suggestions, Gallery: Read photos `photo_read`, Answer checks: Second pass `second_pass`) join the queue on their day in a fixed order; not done tonight = carried over. Housekeeping, backup, system status keep fixed times.
- Any automation: editor "Run in the overnight window" = a due run waits in the queue. Run now still runs at once.
- Automations > Queue, top section: tonight's plan, finished jobs, Pause / Resume, Up / Down, Cancel; reading list (links read aloud into a private podcast feed, Copy / New address); Transcribe folder; Re-embed.
- Morning card: what got done, failed or still waits (information, not Needs you).

### Folder watch

- Trigger "A file arrives" (`file_added`): a folder inside the workspace or a configured mount, filters on type, name and size. The first scan only records what is there; Run now handles existing files. Each file version fires once, also across restarts. Admin only.
- Scan & download filer (`file_inbox`): text read (OCR when needed), renamed `YYYY-MM-DD issuer subject`, moved into your category list, added to Documents with its fields; an entity is linked only on one exact name match, else it asks. Test (no changes) shows the plan.
- Voice memo inbox (`voice_memo_inbox`): transcribed in the overnight queue, then tasks and notes; calendar entries wait for your approval.
- Every file move is a run change: Undo one file or the whole run; a file changed since is reported, never overwritten.

## Agent tools

None of its own. `control_automation` `run_now`, `pause`, `resume` ([[Manual/Reference/Tools#control_automation]]). Overnight queue: `overnight_queue` `list`, `add` (`job_kind` podcast / transcribe / reembed), `cancel`; `overnight` on create / edit. A run stops after 10 minutes without progress (`automation_idle_timeout_seconds`); long work ends its turn with a continuation ([[Manual/Continuations and helpers]]). Scheduler settings are Settings-panel only: `manage_settings` refuses them (and `automation_unattended_tools`). It can set the Automations & jobs role (`task_endpoint_id`, `task_model`).

## Settings

- All keys: [[Manual/Reference/Settings#Automations]]. Settings > Automations is the Automations card (main settings, then Waiting, Run limits and retries, Run history, Weekly audit) and the Unattended tools card; the gear of `save_automation` on Agent Tools shows both, plus the Automations & jobs role. Each field saves on its own; a value out of range is refused with the range.
- Timezone: empty = follow your device's zone (the one you last used Outis from; none yet = the server's), so "08:00 daily" moves with you when you travel. Set a fixed zone to pin all automations.
- Cron: exactly 5 fields (minute hour day month weekday, 0=Sun), in the form, the API and the agent tool.
- `model_share_automations` (Settings > Roles > Model sharing, see above; default wait until idle) and `model_share_automations_leave` (1): when a due automation starts while you chat, and how its calls share the model. Only gates start, except the stop choice. `model_share_lookout`, `_reviewer`, `_background` (+ `_leave`): the same for the others.
- Slots: what each host reports unless a model sets Parallel slots (Models window). `automation_max_wait_minutes` 30, then run anyway (0 = no limit).
- `automation_run_timeout_seconds` (shown in minutes, 60; 1-360), `automation_idle_timeout_seconds` (10 min; 0 = off). Research automations have no total limit of their own: only the run timeout caps them, and Settings > Research & Web > Research > Stop a research run with no progress after (10 min) stops one that stalls. Organise: Tidy, Cards and Harvest have neither: only Settings > Library & Wiki > Tidy > Stop a run with no progress after (`organise_stall_timeout_seconds`, 10 min) stops them ([[Manual/Organise#Long runs]]). `automation_catchup_max_minutes`: missed runs older than 120 min skipped.
- `automation_prewake_minutes`: wake the model 3 min before (local endpoints).
- `automation_pause_all`: due runs start once on resume; Run now works. `automation_retries_enabled` (on).
- `automation_run_history_limit`: runs kept per automation, 200 (10-5000). `automation_run_keep_days`: 0 = by count only; older runs deleted by Housekeeping's daily Trash purge.
- Dismiss on a failed run counts for overdue however old it is (not only within the 7-day health window); the newest Dismiss counts, even on a run that started earlier.
- `automation_plain_llm_fallback` (off): on = failed run answers without tools, may invent.
- Failure / approval notifications: Settings > Notifications. Audit (`automation_audit_enabled`, `automation_audit_day`, `automation_audit_time`): Monday 08:00.
- `task_endpoint_id` / `task_model`: Settings > Roles > Automations & jobs; empty = Utility, then Main.
- `automation_unattended_tools`: tools automations run without approval card (Unattended tools card; also env `OUTIS_AUTOMATION_UNATTENDED_TOOLS`).

## Automations

None of its own. Built-in actions: [[Manual/Reference/Automations built-ins]].

## Tips & limits

- An `aborted` run after a restart may have done part of its work (sent a message, written a page): check its output before Run now.
- A built-in whose action was removed (e.g. Wiki: Improve, Wiki: Tidy) goes to the automations Trash, with one notification when it was active. One with an action Outis doesn't know is paused instead; Run now and Resume are refused: Edit (pick another action) or Delete it.
- Merged built-ins: the clean-ups (Chat Sessions Tidy, Documents Tidy, Research Tidy, Old Research Tidy, Archived Chats Cleanup, Trash Purge, Projects Lifecycle, Drafts Purge, Ownerless Data Sweep) are options of **Housekeeping** (daily 03:15); the mail passes (Email (Summary), Email AI Auto Reply, Email Auto Translate, Email Calendar Events, Email Tags) of **Email: Inbox assistant** (hourly). Rows of the single built-ins (an older backup) hand over at a start: an active one turns its option on, a paused one leaves it off, a picked email account carries over, their runs move to the new row, the old rows go to the Trash and one notice ("Built-in automations merged") lists them. A custom schedule of an old row is not kept. One restored from the Trash later is a retired row.
- The ownerless-data sweep runs daily and at start-up.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Automations and wizards]]: form, triggers, delivery, runs
- [[Manual/Model hosts]]: roles, wake before automations
- [[Manual/Email jobs and scheduled send]]: seeded email jobs
