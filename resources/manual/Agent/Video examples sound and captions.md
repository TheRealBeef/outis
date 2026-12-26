---
area: visuals
title: Video examples sound and captions
summary: "Verified edit_video sound examples to copy, one feature each, by level: a music bed with volume, fades, trims, ducking and a volume curve, narration with its captions styled or off and two voices, sound effects from the library placed on cues, scene sounds, music beats and bars as times, and loudness."
aliases: [Video sound examples, Narration examples, Music examples, Captions examples]
---
# Video examples sound and captions

Verified edit_video sound examples to copy, one feature each, by level: a music bed with volume, fades, trims, ducking and a volume curve, narration with its captions styled or off and two voices, sound effects from the library placed on cues, scene sounds, music beats and bars as times, and loudness.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every call ran as written, in order, renders went through ffmpeg and were checked; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Copy `<version>` from the result before. `song.wav` stands in for the user's music in the chat folder. Read one section: `find_wiki` action `read`, target `Manual/Agent/Video examples sound and captions#<Section>`. Tracks and clips: [[Manual/Agent/Video examples timeline]]. The guide: [[Manual/Agent/Video sound and captions guide]].

## A music bed

Request: "Put my song under the title card."

**L1** Shows: an `audio` track with the music file from the chat folder; the video ends with its last picture clip and the music fades out there.
Gotcha: audio alone makes no picture; give a picture clip as long as the video should be (or spec `duration`).

```json edit_video
{"action": "save", "video": "bed", "spec": {"title": "Music bed", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Spring sale", "style": "title", "duration": 6}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0}]}]}}
```

**L2** Shows: the mix by numbers: `in` / `out` trim the song, `volume` 0.6, a 1 s fade in and 1.5 s fade out.
Gotcha: `in`, `out` and fades are seconds; `volume` 1 = as recorded, up to 4.

```json edit_video
{"action": "get", "video": "bed"}
```

```json edit_video
{"action": "save", "video": "bed", "version": "<version>", "spec": {"title": "Music bed", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Spring sale", "style": "title", "duration": 6}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0, "in": 0.5, "out": 6.5, "volume": 0.6, "fade_in": 1, "fade_out": 1.5}]}]}}
```

**L3** Shows: `duck: true`: the music dips under a narration line and comes back after it.
Gotcha: duck goes on the music, not on the voice; a voice-over file needs `voice: true` to count as speech.

```json edit_video
{"action": "get", "video": "bed"}
```

```json edit_video
{"action": "save", "video": "bed", "version": "<version>", "spec": {"title": "Music bed", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Spring sale", "style": "title", "duration": 6}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0, "in": 0.5, "out": 6.5, "volume": 0.6, "fade_in": 1, "fade_out": 1.5, "duck": true}]}, {"kind": "audio", "name": "Voice", "clips": [{"narration": "Everything is half price this week.", "start": 1}]}]}}
```

**L4** Shows: a volume curve: `volume_keys` `[t, volume]` from the clip's start swells the music up and back down.
Gotcha: `volume_keys` times count from the clip's start, not the video's.

```json edit_video
{"action": "get", "video": "bed"}
```

```json edit_video
{"action": "save", "video": "bed", "version": "<version>", "spec": {"title": "Music bed", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Spring sale", "style": "title", "duration": 6}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0, "volume": 0.3, "volume_keys": [[0, 0.3], [2, 1], [4, 1], [6, 0.2]]}]}]}}
```

```json render_video
{"action": "render", "video": "bed", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "bed", "wait": 120}
```

## Narration and its captions

Request: "Add a voice-over explaining the chart."

**L1** Shows: a `narration` line spoken by the server voice at render, captioned by default.
Gotcha: no `duration` needed: the speech sets it; a shorter `duration` cuts the speech with a fade (and says so).

```json edit_video
{"action": "save", "video": "voice", "spec": {"title": "Voice-over", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "Sales by quarter", "style": "title", "duration": 6}]}, {"kind": "audio", "clips": [{"narration": "Sales grew every quarter, with the biggest jump in the autumn.", "start": 0.5}]}]}}
```

**L2** Shows: the caption look: a lower-third style in the sans font.
Gotcha: `caption_style` is title, lower_third or caption; `caption_font` a Visuals font (theme, worksans, figtree, sans, opendyslexic, serif, mono).

```json edit_video
{"action": "get", "video": "voice"}
```

```json edit_video
{"action": "save", "video": "voice", "version": "<version>", "spec": {"title": "Voice-over", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "Sales by quarter", "style": "title", "duration": 6}]}, {"kind": "audio", "clips": [{"narration": "Sales grew every quarter, with the biggest jump in the autumn.", "start": 0.5, "caption_style": "lower_third", "caption_font": "sans"}]}]}}
```

**L3** Shows: two lines: one captioned, one spoken without captions, and a caption clip for words nobody says.
Gotcha: a caption clip over a captioned narration doubles the words; turn one off (`captions: false`) or keep them apart in time.

```json edit_video
{"action": "get", "video": "voice"}
```

```json edit_video
{"action": "save", "video": "voice", "version": "<version>", "spec": {"title": "Voice-over", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "Sales by quarter", "style": "title", "duration": 7}, {"text": "Figures in thousands", "style": "caption", "start": 5, "duration": 2}]}, {"kind": "audio", "clips": [{"narration": "Sales grew every quarter.", "start": 0.5}, {"narration": "The autumn jump came from the new shop.", "start": 3, "captions": false}]}]}}
```

**L4** Shows: two voices: `voice_name` picks a voice of the server's text-to-speech engine per line (a narrator and a guest).
Gotcha: names are the engine's own (the local Kokoro engine: `af_heart`, `bm_george` ...; an OpenAI-style endpoint: `alloy`, `onyx` ...), as Settings > Voice lists them; an OpenAI name on the local engine falls back to its default voice.

```json edit_video
{"action": "get", "video": "voice"}
```

```json edit_video
{"action": "save", "video": "voice", "version": "<version>", "spec": {"title": "Voice-over", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "Sales by quarter", "style": "title", "duration": 7}]}, {"kind": "audio", "clips": [{"narration": "Sales grew every quarter.", "start": 0.5, "voice_name": "af_heart"}, {"narration": "And the autumn was our best season yet.", "start": 3, "voice_name": "bm_george"}]}]}}
```

```json render_video
{"action": "render", "video": "voice", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "voice", "wait": 120}
```

## Sound effects on cues

Request: "A whoosh when the title flies in and a pop for the logo."

**L1** Shows: the library by word (`sfx` with `query`), then an effect clip `sfx:<name>` at a time.
Gotcha: `sfx:` names come from the library list; a made-up name is an error.

```json find_cuts
{"action": "sfx", "query": "whoosh"}
```

```json edit_video
{"action": "save", "video": "sfx", "spec": {"title": "Effects", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "Launch day", "style": "title", "start": 1, "duration": 4}]}, {"kind": "audio", "clips": [{"src": "sfx:whoosh", "start": 0.9}]}]}}
```

**L2** Shows: a cue marker and an effect placed on it, quieter (`volume` 0.8).
Gotcha: each plain-time effect clip is also a marker labelled with its name; cue labels must be unique to point at.

```json edit_video
{"action": "get", "video": "sfx"}
```

```json edit_video
{"action": "save", "video": "sfx", "version": "<version>", "spec": {"title": "Effects", "preset": "yt_1080p30", "background": "#1f2430", "markers": [{"t": 3, "kind": "cue", "label": "logo"}], "tracks": [{"kind": "text", "clips": [{"text": "Launch day", "style": "title", "start": 1, "duration": 4}]}, {"kind": "audio", "clips": [{"src": "sfx:whoosh", "start": 0.9}, {"src": "sfx:pop", "start": {"marker": "logo"}, "volume": 0.8}]}]}}
```

**L3** Shows: sounds inside an animation clip: the scene's `sounds` become an `Animation sounds` track, timed to the clip.
Gotcha: scene `t` is from the clip's start; move the clip and its sounds move with it.

```json edit_video
{"action": "save", "video": "sfx-scene", "spec": {"title": "Pop", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"duration": 3, "background": "#1f2430", "elements": [{"type": "circle", "x": "centre", "y": "middle", "anchor": "centre", "r": 140, "fill": "#ebcb8b", "animate": {"scale": [[0, 0], [1, 0], [1.2, 1.15], [1.4, 1]]}}], "sounds": [{"t": 1, "sfx": "pop"}]}}, "start": 1, "duration": 3}]}]}}
```

```json render_video
{"action": "render", "video": "sfx-scene", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "sfx-scene", "wait": 120}
```

## Cuts on the music's beats

Request: "Change the words on the beat of my song."

**L1** Shows: `beats` finds the song's tempo, beats and downbeats and stores them as markers on the timeline.
Gotcha: run `beats` once per song; a second run adds a second set (every beat then counts twice).

```json edit_video
{"action": "save", "video": "beat", "spec": {"title": "On the beat", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "Ready", "style": "title", "duration": 2}, {"text": "Set", "style": "title", "duration": 2}, {"text": "Go", "style": "title", "duration": 2}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0}]}]}}
```

```json find_cuts
{"action": "beats", "video": "beat"}
```

**L3** Shows: starts and ends as beat references, resolved to seconds at save: each word starts on a downbeat.
Gotcha: a save replaces the whole list: keep the `markers` that `get` returned in the spec, or every beat reference fails.

```json edit_video
{"action": "get", "video": "beat"}
```

The `get` reply holds the `markers` list `beats` stored; the spec below writes the same shape by hand (120 BPM, 4 beats a bar) so the example runs on its own.

```json edit_video
{"action": "save", "video": "beat", "version": "<version>", "spec": {"title": "On the beat", "preset": "yt_1080p30", "background": "#1f2430", "markers": [{"t": 0, "kind": "downbeat"}, {"t": 0.5, "kind": "beat"}, {"t": 1, "kind": "beat"}, {"t": 1.5, "kind": "beat"}, {"t": 2, "kind": "downbeat"}, {"t": 2.5, "kind": "beat"}, {"t": 3, "kind": "beat"}, {"t": 3.5, "kind": "beat"}, {"t": 4, "kind": "downbeat"}, {"t": 4.5, "kind": "beat"}, {"t": 5, "kind": "beat"}, {"t": 5.5, "kind": "beat"}, {"t": 6, "kind": "downbeat"}], "tracks": [{"kind": "text", "clips": [{"text": "Ready", "style": "title", "start": {"downbeat": 1}, "duration": {"downbeat": 2}}, {"text": "Set", "style": "title", "start": {"downbeat": 2}, "duration": {"downbeat": 3}}, {"text": "Go", "style": "title", "start": {"bar": 3, "beat": 1}, "duration": {"downbeat": 4}}]}, {"kind": "audio", "name": "Music", "clips": [{"src": "song.wav", "start": 0}]}]}}
```

```json render_video
{"action": "render", "video": "beat", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "beat", "wait": 120}
```

## Loudness for upload

Request: "Make it loud enough for YouTube."

**L1** Shows: spec `loudness: true` normalises the whole mix to -14 LUFS at render.
Gotcha: loudness is on the spec, not on a clip; set it for the final.

```json edit_video
{"action": "save", "video": "loud", "spec": {"title": "Loudness", "preset": "yt_1080p30", "loudness": true, "tracks": [{"kind": "text", "clips": [{"text": "Episode 4", "style": "title", "duration": 4}]}, {"kind": "audio", "clips": [{"src": "song.wav", "start": 0, "volume": 0.5}]}]}}
```

**L2** Shows: another target: -16 LUFS for a podcast feed.
Gotcha: the target is -40 to -5; `true` means -14.

```json edit_video
{"action": "get", "video": "loud"}
```

```json edit_video
{"action": "save", "video": "loud", "version": "<version>", "spec": {"title": "Loudness", "preset": "yt_1080p30", "loudness": {"target": -16}, "tracks": [{"kind": "text", "clips": [{"text": "Episode 4", "style": "title", "duration": 4}]}, {"kind": "audio", "clips": [{"src": "song.wav", "start": 0, "volume": 0.5}]}]}}
```

```json render_video
{"action": "render", "video": "loud", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "loud", "wait": 120}
```

## Related

- [[Manual/Agent/Video examples timeline]]: tracks, clips, transitions, preview and final.
- [[Manual/Agent/Video sound and captions guide]], [[Manual/Agent/Camera and sound guide]] (sound inside one animation).
- [[Manual/Agent/Faces and lip sync guide]]: characters speaking a narration line.
