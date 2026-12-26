---
area: layouts
title: Layouts
summary: "Settings > Appearance > Layout and Chat, apart from the colour theme: layout presets, chat column alignment, message and composer styles, headers, where windows open, saved layouts, a layout per screen size, /layout."
---
# Layouts

Settings > Appearance > Layout and Chat, apart from the colour theme: layout presets, chat column alignment, message and composer styles, headers, where windows open, saved layouts, a layout per screen size, /layout.

## What it is

- Layout = where things sit and how dense they are: chat column (width, centre / left / right), messages, composer, headers, how new windows open, plus the window arrangement (dock areas, docked and floating windows, the chat's place, the pinned chat).
- A separate choice from the colour theme: picking, resetting or importing a theme never changes the layout, and a layout preset never changes colours, fonts or corners.
- Saved to your account; same on another device. The copy this browser keeps for the first paint is per user, so someone else signing in here never starts with your layout.

## Where in the UI

- Settings > Appearance (`/layout` with no name opens it at the Layout card). Cards: **Theme** (colours: [[Manual/Themes]]), **Layout** (presets, saved layouts, a layout per screen size, Dock areas), **Windows** (every window, its stripe and how it opens), **Chat** (chat area and chat bar switches, Messages, Composer, Recent chats strip; **Advanced**: Chat width, Chat column, Headers, Text-only emojis).

## What you can do

### Layout presets

Click a card (or Tab to it and press Enter) to apply it; the toast's **Undo** puts back what was there. A card shows a sketch; the applied one is marked, `*` when changed since. Keyboard focus stays on the card, row or switch you used.

| Preset | Look |
|---|---|
| Classic | centred 800 px chat, bubbles, no docks |
| Wide chat | 1200 px flat messages (code, tables) |
| Compact | dense lines, slim composer and headers |
| Split | chat beside the Library docked right |
| Right-handed | chat column at the right edge |
| Three columns | chat, Tasks over Notes docked right |
| Terminal | compact lines, full-width bar composer |
| Chat on the side | chat docked left, Library filling the middle |
| Workbench | bottom area with Tasks and Notes, Library right |

- A preset opens the windows it docks. Windows the old layout had docked and the new one does not close (Undo reopens them); floating windows stay.
- Built-ins keep the stripe icons.

### Layout and Chat controls

- **Chat column**: Centre (exactly centred, also beside docks), Left or Right edge of the chat's room (24 px gap; narrow rooms centre again). The plan tab rides on the chat's composer, so it follows a docked chat. Free room beside a centred chat (no dock area there) holds the opened plan (left) and the Lookout popup (right) instead of covering the chat; they slide back when a dock area takes it ([[Manual/Plans and checklists#Where in the UI]]).
- **Messages**: Bubbles, Flat, Compact lines (name in a left column, text beside it; actions show on hover).
- **Composer**: Docked, Floating, Compact (slim), Full-width bar (edge to edge, text lined up with the chat).
- **Headers**: Comfortable or Compact (window headers, chat top bar).
- **Windows** (Settings > Appearance > Windows): a table, one row per window with its **Stripe**, **Opens** (Docked, Floating, Over the chat), **Size** (Small, Medium, Large when floating), **Shown** and an **Open** button; the stripe icon's right-click menu changes the same values. Its first row, **Default**, sets how new windows open: Floating, or Docked (a tool window with no stored place docks in its home area: its stripe side, else the right).
- **Chat width** (Chat > Advanced): a slider whose last step is **Full** (the whole window width, desktop).

### Toasts and the bell

- Toast = short message after an action (Saved, Moved to Trash + **Undo**). Settings > Notifications > **Toasts** > **Position**: Bottom center (default), Bottom right, Top right, Top center. Kept in this browser. Bottom toasts sit above the composer, popups, messenger and phone keyboard; safe areas kept. Phone, bottom: gone after 4 s (6 s with buttons; they stay in the bell) so the last chat lines show; errors and warnings keep their full time; swipe dismisses.
- Stays long enough to read (longer text, longer); warnings and errors longer. Pointer resting on it (desktop), finger holding it or focus inside it: stays. Desktop clicks pass through, except its buttons.
- The inbox bell's **Notifications** tab (the top bar's Inbox: one bell with **Needs you**, one count, [[Manual/Windows and navigation#Where in the UI]]): every toast, newest first, time and the window it came from. Its **Undo** / **Open** work from here for 10 min this page load, once; an Undo that commits on a timer (e.g. deleting an automation run) ends with that timer, here and on the toast. Undo / Open of Trash, Trust marks, chat tool grants, Vault entries, tasks, and Open page / Trust / Settings also work after a reload (7 days, once; one that failed offline or on a server error can be clicked again). Others grey out with the reason (Not kept after a reload / Expired / Already done). **Clear all** has Undo. Kept per user in this browser (max 60).
- Badge = toasts you missed: shown while the tab was hidden or window unfocused, or glanced at (under 1.5 s, no hover / click) unless it was up its whole short life in a focused window. Opening the Notifications tab clears it; missed rows are marked.
- Left a chat while it answers: when the reply is done, Notifications gets "Answer ready in ..." (no toast); opening the row opens the chat.
- **Toast bell** switch (same card) off: the bell shows Needs you only. Reset icon: defaults. Browser blocks storage: choices hold until reload.

### Saved layouts

- Name it, **Save current layout**: keeps the controls above and the window arrangement (areas, tabs, sizes, docked / floating windows and where they sit, the chat's place, pinned chat, New windows open).
- Saving under an existing name replaces it (Undo in the toast). Built-in names are taken. Max 24.
- **Apply** puts it all back; **Delete** has Undo (if a layout took its name meanwhile, it comes back as `Name (2)`). If 24 layouts were saved meanwhile, Undo says so and changes nothing.

### A layout per screen size

- Off by default: one layout everywhere.
- On: Laptop (under 1600 px), Desktop (under 2400 px) and Wide each keep their own layout; when the browser window crosses a size, the old size's layout is kept and the new one's comes back. A device opened at another size gets that size's layout. Off again (Undo in the toast) drops the per-size copies.

### /layout

- `/layout <name>`: apply a preset (id or label) or a saved layout by name. `/layout` alone opens Settings > Appearance at the Layout card; an unknown name lists them.

## Agent tools

- `ui_control` `set_layout` (a preset id: classic, wide, compact, split, right, threepane, terminal, sidechat, workbench, or a saved layout's name): [[Manual/Reference/Tools#ui_control]]. It applies in your browser with the same Undo toast.

## Settings

None. Layout, saved layouts and the per-size switch are per-user preferences, not settings. Toast position and Toast bell are kept in the browser.

## Automations

None.

## Tips & limits

- Phone (768 px and narrower): the presets show, but docks and the chat's place stay phone-shaped; the layout comes back on desktop.
- The arrangement needs room: a window that does not fit beside the chat floats.
- Moving a dock or a control after applying marks the preset changed; Save layout keeps the result.

## See also

- [[Manual/Themes]]: colours, fonts, corners
- [[Manual/Dock areas]]: areas, stripes, modes, the chat in an area
- [[Manual/Windows and navigation]]: windows, fullscreen, quick-switch bar
- [[Manual/Settings overview]]: Appearance
