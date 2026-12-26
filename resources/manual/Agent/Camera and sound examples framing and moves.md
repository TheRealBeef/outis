---
area: visuals
title: Camera and sound examples framing and moves
summary: "Verified camera examples for recipe cutout and scenes, one feature per section, each a ladder L1 names -> L2 numbers -> L3 keys: shot framings and two-shots, follow and its smoothing, planned moves and cuts, keys on a beat's realised time (at_beat), shake / letterbox / safe lines, bounds, depth and parallax."
aliases: [Camera examples, Framing examples, Parallax examples, Camera keys examples]
---
# Camera and sound examples framing and moves

Verified camera examples for recipe cutout and scenes, one feature per section, each a ladder L1 names -> L2 numbers -> L3 keys: shot framings and two-shots, follow and its smoothing, planned moves and cuts, keys on a beat's realised time (at_beat), shake / letterbox / safe lines, bounds, depth and parallax.

Each block is a whole `animate_puppets` call: copy it, change the names. Every call was rendered through the real tool and its frames looked at; a test runs them all. The result's `Camera:` line is the measured camera (keys as start -> arrival, zoom and pan moves): read it, not the alt text. `Shows:` says what it renders, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Camera and sound examples framing and moves#<Section>`. Music and sound: [[Manual/Agent/Camera and sound examples music and sound]]. The rules: [[Manual/Agent/Camera and sound guide]] (`about=guide_camera`), `about=camera`.

## Shot framings

Request: "a medium shot of the fox as it walks, in a film frame".

**L1** Shows: a medium framing that keeps the walking fox in shot, with letterbox bars.
Gotcha: a framing word needs a `subject` (`"camera": "medium"` alone has no one to frame); `letterbox` goes INSIDE `camera`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"framing": "medium", "subject": "fox", "letterbox": true}, "characters": [{"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "right"}, {"who": "fox", "do": "look_around"}]}
```

**L1** Shows: a two-shot of Ana and Ben talking (both kept in frame).
Gotcha: `two_shot` and `over_the_shoulder` need `subject` AND `other`; short names work (`cu`, `ms`, `ots`, `two`).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "camera": {"framing": "two_shot", "subject": "ana", "other": "ben"}, "characters": [{"id": "ana", "rig": "person", "at": "left"}, {"id": "ben", "rig": "office_worker", "at": "right", "facing": "left"}], "beats": [{"who": "ana", "do": "talk", "say": "Shall we go?"}, {"who": "ben", "do": "nod", "say": "Yes."}]}
```

**L2** Shows: the same pair framed by numbers: zoom 1.3 on a fixed look-at point between them.
Gotcha: `x`, `y` is the point put at the frame centre (px or words), `zoom` 2 = twice as close; with `x`/`y` there is no `subject`.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "camera": {"x": "centre", "y": 640, "zoom": 1.3}, "characters": [{"id": "ana", "rig": "person", "at": "left"}, {"id": "ben", "rig": "office_worker", "at": "right", "facing": "left"}], "beats": [{"who": "ana", "do": "talk", "say": "Shall we go?"}, {"who": "ben", "do": "nod", "say": "Yes."}]}
```

## Follow and smoothing

Request: "follow the dog as it runs across the field".

**L1** Shows: the camera follows the running dog past the frame edges.
Gotcha: on a backdrop as wide as the frame the follow pans only as far as the drawing (held, noted); zoom in (L2) or draw a wider backdrop to give it room. A chase already gets a follow camera; `"camera": false` turns it off.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"follow": "dog"}, "characters": [{"id": "dog", "rig": "dog", "at": "left_edge"}], "beats": [{"who": "dog", "do": "run", "to": "right_edge"}]}
```

**L2** Shows: a closer follow with lag 0.6 s, 25 % lead room ahead of the dog, a 20 px deadzone and a light handheld shake.
Gotcha: `lead_room` is space AHEAD of a moving subject (px or "NN%", at most 40 %), `lead` looks ahead in seconds; both are camera keys, not beat keys.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"follow": "dog", "lag": 0.6, "lead_room": "25%", "zoom": 1.4, "deadzone": 20, "shake": {"amount": 3, "speed": 6}}, "characters": [{"id": "dog", "rig": "dog", "at": "left_edge"}], "beats": [{"who": "dog", "do": "run", "to": "right_edge"}]}
```

## Planned moves and cuts

Request: "open wide on the rabbit, push in, then cut to the fox and follow it".

**L3** Shows: wide on the rabbit, a push in from 0.5 s arriving at 1.5 s, a cut to the fox at 2.6 s, then following it.
Gotcha: key `t` is when the move STARTS, `length` (default 1.5 s) how long it takes to arrive; a key at t 0 without length is the opening shot; `cut: true` jumps.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"keys": [{"t": 0, "framing": "wide", "subject": "rabbit"}, {"t": 0.5, "length": 1, "framing": "close", "subject": "rabbit", "ease": "in_out"}, {"t": 2.6, "cut": true, "framing": "medium", "subject": "fox"}, {"t": 3.4, "follow": "fox"}]}, "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "rabbit", "do": "graze"}, {"who": "rabbit", "do": "ear_flick"}, {"who": "fox", "do": "look_around", "start": 2.6}, {"who": "fox", "do": "run", "to": "rabbit", "gap": "near", "flee": true}]}
```

**L3** Shows: a slow roll and zoom by numbers: 0 to 6 degrees of roll and zoom 1 to 1.5 over 3 s from 0.5 s.
Gotcha: `rotate` is roll in degrees (+ turns the picture clockwise); with `duration` set, a key arriving after the end is cut part-way (noted).

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "duration": 4, "camera": {"keys": [{"t": 0, "x": "centre", "y": 600, "zoom": 1}, {"t": 0.5, "length": 3, "zoom": 1.5, "rotate": 6, "ease": "in_out"}]}, "characters": [{"id": "owl", "rig": "owl", "at": "centre"}], "beats": [{"who": "owl", "do": "look_around", "length": 3.4}]}
```

**L3** Shows: an 8 s clip that pushes in on the pair in its last 2 s; the wide opening keeps the person whole while the fox walks in from off screen.
Gotcha: key `t` / `length` are clip seconds, what the viewer sees: `fit` scales the beats, never the keys (last 2 s of 8 = `t` 6). To land with a beat whatever its pace, use `at_beat`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "fit": 8, "camera": {"keys": [{"t": 0, "framing": "wide", "subject": "fox", "other": "person"}, {"t": 6, "length": 2, "framing": "two_shot", "subject": "fox", "other": "person"}]}, "characters": [{"id": "fox", "rig": "fox", "at": "offscreen_left"}, {"id": "person", "rig": "person", "at": "right", "facing": "left"}], "beats": [{"who": "fox", "do": "walk", "to": "person", "gap": "close"}, {"who": "fox", "do": "idle", "say": "Hello!"}]}
```

## Keys on a beat

Request: "push in on the fox the moment its pounce lands".

**L3** Shows: a key at `{"at_beat": 1, "at": "end"}` = the realised end of beats[1] (the pounce), so the close-up lands with it whatever pace the engine chose.
Gotcha: `at_beat` counts beats[] entries from 0 (cutout only); `{"beat": n}` is a MUSIC beat from `audio` / `markers`, not a beats[] entry.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"keys": [{"t": 0, "framing": "wide", "subject": "fox"}, {"t": {"at_beat": 1, "at": "end", "offset": -0.2}, "length": 0.6, "framing": "close", "subject": "fox"}]}, "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "centre", "speed": "slow"}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch", "react": "flee"}]}
```

## Bounds

Request: "let the camera pan past the drawing's edge into the dark".

**L2** Shows: a keyed pan beyond the backdrop (`bounds: "none"`) on a scene whose drawing is wider than the frame.
Gotcha: by default the camera never shows past the drawing (it holds and says how far); give `bounds [x0, y0, x1, y1]` or `"none"`, and draw the backdrop wider when the camera travels.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "duration": 4, "background": "#101418", "camera": {"bounds": "none", "keys": [{"t": 0, "x": 640, "y": 360}, {"t": 0.5, "length": 3, "x": 2200, "y": 360}]}, "elements": [{"type": "rect", "x": 0, "y": 0, "w": 2400, "h": 720, "fill": "#2b4b6f"}, {"type": "repeat", "count": 8, "element": {"type": "circle", "x": "150 + 300*i", "y": 540, "r": 90, "fill": "#e0b84f", "anchor": "centre"}}, {"type": "text", "text": "the end of the road", "x": 2350, "y": 300, "size": 48, "colour": "#ffffff", "anchor": "right"}]}}
```

## Depth and parallax

Request: "a car drives along a road; hills far behind, bushes close in front".

**L2** Shows: the camera follows the car; hills at `depth` 6 slide slowly, bushes at -0.4 rush past, the title stays put (`"screen"`).
Gotcha: depth 0 moves with the camera, larger = further and slower (9 = sky), negative = nearer and faster; `"screen"` fixes a title to the frame.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "duration": 5, "background": "#9fd3f0", "camera": {"follow": "car", "lag": 0.4}, "elements": [{"type": "repeat", "depth": 6, "count": 10, "element": {"type": "circle", "x": "150 + 420*i", "y": 600, "r": 170, "fill": "#8cbf86", "anchor": "centre"}}, {"type": "rect", "x": 0, "y": 590, "w": 5200, "h": 130, "fill": "#5c5c5c"}, {"type": "group", "id": "car", "x": 200, "y": 600, "animate": {"x": [[0, 200], [5, 3600]]}, "children": [{"type": "rect", "x": -90, "y": -62, "w": 180, "h": 56, "r": 16, "fill": "#d9534f"}, {"type": "circle", "x": -50, "y": -6, "r": 20, "fill": "#222222", "anchor": "centre"}, {"type": "circle", "x": 50, "y": -6, "r": 20, "fill": "#222222", "anchor": "centre"}]}, {"type": "repeat", "depth": -0.4, "count": 40, "element": {"type": "rect", "x": "40 + 150*i", "y": 670, "w": 18, "h": 50, "fill": "#3f6b3a"}}, {"type": "text", "text": "Road trip", "x": 60, "y": 90, "size": 56, "colour": "#1b2a38", "depth": "screen", "anchor": "baseline_left"}]}}
```

**L2** Shows: the same idea on a cutout: the meadow's own depths (sky 9, hills 3, cast 0, front grass -0.15) under a zoomed follow camera, trees moved to a far layer at depth 2.
Gotcha: depth goes on a named layer declared in top-level `layers` (`{"name": "far", "depth": 2}`), then pieces join it with `layer`; a cutout character has no `depth` key.

```json animate_puppets
{"recipe": "cutout", "layers": [{"name": "far", "depth": 2}], "scenery": {"preset": "meadow", "trees": 4, "layer": {"trees": "far"}}, "camera": {"follow": "horse", "zoom": 1.6}, "characters": [{"id": "horse", "rig": "horse", "at": "left_edge"}], "beats": [{"who": "horse", "do": "walk", "to": "right_edge"}]}
```

## Related

- [[Manual/Agent/Camera and sound guide]]: procedure, carry rules, errors.
- [[Manual/Agent/Camera and sound examples music and sound]]: music beats, markers, snap, sound effects.
- [[Manual/Agent/Cutout examples cast and places]]: the cast the camera frames.
- [[Manual/Agent/Layers and stacking guide]]: named layers and their depths.
