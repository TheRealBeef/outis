---
area: visuals
title: Recipe examples ready motions
summary: "Verified make_graphic recipe examples to copy, one recipe each, L1 to L4: transfer (A to B), cycle, before_after, counter, progress, particles, field (values, formulas, files) and annotate (callouts on a picture)."
aliases: [Recipe examples, Ready motion examples, Field recipe examples, Annotate examples]
---
# Recipe examples ready motions

Verified make_graphic recipe examples to copy, one recipe each, L1 to L4: transfer (A to B), cycle, before_after, counter, progress, particles, field (values, formulas, files) and annotate (callouts on a picture).

A recipe is a ready motion in one call: try one before drawing your own scene. Each section is one request as a ladder: L1 (the recipe and its words), then one part raised to L2 (numbers), L3 (your own shape: a path, a formula, points on a picture) and L4 (your own data file). Every call is whole, was rendered through `make_graphic` and looked at; a test runs them all. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Recipe examples ready motions#<Section>`. Titles and straps: [[Manual/Agent/Title examples blocks and series]]; charts and diagrams: [[Manual/Agent/Template examples charts and diagrams]]. The guide: [[Manual/Agent/Recipes and templates guide]].

## Transfer A to B

Photos upload from a phone to the cloud.

**L1** Shows: `from` and `to` labels; six things travel along the arrow by default.
Gotcha: the recipe sizes itself; do not add `width` / `height` unless the frame must be another shape.

```json make_graphic
{"recipe": "transfer", "from": "Phone", "to": "Cloud", "label": "photos", "icon": "image"}
```

**L2** Shows: `items` as labels (each thing named), `step` (s between things), `travel` (s per trip), `arc` (px the path bows up) and `counter` (k/N at B).
Gotcha: `items` is a count or a list of short labels, not objects; long labels are clipped to fit the chip.

```json make_graphic
{"recipe": "transfer", "from": {"label": "Phone", "icon": "smartphone"}, "to": {"label": "Cloud", "icon": "cloud"}, "items": ["IMG_01", "IMG_02", "IMG_03", "IMG_04"], "label": "backing up", "step": 0.8, "travel": 1.6, "arc": 120, "counter": true, "loop": false}
```

## Cycle

The release cycle: plan, build, test, ship, round again.

**L1** Shows: `stages` (2-10) on a ring; a marker goes round and each stage lights in turn; `centre` labels the middle.
Gotcha: a cycle is for a loop; a one-way sequence is a `steps` card or the `build` animate mode, not a cycle.

```json make_graphic
{"recipe": "cycle", "stages": ["Plan", "Build", "Test", "Ship"], "centre": "Release"}
```

**L2** Shows: stages as `{label, detail}`, a slower `step` (s per stage) and a `colour`.
Gotcha: `detail` is one short line; the ring has room for about six words per stage.

```json make_graphic
{"recipe": "cycle", "stages": [{"label": "Plan", "detail": "pick issues"}, {"label": "Build", "detail": "code and review"}, {"label": "Test", "detail": "CI and QA"}, {"label": "Ship", "detail": "tag and deploy"}, {"label": "Learn", "detail": "read the metrics"}], "centre": "Sprint", "step": 1.6, "colour": "good"}
```

## Before and after

A page load time, before and after adding a cache.

**L1** Shows: `before` and `after` as lists of lines; side by side, the after side builds line by line.
Gotcha: give the same kind of lines on both sides (what changed), not a story; the recipe lines them up.

```json make_graphic
{"recipe": "before_after", "before": ["12 s page load", "3 servers"], "after": ["2 s page load", "1 server + cache"]}
```

**L2** Shows: `{label, value, items, caption}` sides, `mode: "swap"` (cross-fade in place), `step` and custom headings (`before_label`, `after_label`).
Gotcha: `swap` shows one side at a time, so the headings carry the meaning; keep `value` short (a number and unit).

```json make_graphic
{"recipe": "before_after", "mode": "swap", "before_label": "Last year", "after_label": "This year", "before": {"value": "12 s", "items": ["3 servers", "no cache"], "caption": "median page load"}, "after": {"value": "2 s", "items": ["1 server", "edge cache"], "caption": "median page load"}, "step": 1.2}
```

## Counter

The headline numbers of a yearly report count up.

**L1** Shows: one number counting from 0 to `to`, with a `label`.
Gotcha: the first second shows the finished figure (so a thumbnail or still reads right), then the count runs from `from`; as a video clip, trim its first second to skip that.

```json make_graphic
{"recipe": "counter", "to": 12840, "label": "Users"}
```

**L2** Shows: up to four `items` with their own `from`, `prefix`, `suffix`, `decimals`; `count` (s to count) and `hold` (s the end stays).
Gotcha: the number of decimals comes from `to` (99.9 counts in tenths); set `decimals` only to change that. A top-level `prefix` / `suffix` / `decimals` is every item's default.

```json make_graphic
{"recipe": "counter", "title": "2026 in numbers", "items": [{"label": "Users", "to": 12840}, {"label": "Revenue", "to": 1.42, "prefix": "£", "suffix": "m", "decimals": 2}, {"label": "Uptime", "from": 95, "to": 99.9, "suffix": "%", "decimals": 1}], "count": 2.5, "hold": 2, "loop": false}
```

## Progress

An upload bar fills to 72 %.

**L1** Shows: `to` (the value) and `label`; the suffix defaults to `%` of `max` 100.
Gotcha: progress shows a share of a whole; a number with no whole (a total, a count) is a `counter`.

```json make_graphic
{"recipe": "progress", "label": "Upload", "to": 72}
```

**L2** Shows: several bars with `items`, a shared `max` other than 100 and `suffix` unit, `count` seconds and `colour`.
Gotcha: a top-level `max` / `suffix` is every bar's default (an item's own wins); bars of different wholes read wrong side by side, use a bar chart.

```json make_graphic
{"recipe": "progress", "title": "Storage", "max": 500, "suffix": " GB", "items": [{"label": "Photos", "to": 312}, {"label": "Video", "to": 140}, {"label": "Mail", "to": 18}], "count": 2.5, "colour": "accent2", "loop": false}
```

## Particles

Data streams from sensors to a hub.

**L1** Shows: `path` by name (`line`, `arc`, `wave`, `circle`) with end labels; dots stream along it.
Gotcha: particles are many small dots with no meaning each; when each thing matters (a named file), use `transfer`.

```json make_graphic
{"recipe": "particles", "path": "arc", "from_label": "Sensors", "to_label": "Hub"}
```

**L2** Shows: `n` dots, `travel` (s per trip), `spread` (px of scatter round the path), `r` (dot size) and `show_path: false`.
Gotcha: `spread` and `r` are px of the frame (1920 wide by default), so small numbers look tiny; leave them out for the scaled defaults.

```json make_graphic
{"recipe": "particles", "path": "wave", "n": 60, "travel": 4, "spread": 40, "r": 9, "show_path": false, "from_label": "Sensors", "to_label": "Hub", "colour": "good"}
```

**L3** Shows: your own `path` as an SVG `d` in frame px (here a loop round the middle), and `fade: false`.
Gotcha: a custom path is in px of the frame (default 1920x1080); a path drawn for 640x360 sits squeezed in the top-left corner.

```json make_graphic
{"recipe": "particles", "path": "M 200 800 C 400 100 900 100 960 540 S 1500 1000 1720 300", "n": 40, "travel": 3, "from_label": "Intake", "to_label": "Archive", "fade": false}
```

## Field of values

How a heat wave spreads across a row of cities, then a ripple over a grid.

**L1** Shows: one frame of `values` (a still row coloured by the default scale), with `unit` and a legend.
Gotcha: one list is one frame, so nothing moves; a list of lists is several frames (L2).

```json make_graphic still
{"recipe": "field", "title": "Max temperature today", "values": [18, 21, 24, 29, 33, 31, 26, 22], "frame_labels": ["Today"], "unit": "°C"}
```

**L2** Shows: several frames of `values` with `times` (s), in-betweens interpolated, a palette `scale` with a fixed range, `show: "both"` (cells and bars) and frame labels.
Gotcha: give a fixed `scale` range when values climb; the default range follows each frame, so a heat wave would look the same colour every day.

```json make_graphic
{"recipe": "field", "title": "Heat wave, five days", "values": [[18, 19, 20, 21, 20, 19, 18, 18], [19, 22, 25, 24, 22, 20, 19, 18], [21, 26, 31, 30, 27, 23, 21, 19], [22, 28, 35, 34, 31, 27, 23, 20], [20, 23, 27, 29, 28, 25, 22, 19]], "times": [0, 1, 2, 3, 4], "frame_labels": ["Mon", "Tue", "Wed", "Thu", "Fri"], "scale": {"palette": "inferno", "range": "fixed", "min": 15, "max": 36}, "show": "both", "unit": "°C", "duration": 6}
```

**L3** Shows: a `formula` of `x`, `y` (0-1 across the grid) and `t`: `rows` makes it 2-D; a diverging palette with a symmetric range keeps 0 in the middle colour.
Gotcha: a formula with no `t` is a still; `cols` x `rows` is capped (256 x 256), and 40 x 24 already reads as smooth.

```json make_graphic
{"recipe": "field", "title": "Ripple", "formula": "sin(12*sqrt((x-0.5)^2 + (y-0.5)^2) - 2*pi*t/dur)", "cols": 40, "rows": 24, "scale": {"palette": "coolwarm", "range": "symmetric"}, "duration": 3, "legend": false}
```

**L4** Shows: frames from a workspace file (`source`): a CSV with one row per frame, written by python, read by the server.
Gotcha: never paste a big table into the call; write the file and pass `source` (a `.csv` row per frame, or outis_anim `export_field`).

```python
import math
rows = [",".join(f"{20 + 12 * math.exp(-((c - 2 - k) / 1.6) ** 2):.1f}" for c in range(12)) for k in range(8)]
open("front.csv", "w").write("\n".join(rows) + "\n")
```

Shows: the call that reads the file just written.
Gotcha: `source` is a workspace path; a file the python tool wrote in this chat folder is found by its name.

```json make_graphic
{"recipe": "field", "title": "A warm front moves east", "source": "front.csv", "scale": {"palette": "magma", "range": "fixed", "min": 18, "max": 33}, "unit": "°C", "duration": 5}
```

## Annotate a picture

Callouts on a product picture: point, label, then details. First the picture (a simple bike drawn as a scene):

**L1** Shows: the picture the callouts go on (any Gallery picture or wiki file works).
Gotcha: hotspot `x`, `y` are on the picture (px of the picture, `"NN%"` or words), not on the canvas.

```json draw_custom still
{"scene": {"width": 960, "height": 540, "background": "#f1efe9", "alt": "A simple drawing of a bicycle: two wheels, a frame, a saddle and handlebars", "elements": [{"type": "circle", "x": 260, "y": 360, "r": 130, "anchor": "centre", "fill": "none", "stroke": "#333333", "stroke_width": 14}, {"type": "circle", "x": 700, "y": 360, "r": 130, "anchor": "centre", "fill": "none", "stroke": "#333333", "stroke_width": 14}, {"type": "path", "d": "M 260 360 L 430 360 L 620 200 L 380 200 Z M 430 360 L 360 160 M 620 200 L 700 360 M 600 140 L 640 230", "fill": "none", "stroke": "#c0392b", "stroke_width": 12}, {"type": "rect", "x": 320, "y": 140, "w": 90, "h": 22, "r": 10, "fill": "#222222"}, {"type": "line", "x": 580, "y": 140, "x2": 660, "y2": 130, "stroke": "#222222", "stroke_width": 12}]}}
```

**L2** Shows: `recipe: "annotate"` on that picture with three `hotspots`: numbered points with cards appearing one by one (default modes).
Gotcha: `image` takes a Gallery id or wiki path; text on a hotspot is one or two short lines, the rest goes in `fields`.

```json make_graphic
{"recipe": "annotate", "image": "<gallery_id>", "hotspots": [{"x": "27%", "y": "67%", "label": "Rear wheel", "text": "700c alloy rim"}, {"x": "38%", "y": "28%", "label": "Saddle", "text": "Leather, sprung"}, {"x": "64%", "y": "25%", "label": "Bars", "text": "Flat, 680 mm"}]}
```

**L3** Shows: `mode` as a list (`sequence`, `arrow`, `expand`), cards that grow to their `fields` and a `code` (a QR here) per hotspot, and `step` / `hold` timing.
Gotcha: `expand` only has something to show when a hotspot has `fields` or a `code`; `layout: "given"` needs a `card {x, y}` on every hotspot.

```json make_graphic
{"recipe": "annotate", "image": "<gallery_id>", "mode": ["sequence", "arrow", "expand"], "step": 1.4, "hold": 2, "hotspots": [{"x": "27%", "y": "67%", "label": "Rear wheel", "text": "700c alloy rim", "fields": {"Price": "£120", "Weight": "890 g"}, "code": "WHL-0042"}, {"x": "64%", "y": "25%", "label": "Bars", "text": "Flat, 680 mm", "fields": {"Price": "£45"}, "code": "BAR-0680"}]}
```
