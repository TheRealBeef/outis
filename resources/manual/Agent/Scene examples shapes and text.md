---
area: visuals
title: Scene examples shapes and text
summary: "Verified draw_custom scene examples to copy, one feature each, L1 to L3: shapes and positions, text blocks, lines and arrows, icons and pictures."
aliases: [Scene shape examples, Scene text examples, Own drawing examples]
---
# Scene examples shapes and text

Verified draw_custom scene examples to copy, one feature each, L1 to L3: shapes and positions, text blocks, lines and arrows, icons and pictures.

Each section is one request as a ladder: the plainest call first, then the one part raised a level (L1 names and words, L2 numbers, L3 shape over time, L4 your own file). Every call is whole, was rendered through `draw_custom` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Scene examples shapes and text#<Section>`. More: [[Manual/Agent/Scene examples colour and light]], [[Manual/Agent/Scene examples motion and keys]], [[Manual/Agent/Scene examples timing and order]], [[Manual/Agent/Scene examples maths and paths]], [[Manual/Agent/Scene examples groups states and layers]]. The guide: [[Manual/Agent/Scenes and layers guide]].

## Shapes and positions

A badge for a weekly report: a rounded panel, a status dot and a title.

**L1** Shows: positions as words (`centre`, `middle`) and sizes as frame fractions (`half`, `third`); nothing moves, so it is a still.
Gotcha: `x`, `y` is the top-left of the box unless `anchor` says otherwise; give the panel `"anchor": "centre"` to centre it.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "bg", "alt": "A rounded panel in the middle with a green dot and the words Weekly report", "elements": [{"type": "rect", "x": "centre", "y": "middle", "anchor": "centre", "w": "half", "h": "third", "r": 24, "fill": "surface", "stroke": "border", "stroke_width": 2}, {"type": "circle", "x": 210, "y": 180, "r": 14, "anchor": "centre", "fill": "good"}, {"type": "text", "text": "Weekly report", "x": 240, "y": 180, "anchor": "left", "size": 30, "weight": 600}]}}
```

**L2** Shows: the same badge in px and `"NN%"`, with the panel's corner, stroke and the title's size set exactly.
Gotcha: a `"NN%"` x is a share of the frame width, y of the height; mixing px and `%` in one call is fine.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "#1b1f27", "alt": "A dark panel with a green status dot and the words Weekly report in two weights", "elements": [{"type": "rect", "x": "50%", "y": "50%", "anchor": "centre", "w": 380, "h": 140, "r": 18, "fill": "#262c38", "stroke": "#3a4252", "stroke_width": 3}, {"type": "circle", "x": 190, "y": 158, "r": 12, "anchor": "centre", "fill": "#7ccf7a"}, {"type": "text", "text": "Weekly report", "x": 214, "y": 168, "anchor": "baseline_left", "size": 32, "weight": 700, "colour": "#eceff4"}, {"type": "text", "text": "Week 47, all systems normal", "x": 190, "y": 210, "anchor": "baseline_left", "size": 18, "colour": "#9aa3b2"}]}}
```

**L3** Shows: the status dot pulses because its `r` and `opacity` are maths strings of `t`.
Gotcha: a maths string needs `duration` (or it is a still sampled at t 0); keys (`animate`) are for beats at set times, maths for cycles.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#1b1f27", "duration": 2, "alt": "The weekly report panel with its green status dot pulsing", "elements": [{"type": "rect", "x": "50%", "y": "50%", "anchor": "centre", "w": 380, "h": 140, "r": 18, "fill": "#262c38", "stroke": "#3a4252", "stroke_width": 3}, {"type": "circle", "x": 190, "y": 158, "r": "15 + 7*sin(2*pi*t/dur)", "anchor": "centre", "fill": "#7ccf7a", "opacity": "0.35 + 0.25*sin(2*pi*t/dur)"}, {"type": "circle", "x": 190, "y": 158, "r": 10, "anchor": "centre", "fill": "#7ccf7a"}, {"type": "text", "text": "Weekly report", "x": 226, "y": 168, "anchor": "baseline_left", "size": 32, "weight": 700, "colour": "#eceff4"}]}}
```

## Text blocks

A pull quote with its author under it.

**L1** Shows: `w` wraps a long text into lines; `anchor: "top"` centres every line under the point.
Gotcha: without `w` a long sentence runs off the frame; text is never wrapped for you.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "surface", "alt": "A centred two-line quote with the author's name under it", "elements": [{"type": "text", "text": "Small boats ride big tides when the crew trusts the chart.", "x": "centre", "y": 90, "anchor": "top", "w": 480, "size": 30, "weight": 600}, {"type": "text", "text": "Mara Okafor, harbour pilot", "x": "centre", "y": 240, "anchor": "top", "size": 18, "colour": "muted"}]}}
```

**L2** Shows: `leading` (line height), `tracking` (letter spacing in em, wide caps), `font` per element and a baseline anchor that lines the kicker up with the quote's first line.
Gotcha: `baseline_left` puts y on the first line's baseline, not the top of the letters; use it to sit words on a rule.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": "#f4efe6", "font": "serif", "alt": "A quote in a serif face with a small spaced-out kicker above it and the author under it", "elements": [{"type": "text", "text": "QUOTE OF THE WEEK", "x": 80, "y": 80, "anchor": "baseline_left", "size": 14, "tracking": 0.3, "weight": 700, "colour": "#b0552f", "font": "sans"}, {"type": "line", "x": 80, "y": 92, "x2": 560, "y2": 92, "stroke": "#b0552f", "stroke_width": 2}, {"type": "text", "text": "Small boats ride big tides when the crew trusts the chart.", "x": 80, "y": 140, "anchor": "baseline_left", "w": 480, "size": 32, "leading": 1.25, "colour": "#2b2622"}, {"type": "text", "text": "Mara Okafor, harbour pilot", "x": 80, "y": 290, "anchor": "baseline_left", "size": 18, "colour": "#6b6158"}]}}
```

**L3** Shows: `reveal` keys type the quote out, then the author fades in; `tracking` keys close up the kicker.
Gotcha: `reveal` on text types it letter by letter; to fade a whole line use `opacity`, not `reveal`.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#f4efe6", "font": "serif", "duration": 4, "loop": false, "alt": "The quote types itself out, then the author's name fades in", "elements": [{"type": "text", "text": "QUOTE OF THE WEEK", "x": 80, "y": 80, "anchor": "baseline_left", "size": 14, "weight": 700, "colour": "#b0552f", "font": "sans", "animate": {"tracking": [[0, 0.8], [1, 0.3]], "opacity": [[0, 0], [0.6, 1]]}}, {"type": "text", "text": "Small boats ride big tides when the crew trusts the chart.", "x": 80, "y": 140, "anchor": "baseline_left", "w": 480, "size": 32, "leading": 1.25, "colour": "#2b2622", "ease": "linear", "animate": {"reveal": [[0.5, 0], [2.8, 1]]}}, {"type": "text", "text": "Mara Okafor, harbour pilot", "x": 80, "y": 290, "anchor": "baseline_left", "size": 18, "colour": "#6b6158", "animate": {"opacity": [[2.8, 0], [3.4, 1]]}}]}}
```

## Lines and arrows

Two boxes joined by an arrow: a request flows from the app to the server.

**L1** Shows: `arrow` from x, y to x2, y2 with the head at the end; boxes and labels placed by hand.
Gotcha: an arrow's `x`, `y` is its start, not a box corner; end it at the other box's edge, not its centre, or the head is hidden.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "Two boxes, App and Server, joined by an arrow from App to Server", "elements": [{"type": "rect", "x": 60, "y": 140, "w": 160, "h": 80, "r": 12, "fill": "surface", "stroke": "accent", "stroke_width": 2}, {"type": "text", "text": "App", "x": 140, "y": 180, "anchor": "centre", "size": 24}, {"type": "rect", "x": 420, "y": 140, "w": 160, "h": 80, "r": 12, "fill": "surface", "stroke": "accent2", "stroke_width": 2}, {"type": "text", "text": "Server", "x": 500, "y": 180, "anchor": "centre", "size": 24}, {"type": "arrow", "x": 224, "y": 180, "x2": 414, "y2": 180, "stroke": "text", "stroke_width": 3}]}}
```

**L2** Shows: a dashed return arrow under it (`dash`), heads at both ends on a third, and a bigger `head`.
Gotcha: `dash` is `[on, off]` in px; `heads` takes `end`, `start` or `both` (not true / false).

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "App and Server joined by a request arrow, a dashed reply arrow back, and a two-way sync arrow below", "elements": [{"type": "rect", "x": 60, "y": 100, "w": 160, "h": 80, "r": 12, "fill": "surface", "stroke": "accent", "stroke_width": 2}, {"type": "text", "text": "App", "x": 140, "y": 140, "anchor": "centre", "size": 24}, {"type": "rect", "x": 420, "y": 100, "w": 160, "h": 80, "r": 12, "fill": "surface", "stroke": "accent2", "stroke_width": 2}, {"type": "text", "text": "Server", "x": 500, "y": 140, "anchor": "centre", "size": 24}, {"type": "arrow", "x": 224, "y": 125, "x2": 414, "y2": 125, "stroke": "text", "stroke_width": 3, "head": 14}, {"type": "arrow", "x": 414, "y": 158, "x2": 224, "y2": 158, "stroke": "muted", "stroke_width": 2, "dash": [8, 6]}, {"type": "arrow", "x": 140, "y": 270, "x2": 500, "y2": 270, "heads": "both", "stroke": "warn", "stroke_width": 3}, {"type": "text", "text": "sync", "x": 320, "y": 255, "anchor": "bottom", "size": 18, "colour": "warn"}]}}
```

**L3** Shows: the request arrow draws on (`reveal` keys), then the reply comes back; a curved `path` with `points` draws on last.
Gotcha: `reveal` draws the stroke along its length; a filled `path` only fills at reveal 1, so give a stroke to see it draw.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3.5, "loop": false, "alt": "The request arrow draws from App to Server, the dashed reply draws back, then a curved retry line draws over the top", "elements": [{"type": "rect", "x": 60, "y": 140, "w": 160, "h": 80, "r": 12, "fill": "surface", "stroke": "accent", "stroke_width": 2}, {"type": "text", "text": "App", "x": 140, "y": 180, "anchor": "centre", "size": 24}, {"type": "rect", "x": 420, "y": 140, "w": 160, "h": 80, "r": 12, "fill": "surface", "stroke": "accent2", "stroke_width": 2}, {"type": "text", "text": "Server", "x": 500, "y": 180, "anchor": "centre", "size": 24}, {"type": "arrow", "x": 224, "y": 165, "x2": 414, "y2": 165, "stroke": "text", "stroke_width": 3, "animate": {"reveal": [[0.2, 0], [1.2, 1]]}}, {"type": "arrow", "x": 414, "y": 198, "x2": 224, "y2": 198, "stroke": "muted", "stroke_width": 2, "dash": [8, 6], "animate": {"reveal": [[1.3, 0], [2.2, 1]]}}, {"type": "path", "points": [[140, 136], [220, 60], [420, 60], [500, 136]], "stroke": "warn", "stroke_width": 3, "animate": {"reveal": [[2.3, 0], [3.2, 1]]}}]}}
```

## Icons and pictures

A settings tip: three app icons in a row, then the same tip over a picture.

**L1** Shows: `icon` by app icon name, coloured with theme tokens.
Gotcha: icon `x`, `y` is the top-left of its square; an unknown icon name is an error listing close names, so use app icon names (mail, calendar, check, search, settings, user, star, bell, file-text ...).

```json draw_custom still
{"scene": {"width": 640, "height": 360, "alt": "Three icons in a row: a bell, a gear and a check, each with a label", "elements": [{"type": "icon", "name": "bell", "x": 120, "y": 120, "size": 64, "colour": "warn"}, {"type": "icon", "name": "settings", "x": 288, "y": 120, "size": 64, "colour": "accent"}, {"type": "icon", "name": "check", "x": 456, "y": 120, "size": 64, "colour": "good"}, {"type": "text", "text": "Alerts", "x": 152, "y": 210, "anchor": "top", "size": 20}, {"type": "text", "text": "Settings", "x": 320, "y": 210, "anchor": "top", "size": 20}, {"type": "text", "text": "Done", "x": 488, "y": 210, "anchor": "top", "size": 20}]}}
```

**L2** Shows: an `image` element showing the Gallery item just made, framed with `fit` and rounded `r`, and a `background` picture dimmed and blurred behind it.
Gotcha: `image` needs `w` and `h`; `fit: "cover"` crops to fill, `contain` letterboxes; a picture anywhere makes the output a raster.

```json draw_custom still
{"scene": {"width": 640, "height": 360, "background": {"image": "<gallery_id>", "fit": "cover", "dim": 0.35, "blur": 6}, "alt": "The icons picture framed in a rounded card over a dimmed, blurred copy of itself, with a caption", "elements": [{"type": "image", "ref": "<gallery_id>", "x": "centre", "y": 40, "anchor": "top", "w": 400, "h": 225, "fit": "cover", "r": 16}, {"type": "text", "text": "Tip: alerts live under Settings", "x": "centre", "y": 300, "anchor": "top", "size": 22, "colour": "#ffffff"}]}}
```

**L3** Shows: the background picture pushes in slowly (`zoom`) while the framed picture rises in with keys.
Gotcha: `zoom` is the share it grows over the clip (0.06 = 6 %), not a scale factor.

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "loop": false, "background": {"image": "<gallery_id>", "fit": "cover", "dim": 0.35, "blur": 6, "zoom": 0.08}, "alt": "A dimmed picture slowly pushes in while a framed copy rises into the middle", "elements": [{"type": "image", "ref": "<gallery_id>", "x": "centre", "y": 40, "anchor": "top", "w": 400, "h": 225, "fit": "cover", "r": 16, "animate": {"y": [[0, 120], [1, 40, "out"]], "opacity": [[0, 0], [0.6, 1]]}}]}}
```
