---
area: visuals
title: Video sound and captions guide
summary: "Agent guide to sound on an edit_video timeline, by level: L1 music, narration and sound effects by name; L2 volume, fades, ducking, trims and loudness; L3 beats, markers and time references; L4 volume keys, voices, caption styles and scene sounds; with limits and the exact errors; every call runs as written."
aliases: [Video sound guide, Narration guide, Captions guide, Beats on the timeline, Sound effects in video]
---
# Video sound and captions guide

Agent guide to sound on an edit_video timeline, by level: L1 music, narration and sound effects by name; L2 volume, fades, ducking, trims and loudness; L3 beats, markers and time references; L4 volume keys, voices, caption styles and scene sounds; with limits and the exact errors; every call runs as written.

The timeline itself (tracks, clips, render): [[Manual/Agent/Guides/Editing videos]]. Beats and sounds inside one animation: [[Manual/Agent/Camera and sound guide]]. Read one section: `find_wiki` action `read`, target `Manual/Agent/Video sound and captions guide#<Section>`.

## Procedure

1. Always start at L1: an `audio` track with a music file, a `narration` line or `sfx:<name>`; nothing else.
2. Save, preview, listen to the user's notes. Escalate only the part that is wrong: loudness and timing are L2, landing on the beat is L3, a volume curve or another voice is L4.
3. Music under speech: `duck: true` on the music (L2). Words on screen: narration captions are on by default.
4. Final with `loudness: true` (-14 LUFS, YouTube) unless the user says otherwise.

## L1 music, narration, sound effects

Audio `src` forms: a file in this chat's or project's folder (`song.wav`, or its `/workspace/...` path), `gallery:<id>`, or `sfx:<name>` from the library (a CC0 set plus the user's uploads):

```json find_cuts
{"action": "sfx", "query": "whoosh"}
```

```json edit_video
{"action": "save", "video": "sound", "spec": {"title": "Sound check", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Sound check", "style": "title", "duration": 6}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0}]}, {"kind": "audio", "name": "Voice", "clips": [{"narration": "Here is what changed this week.", "start": 0.5}, {"src": "sfx:whoosh", "start": 4}]}]}}
```

- `narration` is spoken by the server voice (Settings > Voice > Text to speech) at render; captions timed to the speech (the voice's word times when it gives them) are drawn by default. Its length is known at render (the save says `lengths of ... come from the sources at render`). A `duration` shorter than the speech cuts it there with a short fade, and the render says so.
- Narration captions itself: a `caption` text clip at the same time is for words nobody speaks. When both show, the save notes it and the narration's cue moves above the caption clip.
- The video ends with its last picture clip; audio running past it fades out there (`The picture ends at ...`). Spec `duration` (seconds) makes the video longer.
- Every sound effect clip with a plain `start` is a marker too (kind `sfx`, labelled with its name).

## L2 volume, fades, ducking, trims, loudness

- `volume` 0-4 (1 = as recorded); `fade_in` / `fade_out` 0-5 s; `duck: true` = this clip dips under narration and `voice` clips; `voice: true` on a video or audio clip counts it as speech for ducking.
- `in` / `out` (seconds in the source) trim; `speed` 0.25-4 (not on narration); `mute: true` silences a video clip; track `muted: true` silences a whole track.
- A `fade` or `crossfade` transition fades the sound with the picture (a crossfade's two sounds overlap at falling and rising level); on an audio track it takes `cut`, `fade` or `crossfade`, never `wipe`.
- Spec `loudness: true` normalises the mix to -14 LUFS; `{"target": -16}` picks another (-40 to -5).

```json edit_video
{"action": "get", "video": "sound"}
```

```json edit_video
{"action": "save", "video": "sound", "version": "<version>", "spec": {"title": "Sound check", "preset": "yt_1080p30", "loudness": true, "tracks": [{"kind": "text", "clips": [{"text": "Sound check", "style": "title", "duration": 6}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0, "in": 0.5, "out": 6.5, "volume": 0.7, "fade_in": 1, "fade_out": 1.5, "duck": true}]}, {"kind": "audio", "name": "Voice", "clips": [{"narration": "Here is what changed this week.", "start": 0.5}, {"src": "sfx:whoosh", "start": 4, "volume": 0.8}]}]}}
```

## L3 beats, markers, time references

`beats` finds the music's beats and downbeats and stores them on the timeline as markers (`src` = a music file; left out = the first music clip on the timeline; `meter` = beats per bar, default 4; `"save": false` only lists them):

```json find_cuts
{"action": "beats", "video": "sound"}
```

The reply reads `<n> BPM, <n> beats (<n> downbeats, 4/bar) in song.wav. Saved on timeline 'sound' (version ...)`. Then any clip `start` or `duration`, a `volume_keys` time and a chapter `t` may be a reference, resolved to seconds when you save (the edit list stores the seconds). A `duration` reference is where the clip ends (stored as that time minus the clip's start); a `volume_keys` reference becomes seconds from the clip's start; `in`, `out`, `fade_in`, `fade_out` and transitions are lengths and take seconds only:

- `{"beat": 9}`, `{"downbeat": 3}`, `{"bar": 2, "beat": 3}`, `{"onset": 4}`, `{"marker": "<label>"}`, each with `"offset": <s>`.
- Spec `markers [{t, kind, label}]` adds your own cues (kind `cue` by default; also beat, downbeat, onset, sfx, viseme).
- Run `beats` once per music file: a second run adds a second set of beat markers (each beat then counts twice). To redo it, save the spec without the beat markers, then run `beats` again.

```json edit_video
{"action": "get", "video": "sound"}
```

```json edit_video
{"action": "save", "video": "sound", "version": "<version>", "spec": {"title": "Sound check", "preset": "yt_1080p30", "markers": [{"t": 0.5, "kind": "downbeat"}, {"t": 1.0, "kind": "beat"}, {"t": 1.5, "kind": "beat"}, {"t": 2.0, "kind": "beat"}, {"t": 2.5, "kind": "downbeat"}, {"t": 2.0, "kind": "cue", "label": "reveal"}], "tracks": [{"kind": "text", "clips": [{"text": "Sound check", "style": "title", "duration": {"downbeat": 2}}, {"text": "Here it comes", "style": "caption", "start": {"marker": "reveal", "offset": 0.25}, "duration": 2}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0}]}, {"kind": "audio", "name": "Voice", "clips": [{"src": "sfx:whoosh", "start": {"beat": 5}}]}]}}
```

`beats` writes its markers into the edit list: `get` returns them under `markers`. A save replaces the whole list, so keep that `markers` list in the spec you send; references resolve against the markers in the spec you save (above: four beats and a cue written by hand, the shape `beats` stores). A spec without them fails with `no beat markers here`.

## L4 volume keys, voices, captions, scene sounds

- `volume_keys [[t, volume], ...]` (t from the clip's start) draws a volume curve over the clip; `volume` is then the start.
- Narration: `voice_name` picks a voice of the TTS engine; `captions: false` turns its captions off; `caption_style` title|lower_third|caption (default caption: centred, its middle at 86 % of the height; placement in [[Manual/Agent/Guides/Editing videos#Placement]]); `caption_font` a Visuals font (theme, worksans, figtree, sans, opendyslexic, serif, mono; another name is an error). One cue holds about 84 characters (2 lines) and never leaves a short orphan; captions move up out of a title box drawn over the picture.
- An animation clip's scene `sounds [{t, sfx, volume}]` become clips on a generated `Animation sounds` track (rebuilt on every save; `t` may be a beat reference counted from the clip start). Each keeps its clip (`clip`, `at`) and plays at that clip's start as rendered, so a clip before it whose length is known only at render does not move it.

```json edit_video
{"action": "save", "video": "voices", "spec": {"title": "Voices", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"duration": 4, "background": "#1f2430", "elements": [{"type": "circle", "x": "centre", "y": "middle", "anchor": "centre", "r": 120, "fill": "#ebcb8b"}], "sounds": [{"t": 1, "sfx": "pop"}]}}, "duration": 4}]}, {"kind": "audio", "clips": [{"src": "song.wav", "volume": 0.6, "volume_keys": [[0, 0], [1, 0.6], [3, 0.6], [4, 0]], "duck": true}, {"narration": "A slow, steady start.", "start": 0.3, "caption_style": "lower_third", "caption_font": "sans"}, {"narration": "No captions on this line.", "start": 2.5, "captions": false}]}]}}
```

## When to escalate

- L1 to L2: the mix is too loud, too quiet, starts abruptly, or the music drowns the voice.
- L2 to L3: a cut, title or sound must land on the music or on a named moment.
- L3 to L4: the level must change inside a clip, or the user names a voice or caption look; scene sounds when the animation itself makes the noise.

## Limits

Narration up to 5000 characters a clip; 4000 markers a timeline; volume 0-4; fades and transitions up to 5 s; 16 tracks and 400 clips; 60 min.

## Errors and stepping down

- `src '/workspace/song.wav' is outside this chat's folder and Shared/; copy it there, or use its Gallery id`: give the file's name in the folder (or its full `/workspace/Chats/...` path) or its `gallery:<id>`.
- `beats: no music clip on the timeline; give src.` / `beats: give src (a music file) or save a timeline with an audio clip first.`
- `tracks[0].clips[0].start: no beat markers here (a {"beat": n} time counts music beats from find_cuts action=beats ... or the spec's "markers" list); give one of those, or seconds`: run `beats` first, or step down to seconds.
- `...start.beat: 99 is out of range (1 to 15: 15 beats)` / `...start.marker: no marker labelled 'drop'; labels: reveal, whoosh`.
- `...caption_style: title | lower_third | caption`; `...caption_font: 'comic' is no Visuals font; one of theme, mono, sans, ...`.
- `...narration: 7800 characters; at most 5000 a clip (split the text over several narration clips)`.
- Sound off at render: listen to the preview, then step down a level (drop volume keys, then ducking) before trying again.

```json edit_video error
{"action": "save", "video": "nobeats", "spec": {"tracks": [{"kind": "text", "clips": [{"text": "On the beat", "start": {"beat": 3}, "duration": 2}]}]}}
```

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Guides/Editing videos]]: tracks, clips, preview and final.
- [[Manual/Agent/Storyboard to video guide]]: from a storyboard to the finished video.
- [[Manual/Agent/Camera and sound guide]]: beats, markers and sounds inside a scene or cutout.
- [[Manual/Agent/Faces and lip sync guide]]: characters speaking a narration line in sync.
- User side: [[Manual/Video timeline]], [[Manual/Camera, sound and style]].
- [[Manual/Agent/Video examples timeline]], [[Manual/Agent/Video examples layers and delivery]], [[Manual/Agent/Video examples sound and captions]]: verified examples, one feature each, by level.
