---
area: video
title: Editing videos
summary: "Agent guide to edit_video in Outis by level: L1 media bin, save, preview and final; L2 edit beside the user, layers, placement (px, anchor, rotate), transitions; L3 several videos, the storyboard draft, finals back on a timeline; L4 effects, inline visuals, helpers and hand-off; render jobs, limits and the exact errors; calls to copy."
aliases: [Video guide, edit_video guide, Timeline guide, Media bin guide, Project videos guide, Render jobs guide]
---
# Editing videos

Agent guide to edit_video in Outis by level: L1 media bin, save, preview and final; L2 edit beside the user, layers, placement (px, anchor, rotate), transitions; L3 several videos, the storyboard draft, finals back on a timeline; L4 effects, inline visuals, helpers and hand-off; render jobs, limits and the exact errors; calls to copy.

An edit list (JSON timeline) is the source; the app renders it with ffmpeg in the sandbox (never write ffmpeg or shell for it). The user sees and edits the same timeline in the Video timeline window ([[Manual/Video timeline]]). Field reference in one line: `edit_video` `action: "help"`. Sound, narration and beats: [[Manual/Agent/Video sound and captions guide]]. Every call below runs as written.

## Procedure

1. Always start at L1: `media` for ids, `save` a spec with one track per kind, `render` `mode=preview`.
2. `status` `wait=60` returns when the render ends or its next phase starts (no sleep loops).
3. Edit with L2: `get` first, change what the user asked, `save` with that `version`.
4. Escalate only the part L2 cannot say (L3 timelines and references, L4 effects and helpers).
5. `render` `mode=final`: the Gallery's Videos album, with the edit list kept beside it.

## Where videos live

- A chat's videos belong to the chat; in a project chat they belong to the project and every chat of the project shares them. `project` picks another project of yours.
- Each video has an id: `main` by default, `video: "<id>"` for another (a new id makes a new video). `list` shows them with their versions.
- `media` is the media bin: everything this chat or project made (animations, visuals, videos, images in the Gallery) plus media files in its folder. Use each line's id as a clip `src` as given (`gallery:<id>`, a `/workspace/...` path, or a file name in the folder).

```json make_graphic expect=title_card
{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", "look": "cinematic"}
```

```json edit_video expect=Media+of
{"action": "media"}
```

## L1 save, preview, final

1. Save the edit list. Tracks draw bottom to top (later tracks on top); a clip's `start` defaults to the end of the clip before it on its track; times in seconds (`"1:05"` and `"12s"` read too).

```json edit_video expect=Saved
{"action": "save", "spec": {"title": "Episode 3", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"src": "gallery:<id>", "duration": 5}]}, {"kind": "text", "clips": [{"text": "Ada Lovelace", "subtitle": "Analyst", "style": "lower_third", "start": 1, "duration": 4}]}, {"kind": "audio", "clips": [{"narration": "Welcome to episode three.", "start": 0.5}]}]}}
```

2. Preview (small: 480 px on the shorter side, at most 30 fps; a background job), then `status` once later.

```json render_video expect=Render+started
{"action": "render", "mode": "preview"}
```

```json render_video expect=done
{"action": "status"}
```

3. Final (full size; Gallery, Videos album).

```json render_video expect=Render+started
{"action": "render", "mode": "final"}
```

- Presets: `yt_1080p30` (1920x1080 30 fps, default), `yt_1080p60`, `4k30` (3840x2160), `shorts_1080x1920` (portrait); `1080p`, `4k`, `shorts`, `vertical` read too. `format` mp4 (h264 / aac) | webm (vp9 / opus).
- Track kinds: `video`, `image`, `animation`, `text`, `audio` (music, sfx, narration, voice read as audio; titles, captions as text; visual as animation).
- `render` with `spec` (and `version`) saves first; with `storyboard` it saves the board's draft first.

## L2 edit beside the user

The user (or another chat of the project) may change the same list. Always `get` before editing and pass its `version` to `save`; a stale version is refused with the current one.

```json edit_video expect=version
{"action": "get"}
```

```json edit_video expect=Saved
{"action": "save", "version": "<version>", "spec": {"title": "Episode 3", "preset": "yt_1080p30", "background": "#101820", "tracks": [{"kind": "animation", "name": "Story", "clips": [{"src": "gallery:<id>", "duration": 5, "fade_in": 0.5, "label": "Intro"}, {"visual": {"tool": "make_graphic", "recipe": "end_card", "title": "Thanks for watching"}, "duration": 6, "transition": {"type": "crossfade", "duration": 0.5}}]}, {"kind": "image", "name": "Picture in picture", "clips": [{"src": "gallery:<id>", "start": 1, "duration": 3, "x": "right_edge", "y": "top_edge", "anchor": "top_right", "w": "28%", "rotate": -4, "opacity": 0.9, "transition": "fade"}]}, {"kind": "audio", "clips": [{"narration": "Welcome to episode three.", "start": 0.5}, {"src": "sfx:whoosh", "start": 4.8}]}]}}
```

- `transition {type cut|fade|crossfade|wipe, duration (default 0.5, up to 5)}` joins a clip to the one before it on its track (a name alone works; dissolve = crossfade, slide = wipe). A crossfade overlaps them: leave `start` out and it overlaps for you. `fade_in` / `fade_out` on any clip.
- Position (video, image, animation): [[#Placement]]; none = the clip fills the frame by `fit` contain | cover | stretch; `opacity` 0-1.
- Spec `background` (#rrggbb) shows where no clip draws; track `name` and clip `label` name them in the timeline.

**Layers are tracks.** A later visual track draws over an earlier one: restack by moving a track in `tracks`. `hidden: true` leaves a track's picture out (its sound still plays); `z` orders overlapping clips inside one track (higher in front). `locked: true` stops edits in the timeline window (you can still save); `muted: true` silences it.

```json edit_video expect=Valid
{"action": "validate", "spec": {"title": "Check", "tracks": [{"kind": "text", "hidden": true, "clips": [{"text": "Draft note", "style": "caption", "duration": 3}]}, {"kind": "text", "locked": true, "clips": [{"text": "Soon", "style": "title", "duration": 3}]}]}}
```

`validate` runs every save check and saves nothing (`Valid (nothing saved)`); errors name the field and end with `Every field: edit_video action=help.`

## Placement

As on scenes and storyboards ([[Manual/Agent/Coordinates and placement guide]]):

- Frame: px, (0, 0) top-left, +y down; 1920 x 1080 (`shorts_1080x1920`: 1080 x 1920). The render scales it (`4k30` = x2).
- Values: a number = px; `"NN%"` of the frame; words (`centre`, `right_edge`, `top_edge`, `offscreen_left` ...; sizes `half`, `third` ...). No 0-1 fractions: `0.5` is half a pixel (noted).
- `x`, `y` = the clip's `anchor` point (top_left default; centre, bottom_right ...); a missing `x` or `y` centres that axis.
- `w`, `h`: one alone keeps the aspect; both = a box filled by `fit` (cover, contain, stretch).
- `scale` (`scale_x`, `scale_y`): multiplier about the pivot; negative mirrors. `rotate`: degrees clockwise about the box centre; `origin` moves the pivot.
- About the source (px or `"NN%"`): `crop {x, y, w, h}`; `ken_burns` ends `{zoom, x, y}` (`x`, `y` = the point looked at).
- Text: `x`, `y` = the anchor point of the words' block, lines aligned to its side. Defaults: title `centre`, `28%`, anchor centre; lower_third `6%`, `76%`, top_left (the plate); caption `centre`, `86%`, centre.

A logo bottom right, 20 % wide, turned 10 degrees clockwise, its right half only; a caption hanging from the top:

```json edit_video expect=Valid
{"action": "validate", "spec": {"title": "Placement", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"elements": [{"type": "rect", "x": 0, "y": 0, "w": "full", "h": "full", "fill": "#bf616a"}]}}, "duration": 3, "x": "right_edge", "y": "bottom_edge", "anchor": "bottom_right", "w": "20%", "rotate": 10, "crop": {"x": "50%", "w": "50%"}}]}, {"kind": "text", "clips": [{"text": "From the top", "style": "caption", "y": "top_edge", "anchor": "top", "duration": 3}]}]}}
```

## Clip fields

- Any clip: `id` (filled `c1` ...), `start`, `duration`, `fade_in`, `fade_out`, `transition`, `label`.
- `video`: `src`, `in`, `out` (seconds in the source; `out` or `duration`, not both), `speed` 0.25-4, `crop`, placement (`x`, `y`, `w`, `h`, `anchor`, `scale`, `rotate`, `origin`, `z`), `fit`, `opacity`, `volume` 0-4, `volume_keys [[t, v]]`, `mute`, `voice`, `effects`.
- `image`: `src`, `duration` (default 5 s), `ken_burns` (true = slow zoom in, or `{from: {zoom 1-5, x, y}, to: {...}}`), `crop`, placement, `fit`, `opacity`, `effects`.
- `animation`: `visual` (make_graphic arguments, flat: `{"visual": {...}, "duration": 6}`) or `src` (`gallery:<id>` of an animated visual, an animated `.webp` / `.gif` / `.png`, or a video file, played without sound); `duration`; `loop` (shorter frames repeat; else the last frame holds); placement, `opacity`, `effects`. A scene keeps its background colour unless it is `"none"` or over picture on a lower track.
- `text`: `text`, `subtitle`, `style` title|lower_third|caption, `duration` (default 5 s), `x`, `y`, `anchor`, `w` (wrap width), `size` (8-400 px), `font` (theme, worksans, figtree, sans, opendyslexic, serif, mono; default the Visuals setting; another name is an error), `theme` dark|light|app.
- `audio`: `src` (with `in`, `out`, `speed`) or `narration` (with `voice_name`, `captions`, `caption_style`, `caption_font`), `volume`, `volume_keys`, `duck`, `voice` ([[Manual/Agent/Video sound and captions guide]]).
- Read too: trim_in / trim_out = in / out, source / path / file = src, length = duration, kenburns = ken_burns, tts / say = narration, rotation = rotate, camelCase names. Any other key is an error naming the nearest field.

## L3 several videos, from a storyboard, back from the Gallery

- A second video in the same chat or project: give `video`.

```json edit_video expect=teaser
{"action": "save", "video": "teaser", "spec": {"title": "Teaser", "preset": "shorts_1080x1920", "tracks": [{"kind": "text", "clips": [{"text": "Episode 3 soon", "style": "title", "duration": 3}]}]}}
```

```json edit_video expect=teaser
{"action": "list"}
```

- Spec `markers` and `{"beat": n}` / `{"marker": "<label>"}` times: [[Manual/Agent/Video sound and captions guide#L3 beats, markers, time references]]. Spec `chapters [{t, title}]` set YouTube chapters; spec `duration` fixes the video's length.
- From a storyboard: `save` with `storyboard: "<id>"` (or `"<id>#<panel>"`) and no spec drafts one clip per panel; `get` and refine ([[Manual/Agent/Storyboard to video guide]]).
- A finished render back on a timeline: `open` with `gallery_id` (the final's Gallery id from `status`); a new id (`<id>-2`) when that timeline now holds something else.
- `spec_path` (a `.json` edit list in the folder) works in place of `spec` for save and validate.

## L4 effects, inline visuals, helpers, hand-off

- `effects` on video, image and animation clips: names or `{kind, ...}` from the effect catalogue run as video filters (blur, motion_blur, chromatic, vignette, grain, sharpen, grade, curves, levels, hue_sat, pixelate, posterise, ink, scanlines, letterbox, flicker, film), or a saved stack by name ([[Manual/Agent/Effects and style guide]]).
- Inline `visual` clips over picture on a lower track: the last one without `duration` ends with the picture under it; a `title_card` there holds about 2.9 s (at most 60 % of the picture) and fades; each gets a short exit fade. Title blocks: [[Manual/Agent/Guides/Title cards and blocks]].
- Helpers on a `src`: `probe` (length, size, audio), `scenes` (`threshold` 0.05-0.9), `silences` (`noise_db`, `min_silence`), `loudness`, `transcribe` (SRT beside the edit lists), `thumbnail` (`at` seconds and / or `text`; text alone = a title card into the Gallery). They need the sandbox.
- From the edit list: `chapters` (from `chapters` or title text clips; YouTube shows them from 3 entries, the first at 0:00) and `draft` (title and description text to paste). Nothing is uploaded: the user posts it.

```json edit_video expect=Saved
{"action": "save", "video": "graded", "spec": {"title": "Graded", "preset": "yt_1080p30", "chapters": [{"t": 0, "title": "Intro"}, {"t": 3, "title": "Results"}, {"t": 6, "title": "Outro"}], "tracks": [{"kind": "image", "clips": [{"src": "gallery:<id>", "duration": 9, "ken_burns": {"from": {"zoom": 1, "x": "50%", "y": "50%"}, "to": {"zoom": 1.3, "x": "40%", "y": "50%"}}, "effects": ["grain", "vignette"]}]}]}}
```

```json render_video expect=Description
{"action": "draft", "video": "graded"}
```

## Render jobs

- `render` answers `Render started (preview, job <id>)` (or `Already rendering`); the job shows in the Running window with progress and Cancel.
- `status`: `job <id> <mode>: running; <phase> <n>%; frame ..., fps, about <t> left` while it runs; then `done` (a final adds `Gallery id <id> (<url>)`), `failed` (the reason and the ffmpeg log tail), `stopped` (cancelled) or `interrupted` (the app stopped it; render again).
- `cancel` stops the running render and answers with its end state (`Cancelled. ...`), or `Nothing renders for 'main'.`
- A render with no progress for 180 s is stopped as stalled. One ffmpeg pass may take 10 min plus about 12x the timeline at 1080p30, capped by Settings > Agent Tools > Long runs > Advanced (video render time limit, default 120 min).

## Limits

60 min of timeline, 4K (3840 px either way), 4 GB per file, 16 tracks, 400 clips, a 512 KB edit list, 3000 frames per animation clip (more are cut, with a note), transitions and fades up to 5 s.

## When to escalate

- L1 to L2: something to move, trim, layer or join differently, or the user edits beside you.
- L2 to L3: a second video, cuts on cues, a storyboard plan, or a final to rework.
- L3 to L4: effects on footage, an animation made inside the edit list, or delivery text.
- Step down when a render fails: drop effects, then inline visuals (render them with make_graphic and use the Gallery id), then transitions.

## Errors and stepping down

- `tracks[0].clips[0].src: give a /workspace/... path or gallery:<id> (action media lists them)`: take the id from `media`.
- `src '<path>' is outside this chat's folder and Shared/; copy it there, or use its Gallery id`; `src '<path>': no such file` (at save and validate).
- At render: `clip c1: in 12 s is at or past the end of clip.mp4 (10.00 s long)`; an `out` or `crop` past the source is cut, with a note.
- `This edit list changed since you read it (now version <v>)`: `get`, apply your change to that spec, save with its version.
- `tracks[0].clips[1].start: crossfade of 1s needs this clip to start by 2 (the clip before ends at 3); or leave start out`.
- `tracks[0].clips[0]: clip fields are flat: {"visual": {...make_graphic args}, "duration": 8}, not {"animation": {"visual": ...}}`.
- `No length for clip c2; set duration: 5 on clip c2 (seconds), or out ...` (at render): set one of them.
- `tracks[0].kind: 'film' is not one of ...`, `preset: 'hd' is not one of ...`, `...fit: contain ... or stretch`: pick from the list given.
- `...x: 'middle_left' is not a position; ...`, `...anchor: unknown anchor 'upper'`.
- `Video rendering runs ffmpeg in the sandbox container, and no sandbox container is set up ...`: the edit list is saved; tell the user the render needs the sandbox.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Video sound and captions guide]]: music, narration, captions, beats, markers.
- [[Manual/Agent/Storyboard to video guide]]: from a storyboard to the finished video.
- [[Manual/Agent/Guides/Title cards and blocks]]: titles, name straps, end cards, bumpers as clips.
- [[Manual/Agent/Guides/Manim route]] (maths clips), [[Manual/Agent/Effects and style guide]] (clip effects).
- User side: [[Manual/Video timeline]].
