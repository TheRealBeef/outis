---
area: visuals
title: Video examples layers and delivery
summary: "Verified edit_video examples to copy, one feature each, by level: tracks as layers (stacking, opacity, hidden tracks), checking with validate, editing beside the user with get and the version, the final render into the Gallery, and YouTube chapters with delivery text."
aliases: [Video delivery examples, Video layers examples, Final render examples]
---
# Video examples layers and delivery

Verified edit_video examples to copy, one feature each, by level: tracks as layers (stacking, opacity, hidden tracks), checking with validate, editing beside the user with get and the version, the final render into the Gallery, and YouTube chapters with delivery text.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every call ran as written, in order, renders went through ffmpeg and their frames were looked at; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Copy `<version>` from the result before. A `python` block stands in for the user's own file (run it with the python tool). Read one section: `find_wiki` action `read`, target `Manual/Agent/Video examples layers and delivery#<Section>`. Clips and transitions: [[Manual/Agent/Video examples timeline]]. Sound: [[Manual/Agent/Video examples sound and captions]]. The guide: [[Manual/Agent/Guides/Editing videos]].

## Tracks as layers

Request: "Put the logo over the photo, half see-through, and keep a draft note out of the picture."

```python
from PIL import Image, ImageDraw   # stands in for the user's photo: a sunset over hills
im = Image.new("RGB", (1600, 1000), "#f4a261")
d = ImageDraw.Draw(im)
for i in range(500):
    d.line((0, i, 1600, i), fill=(244 - i // 6, 162 - i // 5, 97 + i // 8))
d.ellipse((1050, 250, 1300, 500), fill="#ffd166")
d.polygon([(0, 1000), (0, 650), (500, 520), (900, 700), (1300, 560), (1600, 640), (1600, 1000)], fill="#264653")
im.save("sunset.jpg", quality=90)
```

**L1** Shows: tracks draw bottom to top: the picture track first, the logo's animation track after it, on top.
Gotcha: to restack, move a track in `tracks`; a clip's `z` orders clips inside one track only.

```json edit_video
{"action": "save", "video": "layers", "spec": {"title": "Layers", "preset": "yt_1080p30", "tracks": [{"kind": "image", "name": "Photo", "clips": [{"src": "sunset.jpg", "duration": 4, "fit": "cover"}]}, {"kind": "animation", "name": "Logo", "clips": [{"visual": {"tool": "draw_custom", "scene": {"width": 400, "height": 400, "duration": 4, "background": "none", "elements": [{"type": "circle", "x": 200, "y": 200, "anchor": "centre", "r": 160, "fill": "#58c4dd"}, {"type": "text", "text": "N", "x": 200, "y": 200, "anchor": "centre", "size": 200, "colour": "#101820"}]}}, "duration": 4, "x": "4%", "y": "6%", "w": "15%"}]}]}}
```

**L2** Shows: the logo at 60 % opacity, and a hidden text track: kept in the list for the user, left out of the picture.
Gotcha: `hidden` leaves a track's picture out but its sound still plays; `muted` silences it instead.

```json edit_video
{"action": "get", "video": "layers"}
```

```json edit_video
{"action": "save", "video": "layers", "version": "<version>", "spec": {"title": "Layers", "preset": "yt_1080p30", "tracks": [{"kind": "image", "name": "Photo", "clips": [{"src": "sunset.jpg", "duration": 4, "fit": "cover"}]}, {"kind": "animation", "name": "Logo", "clips": [{"visual": {"tool": "draw_custom", "scene": {"width": 400, "height": 400, "duration": 4, "background": "none", "elements": [{"type": "circle", "x": 200, "y": 200, "anchor": "centre", "r": 160, "fill": "#58c4dd"}, {"type": "text", "text": "N", "x": 200, "y": 200, "anchor": "centre", "size": 200, "colour": "#101820"}]}}, "duration": 4, "x": "4%", "y": "6%", "w": "15%", "opacity": 0.6}]}, {"kind": "text", "name": "Draft notes", "hidden": true, "clips": [{"text": "Swap in the final logo", "style": "caption", "duration": 4}]}]}}
```

```json render_video
{"action": "render", "video": "layers", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "layers", "wait": 120}
```

## Editing beside the user, preview and final

Request: "Shorten the title to two seconds and give me the final file."

**L1** Shows: `validate` runs every save check and saves nothing.
Gotcha: an unknown key is an error naming the nearest field; fix it before saving.

```json edit_video
{"action": "validate", "spec": {"title": "Episode 3", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Episode 3", "style": "title", "duration": 2}]}]}}
```

**L2** Shows: `get` gives the list and its `version`; the save carries that version, so the user's edits in the timeline window are not lost.
Gotcha: a stale version is refused with the current one: `get` again and redo the change on that.

```json edit_video
{"action": "save", "video": "episode", "spec": {"title": "Episode 3", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Episode 3", "style": "title", "duration": 4}, {"text": "Coming up: the results", "style": "caption", "start": 1, "duration": 3}]}]}}
```

```json edit_video
{"action": "get", "video": "episode"}
```

```json edit_video
{"action": "save", "video": "episode", "version": "<version>", "spec": {"title": "Episode 3", "preset": "yt_1080p30", "tracks": [{"kind": "text", "clips": [{"text": "Episode 3", "style": "title", "duration": 2}, {"text": "Coming up: the results", "style": "caption", "start": 1, "duration": 3}]}]}}
```

**L3** Shows: the final render: full size into the Gallery's Videos album; `status` names its Gallery id.
Gotcha: preview first; `status` with `wait` also returns when the next phase starts, so call it again until `done` (no sleep loops).

```json render_video
{"action": "render", "video": "episode", "mode": "final"}
```

```json render_video
{"action": "status", "video": "episode", "wait": 120}
```

```json render_video
{"action": "status", "video": "episode", "wait": 120}
```

## Chapters and delivery text

Request: "Add YouTube chapters and draft the description."

**L4** Shows: spec `chapters` (YouTube needs three, the first at 0:00) and `draft`, which writes title and description text to paste.
Gotcha: nothing is uploaded; the user posts it.

```json edit_video
{"action": "save", "video": "talk", "spec": {"title": "Planning talk", "preset": "yt_1080p30", "chapters": [{"t": 0, "title": "Intro"}, {"t": 3, "title": "The problem"}, {"t": 6, "title": "The fix"}], "tracks": [{"kind": "text", "clips": [{"text": "Intro", "style": "title", "duration": 3}, {"text": "The problem", "style": "title", "duration": 3}, {"text": "The fix", "style": "title", "duration": 3}]}]}}
```

```json render_video
{"action": "draft", "video": "talk"}
```

## Related

- [[Manual/Agent/Video examples timeline]]: clips, titles, footage, pictures and transitions.
- [[Manual/Agent/Video examples sound and captions]]: music, narration, sound effects, beats and loudness.
- [[Manual/Agent/Guides/Editing videos]], [[Manual/Agent/Storyboard to video guide]].
