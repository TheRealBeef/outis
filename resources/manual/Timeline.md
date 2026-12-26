---
area: timeline
title: Timeline
summary: "Dated real-world events, changes, deadlines and goals on entities, projects, wiki pages and memories, with fuzzy dates (2027, Q3 2026, ~Jun 2024); written by you, the assistant, the chat extractor and the nightly Organise run; dated to-dos and appointments stay in Tasks and Calendar and show as roll-ups."
---
# Timeline

Dated real-world events, changes, deadlines and goals on entities, projects, wiki pages and memories, with fuzzy dates (2027, Q3 2026, ~Jun 2024); written by you, the assistant, the chat extractor and the nightly Organise run; dated to-dos and appointments stay in Tasks and Calendar and show as roll-ups.

## What it is

- **Timeline vs History**: the Timeline is when things happened (or should happen) in the world; History is what changed in Outis and when.
- **Entries** live in the page itself, in a `## Timeline` section, one line each, for example `- by 2027 · Goal: reach profitability`. The visible date part is written from the line's hidden details; a line you type yourself as `- 2026-06-14 · Moved to Kraków` is read as a confirmed event.
- **Kinds**: event, change, deadline, goal. Goals and deadlines have a status: open, met, missed or dropped.
- **Fuzzy dates**: a year (`2027`), a quarter (`2026-Q3`), a month (`2024-06`) or a day (`2026-06-14`); a span has an end date; "about" marks a guess (`~Jun 2024`); before / by / from / until set how the date reads (`by 2027`).
- **Memories** carry "True from / until" dates; a memory about an entity also shows on that entity's Timeline.
- **Derived entries** come from what Outis already knows (relation dates, birthdays, page dates, dated open items) and are read-only; they link to where they live.
- **Roll-ups**: dated tasks and calendar events that link the subject's page show as one row per source (count, overdue, next), never one row each.

## Where in the UI

- **Entities**: tabs Details | Timeline | History on the open entity.
- **Wiki**: tabs Page | History | Timeline under the page name; the `## Timeline` section also reads as ordinary page text.
- **Projects**: tabs Overview | Plan | Timeline | Files | Chats.
- **Memory**: True from / until under Kind on an open memory (Year, Quarter, Month or Day; About = rough).
- Layout: **Goals and deadlines** (open ones, soonest first, Overdue marked), then **Scheduled** (one folded Tasks row and one Calendar row: count, overdue, next; open shows the first 5 and "N more in Tasks"), then the rest by year, newest first.
- Entries the assistant or Organise wrote are dimmed with **Confirm** until you confirm them. Derived rows have an open button to where they live.
- **Recorded changes** chip (Entities): shows or hides field changes from History, dated when Outis noted them, not when they happened; the choice is remembered.
- The Timeline redraws by itself when an entry changes elsewhere.

## What you can do

- **Add**: kind (Goal, Deadline, Event, Change), what, On or in / By / From / Until, a fuzzy date, About. A goal or deadline starts as By.
- **Met** on an open goal or deadline; **...** on a row: Edit, Mark met / missed, Drop it, Reopen, Remove (Undo for your own entries). **Confirm** on an unconfirmed one.
- Back on a wiki page's Page tab after a Timeline change, the page reopens with the new section.
- Every change by the assistant has **Undo** (the chat card, or Activity); page history keeps every version.

## Agent tools

- `manage_timeline` (on request): `list` with `subject` = `{type: entity | project | page | memory, ref}` returns the entries (with ids; derived ones read-only) and the Tasks / Calendar roll-ups; `list` without a subject returns open goals and deadlines ahead (`days`). `add` (`subject`, `kind`, `when`, `end`, `approx`, `rel`, `text`), `update` and `remove` (`id`), `set_status` (`id`, `status`); `undo=<run>` puts a change back.
- The assistant's entries stay unconfirmed until you confirm them. It writes only dates stated in the chat or a source, never guessed ones; dated to-dos and appointments go to Tasks.
- Writes run through the usual approvals (auto-review); in Plan mode only `list` runs.

## Settings

None of its own. The chat extractor runs with memory extraction; the page stage runs with the full Organise run.

## Automations

- **Chat extractor**: after a chat turn, the same call that finds memories and entities also lists dated events, changes, deadlines and goals the chat states. Code checks each one (date form, the subject exists, kind, length); the rest are dropped and counted on the run's steps. Entries from a chat that read outside content are marked as from outside content.
- **Organise, "Timeline from pages"** (full runs, nightly): wiki and project pages changed since it last read them (at most 40 a run, newest first) get their stated dates as unconfirmed entries on the page's `## Timeline`. Untrusted pages are read apart and their entries stay untrusted. One Undo per run in Activity.
- A repeat of an entry already there adds nothing.

## Tips & limits

- One entry is one short line (up to 200 characters).
- The extractor keeps at most 5 entries per pass; Organise at most 6 per page per run.
- Turn on the "Timeline" automation family to let an automation read or write timelines.

## See also

- [[Manual/Entities]]: entity pages, facts and History
- [[Manual/Memory]]: memories and their True from / until dates
- [[Manual/Organise]]: the nightly run
- [[Manual/Tasks and calendar]]: dated to-dos and events
