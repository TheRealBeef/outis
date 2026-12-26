---
area: visuals
title: outis_anim helpers
summary: "Agent reference for the sandbox helper module outis_anim as an animating agent uses it: Frames and previews, contact sheets, easing, colour scales, sprite sheets, records and fields, and what draw_custom from_workspace does with the output; every example runs as written."
aliases: [outis_anim, outis_anim API, Frames helper]
---
# outis_anim helpers

Agent reference for the sandbox helper module outis_anim as an animating agent uses it: Frames and previews, contact sheets, easing, colour scales, sprite sheets, records and fields, and what draw_custom from_workspace does with the output; every example runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/outis_anim helpers#<Section>`. `import outis_anim; outis_anim.help()` prints every signature (read it instead of the source). When to use code at all: [[Manual/Agent/Guides/Code routes]].

## Procedure

1. `from outis_anim import Frames` in a python tool script (the module sits beside the script in the sandbox).
2. L1: `with Frames("name", fps=12) as out: out.render(draw, duration=s)` or `out.add(img)` per frame.
3. L2: timing numbers (`fps`, `hold`, `count`, `duration`); a long run gets `preview=` first and one `inspect_media` look at the sheet.
4. L3: `ease` / `tween` for motion, `colour_scale` / `colourise` for values as colours.
5. L4: your own sources: `SpriteSheet`, `simulate` + `export`, `manim_render`, rig and motion files.
6. `draw_custom` `{"from_workspace": "name.frames"}` (or `name.field.json`); retries with `replace`.

## L1 Frames

- `Frames(name="frames", fps=12, loop=True, title="", alt="", clear=True, preview=None, count=None)` writes `<name>.frames/`: PNG frames `f_00000.png` ..., `frames.json` (fps, loop, title, alt, size, files, per-frame `durations_ms`, the script path) and `script.py` (a copy of the running script, kept with the visual). `clear=False` keeps an existing folder's files.
- `out.add(img, hold=1, index=None)`: a PIL image, a numpy array (H x W, H x W x 3/4; floats 0..1 or uint8) or a matplotlib figure (closed once drawn, so a long run does not pile up open figures; a reused figure still draws); every frame takes the first frame's size.
- `out.render(draw, count=None, duration=None)`: calls `draw(t, i)` (t in seconds) for each frame; `duration` x `fps` = count.
- On leaving the `with` block it saves and prints `outis_anim: 24 frames at 12 fps in /.../pulse.frames; next: draw_custom {"from_workspace": "..."}`.
- `new_canvas(w, h, background="#00000000")` -> RGBA image; `to_image(obj)` -> RGBA image from any of the three kinds.

## L2 timing and checks

- `hold=n` shows a frame for n frame times (a pause without copies); `count` / `duration` set the length.
- `fps` above 0, at most 60; `draw_custom` `fps` re-times without running the code again.

```python
from outis_anim import Frames, new_canvas
from PIL import ImageDraw

with Frames("count", fps=4, alt="3, 2, 1 counted down, Go held at the end") as out:
    for i, word in enumerate(["3", "2", "1", "Go"]):
        im = new_canvas(320, 180, "#101820")
        ImageDraw.Draw(im).text((160, 90), word, fill="#f0ac5f", anchor="mm", font_size=72)
        out.add(im, hold=8 if word == "Go" else 4)        # 1 s per number, 2 s on Go
```

### Checking frames

- `preview=[0, 1.5, 95]` (ints = frame indices, floats = seconds, `True` = 6 spread out, needs `count`): only those frames are drawn when the loop asks `out.indices(count)` / `out.wants(i)` or uses `out.render`; it writes `<name>.preview/` and `<name>.preview.png` and leaves `<name>.frames/` alone. Drop `preview` for the real run.
- `contact_sheet(items, pick=None, cols=None, out="contact_sheet.png", labels=None, fps=None, max_width=1600, background="#101418")`: one grid image of frames (a frames folder, a list of images or paths); `pick` as above (default: all up to 24, else 6 spread out); labels `#index  t s` (times from the folder's `durations_ms`, so holds count; `pick` seconds pick the frame showing then); transparent frames on a checker. Look at it once with `inspect_media`.

```python
from outis_anim import Frames, contact_sheet, new_canvas
from PIL import ImageDraw

def draw(t, i):
    im = new_canvas(320, 180, "#101820")
    ImageDraw.Draw(im).rectangle((20 + 200 * t / 2, 70, 60 + 200 * t / 2, 110), fill="#58c4dd")
    return im

with Frames("slide", fps=12, count=48, preview=True) as out:      # 6 frames drawn, slide.preview.png
    out.render(draw)
with Frames("slide", fps=12, alt="A blue square slides right") as out:
    out.render(draw, count=24)
sheet = contact_sheet("slide.frames", pick=[0, 1.0, 23], cols=3, out="slide_sheet.png")
```

## L3 easing and colour

- `ease(t, kind="in_out")`: t 0..1 -> 0..1; kinds `linear`, `in`, `out`, `in_out`, `sine`, `step`, `back`, `bounce`, `expo` (`EASINGS`). `lerp(a, b, t)` (numbers, tuples element-wise), `tween(a, b, t, kind)` = lerp with easing.
- `colour(value)`: `#rgb` / `#rrggbb` / `#rrggbbaa` / tuple -> (r, g, b, a).
- `colour_scale(name="viridis", lo=0.0, hi=1.0, mode="fixed", centre=0.0, reverse=False)` -> a function value -> RGBA; `name` = a palette or a list of colours; `mode` `fixed` | `log` | `symmetric`.
- `scale_bounds(values, mode="fixed", lo=None, hi=None, centre=0.0, percentile=2.0)` -> (lo, hi); modes `fixed`, `frame`, `log`, `symmetric`, `percentile` (`SCALE_MODES`).
- `colourise(array, name="viridis", lo=None, hi=None, mode="fixed", centre=0.0)`: a 2-D array -> RGBA uint8 array for `out.add`.
- Palettes (`PALETTES`, the same as draw_custom's): `viridis`, `magma`, `inferno`, `plasma`, `cividis`, `turbo`, `blues`, `greens`, `greys`; diverging `coolwarm`, `rdbu`, `brbg`, `piyg`, `spectral`.

```python
import numpy as np
from outis_anim import Frames, colourise, tween, colour_scale

y, x = np.mgrid[-1:1:90j, -1:1:160j]
hot = colour_scale("inferno", 0, 1)
assert hot(1.0)[:3] == (252, 255, 164)
with Frames("ripple", fps=12, alt="Rings spread from the centre and fade") as out:
    for i in range(24):
        r = tween(0.1, 1.2, i / 23, "out")
        field = np.exp(-((np.hypot(x, y) - r) ** 2) * 40) * (1 - i / 30)
        out.add(colourise(field, "inferno", lo=0, hi=1).repeat(2, 0).repeat(2, 1))
```

## L4 your own sources

- `SpriteSheet(path, cols=None, rows=None, frame_w=None, frame_h=None, count=None, scale=1)`: cells cut from a sheet (grid or fixed cell size); `sheet[i]`, `sheet.frame(i)` (wraps, for cycles), `sheet.strip(start, stop)`, `len(sheet)`, `sheet.size`; `scale` resizes with nearest neighbour (pixel art).
- Values over time: `simulate(state, step_fn, steps, every=1, record=None)` -> `Record` (`frames`, `steps`, `values`, `len()`, `.export(name, dt=None, **options)`); `export_field(name, frames, times=None, frame_labels=None, time_unit="s", **options)` -> `<name>.field.json` ([[Manual/Agent/NumPy simulation#L4 recording for draw_custom]]).
- Maths scenes: `manim_render(...)` ([[Manual/Agent/Manim#L1 render a working scene]]).
- Rigs and motion clips: `Rig`, `Motion`, `wave`, `keys_from` ([[Manual/Agent/Building rigs and motions guide]]); asset drawing: `crescent`, `chord_split` ([[Manual/Agent/Guides/Making assets]]); pose files from a video: `pose_track` ([[Manual/Agent/Auto-rig and motion from video guide]]).

```python
from PIL import Image, ImageDraw
from outis_anim import Frames, SpriteSheet, new_canvas, ease, lerp

sheet = Image.new("RGBA", (4 * 32, 32), (0, 0, 0, 0))              # stands in for the user's sheet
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

## Into draw_custom

- `{"from_workspace": "<path>"}` takes: a frames folder (outis_anim's, or PNG / WebP / JPEG / GIF files in name order), a `.py` (the frames its last run wrote), `.gif` / `.webp` / `.apng` / `.png` (every frame, timings kept), `.mp4` / `.webm` / `.mov` / `.mkv` / `.m4v` (frames by ffmpeg in the sandbox), a `<name>.field.json` / `.csv` / `.tsv` of values (field recipe), a spec `.json` (`{scene}`, `{recipe}`, `{template, fields}`, `{spec}`, `{mermaid}`, `{svg}` or a bare scene).
- With frames: `fps` (re-times; default the folder's, else 12), `loop` (true / false / play count), `title`, `alt`, `format` (`webp` / `png`; `svg` gives WebP), `theme`, `wiki_page`, `replace`.
- Limits: 3000 frames, 60 fps, frames scaled to 1280 px on the longest side (Manim frames keep up to 1920 px and play at most 30 fps: every 2nd frame of a 60 fps render, holds kept; the 3000 counts the kept frames), the output cap from Settings (lossy WebP above it).
- The result reads `Read pulse.frames: 24 frame(s), 2s.` plus notes: frames scaled, an empty first frame or tiny lettering, no alt text given, a Manim scene's blank lead frames held.
- Video and storyboard: [[Manual/Agent/Guides/Code routes#Into a video]], [[Manual/Agent/Guides/Code routes#Storyboard from a script]].

```json draw_custom
{"from_workspace": "blob.frames", "title": "Blob", "loop": 2}
```

## When to escalate

- L1 -> L2 when the frames are right and the timing is not, or a run takes long (preview first).
- L2 -> L3 when motion looks mechanical (easing) or values should read as colours.
- L3 -> L4 when pictures, data or rigs come from files.

## Errors and stepping down

- `fps must be above 0 and at most 60`; `at most 3000 frames`; `no frames added` (the loop never called `add`).
- `preview=True needs the frame count: Frames(..., count=N), out.indices(N) or out.render(draw, count=N); ...`; `preview: none of the previewed frames was added (loop over out.indices(count) and pass index=i, ...)`.
- `add() takes a PIL image, a numpy array or a matplotlib figure`; `SpriteSheet needs cols/rows or frame_w/frame_h`; `ease kind must be one of linear, in, out, ...`; `log needs 0 < lo < hi`; `contact_sheet: no frames`.
- Fields: `250 frames; the field takes at most 241 (record fewer)`; `70000 cells per frame; the field takes at most 65536 (256 x 256 grid): downsample, e.g. a[::2, ::2]`; `steps must be >= 0`.
- `draw_custom`: `from_workspace: <name> not found ...`, `no frames from x.py yet ...`, `... changed after its frames were written`, `frames.json lists missing frames`: run the script (again) in this chat's folder.
- Frames of a different size are resized to the first (blurry): draw every frame at one size.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Guides/Code routes]], [[Manual/Agent/Pillow]], [[Manual/Agent/Matplotlib animation]], [[Manual/Agent/NumPy simulation]], [[Manual/Agent/Manim]].
- [[Manual/Agent/Code frames examples matplotlib and NumPy]], [[Manual/Agent/Code frames examples Pillow and helpers]]: verified examples, one feature each, by level.
