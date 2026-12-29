---
area: dock
title: Dock areas
summary: "Dock areas beside the chat: left / right (top / bottom optional), tab stacks and splits, edge stripes, docked / floating / over-the-chat windows, the chat itself in an area, the pinned chat."
---
# Dock areas

Dock areas beside the chat: left / right (top / bottom optional), tab stacks and splits, edge stripes, docked / floating / over-the-chat windows, the chat itself in an area, the pinned chat.

## What it is

Desktop window layout (wider than 768 px). Tool windows dock into areas around the chat: left and right always, top and bottom when turned on. Chat makes room and stays centred in what is left. Each area holds up to 3 groups; each group is a stack of tabs. Edge stripes: thin icon bars on the area edges, one icon per window. Notes, the document window and the email beside a document are normal dock-area windows. Phone: unchanged, full-screen sheets.

## Where in the UI

- Stripes: left and right edges of the workspace (under the top bar, inside a docked Lookout), plus top and bottom when on.
- Window header: dock button (panel icon, before the fullscreen button). Document window: both at the end of its tab bar.
- Tab strip: top of a group with 2+ windows.
- Chat: layout button (panel icon) at the top right of the chat; its top bar drags.
- Settings > Appearance > Layout > Dock areas: Top area, Bottom stripe, Stripe icons (size), reset icon; Settings > Appearance > Windows: the windows table (Default, Chat (where it sits), per window Stripe, Opens, Size, Shown), then Open-windows bar and pinned chat (Pinned chat, Pinned chat corner).

## What you can do

### Dock by dragging

- Drag a window header (document window: empty part of its tab bar) onto a stripe or the left / right edge: docks in that area, slot follows the pointer. Full area (3 groups): stacks as a tab.
- Drop on a docked group: centre third stacks it as a tab; first or last third (along the area: top/bottom for side areas, left/right for top/bottom areas) splits a new group before or after.
- Bottom (top) edge docks into the bottom (top) area while it is on. Top stripe on: it wins over top-edge fullscreen (header button still works).
- Ghost preview shows where it lands. Drag a docked window (or its tab) away: floats again, back on screen.

### Groups, tabs, sizes

- Tab strip: click a tab to show it; drag a tab to move that window; X closes it. Left/Right/Home/End move between tabs.
- Hidden tabs stay open: they keep polling and updating until closed; the stripe icon shows them open; clicking it or Ctrl+K brings the tab forward.
- Drag the area's chat-side edge to resize it; drag the line between groups to share the height (width in top/bottom areas). Chat keeps at least 420 px wide, 240 px tall.
- Closed window keeps its slot and tab: reopens there.

### Edge stripes

- Click an icon: opens that window docked on that side; open elsewhere: moves it there; shown tab: closes it; hidden tab: shows it.
- Drag an icon to another stripe: moves the icon (and a docked window) there, where you drop it.
- Right-click (ContextMenu key, long-press): Docked / Floating / Over the chat, Dock left / right / top / bottom, Hide from the stripes, Move up / down, Open in the other half.
- One icon per window, on one stripe: a window docked in an area gets its icon on that area's stripe (a saved layout with a window docked away from its icon is moved on load). Windows hidden in Settings > Appearance have no icon.
- First-run icons: left Library, Memory, Entities, Skills | Projects, Workspace; right Email, Tasks, Notes | Research, Gallery (| = the divider); Automations, Trust on the bottom stripe when it is on, else at the end of the left stripe's bottom half. Skills opens the Memory window in Skills mode; its icon follows Memory's.
- Hover: name and shortcut; Ctrl+Alt+1..9 toggle the first nine in stripe order. The Windows menu lists them by stripe ([[Manual/Windows and navigation#Stripes and the Windows menu]]).
- **Divider** (every stripe; all icons sit together at the top, or at the left on the top / bottom stripe): icons above it open their window in the top half of that side's area, icons below it in the bottom half (top / bottom stripe: left / right half). Both open: the area splits (drag the split); one open: full height. A second icon of the same half takes that slot: the window shown there becomes a background tab (its icon unpressed).
- Reorder: drag an icon along its stripe or across the divider, or drag the divider; keyboard: Alt+arrow keys move the focused icon, arrow keys move the focused divider. An open window whose icon changes half moves with it. Saved per user; the Dock areas reset puts the first-run order back.
- Badges: a stripe icon shows the window's state: the Needs-you count (and Library's new-items count), the running dot (pulsing, e.g. research running), a pulsing dot (research news, new mail on Email), done (green) or failed (red) dot. The icon's label reads them out.
- Icon size: Settings > Appearance > Layout > Dock areas > **Stripe icons**: Small, Medium (default), Large; the stripes widen with it.

### Modes

- Docked: in an area, chat makes room.
- Floating: free window, remembered where left.
- Over the chat: docked geometry over the chat, no room reserved (an area reserves room while one shown tab is docked).
- Set from the header dock button, the stripe icon's menu, or Settings. A closed window keeps the mode for its next open. Notes and the document window dock on first open (Notes right, the document right of the chat) until set otherwise.
- Settings > Appearance > Windows, **Default** row (how new windows open): Docked makes a tool window with no stored place dock in its home area (its stripe side, else the right). Layout presets and saved layouts set the whole arrangement at once: [[Manual/Layouts]].

### The chat in an area

- The chat can sit in an area like a window: chat layout button > Dock left / right / top / bottom, Settings > Appearance > Windows, Chat row, or drag the empty part of the chat's top bar onto a stripe, an edge or a docked group (centre third: a tab with that window; the thirds along the area: a split).
- The workspace centre is then free: a window dropped in the middle of it fills it (more: tabs), or window menu > Fill the centre. Empty: a note with **Chat back to the centre**.
- In a tab stack the chat has no X; while another tab shows, the chat is hidden (replies keep streaming) and the messenger pill takes over. Its tab, its stripe icon, picking a chat, New chat, "Open chat" or Ctrl+/ bring it forward.
- A document opened while the chat is docked fills the centre; the email beside it takes the free side (else a group in the chat's area).
- Back home: chat layout button > Centre, drag it onto the centre, or Settings. The centre windows take the chat's place in its area.
- Wizard side preview: only while the chat itself is at least 960 px wide; else the card stays in the chat.

### Pinned chat

- Messenger pin button (or chat layout button > Pinned chat, Settings > Appearance > Windows > Open-windows bar and pinned chat): the messenger stays open in a corner of the workspace whenever the chat is covered: a fullscreen window, the chat as a hidden tab, or open windows over more than a third of it. Uncovered: it hides.
- Drag its header to another corner (or Pinned chat corner in Settings, Corner in the chat layout menu). Drag the small inner-corner handle to resize (up to the workspace); arrow keys on the handle: Right / Left wider / narrower, Up / Down taller / shorter.
- Escape leaves it open and goes back to the front window. Unpin: the pin button again. Phone: the bottom bar as before.
- The section's reset (Settings > Appearance > Windows > Open-windows bar and pinned chat) turns it off, with Undo.

### Top and bottom areas

- Settings > Appearance > Layout > Dock areas: Top area, Bottom stripe (the bottom area; off by default). Turning one off moves its windows to the left area's end; their icons go back when it is on again.
- Bottom area sits above the quick-switch bar; composer, minimized chips, messenger pill and corner popups stay above it. Top and bottom areas span between the side areas.

### Notes, document, email

- Notes, the document window and Email open side by side, as tabs or splits; no more "one of the two".
- Reply / AI Reply / compose from Email: the email docks across from the document (left by default) for that time only; when it closes it goes back to its own place.
- Document window: fullscreen button and dock button at the end of its tab bar. Library > Open edits inside the Library window as before.

## Agent tools

None. The agent cannot move, dock or fullscreen windows; `ui_control` opens them ([[Manual/Windows and navigation#Agent tools]]).

## Settings

- Not Settings fields: saved per user in the window layout (areas, groups and tabs incl. the chat and the centre, sizes, modes, stripes and their order, the hide switch, stripe icon size, top / bottom on, pinned chat: on, corner, size), same on another device.
- Settings > Appearance > Layout > Dock areas reset: back to defaults (stripe icons Medium too), with Undo.

## Automations

None.

## Tips & limits

- Desktop only; a phone keeps sheets and the layout comes back on desktop.
- Theme always floats; Settings docks right only.
- Not enough room for an area (narrow window): the window stays floating. The chat in an area keeps at least 360 px (240 px tall in top / bottom), the centre at least 420 px.
- Fullscreen leaves the stripes their room; a docked window that goes fullscreen comes back to its slot.

## See also

- [[Manual/Windows and navigation]]: windows, fullscreen, quick-switch bar
- [[Manual/Layouts]]: layout presets, saved layouts, a layout per screen size
- [[Manual/Settings overview]]: Appearance
- [[Manual/Documents and library]]: the document window
- [[Manual/Email]]: reply beside the email
