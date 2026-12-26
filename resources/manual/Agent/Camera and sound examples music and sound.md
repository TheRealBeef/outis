---
area: visuals
title: Camera and sound examples music and sound
summary: "Verified sound-sync examples for recipe cutout and scenes, one feature per section, each a ladder L1 names -> L2 numbers -> L3 own cue lists: timing to music beats, bars and downbeats, your own markers and the video timeline's, snapping keys to the beat, sound effects in the animation and on the edit_video timeline."
aliases: [Sound examples, Beat sync examples, Markers examples, Sound effect examples]
---
# Camera and sound examples music and sound

Verified sound-sync examples for recipe cutout and scenes, one feature per section, each a ladder L1 names -> L2 numbers -> L3 own cue lists: timing to music beats, bars and downbeats, your own markers and the video timeline's, snapping keys to the beat, sound effects in the animation and on the edit_video timeline.

Each block is a whole call: copy it, change the names (`song.wav` is a music file in this chat's folder). Every call was rendered through the real tool and its frames looked at; a test runs them all. The result names the tempo it found (`audio: 120 BPM, 16 beats (8s)`). `Shows:` says what it renders, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Camera and sound examples music and sound#<Section>`. Camera: [[Manual/Agent/Camera and sound examples framing and moves]]. The rules: [[Manual/Agent/Camera and sound guide]], `about=sound`.

## On the beat

Request: "the fox looks round on beat 3 and pounces on the first beat of bar 3".

**L1** Shows: `audio` finds the beats of song.wav; the look starts on beat 3, the pounce on downbeat 3.
Gotcha: `{"beat": n}` counts MUSIC beats from 1 (not beats[] entries); `audio` takes a file in this chat's folder (WAV always, other formats through the sandbox's ffmpeg).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "audio": "song.wav", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around", "start": {"beat": 3}}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch", "start": {"downbeat": 3}}]}
```

**L2** Shows: three beats to a bar (`meter: 3`), a nod on bar 2 beat 2, and a wave 0.1 s before beat 7 (`offset`).
Gotcha: `meter` goes in the audio dict (`{"src": ..., "meter": 3}`); `offset` is seconds added to the music time (negative = early, to land the hit of a motion on the beat).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "audio": {"src": "song.wav", "meter": 3}, "characters": [{"id": "pip", "rig": "person", "at": "centre"}], "beats": [{"who": "pip", "do": "nod", "start": {"bar": 2, "beat": 2}}, {"who": "pip", "do": "wave", "start": {"beat": 7, "offset": -0.1}}]}
```

## Snapping keys to the beat

Request: "a pulsing circle whose pulses hit the beat".

**L2** Shows: `snap` moves the scale keys, typed roughly, onto the nearest beats within 0.2 s.
Gotcha: snap moves `animate` / `keyframes` keys of a scene, not cutout beats (time those with `{"beat": n}`); `within` stops it pulling keys that are meant to be off the beat.

```json draw_custom
{"scene": {"width": 960, "height": 540, "duration": 4, "background": "#1f2430", "audio": "song.wav", "snap": {"to": "beat", "within": 0.2}, "elements": [{"type": "circle", "x": 480, "y": 270, "r": 60, "fill": "#ebcb8b", "animate": {"scale": [[0.1, 1], [0.45, 1.4], [0.6, 1], [0.95, 1.4], [1.1, 1], [1.45, 1.4], [1.6, 1]]}, "anchor": "centre"}]}}
```

**L3** Shows: the same pulses written as music times (`[{"beat": 2}, 1.4]`) instead of snapped seconds.
Gotcha: a music time inside `animate` needs `audio` (or `markers`) on the scene, else the error says there are no beat markers.

```json draw_custom
{"scene": {"width": 960, "height": 540, "duration": 4, "background": "#1f2430", "audio": "song.wav", "elements": [{"type": "circle", "x": 480, "y": 270, "r": 60, "fill": "#ebcb8b", "animate": {"scale": [[0, 1], [{"beat": 2}, 1.4], [{"beat": 2, "offset": 0.2}, 1], [{"beat": 3}, 1.4], [{"beat": 3, "offset": 0.2}, 1], [{"beat": 4}, 1.4], [{"beat": 4, "offset": 0.2}, 1]]}, "anchor": "centre"}]}}
```

## Markers

Request: "Pip walks in when the door creaks and flinches at the crash".

**L3** Shows: your own cue list (`markers`): the walk starts at the "door" cue, the flinch at the "crash" cue.
Gotcha: a marker time is `{"marker": "<label>"}`; a plain number in the list is a cue at that second; labels are case-sensitive.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "markers": [{"t": 0.8, "kind": "cue", "label": "door"}, {"t": 3.8, "kind": "sfx", "label": "crash"}], "characters": [{"id": "pip", "rig": "person", "at": "left", "face": "neutral"}], "beats": [{"who": "pip", "do": "walk", "to": "centre", "start": {"marker": "door"}}, {"who": "pip", "do": "flinch", "start": {"marker": "crash"}, "expression": "surprised"}]}
```

**L3** Shows: a camera key on a marker: a cut to a close-up of Pip at the crash.
Gotcha: markers time camera keys and scene keys too (`t: {"marker": ...}`), not only beats.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "markers": [{"t": 0.8, "label": "door"}, {"t": 3.8, "label": "crash"}], "camera": {"keys": [{"t": 0, "framing": "wide", "subject": "pip"}, {"t": {"marker": "crash"}, "cut": true, "framing": "close", "subject": "pip"}]}, "characters": [{"id": "pip", "rig": "person", "at": "left", "face": "neutral"}], "beats": [{"who": "pip", "do": "walk", "to": "centre", "start": {"marker": "door"}}, {"who": "pip", "do": "flinch", "start": {"marker": "crash"}, "expression": "surprised"}]}
```

## Sound effects

Request: "a whoosh as she jumps and a thud when she lands".

**L1** Shows: `sounds` cues a whoosh, a thud and a dust puff on the jump (silent in the animate_puppets render: heard when the animation is an edit_video clip).
Gotcha: the result says `Sounds are silent here`; an unknown name fails with the list (edit_video `action=sfx` searches them).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "sounds": [{"t": 0.4, "sfx": "whoosh"}, {"t": 1.6, "sfx": "thud", "volume": 0.8}, {"t": 1.7, "sfx": "dust_puff"}], "characters": [{"id": "pip", "rig": "person", "at": "centre", "scale": "small"}], "beats": [{"who": "pip", "do": "idle", "jump": "big", "land": true}]}
```

**L1** Shows: finding a sound by word with edit_video.
Gotcha: `action=sfx` lists the bundled CC0 names and the user's own; use the exact name it returns.

```json find_cuts
{"action": "sfx", "query": "pop"}
```

**L2** Shows: the sounds on music time: a clap on the downbeats of bars 1-3, the singer nodding along.
Gotcha: a sound's `t` takes the same music and marker times as beats; `volume` is 0-1 (relative), not dB; a bar past the music's end is an error naming how many there are.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "audio": "song.wav", "sounds": [{"t": {"downbeat": 1}, "sfx": "clap"}, {"t": {"downbeat": 2}, "sfx": "clap"}, {"t": {"downbeat": 3}, "sfx": "clap", "volume": 0.7}], "characters": [{"id": "star", "rig": "singer", "at": "centre"}], "beats": [{"who": "star", "do": "nod", "start": {"downbeat": 1}, "times": 3}]}
```

**L3** Shows: the jump as an edit_video animation clip (its `sounds` come along on an automatic audio track), music under it and an extra whoosh placed on the timeline.
Gotcha: animation clip fields are flat (`{"visual": {...}, "duration": 3}`); a timeline sound effect is an audio clip `{"src": "sfx:<name>", "start": s}`.

```json edit_video
{"action": "save", "spec": {"title": "Jump", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "animate_puppets", "recipe": "cutout", "scenery": "meadow", "sounds": [{"t": 1.6, "sfx": "thud"}], "characters": [{"id": "pip", "rig": "person", "at": "centre", "scale": "small"}], "beats": [{"who": "pip", "do": "idle", "jump": "big", "land": true}]}, "duration": 3}]}, {"kind": "audio", "clips": [{"src": "song.wav", "start": 0, "volume": 0.5}, {"src": "sfx:whoosh", "start": 0.4}]}]}}
```

**L3** Shows: the music clip's beats become timeline markers (`action=beats`); animation clips with `"markers": "video"` then time to them.
Gotcha: run `beats` after the timeline has a music clip; `"markers": "video"` reads this chat's timeline markers in the clip's own time.

```json find_cuts
{"action": "beats"}
```

## Related

- [[Manual/Agent/Camera and sound guide]]: procedure, music formats, errors.
- [[Manual/Agent/Camera and sound examples framing and moves]]: camera framings, keys, parallax.
- [[Manual/Agent/Video sound and captions guide]]: music, narration, ducking and loudness on the timeline.
