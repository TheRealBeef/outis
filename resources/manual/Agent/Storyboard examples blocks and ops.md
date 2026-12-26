---
area: visuals
title: Storyboard examples blocks and ops
summary: "Verified manage_storyboard ops to copy, one feature each, by level: text blocks placed and animated in, keyframe moves and paths across panels, stacking with order, z and layers, a block riding on another, characters posed and acting on a board, and a whole board saved as one document."
aliases: [Storyboard ops examples, Board ops examples, Storyboard block examples]
---
# Storyboard examples blocks and ops

Verified manage_storyboard ops to copy, one feature each, by level: text blocks placed and animated in, keyframe moves and paths across panels, stacking with order, z and layers, a block riding on another, characters posed and acting on a board, and a whole board saved as one document.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every call ran as written, in order, and its render was looked at; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Copy `<version>` from the result before. Read one section: `find_wiki` action `read`, target `Manual/Agent/Storyboard examples blocks and ops#<Section>`. Seeding, reading and rendering: [[Manual/Agent/Storyboard examples seed and render]]. Every key: [[Manual/Agent/Storyboard blocks and ops guide]].

## A title block placed and animated

Request: "A title card for the webinar: big title at the top, the date under it."

**L1** Shows: text blocks placed with words (`centre`, `top_edge`) and an anchor; the board renders them as stand-ins.
Gotcha: a text block's words are its `label`; `anchor` places them (there is no `align`).

```json manage_storyboard
{"action": "new", "storyboard": "webinar", "title": "Webinar", "width": 1280, "height": 720, "panels": [{"title": "Title", "duration": 4, "blocks": [{"id": "title", "kind": "text", "label": "Planning with Outis", "x": "centre", "y": "top_edge", "anchor": "top", "w": 1000, "h": 140, "style": {"emphasis": "high"}}, {"id": "date", "kind": "text", "label": "Thursday 10 December, 16:00", "x": "centre", "y": 300, "anchor": "top", "w": 800, "h": 70}]}]}
```

```json draw_custom
{"storyboard": "webinar"}
```

**L2** Shows: numbers: move by `dy` in px, a share of the frame for `y`, the accent colour.
Gotcha: `dx` / `dy` take distances (px, `"NN%"`), never position words; style merges, so send only the key you change.

```json manage_storyboard
{"action": "update", "storyboard": "webinar", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "title", "dy": 120}, {"op": "edit", "panel": 1, "block": "date", "y": "50%", "style": {"colour": "accent"}}]}
```

**L3** Shows: motion picks: the title drops in, the date rises in after it, both hold, then fade out.
Gotcha: a board render draws fade, rise, drop, scale and rotate; other picks (typewriter, wipe ...) are drawn as a fade there and play in full on the finished visual. `hold` is seconds after the enter.

```json manage_storyboard
{"action": "update", "storyboard": "webinar", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "title", "motion": {"enter": {"effect": "drop", "duration": 1.2}, "exit": "fade", "hold": 2}}, {"op": "edit", "panel": 1, "block": "date", "motion": {"enter": {"effect": "rise", "duration": 0.6, "delay": 1.2}, "exit": "fade", "hold": 1.4}}]}
```

```json draw_custom
{"storyboard": "webinar"}
```

## A block moving between panels

Request: "A parcel slides from the warehouse to the house."

**L1** Shows: three shapes on one panel: the parcel starts at the warehouse.
Gotcha: a board render of one panel without motion is a still; movement comes from a second panel or a path.

```json manage_storyboard
{"action": "new", "storyboard": "delivery", "title": "Delivery", "width": 1280, "height": 720, "panels": [{"title": "Packed", "duration": 1.5, "blocks": [{"id": "store", "kind": "shape", "label": "Warehouse", "x": 80, "y": 360, "w": 260, "h": 220, "style": {"colour": "s3"}}, {"id": "home", "kind": "shape", "label": "House", "x": 940, "y": 360, "w": 260, "h": 220, "style": {"colour": "s5"}}, {"id": "parcel", "kind": "shape", "label": "Parcel", "x": 300, "y": 500, "w": 80, "h": 80, "style": {"colour": "warn"}}]}]}
```

**L2** Shows: `duplicate_panel` copies the panel with the same ids, so the parcel's new box in panel 2 is a keyframe move.
Gotcha: add a new block instead and it is a different block: nothing moves.

```json manage_storyboard
{"action": "update", "storyboard": "delivery", "version": "<version>", "ops": [{"op": "duplicate_panel", "panel": 1}, {"op": "edit_panel", "panel": 2, "title": "Delivered", "duration": 2.5}, {"op": "edit", "panel": 2, "block": "parcel", "dx": 600}]}
```

```json draw_custom
{"storyboard": "delivery"}
```

**L3** Shows: a `path` arcs the parcel over a hill on one panel instead (points are its centre, in board px).
Gotcha: a path is the centre's route; give the box where the path starts, or the parcel jumps to the first point.

```json manage_storyboard
{"action": "update", "storyboard": "delivery", "version": "<version>", "ops": [{"op": "remove_panel", "panel": 2}, {"op": "edit_panel", "panel": 1, "duration": 3}, {"op": "edit", "panel": 1, "block": "parcel", "path": {"points": [[340, 540], [640, 200], [980, 540]], "duration": 2.4, "ease": "in_out"}}]}
```

```json draw_custom
{"storyboard": "delivery"}
```

## Stacking with order, z and layers

Request: "Three cards fanned out, the middle one in front, and a sticky note only for us."

**L1** Shows: blocks draw bottom to top in list order: the last listed is in front.
Gotcha: a note block is guidance for you and the user; it is never drawn.

```json manage_storyboard
{"action": "new", "storyboard": "cards", "title": "Cards", "width": 1280, "height": 720, "panels": [{"title": "Fan", "duration": 2, "blocks": [{"id": "left", "kind": "shape", "label": "Left", "x": 300, "y": 200, "w": 320, "h": 400, "rotate": -10, "style": {"colour": "s1"}}, {"id": "mid", "kind": "shape", "label": "Middle", "x": 480, "y": 180, "w": 320, "h": 400, "style": {"colour": "s2"}}, {"id": "right", "kind": "shape", "label": "Right", "x": 660, "y": 200, "w": 320, "h": 400, "rotate": 10, "style": {"colour": "s3"}}, {"id": "memo", "kind": "note", "label": "Keep the middle card on top", "x": 40, "y": 620, "w": 300, "h": 80}]}]}
```

**L2** Shows: `front` brings the middle card to the front of its layer.
Gotcha: front / back / order are list moves; a block with `z` ignores them (drop it with `"z": null`).

```json manage_storyboard
{"action": "update", "storyboard": "cards", "version": "<version>", "ops": [{"op": "front", "panel": 1, "block": "mid"}]}
```

```json draw_custom
{"storyboard": "cards"}
```

**L3** Shows: a layer of its own: a glow band on a `screen` layer at half opacity moved to the back (`to: 1`), and a hidden guides layer.
Gotcha: a layer must exist before a block names it (the `layer` op adds it); built-in layers are hidden, never removed.

```json manage_storyboard
{"action": "update", "storyboard": "cards", "version": "<version>", "ops": [{"op": "layer", "name": "glow", "opacity": 0.5, "blend": "screen"}, {"op": "add", "panel": 1, "block": {"id": "band", "kind": "shape", "label": "Glow", "x": 0, "y": 300, "w": "full", "h": 120, "style": {"colour": "accent"}, "layer": "glow"}}, {"op": "layer", "name": "glow", "to": 1}, {"op": "layer", "name": "guides", "hidden": true}, {"op": "add", "panel": 1, "block": {"id": "safe", "kind": "shape", "label": "Safe area", "x": 64, "y": 36, "w": 1152, "h": 648, "layer": "guides"}}]}
```

```json draw_custom
{"storyboard": "cards"}
```

## A block riding on another

Request: "A price tag that travels with the product box."

**L1** Shows: a box that moves across two panels, and a tag placed on it in panel 1.
Gotcha: without `attach` the tag stays where it was drawn while the box leaves.

```json manage_storyboard
{"action": "new", "storyboard": "shelf", "title": "Shelf", "width": 1280, "height": 720, "panels": [{"title": "Start", "duration": 1, "blocks": [{"id": "box", "kind": "shape", "label": "Product", "x": 160, "y": 360, "w": 240, "h": 240, "style": {"colour": "s4"}}, {"id": "tag", "kind": "text", "label": "9.99", "x": 220, "y": 300, "w": 120, "h": 50, "style": {"colour": "warn"}}]}, {"title": "Slide", "duration": 2, "blocks": [{"id": "box", "kind": "shape", "label": "Product", "x": 860, "y": 360, "w": 240, "h": 240, "style": {"colour": "s4"}}, {"id": "tag", "kind": "text", "label": "9.99", "x": 220, "y": 300, "w": 120, "h": 50, "style": {"colour": "warn"}}]}]}
```

**L3** Shows: `attach` makes the tag ride on the box, standing on its top, from panel 1 to the end.
Gotcha: `point: top` stands it on the target; the rider keeps the offset drawn in its first panel.

```json manage_storyboard
{"action": "update", "storyboard": "shelf", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "tag", "attach": {"to": "box", "point": "top", "follow": "position"}}]}
```

```json draw_custom
{"storyboard": "shelf"}
```

## Characters posed and acting

Request: "A person walks to a dog and waves."

**L1** Shows: character blocks by rig name: the box's bottom centre is where each stands.
Gotcha: a character block needs `kind: character` and a `rig`; its `x`, `y` name the feet.

```json manage_storyboard
{"action": "new", "storyboard": "park", "title": "In the park", "panels": [{"title": "Arrive", "duration": 2.5, "scenery": "park", "blocks": [{"id": "pip", "kind": "character", "rig": "person", "x": 360, "y": 900, "facing": "right"}, {"id": "rex", "kind": "character", "rig": "dog", "x": 1400, "y": 900, "facing": "left"}]}]}
```

**L2** Shows: a second panel by `duplicate_panel` with the person 700 px further right: a place keyframe.
Gotcha: without an act the move slides the character (the render says so).

```json manage_storyboard
{"action": "update", "storyboard": "park", "version": "<version>", "ops": [{"op": "duplicate_panel", "panel": 1}, {"op": "edit_panel", "panel": 2, "title": "Hello", "duration": 2.5}, {"op": "edit", "panel": 2, "block": "pip", "dx": 700}]}
```

**L3** Shows: the act on panel 1 walks the person there; panel 2's act waves; a pose tilts the head.
Gotcha: an act plays from its panel to the next; travel with walk / run / hop / gallop, not wave or stalk.

```json manage_storyboard
{"action": "update", "storyboard": "park", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "pip", "act": {"do": "walk"}}, {"op": "edit", "panel": 2, "block": "pip", "act": "wave", "pose": {"head": -10}}]}
```

```json draw_custom
{"storyboard": "park"}
```

## A whole board in one document

Request: "Lay out the whole explainer: hook, problem, answer."

**L4** Shows: `save` with `doc` replaces the board in one call: panels, blocks and a hidden guides layer.
Gotcha: the doc uses block keys (`x`, `y`, `w`, `h`), not the read's `box`; prefer `update` ops when the user is editing too.

```json manage_storyboard
{"action": "new", "storyboard": "explainer", "title": "Explainer"}
```

```json manage_storyboard
{"action": "save", "storyboard": "explainer", "version": "<version>", "doc": {"title": "Explainer", "width": 1280, "height": 720, "layers": [{"name": "guides", "hidden": true}], "panels": [{"id": "hook", "title": "Hook", "duration": 2, "blocks": [{"id": "head", "kind": "text", "label": "Meetings eat your week", "x": "centre", "y": 280, "anchor": "top", "w": 1000, "h": 120, "style": {"emphasis": "high"}, "motion": {"enter": "rise"}}]}, {"id": "problem", "title": "Problem", "duration": 2, "blocks": [{"id": "head", "kind": "text", "label": "Meetings eat your week", "x": "centre", "y": 60, "anchor": "top", "w": 1000, "h": 100}, {"id": "bar", "kind": "shape", "label": "Hours lost", "x": 240, "y": 300, "w": 800, "h": 120, "style": {"colour": "bad"}, "motion": {"enter": "wipe_right"}}]}, {"id": "answer", "title": "Answer", "duration": 2, "blocks": [{"id": "head", "kind": "text", "label": "Plan them in Outis", "x": "centre", "y": 280, "anchor": "top", "w": 1000, "h": 120, "style": {"colour": "accent", "emphasis": "high"}}, {"id": "safe", "kind": "shape", "label": "Safe area", "x": 64, "y": 36, "w": 1152, "h": 648, "layer": "guides"}]}]}}
```

```json draw_custom
{"storyboard": "explainer"}
```

## Related

- [[Manual/Agent/Storyboard examples seed and render]]: seeding, reading, copies and the draft edit list.
- [[Manual/Agent/Storyboard blocks and ops guide]], [[Manual/Agent/Storyboard and Adjust guide]].
- [[Manual/Agent/Rigs and motion guide]]: rig joints and motion names for poses and acts.
