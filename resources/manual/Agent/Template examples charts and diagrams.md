---
area: visuals
title: Template examples charts and diagrams
summary: "Verified make_graphic template examples to copy, one template each, L1 to L4: flowchart and Mermaid, sequence, mind map and tree, network, bar, line, pie, scatter, table, QR and barcodes, with the animate modes build, flow, highlight and grow, and numbers read from a file."
aliases: [Template examples, Chart examples, Diagram examples, Animated chart examples]
---
# Template examples charts and diagrams

Verified make_graphic template examples to copy, one template each, L1 to L4: flowchart and Mermaid, sequence, mind map and tree, network, bar, line, pie, scatter, table, QR and barcodes, with the animate modes build, flow, highlight and grow, and numbers read from a file.

A template draws a known layout from data; `animate` names how it builds. Each section is one request as a ladder: L1 (template, data, a mode name), then one part raised to L2 (animate timing, options) and L4 (numbers read from a file). Every call is whole, was rendered through `make_graphic` and looked at; a test runs them all. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Template examples charts and diagrams#<Section>`. Cards (figures, comparisons, steps): [[Manual/Agent/Card examples figures and comparisons]]. The guide: [[Manual/Agent/Recipes and templates guide#L1 templates by name]]; every field: `make_graphic` `about=<template>`.

## Flowchart

A release process with a review loop.

**L1** Shows: `edges` as `"A -> B: label"` strings; nodes come from the edges; `animate: "flow"` runs dots along the arrows in order.
Gotcha: the first frame is the finished chart (a still viewer shows it); the motion starts after it, so do not judge the animation by frame 0.

```json make_graphic
{"template": "flowchart", "fields": {"title": "Release", "edges": ["Idea -> Draft", "Draft -> Review", "Review -> Ship: approved", "Review -> Draft: changes"]}, "animate": "flow"}
```

**L1** Shows: the same chart from Mermaid source; fields beside it (here `title`) win over the source.
Gotcha: only flowchart / graph, stateDiagram, sequenceDiagram, timeline, mindmap and pie are read; gantt, classDiagram and erDiagram are refused with the template to use.

```json make_graphic
{"mermaid": "flowchart LR\n  A[Idea] --> B[Draft]\n  B --> C{Review}\n  C -->|approved| D[Ship]\n  C -->|changes| B", "fields": {"title": "Release"}, "animate": "build"}
```

**L2** Shows: `nodes` with `shape` and `detail`, `direction: "LR"`, and animate as an object: `mode`, `step` (s per part), `hold` (s at the end), `loop: false`.
Gotcha: animate timing goes in the `animate` object, not as top-level `step` / `hold` (those are recipe keys).

```json make_graphic
{"template": "flowchart", "fields": {"title": "Release", "direction": "LR", "nodes": [{"id": "Idea", "shape": "round"}, {"id": "Draft", "detail": "branch + PR"}, {"id": "Review", "shape": "diamond"}, {"id": "Ship", "detail": "tag and deploy"}], "edges": ["Idea -> Draft", "Draft -> Review", "Review -> Ship: approved", "Review -> Draft: changes"]}, "animate": {"mode": "build", "step": 0.6, "hold": 2, "loop": false}}
```

## Sequence diagram

How a login request travels between browser, app and database.

**L1** Shows: `messages` as `"A -> B: text"` (`-->` a reply); participants are inferred in order of appearance.
Gotcha: a sequence diagram is for messages over time between parties; a process with decisions is a flowchart.

```json make_graphic
{"template": "sequence", "fields": {"title": "Login", "messages": ["Browser -> App: POST /login", "App -> DB: find user", "DB --> App: user row", "App --> Browser: session cookie"]}, "animate": "flow"}
```

**L2** Shows: `numbered` messages, a `{note, over}` and `animate` highlight with a slower `step`.
Gotcha: a note is its own entry in `messages` (`{"note": ..., "over": "App"}`), not a key on a message.

```json make_graphic
{"template": "sequence", "fields": {"title": "Login", "numbered": true, "messages": ["Browser -> App: POST /login", "App -> DB: find user", "DB --> App: user row", {"note": "checks the password hash", "over": "App"}, "App --> Browser: session cookie"]}, "animate": {"mode": "highlight", "step": 1}}
```

## Mind map and tree

Topics of a course as a mind map, then a team as an org chart.

**L1** Shows: a `mindmap` from `root {label, children}`; leaves may be plain strings.
Gotcha: a mind map has three levels at most; deeper detail goes in `detail` or a second map.

```json make_graphic
{"template": "mindmap", "fields": {"title": "Photography course", "root": {"label": "Photography", "children": [{"label": "Light", "children": ["Golden hour", "Flash"]}, {"label": "Camera", "children": ["Aperture", "Shutter", "ISO"]}, {"label": "Editing", "children": ["Colour", "Crop"]}]}}, "animate": "build"}
```

**L2** Shows: a `tree` (org chart) where `detail` is the role, built level by level, with a `hold` at the end.
Gotcha: a tree reads top-down as a hierarchy; for "things around one topic" use the mind map.

```json make_graphic
{"template": "tree", "fields": {"title": "Platform team", "root": {"label": "Ada", "detail": "Lead", "children": [{"label": "Grace", "detail": "Backend", "children": ["Linus", "Ken"]}, {"label": "Alan", "detail": "Frontend", "children": ["Margaret"]}]}}, "animate": {"mode": "build", "step": 0.5, "hold": 1.5}}
```

## Network

Which services call which.

**L1** Shows: `edges` as `"A - B"`; the layout is force-directed.
Gotcha: a network has no order; when the order matters (steps, layers) use a flowchart.

```json make_graphic
{"template": "network", "fields": {"title": "Services", "edges": ["Web - API", "API - Auth", "API - DB", "API - Queue", "Queue - Worker", "Worker - DB"]}, "animate": "build"}
```

**L2** Shows: `directed` arrows, `nodes` with a `group` (coloured by group) and `flow` dots along the calls.
Gotcha: give `nodes` only to add a label or group; nodes named in edges exist anyway.

```json make_graphic
{"template": "network", "fields": {"title": "Service calls", "directed": true, "nodes": [{"id": "Web", "group": "edge"}, {"id": "API", "group": "core"}, {"id": "Auth", "group": "core"}, {"id": "DB", "group": "data"}, {"id": "Queue", "group": "data"}, {"id": "Worker", "group": "core"}], "edges": ["Web -> API", "API -> Auth", "API -> DB", "API -> Queue", "Queue -> Worker", "Worker -> DB"]}, "animate": "flow"}
```

## Bar chart

Weekly signups, then by plan, then coloured by value.

**L1** Shows: `categories` and one series of `values`; `animate: "grow"` raises the bars.
Gotcha: `values` are numbers; `suffix` / `prefix` carry the unit (`"k"`, `"£"`), not the numbers.

```json make_graphic
{"template": "bar", "fields": {"title": "Signups", "categories": ["Mon", "Tue", "Wed", "Thu", "Fri"], "values": [12, 19, 15, 22, 27], "suffix": "k"}, "animate": "grow"}
```

**L2** Shows: several `series`, `stacked`, `orientation: "horizontal"`, `value_labels`, and `animate {mode, duration, order}` (`together` grows every bar at once).
Gotcha: `duration` fits the steps into that many seconds; `step` and `duration` together fight, give one.

```json make_graphic
{"template": "bar", "fields": {"title": "Signups by plan", "categories": ["Mon", "Tue", "Wed", "Thu", "Fri"], "series": [{"name": "Free", "values": [9, 14, 11, 15, 18]}, {"name": "Pro", "values": [3, 5, 4, 7, 9]}], "stacked": true, "orientation": "horizontal", "value_labels": true, "suffix": "k"}, "animate": {"mode": "grow", "duration": 1.5, "order": "together", "hold": 2}}
```

**L2** Shows: `scale` colours each bar by its value (your own `stops`, green to red, with a legend), and `highlight` lights the bars one by one.
Gotcha: dark-ended palettes (magma, inferno) paint one end near black, invisible on the dark theme; pick `stops` that all read on the background. `scale` replaces series colours.

```json make_graphic
{"template": "bar", "fields": {"title": "Error rate by region", "categories": ["EU", "US", "APAC", "LATAM"], "values": [0.4, 1.2, 2.8, 0.9], "suffix": "%", "scale": {"stops": ["#7ccf7a", "#f5b938", "#e5484d"]}}, "animate": {"mode": "highlight", "step": 0.8}}
```

## Line chart

API load through the day.

**L1** Shows: `x` labels and `values`; `grow` draws the line from left to right.
Gotcha: `x` labels are text in order (times, dates); they are not spaced by value, so give evenly spaced points.

```json make_graphic
{"template": "line", "fields": {"title": "API load", "x": ["06:00", "09:00", "12:00", "15:00", "18:00", "21:00"], "values": [20, 55, 80, 62, 40, 25], "suffix": "%"}, "animate": "grow"}
```

**L2** Shows: two `series`, `area` fill, `zero` (axis from 0), a `y_label`, and grow timing (`duration`, `hold`, `loop: false`).
Gotcha: without `zero: true` the axis starts near the lowest value, which exaggerates small changes.

```json make_graphic
{"template": "line", "fields": {"title": "Load", "x": ["06", "09", "12", "15", "18", "21"], "series": [{"name": "API", "values": [20, 55, 80, 62, 40, 25]}, {"name": "Web", "values": [10, 30, 45, 50, 35, 20]}], "area": true, "zero": true, "y_label": "CPU %"}, "animate": {"mode": "grow", "duration": 2, "hold": 1.5, "loop": false}}
```

## Pie and donut

Where the budget goes.

**L1** Shows: `slices` as `{label: value}`; `grow` opens the slices in turn.
Gotcha: a pie shows parts of one whole; more than six slices read badly, merge the small ones into "Other".

```json make_graphic
{"template": "pie", "fields": {"title": "Budget", "slices": {"Staff": 52, "Cloud": 21, "Office": 12, "Other": 15}, "suffix": "%"}, "animate": "grow"}
```

**L2** Shows: `donut` with a centre label and value, and highlight timing.
Gotcha: `centre_value` replaces the slices' total in the hole; leave it out and the hole shows the sum (100 here, not £1.2m).

```json make_graphic
{"template": "pie", "fields": {"title": "Budget", "slices": [{"label": "Staff", "value": 52}, {"label": "Cloud", "value": 21}, {"label": "Office", "value": 12}, {"label": "Other", "value": 15}], "donut": true, "centre_label": "Total", "centre_value": "£1.2m", "suffix": "%"}, "animate": {"mode": "highlight", "step": 0.9}}
```

## Scatter plot

Price against rating for a set of products.

**L1** Shows: `points` as `[x, y]` pairs with axis labels; `build` adds the points.
Gotcha: scatter takes `build` and `grow`, not `flow` or `highlight`.

```json make_graphic
{"template": "scatter", "fields": {"title": "Price vs rating", "x_label": "Price", "y_label": "Rating", "x_prefix": "£", "points": [[12, 3.9], [18, 4.1], [25, 4.4], [31, 4.0], [40, 4.6], [55, 4.7], [22, 3.6], [48, 4.2]]}, "animate": "build"}
```

**L2** Shows: points as objects with `label` and `group` (one colour per group), and `scale` with `value` as a third measure.
Gotcha: use either `group` (categories) or `scale` + `value` (a number) for colour; both at once lets the scale win.

```json make_graphic
{"template": "scatter", "fields": {"title": "Price vs rating", "x_label": "Price", "y_label": "Rating", "x_prefix": "£", "points": [{"x": 12, "y": 3.9, "group": "Budget"}, {"x": 18, "y": 4.1, "group": "Budget"}, {"x": 25, "y": 4.4, "group": "Mid"}, {"x": 31, "y": 4.0, "group": "Mid"}, {"x": 40, "y": 4.6, "group": "Premium", "label": "Best"}, {"x": 55, "y": 4.7, "group": "Premium"}]}, "animate": {"mode": "build", "step": 0.3}}
```

## Table

A comparison of plans as a table.

**L1** Shows: `columns` and `rows` (lists or `"a | b | c"` lines); numeric columns are right-aligned.
Gotcha: a table has no `animate` (the error says so); to reveal rows one by one use a `compare` or `digest` card with `animate: "build"`.

```json make_graphic still
{"template": "table", "fields": {"title": "Plans", "columns": ["Plan", "Seats", "Price"], "rows": ["Free | 1 | £0", "Pro | 10 | £12", "Team | 50 | £40"]}}
```

**L2** Shows: `zebra` stripes and a bold `first_column`; rows as `{column: value}` objects.
Gotcha: object rows must use the exact column names; a missing key leaves the cell empty.

```json make_graphic still
{"template": "table", "fields": {"title": "Plans", "columns": ["Plan", "Seats", "Price", "Support"], "rows": [{"Plan": "Free", "Seats": 1, "Price": "£0", "Support": "Forum"}, {"Plan": "Pro", "Seats": 10, "Price": "£12", "Support": "Email"}, {"Plan": "Team", "Seats": 50, "Price": "£40", "Support": "Phone"}], "zebra": true, "first_column": true}}
```

## QR codes and barcodes

A QR code for the event page, then the Wi-Fi login, then a product barcode.

**L1** Shows: `template: "code"` with `data` (a link): a QR code with the link as its caption.
Gotcha: never draw a code by hand in a scene; only the `code` template encodes it so it scans.

```json make_graphic still
{"template": "code", "fields": {"data": "https://example.org/meetup", "title": "Meetup page"}}
```

**L2** Shows: `kind: "wifi"` with `ssid`, `password`, `security`; the password is encoded but not printed.
Gotcha: Wi-Fi and contact cards need a 2-D format (qr, datamatrix, aztec); a linear barcode cannot hold them.

```json make_graphic still
{"template": "code", "fields": {"kind": "wifi", "ssid": "Studio Guest", "password": "harbour-42", "security": "WPA", "title": "Guest Wi-Fi"}}
```

**L2** Shows: a linear `format: "ean13"` from 12 digits (the check digit is added) with the digits under the bars.
Gotcha: EAN-13 takes 12 digits, EAN-8 7, UPC-A 11; any other count is an error.

```json make_graphic still
{"template": "code", "fields": {"format": "ean13", "data": "501234567890", "title": "Trail Runner"}}
```

## Numbers from a file

Monthly sales by region from a CSV the user gave.

**L4** Shows: python writes the CSV (the user's file would already be there); the chart reads it with `data {source, x, y, series, agg}`.
Gotcha: never copy numbers out of a file into the call; `data` reads it on the server and sums rows that share a month and region.

```python
open("sales.csv", "w").write("month,region,total\nJan,North,40\nJan,South,31\nFeb,North,52\nFeb,South,38\nMar,North,61\nMar,South,44\nMar,North,5\n")
```

Shows: a stacked bar chart of the file, grown in.
Gotcha: `x` and `y` are column names of the file, not lists of values.

```json make_graphic
{"template": "bar", "fields": {"title": "Sales by month", "data": {"source": "sales.csv", "x": "month", "y": "total", "series": "region", "agg": "sum"}, "stacked": true, "prefix": "£", "suffix": "k"}, "animate": "grow"}
```

**L4** Shows: the same file as a pie of one month with `filter`, and a total per region with `agg`.
Gotcha: `filter` keeps rows whose column matches (`{"month": "Mar"}`); without it every month is summed into the slices.

```json make_graphic
{"template": "pie", "fields": {"title": "March by region", "data": {"source": "sales.csv", "x": "region", "y": "total", "agg": "sum", "filter": {"month": "Mar"}}, "donut": true, "prefix": "£", "suffix": "k"}, "animate": "grow"}
```
