---
area: visuals
title: Video examples timeline
summary: "Verified edit_video examples to copy, one feature each, by level: an animation on a timeline, titles and captions, footage trimmed and placed, pictures with Ken Burns and effects, and transitions between clips."
aliases: [Video examples, edit_video examples, Timeline examples, Editing examples]
---
# Video examples timeline

Verified edit_video examples to copy, one feature each, by level: an animation on a timeline, titles and captions, footage trimmed and placed, pictures with Ken Burns and effects, and transitions between clips.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every call ran as written, in order, renders went through ffmpeg and their frames were looked at; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Copy `<gallery_id>` and `<version>` from the result before. A `python` block stands in for the user's own file (run it with the python tool). Read one section: `find_wiki` action `read`, target `Manual/Agent/Video examples timeline#<Section>`. Layers, editing beside the user, the final and chapters: [[Manual/Agent/Video examples layers and delivery]]. Sound: [[Manual/Agent/Video examples sound and captions]]. The guide: [[Manual/Agent/Guides/Editing videos]].

## An animation on a timeline

Request: "Make a short video from the logo animation."

**L1** Shows: a Gallery animation as one clip: `src` = `gallery:<id>`, `duration` in seconds; then a preview and one wait.
Gotcha: no `{"animation": {...}}` wrapper: clips are flat; an animation of unknown length needs `duration`.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "duration": 3, "background": "#101820", "elements": [{"type": "circle", "id": "logo", "x": "centre", "y": 300, "anchor": "centre", "r": 120, "fill": "#ebcb8b", "animate": {"scale": [[0, 0.2], [1.2, 1]], "rotate": [[0, -90], [1.2, 0]]}}, {"type": "text", "text": "Northwind", "x": "centre", "y": 500, "anchor": "centre", "size": 64, "colour": "#eceff4", "animate": {"opacity": [[0.8, 0], [1.6, 1]]}}]}}
```

```json edit_video
{"action": "save", "video": "logo", "spec": {"title": "Logo sting", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"src": "gallery:<gallery_id>", "duration": 4}]}]}}
```

```json render_video
{"action": "render", "video": "logo", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "logo", "wait": 120}
```

**L2** Shows: numbers on the clip: a fade in and out, a label, and `loop` so the 3 s animation repeats over 6 s.
Gotcha: `get` first and save with its `version`; without `loop` a shorter animation holds its last frame.

```json edit_video
{"action": "get", "video": "logo"}
```

```json edit_video
{"action": "save", "video": "logo", "version": "<version>", "spec": {"title": "Logo sting", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "name": "Logo", "clips": [{"src": "gallery:<gallery_id>", "duration": 6, "loop": true, "fade_in": 0.5, "fade_out": 0.8, "label": "Sting"}]}]}}
```

**L3** Shows: an inline visual on a second track: a lower third drawn by draw_custom inside the edit list, over the logo.
Gotcha: later tracks draw on top; an inline `visual` takes draw_custom arguments as they are, under `visual`.

```json edit_video
{"action": "save", "video": "logo", "version": "<version>", "spec": {"title": "Logo sting", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "name": "Logo", "clips": [{"src": "gallery:<gallery_id>", "duration": 6, "loop": true, "fade_in": 0.5, "fade_out": 0.8}]}, {"kind": "animation", "name": "Strap", "clips": [{"visual": {"tool": "make_graphic", "recipe": "lower_third", "title": "Northwind", "subtitle": "Since 1998"}, "start": 2, "duration": 3.5}]}]}}
```

```json render_video
{"action": "render", "video": "logo", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "logo", "wait": 120}
```

## Titles and captions

Request: "Put a title and a caption over the clip."

**L1** Shows: text clips by style: `title` (centred high), `caption` (bottom centre).
Gotcha: text needs no visual; a narration line captions itself, so a caption clip is for words nobody speaks.

```json edit_video
{"action": "save", "video": "words", "spec": {"title": "Words", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "The harbour at dawn", "style": "title", "duration": 4}, {"text": "Filmed on the first day of spring", "style": "caption", "start": 1, "duration": 3}]}]}}
```

**L2** Shows: placement and type by numbers: top left with an anchor, a size in px and a font.
Gotcha: `x`, `y` are px of the 1920 x 1080 frame or `"NN%"`; `0.5` is half a pixel, not half the frame.

```json edit_video
{"action": "get", "video": "words"}
```

```json edit_video
{"action": "save", "video": "words", "version": "<version>", "spec": {"title": "Words", "preset": "yt_1080p30", "background": "#1f2430", "tracks": [{"kind": "text", "clips": [{"text": "The harbour at dawn", "style": "title", "x": "6%", "y": "8%", "anchor": "top_left", "size": 96, "font": "serif", "duration": 4}, {"text": "Filmed on the first day of spring", "style": "caption", "start": 1, "duration": 3}]}]}}
```

**L3** Shows: a cue marker by name: the caption starts at the `reveal` marker, a quarter second late.
Gotcha: a `{"marker": ...}` time resolves at save against the spec's own `markers`; keep the list in every save.

```json edit_video
{"action": "get", "video": "words"}
```

```json edit_video
{"action": "save", "video": "words", "version": "<version>", "spec": {"title": "Words", "preset": "yt_1080p30", "background": "#1f2430", "markers": [{"t": 1.5, "kind": "cue", "label": "reveal"}], "tracks": [{"kind": "text", "clips": [{"text": "The harbour at dawn", "style": "title", "x": "6%", "y": "8%", "anchor": "top_left", "size": 96, "font": "serif", "duration": 4}, {"text": "Filmed on the first day of spring", "style": "caption", "start": {"marker": "reveal", "offset": 0.25}, "duration": 2.5}]}]}}
```

```json render_video
{"action": "render", "video": "words", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "words", "wait": 120}
```

## Footage trimmed and placed

Request: "Use seconds 2 to 6 of my clip, then show it small in the corner."

```python
import subprocess   # stands in for the user's footage: 8 s test pattern with a tone
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=8",
                "-f", "lavfi", "-i", "sine=f=330:duration=8", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "harbour.mp4"], check=True)
```

**L1** Shows: a file in this chat's folder as a `video` clip; it plays whole with its sound.
Gotcha: `src` is a file name in the chat folder, a `/workspace/...` path in it, or `gallery:<id>`; other folders are refused.

```json edit_video
{"action": "save", "video": "footage", "spec": {"title": "Harbour", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "harbour.mp4"}]}]}}
```

**L2** Shows: `in` / `out` trim to seconds 2-6 of the source; `speed` 1.5 plays it faster (about 2.7 s).
Gotcha: give `out` or `duration`, never both; `in` at or past the source's end is an error at render.

```json edit_video
{"action": "get", "video": "footage"}
```

```json edit_video
{"action": "save", "video": "footage", "version": "<version>", "spec": {"title": "Harbour", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "harbour.mp4", "in": 2, "out": 6, "speed": 1.5}]}]}}
```

**L3** Shows: picture in picture: the clip a third of the frame wide near the bottom-right corner, turned 3 degrees, under a title.
Gotcha: `w` alone keeps the aspect; `anchor` says which corner `x`, `y` name; a turned clip needs a margin (96%, not `right_edge`) or its corner leaves the frame.

```json edit_video
{"action": "get", "video": "footage"}
```

```json edit_video
{"action": "save", "video": "footage", "version": "<version>", "spec": {"title": "Harbour", "preset": "yt_1080p30", "background": "#2e3440", "tracks": [{"kind": "text", "clips": [{"text": "Live from the harbour", "style": "title", "duration": 4}]}, {"kind": "video", "clips": [{"src": "harbour.mp4", "in": 2, "out": 6, "x": "96%", "y": "93%", "anchor": "bottom_right", "w": "33%", "rotate": 3}]}]}}
```

**L4** Shows: clip effects as video filters: a grade and grain on the footage, cropped to its left half.
Gotcha: `crop` is in source px or `"NN%"` of the source, before placement.

```json edit_video
{"action": "get", "video": "footage"}
```

```json edit_video
{"action": "save", "video": "footage", "version": "<version>", "spec": {"title": "Harbour", "preset": "yt_1080p30", "tracks": [{"kind": "video", "clips": [{"src": "harbour.mp4", "in": 2, "out": 6, "crop": {"x": 0, "w": "50%"}, "effects": ["grain", "vignette"]}]}]}}
```

```json render_video
{"action": "render", "video": "footage", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "footage", "wait": 120}
```

## A picture with Ken Burns

Request: "Slow zoom on the photo for five seconds."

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

**L1** Shows: an `image` clip with `ken_burns: true` (a slow zoom in) for 5 s.
Gotcha: an image clip lasts 5 s unless `duration` says otherwise; `fit` contain / cover / stretch decides how it fills the frame.

```json edit_video
{"action": "save", "video": "photo", "spec": {"title": "Sunset", "preset": "yt_1080p30", "tracks": [{"kind": "image", "clips": [{"src": "sunset.jpg", "duration": 5, "ken_burns": true}]}]}}
```

**L2** Shows: the move by numbers: from the whole picture to 1.4x on the sun (`x`, `y` = the point looked at).
Gotcha: Ken Burns `x`, `y` are points in the source picture (px or `"NN%"`), not the frame.

```json edit_video
{"action": "get", "video": "photo"}
```

```json edit_video
{"action": "save", "video": "photo", "version": "<version>", "spec": {"title": "Sunset", "preset": "yt_1080p30", "tracks": [{"kind": "image", "clips": [{"src": "sunset.jpg", "duration": 5, "fit": "cover", "ken_burns": {"from": {"zoom": 1, "x": "50%", "y": "50%"}, "to": {"zoom": 1.4, "x": "73%", "y": "37%"}}}]}]}}
```

**L3** Shows: a look on the picture: grade, film grain and a vignette from the effect catalogue.
Gotcha: effect names are the catalogue's (`about=effects`); a saved stack is used by its name.

```json edit_video
{"action": "get", "video": "photo"}
```

```json edit_video
{"action": "save", "video": "photo", "version": "<version>", "spec": {"title": "Sunset", "preset": "yt_1080p30", "tracks": [{"kind": "image", "clips": [{"src": "sunset.jpg", "duration": 5, "fit": "cover", "ken_burns": {"from": {"zoom": 1, "x": "50%", "y": "50%"}, "to": {"zoom": 1.4, "x": "73%", "y": "37%"}}, "effects": ["grade", "grain", "vignette"]}]}]}}
```

```json render_video
{"action": "render", "video": "photo", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "photo", "wait": 120}
```

## Transitions between clips

Request: "Join the title card and the end card smoothly."

**L1** Shows: a transition by name: `fade` on the second clip (out to the background, then in).
Gotcha: a transition belongs to the later clip and joins it to the one before on the same track.

```json edit_video
{"action": "save", "video": "joins", "spec": {"title": "Joins", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "make_graphic", "recipe": "title_card", "title": "Chapter one", "width": 1920, "height": 1080}, "duration": 3}, {"visual": {"tool": "make_graphic", "recipe": "end_card", "title": "Thanks for watching"}, "duration": 3, "transition": "fade"}]}]}}
```

**L2** Shows: a crossfade of 1 s: the clips overlap by its length (start left out, so the overlap is made for you).
Gotcha: an explicit `start` must leave room for the overlap, or the save names the latest start that works.

```json edit_video
{"action": "get", "video": "joins"}
```

```json edit_video
{"action": "save", "video": "joins", "version": "<version>", "spec": {"title": "Joins", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "make_graphic", "recipe": "title_card", "title": "Chapter one", "width": 1920, "height": 1080}, "duration": 3}, {"visual": {"tool": "make_graphic", "recipe": "end_card", "title": "Thanks for watching"}, "duration": 3, "transition": {"type": "crossfade", "duration": 1}}]}]}}
```

**L3** Shows: a wipe instead, and a fade out at the very end.
Gotcha: `wipe` is for pictures only; on an audio track use `cut`, `fade` or `crossfade`.

```json edit_video
{"action": "get", "video": "joins"}
```

```json edit_video
{"action": "save", "video": "joins", "version": "<version>", "spec": {"title": "Joins", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "make_graphic", "recipe": "title_card", "title": "Chapter one", "width": 1920, "height": 1080}, "duration": 3}, {"visual": {"tool": "make_graphic", "recipe": "end_card", "title": "Thanks for watching"}, "duration": 3, "transition": {"type": "wipe", "duration": 0.8}, "fade_out": 1}]}]}}
```

```json render_video
{"action": "render", "video": "joins", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "joins", "wait": 120}
```

## Related

- [[Manual/Agent/Video examples layers and delivery]]: tracks as layers, validate, get and save, the final, chapters.
- [[Manual/Agent/Video examples sound and captions]]: music, narration, sound effects, beats and loudness.
- [[Manual/Agent/Guides/Editing videos]], [[Manual/Agent/Storyboard to video guide]].
- [[Manual/Agent/Storyboard examples seed and render]]: a board drafted as an edit list.
