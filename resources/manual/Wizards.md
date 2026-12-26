---
area: wizards
title: Wizards
summary: "Step-by-step flows: Set up connects something once, up front or after a reset (email, TickTick, tool servers, model hosts; /setup); Wizards walk you through things you do again and again (/wizard); Settings > Set up > Wizards shows, hides and presets the wizards."
---
# Wizards

Step-by-step flows: Set up connects something once, up front or after a reset (email, TickTick, tool servers, model hosts; `/setup`); Wizards walk you through things you do again and again (`/wizard`); Settings > Set up > Wizards shows, hides and presets the wizards.

## What it is

- Guided dialog: steps strip on top, one question card per step, live preview beside it, Review lists every answer (each with Edit), then the finish button. Ends on a done screen: what was made + a button to open it.
- Two kinds:
  - Set up (shown as "Set up", not a wizard): connect something once, on first run or after a reset. `email_account`, `ticktick`, `mcp_server`, `model_host`. Live in Settings, in the Set up chain (Settings > Set up) and `/setup`. Always shown (cannot be hidden).
  - Wizards: walk-throughs you repeat. `automation`, `persona`, `skill`, `research_project`, `project`, `email_rule`. Live where those things are made, and `/wizard`.
- Dialog wizards finish without a model. Chat wizards (`automation`, `skill`) ask the facts in the dialog, then continue in a chat with the assistant. An automation saves at once and its card shows what was saved (Open, Edit, Undo); a skill is a draft card you save.
- In a chat wizard the question cards always sit at the bottom of the chat, below the live preview card. On a wide screen the preview's "Move to side panel" button moves it to a panel at the right of the chat (remembered; "Move to chat" or x puts it back).
- Branches: some steps show only for an answer (host wizard: Model server vs Cloud API; email: servers only for Other (IMAP); tool server: command or address).
- Full list with steps: [[Manual/Reference/Wizards]].

## Where in the UI

- Button labels follow the kind: "Set up..." (Set up), "New with assistant" (Create with a chat), "New (guided)" (Create without a model).
- Settings > Integrations: Add... menu, guided items Email account, Tool server (MCP), TickTick (the rest open a form); TickTick card: Set up... (`ticktick`). Settings > Email: Add account (`email_account`), New rule (guided). Settings > Hosts: Add host, Add cloud API (`model_host`).
- Automations: New automation > From a template / With the assistant. Skills: New with assistant. Persona editor, Research: New (guided). Projects: Projects ▾ > New project (`project`: name, goals, first files). Email message menu: New rule for this sender (`email_rule`, sender filled in).
- Settings > Set up > Wizards: the repeatable wizards with Start, Defaults and a show switch. Set-up flows are on Settings > Set up.

## What you can do

- `/setup [name]`: [[Manual/Reference/Slash commands#/setup]]: no name = picker of the set-up flows; ids (`ticktick`, `mcp_server`, ...) and short aliases (`host`, `local`, `cloud`, `email`, `mcp`, `tasks`). `/setup local` and `/setup cloud` jump to that branch of `model_host`.
- `/wizard [name] [text]`: [[Manual/Reference/Slash commands#/wizard]]: no name = picker of the wizards; names and short aliases (`automations`, `research`, `rule`, ...). `/wizard automation <what it should do>` goes straight to the automation chat. A set-up name points you to `/setup`.

### Set up chain

- Settings > Set up (`setup`, admin): Host > Roles > Integrations > Done, one page, strip on top.
  - Host: hosts connected; "Add a host..." runs `model_host`. Next waits for a host; Skip goes on without.
  - Roles: what each role uses now (the host wizard sets the ones ticked); "Open the Roles page".
  - Integrations (optional): Email (`email_account`), TickTick (`ticktick`), Tool servers (`mcp_server`), each "Set up...".
  - Done: what was skipped, next steps, Start over.
- Back / Skip / Next. Place and skipped steps saved per user (pref `setup_chain`): leave any time, come back to the same step; Start over runs it again.
- After sign-in (account made on the login page's first-run form, or any later admin sign-in): no model host + chain not finished = the app opens on Settings > Set up. Finish (even with steps skipped) or add a host: plain app.

### Answers kept, secrets not

- Answers are kept for this browser tab while the dialog is open (sessionStorage). Reload, open the wizard again: "Your earlier answers are back" + Start over. Passwords, tokens and API keys are never kept: the wizard asks for them again.
- Close (x, Escape, backdrop) with answers given asks first; Discard drops the kept answers.

### When a finish fails

- Nothing saved yet (a host that does not answer, an email login that fails): the error says why; go Back and fix it.
- Email: test failed = nothing saved; "Save it turned off" keeps it off for later.
- Part saved, then a later step failed (host added, options not saved): the error says what was saved; "Remove what was saved" undoes it. Finish stays off so nothing is made twice.

### Email account

- Provider (Gmail, Outlook, Fastmail, iCloud, Other) > address + password (an app password where the provider needs one; stored encrypted, never shown) > servers (Other only) > Review > "Test and connect": tests IMAP and SMTP, adds the account turned on when both answer.

### Show, hide, defaults

- Settings > Set up > Wizards: switch off = gone from pickers, `/wizard`, its page buttons and menus. `/wizard <name>` then says where to turn it back on. Start still works from this page.
- Hidden `automation`: the starter gallery offers only "Open in the form".
- Set-up flows cannot be hidden.
- Defaults: the answer a question starts with (choices, numbers, text; never secrets). Save defaults; Reset to shipped. A default owned by a tool setting (research output and depth) shows as a link to that setting instead.

## Agent tools

None. Wizards are started by the user. A chat wizard's turns offer the tools it names (see [[Manual/Reference/Wizards]]).

## Settings

- `wizard_overrides`: [[Manual/Reference/Settings#Wizards]]: `{wizard id: {hidden, defaults: {question id: value}}}`; set on Settings > Set up (Wizards card). Unknown wizards or questions, secrets and values that do not fit are refused.

## Automations

None.

## Tips & limits

- Kept answers live only in this tab; another tab or device starts fresh.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Automations and wizards]]: the automation wizard and starters
- [[Manual/Model hosts]]: host wizard, cloud APIs
- [[Manual/Email]]: accounts and rules
- [[Manual/Settings overview]]: Settings pages
