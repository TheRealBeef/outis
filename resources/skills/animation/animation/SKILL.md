---
name: animation
description: Animate anything; pick the route, draft then final, check the saved frames
version: 1.0.0
category: animation
tags: [animation, animate, animated, moving, make_graphic, draw_custom, animate_puppets, cutout, manim, storyboard, video, svg, lottie, motion]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [make_graphic, draw_custom, animate_puppets, inspect_media]
created: "2026-12-02T00:00:00Z"
size_goal_exceeded: "the route map, the draft-to-final rule and the check loop are one flow every animation follows"
---

## When to Use

The user wants to animate something or make an animation, animated chart, diagram, character scene, maths animation, simulation, animated SVG / Lottie file or a video with clips and sound. Route skills: animation-cutout, animation-camera-sound, animation-rigs-motion, animation-faces-lipsync, animation-storyboard-video, animation-manim, animation-code-frames, animation-svg-lottie.

## Procedure

1. Route from what moves, simplest first (two fit: the higher row): data building up = template + `animate`; a ready motion (A to B, counter, field, particles, title) = recipe; characters acting = recipe `cutout`; your own shapes = `scene`; maths on screen = Manim; simulation / plot / picture work = python frames; shots planned with the user = storyboard; clips + sound + titles = `edit_video`; hand-written web asset / Lottie = svg-lottie. -> [[Manual/Agent/Animation guide#Pick a route]]
2. Before a route's first call read it once: `draw_custom about=guide_animation`, then about=<word> on that route's tool (make_graphic: template, recipe; draw_custom: scene, manim, python; animate_puppets: cutout; camera, sound, effects: any make tool). One section: `find_wiki action=read target="Manual/Agent/<Page>#<Section>"`. Verified examples of every route: `draw_custom about=animation_examples` (the index) -> [[Manual/Agent/Animation examples]]; with no route skill: `draw_custom about=scene_examples`, `about=recipe_examples`, `about=template_examples`, `about=card_examples`, `about=title_examples`, `about=effects_examples`, `about=look_examples`.
3. L1 call: names and words, no px or seconds. Step up one part one level only (L2 numbers, L3 keys / poses / paths, L4 own rig, motion or code). -> [[Manual/Agent/Animation guide#The level ladder]]
4. Read the result: `Output:` (vector SVG, or raster and the input that forced it), `Intended` vs `Measured`, `Report notes:`, the level line, the preview.
5. Check before answering: run the result's last line, `inspect_media path="gallery:<id>" at_beats=true` (beats, camera, close-ups, report) or `at=[...]` at the times the request names; animations without `at` give frames where they change.
6. Fix via the spec file the first render wrote (result line `Spec file:`, the whole spec): edit it, then `from_workspace=<file> replace=<id>`; a replace renders exactly what it is sent (nothing carried over); one change per call. `draw_custom undo=<bulk id>` restores the previous render. A user's "Frame pointed out" line (time, box in the file's pixels, note, the whole marked frame + a close-up of the box): "Under the box" names the drawn items front-most first by their SVG ids (cast id + parts, `scenery:<piece>`, `say:<who>` line n, chart `series:<name>` / `bar:<label>`, scene element ids) and "Playing then" the beats and camera key at that time; fix those keys with the `replace` it names (`inspect_media` at that time when unsure).
7. Finish: SVG is final as is. Raster draft (480 px, 12 fps): one `quality=final` call with `replace`; when the result says the draft is raster only because of draft + effects, final WITHOUT `replace` (a new SVG item), then trash the draft. -> [[Manual/Agent/Guides/Choosing the output format#L3 drafts and finals]]
8. Files: `format=svg` + `save_copy="<name>.svg"`; MP4: the Gallery item as an `edit_video` animation clip.

## Pitfalls

- Alt text and `Intended` restate your call; never proof. Proof = Measured lines, Report notes, frames of the saved file.
- Never edit, regex or parse a generated SVG or frames: change the spec (file), render again.
- A length the user states ("8 seconds", "about 10 s") is a target with leeway unless they say exact or give a bound ("8 s max" = a ceiling): keep beats readable (cutout `duration`, or a `fit` near the beats' own length) rather than squeezing them; a little over beats a nod too fast to see.
- Unknown or misplaced keys are errors with the fix (did-you-mean, where the key belongs): copy it. A behaviour the docs leave open: the probe call in `about=cutout`'s contract box.
- Several inputs changed at once hide which one broke it.
- Limits: 120 s, 3000 frames, up to 60 fps on every route, cutout included (fps N = N real frames a second; default the Visuals setting). Higher fps = bigger SVG; an SVG over the size cap falls back to raster. Longer pieces: `edit_video`.
- A timeline crammed into one visual: use `edit_video`; a route can sit inside another (cutout as a board panel, visual as a clip).
- User says go: render, don't re-ask.

## Verification

- Each requested point (who, where, expression, timing, length) is matched to a Measured line or a frame you looked at; anything unchecked is said.
- The answer names the Gallery item (and file or video) holding the final version.
