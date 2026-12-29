---
area: windows
title: Windows and navigation
summary: "Moving around Outis: the top bar (Home, Chats and Projects menus, New chat, chat title, Running, inbox, Lookout, Settings), the Chats window, stripes and Ctrl+Alt+1..9, tool windows (dock, fullscreen, reopen), tab rows and tag strips with More, messenger chat popup, Back, right-click menus, Ctrl+K palette, quick add, shortcuts, guided tours, several tabs and live updates."
---
# Windows and navigation

Moving around Outis: the top bar (Home, Chats and Projects menus, New chat, chat title, Running, inbox, Lookout, Settings), the Chats window, stripes and Ctrl+Alt+1..9, tool windows (dock, fullscreen, reopen), tab rows and tag strips with More, messenger chat popup, Back, right-click menus, Ctrl+K palette, quick add, shortcuts, guided tours, several tabs and live updates.

## What it is

Chat in the middle; tools (list: `/open`) open as tool windows over or beside it. Windows float, dock into areas beside the chat ([[Manual/Dock areas]]), or go fullscreen. Desktop = windows; phone (768 px wide or less) = full-screen sheets.

## Where in the UI

- Top bar, the one nav bar, left to right: **Home** ([[Manual/Home dashboard]]), **Chats ▾** (running and needs-you counts; a dot when a chat finished in the background), **Projects ▾**, **New chat**; the chat's title, model and documents with its ▾ menu and an **X** (close the chat: back to Home) in the middle (while the chat is in the centre, desktop); then **Running** (a popup: Running lists what runs now by project and chat, one row per piece of work, with what it is, state, time, progress and one action such as Stop; **Pause all** holds new work until Resume all; Activity: past runs and jobs; live count, red dot while something waits on you; its panel button or stripe icon docks it), the **Inbox** bell, **Lookout** (its popup) and **Settings** (menu: Settings, Account, Appearance, Shortcuts). No window icons: windows live on the stripes.
- Chats ▾: filter field (archived chats too), Running, Needs you, Favourites and Archived chips, running and favourite chats, the ones opened lately, recent chats by day; at the foot **Home** (the start page, [[Manual/Home dashboard]]), **All chats…** (the Chats window) and **Archived**. Ctrl+E opens it from the keyboard.
- Projects ▾: a card per project with its latest chats, **New chat** in it and **Open project**; at the foot New project, All projects… (the Projects window), Archived projects.
- Chats window (Chats ▾ > All chats…, its stripe icon, `/open chats`): the full chat manager: folders, sort, Tidy ("Chats Tidy"), Harvest a chat…, rearrange, Select with bulk archive / delete, tag filter. Project and automation chats are not in it: Projects ▾, the Automations window, or search in Chats ▾ (right-click a row there for its menu).
- Messages: opens the Inbox window on the Messages tab; the number counts unread messages.
- Inbox bell: opens the Inbox window with the tabs Needs you, Messages and Notifications; the number counts decisions waiting for you, a dot means unread notifications: [[Manual/Inbox and decisions]].
- **Connection lost, trying again** under the top bar: Outis has not answered for a few seconds. Clocks and "running" marks stand still until it is back; the line goes away by itself.
- Tool window header: drag to move, Settings gear (tool's Settings page), dock, fullscreen, close (X).
- Dock stripes: icon bars on the edges, the home of every window: each window has one icon on one stripe ([[Manual/Dock areas#Edge stripes]]).
- Messenger pill: workspace bottom-right (phone: slim bar) while a tool covers the chat.
- Ctrl+K palette: Ctrl+K (no Search button). Finds items with all your words, in any order; exact matches first.
- Settings > Appearance: Theme, Layout, Windows (every window, its stripe and how it opens), Chat (chat-area parts, chat-bar buttons). Settings > Shortcuts: rebind keys.

## What you can do

### Tidy and Review in list windows

- Memory, Wiki, Notes, Documents, Skills and Entities show the same two verbs right after Select, at every width (labels fold to icons in a narrow window):
  - **Review…**: one dialog everywhere: which items (a filter with counts) and how (walk them one by one with the agent; Wiki: or a restructure proposal; Skills: or check for updates). Windows without a review list (Notes, Documents) have no Review….
  - **Tidy**: one recorded run of that window's basic upkeep (tooltip "Tidy: <steps>"), a stage per step, every change with its own Undo and Undo this run in Running > Activity. The arrow beside it lists "Only: <step>" to run one step. Chats (sort menu) and Research (Topics list) have the same Tidy.
- **Select all matching** (Select mode): every item the search and filter match, not only the rows on screen (up to 200); the Select bar's actions (tag, move, archive, harvest, review, Move to Trash) then work on all of them, with a preview and Undo where they change many.

### Open and close tool windows

- Click its stripe icon (or pick it in the Windows menu). Desktop rule: closed > opens; open but covered > brings to front; open and visible > closes.
- `/open <window>` opens one from chat; `/open` alone lists every target: windows + views calendar (in Tasks), documents, archive, trash (Library tabs). Settings: `/settings [page]`, Theme: `/theme`. Link `#<window>` or `#open=<window>` (chat, notification, address bar) opens it too.
- Close keeps state: scroll and typed text return on reopen. After reload, open windows reopen in place.
- Escape closes the front window's top layer only (menu, dialog, card or detail, Select, then window); in a text field it first leaves the field. Focus returns to the launcher.
- A window opened while you type (composer, `/open`) or from a launcher or shortcut takes the focus (its active tab; phone: the window itself, no on-screen keyboard), so the first Escape closes it.

### Stripes and the Windows menu

- Default stripes: left top Library, Memory, Entities, Skills; left bottom Projects, Workspace (and Automations, Trust while the bottom stripe is off); right top Email, Tasks, Notes; right bottom Research, Studio. Bottom stripe on (Settings > Appearance > Dock areas > Bottom stripe): Automations and Trust sit there. Skills shares the Memory window: its icon sits beside Memory's and switches the window to Skills.
- Hover an icon: its name and shortcut. Ctrl+Alt+1 to 9 open (or close) the first nine stripe windows in stripe order, left stripe first (Alt+digit alone switches browser tabs on Linux).
- Windows menu: Settings > Appearance > Windows on desktop; on a phone the top bar's Windows button, with **Home** and **Running** first (live count, opens as a sheet; the button has a dot while anything runs). Every window by stripe group, with its shortcut, then windows on no stripe.
- Chat ▾ menu: Rename, File chat, Copy, PDF, Delete; in the top bar also Move the chat (centre or a dock area), Model, Nobody mode. A docked chat keeps its own header and dock button.

### Window order

- Click or tab into a window, drag its header, click its launcher (when covered) or pick it in Ctrl+K "Open windows": to the front, docked and fullscreen too; one clicked later floats over a fullscreen one.
- Settings reopened (cog, `/settings`, agent) comes to front.
- Always above every window: messenger, after-action popups (Tidy, filing, bulk Select actions), Lookout popup, menus, dialogs, wizards, toasts, confirm prompts.
- Phone: the top bar stays above every window. A window hidden under another comes forward from the Windows menu.

### Tab rows and tag strips: More

- Window tab rows (Library, Tasks, Studio, Research, ...) and tag / filter chip strips (Notes, Memory, Gallery tags, Trust, Automations, Calendar filters) stay on one line. What does not fit goes into a **More** dropdown at the row's end; More shows only while something is in it.
- The active tab or picked chip stays in the row; pick one in More and it moves into the row. More is marked when a picked chip is in the menu.
- Over 8 items: a filter field on top of the menu (typing on an item goes there too). Opened by touch, the menu takes the focus, not the field (no on-screen keyboard).
- Keys: Down arrow (or Enter / Space) on More opens it; arrows move, Home / End jump to first / last, Enter picks, Esc closes back to More; Left arrow on More goes to the last visible tab.
- A removable tag (Gallery tag, active filter) keeps its × in the menu: click × or press Delete on the item to remove it.
- A narrow docked window shows tabs icon-only (name on hover) and still puts the rest into More.

### Dock and tile

- Drag header to a stripe, a side edge or a docked group: docks there; chat makes room. Tabs, splits, modes, top / bottom areas, the chat in an area: [[Manual/Dock areas]].
- Drag header to top edge: fullscreen.
- Drag away: floats again at its old size.

### Fullscreen

- Header fullscreen button, or Ctrl+Alt+Enter (front window). Leave: double-click or drag the header.
- Fullscreen fills the workspace under the top bar, between the dock stripes. Reopens fullscreen if it was.

### Quick-switch bar

- Desktop. While a fullscreen window hides another, a bar along the workspace bottom lists them (front highlighted, hidden in italics). Click = to front; arrow keys move along it.
- Settings > Appearance > Windows > Open-windows bar and pinned chat: Quick-switch bar on/off; Bar space: Reserve space (windows and chat end above it) or Auto-hide (slides in at bottom edge); Show the bar: Only when a window is hidden, or Always (taskbar of every open window). Reset icon: defaults, Undo. Saved with your window layout.
- Messenger pill and corner popups sit above it.

### Messenger chat

- While a fullscreen tool (phone: any tool) covers the chat, chat shrinks to a pill showing latest reply and unread dot.
- Open it: latest messages, live, own composer. Sends only its text; main composer draft, attachments, files stay put.
- Escape collapses it. "Open chat" leaves fullscreen (phone: tools step back) and focuses the chat.
- Also while the chat is a hidden dock tab. Pin (desktop): the chat stays in a resizable corner while windows cover it ([[Manual/Dock areas#Pinned chat]]).
- X: closes the chat like Chats ▾ > **Home**: start page ([[Manual/Home dashboard]]), chat and unsent text kept; no "bring the document" question. Pill hides until a chat opens or fullscreen ends (then: start page).

### Back and Forward

- Browser Back, Alt+Left, mouse back button, phone back gesture: step back through in-app steps (window opened > closes; chat switched > previous chat). Forward redoes. Works after reload; Back from the first step leaves the app.

### Right-click menus

- Right-click a row or card = its "..." menu: chats and folders, notes, wiki rows, documents, email cards, entities, memories, gallery photos and albums, skills, research, automations and runs (+ group headers), tasks, Trash, group presets.
- Rows with buttons, no "..." menu, list those buttons: Settings lists (users, Cloud APIs, MCP servers, tokens, webhooks, hosts, email accounts, integrations, Backups, Wizards), Lookout cards, persona picker rows.
- Text fields: Cut / Copy / Paste / Select all.
- Shift+right-click: browser's own menu. Keyboard: ContextMenu key or Shift+F10. Phone: long-press (~500 ms).
- Phone long-press on Memories, Skills or Tasks cards enters bulk select.

### Ctrl+K palette

- Searches chats, notes, wiki, memories, entities, tasks, documents, research, automations; grouped by kind. Lists "Open windows" (pick = to front), then "Windows": every other `/open` target, closed ones too (views as "<window> view"; ones Appearance hides left out); pick opens it.
- Enter: open item in its panel. Shift+Enter or row's Attach: reference chip on your next message. Alt+Enter: quick add the typed line.

### Quick add

- Ctrl+Alt+A: palette in quick-add mode. Type a line, pick what it becomes: Note (a wiki page in Inbox), Task, Memory (Tab / Shift+Tab or type chip; Enter adds). Title = the line (over 80 chars: cut, full text in body). `/note`, `/todo` and `/memory add` save the same way.
- Wiki page goes to `Inbox/` (filed nightly); duplicate memory not saved again; type never guessed from the text.

### Keyboard shortcuts

- Ctrl+Alt+1..9: the stripe windows in order (not rebindable). `search` Ctrl+K palette; `quick_add` Ctrl+Alt+A; `toggle_fullscreen` Ctrl+Alt+Enter (front window); `settings` (Toggle Window) Ctrl+, closes the open tool window, else reopens the last (Settings at first).
- All defaults: [[Manual/Reference/Shortcuts]]. Ctrl = Cmd on Mac. Open-window shortcuts (`open_research`, `open_studio`, ..., one per window) unbound until set, except `open_tasks` (Ctrl+Alt+C).
- Rebind: Settings > Shortcuts, click a shortcut, press keys (Escape cancels); reset icon restores defaults.
- `/shortcuts`: opens Settings > Shortcuts. `/help`: slash commands by category; `/<command> --help` for usage.

### Guided tours

Highlight-and-tooltip walkthroughs (back, next, skip); not on phone layout. Commands: [[Manual/Reference/Slash commands]].
- `/demo` (full tour; needs a model endpoint), `/tour-research`, `/tour-library` (Library + editor), `/tour-theme`, `/tour-settings` (hosts, roles, integrations, appearance), `/tour-studio` (Studio: Create, Edit, Animation library), `/tour-brain` (memories, tidy, skills, settings), `/tour-automations-1` (built-ins, runs, pause), `/tour-automations-2` (adding, managing).
- First open of Library, Research, Theme, Settings, Studio starts its tour once. A one-time tip also explains drag-to-snap.

### Several tabs and live updates

- Open Outis in any number of browser tabs (or a tab and the installed app). Each tab keeps its own open chat, windows, Back steps and composer text; a reload stays on that tab's chat.
- The same chat in two tabs is mirrored: a message sent in one shows in the other and its answer streams there; sending in the second tab while the turn runs queues it (sent at the next step, never a second run); cards answered in one resolve in the other; renames, moves and deletes reach both.
- Windows update live from one change feed (yours, the agent's, background jobs', another tab's or device's): never while you type, hold a click or have a menu or dialog open. An open wiki page you edited shows "Changed elsewhere since you opened it." with Reload / Keep mine.
- A window layout change applies in the other tabs; Lookout and desktop notifications run once per browser, not per tab. After an update every tab offers Reload.

### Phone

- The top bar shrinks to Chats, New chat, Messages, Inbox and Windows (Home, Running, Settings in the Windows menu; Lookout on the composer's cow). Chats and Projects open as full-screen sheets; Back closes them.
- Windows open full screen under the top bar; no stripes or docking.

## Agent tools

- `ui_control` ([[Manual/Reference/Tools#ui_control]]):
  - `open_panel`: open a window or view by its `/open` key (list above; calendar takes view week/month/year/agenda and a date, library a view documents/archive/chats), plus theme, chats (the Chats window) and settings.
  - `toggle`: turn composer tool toggles on/off; `get_toggles` reads them.
  - `switch_model`: the chat's model. Chat vs agent follows the persona ([[Manual/Chat and personas]]).
  - `set_theme` (built-in presets), `create_theme` (custom colors, applied at once), `get_theme`; `set_layout`: [[Manual/Layouts]].
- Agent cannot move, dock or fullscreen windows.

## Settings

None. Key bindings are per user: Settings > Shortcuts, not from chat ([[Manual/Reference/Shortcuts]] lists the defaults).

## Automations

None.

## Tips & limits

- Docking, tiling, fullscreen button, quick-switch bar: desktop only (wider than 768 px).
- Window layout (placements, dock areas, bar options) is saved to your account (not a Settings field); clearing site data keeps it.
- Big windows (Library, documents, Studio, Notes, Calendar, Email, Admin) load on first open; offline once cached. Failed load retries once; still failing: "Couldn't load <window>. Reload to retry" + Reload.

## See also

- [[Manual/Settings overview]]: Settings window, Appearance, themes
- [[Manual/Chat and personas]]: composer, reference chips, `/undo`
- [[Manual/Phone and push]]: phone use, installed app
- [[Manual/Lookout]]: Lookout popup on the focused window
