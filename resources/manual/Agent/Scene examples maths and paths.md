---
area: visuals
title: Scene examples maths and paths
summary: "Verified draw_custom scene examples to copy, one feature each, L2 and L3: cycles from maths of t, flicker and wobble, following a path, copies with repeat."
aliases: [Scene maths examples, Scene path examples]
---
# Scene examples maths and paths

Verified draw_custom scene examples to copy, one feature each, L2 and L3: cycles from maths of t, flicker and wobble, following a path, copies with repeat.

Each section is one request as a ladder: the plainest call first, then the one part raised a level (L1 names and words, L2 numbers, L3 shape over time, L4 your own file). Every call is whole, was rendered through `draw_custom` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Scene examples maths and paths#<Section>`. More: [[Manual/Agent/Scene examples shapes and text]], [[Manual/Agent/Scene examples colour and light]], [[Manual/Agent/Scene examples motion and keys]], [[Manual/Agent/Scene examples timing and order]], [[Manual/Agent/Scene examples groups states and layers]]. The guide: [[Manual/Agent/Scenes and layers guide]].

## Cycles from maths of t

A boat bobbing on the water, for a looping page header.

**L2** Shows: four `y` keys bob the boat once; the clip loops, so the last key equals the first.
Gotcha: keys give one bob per clip and an ease stop at every key; for an even rocking motion use maths (L3).

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "background": "#bfe3f2", "alt": "A small red boat bobs up and down on blue water", "elements": [{"type": "rect", "x": 0, "y": 230, "w": 640, "h": 130, "fill": "#3a86b4"}, {"type": "group", "x": 320, "y": 230, "origin": "xy", "animate": {"y": [[0, 230], [0.5, 222], [1, 230], [1.5, 236], [2, 230]]}, "children": [{"type": "path", "d": "M -70 -10 L 70 -10 L 50 20 L -50 20 Z", "fill": "#c8553d"}, {"type": "rect", "x": -3, "y": -90, "w": 6, "h": 80, "fill": "#5b4636"}, {"type": "path", "d": "M 3 -88 L 60 -20 L 3 -20 Z", "fill": "#ffffff"}]}]}}
```

**L3** Shows: `y` and `rotate` as maths of `t`: the boat bobs and rocks out of step, and the waves slide with `x` maths; every cycle divides the clip so the loop is seamless.
Gotcha: use `2*pi*t/dur` (or a whole fraction of `dur`) inside `sin`; a period that does not divide the clip jumps at the loop point.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 4, "background": "#bfe3f2", "alt": "A small red boat bobs and rocks on rolling waves", "elements": [{"type": "rect", "x": 0, "y": 240, "w": 640, "h": 120, "fill": "#3a86b4"}, {"type": "group", "x": 320, "y": "232 + 6*sin(2*pi*t/2)", "origin": "xy", "rotate": "4*sin(2*pi*t/4 + 1)", "children": [{"type": "path", "d": "M -70 -10 L 70 -10 L 50 20 L -50 20 Z", "fill": "#c8553d"}, {"type": "rect", "x": -3, "y": -90, "w": 6, "h": 80, "fill": "#5b4636"}, {"type": "path", "d": "M 3 -88 L 60 -20 L 3 -20 Z", "fill": "#ffffff"}]}, {"type": "path", "x": "-160*t/dur", "y": 236, "d": "M 0 10 Q 40 -6 80 10 T 160 10 T 240 10 T 320 10 T 400 10 T 480 10 T 560 10 T 640 10 T 720 10 T 800 10 L 800 40 L 0 40 Z", "fill": "#5aa5d1"}]}}
```

## Flicker and wobble

A candle flame that flickers.

**L3** Shows: `noise(x)` gives a smooth wobble (-1..1) for the flame's sway and size; `rand(floor(t*8))` a jumpy flicker of the glow.
Gotcha: `noise` and `rand` are repeatable: the same input gives the same value, so offset the input (`t + 3`) to make two parts move differently.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#141218", "duration": 4, "fps": 24, "alt": "A candle on a dark table with a flame that sways and flickers", "elements": [{"type": "circle", "x": 320, "y": 150, "r": "70 + 10*rand(floor(t*8))", "anchor": "centre", "fill": "#ffb347", "blur": 30, "blend": "add", "opacity": 0.45}, {"type": "rect", "x": 300, "y": 180, "w": 40, "h": 130, "r": 6, "fill": "#efe6d2"}, {"type": "path", "x": 320, "y": 180, "d": "M 0 0 C -16 -14 -10 -40 0 -62 C 10 -40 16 -14 0 0 Z", "fill": "#ffcf5a", "origin": "xy", "rotate": "6*noise(t*1.5)", "scale_y": "1 + 0.12*noise(t*2 + 3)"}, {"type": "rect", "x": 0, "y": 310, "w": 640, "h": 50, "fill": "#2a2320"}]}}
```

## Following a path

A paper plane flies along a route to a pin.

**L2** Shows: separate `x` and `y` keys move the plane: straight lines between keys, an ease stop at each.
Gotcha: x and y keys make corners, not a curve; for a curved route use `along` (L3).

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "alt": "A paper plane flies in two straight hops from bottom left to a pin on the right", "elements": [{"type": "icon", "name": "map-pin", "x": 540, "y": 70, "size": 48, "colour": "bad"}, {"type": "icon", "name": "send", "x": 60, "y": 260, "size": 40, "colour": "accent", "animate": {"x": [[0, 60], [1.2, 280], [2.6, 520]], "y": [[0, 260], [1.2, 150], [2.6, 110]]}}]}}
```

**L3** Shows: `along {d, start, end, rotate}`: the plane's centre follows the curve and turns to face along it; the faint route uses the same `d`.
Gotcha: `dash` is a `line` / `arrow` key only (on a `path` it is an unknown key). `along` moves the element's centre, so its own `x`, `y` are ignored; `rotate: true` assumes the drawing points right at 0 degrees.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "alt": "A paper plane glides along a faint curve from bottom left up to a pin on the right", "elements": [{"type": "path", "d": "M 70 290 C 200 60 420 330 560 110", "stroke": "muted", "stroke_width": 3, "opacity": 0.6}, {"type": "icon", "name": "map-pin", "x": 536, "y": 60, "size": 48, "colour": "bad"}, {"type": "path", "d": "M -16 -12 L 18 0 L -16 12 L -9 0 Z", "fill": "accent", "along": {"d": "M 70 290 C 200 60 420 330 560 110", "start": 0.2, "end": 2.6, "rotate": true, "ease": "in_out"}}]}}
```

**L3** Shows: `animate {along: [[t, 0-1]]}` keys the position on the path: the plane stops halfway, waits, then finishes.
Gotcha: along keys are fractions of the path (0 start, 1 end), not px or seconds.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 4, "loop": false, "alt": "A paper plane flies half the curve, pauses, then flies on to the pin", "elements": [{"type": "path", "d": "M 70 290 C 200 60 420 330 560 110", "stroke": "muted", "stroke_width": 3, "opacity": 0.6}, {"type": "icon", "name": "map-pin", "x": 536, "y": 60, "size": 48, "colour": "bad"}, {"type": "path", "d": "M -16 -12 L 18 0 L -16 12 L -9 0 Z", "fill": "accent", "along": {"d": "M 70 290 C 200 60 420 330 560 110", "rotate": true}, "animate": {"along": [[0, 0], [1.4, 0.5, "out"], [2.2, 0.5], [3.6, 1]]}}]}}
```

## Copies with repeat

A row of loading dots, then a wave through them, then a grid.

**L2** Shows: `repeat {count, element}` with `i` (0..count-1) and `n` (count) in the copy's maths places five dots.
Gotcha: `i` only exists inside a repeat; outside it a maths string with `i` is an error.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "Five dots in a row, getting lighter from left to right", "elements": [{"type": "repeat", "count": 5, "element": {"type": "circle", "x": "160 + 80*i", "y": 180, "r": 18, "anchor": "centre", "fill": "accent", "opacity": "1 - i/n"}}]}}
```

**L3** Shows: the same dots bounce as a travelling wave: each copy's `y` is maths of `t` shifted by `i`, and `stagger` starts copy i i*0.12 s later.
Gotcha: `stagger` delays each copy's clock (its `t` and keys); with pure maths a phase offset (`+ i*0.6`) does the same without a still start.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 1.2, "alt": "Five dots bounce one after another in a wave", "elements": [{"type": "repeat", "count": 5, "element": {"type": "circle", "x": "160 + 80*i", "y": "180 - 30*max(0, sin(2*pi*t/dur - i*0.6))", "r": 18, "anchor": "centre", "fill": "accent"}}]}}
```

**L3** Shows: a nested repeat: the outer index is `j` (count `m`), the inner `i` (count `n`): a 8x5 grid of tiles that light in a diagonal sweep.
Gotcha: in the inner element `i` is its own copy and `j` the outer one; swapping them turns rows into columns.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "alt": "A grid of tiles lights up in a diagonal sweep from top left to bottom right", "elements": [{"type": "repeat", "count": 5, "element": {"type": "repeat", "count": 8, "element": {"type": "rect", "x": "88 + 60*i", "y": "40 + 60*j", "w": 48, "h": 48, "r": 8, "fill": {"scale": "magma", "value": "0.5 + 0.5*sin(2*pi*(t/dur - (i + j)/12))"}}}}]}}
```
