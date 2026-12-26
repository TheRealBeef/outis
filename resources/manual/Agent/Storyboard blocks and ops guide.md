---
size_goal_exceeded: "the placement convention (units, anchor, rotate, origin, z) joined the block and op reference, which reads best as one page"
area: visuals
title: Storyboard blocks and ops guide
summary: "Agent guide: every storyboard block key, kind, style, link, op, layer, motion pick, path and attach option of manage_storyboard, by level (L2 boxes and panels, L3 motion, layers, characters and attach, L4 whole boards), with limits and the exact errors; every call runs as written."
aliases: [Storyboard ops, Storyboard reference, Board ops guide, Storyboard layers, Storyboard attach]
---
# Storyboard blocks and ops guide

Agent guide: every storyboard block key, kind, style, link, op, layer, motion pick, path and attach option of manage_storyboard, by level (L2 boxes and panels, L3 motion, layers, characters and attach, L4 whole boards), with limits and the exact errors; every call runs as written.

The workflow (seed, read, changes, render, Adjust) is in [[Manual/Agent/Storyboard and Adjust guide]]; this page is the full key list. Read one section: `find_wiki` action `read`, target `Manual/Agent/Storyboard blocks and ops guide#<Section>`.

## Procedure

1. Read the board first (`action=read`) and keep its `version`; every write passes it.
2. Say one change with the lowest level that can: an L2 op (`edit` with `dx` / `dy`, `edit_panel`), then L3 keys (motion, path, layer, attach, pose, act), L4 a whole `doc` only when the shape of the board changes.
3. Put several ops in one `update`: they apply in order, all or none, and later ops can name what earlier ops added.
4. Check the reply: the `Notes:` line says what each op did and what was ignored. A key a block does not have is dropped with a note, never an error (`colour ignored; it goes in style`, `lable ignored; did you mean 'label'?`); draw_custom and edit_video refuse unknown keys instead.
5. Render ([[Manual/Agent/Storyboard to video guide]]).

A board to work on (every call below runs on it in order):

```json manage_storyboard
{"action": "new", "storyboard": "ref", "title": "Ops", "width": 1280, "height": 720}
```

## Board, panel and block keys

- Board: `title`, `width` / `height` (the panel frame in px, 160-3840, default 1920x1080; (0, 0) = top-left, +y down), `panels`, `layers` [{name, hidden, locked, opacity, blend}] back to front, `scenery` (cutout backdrop). Kept by the app: `based_on` (copy lineage), `code` (script seed), `visual` (an Adjust board).
- Panel: `id` (letters, digits, `-`, `_`; filled when left out: `p1`, `p2` ...), `title`, `duration` (0.1-600 s, default 3), `notes` (for you, up to 2000 characters), `blocks`, `ref` (a clip to move like), `scenery`, `source` (set by seed: never write it).
- Block: `id` (filled `b1`, `b2` ... when left out or taken), `kind`, `label` (a text block's words; else a short name), `description` (what it conveys; `desc` / `intent` also read), `x`, `y`, `w`, `h`, `anchor`, `rotate`, `origin`, `z` (see Placement below), `style`, `link`, `group`, `opacity` (0-1), `motion`, `path`, `ref`, `notes`, `layer`, `attach`; characters add `rig`, `pose`, `facing`, `act`. `guessed` marks blocks a script seed inferred.
- Placement (the same convention as scenes, cutouts and video):
  - `x`, `y`, `w`, `h`: the shared units: px of the panel frame, `"NN%"`, position, size and offscreen words ([[Manual/Agent/Coordinates and placement guide#The convention]]).
  - `anchor`: the shared anchor words (default `top_left`; a character block `bottom`, its feet). The board stores the top-left box in px; a text block keeps its anchor: its words sit at that point of the box, lines to that side.
  - `rotate`: degrees, + clockwise, as given (720 = two turns), about the box centre; `origin`: an anchor word, `"xy"`, `[x, y]` or `{"anchor", "dx", "dy"}`. A character block stays upright (a note).
  - `z`: a number (higher = in front, whatever the list order) or `"ground"` (the bottom edge in px), inside the block's layer; ties keep list order. With z or layers the read adds `stacking_back_to_front` per layer.
- Kinds: `text`, `image`, `logo`, `shape`, `arrow`, `line`, `note`, `group`, `element` (a part of the seeded render), `character`. Aliases: picture / photo / img / placeholder / video = image; rect / box / ellipse / circle = shape (ellipse and circle set the ellipse shape); sticky / sticky_note / comment = note; title / caption / heading = text; connector = line.
- Style: `colour` (a theme token: accent, text, muted, surface, bg, good, bad, warn, s1-s8, or `#rrggbb`; `color` also read), `emphasis` low|normal|high, `shape` rect|ellipse. No `align`: a text block's `anchor` places its words (wrapped to the box width).
- Link: `el:<key>` (an element of the panel's seeded render), `clip:<id>` (a clip of the seeded edit list), `gallery:<id>` or a file path (a real picture or video drawn in), `mob:<name>` (a Manim mobject). `link: null` in an edit unlinks.
- Group: a `group` block's id; the group is not drawn, it gathers blocks for the user.

## L2 add, edit and arrange blocks

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "add", "panel": 1, "block": {"id": "bg", "kind": "box", "label": "Sky", "box": [0, 0, 1280, 720], "style": {"colour": "s2", "emphasis": "low"}, "layer": "background"}}, {"op": "add", "panel": 1, "block": {"id": "head", "kind": "heading", "label": "Hello", "desc": "the greeting", "x": "centre", "y": 80, "anchor": "top", "w": 600, "h": 100, "rotate": -4, "opacity": 0.9}}, {"op": "add", "panel": 1, "block": {"id": "n1", "kind": "sticky", "label": "Keep it calm", "x": 40, "y": 600, "w": 200, "h": 80}}, {"op": "add", "panel": 1, "block": {"id": "grp", "kind": "group", "label": "Cards", "x": 300, "y": 300, "w": 700, "h": 260}}, {"op": "add", "panel": 1, "block": {"id": "a", "kind": "shape", "label": "A", "x": 320, "y": 320, "w": 200, "h": 200, "group": "grp"}}, {"op": "add", "panel": 1, "block": {"id": "b", "kind": "circle", "label": "B", "x": 560, "y": 320, "w": 200, "h": 200, "group": "grp", "above": "a"}}]}
```

- `add {panel, block}` (block keys flat in the op also work; added on top of its layer); `above` / `below` = right over / under that block.
- `edit {panel, block, ...keys}`: any block key; `dx` / `dy` move by a distance (px, `"NNpx"`, `"NN%"`; not position words); `w` / `h` with `anchor` and no `x` / `y` resize about that point (default the top-left); `z: null` drops a depth; `style` merges (a key set to null drops); `link: null` / `group: null` clear; `id` renames the block in that panel only.
- `remove {panel, block}` (blocks in a removed group leave it); `duplicate {panel, block}` (a copy 16 px down-right with the next free `b<n>` id; an `el:` link is not copied).
- `front` / `back` / `forward` / `backward {panel, block}` move inside the block's layer; `order {panel, blocks: [ids bottom to top]}` reorders those blocks among their own slots. These are list moves: a block's `z` wins over them (drop it with `z: null`).

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "order", "panel": 1, "blocks": ["b", "a"]}, {"op": "front", "panel": 1, "block": "a"}, {"op": "back", "panel": 1, "block": "head"}, {"op": "duplicate", "panel": 1, "block": "b"}, {"op": "edit", "panel": 1, "block": "b1", "id": "c", "label": "C", "dx": 200, "style": {"colour": "accent"}}, {"op": "edit", "panel": 1, "block": "c", "style": {"colour": null}, "group": null}, {"op": "remove", "panel": 1, "block": "grp"}]}
```

## L2 panels and the board

- `add_panel {after?, panel?: {title, duration, notes, blocks}}` (or `title` / `duration` / `notes` flat; at the end without `after`); `edit_panel {panel, title, duration, notes, scenery}`; `remove_panel {panel}`; `move_panel {panel, to}` (1-based); `duplicate_panel {panel}` (right after it, same block ids = keyframes).
- `edit_board {title, width, height, scenery, layers}`: a new frame keeps every box in px.

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "add_panel", "after": 1, "panel": {"title": "Two", "duration": 2, "notes": "calm"}}, {"op": "add_panel", "title": "Three"}, {"op": "move_panel", "panel": 3, "to": 1}, {"op": "remove_panel", "panel": 1}, {"op": "duplicate_panel", "panel": 1}, {"op": "edit", "panel": 2, "block": "head", "dy": 200}, {"op": "edit_board", "title": "Ops board"}]}
```

The duplicate is panel 2 (`p3`, the next free id): the same `head` block 200 px lower is a move (keyframe) between panels 1 and 2. Panel 3 (`Two`) is empty.

## L3 motion, path and timing

- `motion {enter | emphasis | exit: {effect, duration (0.1-4 s), delay, ease, distance, unit, order, stagger}, hold}`; a string is the effect alone. Effects: rise, drop, scale, rotate, blur, wipe_left, wipe_right, wipe_up, wipe_down, split_flap, scramble, typewriter, tracking_in, tracking_out, colour_sweep, outline_fill, underline, highlight, counter, fade, slam, glitch, jitter, none. Ease linear|in|out|in_out|back|bounce|expo|step; unit char|word|line|block; order sequential|reverse|random|centre_out.
- `hold` (s) = how long it stays after the enter; without it the block holds to the panel's end. The read's `timing` per block is `[start, enter, hold, exit]` seconds.
- `path {points [[x, y], ...] (2-64 points: px, `"NN%"` or position words, stored as board px; longer routes are thinned), duration, delay, ease}` = the route of the block's centre; a bare list is the points.
- `ref` (block or panel) = a Gallery id or a clip in the folder: a read gives vision models 3 frames of it ("move like this"). `notes` = words for you, never drawn.

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "head", "motion": {"enter": {"effect": "typewriter", "duration": 1.2}, "emphasis": {"effect": "glitch", "duration": 0.4, "delay": 1.5}, "exit": "fade", "hold": 1}}, {"op": "edit", "panel": 1, "block": "b", "path": [[660, 420], [900, 300], [1100, 420]], "notes": "arc over, land soft"}, {"op": "edit_panel", "panel": 1, "notes": "everything calm, no shake"}]}
```

## L3 layers

- Built-in layers back to front: `background`, `midground` (a block without `layer`), `foreground`, `top`. Blocks stay sorted by layer; front / back / forward / backward act inside a layer.
- `layer {name, to, hidden, locked, opacity, blend, rename, remove}`: an unknown name adds a layer just in front of `midground`; `to` = 1-based place (1 = the back); `hidden: true` = not drawn in any render (panel, whole board, cutout or video draft); `locked: true` = the user cannot pick its blocks (pointer or keyboard); `opacity` 0-1 and `blend` `normal` / `add` / `screen` / `multiply` / `soft_light` draw the layer's blocks as one piece with that look, as a scene layer does (1 / `normal` clear it); `rename` (own layers only); `remove: true` (own layers only; its blocks go to `midground`). The read's head line lists the layers with `(hidden)` / `(locked)` / `(opacity 0.5, blend screen)`. At most 24 own layers.

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "layer", "name": "notes", "locked": true}, {"op": "layer", "name": "notes", "to": 1}, {"op": "layer", "name": "notes", "rename": "memo"}, {"op": "edit", "panel": 1, "block": "n1", "layer": "memo"}, {"op": "layer", "name": "guides", "hidden": true}, {"op": "layer", "name": "mist", "opacity": 0.5, "blend": "screen"}, {"op": "edit", "panel": 1, "block": "c", "below": "a"}]}
```

## L3 attach

`attach {to, part, point, follow, from, until}` makes a block ride on another block:

- `to`: the block id it rides on (never a note or group, never itself; a missing target drops the attach with a note).
- `part`: a character's rig part or joint (`hand_r`, `head`, ...); left out = the block itself. Ignored on a plain block.
- `point`: `top` (stands on it), `centre`, `bottom` (hangs under it), `joint` (the part's joint; characters only).
- `follow`: `position`, `position_rotation` (default), `position_rotation_scale`.
- `from` / `until`: panel ids; default from the panel it sits on to the board's end. A later attach of the same block cuts the earlier one short.
- On a plain block the rider keeps the offset drawn in its first panel and copies the target's path; on a character part its place is worked out at render; a character riding a plain block turns that block into a carrier the character stands on.

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "add", "panel": 1, "block": {"id": "tag", "kind": "text", "label": "B", "x": 600, "y": 260, "w": 120, "h": 40, "attach": {"to": "b", "point": "top", "follow": "position"}}}, {"op": "edit", "panel": 2, "block": "head", "attach": {"to": "a", "point": "bottom", "from": "p3", "until": "p3"}}]}
```

`attach: null` in an edit detaches it in that panel (the user's Detach clears every copy).

## L3 characters

- `{kind: "character", rig, pose, facing, act}`: `rig` = a library or saved rig name; `pose {joint: degrees from rest}` (up to 64 joints; angles wrap into -180..180, so 270 = -90); `facing` left|right; `act {do, speed, to, gap, flee}` or a motion name. `w` / `h` left out = the rig's library size at the frame fit.
- `x`, `y` name the feet (anchor `bottom`); the box's bottom centre is where it stands; the same id in later panels = place and pose keyframes; `act` plays from this panel to the next (on the last panel, over its own length). `scenery` meadow|park|forest|night|plain|studio|none (or `{preset, grass, flowers, trees, tree_rows, clouds, sun, wind}`) on the board or a panel: one backdrop per animation (the first panel's).

```json manage_storyboard
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "add", "panel": 3, "block": {"id": "pip", "kind": "character", "rig": "person", "x": 280, "y": 620, "w": 160, "h": 320, "facing": "right", "act": {"do": "walk", "speed": "slow"}}}, {"op": "duplicate_panel", "panel": 3}, {"op": "edit", "panel": 4, "block": "pip", "dx": 600, "pose": {"head": -10}, "act": "wave"}, {"op": "edit_panel", "panel": 3, "scenery": "park"}]}
```

## L4 a whole board

`save` with `doc` replaces the board (the read's JSON is not the doc shape: use the keys above). In a doc, `layers` is the order back to front; built-ins left out are filled in (background at the back, the others just under the next built-in listed, else on top), so a lone own layer sits between background and midground (list the built-ins to place it elsewhere). `new` takes `panels` too ([[Manual/Agent/Storyboard and Adjust guide#L4 your own scene, a script, the whole board]]).

```json manage_storyboard
{"action": "save", "storyboard": "ref", "version": "<version>", "doc": {"title": "Ops board", "width": 1280, "height": 720, "layers": [{"name": "guides", "hidden": true}], "panels": [{"id": "p1", "title": "One", "duration": 2, "blocks": [{"id": "head", "kind": "text", "label": "Hello", "x": 340, "y": 80, "w": 600, "h": 100}, {"id": "band", "kind": "shape", "label": "Keep clear", "x": 0, "y": 620, "w": 1280, "h": 100, "layer": "guides"}]}, {"id": "p2", "title": "Two", "duration": 2, "blocks": [{"id": "head", "kind": "text", "label": "Hello", "x": 340, "y": 300, "w": 600, "h": 100}]}]}}
```

## When to escalate

- L2 boxes and panel lengths say most layouts; reach for L3 only for how a block moves (motion, path), what sits over what (layers), what rides on what (attach) or how a character stands and acts.
- L4 `save` only when restructuring the whole board is shorter than ops; prefer `update` (the user's parallel edits survive between versions).

## Limits

60 panels, 200 blocks a panel, 200 ops a call, 1 MB a board, labels 120 characters, descriptions 600, panel notes 2000, panel 0.1-600 s, frame 160-3840 px, 24 own layers, 64 path points, 40 versions kept, a seed draws at most 60 blocks a panel.

## Errors and stepping down

- `unknown op move; ops: add, edit, remove, duplicate, order, front, back, forward, backward, add_panel, edit_panel, remove_panel, move_panel, duplicate_panel, edit_board, layer`: a move or resize is `edit`.
- `no block nope in panel p1 (blocks: ...)`: use an id from the list (copies are `b<n>`).
- `...layer: no layer 'sky'; layers: background, midground, ... (declare new ones in layers)`: add it with the `layer` op first.
- `layer top: built-in layers stay; hide it instead` / `built-in names stay; add a new layer and move blocks to it`.
- `...motion.enter.effect: rise | drop | ...`: one of those names. `...style.colour: a theme token ... or #rrggbb`.
- `edit: above or below, not both`; `below a: it is in layer 'midground', not 'top'; drop one`.
- `at most 60 panels` / `at most 200 blocks per panel`: split into a second board (`save_as`).
- Stuck on keys: drop the motion or attach (`"motion": null`, `"attach": null`) and say it with boxes across two panels (L2).

```json manage_storyboard error
{"action": "update", "storyboard": "ref", "version": "<version>", "ops": [{"op": "layer", "name": "top", "remove": true}]}
```

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Storyboard and Adjust guide]]: the workflow, levels and Adjust.
- [[Manual/Agent/Storyboard to video guide]]: from the board to a rendered video.
- [[Manual/Agent/Rigs and motion guide]] (rig joints, motions), [[Manual/Agent/Cutout animation guide]] (the cutout recipe), [[Manual/Agent/Guides/Looks and saved templates]] (the text motions).
- User side: [[Manual/Storyboard]].
- [[Manual/Agent/Storyboard examples seed and render]], [[Manual/Agent/Storyboard examples blocks and ops]]: verified examples, one feature each, by level.
