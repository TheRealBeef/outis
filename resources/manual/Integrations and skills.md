---
area: integrations
title: Integrations and skills
summary: "Outside services (API integrations, MCP tool servers, CalDAV, agent tokens), webhooks, API tokens, and skills: reusable procedures the agent follows, one hidden wiki page each."
size_goal_exceeded: "every line holds a fact a shorter text would lose."
---
# Integrations and skills

Outside services (API integrations, MCP tool servers, CalDAV, agent tokens), webhooks, API tokens, and skills: reusable procedures the agent follows, one hidden wiki page each.

## What it is

- Integration: saved connection to an outside service: API Service (base URL + key, for `api_call`), MCP Tool Server, CalDAV Calendar, Email (IMAP/SMTP).
- MCP server: process (stdio) or address (SSE, Streamable HTTP) whose tools the agent can call. Built-in: email (`browser_*` tools of any server refused).
- Webhook: POST to a public URL on app events.
- API token: `ody_...` bearer token for scripts calling the Outis API, limited by scopes.
- Skill: a repeatable tool procedure that will come up again and no skill (built-ins too) or wiki page covers. How you work or what you prefer -> a rule ([[Manual/Memory]]); how something is organised or works -> a wiki page; a one-off -> nothing; a step of an existing skill's procedure -> that skill (patch). A page `Skills/<name>.md` in your wiki (hidden folder; a skill because it lives there): run block in frontmatter (`skill` slug, toolsets, platforms, version) + When to Use / Procedure / Pitfalls / Verification; extra files in `Skills/<name>/`. Edit it in the Skills window; the agent changes it only with `manage_skills` (the wiki tools refuse `Skills/`). Published, audit and trust live outside the page, tied to its exact text: an edit elsewhere (wiki editor, Obsidian, sync) makes it a draft and clears the audit; no edit publishes itself. Built-ins: shipped pages in every wiki (app level); a changed copy stays as your draft `<name>-edited`, the shipped page returns. Lifecycle draft > published; Move to Trash (Archive & Trash window; Skills More > Trash goes there). Audited published skills (built-ins; yours at once) whose When to Use matches a request are listed with it, one line each (name + when, best last); the agent opens the body (`request_tools`) before the work. Shared words alone, far in meaning: left out (`knowledge_word_only_floor`). Built-ins: read-only (wiki editor too).

## Where in the UI

- Settings > Integrations: list (dot = on, click = edit, trash = Remove; TickTick: click = its card, trash = Disconnect), Add… (flows: email, tool server, TickTick; Discord = API preset; CalDAV, API service), API tokens, Event webhooks.
- TickTick: optional two-way task sync, per user; while connected `api_call` reaches its Open API as integration `ticktick` with the same token ([[Manual/TickTick sync]]).
- Settings > Agent Tools: Integrations & MCP group.
- Skills window: its stripe icon, `/open skills`, shortcut `open_skills` (unbound). Memory window in skills mode. Tabs: Skills, Add; the header gear opens Settings > Memory & Skills.
- Chat banner "skill learned": teacher saved a skill.
- A skill card's use count (`3u`) = turns in the last 90 days that ran it (opened, cited by name, invoked or body sent; same record as Memory's shown / used, [[Manual/Memory#Settings]]); unused 60 days = the unused mark. The weekly Tidy may draft a skill from a procedure repeated in 2+ chats ([[Manual/Organise#What it is]]).

## What you can do

- `/skills list | search query | view name | use name request`: [[Manual/Reference/Slash commands#/skills]]
- Commands ([[Manual/Reference/Slash commands]]): `/reload-skills`, `/mcp` (each server, status, enabled/total tools).

### Add an API integration

- Add… > API service (or Discord webhook); the agent uses it via `api_call`. Preset or Custom: Name, Base URL, Auth (Bearer / Header / Basic / None), API Key. Test (unsaved values too), Save.
- Webhook integrations are a notification channel too ([[Manual/Phone and push#Notifications page]]).

### Add an MCP server

- Add… > Tool server (MCP) = set-up flow `mcp_server` (`/setup mcp`): Kind > Command or Address + Token > Review > Connect. Edit: Name, Transport, Command + Args + Env or URL + Headers. Save.
- Server card: status, Authorize (OAuth), Reconnect, Enable/Disable, URL, Token (paste as is; sent as `Authorization: Bearer`, stored encrypted), Other headers (`Name: value` lines), Save and connect, per-tool checkboxes (untick = hidden from agent).
- `npx` / `uvx` / `pipx` packages checked against OSV; a `MAL-` advisory blocks it.

### Connect MCP servers to a chat

- The agent sees one line per server (name, what it is for, number of tools) and connects one when a task needs it, or when it calls a tool it knows. The server then stays connected to that chat. Connecting only shows the tools: approvals and trust stay as they are.
- `^` menu of the message box > Connections (Android: + > Connections): servers connected to this chat, servers the agent may connect, servers only you can connect. Switch on = connect. Switch off = the agent can't use it in this chat until you connect it again; this counts at once, also for helpers and a running answer.
- Works before the first message of a new chat. A server that is down says "not reachable"; Try again reconnects it. A search field shows from 10 servers. Hidden when no server is set up; built-in servers aren't listed. Not in Nobody mode: no tools there, with the Web button on web only.
- Settings > Integrations > the server > In chats: When needed (default), In every chat (tools listed from the start), Only when I connect it.
- Ask and Plan: only tools that a trusted server marks read-only work; the menu shows how many. A refused call names the read-only ones. Your "ask" or "off" choice for a tool still holds.
- Automations use the servers they name; a server set to "Only when I connect it" must be named.

### Trust MCP servers and integrations

- Settings > Integrations > MCP & integrations card (also the gear of MCP tools and `api_call`): tick Trusted per MCP server, Always offered per integration (saved at once). Unattended tools: Settings > Security > Approve (Advanced).
- Trusted MCP server: tools in every request; [[#MCP trust rule]] lets non-destructive writes run unattended; its results count as yours, its instructions reach the agent, Agent run tokens may use it. Trust only your own servers. Integrations: in every request, direct in automations; held calls still checked: [[Manual/Safety and approvals#Approval rules and trust]].
- Its instructions (sent on connect; 8000 characters max) reach the agent when its tools are callable; others' never.
- Tools naming a module (`_meta.module`) are listed per module (`mcp:<server>:<module>`); the agent asks for one module. Automation tool families split alike.
- Every MCP call names its chat, automation run or run request (`_meta.outis_run_id`; http / SSE also `X-Outis-Run-Id`).

### MCP trust rule

- Trusted servers: each tool follows its annotations (chats, automations, run requests). `readOnlyHint`: runs. `destructiveHint: false`: runs, no card or auto-review (logged; Activity when unattended), while outside content read came from you (watched folder, run documents, trusted MCP; uploads and own data while Trusted in Security > Trust); after email, web or other outside content: auto-review. Destructive or unannotated: waits for your Yes (chat card; else Needs you > MCP actions waiting, with its arguments; the run goes on).
- `_meta.approval: "server"`: runs; its `status: held` answer shows "waiting for approval in <server>" (link if `url`); the agent never retries.
- Server card > Tools: per-tool rule (By annotations / Run / Ask / Off) wins. Phone: Integrations > server > tool. Other servers: unchanged.

### API tokens

- Settings > Integrations > API tokens (admin): Create (Name + Scopes, default Chat), rename, Permissions, Revoke. Shown once: copy it. A retired scope drops on the next Permissions change.
- `POST /api/v1/chat`, `chat`-scoped token: synchronous chat (new or own).
- Agent run (`agent:run`): only `POST /api/v1/run` and `GET /api/models`; Session log (`log:write`): only `POST /api/v1/log`. Neither mixes with others.

### Run API (POST /api/v1/run)

- One unattended task for a script: `task`, optional `documents` (PDF / images, 25 MB; JSON base64 or multipart `files` + JSON in `request`), `tools: {"mcp_server", "allow"}` (one trusted MCP server only), `output_schema`, `ocr`, `model` (`auto`), sampling fields, `max_steps` (20), `timeout_seconds` (10-900, 300).
- Documents reach the model as they are (PDF where the provider takes it, else page images, 30 pages max; huge pages render smaller or get `413 too_large`); no vision = `422 model_not_vision`, never OCR instead. `ocr: true` adds RapidOCR text per page beside the answer (a PDF page's own text when it has 50+ characters); empty task without tools = OCR only.
- Tool calls follow the MCP trust rule; held ones wait in Needs you and come back in `held`. Answer: `text` or checked `result` (one retry, then `422 output_invalid`), `finish_reason`, `tool_calls`, `ignored_params`, `usage`. Errors `{"error": {"code", "message"}}`; `504 llm_timeout`; over two runs per owner: `429 busy`. Nothing is kept (no chat, memory, wiki, webhook).

### Let a script use a tool server

- Add… > Tool server (MCP): Streamable HTTP, `http://<host>:<port>/mcp`; tick it Trusted only if it is yours. Script: an Agent run token + `"tools": {"mcp_server": "<its name>"}`.

### Webhooks

- Settings > Integrations > Event webhooks: list (last status, error), Test, Disable, Delete. Add: Name, URL, Secret (optional, HMAC-SHA256), Events (`chat.completed`, `chat.message`, `session.created`). Agent: `manage_webhooks`.
- Public http(s) URLs only (no LAN / loopback).

### Browse and run skills

- Skills tab: title with count and **+ New skill** (skill editor); search, chips All / Built-in / Approved / Draft, sort (Confidence, Most saved turns, Most used, A-Z, Recent), Select, **Review…** (Walk through, or Check for updates: updated versions for new features, nothing changes until you save), **Tidy** (audits your skills: a "Skills Tidy" run) and More (Import…, Trash). Groups: Your skills, Built-in skills (folded until opened). Reopens on the last chip and sort; search starts empty. Load failure: a note + Retry. Header switch Skills in chats: the skills index and how-tos whose When to use matches the request (off = neither; per chat: Chat Context popup > Skills in this chat).
- Rows and the open skill look like Memory's (row: name, pills, description). A skill opens beside the list (phone: full screen with Back; Esc or × closes), tabs **Details** (description, use counts and pills; Publish / Unpublish, Test, Edit, Pin, Move to Trash; the page text with Copy; **Tell or ask** (folded, bottom): a step, pitfall or check to add, saved at once with Undo) and **History** (versions; Compare or restore in the editor). Built-ins: Details only, read-only. Moved to Trash: leaves the list (More > Trash; Undo on the toast).
- Preview: description, tags, uses, saved turns; Publish / Unpublish / Restore, Test (agent run + judge; log and verdict in the tab), Edit, Pin / Unpin, Move to Trash / Delete forever, Copy. Row `...` (also right-click, phone long-press): Edit, Pin / Restore, Test, Select, Move to Trash.
- Select mode: All, Audit selected, Review picked, Move non-passing to Trash, Move to Trash (Undo), Cancel (Esc).
- Run in chat: `/<skill-name> request` or `/skills use name request`.

### Write a skill

- Add tab: Import URL (GitHub tree link or skills.sh folder with `SKILL.md`), New skill (skill editor), New with assistant (wizard `skill`, `/wizard skill`: Purpose > Know-how > Draft > Review > Write it with the assistant).
- Skill editor: list (search, pinned first, archived) + Form | Markdown. Tabs Preview / In chat (its how-to line; the activated body) / Checks / Assist / History; Try a query. From this chat: draft. "Looks like": Merge. Save, Publish, Pin, Mark trusted, Archive, Delete forever.
- Assist tab: ask ("add a pitfall"; + Reference skill/tool); per hunk Accept / Reject.
- History tab: each content change = a page version (you, agent, audit, teacher, import, changed outside Outis; a card you saved = "you approved", proposer in the note): diff, Restore (Undo). Pre-page versions are listed read-only (Restore makes a new version). Restored outside text stays outside unless you trusted that exact text (Mark untrusted revokes every version).
- Agent-written skills arrive as draft cards: [[Manual/Safety and approvals#Draft cards]].

### Skills from chat and wiki

- Answer ···: Save as skill (draft card); Update skill… (picker: skills it used first) > "(after use)" card. Also `/learn [focus]`, `/refine [skill] [focus]`. Save publishes (lint error / outside content: draft; near-identical skill: Already saved).
- Wiki page with a list of steps: Make skill > draft card from its steps + link back, page trust kept. Linked `[[Folder/...]]` pages: agent reads via `view_ref`, page trust kept.

### Review and audit skills

- Review also checks agent-made skills again (never built-ins or yours): one that is really a preference, wiki knowledge, a duplicate or a one-off gets a card (Turn into a rule / File as wiki page / Bin); Apply makes it and bins the skill, Undo reverses both, Skip keeps it.
- New agent skills get this check in the background (binned, its rule or page made; Restore in the bin undoes both).
- After use (Auto-extract on): a used skill is reviewed after a tool failure, denied approval, Stop, regenerate or edit. Agent drafts: patched (History). Published: an "(after use)" card (Needs you): Save (card Undo) or the audit tests it once; pass applies, fail stays. Built-ins never. Chat read outside content: only a Lookout card (Open skill).
- Tidy (your skills, not built-in / binned) and Select mode > Audit selected: test > judge > fix > retry > teacher rewrite > publish or draft by threshold. The skill under audit is outlined.
- Run card above list: n/N, Stop, Automation, Dismiss; when done, "Rewritten: name" + Undo (until edited since), and Merge cards for skills the model judges one job (no model: text overlap; best one's text + others' steps, others binned; Undo, Skip). One audit at a time.
- Settings > Memory & Skills > Skills card (yours): Auto-extract skills, Auto-approve skills (audit publishes passing ones at or above the minimum confidence). Skills in requests card (admin; manage_skills' gear): Skills per request (0-20, default 3), Minimum skill confidence (default 0.85), Match by meaning, Match threshold.

## Agent tools

- `manage_skills`: `list`, `search`, `view`, `view_ref` (sub-file or linked `[[page]]`) read; `add` (explicit name slug), `edit` (full rewrite), `patch` (exact text), `publish`, `delete` (`names` for many); `propose=true` on add / edit / patch / delete = draft card first (you asked to see it).
- `manage_mcp`: `list` (connected or not, error), `list_tools`, `add` (name, command, args, env), `delete`, `enable`, `disable`, `reconnect` (id or name). A server that is down when a chat starts is left out; ask the agent to retry it: it lists the tools found, callable from your next message.
- `manage_webhooks`: `list`, `add` (name, url, events), `delete`, `enable`, `disable`. `manage_tokens`: `list`, `create` (name), `delete`.
- `app_api`: `endpoints` (OpenAPI list, `filter`), `call` (method, path, body) on the UI's `/api` routes. Auth/user/admin/shell paths blocked. Not for chats or email accounts.
- `api_call`: integration, method, path, body. Only registered integrations; trusted ones offered every turn.
- MCP server tools are own tools; untrusted ones via `request_tools` ([[Manual/Chat and personas]]).
- All six: admin only: [[Manual/Reference/Tools]].

## Settings

- `trusted_mcp_servers`, `trusted_integrations` (admin, never the agent): [[Manual/Reference/Settings#MCP & integrations]]
- `skill_*` (cards above; settings, not per-user prefs): [[Manual/Reference/Settings#Memory & skills]].
- `mcp_call_timeout_seconds`: max s per MCP call (120, 10-900; Trust card).
- `mcp_connect_timeout_seconds`: max s to connect at startup (20, 5-300); Reconnect retries.
- Env: [[Manual/Reference/Env vars#Approvals, sandbox shell and MCP]].

## Automations

- `test_skills`: tests every skill (agent run + judge); records verdict, advisory only.
- `audit_skills`: seeded "Skills Tidy", nightly in the overnight queue: only unaudited skills. The Tidy button: all; Select > Audit selected: the picked ones.
- Both: [[Manual/Reference/Automations built-ins]]; wizard `skill`, flow `mcp_server`: [[Manual/Reference/Wizards]].
- Automation tool families (per MCP server, per trusted integration, Skills): [[Manual/Automations and wizards]].

## Tips & limits

- MCP reconnects a dead transport (30 s backoff); retries read-only-hinted tools only (`OUTIS_MCP_AUTO_RECONNECT=0` = off).
- `OUTIS_DISABLE_MCP` skips built-in MCP servers; user servers still connect.
- A skill is outside content (changes then ask first) only if its text came from outside: imported, or agent-written / edited in a turn that read an untrusted source first-hand (web, mail, MCP; not a chat marked earlier or a stored outside item read back). Built-in / yours / agent skills without such a record: never. Lists: name only. Chip "from outside"; Mark trusted (owner, Undo) holds until text / files change.
- A published skill you wrote (clean) is offered at once; the audit runs later and a fail hides it.
- Skill missing from slash list: `/reload-skills` (cached 15 s); published only.

## See also

- [[Manual/Safety and approvals]]: trust, approvals, draft cards
- [[Manual/Memory]]: Memory window, shared with skills
- [[Manual/Sub-agents and sessions#Teacher]]: teacher escalation writes skills
- [[Manual/Manual]]: all areas
