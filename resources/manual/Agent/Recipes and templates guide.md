---
area: visuals
title: Recipes and templates guide
summary: "Agent guide: ready visuals before your own scene: templates (diagrams, charts, tables, codes) and their animate modes, Mermaid source, and the recipes transfer, cycle, before_after, counter, progress, field, particles and annotate, from names to numbers to your own data; every call runs as written."
aliases: [Recipes guide, Templates guide, Animated templates guide, Field recipe guide]
---
# Recipes and templates guide

Agent guide: ready visuals before your own scene: templates (diagrams, charts, tables, codes) and their animate modes, Mermaid source, and the recipes transfer, cycle, before_after, counter, progress, field, particles and annotate, from names to numbers to your own data; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Recipes and templates guide#<Section>`. Fields: `make_graphic` `about=<template>` (e.g. `about=bar`), `about=recipe` (all recipes), `about=mermaid`; `template: "help"` lists templates and what worked for this model.

## Procedure

1. Match the content to a route, simplest first: a template (diagram, chart, table, card, code) for a known layout or data; a recipe for a known motion; your own scene only when neither fits ([[Manual/Agent/Scenes and layers guide]]). Cards: [[Manual/Agent/Guides/Making cards]]. Titles, straps, end cards, bumpers: [[Manual/Agent/Guides/Title cards and blocks]]. Characters: recipe cutout ([[Manual/Agent/Cutout animation guide]]). Maths on screen: [[Manual/Agent/Guides/Manim route]].
2. L1: the template or recipe name and its content; `animate` names a mode.
3. L2: numbers: animate timing `{mode, step, duration, hold, fps, loop, order, colour}`, recipe seconds and sizes, scales.
4. L3: your own shape inside a recipe: a path for particles, a formula for field, hotspots on a picture.
5. L4: your own data: `fields.data` reads a workspace file or document; `from_workspace` reads frames or a spec file.
6. Style: `theme`, `style`, `look` (a saved look restyles any of these: [[Manual/Agent/Guides/Looks and saved templates]]).

## L1 templates by name

Diagrams: `flowchart`, `sequence`, `mindmap`, `tree`, `network`. Charts: `bar`, `line`, `pie`, `scatter`, `table`. Codes: `code`. Common fields: `title`, `subtitle`, `kicker`, `note`, `theme`, `width`, `font`, `style`. `animate`: `build` (parts appear in order), `flow` (dots run along the arrows; diagrams, timeline, steps, relations), `highlight` (each part lights in turn), `grow` (bars and lines rise; bar, line, pie, scatter, ranking, trend). The first frame is the finished picture.

```json make_graphic
{"template": "flowchart", "fields": {"title": "Release", "edges": ["Idea -> Draft", "Draft -> Review", "Review -> Ship: ok", "Review -> Draft: changes"]}, "animate": "flow"}
```

```json make_graphic
{"template": "bar", "fields": {"title": "Signups", "categories": ["Mon", "Tue", "Wed", "Thu"], "values": [12, 19, 15, 22], "suffix": " k"}, "animate": "grow"}
```

Mermaid source becomes the matching template (flowchart / graph, stateDiagram, sequenceDiagram, timeline, mindmap, pie); fields beside it win over the source:

```json make_graphic
{"mermaid": "flowchart LR\n  A[Start] --> B{Ready?}\n  B -->|yes| C[Ship]\n  B -->|no| A", "animate": "build"}
```

## L1 recipes by name

One call, a few fields, top-level or in `fields`. Common: `title`, `width`, `height` (1920x1080; layout recipes draw at 800x450 and scale up, so they look the same at any size), `duration` (shorter than the recipe needs: kept at what it needs, noted; lower `step` / `travel` to shorten), `fps`, `loop`, `background`, `font` (mono, sans), `alt`, `colour` (not on `field`: its `scale` colours it). An unknown key is an error with a did-you-mean.

| recipe | shows | needs | numbers and options |
|---|---|---|---|
| `transfer` | things move A to B | `from`, `to` | `items` (count or labels), `label`, `icon`, `step`, `travel`, `arc`, `counter` |
| `cycle` | stages in a loop | `stages` (2-10) | `centre`, `step` |
| `before_after` | two states | `before`, `after` | `mode` side / swap, `step` |
| `counter` | numbers count up | `to` or `items` (up to 4) | `from`, `label`, `prefix`, `suffix`, `decimals`, `count` (s) |
| `progress` | bars fill | `to` or `items` | `max`, `label`, `suffix`, `from`, `count` |
| `field` | values over time, coloured | `values`, `formula` or `source` | below |
| `particles` | dots along a path | - | `path`, `n`, `travel`, `spread`, `r`, `show_path`, `from_label`, `to_label`, `fade` |
| `annotate` | a picture with callouts | `image`, `hotspots` | `mode`, `layout`, `code_format`, `step`, `expand`, `hold` |

```json make_graphic
{"recipe": "transfer", "from": "Phone", "to": "Server", "items": 5, "label": "uploads", "icon": "file-text", "counter": true}
```

```json make_graphic
{"recipe": "counter", "items": [{"label": "Users", "to": 12840}, {"label": "Uptime", "to": 99.9, "suffix": "%", "decimals": 1}]}
```

```json make_graphic
{"recipe": "cycle", "stages": ["Plan", "Build", "Test", "Ship"], "centre": "Release"}
```

## L2 numbers and timing

- Template timing: `animate {mode, step (s per part), duration (fits the steps), hold (s at the end), fps, loop, order steps | together, colour}`.
- Chart extras: `orientation`, `stacked`, `value_labels`, `y_label`, `prefix`, `suffix`, `scale` (colour by value: a palette, stops or `{palette, range, min, max, centre, percentile, reverse}`); diagrams: `direction` TB / LR, `canvas` fit / template / fixed + `canvas_height`. Every field: `about=<template>`.
- Recipe seconds: `step`, `travel`, `count`, `hold`; sizes `arc`, `r`, `spread`.

```json make_graphic
{"template": "line", "fields": {"title": "Load", "categories": ["06", "09", "12", "15", "18"], "series": [{"name": "API", "values": [20, 55, 80, 62, 40]}, {"name": "Web", "values": [10, 30, 45, 50, 35]}]}, "animate": {"mode": "grow", "duration": 2, "hold": 1.5, "loop": false}}
```

```json make_graphic
{"recipe": "before_after", "mode": "swap", "before": {"value": "12 s", "items": ["3 servers"]}, "after": {"value": "2 s", "items": ["1 server", "cache"]}}
```

## L3 paths, formulas and pictures

`particles` takes `path` = `line`, `arc`, `wave`, `circle`, an SVG `d` or `points`. `field` draws a row (1-D) or grid (`rows`, 2-D) of cells coloured by `scale`: `values` (one frame or a list of frames, `times` optional, in-betweens interpolated), or `formula` of `x`, `y` (cell position across `x_range` / `y_range`, default 0-1), `t`, `i`, `j`, `n`, `m`, `dur`; `cols`, `frames` (samples per s), `interpolate` value / colour / step, `show` cells / bars / both, `unit`, `legend`, `frame_label`, `frame_labels`, `grid` auto / lines / none, `duration` (the whole length), `hold` (inside it). Scales: palettes viridis, magma, inferno, plasma, cividis, turbo, blues, greens, greys, coolwarm, rdbu, brbg, piyg, spectral, or `stops`; `range` auto / fixed / frame / log / symmetric / percentile.

```json make_graphic
{"recipe": "particles", "path": "M 80 300 C 240 60 560 60 720 300", "n": 30, "travel": 2.5, "from_label": "Source", "to_label": "Sink"}
```

```json make_graphic
{"recipe": "field", "title": "Ripple", "formula": "sin(12*sqrt((x-0.5)^2 + (y-0.5)^2) - 2*t)", "cols": 40, "rows": 24, "scale": {"palette": "coolwarm", "range": "symmetric"}, "duration": 3}
```

`annotate`: `image` (Gallery id or wiki path), `hotspots [{x, y (on the picture: px of the picture, `"NN%"` or position words), label, text, fields, code, colour, card {x, y} (on the canvas, same units)}]` (1-12), `mode` sequence / arrow / expand / highlight (or a list), `layout` auto / given, `code_format` (qr, datamatrix, aztec, pdf417, code128, ean13 ...). Here the picture is the Gallery item just made:

```json make_graphic
{"recipe": "annotate", "image": "<gallery_id>", "mode": ["sequence", "arrow", "expand"], "hotspots": [{"x": "30%", "y": "60%", "label": "Inlet", "text": "Dots enter here", "fields": {"Rate": "30/s"}}, {"x": "80%", "y": "60%", "label": "Outlet", "code": "OUT-42"}]}
```

## L4 your own data

Numbers in a file: `fields.data {source: workspace .csv / .tsv / .xlsx / .json | document_id, sheet, x, y (column or columns), series, agg sum / mean / count / min / max, filter {column: value | [values] | {">": n}}, top}`; the server reads it (never copy numbers into the call). Frames of values for `field`: `source` = a workspace .csv / .json, or `from_workspace` = `<name>.field.json` (outis_anim `export_field`, [[Manual/Agent/NumPy simulation]]).

```python
open("sales.csv", "w").write("month,region,total\nJan,North,40\nJan,South,31\nFeb,North,52\nFeb,South,38\nMar,North,61\nMar,South,44\n")
```

```json make_graphic
{"template": "bar", "fields": {"title": "Sales by month", "data": {"source": "sales.csv", "x": "month", "y": "total", "series": "region", "agg": "sum"}, "stacked": true}, "animate": "grow"}
```

A finished visual you will refill: `save_template` ([[Manual/Agent/Guides/Looks and saved templates#L4 saved templates]]).

## When to escalate

- Template to recipe: the motion is the message (things moving, counting, cycling).
- Recipe to scene: the layout or motion is your own; the recipe has no field for it.
- Typed numbers to `data`: more than a handful of values, or they live in a file or document.
- Never rebuild a template, recipe or title block by hand in a scene.

## Errors and stepping down

Errors name the field and the allowed values; an unknown template lists every name.

```json make_graphic error
{"template": "barchart", "fields": {"categories": ["A"], "values": [1]}}
```

> Unknown template 'barchart'. Pick one of: figure, figures, compare, ranking, steps, timeline, breakdown, trend, change, tradeoff, definition, quote, callout, profile, matrix, outline, relations, checklist, digest, cover, flowchart, sequence, mindmap, tree, network, bar, line, pie, scatter, table, code.

An unsupported Mermaid kind (gantt, classDiagram, erDiagram ...) is refused with the template to use instead. After repeated errors the message names the next simpler route: take it.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Recipe examples ready motions]], [[Manual/Agent/Template examples charts and diagrams]]: verified example ladders.
- [[Manual/Agent/Scenes and layers guide]]: your own drawing when no template or recipe fits.
- [[Manual/Agent/Guides/Making cards]]: card methods and variants from data.
- [[Manual/Agent/Guides/Title cards and blocks]]: title_card, lower_third, end_card, bumper.
- [[Manual/Agent/Cutout animation guide]]: recipe cutout.
- [[Manual/Agent/Guides/Looks and saved templates]]: looks and refillable templates.
- [[Manual/Agent/Guides/Choosing the output format]]: SVG or WebP, drafts and finals.
