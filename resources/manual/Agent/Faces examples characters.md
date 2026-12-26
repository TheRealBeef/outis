---
area: visuals
title: Faces examples characters
summary: "Verified examples of faces on cutout characters, one feature per section, each a ladder L1 names -> L2 numbers -> L3 keys -> L4 own: expressions that stay or pass (temporary), talking with say and captions or speech bubbles, looking at another character, blinks and gaze, keyed face changes, own expressions, the line heard through edit_video."
aliases: [Face examples, Lip sync examples, Expression examples, Character face examples]
---
# Faces examples characters

Verified examples of faces on cutout characters, one feature per section, each a ladder L1 names -> L2 numbers -> L3 keys -> L4 own: expressions that stay or pass (temporary), talking with say and captions or speech bubbles, looking at another character, blinks and gaze, keyed face changes, own expressions, the line heard through edit_video.

Each block is a whole call: copy it, change the names. Every call was rendered through the real tool and its frames looked at; a test runs them all. A character's face is its rig's own eye, brow and mouth drawings (nothing is drawn over the head); faces on things without a rig: [[Manual/Agent/Faces examples scene faces]]. `Shows:` says what it renders, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Faces examples characters#<Section>`. The rules: [[Manual/Agent/Faces and lip sync guide]] (`about=guide_faces`), `about=face`.

## Expressions that stay or pass

Request: "Pip is calm, smiles when he waves, is surprised for a moment, then keeps smiling".

**L1** Shows: Pip starts neutral, smiles from the wave on, is surprised during the nod only, then smiles again to the end.
Gotcha: a beat's `expression` STAYS until another beat sets one; `temporary: true` lasts only that beat, then the one before returns; `face` on the character is only the starting face.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "pip", "rig": "person", "at": "centre", "face": "neutral"}], "beats": [{"who": "pip", "do": "wave", "expression": "happy"}, {"who": "pip", "do": "nod", "expression": "surprised", "temporary": true}, {"who": "pip", "do": "idle", "length": "medium"}]}
```

**L2** Shows: the surprise lasts exactly 1.5 s from the nod's start (`temporary: 1.5`), then the smile returns.
Gotcha: `temporary` with a number is seconds, not a count of beats.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "pip", "rig": "person", "at": "centre", "face": "neutral"}], "beats": [{"who": "pip", "do": "wave", "expression": "happy"}, {"who": "pip", "do": "nod", "expression": "surprised", "temporary": 1.5}, {"who": "pip", "do": "idle", "length": "long"}]}
```

## Talking, captions and bubbles

Request: "two friends chat on a park bench".

**L1** Shows: each `say` line lip-syncs the speaker's mouth and shows as a speech bubble on the speaker; the beats stretch to fit the words.
Gotcha: `say` has no voice in animate_puppets (the result says how to hear it); talking gestures come by themselves, so `do: "talk"` or `idle` is enough.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ana", "rig": "person", "at": "left", "face": "happy"}, {"id": "ben", "rig": "office_worker", "at": "right", "facing": "left", "face": "neutral"}], "beats": [{"who": "ana", "do": "talk", "say": "Did you see the new release?"}, {"who": "ben", "do": "talk_hands", "say": "Yes! The charts are so much faster."}, {"who": "ana", "do": "nod", "expression": "laugh", "say": "Told you."}]}
```

**L1** Shows: the same chat as subtitles naming the speaker (`captions: "subtitle"`), opened by a narration line (a `say` beat with no `who`: an unnamed subtitle).
Gotcha: `captions` (top level: `bubble` default, `subtitle`, `false`) sets every line; `caption` on a say beat sets that line only. With `false` the alt text still quotes the lines.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "captions": "subtitle", "characters": [{"id": "ana", "rig": "person", "at": "left", "face": "happy"}, {"id": "ben", "rig": "office_worker", "at": "right", "facing": "left", "face": "neutral"}], "beats": [{"say": "Lunch break, day one of the launch."}, {"who": "ana", "do": "talk", "say": "Did you see the new release?"}, {"who": "ben", "do": "talk_hands", "say": "Yes! The charts are so much faster."}, {"who": "ana", "do": "nod", "expression": "laugh", "say": "Told you."}]}
```

**L2** Shows: Ben cuts in at 1.8 s while Ana still talks: his line stacks above hers.
Gotcha: a numeric `start` overlaps lines on purpose; each line stays at least 1 s + 0.05 s a character, so short lines still read.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ana", "rig": "person", "at": "left", "face": "happy"}, {"id": "ben", "rig": "office_worker", "at": "right", "facing": "left", "face": "neutral"}], "beats": [{"who": "ana", "do": "talk", "say": "So I said to the manager, listen..."}, {"who": "ben", "do": "idle", "start": 1.8, "expression": "surprised", "say": "You did not!"}]}
```

## Looking at someone

Request: "the cat watches a bird fly over and land".

**L1** Shows: the bird takes off from the right, flies up and lands mid-frame while the cat's eyes follow it (`look_at` on the cat's beat).
Gotcha: `look_at` takes a character id and moves the pupils (a rig without them turns toward it); it is a beat key, not a character key. `fly` is one take-off-to-landing flight that rises about 6 x the bird's hip height: start it on the ground, not high up, or it leaves the top of the frame.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": false, "characters": [{"id": "cat", "rig": "cat", "at": "left", "face": "neutral"}, {"id": "bird", "rig": "bird", "at": "right_edge", "facing": "left"}], "beats": [{"who": "bird", "do": "fly", "to": "centre"}, {"who": "cat", "do": "idle", "look_at": "bird", "start": "with_previous", "length": 3.5}]}
```

## Blinks and gaze

Request: "the girl looks off to the side, blinking slowly".

**L2** Shows: a face dict on the character: blinks every 2.5-4 s (seeded, so the same call blinks the same way), eyes looking left and a little up.
Gotcha: numbers go in the character's `face` dict (keys expression, expressions, blink, look, look_at, define, lipsync, slots); `size`, `style` or `colours` there are errors (they are face-element keys).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "mia", "rig": "child", "at": "centre", "face": {"expression": "worried", "blink": {"every": [2.5, 4], "seed": 3}, "look": [-0.7, -0.3]}}], "beats": [{"who": "mia", "do": "idle", "length": "very_long"}]}
```

## Keyed face changes

Request: "the detective is calm, then shocked at 1.5 s, then grins at 3 s with an O-mouth gasp in between".

**L1** Shows: the same story as one expression per beat (start here).
Gotcha: one `expression` per beat reads better than busy keys; key only when the change must land inside a beat.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "det", "rig": "detective", "at": "centre", "face": "neutral"}], "beats": [{"who": "det", "do": "idle", "length": 1.5}, {"who": "det", "do": "flinch", "expression": "surprised"}, {"who": "det", "do": "nod", "expression": "grin"}]}
```

**L3** Shows: `face.expressions` keys the changes at 1.5 s and 3 s and `slots.mouth` opens an O at 2.2 s, all inside one long idle.
Gotcha: key times are seconds of the clip; slot values are the rig's drawing names (mouth neutral, smile, grin, frown, open, o; eyes open, closed, half, happy, wide, angry, sad).

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "det", "rig": "detective", "at": "centre", "face": {"expression": "neutral", "expressions": [[0, "neutral"], [1.5, "surprised"], [3, "grin"]], "slots": {"mouth": [[2.2, "o"], [2.7, "grin"]]}}}], "beats": [{"who": "det", "do": "idle", "length": 4}]}
```

## Own expressions

Request: "a sly look: one eye winking, a raised brow and a smirk".

**L4** Shows: `define` adds the expression for this call only (on the face dict), used as the starting face.
Gotcha: an unknown expression name is an error that suggests the `define` to write; define feature names are the scene-face states (eyes wink_l, brows raised, mouth smirk), mapped onto the rig's drawings.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "centre", "face": {"expression": "sly", "define": {"sly": {"eyes": "wink_l", "brows": "raised", "mouth": "smirk"}}}}], "beats": [{"who": "ann", "do": "talk", "say": "Nobody saw a thing."}]}
```

**L4** Shows: saved once with `save_expression`, then `Plotting` is a name on any character or beat, like a built-in.
Gotcha: save under a name that is not a built-in; later calls use it at L1 (`list_expressions`, `delete_expression` manage them).

```json animate_puppets
{"action": "save_expression", "expression": {"name": "Plotting", "eyes": "half", "brows": "angry", "mouth": "smirk"}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "fox", "rig": "fox", "at": "left", "face": "neutral"}], "beats": [{"who": "fox", "do": "look_around"}, {"who": "fox", "do": "idle", "expression": "Plotting", "length": "long"}]}
```

## The line heard

Request: "Pip says hello out loud".

**L3** Shows: edit_video speaks the narration clip `n1` and Pip's beat `line: "n1"` times his mouth to that voice.
Gotcha: a animate_puppets animation has no sound; the voice is an edit_video narration clip with an `id`, and the beat names it with `line` (not `say`); clip fields are flat (`{"visual": {...}, "duration": 4}`).

```json edit_video
{"action": "save", "spec": {"title": "Pip says hello", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "animate_puppets", "recipe": "cutout", "scenery": "park", "characters": [{"id": "pip", "rig": "person", "at": "centre", "face": "happy"}], "beats": [{"who": "pip", "do": "wave", "line": "n1"}]}, "duration": 4}]}, {"kind": "audio", "clips": [{"id": "n1", "narration": "Hello! Welcome to the park.", "start": 0.5}]}]}}
```

## Related

- [[Manual/Agent/Faces and lip sync guide]]: the face contract, rig drawings, errors.
- [[Manual/Agent/Faces examples scene faces]]: face elements, part sets, visemes.
- [[Manual/Agent/Cutout examples beats and timing]]: beat timing the faces follow.
- [[Manual/Agent/Video sound and captions guide]]: narration clips and voices.
