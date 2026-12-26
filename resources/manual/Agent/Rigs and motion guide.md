---
area: visuals
title: Rigs and motion guide
summary: "Agent guide: cutout rigs and motion clips level by level: library rigs and built-in motions by name (body plans, prop clips), params and per-character numbers, recolouring a library asset and mapping joints, retargeting; building your own is the Building rigs and motions guide; every call runs as written."
aliases: [Rig guide, Motion clip guide, Retargeting guide]
---
# Rigs and motion guide

Agent guide: cutout rigs and motion clips level by level: library rigs and built-in motions by name (body plans, prop clips), params and per-character numbers, recolouring a library asset and mapping joints, retargeting; building your own is the Building rigs and motions guide; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs and motion guide#<Section>`. Formats: `animate_puppets` `about=rig`, `about=motion`. Library items (styles, variants, states, prop motions, shadow): [[Manual/Agent/Guides/Using library assets]].

## Procedure

1. Look first: `find_visual action=list kind=rig` / `kind=motion` (library assets in the default art style, built-in motions, the user's saved ones). A library rig and a motion by name (L1) beat building anything ([[#L1 library rigs and motions]]).
2. Wrong pace, size or swing? Numbers: `params`, `times`, `speed` on the beat or the character (L2, [[#L2 params and numbers]]).
3. Close but not right? Recolour or change parts of a library asset with `base`; a part the clip cannot find: `map` (L3, [[#L3 recolour a library asset]], [[#L3 map joints]]).
4. A character or movement the library lacks: write the rig or clip and save it (`action=save_rig` / `save_motion`, L4): [[Manual/Agent/Building rigs and motions guide]].
5. Saved items are names at L1 for you and any other model in this account; one clip plays on every rig with the same standard joints ([[#Retargeting]]).

Rig coordinates: facing right, y down, ground at y = 0, x = 0 under the body; shapes are in rig coordinates (not relative to the joint).

## L1 library rigs and motions

```json find_visual
{"action": "list", "kind": "rig"}
```

```json find_visual
{"action": "list", "kind": "motion"}
```

`show_rig` / `show_motion` with `name` returns the full JSON (library assets and built-in motions too): the best template to copy.

```json find_visual
{"action": "show", "kind": "motion", "name": "nod"}
```

- Motion families (`list_motions` has each one's kind, length and joints): gaits `walk`, `run`, `gallop`, `hop`; standing `idle`, `look_around`, `nod`, `wave`, `talk`, `graze`; one-shots `crouch`, `crouch_pounce`, `jump`, `cower`, `flinch`, `fall`, `drop`; layers (`additive`: over the rest motion for the beat's length, or over a running beat with `"layer": "add"`) `talk_hands`, `tail_wag`, `stalk` (weight shifts over a held `crouch`; it does not crouch or travel itself), `hold_breathe`, `tremble`, `ear_flick`, `blink`; birds `flap`, `fly`; fish `swim`; snakes `slither`; plants `sway`; props `drift`, `float`, `spin`, `pulse`, `shake`, `ripple`, `drum`, `roll`, `bounce`, `hand_wave`, `strum`, `flicker`, `beacon`, `rotor`, `tick`, `whirl`, `rain`, `snow`, `steam`; vehicles `drive`, `sail`. Travelling: the gaits, `crouch_pounce`, `roll`, `drive`, `slither`, `swim`, `sail`, `fly`.
- Body plans: one name plays each animal's own gait. `walk` on a cow (hoofed) is a four-beat walk with a head nod, on a rabbit a hop, on a long-necked animal a pace, on a heavy one a slow straight-legged walk, on a penguin-like bird a waddle; `run` / `gallop` follow (heavy: amble). Plans: quadruped paw, hoofed, hopping, long_neck, heavy; biped upright, hopping; bird perching, waddling. A clip whose `for` excludes the rig's kind still plays, with a note.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "cow", "rig": "cow", "at": "left_edge"}, {"id": "fox", "rig": "fox", "at": "left"}], "beats": [{"who": "cow", "do": "walk", "to": "centre"}, {"who": "fox", "do": "run", "to": "right_edge", "start": "with_previous"}]}
```

## L2 params and numbers

Every clip takes the common params (default, range): `speed` (1, 0.1-5), `stride` (1, 0-3), `bounce` (1, 0-4), `amp` (1, 0-4), `lean` (0, -30-30 deg), `overlap` (1, 0-4: follow-through of tails, ears, hair), `energy` (1, 0.2-3); a clip's own params add to these. On the beat (`"params": {...}`) for that beat, on the character for all its beats; `times` repeats a cycle; `speed` on the beat scales time. Two characters with the same rig and clip already differ a little (`"vary": false` = identical).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "big", "rig": "dog", "at": "left_edge", "params": {"stride": 1.3, "bounce": 0.6}}, {"id": "pup", "rig": "dog", "at": "centre", "params": {"bounce": 1.8, "energy": 1.5}, "scale": "small"}], "beats": [{"who": "big", "do": "walk", "to": "centre"}, {"who": "pup", "do": "run", "to": "right_edge", "start": "with_previous"}]}
```

![[Manual/Attachments/Agent/Rigs and motion guide/per-character-params.webp]]
*One clip, two dogs: the big one with a longer stride, the pup bouncier and running ahead.*

Character keys for rigs: `rig`, `style`, `variant`, `view`, `state` (library items), `colours {slot: #rrggbb}`, `params`, `map`, `rest` (motion between beats; default `idle`, plants `sway`), `vary`, `blink` (false = never), `label`, `shadow`; placement, faces, layers and attach keys: their guides (every key: `about=cutout`).

## L3 recolour a library asset

`base` starts from a library asset (`fox` = the default art style's, `simple/fox` names the style): `colours` merge into its colour slots, `parts` with an existing id replace that part, `remove` drops parts (and the views / states that named them). Slot names are in `show_rig` (rounded fox: fur, belly, sock, inner, nose, eye, line).

```json animate_puppets
{"action": "save_rig", "rig": {"name": "Arctic fox", "base": "rounded/fox", "colours": {"fur": "#e8eef2", "belly": "#ffffff", "sock": "#b8c4cc", "line": "#5b6670"}}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "snow", "rig": "Arctic fox", "at": "left"}], "beats": [{"who": "snow", "do": "walk", "to": "right"}, {"who": "snow", "do": "look_around"}]}
```

![[Manual/Attachments/Agent/Rigs and motion guide/recoloured-fox.webp]]
*The saved Arctic fox (the library fox recoloured) walks at night.*

## L3 map joints

A clip binds by standard joint names; a part with another name plays a clip joint through `map {clip joint: rig part id}` on the character (all beats) or on one beat. Here the balloon's body plays `tail_wag`'s tail joint, so it wiggles:

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "b", "rig": "balloon", "at": "centre"}], "beats": [{"who": "b", "do": "tail_wag", "length": "medium", "map": {"tail_1": "body"}}]}
```

## Retargeting

A clip binds to any rig by standard joint names: the built-in `walk` plays on fox, dog, person and your own rigs; joints a rig lacks are skipped (the result notes them), offsets and travel scale with the rig's `unit`. A part with another name: `map` ([[#L3 map joints]]).

## Readability

Each pose is measured in the rig's view: a limb over the head or neck, both arms or legs drawn as one shape, a head off the body. The engine's own motions (jumps, built-in clips) are corrected before the render and listed as `engine fix:` notes. Your own poses and keys are never changed: a fault in them is reported `NOT MET` with the joint, the time and the angle to set, and a plan point cannot tick on that render. Gestures the call asked are held to on-screen minimums: a nod moves the head at least 0.12 of its height, each swing gets 0.25 s, a talking mouth opens 6 px; a nod cut short by its length is NOT MET.

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| a library animal, person, plant or prop doing a named move | L1 | `rig`, beat `do` |
| longer stride, more bounce, slower, repeated | L2 | `params`, `speed`, `times` |
| other colours on a library rig, kept for later | L3 | `save_rig` with `base` |
| a clip on a part with another name | L3 | `map` |
| a character, movement or per-plan gait the library lacks | L4 | `save_rig` / `save_motion` / `by_plan`: [[Manual/Agent/Building rigs and motions guide]] |

## Errors and stepping down

Errors name the field and the allowed values; copy the fix:

```json animate_puppets error
{"recipe": "cutout", "characters": [{"id": "fox", "rig": "fox"}], "beats": [{"who": "fox", "do": "walk", "to": "right", "stride": 1.4}]}
```

> Invalid cutout: beats[0].stride: a motion param: params {"stride": 1.2} (L2 numbers; params: speed, stride, bounce, amp, lean, overlap, energy)

- `characters[0].rig: unknown rig 'griffin'; one of ant, artist, ...`: take a name from `list_rigs`; a library item may be off for this user (ask them to turn its pack on), or build it (L4).
- `unknown motion 'prowl'; one of walk, run, ...`: a library word may say it (`walk` with `"speed": "slow"`); else a pose (L3, Cutout animation guide) or your own clip (L4).
- `rig 'griffin' not found`: `show_rig` takes a saved name or a library item id.
- A retarget note (`... has no tail_1`) is not an error: the channel is skipped; `map` a part or accept it.
- `beats[0].params.strid: one of speed, stride, ...; did you mean 'stride'?` and `characters[0].map.tail_1: Fox has no part 'tial'; parts / joints: ...`: copy the name from the message (`show_motion` / `show_rig` list them).
- After a failed L3 / L4 call, step down: a library rig with `base`, or a built-in motion with `params`, often says it.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Cutout animation guide]]: beats, places, timing, levels.
- [[Manual/Agent/Building rigs and motions guide]]: own rigs and clips (L4), python, saving.
- [[Manual/Agent/Guides/Using library assets]]: styles, packs, variants, states, views, prop motions, shadow.
- [[Manual/Agent/Faces and lip sync guide]]: face parts and expressions on rigs.
- [[Manual/Agent/IK and physics guide]]: jumps, attach, foot planting.
- [[Manual/Agent/Auto-rig and motion from video guide]]: rigs from pictures, clips from videos.
- [[Manual/Agent/Guides/Organising the Studio library]], [[Manual/Agent/Guides/Making assets]].
- [[Manual/Agent/Rigs examples library and motions]], [[Manual/Agent/Rigs examples props and other bodies]], [[Manual/Agent/Rigs examples looks and joints]]: verified ladders to copy.
