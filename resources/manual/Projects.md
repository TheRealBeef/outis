---
area: projects
title: Projects
size_goal_exceeded: "the Code fold, the Board and Sections (2026-12-20) joined a page already at the goal; they belong beside the Overview they live in."
summary: "Projects: real projects with a folder of files, a home in the wiki (project page, Log, notes) and optional chats; the agent works in the project's folder; only you archive one, and its files are kept first."
---
# Projects

Projects: real projects with a folder of files, a home in the wiki (project page, Log, notes) and optional chats; the agent works in the project's folder; only you archive one, and its files are kept first.

## What it is

- A project is a workspace: its own files (documents, images, any file), its chats (optional) and its **wiki folder** `<Category>/<Project>/` ([[Manual/Wiki#Special pages]]): the **project page** `<Project>.md` (the folder's own page), the **Log** `Log.md` and any notes, reports or parts pages about it. Made with the project; it moves when you rename the project or change its **category** (any area folder, at any depth: `Projects/`, `Electronics/`, `Games and modding/Skyrim/` ...; one Undo). A project can also take over a folder the wiki already has: **Category** > **Use an existing wiki folder…**, or pick the category that holds a folder of its name. Its page and Log join the pages there; one Undo. One project's folder can't sit inside another project's.
- Chats in a project share the folder. What the agent writes in one chat, the next chat of the project sees. Removing or deleting every chat keeps the project, its wiki folder, files, tasks and sections.
- **Status**: active, paused or done (Overview bar; the board's Status filter and groups use the same word, plus archived). Done leaves the board's default view; it stays searchable.
- Where things go: the project page is the one home for the project's **Goals** (`## Goals`; project-scoped target memories land there), **Rules** (`## Rules`: always on in its chats; project-scoped rule memories land there), **Notes** (`## Notes`: its facts and decisions; harvest adds here) and **Related** (pages linked in); not memory or an entity. What happened goes in the **Log**: dated lines from recaps, lead steps, Claude Code sessions and you. New pages about the project go in its folder; others in their area's folder, else `Inbox/` (filed nightly). `PROJECT.md` in the folder holds only workspace notes: what is where, how to work there.
- The folder is `Projects/<project id>` in the shared workspace (`/workspace/Projects/<id>` in the sandbox), so the agent's shell sees it too.
- A chat is in at most one project. Chat folders stay as they are: a folder groups chats, a project is a workspace with chats inside. A chat can be in a folder and in a project.
- Projects are yours: other users never see them.

## Where in the UI

- **Projects ▾** (top bar): a card per project (latest chats, New chat, Open project).
- A project's chats are not in the Chats list: find them under **Projects ▾**, in the project's **Chats** tab or by search (Ctrl+E). Right-click one there for Rename, Tags, Favourite, Archive, Move to Trash.
- The Projects stripe icon, `/open projects` or shortcut `open_projects` (unbound) open the Projects window. Settings > Appearance > Windows hides its icon.
- Projects window: **Board**, **Timeline**, **Ideas**, **Weekly review**, your projects and **Archived** on the left. It opens on the Board (or on the project you last picked from the list, if you did); a project has up to eight tabs (Overview, Plan, Timeline, Story, Tasks, Files, Chats; Review for a review; Plan and Tasks only with Steps on); a count on Files / Chats shows only when there are some:
  - **Overview**: the lead run (goal, run line with the run's state badge and its one action, Open lead chat / Report now / Stop run), progress and **Now**, **Since you last looked**, your questions, the **Brief**, the plan, outputs, **Message the lead**, the last report, the project page, Hand off ([[Manual/Project progress]]). No run: the newest chat plan, the project page (Edit, **Open page**, **Update now**) and Hand off.
  - **Review** (review projects only): the page you walk with the lead beside its questions, **Back** / **Skip** / **Next**, the ripple card ([[Manual/Project progress#Review tab]], [[Manual/Wiki review]]).
  - **Plan**: **Tree** (steps 1, 2; workers 2a, 2b; their own plans 2a.1 …; **Other work**) or **Board**, filters, a panel per step, outputs, the other chats' plans. Every plan has **Open plan** (its note, where you edit it) and **Open chat**.
  - **Timeline**: goals, deadlines, events, lead runs, and what the Log says was made, decided, tried or did not work ([[Manual/Timeline]]).
  - **Story**: the project as a write-up would tell it (below).
  - **Files**: Upload (or drop files on the list), Open, Edit text, Edit in image editor, Download, Rename, Save to wiki, Delete.
  - **Chats**: open one (the lead and workers are marked), New chat, Add a chat... (picker), take one out (Leave project).
- Opening a chat keeps the window open (phone: Back returns).
- **Project strip** under the header of every project chat: project name (opens the Overview), in a worker "W2 · step 2 · in progress" (opens its Plan step), its lead messages, **Lead chat**; in the lead chat the run's state badge with its one action (Stop run under **...**), the Overview's progress (review: walk **Back** / **Skip** / **Next**), your open questions (several fold to "N questions for you"), the last report.
- Right-click (or long-press, or **...**): a chat row: Move to project (a project, (Leave project), + New project); a project (its card in Projects ▾ or on the Board): Open, New chat in project, Rename, **Remove chats…** (every chat out of the project: kept as plain chats or moved to the Trash; the page, Log, sections and files stay; a running lead keeps its lead chat and live workers), Archive now, Move to Trash; a file: its actions.
- Overview bar: **Category**, **Status**, the wiki folder (opens its page) and **Formats** (Library > Formats with this project picked: the writing guides and the project's own versions). A code project shows its **Code** fold (Claude Code, git state) right under the bar.
- Ask Outis to fill in the card and it does: summary, size with the reason, status, category, and what goes in the sections. The open project shows it as it happens.
- Log: remote images in Log lines wait for **Load images** (lines come from CI, email, outside agents and the API; loading tells their server you looked).
- Deleted projects and project files are in the Trash with Undo ([[Manual/Data and backups]] for export). Deleting a project from the Trash leaves its wiki folder where the delete put it (its page becomes an ordinary page that keeps the project's tags, repository and code places) and moves its project-scoped memories to the Memory Trash. Deleting a project's lead chat forever deletes only that chat; its run ends and the project stays.

## What you can do

### Create a project

- **New project** (Projects ▾, `/wizard project`, or a chat's menu > Move to project > + New project, which adds that chat): one step. **Goal**, **Done when** (optional: empty = the lead works it out in its brief), **Name** (optional: empty = a short name from the goal; rename later) and **Hand off to a lead** (on: the lead starts reading at once; off: a plain project, Hand off later on the Overview). The goal starts the page's Goals. **Limits** fold as in Hand off.
- **Start from** (optional, top of the form): a Forgejo repo (linked, Code on, optional issue sync), a workspace folder under `Shared/` or one of your chat folders (moved into the project files), an email (named in the Log) or a research run (run and report linked in the Log). A pick fills the empty Name, Goal and Kind: [[Manual/Git forge#CI, milestones and dependencies]].
- **Ask Outis**: "make projects from this page", "sort these notes into projects with tasks". It checks the ones you have, then makes several in one go with goals, card, sections and tasks; one Undo on the call takes them all back.
- Move existing chats in, or start a new chat inside the project: it joins when you send its first message (a **Project** chip above the composer says so; its x makes it a plain chat). That first turn already works in the project's folder.

### Files

- Upload any file (several at once; progress next to Upload). **Unzip** (on) unpacks a `.zip` into a folder, e.g. an Obsidian vault (dot files such as `.obsidian/` skipped). Size and files per upload: Settings > Agent Tools > Files (Max upload size 4 GB, Max files per upload 20000); over a limit nothing of that upload is kept. The same name twice gets "name (2)".
- Open: images and PDFs in a new tab; text files (Markdown, code, CSV, ...) in the text editor (Save or Ctrl+S; Markdown has Preview); others download.
- Edit in image editor: the Gallery's editor; Save writes the project file (formats other than PNG, JPEG, WebP: a new `.png` next to it); Save copy goes to the Gallery.
- A file attached to a message in a project chat is stored once, in the project folder, in `Uploads/<chat> (<id8>)` ([[Manual/Workspace#Chat folders]]): every chat of the project and the shell see it; your uploads stay your own data, "From outside sources" ones stay untrusted.
- Rename (a name or a path inside the project), delete (to the Trash, source "Project files"; Undo or Restore).
- `PROJECT.md` (badge "workspace notes") opens and edits like any text file; it keeps its name and can't be deleted (clear it instead). Last 100 versions are kept.
- **Save to wiki**: a text file becomes a wiki page in the project's wiki folder; any other file is copied to the wiki media folder (default `Attachments/`) with a page that shows (images) or links it.

### Project page and Log

- Sections **Goals**, **Rules**, **Preferences**, **Notes** and **Related**, in that order (a missing one comes back in its place); more sections of your own are kept. Two projects with the same name: the second one's folder is `<name> (<id>)`.
- The page shows the live plan line ("Plan: Shed · 1/2 done" with Open Plan tab), also on the wiki page's card; it is not written into the page.
- Edit shows Goals as a text box; Rules and the rest are edited in the wiki (Open page). If a recap or the agent changed the page meanwhile, Save stops: your text stays, with "Show the new version" or "Save mine anyway".
- **Log**: the newest entries show on the Overview with a box to add one; Open Log opens `Log.md`. Entries look like `- 2026-12-20: Decision: use the 12 V supply (agent)`.
- History, Undo and trust are the wiki's ([[Manual/Wiki]]): a recap or agent write from a chat that read outside content makes the page untrusted until you mark it trusted in the Trust window (a clean chat's write does not); the Rules then stay at their last trusted version.
- **Recap**: the summary model reads a chat of the project and adds short dated lines to the Log; a line already there is not added twice. Empty Goals get the goal the chat names.
- Recap runs on **Update now** (the latest chat) and after `project_recap_every` new messages in a chat.
- A lead step done or a plan change you approve adds one Log line ("Step 2 done: ...", "Plan changed: added ...").
- **Pull into project** (wiki page menu, search results, the tree): pages, files or folders move into the project's folder (links follow) or are linked under Related; one Undo. The agent can only suggest pages: they wait in Needs you and on the Overview, you tick which to take.

### Project lead

- **Hand off** (Overview, or New project): the goal (starts as the page's Goals), Done when (optional) and, folded, **Limits**: hours, turns, **Max chats** (defaults `lead_max_hours` 24, `lead_max_turns` 400, `lead_max_chats` 100: the chats the run may start in all). A lead chat joins the project with the goal as its Goal ([[Manual/Plans and checklists#Goal]]). A project can have several runs at once, each with its own goal, lead chat, plan, workers and limits: **Hand off another run** on the Overview (its **Runs** list shows active ones first, then finished ones with their result; click one to open it). They share the model host's slots evenly. A run that ends doesn't end the project. Review and Wiki structure projects keep one run.
- Outis can propose a lead in a chat; its card's **Start lead** does the same as Hand off.
- **Getting on the same page**: the lead reads the project first. Clear: it writes its **brief** (goal, done when, scope, constraints, assumptions, risks; its goal also on the page's Goals) and plans. Unclear: it asks; answer on the Overview (empty = its assumption), the strip, Needs you or its chat, or **Skip all**. It may ask again; no worker starts before the brief.
- Lost the thread mid-run: **Re-scoping**, new workers wait for a revised brief.
- **Run state**: one badge with one action on the Overview, the lead chat's strip, its Goal tab, Needs you and the phone (Running, Paused, Waiting on you, Waiting for you, Ended; each state and its action: [[Manual/Project progress#Run state]]).
- **Waiting**: tell the lead to hold on while you review something, or let it ask you a question, and it waits ("Waiting for you: ..."): it doesn't go on with the goal, its hours stop, worker results wait. Your message in its chat, your answer or **Resume** ends the wait.
- Archiving the project pauses its runs (they resume after Restore).
- **Wiki structure** (Library > Wiki > Review… > Restructure proposal): questions, then a proposal as Now | Proposed trees; nothing starts before **Start**; **Change**: the lead revises ([[Manual/Wiki structure#Restructure]]).
- **Review: ...** (wiki Review this...): same steps, the brief is the review brief ([[Manual/Wiki review]]).
- The lead proposes a plan (a done-check per step; auto-review approves it as any plan) and runs the work in **worker** chats of the project, each with its own small goal and checklist. It splits work freely: a worker may cover several steps (shown once, "covers 3–5"; the others point to it), a step may have several workers, work outside the plan sits under Other work. Workers are ordinary chats: open one from its step, the Projects menu or the strip. They talk only through the lead ([[Manual/Project progress#Worker messages]]).
- **Message the lead** (Overview, Review tab, or its chat) and answer its questions (one card everywhere: Overview, strip, Needs you, its chat, phone; answered anywhere, settled everywhere): [[Manual/Project progress#Questions and messages]].
- The run checks its own hours and turns (a reached one pauses the run); each worker's Goal keeps its own limits but never past what is left of the run. Workers started or steered after the lead read outside content treat its brief as outside content (actions reviewed).
- In lead and worker chats the chat's own Stop / Cancel controls stop the **current turn only**; only **Stop run** ends the run ([[Manual/Project progress#Run state]]).
- Step states: [[Manual/Project progress#Plain words]]. **Stop run** ends the run (workers stop too; their work stays).
- **Morning report** (08:00 and at run end) on the Overview: [[Manual/Project progress#Overview]]. The plan's note shows a read-only Workers section.
- The lead's tool is `lead_workers` (brief / rescope / start / link / steer / reply / read / stop / list / proposal / wait); a worker gets only its run's `brief`, `proposal` and `message_lead`. Android: same tabs, strip, New project.
- A worker never gets more than the lead turn that started it: from Plan mode it keeps Plan mode's tools ("Plan mode" on its row). A lead that can't start workers is told why (run stopped or goal reached: hand off again; incognito). A turn running when the run pauses or ends hears it and finishes its step or stops cleanly.

### Code

- The Overview's **Code** fold links a project to its code: the forge repository (`owner/name`; checked on the forge when it answers, its default branch filled in), where the code lives, what the agent may do with it, and notes. **Edit** changes it in place; only you can (not the agent, not API tokens).
- **Where it lives**: one row per place: machine (from Settings > Integrations > Machines), full folder path, role (dev, deploy, data, backup, other) and a note. A place can hold a **Claude Code session**: its tmux session name (default: the repo name) and the start commands; the session buttons (Start, Stop, Push the commands) come from Settings > Integrations > Machines and work only for you, by button.
- **Agent's own work** (per project): **None** (it only reads); **Sandbox clone**: **Set up** clones the repo into `repo/` in the project folder with your forge token, makes the project's Python venv and installs `requirements.txt` / `pyproject.toml` dependencies (press again to pull and install again; the output stays under the button); **A folder on the host**: its Run on host calls start in that folder (each still needs your approval as usual).
- Turning on issue sync needs a linked repository ([[Manual/Tasks and calendar]]).

### Sections

- A project switches **sections** on and off with the chips at the top of the Overview: **Code**, **Build**, **Place and time**, **Media and specs**, **Steps** (the Plan and Tasks tabs; a running lead keeps Plan). The **Log** is always on. Hybrid work (an Arduino lamp: case, parts and code) just has several on. New project's **Kind** (General, Code, Build, Hybrid) only switches sections on.
- **Build**: parts (part, qty, need / ordered / have, supplier entity, price, link, note) and purchases (order, cost, supplier, dates, arrived, links to an email, a wiki page such as a receipt, or a web page). Budget, planned (parts), spent (purchases) and left are worked out. Edit one row at a time: the pencil, then Save.
- **Place and time**: the place (an entity), start / target / done dates, people with their role. **Media and specs**: the project's Gallery album (**Make the project album**, then **Add photos** / **Open album**), measurements, specs text, datasheets (Reference shelf cards or any wiki page). 3D / CAD files go in the Files tab (labelled; they download, no preview yet).
- Each section with data is also a page in the project's wiki folder (`Parts and purchases`, `Place and time`, `Media and specs`), rewritten by the app on each change: edit in the project, not on the page. It stays when the project is removed.

### Board

- The board opens as **Cards**, grouped by category. The buttons on top switch to **List** (one row per project; click a column title to sort) or **Wall** (a tile per project: the stronger its colour, the more lately it moved on, or the more work is left; dashed edge = waiting).
- A card shows a short summary, its size (**S** hours, **M** days, **L** a week or more, **XL** many weeks; hover for why), how much is left (open tasks and synced issues, with a done bar), the next step (the lead's current step, else the next task), where it lives (machine and role; a dot shows a running Claude Code session) and the lead's state. A card opens the project's Overview; done and archived projects fold at the bottom.
- **Detailed** adds facts, links and the repository to every card; the arrow on a card opens just that one. Which facts: Settings > Library & Wiki > Projects, **Facts on detailed project cards**: a table of facts by project type (its sections), any fact under any type, "All projects" for every card. A project with several sections shows the facts of each; a fact without data is left out.
- **Bars** at the bottom of a card: the last 12 weeks, a bar a week. Height = Log entries, tasks made or done, commits; coloured = progress was marked that week. The last progress stands at the end. A **dashed card edge** = no progress for 3 weeks or more.
- **Filters** (one button; the count says how many are set) opens: status (**Open** = active and paused; done and archived fold at the bottom), type (the sections a project has on: Code, Build, Place and time, Media and specs; **General** = none), category (a parent such as `Games` includes `Games/Skyrim`), place, tag, machine, size or **Stale** (no progress for 21 days; no activity, where no progress was ever marked); sort by last update, last progress, most to do, size or name. A chip on a card (type, category, place, #tag) picks that filter. The board remembers them. The phone app shows the same cards, filters and groups on the Projects screen.
- **Priority** (flag: low, medium, high), **target date** (the same date as in Place and time; red once it passed) and **Waiting on** (who or what blocks the project, with since when): edit them with the pencil on the card or the Overview; done and archived projects hide target and waiting. The **Waiting** filter shows what is blocked; sort also by priority or target date.
- **Picture**: a thumbnail on the card and the Overview. Pencil, **Add picture**, then pick one from the Gallery or **Upload** (on the phone: from the Gallery). Or ask Outis: "use that render as the project's picture", "use the photo in the project files", "use the main picture of their website"; one **Undo**. Deleting it from the Gallery takes it off the card.
- **Last progress** (on the card and on the Overview): when the project itself last moved on. You or the agent mark it: click it, write what moved on (optional), pick the day. Every mark is kept and gets a line in the Log; **Take the last one back** removes the newest. Talk, planning and tidying tasks never count. The agent marks it when something was made, bought, solved or decided: when you tell it, when a project chat's results go into the Log, and at night from your other chats.
- **Log from any chat**: say in any chat what you did, bought, decided or found out, and Outis logs it on that project. The nightly Harvest reads chats outside projects for the same; when it can't tell which project, it asks in Needs you. Each line links its chat, keeps the why of a decision and what did not work, and has its own Undo.
- Each place on a card shows its machine's online dot, its git state and, with a Claude Code session, its dot and **Start**. A failed reload keeps the last cards under an error line with Retry.
- **Category**: the card editor (pencil) has a Category picker; **Select** picks several cards, then **Move to category…** moves them together (each wiki folder moves; links follow). The default category reads "Projects (default)".
- **Search** finds name, summary, tags, category and place; Enter opens the first card. **Group** by category (nested categories under their parent), type or status.
- **Views**: save the current filters, grouping, sort and layout under a name and switch back with one click (kept on your account, so the phone app has them too).
- **Pin** a card (pin icon) to keep it first, in the board and at the top of the left list. The left list groups projects by category with counts (nested under their parent; a click folds a group; one category alone is not grouped); done projects leave it unless you search.
- **Tags and links** (Overview fold): tags, linked projects (shown on both projects; an arrow tells which one made the link) and linked entities (a client, supplier or place; the entity's page lists the project too). Cards show the links; a click opens the other side.
- **Switch project**: `/project <name>` in the chat box opens it (names complete as you type; several matches open the Projects panel with the words typed; `/project` alone opens it), or **Ctrl+Alt+P** (Settings > Shortcuts), type, Enter.
- The agent writes the summary and size: on each recap, and on **Refresh summaries** (cards with no summary, or older than their project's last activity; once a minute). Edit a card (pencil, or the summary line on the Overview) to write your own; it stays until you clear it or press **Refresh summary**, which asks the agent again.

### Timeline, Ideas, Weekly review (all projects)

All three read the projects' Logs; nothing is entered twice. A Log entry can be corrected wherever it shows: **Fix** (words, kind, day), **Wrong project** (moves it), **Remove**, each with Undo. Indented lines below an entry belong to it and go with it. A progress mark follows its entry: taking the last mark back removes its Log line too. An entry of an earlier day goes to its place in the Log, not to the end.

- **Timeline**: half a year at a time (**Earlier** / **Later**). **Rows**: areas with a bar a week for how much was logged (the coloured part = progress), opened into a row per project with a mark per entry (progress, decision, didn't work, tried, idea, photos, note); a striped line = waiting on something. **Journal**: the same entries as a list by week. Search looks in project names and entries; the **Area** filter narrows it down. With more than 15 projects the areas start folded.
- **Ideas**: every idea from your chats and Logs, across projects, grouped into **topics**. A topic is a project of its own (category Ideas), so it has notes, chats and a Story; it is not on the Board. New ideas wait under **Not sorted yet**; the agent suggests a topic (after a Harvest that found ideas, or **Suggest topics**), you press **Add there** or pick another. The idea stays in its project's Log too. **Make a project** starts one from a topic's ideas, **Write it up** opens the topic's Story. An idea of no project: **New idea**.
- **Weekly review**: what was logged since the last review, to correct what is wrong, and up to five projects without progress for 3 weeks, the longest first: **Keep** (stays active; asked again after `project_quiet_again_days`), **Pause** or **Done**. **Review done** starts the next week.
- **Review projects one by one** (Weekly review, **Review…** on the Board, or **Review picked** after Select): pick all, due, a status, a category, those without progress or missing details. Each project opens with its details as fields that save as you change them. **Looks right, next** marks it reviewed today, **Skip** leaves it. A few questions may appear beside it; there is no need to wait for them. Stop any time: Review… carries on where you left off.

### Story

- Why, what I tried, what didn't work, decisions and why, the result, ideas that came out of it: from the page's Goals and the Log. Best photos come from the project's album, favourites first.
- **Missing for a write-up** names the gaps: no reason written down, something made without a photo (projects with Build or Media on), questions a draft raised. **Answer** writes it into the project, **Add photo** puts it in the album, **Skip** drops it.
- **Draft write-up**: the agent writes a page into the project's wiki folder from the story and lists what it could not tell as questions. Each draft is a new page; yours are never changed. Nothing is published: move it to your website or wiki yourself.

### Weekly next steps

- Overview > **Weekly next steps** (tick, day, time; off by default): once a week the agent reads the project page, the Log, open tasks and issues, parts and dates, CI and milestones, then updates the board card (yours stays), proposes the next steps as task cards in the project's **Review chat** (a task is added only when you save its card) and adds a Log line. **Run now** runs it at once. It is the built-in `project_review` automation (Automations window, one per project).

### Session summaries from Claude Code

- A Claude Code session on one of your PCs can post its summary to the project's Log when it ends: install the hook from `scripts/machines/claude-code-log-hook/` (steps in its README) with an API token that has only **Session log** (`log:write`, [[Manual/Integrations and skills#API tokens]]).
- The project is the one whose location (Code > where it lives) on that machine holds the session's folder; the deepest location wins. The text is outside content: the Log line ends with "(Claude Code on <machine>)" and the agent never takes it as your instructions. A Log line holds up to 600 characters; set `chat` in the hook config to get the whole summary in a chat too.

### Lifecycle

- **Activity** is a chat message in one of its chats, a file change (yours or the agent's), a Log entry, an edit in its wiki folder or adding a chat. Making the project counts until something else happens. It shows as "Active ..." and in the board's Stale filter; a quiet project is never archived on its own.
- **Archive** (menu **Archive…**) is yours alone: projects are never archived automatically. The dialog lists the project's files sorted, each with a picker (below); Archive keeps them first: repositories pushed to the forge (or a git bundle), knowledge copied into the wiki folder's `Files/`, the rest zipped into the archive folder, rebuildable folders (environments, `node_modules`, caches, build output) removed. These are copies: the project's folder keeps its files, so **Restore** brings back a working folder; rebuild the removed environments when you need them. Edits never committed and stashes are not pushed (no commits are made of them); they stay in the folder. A Log line says where things went ("Project archived, files kept: ..."). If a push, copy or zip fails the project stays active and shows in Needs you ("Projects not archived or deleted") with the reason.
- Archived: read-only (no uploads, edits or new messages in its chats), hidden from the menus, its chats archived. **Restore** makes it active again (its chats and their upload folders come back; counts as activity). Archiving again after a Restore keeps only what changed since (a changed note updates its wiki copy).
- Archived for `project_delete_days` (30): it moves to the **Trash** (safe: its files were kept when it was archived). From `project_warn_days` (5) before that you get a notification and the Archived list marks it.
- **Delete** asks what happens to the wiki folder: keep it (default), move it to `Archive/Projects/`, or delete it too (wiki Trash; Undo or restoring the project brings the folder back). A kept folder stays as ordinary wiki pages once the project is gone.
- The same dialog lists the files sorted for when it is deleted for good, each with a picker: **Push to the forge** (git repositories: every branch and tag; edits never committed are not kept, files git doesn't track go into the zip; no remote: a new private repo on your forge, or a git bundle in the archive when no forge is set), **Keep in its wiki folder** (photos, videos, documents, logs, CAD / 3D files, notes: into `<folder>/Files/`), **Zip into the archive** (everything else: one zip in `Shared/Archive/`, `project_purge_archive_folder`), **Remove** (environments, `node_modules`, build output, caches). The sort goes by what files are (a `.git` folder, a `pyvenv.cfg`, file types), never by their names; for a file of an unknown type the agent suggests a group. The Trash's **Delete forever** shows the list again. A project archived before keeps only what changed since its archive (normally nothing: archived is read-only). Nothing is removed until every push, copy and zip worked; if one fails the project stays in the Trash and shows in Needs you ("Projects not archived or deleted"). The automatic clean-up uses your choices, else the sort.
- In the Trash the folder leaves the workspace; Undo / Restore brings it back archived with a fresh period. Emptying the Trash, Delete for good or `trash_keep_days` deletes the project with its chats and files.
- Per project (window **...** > Keep how long...): days archived before the Trash; empty = the setting, 0 = never.
- Archived: the status line says when it moves to the Trash, and a read-only banner has **Restore**.

## Agent tools

- A project chat starts in the project's folder `/workspace/Projects/<id>/`: relative paths, `ls` / `grep` without a path, the shell's working directory ([[Manual/Files and shell]]). The context message names the folder. `/workspace/Shared/` is for every chat; another project's or chat's folder is reviewed, also for reads ([[Manual/Safety and approvals#Chat folders]]).
- The admin's chats, shell and Workspace window see every project folder under `Projects/` (shell: admin only); other users reach only their own.
- Each turn the agent gets the project name, its wiki folder, the page's Goals and the newest Log entries, the lead plan line and its current step during a run, `PROJECT.md` and the file list (rules come with the always-on rules).
- With a Code section set, each turn also gets a short **Code** block: repository and default branch, where it lives (machine, path, role, Claude Code session), the agent's work mode and where, the open issue count when issues sync, and your notes.
- `manage_project` works on the chat's project, or on any of your projects by id or exact name (a lead's worker chat only on its own). Archiving, deleting and Code settings are yours, in the app:
  - `list` (`status` active / archived / all): your projects with status, category, size, tags, open tasks, next step and summary, then the wiki's folders.
  - `create`: a project, or many with `projects`: `name`, `category` or `folder`, `goals`, `notes`, `summary`, `size`, `stage`, `tags`, `template` or `on`, `sections` (data), `links`, `tasks` with `task_list`. A name in use is refused. `undo` (run id) or the Undo on the call takes it all back.
  - `update_card`: `name` (renames; the wiki folder follows), `summary`, `size`, `size_reason`, `stage`, `category` or `folder` (an existing wiki folder it takes over), `tags`; a category the wiki doesn't have is made; many with `projects`. With Undo, like `update_section`.
  - `status`: this project's page sections (Goals, Rules, Related), the newest Log entries, `PROJECT.md`, files, card, open tasks, when an archived project moves to the Trash.
  - `update_main` (`goals`): replace the Goals section; page history kept. Keep the user's lines.
  - `log` (`text`, `kind`): one dated Log entry. `recap`: add what this chat did to the Log (same as the Recap button).
  - `propose_pull` (`paths`, `note`, `how`): suggest wiki pages that belong to the project; you approve them.
  - A new one-line goal: `manage_memory add kind=target scope=project:<pj-id>` (lands in `## Goals`); `update_main` goals only to rewrite the section.
  - A new one-line project rule: `manage_memory add kind=rule scope=project:<pj-id>` (lands in the page's `## Rules`); longer, or editing existing lines (rules, facts, decisions): `write_wiki` on the project page.
  - `file_to_wiki` (`path`; `paths`: many): copy project files to the wiki.
  - `move_chats` (`chats`: ids or `current`; `remove`: out of the project): chats into this project, out of any other; one Undo. A running lead's chats stay. Goes through the review.
  - `start_lead` (`goal`, `done_when`, `hours`, `turns`, `workers`): shows a card with the goal and limits; edit them there. Nothing starts until you click **Start lead**.
  - `link` (`target`: a project id, or an entity id or unique name; `note`; `remove`: true unlinks): link this project to another project or an entity; shown on both sides. `tags` (`tags`: list; `[]` clears): replace its tags. `status` lists both.
  - `sections`: sections on and their data with row ids. `update_section`: `on` (which sections are on), or `section` build / place / media with `fields` (budget, currency, place, dates, specs) or `table` + `rows` (no id = add, id = change) / `drop` (row ids).
  - `timeline` (`weeks`, 4): every project's Log lines of that time, and active projects gone quiet. `ideas`: topics and unsorted ideas. `story`: one project's story, gaps, photos and drafts.
  - `change_log` (`line` exactly as in the Log; `text`, `kind`, `progress_on`, `target` = the project it belongs to, `remove`), `sort_idea` (`line`, `topic`: name or id, "" = out), `keep`: each with Undo. `draft_story`: a write-up draft page.
- Reads need no approval; writes go through the usual review ([[Manual/Safety and approvals]]).

## Settings

- `project_delete_days` (30): archived days before it moves to the Trash (0 = never). Projects are never archived automatically.
- `project_purge_archive_folder` (`Shared/Archive`): workspace folder for the zips and git bundles of archived projects and projects deleted for good.
- `project_warn_days` (5): days of warning before that.
- `project_quiet_again_days` (56): days until Weekly review asks again about a project you kept.
- `project_recap_every` (10): new chat messages before an automatic recap (0 = only on demand).
- All in Settings > Library & Wiki > Projects (the gear in the Projects window opens it). The agent can't change them.

## Automations

- **Weekly next steps** (`project_review`, per project, from the Overview; Utility model): card, next-step task cards, a Log line.
- Housekeeping's **Projects lifecycle** option (`housekeeping`, admin, daily 03:15, no model): moves long-archived projects to the Trash (it never archives one). Nothing due = no run row.

## Tips & limits

- The Files tab lists up to 2000 files (the Workspace window shows all).
- Export and import: tick **Projects**, **Chats** and **Wiki** in Settings > Data to keep the chats and the project page with their project. Reset data deletes projects.

## See also

- [[Manual/Project progress]]: the Overview and Plan tab of a lead run
- [[Manual/Chat and personas]]: chats, folders
- [[Manual/Files and shell]]: the agent's workspace
- [[Manual/Context and compaction]]: recap
- [[Manual/Wiki]]: filing into the wiki
- [[Manual/Data and backups]]: export, import, Reset
