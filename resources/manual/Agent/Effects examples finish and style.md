---
area: visuals
title: Effects examples finish and style
summary: "Verified draw_custom effect examples to copy, L1 and L2: effect names on the frame, light, colour grades, hand-drawn style passes, distortion."
aliases: [Effect examples, Post effect examples, Style pass examples]
---
# Effects examples finish and style

Verified draw_custom effect examples to copy, L1 and L2: effect names on the frame, light, colour grades, hand-drawn style passes, distortion.

Effects go on any route (`effects` on a scene, recipe, card or cutout; on a character, element or layer; on a video clip). Each section is one request as a ladder: L1 (names), L2 (one effect with settings), L3 (settings that change over time) and L4 (a saved stack used by name). Every call is whole, was rendered through `draw_custom` (or `edit_video`) and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Effects examples finish and style#<Section>`. More: [[Manual/Agent/Effects examples layers keys and stacks]]. The guide and the table of every effect: [[Manual/Agent/Effects and style guide]]; ranges: `draw_custom` `about=<effect>`.

## Names on the frame

A night city skyline with a filmic finish.

**L1** Shows: `effects` as a list of names on the whole frame, run in order: `vignette` then `grain`.
Gotcha: a draft with frame effects comes back as a quick WebP; follow its `Draft render` line for the final (or ask `"format": "svg"` when every effect is vector-safe).

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "background": "#0d1424", "alt": "A dark city skyline with lit windows, darker corners and film grain", "effects": ["vignette", "grain"], "elements": [{"type": "repeat", "count": 8, "element": {"type": "rect", "x": "20 + 78*i", "y": "360 - (90 + 70*abs(sin(i*1.7)))", "w": 64, "h": "90 + 70*abs(sin(i*1.7))", "fill": "#1f2c46"}}, {"type": "repeat", "count": 14, "element": {"type": "rect", "x": "40 + 42*i", "y": "300 - 18*(i % 3)", "w": 8, "h": 10, "fill": "#f6c85f", "opacity": "0.4 + 0.6*rand(i + floor(t*2))"}}]}}
```

**L2** Shows: the same effects with settings: `{"kind": "vignette", "strength": 0.7}`, `{"kind": "grain", "strength": 0.15, "size": 2}`.
Gotcha: settings are named per effect (`about=vignette`); a wrong one is an error naming the effect's settings, e.g. `vignette takes strength`.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "background": "#0d1424", "alt": "A dark city skyline with heavy dark corners and coarse grain", "effects": [{"kind": "vignette", "strength": 0.7}, {"kind": "grain", "strength": 0.15, "size": 2}], "elements": [{"type": "repeat", "count": 8, "element": {"type": "rect", "x": "20 + 78*i", "y": "360 - (90 + 70*abs(sin(i*1.7)))", "w": 64, "h": "90 + 70*abs(sin(i*1.7))", "fill": "#1f2c46"}}, {"type": "repeat", "count": 14, "element": {"type": "rect", "x": "40 + 42*i", "y": "300 - 18*(i % 3)", "w": 8, "h": 10, "fill": "#f6c85f", "opacity": "0.4 + 0.6*rand(i + floor(t*2))"}}]}}
```

## Light

A sunset with bloom, then a lens flare from the sun.

**L1** Shows: `bloom`: bright parts spill soft light; dark parts stay.
Gotcha: a draft leaves heavy effects out (`bloom`, `lens_flare`; the draft note names them), so judge them on `quality: "final"`; bloom's SVG form is a soft blur, weaker than this raster pass (`format: "webp"`).

```json draw_custom
{"quality": "final", "format": "webp", "scene": {"width": 640, "height": 360, "duration": 2, "alt": "A bright sun low over a dark sea, glowing", "effects": ["bloom"], "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 240, "stops": ["#29144a", "#d9642e"]}, {"type": "rect", "x": 0, "y": 240, "w": 640, "h": 120, "fill": "#101a2e"}, {"type": "circle", "x": 420, "y": "230 + 6*sin(2*pi*t/dur)", "r": 40, "anchor": "centre", "fill": "#fff2c2"}]}}
```

**L2** Shows: `lens_flare` at a point (`x`, `y` as px or `"NN%"`) with `strength`, next to `bloom` with a lower `threshold`.
Gotcha: `lens_flare` and `god_rays` work on the frame or a group, not on one element (an error says so); put them on the frame.

```json draw_custom
{"quality": "final", "scene": {"width": 640, "height": 360, "duration": 2, "alt": "A low sun over a dark sea with a lens flare streaking across the frame", "effects": [{"kind": "bloom", "threshold": 0.6, "strength": 0.8}, {"kind": "lens_flare", "x": 420, "y": 230, "strength": 0.8}], "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 240, "stops": ["#29144a", "#d9642e"]}, {"type": "rect", "x": 0, "y": 240, "w": 640, "h": 120, "fill": "#101a2e"}, {"type": "circle", "x": 420, "y": "230 + 6*sin(2*pi*t/dur)", "r": 40, "anchor": "centre", "fill": "#fff2c2"}]}}
```

## Colour grades

The same street in a warm grade, then black and white with a curve.

**L2** Shows: `grade` with a `preset` (`warm`, `cool`, `teal_orange`, `noir`, `sepia`, `golden` ...) and `strength`.
Gotcha: `grade` changes the whole frame's colour; to recolour one thing, change its `fill` instead.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "alt": "A simple street of coloured houses under a blue sky, warmly graded", "effects": [{"kind": "grade", "preset": "golden", "strength": 0.8}], "elements": [{"type": "rect", "x": 0, "y": 0, "w": 640, "h": 360, "fill": "#8ecae6"}, {"type": "rect", "x": 40, "y": 140, "w": 140, "h": 220, "fill": "#e76f51"}, {"type": "rect", "x": 200, "y": 110, "w": 160, "h": 250, "fill": "#2a9d8f"}, {"type": "rect", "x": 380, "y": 160, "w": 220, "h": 200, "fill": "#e9c46a"}, {"type": "circle", "x": "560 - 40*t/dur", "y": 70, "r": 30, "anchor": "centre", "fill": "#ffffff"}]}}
```

**L2** Shows: a stack: `hue_sat` with `saturation: 0` (black and white; 1 = unchanged, up to 3), then `curves` with points `[[in, out], ...]` for contrast.
Gotcha: effects run in list order; desaturate first, then shape contrast, or the curve acts on colours you then remove.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "alt": "The same street in high-contrast black and white", "effects": [{"kind": "hue_sat", "saturation": 0}, {"kind": "curves", "master": [[0, 0], [0.3, 0.18], [0.7, 0.85], [1, 1]]}], "elements": [{"type": "rect", "x": 0, "y": 0, "w": 640, "h": 360, "fill": "#8ecae6"}, {"type": "rect", "x": 40, "y": 140, "w": 140, "h": 220, "fill": "#e76f51"}, {"type": "rect", "x": 200, "y": 110, "w": 160, "h": 250, "fill": "#2a9d8f"}, {"type": "rect", "x": 380, "y": 160, "w": 220, "h": 200, "fill": "#e9c46a"}, {"type": "circle", "x": "560 - 40*t/dur", "y": 70, "r": 30, "anchor": "centre", "fill": "#ffffff"}]}}
```

## Hand-drawn style

A flat illustration turned into an inked, boiling, paper look.

**L1** Shows: style passes as names: `ink` (outlines), `line_boil` (lines redrawn a little each frame), `paper` (texture).
Gotcha: `ink`, `line_boil`, `cel`, `rim` and `warp` skip text unless `"text": "include"`, so lettering stays crisp.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "background": "#f3ead8", "alt": "A teapot and cup drawn with wobbly ink outlines on paper, with a label", "effects": ["ink", "line_boil", "paper"], "elements": [{"type": "circle", "x": 260, "y": 200, "r": 90, "anchor": "centre", "fill": "#e07a5f"}, {"type": "rect", "x": 230, "y": 96, "w": 60, "h": 24, "r": 8, "fill": "#3d405b"}, {"type": "path", "d": "M 340 190 Q 420 150 430 110", "stroke": "#e07a5f", "stroke_width": 18}, {"type": "rect", "x": 430, "y": 220, "w": 90, "h": 70, "r": 12, "fill": "#81b29a"}, {"type": "text", "text": "Tea time", "x": 40, "y": 60, "anchor": "baseline_left", "size": 36, "weight": 700, "colour": "#3d405b"}]}}
```

**L2** Shows: `cel` with `bands` and a `light` direction, plus `ink` with `width` and colour.
Gotcha: `light` is degrees (0 = right, 90 = below, 270 = above; default 315, top left).

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "background": "#f3ead8", "alt": "The teapot and cup with flat cel shading from the top right and thick dark outlines", "effects": [{"kind": "cel", "bands": 3, "light": 300}, {"kind": "ink", "width": 3, "colour": "#2b2d42"}], "elements": [{"type": "circle", "x": 260, "y": 200, "r": 90, "anchor": "centre", "fill": "#e07a5f"}, {"type": "rect", "x": 230, "y": 96, "w": 60, "h": 24, "r": 8, "fill": "#3d405b"}, {"type": "path", "d": "M 340 190 Q 420 150 430 110", "stroke": "#e07a5f", "stroke_width": 18}, {"type": "rect", "x": 430, "y": "220 + 4*sin(2*pi*t/dur)", "w": 90, "h": 70, "r": 12, "fill": "#81b29a"}, {"type": "text", "text": "Tea time", "x": 40, "y": 60, "anchor": "baseline_left", "size": 36, "weight": 700, "colour": "#3d405b"}]}}
```

## Distortion

An error screen that glitches, then heat haze.

**L1** Shows: `glitch` and `chromatic` as names on a "connection lost" card.
Gotcha: distortion reads as "broken"; keep it for that meaning, not as decoration.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "background": "#111318", "alt": "A Connection lost message that glitches and splits into colour fringes", "effects": ["glitch", "chromatic"], "elements": [{"type": "icon", "name": "wifi-off", "x": 288, "y": 90, "size": 64, "colour": "bad"}, {"type": "text", "text": "Connection lost", "x": "centre", "y": 220, "anchor": "top", "size": 40, "weight": 700}]}}
```

**L2** Shows: `warp` with a `mode` (`noise` here; also `wave`, `ripple`, `swirl`), `amount`, `size` and `speed` as heat haze over a road.
Gotcha: a moving warp (`speed` above 0) has no SVG form, so the output is raster; `speed: 0` keeps it vector.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 2, "alt": "A desert road under a hot sky, the horizon shimmering in heat haze", "effects": [{"kind": "warp", "mode": "noise", "amount": 6, "size": 60, "speed": 2}], "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 200, "stops": ["#f4a261", "#fde2b8"]}, {"type": "rect", "x": 0, "y": 200, "w": 640, "h": 160, "fill": "#c9a16b"}, {"type": "path", "points": [[300, 200], [340, 200], [520, 360], [120, 360]], "fill": "#4a4a4a"}]}}
```
