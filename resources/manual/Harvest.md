---
area: harvest
title: Harvest
summary: "Organise: Harvest: every night quiet chats, documents, notes, research reports, wiki pages (people and orgs only) and mail you sent give their new facts, decisions and how-tos to memories, entities, draft skills and wiki pages, each with a back link, the source's trust and its own Undo."
---
# Harvest

Organise: Harvest: every night quiet chats, documents, notes, research reports, wiki pages (people and orgs only) and mail you sent give their new facts, decisions and how-tos to memories, entities, draft skills and wiki pages, each with a back link, the source's trust and its own Undo.

## What it is

- Sources: chats, Library documents, quick and daily notes and done research reports quiet for 2 days and changed since their last harvest, plus mail you sent. The harvest persona lenses ([[Manual/Organise#Settings]]) read them and write only what is not known yet.
- Writes: memories (durable lines on any subject: you, your home, things, devices, places, projects, work, topics, tools, services, how things are done, Outis; each with its page as subject; a preference, rule or fact from a project chat can hold for that project only; preferences and targets from your words or what the work showed, saved directly (a rule only for a standing order you gave), an inferred one marked "inferred by Organise harvest"; never a to-do), entities (made on their own; a fact already on the entity in other words is not added again), draft skills, wiki pages (text added under a heading of a nearby page, or a new page: a project chat's in its project's wiki folder, any other in `Inbox/` (filed nightly); a project chat's facts and decisions go under `## Notes` of its project page (in the project's wiki folder), never `## Goals`, `## Rules` or `## Preferences`, which take only project-scoped targets, rules and preferences from memories). Each has a back link to its source (chat, `doc:`, `note:`, `research:`, `email:`) and carries the source's trust: outside content (web, mail attachments, research) stays untrusted, only makes new pages and never skills.
- Project Logs: what a chat outside a project says was done, bought, decided or found out on one of your projects becomes a dated Log line there (with the chat linked), and marks progress when the project moved on (never from outside text). Project unclear: a question "Which project is this about?" waits in Needs you. Ideas are logged too: on their project, or, belonging to none, under Projects > **Ideas**, where a topic is suggested ([[Manual/Projects#Timeline, Ideas, Weekly review (all projects)]]).
- Chats: an emptied chat is archived (never a favourite or project chat). Harvest never trashes anything (Housekeeping does, [[Manual/Organise#Settings]]) and never changes documents, notes, reports or mail.
- Failures: a passing failure (model or store down, timeout, bad model reply, a page changed meanwhile) is tried again the next nights, up to 3 times, then given up. A write refused for good (bad arguments, a missing privilege, a skill from a trusted item in an untrusted batch) gives the item up at once. A given-up item waits until it changes.
- Privileges (Admin > Users): documents are read only with Document editor, research reports only with Research; memories and skills need Memory & skills (without it the lenses are not offered memories or skills at all; the rest still lands).
- Restoring Memories, Entities, Skills or Wiki from a backup (replace) makes everything harvested again.
- After a full harvest the same run folds trusted memories into their wiki pages, each page change with its Undo: [[Manual/Memory#Fold into pages]]. A run limited to some sources (`sources`) does not fold.

### Email

- Only mail in the Sent folder of your own accounts, From your address, last 14 days. The mailbox is opened read-only: never marked read, moved or changed. Other received mail is not harvested.
- Quoted replies and forwards are cut off, HTML mail too (Gmail, Outlook, Apple, Thunderbird quote blocks).
- Attachments: listed on the mail by name and size. The text of text, Markdown, CSV, calendar, PDF, Word and Excel attachments is read apart, as untrusted outside content ("<subject> (attachments)"), at most 8000 characters each, 24000 per mail; bigger than 5 MB = listed, not read. The attachments item counts toward the nightly item limit only when some attachment had readable text.
- Big mail (over 2 MB): only its text parts and the attachments up to 5 MB are fetched.

### Wiki pages

- People and organisations a wiki page names become entities (made, or added to the one you have); what the page says about them that belongs on their own page goes on the entity as facts. The page's own facts stay on the page: no memories, skills or new pages come from a wiki page.
- The page links them: the name goes in its `entities` property, and its first plain mention becomes a link, `[[Sam Lee]]` or `[[Sam Lee|Sam]]` (not in code, an existing link or a URL; a page linking the name already keeps its text). The model picks the people and the mention; the mention must be on the page word for word, else only the property is set. Nothing else on the page changes; it is a normal page save (history, Undo).
- Not read: internal and tool folders (Entities, Memory, Manual, Profile, Skills, Plans, Research, ...), entity pages, plans. A name another wiki page has gets a link to that page, not a new entity.
- Trust: an untrusted page makes untrusted entity facts, and its link edit keeps the page's level.
- Not sure who it is (person or org, the same one as an entity you have, a key fact): no guess is saved and the page is not linked; an entity question waits in Needs you. Your answer makes the entity and then links the page ([[Manual/Entities#Questions]]). Chats, notes and emails ask the same way.
- Nightly: new and changed trusted wiki pages, as many as the run's time allows (a big import may take several nights). By hand any trust: see below.

## Where in the UI

- Running > Activity, the "Organise: Harvest" run: changes grouped by the item they came from (its kind, name and an Open button; an email shows its Message-ID, and Open finds that mail in your own accounts and opens it in the mail window, or says it is no longer there), each with its Undo icon; then "To try again next run" (try n of 3 and why) and "Given up until it changes" (why; "refused, not retried" for a refusal). Undo this run for all.
- Skipped line: a source not read for lack of a privilege, named as on Admin > Users (e.g. "no Document editor privilege").
- Wiki folder menu (right-click a folder; long-press on the phone) > Harvest entities: every page in the folder. Wiki > Select pages (or Select all matching) > Harvest entities…: the picked pages (preview lists them, then Harvest). Entities > Tidy ("Entities Tidy", `entities_tidy`): Harvest from wiki pages (new or changed pages) and Update timelines (entity pages). Both run in the background, show "page n of N", and the Activity run has each change with its Undo and Undo this run. Pages harvested before and unchanged are skipped, so a stopped run (no progress for the stall limit, [[Manual/Organise#Long runs]]) continues where it left off when you start it again.
- Library > Chats > Harvest: pick one chat (the chat picker); it is harvested now, even when still active, through the same lenses, its own persona first (`organise_chat_lens`). The button counts the batches; the popup lists each write with its Undo icon. An unchanged, already harvested chat gives "Nothing new to harvest".

## What you can do

- Undo one write (its icon in Activity or the popup) or the whole run. A new entity you edited, reviewed, linked or related since is kept (counted as changed).
- Open the source item from its group in Activity.
- Pick sources: the automation's Prompt JSON `{"sources": ["chats", "notes"]}` (`chats`, `documents`, `notes`, `research`, `wiki`, `email`); `{"budget": 200000}` caps model tokens.

## Agent tools

- `change_entity extract` with `paths` (pages) or `folder`: the wiki pages harvest above, as a background run.
- The agent can create or re-time runs of `organise_harvest` with `save_automation`.

## Settings

- `organise_harvest_personas` (Settings > Library & Wiki > Tidy): the lenses that read the items.
- `organise_harvest_email` (on): off = no mail is read.

## Automations

- `organise_harvest` "Organise: Harvest": nightly in the overnight queue (after Cards), chats, documents, notes, research, wiki, email; each write its own Undo. [[Manual/Reference/Automations built-ins#organise_harvest]]

## Tips & limits

- Works in batches until all is read or the time limit per run is reached ([[Manual/Organise#Batches]]); the rest follows the next night.
- At most 12 writes per item, 30 entities per wiki page; 1000 pages per run by hand.

## See also

- [[Manual/Organise]]: the Tidy engine and its persona lenses
- [[Manual/Memory]]: what the harvest saves as memories
- [[Manual/Entities]]: entities and their facts
- [[Manual/Email]]: accounts and the Sent folder
