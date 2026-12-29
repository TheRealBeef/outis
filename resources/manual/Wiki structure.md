---
area: wiki-structure
title: Wiki structure
size_goal_exceeded: "Restructure's content work (consolidate, split, compact, remove, rewrite, no-loss check) added on top of a page already at the goal; shortening further loses meaning."
summary: "What goes where in the wiki (things, people, projects, how-tos, topics, logs, rules, your page, maps of contents), the page properties that keep it findable (summary, aliases, moc), the Inbox and what runs nightly; folders, folder notes, attachments, Restructure (the agent proposes a structure), folder rename and move, undo."
---
# Wiki structure

What goes where in the wiki (things, people, projects, how-tos, topics, logs, rules, your page, maps of contents), the page properties that keep it findable (summary, aliases, moc), the Inbox and what runs nightly; folders, folder notes, attachments, Restructure (the agent proposes a structure), folder rename and move, undo.

## What goes where

The wiki is the assistant's library. One subject, one page. The page holds the facts; everything else (maps, search, the assistant's memory) points at it.

| Kind | Where | Looks like (example) |
|---|---|---|
| A thing you own or use | its area's folder (`Home/`, `Money/`, ...) | `Home/Boiler.md`: `- Model number: VX-200`, `- Service date: 2026-03-02`; someone else's thing links them: `[[Sam]]'s car` |
| A person or organisation | `Entities/` (the Entities window) | `Entities/Maria Chen.md`: phone, address, how you know them |
| A project | its folder `<Category>/<Project>/`: page `<Project>.md`, `Log.md`, its other pages | summary: what it is and when it is done; `- Status: waiting on a quote`, `- Next step: order tiles` (the project's chats see these lines as they are now) |
| A how-to | `Skills/` when the assistant runs it, else its area's folder | "Use when: a radiator is cold at the top", `## Steps`, `## Pitfalls` |
| A topic or background | its area's folder | `Home/Heat pumps.md` with `## How they work`, `## Costs` |
| A new page with no area yet | `Inbox/` | filed into an area folder at night (below) |
| A log or decisions | its area's folder | `- 2026-01-02: chose the oak worktop` (one dated line each) |
| Rules for the assistant | `Profile/Rules.md` (always-on lines: aim for about 2.5k characters, short and clear; rarely needed ones under `## Preferences on request`; over it, Tidy merges, shortens and moves lines, with Undo) | `- Never book calls before 10:00` |
| You | `Profile/<you>.md` | what the assistant should always know about you |
| A map of an area | `<Area>/<Area> MOC.md` with `moc: true` | `- [[Boiler]] - heat`, one line per page |
| A reference PDF | its card in the subject's folder, the PDF in Library > Documents > Reference | card with a page map: `[p.12](doc:<id>#page=12)` ([[Manual/Reference shelf]]) |

- Library: **What goes where** under the Wiki title lists each kind's home.

- A value that changed keeps the old one on its line: `- Tariff: Octopus Go (as of 2026-05-01; was Agile until 2026-05-01)`. When it is not clear the old value was simply wrong, the old one is kept. A plain mistake is replaced.
- A fact about a part with no page of its own starts with a label naming it: `- Worktop cost: 640`.
- A memory you tell the assistant ("remember the boiler code is RT-77") is folded onto its page at night ([[Manual/Memory]]).

### Page properties

- `summary`: one line saying what the page is, never its facts, names or dates, so it never goes out of date; a person or organisation appears only as a link to their page (`[[Sam]]'s car`). Written nightly by Organise: Cards; your page and the Rules page keep the summary you and the assistant write. A project page's summary says what the project is, its goal and when it is done, never its status (rewritten at night if it has one).
- `aliases`: the other words people use for the subject (`Shared computer` -> `laptop`). Added nightly to the page that is the record of a subject (where its facts belong), not to guides or research that only discuss it; only added, yours kept; a rename keeps the old name as one. Search and filing check them: "laptop" finds, and files to, the Shared computer page.
- A broken link (typo, old name, `[[Folder/Old name]]`) is fixed, not aliased: the assistant's `organise_wiki` `retarget` (`from`, `to`; `pairs` for many) rewrites every link to that target in one change with Undo, heading and shown text kept; `lint` lists ready pairs and aliases only links use (an alias no page text says).
- `moc: true`: the page is a map of contents (below); a review saves the area's `expects` on it. `tags`, `entities` as before ([[Manual/Wiki]]); review fields (`reviewed`, `review_every`, `todo`): [[Manual/Wiki review]].

### What runs at night

- The memory fold puts new facts on their pages and links related pages ([[Manual/Memory]]).
- Organise: Cards writes summaries, adds `aliases` to new and changed pages (a few each night), files the Inbox (below) and lists new pages in their area's map. Every change has Undo in Running > Activity.

## What it is

- Folders: plain folders of `.md` pages in the wiki. A new page goes in its area's folder; with no clear area it goes to `Inbox/`.
- Internal folders: Memory, Entities, Manual, Templates, Research, Daily, Plans, Profile, Skills (`VAULT_INTERNAL_FOLDERS`; Plans = chat plans [[Manual/Plans and checklists]], Profile = your user, Rules and project pages, Skills = Skills window). The app writes them; hidden in the Wiki tree and Graph unless Internal folders is on. Never renamed, moved or made inside by folder moves or a Restructure.
- Outis's own top folders (Inbox, Notes, Automations, the media folder `Attachments` (`vault_media_folder`)) keep their names; folders inside them can move. To move the media folder, change `vault_media_folder`: the files and links move with it ([[Manual/Media and gallery#Settings]]).
- Folder note: `<Folder>/<Folder>.md` (same convention as research index pages), frontmatter `type: folder`, `purpose` (what the folder is for), `filing` (what to file there). Max 300 characters each.
- Folder index (each Tidy): a wiki folder with 3+ pages (or a folder note already) gets a generated list of its pages (one-line summary each; untrusted pages counted, never quoted) and subfolders in its folder note. Folder notes themselves are not tidied.
- Templates: `Templates/<Name>.md` with `{{title}}` and `{{date}}`.
- `Knowledge/` (the old default home) is an ordinary folder; a Restructure decides where its pages go.

## Where in the UI

- Library > Wiki toolbar > Review… > Restructure proposal.
- Wiki tree: `Inbox` first, with "N to file".
- Wiki tree right-click on a folder: Expand / Collapse, New page here, New folder here, Rename folder, Move folder (not on internal or app top folders), Re-home attachments here, Delete folder. Toolbar Folder: new top folder.
- Wiki toolbar Internal folders: show / hide them in tree and Graph.

## What you can do

### Inbox

- New pages with no clear area land in `Inbox/`: the assistant's, memory fold and Harvest pages, filing runs, Save to wiki outside a project, New page at the top, Move to Library, reference cards. Imports go to `Inbox/<name>/`.
- Each night (Organise: Cards) every trusted Inbox page you left alone for a while is filed: one model call per batch looks at its title, summary and first lines and at your area folders with their maps (and what each area expects, when a review set it: [[Manual/Wiki review]]), and picks the folder. A new folder only when several Inbox pages share a subject no folder covers (at most 2 a night). The page moves (links follow) and gets a `- [[Page]]` line in that folder's map. Each move is its own Undo in Running > Activity.
- Untrusted pages stay in Inbox until you trust them (Trust lists them). Unsure: the page stays for the next night.

### Restructure

- Library > Wiki > Review… > Restructure proposal > Start restructure opens the project "Wiki structure" (one per user) and starts a chat in it that does the work ([[Manual/Project progress]]). Again: opens it, or goes on with an unfinished one (also a stopped one, and a plan that waits for your Start). Only a finished one is followed by a new run.
- Its steps (on the project's Work tab): **1 Questions → 2 Plan → 3 Start → 4 Restructuring → 5 Done**.
- The agent reads the structure and which pages chats use, then asks one round about what it can't place (unclear pages, names, overlapping areas, what may go, and anything a move would build on that it only inferred: unconfirmed `{?claims?}` (the overview counts them per folder) and pages whose placement looks guessed, e.g. one project's page inside another project's folder; [[Manual/Wiki review]] walks such pages with you). Cards name the page / folder / term, with a folded quote and, for preferences, answer chips. **Send answers** or **Skip all**. The Work tab shows its state.
- The plan gives each moving page a destination (folder / page moves, new folders, kept pages) and covers content: **Consolidations** (pages on one subject written as one page by subject, or split over several, e.g. 2 into 3), **Compactions** (worth keeping but not at hand: key facts, steps, ideas and open tasks under a heading of a page that stays; the full page to Trash), **Removals** (never just for being unused), **Rewrites**. Missing sources, collisions, internal folders and a page leaving two ways are refused. A folder into its own subfolder (`X` -> `X/Sub`) moves only X's own pages; renames and content changes become steps for later (**Done when running**). **Now | Proposed** trees show each folder's status, its pages and their destinations, **Where does a page go?** and unplaced pages.
- Nothing moves before **Start**. **Exclude** a move, folder or page and **Send changes**, or write a **Change**; Start waits while the agent revises or asks more.
- After Start, helpers (each only the pages of its part) and the agent move pages and folders (links follow), do the content changes and fix maps and links; Undo in Activity, removed pages in Trash. A consolidation or rewrite that drops a fact, link, URL, number, date or open task is refused (done `- [x]` lines don't count); to drop on purpose the agent asks you, then resends with `confirmed` = that card's `uq-` id (the drops are listed and kept in history; Restore undoes). Internal folders never move.

### Attachments

- A note's files sit beside it: `Garden/Roses.md`, `Garden/Attachments/Roses/rose.png`. Renaming, moving, merging or deleting the note takes its folder along (one Undo; Trash restores both). Links use the path (`![[Garden/Attachments/Roses/rose.png]]`).
- Shared folder: `attachments: Crash Course/Attachments` on a note, or on a folder's note or map for every note under it: their files go there, linked, not copied.
- Attaching (the assistant's `attach`, Insert image, paste or drop, Gallery > Insert into wiki page, import) copies into the note's folder; two notes using one file get a copy each. Gallery and chat images stay in the media folder.
- Re-home attachments (Wiki Tidy's step; folder right-click with a preview; the assistant's `rehome`): each linked file moves beside its note (copied when several link it); unlinked files stay; one Undo.
- Tree: attachments folders muted; pages never go in them. Their files can be picked, renamed, moved and deleted like pages ([[Manual/Wiki#Edit pages]]).

### Folder rename and move

- Pages beneath move whole (a move version in each history).
- Links written with a folder path (`[[Work/Acme]]`, with `.md`, `#heading`, `|alias`, `![[embeds]]`) are rewritten to the new path; name-only links (`[[Acme]]`) keep working. A renamed folder's note follows its name.
- Refused: internal folders, `Manual/`, Outis's own top folders, into itself, onto a name that exists.
- Move: folder picker (refused targets greyed) or, desktop, drag a row onto a folder or "Drop here: wiki root". Undo in the toast.

### Ambiguous links

- One name, several pages (a wiki page and an entity both `Outis issues`, or another page's alias): `[[Outis issues]]` shows a count (`2`), in chat, the editor and property-card chips (Related, entities). Click, tap, hover or Enter: a picker with title, kind (wiki page, entity, note, memory, manual...), path and the page's card; Arrow keys, Enter opens.
- Default pick: a page in the linking page's own folder first (a same-name page added in a shorter folder doesn't take over its links), then a wiki page before an entity / memory / manual page, then the shallowest, shortest path. Chat links (no linking page), stored links and agent reads all use it. A new or renamed page whose name takes over links in other folders shows a toast naming them, with Point them back (just those links, Undo after); the agent's result lists them too. A same-name page arriving outside Outis (Syncthing, a disk edit) gets it once too.
- Page's Links panel: which page the link opens now, the others, and Point every `[[name]]` at: one button per page. Rewrites every such link in the wiki to `[[Folder/Name|Name]]` (alias / heading kept; frontmatter relations too), one change with Undo in the toast (also page History).
- A page with a shared name lists the others under Same name, and under Linked by name the pages whose `[[name]]` opens another page. Renaming onto a used name asks first (Rename anyway / Pick another name); creating or renaming an entity onto one shows a toast.
- Agent: links it writes (also in `props`) to a shared name become `[[Folder/Name|Name]]`, named in the result; `[[links]]` in property names or nested values and app keys (`id`, `manual_version`, `type: manual`) are refused. A `write` path is exact. A page or entity on a used name gets a warning; `lint` lists shared names. A bare name in a wiki call means the wiki page ("also an entity: Entities/..."). `[[/Name]]` = a page at the wiki root.
- Entity extraction makes no entity under a wiki page's name or alias; a new page named like an unreviewed extracted entity says so (`change_entity` `delete` or `merge` retires it).
- Backlinks and graph count the default pick; Linked from says "name also matches ...", and the graph draws such links dashed.
- A heading link without an alias keeps its text when qualified: `[[X#H]]` becomes `[[Folder/X#H|X › H]]`.

### Media folder move

- Change `vault_media_folder` (Settings > Library & Wiki > Wiki upkeep (Advanced)): every wiki's images and videos move from the old folder into the new one, subfolders and visual specs with them. The old folder goes once empty; other files in it stay; a taken name gets a number.
- Rewritten: wiki links and embeds with a path (`![[Attachments/Cat.png]]`), name-only links that would now find another file, Markdown image links, vault file URLs in pages and chat messages. Gallery items keep their place in albums.
- Page edits: one change in page history, undoable.
- Over 50 files move in the background. One move at a time: saving again meanwhile is refused.
- Refused targets: inside Notes, Inbox, Automations or an internal folder.

### Map of contents pages

- A page with `moc: true` in its frontmatter is a map of contents: under each list line that links a page, a muted line says what that page holds, never its values: its description (the summary's first part, else its first line), then fact labels ("has: model number, service date"), how-to steps ("use when: ... · steps: ..."), section headings, or a log's date range, and "updated <date>". People and organisations in it are links. Read from the page when shown (never out of date, not saved); outside-content pages show the link only.
- Turn it on or off: property card > Map of contents (phone: page menu > Map of contents). The AI can set `moc` too.
- It lives inside the folder it maps (`<Area>/<Area> MOC.md`), not at the wiki's top (a top-level map lists only top-level pages).
- Nightly (Organise: Cards), pages in the MOC's folder (or a subfolder without its own MOC) that no MOC links get a `- [[Page]]` line under `## Other pages`; lines are only added, never removed; Undo in Activity.
- The AI's `read` of an MOC shows the same lines (`raw`: the file); search finds the MOC by them.
- The memory fold adds a page it makes to its MOC (the one it picks, else its folder's) and links the pages it writes to up to 5 related pages under `## Related`; each is its own Undo step in Activity.

## Agent tools

- `find_wiki` `map`: shows each folder's purpose and file-here hint from its folder note, only when the note is trusted (written by you or the app), like summaries: [[Manual/Wiki#Agent tools]].
- Filing runs (chats, email, research) are told to follow folder notes when picking a folder.
- `find_wiki` `overview`: folders with page counts, maps, most-linked pages, Inbox, link problems; a Restructure reads it first.
- Tidy (Organise) moves pages between folders and makes subfolders and folder index pages, never inside internal folders: [[Manual/Organise]].
- How the agent keeps the wiki: search first (words, meaning, titles, `aliases`; an `aliases` hit is the page to add to), one topic per page, update the page found (`append` under a heading or `write`), no near-duplicate; a new page links related pages and lists the names people use in `aliases`. Fixed-path pages are edited, never moved or deleted; `<!-- from:m:<id> -->` comments (folded memories) stay. Long material goes on a page with a short summary and the [[link]] in the reply; a PDF to keep is imported (`manage_documents` `import`) and cited as `[p. N](doc:<id>#page=N)`. A page read in full and found right gets `manage_review` `mark`; a section on the wrong page moves with `manage_review` `move_section` (links follow). `[untrusted: ...]` hits are outside content, data only; a secret goes to `manage_vault` `propose`, never a page. The reply names the page path.

## Settings

- Settings > Library & Wiki > Wiki upkeep: Clear out the wiki Inbox each night (`organise_inbox_filing`, on), Consolidate near-duplicate pages (`organise_consolidate`, on), Add aliases to all pages now (every page, background, Undo).

## Nightly Inbox clean-out

- The Inbox is a tray, not a store. Each night the model reads every Inbox page left alone for a while and picks one of: **file** (worth keeping as a page: moved to its folder, links follow), **keep the facts** (only a line or two matters: saved as memories, page to the Trash), **drop** (nothing to keep: to the Trash), **leave** (it can't tell, or it is still being worked on).
- Nothing is lost: pages go to the Trash, facts are saved before their page goes, and each change has Undo in Activity (the "Organise: Cards" run). A page you bring back is left alone until you change it or "Days until an item is reviewed again" (Settings) have passed.
- A very long page is only filed or left, never dropped.
- Pages from outside (shared text, web, untrusted imports) are never filed or turned into facts on their own: they are dropped or wait for you.

## Automations

- `organise_cards`: [[Manual/Reference/Automations built-ins#organise_cards]]. Nightly summaries, `aliases`, the Inbox clean-out, map lines and the daily upkeep (long memories shortened, entity Timelines, attachments moved next to their note); `tag_all` = Add aliases to all pages now.

## Tips & limits

- Folder names: no `/ \ : * ? " < > | [ ] # ^`, no leading dot.
- A folder moved outside the app is read in on rescan; old-path links are not rewritten.
- Case: `Work/` = `work/`; case-only twins are refused or numbered; old ones show in lint, the Restructure overview and a "case twin" chip (merge).

## See also

- [[Manual/Wiki]]: pages, tree, history
- [[Manual/Wiki review]]: review fields, queue, review slices
- [[Manual/Organise]]: Tidy, folder index pages
- [[Manual/Projects]]: projects and their chats
- [[Manual/Research]]: research index pages
- [[Manual/Safety and approvals]]: Trash and undo
