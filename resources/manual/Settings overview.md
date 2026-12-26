---
area: settings
title: Settings overview
summary: "Settings window: tab groups and what each tab holds, finding a setting, Changed list and per-section reset, themes, data, backups, logs, users, admin tabs; manage_settings for the agent."
---
# Settings overview

Settings window: tab groups and what each tab holds, finding a setting, Changed list and per-section reset, themes, data, backups, logs, users, admin tabs; manage_settings for the agent.

## What it is

One Settings window, left nav of tabs in groups. Admin-only tabs/controls hidden from others. Settings in cards; fields save on change (a few text boxes have Save). Refused value: not saved, reason (allowed range or choices) under the field. Open cards pick up changes from elsewhere (another tab, agent, automation, reset) without reload.

## Where in the UI

- Open: the top bar's Settings (menu: Settings, Account, Appearance, Shortcuts), `/settings [tab]` (alias `/cfg`: [[Manual/Reference/Slash commands#/settings]]). Shortcut `settings`: [[Manual/Reference/Shortcuts]]. Ctrl+, (Toggle Window): closes the open tool window, else reopens last. Settings and the Models window are separate windows: opening Settings while Models is open brings Settings to the front; Models stays open.
- Tabs (id in brackets for `/settings <id>`):

| Group | Tab | Holds |
|---|---|---|
| Models (admin) | Set up (`setup`) | first-run chain: host, roles, integrations; skip, resume, Start over ([[Manual/Wizards#Set up chain]]) |
| | Hosts (`hosts`) | Hosts (model servers, Add host, Scan network), Cloud APIs, Model requests; a link to the Models window (per-model and server settings live there, not in Settings: [[Manual/Model hosts#Model settings]]) |
| | Roles (`roles`) | main (+fallbacks), utility, Lookout, background, vision, image, research, teacher, embeddings; re-index; Model sharing ([[Manual/Automation scheduler#Model sharing]]) |
| Agent | Personas (`personas`) | persona editor ([[Manual/Chat and personas#Edit personas]]) |
| | Agent Tools (`tools`) | Agent (plans and answers, loop limits), Long runs, Context ([[Manual/Context settings]]), Diagnostics (where agent time went, prompt cache, what the model saw), Files, Python packages, Agent tools (switches by group, safety labels, gear: links to the settings a tool uses, instructions) |
| | Lookout (`lookout`) | on/off, tell agent; When it runs; System review; Feedback types; Model and limits; Actions on windows; Instructions per mode (history); Lookout log ([[Manual/Lookout settings]]) |
| | Memory & Skills (`memory`) | Memories (memory in chats, auto-extract, wiki recall; Advanced: which memories reach the AI, search by meaning, test what the AI would see), Knowledge library, Skills (skills in chats, auto-extract, auto-approve; Advanced: skills in requests), Entities (@ context, recall, entities from chats) |
| | Security (`trust`) | Approve (approval mode, card timeout, outside-sandbox runs, scripts, agent changes, plan edits, agent email, rule checks, reviewer; Advanced: approval rules, unattended automation tools), Trust (per source, uploads, triage, new memories; [[Manual/Trust#Settings]]), Keys, Approval log (verdicts, decision log) |
| Tools | Research & Web (`search`) | Web search, Reading pages (page reader; Advanced: web digest), Research (defaults; Advanced: runs, planning calls, questions, visibility, review and tidying) |
| | Library & Wiki (`library`) | Documents (document writing style, Documents Tidy button: AI junk suggestions), Wiki upkeep (inbox filing, consolidate, page tags, wiki media folder), Trash, Tidy (chat lens, harvest emails you sent; Advanced: token budget, stall stop, change review, perspectives per step; [[Manual/Organise#Settings]]), Projects (archive, Trash, warning, Log recaps; Advanced: project lead defaults) |
| | Projects (`projects`) | archive and delete periods, deletion warning, progress to the project page every N messages |
| | Tasks (`tasks`) | TickTick sync (status, opens the TickTick integration on Integrations), Task reminders, Agent changes to tasks, Week starts on, CalDAV and Automations links ([[Manual/Tasks and calendar#Settings]]) |
| | Email (`email`) | Email Settings, Mail accounts, Agent email, Email automations, Email Preferences |
| | Automations (`automations`) | timezone, while chatting, pause, waiting, run limits, history, weekly audit; Unattended tools |
| | Voice (`voice`) | Where speech runs, Text to Speech, Speech to Text, On-device models, Media transcription |
| | Wizards (`wizards`) | every wizard: Start, show / hide, Defaults ([[Manual/Wizards]]) |
| Integrations | Integrations (`integrations`) | integrations, API tokens, Event webhooks |
| | Notifications (`notifications`) | channels (browser, Outis app, email, webhook), What sends notifications, Notification log, Test |
| Appearance | Appearance (`appearance`) | cards: Theme (mode Light / Dark / Auto, swatches, Customise…), Layout (presets, saved layouts, Dock areas), Windows (every window, its stripe and how it opens), Chat; Peek |
| | Shortcuts (`shortcuts`) | key bindings |
| Account & Data | Account (`account`) | account, Change Password, Two-Factor Authentication, About |
| | Data (`data`, admin) | Export, Import, Backups, Scheduled backups, Reset data |
| Admin (admin) | Users (`users`) | Registration, Users, Add User |
| | System (`system`) | Public App URL, Terminal logs |

- Tools: one page per app tool with settings (none for Notes, Gallery; the Calendar's are on Tasks). A tool window's gear (Memory: Settings button) opens its page.
- A page may show a setting that is stored elsewhere (Tasks: the reminders box of Notifications, the tasks entry of Agent changes): the same value, changed from either page.
- Admin: build version + commit at nav bottom.

## What you can do

### Find a setting

- "Find..." box atop nav: matches tabs and fields by label or card title. Click: jumps there, highlights it.

### Changed and reset

- Changed button (admin) by the search box: every setting off its default, by section, "current (default x)". Row click: goes to the field.
- Reset per section: section's changed settings to defaults (confirm first). Secrets (API keys), operating prompt, app bookkeeping: listed, never reset here.
- Agent Tools > Defaults card: same "N changed from default" block, Reset to defaults per section.

### Agent Tools tab

- Every agent tool's switch on one page, grouped (Conversation, Web & research, Files, Shell & code, ...). Group header: tools-on count; its switch = all on/off.
- Gear by a tool: side panel with its settings cards (as on their pages) (Shell: Approval rules, Tool approvals; Ask the Lookout: Lookout cards; Research: defaults and runs; Text to speech: its card); save there; Open ... goes to the page. Image, vision, teacher: role (link to Roles), then options. No gear = no settings.
- Page icon (tools with built-in instructions): what the assistant is told; edit + Save, or Reset to default. Edited = accent icon. Admin only; assistant can't change them.
- Safety label bar: filter tools by capability; enable/disable all with a label.
- Other resets: Shortcuts, Appearance; System prompt "Reset all"; Reviewer notes; Approval rules (with Undo); per-color in Theme.

### Themes

- Theme window, built-in themes, custom presets, `/theme`: [[Manual/Themes]]. Layout (presets, saved layouts, a separate choice) is on Settings > Appearance: [[Manual/Layouts]].

### Appearance

- Theme card (Open Theme), chat area (chat header, welcome message, home dashboard, Nobody button, thinking process, sensitive blur; Advanced: chat width, header density, text-only emojis), chat bar buttons (web search, shell, more tools; More tools menu: documents, attach files, chat overrides), Windows (quick-switch bar [[Manual/Windows and navigation#Quick-switch bar]], pinned chat + corner), Dock areas (top / bottom, chat's place, stripe and mode per window: [[Manual/Dock areas]]).
- Saved to your account: Appearance choices and the other view settings (notes grid / list, calendar zoom and filters, collapsed folders and sections, diff layout, toast position, sensitive blur, panel widths, ...) follow you to another browser; this browser keeps a copy for the first paint. The phone app keeps its own view settings.
- Peek: fade Settings to see the change behind. Cog hidden: `/settings` still opens it.

### Logs (System)

- Terminal logs (level filter, auto-poll). Notification log: Settings > Notifications ([[Manual/Phone and push#Notifications page]]).

### Data, users, account

- Data (admin): export / import zip, backups, Reset data: [[Manual/Data and backups]]. Model roles are global (Settings > Roles).
- About (Account): version, commit, upstream credit (a fork of Odysseus, AGPL-3.0), source link (`OUTIS_SOURCE_URL`); also in the sign-in footer.

## Agent tools

- `manage_settings` (admin only):
  - `list`, `get`, `set`, `delete` (reset to default): real app settings, same store and checks as the window (wrong value refused, never stored). Friendly names work. Setting a model picks its endpoint too. Replies name the Settings page; `list` + `tab`: one page.
  - `open`: shows a setting (`key`), a tool's settings (`tool`, like its gear) or a page (`tab`). Opens only.
  - `list_tools`, `disable_tool`, `enable_tool`: global tool switches; aliases shell, search, documents, memory, ...
  - Refused: secrets (API keys, tokens, passwords, Public URL: shown masked), structured settings like `keybinds` (edit in its window; reset ok), protected keys: approvals, trust, reviewer, operating prompt, memory retrieval, entities, Lookout instructions / feedback types / window actions / System review, automation run limits, notifications, search backend, Trash, archived-chat and project periods, media folder, Tidy (Organise lenses, budget, harvest email). Admin in Settings only.
- `ui_control` `open_panel settings` / `theme`, `set_theme`, `create_theme`. Both: [[Manual/Reference/Tools]].

## Settings

- `app_public_url`: Public App URL (Settings > Users & server). Base for links back to Outis in reminder / urgent-email emails and app notifications. Empty = no links.
- All others, with defaults: [[Manual/Reference/Settings]].

## Automations

- Housekeeping's Ownerless data option (admin), daily and at start-up: hands data made while sign-in was off to the admin (hidden from other users) ([[Manual/Reference/Automations built-ins#housekeeping]]).

## Tips & limits

- Settings are app-wide (one settings file, only values differing from default); theme, window layout and preferences are per user. Non-admins never see operator prompts, alert targets or trust lists.
- Reset data deletes for good; undo = import its automatic backup ([[Manual/Data and backups#Reset data]]).

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Safety and approvals]]: approval and trust settings
- [[Manual/Windows and navigation]]: shortcuts, Appearance, windows
- [[Manual/Model hosts]]: models, endpoints, hosts
- [[Manual/Integrations and skills]]: integrations, API tokens
