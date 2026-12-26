---
area: visuals
title: Code frames examples Pillow and helpers
summary: "Verified outis_anim and Pillow examples to copy, one feature each, by level: Frames from a draw function, holds and timing, easing, a preview sheet before a long run, values as colours, a sprite sheet, text that fits with a soft shadow, and an animated WebP file handed in as it is, re-timed by the call."
aliases: [outis_anim examples, Pillow examples, Frames examples, Sprite sheet examples]
---
# Code frames examples Pillow and helpers

Verified outis_anim and Pillow examples to copy, one feature each, by level: Frames from a draw function, holds and timing, easing, a preview sheet before a long run, values as colours, a sprite sheet, text that fits with a soft shadow, and an animated WebP file handed in as it is, re-timed by the call.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every script ran as written in a chat folder, every call after it too, and the frames were looked at; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Run the `python` block with the python tool, then the `draw_custom` call; copy `<gallery_id>` from the result before. Read one section: `find_wiki` action `read`, target `Manual/Agent/Code frames examples Pillow and helpers#<Section>`. Plots and simulations: [[Manual/Agent/Code frames examples matplotlib and NumPy]]. References: [[Manual/Agent/outis_anim helpers]], [[Manual/Agent/Pillow]].

## Frames from a draw function

Request: "A loading dot that pulses."

**L1** Shows: `out.render(draw, duration=s)` calls `draw(t, i)` once per frame and keeps what it returns.
Gotcha: every frame at one size: frames of another size are resized to the first and blur.

```python
import math
from PIL import ImageDraw
from outis_anim import Frames, new_canvas

def draw(t, i):
    im = new_canvas(480, 270, "#101820")
    r = 30 + 25 * math.sin(2 * math.pi * t)   # one pulse a second
    ImageDraw.Draw(im).ellipse((240 - r, 135 - r, 240 + r, 135 + r), fill="#f0ac5f")
    return im

with Frames("pulse", fps=12, alt="An orange dot swells and shrinks once a second") as out:
    out.render(draw, duration=2)
```

```json draw_custom
{"from_workspace": "pulse.frames"}
```

**L2** Shows: the call re-times without running the code: 24 fps plays the same 24 frames twice as fast; `loop` false plays once.
Gotcha: `replace` keeps the same Gallery item; leave it out and every retry is a new item.

```json draw_custom
{"from_workspace": "pulse.frames", "replace": "<gallery_id>", "fps": 24, "loop": false}
```

## Holds and timing

Request: "A 3-2-1 countdown that stays on Go."

**L1** Shows: `hold=n` shows a frame for n frame times: a pause without copies (1 s per number, 2 s on Go at 4 fps).
Gotcha: Pillow 10+ has no `textsize`; `anchor="mm"` centres text on a point.

```python
from PIL import ImageDraw
from outis_anim import Frames, new_canvas

with Frames("count", fps=4, alt="3, 2, 1 counted down, then Go held for two seconds") as out:
    for word in ["3", "2", "1", "Go"]:
        im = new_canvas(480, 270, "#101820")
        ImageDraw.Draw(im).text((240, 135), word, fill="#f0ac5f", anchor="mm", font_size=110)
        out.add(im, hold=8 if word == "Go" else 4)
```

```json draw_custom
{"from_workspace": "count.frames", "loop": false}
```

**L3** Shows: easing: each number drops into place with `tween(..., "back")` (a small overshoot) instead of appearing.
Gotcha: `ease` / `tween` take t from 0 to 1; scale your own time into that range.

```python
from PIL import ImageDraw
from outis_anim import Frames, new_canvas, tween

with Frames("count2", fps=24, alt="3, 2, 1 drop into place with a small bounce, then Go") as out:
    for word in ["3", "2", "1", "Go"]:
        for i in range(24):
            im = new_canvas(480, 270, "#101820")
            y = tween(70, 135, min(1.0, i / 12), "back")
            ImageDraw.Draw(im).text((240, y), word, fill="#f0ac5f", anchor="mm", font_size=110)
            out.add(im, hold=24 if (word == "Go" and i == 23) else 1)
```

```json draw_custom
{"from_workspace": "count2.frames", "loop": false}
```

## A preview sheet before a long run

Request: "A 10-second particle swirl; check it before rendering it all."

**L2** Shows: `preview=[...]` draws only those frames (ints = indices, floats = seconds) into `swirl.preview.png`; one look, then the full run without `preview`.
Gotcha: with `preview`, the loop must ask `out.indices(count)` or use `out.render`, or every frame is still drawn.

```python
import math
from PIL import ImageDraw
from outis_anim import Frames, new_canvas

def draw(t, i):
    im = new_canvas(480, 270, "#0b1020")
    d = ImageDraw.Draw(im)
    for k in range(60):
        a = k * 0.6 + t * (0.5 + k / 60)
        r = 20 + k * 1.8
        x, y = 240 + r * math.cos(a), 135 + 0.6 * r * math.sin(a)
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(120 + k * 2, 160, 255))
    return im

with Frames("swirl", fps=24, count=240, preview=[0, 2.5, 5.0, 239]) as out:
    out.render(draw)
```

```json inspect_media
{"path": "swirl.preview.png"}
```

```python
import math
from PIL import ImageDraw
from outis_anim import Frames, new_canvas

def draw(t, i):
    im = new_canvas(480, 270, "#0b1020")
    d = ImageDraw.Draw(im)
    for k in range(60):
        a = k * 0.6 + t * (0.5 + k / 60)
        r = 20 + k * 1.8
        x, y = 240 + r * math.cos(a), 135 + 0.6 * r * math.sin(a)
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(120 + k * 2, 160, 255))
    return im

with Frames("swirl", fps=24, count=240, alt="Sixty blue dots swirl round the centre, inner ones faster") as out:
    out.render(draw)
```

```json draw_custom
{"from_workspace": "swirl.frames"}
```

## Values as colours

Request: "Ripples spreading on a pond, coloured by height."

**L3** Shows: `colourise(array, palette, lo, hi)` turns a 2-D array into RGBA pixels with a fixed range.
Gotcha: give `lo` / `hi`: without them each frame stretches its own range and the fade-out never shows.

```python
import numpy as np
from outis_anim import Frames, colourise

y, x = np.mgrid[-1:1:135j, -1.78:1.78:240j]
r = np.hypot(x, y)
with Frames("pond", fps=12, alt="Rings spread from the centre of a pond and fade") as out:
    for i in range(36):
        t = i / 12
        h = np.sin(12 * r - 6 * t) * np.exp(-2 * r) * np.exp(-0.4 * t)
        out.add(colourise(h, "rdbu", lo=-1, hi=1).repeat(2, 0).repeat(2, 1))
```

```json draw_custom
{"from_workspace": "pond.frames", "title": "Pond ripples"}
```

## A sprite sheet

Request: "Use my four-frame sprite sheet for a walking blob."

**L4** Shows: `SpriteSheet` cuts a sheet into cells (`frame(i)` wraps for cycles, `scale` uses nearest neighbour for pixel art), composited over a background each frame.
Gotcha: give `cols` / `rows` or `frame_w` / `frame_h`; `alpha_composite` needs RGBA on both sides.

```python
from PIL import Image, ImageDraw
from outis_anim import Frames, SpriteSheet, new_canvas, ease, lerp

sheet = Image.new("RGBA", (4 * 32, 32), (0, 0, 0, 0))   # stands in for the user's sheet
for c in range(4):
    ImageDraw.Draw(sheet).ellipse((c * 32 + 4, 4 + 3 * c, c * 32 + 28, 28), fill="#83c167")
sheet.save("blob_sheet.png")

blob = SpriteSheet("blob_sheet.png", cols=4, rows=1, scale=3)
with Frames("blob", fps=12, alt="A green blob crosses the frame, squashing as it goes") as out:
    for i in range(36):
        im = new_canvas(480, 160, "#101820")
        x = int(lerp(10, 380, ease(i / 35, "in_out")))
        im.alpha_composite(blob.frame(i), (x, 40))
        out.add(im)
```

```json draw_custom
{"from_workspace": "blob.frames", "loop": 2}
```

## Text that fits, with a soft shadow

Request: "A title that slides in over a photo with a drop shadow."

**L2** Shows: measuring text (`textbbox`) to shrink it until it fits, then sliding it in with `tween`.
Gotcha: draw text big and measure; `getsize` / `textsize` are gone in Pillow 10+.

```python
from PIL import Image, ImageDraw, ImageFont
from outis_anim import Frames, tween

bg = Image.new("RGBA", (640, 360), "#264653")
ImageDraw.Draw(bg).ellipse((420, 40, 560, 180), fill="#e9c46a")
title = "Midsummer in the valley"
size = 72
while True:
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    box = ImageDraw.Draw(bg).textbbox((0, 0), title, font=font)
    if box[2] - box[0] <= 580 or size <= 20:
        break
    size -= 2
with Frames("title", fps=24, alt="The title Midsummer in the valley slides in from the left") as out:
    for i in range(36):
        im = bg.copy()
        x = tween(-600, 30, min(1.0, i / 18), "out")
        ImageDraw.Draw(im).text((x, 300), title, font=font, fill="white", anchor="ls")
        out.add(im)
```

```json draw_custom
{"from_workspace": "title.frames"}
```

**L3** Shows: a soft shadow from a layer the size of the canvas: text drawn black, blurred, composited under the text.
Gotcha: blur a layer as big as the canvas; a layer cropped to the text cuts the blur's edges off.

```python
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from outis_anim import Frames, tween

bg = Image.new("RGBA", (640, 360), "#264653")
ImageDraw.Draw(bg).ellipse((420, 40, 560, 180), fill="#e9c46a")
font = ImageFont.truetype("DejaVuSans-Bold.ttf", 40)
title = "Midsummer in the valley"
with Frames("title2", fps=24, alt="The title slides in from the left with a soft shadow under it") as out:
    for i in range(36):
        x = tween(-600, 30, min(1.0, i / 18), "out")
        shadow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).text((x + 6, 306), title, font=font, fill=(0, 0, 0, 200), anchor="ls")
        im = Image.alpha_composite(bg, shadow.filter(ImageFilter.GaussianBlur(6)))
        ImageDraw.Draw(im).text((x, 300), title, font=font, fill="white", anchor="ls")
        out.add(im)
```

```json draw_custom
{"from_workspace": "title2.frames"}
```

## An animated file handed in as it is

Request: "I already have frames; save them as a WebP and show it."

**L4** Shows: Pillow writes an animated WebP itself (per-frame `duration` in ms, `loop=0` forever); `from_workspace` takes the file with its timings.
Gotcha: draw_custom has no `gif` format: a GIF comes in as it is but Outis keeps raster animations as WebP.

```python
from PIL import Image, ImageDraw

frames = []
for i in range(12):
    im = Image.new("RGB", (320, 180), "#101820")
    ImageDraw.Draw(im).pieslice((110, 40, 210, 140), 30 * i, 30 * i + 270, fill="#58c4dd")
    frames.append(im)
frames[0].save("spinner.webp", save_all=True, append_images=frames[1:], duration=[200] + [60] * 11, loop=0,
               lossless=True)
```

```json draw_custom
{"from_workspace": "spinner.webp", "alt": "A blue three-quarter disc spins, pausing at the start of each turn"}
```

## Related

- [[Manual/Agent/Code frames examples matplotlib and NumPy]]: plots, heat maps, fields and simulations.
- [[Manual/Agent/outis_anim helpers]], [[Manual/Agent/Pillow]], [[Manual/Agent/Guides/Code routes]].
