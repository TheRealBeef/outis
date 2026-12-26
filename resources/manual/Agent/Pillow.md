---
area: visuals
title: Pillow
summary: "Agent reference for Pillow drawing and compositing in the sandbox by level: images, modes and shapes, smooth edges, text and resizing, layers, masks and filters, and frames for draw_custom or animated files; errors with their fixes; every example runs as written."
aliases: [PIL, Pillow reference]
---
# Pillow

Agent reference for Pillow drawing and compositing in the sandbox by level: images, modes and shapes, smooth edges, text and resizing, layers, masks and filters, and frames for draw_custom or animated files; errors with their fixes; every example runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Pillow#<Section>`.

## Procedure

1. Layout (cards, charts, diagrams, characters) is cheaper and vector as a `draw_custom` template, recipe or scene. Use Pillow for picture work: photos, masks, effects, pixel art, frame-by-frame drawings ([[Manual/Agent/Guides/Code routes]]).
2. L1: an RGBA image and `ImageDraw` shapes in pixels.
3. L2: smooth edges (draw big, shrink), measured text, sizes and crops.
4. L3: layers, masks, shadows, glows, gradients, filters.
5. L4: one image per frame into outis_anim `Frames`, then `draw_custom` `{"from_workspace": "<name>.frames"}`; animated WebP / GIF files only when the user wants the file.

## L1 images and shapes

- Make: `Image.new("RGBA", (w, h), (0, 0, 0, 0))` (transparent), `Image.new("RGB", (w, h), "#101820")`; open: `Image.open(path).convert("RGBA")` (lazy until `convert` / `load`).
- Modes: `RGBA` (anything layered), `RGB`, `L` (grey / masks: 0 clear, 255 full), `1`, `P` (palette, GIF).
- Colours: `"#ff8800"`, `"#ff880080"`, `(255, 136, 0, 128)`, `"tomato"`, `"hsl(30, 100%, 50%)"`; `ImageColor.getrgb("tomato")`.
- `im.size`, `im.getpixel((x, y))`, `im.getbbox()` (trim: `im.crop(im.getbbox())`); numpy: `np.asarray(im)` (h, w, 4 uint8), back with `Image.fromarray(arr.astype("uint8"))`.
- Save: `im.save("out.png")`, `im.save("out.webp", quality=90)` / `lossless=True`, `im.save("out.jpg", quality=92)` (RGB only).
- `d = ImageDraw.Draw(im)`; pixels, origin top left, y down; boxes `(x0, y0, x1, y1)` with both ends inside.
- `d.rectangle(box, fill=, outline=, width=)`, `d.rounded_rectangle(box, radius=24, fill=, outline=, width=, corners=(True, True, False, False))`, `d.ellipse(box)`, `d.circle((cx, cy), r, fill=)`, `d.regular_polygon((cx, cy, r), n_sides=6, rotation=0)`, `d.polygon([(x, y), ...])`, `d.line(points, fill=, width=8, joint="curve")`, `d.arc(box, start=0, end=270, fill=, width=)` (degrees, clockwise from 3 o'clock), `d.pieslice`, `d.chord`, `d.point`.
- Translucent fills on RGB: `ImageDraw.Draw(im, "RGBA")` blends; on RGBA draw on a separate layer and composite ([[#L3 layers, masks and filters]]).

## L2 edges, text and sizes

Shapes are not anti-aliased: draw at 4x and shrink with LANCZOS (text is smooth already; supersample only the shapes layer).

```python
from PIL import Image, ImageDraw

S = 4
W, H = 480, 270
big = Image.new("RGBA", (W * S, H * S), (16, 24, 32, 255))
d = ImageDraw.Draw(big)
d.ellipse((60 * S, 60 * S, 210 * S, 210 * S), fill="#58c4dd")
d.rounded_rectangle((250 * S, 70 * S, 430 * S, 200 * S), radius=28 * S, fill="#f0ac5f")
d.line([(40 * S, 240 * S), (240 * S, 230 * S), (440 * S, 250 * S)], fill="white", width=6 * S, joint="curve")
im = big.resize((W, H), Image.Resampling.LANCZOS)
im.save("smooth.png")
assert im.size == (W, H)
```

- Fonts by file name: `ImageFont.truetype("DejaVuSans.ttf", 48)`, `DejaVuSans-Bold.ttf`, `DejaVuSansMono.ttf`, `LiberationSans-Regular.ttf`, `LiberationSerif-Regular.ttf`, `NotoSans-Regular.ttf`, `NotoSerif-Regular.ttf` (sandbox); `ImageFont.load_default(size=32)`.
- `d.text((x, y), "Hello", font=f, fill="white", anchor="mm")`: anchor = `l` / `m` / `r` + `a` / `t` / `m` / `s` (baseline) / `b` / `d`; outline `stroke_width=4, stroke_fill="black"`; `d.multiline_text(xy, "a\nb", font=f, spacing=8, align="center")`.
- Measure: `d.textbbox((x, y), text, font=f, anchor="la")`, `d.textlength(text, font=f)`, `f.getmetrics()` -> (ascent, descent); wrap by adding words while `textlength` fits.
- Resize: `im.resize((w, h), Image.Resampling.LANCZOS)` (shrink), `BICUBIC` (grow), `NEAREST` (pixel art); `im.thumbnail((w, h))`; `ImageOps.contain` (fit inside), `ImageOps.fit(im, (w, h), centering=(0.5, 0.4))` (fill, crop), `ImageOps.pad(im, (w, h), color=(0, 0, 0, 0))`.
- `im.crop(box)`; `im.rotate(30, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0))` (counter-clockwise); `im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)`; `im.transform(size, Image.Transform.AFFINE, (a, b, c, d, e, f), resample=Image.Resampling.BICUBIC)`.

```python
from PIL import Image, ImageDraw, ImageFont

def wrap(draw, text, font, max_w):
    lines, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_w:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line]

im = Image.new("RGB", (640, 360), "#101820")
d = ImageDraw.Draw(im)
title = ImageFont.truetype("DejaVuSans-Bold.ttf", 44)
body = ImageFont.truetype("DejaVuSans.ttf", 24)
d.text((320, 70), "Card title", font=title, fill="white", anchor="mm", stroke_width=2, stroke_fill="#000000")
y = 130
for line in wrap(d, "Long text wraps to the card width by measuring each line with textlength.", body, 520):
    d.text((60, y), line, font=body, fill="#c8d0d8", anchor="la")
    y += sum(body.getmetrics()) + 6
x0, y0, x1, y1 = d.textbbox((320, 70), "Card title", font=title, anchor="mm")
d.line([(x0, y1 + 8), (x1, y1 + 8)], fill="#58c4dd", width=3)
im.save("text.png")
```

## L3 layers, masks and filters

- `base.alpha_composite(layer, dest=(x, y))` (RGBA, in place) or `Image.alpha_composite(a, b)`; `base.paste(img, (x, y), img)` (third argument = mask); `Image.composite(a, b, mask)`; `Image.blend(a, b, 0.3)`.
- Masks are `L` images: white shapes on black, blurred for soft edges; `im.putalpha(mask)`, `im.getchannel("A")`.
- Blend modes on RGB: `ImageChops.multiply`, `screen`, `add`, `subtract`, `darker`, `lighter`, `difference`.
- Gradients: `Image.linear_gradient("L")` / `Image.radial_gradient("L")` (256 x 256), resized; colours with `ImageOps.colorize(g, "#102030", "#f0ac5f")` or `.point` per channel.
- Filters: `ImageFilter.GaussianBlur(r)`, `BoxBlur`, `UnsharpMask(radius=2, percent=150, threshold=3)`, `FIND_EDGES`, `CONTOUR`, `EMBOSS`, `MedianFilter(3)`, `MaxFilter(5)` (grow a mask), `MinFilter(5)`; `ImageEnhance.Brightness(im).enhance(1.2)`, `Contrast`, `Color`, `Sharpness`; `ImageOps.grayscale`, `invert`, `autocontrast`, `equalize`, `posterize(im, 3)`, `solarize`, `mirror`, `flip`, `exif_transpose(im)` (phone photos first); `im.point(lambda v: v * 1.1)`.

```python
from PIL import Image, ImageDraw, ImageFilter

W, H = 640, 360
g = Image.linear_gradient("L").resize((W, H))
bg = Image.merge("RGBA", (g.point(lambda v: 20 + v // 6), g.point(lambda v: 30 + v // 5),
                          g.point(lambda v: 60 + v // 3), Image.new("L", (W, H), 255)))
card = Image.new("RGBA", (300, 180), "#f4f1ea")
mask = Image.new("L", card.size, 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, 299, 179), radius=24, fill=255)
card.putalpha(mask)
shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
shadow.paste((0, 0, 0, 140), (178, 112, 478, 292), mask)     # card shape, offset down-right
shadow = shadow.filter(ImageFilter.GaussianBlur(12))
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
ImageDraw.Draw(glow).ellipse((470, 40, 590, 160), fill=(255, 200, 80, 255))
glow = glow.filter(ImageFilter.GaussianBlur(25))
out = bg.copy()
for layer in (glow, shadow):
    out.alpha_composite(layer)
out.alpha_composite(card, dest=(170, 100))
out.save("layers.png")
```

## L4 frames for draw_custom

One RGBA image per frame into `Frames`; `out.render(draw, duration=s)` calls `draw(t, i)`.

```python
import math
from PIL import Image, ImageDraw
from outis_anim import Frames, ease

W, H, S = 480, 270, 3

def draw(t, i):
    big = Image.new("RGBA", (W * S, H * S), (16, 24, 32, 255))
    d = ImageDraw.Draw(big)
    d.rectangle((0, 230 * S, W * S, H * S), fill="#2a3a48")
    h = abs(math.sin(math.pi * (t % 1.0)))         # bounce height 0..1
    squash = 1 + 0.35 * max(0.0, 0.25 - h) * 4      # flatter near the floor
    r = 26
    cx = 60 + 360 * ease(min(t / 2.0, 1.0), "in_out")
    cy = 230 - r / squash - 150 * h
    d.ellipse(((cx - r * squash) * S, (cy - r / squash) * S, (cx + r * squash) * S, (cy + r / squash) * S),
              fill="#f0ac5f")
    return big.resize((W, H), Image.Resampling.LANCZOS)

with Frames("bounce", fps=24, title="Bouncing ball", alt="An orange ball bounces left to right") as out:
    out.render(draw, duration=2.0)
```

```json draw_custom
{"from_workspace": "bounce.frames"}
```

Animated files only when the user wants the file (for the Gallery use `Frames`):

- `frames[0].save("anim.webp", save_all=True, append_images=frames[1:], duration=40, loop=0, quality=85)` (ms per frame, a list for per-frame timing; `loop=0` = forever; `lossless=True`).
- GIF: 256 colours, 1-bit alpha: `... save("anim.gif", save_all=True, append_images=frames[1:], duration=40, loop=0, disposal=2)`; banding: prefer WebP or `convert("P", palette=Image.Palette.ADAPTIVE, colors=256, dither=Image.Dither.FLOYDSTEINBERG)`.
- Read: `ImageSequence.Iterator(Image.open("anim.gif"))`, `im.n_frames`, `im.seek(i)`, `im.info["duration"]`. Either file also goes into `draw_custom` `from_workspace` as is.

```python
from PIL import Image, ImageDraw, ImageSequence

frames = []
for i in range(12):
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).pieslice((20, 20, 140, 140), start=i * 30, end=i * 30 + 300, fill="#58c4dd")
    frames.append(im)
frames[0].save("spinner.webp", save_all=True, append_images=frames[1:], duration=60, loop=0, lossless=True)
back = Image.open("spinner.webp")
assert back.n_frames == 12 and len([f.copy() for f in ImageSequence.Iterator(back)]) == 12
```

## When to escalate

- L1 -> L2 when edges look jagged or text does not fit; L2 -> L3 for depth (shadows, glows, masks); L3 -> L4 when it moves.
- Back to a template or scene when the picture is really a layout.

## Errors and stepping down

- `OSError: cannot write mode RGBA as JPEG`: `im.convert("RGB")` on a background first.
- `ValueError: images do not match`: `alpha_composite` / `blend` / `composite` need the same size (and mode); `paste` of RGBA without a mask copies holes.
- `AttributeError: 'ImageDraw' object has no attribute 'textsize'` / `'FreeTypeFont' object has no attribute 'getsize'`: Pillow 10+: `textbbox` / `textlength`. `Image.ANTIALIAS` is gone: `Image.Resampling.LANCZOS`.
- `OSError: cannot open resource`: no such font file name; use one listed above.
- `d.rectangle((0, 0, 100, 100))` covers 101 x 101 pixels; `arc` / `pieslice` go clockwise, `rotate` counter-clockwise.
- A blurred shadow cut off at its edge: give the layer the full canvas. Blurring RGBA with holes darkens edges: blur a solid layer with an alpha shape.
- Memory: 1920 x 1080 RGBA is 8 MB per frame; stream frames to `out.add` / `out.render` instead of keeping lists.
- `Image.open` is lazy: `.convert(...)` or `.load()` before overwriting that path.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/outis_anim helpers]], [[Manual/Agent/Guides/Code routes]], [[Manual/Agent/NumPy simulation]], [[Manual/Agent/Matplotlib animation]].
- [[Manual/Agent/Code frames examples matplotlib and NumPy]], [[Manual/Agent/Code frames examples Pillow and helpers]]: verified examples, one feature each, by level.
