---
area: memory
title: Memory
size_goal_exceeded: "rules and preferences (kinds, anchors, cap, proposals) belong with the rest of memory; it reads best as one page."
summary: "Memories: one-line atoms (fact, pref, rule, target) the AI captures and folds into pages, Memory/Facts.md, the Rules page and your user page, auto-extraction, recall, dedupe, tidy and folding into wiki pages."
---
# Memory

Memories: one-line atoms (fact, pref, rule, target) the AI captures and folds into pages, Memory/Facts.md, the Rules page and your user page, auto-extraction, recall, dedupe, tidy and folding into wiki pages.

## What it is

- Memory = quick capture of one line, folded later into the page it belongs on. Each has a kind:
  - `fact`: a fact (about you, Outis, a thing, a place). Stays phrased as a fact ("Lives in Leeds").
  - `pref`: a preference, how you like things done, one directive line ("Use metric units"): a default the task, a newer instruction or correctness may override (the AI says when it deviates). What the AI picks up from your words or the work is a preference. A preference says what you want, never what a tool can or cannot do: that is a fact about the app, checked again after an update, and a tool's own description wins over any saved line about it. A trusted one goes straight to `## Preferences` on the Rules page ([[Manual/Memory#Always on: Rules page and user page]]).
  - `rule`: a standing order you gave ("Never email clients after 6pm"): always followed; when one blocks the task the AI asks. A trusted rule goes straight to `## Rules` on the Rules page.
  - `target`: an aim of yours or a project's ("Run a half marathon in spring"; not Goal mode). Stays phrased as a fact.
- Optional: `scope` `project:<pj-id>` (holds only in that project: recalled only in its chats; a project rule / preference goes to that project page's `## Rules` / `## Preferences`), `anchor` `tool:<name>` or `folder:<Folder>` (rules and preferences only: `## When using <name>` / `## In <Folder>/` on the scope's page; in a project chat an anchored line goes to the project page unless `scope` is `global`, and then holds only in that project's chats), `subject` (the page it belongs on, `[[Page]]`).
- Stored on one internal wiki page, `Memory/Facts.md`, one list item each (kind, scope, subject in its hidden comment); edits round-trip, a line you type there is a fact.
- "Remember X": one line (a fact, a preference, a rule or a target) -> a memory (`manage_memory add`, `subject` = the page it belongs on when known), folded into that page later; about another person or org -> their entity (`entity_facts`, longer: its notes); more than one line, or the AI is already working on the subject's page -> it edits that page (`write_wiki`).
- Not memories:
  - Other people and organisations: a fact on their entity ([[Manual/Entities]]).
  - Multi-line topic knowledge (places, things, equipment, home detail): a wiki page ([[Manual/Wiki]]).
  - A project's knowledge and history: its wiki folder, page and Log ([[Manual/Projects]]); a one-line rule or aim for it: a project-scoped memory (to `## Rules` / `## Goals`); longer: edit the page.
  - Procedures: a wiki page when only to read. A one-line directive that holds every time -> rule; a multi-step procedure, or a step inside an existing skill's procedure -> that skill (patch) ([[Manual/Integrations and skills]]).
  - To-dos (Tasks) and anything a setting already says (it goes stale).
- Review dates: memories about Outis from Lookout lessons and System review get `review_by` `organise_review_days` (90) out ( `review:<date>` on the page). Weekly Tidy re-checks past-due ones against settings, manual, newer memories: kept (next date), rewritten or deleted, with Undo ([[Manual/Organise]]); outside-content ones only listed. Folded: the page shows as changed since review ([[Manual/Wiki review]]).

## Where in the UI

- Memory stripe icon, `/open memory`, shortcut `open_memory` (unbound by default).
- Tabs: Memories (count), Skills ([[Manual/Integrations and skills]]), Add. The header gear opens Settings > Memory & Skills.
- Memories tab header switch: include memories in chat context (`memory_enabled`, per user). Off dims the panel.
- Chat context pill > Memory extraction: On / Off for this chat only.

## What you can do

- `/memory`: [[Manual/Reference/Slash commands#/memory]]
- `/open memory`: [[Manual/Reference/Slash commands#/open]]
- Shortcut `open_memory`: [[Manual/Reference/Shortcuts]]

### Browse and edit

- Title with count, the include switch and **+ New memory** (Add tab; an empty list offers New memory too). Search memories…, views All and Unfiled (not on a page yet), then a Kinds row (Facts, Rules, Preferences, Targets, with counts; a kind with none is hidden), sort: Newest, Oldest, A-Z, Most sent (N×), Most used (used N), By chat, By chat, newest; Select, **Review…** (walk them through with a lead; quick questions come several to a card, up to 10), **Tidy** (one "Memory Tidy" run: Merge duplicates, Trim / shorten, then Fold into pages; the arrow beside it runs one step). Rows grouped Rules, Preferences, Facts, Targets; a group head folds its group. The window reopens on the chip and sort you last used; search starts empty.
- Click a memory: its detail opens beside the list (a full sheet with Back on a phone; Esc closes). Text and kind save on their own (Saved / Not saved under the box); **True from / until** (Year, Quarter, Month or Day; About = rough) put the memory on the Timeline ([[Manual/Timeline]]); **Lasts** (target: Lasting, or Only its chat when it came from a chat), Open as page (`Memory/Facts.md`), Add to user page (fact), Move to Rules page (rule), Move to Goals (target: dated line under `## Goals` of your user page, or the project page if project-scoped; your click trusts it, the memory leaves), Archive / Restore, Move to Trash; **Tell or ask** ([[Manual/Entities]]): the change in words, saved with Undo. A rule or preference on the Rules page opens with its text, Make rule / Make preference, Open page, Remove and its code check; a folded memory with Open page, Remove from page, Forget.
- Row menu (`...`, long-press, right-click): Edit (opens the detail), Open as page, Select, the move above, Archive / Restore, Move to Trash.
- Move to Trash (one): Undo toast (same id, source kept). Select: tick rows (All), Review picked, Move to Trash (no question; the run popup's Undo brings them back; also restorable in Archive & Trash). A folded memory or a rule placed on the Rules page leaves its page too; restoring puts the line back (if the page changed since, the memory goes back to Facts and folds again). Lines you typed on the Rules page are removed there. Esc cancels.
- Where it came from: every row shows its source: the chat (its title, kept after the chat is deleted: "(deleted)"), an automation, a research run, a skill check, Lookout, an answer to a question, Added by hand, Imported, or Unknown source (saved before sources were recorded). A deleted chat no title survived for reads "Deleted chat 1a2b3c4d (16 Nov 2026)" (short id, first capture date). Sort **By chat** (biggest first) or **By chat, newest** groups the list by chat (research, skill checks, by hand, imports: a group each): "<chat> — N memories" with Open chat, Select all (then Move to Trash) and Forget all (asks with the count; for good, folded lines and page history too, no Undo). Click a row's source: the By chat view at its group. A Projects row filters by project. Quick clean-out of one chat's one-off memories. The AI: `manage_memory sources` (counts per source with keys) and `list source=<key> | this chat | project:<pj-id>`.
- Chat-only targets: [[Manual/Memory#Chat-only targets]].
- Badges: kind (a `rule` listed here came from outside content and waits for your trust: Move to Rules page or mark it trusted), project, archived (never sent to the AI), N× (messages it was sent with), used N (turns the agent cited its `[m:id]`).
- A memory linked to an entity shows its name (click: open the entity); the entity's card lists the memory (click: jump back).
- New since you last looked (not saved by you): **New** / **Changed** chip, count on the Memory stripe icon, a **New** chip that lists only those. Opening it clears; "N new since … · Mark all read" by the title marks all read (Undo). No popups.

### Add and import

- Add tab > Add a memory: text, kind (Fact, Rule, Preference, Target), Add. A rule or preference you add goes to the Rules page at once.
- Import: `.txt`, `.md`, `.pdf`, `.csv`, `.log`, `.json`, `.py`, `.js`, `.html`. Model proposes Suggested memories (auto-extraction's scope); save one, save all, or delete each.
- Export: all memories as JSON. In chat: `/memory add text`, `/memory list`, `/memory search q`, `/memory delete id`.

### Chat-only targets

- A target that only matters in one chat ("in this chat, make the fox wave", cleaning up these memories) is saved **chat-only**: the extractor and the AI set it (`scope: chat`), you set it in the detail (**Lasts**) or on the Add tab (Only the open chat). Recalled only in that chat, never folded into a page. Badge "chat only · until 3 Dec".
- After `memory_chat_target_days` (default 2) it is not deleted: it waits at the top of the list ("Chat-only targets past their date"): Keep for its chat (a few days more), Make lasting, or Move to Trash (Undo). Needs you counts them in its one memory line (no extra notification).
- Deleting the chat for good moves its chat-only targets to the Trash (restorable there).
- Targets saved from a chat before chat-only targets existed get a one-off list ("Targets saved from a chat, before chat-only targets existed"): Only its chat, Lasting (not asked again), or Move to Trash. Nothing is reclassified by itself.

### Tidy, dedupe, conflicts

- Tidy: one "Memory Tidy" run (`memory_tidy`) with a stage per step: Merge duplicates (the dedupe below: merged / removed / conflicts / unchecked), Trim / shorten (below), Fold into pages (below) and Trim rules (always-on rules over their aim: merged, shortened, or moved to their project, a kind of task, a tool, a folder or the wiki; one Undo per change, and Outis leaves a line alone once you undid its change). Activity, popup, one Undo per change and Undo this run; toast if nothing changed. The arrow beside Tidy: Only: Merge duplicates / Only: Trim / shorten / Only: Fold into pages.
- Trim / shorten: the Utility model (Default if unset; background) rewrites long memories (160 characters or more, longest first) shorter: filler, repetition and redundant detail out, every fact, name, number, date and condition kept, same kind. A no-loss check (exact numbers, dates, links, then one model pass per batch) refuses a shorter text that drops anything; that memory stays as it was. Outside-content (untrusted) memories are left alone. Each change has its own Undo in the run. Memories have no count or size cap: Tidy keeps them short instead.
- Merge duplicates (Tidy's first step; also `manage_memory` `dedupe`): the Utility model (Default if unset; sharing: background) judges duplicates in any kind or wording, writes one merged text keeping every detail (least trusted source if copies differ), flags contradictions. Over 60 memories: candidate clusters only (word overlap, vectors), max 8 calls. Undo this run. No model: same-kind text match only ("no model — text match only").
- Conflicting memories card: both memories side by side (Newer / Older) with who wrote each (you, the chat extractor, the agent), when, whether it is trusted, and a link to the chat it came from. Keep newer, Keep older, Both are true settle at once (toast with Undo; Undo brings the pair back as a conflict). Merge into one, or your own words in the box ("both true, but the first was before 2024", "neither, it's Gdańsk"), go to the model with read-only tools (wiki, notes, memory, entities): it rewords one or both, merges them into one, or replaces them, as one change with Undo; when it is unsure it asks back on the same card. Needs you > Memories to settle, and conflict questions under Questions about your notes, open this card.
- Memories that contradict a page (fold): the memory beside the page section with the reason; Page is right (memory to the Trash, Undo), Add memory to page, Fold again later, Open page, or say what is right in your own words (the same model round; it may correct the memory first).
- **Questions** (beside All and Unfiled; a tab on the phone) lists everything Outis is not sure about in your memories, put-off ones too, until answered or skipped.
- Question cards about a memory (Needs you > Questions about your notes, the dashboard, the question stack) have a folded **Details** row: the memory's text, kind, writer, date and trust (both memories for a conflict).

### Fold into pages

- Nightly after Harvest, on Tidy (or its Only: Fold into pages) or `manage_memory fold`: each trusted fact moves into the wiki page section it belongs on, or a new page for its subject. What finds no place at first gets a second look in the same run over the whole wiki's pages. What is still left shows why under Unfiled (waiting for your answer, your trust, its page, or no page found) and is tried again each night. The line gets "(as of <date saved>)" and a hidden `<!-- from:m:<id> -->`. Trusted rules go to the Rules page, targets under `## Goals`. A project memory folds only into that project's pages. A fact about one of your people or orgs can fold into their entity page (own, not shared).
- Never: untrusted memories or pages, a page edited in the last 10 minutes (next run), the Rules page, internal folders (Memory, Skills, Manual, Plans, Research, Daily, Notes, Templates), Reviews, app pages (folder notes, prompts). User and project pages take folds (summary kept current). A rule or target waits as a memory while its page is untrusted. Change reviewer (`organise_hunk_review`) and code checks (no link or web address lost or added) apply.
- Contradiction: a change keeps the old value on the line (`(as of <date>; was <old> until <date>)`), a correction replaces it; unsure: a card "Memories that contradict a page" (also in Needs you): Page is right (memory to Trash), Add memory to page, Fold again later.
- Undo (per page change, or the run): Activity. Folded memories (rows in the list, last 90 days): Remove from page removes its line (Undo), Forget also purges page and memory history (no Undo); `manage_memory delete` of a folded id removes its line.

### Auto-extraction

- After every 4 new messages in a chat (`MEMORY_EXTRACT_EVERY_MESSAGES`), the task model saves up to 3 memories (`MEMORY_EXTRACT_MAX_PER_CHAT`) from recent messages: durable knowledge on any subject (you, your people, home, things, devices, places, projects, work, topics, tools, services, how things are done, Outis), each with its page as subject. Never chatter, one-off task state, secrets or general knowledge. Model only.
- Routed as "Remember X"; preferences and targets from your words or the work (repeats, outcomes, failures) are saved directly (a rule only when you gave a standing order), a found preference marked "inferred by chat extractor" (or harvest, lifting, Lookout), with an Activity run (Undo). From outside content: not always on until trusted. Only a to-do is proposed (Lookout, Needs you).
- Off when: Settings > Memory & Skills > Auto-extract memories off, chat's Memory extraction off, or a Nobody chat. Messages sent while off are never extracted later. A failed pass is retried next turn.
- A pass that saved memories or entities, or failed, is kept as a run of the built-in "Memory: Extraction" (`memory_extract`, Running > Activity > Background): its steps show the model call (model, tokens, time) and each memory it added. Passes that saved nothing leave no run.
- Same pass feeds entity extraction ([[Manual/Entities#Extraction]]): facts about other people / orgs go there.
- Each item says what it is about (you, the world, how Outis or its tools behave, or this chat's work in progress). Work in progress is never saved. A fact about Outis's tools is kept only when you said it or a tool result in that turn backs it, and it records the app version it was saved under: after an app update the agent sees it marked "saved before an app update: recheck" until it is edited.

### Recall into chats

- Each message gets the fact and target memories that match it well enough (meaning + keywords), no count or size limit: [[Manual/Memory#Retrieval rules]]. A project-scoped one only in that project's chats; a chat-only target only in its chat.
- No memory is sent with every message; rules are never recalled, they are always on ([[Manual/Memory#Always on: Rules page and user page]]).
- `/attach` can pin a memory to the next message as a reference chip: [[Manual/Chat and personas]].

### Profile

- Your profile is the `summary` of your user page (`Profile/<your name>.md`, `Profile/Me.md` without a login), sent as "About the user": name, location, language, work. Edit it in Settings > Memory & Skills > Your profile or on the page itself. How you like answers is a rule: one line on the Rules page.
- Suggest from memories drafts it from your trusted, often used fact memories about you (no subject, or your user page as subject; facts about Outis or a topic stay out; never applied on its own); Save profile writes the page.
- Row menu > Add to user page appends one fact to the summary, then archives the memory (no double injection). Targets and rules never go to the summary.

### Retrieval rules

- Settings > Memory & Skills > Memories (Advanced) (admin only, applies to everyone): the `memory_*` knobs below. The gear of `manage_memory` (Agent Tools) shows this card and Semantic search.
- Test what the AI would see: a sample message shows the always-on set (rules, project rules, user summary), memories, wiki sections, possible entity matches and skills (rank, which search found it), near misses and why, estimated tokens per kind. Nothing saved.
- Semantic search (admin): one switch per use. Memories (`memory_vectors`): ChromaDB vector index, off = keywords only. Wiki pages (`wiki_vectors`): page sections embedded for wiki search, off = full text only. Tool suggestions (`tool_vectors`): semantic tool index, off = keyword hints. All three off: ChromaDB and the embedding model never load.
- ChromaDB down: memories fall back to keywords; the index reconnects by itself (at most every minute, `CHROMA_RECONNECT_SECONDS`), no restart.

## Agent tools

- `manage_memory`: [[Manual/Reference/Tools#manage_memory]]

### manage_memory commands

- `action`: `list` (`kind`; folded memories and placed rules / preferences too, marked with their page), `search` (`text`: words, or ids `m:<id>`, several comma-separated), `add` (`text`, `kind` fact / pref / rule / target, `scope` global, `project:<pj-id>` or `chat` (a target only for this chat), `anchor` `tool:<name>` / `folder:<Folder>`, `subject`; over about 2.5k always-on characters a rule / preference still saves and the result suggests consolidating; `items` for many, at most 50 per call, `MEMORY_ADD_LIST_MAX`), `edit` (`memory_id`, `text`), `delete` (`memory_id`, `ids` for many; to Trash; a folded memory: its line leaves the page, restore puts it back; no id = refused with the closest ids), `dedupe`, `fold` (`memory_id`: ids, comma-separated, else every trusted memory not folded yet). Any other kind is refused.
- What goes where ("Remember X", not memories): [[Manual/Memory#What it is]].
- Memories the agent or extractor saved are not treated as user-written for approval checks: [[Manual/Safety and approvals]].

## Settings

- All keys below: [[Manual/Reference/Settings#Memory & skills]]

| Key | UI label | Default |
|---|---|---|
| `memory_min_vector_score` | Minimum relevance (meaning; same scale for every embedding model) | 0.45 |
| `memory_stale_days` | Auto-saved memories stale after (days, 0 = never) | 180 |
| `memory_dedupe_turns` | Memory: don't repeat a memory for (your messages); 0 = resend whenever it matches | 0 |
| `memory_chat_target_days` | Memory: chat-only targets last (days, 1-3) | 2 |
| `memory_vectors` | Semantic search: Memories | on |
| `wiki_vectors` | Semantic search: Wiki pages | on |
| `tool_vectors` | Semantic search: Tool suggestions | on |
| `knowledge_word_only_floor` | Word-only matches: minimum meaning (0-1, 0 = off) | 0.2 |
| `knowledge_lifting` | Learn rules, skills and pages from what repeats ([[Manual/Organise]]) | on |
| `memory_ask_check` | Ask me to check new memories: all / outside / off ([[Manual/Trust]]) | all |
| `memory_digest_when` | Notify about new memories: at most every 15 minutes / once per run | minutes |

- Which memories a message gets: the message and your previous 1-2 messages in this chat (never other chats) are searched apart and merged, the message counting double. In when meaning is close enough (`memory_min_vector_score`) or it shares a distinctive word (with an embedder a word-only match needs some meaning too: `knowledge_word_only_floor`); ranks fused (RRF). No count limit: every match, best last (nearest your message), with its id (`[m:1a2b3c4d]`). A set over one tool result spills to a chat-folder file; the agent gets the best part + path (`read_file`).
- No word lists: no text ever skips or boosts recall. Skipped only for slash commands, approval continuations, tool-only turns, Nobody mode, research spin-offs.
- Stale (old auto-saved, rarely sent): lower rank.
- Shown / used: each turn records which memories, wiki sections, related pages, how-to lines, entities and always-on rule lines were sent (not the skills index) and which the agent used (opened, or cited the exact handle: `[m:id]`, `[[Page#Heading]]`, entity or skill link, tool argument equal to id / name). Nobody mode records nothing.
- Per-user switches: include in context (Memory window header), Auto-extract memories (Settings > Memory & Skills).

### Always on: Rules page and user page

- Special pages, known by where they live (hidden folders: show all files to see them in the wiki tree; created when missing):
  - The Rules page, `Profile/Rules.md`: `## Rules` (musts) and `## Preferences` (defaults), one directive per line, each with "(as of date)". A trusted rule / preference memory lands here at once. Lines before any heading, and other headings you add, count as rules. Anchored sections: `## When using <tool>` (sent only in turns that offer that tool; a tool family name such as `email` works too; `### Preferences` under it, or a `<!-- kind:pref -->` comment on a line, marks preferences), `## In <Folder>/` (added once per message to the AI's first wiki result in that folder), `## Preferences on request` (a `### <name>` per kind of task, also for rules: only the names are sent; the AI opens the one that fits before such a task). An entity page's own `## Rules` section is read only when you @-pick it or the AI opens it.
  - Your user page, `Profile/<your name>.md` (`Profile/Me.md` without a login): who you are; its `summary` is "About the user".
  - A project's page, `<Category>/<Project>/<Project>.md`, made with the project (`## Goals`, `## Rules`, `## Preferences`, `## Notes`, `## Related`; history in `Log.md` beside it) and moved with its folder; its `## Rules` / `## Preferences` hold project rules and preferences. New pages about a project go in its folder; other new pages go in their area's folder next to the nearest subject page, or `Knowledge/`.
- Every chat starts with the Rules page's rules and preferences (and the `When using` sections of the tools offered), then, in a project chat, that project page's. The AI is told: rules first, then preferences; narrower (tool, folder, project) before wider; newer before older. Nothing else is always on; the Rules page is never a wiki recall hit.
- Size: aim for about 2.5k characters of always-on rules and preferences, a rule of thumb, not a limit (Memory window shows "Always on: n characters, aim for about 2.5k"). Nothing is ever refused or cut: over it, the AI's write still saves and it is told to consolidate (merge overlapping lines, move rarely needed ones to `## Preferences on request` or a `When using` / `In` section), your own additions show a note, and a System status notification says "Rules and preferences are n chars; aim for about 2.5k" once each time the set goes over (opens the Rules page). While it is over, Tidy works through the lines itself in small batches: lines about one project go to its page, lines for one kind of task to `## Preferences on request`, lines for one tool or folder to their section, plain facts to the wiki; then it merges lines that repeat each other and shortens wordy ones (checked that nothing is lost). Still over, it sorts the lines once more, stricter: only what nearly every chat needs stays always on, the rest goes to `## Preferences on request`. Rules about safety, money, privacy or sending stay always on, and lines you had to correct Outis for are never moved. Undo per change is in Activity; an undone line is left alone from then on.
- Memory window: everything captured in one list, grouped Rules / Preferences / Facts / Targets, each saying where it lives now (Rules page, a project, folded into a page, or waiting); Unfiled shows only what is not on a page yet. Make rule / Make preference moves a line between the sections (page history keeps the old version).
- Lifting ([[Manual/Organise]]) learns preferences, never rules: it asks you (Needs you) before turning a preference you corrected the AI on in 2+ chats into a rule, a rule you keep overriding into a preference, a line set in 2+ projects into a global one, or when two lines contradict (the replaced one is kept as "was ... until <date>").
- Only trusted text is sent: after the agent changes one of these pages having read outside content, the last trusted version is sent until you mark the change trusted in Trust. A rule memory from outside content stays a memory (never always on) until trusted.
- These pages stay at their paths: the AI edits them (edit, replace_section, append) but can't move, merge or delete them; Organise never rewrites their summaries.
- An oversized set is saved to a file the agent can read. Test what the AI would see shows the always-on lines, user summary and pages waiting in Trust.

## Automations

- `consolidate_memory`: [[Manual/Reference/Automations built-ins#consolidate_memory]]
- `memory_extract`: the auto-extraction runs above, in Activity (not in the Automations list): [[Manual/Reference/Automations built-ins#memory_extract]]

### Memory: Dedupe and Memory Tidy

- Seeded "Memory: Dedupe" runs `consolidate_memory` (merge duplicates) after every 5 memories added. "Memory Tidy" (`memory_tidy`) is the Tidy button's run (Activity). Long memories are shortened every night by "Organise: Cards". Manage in [[Manual/Automations and wizards]].

## Tips & limits

- Keep memories to one line each. What must always be known: a rule (the Rules page) or your user page summary.
- Passwords and keys never stay in a memory: the save check moves them to Keys ([[Manual/Keys#Proposed entries]]).
- Too much or off-topic recall: raise the minimum relevance values; too little: lower them, or Test what the AI would see.
- Editing a `Memory/` page in the wiki edits memories; page history can undo changes ([[Manual/Wiki#History and sync]]).

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Entities]]: people and organisations as cards
- [[Manual/Wiki]]: long-term knowledge pages
- [[Manual/Context and compaction]]: what reaches the model
- [[Manual/Integrations and skills]]: skills, the other Memory tab
