---
area: open-items
title: Open items
summary: "Tasks and questions written in wiki pages (- [ ], > [!todo], - [?], > [!question], page to-dos) with their dates, owners and tags: one list per project or for the whole wiki, ticked, answered or scheduled in place; a scheduled line becomes a Tasks item and ticking either side ticks the other."
---
# Open items

Tasks and questions written in wiki pages (- [ ], > [!todo], - [?], > [!question], page to-dos) with their dates, owners and tags: one list per project or for the whole wiki, ticked, answered or scheduled in place; a scheduled line becomes a Tasks item and ticking either side ticks the other.

## What it is

- **Tasks** in a page: list lines `- [ ] Buy wood` (any bullet, numbered too, also inside `>` quotes; `- [x]` done, `- [-]` cancelled, `- [/]` and other marks count as open), callouts `> [!todo] Ring the plumber` (`> [!done]` = done), and the page's `todo` list in its frontmatter (the review to-dos: [[Manual/Wiki review]]).
- **Questions**: `- [?] Which hinges?` and callouts `> [!question]` (also `faq`, `help`; `+` / `-` only fold them). Answering settles the line in place and the question mark goes: `- [?] Which hinges? @me` becomes `- Which hinges? @me → brass` (sub-lines, owners, tags and a `^block` id stay); a question callout becomes `> [!note]` with its question line rewritten the same way. The assistant may write the settled statement instead (`- Hinges: brass`). It is then no longer an open item; page history keeps the question and Undo brings it back.
- **On the line** (Obsidian Tasks and Dataview styles both read): due date `📅 2026-11-20` or `due:: 2026-11-20` (also `[due:: ...]`), scheduled `⏳ ...` / `scheduled:: ...`, done date `✅ ...` / `completion:: ...`, owners `@Sam` or `[[Sam]]` (`@me` = you), `#tags`, a block id `^abc` at the end. Indented lines under a task are its sub-steps. Code blocks are skipped.
- **Index**: each page's items are read again whenever it is saved (also edits made outside, via Syncthing), so lists are quick.
- **Which pages**: ordinary wiki pages plus your user page and project pages; internal folders (Memory, Entities, Skills, Manual, ...) and plan notes are left out.

## Where in the UI

- **Library > Open items** (deep link `#open=library&tab=items`; its count = questions Outis has about your pages, listed first): every open item, grouped by page, the earliest date first. Filters: tasks / questions, open / done / all, any date / overdue / next 7 days / dated, text.
- **A project's Work tab**: the same list for the project's page and its wiki folder, plus single lines on other pages that link to the project (`- [ ] Order paint for [[Shed]]`) and the lines under them.
- **Overdue wiki items**: open items whose date has passed (Home; not in Needs you, which lists only decisions). **Questions for you**: each `@me` question as a question card; your answer settles the line (`Q → answer`).
- **Tasks**: a task scheduled from a wiki line shows "From the wiki: <page>" with a link back.
- Phone: Wiki > **Open items** tab (what Outis asks first, counted); a project's Work tab has "Open items from the wiki".

## What you can do

- **Tick / untick** a task (a `✅ date` is added or removed; a page to-do is removed when ticked).
- **Answer** a question: the line is rewritten in place.
- **Schedule** an open task line: pick a date (and time). It becomes a Tasks item (in TickTick too when connected) whose notes say `wiki:<Page>#^<block>`, and the line gets `📅 date` and a block id `^t-...`, so the link survives edits, moves and renames.
  - Ticking the task (in Outis or TickTick) ticks the line; ticking the line completes the task.
  - Deleting the task un-schedules the line: the date goes back to what it was, the line stays open.
  - Scheduling again moves the task's date. **Unschedule** moves the task to the Trash.
- Every change has **Undo** (the toast, or Activity).

## Agent tools

- `manage_open_items` (on request): `query` (`type`, `status`, `folder`, `project`, `tag`, `who`, `before` / `after` dates, `dated`, `text`, `limit`) returns handles `Page#L<line>`, `Page#^<block>` or `Page#todo<n>` with the heading and parent task; on a handle: `tick`, `untick`, `answer` (`answer`, or `as` = the settled statement; `to` = `Page` or `Page#Heading` to move the settled line where it belongs, a new page allowed, one Undo for both pages), `move` (`to`, `heading`; also a settled line), `schedule` (`when`, `duration`, `list`, `title`), `unschedule`; `undo=<run>` puts a change back.
- After an answer the assistant considers where the line belongs: a decision on the project page's `## Notes`, a fact on its subject page. A moved line leaves no link behind (page history shows where it came from).
- A card you answer for a question the assistant wrote (the page's `session` chat) is settled in place, and your answer reaches that chat with the line's handle so the assistant can move it. An `@me` question with no asking chat stays where it is.
- "What fits this week": the assistant queries open, dated items across projects and reads `find_tasks` agenda beside them.

## Settings

None.

## Automations

None. Linked lines and tasks are matched every 30 seconds (the reminder loop) and right after a change in Outis.

## Tips & limits

- Up to 300 items per page are read; a query returns up to 200.
- A handle `Page#L12` names a line number: after the page changes, query again. Block ids (`^...`) stay put.
- Only open task lines can be scheduled; a page to-do (frontmatter) has to move into the page first.
- Questions become cards only when addressed `@me`; a dismissed card is not made again.

## See also

- [[Manual/Tasks and calendar]]: the Tasks the lines are scheduled as
- [[Manual/TickTick sync]]: how tasks reach TickTick
- [[Manual/Wiki review]]: page to-dos and review
