---
area: chat
title: Chat and personas
summary: "Chats with the assistant: personas (who answers, agent or chat mode), agent tool loop, attachments, references, prompt templates, chat list, message actions."
---
# Chat and personas

Chats with the assistant: personas (who answers, agent or chat mode), agent tool loop, attachments, references, prompt templates, chat list, message actions.

## What it is

- Chat = one conversation, saved per user. Answers stream in. Agent turns run tools in a loop until done or limit hit.
- Persona = who answers in this chat: mode (Agent = can use tools, Chat = talks only), tone, avoid, greeting, agent manual, preferred tools, skills, Plan default, Lookout. Preferences only: privileges, disabled tools and what the chat does (Ask, Plan) decide what runs.
- Built-ins: agents Generalist (default), Researcher, Sysadmin / Coder (plan first), Librarian, Inbox, Planner (always plans), Animator (pictures, charts, diagrams, animations, storyboards, videos: picks the route, looks at the saved frames); chat Critic / Reviewer, Writer / Editor. Stored per chat.
- Nobody mode (a private chat): no history, no memory or skills, Lookout off. No tools, whatever the persona; with the Web button on web only: it can search and read web pages. The persona button says which. The same when you open it again, reload or open it on another device; leaving it starts a new chat. Nothing of it is stored or logged: messages, commands, plans, questions, name; a restart ends it. It is not in the chat list, can't be branched, and goes about 10 minutes after you leave it. Notices about it show no text. Rename or star it, or save a document in it, and it stays in the list until you delete it; its messages are still not saved. A chat is private from its start or not at all: one with saved messages refuses a private message (nothing is sent or saved). Only you can start one, not the agent.

## Where in the UI

- Top bar > Chats ▾ (Ctrl+E): latest, running and favourite chats, filter chips, Archived (opens Archive & Trash at Chats), Home. **All chats…** opens the Chats window (also its stripe icon, `/open chats`, shortcut `open_chats`, unbound): your chats (project and automation chats live in Projects and Automations; search finds them), folders, favourites, sort, **Tidy** (one "Chats Tidy" run, `chats_tidy`: Empty chats to the Trash, then Sort into folders, an Organise run; the arrow beside it runs one step), Harvest a chat…, rearrange, Select, tag filter. Row "..." menu or right-click (phone: long-press): Favourite, Rename, Tags (spaces or commas; Undo toast), Archive, Delete, Copy Chat, Move to folder, Select (bulk). Double-click name = rename. Folder header menu: Rename, Remove (keep chats), Delete folder and chats.
- Chat tags: first tag as row chip (+n = more, names in tooltip). Chats header Tag button (once a chat has a tag) or row chip: only that tag's chats (Projects filtered, empty hidden); `#tag x` chip shows all (saved to your account; folder actions cover the whole folder). Ctrl+K and Library > Chats / Archive search match tags.
- Library > Chats / Archive tabs: all chats, archived ones (Restore).
- Composer: message box, persona chip, what the chat does (Auto, Ask, Plan, Goal, Research: [[Manual/Plans and checklists]]), "+" (More tools) menu > Attach files, Documents, TTS Mode, Chat Overrides, Workspace, send button (running: Stop, [[Manual/Context and compaction#Stopped turns]]; text typed: queue, [[Manual/Context and compaction#Messages during a turn]]).
- Unsent text stays with its chat: each chat, a new chat and a helper's message box keep a draft in this browser (or on this phone) over switching and reload; sending or deleting the chat removes it. The newest 50, for 30 days (phone: no time limit). Never for a Nobody chat. In two tabs the newest text wins.
- A message that could not be sent goes back into the box with its files, above anything you typed since ("Not sent: ... Your message is back in the box."); after you left the chat, it waits there as its draft (text only). A message Outis did get is never taken twice, also when you send it again.
- Outis restarted in the middle of an answer: the chat keeps the text it had, with "Outis restarted; this answer was cut", **Regenerate** and Resume. A Nobody chat keeps nothing.
- On a computer you can type on right after Enter; it is the next message.
- A slash command typed while an answer runs works at once; one that has to wait says so and stays in the box. It never goes to the queue.
- "+" > Chat Overrides: Inject = prefix/suffix on each message while on (composer chip; x = off; new chat starts off); Group = group chat with models and personas.
- Header: Nobody button (private chat), context pill ([[Manual/Context and compaction]]).
- Message footer: 3 recent actions + "...". Answers: Copy, Edit, Regenerate / Branch from here, Rewrite shorter, Explain simpler, Save to wiki, Delete, What the model saw. Yours: Edit, Resend, Copy, Branch from here, Save as template, Delete. Delete: Undo toast (10 min, survives restart).
- Failed answer: "Server check · Model error" note, reason + Retry. No model set: text kept, model picker opens.
- Image card right-click: Open image, Download, Edit with agent (visuals).
- Settings > Agent Tools > Agent: loop limits, Full tool descriptions, Persona switching; > System prompt: prompt sections (Edit profile opens Settings > Memory & Skills > Your profile, your user page summary).

## What you can do

- Shortcuts ([[Manual/Reference/Shortcuts]]): `new_session`, `fav_session`, `delete_session`, `cancel`, `incognito`, `focus_input`.

### Manage chats

- New chat: Ctrl+Alt+N or `/chats new [name]`. Not saved until first message.
- `/chats` (alias `/s`): new, delete [id|all] (alias `rm`; to Trash, favourites kept), archive, rename, favorite (`fav`), unfavorite (`unfav`), fork [N] (keep first N msgs), switch (`cd`), sort (Tidy run, see Automations), info, clear (display only), export (markdown).
- Ctrl+K finds chats ([[Manual/Windows and navigation]]).
- Archived chats unchanged `archive_trash_days` (14) go to Trash: [[Manual/Organise]].

### Pick a persona

- Persona chip > pick row (shows mode, "plan first" / "plans").
- Switching in a chat with messages: handoff card "Switched from X to Y" with notes (short chats: new persona reads them); expand, Undo. Answers then show its label.
- Chat persona that needs tools gets a "Switch to Generalist (can use tools)" chip.
- A plan names the persona that carries it out ("Carried out by" on the card, changeable before approval); approving switches to it ([[Manual/Plans and checklists#Approve, edit, drop]]).

### Edit personas

- Settings > Personas, or picker > "Edit personas…" / row pencil / right-click > Edit (admin). Fields: Name, Icon, Description, Intro line, Tone, Working style, Avoid, Greeting (first reply), Switch to it when + Example requests + Hand back when (read while Persona switching is on), Mode, Lookout (setting / off / every 1-5), Agent manual (Settings / Compact / Off), Plan on, preferred tools, Usual skills (up to 6, picked from your skills).
- Generalist: no intro (introduces itself as Outis) plus a Working style line from each specialist; edit or Reset it like any built-in.
- "Tune with questions" (admin): the model asks one or two questions at a time (options or your words): use, tone, always / never, tools, plan first, when to switch to it, when to hand back. Each answer updates fields at once ("Updated: …", Undo); at the end a summary and Try it (new chat with it). "New from questions" starts a blank persona. Built-ins: an edit (Reset works). Preferences only: it never writes tool limits or loosens safety.
- Preview prompt (admin): full system prompt + token counts.
- Built-in edit = override (Reset to default removes it); Remove = hide for you (Restore brings back; not Generalist). User persona Remove = delete.
- Built-in Tidy / Review lens, Working style: unedited follows updates; edited + since updated: "Shipped … updated — review": Merge (yours + new shipped lines) or Use shipped.
- Undo last change; 10 versions per persona.
- "New (guided)": wizard `persona` (Basics > Style > Intro > Review; no model needed).

### Attach and reference

- "+" > Attach files, paste or drag-drop. Max 10 files/message. Oversized photo: Full toggle sends original. Sent attachments are stored once, in the chat's workspace folder `Chats/<chat> (<id8>)/Uploads/` (project chat: the project's `Uploads/<chat>`): the agent's file tools and shell see them there ([[Manual/Workspace#Chat folders]]).
- `/attach [note|todo|doc|chat|memory|file|url] [search]` picker or typed symbols: `#` notes / to-dos / docs, `+` workspace files, `~` chats, `@` entities. Max 8 chips. Chip x removes; pin keeps it for the chat.
- One popup for `/`, `@`, symbols: Up/Down, Enter or Tab picks, Esc closes. No match: says so, Enter sends.
- Chips over box: icon + kind (Upload, Note, Lookout note...), hover says what send does; order uploads, references, Lookout notes, "For this chat" (thick border: pins, project). Sent message: same. Tools kept for the chat have no chip: see Tools kept for this chat (below).

### Prompt templates

- Wiki pages in `Templates/Prompts/`. `/t name args` (alias `/template`) fills composer for review, never sends; `/t` alone = picker. Your message > Save as template makes one. `/prompt` sends a random starter.
- Placeholders: `{{arg}}` (frontmatter args), `{{selection}}` (last chat selection), `{{date}}`, `{{input}}` (leftover words).

### Fix and replay

- `/retry`: resend last message, replaces answer. `/undo`: remove last message + answer, text back in box; toast Undo (15 min, survives restart). `/messages`: jump, rewind (no confirm, Undo), resend.
- Branch from here: new chat up to that message, same settings and pins, "Branched from" link. Continue button on a cut-off answer.

### Toggles

- `/toggle` shows states; `/toggle web|bash|doc`.
- Web toggle (per mode) saved on the server: every browser re-reads it when you open a chat or come back to the window; phone app, API tokens without a web flag use it. Web off = no web at all: `web_search`, `web_fetch`, `get_weather`, `youtube_tool`, starting research and research that searches (answer, dig, revise); reading reports stays.

## Agent tools

- `ask_user` ([[Manual/Reference/Tools]]): question card (options, your own words, up to 8 `questions`). Usually it ends the turn and your answer is the next message; a card that doesn't block lets the agent carry on and your answer wakes it later. The same card shows in Needs you (and, in a project, on its Overview); answer it anywhere. A new question never opens anything by itself: it raises the number on the bell and waits in the Inbox under Needs you, where **Decide later** puts it off for 3 days. Typing in the chat while a card is open answers it while the **Answer** chip is on; remove the chip to send a normal message. Open cards stay until answered or dismissed. Not for confirming destructive actions.
- `suggest_persona`: max once per turn; the agent sees each persona's "Switch to it when" (else its description). Persona switching: Suggest = "Switch to X?" chip; Automatically = switch at once + handoff card: the new persona carries on with the current request from its next step (a chat persona from the next message). Off, outside persona chats: unavailable.
- `request_tools`: turn starts with base tools + catalog; agent requests tools, categories or skills (or just calls a catalog tool: callable at once, full description from its next step; never past your privileges) or reads usage first (`details`, which also grants a tool not offered yet; `find_wiki action=manual tool=<name>`). Granted (named, category or `mcp:<server>`) come full; over 16 new refused, named. Approval keeps the turn's tools. Wording switches nothing; agent asks you to turn an off tool on.
- `use_tool`: always in the agent's tool list; runs a granted or catalog tool by name (`{"name": "<tool>", "args": {...}}`) exactly as a direct call: same review, approvals, plan mode and cards, and the chat shows the tool itself. Grants then never change the tool list, so the prompt cache holds.
- Grants last the chat (`chat_tool_grants`, on), calls reviewed; category / server tools (`chat_grant_groups`): at once (default) or once one is called (or approved). No chips: a small wrench indicator in the newest answer's footer, right after its context % (first two tool names + `+N`; phone: the count; hidden while none, nothing before the first answer, moves to each new answer). Click / Enter: the list, each with Remove (x = off from next message; the list stays open for the next), Remove all; Undo in toast/bell, also after reload; a switched-off tool says so. Branch/fork keeps grants to its point; rewind/reset before one drops it.
- Tool list fixed per chat (`tool_grants_as_messages`, on): a tool granted mid-chat is described to the model once in a message and joins the tool list at the next compaction, so the model server keeps its cache; off: it joins the list at once.

## Settings

- All below: [[Manual/Reference/Settings#Agent loop]]. `full_tool_descriptions` (on): every full description each turn; off = one-line descriptions, full on request.
- `agent_max_tool_calls` (Tool call limit, 0 = unlimited), `agent_max_rounds` (Max steps per message, 100).
- `persona_auto_switch`: `off` (Only when I pick), `suggest`, `auto` (default). Also governs plan personas: off = plans name none; otherwise approving a plan switches to its persona.
- `agent_empty_final_retry` (Continue after reasoning only): `on` (default; a step with reasoning only goes on, up to 3 in a row; a chat answer after tools that says only "Done" gets one report round), `off`.
- `agent_verifier_subagent` (off): verifier checks a changing turn's done-claim against its actions, may force another round.
- System prompt page: on/off (`agent_system_prompt_enabled`), Length Auto/Full/Compact (`agent_prompt_variant`), per-section Default/Custom/Off (`agent_prompt_sections`), Preview/Export/Import/Reset, full override (`agent_system_prompt`); safety sections ask first. `agent_system_prompt_base_version` internal.
- Your profile is your user page summary (`Profile/<you>.md`, max 2000 chars, per user; Settings > Memory & Skills > Your profile): [[Manual/Memory#Profile]].
- `agent_stream_timeout_seconds` (300): one model answer's time limit. Input budget and every other context limit: [[Manual/Context settings]].

## Automations

- Housekeeping's Empty chats option ([[Manual/Reference/Automations built-ins#housekeeping]]): daily, empty chats to Trash (no model). By hand (`/chats sort`, the Chats window's sort, Library > Chats > Tidy): also throwaway chats; an Organise run sorts unfiled chats into folders; Undo in popup + Activity.
- Wizard `persona` ([[Manual/Reference/Wizards#persona]]): persona editor's "New (guided)".

## Tips & limits

- Planner always plans; the chat's other types are off for it.
- Whole-message "yes"/"no" answers an open approval card (yes = Allow this time) or newest plan card.

## See also

- [[Manual/Plans and checklists]]: what a chat does (Auto, Ask, Plan, Goal, Research), plan cards
- [[Manual/Lookout]]: side reviewer
- [[Manual/Context and compaction]]: context meter, recap, compaction
- [[Manual/Safety and approvals]]: approval cards, auto-review
- [[Manual/Sub-agents and sessions]]: other models, chats as tools
