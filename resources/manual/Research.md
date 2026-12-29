---
area: research
title: Research
summary: "Multi-round web (and library) research: clarifying questions, verified findings, scored sources, drafts, proposals, revisions, topic watches, tidy."
---
# Research

Multi-round web (and library) research: clarifying questions, verified findings, scored sources, drafts, proposals, revisions, topic watches, tidy.

## What it is

- One question = one **research** (a research run with its own page). Phases: questions > scan > follow-up questions > rounds (search, read, reflect) > consolidate > outline > write > check > render > proposals > done.
- **Findings**: verified claims, grouped by topic. **Sources**: class (Primary, Academic, Secondary, News, Vendor, Forum, AI slop, Own document, Unknown), score 0-100, include/exclude.
- **Drafts**: report written from stored findings only; new drafts never touch the web.
- **Proposals**: follow-up memories are saved at once (marked as from outside content, like any found memory); named people, organisations, places and other entities go into Entities > New (accepted on their own after 3 days). Skill and automation ideas are only named in the run log. Only an automation that would send results to someone else waits as a card (Proposals tab, Needs you). Follow-up tasks are added at once, with one Undo for the run in Tasks > **Recent changes** ([[Manual/Tasks and calendar]]).
- Each research mirrored to wiki: `Research/<Title>/` with index, `Report.md`, `Findings.md`, `Sources.md`, `Watch log.md`. Your own text outside the generated block is kept.
- Quick lookups are web search, not this ([[Manual/Web search and watch]]).

## Where in the UI

- Research's microscope icon on the right stripe (`/open research`: [[Manual/Reference/Slash commands#/open]]; shortcut `open_research`, unbound). Tabs: New, Topics, Runs.
- New tab: question box, Rounds, Format (Auto, Product, Compare, How-to, Fact-check), Search engine, Endpoint, Model, Output block (spec), **Queue** (add to queue), **Start**, **New (guided)** (wizard).
- Runs: queued and running jobs with live progress on top (only while running), then finished reports; sort (Recent, Oldest, Most sources, A-Z), search, select, delete. Finished card: **Visual** (visual report), **Chat** (follow-up chat, research as context).
- A run that stalls or fails part-way keeps what it found: it is listed as stopped early (not finished, not failed) with "Stopped early: <reason>" on its card, opens like a finished report starting "Stopped early: <reason>. Partial report below.", and the notification says "Research stopped early". With nothing found yet it is saved as failed with the error and notifies "Research failed".
- Topics: your research list, search, filter; click = its page.
- Chat: pick Research (the button beside the persona) or `/research <question>`: the message starts a run; the answer links to it and lists its questions, if it asks any first. In a chat on Auto the agent can start one itself, with Undo.
- `/tour-research`: guided tour.
- Library: archived research on the Archive tab; research documents on Documents only with `research_in_search` on ([[Manual/Documents and library]]).

## What you can do

### Start research

- Type question, optional settings, **Start**. Or wizard `research_project` (`/wizard research`): Question > Report > Review.
- Output spec: preset (Full report, Quick brief, Decision memo, Compare options, How-to checklist, FAQ, Weekly digest, Slide outline; Save as preset, delete own), format, length (Short, Medium, Long, Words… at least 150, no maximum; Let the agent decide may pick any length), audience, tone, language, sections, citations, personal context (Memories, People & things, Preferences), Synthesis = depth, sources (Web, My library, Web + library), clarifying and follow-up questions, source classes to exclude (AI slop by default), Minimum score (30). Format, citations, depth and questions offer the Research defaults' options.
- Depth sets web rounds when none given: quick 2, outline 4, full 6 (a long report more: one per 1,000 target words). The agent stops earlier when the research is complete. Any round count (here, Research more, Dig deeper, Rounds) is capped only by Research rounds (at most) (40).
- Long pages, PDFs and Library documents are read whole, in chunks of about 15,000 characters (one model call each), up to Chunks read per long source (8).

### Clarifying questions

- Round 1: 3-6 questions unless question is specific. Answer, **Skip all**, **Continue**. Unanswered after timeout (default 30 min): defaults used.
- Round 2 after the first scan, per follow-up setting. Automations never get questions.

### Research page

- Header: Topics (back to list, Esc), Save this (pin: keep everything, never tidied), **Watch**, **Open in wiki**, **Add to wiki**, Archive / Restore, **Delete** (the research and its documents).
- **Add to wiki** (**Update wiki** once filed): run of "Wiki: File research". Files key facts, entities and topics from `Research/<Title>/` into topic pages linking back; the index lists them under In the wiki. Report and sources not copied. Re-run files only new findings. Live card here, then popup with Undo this run: [[Manual/Wiki]].
- Tabs: Output, Proposals, Sources, Findings, Drafts, Documents, Revisions.
- Output: Open in editor, Word. Generated docs are read-only (comments allowed); Documents tab > **Edit in wiki** opens the editable `Research/<Title>/Report.md` (your edits survive updates).
- Proposals: accept / edit / reject each, accept all of a type.
- Sources: filter, include/exclude, reclassify, score; Use this source again.
- Findings: by topic; Use this finding again.
- Drafts: tick two > Compare; **New draft** (feedback, spec changes, open comments; no web).
- **Research more…**: Feedback ("the vendor blogs are not reliable…") > review, reversible cleanup, more rounds. Removed sources / dropped findings show reason + Restore. Revisions tab: every change with Undo.

### Runs

- Card menu (also right-click): Open, Copy report, Hide from list, Delete from disk, Cancel research, Remove from queue, Retry, Edit and retry.

### Topic watch

- Research page > **Watch**: How often (Every day, Every Monday, On the 1st of each month), At (time), Send new findings to (Outis (Automations chat), Outis app, Email).
- Creates a research automation. Each run researches again, reports only new findings (new source URL or claim); nothing new = quiet run. Appended to `Watch log.md`.

### Tidy

- Unpinned research older than `research_tidy_after_days` (not running, not waiting, no pending proposals) is condensed: draft becomes "Final — <title>" + "Summary" document; Sources / Findings / Outline / Log docs and old drafts archived (restorable for grace days, then to Trash, `trash_keep_days` applies).
- Research without any draft: archived whole.
- **Tidy** (Topics list; the same Tidy as every list window, one step: Old research) runs it at once. Else daily (Housekeeping, 03:15).

## Agent tools

- Tools ([[Manual/Reference/Tools]]): `trigger_research`, `manage_research`.

### trigger_research

- Starts research. Params mirror the output spec (`topic`, `preset`, `depth`, `sources`, `library_doc_ids`, `max_rounds`, ...): [[Manual/Reference/Tools#trigger_research]].
- From chat default: quick two-round pass; `depth`=full or `max_rounds` for deeper.
- May return clarifying questions first: agent relays them, then `manage_research` `answer`.
- Returns the research link. "Research X" requests go here, not `web_search`.
- Needs Web: with Web off, `trigger_research` and `manage_research` `answer` / `dig` / `revise` are refused; reading, `draft` (no new searching) and the rest still work.

### manage_research

- Read: `list` (`search`), `read` (summary + current draft), `status`, `sources`, `findings` (`search`, `topic`), `proposals`.
- Work: `answer` (`answers` or `skip`), `draft` (rewrite from findings: `feedback`, `spec`, `new_draft`), `dig` (`focus`, `max_rounds`), `revise` (`feedback`, `rounds`, `cleanup`, `new_draft`; reversible).
- Sources: `set_source` (`source_id`, `override` include/exclude/auto, `source_class`).
- Keep: `pin` / `unpin`, `archive` / `unarchive`. `delete` (danger high). All five take `ids` for many (one call, one Undo).
- Export: `export` = the current draft as a file (`format` docx / pdf / md / html / latex, `theme`, `variation`, `dest`, `path`), as `manage_documents` `export`; latex uses the research report themes (title page, contents, bibliography, appendix): [[Manual/Documents and library#Import and export]].

## Settings

- `research_search_provider`, `research_max_tokens`, `research_extraction_timeout_seconds`, `research_planning_timeout_seconds`, `research_query_timeout_seconds`, `research_extraction_concurrency`, `research_stall_timeout_seconds`, `research_rounds_max`, `research_source_chunks_max`, `research_library_items_max`, `research_images_max`, `research_questions`, `research_followup_questions`, `research_questions_timeout_minutes`, `research_tidy_after_days`, `research_default_format`, `research_default_depth`, `research_personal_context`, `research_citation_style`, `research_diagrams`: [[Manual/Reference/Settings#Web & research]]

### Where to set

- Settings > Roles > Research: Research model (`research_model`, `research_endpoint_id`); empty = Utility, then Main.
- Settings > Research & Web > Research: Max report tokens (chat and automation research) (16384), Advanced: Page timeout, Pages at once (3), Stop a research run with no progress after (10 minutes; 0 = never; there is no total time limit, automations are still capped by their run timeout), Research rounds (at most) (40), Chunks read per long source (at most) (8), Library documents per research (at most) (200), Images read per report (at most) (400), planning call timeouts.
- Research defaults: Report format, Depth, Citations, Diagrams, Clarifying / Follow-up questions, Questions timeout, Personal context, Research in document search, Tidy after (7 days; 0 = never). The Research window's Output starts on "Default (<this value>)"; a blank field isn't sent, so these apply. Search engine, Host and Model start on Default (research search, Research role) each time; a pick there: this window only.
- `research_action_planning` (on): planner picks next actions, else plain query list. `research_in_search` (off): research documents in Documents and document search.
- `research_tidy_grace_days` (30): tidied working docs stay archived and restorable this long, then move to the Trash; tidy never hard-deletes.

## Automations

- Housekeeping ([[Manual/Reference/Automations built-ins#housekeeping]]), daily 03:15: option Old research condenses / archives old unpinned research per settings; option Broken research files (admin) removes unreadable research files. Wizard `research_project`: [[Manual/Reference/Wizards#research_project]].
- Scheduled research automations (task type research) and topic watches: [[Manual/Automations and wizards]].
- "Organise: Harvest" (nightly) takes finished reports (with your edits) into memories, entities, wiki pages; untrusted, research unchanged: [[Manual/Organise#What it is]].

## Tips & limits

- Library sources: pick documents in spec or pass `library_doc_ids`.
- Background research from chat: an error, a run stuck over 6 h, or a result that could not be saved posts the reason in its chat; done only once saved.

## See also

- [[Manual/Web search and watch]]: quick search, page and feed watches
- [[Manual/Documents and library]]: reports in the Library and editor
- [[Manual/Wiki]]: `Research/` pages
- [[Manual/Automations and wizards]]: scheduled research
