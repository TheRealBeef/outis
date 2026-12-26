---
area: visuals
title: Manim route
summary: "Agent guide to the Manim route in Outis: when maths on screen calls for Manim, the procedure by level from a copied scene to your own code, and how the render enters the Gallery, a storyboard and a video; calls to copy."
aliases: [Manim guide, Maths animation guide, Equation animation guide]
---
# Manim route

Agent guide to the Manim route in Outis: when maths on screen calls for Manim, the procedure by level from a copied scene to your own code, and how the render enters the Gallery, a storyboard and a video; calls to copy.

Full ManimCE 0.22 reference: [[Manual/Agent/Manim]] (render call, animations, timing, updaters, MathTex), [[Manual/Agent/Manim objects]], [[Manual/Agent/Manim graphs and 3D]]. Every call below runs as written.

## Procedure

1. Is it maths on screen? An equation rewritten step by step, LaTeX, shapes morphing, a function on axes, geometry, vectors, a 3D surface: Manim, even when the user does not name it. Characters acting, cards, charts from data and title cards are not ([[Manual/Agent/Guides/Code routes]]).
2. L1: copy a working scene (`about=manim`) and change only its text; one `.py`, one python tool call, draft quality.
3. `draw_custom` `from_workspace` on the `.frames` folder; look at the preview and the notes.
4. Escalate only the part that is wrong (L2 numbers, L3 motion, L4 own code); every retry uses `replace`.
5. Final: `quality="final"` in `manim_render`, run once, `draw_custom` with `replace`.
6. For a video: the `.mp4` / `.mov` or the Gallery item as an `edit_video` clip; to plan with the user: a storyboard seeded from the script.

Needs the sandbox (ManimCE + TeX Live ship in its image); without it the python tool cannot run Manim.

## L1 copy a working scene

Working scenes (equation steps, a live plot, a 3D surface) with the rules that keep frames readable:

```json draw_custom expect=Manim+route
{"about": "manim"}
```

Copy one, change the text, keep the `__main__` guard (manim imports the file again):

```python
from manim import *
from outis_anim import manim_render


class Morph(Scene):
    """A square becomes a circle under e^(i pi) + 1 = 0."""
    def construct(self):
        eq = MathTex(r"e^{i\pi}", "+", "1", "=", "0").scale(1.4).to_edge(UP, buff=0.8)
        shape = Square(side_length=3, color=BLUE)
        self.add(eq, shape)   # on screen from frame 0 (Write / Create start from nothing)
        self.wait(0.5)
        self.play(Transform(shape, Circle(radius=1.6, color=YELLOW)), run_time=1.5)
        self.wait()


if __name__ == "__main__":
    manim_render(scene="Morph", out="morph", transparent=True)
```

Run it with the python tool: one call writes `morph.frames/` (+ `frames.json`), `morph.mov` (alpha; `morph.mp4` when not transparent) and keeps the scene as `morph.py`. The last line names the next step. Into the Gallery and the chat card:

```json draw_custom expect=Manim
{"from_workspace": "morph.frames"}
```

- The result names the route (`manim`), the frame count and size, and notes: an empty first frame, tiny letters, a missing alt text, Manim frames above 30 fps kept at 30 fps (sampled by time: a `self.wait()` hold stays its length), frames scaled down.
- The `.py` works too: `{"from_workspace": "morph.py"}` takes the frames its last run wrote.
- A docstring on the scene class becomes the alt text; `alt` in the call wins.

## L2 numbers

Change numbers in the scene (`run_time`, `wait`, `scale`, `font_size`, `buff`, axis ranges) or in the call: `quality` `draft` (640x360, 8 fps) | `final` (1920x1080, 60 fps), `fps` (above 0, at most 60), `title`, `alt`, `loop`. Every retry replaces the same Gallery item:

```json draw_custom expect=Manim
{"from_workspace": "morph.frames", "replace": "<id>", "alt": "A blue square morphs into a yellow circle under Euler's identity", "fps": 8}
```

- `fps` here re-times the frames (not re-rendered): a lower value plays slower; `self.wait()` holds scale with it.
- draw_custom takes 3000 frames, counted after it keeps 60 fps at 30 fps (~100 s; a hold counts once); longer: a shorter scene, or the `.mp4` in `edit_video`.

## L3 motion

Order, easing and dependencies: `rate_func`, `LaggedStart` / `Succession`, `TransformMatchingTex`, `MoveAlongPath`, ValueTracker + updaters, camera moves ([[Manual/Agent/Manim#L3 animations, timing and updaters]], [[Manual/Agent/Manim graphs and 3D#L3 moving values, planes and cameras]]). Split MathTex into parts so matching terms travel; one change per `play`.

## L4 your own code

Own mobject classes, own rate functions, data read from a workspace file, LaTeX packages through `TexTemplate`, several scenes per file ([[Manual/Agent/Manim#L4 your own code and data]]). Plan a longer scene with the user first: a storyboard seeded from the script, one panel per `play`, blocks from the mobjects the code makes:

```json manage_storyboard expect=panel
{"action": "seed", "from": "morph.py", "scene": "Morph"}
```

The result names a python call that measures the boxes (a draft preview, nothing rendered); after the user moves blocks, change the scene to match and render again.

## Storyboard, Gallery and video

- Gallery: `from_workspace` (above); `replace` for every retry. Adjust on a Manim card opens a board with the animation as one picture block.
- Storyboard: seeded from the script (L4); `refresh_preview` asks for a new draft preview after the script changed ([[Manual/Agent/Guides/Code routes#Storyboard from a script]]).
- Video: the Gallery item as an `animation` clip:

```json edit_video expect=Saved
{"action": "save", "spec": {"title": "Morph", "tracks": [{"kind": "animation", "clips": [{"src": "gallery:<id>", "duration": 3}]}]}}
```

- Or the rendered file as a `video` clip: `{"kind": "video", "clips": [{"src": "morph.mov"}]}` (the `.mov` keeps alpha and draws over the tracks below; the `.mp4` is opaque); [[Manual/Agent/Guides/Editing videos]].

## When to escalate

- L1 -> L2 when the scene is right but too fast, too small or cut off.
- L2 -> L3 when the motion is wrong (terms cross-fade instead of travelling, things move at once instead of in turn).
- L3 -> L4 when the data is the user's, the object repeats or the scene must layer into a video.
- Out of Manim when the request is not maths ([[Manual/Agent/Guides/Code routes]]).

## Errors and stepping down

- `from_workspace: morph.frames not found. A Manim / outis_anim script writes <out>.frames when it runs ...`: the script has not run (or `out` differs); run it, use the folder its last line names.
- `manim_render: ManimCE is not installed in this Python. ...`: no sandbox; step down to a `draw_custom` scene, recipe or template.
- `manim exited 1: <Exception>: ...` then `morph.py line N, in construct: ...` (your scene's lines in the traceback) and, for LaTeX, `LaTeX: Undefined control sequence.` with its `l.N` context: fix the line it names; `latex error converting to dvi` = LaTeX source or package ([[Manual/Agent/Manim#Errors and stepping down]]).
- `manim wrote no frames (does Morph.construct play or wait anything?)`: add `self.play` / `self.wait`.
- `manim_render: cut off at timeout=N s ...`: draft quality, a shorter scene or a bigger `timeout`.
- `from_workspace: 3200 frames; the limit is 3000 (render with fps=30 or a shorter scene, or use the .mp4 in edit_video).`: as it says.
- `The animation is over N MB ...`: lower fps or size, or use the `.mp4` as a video clip.
- Never call `self.render()` or set `config`; `manim_render` does both.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Manim]], [[Manual/Agent/Manim objects]], [[Manual/Agent/Manim graphs and 3D]], [[Manual/Agent/LaTeX]].
- [[Manual/Agent/Guides/Code routes]]: code routes compared, frames, storyboard from a script.
- [[Manual/Agent/Guides/Editing videos]]: clips, tracks, renders.
- [[Manual/Agent/outis_anim helpers]]: contact sheets and frame checks.
