---
area: visuals
title: Auto-rig and motion from video guide
summary: "Agent guide: turn a picture of one character into a saved cutout rig (auto_rig: check picture, kind, joints you place) and a reference video into a saved motion clip (motion_from_video: video, subject, times, pose files, outis_anim.pose_track), then play them on any rig; every call runs as written."
aliases: [Auto-rig guide, Motion capture guide, Mocap guide]
---
# Auto-rig and motion from video guide

Agent guide: turn a picture of one character into a saved cutout rig (auto_rig: check picture, kind, joints you place) and a reference video into a saved motion clip (motion_from_video: video, subject, times, pose files, outis_anim.pose_track), then play them on any rig; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Auto-rig and motion from video guide#<Section>`. Field lists: `animate_puppets` `about=autorig`, `about=mocap`. Rig and clip formats: [[Manual/Agent/Rigs and motion guide]].

## Procedure

Auto-rig (picture -> rig):
1. Get a picture of one character, side view, whole body, on a plain or transparent background: generate it (`generate_image`), take the user's upload, or cut it out (`edit_image` `action=rembg`). Its Gallery id is the input.
2. `animate_puppets` `action=auto_rig` with `save: false`: you get the joints it found and a check picture with the bones drawn. Look at it (`inspect_media` on the check picture id when you see images).
3. Joints right -> call again without `save: false` (L1). Wrong body type -> add `kind` (L2). Joints off -> give `joints` yourself, in picture px, `"NN%"` of the picture or position words (L3).
4. The rig is saved under its `name`; play library motions on it at L1 ([[#L1 use the auto rig]]). Fine edits (z order, a crop, a joint, a part's `swing` or `lag`) -> `show_rig` / `save_rig` (L4, [[Manual/Agent/Building rigs and motions guide]]).

Motion from video (clip -> motion):
1. Put the reference video in this chat's folder (an upload, or a clip you cut with edit_video). Best: one person, side-on, whole body in frame, a few repeated steps.
2. `animate_puppets` `action=motion_from_video` with `video` and `name` (L1). Animals: `subject: "quadruped"` (best effort from the silhouette). Trim with `start` / `end`; loop with `cycle` (L2).
3. The pose model writes `<video>.pose.json` next to the video; later calls can reuse it with `pose` instead of `video` (L3, no second tracking run). Edit or compute poses in python with `outis_anim.pose_track` (L4).
4. The clip is saved as a motion; play it on any rig by name.

## L1 to L3 auto-rig a picture

First look without saving (the result lists each joint with its parent and links a check picture):

```json animate_puppets
{"action": "auto_rig", "image_id": "<picture_id>", "name": "Paper fox", "save": false}
```

Looks right: save it (L1). Here the picture is a side-view fox, so the kind is set too (L2; otherwise guessed from the shape):

```json animate_puppets
{"action": "auto_rig", "image_id": "<picture_id>", "name": "Paper fox", "kind": "quadruped"}
```

Joints off (a leg merged with the tail, a head joint on the ear)? Place them yourself after looking at the picture (L3). Names are standard joints; parents follow the standard tree; `x` / `y` are on the picture: px, `"NN%"` or position words:

```json animate_puppets
{"action": "auto_rig", "image_id": "<picture_id>", "name": "Paper fox", "kind": "quadruped", "joints": [{"name": "hips", "x": "43%", "y": "53%"}, {"name": "chest", "x": "57%", "y": "53%"}, {"name": "neck", "x": "60%", "y": "49%"}, {"name": "head", "x": "62%", "y": "45%"}, {"name": "tail_1", "x": "38%", "y": "50%"}, {"name": "leg_upper_r", "x": "43%", "y": "56%"}, {"name": "leg_lower_r", "x": "43%", "y": "66%"}, {"name": "arm_upper_r", "x": "57%", "y": "56%"}, {"name": "arm_lower_r", "x": "57%", "y": "66%"}, {"name": "leg_upper_l", "x": "44%", "y": "56%"}, {"name": "leg_lower_l", "x": "44%", "y": "66%"}, {"name": "arm_upper_l", "x": "58%", "y": "56%"}, {"name": "arm_lower_l", "x": "58%", "y": "66%"}]}
```

Other keys: `from_workspace` (a picture file in the chat folder instead of `image_id`), `facing` `left` | `right` (a left-facing picture is mirrored; guessed when left out), `vision: false` (skip the vision model's joint guess, silhouette only), `refine: false` (skip the mask model that trims each part's edge), `save: false` (look only).

Side views animate best (motions are side-on); a front view becomes a puppet that walks side-on. Parts are cut from the picture by the nearest bone, so overlapping limbs may need joints moved.

## L1 use the auto rig

It is an ordinary saved rig: library motions by name, at L1.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "paper", "rig": "Paper fox", "at": "left"}], "beats": [{"who": "paper", "do": "walk", "to": "centre"}, {"who": "paper", "do": "look_around"}]}
```

![[Manual/Attachments/Agent/Auto-rig and motion from video guide/auto-rig-walk.webp]]
*The Paper fox cut from a picture walks on the library walk (raster draft).*

A rig cut from a picture renders as a raster (WebP), so that call was a draft (853 x 480, 12 fps) and its final stays raster; once the motion is right, render the same call final into the same item (as its `Draft render` line says):

```json animate_puppets
{"recipe": "cutout", "quality": "final", "replace": "<gallery_id>", "scenery": "meadow", "characters": [{"id": "paper", "rig": "Paper fox", "at": "left"}], "beats": [{"who": "paper", "do": "walk", "to": "centre"}, {"who": "paper", "do": "look_around"}]}
```

## L1 to L3 motion from a video

L1, a person walking side-on (runs the pose model in the sandbox; up to 1800 frames):

```json animate_puppets norun
{"action": "motion_from_video", "video": "walk.mp4", "name": "My walk"}
```

L2: the part of the clip to use, frame rate, looping, and the subject (`biped` default; `quadruped` = an animal, built on the library walk / trot / gallop and retimed from the silhouette):

```json animate_puppets norun
{"action": "motion_from_video", "video": "dog.mp4", "name": "Dog trot", "subject": "quadruped", "start": 1.5, "end": 4, "fps": 24, "cycle": true}
```

L3: reuse the tracked poses (`walk.pose.json`, written next to the video by the first run; or one you edited) without tracking again:

```json animate_puppets
{"action": "motion_from_video", "pose": "walk.pose.json", "name": "My walk", "cycle": "auto"}
```

The result names the cycle it found (`one cycle = 1.00s`), the joints it drove (spine, neck, arm / leg upper + lower, root bounce, travel, foot contacts) and any low-confidence frames it filled.

## L4 pose files in python

L4: track in python (the sandbox has the model), change the keypoints, then build the clip from the file. A pose file holds `{fps, width, height, subject, frames: [[[x, y, score] x 17 MoveNet joints], ...]}` (nose, eyes, ears, shoulders, elbows, wrists, hips, knees, ankles; `_l` / `_r`).

```python norun
from outis_anim import pose_track
import json

path = pose_track("walk.mp4", start=0, end=4)["path"]   # -> walk.pose.json
doc = json.load(open(path))
for row in doc["frames"]:                          # e.g. drop shaky wrist points
    for j in (9, 10):                              # wrist_l, wrist_r
        row[j][2] = min(row[j][2], 0.2)            # low score = filled from neighbours
json.dump(doc, open("walk_clean.pose.json", "w"))
```

Then `{"action": "motion_from_video", "pose": "walk_clean.pose.json", "name": "My walk"}`. Building channels yourself from the angles: `Motion(...).save()` and `save_motion` ([[Manual/Agent/Building rigs and motions guide#L4 rig and motion in python]]).

## L1 play the captured motion

A captured clip plays on any rig with matching joints (person rigs best). Here the captured walk (blue) next to the library walk (red):

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "me", "rig": "person", "at": "left"}, {"id": "you", "rig": "person", "at": "left_edge", "colours": {"shirt": "#c0504d"}}], "beats": [{"who": "me", "do": "My walk", "to": "right"}, {"who": "you", "do": "walk", "to": "centre", "start": "with_previous"}]}
```

![[Manual/Attachments/Agent/Auto-rig and motion from video guide/captured-walk.webp]]
*The captured My walk (blue) beside the library walk (red).*

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| a rig from a clear side-view picture | L1 | `auto_rig` `image_id`, `name` (try `save: false` first) |
| the wrong body type guessed | L2 | `kind` biped / quadruped / bird / plant / object |
| joints in the wrong places | L3 | `joints [{name, x, y}]` |
| a part cut wrong, z order, a crop | L4 | `show_rig` then `save_rig` |
| a person's movement from a clip | L1 | `motion_from_video` `video`, `name` |
| part of the clip, an animal, looping | L2 | `start`, `end`, `fps`, `cycle`, `subject` |
| the same tracking again, edited | L3 | `pose` |
| keypoints changed in code | L4 | `outis_anim.pose_track`, then `pose` |

A library rig (`list_rigs`) usually animates better than an auto rig: check the library before cutting a picture.

## Errors and stepping down

```json animate_puppets error
{"action": "auto_rig", "name": "X"}
```

> auto_rig: image_id (a Gallery picture of one character) or from_workspace (a picture file). Example: {"action": "auto_rig", "image_id": "<id>", "name": "Fox"}

```json animate_puppets error
{"action": "motion_from_video", "name": "X"}
```

> motion_from_video: video (a clip in the chat folder) or pose (a .pose.json). Example: {"action": "motion_from_video", "video": "walk.mp4", "name": "My walk"}

- Bones in odd places on the check picture: give `joints` (L3) rather than retrying L1.
- A shaky captured motion: trim with `start` / `end`, or lower wrist / ankle scores in the pose file (L4) so they are filled from neighbours.
- Step down: a library motion with `params` often matches a reference closely enough.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Rigs and motion guide]]: playing motions on any rig, `map`.
- [[Manual/Agent/Building rigs and motions guide]]: rig and clip formats, saving.
- [[Manual/Agent/Cutout animation guide]]: beats and levels.
- [[Manual/Agent/Guides/Using library assets]]: the library rigs to try first.
- [[Manual/Agent/Rigs examples auto-rig and video]]: verified ladders to copy.
