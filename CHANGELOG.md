# Changelog

### Version v1.1.1

- Chat button to choose Auto, Ask, Plan, Goal or Research, replaces the Plan button. In Auto the agent can switch by itself, with Undo
- Helpers and goals can work for hours and continue after a restart. Progress reviews replace the time and daily limits
- Connect MCP servers per chat (Connections in the message box menu), with a default per server in Settings
- New project page with Overview, Work and Timeline tabs
- Remove project leads. Existing lead chats become normal chats, reviews and Restructure run in a normal chat
- Add one-off projects, and the agent can delete projects
- One Inbox for Needs you, Messages and Notifications. Questions no longer pop up
- Paused chats are listed on Home with Continue
- The wiki Inbox is filed and cleared every night, with Undo
- Daily / Weekly switch for built-in automations
- Animations: 93 new actions, 265 drawings and 20 rooms
- Nobody chats no longer save slash commands, plans or questions
- Unsent text is kept per chat, and goes back into the box when sending fails
- Easier to read light themes
- Android has the same project page, Inbox, chat button and Connections
- Fix overdue tasks missing in Today, overnight jobs stopping early, and slow permanent deletion of chats
- Many smaller fixes for helpers, reviews and the phone layout

### Version v1.1.0

First release. Changes since [Odysseus](https://github.com/odysseus-dev/odysseus) 1.0.3:

**Agents and chat**

- Add plans that you edit and approve before the agent starts
- Add personas
- Add goals, wakeups and helpers for long work
- Add Lookout, a second model that reviews chats and windows
- Add a weekly System review
- Add a chat queue, question cards, and messages while the agent is working
- Show images, video and audio from tools in the chat
- Summarise long chats at a limit you set

**Projects**

- Add projects with a folder, wiki page, chats, tasks and code repository
- Add project cards, boards, a timeline, stories, ideas and write-ups
- Add a weekly review, and a review of projects one by one
- Add project leads, agents that keep working on a project
- Add your other PCs, to see if they are online and wake them

**Knowledge**

- Add a Markdown wiki that works with Obsidian, with history, graph and daily notes
- Add an inbox for quick thoughts. It replaces notes
- Add memories that end up in wiki pages
- Add entities: people, organisations, places, services, devices and more
- Add nightly collecting and tidying
- Add a reference shelf for PDFs, and your own writing formats

**Documents and media**

- Add comments, versions, sharing and block editing
- Edit Markdown documents as formatted text
- Add export to PDF, Word and LaTeX with equations
- Add Studio for charts, diagrams, animations, sound and video
- Add a view of what takes up disk space

**Email, tasks and automations**

- Add tasks with lists, repeats, checklists and boards, and optional TickTick sync
- Add email rules, scheduled sending, translation and filing into the wiki
- Add automations that run on a schedule, event, webhook, folder or web page. They replace scheduled tasks
- Add one inbox for approvals, questions and results
- Export selected emails as files or PDF
- Ask before changing the calendar from an incoming mail

**Research and web**

- Add research projects with scored sources, drafts and topic watches
- Add a separate web reader for JavaScript pages and PDFs
- Add You.com as a search provider

**Models**

- Add hosts and roles: choose which model does what, with fallbacks
- Add loading, sleeping and settings per model
- Add memory planning for NInfer servers
- Remove local model downloading and serving. Outis connects to your model server instead

**Safety**

- Add automatic review of agent actions, next to approval cards
- Mark web pages, mail and files as untrusted
- Add stored keys that the agent uses but never sees
- Run the agent's shell in its own container with an internet allowlist
- Add Trash and Undo for almost everything

**Apps and setup**

- Add an Android app with notifications, widgets, sharing and offline copies
- Add docked windows, layouts, ten themes and a home page with widgets
- Add set-up wizards and a manual
- Add `SEARXNG_HOST_PORT` and `CHROMADB_HOST_PORT` for port clashes

**Fixes**

- Regenerate, edit and resend no longer delete older messages of a long chat
- Chat tidy only removes empty chats
- Copy chat and Export PDF include the whole chat
- Answers no longer lose text after a "<"
- Tables of numbers no longer count as a stuck model
- Mail servers must show a valid certificate. Add your own with `OUTIS_MAIL_CA_FILE`
- Deleting a mail for good removes only that mail
- A failed archive or move to Spam is reported
- Daily briefs and automations use only their owner's mail account and models
- PDF form checkboxes and field names with accents work
- Equations show in research reports
- Scanned PDFs with CMYK images can be read
- One damaged PDF page no longer hides the rest of the file
- Office files that unpack to a huge size are refused
- Outis stops with a clear message on an Odysseus data folder
- Search in the gallery, visuals and research finds words in any order
- A damaged `auth.json` or lost key file no longer opens the first set-up
- A bad admin name or password in the settings stops the container and says why
- MCP servers no longer see Outis's environment variables
- An MCP tool that is switched off can't run
- Settings can be saved with sign-in off
- Model settings, Account and Users work with sign-in off
- A message sent before a model is set up stays in the box
- The top bar stays clear of the notch in the installed web app
- Kimi Code and OpenRouter now see Outis as the client
- Remove `orjson`, which has known memory safety flaws
