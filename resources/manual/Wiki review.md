---
area: wiki-review
title: Wiki review
summary: "Reviewing the wiki: each page's review fields (reviewed, rhythm, due, needs more, to-dos), unconfirmed claims {?...?}, the review queue, the Review… dialog, and review slices: a chat of its own reviews a folder, tag, map, entity, project, search or picked pages, you press Start, then it walks the pages with you to check the facts; a correction is offered across the wiki; move a section, the area's expects."
---
# Wiki review

Reviewing the wiki: each page's review fields (reviewed, rhythm, due, needs more, to-dos), unconfirmed claims {?...?}, the review queue, the Review… dialog, and review slices: a chat of its own reviews a folder, tag, map, entity, project, search or picked pages, you press Start, then it walks the pages with you to check the facts; a correction is offered across the wiki; move a section, the area's expects.

## What it is

- **Review fields** live in the page's own frontmatter, so they move with the page (rename, move, export):
  - `reviewed: 2026-11-08`: the last full review, in your date (Automations time zone, else the server's), like daily notes.
  - `review_every: week | month | year | never`: how often it needs one. The assistant picks it by how fast the subject changes; you can change it. None = after the days set in Settings > Library & Wiki > Tidy (Days until an item is reviewed again, 90).
  - `review: needs_more` (+ `review_note`: what is missing) or `review: in_review`.
  - `todo:` a short list of what the page still needs. A done item is removed; page history keeps it.
- **Due** = `reviewed` + `review_every`, worked out when shown, never stored. A page never reviewed is not due, it is "not reviewed". The old `review_by` field is retired: a page that only has it counts as not reviewed.
- **Changed since review**: when a review is saved the app notes the page text's fingerprint (`reviewed_hash`, hidden). A page whose text later moved on by 3 or more lines (added or removed, blank lines ignored; `VAULT_REVIEW_CHANGED_LINES`) shows as changed. Small fixes don't. The old text is found in page history by that fingerprint; not found = changed.
- **Unconfirmed claims**: something the assistant inferred rather than was told (by you, a source or a tool result) sits in the page text wrapped as `{?claim?}`, e.g. `Storm is {?part of the Skyrim pack?}`. The mark stays with the claim it qualifies (it moves, merges and exports with the text) and reads fine in Obsidian. The editor and reading view draw it with a dashed underline and a small "unconfirmed" label (cursor on the line: the raw marks). The assistant never builds on one (filing, linking, more claims) without asking; rewrites, merges and the nightly passes keep the marks until you confirm or correct the claim.
- **The queue**: unconfirmed claims first, then not reviewed, due, changed since review, needs more, open to-dos. Built from the pages each time, no separate list to keep in step.
- **A review slice** is a project: "Review this…" on a folder, a tag, a map of contents, an entity, a project, a search or pages you picked makes the project "Review: <slice>" and starts a chat in it that does the review ([[Manual/Project progress]]). The slice is saved on the project. Several slices can run at once, one project each; the same slice again opens its project.
- **Due pages** slice: the due pages of an area. When the agent opens the slice, the app re-reads each due page's `source_url` (public pages only, through the page reader; not for untrusted pages or a chat without web reading) and says per source: unchanged, changed since the last review, or no fingerprint yet, with a short excerpt. Marking the page stores the source's fingerprint (`source_hash`). Pages without a source: the agent asks you.

## Where in the UI

- Library > Wiki toolbar > **Review…** (the same dialog as Memory, Entities, Skills and the Rules page): on top "N pages: x not reviewed, y due, z changed since review", unconfirmed claims and review to-dos, with the reviews at work as links.
  - How: **Walk through** (a review slice, below) or **Restructure proposal** ([[Manual/Wiki structure#Restructure]], the whole wiki).
  - Which pages (walk): Due for review (count), In folder (each folder with its share reviewed and due pages), With tag, Pages a search finds. Start review.
  - The agent checks each page's Timeline too (missing dated events, goals met or missed, stale deadlines); what it adds stays unconfirmed until you confirm it in the walk.
- Library > Wiki > Select pages (or Select all matching) > Review picked.
- Wiki tree right-click on a folder: Review this folder. On a page: Review this page (a map: Review this map's pages).
- Property card: Reviewed / Not reviewed, rhythm (pick week / month / year / never), due date, needs more and its note, the to-do list (tick = done and removed, Remove, Add a to-do); saved like any property, Undo in page history. Review this… (a map: its pages; an entity: pages about it; a project page: the project's pages). A map with `expects` shows them.
- Tree and search rows: "review due"; card head "review due since <date>".

## What you can do

### Run a review

1. Start it (above). The project opens on **Work**.
2. The agent scopes: it reads the slice pack (the slice's pages with summary, outline, review fields, to-dos and unconfirmed claims, and related pages outside the slice: links in and out, shared entities or names, top search matches), searches the wiki itself, and may start read-only **helpers**. It reads the pages for facts too and stores each page's **checks**: its unconfirmed claims first, then claims it doubts, contradictions between pages, gaps, and placement doubts (a page filed under a subject it doesn't belong to, e.g. one project's page inside another project's folder). They only read: any write is refused by the app, not just by instruction. Then it asks one round of questions about what it can't place (unclear pages, names, overlapping areas); **Send answers** or **Skip all**. No plan before that round.
3. The agent shows its **plan**: topic, goal, must contain, must not contain (and where it goes instead), the structure now and what it should be, open questions. Work shows it with **Start** and **Change**. Talk it over in the chat as long as you like; nothing changes before Start. Start waits while the agent revises after a change or your answers, and while a follow-up question round is open.
4. After Start, the agent **walks the pages with you** in the project's **Review** tab (the **Review tab** button on Work; phone: the same tab). Pages with unconfirmed claims or open checks come first. The current page (claims marked) shows beside its questions (phone: page first, questions under it). The agent asks that page's questions a few at a time (in that slot, or the chat): answer, correct it, or add what you know that isn't written down. Quick questions about several pages (same kind of check, yes / no confirmations) can come together on one card, up to 10, each naming its page; merges, deletions and moves get their own card. Each answer goes to its own page; a question you skip leaves that page to come back to. **Next** with a question still open does the same: the page is not counted as checked, and at the end the Review tab and Needs you list what is left, to answer or **Leave as it is** (the page stays unchecked). Tell the agent to finish up and it skips the rest. It edits the page as you go (confirm unwraps a claim, correct replaces it), then marks the page reviewed and moves on; a helper's mark never moves your walk. **Next** (the page is right), **Skip** (leave it unchecked), **Back**, a page from All pages; to hold everything use the run's **Pause** (no separate walk pause). The agent waits while you think and wakes on your answer or button. A walk picks up where it was.
   - **Same fix elsewhere?** A correction makes the agent look across the whole wiki (not only the slice) for pages that repeat or build on the old claim: pages that mention it, link to or from the page, share its people or things, or were written in the same chat. It judges each one, since the old statement can still be true for another project or topic, and shows one card: each page with the change (old struck through, new below), ticked where it thinks the fix holds. Untick or tick, then **Apply ticked** (one change, Undo in Activity) or **Dismiss**.
5. Helpers can take a section each, and change only the pages of their part: move pages and sections in or out of the slice, decide where duplicated information belongs, fill gaps from your answers, fix links and the map, and mark each slice page reviewed with its rhythm, to-dos and state. Pages outside the slice they change are only touched (history), never marked reviewed. Every change is undoable in Activity or page history.
6. Close: the agent saves the area's `expects` (its "must contain" list) on its map of contents and reports what is reviewed, what still needs more and the open to-dos. Nightly passes and later reviews read `expects`.

### Move a section

- The assistant moves a `## heading` section (subsections included) or a line range to another page, optionally under a heading there. Links to `[[Page#Heading]]` follow to the new page. One change, one Undo.

## Agent tools

- `manage_review` (offered in a review project's chats; elsewhere on request): `queue` (folder, else the project's slice, else the whole wiki), `pack` (the slice pack), `mark` (page reviewed today: `every`, `todo`, `state` + `note`; `paths` for several; the walk's current page moves the walk on), `move_section` (`path`, `heading` or `lines`, `to`, `to_heading`; `undo=<run>`), `close` (`expects` onto the map).
  - Any chat: `confirm` (`path`, `claim` = its text or number, optional reworded `to`: unwraps it), `correct` (`path`, `claim` (a marked claim or one exact passage), `to` = the right statement; lists the pages that may repeat it).
  - Lookout System review issues (`issues`, `clear_issues`, `restore_issues`): [[Manual/System review#Clear an issue]].
  - A review project's chats: `checks` (`pages: [{path, checks: [{kind unconfirmed | doubt | contradiction | gap | placement, claim, question, options}], done}]`), `walk` (`go`: start, next, skip (the current page, or `paths`; `["rest"]` = every page not reviewed yet), back, goto + `path`, view, ask + `paths`: one card for several pages' checks, at most 10 questions), `ripple` (`claim`, `to`, `why`, `edits: [{path, before, after, apply, reason}]`: the card you confirm), `ripple_apply` (`id`; `paths` for some rows; `undo=<run>`).
- `write_wiki`: a claim it inferred goes in `{?claim?}`; `rewrite` / `consolidate` refuse a text that drops a mark.
- `set_props` can set `todo`, `review_every`, `review`, `review_note`, `expects` too; `reviewed_hash` is the app's.
- `propose_plan` in a review project carries `slice={topic, goal, must, must_not: [{what, where}], now, should, gaps}` with the changes; `delegate_task` before Start = a read-only helper, after it `part` = the helper's folders / pages. `manage_review guide`: how to run this review.

## Settings

None.

## Automations

None: a review runs in its own chat ([[Manual/Project progress]]); the nightly page re-look ([[Manual/Organise#What it is]]) marks the pages it keeps reviewed.

## Tips & limits

- Up to 200 pages per slice; the pack details the first 60 and lists the rest by name.
- Up to 20 checks per page, 10 questions on one card, 40 pages per correction card, the 20 newest cards kept per review.
- Outside a review project a correction still lists the other pages; the assistant asks before it edits them.
- A rhythm of `never` keeps a reviewed page out of the due list for good.
- Internal folders (Memory, Entities, Profile except your page and project pages, Manual, ...) are not reviewed.

## See also

- [[Manual/Wiki structure]]: what goes where, maps of contents, Restructure
- [[Manual/Wiki]]: pages, property card, history
- [[Manual/Projects]]: projects and their chats
