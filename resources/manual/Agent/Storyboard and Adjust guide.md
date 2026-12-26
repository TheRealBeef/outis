---
size_goal_exceeded: "the placement convention's read fields joined a page already at the goal; the read and Adjust flow reads best on one page"
area: visuals
title: Storyboard and Adjust guide
summary: "Agent guide: plan and steer an animation with the user on a storyboard, by level (L1 seed, read and render; L2 boxes, panels and timing; L3 poses, acts, motion, layers and attach; L4 your own scene, a script or the whole board), then copies, history, the Adjust editor on a visual card and the errors; every call runs as written."
aliases: [Storyboard guide, Adjust guide, Board workflow, manage_storyboard guide, Adjust editor guide]
---
# Storyboard and Adjust guide

Agent guide: plan and steer an animation with the user on a storyboard, by level (L1 seed, read and render; L2 boxes, panels and timing; L3 poses, acts, motion, layers and attach; L4 your own scene, a script or the whole board), then copies, history, the Adjust editor on a visual card and the errors; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Storyboard and Adjust guide#<Section>`. Every block key and op with a call: [[Manual/Agent/Storyboard blocks and ops guide]]. Board to finished video: [[Manual/Agent/Storyboard to video guide]]. Field list in one line: `manage_storyboard` `action=help`.

## Procedure

1. Always start at L1. Two or more elements or beats, or the user wants to steer: seed a board early (`action=seed`, `visual` = the draw_custom call you plan). The chat shows a storyboard card; the user opens it, drags blocks, poses characters and writes notes.
2. `action=read` gives each panel's blocks (bottom to top, box `[x, y, w, h]` px) and the board `version`. Every write passes that `version`.
3. The user worked on it (they say so, or press Send to agent): `action=changes` lists what changed since you last read.
4. Change it with `action=update` and `ops`, one level at a time: L2 boxes and panel lengths, L3 poses, acts, motion picks, layers, attach ([[#When to escalate]]).
5. Render: `draw_custom` `storyboard="main"` (the whole board as one animation) or `"main#2"` (one panel); `edit_video` `storyboard="main"` (a draft edit list, one clip per panel).
6. Wrong turn: `action=history`, then `action=restore`. Every version is kept (the last 40).
7. A visual card the user changed with Adjust comes back as a note: continue from that state ([[#After the user adjusts]]).

The board is a sketch: refine spacing, type and motion yourself; pixel-exact only when the user asks. Notes and groups are guidance, never drawn.

## L1 seed, read and render

Names only: give the draw_custom call you would make and let the seed lay it out. A cutout seeds one character block per cast member (sized to the frame) and keeps its scenery and beats (that panel rendered alone replays them; [[Manual/Agent/Storyboard to video guide#L1 the board's draft]]):

```json manage_storyboard
{"action": "seed", "title": "Fox and rabbit", "visual": {"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}, {"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}]}}
```

Other seeds (each adds panels; `panel` = replace that panel instead): `gallery_id` (a draw_custom or edit_video item; left out = this chat's newest; python frames or Manim = one picture block), `video` (an edit list id: one panel per clip), `from` (a Manim or outis_anim `.py` script, L4). `storyboard` names the board (default `main`); a new name makes another board.

```json manage_storyboard
{"action": "read", "storyboard": "main"}
```

The reply starts `Storyboard 'main' version <hash> in this chat: ...` (or the project, whose chats share boards), then one JSON line per panel: `panel` id, `n`, `title`, `dur`, `notes`, `from` (what a seed made it from: `cutout`, a video, a picture), `timing` (start, enter, hold, exit per block with motion), `moves_from_prev` and `blocks` (id, kind, label, `desc`, `box` = top-left px, `rotate` (clockwise), `origin`, `z`, style, layer, link, motion, path, rig, pose, act, attach) and, when blocks carry z or layers, `stacking_back_to_front` per layer. `"main#2"` reads one panel; `preview: true` adds a wireframe picture for models that see images (dashed ghosts and arrows = moves, dotted lines = paths, the strip = timing).

After the user edited:

```json manage_storyboard
{"action": "changes", "storyboard": "main"}
```

Each line is one change (`panel 1 p1: fox character 'fox' moved to [...]`, `added panel 2 p2 ...`, `z-order now ...`). Moves are layout intent; notes are instructions for the next render. `none` = nothing changed since you last read or wrote.

Render the whole board (a board with characters goes through the cutout recipe at the board's frame):

```json draw_custom
{"storyboard": "main"}
```

![[Manual/Attachments/Agent/Storyboard and Adjust guide/board-render.webp]]
*The board as one animation: the fox looks around, then gallops after the rabbit, which flees and cowers; the camera follows.*

## L2 boxes, panels and timing

Numbers: move with `dx` / `dy` (or set `x`, `y`, `w`, `h`), give panels a length in seconds and notes. A second panel: the same block id with another box is a move (keyframe); `duplicate_panel` copies the panel so the ids match.

```json manage_storyboard
{"action": "update", "storyboard": "main", "version": "<version>", "ops": [{"op": "duplicate_panel", "panel": 1}, {"op": "edit_panel", "panel": 2, "title": "Cornered", "duration": 2.5, "notes": "rabbit backs into the right edge, fox closes in slowly"}, {"op": "edit", "panel": 2, "block": "rabbit", "dx": 420}, {"op": "edit", "panel": 2, "block": "fox", "dx": 300}, {"op": "add", "panel": 1, "block": {"id": "title", "kind": "text", "label": "The chase", "x": "centre", "y": "top_edge", "anchor": "top", "w": 400, "h": 90, "style": {"emphasis": "high"}}}]}
```

- Ops apply in order, all or none; panels by id or 1-based number; at most 200 ops a call.
- A character box: its bottom centre is where it stands, its height is its size.
- A character board draws the first panel's text and shapes as its backdrop; text added to later panels is reported `not drawn` (put titles in panel 1, or add them in edit_video).
- `edit_board {title, width, height}` changes the frame; boxes stay in px (move them yourself).

## L3 poses, acts, motion, layers, attach

Keys and poses, only for the part L2 cannot say.

**Characters.** `pose {joint: degrees from rest}`, `facing left|right`, `act {do, speed, to, gap, flee}` (a motion played from this panel to the next; `"act": "hop"` is short for `{"do": "hop"}`). An act on panel 1 is how the character gets to its panel 2 box (without one it slides; the result says so). Walk, run, hop and gallop take steps; a motion that stays in place (stalk, look_around, wave) glides there and the render notes `... glides to the target`. `to` = the id of the character block it goes after, `gap` touch|close|near|far, `flee: true` makes the target run off. Here the rabbit hops there, the fox walks slowly after it, and in panel 2 the rabbit flattens its ears and cowers:

```json manage_storyboard
{"action": "update", "storyboard": "main", "version": "<version>", "ops": [{"op": "edit", "panel": 2, "block": "rabbit", "pose": {"ear_l": 50, "ear_r": 55, "head": 15}, "act": {"do": "cower"}}, {"op": "edit", "panel": 1, "block": "rabbit", "act": {"do": "hop"}}, {"op": "edit", "panel": 1, "block": "fox", "act": {"do": "walk", "speed": "slow"}}]}
```

Joint names come from the rig (the user sees them as dots; the rigs guide lists them). A still panel with no pose and no move plays the rig's rest motion (breathing).

**Motion picks** (any block): `motion {enter | emphasis | exit: {effect, duration, delay, ease, distance, unit, order, stagger}, hold}` from the look text motions (rise, drop, scale, rotate, blur, wipe_left / right / up / down, split_flap, scramble, typewriter, tracking_in / out, colour_sweep, outline_fill, underline, highlight, counter, fade, slam, glitch, jitter, none). `path {points [[x, y], ...], duration, ease, delay}` = the route of the block's centre. `ref` = a Gallery id or a clip in the folder to move like.

**Layers.** Back to front: `background`, `midground` (no `layer`), `foreground`, `top`, plus the board's own. `layer` on add / edit moves a block to the front of that layer; `above` / `below` a block id puts it right over / under it. The `layer` op adds or changes one: `hidden` (not drawn), `locked` (the user cannot pick its blocks), `to` (1 = the back), `rename`, `remove`.

**Attach.** `attach {to, part, point, follow, from, until}` makes a block ride on another block or on a character's part (`hand_r`, `head`, ...). The title goes on top, the fox under the rabbit in panel 2, an acorn rides on the fox's head, and a hidden guide layer holds a keep-clear band:

```json manage_storyboard
{"action": "update", "storyboard": "main", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "title", "layer": "top", "motion": {"enter": {"effect": "rise", "duration": 0.6}, "hold": 2}}, {"op": "edit", "panel": 2, "block": "fox", "below": "rabbit"}, {"op": "add", "panel": 1, "block": {"id": "acorn", "kind": "shape", "label": "Acorn", "x": 0, "y": 0, "w": 28, "h": 28, "style": {"shape": "ellipse", "colour": "warn"}, "attach": {"to": "fox", "part": "head", "point": "top", "follow": "position_rotation"}}}, {"op": "layer", "name": "guides", "hidden": true}, {"op": "add", "panel": 1, "block": {"id": "clear", "kind": "shape", "label": "Keep clear", "x": 0, "y": "100%", "anchor": "bottom_left", "w": "full", "h": 100, "layer": "guides"}}]}
```

Every key in detail: [[Manual/Agent/Storyboard blocks and ops guide]].

## L4 your own scene, a script, the whole board

Your own data: use only when the board's stand-ins cannot say it.

**Your scene with the board.** Elements whose `id` is a block id follow the board's order; missing positions come from the boxes; `storyboard_exact: true` puts them on the boxes. Blocks your scene leaves out are listed as `not drawn yet` (characters too: a character board renders through cutout only without a scene):

```json draw_custom
{"storyboard": "main#1", "scene": {"width": 1280, "height": 720, "elements": [{"id": "title", "type": "text", "text": "The chase", "x": 640, "y": 100, "anchor": "top", "size": 64, "colour": "accent"}]}, "storyboard_exact": true}
```

**From a script.** Write the Manim (or outis_anim) script, then seed: one panel per `play()` beat, mobjects as blocks; what a static read cannot follow is guessed by the utility model (those blocks carry `guessed`).

```python
open("intro.py", "w").write('''from manim import *

class Intro(Scene):
    def construct(self):
        t = Text("Hello").to_edge(UP)
        c = Circle(color=BLUE)
        self.play(Write(t))
        self.play(Create(c))
        self.play(c.animate.shift(RIGHT * 2))
        self.wait(1)
''')
```

```json manage_storyboard
{"action": "seed", "storyboard": "intro", "from": "intro.py", "scene": "Intro"}
```

The result asks for a draft preview: run the line it gives with the python tool (a Manim dry run, nothing rendered); the next read takes the measured positions. The user sees the panels refreshing until then. Script changed: `{"action": "refresh_preview", "storyboard": "intro"}` asks again.

**The whole board at once.** `action=new` with `panels` starts a board from your own JSON; `action=save` with `doc` replaces a whole board (fields: [[Manual/Agent/Storyboard blocks and ops guide#Board, panel and block keys]]):

```json manage_storyboard
{"action": "new", "storyboard": "plan", "title": "Launch explainer", "panels": [{"title": "Hook", "duration": 3, "blocks": [{"id": "head", "kind": "text", "label": "Ship faster", "x": "centre", "y": 280, "anchor": "top", "w": 800, "h": 120, "style": {"emphasis": "high"}}]}, {"title": "Proof", "duration": 4, "notes": "chart grows in", "blocks": [{"id": "head", "kind": "text", "label": "Ship faster", "x": 240, "y": 60, "w": 800, "h": 100}, {"id": "chart", "kind": "image", "label": "Chart", "x": 340, "y": 200, "w": 600, "h": 400}]}]}
```

## When to escalate

- L1 to L2: the seed's layout is right but places, sizes or panel lengths are not; or the user's notes name numbers.
- L2 to L3: a character must hold a pose, act between panels, chase another; a block needs a way in or out, a route, a layer or to ride on something.
- L3 to L4: the board's stand-ins cannot draw it (a real chart, maths, an image you composite), or the plan already lives in a script.
- Step back down as soon as the part is said: mixing levels per block is fine, and the user's later edits stay boxes and poses.

## Copies, history and restore

```json manage_storyboard
{"action": "history", "storyboard": "main"}
```

`{"action": "restore", "storyboard": "main", "to": "<an earlier version>", "version": "<current version>"}` brings one back (itself a new version).

```json manage_storyboard
{"action": "save_as", "storyboard": "main", "name": "Chase v2"}
```

- `save_as {name, to_scope chat|project}` copies the whole board (motion, refs, notes) with its own history and `based on` in `list`; `duplicate` = save_as named "<title> copy"; `rename {name}` moves the history along.
- `delete` answers `action=undelete token=<token> brings it back`; `list` shows boards, versions, lineage and deleted tokens.

```json manage_storyboard
{"action": "list"}
```

## After the user adjusts

Adjust on a visual card opens the same editor: the visual as a one-panel board (id `v-` + the first 8 characters of its image id) above tabs Block, Look and Fields. Apply re-renders it in place (same Gallery id, Undo on the card) and posts a note:

> [I adjusted the visual "Sales" (Gallery 3f2a...) in place: look minimal -> cinematic; title 'Sales' -> 'Q3 sales'. The card shows the new render; continue from it (its spec file, if it has one, holds this state; draw_custom replace=3f2a... keeps the same item).]

A rearranged layout adds `I rearranged its layout on storyboard ...: moved / resized 2 part(s) (kept as its placement; its look stays editable)`. Say you made this card earlier:

```json make_graphic
{"recipe": "title_card", "title": "Sales", "subtitle": "Up 12% on Q2", "look": "minimal"}
```

Its result names a spec file (`Spec file: ...`): the whole spec. Adjust writes the user's change into it too, so it always holds what the card shows. L1: edit the file, then render from it; a replace renders exactly what it is sent, nothing carried over:

```json file=Sales.spec.json
{"recipe": "title_card", "fields": {"title": "Sales", "subtitle": "Up 14% on Q2", "look": "minimal"}}
```

```json make_graphic
{"from_workspace": "Sales.spec.json", "replace": "<gallery_id>"}
```

![[Manual/Attachments/Agent/Storyboard and Adjust guide/adjusted-card.webp]]
*The edited file changed only the subtitle (Up 14% on Q2); title and look are in the file.*

L4 (the note says the layout was rearranged): the file holds the user's layout as `placement`; delete that key to drop it. An inline spec with `replace` (one-off fixes) also rewrites the file. Another recipe or template in a replace is refused (`replace re-renders the same visual: this item is a title_card, ...`): leave `replace` out for a new item. To reuse the arranged card for other text, save it as a template:

```json make_graphic
{"action": "save_template", "image_id": "<gallery_id>", "name": "Sales card", "slots": ["title", "subtitle"]}
```

Frames imported from python have no fields; their card opens the storyboard instead.

## Errors and stepping down

- `This storyboard changed since you read it (now version <v>)`: read again, redo your change on what you read, pass that version.
- `unknown op <name>; ops: add, edit, remove, ...`: use an op from the list; a move or resize is `edit {panel, block, dx, dy}`.
- `no block <id> in panel <p> (blocks: ...)` / `no panel <n> (panels: 1=p1, ...)`: take an id from the list; a duplicated block gets the next free `b<n>`.
- `no layer 'sky'; layers: ...`: add it first with `{"op": "layer", "name": "sky"}`. `built-in layers stay; hide it instead`: hide or move it, never remove.
- `...motion.enter.effect: rise | drop | ...`: pick an effect from that list.
- `no storyboard 'main' yet ... make it first with action=seed`: seed or `new`, then update.
- A render error names `panel <p> block <b> [motion enter rise]`: change or drop that pick (`edit`), or step down to L2 boxes, then render again.
- The board fights you: render without it (plain draw_custom at L1) and seed a fresh board from that render.

```json manage_storyboard error
{"action": "update", "storyboard": "chase-v2", "version": "<version>", "ops": [{"op": "move", "panel": 1, "block": "fox", "dx": 40}]}
```

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Storyboard blocks and ops guide]]: every block key, op, layer and attach option with a call.
- [[Manual/Agent/Storyboard to video guide]]: storyboard, render, timeline, final video.
- [[Manual/Agent/Cutout animation guide]]: the cutout recipe a character board renders through.
- [[Manual/Agent/Rigs and motion guide]]: rig joints and motion names for poses and acts.
- [[Manual/Agent/Guides/Editing videos]], [[Manual/Agent/Guides/Title cards and blocks]], [[Manual/Agent/Guides/Looks and saved templates]].
- User side: [[Manual/Storyboard]].
- [[Manual/Agent/Storyboard examples seed and render]], [[Manual/Agent/Storyboard examples blocks and ops]]: verified examples, one feature each, by level.
