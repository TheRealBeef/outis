---
area: visuals
title: Scene examples motion and keys
summary: "Verified draw_custom scene examples to copy, one feature each, L1 to L3: keys and holds, easing, pivots, counting numbers."
aliases: [Scene animation examples, Scene keys examples, Scene easing examples]
---
# Scene examples motion and keys

Verified draw_custom scene examples to copy, one feature each, L1 to L3: keys and holds, easing, pivots, counting numbers.

Each section is one request as a ladder: the plainest call first, then the one part raised a level (L1 names and words, L2 numbers, L3 shape over time, L4 your own file). Every call is whole, was rendered through `draw_custom` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Scene examples motion and keys#<Section>`. More: [[Manual/Agent/Scene examples shapes and text]], [[Manual/Agent/Scene examples colour and light]], [[Manual/Agent/Scene examples timing and order]], [[Manual/Agent/Scene examples maths and paths]], [[Manual/Agent/Scene examples groups states and layers]]. The guide: [[Manual/Agent/Scenes and layers guide]].

## Keys and holds

A "Saved" toast slides up, holds, then slides away.

**L2** Shows: `animate {prop: [[t, value], ...]}`: two keys move, two equal keys hold; before the first key the first value holds.
Gotcha: key values are numbers or colours, never maths strings; a hold is two keys with the same value, not a gap.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A Saved toast slides up from the bottom, holds, then slides back down", "elements": [{"type": "rect", "x": 220, "y": 380, "w": 200, "h": 56, "r": 28, "fill": "surface_alt", "animate": {"y": [[0, 380], [0.6, 280], [2.2, 280], [2.8, 380]]}}, {"type": "icon", "name": "check", "x": 238, "y": 394, "size": 28, "colour": "good", "animate": {"y": [[0, 394], [0.6, 294], [2.2, 294], [2.8, 394]]}}, {"type": "text", "text": "Saved", "x": 280, "y": 408, "anchor": "left", "size": 24, "animate": {"y": [[0, 408], [0.6, 308], [2.2, 308], [2.8, 408]]}}]}}
```

**L2** Shows: the same toast as one `group` (keys once, children follow), an ease per key (`back` overshoots on arrival, `in` speeds up on leaving), `loop: false` and a `poster` time for the Gallery thumbnail.
Gotcha: the ease on key k shapes the move from k to k+1, so the arrival ease goes on the first key, not the second.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "poster": 1.2, "alt": "A Saved toast springs up from the bottom, holds, then drops away", "elements": [{"type": "group", "x": 220, "y": 0, "animate": {"y": [[0, 100, "back"], [0.6, 0], [2.2, 0, "in"], [2.8, 100]]}, "children": [{"type": "rect", "x": 0, "y": 280, "w": 200, "h": 56, "r": 28, "fill": "surface_alt"}, {"type": "icon", "name": "check", "x": 18, "y": 294, "size": 28, "colour": "good"}, {"type": "text", "text": "Saved", "x": 60, "y": 308, "anchor": "left", "size": 24}]}]}}
```

**L3** Shows: scene `keyframes [{t, id, prop: value}]`: the same beats written per time for several ids at once (toast in, badge pops, both out).
Gotcha: keyframes need an `id` on the element (a keyframe for an unknown id is an error); give overlapping ids their own `z`, or the result notes that list order chose.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "alt": "A Saved toast rises, a small red badge pops on its corner, then both slide away", "elements": [{"type": "group", "id": "toast", "x": 220, "y": 100, "children": [{"type": "rect", "x": 0, "y": 280, "w": 200, "h": 56, "r": 28, "fill": "surface_alt"}, {"type": "text", "text": "Saved", "x": 60, "y": 308, "anchor": "left", "size": 24}]}, {"type": "circle", "id": "badge", "x": 410, "y": 282, "r": 12, "anchor": "centre", "fill": "bad", "scale": 0, "z": 1}], "keyframes": [{"t": 0, "id": "toast", "y": 100}, {"t": 0.6, "id": "toast", "y": 0}, {"t": 0.6, "id": "badge", "scale": 0}, {"t": 0.9, "id": "badge", "scale": 1}, {"t": 2.2, "id": "toast", "y": 0}, {"t": 2.2, "id": "badge", "opacity": 1}, {"t": 2.8, "id": "toast", "y": 100}, {"t": 2.5, "id": "badge", "opacity": 0}]}}
```

## Easing

Four balls drop onto a shelf, each with a different ease, labelled.

**L2** Shows: one `ease` per element: `bounce` for a drop, `back` overshoots past the shelf and settles, `expo` long soft landing, `linear` constant speed.
Gotcha: the default ease is `in_out`; for a fall use `in` or `bounce`, never the default.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2.5, "loop": false, "alt": "Four balls fall onto a line, labelled bounce, back, expo and linear, each landing differently", "elements": [{"type": "line", "x": 40, "y": 290, "x2": 600, "y2": 290, "stroke": "border", "stroke_width": 3}, {"type": "circle", "x": 110, "y": 60, "r": 22, "anchor": "centre", "fill": "s1", "ease": "bounce", "animate": {"y": [[0.2, 60], [1.8, 268]]}}, {"type": "circle", "x": 250, "y": 60, "r": 22, "anchor": "centre", "fill": "s2", "ease": "back", "animate": {"y": [[0.2, 60], [1.8, 268]]}}, {"type": "circle", "x": 390, "y": 60, "r": 22, "anchor": "centre", "fill": "s3", "ease": "expo", "animate": {"y": [[0.2, 60], [1.8, 268]]}}, {"type": "circle", "x": 530, "y": 60, "r": 22, "anchor": "centre", "fill": "s4", "ease": "linear", "animate": {"y": [[0.2, 60], [1.8, 268]]}}, {"type": "text", "text": "bounce", "x": 110, "y": 320, "anchor": "top", "size": 18}, {"type": "text", "text": "back", "x": 250, "y": 320, "anchor": "top", "size": 18}, {"type": "text", "text": "expo", "x": 390, "y": 320, "anchor": "top", "size": 18}, {"type": "text", "text": "linear", "x": 530, "y": 320, "anchor": "top", "size": 18}]}}
```

**L2** Shows: `step` jumps at the next key instead of tweening: a slide counter that flips 1, 2, 3 with no in-between.
Gotcha: `step` on `value` or `z` swaps cleanly; on `x` it teleports, which is right only when you want a cut.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A big page number flips from 1 to 2 to 3, one per second, with no in-between", "elements": [{"type": "text", "text": "{}", "value": 1, "decimals": 0, "x": "centre", "y": "middle", "anchor": "centre", "size": 140, "weight": 800, "ease": "step", "animate": {"value": [[0, 1], [1, 2], [2, 3]]}}, {"type": "text", "text": "of 3", "x": "centre", "y": 270, "anchor": "top", "size": 24, "colour": "muted"}]}}
```

## Pivots

A door that swings open on its hinge, then a clock whose hands turn round the centre.

**L1** Shows: `origin` as a word picks the pivot of `scale` and `rotate`: the door is narrowed about its `left` edge, so it stands ajar on its hinge (a still).
Gotcha: without `origin` everything scales and turns about its own box centre, so the door would shrink into the middle of its frame.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "A door frame with the door standing ajar on its left hinge and light behind it", "elements": [{"type": "rect", "x": 250, "y": 60, "w": 140, "h": 240, "fill": "#f6e7b0", "stroke": "#8a7253", "stroke_width": 6}, {"type": "rect", "x": 253, "y": 63, "w": 134, "h": 234, "fill": "#b98a55", "origin": "left", "scale_x": 0.55}, {"type": "circle", "x": 316, "y": 185, "r": 6, "anchor": "centre", "fill": "#f2d388"}]}}
```

**L2** Shows: keys on `scale_x` with `origin: "left"` swing the door open and shut on its hinge (a flat door seen face on narrows as it opens).
Gotcha: `rotate` turns in the picture plane; a door seen from the front narrows with `scale_x` about its hinge, it does not rotate.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A wooden door swings open on its left hinge, showing light behind it, then swings shut", "elements": [{"type": "rect", "x": 250, "y": 60, "w": 140, "h": 240, "fill": "#f6e7b0", "stroke": "#8a7253", "stroke_width": 6}, {"type": "group", "x": 253, "y": 63, "origin": "xy", "animate": {"scale_x": [[0.2, 1], [1.2, 0.25, "out"], [2, 0.25], [2.8, 1, "bounce"]]}, "children": [{"type": "rect", "x": 0, "y": 0, "w": 134, "h": 234, "fill": "#b98a55"}, {"type": "circle", "x": 112, "y": 122, "r": 6, "anchor": "centre", "fill": "#f2d388"}]}]}}
```

**L3** Shows: clock hands as lines turning about a fixed point: `origin: "start"` (the line's start) and `rotate` as maths of `t`.
Gotcha: a hand drawn pointing up turns from 12 o'clock; `rotate` is degrees clockwise, so one turn per clip is `360*t/dur`.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 4, "alt": "A clock face whose minute hand sweeps a full turn while the hour hand moves one twelfth", "elements": [{"type": "circle", "x": 320, "y": 180, "r": 140, "anchor": "centre", "fill": "surface", "stroke": "text", "stroke_width": 4}, {"type": "repeat", "count": 12, "element": {"type": "line", "x": "320 + 120*sin(2*pi*i/n)", "y": "180 - 120*cos(2*pi*i/n)", "x2": "320 + 132*sin(2*pi*i/n)", "y2": "180 - 132*cos(2*pi*i/n)", "stroke": "muted", "stroke_width": 3}}, {"type": "line", "x": 320, "y": 180, "x2": 320, "y2": 110, "stroke": "text", "stroke_width": 8, "origin": "start", "rotate": "90 + 30*t/dur"}, {"type": "line", "x": 320, "y": 180, "x2": 320, "y2": 66, "stroke": "accent", "stroke_width": 4, "origin": "start", "rotate": "360*t/dur"}, {"type": "circle", "x": 320, "y": 180, "r": 8, "anchor": "centre", "fill": "accent"}]}}
```

## Counting numbers

A sales total that counts up to its figure.

**L2** Shows: a text's `value` with keys; `{}` in `text` is where the number shows, `decimals` its rounding, and the prefix and suffix are plain text.
Gotcha: write the unit into `text` (`"£{}k"`); putting it in `value` makes the value a string and it stops counting.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "alt": "A big total counts up from 0 to 81.4 thousand pounds under the label Revenue, Q3", "elements": [{"type": "text", "text": "Revenue, Q3", "x": "centre", "y": 100, "anchor": "top", "size": 24, "colour": "muted"}, {"type": "text", "text": "£{}k", "value": 0, "decimals": 1, "x": "centre", "y": 200, "anchor": "centre", "size": 96, "weight": 800, "ease": "out", "animate": {"value": [[0.2, 0], [2.2, 81.4]]}}]}}
```

**L3** Shows: `value` as maths: a stopwatch whose seconds come from `t` (`floor`), with a sweeping ring drawn by `reveal`.
Gotcha: `value` maths runs every frame; clamp it (`min(...)`) when the number must stop at a target before the clip ends.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 5, "loop": false, "alt": "A stopwatch ring fills clockwise while the seconds count from 0 to 3 and stop", "elements": [{"type": "circle", "x": 320, "y": 180, "r": 110, "anchor": "centre", "fill": "none", "stroke": "surface_alt", "stroke_width": 14}, {"type": "path", "d": "M 320 70 A 110 110 0 1 1 319.9 70", "fill": "none", "stroke": "accent", "stroke_width": 14, "reveal": "min(1, t/3)"}, {"type": "text", "text": "{} s", "value": "min(3, floor(t))", "decimals": 0, "x": 320, "y": 180, "anchor": "centre", "size": 64, "weight": 700}]}}
```
