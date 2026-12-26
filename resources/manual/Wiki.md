---
area: wiki
title: Wiki
size_goal_exceeded: "query tables, side page, mind map and draw pad (2026-11-27) joined a page already at the goal; the editor's tools read best on one page."
summary: "Wiki: Obsidian-style markdown pages linked with [[ ]], the agent's long-term knowledge base; editor, history, graph, daily notes, filing chats/email, tidy, bulk edit, import/export, Gallery images."
---
# Wiki

Wiki: Obsidian-style markdown pages linked with [[ ]], the agent's long-term knowledge base; editor, history, graph, daily notes, filing chats/email, tidy, bulk edit, import/export, Gallery images.

## What it is

- What goes where (also in the Wiki tab), and `aliases`: [[Manual/Wiki structure#What goes where]].
- One vault folder per user: plain `.md` files, YAML frontmatter, Obsidian-compatible. Location: `OUTIS_VAULT_DIR`, default `<data dir>/vault`: [[Manual/Reference/Env vars#Data directories and paths]].
- Topics, things, decisions, procedures to read (one the AI runs is a skill), references, filed chats. New pages about a project go in its folder `<Category>/<Project>/`; others in their area's folder by the nearest subject page, else `Inbox/` (filed nightly). "Remember X": one line -> memory, folded into its page later; more than one line, or the page already being worked on -> an edit of that page ([[Manual/Memory#What it is]]). People and orgs: hidden `Entities/` pages only the entity tools (`change_entity`, `entity_facts`, `link_entities`) write.
- Special pages, known by where they live: your user page `Profile/<your name>.md` (its summary is "About the user") and the Rules page `Profile/Rules.md` (standing rules, always on) in the hidden `Profile/` folder, and one page per project, the own page of its folder `<Category>/<Project>/<Project>.md` (sections Goals, Rules, Preferences, Notes, Related; `Log.md` beside it; made with the project, follows a rename or category change): [[Manual/Memory#Always on: Rules page and user page]]. No frontmatter field marks them.
- Internal knowledge; deliverables: Documents ([[Manual/Documents and library]]).
- Also holds memories (`Memory/`: [[Manual/Memory]]), entity pages (`Entities/`: [[Manual/Entities]]), skills (`Skills/`, hidden: one page per skill, edited, reviewed and trusted in the Skills window: [[Manual/Integrations and skills]]), chat plan files (`Plans/`, hidden, out of wiki search and Tidy: [[Manual/Plans and checklists]]), plus `Research/`, `Daily/`, `Templates/`, `Inbox/`, `Attachments/`, `Documents/`, `Reviews/`, `Manual/`.

## Where in the UI

- Library > Wiki tab (default): search (any word order, close meaning), **All pages** / **Starred**, **Any tag** (tag picker with its own search; with a tag picked: rename or merge it), **Select**, **Review…** ([[Manual/Wiki review]]), **Tidy** (below), **…**: Sort pages, Internal folders, What goes where, File chats, Export, Rescan. **New page** (into `Inbox/`); its arrow: From template, Today's note, Canvas, Folder, Import.
- **Tidy** (`wiki_tidy`): Organise pages, Update timelines ([[Manual/Timeline]]), Re-home attachments; Undo per change in Activity; arrow: one step.
- Library > **Open items** ([[Manual/Open items]]): what Outis asks about your pages, then the tasks and questions written in them. Library > **Formats** ([[Manual/Formats]]): writing guides.
- Tree, each folder's map of contents first; search, tag or **New** list pages flat. Untrusted pages marked. Internal folders ([[Manual/Wiki structure]]) hidden unless toggled on.
- Library > Graph: link graph.
- `[[Page]]` in chat answers opens it; one name, several pages: picker ([[Manual/Wiki structure#Ambiguous links]]).
- Changed by a background job since your last look: **New** / **Changed** in the tree, count on the Library row; opening the page tints those lines and clears it. **Mark all seen** (Undo).

## What you can do

### Edit pages

- Click a page: live-preview markdown editor (bullets, checkboxes; raw on cursor line), autosaves.
- `[[` completes pages, aliases, headings (`[[Page#`), entities, documents (`doc:`; `[label](doc:<id>#page=N)` opens a reference PDF at a page: [[Manual/Reference shelf]]); `[[#Heading]]` jumps within the page. `#` completes tags. `![[...]]` embeds pages, sections, images (3 deep).
- `[[x.pdf]]` / `![[x.csv]]` name a file: media / PDFs open in the browser, others a card (table, text, track, archive). Attach pdf, office, csv, gpx, zip: paste, drop, More > Attach file.
- Property card: frontmatter (tags, entities, dates, related, sources); badge = the page's role from its path (user page, rules, project, skill, entity, plan, map, note). Edit properties: table; Source: raw YAML. `summary` is internal (Tidy rewrites it): shown only on entity and special pages; link previews show the first lines. Folded memories (N): what the page absorbed, each: Delete (Undo) or Forget; deleting the page names them.
- **Tell or ask** under the card: properties and small text fixes in words (Undo).
- **Review and rewrite with the agent** (More, or Open a full chat): a chat on this page (not in Chats). It asks, then proposes a rewrite as a diff card: auto-review applies it (Undo, Put it back) or it waits: Apply / Edit / Discard.
- Header (name over path; name = rename): Outline, Read, Links (panel with local graph); tabs Page, History, Timeline; **More**: Insert image or video, Move to folder, Tidy around this page, Delete page (Trash, Undo). Links panel: beside the text in a wide window; narrower: over the text (closed by default), backlinks under the page as Linked mentions.
- Right-click in text: Insert wiki link, Insert image or video.
- Tree rows (hover; phone: always): New page, Delete, Rename, Move. Right-click: folder > New page / folder here, Rename / Move / Delete, Tidy folder, Re-home attachments here; page > Open, Rename, Move, Tidy around this page, Delete. Move: picker or drag; links and attachments follow; Undo in the toast ([[Manual/Wiki structure#Folder rename and move]]). App folders (Memory, Entities, Profile, Skills, Plans, Notes, Research, Manual) take no pages by hand.
- Folder delete: folder + pages to Trash. No Delete on internal / Outis top folders.
- Files (any type: csv, json, pdf, pictures, audio, unknown) are tree rows too: Rename (extension stays), Move, drag, Move to Trash; right-click adds Open, Download, Select. Pick several: Select, Ctrl / Cmd + click, Shift + click for a range (phone: long-press > Select); Move to Trash takes pages and files together. Pages that embed or link a file are listed before it goes. Trash > Wiki files restores each where it was; a picture leaves the Gallery too (restorable).
- `Manual/` pages and built-in skills are read-only. Entity pages are yours to edit (banner: Open in Entities); the AI writes them only with the entity tools (`change_entity`, `entity_facts`).
- Special pages stay at their paths: Delete, Move, Rename refused for them and the `Profile/` folder; edit their text.
- Skills/ pages: no Delete, Move or Rename here; use the Skills window (its bin keeps them).

### Query tables, side page, mind map, drawings

- **Query table**: a ```` ```query ```` block (YAML/JSON) drawn as a live table (editor, Read, phone), run on every view. `from` pages / open-items / tasks / questions; `folder`, `tags`, `text`, `after` / `before`; pages: `where` (`{rating: {gte: 4}}`, `[a, b]`), `type`, `entity`; items: `status`, `who`; `fields`, `sort` (`rating desc`), `limit`, `view` table / list. Links open pages, task rows tick. `/` > Query table.
- **Fold / Unfold all headings**: Ctrl+K, Ctrl+Alt+[ / ]; phone: More.
- **Open to the side** (not phones): Ctrl/Cmd+click or right-click a link, or More. Own Back / Forward; drag the line between them to resize; X closes it.
- **Mind map** (More, Ctrl+K): headings and lists; click a node to go there, +/- folds a branch, zoom buttons or Ctrl+wheel / pinch.
- **Draw** (More, Ctrl+K): vector SVG (clear background) in the attachments folder, embedded; its pen button edits the strokes again.

### Canvas, PDF highlights, BibTeX

- **Canvas** (New page arrow > Canvas; `.canvas` files, the JSON Canvas format Obsidian uses): a board of cards. Bar: Text, Page (a wiki page's text), Link (web address), Group (cards inside move with it), Colour, Delete, zoom, Fit, History. Drag the background to pan, wheel to zoom; drag a card to move it, its corner to resize, a side dot onto another card to connect them; double-click: edit text, rename a group, label a connection, open a page or link; empty space: new text card. Delete key, Ctrl+Z / Ctrl+Y. Saves itself; every save is a version (History: Restore). Changed elsewhere meanwhile: a bar offers the other copy or yours. Tree and search list canvases; phone app: read-only view (pinch, drag).
- **PDF reader**: a wiki PDF (tree row, `[[x.pdf]]` link, `[[x.pdf#page=3]]` opens page 3). Select text > **Highlight** (colour in the bar); click a highlight: colour or Remove; **Highlights** lists them (click = go there). **Make a card**: the highlights as the Highlights section of a page (default `<pdf name> notes`, made if missing, the section replaced), each quote linking back `[[x.pdf#page=N]]`; Undo in the toast. Highlights are kept per file (not inside the PDF). Open = the browser's own viewer.
- **BibTeX** (Import > BibTeX…): a `.bib` file or pasted entries: one literature page per entry in `References/` (properties citekey, authors, year, title, doi, url, journal ...; abstract as a section). A citekey already in the wiki is skipped. Pages come in untrusted; Undo in the toast removes them.
- **Wiki MCP server** (Settings > Integrations > Wiki MCP server, `wiki_mcp_enabled`, off): outside agents (Claude Code, Codex) on the Outis host run `python -m src.vault.mcp_server` (Docker: `docker exec -i <container> python -m src.vault.mcp_server`; `OUTIS_MCP_WIKI_OWNER` = your user when there are several wikis) for search_pages, read_page, list_folder, create_page (default `Inbox/`), append_page. Its pages are untrusted, with History and Undo; app folders and the manual refused.

### History and sync

- Every change (user, agent, outside) is a version; History panel: author, line diff, Restore (a new version; your restore of a trusted version stays trusted, else untrusted). Kept 90 days, max 200 per page.
- Changes from elsewhere (agent, other tab or device, Obsidian, Syncthing; disk read every 30 s or Rescan) show at once: an untouched open page reloads; with edits pending a bar "Changed elsewhere since you opened it." offers Reload, or keeping your text.
- Damaged files: bad YAML shows as text; non-UTF-8 never rewritten. Conflict copies are pages; `.stversions/` ignored.
- Save conflict: banner with keep editor text, Take disk, Open both.
- Delete: to the wiki's `.trash/`; restore in Library > Trash ([[Manual/Safety and approvals#Trash and Undo]]).

### Graph

- Library > Graph: find (Enter focuses, depth 1-4, In / Out / Between links), Filters (Orphans, Unresolved, Archived, Internal, folders, tags), Reset. Click: open (unresolved: create).
- Map: zoom, drag (Shift pins), legend hides a folder; Fit, Reset layout, Timelapse, settings (filter `path:` `tag:` `kind:` `-word`, groups, forces, saved views). Page Graph panel: same toggles, Map.

### Daily notes

- Today button or `/daily [YYYY-MM-DD]` (alias `/today`): `Daily/YYYY-MM-DD.md` from `Templates/Daily.md`.

### File chats and email

- `/file [focus]`, chat `...` menu > File chat, or toolbar File chats: run of "Wiki: File chats". `~` chats attached in the composer are filed too.
- Message action Save to wiki: one answer as a page (in a project chat its wiki folder, else `Inbox/`).
- Email reader More > Save to wiki: run of "Wiki: File email": [[Manual/Email]].
- Research page > Add to wiki: run of "Wiki: File research" (topic pages linking back; re-runs add new findings only): [[Manual/Research]].
- Phone share sheet > Save to wiki: page in `Inbox/` (untrusted): [[Manual/Phone and push#Phone app and share target]].

### Tidy

- Toolbar Tidy, `/tidy`, a page's or folder's Tidy: Organise run (folders, names, merges, splits, links, rewrites, index pages), each change undoable in Activity: [[Manual/Organise]].
- File chats run: card under chat (steps, Stop), popup with Undo this run.
- Filing and harvest add the source to page `sources` (id, url, title); claims cite it as `[^id]` footnote.

### Stale pages

- Stale = review due: `reviewed` + `review_every` passed ([[Manual/Wiki review]]; never reviewed = not stale). Not internal folders (except your user page and project pages), `Reviews/`, archived. The weekly re-look also takes a few unchanged pages ([[Manual/Organise#What it is]]).
- "review due" on tree / search rows; card "review due since <date>" + Re-check in chat (into a composer, unsent). Search ranks them lower; agent sees it.
- Fix: card "Mark reviewed" (still right: your mark in History, agent sees `[user, checked <date>]`; sets `reviewed` today, rhythm kept; Undo), or the assistant's `manage_review mark`. Full / whole-wiki Tidy re-checks trusted ones ([[Manual/Organise#What it is]]); outside pages only from their source. Listed in System Review.

### Many pages at once

- Select pages (or Select all matching): Tag…, Move… (Choose: folder picker), Harvest entities… ([[Manual/Harvest]]): Preview, Confirm, Undo; max 200. Review picked, Move to Trash.

### Import and export

- Import (dialog): `.md`, `.markdown`, `.txt` or a zip into `Inbox/<name>/` (untrusted until edited), then a Tidy ([[Manual/Organise]]); a zip's files go beside the notes linking them (unlinked: `<media folder>/<name>/`), links follow. Restore paths as exported: [[Manual/Data and backups#Wiki export and import]].
- Export (Obsidian or OKF: [[Manual/Data and backups#OKF bundles]]): wiki pages and their files; optionally Memory, Entities, Research, Daily, Templates, App manual, or one folder / tag. Never history, index, trash.

### Gallery images

- Gallery, generated and chat images live in the media folder (`vault_media_folder`, default `Attachments`: [[Manual/Media and gallery#Settings]]), each in its album's folder (`Attachments/Generated`, `Attachments/<album>`); one a page embeds stays where it is. A note's own files: `Attachments/<note>/` beside it: [[Manual/Wiki structure#Attachments]].
- Insert image or video (Gallery), paste or drop, Gallery menu > Insert into wiki page...: a copy in the note's folder, `![[path]]`.

### Special pages

- Listed above; a project's page is found by its `project: <pj-id>` (set by the app). Only the user and Rules pages live in `Profile/`; a project's folder is an ordinary folder (Organise works there). A project's page can't be moved or deleted alone (move the folder, or change the project's category); it is special only while the project exists: deleting a project asks whether its folder stays, moves to `Archive/Projects/` or goes to the wiki Trash, and a kept page becomes ordinary once the project is gone (project memories go to Memory Trash).
- The AI edits them like any page (`edit`, `replace_section`, `append`); `move`, `merge`, `delete` of a special page, a new page in `Profile/` and a page for a missing project are refused.
- Always on: [[Manual/Memory#Always on: Rules page and user page]].

## Agent tools

- `find_wiki`: [[Manual/Reference/Tools#find_wiki]]
- `write_wiki`: [[Manual/Reference/Tools#write_wiki]]
- `organise_wiki`: [[Manual/Reference/Tools#organise_wiki]]
- `file_to_wiki`: [[Manual/Reference/Tools#file_to_wiki]]
- `wiki_canvas`: [[Manual/Reference/Tools#wiki_canvas]]
- Split by kind of action (the old `manage_wiki` is gone: a call to it runs nothing and names these tools). An action sent to the wrong one runs nothing and names the right tool with an example call. One switch (tool family `wiki`) covers all five.

### find_wiki actions

- `search` (words + meaning, best section of top hits; filters `tag`, `folder`, `entity`, `after`/`before` (YYYY-MM-DD), `where`, or `tag:x folder:y key=value` in `query`), `read` (page or `Page#Section` target, links, backlinks; a page or section over 16,000 chars, `VAULT_READ_MAX_CHARS`, reads as its outline plus the first section: ask for a section by heading; `paths` = many), `list`, `map` (outline; trusted folder notes add purpose / file here), `overview` (structure), `graph`, `daily`, `history` (with `version`: diff to the current page, or `to_version`; `detail=full` = whole old text), `manual` (map by `area`/`tool`/`panel`/`kind`/`query` -> `Manual/<Page>#<Heading>` links).
- No `action`: `query` = search, a page = read, else map.
- Agent view: role tags in page text (`<user>`, `<think>`) show as `[tag: user]`, restored on write. A read still in context returns "Same result as your earlier `read` call..." (trust kept).

### write_wiki actions

- `write` (new page in `Inbox/` unless `folder`; special pages: [[Manual/Wiki#Special pages]]; `title` `A/B` = B in folder A; `title` + `folder` must agree (else refused with both fixes); result names the path, plus `warning`), `edit` (`find` = page text, `replace`, `all` for every hit; `edits` = [{find, replace}, ...] several in one call, all or none; several or no matches = error; result shows the changed lines), `replace_section` (`heading` + `content`: that section's new text, subsections included; a missing heading is added at the end; a repeated heading = error); `target` may be a search hit's `[[Page#Heading]]` handle, `append`, `set_props` (`paths` = many, one `undo` id), `link`, `merge` (`into`), `consolidate` / `rewrite` / `compact` (whole page, no-loss checked), `propose_rewrite` (whole page as a diff card).
- New links: a write / edit that adds `[[links]]` opening no page says so in its result ("Links with no page yet"), each with the likely page ("did you mean") or the closest titles; the write is kept. A typo: `edit` it. A page you will write later: list it in the page's props `planned: [Name, ...]`; lint then counts it as planned, not broken.
- Rule: search first; `write` by title on an existing page refuses ("page exists at <path>": `append` / `merge`, or `path` replaces it; `Manual/` pages don't count). Alias match: exact `path` makes a new page. Writes to `Memory/` / `Entities/` / `Skills/` / `Plans/` refused: use `manage_memory` / `change_entity` / `entity_facts` / `manage_skills` / the planning tools (`update_steps`, `log_plan_item`).

### organise_wiki actions

- `move` (`folder` / `to_folder` / `new_title`, `A/B` too; every link follows; onto a used name refused; `undo` id), `delete` (to trash; `folder`: empty removed, else to Trash), `restore` (`version`), `retarget` (`from`, `to` or `pairs`: every link to it, one Undo: [[Manual/Wiki structure#Page properties]]), `attach` (`path` = a workspace image or video; `to` = its page (default: the page the turn wrote): into its folder, else `folder` under the media folder; returns the embed; in the turn's Undo), `lint`.
- Bulk: `bulk_tag`, `bulk_move` (`to_folder` `""` = root), `rehome` (files beside their notes) (`dry_run`, `undo` id). `paths` on `delete`, `attach`: many pages, one call, one `undo` id.
- `tidy` (user asks only; `folder` or `paths`): an Organise run ([[Manual/Organise#Agent tools]]).
- `lint`: Broken links first (typos, wrong folder, old paths; suggestions as one `retarget` call with `pairs`; two names about as close are both named and left out of `pairs`), "Not written yet" (`planned:` links, empty stubs, unknown names; info), Missing files, Aliases only links use (typo or old name: `retarget`). `[[Page\|alias]]` = `[[Page|alias]]`. System Review splits them the same way.

### file_to_wiki actions

- User asks only: `file_chat`, `file_email` (`uid`), `file_research` (`project_id`): background, progress card; `okf_export`, `okf_import`.

### wiki_canvas actions

- No `action`: `path` alone = read (nodes with id, type, position and size, then edges; no `path`: every canvas); `path` + `ops` = edit (in order, all or none: `add_node` (type text / file / link / group; x, y optional: right of the rest), `update_node`, `remove_node` (its edges too), `add_edge` (`from`, `to`, sides, `label`), `update_edge`, `remove_edge`; a missing path makes the canvas; `hash` from the read refuses a stale edit; in the turn's Undo).

## Settings

- `long_output_to_page` (default on; [[Manual/Reference/Settings#Agent loop]]): material over about 15 lines that is kept, shared or exported goes in a document, knowledge for later on a wiki page; reply gives summary + link.
- `vault_enrich` (default on; Settings > Library & Wiki, [[Manual/Reference/Settings#Library & documents]]): fills missing tags on your pages.
- `wiki_recall` (default on; Settings > Memory & Skills): pages the search finds strongly for your message and previous 1-2 messages (by meaning, title / alias, or every word in a section) give the agent `find_wiki` for the chat and the best section of each as `[[Page#Heading]]` (outside-content pages only counted), best last; a page found only by shared words and far in meaning stays out (`knowledge_word_only_floor`).
- Related: after recall, pages and entities linked to what was recalled (`[[links]]` both ways, `entities` in frontmatter, entity links to memories / notes) are listed one line each (name + summary), trusted only, very linked hubs left out; `find_wiki` / `find_entities` are offered to open them.
- `wiki_mcp_enabled` (default off; Settings > Integrations): the wiki MCP server for outside agents (see Canvas, PDF highlights, BibTeX above).

## Automations

Built-ins ([[Manual/Reference/Automations built-ins]]):

- `notebook_file_chats` Wiki: File chats: nightly in the overnight queue, paused
- `notebook_file_email` Wiki: File email: on demand, paused
- `notebook_file_research` Wiki: File research: on demand, paused
- `vault_enrich` Wiki: Enrich metadata: every 5 min, utility model
- `organise_tidy`, `organise_cards`, `organise_harvest` Organise: Tidy / Cards / Harvest: Sundays / nightly, in the overnight queue: [[Manual/Organise#Automations]]
- On-demand runs work while paused ([[Manual/Automations and wizards]]).

## Tips & limits

- Quick thoughts: `/note text`, Ctrl+Alt+A > **Note**, the phone's quick add and share, voice memos and "Save as note" on a mail all make a page in `Inbox/`, filed nightly. Something to do or buy is a task ([[Manual/Tasks and calendar]]); an idea for a project goes to Projects > Ideas.
- There is no separate Notes window. Notes made in the old one were moved once: to `Inbox/`, or to `Old notes/` when there were many or they were archived. Undo: Running > Activity.
- `.md` files over 2 MB not indexed. Graph keeps 2000 best-linked nodes.
- `wiki_vectors` off: full-text search only.
- Manual pages: refreshed on upgrade; own notes in `Manual/Notes/`.

## See also

- [[Manual/Entities]]: entity pages
- [[Manual/Wiki structure#Map of contents pages]]
- [[Manual/Documents and library]]: the Library's other tabs
