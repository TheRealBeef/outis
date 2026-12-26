---
area: organise
title: Organise
summary: "Organise (Tidy): cards, clusters and persona lenses re-file, rename, merge, split, link and rewrite chats, documents, notes and wiki pages on their own; each change has its own Undo; a review jury can undo a clearly worse run."
---
# Organise

Organise (Tidy): cards, clusters and persona lenses re-file, rename, merge, split, link and rewrite chats, documents, notes and wiki pages on their own; each change has its own Undo; a review jury can undo a clearly worse run.

## What it is

- One engine behind every Tidy. Fully automatic: every change applies, logged in Running > Activity with Undo. Safety: item must be unchanged since its card, conflicting changes dropped, text changes get code checks + model review ([[Manual/Organise checks]]), then a review jury.
- Steps of one run:
  - Cards: per item a 150-300 word summary, key facts, tags, folder, entities, links, nearest neighbours; rebuilt only when its text changed (Utility model, fact-checked in code). Wiki pages also get it in frontmatter `summary`, except entity pages and the special pages (user page, Rules page, project pages), whose summary is yours.
  - Clusters: items grouped by meaning, links and folder (no model), max 60 per cluster.
  - Whole-collection plan: one line and a folder per cluster. Never applied itself.
  - Per cluster: lenses propose changes for its items only; items belonging elsewhere handed on.
  - Boundary: handed-on items and near-duplicates across clusters (merge, link, move).
  - Apply: structure changes first (move, subfolder, rename, tag, entity link, new entity, archive, trash), then content (merge, split, rewrite, link, create).
  - Folder index: folder notes (`<Folder>/<Folder>.md`) get a generated page list ([[Manual/Wiki structure]]).
  - Review jury: metrics before / after (orphans, broken links, near-duplicates, folder spread, search probe) + sample of changes: keep, report, or undo whole run (only when clearly, seriously worse).
- Changes per area: chats move, rename, tag, archive, trash (never favourite or project chats, nor one used in last 2 days); documents move, subfolder, rename, tag, merge, split, rewrite, link, entity link, new entity (text changes: Markdown / plain text only); daily notes stay untouched; wiki all + split, create (map-of-content page for 2+ related pages).
- New entity: one the item names and is about; one of that name or alias (New inbox too) is linked instead. Lands in Entities > New; none while New is full.
- Items an earlier change touched (a rename relinks pages) are re-read for later changes; changes made pointless (entity no longer named, link already there) refused; your edit meanwhile still skips.
- Untrusted items (outside content: email, web, imports): only link, create, move, entity link; text never rewritten, merged or split; trust kept on writes.
- Harvest (nightly): quiet chats, documents, notes, research reports and mail you sent feed memories, entities, draft skills and wiki pages (wiki pages give people / orgs and links to them), each with back link, trust and own Undo; emptied chats archived. [[Manual/Harvest]]. Then trusted memories fold into their wiki pages: [[Manual/Memory#Fold into pages]].
- Memory re-check (full run): due memories with a review date (Outis setup and lessons from Lookout / System review; `organise_review_days`) go to harvest lenses with related settings, manual sections, newer memories: keep (new date), rewrite or delete, each with Undo (undone rewrite / delete: due after `organise_review_days`). Outside-content memories only listed. A folded memory's date stays with the memory; the page it lands on shows as changed since review ([[Manual/Wiki review]]). Needs Memory & skills.
- Lifting (full run, `knowledge_lifting`, default on; needs Memory & skills): what repeats becomes knowledge, each change with Undo in the run. Repeated turn signals (your Deny, Stop, Regenerate, Edit and resend; failed tool calls) across chats -> a one-line preference the model finds itself (a correction, repeated behaviour, an outcome, what fixed a failure) under `## Preferences` on the Rules page (or a project page's), marked "inferred by Organise lifting"; never a rule by itself: a question card (Needs you) asks before a preference you corrected the AI on in 2+ chats becomes a rule, a rule overridden in 2+ chats becomes a preference, a line set in 2+ projects holds everywhere, or which of two contradicting lines holds; a procedure the agent ran in 2+ chats that no skill covers -> a skill draft (unpublished, audit before use); memories that fit no page for a week, several on one subject -> a new page holding them. A model judges each; code checks the chats it names really carry the repeats. Chats with outside content never feed it.
- Link fixes (any run with the wiki, a folder Tidy within its folder): broken links with one sure page (the page moved, the only page of that name in another folder, or the same name but for case / punctuation) are repointed, as one run with one Undo in Running > Activity. Guesses (a near spelling) stay lint suggestions.
- Consolidation (any run with the wiki, a scoped Tidy within its folder / pages; `organise_consolidate`, on): near-duplicate wiki pages (lint), in groups of at most 6, that the Utility model judges one subject are written as one page by subject. Refused, the pages staying apart, when the new page drops a fact, link, URL, number, date or open task (code check + model check, one retry). Old pages to Trash, their names aliases of the kept one; one Undo each. Trusted pages not edited in the last minutes only; never compacts or removes (that is Restructure, [[Manual/Wiki structure#Restructure]]).
- Page re-look (full or whole-wiki run): stale pages ([[Manual/Wiki#Stale pages]]) plus pages never looked at that have not changed for 30 days, lowest used / shown first, go to local lenses with manual sections and newer pages: keep (marked reviewed today, rhythm kept), rewrite (refresh, code-checked, trust kept), ask (one question in Needs you "Pages to check": is this goal still active, this fact still true? Changing the page answers it; x dismisses; one open at a time, 3 days apart) or archive (`status: archived`; only when the context proves it obsolete, never because it is little used, never your user page or a project page), each with Undo. Outside-content pages only listed: re-check from source (Re-check in chat).

## Where in the UI

- Library > Wiki toolbar > Tidy: whole wiki (button counts rounds).
- Wiki page header wand, or tree right-click a page > Tidy around this page: page + its neighbours and links. Folder right-click > Tidy folder.
- Library > Chats > Tidy (and `/chats sort`): throwaway chats to Trash, then a run over chats.
- Library > Documents > Tidy: junk preview to confirm, then a run.
- Wiki toolbar Import: pages land in `Inbox/<name>/`, then a Tidy of it.
- Lookout on a wiki page: a You can card may offer Tidy around this page.
- Run end: popup with changes (Undo icon each), review verdict, findings, Undo this run, Open in Automations.
- `/tidy` or the agent's `tidy` in a chat: card under messages (round and step while running, then changes with Undo, Stop, Dismiss).
- Library > Chats > Harvest: one chat now ([[Manual/Harvest#Where in the UI]]).
- Running > Activity (and the automation's runs): one line per change with who proposed it and why, persona lenses (ops proposed, calls), findings, review verdict with metric lines; Undo icon per change, Undo this run for all.
- Settings > Library & Wiki > Tidy: the settings below.
- Chat / Library document menu > Tags (spaces or commas; Undo toast; chips on cards and chat rows, filter: [[Manual/Chat and personas]]): Organise's tag sets them too.

## What you can do

### Start a Tidy

- `/tidy [folder]`: [[Manual/Reference/Slash commands#/tidy]]. In a chat its persona leads (`organise_chat_lens`).
- Ask the agent: it calls `organise_wiki` `tidy` only on request.
- One run at a time per account (second start says so). Harvest needs Memory & skills (Admin > Users; else hidden); Tidy does not, but then skips the memory re-check (and a memory's Undo).

### Long runs

- Tidy, Cards and Harvest have no total time limit (a big import can take hours). Progress shows live in Activity and the chat card: round, cluster n/N, card n/N, batch n/N.
- Stopped only when nothing finishes (no model call, card, cluster or batch) for Settings > Library & Wiki > Tidy > Stop a run with no progress after (`organise_stall_timeout_seconds`, 10 min; 0 = never). The run error says so.
- A stopped run (stall, Stop, restart) keeps every applied change with its Undo. Run it again: cards already built, clusters already planned (unchanged items, 7 days), chats / items already harvested and memories already folded are skipped, so it continues where it stopped.
- Big scopes go in batches: cards one by one, the whole-collection plan in batches of clusters, each cluster in chunks; no single giant model call.

### Undo

- One change: Undo icon on its line (Activity, popup, chat card). Its steps go back; the run's Undo skips them later.
- Whole run: Undo this run (popup or Activity). Anything changed again since is left and counted.
- Merged wiki pages go to Trash (restorable), made pages too on Undo; moved items return; renamed items get old name, tags too; new entity unlinked and trashed (kept if you edited, reviewed, linked or related it since); documents back to earlier version. Split: document back first, then its parts to Trash (edited part, or document edited since: kept).

### Batches

- A run works through everything in small batches until all is done or the time limit is reached (`organise_run_limit_seconds`); its summary says what is left for the next run. A page, memory or topic it looked at rests `organise_review_days` unless it changes first; a page's own review rhythm wins. A Tidy of one folder or page looks at all of it. Item moved in last 30 days moves again only in a merge or split.

## Agent tools

- `organise_wiki` `tidy` (`folder`, or `paths` = pages + neighbours): background run, returns run id. Only on user ask. Not for Lookout.
- `save_automation` creates or re-times runs of `organise_tidy` (`builtin` `{"name": "organise_tidy", "area": "wiki", "folder": "..."}`).

## Settings

- Settings > Library & Wiki > Tidy (`organise_*`; agent can't change them):
  - Per step an ordered persona list: `organise_global_personas` (whole-collection plan: Librarian, Researcher, Critic), `organise_local_personas` (changes per cluster: Librarian, Researcher, Writer), `organise_harvest_personas` (harvest: Researcher, Planner, Sysadmin), `organise_jury_personas` (review: Critic, Researcher, Librarian). 1-6 each.
  - Each persona uses its Tidy lens (Settings > Personas > Tidy lens: what it looks for, changes it may propose, what it never does; empty = not a perspective). Shipped lenses: Librarian, Researcher, Critic, Writer, Planner, Sysadmin, Inbox.
  - Lenses run on Utility model, parallel when its host has free slots, else in turn, each seeing items in own order; one Main-model merge call makes the plan (who proposed what is shown; agreement only a hint). One persona = no merge.
  - `organise_chat_lens` (on): a Tidy started in a chat (`/tidy`, `/chats sort`, agent's `tidy`) puts the chat's persona first in every step; off: lists alone.
  - `organise_run_limit_seconds` (7200 s, shown in minutes; 0 = until all is done), `organise_review_days` (90; 0 = not again until changed), `organise_batch_items` (5, Advanced): see [[#Batches]].
  - `organise_run_tokens` (0 = no limit, else 50000-10000000): est. model tokens per run, all its calls together (Tidy, Cards, filing, aliases, timeline, fold, change review). What a run couldn't reach waits for the next.
  - `organise_call_tokens` (60000, 8000-400000; same card, Advanced): largest single call (prompt + reply) inside a run; a bigger batch is skipped with a note in Activity. Lower it for a small-context model.
  - `organise_thinking` (Off; Off / On = the model's own default / Low / Medium / High; same card, Advanced): whether those background calls let the model think first; a level maps to the nearest one the model has. Thinking is slower and adds reply budget per call. Calls you wait on never think.
  - `organise_stall_timeout_seconds` (600 s, shown in minutes; 0 = never, else 60-86400): Tidy / Cards / Harvest run with no progress this long is stopped ([[#Long runs]]).
  - `organise_harvest_email` (on; Harvest emails you sent): nightly Harvest reads your sent mail ([[Manual/Harvest#Email]]).
  - `organise_hunk_review` (on), `organise_hunk_review_tokens` (100000): change review ([[Manual/Organise checks#Settings]]).
- Settings > Memory & Skills > Knowledge library (agent can't change them): `knowledge_lifting` (on): the full run's lifting.
- `archive_trash_days` (Settings > Library & Wiki > Trash; default 14, 0 = off, max 3650; not the agent's): archived chat (by you or Harvest) unchanged this long goes to Trash (Restore returns it archived). Never favourite, project or automation chats; edit or new message restarts the clock.

## Automations

- `organise_tidy` "Organise: Tidy": Sundays, in the overnight queue, all four areas; every Tidy button runs it too.
- `organise_cards` "Organise: Cards": nightly in the overnight queue, cards of changed items + wiki summaries (one Undo).
- `organise_harvest` "Organise: Harvest": nightly in the overnight queue (after Cards), harvest of chats, documents, notes, research, wiki pages, email (each write its own Undo).
- `housekeeping` "Housekeeping", option Archived chats and uploads: daily 03:15, no model; applies `archive_trash_days` and workspace upload cleanup ([[Manual/Workspace#Clean up]]), each item its own Undo in Activity. Nothing due = no run row.
- `housekeeping` option Unused uploads (admin): deletes files in the app's upload folder (email attachments, note / document images, Library imports, Gallery copies) older than 30 days that nothing names (chats, documents, Gallery, notes, wiki pages, automations, research, scheduled email, settings, personas; a read error stops the run, nothing deleted); no Undo. A stored option list saved before this option existed runs it too (its default); after the next save of the form your choice sticks. Chat attachments are in the workspace ([[Manual/Workspace]]), not here.
- All four: [[Manual/Reference/Automations built-ins]].
- Review that reports or undoes a run notifies (Settings > Notifications > Automation failures).

## Tips & limits

- Page Tidy: max 24 items (page + neighbours); max 20 named items per start.
- Run stops after 60 minutes (or Stop); everything applied keeps its Undo, even mid-write.

## See also

- [[Manual/Wiki]]: pages, history, bulk edit
- [[Manual/Wiki structure]]: folders, folder notes
- [[Manual/Chat and personas]]: personas and their Tidy lens
- [[Manual/Automations and wizards]]: runs, Activity, Undo
- [[Manual/Memory]]: what the harvest saves as memories
