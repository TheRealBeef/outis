---
name: animation-code-frames
description: Animations computed in code; simulations, matplotlib, NumPy, Pillow frames
version: 1.0.0
category: animation
tags: [python, frames, outis_anim, simulation, simulate, numpy, matplotlib, pillow, field, particles, plot, pixel]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [python, draw_custom, inspect_media]
created: "2026-12-02T00:00:00Z"
---

## When to Use

Animate what no template, recipe, scene or Manim draws: simulations, scientific plots, values on a grid over time, pixel work.

## Procedure

1. No-code first: template, recipe `field` with a `formula`, scene with jumps and bounces. Code is for computed content. -> [[Manual/Agent/Guides/Code routes#Which route]]
2. API: `draw_custom about=python` (sandbox: `outis_anim.help()`), `about=matplotlib` / numpy / pillow / outis_anim_reference; examples `about=code_examples`, `about=pillow_examples`. -> [[Manual/Agent/Code frames examples matplotlib and NumPy]]
3. One script: `from outis_anim import Frames`; `with Frames("name", fps=12) as out:` then `out.add(img)` per frame (PIL image, numpy array or figure) or `out.render(draw, duration=s)`.
4. Long run: `Frames(..., count=N, preview=[0, 4.5, N-1])` draws only those into `name.preview.png`; look once with `inspect_media path=name.preview.png`, drop `preview`, run all. -> [[Manual/Agent/outis_anim helpers#Checking frames]]
5. Simulation values: `rec = simulate(state, step_fn, steps, every)`, `rec.export("name", dt=...)` writes `name.field.json`. -> [[Manual/Agent/NumPy simulation#L1 record and show]]
6. Run once with the python tool, then `draw_custom from_workspace=name.frames` (or `name.field.json`, or the `.py` = its last run); retries `replace=<id>`.
7. Matplotlib: one figure, update artists' data per frame, fixed limits and `vmin` / `vmax`, `layout="constrained"` once. -> [[Manual/Agent/Matplotlib animation#L1 the Frames route]]
8. Pillow: draw big then shrink, `textbbox` / `textlength`, full-canvas shadow layers. -> [[Manual/Agent/Pillow#L4 frames for draw_custom]]

## Pitfalls

- draw_custom never runs code: "not found" / "no frames from x.py yet" / "changed after its frames were written" = run the script in this chat's folder (again).
- `plt.show()` does nothing: frames reach Outis only through `Frames`; close the figure.
- Frames of another size are resized to the first (blurry): one size for all.
- fps above 0, at most 60; at most 3000 frames; a field takes at most 241 frames and 256 x 256 cells (raise `every`, downsample).
- NaN or values flying off: smaller `dt` or a better integrator.
- Pillow 10+: no `textsize`, `getsize`, `ANTIALIAS`.

## Verification

- `inspect_media path="gallery:<id>"` frames show the computed motion; the first frame reads as a still; frame count and fps as intended.
