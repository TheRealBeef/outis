---
area: visuals
title: Looks and saved templates
summary: "Agent guide to looks and saved templates in Outis: restyle any visual with a preset or the user's saved look, mix look parts, save a look, and save a visual as a template you refill by name; calls to copy, by level."
aliases: [Looks guide, Saved looks guide, Saved templates guide, Look parts guide]
---
# Looks and saved templates

Agent guide to looks and saved templates in Outis: restyle any visual with a preset or the user's saved look, mix look parts, save a look, and save a visual as a template you refill by name; calls to copy, by level.

A look is the reusable style (colours, fonts, plates, backgrounds, motion, finish); a saved template is a finished visual with named slots to refill. Both are per user, kept as wiki pages with history (`Templates/Looks/`, `Templates/Visuals/`), listed in the Studio library. Every part and param: `make_graphic` `about=parts`; saved looks and templates: `about=looks`. Every call below runs as written.

## Procedure

1. L1: a preset or a saved look by name (`look: "<name>"`), or `style` + `theme` on cards and charts. `list_looks` shows the saved ones.
2. L2: a mix: `look: {"base": "<preset or saved look>", <slot>: <part>, ...}` for this call only.
3. L3: `save_look={...}` (any make tool) so every later call (and smaller models) use the name; `default: true` for every call.
4. L4: `save_template` on a finished visual, then `saved: "<name>"` + `fields` refills it.
5. Read the notes: a part a visual cannot use is a note and the render goes on; a look name that is neither a preset nor saved, or a misspelt slot or param, is an error and nothing renders ([[#Errors and repairs]]).

## L1 by name

- Presets: `minimal`, `kinetic`, `cinematic`, `glitch`, `editorial`, `grunge` (title cards and blocks take the whole mix; cards, charts and scenes take its colours and fonts).
- A saved look by name works on any visual: `look: "<name>"` (on a cutout it sets the captions' fonts only, a note says so: rigs and scenery keep their colours; frame effects go in `effects`, art style in `style`). The user's default look applies when a call names none; `look: "none"` skips it.
- Cards and charts also take `style` (classic, minimal, outline, bold, ocean, ember) and `theme` (dark, light).

```json find_visual expect=looks
{"action": "list", "kind": "look"}
```

```json make_graphic expect=editorial
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": "editorial"}
```

![[Manual/Attachments/Agent/Guides/Looks and saved templates/editorial.webp]]
*look editorial on a title card: serif subtitle, rules, paper colours.*

```json make_graphic expect=ocean
{"template": "callout", "label": "Takeaway", "text": "Churn fell for the third month", "style": "ocean", "theme": "light"}
```

![[Manual/Attachments/Agent/Guides/Looks and saved templates/ocean-light.webp]]
*style ocean, theme light on a callout card.*

## L2 a mix of parts

A mix starts from a preset (`base`) and swaps slots; each slot is a part `{kind, ...params}`; params left out take defaults; colours are palette keys (bg, text, muted, accent, accent2, plate ...), theme tokens or `#rrggbb`. Slots: colour, layout, background, image, graphics, motion (per role), camera, enter, exit, finish, strap, type, treatment, timing, checks.

```json make_graphic expect=own+look
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": {"base": "editorial", "colour": {"kind": "duotone", "hue": 210, "hue2": 30}, "layout": {"kind": "split", "side": "right"}, "motion": {"title": {"effect": "wipe_up", "unit": "word"}}}}
```

![[Manual/Attachments/Agent/Guides/Looks and saved templates/own-mix.webp]]
*An own mix: editorial base, split layout (the band on the right), duotone blue and orange (hue 210 / 30).*

- Slot list: `base` (preset or saved name), `seed` (random choices), `colour`, `layout`, `background`, `image` (list), `graphics` (list), `motion` (per role: title, subtitle, kicker, item, number, logo, default), `camera`, `enter`, `exit`, `finish` (list: the effect catalogue, [[Manual/Agent/Effects and style guide]]), `strap`, `type` and `treatment` (per role), `timing`, `checks` (contrast, safe_area, min_hold, fit shrink / wrap / clip, caps), `guard` (contrast, safe, min_hold, max_graphics, max_finish limits). Palette keys: bg, bg2, text, muted, accent, accent2, plate, plate_text, plate_muted.
- Tweak a saved look for one call: `look: {"base": "<saved name>", "finish": [{"kind": "grain"}]}` (slots given replace its own).
- Design checks (contrast, safe area, minimum hold, fit) stay on; `checks: "off"` or `{"contrast": false}` only when the user wants exact values.

## L3 save a look

Save once, then every model uses the name. Same name = a new version (history kept); `default: true` makes it the default for every call that names no look.

```json draw_custom expect=Harbour+Night
{"save_look": {"name": "Harbour Night", "parts": {"base": "editorial", "colour": {"kind": "duotone", "hue": 210, "hue2": 30}, "finish": [{"kind": "grain", "strength": 0.05}]}, "font": "Figtree"}}
```

```json make_graphic expect=Harbour+Night
{"template": "figures", "title": "Week 47", "items": [{"label": "Users", "value": "12.4k"}, {"label": "Signups", "value": "380"}], "look": "Harbour Night"}
```

![[Manual/Attachments/Agent/Guides/Looks and saved templates/saved-look-card.webp]]
*The saved look Harbour Night on a figures card.*

- Look keys: `name`, `description`, `parts` (the mix), `font`, `heading_font`, `heading_weight`, `logo` (Gallery id or wiki path), `logo_shape` auto | circle.
- A part a visual cannot use is named in a note (for example `Look parts not used on cards: finish.`); the rest still applies.
- `show_look`, `set_default_look` (name `none` clears it), `delete_look` (to the Trash), `restore_look` take `name`.

```json find_visual expect=Harbour+Night
{"action": "set_default_look", "name": "Harbour Night"}
```

## L4 saved templates

Save a finished visual with slots (field paths); refill it by name later. No slots = its text and pictures.

On the render itself:

```json make_graphic expect=Saved+template
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": "Harbour Night", "save_template": {"name": "Episode title", "slots": ["title", "subtitle"]}}
```

From a Gallery visual you made before (its image id):

```json make_graphic expect=Saved+template
{"action": "save_template", "image_id": "<id>", "name": "Episode title copy", "slots": ["subtitle"]}
```

Refill (unset slots keep the saved values; `theme`, `look`, `format`, `wiki_page` still apply):

```json make_graphic expect=Episode+4
{"saved": "Episode title", "fields": {"subtitle": "Episode 4"}}
```

- A slot may be `{"name": "photo", "path": "elements.2.src"}` for a deep field; `save_template` also takes `description`. Same name = a new version (history kept).
- `list_templates`, `show_template`, `delete_template` (to the Trash), `restore_template` take `name`.

```json find_visual expect=Episode+title
{"action": "list", "kind": "template"}
```

## When to escalate

- L1 to L2: a preset is close but one slot is wrong (colour, layout, motion).
- L2 to L3: the user wants the same style again, or calls it "my style" / a brand.
- L3 to L4: the same visual recurs with new text (episodes, weekly figures).

## Errors and repairs

- A look name that is neither a preset nor saved is an error naming the nearest one: `look: look 'cinematik' not found (none saved yet); did you mean 'cinematic'?`; nothing is rendered. Check the spelling (`list_looks`) and call again.
- `look: parts.layout.sidee: split has no 'sidee'; it takes spacing, align, stack_words, logo, logo_scale, side, ratio, panel; did you mean 'side'?`: fix that param only (`about=parts` has them all).
- `look: colourr: unknown slot; slots: checks, colour, palette, ...; did you mean 'colour'? (look keys: name, description, parts, ...)`: a misspelt slot in a mix; fix the slot name.
- `saved template 'Nope' not found (none saved yet).`: `list_templates`; a deleted one comes back with `restore_template`.
- Hand-building title-card motion in a scene is never needed: use a look mix ([[Manual/Agent/Guides/Title cards and blocks]]).

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Look examples looks and templates]]: verified example ladders.
- [[Manual/Agent/Guides/Title cards and blocks]]: blocks that take the whole mix.
- [[Manual/Agent/Guides/Making cards]]: cards in a look, saved cards.
- [[Manual/Agent/Effects and style guide]]: the finish slot's effects, theme and style on animations.
- [[Manual/Agent/Recipes and templates guide]]: templates and recipes a look restyles.
- [[Manual/Agent/Guides/Organising the Studio library]]: saved looks and templates in the library.
