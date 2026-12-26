---
area: visuals
title: Scene examples groups states and layers
summary: "Verified draw_custom scene examples to copy, one feature each, L1 to L4: groups and joints, shots inside one scene, states, sprites, named layers, a spec file of your own."
aliases: [Scene states examples, Scene joints examples, Scene layers examples]
---
# Scene examples groups states and layers

Verified draw_custom scene examples to copy, one feature each, L1 to L4: groups and joints, shots inside one scene, states, sprites, named layers, a spec file of your own.

Each section is one request as a ladder: the plainest call first, then the one part raised a level (L1 names and words, L2 numbers, L3 shape over time, L4 your own file). Every call is whole, was rendered through `draw_custom` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Scene examples groups states and layers#<Section>`. More: [[Manual/Agent/Scene examples shapes and text]], [[Manual/Agent/Scene examples colour and light]], [[Manual/Agent/Scene examples motion and keys]], [[Manual/Agent/Scene examples timing and order]], [[Manual/Agent/Scene examples maths and paths]]. The guide: [[Manual/Agent/Scenes and layers guide]].

## Groups and joints

A desk lamp whose arm bends at the elbow and nods its head.

**L2** Shows: a `group` moves its children together; children are drawn in the group's coordinates (around 0, 0).
Gotcha: a child's `x`, `y` is relative to the group, so a child at 0, 0 sits at the group's point, not the frame's corner.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "loop": false, "alt": "A whole desk lamp slides in from the left", "elements": [{"type": "rect", "x": 0, "y": 320, "w": 640, "h": 40, "fill": "surface_alt"}, {"type": "group", "x": 320, "y": 320, "animate": {"x": [[0, -100], [1.2, 320, "out"]]}, "children": [{"type": "rect", "x": -50, "y": -14, "w": 100, "h": 14, "r": 6, "fill": "#4c566a"}, {"type": "rect", "x": -6, "y": -134, "w": 12, "h": 124, "r": 6, "fill": "#81a1c1"}, {"type": "path", "d": "M -20 -150 L 40 -150 L 60 -110 L -40 -110 Z", "fill": "#ebcb8b"}]}]}}
```

**L3** Shows: the joint idiom: each joint is a group at the joint with `origin: "xy"` and its parts drawn round 0, 0; the upper arm sways, the forearm adds its own bend, the head nods.
Gotcha: give every joint group `origin: "xy"`; the default pivot (the group's box centre) makes the arm slide instead of bend.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A desk lamp bends its arm at the elbow and nods its head over the desk", "elements": [{"type": "rect", "x": 0, "y": 320, "w": 640, "h": 40, "fill": "surface_alt"}, {"type": "group", "x": 300, "y": 306, "origin": "xy", "children": [{"type": "rect", "x": -50, "y": 0, "w": 100, "h": 14, "r": 6, "fill": "#4c566a"}, {"type": "group", "x": 0, "y": 0, "origin": "xy", "rotate": "-20 + 12*sin(2*pi*t/dur)", "children": [{"type": "rect", "x": -6, "y": -110, "w": 12, "h": 110, "r": 6, "fill": "#81a1c1"}, {"type": "circle", "x": 0, "y": -110, "r": 9, "anchor": "centre", "fill": "#5e81ac"}, {"type": "group", "x": 0, "y": -110, "origin": "xy", "rotate": "70 + 20*sin(2*pi*t/dur + 1)", "children": [{"type": "rect", "x": -5, "y": -100, "w": 10, "h": 100, "r": 5, "fill": "#81a1c1"}, {"type": "group", "x": 0, "y": -100, "origin": "xy", "rotate": "60 + 15*sin(4*pi*t/dur)", "children": [{"type": "path", "d": "M -22 0 L 22 0 L 40 44 L -40 44 Z", "fill": "#ebcb8b"}]}]}]}]}]}}
```

## Shots inside one scene

Two short shots in one clip: a title, then a chart bar that grows.

**L3** Shows: group `start`: each group's clock (its keys, its children's `t`) begins that many seconds in, so each shot is written from 0.
Gotcha: `start` does not hide a group before it begins; fade it in (opacity key at its own t 0) and out, or the second shot shows from frame 0.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 4, "loop": false, "alt": "The title Q3 sales fades in and out, then a green bar grows to 72 percent", "elements": [{"type": "group", "start": 0, "animate": {"opacity": [[0, 0], [0.4, 1], [1.6, 1], [2, 0]]}, "children": [{"type": "text", "text": "Q3 sales", "x": 320, "y": 180, "anchor": "centre", "size": 64, "weight": 700}]}, {"type": "group", "start": 2, "opacity": 0, "animate": {"opacity": [[0, 0], [0.3, 1]]}, "children": [{"type": "rect", "x": 120, "y": 160, "w": 400, "h": 40, "r": 8, "fill": "surface_alt"}, {"type": "rect", "x": 120, "y": 160, "w": 0, "h": 40, "r": 8, "fill": "good", "animate": {"w": [[0.3, 0], [1.6, 288]]}}, {"type": "text", "text": "72% of target", "x": 120, "y": 230, "anchor": "top_left", "size": 24}]}]}}
```

## States

A sign-up form step that changes into the confirmation: same ids tween, new ones fade in.

**L3** Shows: `states [{t, elements}]`: an id in both states tweens its numbers and colours (the button grows and turns green), a changed text cross-fades, a new id fades in.
Gotcha: tweening needs the same `id` in both states (without ids every element just cross-fades); give overlapping ids a `z` in every state, as the box's -1 here.

```json draw_custom
{"scene": {"width": 640, "height": 360, "hold": 1, "alt": "A grey Sign up button grows into a green confirmation panel and a check appears", "states": [{"t": 0, "elements": [{"type": "rect", "id": "box", "z": -1, "x": 240, "y": 150, "w": 160, "h": 60, "r": 30, "fill": "surface_alt"}, {"type": "text", "id": "label", "text": "Sign up", "x": 320, "y": 180, "anchor": "centre", "size": 24}]}, {"t": 1.2, "elements": [{"type": "rect", "id": "box", "z": -1, "x": 160, "y": 100, "w": 320, "h": 160, "r": 20, "fill": "good"}, {"type": "text", "id": "label", "text": "You're in", "x": 320, "y": 216, "anchor": "centre", "size": 30, "colour": "#ffffff"}, {"type": "icon", "id": "tick", "name": "check", "x": 296, "y": 112, "size": 44, "colour": "#ffffff"}]}]}}
```

**L3** Shows: several states without `t`, spaced by `step` seconds, with a `transition` length, an `ease` and `elements` shown in every state (the progress dots and title).
Gotcha: `step` is the time between states and `transition` the tween inside it; a transition longer than the step is cut to it.

```json draw_custom
{"scene": {"width": 640, "height": 360, "step": 1.2, "transition": 0.5, "ease": "out", "hold": 1, "alt": "A three-step onboarding: a highlight moves from step 1 to 2 to 3 while the text below changes", "elements": [{"type": "text", "text": "Getting started", "x": 320, "y": 50, "anchor": "top", "size": 28, "weight": 700}, {"type": "repeat", "count": 3, "element": {"type": "circle", "x": "220 + 100*i", "y": 150, "r": 24, "anchor": "centre", "fill": "surface_alt"}}], "states": [{"elements": [{"type": "circle", "id": "on", "x": 220, "y": 150, "r": 30, "anchor": "centre", "fill": "accent", "z": -1}, {"type": "text", "id": "say", "text": "Make an account", "x": 320, "y": 240, "anchor": "top", "size": 24}]}, {"elements": [{"type": "circle", "id": "on", "x": 320, "y": 150, "r": 30, "anchor": "centre", "fill": "accent", "z": -1}, {"type": "text", "id": "say", "text": "Pick a plan", "x": 320, "y": 240, "anchor": "top", "size": 24}]}, {"elements": [{"type": "circle", "id": "on", "x": 420, "y": 150, "r": 30, "anchor": "centre", "fill": "good", "z": -1}, {"type": "text", "id": "say", "text": "Invite your team", "x": 320, "y": 240, "anchor": "top", "size": 24}]}]}}
```

## Sprites

The onboarding clip made just before plays inside a new scene, twice, side by side.

**L2** Shows: a `sprite` with `ref` = an animated Gallery item plays that item's own frames (no `cols` / `rows` needed); `flip_x` mirrors the second copy.
Gotcha: a sprite sheet picture needs `cols` + `rows` (or `frame_w` + `frame_h`) to be sliced; only an animated Gallery item plays without them. Leave `duration` out: the scene runs as long as the clip it plays (a shorter one is raised, with a note).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#111318", "alt": "Two copies of the onboarding clip playing side by side, the right one mirrored, with a label", "elements": [{"type": "sprite", "ref": "<gallery_id>", "x": 20, "y": 80, "w": 288, "h": 162}, {"type": "sprite", "ref": "<gallery_id>", "x": 332, "y": 80, "w": 288, "h": 162, "flip_x": true}, {"type": "text", "text": "Before and after", "x": 320, "y": 290, "anchor": "top", "size": 24, "animate": {"opacity": [[0, 0], [1, 1]]}}]}}
```

## Named layers

A night street: sky behind, a mist layer, a title always on top.

**L1** Shows: the built-in layers by name (`background`, `midground` default, `foreground`, `top`): the title is listed first yet draws on top.
Gotcha: list order only breaks ties inside one layer; a `layer` name wins over where the element sits in the list.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "#0f1830", "alt": "The title Night shift over dark houses with a yellow moon", "elements": [{"type": "text", "text": "Night shift", "x": 30, "y": 60, "anchor": "baseline_left", "size": 40, "weight": 700, "colour": "#f2f2f2", "layer": "top"}, {"type": "circle", "x": 480, "y": 90, "r": 40, "anchor": "centre", "fill": "#f6e3a1", "layer": "background"}, {"type": "rect", "x": 60, "y": 200, "w": 140, "h": 160, "fill": "#1d2a44"}, {"type": "rect", "x": 240, "y": 170, "w": 120, "h": 190, "fill": "#22304d"}, {"type": "rect", "x": 400, "y": 220, "w": 180, "h": 140, "fill": "#1d2a44"}]}}
```

**L2** Shows: `layers [{name, opacity, blur, ...}]` declares your own planes back to front; a soft mist layer sits between the houses and the title, and `above` puts the lit window over its house.
Gotcha: declared layers draw in the order of the `layers` list; an element naming an undeclared layer is an error, so declare it first.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "#0f1830", "layers": [{"name": "town"}, {"name": "mist", "opacity": 0.35, "blur": 10}], "alt": "Dark houses with one lit window under a soft band of mist, the moon behind and the title on top", "elements": [{"type": "text", "text": "Night shift", "x": 30, "y": 60, "anchor": "baseline_left", "size": 40, "weight": 700, "colour": "#f2f2f2", "layer": "top"}, {"type": "circle", "x": 480, "y": 90, "r": 40, "anchor": "centre", "fill": "#f6e3a1", "layer": "background"}, {"type": "rect", "id": "house", "x": 240, "y": 170, "w": 120, "h": 190, "fill": "#22304d", "layer": "town"}, {"type": "rect", "x": 60, "y": 200, "w": 140, "h": 160, "fill": "#1d2a44", "layer": "town"}, {"type": "rect", "x": 285, "y": 210, "w": 30, "h": 40, "fill": "#f6c85f", "layer": "town", "above": "house"}, {"type": "rect", "x": 0, "y": 250, "w": 640, "h": 70, "fill": "#c8d3e8", "layer": "mist"}]}}
```

## A spec file of your own

A wave drawn from 60 computed points: too many numbers to type into a call.

**L4** Shows: python writes the whole `{"scene": ...}` to a workspace file, then `from_workspace` renders it; the numbers never pass through the chat.
Gotcha: never hand-copy big JSON into the call; write the file and pass its path (and fix the script, not the file, when it is wrong).

```python
import json, math
pts = [[20 + 10 * k, 180 - 110 * math.sin(k / 6) * math.exp(-k / 50)] for k in range(61)]
els = [{"type": "line", "x": 20, "y": 180, "x2": 620, "y2": 180, "stroke": "border", "stroke_width": 2},
       {"type": "path", "points": pts, "stroke": "accent", "stroke_width": 4, "animate": {"reveal": [[0, 0], [2.5, 1]]}},
       {"type": "text", "text": "Damped wave", "x": 20, "y": 40, "anchor": "baseline_left", "size": 26, "weight": 700}]
json.dump({"scene": {"width": 640, "height": 360, "duration": 3, "loop": False, "alt": "A damped wave draws itself from left to right", "elements": els}}, open("wave.json", "w"))
```

Shows: the call reads the file written above.
Gotcha: the file holds the whole call body (`{"scene": {...}}`), not just the elements list.

```json draw_custom
{"from_workspace": "wave.json"}
```
