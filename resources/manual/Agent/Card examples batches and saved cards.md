---
area: visuals
title: Card examples batches and saved cards
summary: "Verified make_graphic card examples to copy, L2 to L4: every variant on one sheet, batches from rows and files, one card per group, build and highlight motion, effects on cards, saved cards and layouts, and a card method of your own."
aliases: [Batch card examples, Saved card examples, Own card method examples]
---
# Card examples batches and saved cards

Verified make_graphic card examples to copy, L2 to L4: every variant on one sheet, batches from rows and files, one card per group, build and highlight motion, effects on cards, saved cards and layouts, and a card method of your own.

Each section is one request as a ladder from the plain card up. Every call is whole, was rendered through `make_graphic` and looked at; a test runs them all in order (saved names made in one section are used in the next). `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Card examples batches and saved cards#<Section>`. More: [[Manual/Agent/Card examples figures and comparisons]], [[Manual/Agent/Card examples lists and words]]. The guides: [[Manual/Agent/Guides/Making cards]], [[Manual/Agent/Guides/Card methods of your own]].

## Every variant on one sheet

The user wants to choose how a ranking looks.

**L2** Shows: `variant: "all"`: one labelled contact sheet of every variant that fits the data; the notes list the ones that cannot show it.
Gotcha: render the chosen one next with `replace` set to the sheet's image id, so the Gallery keeps one item, not a sheet and a card.

```json make_graphic still
{"template": "ranking", "variant": "all", "title": "Top regions", "items": [{"label": "North", "value": 42}, {"label": "South", "value": 31}, {"label": "East", "value": 18}]}
```

**L2** Shows: the chosen variant rendered into the same Gallery item (`replace`).
Gotcha: `replace` renders exactly what it is sent (here the whole card; later fixes: edit its spec file, then `from_workspace` + `replace`).

```json make_graphic still
{"template": "ranking", "variant": "podium", "title": "Top regions", "items": [{"label": "North", "value": 42}, {"label": "South", "value": 31}, {"label": "East", "value": 18}], "replace": "<gallery_id>"}
```

## Batches from rows

A price tile for each of three shoes.

**L2** Shows: `batch` as a list of rows: one Gallery image per row (at most 24), each row the method's fields.
Gotcha: a batch row is a whole card's data; fields shared by every card (`variant`, `title`) go beside `batch`, not in each row.

```json make_graphic still
{"template": "figure", "variant": "banner", "batch": [{"label": "Trail Runner", "value": "£129", "caption": "Grip for wet rock"}, {"label": "City Walker", "value": "£89", "caption": "All-day comfort"}, {"label": "Track Spike", "value": "£149", "caption": "Race day only"}]}
```

**L4** Shows: rows from a workspace file (`batch.source`): python writes a CSV, `template: "card"` picks the method from the first row's keys (here a profile per person).
Gotcha: columns that are not fields of the method become profile facts or are named in a note; rename columns or save a card with a `map` (below) to place them.

```python
open("speakers.csv", "w").write("name,role,team,talk\nAda Lovelace,Analyst,Platform,Engines at 14:00\nAlan Turing,Engineer,Research,Machines at 15:00\n")
```

Shows: the call that reads the file.
Gotcha: `batch.source` is a workspace `.csv` or `.xlsx`; never paste its rows into the call.

```json make_graphic still
{"template": "card", "batch": {"source": "speakers.csv"}}
```

## One card per group

A figures card per team from one table of KPIs.

**L4** Shows: `group_by` folds the rows of each group into the method's list field: one `figures` card per team.
Gotcha: `group_by` needs a list method (figures, ranking, steps, timeline, breakdown, relations, checklist, digest); on a single-figure method it is refused with that list.

```python
open("kpis.csv", "w").write("team,label,value\nCore,Users,12.4k\nCore,Churn,2.1%\nGrowth,Signups,380\nGrowth,Trials,95\n")
```

Shows: the grouped batch.
Gotcha: the group column's name must match the file (`team`); a wrong name is an error listing the columns.

```json make_graphic still
{"template": "figures", "batch": {"source": "kpis.csv"}, "group_by": "team"}
```

## Motion on a card

A ranking that grows, a figures card that lights each number, a timeline that builds.

**L3** Shows: `animate: "grow"` on a ranking: the bars rise from the axis.
Gotcha: `grow` works on ranking and trend (and charts); other cards take `build` or `highlight`.

```json make_graphic
{"template": "ranking", "title": "Top regions", "items": [{"label": "North", "value": 42}, {"label": "South", "value": 31}, {"label": "East", "value": 18}], "animate": "grow"}
```

**L3** Shows: `animate {mode: "highlight", step, colour}`: each figure lights in turn in the accent colour.
Gotcha: highlight keeps everything on screen and lights one part at a time; for "appear in order" use `build`.

```json make_graphic
{"template": "figures", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k"}, {"label": "Signups", "value": "380"}, {"label": "Trials", "value": "95"}], "animate": {"mode": "highlight", "step": 0.8, "colour": "warn"}}
```

**L3** Shows: `build` with `enter: "slide"` and `exit: "fade"`, `step` per part and `hold` before the exit, `loop: false` for a video clip.
Gotcha: `order: "together"` brings every part in at once; the default is one part per step.

```json make_graphic
{"template": "timeline", "title": "Outis 2026", "events": [{"date": "Feb", "title": "Studio"}, {"date": "May", "title": "Storyboards"}, {"date": "Aug", "title": "Video timeline"}, {"date": "Nov", "title": "Animation guides"}], "animate": {"mode": "build", "enter": "slide", "exit": "fade", "step": 0.5, "hold": 1.5, "loop": false}}
```

## Effects on a card

A quote card with a soft glow, then a figure card with a drop shadow and grain.

**L2** Shows: `effects: ["glow"]` on a still card; as a draft with effects it comes back as a quick WebP and the result says how to get the SVG.
Gotcha: card colours are `style` / `theme` / look; `effects` are a finish on top (glow, shadow, grain), not a colour change.

```json make_graphic still
{"template": "quote", "quote": "Small boats, big tides.", "author": "Mara Okafor", "role": "Harbour pilot", "effects": ["glow"]}
```

**L2** Shows: an effect with settings (`drop_shadow` offset and blur) next to a named one, asked as SVG.
Gotcha: `"format": "svg"` renders vector-safe effects (`drop_shadow`, `grain`, `glow`) as SVG straight away; a later `quality: final` with `replace` would keep the draft's WebP.

```json make_graphic still
{"template": "figure", "label": "Crossings today", "value": "42", "caption": "Busiest since May.", "effects": [{"kind": "drop_shadow", "dx": 0, "dy": 12, "blur": 16}, "grain"], "format": "svg"}
```

## Saved cards

A shop's price tile, saved once and filled by name.

**L4** Shows: `save_card` with a method, variant, a fixed `unit` and a `map` from the data's keys to the method's fields.
Gotcha: the map goes from your data's key to the method's field (`"price": "value"`), not the other way round.

```json make_graphic
{"action": "save_card", "card": {"name": "Shoe price", "method": "figure", "variant": "banner", "unit": "£", "map": {"name": "label", "price": "value", "note": "caption"}}}
```

**L1** Shows: the saved card used by name with your own keys: the same as a built-in method from now on (any model, any chat).
Gotcha: a saved card is a template name (`template: "Shoe price"`), not a `look`.

```json make_graphic still
{"template": "Shoe price", "batch": [{"name": "Trail Runner", "price": 129, "note": "Grip for wet rock"}, {"name": "City Walker", "price": 89, "note": "All-day comfort"}]}
```

**L4** Shows: a saved structural variant from a layout of your own: part boxes `[x, y, w, h, rotation]` in a `frame`, one part dropped; then the method with that variant name.
Gotcha: part keys are `#item-b<n>` (single-item cards, reading order) or `#item-<n>` (list items); the frame size must be the card's.

```json make_graphic
{"action": "save_card", "card": {"name": "Hero right", "method": "figure", "variant": "stacked", "layout": {"frame": [800, 497], "parts": {"#item-b1": [540, 150, 160, 105, 0]}, "drop": ["#item-b3"]}}}
```

Shows: the figure method drawn with the saved variant.
Gotcha: `list_cards` shows the saved names; a misspelt variant name is an error listing the built-in and saved ones.

```json make_graphic still
{"template": "figure", "variant": "Hero right", "label": "Crossings", "value": "42", "caption": "Today."}
```

## A card method of your own

An incident report card, a shape no built-in method has.

**L4** Shows: a `card_method` previewed unsaved: the data shape (`data`), two layouts of blocks (each a variant), and an `example`; `variant: "all"` draws every layout side by side.
Gotcha: check a built-in method plus a saved variant first; a new method is for a data shape none of them has.

```json make_graphic still
{"template": "card", "fields": {"card_method": {"name": "Incident", "data": {"id": "text*", "severity": "text", "summary": "text*", "timeline": [{"at": "text", "what": "text*"}]}, "layouts": {"stack": [{"row": [{"text": "id", "as": "title"}, {"text": "severity", "as": "chip", "tone": "bad", "align": "end"}], "widths": [3, 1]}, {"text": "summary", "as": "body"}, {"each": "timeline", "as": "rows", "divide": true, "item": [{"row": [{"text": "at", "as": "label"}, {"text": "what", "as": "body"}], "widths": [1, 4]}]}], "split": [{"row": [{"stack": [{"text": "id", "as": "hero"}, {"text": "severity", "as": "chip", "tone": "bad"}, {"text": "summary", "as": "body"}]}, {"each": "timeline", "as": "rows", "item": [{"text": "at", "as": "label"}, {"text": "what", "as": "body"}]}], "widths": [1, 1]}]}, "example": {"id": "INC-42", "severity": "High", "summary": "Login failed for 20 minutes.", "timeline": [{"at": "09:02", "what": "Alerts fire"}, {"at": "09:10", "what": "Rollback"}]}}, "id": "INC-42", "severity": "High", "summary": "Login failed for 20 minutes.", "timeline": [{"at": "09:02", "what": "Alerts fire"}, {"at": "09:10", "what": "Rollback"}], "variant": "all"}}
```

**L4** Shows: `save_card` with the same spec plus a `pick` rule (the `split` layout for long timelines); from now on it is a method by name.
Gotcha: `pick` reads only the data's shape (list lengths, text length), never its words.

```json make_graphic
{"action": "save_card", "card": {"name": "Incident", "data": {"id": "text*", "severity": "text", "summary": "text*", "timeline": [{"at": "text", "what": "text*"}]}, "layouts": {"stack": [{"row": [{"text": "id", "as": "title"}, {"text": "severity", "as": "chip", "tone": "bad", "align": "end"}], "widths": [3, 1]}, {"text": "summary", "as": "body"}, {"each": "timeline", "as": "rows", "divide": true, "item": [{"row": [{"text": "at", "as": "label"}, {"text": "what", "as": "body"}], "widths": [1, 4]}]}], "split": [{"row": [{"stack": [{"text": "id", "as": "hero"}, {"text": "severity", "as": "chip", "tone": "bad"}, {"text": "summary", "as": "body"}]}, {"each": "timeline", "as": "rows", "item": [{"text": "at", "as": "label"}, {"text": "what", "as": "body"}]}], "widths": [1, 1]}]}, "pick": [{"layout": "split", "when": {"field": "timeline", "min": 5}}], "example": {"id": "INC-42", "severity": "High", "summary": "Login failed for 20 minutes.", "timeline": [{"at": "09:02", "what": "Alerts fire"}, {"at": "09:10", "what": "Rollback"}]}}}
```

**L1** Shows: the new method by name with `animate: "build"`: each part (`item-<field>`) appears in order.
Gotcha: required fields (`text*`) missing from the call are an error naming them; optional ones are left out of the drawing.

```json make_graphic
{"template": "Incident", "id": "INC-43", "severity": "Low", "summary": "Slow search for 5 minutes.", "timeline": [{"at": "14:20", "what": "Latency alert"}, {"at": "14:25", "what": "Cache warmed"}], "animate": "build"}
```
