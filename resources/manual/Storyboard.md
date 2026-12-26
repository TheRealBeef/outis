---
area: storyboard
title: Storyboard
summary: "Arrange rough blocks on panels, PowerPoint style, so the agent gets the gist of what you want; it reads the board as layout intent and refines from it."
---
# Storyboard

Arrange rough blocks on panels, PowerPoint style, so the agent gets the gist of what you want; it reads the board as layout intent and refines from it.

## What it is

- A storyboard is a list of panels (slides). Each panel has a title, a length in seconds, notes for the agent and blocks. A block is a kind (text, picture, logo, shape, arrow, line, note, group or an element the agent placed), a label, a line on what it conveys, a box, a turn, a place in the stacking order and style hints (colour, emphasis, shape, alignment). It can link to a real thing: an element of the agent's render, a clip of a video, a Gallery picture.
- The agent works with it through `manage_storyboard`: it reads the board (compact JSON per panel, and a wireframe picture when its model sees images), seeds panels from what it made (a visual, scene, recipe, title card or a video edit list: one block per element, placed where the render shows it) and edits blocks and panels itself.
- `draw_custom` and `edit_video` take `storyboard=<id>#<panel>` as layout intent: order, rough placement, sizes and descriptions. The agent refines spacing, type and motion; it places things to the pixel only when you ask.
- Each chat has its own storyboards; a chat in a project uses the project's, shared by all its chats. Boards are files in the chat's or project's folder (`storyboards/<id>.json`); every saved version is kept.

## Where in the UI

- Chat: each storyboard call shows a storyboard card in the chat at that turn: the panels as thumbnails, panel count and last change. It follows later edits in place (one card per board, moving to the latest turn that showed it). Edit (or a panel) opens the editor beside the card; Open storyboard opens the Storyboard window. The window is also in the Windows menu while the chat or its project has a storyboard (`/open storyboard`).
- Project page: a Storyboard tab next to Video when the project has a storyboard; More actions > New storyboard starts one.
- Storyboard window: storyboard picker and New storyboard, Undo / Redo, zoom, Snap, Send to agent; the panel strip on the left; the panel canvas; Add and From the agent; the inspector.

## What you can do

### Panels

- Click a panel in the strip to open it. The buttons under the strip add a panel, duplicate the open one, move it earlier or later and delete it; you can also drag a panel in the strip to reorder.
- With no block selected, the inspector edits the panel's title, length and notes for the agent.

### Blocks

- Add a block from Add (text, picture, logo, shape, ellipse, arrow, line, note, group, character). From the agent lists elements of the agent's render that are not on the panel (put one back) and pictures, animations and videos made in this chat or project (added as picture blocks linked to them).
- Drag a block to move it; drag a corner to resize (Shift keeps the shape); drag the round handle above it to turn it (Shift: 15° steps). Snap lines blocks up with the panel's edges and centre, other blocks and an 8 px grid; Alt or switching Snap off moves freely.
- Shift or Ctrl + click adds a block to the selection; dragging on the empty panel selects every block inside the box.
- The inspector: bring to front, bring forward, send backward, send to back, duplicate, delete, align (to each other, or to the panel for one block), and the label, "What it conveys", kind, colour, emphasis, alignment, shape, box, turn (degrees clockwise), Pivot (the point it turns about: box centre or an edge or corner) and Depth (z: a number, higher in front of the rest of its layer whatever the order, or ground: lower on the panel in front). Unlink drops a block's link.
- Layers: the Layers list (front layer on top) holds background, midground, foreground, top and any you add with New layer. Click a layer's name to put new blocks into it; the eye hides a layer (its blocks are neither shown nor rendered), the lock stops its blocks being picked on the canvas (clicks go to the panel; Tab and Enter skip them too), the arrows move it towards the front or back. Opacity and Blend under the list set the active layer's look (normal, add, screen, multiply, soft light): its blocks draw as one piece with it on the canvas and in every render, as a scene layer's do. A block's Layer field in the inspector moves it to the front of another layer. Front / back / forward / backward move a block inside its layer.
- Keys: Delete removes, Ctrl+D duplicates, arrows nudge (Shift: 10 px), Ctrl+] / Ctrl+[ forward / backward (with Shift: front / back), Ctrl+Z / Ctrl+Shift+Z undo / redo, Ctrl+A selects all, Escape clears the selection (a second Escape closes the window).
- Keyboard only: Tab into the canvas lands on the selected block (or the first); Tab / Shift+Tab move between blocks, Enter or Space selects the focused one (Shift adds it). A dashed ring shows focus, the solid accent ring the selection. F6 / Shift+F6 jump between the canvas, the inspector, Add and the panel strip. In the strip, arrows, Home and End switch panels. With a block selected, its timing bar is a slider: arrows move its start by 0.1 s (Shift: 1 s); the end grip sets how long it holds. Screen readers hear what was selected, where a nudged block ended up and which panel is open.

### Characters (cutout)

- Add > Character puts a rigged character on the panel (the asset library's characters, animals, objects and plants in the default art style, or your saved rigs); where its box's bottom edge sits is where it stands, its height is its size.
- Select it: dots appear on its parts. Drag a dot to turn that part about its joint (Shift: 15° steps); zoom in when the dots sit close together. The inspector picks the rig, which way it faces, what it does until the next panel (walk, gallop, hop, wave ... at a speed) and lists every joint angle as numbers (handy on a phone); Reset pose clears them. By keyboard: select the character, then Tab from it to its dots; arrows turn the focused part 5° (Shift: 15°), Home puts it back (selecting it by keyboard also opens Joint angles).
- Keep the same character in the next panel and move or pose it there: rendering the board animates between the two (poses and places are keyframes; a chosen motion plays on the way). The timing strip shows the motion next to its name.

![[Manual/Attachments/Storyboard/storyboard-character-pose.webp]]

*A character block selected: dots on its joints to pose it, the inspector on the right, the timing strip below the canvas.*

### Attach

- Attach to… (inspector, any selected block) makes it ride on another block: pick what it rides on, the part for a character (hand, head, ...; the list comes from its rig) or the block itself, the point (top: stands on it, centre, bottom: hangs under it; joint for a part), what it follows (position, position and turn, or turn and size too) and the panels (from this one to the end of the board by default; Until panel N = to the end of that panel). A cup in a hand follows the walk; a character on a moving platform rides it.
- Attaching puts the block on that point. Attached blocks show a paperclip marker and screen readers hear "attached to ..."; the inspector shows Change… and Detach (which removes it from every copy in later panels). Moving a block moves the blocks attached to it.
- On a plain block the rider keeps the place you drew relative to it; on a character's part its place is worked out when the board is rendered. Adjust on a chat visual (same editor) attaches the same way, and the rider also follows the visual's own animation.

### Motion

- Keyframes: keep a block in the next panel and move, resize or turn it there; that is a move. With Ghosts on, the panel shows a dashed box where the block was and an arrow to where it went.
- Motion in the inspector: pick how a block comes in (Enter), what it does while it stays (Emphasis) and how it leaves (Exit), from the same text motions as your looks, with length, delay, easing and travel. A small badge on the block names its picks.
- Timing strip under the panel: one bar per block (green in, hold, red out). Drag a bar to start it later or earlier; drag its end grip to hold longer; Shift + drag the green part to change how long it comes in.
- Draw path: draw the route a block should take. Record: drag the block the way it should move; the route and its pace are kept and the block stays where it was.
- Move like this: a Gallery item or a clip in the chat's or project's folder the agent looks at for the feel of the motion. Notes for the agent: anything else, in your words.

![[Manual/Attachments/Agent/Storyboard and Adjust guide/board-render.webp]]

*A two-panel character board rendered as one animation (start, middle, end): the fox stalks in under the title, the rabbit reacts.*

### Several storyboards

- The name at the top left switches between this chat's (or project's) storyboards; "from …" says which one a copy came from, and the line next to it when it was last edited.
- The More button next to the name: Save as (a copy with a new name, motion, references and notes included; it keeps its own history), Save as into the chat or into the project, Duplicate, Rename, Move to Trash (it goes to the Trash like other deletions; restore it from the Trash window or Restore "…" in this menu).

### From code

- When the agent lays out a Manim script, positions it cannot read from the code are estimates. The panels show "Refreshing from code…" until the agent has run a quick dry run of the script (with its python tool, like any of its python runs, so your review rules apply) and the measured positions land. When you change the script, the panels refresh again. Refresh preview asks the agent to run it now.

### From the chat

- Whenever the agent reads, seeds, changes or renders from a storyboard, a storyboard card shows in the chat with the panels as small pictures and the board's name. It follows later changes (yours or the agent's) and says when the board changed since the agent showed it. Open (or a panel picture) opens the editor beside the card (a sheet on a phone); the expand button opens the full Storyboard window. Done keeps your changes, Cancel puts the board back as it was when you opened it.
- Adjust on a visual card opens the same editor: the visual as a one-panel storyboard on top (move, resize, turn or remove its parts, add new ones), and tabs under it: Block (the selected part), Look (its look's parts) or Fields (its text, colours and numbers). The card shows the result live; Apply re-renders it in place with Undo on the card and a note for the agent. Your layout is kept beside its look: it stays a title card (or whatever it was) with its look editable, and when you change the look, every part that still exists stays where you put it.

### Work with the agent

- Send to agent posts what changed since the agent last read the board (all of it the first time) into the chat as your message; the agent reads the board and refines its visual or video from it.
- Edits save by themselves with the version they started from. When the agent or another chat changed the board meanwhile, a notice offers Load theirs or Keep mine.
- On a phone the window shows the strip, the panel and the inspector one under the other: tap to select, drag to move, edit the label and description, arrange and delete.

## Agent tools

- `manage_storyboard` (ask the agent to lay out what it made, or to read your board; it requests the tool). Actions: read (compact JSON per panel with the motion, and for models that see images a wireframe picture with the moves, paths and timing drawn on it plus frames of reference clips), changes (what you changed since it last read), save_as / duplicate / rename / delete / undelete, refresh_preview, seed (from a visual, scene, recipe, title card, a video edit list, or a Manim / outis_anim script: positions and beats read from the code; what it cannot follow the utility model guesses, and those blocks say "Guessed from code"), update (add, edit, remove, duplicate blocks and panels; bring to front, send to back, forward, backward, set the order), new, save, history and restore.
- `draw_custom` with `storyboard` draws a panel (alone) or applies the board to the agent's own scene: elements named like the blocks follow the board's order and rough placement. `edit_video` with `storyboard` saves a draft edit list, one clip per panel.

## Settings

- None of its own. Pictures and drawings follow the Visuals settings like any visual.

## Automations

- An automation with `manage_storyboard` can read and change a board like a chat.

## Tips & limits

- Notes and groups are guidance for the agent; a render does not draw them.
- The agent saves with the version it read; when you changed the board since, its save is refused and it reads again.
- Every saved version is kept (the agent's restore puts one back). Limits: 60 panels, 200 blocks a panel.

## See also

- [[Manual/Visuals]]
- [[Manual/Video timeline]]
- [[Manual/Projects]]
