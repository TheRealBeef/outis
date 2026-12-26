---
area: visuals
title: Rigs examples attach and layers
summary: "Verified examples to copy, L1 names to L3 times: riding on and holding things (attach to a part, point, offset, follow), letting go at a time, jumping onto and off a moving boat, attaching scene elements, cutout planes (layer, above, below, declared layers with depth), restacking on a beat, scene draw order (z, z ground, named layers with opacity and blur)."
aliases: [Attach examples, Layer examples, Draw order examples]
---
# Rigs examples attach and layers

Verified examples to copy, L1 names to L3 times: riding on and holding things (attach to a part, point, offset, follow), letting go at a time, jumping onto and off a moving boat, attaching scene elements, cutout planes (layer, above, below, declared layers with depth), restacking on a beat, scene draw order (z, z ground, named layers with opacity and blur).

Each section is one request: the L1 call, then one part raised a level. Every call ran through `animate_puppets` and its frames were checked (tests/gallery/visuals/test_rigs_examples.py). Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples attach and layers#<Section>`. Guides: [[Manual/Agent/IK and physics guide#L3 attach]], [[Manual/Agent/Layers and stacking guide]]; field lists `animate_puppets` `about=attach`, `about=layers`, `about=cutout_layers`.

## Riding on something

A fox rides a boat across the meadow pond.

L1. Shows: `attach {to, part}` on the rider: its feet sit on the boat's `deck` and it moves and tilts with it.
Gotcha: an attached rider takes no `at`; its place comes from the carrier (part names: `show_rig name=outis_boat`, or the error lists them).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "boat", "rig": "outis_boat", "at": "centre"}, {"id": "fox", "rig": "fox", "attach": {"to": "boat", "part": "deck"}, "scale": "small"}], "beats": [{"who": "boat", "do": "sail", "to": "right"}]}
```

L2. Shows: `at [dx, dy]` (scene px from the attach point) moves the fox to the stern, `follow: "position"` keeps it upright while the boat rocks.
Gotcha: `follow` defaults to `position_rotation` (tilts with the part); a passenger who should stay level needs `position`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "boat", "rig": "outis_boat", "at": "centre"}, {"id": "fox", "rig": "fox", "attach": {"to": "boat", "part": "deck", "at": [-60, 0], "follow": "position"}, "scale": "small"}], "beats": [{"who": "boat", "do": "sail", "to": "right"}]}
```

## Holding and dropping

A woman walks along with her phone, then leaves it behind.

L1. Shows: `point: "joint"` holds the phone at the hand's pivot; it swings with the arm.
Gotcha: the default point for a character is `top` (standing on the part); a held thing needs `joint`. Leave `scale` off a held prop: it is drawn at its real size beside the holder, while a scale word (`tiny` ... `huge`) sets a size on screen and makes a phone as big as a torso.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left"}, {"id": "phone", "rig": "mobile_phone", "attach": {"to": "ann", "part": "hand_r", "point": "joint", "at": [6, 0]}}], "beats": [{"who": "ann", "do": "walk", "to": "right"}]}
```

L3. Shows: `until` (seconds): at 1.5 s she lets go and the phone keeps its world place while she walks on.
Gotcha: a let-go thing stays where it was let go (no gravity); `from` / `until` or a list of events (on, off, on again) set when it is held.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left"}, {"id": "phone", "rig": "mobile_phone", "attach": {"to": "ann", "part": "hand_r", "point": "joint", "at": [6, 0], "until": 1.5}}], "beats": [{"who": "ann", "do": "walk", "to": "right"}]}
```

## Jumping on and off

The fox jumps onto a sailing boat, rides it, then jumps off.

L3. Shows: a beat `to {"id", "part"}` aims a motion at a moving part, `attach: true` connects at the beat's end, `detach: true` lets go at the next beat's start.
Gotcha: give the boat a long beat (`length`) so it is still sailing while the fox jumps on and off.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "boat", "rig": "outis_boat", "at": "left"}, {"id": "fox", "rig": "fox", "at": "left_edge", "scale": "small"}], "beats": [{"who": "boat", "do": "sail", "to": "right", "length": "long"}, {"who": "fox", "do": "jump", "to": {"id": "boat", "part": "deck"}, "attach": true, "start": "with_previous"}, {"who": "fox", "do": "jump", "to": "right_edge", "detach": true}]}
```

## Attached scene elements

A label that rides on a moving box.

L1. Shows: a scene element's `attach {to, point}` instead of its own `x`, `y`: the label sits on the box's top and moves with it.
Gotcha: on elements the default point is `centre`; use `top` for a label standing on the box.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 3, "elements": [{"type": "rect", "id": "box", "x": 100, "y": 300, "w": 160, "h": 120, "radius": 10, "fill": "#5e81ac", "animate": {"x": [[0, 100], [3, 700]]}}, {"type": "text", "text": "Fragile", "size": 28, "colour": "#eceff4", "anchor": "baseline", "attach": {"to": "box", "point": "top", "at": [0, -10]}}]}}
```

## Cutout planes

A fox runs up to a person and stops behind her legs, with far trees on their own plane.

L1. Shows: `below` (or `above`) another character's or scenery piece's id: the fox runs up to touch and stays behind the person.
Gotcha: without these the cast is ordered by its ground line (lower on screen = in front); add order keys only where that is wrong.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "pip", "rig": "person", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left", "below": "pip"}], "beats": [{"who": "fox", "do": "run", "to": "pip", "gap": "touch"}, {"who": "pip", "do": "wave"}]}
```

L2. Shows: top-level `layers` declares a far plane with parallax `depth`; trees on it, scenery pieces split with `scenery.layer`, and `front_rows` of front grass.
Gotcha: `depth` only shows under a moving camera; front rows hide a small tuft standing low in the cast (noted as covered), so drop it or lower `front_rows`.

```json animate_puppets
{"recipe": "cutout", "layers": [{"name": "far", "depth": 1}], "scenery": {"preset": "meadow", "grass": "lots", "front_rows": 2, "layer": {"backdrop": "background", "back_grass": "far", "front_grass": "foreground", "front_grass_2": "foreground"}}, "characters": [{"id": "oak1", "rig": "deciduous_tree", "at": "left_edge", "layer": "far"}, {"id": "oak2", "rig": "deciduous_tree", "at": "right_edge", "layer": "far"}, {"id": "pip", "rig": "person", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left", "below": "pip"}], "beats": [{"who": "fox", "do": "run", "to": "pip", "gap": "close"}, {"who": "pip", "do": "wave"}]}
```

L3. Shows: a beat's `front: true` restacks its character from that beat's start: the fox hides behind the bush, then comes out in front.
Gotcha: a restack holds from its beat on; give a later beat `back: true` (or `below`) to send it back.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "bush", "rig": "herb", "at": "centre", "scale": "huge"}, {"id": "fox", "rig": "fox", "at": "left", "below": "bush"}], "beats": [{"who": "fox", "do": "walk", "to": "centre"}, {"who": "fox", "do": "walk", "to": "right", "front": true}]}
```

## Scene draw order

A title over a landscape, a fox passing a tree, and a misty layer.

L1. Shows: `z` (higher in front, whatever the list order) and `layer: "top"` for a title that stays over everything; the result's `stacking (back to front)` line says the order drawn.
Gotcha: two overlapping items with no `z` are ordered by the list and noted; give each overlapping item its own `z`.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#cfe8f5", "elements": [{"type": "text", "text": "Autumn", "x": 30, "y": 50, "size": 32, "colour": "#1b2a38", "layer": "top", "anchor": "baseline_left"}, {"type": "rect", "id": "fox", "x": 220, "y": 220, "w": 200, "h": 60, "radius": 30, "fill": "#e07a1f", "z": 2}, {"type": "rect", "id": "tree", "x": 290, "y": 80, "w": 60, "h": 200, "fill": "#3f7d20", "z": 1}]}}
```

L2. Shows: `z: "ground"`: whoever stands lower on screen is in front, re-checked every frame, so the fox walking down passes in front of the tree.
Gotcha: `"ground"` sorts by the lowest drawn part of each; a tall thin tree's foot is low, so the fox passes in front only once its own bottom is lower.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#cfe8f5", "duration": 2, "elements": [{"type": "rect", "id": "tree", "x": 290, "y": 80, "w": 60, "h": 200, "fill": "#3f7d20", "z": "ground"}, {"type": "rect", "id": "fox", "x": 220, "y": 90, "w": 200, "h": 60, "radius": 30, "fill": "#e07a1f", "z": "ground", "animate": {"y": [[0, 90], [2, 260]]}}]}}
```

L2. Shows: declared `layers` in order back to front, with `opacity` and `blur` on a whole plane (mist).
Gotcha: an undeclared layer name is an error with a did-you-mean; declare it in `layers` first.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#9fd3f0", "layers": [{"name": "sky"}, {"name": "mist", "opacity": 0.5, "blur": 6}], "elements": [{"type": "circle", "x": 470, "y": 110, "r": 40, "fill": "#f2c14e", "layer": "sky", "anchor": "centre"}, {"type": "rect", "x": 0, "y": 230, "w": 640, "h": 130, "fill": "#6fa46a"}, {"type": "rect", "x": 0, "y": 200, "w": 640, "h": 60, "fill": "#ffffff", "layer": "mist"}]}}
```

## Related

- [[Manual/Agent/IK and physics guide]]: every attach key, events, chains.
- [[Manual/Agent/Layers and stacking guide]]: layers on every route, storyboard and video tracks.
- [[Manual/Agent/Rigs examples physics and IK]]: jumps, bounces, IK.
