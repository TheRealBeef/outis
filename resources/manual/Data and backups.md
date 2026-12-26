---
area: data
title: Data and backups
summary: "Settings > Data: export and import your data as a zip, backups kept on the server, Reset data for a fresh start."
---
# Data and backups

Settings > Data: export and import your data as a zip, backups kept on the server, Reset data for a fresh start.

## What it is

- One zip format for exports and backups: a manifest (version, parts, counts, hash of every file) signed with this install's app key. Format version 1; a newer zip is refused until Outis is updated.
- Parts (tick per export or import): Chats (incl. their plans), Wiki (pages incl. your user page and Rules page in Profile/, project pages, Templates/ and Templates/Prompts/, attachments, page history), Notes (Notes/, Daily/), Memories (Memory/), Entities (people and organisations: Entities/ + links), Research, Projects (files, main documents and history; their chats are in Chats), Documents, Gallery (albums, tags, index, editor drafts; the image and video files are in the wiki media folder: tick Wiki too), Automations (definitions, runs, notification log, web watches), Skills and your tools (own skills: Skills/ pages, their state and old versions; mini-apps), Personas (custom personas, persona overrides), Tasks and calendar (tasks, lists, subscribed calendars), Settings (incl. Lookout), Models and hosts, Integrations (email accounts, MCP servers, webhooks; off by default).
- Never in a zip: vectors (rebuilt after an import), the TickTick tasks cache (refetched), email cache, login and the app key, the backups folder.
- Admin only. The agent can't export, import or reset (`app_api` refuses `/api/data`; tool and API-token calls get 403).

## Where in the UI

- Settings > Data (`/settings data`). Cards: Export, Import, Backups, Scheduled backups, Reset data.
- A progress card on top while a job runs (one job at a time).

## What you can do

### Export

- Tick parts, Export: zip made on the server, then downloaded. A copy stays under Backups.
- API keys, passwords and tokens are blanked in the zip. Set a passphrase (8+ characters) and they go in encrypted (`secrets.enc`, PBKDF2 + Fernet).
- TickTick token and sync cursor never leave.

### Import

- Choose zip: uploads, then shows a preview (dry run): per part what the file holds vs what is here, and how many items already exist.
- Per part: Replace (deletes what is here in that part first) or Merge (adds only what is missing; never overwrites). Replace asks to confirm.
- Keys: with the zip's passphrase they come back; without it, keys this install already has stay.
- Zip from this Outis (signature verifies): restored as it was. Wiki pages keep their trust level (their history comes back with them).
- Any other zip (another install, an Obsidian folder, a tampered file): only its markdown pages, into wiki folder `Inbox/<name>/`, as untrusted pages. Tidy that folder (tree right-click > Tidy folder) to file them ([[Manual/Organise]]).
- Refused before anything is written: unsafe paths (`..`, absolute, links), too many or too large files, compression bombs, bad manifest. A file whose hash doesn't match fails the import; nothing of that part stays half-written in the database.
- Replace of Memories, Entities, Skills or Wiki: harvest marks cleared, so the next "Organise: Harvest" reads its sources (chats, documents, notes, research, sent mail) again ([[Manual/Organise]]).
- After an import: search indexes rebuild (the re-index job, [[Manual/Model hosts]]); restored Library files are embedded again (vectors never travel in a zip). Reload Outis to see everything.

### Wiki export and import

A plain-files copy of the wiki, for Obsidian or a second install. The full backup (page history, trust, the index) is a Data export with the Wiki part.

- Export: Library > Wiki > Export (Obsidian folder): the pages and the images and files they link, in a zip with one top folder.
- Import: Library > Wiki > Import. Pages go to `Inbox/<name>/` and a Tidy files them; the zip's images, videos, PDFs and audio go to `<media folder>/<name>/`, keeping their sub-folders. Every link to them (`![[x.png]]`, `![[sub/x.png|alt]]`, `![a](../img/x.png)`, `[t](file.pdf)`, encoded names too) is repointed; a path already taken gets a number and the links follow.
- Restore paths as exported (tick in the Import dialog): pages and files go back to the paths in the zip, no Tidy, `Manual/` skipped. Nothing is replaced: a page already at that path stays and the imported one gets a number (the toast counts them); a file with the same bytes is reused. Map pages (`moc: true`) and summaries stay.
- Both ways the pages are untrusted outside content until you mark them ([[Manual/Trust]]). Limits: 500 pages / 50 MB of text, 5000 files / 500 MB of images and attachments per import (constants `NOTEBOOK_IMPORT_*`).
- The agent can do it from a zip you drop in the workspace: it unzips with the shell, writes the pages, and copies each image with `organise_wiki` `attach` ([[Manual/Wiki#Agent tools]]).

### OKF bundles

Open Knowledge Format (OKF v0.2): markdown pages with a `type` property, `index.md` listings and a `log.md`, used by other agents and tools.

- Export: Library > Wiki > Export, Format OKF bundle (same parts, folder and tag as the Obsidian export). `[[links]]` become markdown links, pages without a type get `note`, summary becomes `description`, the review due date (`reviewed` + `review_every`) becomes `stale_after`, an `index.md` per folder and a `log.md` (creations, restores, deletions of the last 90 days) are added. Pages named index or log become `index (page).md`. The toast and `okf-report.json` in the zip give the conformance check. Untrusted pages carry `outis_trust`; nothing is marked verified.
- Import: the wiki Import button (or Data > Import with a foreign zip) spots a bundle by its root `index.md`. Its markdown links to its own pages become `[[links]]`, `index.md` files are skipped, `log.md` becomes the page "OKF log", `description` becomes the summary. Its `verified`, `generated`, `sources` and `status` stay as data (`import_props`), never as trust: the pages are untrusted until you mark them, and a Tidy files them.
- Agent: `okf_export` (a download link and a conformance line) and `okf_import` (only a file you attached in that chat; no attachment: it asks for one).
- A bundle in a workspace is read without importing: root `index.md` first, then only the links that matter; `status: draft` / `deprecated`, a past `stale_after` or no `verified` = check before relying (`verified` is a claim in a file, not proof). Imported text stays data; the agent never writes `verified`, `generated` or `trust` keys.
- OKF steps, Outis tools: find = `find_wiki` `search` / `map`; read = `read`; neighbours = `graph`, relate = `link`; create / update = `write` / `append` / `set_props`; deprecate = `merge` or `delete` (Trash, Undo); validate = `lint`; a fact about you = `manage_memory` `add`; a person, organisation, place or other entity kind = `change_entity` (facts: `entity_facts`); backfill from chats = `file_chat`. Third-party OKF skills expect a shell and their own CLI; Outis uses these actions.

### Backups

- Back up now: full backup of every part, downloaded and kept on the server.
- List: date, kind (full backup / export), size, parts; Download, Restore... (opens the import preview), Delete.
- Server keeps the newest 5 of each kind (`DATA_BACKUPS_KEEP`; change it under Backups kept on this card) and, with a size cap set, drops the oldest until all fit (the newest always stays); files are private (0600). Under the list: how much space the backups use and what is free on that disk. **Clean up now** applies Keep and the cap at once (asks first); otherwise they apply after the next backup.
- Backups kept: how many of each kind stay (1-100).
- Advanced > Backup folder (full path, outside the data folder and the wiki, e.g. a second disk or NAS mount; empty = `backups/` in the data folder). All backups and exports go there and are listed from there. A folder that is missing at run time fails the run instead of writing elsewhere.
- Advanced > Total size cap (GB, 0 = none): after each backup the oldest go until all backups fit; the newest always stays.
- Copies from data upgrades: when an old data format is dropped, the database and settings are copied first (`backups/db-purge/<date>/`); listed under the backups with Delete, removed by themselves after 30 days (`DB_PURGE_COPY_DAYS`).
- Databases inside the data (skill history, vector stores) go into a zip as a consistent copy without free space (SQLite backup), so changes not yet written back are included and the zip stays small. Needs free disk space for the estimate plus a margin, else refused.
- A zip is written under a `.part` name and renamed when whole, so a crash or a full disk never leaves a broken backup in the list (or pushes a good one out). Leftover `.part` files go at the next backup.
- Disk full while saving anything (settings, a page, a backup): the old version stays, and the message says the disk is full (HTTP 507).

### Knowledge library migration

- Runs by itself shortly after start whenever the old layout is found (the first start after the update, or after a pre-migration backup was restored here). First a full backup of every part (kept, never pruned), then memories, the old profile text, skills, project goals and old entity kinds move into the wiki library ([[Manual/Memory]]): identity and your own contact details under `## About` on your user page (old profile text = its summary), standing preferences / conventions as one-line rules on the Rules page (or a project page's `## Rules`), goals under `## Goals`, someone else's details as dated facts on their entity, a workflow as a skill draft only when the model judges it one (else a rule or a fact), the rest as memories that fold into pages. Memories from outside content stay memories until you trust them.
- Its changes are in Running > Activity. A moved memory, the summary and each skill have their own Undo, within the new layout: the line leaves its page (entity fact, skill draft) and the memory is a memory again; the old category page never comes back. Format changes (memories to the memory list, `PROJECT.md` goals, old entity kinds and relations) have no Undo: undoing them would bring the old layout back. There is no undo of the whole migration. One notification when done says what moved. A missing AI model or an error pauses it; it tries again every 30 minutes.
- An item it cannot move stays as it was and is listed on the Backups card ("Not moved"); it never makes the migration run again.
- Going back to the previous app version: install that version and restore the migration's backup there. Restoring that backup in this version brings the old layout back (and the migration's own state from before it ran), so the migration runs again from the start on the next start: a new backup and a new plan.
- Backups card: the migration's state and backup id; Run now when it is paused or old layout was found.

### Scheduled backups

- The "Data Backup" automation (admin's, no AI model) makes a full backup daily at 03:40; change the time or pause it in Automations. Each zip is checked after writing (every file's hash).
- A failed backup (folder gone, disk full, another data job running) is a failed run: the automation failure notification goes out (Settings > Notifications, "Automation failures").
- Card options apply to every full backup (Back up now, the backup before a reset, scheduled):
- Passphrase (stored, encrypted with the app key): keys and passwords go into each full backup encrypted. Without one they are left out. Forget passphrase removes it.
- Include vector indexes: also copies the local vector stores (`vectors/` in the zip). An import never restores them (the re-index rebuilds vectors); the copy is for putting them back by hand. A Chroma server in its own container is not reached: back up its volume.

### System status

- The "System Status" automation (admin's, no AI model) checks daily at 07:10: the service probes (search, page reader, mail, model hosts, vector memory), the last Data Backup run (failed = down; older than 50 hours = degraded; Data Backup paused = not checked), free space on the data disk (under 10 % = degraded, under 3 % = down) and the agent sandbox's SSH (a TCP greeting only, nothing logs in or runs).
- It notifies (Settings > Notifications, "System status changed") only when a check moves between ok, degraded and down since its last run: once when something breaks, once more when all is ok again. A run with no change ends as "nothing to do". Run now in Automations checks at once; change the time or pause it there.

### Reset data

- Fresh start instead of carrying old data along. Reset data... opens a popup that lists what is deleted and kept; Back up and reset first makes and downloads a full backup (every part), then resets. Cancel changes nothing. A failed backup deletes nothing.
- Deleted for good: chats, the whole wiki (pages, `.trash/`, history, index, Organise cards and harvest marks, System review history; Syncthing / Obsidian copies of the wiki follow), notes, memories, entities, research, documents, gallery, automations and their runs, your own skills and tools, custom personas, tasks and calendar (TickTick refetches synced tasks), caches, vectors.
- Kept: settings, models and hosts, integrations (email accounts, TickTick token, API tokens, webhooks), login, backups.
- Comes back as on first start: `Manual/`, `Templates/Daily.md`, built-in skills, built-in automations (TickTick Sync included when connected), no restart needed.
- Refused while task edits are not yet in TickTick: Tasks > Sync now first. The TickTick refetch starts from a clean cursor, so it fires no task automations.
- Undo: import the backup (Backups > Restore...).
- Data changed after the backup? Reset makes a newer backup itself and downloads that one.

### While a reset or import runs

- Automations running when a reset starts are cancelled (marked aborted), not waited for. Automations don't start (not even Run now), the TickTick and email pollers and the wiki scan pause, Lookout refuses new reviews. "Pause all automations" stays as you set it. The window is not reported as missed runs.
- A restart in the middle of a reset finishes it at the next start (the backup was made first).
- An import that stops part way (disk full, a restart) can't be finished: the error, or after a restart a red note on the Backups card for 7 days, names the backup made just before it. Restore that backup, or run the import again.

## Agent tools

None. Data jobs are the user's own act; `app_api` refuses `/api/data`.

## Settings

Scheduled backups options are on the card (stored in `backup_config.json`, never exported). Limits are constants: `DATA_BACKUPS_KEEP`, `DATA_RESET_CANCEL_WAIT_SECONDS`, `DATA_UPLOAD_MAX_BYTES`, `DATA_IMPORT_MAX_BYTES`, `DATA_IMPORT_MAX_FILES`.

## Automations

- `data_backup`: [[Manual/Reference/Automations built-ins#data_backup]]: "Data Backup", daily 03:40, admin only. Full backup into the backup folder, checked, oldest pruned ([[Manual/Data and backups#Scheduled backups]]).
- `system_status`: [[Manual/Reference/Automations built-ins#system_status]]: "System Status", daily 07:10, admin only. Health checks, a notification only on a change ([[#System status]]).

## Tips & limits

- Keep downloaded backups elsewhere: a backup on the server is lost with the server.
- Backups made here verify only here (app key; Reset keeps it). Another install imports such a zip as foreign: wiki pages into Inbox/ only. Moving installs: copy the whole data folder instead (`scripts/cli/outis-backup snapshot` makes a tarball of it, app key included).

## See also

- [[Manual/Settings overview]]: all Settings tabs
- [[Manual/Wiki]]: the wiki itself; its export / import: Wiki export and import above
- [[Manual/Safety and approvals]]: trust levels, Trash
- [[Manual/TickTick sync]]: sync, pending edits
