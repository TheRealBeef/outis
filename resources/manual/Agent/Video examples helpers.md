---
area: visuals
title: Video examples helpers
summary: "Verified edit_video helper examples to copy, one feature each, by level: probe a file's length and streams, find scene changes, find silences and cut them, measure loudness, make a thumbnail (title card, frame, both) and transcribe speech to SRT captions."
aliases: [Video helper examples, probe examples, transcribe examples, thumbnail examples]
---
# Video examples helpers

Verified edit_video helper examples to copy, one feature each, by level: probe a file's length and streams, find scene changes, find silences and cut them, measure loudness, make a thumbnail (title card, frame, both) and transcribe speech to SRT captions.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every call ran as written, in order (ffmpeg in a stand-in for the sandbox), and its result was checked; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. The helpers read a `src` (a file in this chat's folder, `/workspace/...`, or `gallery:<id>`) and change nothing; ffmpeg ones need the sandbox, `transcribe` the app's Whisper. Read one section: `find_wiki` action `read`, target `Manual/Agent/Video examples helpers#<Section>`. Clips: [[Manual/Agent/Video examples timeline]]. The guide: [[Manual/Agent/Guides/Editing videos#L4 effects, inline visuals, helpers, hand-off]].

## Probe a file

Request: "How long is the clip I uploaded, and has it got sound?"

```python
import subprocess   # stands in for the user's footage: 3 s pattern, 3 s red, a tone with 2 s of silence in the middle
subprocess.run(["ffmpeg", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=3",
                "-f", "lavfi", "-i", "color=c=#bf616a:size=1280x720:rate=25:duration=3",
                "-f", "lavfi", "-i", "sine=f=440:duration=2", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2",
                "-f", "lavfi", "-i", "sine=f=330:duration=2",
                "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a][4:a]concat=n=3:v=0:a=1[a]",
                "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "footage.mp4"],
               check=True)
```

**L1** Shows: `probe` gives the length, picture size and whether there is sound.
Gotcha: a video clip of unknown length needs `duration` or `out`; probe tells you what to give.

```json find_cuts
{"action": "probe", "src": "footage.mp4"}
```

**L2** Shows: the probed length used as numbers: the last 2 s of the file as a clip (`in` 4, `out` 6).
Gotcha: `in` at or past the file's end fails at render; probe first when the user names "the end".

```json edit_video
{"action": "save", "video": "tail", "spec": {"title": "The ending", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "footage.mp4", "in": 4, "out": 6}]}]}}
```

## Scene changes

Request: "Split my clip at each shot change."

**L1** Shows: `scenes` lists the times the picture changes (threshold 0.3).
Gotcha: the times are seconds in the source; use them as `in` / `out`, not as timeline `start`.

```json find_cuts
{"action": "scenes", "src": "footage.mp4"}
```

**L2** Shows: the `threshold` as a number (0.05 to 0.9): lower also finds soft changes (fades, slow pans), higher only hard cuts.
Gotcha: "0 scene changes" at a high threshold does not mean one shot: this cut scores about 0.46, so 0.6 finds nothing; lower it before concluding (handheld footage gives false cuts below about 0.15).

```json find_cuts
{"action": "scenes", "src": "footage.mp4", "threshold": 0.2}
```

**L3** Shows: the two shots as two clips, reordered (red shot first), joined by a crossfade.
Gotcha: give each clip its own `in` / `out` from the scene times.

```json edit_video
{"action": "save", "video": "shots", "spec": {"title": "Shots swapped", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "footage.mp4", "in": 3, "out": 6}, {"src": "footage.mp4", "in": 0, "out": 3, "transition": {"type": "crossfade", "duration": 0.5}}]}]}}
```

## Silences

Request: "Cut the dead air out of my recording."

**L1** Shows: `silences` lists quiet ranges (default under -35 dB for 1 s or more).
Gotcha: the ranges are in the source's seconds; the result says how to cut them with `in` / `out`.

```json find_cuts
{"action": "silences", "src": "footage.mp4"}
```

**L2** Shows: the numbers: `noise_db` (how quiet counts as silent) and `min_silence` (how long).
Gotcha: a noisy room needs a higher `noise_db` (-30); a short `min_silence` cuts natural pauses too.

```json find_cuts
{"action": "silences", "src": "footage.mp4", "noise_db": -45, "min_silence": 1.5}
```

**L3** Shows: the cut: two clips around the silent 2-4 s, back to back.
Gotcha: keep a little of each pause (here 0.1 s) or speech sounds clipped.

```json edit_video
{"action": "save", "video": "tight", "spec": {"title": "Dead air cut", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "footage.mp4", "in": 0, "out": 2.1}, {"src": "footage.mp4", "in": 3.9, "out": 6}]}]}}
```

## Loudness

Request: "Is my clip too quiet for YouTube?"

**L1** Shows: `loudness` measures integrated loudness (LUFS), range and true peak.
Gotcha: measuring changes nothing; the render normalises only with spec `loudness`.

```json find_cuts
{"action": "loudness", "src": "footage.mp4"}
```

**L2** Shows: the fix on the edit list: `loudness: true` (-14 LUFS) at render.
Gotcha: normalise once on the whole mix, not with `volume` per clip.

```json edit_video
{"action": "save", "video": "loud-clip", "spec": {"title": "Normalised", "preset": "yt_1080p30", "loudness": true, "tracks": [{"kind": "video", "clips": [{"src": "footage.mp4"}]}]}}
```

## A thumbnail

Request: "Make a YouTube thumbnail for the video."

**L1** Shows: `text` alone makes a 1280 x 720 title-card thumbnail into the Gallery.
Gotcha: a thumbnail is a Gallery picture, not part of the video; the user uploads it with the video.

```json render_video
{"action": "thumbnail", "text": "Harbour at dawn"}
```

**L2** Shows: a frame of the footage at `at` seconds instead.
Gotcha: pick a moment the picture is clear (`scenes` gives shot starts); `at` past the end has no frame.

```json render_video
{"action": "thumbnail", "src": "footage.mp4", "at": 4.5}
```

**L3** Shows: the frame and a title with a subtitle drawn on it.
Gotcha: keep the title short (it is drawn large); the frame is cropped to fill 16:9.

```json render_video
{"action": "thumbnail", "src": "footage.mp4", "at": 1.5, "text": "Harbour at dawn", "subtitle": "Episode 3"}
```

## Transcribe to captions

Request: "Caption the interview."

**L1** Shows: `transcribe` runs the app's Whisper (faster-whisper) on the file and saves an SRT beside the edit lists; the reply holds the SRT text.
Gotcha: the first run downloads the Whisper model (tiny / base / small) to the app; with no model and no network it fails with `transcribe did not run: - transcribe: transcription failed: ...`; say so and offer `narration` captions or typed caption clips.

```json transcribe_media whisper
{"path": "footage.mp4", "format": "srt"}
```

**L2** Shows: the SRT's lines as caption clips: each cue's start and length from its timestamps.
Gotcha: SRT times are `00:00:01,200` (comma for decimals): convert to seconds (1.2).

```json edit_video
{"action": "save", "video": "interview", "spec": {"title": "Interview", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "footage.mp4"}]}, {"kind": "text", "clips": [{"text": "Welcome to the harbour.", "style": "caption", "start": 0.4, "duration": 1.4}, {"text": "We start at dawn.", "style": "caption", "start": 4.2, "duration": 1.5}]}]}}
```

## Related

- [[Manual/Agent/Video examples timeline]], [[Manual/Agent/Video examples layers and delivery]], [[Manual/Agent/Video examples sound and captions]].
- [[Manual/Agent/Guides/Editing videos]]: every helper and field.
