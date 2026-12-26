---
name: animation-faces-lipsync
description: Animated faces; talking, expressions, lip sync to a voice
version: 1.0.0
category: animation
tags: [face, faces, expression, expressions, talk, talking, say, lipsync, lip_sync, voice, mouth, blink, caption]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [animate_puppets, draw_custom, inspect_media]
created: "2026-12-02T00:00:00Z"
---

## When to Use

A character talks, reacts or changes expression; a face on a thing (sun, sign); a mouth that follows a spoken line.

## Procedure

1. Fields: `draw_custom about=face`; verified calls: `about=faces_examples`, `about=faces_examples_scene`.
2. Cutout: character `face` (true or the starting expression); beats with `expression` and `say: "text"` (mouth follows the words; each line a subtitle; `captions: "bubble"` or false). -> [[Manual/Agent/Faces and lip sync guide#L1 talking characters]]
3. Expressions: neutral, happy, joy, laugh, sad, angry, surprised, scared, smug, sleepy, determined, worried, cheeky, grin, plus saved ones.
4. A beat's expression holds until another beat sets one; `temporary: true` = this beat only, `temporary: 2` = 2 s, then the one before returns.
5. A face on something without a rig: scene element `{"type": "face", "x", "y", "size", "expression", "look_at"}`. -> [[Manual/Agent/Faces and lip sync guide#L1 a face in a scene]]
6. L2 blink rhythm, gaze, colours; L3 keyed changes and visemes. -> [[Manual/Agent/Faces and lip sync guide#L3 keyed changes]]
7. A heard voice: `edit_video` with an audio clip `{"id": "n1", "narration": "...", "start": 0.5}` and the beat's `line: "n1"` (scene face: `lipsync: "n1"`); a recording: `lipsync {"audio": "<Gallery id>", "text": "..."}`. -> [[Manual/Agent/Faces and lip sync guide#Voiced lip sync]]
8. A look the list lacks: `animate_puppets action=save_expression expression={name, eyes, brows, mouth}`; another drawing style: `animate_puppets action=save_face face={...}`.
9. Check: `inspect_media path="gallery:<id>" at_beats=true` (close-ups of the acting characters); Measured rows give the expression per beat and at the end.

## Pitfalls

- `say` in animate_puppets is silent: a voice only through edit_video narration.
- A cutout character's face is its rig's parts: never a scene face element on it; `size` and drawing keys there are errors.
- Without `temporary` the last expression holds to the end.
- A `say` during another character's jump or turn waits until it lands (noted).
- Vision misreads small faces: trust the Measured expression rows; frames confirm.
- Narration captions itself in edit_video: no caption text clip for the same line.

## Verification

- Measured expressions per beat and at the end match the request; each line's caption is fully shown at least 1 s.
