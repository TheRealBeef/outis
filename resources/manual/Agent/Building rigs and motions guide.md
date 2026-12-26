---
area: visuals
title: Building rigs and motions guide
summary: "Agent guide: building your own cutout rigs and motion clips (L4): every rig, part, shape and clip key, standard joints, emitters and glow, by_plan gaits, joint limits, python with outis_anim, saving, versions, Trash; every call runs as written."
aliases: [Rig building guide, Motion building guide, Own rig guide]
---
# Building rigs and motions guide

Agent guide: building your own cutout rigs and motion clips (L4): every rig, part, shape and clip key, standard joints, emitters and glow, by_plan gaits, joint limits, python with outis_anim, saving, versions, Trash; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Building rigs and motions guide#<Section>`. Formats: `animate_puppets` `about=rig`, `about=motion`. Library rigs, params, recolouring and `map` (L1-L3) come first: [[Manual/Agent/Rigs and motion guide]].

## Procedure

1. Check the library first (`list_rigs`, `list_motions`; a library rig with `base` or a built-in clip with `params` may say it: [[Manual/Agent/Rigs and motion guide]]).
2. Copy the nearest item: `show_rig` / `show_motion` with its name prints the full JSON.
3. A rig: write it in a character's `rig` to try it in one cutout call (the result names missing clip joints), then `action=save_rig` ([[#L4 build a rig]]). A new library item in every style is the asset prompt instead (`about=guide_assets`).
4. A clip: write it in a beat's `do` to try it, then `action=save_motion` ([[#L4 write a motion clip]]).
5. Long data or computed keys: python with outis_anim, then `from_workspace` ([[#L4 rig and motion in python]]).
6. From then on use the names at L1; organise them ([[Manual/Agent/Guides/Organising the Studio library]]).

## L4 build a rig

Rig: `{name, kind biped|quadruped|bird|plant|object|fish|snake|vehicle, unit (px = hip height; offsets and travel scale with it), root (part turned for whole-body moves), colours {slot: #rrggbb} (shapes use "$slot"), line {colour, width} (outline on every shape), parts [...], map {part id: standard joint}, gait (the clip it flees with, e.g. hop), merge_outline [part ids] (one outline, no seams), limits {joint: [min, max] deg | false} (bend range; library assets have them per plan), render {...} (outline, shading: about=rig), description, label, base / remove (from a library asset), asset / states / views / variants (library item metadata: about=guide_assets)}`.

Part: `{id, parent, joint [x, y] (pivot), std (standard joint it plays), z (draw order), lag (s follow-through), swing (0-1.5 share of the clip's turns; 0 holds it), length (bone px), rest (deg turned at rest), label, shapes | image {ref, crop, at, w, h} | sprite {ref, cols, rows, frame, at, w, h}, swaps {name: drawing} (eyes closed, mouths; clips pick them with swap), emit (rain | snow | steam | {preset, dir down|up, copies 1-6, period, distance, drift, grow, fade}: falling / rising copies), steady (keeps its angle while the root spins: a gloss)}`. Glow: parts `glow`, `glow_2` ... (flicker waves them).
- `std`: `hips` (root), `spine` / `chest`, `neck`, `head`, `jaw`, `arm_upper_l|r`, `arm_lower_l|r`, `hand_l|r`, `leg_upper_l|r`, `leg_lower_l|r`, `foot_l|r`, `tail_1..6`, `ear_l|r`, `wing_l|r`, `wing_tip_l|r`, `stem_1..6`, `leaf`, `bloom`, `hair`, `prop`, objects `body`, `lid`, `door`, `screen`, `handle`, `wheel_1..4`, fish `fin_l|r`, `fin_top`, faces `eye_l|r`, `brow_l|r`, `mouth`, `pupil_l|r`, `lid_l|r`, `cheek_l|r`. `_r` = near side (z > 0), `_l` = far side (z < 0); four-legged: front legs `arm_*`, hind legs `leg_*`.
- Shapes: `ellipse {cx, cy, rx, ry, rotate}`, `circle {cx, cy, r}`, `capsule {a, b, r, r2}` (tapered limb), `poly {points, smooth, holes}`, `line {points, width}`, `path {d}`; each `fill` (a colour or `"$slot"`), `stroke`, `stroke_width`, `opacity`.

A penguin (biped: body = hips, head, two flippers, two feet). To try a rig before saving, put the same dict in a character's `rig`; the result notes which clip joints it lacks. Save it:

```json animate_puppets
{"action": "save_rig", "rig": {"name": "Penguin", "kind": "biped", "unit": 70, "colours": {"coat": "#23272f", "belly": "#f4f1ea", "beak": "#f0a020", "feet": "#f0a020", "eye": "#ffffff"}, "line": {"colour": "#101218", "width": 2}, "parts": [{"id": "foot_far", "std": "leg_upper_l", "parent": "body", "joint": [2, -8], "z": -1, "shapes": [{"shape": "ellipse", "cx": 12, "cy": -4, "rx": 14, "ry": 5, "fill": "$feet"}]}, {"id": "body", "std": "hips", "joint": [0, -30], "shapes": [{"shape": "ellipse", "cx": 0, "cy": -58, "rx": 34, "ry": 54, "fill": "$coat"}, {"shape": "ellipse", "cx": 10, "cy": -52, "rx": 21, "ry": 42, "fill": "$belly"}]}, {"id": "head", "std": "head", "parent": "body", "joint": [4, -100], "shapes": [{"shape": "circle", "cx": 6, "cy": -122, "r": 24, "fill": "$coat"}, {"shape": "poly", "points": [[26, -126], [46, -120], [26, -114]], "fill": "$beak"}, {"shape": "circle", "cx": 16, "cy": -128, "r": 5, "fill": "$eye"}, {"shape": "circle", "cx": 18, "cy": -128, "r": 2.5, "fill": "#101218"}]}, {"id": "flipper_far", "std": "arm_upper_l", "parent": "body", "joint": [-2, -88], "z": -2, "shapes": [{"shape": "capsule", "a": [-2, -88], "b": [-8, -44], "r": 9, "r2": 4, "fill": "$coat"}]}, {"id": "flipper", "std": "arm_upper_r", "parent": "body", "joint": [4, -88], "z": 2, "shapes": [{"shape": "capsule", "a": [4, -88], "b": [0, -44], "r": 9, "r2": 4, "fill": "$coat"}]}, {"id": "foot", "std": "leg_upper_r", "parent": "body", "joint": [8, -8], "z": 1, "shapes": [{"shape": "ellipse", "cx": 18, "cy": -4, "rx": 14, "ry": 5, "fill": "$feet"}]}]}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "pen", "rig": "Penguin", "at": "left", "scale": "large"}], "beats": [{"who": "pen", "do": "walk", "to": "right", "speed": "slow"}]}
```

![[Manual/Attachments/Agent/Building rigs and motions guide/penguin-inline.webp]]
*The penguin rig walking: feet on the ground, far flipper and foot behind the body.*

Checks: every limb has a `std` (or a `map`), near / far sides have opposite z, the feet bottom sits at y = 0, the body faces right. List order is free when every `parent` exists. A picture instead of shapes: [[Manual/Agent/Auto-rig and motion from video guide]].

## L4 write a motion clip

Clip: `{name, kind cycle|once, length (s), travel (rig units per cycle; feet stay planted, stepping at the pace the legs need), advance [[u, share]] (how the travel spreads over a one-shot or a cycle), additive (a layer on top of another beat), for [rig kinds], for_joints [joints] (also any rig that has them all, e.g. `wing_l` + `wing_r`), blend (s), hold (a one-shot's last pose stays), description, params {name: {default, min, max}}, channels {joint: {prop: keys | expression}}, by_kind {rig kind: channels}, by_plan {plan: {use (another clip), length, travel, contacts, advance, params {name: default}, channels}}, follow [{chain, delay, gain}], contacts {joint: [[u0, u1]]}}`.
- joint: a standard joint, a part id or `root` (whole body: `x`, `y` in rig units, y down, `rotate`; prop clips also `spin` (turns about the drawing's centre) and `pulse` (grows about it)).
- prop: `rotate` (deg, + clockwise), `x`, `y`, `scale`, `scale_x` / `scale_y` (squash of that part's own drawing), `swap` (drawing name, `""` = default), `z`.
- keys `[[u, value, ease], ...]` with u = phase 0-1 and ease `linear`, `in`, `out`, `in_out`, `step`, `back`, `bounce`, `expo`; in a cycle the last key equals the first. Or an expression of `p` (phase), `t`, `dur` and params: `"14*stride*sin(tau*p)"` (whole turns of p loop seamlessly).

A waddle for any biped: the body rocks, legs swing, flippers flap a little, a small bob. Save it, then it is a name (try one first by putting the dict in a beat's `do`):

```json animate_puppets
{"action": "save_motion", "motion": {"name": "Waddle", "kind": "cycle", "length": 0.8, "travel": 0.6, "description": "side-to-side waddle: body rocks, short leg swings, small bob", "channels": {"hips": {"rotate": "7*amp*sin(tau*p)"}, "root": {"y": "-0.04*bounce*abs(sin(tau*p))"}, "leg_upper_l": {"rotate": "-16*stride*sin(tau*p)"}, "leg_upper_r": {"rotate": "16*stride*sin(tau*p)"}, "arm_upper_l": {"rotate": "-10*amp*sin(tau*p)"}, "arm_upper_r": {"rotate": "12*amp*sin(tau*p + 0.25)"}, "head": {"rotate": [[0, 0], [0.25, -4], [0.75, 4], [1, 0]]}}, "contacts": {"leg_upper_l": [[0.5, 1.0]], "leg_upper_r": [[0.0, 0.5]]}}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "pen", "rig": "Penguin", "at": "left"}, {"id": "kid", "rig": "person", "at": "left_edge"}], "beats": [{"who": "pen", "do": "Waddle", "to": "right"}, {"who": "kid", "do": "Waddle", "to": "centre", "start": "with_previous", "speed": 0.6, "params": {"amp": 1.4}}]}
```

![[Manual/Attachments/Agent/Building rigs and motions guide/waddle-by-name.webp]]
*The saved Waddle by name on the penguin and on a person (slower, wider).*

One-shots: `kind: "once"`, `length` = the whole move. Follow-through down a chain: `follow [{chain: ["tail_1", "tail_2", "tail_3"], delay: 0.08, gain: 1.2}]`. One clip, several gaits: `by_plan` gives each body plan its own timing or channels, or `use` another clip (the built-in `walk` uses `hop` for hopping animals).

## L4 rig and motion in python

For long rigs or computed keys, build in the sandbox with outis_anim (`Rig`, `Motion`, `wave`, `keys_from`; `outis_anim.help()` lists all), `.save()` writes `<name>.rig.json` / `<name>.motion.json`, then save from the workspace. Run with the python tool:

```python
from outis_anim import Motion, Rig, keys_from, wave
import math

m = Motion("Head bob", kind="cycle", length=0.6, description="nods to a beat")
m.expr("head", "rotate", wave(20, param="amp"))          # 20*amp*sin(tau*(1*p + 0))
m.keys("chest", "rotate", keys_from(lambda u: 4 * math.sin(2 * math.pi * u), n=8))
m.follow(["head", "ear_r"], delay=0.1, gain=1.3)
print(m.save())                                           # head_bob.motion.json

r = Rig("Snowman", kind="object", colours={"snow": "#f4f7fb", "coal": "#22252b", "carrot": "#f08a24"})
r.part("base", [0, -40], std="hips").circle(0, -40, 40, "$snow")
r.part("middle", [0, -95], parent="base", std="chest").circle(0, -105, 30, "$snow")
r.part("head", [0, -135], parent="middle", std="head").circle(0, -152, 22, "$snow")
r.circle(8, -158, 3, "$coal").poly([[18, -152], [40, -148], [18, -146]], "$carrot")
print(r.save())                                           # snowman.rig.json
```

```json animate_puppets
{"action": "save_motion", "from_workspace": "head_bob.motion.json"}
```

```json animate_puppets
{"action": "save_rig", "from_workspace": "snowman.rig.json"}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "snowy", "rig": "Snowman", "at": "centre", "scale": "large"}], "beats": [{"who": "snowy", "do": "Head bob", "times": 4}]}
```

![[Manual/Attachments/Agent/Building rigs and motions guide/python-snowman.webp]]
*The python-built Snowman plays its saved Head bob: the head tips back and forth on each beat (carrot up, then down).*

Its middle has no tail, so `map` lends `tail_wag`'s tail joint to it and the body wiggles:

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "snowy", "rig": "Snowman", "at": "centre", "scale": "large"}], "beats": [{"who": "snowy", "do": "tail_wag", "length": "medium", "map": {"tail_1": "middle"}}]}
```

## Saved items

Every `save_rig` / `save_motion` with the same name adds a version (wiki pages `Templates/Rigs/<name>`, `Templates/Motions/<name>`). `delete_rig` / `delete_motion` move one to the Trash, `restore_rig` / `restore_motion` bring it back. Folders, tags, collections: [[Manual/Agent/Guides/Organising the Studio library]].

```json find_visual
{"action": "delete", "kind": "motion", "name": "Head bob"}
```

```json find_visual
{"action": "restore", "kind": "motion", "name": "Head bob"}
```

## When to escalate

Everything here is L4. Before writing one, check the lower levels: `params` (L2), `base` recolour or `map` (L3), a held pose or keys on one beat (L3, Cutout animation guide). Build when the library has no item of that kind of body, or no clip with that rhythm; save it so the next call is L1.

## Errors and stepping down

```json animate_puppets error
{"action": "save_rig", "rig": {"name": "Bad", "parts": [{"id": "a", "parent": "zz", "joint": [0, 0], "shapes": []}]}}
```

> Invalid rig: parts[0].parent: no part 'zz'; parts: a

```json animate_puppets error
{"action": "save_motion", "motion": {"name": "Bad", "kind": "cycle", "channels": {"head": {"rotate": "sin(tau*q)"}}}}
```

> Invalid motion: channels.head.rotate: expression 'sin(tau*q)': unknown name 'q'; allowed: numbers, amp bounce dur energy lean overlap p speed stride t, ...

- Unknown keys are errors that list the allowed ones, with a did-you-mean (`colour: unknown rig key; use asset, base, colours, ...; did you mean 'colours'?`; also `unknown part key`, `unknown motion key`).
- `from_workspace: <file> not found.`: run the python first, then pass the file it printed.
- A built rig that looks wrong in motion: compare with `show_rig fox` (joints, z, std names) before adding more parts; often a library rig with `base` is closer.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Rigs and motion guide]]: library rigs and motions, params, recolour, map, retargeting.
- [[Manual/Agent/Cutout animation guide]]: beats and levels.
- [[Manual/Agent/Guides/Using library assets]], [[Manual/Agent/Guides/Making assets]].
- [[Manual/Agent/Faces and lip sync guide]]: the face parts a talking rig needs.
- [[Manual/Agent/Auto-rig and motion from video guide]]: a rig from a picture, a clip from a video.
- [[Manual/Agent/Rigs examples building your own]], [[Manual/Agent/Rigs examples own motions]]: verified L4 examples to copy.
