---
name: animation-rigs-motion
description: New or changed rigs and motions; auto-rig a picture, motion from video, attach, IK
version: 1.0.0
category: animation
tags: [rig, rigs, motion, motions, auto_rig, autorig, mocap, motion_from_video, retarget, attach, ik, physics, bounce]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [animate_puppets, find_visual, inspect_media]
created: "2026-12-02T00:00:00Z"
size_goal_exceeded: "library tweaks, own rigs, auto-rig, motion from video and attach share one save-and-reuse flow"
---

## When to Use

A character or movement the library lacks or needs changed: params, recolours, own rigs and motion clips, a rig from a picture, a motion from a video, one thing riding or held by another, scene physics and IK.

## Procedure

1. Look first: `find_visual action=list kind=rig`, `find_visual action=list kind=motion`; formats `animate_puppets about=rig`, `animate_puppets about=motion`. A library name at L1 beats building. -> [[Manual/Agent/Rigs and motion guide#L1 library rigs and motions]]
2. Pace or swing wrong: beat `params {speed, stride, bounce, amp, lean, overlap, energy}`, `times`, `speed` (L2). -> [[Manual/Agent/Rigs and motion guide#L2 params and numbers]]
3. Close but not right: character `rig: {"base": "fox", "colours": {...}}`; a clip joint the rig lacks: `map`. -> [[Manual/Agent/Rigs and motion guide#L3 recolour a library asset]]
4. Own rig or clip (L4): copy the nearest (`find_visual action=show kind=rig name=fox`, `find_visual action=show kind=motion name=walk`), try it inline in one cutout call (character `rig`, beat `do`), then `animate_puppets action=save_rig rig={...}` / `animate_puppets action=save_motion motion={...}`. Rig space: facing right, y down, ground y = 0. -> [[Manual/Agent/Building rigs and motions guide#L4 build a rig]]
5. Picture to rig: one character, side view, whole body, plain background (`generate_image`, an upload, or `edit_image` rembg). `animate_puppets action=auto_rig image_id=<id> name=<Name> save=false`, look at its check picture (`inspect_media path="gallery:<check id>"`); right: again without `save`; wrong body: `kind`; joints off: `joints [{name, x, y}]`. -> [[Manual/Agent/Auto-rig and motion from video guide#L1 to L3 auto-rig a picture]]
6. Video to motion: clip in this chat's folder, `animate_puppets action=motion_from_video video=walk.mp4 name=<Name>`; `subject=quadruped` (best effort), `start` / `end`, `cycle`; reuse the `.pose.json` with `pose`. -> [[Manual/Agent/Auto-rig and motion from video guide#L1 to L3 motion from a video]]
7. Riding, holding, carried: `attach {to, part, point}` (`animate_puppets about=attach`). Scene elements: `jump`, `land`, `bounce`, `settle`, `look_at`; own nested joint groups: `ik`, `plant` (`draw_custom about=physics`). -> [[Manual/Agent/IK and physics guide#L3 attach]]
8. Saved names work at L1 in every cutout; `animate_puppets action=check_rig name=<Name>` self-checks a rig.
9. Verified ladders to copy (one feature per section, L1 then one part raised): `animate_puppets about=rigs_examples` (+ `_props`, `_looks`, `_build`, `_motions`, `_autorig`, `_physics`, `_attach`). -> [[Manual/Agent/Rigs examples library and motions]]

## Pitfalls

- Cutout feet are planted for you; never set IK on a cutout.
- A retarget note (`... has no tail_1`) is a skipped channel, not an error: `map` it or accept it.
- Unknown rig, part or motion names are errors listing the allowed ones; copy from the list (`show_rig` lists parts).
- Bones in odd places on the auto-rig check: give `joints`, don't retry L1.
- A shaky captured motion: trim `start` / `end` first; a library motion with `params` is often close enough.
- Building before checking the library and `base` wastes turns.

## Verification

- The saved name is in `list_rigs` / `list_motions`; a short cutout with it renders with no unaccepted retarget notes, and frames show the pose or gait.
