---
area: entities
title: Entities
size_goal_exceeded: "The Tidy and Review… verbs (U10, 2026-11-17) added on top of a page already at the goal; every other line holds a fact a shorter text would lose."
summary: "Map of your world: people, organisations, groups, places, services, online identities, vehicles, devices, domains, pets; fields, facts, relations, links, @ mentions, auto-extraction, vCard/JSON. Things, works, topics are wiki pages."
---
# Entities

Map of your world: people, organisations, groups, places, services, online identities, vehicles, devices, domains, pets; fields, facts, relations, links, @ mentions, auto-extraction, vCard/JSON. Things, works, topics are wiki pages.

## What it is

- Built like an OSINT map. Not entities: things, books / films (wiki pages), projects, events (Calendar).
- Entity = one named person, organisation, group (household, band, team, chat group), place, service (subscription, bank, ISP: URL, account, plan, renewal; passwords stay in Keys, at most the Keys entry's name), online identity (a username such as NightOwl42; linked to who is behind it, never saved as a person), vehicle (plate, VIN, make / model), device (an appliance you own: make and model, serial, bought, warranty; meters and dated facts for its service; computers are in Machines), domain (website, expiry) or pet (species, breed, food, dates), with summary, aliases, context words, kind fields, facts, relations and links to app items.
- People carry a contact card: emails, phones, title, organisation, address, birthday.
- Old rows of the retired kinds project / thing / topic stay editable (banner): pick a kind, Merge into…, or Move to wiki.
- Used to tell same-named ones apart (Bob the mechanic vs Bob the barista) and to find someone's email / phone before messaging.
- Each entity has a page in the hidden wiki `Entities/` folder ([[Manual/Wiki]]): you can edit it there (or in the panel; an Open in Entities banner links back); the assistant writes it only with the entity tools (`change_entity`, `entity_facts`, `link_entities`).
- Status: confirmed or archived (no longer used by the assistant). Entities the assistant finds are accepted at once: no review queue; mistakes show up in reviews and Entities > New (what arrived or changed since you looked), and every change has Undo.

## Where in the UI

- Entities stripe icon (or `/open entities`; shortcut `open_entities`, unbound) opens the panel. Phones: detail opens as a sheet.
- Left: views All, New (inbox to review), Questions (what the assistant was not sure of), Map, Timeline, Archived (opens Archive & Trash at Entities); under them the Kinds filter (People, Organisations, ...). Narrow screens: the views a row you scroll sideways, the Kinds their own row under it.
- Middle: title and count, **+ New entity**, Search, Select, **Review…**, **Tidy** (`entities_tidy`: harvest wiki pages, update timelines), `...` (exports, import, Phone contacts (CardDAV)).
- Right: the entity, tabs **Details**, **Timeline**, **History**. Reopens on the view and tab you last used.
- Elsewhere: Entities row in the Notes editor and the Tasks detail panel; `@` picker in the chat composer and notes; entity chips in chat; Ctrl+K finds entities.
- Made or changed by extraction / Fold since you last looked: **New** / **Changed** chip, a **New** filter, "N new since 14:05 · Mark all seen" (Undo). Opening clears it. Phone app: same badges.

## What you can do

### Add and edit

- **+ New entity**: type a name, pick the kind (defaults to the kind in view), Enter. Esc closes it.
- Detail fields: Name, Kind, Also known as, Summary, Context words (words that tell it apart, e.g. car, garage), Facts (Add a fact and press Enter; the pencil edits one in place (Enter saves, Escape cancels), x removes; both show Undo and land in History; each dated "as of" the day it was added or corrected), Notes (longer write-ups; every fact lives under Facts), Relations, Linked items, plus the kind's own fields.
- **Tell or ask** (top of the detail, one folded row): say what changed ("new phone +48 600…"); saved at once (Undo) or a question first. A short thread, not a chat; Clear forgets it. Also on memories, skills, tasks, automations, wiki pages.
- Fact sources show where a fact came from; linked items with a place in the app open from there. Sources, History, relation dates, shared details: [[Manual/Entity sources and links]].
- Relations: type (works at, member of, owns, lives at, located at, uses, provided by, identity of, kept at, registered to, hosted by, registrar of, cares for, ...) + Related entity picker; x removes. The other side reads it back ("employs", "home of", "cared for by").
- Esc closes the detail.

### Map

- Left > Map: entities (one colour per kind) and the wiki pages that mention them; solid = relation (hover: type; dimmed = ended), dashed = page link, dotted = linked memory or note, long dash = shared detail. Chips Wiki pages, Orphans, Shared details, Current only; Find highlights, Enter focuses (depth 1-3). Click an entity: its card opens beside the map; click a page: opens in the Wiki.
- Map button in an entity's detail (or Map in its page's Graph panel): the map around it. Controls as in [[Manual/Wiki#Graph]].

### Timeline view

- Left > Timeline: every entity's goals, deadlines and dated events on one list: open goals and deadlines first, then by year, newest first. Each row names its entity; vague dates read as written (~Jun 2024, by 2027) and closed goals carry Met / Missed / Dropped.
- Filters above the list, apart from the views: entry kind (Goals, Deadlines, Events, Changes) and entity type (People, Organisations, ...). Search narrows the loaded rows; Show more loads the next ones.
- Click a row: the entity opens beside the list on its **Timeline** tab, where you add, edit, confirm or mark entries.
- Goals and deadlines of entities, projects and wiki pages also show on Home (Coming up) and in Tasks ([[Manual/Tasks and calendar#Coming up]]).

### Menus

- Detail `...`, a row's `...` or right-click: Open (rows), Open as page, Merge into…, Move to wiki… (page to `Knowledge/`, no longer an entity), Export vCard (people), Archive / Restore, Move to Trash, Forget….
- Forget…: deletes the entity; then offers to delete memories about it too (Delete memories too / Keep memories).
- Move to Trash: no confirm; the toast offers Undo (or Restore in the Trash). Its page goes to the Trash. Its links to notes, tasks, events and emails go with it and come back when you restore it (except to items deleted meanwhile); emptying the Trash drops them. Links other entities had to it are removed and stay removed. Forget: page, links and history deleted for good. Archive: kept, restorable.

### New

- New: what the assistant found or changed since you looked; cards with source (found in a chat, a task, a note, ...), summary, top facts, what changed. Nothing waits for an Accept: found entities are kept at once.
- Card buttons: Edit, Merge (it is someone already here), Delete (bin icon).
- "Maybe the same as X" line: Merge folds this one into X.

### Questions

- When extraction is not sure who someone is (person or organisation? the same Sam as Sam Kowalski? which company?), it asks instead of guessing: nothing is saved until you answer. The same question from more places is one card ("2 sources").
- The card: the question, the words that raised it, the name and where it came from (tap opens it), option buttons, a short answer box, Skip (make nothing) and Decide later (to Needs you > Later for 3 days; stays here).
- Under the question a folded **Details** row shows what it is about: the entity it checks (name, kind, summary, a few facts, the checked value, who wrote it, trusted or not), or the draft and the known entities of that name. Question cards about a memory or a wiki page show the memory (both of them for a conflict, the page section for a page conflict) the same way.
- A kind, Same or Different answers at once; a typed answer ("she works at Acme") is turned into the change by one Utility model call. Never a chat. The change keeps the source's trust and shows in Activity with Undo (also on the toast).
- Shown in Needs you (inbox and the dashboard card), here under Questions, and on the phone app's Today. One notification "N entity questions" per batch.

### Memory vs entity

- Other one-line facts, preferences, rules and targets are memories, folded later onto their page ([[Manual/Memory]]; more than one line: edit that page); facts about other people and orgs go on their entity. General things and topics are ordinary wiki pages, a project's knowledge is its wiki folder and project page ([[Manual/Projects]]). "Remember X" about another person or org -> a fact on their entity (`entity_facts`: one line under `## Facts`, dated as of today; longer write-ups go in its notes); more than one line, or the assistant is already on their page -> it edits that page with `entity_facts` / `change_entity` too.
- A saved memory that names a person or org you have here (its subject) folds into their page at the nightly fold, as a line under `## Facts` with "(as of date)"; only your own entities take folded facts, never shared ones. Deleting or forgetting that memory removes the line again ([[Manual/Memory#Fold into pages]]).
- The wiki's `Memory/` and `Entities/` folders belong to their own tools: the assistant changes them with `manage_memory` and the entity tools, never with the wiki tools. You can still edit `Memory/Facts.md` in the Library.
- The assistant sees new (unreviewed) entities too and can merge or delete them (Trash). It finds an entity by id, name, or page (`path=Entities/<file>.md`, or the file name of a numbered copy).

### Mentions

- Type `@` in the chat composer, note text or a checklist item: entity picker. Picking inserts a mention token that resolves exactly by id (never guessed).
- In chat, mentions render as chips; click opens the entity in the panel.
- With `entity_context` on, each picked entity's kind, summary, latest 5 facts (with their as-of dates) and relations go into that turn as untrusted context (no count cap).
- Free text is never scanned for names; agent calls `resolve_entity` itself when needed.

### Possible matches

- With `entity_recall` on, each chat message also searches your entity pages (by name / alias, meaning and words, like wiki search) with the message and the previous one or two; every strong match goes in as one line: name, kind, summary, id and how it matched (name, meaning, words; "earlier messages only" when only the earlier messages found it), best last.
- They are suggestions: the block says a match may be a different person or org, and the assistant opens one with `find_entities` get before relying on it. Entities picked with `@` are not repeated; archived ones and ones holding outside content stay out (counted only).
- Memory settings > Test what the AI would see lists them with their rank.

### Link to items

- Notes editor / Tasks detail Entities row: linked entities as chips (click opens, x unlinks), Add entity field (pick or create).
- Link targets: note, task, event, email, document, memory, chat, file.

### Extraction

- With `entity_extraction` on, the background memory pass (after every 4 new chat messages) also lists the named entities talked about, in the same model call. Things, works, topics, projects and events are never extracted; a place only when named, an online identity only when the handle is written; an unclear kind is a question.
- Exact name / alias match: facts added to it (a fact it already holds, also reworded: same numbers, no other negation, is not added again; facts you type are compared as text only). Several matches: resolver picks by context, else a new entity. Near match only: new entity marked as possible duplicate (Merge offered). One notification per run.
- Needs Auto-extract memories on too ([[Manual/Memory#Auto-extraction]]); never in incognito or chats with Memory extraction off.
- Tasks and notes: scanned when saved (text 20+ chars, changed, once per 5 min per item, max 20 scans per hour).
- Outis's own feature names (Lookout, Automations, Research, ...) never become entities.
- Wiki pages win: a name a wiki page already has (its file name, title or alias, in any folder, any case) never gets a new entity. An entity extraction made with that name goes to the Trash (Restore there) when the page is written or renamed, on the next extraction, and at the next Organise harvest. The harvest report lists each one. Entities you or the assistant made on purpose stay.
- A name found again under the other kind (person, then org) is added to the found entity already there. It does not become a numbered copy ("Name 2"); change the kind if it is wrong.
- Max 6 entities per run; low-confidence finds dropped.
- Organise Harvest (nightly) also creates or updates entities from quiet chats, documents, notes and research; each write has its own Undo ([[Manual/Organise]]).
- Wiki pages (an Obsidian import too): wiki folder menu > Harvest entities, Wiki > Select > Harvest entities…, Entities > Tidy, or ask the assistant. The people and orgs the pages name become entities with what the pages say about them, and each page links them (its `entities` property and its first mention). Nightly, new and changed trusted pages too. [[Manual/Harvest#Wiki pages]]

### Export and import

- `...` menu: Export all (JSON), Export people (vCard), Import JSON or vCard…, Phone contacts (CardDAV)…. Detail `...` Export vCard: one person as `<Name>.vcf`.
- Cards hold name, nicknames, emails, phones, address, birthday (a yearless `--MM-DD` too), org (or the org a person works at), title, relations to people (RELATED, from that person's side: family shows as kin on both cards; one-way types such as client of go to NOTE on the other card), and in NOTE: notes, then after `-- Outis --` the summary, facts and other relations. Facts / relations you haven't checked (written by the assistant or from outside content) say `(unchecked)`; a last line lists such fields ([[Manual/Trust]]). Re-importing an Outis export changes nothing: summary and facts go back where they were, an org taken from a relation is not copied in.

### Phone contacts (CardDAV)

- Read-only address book of your people at `<your Outis address>/carddav/` (book `people`; `/.well-known/carddav` finds it).
- `...` > Phone contacts (CardDAV)…: copy the address, New phone password (any signed-in user; shown once). Phone: add a CardDAV account with that address, any user name, the phone password as password. iOS: the phone's Contacts settings > Accounts; Android: DAVx5. Admin > Tokens tokens with Contacts read work too.
- The list shows each password's last use. Revoke cuts the phone off (Undo, or Restore later); revoked ones sit under Revoked (n), where Delete removes one for good (Undo). Changes in Outis show after the phone's next sync; edits on the phone are refused.

## Agent tools

- `resolve_entity`: [[Manual/Reference/Tools#resolve_entity]]
- `find_entities`: [[Manual/Reference/Tools#find_entities]]
- `change_entity`: [[Manual/Reference/Tools#change_entity]]
- `entity_facts`: [[Manual/Reference/Tools#entity_facts]]
- `link_entities`: [[Manual/Reference/Tools#link_entities]]

Four tools by kind of job. Each takes `action`; without it the fields say which (e.g. `query` = search, a new `name` = add, `fact` = add_fact, `to_id` = relate). Removals and deletes always need their `action`. A call with another tool's action or field runs nothing and names that tool with an example.

### resolve_entity

- `name` + surrounding words as `context` (+ optional `kind`). Returns the match, or candidates to ask the user about. People with no entry: falls back to email history. Use before emailing or messaging someone named only by name. Read-only.

### find_entities

- `list` (`kind`), `search` (`query`), `get` (`id`, a unique `name` or `path`: facts with ids, relations, links, meters, rules), `duplicates` (pairs the Utility model judges one entity; candidates: same name / alias, shared email / phone, nested or alike names; no model: the exact rules only, result says so), `upcoming` (birthdays and anniversaries in the next `days`), `questions` (entity questions waiting on you; the assistant may ask you in the chat, then save with `change_entity` / `entity_facts`). Read-only.

### change_entity

- `add` / `update` (`name`, `kind`, `summary`, `fields` (the kind's own), `aliases`, `context_words`, `email`/`emails`, `phones`, `address`, `org`, `title`, `birthday`, `notes`).
- `delete` (moves it to Trash, restorable from Library > Trash), `archive` (kept, no longer used by the assistant; both take `ids` for many), `merge` (`merge_id` folded into `id`).
- `to_wiki`: an entity that isn't one (old kinds) becomes a wiki page.
- Background: `extract` (`paths` or `folder`): people / orgs in those wiki pages, entities + links on the pages ([[Manual/Harvest#Wiki pages]]).

### entity_facts

- `add_fact` (`fact`: one line under ## Facts, dated as of today, `facts` for many; longer write-ups go in `notes`; `date` / `date_kind` / `repeat` give it a date automations trigger on), `add_alias`, `meter` (a number that changes over time, with history and a service rule).
- Fix facts: `get` shows each fact with its id (`[fact=f1a2b3c]`). `remove_fact` (`fact` = that id or the exact text, `facts` for many, `reason`), `edit_fact` (`fact`, `new` = the corrected line, `reason`), `move_fact` (`fact`, `to` = the entity it belongs on, `reason`; if that entity already states it, the fact is only removed here), `remove_alias` (`alias`). Each writes the page, shows in History with the reason, has Undo (chat card, Activity) and closes open questions about the old fact. A fact about you filed on someone else: `move_fact` with `to=me` moves it to your own page (`## Facts`, source and date kept); it asks you first on a card and moves only on your Yes, with Undo ([[Manual/Memory]]).

### link_entities

- `relate` (`to_id`, `relation` from the list above, e.g. lives_at, identity_of; `since` / `until`), `unrelate` (`relation_id`), `link` (`target_type`, `target_id`), `unlink` (`link_id`).

## Settings

- `entity_context`, `entity_recall`, `entity_extraction`: [[Manual/Reference/Settings#Entities]]. Settings > Memory & Skills > Entities (gear in the Entities window): "Add entities picked with @ to the chat", "Suggest entities matching the chat", "Create entities from chats automatically". People come in by vCard / JSON import in the Entities window (CardDAV is read-only, out).
- `entity_context` (default on): add entities picked with @ to the chat.
- `entity_recall` (default on): suggest entities the search finds for the chat as possible matches.
- `entity_extraction` (default on): create entities from chats, tasks and notes automatically.

## Automations

- `organise_harvest` "Organise: Harvest" (nightly) adds entities from harvested items: [[Manual/Organise]]. Chat extraction runs after chat turns, not as an automation.

## Tips & limits

- Fill Context words for same-named entities.
- Limits: 200 facts, 50 aliases / context words / emails / phones, 500 relations, 1000 links per entity; text fields 4000 chars.
- Edit an entity in the panel or on its wiki page; the assistant uses the entity tools.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Memory]]: the user, Outis
- [[Manual/Tasks and calendar]]: tasks linked to entities
- [[Manual/Email]]: contacts and email history
