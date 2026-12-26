---
area: visuals
title: Title examples blocks and series
summary: "Verified make_graphic title examples to copy, L1 to L4: title_card, lower_third, end_card and bumper by name, then look, palette, logo, background and timing, then a transparent layer over a video, a fixed block, and a series from one saved template."
aliases: [Title card examples, Lower third examples, End card examples, Bumper examples]
---
# Title examples blocks and series

Verified make_graphic title examples to copy, L1 to L4: title_card, lower_third, end_card and bumper by name, then look, palette, logo, background and timing, then a transparent layer over a video, a fixed block, and a series from one saved template.

Blocks are the titling recipes: one call each, never hand-built in a scene. Each section is one request as a ladder: L1 (the block by name and its words), then one part raised to L2 (look, palette, logo, timing), L3 (a layer in a video) and L4 (a saved template for a series). Every call is whole, was rendered through `make_graphic` (or `edit_video`) and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. `<gallery_id>` is the item the call before made. Read one section: `find_wiki` action `read`, target `Manual/Agent/Title examples blocks and series#<Section>`. Looks in depth: [[Manual/Agent/Look examples looks and templates]]. The guide: [[Manual/Agent/Guides/Title cards and blocks]].

## Title card

The opening title of a short explainer.

**L1** Shows: `recipe: "title_card"` with `title`, `subtitle`, `kicker`: 5 s at 1920x1080 with an in and an out, as an animated SVG at full size (no draft round).
Gotcha: `title` is required on every block; there is no `heading` or `name` key.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "kicker": "Outis explains"}
```

**L2** Shows: a preset `look` (`cinematic`), one `palette` colour changed, `hold` (s before the out) and `align: "left"`.
Gotcha: `palette` keys are bg, text, muted, accent, accent2, plate, plate_text, plate_muted; a colour name that is not one of them is an error.

```json make_graphic
{"recipe": "title_card", "title": "Harbour at Night", "subtitle": "A short film", "look": "cinematic", "palette": {"accent": "#e0b040"}, "hold": 2.5, "align": "left"}
```

**L3** Shows: a look mix: `base` preset plus one changed part (`layout` split, `motion` per word), the rest from the preset.
Gotcha: change one slot at a time from a `base`; a mix that names every slot fights itself and is hard to fix.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": {"base": "editorial", "layout": {"kind": "split", "side": "right"}, "motion": {"title": {"effect": "wipe_up", "unit": "word"}}}}
```

## Lower third

A name strap for an interview.

**L1** Shows: `recipe: "lower_third"`: `title` is the name, `subtitle` the role; transparent by default (a layer for footage).
Gotcha: a lower third has no background on purpose; a viewer shows it on grey or checks, not black.

```json make_graphic
{"recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst, Platform team"}
```

**L2** Shows: `side: "right"`, the `editorial` look and a longer `hold` for a slow reader.
Gotcha: `side` is a lower_third key; on a title_card it is an error saying which block takes it.

```json make_graphic
{"recipe": "lower_third", "title": "Alan Turing", "subtitle": "Engineer, Research", "side": "right", "look": "editorial", "hold": 4}
```

## End card

The outro with what to watch next and the credits.

**L1** Shows: `next` (the call to action, larger), `items` (links, handles) and `credits` (small), up to 5 lines.
Gotcha: `next`, `items` and `credits` are end_card keys; on another block they are errors.

```json make_graphic
{"recipe": "end_card", "title": "Thanks for watching", "next": "Next: part 2", "items": ["outis.example", "@outis"], "credits": ["Music: CC0 library", "Voice: Ada"]}
```

**L2** Shows: `items` as `{text, kind}` (next, link, credit) to group them yourself, and a `kinetic` look.
Gotcha: `kind` is one of next, link, credit; `cta` or `button` is an error.

```json make_graphic
{"recipe": "end_card", "title": "Thanks for watching", "look": "kinetic", "items": [{"text": "Part 2: The harbour at dawn", "kind": "next"}, {"text": "outis.example/harbour", "kind": "link"}, {"text": "Music: CC0 library", "kind": "credit"}]}
```

## Bumper

A chapter card between sections.

**L1** Shows: `recipe: "bumper"` with `number` and `title`: 3 s.
Gotcha: `number` is text (`"02"`, `"Part 2"`), shown as written.

```json make_graphic
{"recipe": "bumper", "number": "02", "title": "Results"}
```

**L2** Shows: a look mix on a bumper: `kinetic` base, the `giant` layout in a corner, a `slam` per word.
Gotcha: layout `corner` takes `top_left`, `top_right`, `bottom_left`, `bottom_right`; any other word is an error listing them.

```json make_graphic
{"recipe": "bumper", "number": "03", "title": "What changed", "look": {"base": "kinetic", "layout": {"kind": "giant", "corner": "bottom_left"}, "motion": {"title": {"effect": "slam", "unit": "word"}}}}
```

## Logo and background

A branded title: first a logo, then the title card with it over a soft background.

**L1** Shows: a simple logo drawn as a scene (any Gallery picture or wiki file works as a logo).
Gotcha: a logo is a picture reference, not text; give the Gallery id the call returned.

```json draw_custom still
{"scene": {"width": 400, "height": 400, "background": "none", "alt": "A round teal badge with a white wave line", "elements": [{"type": "circle", "x": 200, "y": 200, "r": 180, "anchor": "centre", "fill": "#2a9d8f"}, {"type": "path", "d": "M 80 220 Q 140 150 200 220 T 320 220", "stroke": "#ffffff", "stroke_width": 22}]}}
```

**L2** Shows: `logo` (the Gallery id), `logo_shape: "circle"` and a `background` colour on a title card.
Gotcha: a logo is a picture, so the block comes back as a raster draft (the result says so); call the final as its `Draft render` line says. `logo_shape: "circle"` crops the logo to a circle.

```json make_graphic
{"recipe": "title_card", "title": "Harbour Lab", "subtitle": "Field notes", "logo": "<gallery_id>", "logo_shape": "circle", "background": "#14323a"}
```

## Timing and checks

The same title held longer for a slow open, with no exit, and the design checks.

**L2** Shows: `duration` (whole length), `hold` and `out: false` (stays on at the end), `fps` 25 for a PAL edit.
Gotcha: with `out: false` the last frame is the full title; use it when the next clip cuts in over it, not for a stand-alone clip.

```json make_graphic
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "duration": 7, "hold": 4, "out": false, "fps": 25}
```

**L2** Shows: a long title kept whole on up to four lines at its size (`checks: {"fit": "wrap"}`) and a low-contrast `palette` the check would raise, kept as asked with `"contrast": false`.
Gotcha: the checks are on by default and say what they changed; switch one off only when the user wants the exact values.

```json make_graphic
{"recipe": "title_card", "title": "A very long title about harbour tides and the boats that ride them", "palette": {"bg": "#2b2b2b", "text": "#5a5a5a"}, "checks": {"fit": "wrap", "contrast": false}}
```

## Over a video

A title and a name strap laid over a sunrise in a video.

**L3** Shows: `transparent: true` makes a title_card a layer with no background; it sits in a low band, clear of the action.
Gotcha: render transparent blocks for footage; a block with a background covers the picture under it.

```json make_graphic
{"recipe": "title_card", "title": "Chapter one", "transparent": true, "look": "minimal"}
```

**L3** Shows: blocks inline in an `edit_video` edit list: an animation track of titles above the picture track (here a scene), each clip `{visual: {...make_graphic args}, start, duration}`.
Gotcha: clip fields are flat (`{"visual": {...}, "start": 4}`), not wrapped in `{"animation": ...}`; later tracks draw on top.

```json edit_video
{"action": "save", "video": "titled", "spec": {"title": "Titled", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "name": "Picture", "clips": [{"visual": {"tool": "draw_custom", "scene": {"duration": 8, "elements": [{"type": "gradient", "x": 0, "y": 0, "w": "full", "h": "full", "stops": ["#1d2b53", "#ff9e4a"]}, {"type": "circle", "x": "60%", "y": "70%", "r": 120, "anchor": "centre", "fill": "#ffd27a", "animate": {"y": [[0, 760], [8, 640]]}}]}}, "duration": 8}]}, {"kind": "animation", "name": "Titles", "clips": [{"visual": {"tool": "make_graphic", "recipe": "title_card", "title": "Chapter one", "transparent": true}, "start": 0.5}, {"visual": {"tool": "make_graphic", "recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst"}, "start": 4, "duration": 3.5}]}]}}
```

## A series from one template

Every guest of a podcast gets the same strap.

**L4** Shows: `save_template` on the first strap with the `slots` that change per episode.
Gotcha: slots are field names (or paths) of the call; everything else is frozen into the template.

```json make_graphic
{"recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst", "look": "editorial", "side": "right", "save_template": {"name": "Guest strap", "slots": ["title", "subtitle"]}}
```

**L1** Shows: the series refilled by name: `saved` + `fields` with only the slots (a small model can do this).
Gotcha: a field that is not a slot is kept from the template; to change it, save a new version or use the recipe.

```json make_graphic
{"saved": "Guest strap", "fields": {"title": "Alan Turing", "subtitle": "Engineer"}}
```

**L2** Shows: fixing a block you made: its spec file (result line `Spec file:`, the whole spec) edited, then `from_workspace` + `replace` with its Gallery id.
Gotcha: a replace renders exactly the file (nothing kept from before); another recipe in a replace is refused, drop `replace` for a new item.

```json file=strap.spec.json
{"recipe": "lower_third", "fields": {"title": "Alan Turing", "subtitle": "Engineer, Bletchley"}}
```

```json make_graphic
{"from_workspace": "strap.spec.json", "replace": "<gallery_id>"}
```
