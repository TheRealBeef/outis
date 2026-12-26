---
area: visuals
title: Rigs examples building your own
summary: "Verified L4 examples to copy: a rig of your own tried inline in one cutout call, saved and used by name, a prop rig with an emitter part and a swap drawing, a rig and a clip written in python with outis_anim and saved from the workspace, the self-check, versions, Trash and restore."
aliases: [Own rig examples, Build rig examples, save_rig examples]
---
# Rigs examples building your own

Verified L4 examples to copy: a rig of your own tried inline in one cutout call, saved and used by name, a prop rig with an emitter part and a swap drawing, a rig and a clip written in python with outis_anim and saved from the workspace, the self-check, versions, Trash and restore.

Each section starts from the nearest library item (L1) and raises only what the library lacks to L4. Every call ran through `animate_puppets` (python through the sandbox helper) and its frames were checked (tests/gallery/visuals/test_rigs_examples.py). Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples building your own#<Section>`. Every key: [[Manual/Agent/Building rigs and motions guide]]. Own motion clips: [[Manual/Agent/Rigs examples own motions]].

## A rig of your own

A boxy robot that walks across the stage and waves, for a children's story about machines.

L1. Shows: the nearest library body (a person) on the built-in walk and wave: check this first.
Gotcha: building is the last step; a library rig with `colours` or `base` (L2-L3) often says it.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "bot", "rig": "person", "at": "left", "scale": "huge"}], "beats": [{"who": "bot", "do": "walk", "to": "right"}, {"who": "bot", "do": "wave"}]}
```

L4. Shows: the rig dict straight in the character's `rig`: one try renders it and names the clip joints it lacks (`walk on Robot: no foot_l ... (skipped)`). Parts: `std` = the standard joint it plays, `joint` = pivot, far side z < 0, near side z > 0; feet at y = 0, facing right, y up is negative.
Gotcha: shapes are in rig coordinates, not relative to the part's joint; a capsule from the shoulder pivot down is `a: [x, -144], b: [x, -118]`, not `a: [0, 0]`.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "bot", "rig": {"name": "Robot", "kind": "biped", "unit": 80, "colours": {"metal": "#9aa7b8", "dark": "#5d6878", "light": "#5fe0ff"}, "line": {"colour": "#2a3038", "width": 2}, "parts": [{"id": "thigh_l", "std": "leg_upper_l", "parent": "hips", "joint": [-6, -80], "z": -3, "shapes": [{"shape": "capsule", "a": [-6, -80], "b": [-6, -44], "r": 9, "fill": "$dark"}]}, {"id": "shin_l", "std": "leg_lower_l", "parent": "thigh_l", "joint": [-6, -44], "z": -3, "shapes": [{"shape": "capsule", "a": [-6, -44], "b": [-6, -8], "r": 8, "fill": "$dark"}, {"shape": "ellipse", "cx": 2, "cy": -5, "rx": 15, "ry": 5, "fill": "$dark"}]}, {"id": "thigh_r", "std": "leg_upper_r", "parent": "hips", "joint": [6, -80], "z": 3, "shapes": [{"shape": "capsule", "a": [6, -80], "b": [6, -44], "r": 9, "fill": "$metal"}]}, {"id": "shin_r", "std": "leg_lower_r", "parent": "thigh_r", "joint": [6, -44], "z": 3, "shapes": [{"shape": "capsule", "a": [6, -44], "b": [6, -8], "r": 8, "fill": "$metal"}, {"shape": "ellipse", "cx": 14, "cy": -5, "rx": 15, "ry": 5, "fill": "$metal"}]}, {"id": "upper_arm_l", "std": "arm_upper_l", "parent": "chest", "joint": [-4, -144], "z": -4, "shapes": [{"shape": "capsule", "a": [-4, -144], "b": [-4, -118], "r": 7, "fill": "$dark"}]}, {"id": "forearm_l", "std": "arm_lower_l", "parent": "upper_arm_l", "joint": [-4, -118], "z": -4, "shapes": [{"shape": "capsule", "a": [-4, -118], "b": [-4, -94], "r": 6, "fill": "$dark"}, {"shape": "circle", "cx": -4, "cy": -92, "r": 7, "fill": "$light"}]}, {"id": "upper_arm_r", "std": "arm_upper_r", "parent": "chest", "joint": [4, -144], "z": 4, "shapes": [{"shape": "capsule", "a": [4, -144], "b": [4, -118], "r": 7, "fill": "$metal"}]}, {"id": "forearm_r", "std": "arm_lower_r", "parent": "upper_arm_r", "joint": [4, -118], "z": 4, "shapes": [{"shape": "capsule", "a": [4, -118], "b": [4, -94], "r": 6, "fill": "$metal"}, {"shape": "circle", "cx": 4, "cy": -92, "r": 7, "fill": "$light"}]}, {"id": "hips", "std": "hips", "joint": [0, -80], "shapes": [{"shape": "poly", "points": [[-24, -98], [24, -98], [24, -74], [-24, -74]], "fill": "$metal"}]}, {"id": "chest", "std": "chest", "parent": "hips", "joint": [0, -98], "shapes": [{"shape": "poly", "points": [[-28, -150], [30, -150], [30, -98], [-28, -98]], "fill": "$metal"}, {"shape": "circle", "cx": 14, "cy": -126, "r": 6, "fill": "$light"}]}, {"id": "head", "std": "head", "parent": "chest", "joint": [2, -150], "shapes": [{"shape": "poly", "points": [[-20, -192], [26, -192], [26, -154], [-20, -154]], "fill": "$metal"}, {"shape": "circle", "cx": 14, "cy": -174, "r": 6, "fill": "$light"}, {"shape": "line", "points": [[2, -192], [2, -206]], "width": 3, "stroke": "$dark"}, {"shape": "circle", "cx": 2, "cy": -208, "r": 4, "fill": "$light"}]}]}, "at": "left", "scale": "huge"}], "beats": [{"who": "bot", "do": "walk", "to": "right"}, {"who": "bot", "do": "wave"}]}
```

L4. Shows: `save_rig` with the same dict once it looks right.
Gotcha: a second `save_rig` with the same name adds a version (kept on its wiki page); it never makes a second rig.

```json animate_puppets
{"action": "save_rig", "rig": {"name": "Robot", "kind": "biped", "unit": 80, "colours": {"metal": "#9aa7b8", "dark": "#5d6878", "light": "#5fe0ff"}, "line": {"colour": "#2a3038", "width": 2}, "parts": [{"id": "thigh_l", "std": "leg_upper_l", "parent": "hips", "joint": [-6, -80], "z": -3, "shapes": [{"shape": "capsule", "a": [-6, -80], "b": [-6, -44], "r": 9, "fill": "$dark"}]}, {"id": "shin_l", "std": "leg_lower_l", "parent": "thigh_l", "joint": [-6, -44], "z": -3, "shapes": [{"shape": "capsule", "a": [-6, -44], "b": [-6, -8], "r": 8, "fill": "$dark"}, {"shape": "ellipse", "cx": 2, "cy": -5, "rx": 15, "ry": 5, "fill": "$dark"}]}, {"id": "thigh_r", "std": "leg_upper_r", "parent": "hips", "joint": [6, -80], "z": 3, "shapes": [{"shape": "capsule", "a": [6, -80], "b": [6, -44], "r": 9, "fill": "$metal"}]}, {"id": "shin_r", "std": "leg_lower_r", "parent": "thigh_r", "joint": [6, -44], "z": 3, "shapes": [{"shape": "capsule", "a": [6, -44], "b": [6, -8], "r": 8, "fill": "$metal"}, {"shape": "ellipse", "cx": 14, "cy": -5, "rx": 15, "ry": 5, "fill": "$metal"}]}, {"id": "upper_arm_l", "std": "arm_upper_l", "parent": "chest", "joint": [-4, -144], "z": -4, "shapes": [{"shape": "capsule", "a": [-4, -144], "b": [-4, -118], "r": 7, "fill": "$dark"}]}, {"id": "forearm_l", "std": "arm_lower_l", "parent": "upper_arm_l", "joint": [-4, -118], "z": -4, "shapes": [{"shape": "capsule", "a": [-4, -118], "b": [-4, -94], "r": 6, "fill": "$dark"}, {"shape": "circle", "cx": -4, "cy": -92, "r": 7, "fill": "$light"}]}, {"id": "upper_arm_r", "std": "arm_upper_r", "parent": "chest", "joint": [4, -144], "z": 4, "shapes": [{"shape": "capsule", "a": [4, -144], "b": [4, -118], "r": 7, "fill": "$metal"}]}, {"id": "forearm_r", "std": "arm_lower_r", "parent": "upper_arm_r", "joint": [4, -118], "z": 4, "shapes": [{"shape": "capsule", "a": [4, -118], "b": [4, -94], "r": 6, "fill": "$metal"}, {"shape": "circle", "cx": 4, "cy": -92, "r": 7, "fill": "$light"}]}, {"id": "hips", "std": "hips", "joint": [0, -80], "shapes": [{"shape": "poly", "points": [[-24, -98], [24, -98], [24, -74], [-24, -74]], "fill": "$metal"}]}, {"id": "chest", "std": "chest", "parent": "hips", "joint": [0, -98], "shapes": [{"shape": "poly", "points": [[-28, -150], [30, -150], [30, -98], [-28, -98]], "fill": "$metal"}, {"shape": "circle", "cx": 14, "cy": -126, "r": 6, "fill": "$light"}]}, {"id": "head", "std": "head", "parent": "chest", "joint": [2, -150], "shapes": [{"shape": "poly", "points": [[-20, -192], [26, -192], [26, -154], [-20, -154]], "fill": "$metal"}, {"shape": "circle", "cx": 14, "cy": -174, "r": 6, "fill": "$light"}, {"shape": "line", "points": [[2, -192], [2, -206]], "width": 3, "stroke": "$dark"}, {"shape": "circle", "cx": 2, "cy": -208, "r": 4, "fill": "$light"}]}]}}
```

L2. Shows: the saved name in any later call, with numbers like any library rig (`params` `bounce`, `speed`).
Gotcha: after saving, never paste the dict again; the name keeps every call on the same version.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "bot", "rig": "Robot", "at": "left", "scale": "huge", "params": {"bounce": 0.3}}], "beats": [{"who": "bot", "do": "walk", "to": "right", "speed": "slow"}, {"who": "bot", "do": "wave"}]}
```

## A prop with steam and a rattling lid

A kettle on the boil: steam puffs from the spout and the lid rattles.

L1. Shows: a library item with an emitter plays its motion by name (`house` steams from its chimney).
Gotcha: a prop rig needs a part with `emit` for `rain` / `snow` / `steam` to show anything (noted otherwise).

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "home", "rig": "house", "at": "centre"}], "beats": [{"who": "home", "do": "steam", "length": 3}]}
```

L4. Shows: an object rig with an emitter part (`emit` with L2 numbers: `copies`, `distance` = how far the puffs rise in drawn heights) and a lid part with a `swaps` drawing (`up`, the lid lifted).
Gotcha: the emitter part's own drawing is one puff at the start of its path; the engine makes the copies, so draw one, not a column.

```json animate_puppets
{"action": "save_rig", "rig": {"name": "Kettle", "kind": "object", "unit": 60, "colours": {"steel": "#c9d3dd", "dark": "#4a5563", "spout": "#aab6c2"}, "line": {"colour": "#2a3038", "width": 2}, "parts": [{"id": "body", "std": "body", "joint": [0, -40], "shapes": [{"shape": "ellipse", "cx": 0, "cy": -40, "rx": 50, "ry": 40, "fill": "$steel"}, {"shape": "capsule", "a": [40, -40], "b": [70, -70], "r": 9, "r2": 5, "fill": "$spout"}]}, {"id": "lid", "std": "lid", "parent": "body", "joint": [-20, -78], "shapes": [{"shape": "ellipse", "cx": 0, "cy": -80, "rx": 26, "ry": 7, "fill": "$dark"}, {"shape": "circle", "cx": 0, "cy": -90, "r": 6, "fill": "$dark"}], "swaps": {"up": {"shapes": [{"shape": "ellipse", "cx": 0, "cy": -92, "rx": 26, "ry": 7, "rotate": -12, "fill": "$dark"}, {"shape": "circle", "cx": 2, "cy": -102, "r": 6, "fill": "$dark"}]}}}, {"id": "puff", "parent": "body", "joint": [72, -74], "emit": {"preset": "steam", "copies": 4, "distance": 2.5}, "shapes": [{"shape": "circle", "cx": 74, "cy": -84, "r": 9, "fill": "#ffffff", "opacity": 0.8}]}]}}
```

L4. Shows: `steam` by name on the saved kettle, plus an inline layer clip whose `swap` keys flip the lid drawing (`""` = the part's own drawing; `step` eases for a snap).
Gotcha: a swap name must exist on that part (`swaps`); a missing one is an error naming the part's drawings.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "k", "rig": "Kettle", "at": "centre", "scale": "huge"}], "beats": [{"who": "k", "do": "steam", "length": 3}, {"who": "k", "do": {"name": "Lid rattle", "kind": "cycle", "length": 0.3, "additive": true, "channels": {"lid": {"swap": [[0, ""], [0.5, "up", "step"], [1, ""]], "rotate": "4*sin(tau*p)"}}}, "start": "with_previous", "layer": "add", "length": 3}]}
```

## A rig and a clip from python

A sunflower that turns to follow the sun, built in code.

L4. Shows: outis_anim `Rig` (parts, shapes, `ground()` stands it on y = 0) and `Motion` (`keys` for the lean, `expr` with `wave` for a leaf flutter), each `.save()` writing a JSON file in the chat folder; run with the python tool.
Gotcha: `save()` only writes the file; nothing is saved in Outis until `save_rig` / `save_motion` with `from_workspace`.

```python
from outis_anim import Motion, Rig, wave

r = Rig("Sunflower", kind="plant", colours={"stem": "#4f8a3a", "petal": "#f6c431", "seed": "#6b4226"})
r.part("stem", [0, 0], std="stem_1").rect(-5, -160, 10, 160, "$stem")
r.part("leaf", [0, -70], parent="stem", std="leaf").ellipse(22, -78, 24, 9, "$stem", rotate=-25)
r.part("head", [0, -160], parent="stem", std="bloom").circle(0, -172, 34, "$petal").circle(0, -172, 16, "$seed")
r.ground()
print(r.save())

m = Motion("Follow the sun", kind="once", length=3, description="the flower leans slowly from left to right")
m.keys("stem_1", "rotate", [[0, -15], [1, 15, "in_out"]])
m.expr("leaf", "rotate", wave(8, turns=3, param="amp"))
print(m.save())
```

L4. Shows: `from_workspace` saves each file under the name inside it.
Gotcha: pass the file name `save()` printed; a wrong name is `from_workspace: <file> not found.`

```json animate_puppets
{"action": "save_rig", "from_workspace": "sunflower.rig.json"}
```

```json animate_puppets
{"action": "save_motion", "from_workspace": "follow_the_sun.motion.json"}
```

L1. Shows: both names at L1, the sunflower beside a library sun.
Gotcha: a plant's rest is `sway`; the beat plays the turn once, then it sways in its last pose only if the clip has `hold`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "sun", "rig": "sun", "at": "right", "y": "25%"}, {"id": "flower", "rig": "Sunflower", "at": "centre", "scale": "huge"}], "beats": [{"who": "flower", "do": "Follow the sun"}]}
```

## Check, versions, Trash

Checking a saved rig and undoing a mistaken delete.

L4. Shows: `check_rig` draws the rig's check sheet (joints, parts, poses) and lists self-check findings.
Gotcha: findings about `asset.*`, views and style are for library assets (the asset prompt); for your own rig act on the joint, shape and contrast lines (here: a dark outline on a dark theme).

```json animate_puppets
{"action": "check_rig", "name": "Robot"}
```

L4. Shows: `delete_rig` moves a saved rig to the Trash, `restore_rig` brings it back with its versions.
Gotcha: a call using a deleted name fails (`unknown rig`) until it is restored.

```json find_visual
{"action": "delete", "kind": "rig", "name": "Kettle"}
```

```json find_visual
{"action": "restore", "kind": "rig", "name": "Kettle"}
```

## Related

- [[Manual/Agent/Building rigs and motions guide]]: every rig, part, shape and clip key.
- [[Manual/Agent/Rigs examples own motions]]: keyed one-shots, cycles, params, follow-through, body plans.
- [[Manual/Agent/Guides/Making assets]]: library assets in every art style.
