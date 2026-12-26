---
area: visuals
title: Title cards and blocks
summary: "Agent guide to title cards, name straps, end cards and section bumpers in Outis by level: L1 one recipe call by name, L2 look, palette, logo and timing, L3 layers and inline clips in a video, L4 saved templates for a series; text clips versus blocks, the user's Adjust, the exact errors; calls to copy."
aliases: [Titles guide, Blocks guide, Title card guide, Lower third guide, End card guide, Bumper guide]
---
# Title cards and blocks

Agent guide to title cards, name straps, end cards and section bumpers in Outis by level: L1 one recipe call by name, L2 look, palette, logo and timing, L3 layers and inline clips in a video, L4 saved templates for a series; text clips versus blocks, the user's Adjust, the exact errors; calls to copy.

Blocks are the video titling recipes of `make_graphic`: `title_card` (intro), `lower_third` (name strap, transparent), `end_card` (outro), `bumper` (section number + title). Each is one call; never hand-build title motion in a scene. Fields of one: `about=title_card` (or the block's name); look parts: `about=parts`. Every call below runs as written.

## Procedure

1. Always start at L1: the block by name with its words (`title`, plus `subtitle`, `kicker`, `number`, `next` / `items` / `credits` where it has them).
2. Escalate only what the user asks for: a look, colours, logo or timing (L2); sitting over footage (L3); the same design for every episode (L4).
3. In a video, put it on its own track above the picture (L3) or inline as an animation clip.
4. Fixing one you made: edit its spec file (result line `Spec file:`, the whole spec), then `from_workspace=<file>` with `replace=<its Gallery id>`; after the user's Adjust (written into that file too), continue from the note ([[Manual/Agent/Storyboard and Adjust guide#After the user adjusts]]).

## Blocks or text clips

- A edit_video `text` clip (`style` title|lower_third|caption) is plain words drawn by the app: fast, no motion beyond fades. Use it for captions and quick labels.
- A block is a designed, animated card (look, layout, in and out motion). Use it for intros, name straps, outros and chapter cards.
- Names read for blocks: intro / opener / title = title_card; strap / name_strap / chyron = lower_third; outro / end_screen / credits = end_card; section / chapter / interstitial = bumper.

## L1 one call by name

```json make_graphic expect=title_card
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "kicker": "Outis explains"}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/title-card.webp]]
*title_card at its hold: kicker, title, rule, subtitle.*

```json make_graphic expect=Name+strap
{"recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst"}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/lower-third.webp]]
*lower_third at its hold, bottom left (transparent; grey here).*

```json make_graphic expect=End+card
{"recipe": "end_card", "title": "Thanks for watching", "next": "Next: part 2", "items": ["outis.example", "@outis"], "credits": ["Music: CC0 library"]}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/end-card.webp]]
*end_card: title, next, links and credits.*

```json make_graphic expect=bumper
{"recipe": "bumper", "number": "02", "title": "Results"}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/bumper.webp]]
*bumper: the number above the title.*

- Defaults: 1920x1080, 30 fps; title_card 5 s, lower_third 5.5 s (transparent), end_card 6 s, bumper 3 s, each with its in and out.
- All shapes and text, so the output is an animated SVG at full size: no draft / final round needed (the result says so).
- Fields: `title` (required; the name on a lower_third), `subtitle` (role / tagline), `kicker` (small line above), `number` (bumper), `side` left|right (lower_third), `next`, `items` (strings or `{text, kind next|link|credit}`) and `credits` (end_card, up to 5 lines).

## L2 look, palette, logo, timing

- `look`: a preset (minimal, kinetic, cinematic, glitch, editorial, grunge), the user's saved look by name, or a mix ([[Manual/Agent/Guides/Looks and saved templates]]).
- `palette`: `theme` (app colours), a dict (bg, text, muted, accent, accent2, plate, plate_text, plate_muted) or a list `[bg, text, accent, accent2]`.
- `logo` (Gallery id or wiki path), `logo_shape` auto | circle; `background` colour, picture or `{"generate": "prompt"}` (image model, in a chat turn only); `hold` (seconds before the out), `out: false` (no out animation), `width` / `height`, `duration`, `fps`, `font` mono|sans.

```json make_graphic expect=cinematic
{"recipe": "title_card", "title": "Harbour at Night", "subtitle": "A short film", "look": "cinematic", "palette": {"accent": "#e0b040"}, "hold": 2}
```

```json make_graphic expect=own+look
{"recipe": "bumper", "number": "03", "title": "What changed", "look": {"base": "kinetic", "layout": {"kind": "giant", "corner": "bottom_left"}, "motion": {"title": {"effect": "slam", "unit": "word"}}}}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/own-look.webp]]
*A kinetic mix: the colour-band wipe in, then the giant layout held in the bottom left.*

- Effects (grain, glow, glitch ...) are look `finish` parts or `effects`; with effects a draft renders as a quick WebP; when every effect maps to SVG the draft line says to render the final WITHOUT replace (SVG) and trash the draft ([[Manual/Agent/Guides/Choosing the output format#L3 drafts and finals]]).
- Design checks (contrast, safe area, minimum hold, fit) are on: `checks: "off"` or `{"contrast": false}` only when the user wants the exact values.

## L3 layers for a video

- `transparent: true` makes any block a layer with no background (lower_third is transparent already); a transparent title_card sits in a low band, clear of the action. In `edit_video` put it on a track above the footage (tracks are layers: later tracks draw on top).
- Inline in the edit list, an animation clip takes the same arguments under `visual`: `{"visual": {"recipe": "lower_third", "title": "Ada Lovelace"}, "start": 2}` (flat clip fields, no wrapper). Gallery items you made go in as `src: "gallery:<id>"`. Steps: [[Manual/Agent/Guides/Editing videos]].
- Over the picture, an inline title_card without `duration` holds about 2.9 s (at most 60 % of the picture under it) and fades; the save says `Title card c2 holds ... over the picture (set duration to change)`. Narration captions move out of its way.

```json make_graphic expect=title_card
{"recipe": "title_card", "title": "Chapter one", "transparent": true, "look": "minimal"}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/transparent-title.webp]]
*A transparent title_card sits in a low band, clear of the action (grey here).*

```json edit_video expect=holds
{"action": "save", "video": "titled", "spec": {"title": "Titled", "preset": "yt_1080p30", "tracks": [{"kind": "image", "clips": [{"src": "gallery:<id>", "duration": 8}]}, {"kind": "animation", "name": "Titles", "clips": [{"visual": {"tool": "make_graphic", "recipe": "title_card", "title": "Chapter one", "transparent": true}, "start": 0.5}, {"visual": {"tool": "make_graphic", "recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst"}, "start": 4, "duration": 3.5}]}]}}
```

## L4 a series from one template

Make the first block of a series, save it as a template with slots, then refill it per episode (small models only fill slots).

```json make_graphic expect=Saved+template
{"recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst", "look": "editorial", "save_template": {"name": "Guest strap", "slots": ["title", "subtitle"]}}
```

```json make_graphic expect=Alan+Turing
{"saved": "Guest strap", "fields": {"title": "Alan Turing", "subtitle": "Engineer"}}
```

![[Manual/Attachments/Agent/Guides/Title cards and blocks/template-refill.webp]]
*The Guest strap template refilled: Alan Turing, Engineer.*

The same works from a card the user adjusted: `action=save_template` with `image_id`, `name` and `slots` keeps its layout for every refill.

## When to escalate

- L1 to L2: the user names a style, colours, a logo, or the hold is too short or long.
- L2 to L3: the block must sit over footage or appear at a moment in the video.
- L3 to L4: the same design repeats (episodes, guests, chapters).
- A look mix that fights you: step back to a preset and change one part at a time.

## Errors and stepping down

- `title: required: the main line (a name for lower_third)`: every block needs `title`.
- `side: left or right`; `items: kind 'cta': one of next, link, credit`.
- `number: unknown key; recipe title_card takes ...`: `number` is a `bumper` field, `next` / `items` / `credits` are `end_card` fields, `side` a `lower_third` field: put them on the right block.
- Text too long for the frame is shrunk or wrapped by the fit check (the result says which); give a shorter title or `checks: {"fit": "wrap"}`.
- In edit_video: `clip fields are flat: {"visual": {"tool": "draw_custom", ...its args}, "duration": 8}, not {"animation": {"visual": ...}}`.
- Fixing a block you made: edit its spec file, then `from_workspace` + `replace` with its image id (same Gallery item, links kept); a replace renders exactly what it is sent, nothing kept from before. Another recipe in a replace is refused (`replace re-renders the same visual: this item is a title_card, the call asks for a bumper ...`): drop `replace` for a new item.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Title examples blocks and series]]: verified example ladders.
- [[Manual/Agent/Guides/Looks and saved templates]]: presets, look mixes, saved looks and templates.
- [[Manual/Agent/Guides/Editing videos]]: tracks, layers, inline clips.
- [[Manual/Agent/Storyboard to video guide]]: titles in the storyboard-to-video chain.
- [[Manual/Agent/Storyboard and Adjust guide]]: the user's Adjust on a block card.
- [[Manual/Agent/Guides/Choosing the output format]]: SVG or WebP.
