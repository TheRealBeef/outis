---
name: animation-cutout
description: Animate characters, animals or props acting (walk, chase, hop) with recipe cutout
version: 1.0.0
category: animation
tags: [cutout, character, characters, animal, walk, chase, hop, jump, beats, scenery, ground, facing, expression]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [animate_puppets, find_visual, inspect_media]
created: "2026-12-02T00:00:00Z"
size_goal_exceeded: "places, ground line, persistence, travel and length rules all shape one cutout call"
---

## When to Use

Animate characters, people, animals (a fox, rabbit, dog ...), plants or props acting in a clip: walk, run, chase or chasing, hop, jump, wave, talk, react. General flow: skill animation.

## Procedure

1. Read the contract box once: `animate_puppets about=cutout` (ground line, length, persistence, raster triggers, camera timing). Names: `find_visual action=list kind=rig`, `find_visual action=list kind=motion`. Verified calls per feature: `about=cutout_examples`, `about=cutout_examples_timing`. -> [[Manual/Agent/Cutout examples cast and places]], [[Manual/Agent/Cutout examples beats and timing]]
2. L1 call: `characters [{id, rig, at, facing, scale}]`, `scenery` (meadow, park, forest, night, plain, studio, none; sizes = real size, top-level `perspective` 0-1 shrinks further back; a clearing or path = grass {amount, except: [x0, x1]}), the story as ordered `beats [{who, do, to, start, ...}]` in words. -> [[Manual/Agent/Cutout animation guide#L1 names only]]
3. Places: `left_edge` ... `right_edge`; `offscreen_left` / `offscreen_right` = an exit; a character id = ends beside it on its ground line (noted). `gap` touch / close / near / far; The list is the story: a beat starts when the one above ends; `start: with_previous` = together with it, or seconds.
4. Ground line = the height on screen where feet touch; lower on screen = nearer the camera and drawn in front. Set it with `ground` or a character's `y`; overlaps with `z`, `layer`, `above` / `below`. -> [[Manual/Agent/Layers and stacking guide#Cutout planes]]
5. Facing and a beat's `expression` hold until another beat sets them; `temporary: true` (this beat) or seconds limits it; character `face` is only the starting face. `facing: "turn"` turns round first (0.3 s); `facing: "<character id>"` faces that character (turns only when needed). An `idle` beat with only `facing` / `expression` lasts 0.4 s.
6. Travel without `to` keeps going; a `to` is never walked past. Jumps: `jump` (hop, small, jump, big, leap) + `land: true` on a beat. -> [[Manual/Agent/IK and physics guide#L1 jumps on cutout beats]]
7. Length: none = beats + `end_hold` (0.6 s); `fit: 8` = 8 s with beats scaled (`end_hold` inside it); `duration: 8` keeps the pace and cuts beats past it (the clip stays 8 s unless the beats need at most 3 s more).
8. More scenery: `{preset, grass, flowers, trees, tree_rows, front_rows, clouds, sun, wind}`; grass / flowers / trees also `{amount, only | except, vary, seed}`; trees also `distance` near | middle | far | metres (how far back; only the backdrop shrinks with it). Defaults read as a cartoon: real sizes set the starting proportions, trees shrink only to keep the nearest crowns in view, grass stays under half the shortest character, scatter is uneven and mixed, and a walk / run has a readable pace. A given `scale`, `tree_size`, `grass_size`, `speed` or `length` is kept.
9. One part wrong: only that beat to L2 (`params {stride, bounce, ...}`, seconds, px) or L3 (`do: "pose"` + `pose`, `keys`, `path`), with `replace=<id>`. -> [[Manual/Agent/Cutout animation guide#Mixing levels]]
10. Check: `inspect_media path="gallery:<id>" at_beats=true`; read Measured beat rows and Report notes. -> [[Manual/Agent/Cutout animation guide#Reading the result]]

## Pitfalls

- Motion params go in `params`; `stride` on the beat is an error.
- `expression` is a beat key (character: `face`). Without `temporary` it holds to the end.
- `duration` with `fit` or `end_hold` is an error.
- `{"beat": n}` counts music beats from `audio`, not beats[]; a camera key on a beat: `{"at_beat": i, "at": "start"}`.
- A later beat of the same character starting inside an earlier one cuts it (report: "cut by beats[j]").
- `say` is silent here (lip sync + subtitle); a voice needs edit_video narration.
- Front grass can cover feet in close framings: read the `covered` note, change `front_rows` / `grass_size`.
- Images, sprites and raster-only effects force WebP; the `Output:` line names the input.

## Verification

- Measured rows show each beat at the asked time and place; facing and expression at the end as asked; nobody off frame unless intended.
- Frames at beat times show the contacts (pounce lands, side by side) the request needs.
