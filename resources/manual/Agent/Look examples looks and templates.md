---
area: visuals
title: Look examples looks and templates
summary: "Verified make_graphic look examples to copy, L1 to L4: presets by name, style and theme on cards and charts, mixes of look parts (colour, layout, background, graphics, motion, camera, enter, finish), saved looks and a default look, and saved templates refilled by name."
aliases: [Look examples, Saved look examples, Look part examples, Saved template examples]
---
# Look examples looks and templates

Verified make_graphic look examples to copy, L1 to L4: presets by name, style and theme on cards and charts, mixes of look parts (colour, layout, background, graphics, motion, camera, enter, finish), saved looks and a default look, and saved templates refilled by name.

A look is the reusable style; title blocks take all of it, cards, charts and scenes its colours and fonts. Each section is one request as a ladder: L1 (a preset or saved name), L2 (a mix: one part changed from a `base`), L3 (`save_look` so the name works everywhere) and L4 (a saved template with slots). Every call is whole, was rendered through `make_graphic` and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Look examples looks and templates#<Section>`. Titles: [[Manual/Agent/Title examples blocks and series]]. The guide: [[Manual/Agent/Guides/Looks and saved templates]]; every part and param: `make_graphic` `about=parts`.

## Presets

The same episode title in two of the six presets, and a card in a preset.

**L1** Shows: `look: "glitch"` on a title card: its colours, type, motion and finish together.
Gotcha: the presets are minimal, kinetic, cinematic, glitch, editorial, grunge; any other name must be a saved look, or it is an error with the nearest name.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": "glitch"}
```

**L1** Shows: `look: "grunge"` on the same title.
Gotcha: comparing looks? Make one call each and show both; do not mix two presets in one call.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": "grunge"}
```

**L1** Shows: a preset on a card: the card takes the look's colours and fonts (paper colours and a red rule here).
Gotcha: motion, layout and finish of a look are for title blocks; a card takes only its colours and fonts (`style` stays a card word: classic, minimal, outline, bold, ocean, ember).

```json make_graphic still
{"template": "figures", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k"}, {"label": "Signups", "value": "380"}], "look": "editorial"}
```

## Style and theme

A chart in the ocean style on a light page.

**L1** Shows: `style` (classic, minimal, outline, bold, ocean, ember) and `theme` (dark, light) on a chart.
Gotcha: `style` and `theme` are words for cards, charts and diagrams; a title block takes `look` and `palette` instead.

```json make_graphic still
{"template": "bar", "fields": {"title": "Signups", "categories": ["Mon", "Tue", "Wed", "Thu"], "values": [12, 19, 15, 22]}, "style": "ocean", "theme": "light"}
```

**L1** Shows: `style: "outline"` with `theme: "dark"` on a callout card.
Gotcha: the theme default follows the app; set `theme` when the visual goes on a page of the other colour.

```json make_graphic still
{"template": "callout", "label": "Takeaway", "text": "Churn fell for the third month", "style": "outline", "theme": "dark"}
```

## Colour and layout parts

An episode title in the editorial look, recoloured and laid out differently.

**L2** Shows: a mix: `base` plus a `colour` part (`duotone` with two hues).
Gotcha: hues are degrees on the colour wheel (0 red, 120 green, 210 blue); the part builds the whole palette and replaces the base's own colours (editorial's paper), unless the mix also gives a `palette`.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": {"base": "editorial", "colour": {"kind": "duotone", "hue": 210, "hue2": 30}}}
```

**L2** Shows: the same with a `layout` part (`asymmetric` from column 2 of a 12-column grid, lower in the frame).
Gotcha: layout params are per kind (`about=parts`); `side` is a `split` param, on `asymmetric` it is an error listing that kind's params.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": {"base": "editorial", "colour": {"kind": "duotone", "hue": 210, "hue2": 30}, "layout": {"kind": "asymmetric", "column": 2, "y": "65%"}}}
```

## Background and graphics parts

A section bumper with a pattern behind it and a drawn frame.

**L2** Shows: a `background` part (`waves`, moving) under the minimal look.
Gotcha: a background part replaces the look's background; a `background` colour or picture on the call itself wins over the part.

```json make_graphic
{"recipe": "bumper", "number": "04", "title": "Methods", "look": {"base": "minimal", "background": {"kind": "waves", "count": 12, "amplitude": 40, "strength": 0.5, "speed": 1}}}
```

**L2** Shows: `graphics` (a list): `brackets` round the title and a `line_draw` circle behind it.
Gotcha: `graphics` is a list of parts; one object instead of a list is an error.

```json make_graphic
{"recipe": "bumper", "number": "04", "title": "Methods", "look": {"base": "minimal", "graphics": [{"kind": "brackets", "size": 60, "thickness": 4}, {"kind": "line_draw", "shape": "circle", "size": 0.7, "thickness": 3}]}}
```

## Motion, camera and entrance parts

A title whose words type in while the camera pushes in, entering with a colour block.

**L2** Shows: `motion` per role: the title `typewriter` per character, the subtitle `rise` per word with a `delay`.
Gotcha: `motion` is keyed by role (title, subtitle, kicker, item, number, logo, default), not a single effect.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": {"base": "minimal", "motion": {"title": {"effect": "typewriter", "unit": "char"}, "subtitle": {"effect": "rise", "unit": "word", "delay": 0.4}}}}
```

**L2** Shows: a `camera` part (`push_in`) and an `enter` part (`colour_block` from the left).
Gotcha: camera moves the whole block slowly over its length; keep `amount` small (0.05-0.15) or the title drifts off its safe area.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": {"base": "kinetic", "camera": {"kind": "push_in", "amount": 0.08}, "enter": {"kind": "colour_block", "direction": "left"}}}
```

## Finish part

The cinematic look with a warmer grade and grain.

**L2** Shows: `finish` (a list of effects from the effect catalogue) replacing the preset's own finish.
Gotcha: slots you give replace the base's; to keep the preset's finish and add one, list its effects too.

```json make_graphic
{"recipe": "title_card", "title": "Harbour at Night", "subtitle": "A short film", "look": {"base": "cinematic", "finish": [{"kind": "grade", "preset": "golden", "strength": 0.6}, {"kind": "grain", "strength": 0.06}, "vignette"]}}
```

## Saved looks

The user's house style, saved once and used everywhere.

**L3** Shows: `save_look` with a name, the parts (a mix), fonts and a description.
Gotcha: same name = a new version (history kept); the name cannot be a preset name.

```json draw_custom
{"save_look": {"name": "Harbour Night", "description": "Navy and amber duotone, editorial type, a little grain", "parts": {"base": "editorial", "colour": {"kind": "duotone", "hue": 215, "hue2": 40}, "finish": [{"kind": "grain", "strength": 0.05}]}, "font": "Figtree"}}
```

**L3** Shows: the saved name on a title block (the whole look) and, below, on a card (colours and fonts).
Gotcha: `look` names are case-insensitive, but spelling counts; `list_looks` shows them.

```json make_graphic
{"recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst", "look": "Harbour Night"}
```

**L3** Shows: the saved look on a figures card.
Gotcha: a look on a cutout sets only caption fonts (rigs and scenery keep their colours); the note says so.

```json make_graphic still
{"template": "figures", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k"}, {"label": "Signups", "value": "380"}], "look": "Harbour Night"}
```

**L3** Shows: a saved look tweaked for one call: `base` is the saved name, one slot changed.
Gotcha: the tweak is for this call only; save it under a name to keep it.

```json make_graphic
{"recipe": "bumper", "number": "05", "title": "Results", "look": {"base": "Harbour Night", "layout": {"kind": "giant", "corner": "bottom_right"}}}
```

**L3** Shows: `set_default_look`: every later call that names no look uses it (`look: "none"` skips it once; name `none` clears it).
Gotcha: a default look changes every visual the user makes after; ask before setting it.

```json find_visual
{"action": "set_default_look", "name": "Harbour Night"}
```

## Saved templates

A weekly numbers card refilled every Monday.

**L4** Shows: `save_template` on the render itself: the finished card with `slots` (the fields that change).
Gotcha: slots are leaf field paths; name deep ones (`{"name": "users", "path": "items.0.value"}`) so a refill reads plainly. A whole list (`items`) is not a slot; the result lists the paths it could use.

```json make_graphic still
{"template": "figures", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k"}, {"label": "Signups", "value": "380"}], "look": "Harbour Night", "save_template": {"name": "Weekly numbers", "slots": ["title", {"name": "users", "path": "items.0.value"}, {"name": "signups", "path": "items.1.value"}]}}
```

**L4** Shows: the template refilled by name with `saved` + `fields`; unset slots keep the saved values.
Gotcha: refill with `saved`, not `template`; `theme`, `look` and `format` still apply beside it.

```json make_graphic still
{"saved": "Weekly numbers", "fields": {"title": "Week 48", "users": "12.9k", "signups": "412"}}
```

**L4** Shows: `save_template` from a Gallery item made before (`image_id`), here the refilled card, and `list_templates`.
Gotcha: no `slots` = its text and pictures become the slots; name them when only some should change.

```json make_graphic
{"action": "save_template", "image_id": "<gallery_id>", "name": "Weekly numbers copy", "slots": ["title"]}
```
