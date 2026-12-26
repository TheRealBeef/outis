---
area: visuals
title: Making cards
summary: "Agent guide to cards in Outis: pick a card method from the data, choose a structural variant, make one card per row of a dataset, and save a card setup for reuse by name; calls to copy, by level."
aliases: [Cards guide, Card methods guide, Batch cards]
---
# Making cards

Agent guide to cards in Outis: pick a card method from the data, choose a structural variant, make one card per row of a dataset, and save a card setup for reuse by name; calls to copy, by level.

A card is a method of presenting information (one key figure, a figure set, a comparison, a ranking, steps, a timeline, a breakdown ...), not a fixed design. The method sets the structure; colours, fonts and plates come from `style`, `theme` or a look ([[Manual/Agent/Guides/Looks and saved templates]]). Field lists of every method: `make_graphic` `about=card`, one method: `about=<method>` (for example `about=figures`). Every call below runs as written.

## Procedure

1. Is it a card? One figure, a set of figures, a comparison, a ranking, steps, a timeline, a breakdown, a quote, a profile ... from data: a card. Charts and diagrams: [[Manual/Agent/Recipes and templates guide]]; maths: [[Manual/Agent/Guides/Manim route]].
2. L1: `template: "card"` and the data; the method and variant are picked from the data's keys and shape. Name the method when two fit.
3. Read the result: it names the method and the variant; check the alt text.
4. L2 only when the pick is wrong for the reader: `variant` (structure), params (`density`, `emphasis`, `order`, `per_row`, `flip`); `variant: "all"` lets the user choose.
5. Many cards from rows: `batch` (inline or a workspace file), `group_by` for one card per group.
6. L3: `animate`, `effects`, layout by hand (Adjust or a storyboard). L4: save the setup by name, or build a method of your own ([[Manual/Agent/Guides/Card methods of your own]]).
7. Every fix: `replace` with the card's image id. Looks (colours, fonts, plates): [[Manual/Agent/Guides/Looks and saved templates]].

## L1 data only

Start here. Give `template: "card"` and the data; the method is picked from the data keys (rules, never from your wording) and the variant from the data's shape. Fields may sit at the top level or in `fields`.

```json make_graphic expect=figures
{"template": "card", "title": "Q3 at a glance", "items": [{"label": "Users", "value": "12.4k", "delta": "+8%", "good": "up"}, {"label": "Churn", "value": "2.1%", "delta": "-0.4 pt", "good": "up"}, {"label": "Revenue", "value": "£81k", "delta": "+12%", "good": "up"}]}
```

![[Manual/Attachments/Agent/Guides/Making cards/figures-auto.webp]]
*Three figures with their changes (method and variant picked from the data).*

- `items` of `{label, value}` -> `figures`; `options` + `criteria` -> `compare`; `steps` -> `steps`; `events` -> `timeline`; `parts` -> `breakdown`; `quote` -> `quote`; `pros` / `cons` -> `tradeoff`; `name` + `role` -> `profile`. When two methods fit, name it: `template: "<method>"`.
- `good` is `up`, `down` or `neutral` (which direction is good), not true / false.
- The result names the method and variant used; check the alt text it returns, then answer with its Markdown.

Naming the method:

```json make_graphic expect=compare
{"template": "compare", "title": "Plans", "options": ["Free", "Pro", "Team"], "criteria": [{"label": "Seats", "values": ["1", "10", "50"]}, {"label": "Price", "values": ["£0", "£12", "£40"]}, {"label": "Support", "values": ["Forum", "Email", "Phone"]}]}
```

![[Manual/Attachments/Agent/Guides/Making cards/compare.webp]]
*compare: the plans as columns, the criteria as rows.*

## Methods, fields and variants

The method sets the structure; each variant is a structural layout of it (auto picks and limits: `about=<method>`).

| Method | Shows | Fields | Variants |
|---|---|---|---|
| `figure` | one key figure with its context | title, label, value, delta, delta_label, caption, trend [..], target, icon | stacked, split, banner, chart, meter |
| `figures` | a set of key figures | title, items [{label, value, delta, delta_label, good}] | tiles, strip, list, lead |
| `compare` | N options compared on the same criteria | title, options [..], criteria [{label, values}] | table, transposed, cards, versus |
| `ranking` | an ordered list: top N, leaderboard, priorities | title, items [{label, value, detail}], suffix | bars, list, podium |
| `steps` | a sequence of steps / a process | title, steps [{title, detail}] | row, column, chevrons, loop |
| `timeline` | dated events in order | title, events [{date, title, detail}] | axis, vertical, alternate |
| `breakdown` | parts of a whole | title, parts {<label>: value}, suffix | bar, donut, waffle, list |
| `trend` | a series over time with its headline and notes | title, label, values [..], x [..], delta, delta_label, notes [{at, text}] | headline, chart, side |
| `change` | before and after | title, before {label, value, items}, after {label, value, items}, change | columns, stacked, delta |
| `tradeoff` | pros and cons / a trade-off with an optional verdict | title, pros [..], cons [..], verdict | columns, ledger, verdict, stacked |
| `definition` | a term and its meaning, or a short glossary | title, term, kind, pronunciation, definition, examples [..], related [..] | entry, split, glossary |
| `quote` | a quote with attribution | quote, author, role | mark, centred, bar, profile |
| `callout` | one takeaway / key message | label, text, detail, icon | banner, icon, headline |
| `profile` | a person, team, product or place with key facts | name, role, about, facts {<label>: value}, tags [..] | card, side, badge |
| `matrix` | a 2x2: four quadrants, or items placed on two axes | title, x_label, y_label, x_low, x_high, y_low, y_high, quadrants [{title, items}] | quadrants, plot |
| `outline` | a hierarchy as an outline | title, root {label, children} | indent, columns |
| `relations` | one thing and how others relate to it | title, centre, links [{to, label}] | hub, list |
| `checklist` | an agenda or checklist | title, items [{text, done, owner}] | checks, agenda, columns |
| `digest` | a table boiled down: top rows, row cards or a summary | title, columns [..], rows [..], key | top, cards, summary |
| `cover` | a cover / title card | title, subtitle, kicker, author, date | left, centred, split |

## L2 variant and params

Escalate only when the auto pick is wrong for the reader. `variant` changes structure (layout, hierarchy, reading order), never colours.

```json make_graphic expect=ranking
{"template": "ranking", "variant": "podium", "title": "Top regions", "items": [{"label": "North", "value": 42}, {"label": "South", "value": 31}, {"label": "East", "value": 18}]}
```

![[Manual/Attachments/Agent/Guides/Making cards/ranking-podium.webp]]
*ranking, variant podium: first place in the middle, raised.*

- `variant: "all"` draws one contact sheet of every variant that fits the data (labelled); variants that cannot show the data are listed in the notes. Use it when the user wants to choose, then render the chosen one with `replace` set to the sheet's image id.

```json make_graphic expect=variants
{"template": "ranking", "variant": "all", "title": "Top regions", "items": [{"label": "North", "value": 42}, {"label": "South", "value": 31}, {"label": "East", "value": 18}]}
```

![[Manual/Attachments/Agent/Guides/Making cards/variants-all.webp]]
*variant all: one labelled sheet of every variant that fits the data.*

- Params: `density` compact | regular | airy (spacing only), `emphasis` (an item's label or 1-based number), `order` given | desc | asc, `per_row` (grid variants), `flip` (mirror side-by-side variants).
- Every method also takes `title`, `subtitle`, `kicker`, `note`, `width`, `height` (with `width`: exactly that size, content centred and shrunk to fit; without, the card is as tall as its content: give `1280` x `720` for a video or storyboard panel), `font`, `theme` (dark | light), `style` and `look`; list methods take `prefix` / `suffix` on values. Fields per method: `about=<method>`.

```json make_graphic expect=figures
{"template": "figures", "variant": "lead", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k"}, {"label": "Signups", "value": "380"}, {"label": "Trials", "value": "95"}], "emphasis": "Signups", "density": "compact"}
```

![[Manual/Attachments/Agent/Guides/Making cards/figures-lead.webp]]
*figures, variant lead: Signups emphasised on top, the rest below, compact.*

## Batch from data

One call makes one Gallery image per row (at most 24); the result lists every image id and Markdown line.

Rows inline:

```json make_graphic expect=Batch
{"template": "figure", "variant": "banner", "batch": [{"label": "Users", "value": "12.4k", "delta": "+8%"}, {"label": "Churn", "value": "2.1%", "delta": "-0.4 pt"}]}
```

![[Manual/Attachments/Agent/Guides/Making cards/batch-banner.webp]]
*The first card of the batch (one Gallery image per row).*

Rows from a workspace file (the server reads it; never copy numbers into the call). `template: "card"` picks the method from the first row's keys; columns that are not fields of the method become profile facts or are named in a note.

```json make_graphic expect=profile
{"template": "card", "batch": {"source": "people.csv"}}
```

![[Manual/Attachments/Agent/Guides/Making cards/batch-profile.webp]]
*A profile card per row of people.csv; extra columns become facts.*

One card per group: `group_by` folds the rows of each group into the method's list field, so name a list method (figures, ranking, steps, timeline, breakdown, relations, checklist, digest).

```json make_graphic expect=Growth
{"template": "figures", "batch": {"source": "kpis.csv"}, "group_by": "team"}
```

- `batch.source` is a workspace `.csv` or `.xlsx` (the server reads it); `group_by` on a single-figure method is refused with the list methods to use.

## L3 layout and motion

- `animate: "build"` (parts appear in order) works on every card; the output stays vector (SVG) when nothing in it is a picture.

```json make_graphic expect=SVG
{"template": "steps", "title": "How a release ships", "steps": [{"title": "Plan", "detail": "Pick the issues."}, {"title": "Build", "detail": "Code and review."}, {"title": "Ship", "detail": "Tag and deploy."}], "animate": "build"}
```

![[Manual/Attachments/Agent/Guides/Making cards/animate-build.webp]]
*animate build: the title, then the steps one by one, then the whole card. (Frame 0 of the file is the finished card, so a still viewer shows it; the build starts as it fades.)*

- Single-item methods (figure, quote, callout, definition, cover) build piece by piece: label, figure, change, caption, chart.
- `animate` is `build`, `highlight` or (ranking, trend) `grow`, or an object `{mode, step (s per step), duration (s, fits the steps), hold (s at the end), fps, loop, order steps | together, colour}`; the first frame is the finished card.
- `effects` (frame effects, `about=effects`) work on any card, still or animated; vector ones (glow, drop_shadow ...) keep the SVG.

```json make_graphic expect=SVG
{"template": "quote", "quote": "Small boats, big tides.", "author": "Mara Okafor", "role": "Harbour pilot", "effects": ["glow"]}
```

![[Manual/Attachments/Agent/Guides/Making cards/quote-glow.webp]]
*A quote card with a glow (vector effect, still SVG).*

- Layout by hand: Adjust on the card (the user moves, resizes or removes its parts on a one-panel storyboard); the card keeps its kind, data and look, with the layout stored beside its fields. Or seed a storyboard from the card (`manage_storyboard` action `seed` with `gallery_id`) and render with `make_graphic` `storyboard="<id>#<panel>"`. See [[Manual/Storyboard]].

## L4 saved cards

Save a method + variant + params + a map from your data's keys to the method's fields; then anyone (also a small model) uses it by name at L1.

```json make_graphic expect=Saved
{"action": "save_card", "card": {"name": "Price tile", "method": "figure", "variant": "banner", "unit": "£", "map": {"name": "label", "price": "value"}}}
```

```json make_graphic expect=Price
{"template": "Price tile", "batch": [{"name": "Trail Runner", "price": 129}, {"name": "City Walker", "price": 89}]}
```

![[Manual/Attachments/Agent/Guides/Making cards/saved-price-tile.webp]]
*The saved Price tile filled by name (first of the batch).*

- Same as `template: "card", method: "Price tile"`. Map targets may be dotted (`"price": "facts.Price (GBP)"` feeds a profile fact).
- A new structural variant: Adjust a card, then `save_card` with `card: {"name": ...}` and `image_id` of that card (its variant, params and layout are taken). Or give the layout yourself: part keys `#item-b<n>` (single-item cards, in reading order) or `#item-<n>` (list items), boxes `[x, y, w, h, rotation]` in the `frame` size.

```json make_graphic expect=layout
{"action": "save_card", "card": {"name": "Hero right", "method": "figure", "variant": "stacked", "layout": {"frame": [800, 497], "parts": {"#item-b1": [540, 150, 160, 105, 0]}, "drop": ["#item-b3"]}}}
```

```json make_graphic expect=Hero right
{"template": "figure", "variant": "Hero right", "label": "Crossings", "value": "42", "caption": "Today."}
```

- A saved card works as `template: "<name>"`, `template: "card", method: "<name>"` or `variant: "<name>"` on its method; `variant: "all"` shows your saved cards of that method after the built-in variants.
- `list_cards`, `show_card`, `delete_card` (to the Trash), `restore_card` take `name`. Saved cards show in Studio > Create as variants and in the Studio library ([[Manual/Agent/Guides/Organising the Studio library]]).

```json find_visual expect=Price
{"action": "list", "kind": "card"}
```

No method fits the information at all: build one (own data shape + layouts): [[Manual/Agent/Guides/Card methods of your own]].


## When to escalate

- L1 -> L2 when the picked method or variant shows the data in the wrong structure for the reader (not for colours: those are looks).
- L2 -> batch when the same card repeats per row; batch -> L3 when parts must move or appear in order.
- L3 -> L4 when the same setup will be used again (save it), or no method shows the information (build one).

## Errors and stepping down

- `Invalid fields for template '<method>'` lists the expected fields with their limits (for example `items: at least 2 items`): fix that field only and call again.
- `card: no method fits these fields. Name one with method=..., ...` lists every method with what it shows: rename your keys to a method's fields or name the method.
- A variant that cannot show the data says what it needs; drop `variant` to get the auto pick.
- `group_by: <method> has no list to fold rows into; use one of ...`: name a list method; `group_by: 'team' missing in a row (keys: ...)`: the column name is wrong.
- `batch: no rows`; `batch: 30 cards; at most 24 per call (split the rows ...)`: split into calls.
- Fixing a card you made: `replace` with its image id (same Gallery item, no duplicate).

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Card examples figures and comparisons]], [[Manual/Agent/Card examples lists and words]]: verified examples.
- [[Manual/Agent/Guides/Card methods of your own]], [[Manual/Agent/Guides/Looks and saved templates]], [[Manual/Agent/Guides/Organising the Studio library]], [[Manual/Agent/Recipes and templates guide]], [[Manual/Storyboard]].
