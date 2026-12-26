---
area: visuals
title: Scene examples timing and order
summary: "Verified draw_custom scene examples to copy, one feature each, L1 to L3: colour changes, pop and squash, swapping draw order, clip length, loop and poster."
aliases: [Scene timing examples, Scene draw order examples]
---
# Scene examples timing and order

Verified draw_custom scene examples to copy, one feature each, L1 to L3: colour changes, pop and squash, swapping draw order, clip length, loop and poster.

Each section is one request as a ladder: the plainest call first, then the one part raised a level (L1 names and words, L2 numbers, L3 shape over time, L4 your own file). Every call is whole, was rendered through `draw_custom` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Scene examples timing and order#<Section>`. More: [[Manual/Agent/Scene examples shapes and text]], [[Manual/Agent/Scene examples colour and light]], [[Manual/Agent/Scene examples motion and keys]], [[Manual/Agent/Scene examples maths and paths]], [[Manual/Agent/Scene examples groups states and layers]]. The guide: [[Manual/Agent/Scenes and layers guide]].

## Colour changes

A traffic light that changes from red to amber to green.

**L2** Shows: colour keys on `fill`: the lamps dim and light at set times; colours tween between keys.
Gotcha: colours tween through the mix between keys; for a hard switch use `"ease": "step"`.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 4, "alt": "A traffic light: red is lit, then amber, then green", "elements": [{"type": "rect", "x": 270, "y": 30, "w": 100, "h": 300, "r": 20, "fill": "#22252c"}, {"type": "circle", "x": 320, "y": 85, "r": 34, "anchor": "centre", "ease": "step", "animate": {"fill": [[0, "#e5484d"], [1.5, "#4a2224"]]}}, {"type": "circle", "x": 320, "y": 180, "r": 34, "anchor": "centre", "ease": "step", "animate": {"fill": [[0, "#4a3d1c"], [1.5, "#f5b938"], [2.5, "#4a3d1c"]]}}, {"type": "circle", "x": 320, "y": 275, "r": 34, "anchor": "centre", "ease": "step", "animate": {"fill": [[0, "#1d3a26"], [2.5, "#46c46a"]]}}]}}
```

**L3** Shows: the colour comes from a scale with a maths `value`: a heat dot that glows from blue to red and back.
Gotcha: a scale `value` outside `min`..`max` is clamped to the end colours, so set the range to what the maths reaches.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A big dot glows from cool blue to hot red and back, labelled Temperature", "elements": [{"type": "circle", "x": 320, "y": 160, "r": 90, "anchor": "centre", "fill": {"scale": "coolwarm", "value": "sin(pi*t/dur)", "min": 0, "max": 1}}, {"type": "text", "text": "Temperature", "x": "centre", "y": 290, "anchor": "top", "size": 24}]}}
```

## Pop and squash

A notification badge pops in, then a ball squashes as it lands.

**L2** Shows: `scale` keys from 0 with a `back` ease pop the badge in; `origin` stays the centre so it grows in place.
Gotcha: `scale` 0 hides the element but it still counts in its group's box; for "not there yet" fade `opacity` too if it carries a shadow or blur.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "loop": false, "alt": "A bell icon with a red badge that pops in on its corner showing 3", "elements": [{"type": "icon", "name": "bell", "x": 260, "y": 120, "size": 120, "colour": "text"}, {"type": "group", "x": 372, "y": 130, "origin": "xy", "ease": "back", "animate": {"scale": [[0.4, 0], [0.9, 1]]}, "children": [{"type": "circle", "x": 0, "y": 0, "r": 26, "anchor": "centre", "fill": "bad"}, {"type": "text", "text": "3", "x": 0, "y": 0, "anchor": "centre", "size": 28, "weight": 800, "colour": "#ffffff"}]}]}}
```

**L2** Shows: `scale_x` and `scale_y` keys with `origin: "bottom"` squash the ball on the floor (the guide's landing idiom).
Gotcha: squash about the `bottom`, or the ball sinks into the floor and lifts off it as it squashes.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 1.6, "loop": false, "alt": "A ball drops onto the floor, squashes flat, then springs back to round", "elements": [{"type": "rect", "x": 0, "y": 300, "w": 640, "h": 60, "fill": "surface_alt"}, {"type": "circle", "x": 290, "y": 40, "r": 30, "fill": "accent", "origin": "bottom", "animate": {"y": [[0, 40, "in"], [0.6, 240]], "scale_y": [[0.6, 1], [0.7, 0.6, "out"], [1, 1, "back"]], "scale_x": [[0.6, 1], [0.7, 1.35, "out"], [1, 1]]}}]}}
```

## Swapping draw order

Two cards: the back one comes to the front, like shuffling.

**L2** Shows: `z` keys with `step` swap which card is in front at 1 s while it slides over.
Gotcha: list order is only the tie-breaker; animate `z` (higher = in front), never reorder the list to "move" something.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2.4, "alt": "A blue card behind a red card slides out, jumps in front, and slides back over it", "elements": [{"type": "rect", "id": "blue", "x": 220, "y": 90, "w": 160, "h": 200, "r": 14, "fill": "s1", "stroke": "bg", "stroke_width": 4, "z": 0, "animate": {"x": [[0, 220], [0.8, 60], [1.6, 220]], "z": [[0, 0, "step"], [0.8, 2]]}}, {"type": "rect", "id": "red", "x": 260, "y": 70, "w": 160, "h": 200, "r": 14, "fill": "s2", "stroke": "bg", "stroke_width": 4, "z": 1}]}}
```

**L3** Shows: `z: "ground"` sorts by the bottom edge: a ball that walks round a post passes in front when lower on screen and behind when higher.
Gotcha: `ground` compares bottom edges in the same layer; give both elements `z: "ground"`, a number on one beats it.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A ball circles a post, passing behind it at the top of its loop and in front at the bottom", "elements": [{"type": "rect", "x": 300, "y": 80, "w": 40, "h": 200, "fill": "#8a7253", "z": "ground"}, {"type": "circle", "x": "320 + 180*sin(2*pi*t/dur)", "y": "250 + 50*cos(2*pi*t/dur)", "r": 26, "anchor": "centre", "fill": "accent", "z": "ground"}]}}
```

## Clip length, loop and poster

A loading spinner for a web page: one second, repeating forever.

**L1** Shows: no `duration` = the last key's time; `loop` true is the default, so a cycle written over the whole clip repeats seamlessly.
Gotcha: a loop is seamless only when the last frame leads into the first: `rotate` ending at 360 equals 0.

```json draw_custom
{"scene": {"width": 320, "height": 320, "alt": "A spinner arc turning once a second", "elements": [{"type": "circle", "x": 160, "y": 160, "r": 70, "anchor": "centre", "fill": "none", "stroke": "surface_alt", "stroke_width": 14}, {"type": "path", "d": "M 160 90 A 70 70 0 0 1 230 160", "stroke": "accent", "stroke_width": 14, "origin": [160, 160], "ease": "linear", "animate": {"rotate": [[0, 0], [1, 360]]}}]}}
```

**L2** Shows: `duration`, `fps` (smoother at 30), `loop` as a play count (plays 3 times, then stops) and `poster` (the thumbnail second).
Gotcha: `loop: false` plays once and stays on the last frame, so end on the frame the user should see; `fps` above 60 or more than 3000 frames is an error.

```json draw_custom
{"scene": {"width": 320, "height": 320, "duration": 1, "fps": 30, "loop": 3, "poster": 0.5, "alt": "A spinner arc turning once a second, three times", "elements": [{"type": "circle", "x": 160, "y": 160, "r": 70, "anchor": "centre", "fill": "none", "stroke": "surface_alt", "stroke_width": 14}, {"type": "path", "d": "M 160 90 A 70 70 0 0 1 230 160", "stroke": "accent", "stroke_width": 14, "origin": [160, 160], "rotate": "360*t/dur"}]}}
```
