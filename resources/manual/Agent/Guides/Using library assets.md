---
area: visuals
title: Using library assets
summary: "Agent guide to the asset library in Outis: find items by name, group or style, the three art styles and the Default art style setting, enabled packs, variants (colour, gender, skin tone, hair), states, views, prop motions (drift, float, spin, pulse, shake, flicker, rain, snow, steam), body plans, the ground shadow option, attaching props; calls to copy."
aliases: [Library assets guide, Asset library guide, Props guide, Prop motions guide, Ground shadow guide]
---
# Using library assets

Agent guide to the asset library in Outis: find items by name, group or style, the three art styles and the Default art style setting, enabled packs, variants (colour, gender, skin tone, hair), states, views, prop motions (drift, float, spin, pulse, shake, flicker, rain, snow, steam), body plans, the ground shadow option, attaching props; calls to copy.

The library is a set of ready rigs (animals, people, plants, food, objects, vehicles, buildings, sky and weather), each drawn in three art styles. Every item is a cutout rig: put it in `characters` of a `recipe: "cutout"` call and give it beats. Making a new item is a different job: `about=guide_assets`. Every call below runs as written.

## Procedure

1. Find the item: `find_visual action=list kind=rig` (every item id in the default style) or `find_visual action=search` with a word, or `action=list` with a group folder ([[#L1 find items]]). Never invent an id: an unknown one is an error naming the closest ids and a few examples (every id: `find_visual action=list kind=rig`).
2. Use it by name (L1): `"rig": "<item>"`. The user's Default art style draws it; `style` or `"<style>/<item>"` picks another.
3. Pick what the item offers by name: `variant` (colours, person traits), `state` (open, lit, on), `view` (side, three_quarter, front) ([[#L1 variants, states and views]]); `show_rig name=<item>` lists them.
4. Move it by name: living things play the library motions in their own body plan's way ([[#L1 body plans]]); props play prop motions ([[#L1 prop motions]]).
5. Numbers only where names fall short: shadow settings, motion `params`, px positions (L2). Connecting one thing to another's part: `attach` (L3). A new item or a changed drawing: L4.

## L1 find items

```json find_visual expect=Library+assets
{"action": "list", "kind": "rig"}
```

`find_visual` `action=search` searches names, folders and tags; library items sit in folders `Packs/<Style>/<Group>` (groups: Activities, Animals & Nature, Food & Drink, Objects, People & Body, Travel & Places), refs `rig:builtin/<style>/<item>`:

```json find_visual expect=rig:builtin/rounded/cloud
{"action": "search", "kind": "rig", "query": "cloud"}
```

```json find_visual expect=rig:builtin/rounded/banana
{"action": "list", "kind": "rig", "folder": "Packs/Rounded/Food & Drink"}
```

`show_rig` prints one item in full: its `asset` (group, kind, size_cm, plan), colour slots, `variants`, `states` (a `<state>@<view>` entry is that state's drawing in a view), `views`.

```json find_visual expect=Library+asset+simple/balloon
{"action": "show", "kind": "rig", "name": "simple/balloon"}
```

Styles: `rounded` (chunky picture book, the default), `simple` (crisp cut-card shapes), `professional` (clean clipart). A plain name uses the user's Default art style (Settings > Roles > Image > Options > Visuals); `style` on a character or `"rig": "simple/fox"` sets one; `style` at the top level of a cutout sets the whole cast and the scenery plants. The user turns packs (a whole style) or single items off there (Manage packs) or in Studio > Animation library: turned-off items are left out of every list and name; a call naming one is drawn from an enabled style with a note, else refused. You cannot turn packs on; ask the user.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "style": "professional", "at": "left"}, {"id": "fox", "rig": "simple/fox", "at": "right", "facing": "left"}], "beats": [{"who": "ann", "do": "wave"}, {"who": "fox", "do": "tail_wag", "start": "with_previous"}]}
```

Real sizes: items keep their real-size ratio (a mug beside a person stays small) unless you give `size`; an item only a few px tall gets a note (`gear is 6 px tall at its real size ...`): give it `size` `large` / `huge`. Sky items (`cloud`, `cloud_with_rain`, `sun`, `moon`, `star`) stand on a line high in the sky, and a `to` word keeps them there; `y` (px) moves that line.

## L1 variants, states and views

- `variant {param: value}`: the item's own variants (`show_rig` lists them: balloon `colour` blue / yellow / green / pink / purple, person `gender` man / woman, `hair_style` curly / bald, `beard`, `headwear` headscarf) plus three params every item with the slot takes: `colour` (red, orange, yellow, green, blue, light_blue, purple, pink, brown, black, white, grey or #rrggbb; recolours the main colour slot), `skin_tone` (light, medium_light, medium, medium_dark, dark), `hair` (black, brown, blond, red, white, grey; a hair style name picks `hair_style`).
- `state`: the pose set it starts in (door closed / open, candle lit / out, laptop open / off / closed, moon phases, umbrella open / closed / rain). A beat `"do": "<state>"` eases into that state (0.45 s).
- `view`: `side`, `three_quarter` or `front` where the item has it (its drawn view is the default).

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "left", "variant": {"gender": "woman", "skin_tone": "medium_dark", "hair": "red"}}, {"id": "b", "rig": "balloon", "at": "right", "variant": {"colour": "pink"}}], "beats": [{"who": "ann", "do": "wave"}, {"who": "b", "do": "float", "start": "with_previous"}]}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "pc", "rig": "laptop", "state": "closed", "view": "three_quarter"}], "beats": [{"who": "pc", "do": "open"}, {"who": "pc", "do": "off"}]}
```

## L1 body plans

Animals share joint names but not gaits: each item has a body plan, and the same motion name plays that plan's version. `walk` on `cow` (hoofed) is a four-beat walk with a head nod; on `rabbit` (hopping) a gentle hop (`hop`, `run`, `gallop` bound further each time: over a body length per hop); a long-necked animal paces; a heavy one plods straight-legged (run = amble); a waddling bird rocks. Plans: quadruped paw (fox, dog, cat), hoofed, hopping, long_neck, heavy; biped upright (person), hopping; bird perching, waddling. `run` and `gallop` follow too; `graze` dips less on paw and hopping necks. `show_rig` shows the item's `plan`. You never pick the plan in a call. Animals keep their real sizes, so a rabbit's hops cover little ground beside a cow and a long trip runs long: give it `speed` or a shorter trip (as below: about 8 s; left to right at its own pace, 25 s).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "cow", "rig": "cow", "at": "offscreen_left"}, {"id": "bun", "rig": "rabbit", "at": "centre"}], "beats": [{"who": "cow", "do": "walk", "to": "centre", "speed": "slow"}, {"who": "bun", "do": "walk", "to": "right", "start": "with_previous", "speed": 2}]}
```

## L1 prop motions

Things that are not alive move with prop clips, by name in `do` (a beat) like any motion:

| do | what it does | suits |
| --- | --- | --- |
| `drift` | slow to-and-fro, rises a little (8 s cycle) | cloud, moon, rainbow, snowflake |
| `float` | bobs with a slight tilt | balloon, bubbles, food |
| `spin` | one turn round its centre per cycle | gear, coin, wheel |
| `pulse` | grows and shrinks a little | sun, star, heart, food |
| `shake` (ring, buzz, rattle, vibrate, jiggle) | quick rattle about its base, then a rest | phones, alarm clocks |
| `flicker` | its glow parts waver | candle, fire, light bulb (in the lit / on state) |
| `rain`, `snow`, `steam` (smoke) | copies fall from / rise off its emitter part, looping | cloud_with_rain, house chimney |
| `sway` | bends from the base | plants, pencils, keys, hanging things |
| `sail`, `drive` | afloat on a swell / wheels turn | boats / cars |

An item's usual motion: emitters their own (cloud_with_rain rain, house steam), lights flicker in their lit state, sun and star pulse, other sky and weather props drift, food pulses, furniture stands still; some items name their own (balloon float, gear spin). Nothing plays it by itself: name it in a beat. A clip the item cannot play is a note (`rain needs a part that emits ... nothing falls`), not an error.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "rain", "rig": "cloud_with_rain", "at": "left"}, {"id": "home", "rig": "house", "at": "right"}, {"id": "lamp", "rig": "candle", "at": "centre", "state": "lit"}], "beats": [{"who": "rain", "do": "rain", "length": 3}, {"who": "home", "do": "steam", "start": "with_previous", "length": 3}, {"who": "lamp", "do": "flicker", "start": "with_previous", "length": 3}]}
```

Two motions at once on one item (a cloud that drifts and rains): the second beat `"start": "with_previous", "layer": "add"` plays on top; without `add` two beats of one item do not mix: one starting later cuts the earlier one there (`cut by beats[j]` in the report), and of two starting together only one plays. `rest` on a character sets what it does between and after beats (default `idle`, plants `sway`); keep long cycles (drift, spin) in beats with a `length`, since a rest clip runs whole cycles.

## L2 ground shadow and numbers

Every item casts its style's ground shadow (all three styles: a soft ellipse); floating things (sky and weather props, boats, balloons) cast none. `shadow` sets it, later wins: the Visuals setting Ground shadow < the style < the call's top-level `shadow` < the item's own default < the character's `shadow`.
- L1: `true` (as is), `false` / `"none"`, `"ellipse"`, `"long"` (a long cast shadow).
- L2: `{on, kind, opacity 0-1, size 0.2-3 (x the computed width), softness 0-1}`; `on: true` gives a shadowless item one.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "shadow": "long", "characters": [{"id": "fox", "rig": "fox", "at": "left"}, {"id": "sun", "rig": "sun", "at": "right", "y": 330, "shadow": false}, {"id": "dog", "rig": "dog", "at": "centre", "shadow": {"kind": "ellipse", "opacity": 0.3, "size": 1.4, "softness": 0.5}}], "beats": [{"who": "sun", "do": "pulse", "length": 2}]}
```

Other numbers: `colours {slot: #rrggbb}` (any slot from `show_rig`), `y` (px, the ground line of that character: the height on screen where it stands, lower on screen = nearer the camera; a sun high in the sky), `label` (its name in the alt text), `size` multiplier, motion `params` (speed, amp ...: `about=motion`). 

## L2 layers and depth order

Which item draws in front: `layer` on a character (`background`, `midground` (default), `foreground`, `top`, or a name you declare in `layers [{name, depth, opacity, blur}]`, listed back to front), `above` / `below` another character's id, `front` / `back` (top or bottom of its layer); scenery parts by `scenery.layer {backdrop, trees, back_grass, flowers, front_grass, front_grass_2: layer}`. A layer's `depth` gives parallax when the camera moves. Four planes (meadow backdrop; oaks and back grass far; fox, person and tufts; two rows of front grass, `scenery.front_rows`), the fox under the person and the tufts over the fox:

```json animate_puppets
{"recipe": "cutout", "layers": [{"name": "far", "depth": 1}], "scenery": {"preset": "meadow", "grass": "lots", "front_rows": 2, "layer": {"backdrop": "background", "back_grass": "far", "front_grass": "foreground", "front_grass_2": "foreground"}}, "characters": [{"id": "oak1", "rig": "deciduous_tree", "at": "left_edge", "layer": "far"}, {"id": "oak2", "rig": "deciduous_tree", "at": "centre", "layer": "far"}, {"id": "oak3", "rig": "deciduous_tree", "at": "right_edge", "layer": "far"}, {"id": "pip", "rig": "person", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left", "below": "pip"}, {"id": "tuft1", "rig": "grass", "at": "left", "above": "fox"}, {"id": "tuft2", "rig": "grass", "at": "centre", "above": "fox"}], "beats": [{"who": "fox", "do": "walk", "to": "pip", "gap": "close"}, {"who": "pip", "do": "wave", "length": "long"}]}
```

More (planes, depth, scenes, storyboards, video tracks): [[Manual/Agent/Layers and stacking guide#Cutout planes]], [[Manual/Agent/Scenes and layers guide#Named layers and stacking]].

## L3 attach props

`attach` connects an item to another character's part: a phone in a hand, a fox on a boat's deck. It moves and turns with that part. Full keys, keyed attach / detach and jumping on and off: [[Manual/Agent/IK and physics guide#L3 attach]].

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left"}, {"id": "phone", "rig": "mobile_phone", "attach": {"to": "ann", "part": "hand_r", "point": "joint"}}], "beats": [{"who": "ann", "do": "walk", "to": "right"}, {"who": "phone", "do": "shake", "start": "with_previous", "length": 1}]}
```

A face on an item with no face parts (a cloud, a coin): a scene face element attached to it, [[Manual/Agent/Faces and lip sync guide#L1 a face in a scene]].

## L4 change or add items

- Recolour or change parts and keep it: `save_rig` with `base: "<style>/<item>"` ([[Manual/Agent/Rigs and motion guide#L3 recolour a library asset]]); then use your name at L1.
- An item the library lacks, in every style: [[Manual/Agent/Guides/Making assets]] (`about=guide_assets`).
- Own props that rain, steam or glow: a rig part with `emit` (`"rain"`, `"snow"`, `"steam"` or `{preset, dir down|up, copies 1-6, period s, distance, drift, grow, fade}`) or parts named `glow`, `glow_2` ... shown by a state: `about=rig`.

## Items sent from the Studio

The user can open any item in Studio > Animation library, pick a view, state, variant or motion and press Send to chat: your next message then carries the item, their settings and the exact animate_puppets call that uses them. Run that call (change the scene round it as asked) rather than rebuilding it.

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| an item, another art style | L1 | `rig`, `style`, `"<style>/<item>"` |
| a colour, a person's look | L1 | `variant` |
| open / closed, lit / out, on / off | L1 | `state`, beat `do: "<state>"` |
| a prop moving | L1 | beat `do` (prop clip) |
| exact colours, height, shadow strength | L2 | `colours`, `y`, `shadow {...}` |
| what draws in front, far planes | L2 | `layer`, `above` / `below`, `layers` |
| a thing riding or held | L3 | `attach` |
| an item that does not exist | L4 | `save_rig` with `base`, or the asset prompt |

## Errors and stepping down

Errors name the allowed values; copy from them. Real messages:

> characters[0].variant.colour: one of red, orange, yellow, green, blue, light_blue, purple, pink, brown, black, white, grey or #rrggbb

> characters[0].state: Door has states: closed, open

> characters[0].shadow: true, false, ellipse, long, none or {kind, opacity, size, softness}

> characters[0].rig: unknown rig 'giraffe'; one of bird, cat, cow, dog, fox, ...

An item missing from the list: say which items are close (a horse -> `cow` with `variant` colours, or ask for a new asset) instead of drawing one in shapes.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Cutout animation guide]]: beats, places and timing.
- [[Manual/Agent/Rigs and motion guide]]: motions, own rigs and clips.
- [[Manual/Agent/Faces and lip sync guide]], [[Manual/Agent/IK and physics guide]].
- [[Manual/Agent/Guides/Organising the Studio library]]: folders, tags, collections.
- [[Manual/Agent/Guides/Making assets]]: building a new library item.
