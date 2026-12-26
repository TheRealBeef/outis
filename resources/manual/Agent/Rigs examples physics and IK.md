---
area: visuals
title: Rigs examples physics and IK
summary: "Verified examples to copy, L1 names to L3 times and targets: jumps and landings on cutout beats, jumps on scene elements (height, hang, squash, onto another element, several in a row), bounces, settle and overshoot, look-at with limits, two-bone and chain IK on drawn limbs with a moving target, foot planting."
aliases: [Physics examples, Jump examples, IK examples, Bounce examples]
---
# Rigs examples physics and IK

Verified examples to copy, L1 names to L3 times and targets: jumps and landings on cutout beats, jumps on scene elements (height, hang, squash, onto another element, several in a row), bounces, settle and overshoot, look-at with limits, two-bone and chain IK on drawn limbs with a moving target, foot planting.

Each section is one request: the L1 name first, then the one part raised to L2 numbers or L3 times and targets. Every call ran through `animate_puppets` and its frames were checked (tests/gallery/visuals/test_rigs_examples.py). Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples physics and IK#<Section>`. The guide: [[Manual/Agent/IK and physics guide]]; field lists `animate_puppets` `about=physics`.

## A jump on a cutout beat

A child jumps for joy, then a dog leaps to the middle and lands.

L1. Shows: `jump` words on a beat (`hop`, `small`, `jump`, `big`, `leap`: x the character's height) and `land: true` (squash and dust where the beat ends).
Gotcha: a jump too high for the frame is capped with a note; give the jumper `scale: "small"` (or a taller frame) instead of a smaller word.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "pip", "rig": "person", "at": "left", "scale": "small"}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left", "scale": "small"}], "beats": [{"who": "pip", "do": "idle", "jump": "big"}, {"who": "dog", "do": "run", "to": "centre", "jump": "leap", "land": true, "start": "with_previous"}]}
```

L2. Shows: `jump` as numbers on the beat: `height` (px), `hang` (0-0.9, time floating at the top), `squash` (0-0.6) for a floaty, cartoon jump.
Gotcha: `height` is px on screen, not a share; read the `jump` row in the result to see what it reached.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "pip", "rig": "person", "at": "left", "scale": "small"}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left", "scale": "small"}], "beats": [{"who": "pip", "do": "idle", "jump": {"height": 220, "hang": 0.4, "squash": 0.45}}, {"who": "dog", "do": "run", "to": "centre", "jump": "leap", "land": true, "start": "with_previous"}]}
```

## A jump in a scene

A jelly blob jumps onto a rock, then hops off.

L1. Shows: `jump` by name on any scene element (crouch, arc, stretch, squash and dust on landing, about the element's feet).
Gotcha: feet = the bottom centre of the element's box; a shape with its box floating above the ground lands in mid-air.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 3, "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "rect", "id": "blob", "x": 120, "y": 360, "w": 80, "h": 80, "radius": 30, "fill": "#ebcb8b", "jump": "big"}]}}
```

L3. Shows: a list of jumps with `at` (seconds) and `to` (another element's id, or `dx` / `dy`), each with its own L2 numbers; each starts after the last landing.
Gotcha: `to` an element lands on its top edge; a target that moves is followed only up to take-off.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 5, "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "rect", "id": "rock", "x": 560, "y": 340, "w": 220, "h": 100, "radius": 30, "fill": "#4c566a"}, {"type": "rect", "id": "blob", "x": 120, "y": 360, "w": 80, "h": 80, "radius": 30, "fill": "#ebcb8b", "jump": [{"at": 0.5, "to": "rock", "height": 220, "hang": 0.3, "squash": 0.4}, {"at": 2.4, "dx": 170, "dy": 100, "height": 120, "dust": 8}]}]}}
```

## Bounce

A rubber ball dropped on the floor bounces to rest.

L1. Shows: `bounce: true`: hops in place, each half as high.
Gotcha: give a circle `anchor: "centre"` so `x`, `y` is its centre; the floor is found from where it stands.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 3, "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "circle", "id": "ball", "x": 480, "y": 380, "r": 60, "fill": "#e8862f", "anchor": "centre", "bounce": true}]}}
```

L2. Shows: `bounce` numbers: `floor` (y px), `height`, `times`, `decay` (each bounce's share of the last), `dx` (px moved per bounce).
Gotcha: `decay` near 1 never settles; 0.5-0.7 reads as rubber, 0.3 as a heavy ball.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "circle", "id": "ball", "x": 160, "y": 380, "r": 60, "fill": "#e8862f", "anchor": "centre", "bounce": {"floor": 440, "height": 260, "times": 5, "decay": 0.6, "dx": 120}}]}}
```

## Settle and overshoot

A card slides in from the right and springs into place.

L1. Shows: `settle: true` on an element with its own `animate` keys: it springs past each key and settles.
Gotcha: `settle` acts on keys you gave; on an element that does not move it changes nothing.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 2, "elements": [{"type": "rect", "id": "card", "x": 340, "y": 200, "w": 280, "h": 160, "radius": 14, "fill": "#a3be8c", "animate": {"x": [[0, 960], [0.8, 340]]}, "settle": true}]}}
```

L2. Shows: `settle {amount, seconds}`: a bigger, longer spring.
Gotcha: `amount` above 0.6 swings far past the key; keep the element clear of the frame edge.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 2.5, "elements": [{"type": "rect", "id": "card", "x": 340, "y": 200, "w": 280, "h": 160, "radius": 14, "fill": "#a3be8c", "animate": {"x": [[0, 960], [0.8, 340]]}, "settle": {"amount": 0.5, "seconds": 1.2}}]}}
```

## Look at

A frog's eye-stalk follows a fly buzzing round.

L1. Shows: `look_at: "<id>"` turns the element toward another every frame.
Gotcha: the turn is about the element's `origin`; a stalk turning about its middle spins in place: set `origin: "left"` (its base).

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "elements": [{"type": "rect", "id": "stalk", "x": 480, "y": 400, "w": 160, "h": 16, "radius": 8, "fill": "#a3be8c", "origin": "left", "look_at": "fly"}, {"type": "circle", "id": "fly", "x": 200, "y": 120, "r": 12, "fill": "#bf616a", "anchor": "centre", "animate": {"x": [[0, 160], [2, 800], [4, 300]], "y": [[0, 140], [1, 60], [2, 200], [3, 90], [4, 160]]}}]}}
```

L2. Shows: `look_at {target, rest, limit}`: `rest` = the angle the drawing points at rotate 0, `limit [min, max]` clamps the turn (it never points down into the ground).
Gotcha: angles are degrees clockwise with y down: straight up is -90.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "elements": [{"type": "rect", "id": "stalk", "x": 480, "y": 400, "w": 160, "h": 16, "radius": 8, "fill": "#a3be8c", "origin": "left", "look_at": {"target": "fly", "rest": 0, "limit": [-170, -10]}}, {"type": "circle", "id": "fly", "x": 200, "y": 120, "r": 12, "fill": "#bf616a", "anchor": "centre", "animate": {"x": [[0, 160], [2, 800], [4, 300]], "y": [[0, 140], [1, 60], [2, 200], [3, 90], [4, 160]]}}]}}
```

## IK on a drawn arm

A robot arm on a base reaches for an apple that moves.

L3. Shows: the limb as nested joint groups (`origin: "xy"`, each group's `x`, `y` = its joint in the parent), and scene `ik [{chain, target, bend}]` turning them so the hand sits on the apple.
Gotcha: list the target before the arm so the hand draws over it, and the chain from the root to the end (out of order is an error naming the group).

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "ik": [{"chain": ["shoulder", "elbow", "hand"], "target": "apple", "bend": -1}], "elements": [{"type": "circle", "id": "apple", "x": 320, "y": 180, "r": 22, "fill": "#bf616a", "anchor": "centre", "animate": {"x": [[0, 320], [2, 700], [4, 340]], "y": [[0, 180], [2, 230], [4, 170]]}}, {"type": "rect", "x": 400, "y": 380, "w": 160, "h": 160, "radius": 16, "fill": "#4c566a"}, {"type": "group", "id": "shoulder", "x": 480, "y": 380, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": 0, "y2": -150, "stroke": "#d8dee9", "stroke_width": 22}, {"type": "group", "id": "elbow", "x": 0, "y": -150, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 16, "fill": "#e5e9f0", "anchor": "centre"}, {"type": "line", "x": 0, "y": 0, "x2": 0, "y2": -130, "stroke": "#d8dee9", "stroke_width": 16}, {"type": "group", "id": "hand", "x": 0, "y": -130, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 12, "fill": "#ebcb8b", "anchor": "centre"}]}]}]}]}}
```

L3. Shows: a keyed target `[[t, x, y], ...]` instead of an element, and `bend: 1` for the elbow on the other side.
Gotcha: out of reach the chain points straight at the target (no error); keep the keys within the arm's length.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "ik": [{"chain": ["shoulder", "elbow", "hand"], "target": [[0, 330, 200], [2, 640, 180], [4, 360, 260]], "bend": 1}], "elements": [{"type": "rect", "x": 400, "y": 380, "w": 160, "h": 160, "radius": 16, "fill": "#4c566a"}, {"type": "group", "id": "shoulder", "x": 480, "y": 380, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": 0, "y2": -150, "stroke": "#d8dee9", "stroke_width": 22}, {"type": "group", "id": "elbow", "x": 0, "y": -150, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 16, "fill": "#e5e9f0", "anchor": "centre"}, {"type": "line", "x": 0, "y": 0, "x2": 0, "y2": -130, "stroke": "#d8dee9", "stroke_width": 16}, {"type": "group", "id": "hand", "x": 0, "y": -130, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 12, "fill": "#ebcb8b", "anchor": "centre"}]}]}]}]}}
```

## A planted foot

A creature's body sways forward while its foot stays on the ground.

L3. Shows: scene `plant [{chain, contacts, ground}]` holds the chain's end still while it is down (`contacts` in seconds), then the leg catches up.
Gotcha: cutout characters plant their feet by themselves; `plant` is only for limbs you drew; keep the move within the leg's reach.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 2, "plant": [{"chain": ["thigh", "shin", "toe"], "contacts": [[0, 1.6]], "ground": 440}], "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "group", "id": "body", "x": 400, "y": 320, "animate": {"x": [[0, 400], [2, 450, "linear"]]}, "children": [{"type": "rect", "x": -70, "y": -50, "w": 140, "h": 60, "radius": 24, "fill": "#e8862f"}, {"type": "group", "id": "thigh", "x": 30, "y": 0, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": 24, "y2": 52, "stroke": "#c96b1d", "stroke_width": 14}, {"type": "group", "id": "shin", "x": 24, "y": 52, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": -24, "y2": 68, "stroke": "#c96b1d", "stroke_width": 12}, {"type": "group", "id": "toe", "x": -24, "y": 68, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 9, "fill": "#5e3a1a", "anchor": "centre"}]}]}]}]}]}}
```

## Related

- [[Manual/Agent/IK and physics guide]]: every key, errors.
- [[Manual/Agent/Rigs examples attach and layers]]: riding, holding, jumping on and off.
- [[Manual/Agent/Scenes and layers guide]]: elements, keys, groups.
