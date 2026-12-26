---
area: visuals
title: Cutout animation guide
summary: "Agent guide: characters acting with animate_puppets recipe cutout, level by level (L1 names, L2 numbers, L3 poses / keys / paths, L4 own rigs and motions), beats vocabulary, mixing levels, reading the result and finishing; every call runs as written."
aliases: [Cutout guide, Character animation guide, Beats guide]
---
# Cutout animation guide

Agent guide: characters acting with animate_puppets recipe cutout, level by level (L1 names, L2 numbers, L3 poses / keys / paths, L4 own rigs and motions), beats vocabulary, mixing levels, reading the result and finishing; every call runs as written.

The rules every call obeys (ground line, depth, `fit` / `fps` / size, what persists, raster triggers, camera key timing, checking a render, a probe call) are the contract box at the top of `about=cutout`, written from the engine's values; this page does not restate them.

Read one section: `find_wiki` `read`, target `Manual/Agent/Cutout animation guide#<Section>`. Fields: `about=cutout` / `rig` / `motion`; other routes: [[Manual/Agent/Animation guide]] (`about=guide_animation`).

To show the user what a level adds, paste `![[Manual/Attachments/Visuals/fox-chase-l1-vs-l3.webp]]`.

## Procedure

1. Characters, animals, plants or props acting (chase, walk, wave, talk) -> recipe `cutout`, this page; anything else: [[Manual/Agent/Animation guide#Pick a route]].
2. Write the L1 call: library rigs and motions by name, places and timings as words. Turn the user's story into an ordered list of beats `{who, do, to, ...}` yourself.
3. Call `animate_puppets` once. Read the result ([[#Reading the result]]).
4. If the result is right, stop.
5. If one part is wrong, escalate only that part: change that one beat to L2 (numbers), L3 (pose / keys / path) or L4 (own rig / motion) and keep the rest at L1 ([[#Mixing levels]]). Fix in the spec file the result names (`Spec file:`), then `{"from_workspace": "<file>", "replace": "<gallery_id>"}`.
6. Vector output is final; a raster render is a draft: finish as its `Draft render` line says ([[#Finishing]]).
7. An L4 rig or motion worth keeping: save it (`action=save_rig` / `save_motion`); later calls use it by name at L1 ([[Manual/Agent/Building rigs and motions guide#Saved items]]).

Unsure about a field: render the contract's probe call with it and read its Measured lines. Never edit or parse the output file: change the spec file, render again with `replace`.

## L1 names only

The engine places, sizes, times, faces and frames everything; a chase gets a follow camera.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}, {"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch"}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/l1-chase.webp]]
*The fox looks round, gallops after the fleeing rabbit (the camera follows both) and pounces nose to nose.*

L1 vocabulary (every word is checked; a wrong one is an error naming the allowed ones):
- characters: `{id, rig, at, facing, scale, z}`; rigs `fox`, `rabbit`, `dog`, `cat`, `person`, `bird` ... + saved rigs; scale `tiny` | `small` | `medium` | `large` | `huge`; `at` / `y` take px, `"NN%"` and words ([[Manual/Agent/Coordinates and placement guide#The convention]]).
- beats: `{who, do, to, start, wait, length, speed, gap, flee, react, facing, expression, temporary, say, jump}`; do = a motion: `walk`, `run`, `gallop`, `hop`, `idle`, `look_around`, `crouch`, `crouch_pounce`, `jump`, `wave`, `talk`, `graze`, `nod`, `sway`, `cower`, `flinch`, layers (`talk_hands`, `tail_wag`, `ear_flick` ...) + saved motions.
- `react` on a pounce that lands (`gap: touch`): `flinch` (default: jumps back, then cowers), `flee` (bolts out of the frame) or `none`.
- `say` on a person: talking gestures come by themselves (a `wave` with a long line waves, then talks).
- `facing`: `auto` | `left` | `right` | `turn` | a character id (faces it; turns only if needed). Unset, one standing still faces whoever comes `to` it. A change of facing turns first (0.3 s); an `idle` beat with only `facing` / `expression` lasts 0.4 s.
- places (`at`, `to`): `left_edge`, `left`, `centre`, `right`, `right_edge`, `offscreen_left`, `offscreen_right`, or a character id (= go to it: ends beside it on its ground line). A `to` is never walked past; travel without `to` keeps going (about=cutout).
- Ground line and depth: the contract box; one definition: [[Manual/Agent/Placement details guide#Vertical placement and depth]].
- `start`: none = after the beat above (the list is the story) | `with_previous` (with it) | seconds. `wait` / `length`: `instant` | `short` | `medium` | `long` | `very_long`. `speed`: `very_slow` ... `very_fast` (default: a pace that reads on screen; faster = longer strides, then quicker steps). `gap`: `touch` | `close` | `near` | `far`.
- scenery: `meadow` | `park` | `forest` | `night` | `plain` | `studio` | `none`, or `{preset, grass, grass_size, flowers, trees, tree_size, tree_rows, front_rows, clouds, sun, wind}`; grass / flowers / trees: a count, `few` | `some` | `lots` or `{amount, only | except: [x0, x1], vary, seed}`, trees + `distance`; `perspective`: placement guide.
- Real sizes set the starting proportions; `scale` / `tree_size` / `speed` give the scene its look (a given value is kept).

Each character gets its own pace (`vary: false`: exact). Side by side: both `to` one place, the second `with_previous`.

## Acting: faces, lines, turns and length

- `face` on a character, `expression` / `temporary` on a beat: what persists is in the contract box (`"temporary": 2` = 2 s, then the one before returns).
- `say` = lip sync + a speech bubble on the speaker, timed for reading (`captions` / a beat's `caption`: `subtitle` or `false`; no `who` = narration subtitle). A `say` beat waits for another character's jump or turn to settle (noted; `start` in seconds overlaps).
- `jump` / `land` on a beat; the camera eases out or rises round it (noted; a fixed `y` holds).
- `"fit": 8` = an 8 s clip, beats scaled (`"end_hold": 2`: last 2 s held); `"duration": 8` keeps the pace and cuts beats past it (details: the contract box).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "fit": 7, "characters": [{"id": "pip", "rig": "person", "at": "centre", "face": "neutral"}], "beats": [{"who": "pip", "do": "wave", "say": "Hello! Watch this."}, {"who": "pip", "do": "idle", "facing": "turn", "jump": true, "expression": "happy"}, {"who": "pip", "do": "nod", "expression": "surprised", "temporary": true, "say": "Wow!"}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/l1-talk-jump.webp]]
*Pip waves and talks, turns, jumps and smiles, is surprised at "Wow!", ends smiling; 7 s.*

Camera keys: [[Manual/Agent/Camera and sound guide#L3 camera keys and cuts]]. More: [[Manual/Agent/Faces and lip sync guide]], [[Manual/Agent/IK and physics guide]].

## Reading the result

- `Output:` / the Measured line's `output raster because <input>`: what forced pixels.
- `Intended (the call)` = your beats; `Measured (from the render engine)` = what rendered: beat times and status, each character at its beats and the end, captions, camera.
- `Report notes:` measured facts that contradict something (depth, out of frame, a jump past it ...): fix that input.
- `Alt text:` for readers. `Notes:` about this call (engine explanations once per chat); act only on one that contradicts the request.
- `Preview attached:` frames of the saved file at its key moments, plus close-ups; `Next look:` the exact later call.

## L2 numbers

Numbers instead of words: `at` / `to` in px (or `[x, y]`), `start` / `wait` / `length` / `blend` in seconds, `speed` as a multiplier, `times` (cycles), and motion `params` (`stride`, `bounce`, `lean` ...; defaults 1, lean 0).

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "dog", "rig": "dog", "at": 450, "scale": "large"}], "beats": [{"who": "dog", "do": "walk", "to": 1410, "speed": 0.8, "params": {"stride": 1.2}}, {"who": "dog", "do": "tail_wag", "length": 2}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/l2-dog-walk.webp]]
*The large dog walks right with a longer stride, then wags its tail.*

Params go inside `params`, never on the beat itself:

```json animate_puppets error
{"recipe": "cutout", "characters": [{"id": "fox", "rig": "fox"}], "beats": [{"who": "fox", "do": "walk", "to": "right", "stride": 1.4}]}
```

> Invalid cutout: beats[0].stride: a motion param: params {"stride": 1.2} (L2 numbers; params: speed, stride, bounce, amp, lean, overlap, energy)

## L3 poses, keys and paths

- `do: "pose"` + `pose {joint: degrees}`: a held pose (until the next beat; `"hold": false` returns to rest). Joints: standard names (`head`, `tail_1`, `arm_upper_r` ...; `about=rig`). + = clockwise; on a right-facing animal, head + = nose down.
- `keys [{t, pose, root {x, y, rotate}, ease}]`: a keyed pose over the beat (t: seconds from the beat start; root x / y in body units, 1 = hip height).
- `path [[x, y], ...]` + `speed_curve` `steady` | `ease_in` | `ease_out` | `ease_in_out`: a route instead of `to`.
- `elements_back` / `elements_front`: your own scene elements behind / in front of the characters.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "cat", "rig": "cat", "at": 450, "scale": "large"}], "beats": [{"who": "cat", "do": "walk", "path": [[450, 840], [1050, 780], [1500, 840]], "speed_curve": "ease_in_out"}, {"who": "cat", "do": "pose", "length": 1, "pose": {"head": -20, "tail_1": -30}}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/l3-cat-path.webp]]
*The cat walks the curved path (eased), then holds the pose.*

Keyed: the fox sneaks up, freezes, then pounces.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "offscreen_left"}], "beats": [{"who": "rabbit", "do": "graze"}, {"who": "fox", "do": "walk", "speed": "slow", "to": "left", "start": "with_previous"}, {"who": "fox", "do": "pose", "length": 1.2, "keys": [{"t": 0, "pose": {"head": 10}}, {"t": 0.6, "pose": {"head": -15, "tail_1": -25}, "root": {"y": 0.15}}]}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch"}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/l3-keyed-pounce.webp]]
*The rabbit grazes; the fox creeps in low, freezes, then pounces nose to nose.*

## L4 own rig and motion

Inline dicts in place of a rig or motion name, only for what the library lacks; save them so the next call is L1.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "blob", "rig": {"name": "Blob", "kind": "object", "parts": [{"id": "body", "std": "hips", "joint": [0, -40], "shapes": [{"shape": "ellipse", "cx": 0, "cy": -40, "rx": 40, "ry": 40, "fill": "#5588aa"}]}]}, "scale": "huge"}], "beats": [{"who": "blob", "do": {"name": "wobble", "kind": "cycle", "length": 1, "channels": {"hips": {"rotate": "10*sin(tau*p)"}}}, "length": 3}]}
```

Rig format, motion format and saving: [[Manual/Agent/Building rigs and motions guide]]; retargeting: [[Manual/Agent/Rigs and motion guide#Retargeting]].

## Mixing levels

Escalate the beat, not the call: one L3 pose and one L2 number here, the rest L1.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "offscreen_left"}], "beats": [{"who": "fox", "do": "walk", "to": "left", "speed": "slow"}, {"who": "fox", "do": "pose", "length": 0.8, "pose": {"head": -12, "ear_r": -20}}, {"who": "rabbit", "do": "ear_flick", "start": "with_previous"}, {"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true, "wait": 0.3}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/mixed-levels.webp]]
*The fox walks in slowly, holds a listening pose, then gallops after the fleeing rabbit.*

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| who does what, where (edges, centre, another character), in what order | L1 | beats `do`, `to`, `start` |
| rough timing / pace / size | L1 | `wait`, `length`, `speed`, `scale` words |
| exact seconds, px positions, speed multiplier | L2 | numbers in the same fields |
| longer stride, bouncier hop, lean, more follow-through | L2 | `params` |
| a particular held pose or a reaction | L3 | `do: "pose"` + `pose` |
| a pose that changes within a beat | L3 | `keys` |
| a curved route or uneven speed | L3 | `path` + `speed_curve` |
| depth planes, who is in front where they overlap | L2 | `layers`, `layer`, `above` / `below` ([[Manual/Agent/Layers and stacking guide#Cutout planes]]) |
| a character the library lacks | L4 | inline `rig`, then `save_rig` |
| a movement the library lacks | L4 | inline `do` motion, then `save_motion` |

## Errors and stepping down

Errors name the bad field, the allowed values and the level that can say it.

```json animate_puppets error
{"recipe": "cutout", "characters": [{"id": "fox", "rig": "fox"}], "beats": [{"who": "fox", "do": "prowl", "to": "right"}]}
```

> beats[0].do: unknown motion 'prowl'; one of walk, run, gallop, ... A held / keyed pose is L3 (do pose); a new motion is L4 (about=motion), saved with action=save_motion to use its name at L1

Fix: `walk`, `"speed": "slow"`. A key in the wrong place says where it belongs (`characters[0].expression: a beat key; on a character use face`). An error in an L2-L4 value adds `Simpler, if <field> is not what the request needs: ...` with the L1 example.

## Finishing

- Vector (SVG, default) results are final as they are.
- Raster results are drafts; the result's `Draft render` line names the final call. `paper` has no SVG filter, so its final stays raster: `replace` the draft.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "effects": ["paper"], "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}]}
```

When the draft is right, render the same call once more with `quality` final into the same item:

```json animate_puppets
{"recipe": "cutout", "quality": "final", "replace": "<gallery_id>", "scenery": "meadow", "effects": ["paper"], "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}]}
```

![[Manual/Attachments/Agent/Cutout animation guide/final-paper.webp]]
*The final: paper texture over the chase (the draft looks the same, smaller).*

- `replace` (id, `gallery:<id>` or wiki path) keeps item, links, file type and renders exactly what it is sent: the edited spec file (`from_workspace`) or a whole inline spec; an omitted field is gone. A draft line `raster only because drafts with effects are raster` (effects with an SVG filter: glow, blur ...): final WITHOUT replace (a new SVG item), then trash the draft.
- A still frame instead of an animation: `"still": true` (where the beats end) or `"still": <seconds>`.
- In a video: use the Gallery id as an edit_video animation clip (`{"visual": {...}}` clip fields are flat) or `src: "gallery:<gallery_id>"`.

## Related

- [[Manual/Agent/Animation guide]]: the hub.
- Verified examples, one feature per ladder: [[Manual/Agent/Cutout examples cast and places]], [[Manual/Agent/Cutout examples beats and timing]] (`about=cutout_examples`).
- [[Manual/Agent/Rigs and motion guide]], [[Manual/Agent/Building rigs and motions guide]] (L4), [[Manual/Agent/Guides/Using library assets]].
- [[Manual/Agent/Faces and lip sync guide]], [[Manual/Agent/IK and physics guide]], [[Manual/Agent/Camera and sound guide]], [[Manual/Agent/Effects and style guide]], [[Manual/Agent/Layers and stacking guide#Cutout planes]].
- [[Manual/Agent/Storyboard and Adjust guide]], [[Manual/Agent/Storyboard to video guide]].
