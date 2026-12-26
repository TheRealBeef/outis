---
area: visuals
title: Code routes
summary: "Agent guide to the code routes in Outis: when code beats a template, scene or cutout, which library for which job (Manim, matplotlib, NumPy, Pillow, Lottie and SVG), the outis_anim procedure by level, and how the output enters the Gallery, a storyboard and a video; calls to copy."
aliases: [Python route guide, Code animation guide, outis_anim guide]
---
# Code routes

Agent guide to the code routes in Outis: when code beats a template, scene or cutout, which library for which job (Manim, matplotlib, NumPy, Pillow, Lottie and SVG), the outis_anim procedure by level, and how the output enters the Gallery, a storyboard and a video; calls to copy.

Helper reference: [[Manual/Agent/outis_anim helpers]]. Every call and every `python run` block below runs as written (the python blocks with the python tool, in the chat's folder).

## Procedure

1. Try the routes without code first; they stay vector, take looks and let the user Adjust their parts: data -> template or card, ready motion -> recipe, characters acting -> cutout, your own shapes moving -> scene ([[#Which route]]).
2. Code when the content is computed or typeset: maths on screen, a simulation, a scientific plot, picture work, a file the user wants (Lottie, animated SVG).
3. Write one script; run it with the python tool once, draft first. It writes `<name>.frames/`, `<name>.field.json` or a spec `.json`, and prints the next call.
4. `draw_custom` `{"from_workspace": "<that path>"}`; every retry `"replace": "<id>"`.
5. A long run: preview a few frames first, look once with `inspect_media`, then run it all.
6. In a video: the Gallery item as an `animation` clip (or a rendered `.mp4` / `.mov` as a `video` clip); to plan with the user: a storyboard seeded from the script.

## Which route

| Need | Route | Reference |
|---|---|---|
| Equation steps, LaTeX, morphs, function plots, 3D maths | Manim | [[Manual/Agent/Guides/Manim route]] |
| Scientific plot over time (fields, histograms, phase portraits) | matplotlib + Frames | [[Manual/Agent/Matplotlib animation]] |
| Many bodies, a grid of values over time | NumPy + Frames or field | [[Manual/Agent/NumPy simulation]] |
| Photos, masks, pixel art, sprite sheets | Pillow + Frames | [[Manual/Agent/Pillow]] |
| A vector file for a web page or an app | animated SVG / Lottie by hand | [[Manual/Agent/Lottie and SVG animation]] |
| Chart or diagram from data | template / mermaid, no code | [[Manual/Agent/Recipes and templates guide]] |
| Characters acting | cutout, no code | [[Manual/Agent/Cutout animation guide]] |

Frames from code are a raster animation (WebP): no looks, no part-by-part Adjust (Adjust shows it as one picture). Code that writes values for the field recipe ([[#L3 values over time]]) or a scene spec ([[#L4 your own pipeline]]) comes out as vector SVG when every part is shapes.

## L1 frames from a few lines

`Frames` takes PIL images, numpy arrays and matplotlib figures; `out.render(draw, duration=s)` calls `draw(t, i)` per frame.

```python run
import math
from PIL import Image, ImageDraw
from outis_anim import Frames

def draw(t, i):
    im = Image.new("RGBA", (480, 270), "#101820")
    r = 30 + 30 * math.sin(math.pi * (t % 1.0))      # swells and shrinks once a second
    ImageDraw.Draw(im).ellipse((240 - r, 135 - r, 240 + r, 135 + r), fill="#f0ac5f")
    return im

with Frames("pulse", fps=12, title="Pulse", alt="An orange dot swells and shrinks once a second") as out:
    out.render(draw, duration=2.0)
```

```json draw_custom expect=Read+pulse.frames
{"from_workspace": "pulse.frames"}
```

## L2 numbers

The call re-times or relabels without running the code again: `fps` (above 0, at most 60), `loop` (true, false or a play count), `title`, `alt`, `format` (`webp` / `png`), `theme`, `wiki_page`.

```json draw_custom expect=replaced
{"from_workspace": "pulse.frames", "replace": "<id>", "fps": 24, "loop": false}
```

Before a long run, draw only a few frames: `preview` takes frame indices (int), seconds (float) or `True` (6 spread out; needs `count`). It writes `orbit.preview.png`, one contact sheet for one `inspect_media` look; drop `preview` for the real run.

```python run
import math
from PIL import Image, ImageDraw
from outis_anim import Frames

def draw(t, i):
    im = Image.new("RGBA", (480, 270), "#101820")
    x, y = 240 + 150 * math.cos(t * 1.5), 135 + 80 * math.sin(t * 1.5)
    ImageDraw.Draw(im).ellipse((x - 14, y - 14, x + 14, y + 14), fill="#58c4dd")
    return im

with Frames("orbit", fps=24, count=96, preview=[0, 1.0, 2.0, 95]) as out:
    out.render(draw)                      # only frames 0, 24, 48 and 95 are drawn
```

## L3 values over time

Numbers that change over a row or a grid draw best as the field recipe: no plotting code, Outis colours, labels and plays them. `simulate` records the state; `export` writes `<name>.field.json`.

```python run
import numpy as np
from outis_anim import simulate

T = np.full(60, 20.0)
T[25:35] = 90.0                                         # a hot band in a cool rod

def step(a, k):
    a[1:-1] += 0.2 * (a[:-2] - 2 * a[1:-1] + a[2:])     # explicit diffusion, stable under 0.5

rec = simulate(T, step, steps=400, every=10)
rec.export("cooling", dt=0.05, title="A hot band spreading along a rod", unit="°C", scale="inferno")
```

The call's options win over the file's (any field option: `title`, `unit`, `scale`, `duration`, `interpolate`, `show` ...):

```json draw_custom expect=field
{"from_workspace": "cooling.field.json", "duration": 4, "show": "both"}
```

## L4 your own pipeline

- Code that writes a spec instead of frames: the result is an ordinary scene (vector when it can be, looks and Adjust work). Write the `.json`, pass its path; never paste big JSON into the call.

```python run
import json, math
dots = [{"type": "circle", "id": f"d{i}", "x": 320 + 120 * math.cos(i * math.tau / 12),
         "y": 180 + 120 * math.sin(i * math.tau / 12), "r": 10, "fill": "accent",
         "animate": {"opacity": [[0, 0.2], [0.1 * i, 0.2], [0.1 * i + 0.3, 1]]}} for i in range(12)]
json.dump({"scene": {"width": 640, "height": 360, "duration": 2, "elements": dots}}, open("ring.json", "w"))
```

```json draw_custom expect=Read+ring.json
{"from_workspace": "ring.json"}
```

- Files from elsewhere: `.gif` / `.webp` / `.apng` (every frame, timings kept), `.mp4` / `.webm` / `.mov` / `.mkv` / `.m4v` (frames by ffmpeg in the sandbox, at `fps`), a folder of PNG / WebP / JPEG frames in name order.
- A `.py` path takes the frames its last run wrote: `{"from_workspace": "orbit.py"}`.
- Sprite sheets, easing, colour scales and contact sheets: [[Manual/Agent/outis_anim helpers]].

## Storyboard from a script

`manage_storyboard` `seed` with `from` = a `.py` lays the script out as panels the user can rearrange: a Manim scene gives one panel per `play` (blocks from its mobjects; a draft preview the result names measures their boxes), an outis_anim script gives one panel per drawn preview frame. Write the script to a file and run it in one python call:

```python run
import runpy
SCRIPT = r'''
import math
from PIL import Image, ImageDraw
from outis_anim import Frames

def draw(t, i):
    im = Image.new("RGBA", (640, 360), "#101820")
    y = 300 - 220 * abs(math.sin(math.pi * t))
    ImageDraw.Draw(im).ellipse((300, y - 20, 340, y + 20), fill="#f0ac5f")
    return im

with Frames("bounce", fps=12, count=24, preview=[0, 0.5, 1.0]) as out:
    out.render(draw)
'''
open("bounce.py", "w").write(SCRIPT)
runpy.run_path("bounce.py", run_name="__main__")
```

```json manage_storyboard expect=preview+frame
{"action": "seed", "from": "bounce.py"}
```

- After the user moves things, change the script to match and run it without `preview`.
- A Manim scene: `{"action": "seed", "from": "morph.py", "scene": "Morph"}`; `refresh_preview` after the script changed ([[Manual/Agent/Guides/Manim route]]).
- What the static read cannot follow (loops, helper functions) the utility model guesses; those blocks say they were guessed.

## Into a video

The Gallery item is an `animation` clip; a rendered `.mp4` / `.mov` is a `video` clip ([[Manual/Agent/Guides/Editing videos]]).

```json edit_video expect=Saved
{"action": "save", "spec": {"title": "Pulse", "tracks": [{"kind": "animation", "clips": [{"src": "gallery:<id>", "duration": 2}]}]}}
```

## When to escalate

- L1 -> L2 when the frames are right but the timing, looping or text is not: change the call, not the code.
- L2 -> L3 when values over time are the point (let the field recipe draw them).
- L3 -> L4 when the data, the pictures or the layout come from files, or the output must stay vector.
- Back out of code when a template, recipe, cutout or scene can say it: cheaper, restylable, adjustable.

## Errors and stepping down

- `from_workspace: pulse.frames not found. A Manim / outis_anim script writes <out>.frames when it runs ...`: the script has not run in this chat's folder; run it, use the path its last line prints.
- `from_workspace: no frames from orbit.py yet (draw_custom never runs code). Run it with the python tool first ...`, `... changed after its frames were written`: run the script again.
- `from_workspace: 3200 frames; the limit is 3000 (fewer frames or a lower fps, or make it a video).`; `fps must be above 0 and at most 60.`: fewer frames or a lower rate.
- `from_workspace: x.frames has no frame images (.png, .webp, .jpg, .jpeg, .gif).`, `frames.json lists missing frames (...)`: the run stopped early; run it again.
- `The animation is over N MB (reached M MB): fewer frames, lower fps or smaller frames.`: draw smaller or fewer frames; a long piece goes to `edit_video` as a video file.
- `from_workspace: clip.mp4 is a video; videos convert with ffmpeg in the sandbox container ... no sandbox is set up here.`: give an animated `.gif` / `.webp` or a frames folder.
- In the script: `fps must be above 0 and at most 60`, `no frames added`, `at most 3000 frames`, `preview: none of the previewed frames was added ...` (loop over `out.indices()` or use `out.render`), field `241 frames; the field takes at most 241` / `cells per frame` limits ([[Manual/Agent/outis_anim helpers#Errors and stepping down]]).
- Code keeps failing: step down to a scene with keys (`about=scene`) or a recipe.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/outis_anim helpers]], [[Manual/Agent/Guides/Manim route]], [[Manual/Agent/Recipes and templates guide]].
- [[Manual/Agent/Matplotlib animation]], [[Manual/Agent/NumPy simulation]], [[Manual/Agent/Pillow]], [[Manual/Agent/Lottie and SVG animation]], [[Manual/Agent/Animated SVG]].
- [[Manual/Agent/Guides/Editing videos]], [[Manual/Agent/Storyboard and Adjust guide]].
- [[Manual/Agent/Code frames examples matplotlib and NumPy]], [[Manual/Agent/Code frames examples Pillow and helpers]]: verified examples, one feature each, by level.
