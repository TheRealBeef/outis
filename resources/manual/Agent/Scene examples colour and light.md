---
area: visuals
title: Scene examples colour and light
summary: "Verified draw_custom scene examples to copy, one feature each, L1 to L3: gradients and grain, colours from a scale, blur and glow, clip masks."
aliases: [Scene colour examples, Scene gradient examples]
---
# Scene examples colour and light

Verified draw_custom scene examples to copy, one feature each, L1 to L3: gradients and grain, colours from a scale, blur and glow, clip masks.

Each section is one request as a ladder: the plainest call first, then the one part raised a level (L1 names and words, L2 numbers, L3 shape over time, L4 your own file). Every call is whole, was rendered through `draw_custom` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Scene examples colour and light#<Section>`. More: [[Manual/Agent/Scene examples shapes and text]], [[Manual/Agent/Scene examples motion and keys]], [[Manual/Agent/Scene examples timing and order]], [[Manual/Agent/Scene examples maths and paths]], [[Manual/Agent/Scene examples groups states and layers]]. The guide: [[Manual/Agent/Scenes and layers guide]].

## Gradients and grain

A sky for a title: a gradient, then a radial sun glow, then moving film grain.

**L1** Shows: a linear `gradient` from a list of colours, top to bottom by default.
Gotcha: a gradient is an element with `w` and `h`; it does not fill the frame unless you size it to the frame.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "An evening sky fading from deep blue at the top to orange at the bottom", "elements": [{"type": "gradient", "x": 0, "y": 0, "w": "full", "h": "full", "stops": ["#1d2b53", "#7e2553", "#ff9e4a"]}]}}
```

**L2** Shows: stops with positions and opacity, `direction` in degrees, and a radial gradient fading to clear as a sun glow.
Gotcha: a radial gradient reaches its last stop at the box corners, so a glow fading to clear shows a square edge; `spread: 0.7` ends it at the sides. `direction` is the way linear colours run (0 = left to right, 90 = top to bottom); `angle` is refused.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "A sky running from dark blue to warm orange with a soft yellow sun glow low on the right", "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 360, "direction": 100, "stops": [[0, "#1d2b53"], [0.55, "#7e2553"], [1, "#ff9e4a"]]}, {"type": "gradient", "x": 300, "y": 120, "w": 300, "h": 300, "shape": "radial", "spread": 0.7, "stops": [[0, "#ffe9a8", 1], [0.4, "#ffc86b", 0.6], [1, "#ffc86b", 0]]}, {"type": "text", "text": "Dusk", "x": 40, "y": 70, "anchor": "baseline_left", "size": 44, "weight": 700, "colour": "#ffffff"}]}}
```

**L3** Shows: a `noise` layer redrawn 12 times a second as film grain over the sky, and the sun glow drifting down with keys.
Gotcha: `noise` `fps` 0 is a still texture; grain uses `blend: soft_light` by default, so it shows on mid tones, not on black.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "A grainy dusk sky with the sun glow sinking slowly", "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 360, "direction": 100, "stops": [[0, "#1d2b53"], [0.55, "#7e2553"], [1, "#ff9e4a"]]}, {"type": "gradient", "x": 300, "y": 80, "w": 300, "h": 300, "shape": "radial", "spread": 0.7, "stops": [[0, "#ffe9a8", 1], [0.4, "#ffc86b", 0.6], [1, "#ffc86b", 0]], "animate": {"y": [[0, 80], [3, 160]]}}, {"type": "noise", "x": 0, "y": 0, "w": 640, "h": 360, "amount": 0.2, "grain": 2, "fps": 12}, {"type": "text", "text": "Dusk", "x": 40, "y": 70, "anchor": "baseline_left", "size": 44, "weight": 700, "colour": "#ffffff"}]}}
```

## Colours from a scale

Five load meters coloured by how busy each server is.

**L1** Shows: colours by theme token (`good`, `warn`, `bad`) chosen by hand; they follow the dark or light theme.
Gotcha: token names are the theme's (`accent`, `muted`, `s1`-`s8` ...); CSS names other than the plain ten are errors.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "Three bars of different heights coloured green, amber and red", "elements": [{"type": "rect", "x": 160, "y": 200, "w": 80, "h": 100, "fill": "good"}, {"type": "rect", "x": 280, "y": 140, "w": 80, "h": 160, "fill": "warn"}, {"type": "rect", "x": 400, "y": 80, "w": 80, "h": 220, "fill": "bad"}]}}
```

**L2** Shows: `fill {scale, value, min, max}` picks each colour from a palette by the number; `repeat` copies one bar with `i`.
Gotcha: `value` is the data number between `min` and `max`, not a 0-255 colour channel.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "Five bars rising left to right, coloured from dark purple to yellow by their height", "elements": [{"type": "repeat", "count": 5, "element": {"type": "rect", "x": "90 + 100*i", "y": "300 - (40 + 50*i)", "w": 70, "h": "40 + 50*i", "fill": {"scale": "viridis", "value": "40 + 50*i", "min": 40, "max": 240}}}]}}
```

**L3** Shows: the scale value is a maths string of `t`, so each meter's height and colour breathe together.
Gotcha: the colour follows only what `value` says; when height and colour should match, write the same expression in both.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "alt": "Five meters rise and fall out of step, turning from blue to red as they grow", "elements": [{"type": "repeat", "count": 5, "element": {"type": "rect", "x": "90 + 100*i", "y": "300 - (130 + 110*sin(2*pi*t/dur + i))", "w": 70, "h": "130 + 110*sin(2*pi*t/dur + i)", "fill": {"scale": "coolwarm", "value": "130 + 110*sin(2*pi*t/dur + i)", "min": 20, "max": 240}}}]}}
```

## Blur and glow

A neon sign: the word, then a soft glow behind it, then a flicker.

**L1** Shows: `blur` (px) softens one element; here a blurred copy sits behind the crisp word.
Gotcha: `blur` blurs that element only; a glow is a blurred copy under the sharp one, not blur on the word itself.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "#0d0f18", "alt": "The word OPEN in pink with a soft pink haze behind it on a dark wall", "elements": [{"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ff4fa3", "blur": 14}, {"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ffd1e8"}]}}
```

**L2** Shows: `blend: "add"` makes the blurred copy light the wall like a real glow; `opacity` sets its strength.
Gotcha: `add` and `screen` only brighten; on a light background the glow disappears, keep it dark.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "#0d0f18", "alt": "The word OPEN glowing bright pink on a dark wall", "elements": [{"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ff4fa3", "blur": 22, "blend": "add", "opacity": 0.9}, {"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ff4fa3", "blur": 6, "blend": "add"}, {"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ffe3f1"}]}}
```

**L3** Shows: the glow flickers like a failing tube: `rand(floor(t*12))` gives a new repeatable value 12 times a second.
Gotcha: `rand(t)` changes every frame and reads as noise; floor the time to pick how often it changes.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#0d0f18", "duration": 3, "fps": 24, "alt": "A pink OPEN sign whose glow flickers on and off", "elements": [{"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ff4fa3", "blur": 22, "blend": "add", "opacity": "0.25 + 0.75*round(rand(floor(t*12)) + 0.25)"}, {"type": "text", "text": "OPEN", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ffe3f1", "opacity": "0.6 + 0.4*round(rand(floor(t*12)) + 0.25)"}]}}
```

## Clip masks

A progress bar that fills, shown with a mask instead of a growing shape.

**L2** Shows: `clip [x, y, w, h]` shows only that part of an element: a full striped bar cut to 60 %.
Gotcha: `clip` is in the parent's coordinates (the frame here), not relative to the element.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "A track with a gradient bar filled to sixty percent and the label 60%", "elements": [{"type": "rect", "x": 80, "y": 160, "w": 480, "h": 40, "r": 20, "fill": "surface_alt"}, {"type": "gradient", "x": 80, "y": 160, "w": 480, "h": 40, "r": 20, "direction": 0, "stops": ["#5e81ac", "#a3be8c"], "clip": [80, 160, 288, 40]}, {"type": "text", "text": "60%", "x": 320, "y": 140, "anchor": "bottom", "size": 26, "weight": 700}]}}
```

**L3** Shows: `animate` on `clip_w` wipes the bar in while a counter text follows it (`value` + `decimals`).
Gotcha: animate `clip_w`, not `w`, when the fill has a gradient or rounded ends; resizing would squash them.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "alt": "A gradient bar wipes in from the left to ninety percent while the number counts up above it", "elements": [{"type": "rect", "x": 80, "y": 160, "w": 480, "h": 40, "r": 20, "fill": "surface_alt"}, {"type": "gradient", "x": 80, "y": 160, "w": 480, "h": 40, "r": 20, "direction": 0, "stops": ["#5e81ac", "#a3be8c"], "clip": [80, 160, 0, 40], "animate": {"clip_w": [[0.2, 0], [2.4, 432]]}}, {"type": "text", "text": "{}%", "value": 0, "decimals": 0, "x": 320, "y": 140, "anchor": "bottom", "size": 26, "weight": 700, "animate": {"value": [[0.2, 0], [2.4, 90]]}}]}}
```
