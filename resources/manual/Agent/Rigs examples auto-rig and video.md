---
area: visuals
title: Rigs examples auto-rig and video
summary: "Verified examples to copy, level by level: a picture of one character cut into a saved rig (check without saving, the body kind, joints you place, facing, the vision and mask switches), the auto rig acting on library motions and rendered final, a motion clip from tracked poses (cycle, start and end), pose files edited in python, the captured clip on a library rig."
aliases: [Auto-rig examples, Motion from video examples, Mocap examples]
---
# Rigs examples auto-rig and video

Verified examples to copy, level by level: a picture of one character cut into a saved rig (check without saving, the body kind, joints you place, facing, the vision and mask switches), the auto rig acting on library motions and rendered final, a motion clip from tracked poses (cycle, start and end), pose files edited in python, the captured clip on a library rig.

Each section is one request, L1 first, then one part raised a level. Every call marked runnable ran through `animate_puppets` with a test picture of a fox and a test pose file of a side-on walk, and its frames were checked (tests/gallery/visuals/test_rigs_examples.py); calls that track a real video need the sandbox's pose model and are shown, not run there. `<picture_id>` is your picture's Gallery id, `<gallery_id>` the render to replace. Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples auto-rig and video#<Section>`. The guide: [[Manual/Agent/Auto-rig and motion from video guide]].

## A rig from a picture

The user's drawing of their fox mascot (side view, plain background) should walk in an animation.

L1. Shows: `auto_rig` with `save: false` looks only: the joints it found (with parents) and a check picture with the bones drawn.
Gotcha: saving on the first try keeps bad joints in the rig; look at the check picture (`inspect_media` on its id) first.

```json animate_puppets
{"action": "auto_rig", "image_id": "<picture_id>", "name": "Mascot fox", "save": false}
```

L2. Shows: `kind` tells it the body (here `quadruped`) instead of guessing from the shape; `facing` says which way the drawing looks; without `save: false` it saves.
Gotcha: a front-view picture becomes a puppet that still walks side-on; ask for a side view when you can.

```json animate_puppets
{"action": "auto_rig", "image_id": "<picture_id>", "name": "Mascot fox", "kind": "quadruped", "facing": "right"}
```

L3. Shows: `joints` you place after looking (`"NN%"` of the picture, px or position words), standard names; parents follow the standard tree. `vision: false` skips the vision model's guess, `refine: false` the mask model's edge trim (both on by default when installed).
Gotcha: the joints you give are the whole skeleton (the result says `parts from your joints`): list every one, far legs too, or the rig has only those parts and the walk skips the rest (noted).

```json animate_puppets
{"action": "auto_rig", "image_id": "<picture_id>", "name": "Mascot fox", "kind": "quadruped", "vision": false, "refine": false, "joints": [{"name": "hips", "x": "43%", "y": "53%"}, {"name": "chest", "x": "57%", "y": "53%"}, {"name": "neck", "x": "60%", "y": "49%"}, {"name": "head", "x": "62%", "y": "45%"}, {"name": "tail_1", "x": "38%", "y": "50%"}, {"name": "leg_upper_r", "x": "43%", "y": "56%"}, {"name": "leg_lower_r", "x": "43%", "y": "66%"}, {"name": "arm_upper_r", "x": "57%", "y": "56%"}, {"name": "arm_lower_r", "x": "57%", "y": "66%"}, {"name": "leg_upper_l", "x": "44%", "y": "56%"}, {"name": "leg_lower_l", "x": "44%", "y": "66%"}, {"name": "arm_upper_l", "x": "58%", "y": "56%"}, {"name": "arm_lower_l", "x": "58%", "y": "66%"}]}
```

## The auto rig acting

The mascot walks on and looks round, then the final for the user's page.

L1. Shows: the saved auto rig by name on library motions, like any rig.
Gotcha: a rig cut from a picture renders raster (WebP; the draft is 853 x 480 at 12 fps) and shows seams at the joints mid-stride; a library rig (`list_rigs`) animates cleaner when one fits.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "mascot", "rig": "Mascot fox", "at": "left"}], "beats": [{"who": "mascot", "do": "walk", "to": "centre"}, {"who": "mascot", "do": "look_around"}]}
```

L2. Shows: the same call with `quality: "final"` and `replace` into the draft's item, as its `Draft render` line says for a raster-only rig.
Gotcha: a final without `replace` makes a second Gallery item; with a picture rig the final stays WebP (it never becomes SVG).

```json animate_puppets
{"recipe": "cutout", "quality": "final", "replace": "<gallery_id>", "scenery": "meadow", "characters": [{"id": "mascot", "rig": "Mascot fox", "at": "left"}], "beats": [{"who": "mascot", "do": "walk", "to": "centre"}, {"who": "mascot", "do": "look_around"}]}
```

## A motion from a video

The user's phone clip of themselves walking past, side-on, as a walk for every person in the story.

L1. Shows: `motion_from_video` with the clip (in this chat's folder) and a name: the pose model tracks it in the sandbox and writes `walk.pose.json` beside it.
Gotcha: the clip must show one person, side-on, whole body; a front-on or cropped clip tracks badly.

```json animate_puppets
{"action": "motion_from_video", "video": "walk.mp4", "name": "My walk"}
```

L2. Shows: `start` / `end` (seconds of the clip used), `fps`, `cycle: true` (loop one step), `subject: "quadruped"` for an animal (best effort).
Gotcha: trim to steady steps; the first and last steps (speeding up, stopping) make a lumpy loop.

```json animate_puppets
{"action": "motion_from_video", "video": "dog.mp4", "name": "Dog trot", "subject": "quadruped", "start": 1.5, "end": 4, "fps": 24, "cycle": true}
```

L3. Shows: `pose` reuses tracked poses (no second tracking run); `cycle: "auto"` finds one step and loops it (the result names `one cycle = ...s`).
Gotcha: `pose` and `video` together is one too many; give the pose file once it exists.

```json animate_puppets
{"action": "motion_from_video", "pose": "walk.pose.json", "name": "My walk", "cycle": "auto"}
```

L4. Shows: the pose file edited in python (17 MoveNet joints per frame, `[x, y, score]`): low scores on shaky wrists so they are filled from their neighbours, then built from the cleaned file.
Gotcha: keep the file's shape (`frames` of 17 rows); drop a joint's score, never delete its row.

```python inputs=walk.pose.json
import json

doc = json.load(open("walk.pose.json"))
for row in doc["frames"]:
    for j in (9, 10):                    # wrist_l, wrist_r
        row[j][2] = min(row[j][2], 0.2)  # low score = filled from neighbours
json.dump(doc, open("walk_clean.pose.json", "w"))
print(len(doc["frames"]), "frames")
```

```json animate_puppets
{"action": "motion_from_video", "pose": "walk_clean.pose.json", "name": "My walk", "cycle": "auto"}
```

## The captured walk on a rig

The captured walk beside the library walk, to compare.

L1. Shows: the captured clip by name on a library person (yellow shirt) next to the built-in walk (red shirt, `y` nearer so they pass without overlapping).
Gotcha: a captured clip drives person joints; on a four-legged rig it plays with notes for the joints it lacks.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "me", "rig": "person", "at": "left"}, {"id": "you", "rig": "person", "at": "left_edge", "y": "86%", "colours": {"shirt": "#c0504d"}}], "beats": [{"who": "me", "do": "My walk", "to": "right"}, {"who": "you", "do": "walk", "to": "centre", "start": "with_previous"}]}
```

L2. Shows: library params on the captured clip (`stride`, `speed`) like any motion.
Gotcha: `speed` retimes the whole capture; a big change (over 2x) makes it look mechanical: capture again at the pace you want.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "me", "rig": "person", "at": "left"}], "beats": [{"who": "me", "do": "My walk", "to": "right", "speed": 1.3, "params": {"stride": 1.2}}]}
```

## Related

- [[Manual/Agent/Auto-rig and motion from video guide]]: procedure and every key.
- [[Manual/Agent/Rigs examples building your own]]: editing a saved rig (`show_rig`, `save_rig`).
- [[Manual/Agent/Rigs examples library and motions]]: library motions first.
