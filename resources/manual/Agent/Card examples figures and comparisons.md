---
area: visuals
title: Card examples figures and comparisons
summary: "Verified make_graphic card examples to copy, one method each, L1 then L2: figure, figures, trend, ranking, compare, change, tradeoff, matrix, breakdown, digest; data only first, then the variant and params."
aliases: [Card examples, Figure card examples, Comparison card examples]
---
# Card examples figures and comparisons

Verified make_graphic card examples to copy, one method each, L1 then L2: figure, figures, trend, ranking, compare, change, tradeoff, matrix, breakdown, digest; data only first, then the variant and params.

A card is a way of presenting information; the method sets the structure, `style`, `theme` or a look set the colours. Each section is one request: L1 gives `template: "card"` (or the method) and the data, and the method and variant are picked from the data's keys and shape; L2 changes the structure with `variant` and params (`density`, `emphasis`, `order`, `per_row`, `flip`). Every call is whole, was rendered through `make_graphic` and looked at; a test runs them all. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Card examples figures and comparisons#<Section>`. More: [[Manual/Agent/Card examples lists and words]], [[Manual/Agent/Card examples batches and saved cards]]. The guide: [[Manual/Agent/Guides/Making cards]]; every field: `make_graphic` `about=<method>`.

## Figure

One key number with its context: monthly active users.

**L1** Shows: `template: "card"` with `label`, `value`, `delta`, `caption`: picked as `figure`, the variant from the data (a `trend` list adds a chart).
Gotcha: `value` is the shown text (`"12.4k"`), so format it yourself; the card does not round or abbreviate.

```json make_graphic still
{"template": "card", "label": "Monthly active users", "value": "12.4k", "delta": "+8%", "delta_label": "vs October", "caption": "Highest since launch.", "trend": [8.1, 8.9, 9.4, 10.2, 11.5, 12.4]}
```

**L2** Shows: `variant: "meter"` with a `target`: the figure as progress towards a goal.
Gotcha: `meter` needs a number it can place (`value` parsable and a `target`); with text it says what it needs, drop `variant` to get the auto pick.

```json make_graphic still
{"template": "figure", "variant": "meter", "label": "Monthly active users", "value": "12400", "target": 15000, "caption": "Goal for Q4: 15k."}
```

## Figures

The week's headline numbers side by side.

**L1** Shows: `items` of `{label, value, delta, good}`: picked as `figures`; `good: "down"` colours a fall in churn as good news.
Gotcha: `good` is the direction that is good (`up`, `down`, `neutral`), not true / false.

```json make_graphic still
{"template": "card", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k", "delta": "+8%", "good": "up"}, {"label": "Churn", "value": "2.1%", "delta": "-0.4 pt", "good": "down"}, {"label": "Revenue", "value": "£81k", "delta": "+12%", "good": "up"}]}
```

**L2** Shows: `variant: "lead"` with `emphasis` (one item large on top) and `density: "compact"`.
Gotcha: `emphasis` names an item by its label or 1-based number; a label that does not match is an error listing the labels.

```json make_graphic still
{"template": "figures", "variant": "lead", "title": "Week 47", "emphasis": "Revenue", "density": "compact", "items": [{"label": "Users", "value": "12.4k", "delta": "+8%"}, {"label": "Churn", "value": "2.1%", "delta": "-0.4 pt", "good": "down"}, {"label": "Revenue", "value": "£81k", "delta": "+12%"}]}
```

## Trend

A series over time with its headline and a note on the dip.

**L1** Shows: `values` with `x` labels and a `delta`; `notes [{at, text}]` pins a remark to a point.
Gotcha: `at` is the x label (or 0-based index) of the point, not a value.

```json make_graphic still
{"template": "trend", "title": "Signups", "label": "Weekly signups", "values": [310, 340, 290, 380, 420, 465], "x": ["W42", "W43", "W44", "W45", "W46", "W47"], "delta": "+50%", "delta_label": "in six weeks", "notes": [{"at": "W44", "text": "outage"}]}
```

**L2** Shows: `variant: "side"` (headline left, chart right) for a wide slot.
Gotcha: with `width` and `height` the card is drawn at exactly that size and the content shrinks to fit; leave them out for a card as tall as its content.

```json make_graphic still
{"template": "trend", "variant": "side", "title": "Signups", "label": "Weekly signups", "values": [310, 340, 290, 380, 420, 465], "x": ["W42", "W43", "W44", "W45", "W46", "W47"], "delta": "+50%", "width": 1280, "height": 720}
```

## Ranking

Top regions by sales.

**L1** Shows: `items` with numeric `value`s and a `detail`: auto picked as bars, largest first (West moves above East).
Gotcha: a ranking sorts by value; to keep your own order (priorities, not scores) set `order: "given"`.

```json make_graphic still
{"template": "ranking", "title": "Top regions", "suffix": "k", "items": [{"label": "North", "value": 42, "detail": "+6 on Q2"}, {"label": "South", "value": 31}, {"label": "East", "value": 18}, {"label": "West", "value": 27}]}
```

**L2** Shows: `variant: "podium"`: the top three on steps, first in the middle, the rest listed under.
Gotcha: a podium shows three; more items are listed under it, so cut to the top three if only the winners matter.

```json make_graphic still
{"template": "ranking", "variant": "podium", "title": "Top regions", "suffix": "k", "items": [{"label": "North", "value": 42}, {"label": "South", "value": 31}, {"label": "East", "value": 18}, {"label": "West", "value": 27}]}
```

## Compare

Three plans compared on the same criteria.

**L1** Shows: `options` and `criteria [{label, values}]`: picked as `compare`, options as columns.
Gotcha: every criterion needs one value per option, in the options' order.

```json make_graphic still
{"template": "card", "title": "Plans", "options": ["Free", "Pro", "Team"], "criteria": [{"label": "Seats", "values": ["1", "10", "50"]}, {"label": "Price", "values": ["£0", "£12", "£40"]}, {"label": "Support", "values": ["Forum", "Email", "Phone"]}]}
```

**L2** Shows: `variant: "versus"` for two options head to head, with `emphasis` on the recommended one.
Gotcha: `versus` takes exactly two options; with three it says so and lists the variants that fit.

```json make_graphic still
{"template": "compare", "variant": "versus", "title": "Pro or Team?", "emphasis": "Team", "options": ["Pro", "Team"], "criteria": [{"label": "Seats", "values": ["10", "50"]}, {"label": "Price", "values": ["£12", "£40"]}, {"label": "Support", "values": ["Email", "Phone"]}]}
```

## Change

Before and after a migration, as numbers.

**L1** Shows: `before` and `after` as `{label, value, items}` with a `change` line.
Gotcha: this is the card; the moving version (after builds in) is the `before_after` recipe.

```json make_graphic still
{"template": "change", "title": "Moving to the new cache", "before": {"label": "Before", "value": "12 s", "items": ["3 servers", "no cache"]}, "after": {"label": "After", "value": "2 s", "items": ["1 server", "edge cache"]}, "change": "6x faster page loads"}
```

**L2** Shows: `variant: "delta"`: the change itself is the headline, the two sides small under it.
Gotcha: `delta` leads with `change`; without a `change` line there is nothing to lead with, so write one.

```json make_graphic still
{"template": "change", "variant": "delta", "title": "Moving to the new cache", "before": {"label": "Before", "value": "12 s"}, "after": {"label": "After", "value": "2 s"}, "change": "6x faster"}
```

## Tradeoff

Pros and cons of moving to a monorepo, with a verdict.

**L1** Shows: `pros` and `cons` lists: picked as `tradeoff`; `verdict` adds a conclusion line.
Gotcha: pros and cons are short phrases; a sentence per line overflows the column.

```json make_graphic still
{"template": "card", "title": "Monorepo?", "pros": ["One version of every library", "Atomic changes across apps", "Shared CI"], "cons": ["Slower clones", "Needs build caching"], "verdict": "Yes, with remote caching"}
```

**L2** Shows: `variant: "ledger"` (a two-column ledger with counts) and `density: "airy"`.
Gotcha: `density` only changes spacing, never font sizes or the content.

```json make_graphic still
{"template": "tradeoff", "variant": "ledger", "density": "airy", "title": "Monorepo?", "pros": ["One version of every library", "Atomic changes across apps", "Shared CI"], "cons": ["Slower clones", "Needs build caching"], "verdict": "Yes, with remote caching"}
```

## Matrix

Feature requests on an effort / impact 2x2.

**L1** Shows: `quadrants [{title, items}]` with axis labels: four boxes.
Gotcha: quadrants go top-left, top-right, bottom-left, bottom-right; put "high impact, low effort" where your axes say it is.

```json make_graphic still
{"template": "matrix", "title": "What to build next", "x_label": "Effort", "y_label": "Impact", "x_low": "low", "x_high": "high", "y_low": "low", "y_high": "high", "quadrants": [{"title": "Quick wins", "items": ["Dark mode", "CSV export"]}, {"title": "Big bets", "items": ["Offline sync"]}, {"title": "Fill-ins", "items": ["Emoji picker"]}, {"title": "Avoid", "items": ["Custom fonts"]}]}
```

**L2** Shows: `variant: "plot"` with `items [{label, x, y}]`: each request placed by its own effort and impact scores.
Gotcha: `plot` needs `items` with numbers (any scale); `quadrants` alone cannot be plotted, the error says so.

```json make_graphic still
{"template": "matrix", "variant": "plot", "title": "What to build next", "x_label": "Effort", "y_label": "Impact", "x_low": "low", "x_high": "high", "y_low": "low", "y_high": "high", "items": [{"label": "Dark mode", "x": 2, "y": 8}, {"label": "CSV export", "x": 3, "y": 6}, {"label": "Offline sync", "x": 9, "y": 9}, {"label": "Emoji picker", "x": 2, "y": 2}, {"label": "Custom fonts", "x": 8, "y": 3}]}
```

## Breakdown

Where the time in a sprint went.

**L1** Shows: `parts {label: value}` with a `suffix`: picked as `breakdown` (a split bar by default).
Gotcha: parts are shares of one whole; numbers that do not add up are shown as given, so give the real split.

```json make_graphic still
{"template": "card", "title": "Sprint 23, hours", "parts": {"Features": 92, "Bugs": 41, "Meetings": 28, "Reviews": 19}, "suffix": " h"}
```

**L2** Shows: `variant: "waffle"` (a 10x10 grid of squares) for shares people can count.
Gotcha: a waffle rounds each part to whole squares (percent of the total), so tiny parts can show as 0.

```json make_graphic still
{"template": "breakdown", "variant": "waffle", "title": "Sprint 23, hours", "parts": {"Features": 92, "Bugs": 41, "Meetings": 28, "Reviews": 19}, "suffix": " h"}
```

## Digest

A table boiled down to what matters: the top rows.

**L1** Shows: `columns`, `rows` and a `key` column: the top rows by that key as a short list.
Gotcha: `key` is the column to rank by; without it the rows keep their order.

```json make_graphic still
{"template": "digest", "title": "Slowest endpoints", "columns": ["Endpoint", "p95 ms", "Calls"], "rows": [["/search", 920, 12000], ["/login", 340, 8000], ["/feed", 610, 54000], ["/upload", 1480, 900], ["/profile", 210, 6000]], "key": "p95 ms"}
```

**L2** Shows: `variant: "cards"`: each top row as a small card, three per row (`per_row`).
Gotcha: digest shows a few rows by design; the whole table is the `table` template.

```json make_graphic still
{"template": "digest", "variant": "cards", "per_row": 3, "title": "Slowest endpoints", "columns": ["Endpoint", "p95 ms", "Calls"], "rows": [["/search", 920, 12000], ["/login", 340, 8000], ["/feed", 610, 54000], ["/upload", 1480, 900], ["/profile", 210, 6000]], "key": "p95 ms"}
```
