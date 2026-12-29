---
area: safety
title: Safety and approvals
summary: "What stops harm: approval gate, auto-review, hard-block list, approval and draft cards, safety labels, Trash with Undo."
---
# Safety and approvals

What stops harm: approval gate, auto-review, hard-block list, approval and draft cards, safety labels, Trash with Undo.

## What it is

Layers, in order:

1. Hard-block list: matching shell/Python commands (`bash`, `python`, `host_shell`) never run in any mode (no card, review or "allow"). Built-ins: `rm -rf /`, `~`, system dirs, `mkfs`/`dd` to disks, fork bomb, `chmod -R 777 /`.
2. Approval gate: one gate where data could leave. Always held: mail to others (mail to your own addresses sends), package installs, runs outside the sandbox, Keys use not set to use without asking, watch-list commands, scripts of N+ lines. Once content from an untrusted source touched the chat (wording grants nothing) also: fetches, uploads, posts, admin changes, code outside the sandbox, deletes that skip the Trash. Reads and undoable changes to Outis's own data (notes, wiki, memory, entities, tasks, documents, automations, workspace files, Trash deletes) never ask, also after outside content. Sources (Settings > Security > Trust): untrusted by default Internet (always), Email, each MCP server / integration; trusted TickTick, subscribed calendars, uploads, shell / Python output, Git forge (forge git / curl output and files in a clone of your forge), own data, Lookout. Files you marked from outside stay untrusted; your trusted items pass. One hop, real reads only: only a first-hand read of an untrusted source (web page, search result, email, MCP result) marks the chat and makes what that turn writes "from outside content". Reading a stored item from outside content (web-made document, untrusted wiki page, outside memory / skill / entity, a marked chat, a helper that read the web, a summary or replay of earlier output) arms that turn only: its outward calls are held, but it marks nothing and writes stay clean. Background job output, wakeups from jobs and agent / app memories, skills and entities with no outside record are own data. Then the chat stays guarded: outward calls are held (line above chat; Why = what was read); cards name chat or turn; clear in [[Manual/Trust]] (Undo); new chat / branch starts clean. After outside content, agent-built or changed URLs held. Always held: URL with query/path over 64 chars; script or outside-delivery automation before saving.
3. Auto-review (default): second model judges each held call (risk, asked for, correct); sees only your and the agent's turns. It reads as much of a long call as its model's context window holds (up to 200,000 characters, at least 20,000), so a big file write is judged whole. Its verdict decides; a card only when it fails, the call is still too long to see whole, or it rates a send, upload, code or permanent delete high risk you didn't ask for. Held read-only calls (also `ls`, `cat`, `grep`, `git log` in bash, usual options only; not a watched word like `rm` or a task's call outside its tools) and undoable in-app changes (notes, wiki, memory, entities, documents, drafts, new files, theme / layout / panels; tasks while TickTick is trusted) run without it; fetches and searches are reviewed. Before outside content also a one-line sandbox `unzip -n` / `tar -xk` that replaces no file.
4. Approval card: what review (or Manual mode) leaves to you. A mail or message shows as To / Subject / Text; everything else is under Details. A call auto-review holds for you is an **Allow / Deny** card saying "Denied at HH:MM if not answered" (`approval_card_timeout_minutes`, 10; 0 = it waits); its notice rings the phone. Unanswered, the server denies it: a goal, plan loop, queued or continued turn carries on without the call, a plain chat turn stays ended.
   Plans: this setting decides (Auto-review: the reviewer; Manual: you), unless the chat has its own choice under Plan (Ask me first / Auto-review). The reviewer approves the agent's proposed plans, unless a step is destructive and you did not ask for it or carries a risk that can't be undone (permanent delete / overwrite outside Trash or history, sending mail or messages, payments, other people's data, permissions); then the plan waits for you with the reason ([[Manual/Plans and checklists#Approve, edit, drop]]).
5. Draft cards: agent changes to automations, skills, tasks, documents (mode per kind). Save applies only the version you saw (else card reloads).
6. Trash: UI deletes, with Undo.

## Where in the UI

- Chat: tool row verdict; approval cards, draft cards.
- Needs-you (the top bar's Inbox, stripe icon badges). Sources: [[Manual/Home dashboard#Widgets]].
- Settings > Security:
  - Approve: approval mode, unanswered-card timeout, outside-sandbox runs / approval, scripts from (lines), Agent changes (draft card mode per kind), plan edits, agent email, rule checks, Reviewer link (the Approval reviewer role on Roles), health. Advanced: steps added after outside content, reviewer timeout, expiry, reviewer notes, Don't-ask-again rules, Approval rules (Watch list, Hard-block list), Unattended tools for automations.
  - Trust: Trusted / Untrusted per source, uploads, outside-content triage, new-memory checks.
  - Keys: secret guard, store proposals, Keys secrets after outside content, Open Keys.
  - Approval log: verdicts, Decision log.
- Settings > Integrations > MCP & integrations: services offered in every turn.
- Settings > Agent Tools > Files: write guard, extra folders. Tool gears link to these cards.
- Trash: Library > Trash (days: Settings > Library & Wiki).

## What you can do

### Tool row verdicts

Suffix per call: `auto-approved`, `needs approval · flagged by review` / `· review unavailable`, then `approved by you · running` / `· done` or `denied by you`; `blocked · by reviewer`, `blocked · hard rule`, `sent back · by reviewer`, `remembered approval`, `allowed in this chat`. No suffix: not reviewed.

Review: low risk or asked-for high risk -> runs; high risk on an undoable in-app change -> runs; high-risk send / upload / code / permanent delete, you neutral -> approval card (automation run waits); too destructive or you said no -> blocked, reason to agent; incorrect -> reason to agent (resubmitted: skips review); reviewer error / no answer -> card. Sandbox shell: no card per command ([[#Sandbox shell]]).

A call on one of your records (a document, chat, note, memory, attachment) is checked first: the id forms the tool takes all work (full id, unique prefix, list anchor, a note's title). Refused, it says why and how to recover, also after its approval card: no such item (where to look the id up; a folded memory names its page), several matches (their ids), in the Trash, changed since it was checked, store unavailable, no such action.

### Approval card

Call + effects; Details: tool, input, effects, why.
- Allow this time: it + every gated action the request needs.
- Allow for this chat: also no asks for other tools in this chat until it reads outside content.
- Either answer (or an approved plan naming the tool) keeps the tool allowed for the rest of the chat for the same kind of call, after outside content too: no new card. Still checked: Keys use ([[Manual/Keys#Approve a use]]), installs, mail to others. Deleting calls and code go to the reviewer, which can block or send back (no card).
- Deny: skipped, the turn goes on.
- One card per turn: later calls of that batch don't run (`not run · batch stopped at approval`). Shell, Python, file calls with no workspace: only the reason (`blocked · can't run in this chat`).
- Whole message `yes` / `ok` / `approve` / `allow` / `confirm` = Allow this time; `no` / `deny` / `reject` / `cancel` = Deny.
- Pending approvals survive restarts. Held runs: [[Manual/Automations and wizards]].

### Outside the sandbox

Shell / Python `run_scope`: `outis` (app container: app data, workspaces) or `host` (SSH, `OUTIS_HOST_SHELL_SSH_TARGET`). Never chat grants, rules or unattended list. Refused in automations, Lookout, API tokens, with secrets or `#!bg`. `outside_sandbox_runs`: `on` / `outis` / `off`. `outside_sandbox_approval`:
- `manual`: card per call (Run + Deny).
- `auto_review` (default): read-only bash naming no config, `.env`, key, SSH, auth or Keys file runs; the rest is reviewed (unsure / no answer: card). Python, scripts: always reviewed.
- `chat`: cards until you approve one of that scope in this chat, then `auto_review`.
- Tool approvals on Manual only: always `manual`.

### Sandbox shell

Auto-review mode, bash / Python in the agent's sandbox container (not `run_scope` outis / host; without a sandbox container shell runs in the app container and keeps the card):
- No approval card per command: the reviewer's verdict is final. Allowed -> runs; refused (destroys your work you didn't ask to lose, a push / upload you didn't ask for, you said no, incorrect) -> not run, reason to the agent, which may ask you (`ask_user`) and run it once you say so. The reviewer knows the sandbox has no LAN, an egress allowlist and only the workspace.
- Keys use on such a call: the reviewer decides instead of the use card when each entry has scope `shell` and hosts and the command names one of them or is a forge `git` / `curl` call ([[Manual/Keys#Approve a use]]). Audit: "reviewer"; the tool row's review note names the entry.
- Hard-block list: never runs. Reviewer error / no answer: one retry, then the card; the reviewer can't see the whole call: card.
- Granted tools and remembered rules keep their rule; Manual mode: cards as before.
- Decided by rule, no reviewer: read-only commands (also `cd`, `sleep`, `stat`, `file`, `ffprobe`, a Python heredoc whose code only reads); `rm` / `mv` of copies of this chat's own Gallery renders in its folder (the Gallery keeps the file); a delete to the Trash right after you chose a go-ahead option of the agent's question or approved its plan. The same command gets the same verdict until your next message.

### Chat folders

- Each chat has its folder (`/workspace/Chats/<chat> (<id8>)`, project chats the project's `/workspace/Projects/<id>`); `Shared/` is for every chat ([[Manual/Workspace#Chat folders]]).
- Reading another chat's or project's folder runs (logged in the Decision log). A change there is held: file tools by their paths, `bash` / `python` by names like `Chats/<name>`, `Projects/<id>` or `../<sibling>` in the command (a guess: it only sends the call to review, never blocks it).
- Auto-review: the reviewer gets "reaches chat X's folder from chat Y" and the call's `reason`; with a reason its verdict decides; without one it allows only when you asked for it, else the card. Manual mode: the card. Continued (wakeup) turns and helpers: the timed card above (an automation's helper: denied at once with the reason and a `Next:` hint).
- Your approval of such a call (Allow this time / for this chat) keeps that folder open for such calls in this chat (writes need an approved write); a branch asks again.
- Other users' chats stay out of reach: non-admins have no file or shell tools.

### Draft cards

Agent change in your turn = card (long text: line diff). Mode per kind (tasks include calendar items):

- `notify` Save and show: saved at once; "Saved" card: Open, Edit, Undo (1 day). Default for every kind (task and document deletes go to the Trash).
- `always` Ask before saving: Save (Delete for deletes), Edit, Discard. `never` Save silently.
- `big` Ask for big changes: deletes, >3 fields, long rewrites; small edits silent.
- After outside content in the chat: the same; only an automation that sends its results to someone else or runs a script asks first.
- Save and don't ask again: this chat / this item, 30 days, not after outside content.
- Whole message `yes` / `save` / `ok`: saves previous turn's cards only (none after outside content).
- Save / Discard / Deny / Reject resumes the turn waiting on it (also from another chat), else the next turn gets it. Not if you wrote since, a sibling card is open or went on, or a turn runs.
- Reject / Discard / Deny: optional reason field, passed to the model.
- Edit: inline form or editor; documents: Save as new version.

### Approval rules and trust

- Watch list (regexes): matching bash/python commands always reviewed. Hard-block list: never run; empty = built-ins. Check tests a command on both; Reset to defaults (Undo).
- Trusted MCP servers: tools in every request, non-destructive writes run unattended while what the agent read came from you, results and instructions trusted ([[Manual/Integrations and skills#MCP trust rule]]). Always-offered integrations: tools in every request, held calls still reviewed. Unattended automation tools: no card there.

### Decision log

Per gated call: source, redacted args, why, verdict + latency, your answer, outcome. Filters, labels (right / wrong / unsure), export JSONL / eval cases.

### Safety labels

Grant nothing: Read-only, Writes in app, Sends outside, Reads outside data, Runs code, Deletes, Admin change, May cost money; danger low / medium / high + reason. MCP: server's hints (unverified).
- Settings > Agent Tools > Tools: badges, label filter; Disable / Enable all with a label. Per tool: [[Manual/Reference/Tools]].

### Trash and Undo

- Holds: wiki pages, notes, folders, images, documents, chats, projects + files, tasks, lists, research, memories, skills, automations, cleared runs, removed users. Single delete: Undo toast (6 s).
- Chats: every delete (row menu, Ctrl+Alt+D, bulk, `/chats delete`, `manage_session delete`) to the Trash; bulk: one Undo ([[Manual/Organise#Settings]]).
- Trash tab: search, source chips, days left, Restore, Delete forever, Empty trash (all / filtered).
- Each window's Tidy, bulk Select actions (`bulk_tidy`), email bulk delete / unsubscribe, Empty trash: recorded runs (Undo this run).
- Also: wiki page History ([[Manual/Wiki]]), `/undo`, `/messages` Rewind ([[Manual/Chat and personas]]). Email, group preset, signature, task section / folder deletes: Undo toast.

## Agent tools

None of its own. Agent can't read or change approval, trust, source-trust, reviewer, draft-card, Trash settings (`manage_settings` refuses, [[Manual/Reference/Tools#manage_settings]]). `app_api` also refuses raw mail send, staged-mail approval, mail/calendar/contacts/vault accounts, companion pairing, chat-history writes. Agent gets the reviewer's reason, a note when a draft card waits.

## Settings

- `agent_approval_mode`, `draft_cards_mode`, `approval_reviewer_timeout`, `approval_card_timeout_minutes`, `approval_script_review`, `approval_script_min_lines`, `approval_reviewer_notes`, `approval_reviewer_notes_off`, `approval_decision_log_enabled`, `approval_decision_log_max_mb`, `pending_expiry_days`, `approval_watch_patterns`, `approval_blocked_patterns`: [[Manual/Reference/Settings#Approve]]
  - `agent_approval_mode`: `auto_review` (default) / `manual` (card for every held call).
  - Reviewer model: the Approval reviewer role (Settings > Roles; `reviewer_*`, [[Manual/Model hosts]]); not set = the chat's own model. Timeout 5-600 s, default 120. `approval_card_timeout_minutes`: 10 (0-1440, 0 = the card waits). `approval_script_min_lines`: 6; blank / 0 = scripts not reviewed. `approval_decision_log_max_mb`: 100. `pending_expiry_days`: 7 (0 = no expiry).
- `trash_keep_days`: [[Manual/Reference/Settings#Library & documents]] (default 30; 0 = keep until emptied, max 3650).

## Automations

Built-ins ([[Manual/Reference/Automations built-ins]]):
- `housekeeping` "Housekeeping", daily 03:15: Draft cards (expires overdue ones; deletes old resolved drafts, expired don't-ask rules) and Trash purge (items older than `trash_keep_days`, old Activity runs).

## Tips & limits

- API-token runs: no reviewer. Delete forever, Empty trash: no undo.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Plans and checklists]]: plan cards, Plan mode
- [[Manual/Automations and wizards]]: held automation runs, remembered approvals
- [[Manual/Files and shell]]: sandbox, shell tools
