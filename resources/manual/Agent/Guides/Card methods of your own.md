---
area: visuals
title: Card methods of your own
summary: "Agent guide to building a card method in Outis when no built-in method shows the information: the data shape, layouts of blocks, pick rules, preview, save and use by name, then animate, batch and change it; calls to copy, by level."
aliases: [Build a card method, Own card method, Card layouts guide]
---
# Card methods of your own

Agent guide to building a card method in Outis when no built-in method shows the information: the data shape, layouts of blocks, pick rules, preview, save and use by name, then animate, batch and change it; calls to copy, by level.

Built-in methods, variants, batches and saved cards come first: [[Manual/Agent/Guides/Making cards]]. Full block reference: `make_graphic` `about=card_layout`. Every call below runs as written.

## Procedure

1. Check the built-in methods first (`about=card`): a new variant of one of them is a saved card ([[Manual/Agent/Guides/Making cards#L4 saved cards]]), not a new method.
2. Write the data shape (`data`), one layout (a list of blocks) and an `example` that fills every field.
3. Preview it unsaved with `variant: "all"` (every layout side by side); fix what the errors name.
4. Add more layouts (each one is a variant) and `pick` rules that choose one from the data's shape.
5. `save_card` it; from then on anyone uses it by name at L1 like a built-in method.
6. Animate, batch, Adjust and storyboards work as on any card; `save_card` with the same name keeps versions.

## L1 the data shape

- `data`: field -> type: `"text"` (`"text*"` = required), `"number"`, `"numbers"`, `"bool"`, `"any"`, `["text"]` (a list of text) or `[{key: type}]` (a list of entries).
- `title`, `subtitle`, `kicker`, `note` exist on every card; name them in a block to place them yourself, else the usual header draws them.
- `example`: one filled data set; it must draw in every layout. `description`: what the method shows (listed with the methods). `width`: the default card width.

## L2 layouts of blocks

`layouts`: `{"<variant>": [blocks]}` (up to 8); blocks draw top to bottom; one key names the block, the rest are options:

- `{text: <field>, as: hero | title | heading | value | label | body | caption | delta | chip, align: start | middle | end, lines, tone: accent | text | soft | muted | good | bad | warn | sign, unit}`: `unit` (hero / value only) is a field name, else fixed text such as `"unit": "files"`; `sign` colours +/- values.
- `{fixed: "literal text", as, align, tone}`.
- `{row: [blocks], widths: [2, 1], valign: top | middle | bottom, divide: true, gap}`, `{stack: [blocks], gap}`, `{panel: [blocks], accent: true, fill: surface | alt | accent}`.
- `{each: <list field>, as: grid | rows | columns | chips, item: [blocks], per_row, limit, panel, divide, gap}`: inside `item`, keys are the entry's; `"."` is the entry of a text list; `^field` is a top-level field.
- `{bar: <number field>, of: <number | field | max>, tone}` (`max` = the largest in the list), `{spark: <numbers field>}`, `{icon: <app icon name>, size, tone, align}`, `{rule: true}`, `{gap: xs | s | m | l | xl}`.

![[Manual/Attachments/Agent/Guides/Making cards/built-method.webp]]
*A built method (Render budgets) with `variant: "all"`: each layout is a variant (bars, tiles, strip).*

Preview first, unsaved (the spec inline as `card_method`, `variant: "all"` = every layout side by side):

```json make_graphic expect=layouts
{"template": "card", "fields": {"card_method": {"name": "Release notes", "data": {"version": "text*", "date": "text", "changes": [{"kind": "text", "text": "text*"}]}, "layouts": {"grid": [{"row": [{"text": "version", "as": "hero"}, {"text": "date", "as": "label", "align": "end"}], "widths": [2, 1], "valign": "bottom"}, {"each": "changes", "as": "grid", "per_row": 3, "item": [{"text": "kind", "as": "label", "tone": "accent"}, {"text": "text", "as": "body"}]}], "list": [{"text": "version", "as": "title"}, {"text": "date", "as": "label"}, {"each": "changes", "as": "rows", "divide": true, "item": [{"row": [{"text": "kind", "as": "chip"}, {"text": "text", "as": "body"}], "widths": [1, 7], "valign": "middle"}]}]}, "pick": [{"layout": "list", "when": {"field": "changes", "min": 7}}], "example": {"version": "v2.4", "date": "29 Nov 2026", "changes": [{"kind": "New", "text": "Card methods of your own"}, {"kind": "Fix", "text": "Batch file names"}, {"kind": "New", "text": "Card entrances"}]}}, "version": "v2.4", "date": "29 Nov 2026", "changes": [{"kind": "New", "text": "Card methods of your own"}, {"kind": "Fix", "text": "Batch file names"}, {"kind": "New", "text": "Card entrances"}], "variant": "all"}}
```

## L3 pick rules

`pick`: `[{layout, when: {field, min, max}}]` counts list entries or text length; the first match wins, else the first layout. Pick only from the data's shape, never from wording.

Save it and use it by name like a built-in method (`variant` = a layout name, `all` = a contact sheet of every layout):

```json make_graphic expect=Saved card method
{"action": "save_card", "card": {"name": "Release notes", "data": {"version": "text*", "date": "text", "changes": [{"kind": "text", "text": "text*"}]}, "layouts": {"grid": [{"row": [{"text": "version", "as": "hero"}, {"text": "date", "as": "label", "align": "end"}], "widths": [2, 1], "valign": "bottom"}, {"each": "changes", "as": "grid", "per_row": 3, "item": [{"text": "kind", "as": "label", "tone": "accent"}, {"text": "text", "as": "body"}]}], "list": [{"text": "version", "as": "title"}, {"text": "date", "as": "label"}, {"each": "changes", "as": "rows", "divide": true, "item": [{"row": [{"text": "kind", "as": "chip"}, {"text": "text", "as": "body"}], "widths": [1, 7], "valign": "middle"}]}]}, "pick": [{"layout": "list", "when": {"field": "changes", "min": 7}}], "example": {"version": "v2.4", "date": "29 Nov 2026", "changes": [{"kind": "New", "text": "Card methods of your own"}, {"kind": "Fix", "text": "Batch file names"}, {"kind": "New", "text": "Card entrances"}]}}}
```

## L4 parts, motion and batches

```json make_graphic expect=Built card method
{"template": "Release notes", "version": "v2.5", "changes": [{"kind": "New", "text": "Pick rules"}, {"kind": "Fix", "text": "Unit sizes"}], "animate": {"mode": "build", "enter": "rise", "exit": "fade"}}
```

- Every top-level block and every list entry is a part (`item-<field>`, `item-<list>-<n>`): `animate` build / highlight, `enter` (fade, rise, drop, slide, pop) and `exit` with build, hand `keys` per part (`{"item-version": {"y": [[0, 40], [0.6, 0, "back"]]}}`), `effects` (pixel effects render at 2x), Adjust and storyboards work as on any card. `batch` makes one card per row.
- Change it: `show_card` gives the spec, `save_card` with the same name keeps versions; `delete_card` (to the Trash), `restore_card`. Studio > Create lists it as its own form.

## When to escalate

- Stay on a built-in method plus a saved variant whenever it shows the information.
- One layout (L2) first; more layouts and `pick` (L3) only when the data's size changes the best structure; parts and keys (L4) when the order of appearance matters.

## Errors and stepping down

- `Invalid card method:` with one line per problem, each naming the path (`layouts.grid[1].each: ...`) and the fix.
- `card method: example in layout <name>: ...`: the example does not draw in that layout; fill the field it names.
- `Invalid fields for card method '<name>':` lists the fields the call missed (required `text*` fields, list limits).
- `card method: an object {name, data, layouts, pick?, example, description?} ...`: `card_method` / `card` was not an object of that shape.
- The method keeps failing: step down to the nearest built-in method with a saved variant.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Card examples batches and saved cards]]: verified examples (batches, saved cards, own method).
- [[Manual/Agent/Guides/Making cards]], [[Manual/Agent/Guides/Looks and saved templates]], [[Manual/Agent/Guides/Organising the Studio library]], [[Manual/Agent/Storyboard and Adjust guide]].
