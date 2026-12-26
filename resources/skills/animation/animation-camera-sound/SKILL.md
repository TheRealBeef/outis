---
name: animation-camera-sound
description: Camera moves, parallax and timing an animation to music beats, markers, sfx
version: 1.0.0
category: animation
tags: [camera, follow, framing, zoom, pan, cut, shake, letterbox, parallax, depth, music, beat, markers, sfx]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [animate_puppets, draw_custom, inspect_media]
created: "2026-12-02T00:00:00Z"
size_goal_exceeded: "camera levels, key timing and music / marker / sfx times act on the same keys"
---

## When to Use

A scene or cutout needs a camera (follow, framing, push in, cut, shake, letterbox), parallax depth, or times set by music beats, cue markers or sound effects. Timeline sound (music tracks, narration): skill animation-storyboard-video.

## Procedure

1. Fields: `animate_puppets about=camera` (carry rules, clip length; the same in draw_custom) and `draw_custom about=sound`. Verified calls per feature: `about=camera_examples`, `about=sound_examples`. -> [[Manual/Agent/Camera and sound examples framing and moves]], [[Manual/Agent/Camera and sound examples music and sound]]
2. L1: `camera: {"follow": "<id>"}` or `{"framing": "medium", "subject": "<id>"}` (wide, full, medium, close, extreme_close, over_the_shoulder, two_shot; the last two need `other`). A chase follows by itself; `"camera": false` stops it. -> [[Manual/Agent/Camera and sound guide#L1 follow and framing]]
3. L2: `lag`, `lead`, `lead_room`, `deadzone`, `zoom`, `x` / `y`, `shake`, `bounds`, `letterbox`; `safe: true` draws safe lines while checking. -> [[Manual/Agent/Camera and sound guide#L2 camera numbers]]
4. L3 shot list: `keys [{t, length, framing | x | y | zoom | follow, subject, other, ease, cut}]`. `t` = when the move STARTS, `length` = seconds to arrive (default 1.5): clip seconds, `fit` never rescales them (last 2 s of 8 = `t` 6); then it holds; `cut: true` jumps. On a cutout `t` may be `{"at_beat": 2, "at": "end"}` (start / apex / end of beats[2]). -> [[Manual/Agent/Camera and sound guide#L3 camera keys and cuts]]
5. Depth: `depth` 3-9 far (sky 9), 0 moves with the camera, negative = near, `"screen"` = fixed (titles). Make the backdrop wider than the frame when the camera travels. -> [[Manual/Agent/Camera and sound guide#Depth and parallax]]
6. Music: `audio: "<file in this chat's folder>"`; times then `{"beat": n}`, `{"downbeat": n}`, `{"bar": n, "beat": k}`, `{"marker": "label"}` (+ `offset`); `snap: "beat"` pulls `animate` keys onto beats. -> [[Manual/Agent/Camera and sound guide#Times on the beat]]
7. Own cues: `markers [{t, kind, label}]`, or `"markers": "video"` = this chat's timeline markers.
8. Sound effects: `sounds [{t, sfx, volume}]`; names from `find_cuts action=sfx query=<word>`. Silent in the visual; heard once the visual is an edit_video clip. -> [[Manual/Agent/Camera and sound guide#Sound effects]]
9. Check: the report lists keys as start -> arrival and the measured zoom / pan; `inspect_media path="gallery:<id>" at=[...]` at each key's start and arrival.

## Pitfalls

- A framing name alone needs `subject`; on a cutout `wide` / `full` alone frame the whole acting cast. `camera` is an object; moves go in `keys`, never a bare list.
- With `duration` or `fit`, keys never lengthen the clip (late keys dropped or cut, noted); without, the clip runs until the last key arrives.
- A key that sets framing or subject drops the previous `other` unless it gives one; `"other": false` / `"follow": false` clear.
- The auto pan never follows a character sent off screen; key it yourself if the exit should be watched.
- `{"beat": n}` is a music beat: with no `audio` or `markers` it is an error.
- "mostly out of frame" during a planned close-up on someone else is expected.
- Beats from MP3 / OGG / M4A need the sandbox; WAV always works.

## Verification

- Report key rows (start -> arrival) match the planned shot list; frames at those times show the framing asked.
- With music: the result names BPM and beat count; beat-timed and snapped keys land on beats.
