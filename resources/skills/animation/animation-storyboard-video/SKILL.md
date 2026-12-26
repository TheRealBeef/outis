---
name: animation-storyboard-video
description: Plan shots on a storyboard; edit videos with clips, titles, narration, music
version: 1.0.0
category: animation
tags: [storyboard, board, panels, video, timeline, edit, clips, titles, narration, music, sfx, captions, transitions, mp4]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [manage_storyboard, edit_video, draw_custom, inspect_media]
created: "2026-12-02T00:00:00Z"
size_goal_exceeded: "board, timeline, sound and render steps run in one chain from plan to final MP4"
---

## When to Use

Several shots planned with the user, a board to steer, or a finished video: clips on a timeline, titles, narration, music, sound effects, captions, transitions, a final MP4.

## Procedure

1. Plan: `manage_storyboard action=seed storyboard=<id> visual={...}` (the make tool call you plan), or `from=<script.py>` (Manim / outis_anim) or `gallery_id=<id>`. The user steers on the card. -> [[Manual/Agent/Storyboard and Adjust guide#L1 seed, read and render]]
2. `manage_storyboard action=read` gives blocks and `version`; after the user works: `action=changes`. Edit: `manage_storyboard action=update ops=[...] version=<v>` (`edit {panel, block, dx, dy}`, `duplicate_panel`, `act` ...; all or none). -> [[Manual/Agent/Storyboard blocks and ops guide#L2 add, edit and arrange blocks]]
3. Render: `draw_custom storyboard=<id>` (all panels, one animation) or `storyboard="<id>#2"` (one panel); each a Gallery item.
4. Timeline: ids from `edit_video action=media`; `edit_video action=save spec={title, preset, tracks}`, one track per kind (video, image, animation, text, audio), later tracks on top; flat clips `{"src": "gallery:<id>", "duration": 5}` or `{"visual": {...}, "duration": 8}`. From the board: `edit_video storyboard=<id>`, then `get` + `save`. -> [[Manual/Agent/Guides/Editing videos#L1 save, preview, final]]
5. Sound: music `{"src": "song.wav", "volume": 0.5, "duck": true}`, `{"narration": "...", "start": 0.5}` (spoken, captions itself), `{"src": "sfx:thud", "start": 1.6}`; `find_cuts action=beats` marks beats, then starts like `{"beat": 9}`; final with `loudness: true`. -> [[Manual/Agent/Video sound and captions guide#L1 music, narration, sound effects]]
6. Transitions: `transition {type cut|fade|crossfade|wipe, duration}` into the clip before; `fade_in` / `fade_out`.
7. `edit_video action=validate spec={...}` checks without saving. `render_video action=render mode=preview`, `render_video action=status wait=60` (no sleep loops), then `render_video action=render mode=final` (Gallery, Videos album).
8. Examples by feature: `draw_custom about=storyboard_examples`, `about=storyboard_examples_ops`; `edit_video action=help about=video_examples`, `about=video_examples_layers`, `about=video_examples_sound`, `about=video_examples_helpers` (probe, scenes, silences, thumbnail, transcribe). -> [[Manual/Agent/Storyboard examples seed and render]], [[Manual/Agent/Video examples timeline]]
9. Edits: `edit_video action=get`, change, save with that `version`. Later: seed the board from the video (`video=<id>`) or `edit_video action=open gallery_id=<id>`. -> [[Manual/Agent/Storyboard to video guide#Round trips]]

## Pitfalls

- A stale `version` (board or edit list) is refused: read / get again, redo the change on that.
- No `{"animation": {...}}` wrapper; an animation clip of unknown length needs `duration`.
- `spec` with `storyboard` is an error: draft first, then refine.
- Unknown keys (top level, tracks, clips) are errors with did-you-mean.
- `src`: this chat's folder, Shared/ or `gallery:<id>`. `out` + `duration` is refused; `in` past the source end is an error.
- A clip fails: render that visual alone with its make tool, fix, render the video again.
- No sandbox: the edit list saves, the render cannot run; say so.
- Limits: 60 min, 4K, 16 tracks, 400 clips, 3000 frames per animation clip, 5 s transitions, 5000 narration characters.

## Verification

- `status` says done; `inspect_media path="gallery:<id>" at=[...]` at clip starts, titles and transitions shows the plan; job notes (cuts, clamps, sound starts) hold no surprises.
