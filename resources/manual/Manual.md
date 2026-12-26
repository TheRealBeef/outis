---
area: manual
title: Manual
summary: "Map of the app manual: one page per area, plus generated reference pages."
aliases: [App manual, Outis manual]
---
# Manual

Map of the app manual: one page per area, plus generated reference pages.

Terse. Pages are read-only (shipped, refreshed on upgrade); "Make a personal copy" keeps your own notes in Manual/Notes/.

Agent: find the section with `find_wiki` action `manual` (filter `area`, `tool`, `panel`, `kind`, `query`) or search (folder Manual), then read one section: `find_wiki` read with target `Manual/<Page>#<Section>`.

## Areas

- [[Manual/Chat and personas]]: Chats, personas (Settings > Personas; agent or chat mode, Plan), Chat Overrides, the agent loop, attachments, prompt templates.
- [[Manual/Lookout]]: The second model that watches a chat or window and suggests; the Lookout popup.
- [[Manual/Lookout settings]]: Settings > Lookout: feedback types, window actions, triggers, instructions, limits, the System review and the Lookout log.
- [[Manual/System review]]: Lookout System Review: a weekly outside look at how you use Outis (chats, tools, models, automations, knowledge, research, content; admins also logs, hosts, all users): report in the wiki Reviews folder, memories / entities / wiki pages with Undo, setting / automation / skill cards in Lookout.
- [[Manual/Plans and checklists]]: Plan mode, plan cards to approve, the turn's checklist and plan, items the agent adds as it goes.
- [[Manual/Context and compaction]]: Context budget, compaction, recap cards, what the model saw, usage.
- [[Manual/Context settings]]: Settings > Agent Tools > Context: every context budget, trim, compaction and injection limit, with what each gains and costs.
- [[Manual/Wiki]]: The Wiki of linked pages: links, graph, export/import, tidy, bulk edit, filing, daily notes, gallery link.
- [[Manual/Wiki structure]]: How the wiki is organized and how to change it: what goes where, folders, internal folders, folder notes, templates, the Inbox, Restructure (a project lead proposes a structure), folder rename and move.
- [[Manual/Wiki review]]: Reviewing the wiki: each page's review fields (reviewed, rhythm, due, needs more, to-dos), the Review… dialog (walk or restructure, coverage per folder), review slices run by a project lead with your Start, move a section, an area's expects.
- [[Manual/Open items]]: Tasks and questions written in wiki pages: one list per project or for the whole wiki, ticked, answered or scheduled as a Tasks item that ticks both ways.
- [[Manual/Formats]]: Writing guides Outis reads before writing a kind of document; projects tailor them.
- [[Manual/Timeline]]: Dated events, changes, deadlines and goals on entities, projects, wiki pages and memories, with fuzzy dates; Tasks and Calendar items as roll-ups.
- [[Manual/Organise]]: Organise (Tidy): cards, clusters and persona lenses re-file, rename, merge, split, link and rewrite chats, documents, notes and wiki pages on their own; every change has its own Undo; a review jury can undo a clearly worse run; nightly Harvest feeds memories, entities, draft skills and wiki pages from chats, documents, notes, research reports and your sent mail.
- [[Manual/Harvest]]: Organise: Harvest: every night quiet chats, documents, notes, research reports and mail you sent give their new facts, decisions and how-tos to memories, entities, draft skills and wiki pages, each with a back link, the source's trust and its own Undo.
- [[Manual/Organise checks]]: How Organise (Tidy) checks each text change before writing it: code checks, then one short model review per change (accept, reject or fix, with a reason); and how a long Library document is split into part documents with links kept and one Undo.
- [[Manual/Memory]]: Saved memories (about you, how you work, Outis itself; Memory/ pages): auto-extraction, recall, review dates, dedupe, tidy.
- [[Manual/Rule checks]]: Rules about tool calls checked before the call runs; judgement rules go to the reviewer; unclear rules ask you.
- [[Manual/Entities]]: People and organisations: entity pages, @ mentions, extraction.
- [[Manual/Entity sources and links]]: Where each entity value came from, Confirm, Timeline, relation dates, shared-detail links and merge suggestions.
- [[Manual/Tasks and calendar]]: Tasks (optional TickTick integration sync); dated tasks are the calendar's items; subscribed calendars; reminders.
- [[Manual/Lists]]: Lists for tasks (the calendar's items too): colour, icon, folders, sections, order, archive, delete with its tasks, smart lists, list filter and picker in Tasks and Calendar; the same lists as TickTick when connected.
- [[Manual/TickTick sync]]: Two-way TickTick sync of tasks (dated ones with their times), lists, conflicts, offline changes.
- [[Manual/Email]]: Accounts, inbox, reading, drafts and replies, rules, tags, unsubscribe, filing.
- [[Manual/Email jobs and scheduled send]]: Seeded email jobs (summaries, AI replies, translation, tags, calendar items) and the scheduled-send queue: retries, restarts.
- [[Manual/Documents and library]]: Documents, the editor, the Library (archive, folders), indexing.
- [[Manual/Reference shelf]]: PDFs kept as reference (datasheets, manuals, standards, papers): the original in Library > Documents > Reference with its text per page, a wiki card with a page map, page links from wiki pages, how the assistant reads pages and looks at diagrams.
- [[Manual/Research]]: Research runs, reports, findings, sources, topic watches.
- [[Manual/Projects]]: Real projects: files, a wiki home (project page, Log, notes), sections, a board and optional chats.
- [[Manual/Project progress]]: Following a project lead's run: the Overview's progress bar, Now, Since you last looked, plan changes to approve; the Plan tab's Tree and Board, filters, step panel (steer or stop a worker), outputs.
- [[Manual/Automations and wizards]]: Scheduled and event automations, built-in actions, starters, wizards.
- [[Manual/Automation scheduler]]: When automations run: model slots, chat priority, timeouts, missed runs, retries, restarts mid-run, scheduler settings.
- [[Manual/Wizards]]: Step-by-step flows: Set up connects something once (email, TickTick, tool servers, model hosts; /setup); Wizards walk you through things you do again and again (/wizard); Settings > Set up > Wizards shows, hides and presets the wizards.
- [[Manual/Visuals]]: Charts, diagrams, drawings and animations in chat.
- [[Manual/Video timeline]]: Video edit lists (edit_video), the timeline window, renders into the Gallery.
- [[Manual/Camera, sound and style]]: camera moves and parallax, beats and sound effects, effects and hand-drawn finishes, Auto-rig from a picture, motion from a video.
- [[Manual/Media viewer]]: play, step, zoom and fullscreen media; mark a frame and point it out to the agent.
- [[Manual/Storyboard]]: rough panels of blocks you arrange with the agent (manage_storyboard), Send to agent, renders from a board.
- [[Manual/Studio create]]: Studio Create tab: image from a prompt, charts / diagrams / cards from a form, styles, Fill with LLM.
- [[Manual/Animation library]]: Studio's Animation library: every reusable animation item with previews and folders, and the item window (live preview, motions, settings, how it is drawn, Use, Send to chat).
- [[Manual/Web search and watch]]: Web search, page reading, YouTube, weather, page/feed/price/release watches.
- [[Manual/Web reading notes]]: What web_fetch status lines, warnings and read errors mean and what to do; the search procedure.
- [[Manual/Model hosts]]: Hosts, models and roles (main, utility, Lookout, background, vision, image, research, teacher, embeddings), setup, re-index.
- [[Manual/Safety and approvals]]: Approvals and auto-review, safety labels, draft cards, Trash and undo.
- [[Manual/Trust]]: Review every untrusted item, see hidden text, check with a model, mark trusted with Undo.
- [[Manual/Workspace]]: Browse, preview, upload (files, folders, .zip), rename, move, delete the agent's workspace files; clean up chat uploads; hand files to the Library or the agent.
- [[Manual/Windows and navigation]]: windows, focus, tab rows, fullscreen, messenger view, back, menus, quick-add, Ctrl+K, tours.
- [[Manual/Inbox and decisions]]: Needs you, Answered.
- [[Manual/Dock areas]]: Dock areas beside the chat: left / right (top / bottom optional), tab stacks and splits, edge stripes, docked / floating / over-the-chat windows.
- [[Manual/Home dashboard]]: The start page's widgets under the Outis logo: Needs you, Today, Running, Projects, New in knowledge, Mail, Automations, Recent chats, Model hosts, Weather and Quick add; Edit mode shows, hides, reorders and resizes them; per-widget privacy (counts only).
- [[Manual/Phone and push]]: The Outis app and its own connection, the installable web app, the share target, the phone layout, Settings > Notifications (browser, Outis app, email, webhook).
- [[Manual/Settings overview]]: The Settings panel: tabs, sections, reset, what changed, themes, admin.
- [[Manual/Themes]]: The Theme window: ten built-in themes that differ in kind, all WCAG AA readable; colors, style, custom presets, /theme. Layout is its own choice.
- [[Manual/Layouts]]: Settings > Appearance > Layout and Chat, apart from the colour theme: layout presets, chat column alignment, message and composer styles, headers, where windows open, saved layouts, a layout per screen size, /layout.
- [[Manual/Data and backups]]: Settings > Data: export and import your data as a zip, backups kept on the server, Reset data for a fresh start.
- [[Manual/Integrations and skills]]: MCP servers, API integrations, webhooks, API tokens, skills.
- [[Manual/Keys]]: Stored passwords, API keys and SSH keys the agent uses by name, never by value; every use asks.
- [[Manual/Files and shell]]: The workspace folder, file tools, shell and Python, background jobs.
- [[Manual/Git forge]]: Agent git with your Forgejo (projects, token, identity, ssh remotes) and Outis' own source.
- [[Manual/Machines]]: Your PCs and servers: Claude Code, Wake, git state, actions.
- [[Manual/Media and gallery]]: Image generation and editing, the Gallery, vision, speech in and out, transcription.
- [[Manual/Sub-agents and sessions]]: A named model, the teacher (ask_lookout escalate), chats as tools.
- [[Manual/Continuations and helpers]]: Helpers (background sub-agents), pre-armed loops and wakeups that continue a chat, plans that continue by themselves.

## Agent references

What the agent reads before writing code for visuals or documents (`about=manim` etc.); examples run as is.

- [[Manual/Agent/Manim]]: ManimCE by level: the render call, frame units, animations, timing, updaters, MathTex, own code and data, errors.
- [[Manual/Agent/Manim objects]]: Mobjects by name, placing and sizing, groups and paths, your own mobject class.
- [[Manual/Agent/Manim graphs and 3D]]: Axes, plots, areas, number planes, the moving camera, 3D scenes.
- [[Manual/Agent/Animation examples]]: Every verified example page by route, with its about= topic.
- [[Manual/Agent/Pillow]]: Drawing, smooth edges, text, layers and masks, filters, frames.
- [[Manual/Agent/Matplotlib animation]]: Animated plots via Frames or FuncAnimation.
- [[Manual/Agent/NumPy simulation]]: Integrators, particles, grids, fields.
- [[Manual/Agent/outis_anim helpers]]: The sandbox helper: Frames, previews, contact sheets, easing, colours, sprites.
- [[Manual/Agent/LaTeX]]: Maths rules, sandbox packages, export theme classes and macros, TikZ, pgfplots.
- [[Manual/Agent/Lottie and SVG animation]]: Which vector format; Lottie JSON by export, hand and python.
- [[Manual/Agent/Animated SVG]]: SVG Outis writes, raw SVG frames, CSS keyframes and SMIL by hand, SVG from code.

Agent guides: step-by-step procedures by level with calls the agent copies (`about=guides` lists them; the Animation guide is the hub); every call runs as written; a picture under an example shows what it renders.

- [[Manual/Agent/Guides/Making cards]]: Card methods from data, structural variants, one card per row, saved cards.
- [[Manual/Agent/Guides/Card methods of your own]]: A new card method: data shape, layouts of blocks, pick rules, preview, save, use by name.
- [[Manual/Agent/Guides/Looks and saved templates]]: Presets, look mixes, saved looks, templates refilled by name.
- [[Manual/Agent/Guides/Title cards and blocks]]: Title cards, name straps, end cards, bumpers by level, text clips or blocks, series templates.
- [[Manual/Agent/Guides/Choosing the output format]]: Animated SVG or WebP, what keeps raster, drafts, Lottie.
- [[Manual/Agent/Guides/Editing videos]]: Media, edit lists and versions, tracks as layers, every clip field, preview and final, render jobs, several videos.
- [[Manual/Agent/Guides/Exporting LaTeX]]: Themed .tex + PDF exports, themes and variations, editing the sources.
- [[Manual/Agent/Guides/Manim route]]: When to use Manim, levels from a copied scene to own code, into the Gallery, a storyboard or a video.
- [[Manual/Agent/Guides/Code routes]]: Code or not, which library, outis_anim frames and fields by level, storyboard from a script, into a video.
- [[Manual/Agent/Guides/Organising the Studio library]]: Refs, folders, tags, collections, reuse by name.
- [[Manual/Agent/Guides/Using library assets]]: Library items by name: styles, packs, variants, states, views, body plans, prop motions, shadow, attaching props.
- [[Manual/Agent/Guides/Making assets]]: Library assets in three art styles (rounded, simple, professional) from one shared structure: the asset prompt, check sheet, checklist.
- [[Manual/Agent/Animation guide]]: The hub: pick a route, L1 to L4, every guide by route and level, idea to final video.
- [[Manual/Agent/Cutout animation guide]]: Characters acting (cutout recipe), L1 names to L4 own rigs, finishing.
- [[Manual/Agent/Rigs and motion guide]]: Library rigs and motions by name (body plans, prop clips), params, recolour a library asset, map joints, retarget one clip to many rigs.
- [[Manual/Agent/Building rigs and motions guide]]: Build and save own rigs and motion clips (every key, python, by_plan gaits).
- [[Manual/Agent/Faces and lip sync guide]]: Expressions, talking characters, blinks and gaze, visemes, voiced lip sync in edit_video.
- [[Manual/Agent/IK and physics guide]]: Jumps, landings, bounces, settle, look-at, attaching things to parts, IK chains and foot planting.
- [[Manual/Agent/Auto-rig and motion from video guide]]: A rig from a picture, a motion clip from a reference video.
- [[Manual/Agent/Scenes and layers guide]]: Own scenes: canvas, elements, keys, maths, paths, states.
- [[Manual/Agent/Layers and stacking guide]]: Draw order and named layers on every route.
- [[Manual/Agent/Coordinates and placement guide]], [[Manual/Agent/Character and board placement guide]], [[Manual/Agent/Placement details guide]]: Axes, units, turns, placement.
- [[Manual/Agent/Recipes and templates guide]]: Templates, animate modes, Mermaid, recipes from names to own data.
- [[Manual/Agent/Camera and sound guide]]: Follow, framings, camera keys, parallax, beats, markers, sound effects.
- [[Manual/Agent/Effects and style guide]]: Effects and settings, rack focus, style passes, saved stacks.
- [[Manual/Agent/Storyboard and Adjust guide]]: Seed, read, change a board (L1 to L4), render from it, copies and history, after an Adjust.
- [[Manual/Agent/Storyboard blocks and ops guide]]: Every block key, op, layer, path, attach option, limits.
- [[Manual/Agent/Storyboard to video guide]]: Board, panels, timeline, titles and sound, preview and final, round trips.
- [[Manual/Agent/Video sound and captions guide]]: Music, narration, effects, ducking, beats, captions, voices.

## Reference

Generated from the source on every upgrade.

- [[Manual/Reference/Tools]]
- [[Manual/Reference/Settings]]
- [[Manual/Reference/Slash commands]]
- [[Manual/Reference/Automations built-ins]]
- [[Manual/Reference/Wizards]]
- [[Manual/Reference/Shortcuts]]
- [[Manual/Reference/Env vars]]
