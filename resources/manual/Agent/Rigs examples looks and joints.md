---
area: visuals
title: Rigs examples looks and joints
summary: "Verified cutout examples to copy, one feature each, from L1 names to L3 changes: colours on a character, art styles, variants, states and views, a recoloured library rig saved by name (base), parts replaced or removed, mapping a clip joint to a part, one clip retargeted to many rigs."
aliases: [Recolour rig examples, Map joint examples, Variant examples]
---
# Rigs examples looks and joints

Verified cutout examples to copy, one feature each, from L1 names to L3 changes: colours on a character, art styles, variants, states and views, a recoloured library rig saved by name (base), parts replaced or removed, mapping a clip joint to a part, one clip retargeted to many rigs.

Each section is one request: the L1 call, then the same call with one part raised a level. Every call ran through `animate_puppets` and its frames were checked (tests/gallery/visuals/test_rigs_examples.py). Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples looks and joints#<Section>`. The guide: [[Manual/Agent/Rigs and motion guide#L3 recolour a library asset]]. Own rigs (L4): [[Manual/Agent/Rigs examples building your own]].

## Colours on one character

A blue fox in a story about a magical forest.

L1. Shows: the library fox by name in the default art style.
Gotcha: a colour word in the request is not a rig name; `"rig": "blue_fox"` is an error.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "fox", "rig": "fox", "at": "left"}], "beats": [{"who": "fox", "do": "walk", "to": "right"}]}
```

L2. Shows: `colours {slot: #rrggbb}` on the character recolours this one fox (slots from `show_rig`: `fur`, `belly`, `sock` ...).
Gotcha: a slot the rig lacks is an error that lists the slots; `colours` keys are slot names, not part ids.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "fox", "rig": "fox", "at": "left", "colours": {"fur": "#3d6fd9", "sock": "#1d2f66"}}], "beats": [{"who": "fox", "do": "walk", "to": "right"}]}
```

## Art styles

The same fox drawn in the three library styles side by side.

L1. Shows: `style` on a character (`rounded`, `simple`, `professional`) or the `"simple/fox"` rig name.
Gotcha: top-level `style` sets the look of the whole call; a character's `style` changes that one only.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "a", "rig": "fox", "at": "left", "style": "rounded"}, {"id": "b", "rig": "simple/fox", "at": "centre"}, {"id": "c", "rig": "fox", "at": "right", "style": "professional"}], "beats": [{"who": "a", "do": "look_around"}, {"who": "b", "do": "look_around", "start": "with_previous"}, {"who": "c", "do": "look_around", "start": "with_previous"}]}
```

## Variants, states and views

A woman with red hair waves beside a pink balloon; a laptop opens.

L1. Shows: `variant` picks the item's own options (`gender`, `skin_tone`, `hair`, `colour`; `show_rig` lists them).
Gotcha: `variant` values are words from the list; a hex colour goes in `colours`, except the shared `colour` variant which takes one.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "left", "scale": "huge", "variant": {"gender": "woman", "skin_tone": "medium_dark", "hair": "red"}}, {"id": "b", "rig": "balloon", "at": "right", "variant": {"colour": "pink"}}], "beats": [{"who": "ann", "do": "wave"}, {"who": "b", "do": "float", "start": "with_previous", "length": 2}]}
```

L2. Shows: `state` (the pose set it starts in) and `view`; a beat `"do": "<state>"` eases into another state.
Gotcha: states are per item (`show_rig` lists them); a state name in `do` that the item lacks is an unknown motion error.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "pc", "rig": "laptop", "state": "closed", "view": "three_quarter", "scale": "huge"}], "beats": [{"who": "pc", "do": "open"}, {"who": "pc", "do": "off", "wait": 0.5}]}
```

## A recoloured rig saved by name

An Arctic fox for a series of winter scenes, used in every scene by name.

L1. Shows: the plain library fox.
Gotcha: repeating `colours` in every call drifts; save the recolour once.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "snow", "rig": "fox", "at": "left"}], "beats": [{"who": "snow", "do": "walk", "to": "right"}]}
```

L3. Shows: `save_rig` with `base` (a library asset): `colours` merge into its slots; the name then works at L1.
Gotcha: `base` needs the style when it matters (`rounded/fox`); a plain `fox` follows the user's default style.

```json animate_puppets
{"action": "save_rig", "rig": {"name": "Arctic fox", "base": "rounded/fox", "colours": {"fur": "#e8eef2", "belly": "#ffffff", "sock": "#b8c4cc", "line": "#5b6670"}}}
```

L1. Shows: the saved name used like a library rig.
Gotcha: saved names are case-insensitive but must be spelt as saved.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "snow", "rig": "Arctic fox", "at": "left"}], "beats": [{"who": "snow", "do": "walk", "to": "right"}, {"who": "snow", "do": "look_around"}]}
```

## Parts replaced or removed

A tailless cat (a Manx) for a cartoon.

L3. Shows: `base` with `remove` drops parts (here the three tail parts); `parts` with an existing id would replace that part instead.
Gotcha: `remove` drops only the parts it names: a child left without its parent is an error (`parts[9].parent: no part 'tail_1'`); list the whole chain from `show_rig`.

```json animate_puppets
{"action": "save_rig", "rig": {"name": "Manx cat", "base": "rounded/cat", "remove": ["tail_1", "tail_2", "tail_3"]}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "bob", "rig": "Manx cat", "at": "left"}], "beats": [{"who": "bob", "do": "walk", "to": "right"}]}
```

## Map a clip joint to a part

A balloon wiggles as if wagging, on a wind gust.

L1. Shows: a clip on a rig without its joints: `tail_wag` on a balloon has no tail, so nothing moves (noted: `none of its joints (tail_1) are on this rig`).
Gotcha: the note is not an error; the render succeeds and the balloon stands still.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "b", "rig": "balloon", "at": "centre", "scale": "huge"}], "beats": [{"who": "b", "do": "tail_wag", "length": 2}]}
```

L3. Shows: `map {clip joint: part id}` on the beat lends the clip's `tail_1` to the balloon's `body` (`amp` 2 for a bigger swing).
Gotcha: `map` goes clip joint first, then the part: `{"tail_1": "body"}`, not the other way round.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "b", "rig": "balloon", "at": "centre", "scale": "huge"}], "beats": [{"who": "b", "do": "tail_wag", "length": 2, "map": {"tail_1": "body"}, "params": {"amp": 2}}]}
```

## One clip on many rigs

A presenter and a penguin wave hello together.

L1. Shows: a clip binds by standard joint names, so `wave` plays on the person; the penguin's flippers are `wing_*` joints, so it does not move and the note says so (`none of its joints ... are on this rig`).
Gotcha: that note is not an error and the render succeeds; read the notes, never assume every rig plays every clip.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "left"}, {"id": "pen", "rig": "penguin", "at": "right", "scale": "large"}], "beats": [{"who": "ann", "do": "wave", "length": 2}, {"who": "pen", "do": "wave", "start": "with_previous", "length": 2}]}
```

L3. Shows: `map` on the penguin's beat lends the wave's arm joints to its near flipper (`wing_r`, `wing_tip_r`): the same clip, retargeted.
Gotcha: map every joint the clip drives that you want to see (`list_motions` names them); an unmapped one stays still.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "left"}, {"id": "pen", "rig": "penguin", "at": "right", "scale": "large"}], "beats": [{"who": "ann", "do": "wave", "length": 2}, {"who": "pen", "do": "wave", "start": "with_previous", "length": 2, "map": {"arm_upper_r": "wing_r", "arm_lower_r": "wing_tip_r"}}]}
```

## Related

- [[Manual/Agent/Rigs and motion guide]]: L3 recolour, map, retargeting.
- [[Manual/Agent/Guides/Using library assets]]: styles, variants, states, views.
- [[Manual/Agent/Rigs examples building your own]]: own rigs and clips.
