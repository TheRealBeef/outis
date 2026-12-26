---
name: animation-manim
description: Animate maths with Manim; equation steps, LaTeX, morphs, plots, geometry, 3D
version: 1.0.0
category: animation
tags: [manim, maths, math, equation, latex, mathtex, morph, plot, graph, axes, geometry, 3d, surface]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [python, draw_custom, inspect_media]
created: "2026-12-02T00:00:00Z"
size_goal_exceeded: "the six example pages and the ManimCE gotchas are needed before the first script"
---

## When to Use

Maths on screen, even when the user does not say Manim: an equation rewritten step by step, LaTeX, shapes morphing, a function on axes, geometry, tables or code revealed, a 3D surface. Charts from data, cards and characters are other routes.

## Procedure

1. Copy a working scene: `draw_custom about=manim` (equation, plot, 3D). Examples by feature: `draw_custom about=manim_examples`, `about=manim_examples_timing`, `about=manim_examples_graphs`, `about=manim_examples_maths`, `about=manim_examples_tables`, `about=manim_examples_3d`. -> [[Manual/Agent/Manim examples basics]], [[Manual/Agent/Manim examples animations and timing]], [[Manual/Agent/Manim examples updaters and graphs]], [[Manual/Agent/Manim examples maths and geometry]], [[Manual/Agent/Manim examples tables charts and code]], [[Manual/Agent/Manim examples camera and 3D]]
2. One `.py`: `from manim import *`, `from outis_anim import manim_render`, one Scene class (docstring = alt text), and `manim_render(scene="Name", out="name")` under `if __name__ == "__main__":`; add `transparent=True` only for a layer over other video tracks.
3. Run it once with the python tool (draft quality): `name.frames/` (frames.json keeps the holds) and `name.mp4` (`name.mov` with alpha when transparent).
4. `draw_custom from_workspace=name.frames`; read the preview and notes.
5. Fix only what is wrong: numbers (L2), animations, timing, updaters (L3), own classes and data (L4); each retry reruns the script and calls `draw_custom from_workspace=name.frames replace=<id>`. -> [[Manual/Agent/Guides/Manim route#L1 copy a working scene]]
6. Final: `manim_render(..., quality="final")`, run once, then `draw_custom from_workspace=name.frames replace=<id>`.
7. Video: the `.mp4` (or alpha `.mov`) as an edit_video video clip, or the Gallery item; to plan: `manage_storyboard action=seed from=name.py`.
8. Objects, axes, cameras: `draw_custom about=manim_objects`, `draw_custom about=manim_graphs`. -> [[Manual/Agent/Manim graphs and 3D]]

## Pitfalls

- ManimCE only: `Create` not `ShowCreation`, `MathTex` / `Text` not `TextMobject`, `m.animate.shift(UP)`; `manimlib` is ManimGL code.
- Never call `self.render()` or set `config`; keep the `__main__` guard.
- No `play` / `wait` = "manim wrote no frames"; end with `self.wait(...)` for a hold.
- `m.animate.rotate(PI)` collapses through the centre: `Rotate(m, PI)`. `Transform(a, b)` keeps `a`; `ReplacementTransform` swaps in `b`.
- LaTeX errors name the line and `l.N`: raw strings, braces, packages; plain words -> `Text`. `add_coordinates` string labels are Tex text mode: use MathTex.
- Updater lambdas in a loop: `lambda m, i=i: ...`.
- Over 3000 frames or too big: fps 30, a shorter scene, or the `.mp4` in edit_video.
- Needs the sandbox; without it step down to a scene, recipe or template.

## Verification

- `inspect_media path="gallery:<id>"` (frames where it changes) or `at=[...]` at each step: every equation and label readable, nothing off frame, the end state held.
