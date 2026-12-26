---
area: visuals
title: Choosing the output format
summary: "Agent guide to the output format of draw_custom in Outis: when auto gives an animated SVG and when WebP, PNG and APNG, what keeps a visual raster, drafts versus finals, Lottie export, MP4 through edit_video, no GIF; calls to copy, by level."
aliases: [Vector output guide, SVG output guide, Lottie guide, Format guide, Export guide]
---
# Choosing the output format

Agent guide to the output format of draw_custom in Outis: when auto gives an animated SVG and when WebP, PNG and APNG, what keeps a visual raster, drafts versus finals, Lottie export, MP4 through edit_video, no GIF; calls to copy, by level.

Writing SVG or Lottie by hand: [[Manual/Agent/Lottie and SVG animation]]. Every call below runs as written.

## Procedure

1. L1: leave `format` out (`auto`, the Visuals setting). Read the output kind: `Output: vector SVG ...`, or a raster's cause at the end of the `Measured` line (`output raster because <the input>`; `Output: raster WEBP because ...` when there is no Measured line), or `Output: raster-in-SVG because ...` after a replace.
2. L2: name a format only when the user asks for a file type or the reason matters: `svg` (says why not), `webp`, `png` (stills; animations become APNG).
3. L3: drafts and finals: a raster animation is a `draft` (480 px shorter side, 12 fps) until one `quality: "final"` call; follow the draft line, which says whether that final takes `replace` or not.
4. L4: other files: Lottie (export of an SVG visual), MP4 (edit_video), WebP of an SVG for phones (export).
5. Raster but should be sharp: call with `format: "svg"`, read the reason, drop or swap the part it names.

## L1 auto

| Content | auto gives |
|---|---|
| Scene, recipe, cutout, template or mermaid with `animate`, title block made of shapes and text | animated SVG (CSS keyframes, sharp, small, full size and fps at once) |
| Still card | SVG |
| Other still templates and mermaid (charts, diagrams, tables, codes) | WebP (`format: "svg"` gives the canvas SVG) |
| Anything with a picture (image, sprite, photo background, `generate`, a picture rig) | WebP |
| python frames, Manim, imported GIF / video, raw `svg` frames | WebP (raster source) |

```json draw_custom expect=SVG
{"scene": {"width": 640, "height": 360, "elements": [{"type": "circle", "x": 80, "y": 180, "r": 20, "fill": "accent", "animate": {"x": [[0, 80], [2, 560]]}}]}}
```

## L2 asking for a format

- `svg`: vector when it can; otherwise WebP with `Output: raster WEBP, not the SVG asked, because <reasons>`. A still template gives its canvas SVG.
- `webp`: always a raster (animated WebP, lossless for flat art). `png`: a PNG still, an APNG animation; only when the user asks.
- There is no GIF output (`format must be one of: auto, webp, png, svg (got 'gif')`): WebP is the animated raster; GIFs can be imported (`from_workspace`).

```json draw_custom expect=WEBP
{"scene": {"width": 640, "height": 360, "elements": [{"type": "circle", "x": 80, "y": 180, "r": 20, "animate": {"x": [[0, 80], [2, 560]]}}]}, "format": "webp"}
```

```json make_graphic expect=SVG
{"template": "bar", "fields": {"categories": ["North", "South"], "values": [42, 31]}, "format": "svg"}
```

What keeps it raster (the reason names each):
- Pictures: `image`, `sprite`, picture backgrounds, picture rigs.
- Effects with no SVG filter (motion_blur, zoom_blur, tilt_shift, lens_flare, halation, god_rays, lut, pixelate, pixel_art, line_boil, cel, rim, paper, crt, glitch, film; light_leak, dust, scratches, flicker on an element), a moving `warp` (speed above 0), and keyed or maths effect settings. SVG keeps blur, bloom, glow, chromatic, grain, sharpen, grade, curves, levels, hue_sat, posterise, ink, form_shade, drop_shadow, vignette, scanlines, letterbox, depth_of_field (rack focus too), frame light_leak, dust, scratches, flicker, and camera `letterbox` bars and `safe` lines.
- An SVG over the size cap (Max visual size). A z order that changes over time (`z: "ground"`, z keys, a cutout cast crossing ground lines) stays vector: the SVG switches copies; only a Lottie export needs the raster for it.
- With `format` left out the fallback's cause ends the Measured line (`output raster because image (elements[2])`: it names the input).

```json draw_custom expect=SVG
{"scene": {"width": 640, "height": 360, "background": "#102030", "elements": [{"type": "circle", "x": 80, "y": 180, "r": 20, "effects": ["glow"], "animate": {"x": [[0, 80], [2, 560]]}}], "effects": ["grain", "vignette"]}, "format": "svg"}
```

## L3 drafts and finals

- SVG has no draft: the first render is already full size and fps (`no quality "final" call needed`).
- WebP animations: `quality: "draft"` (default from the Visuals setting: shorter side 480 px, at most 12 fps, lossy) while iterating, then one `quality: "final"` with `replace` set to the image id (below: `film` has no SVG filter, so the final is WebP too).
- A draft whose frame or layer effects all have SVG filters (grain, glow, ...) is a quick WebP although its final can be SVG: the draft line says `quality "final" WITHOUT replace` (a replace keeps the WebP file), then trash the draft. `format: "svg"` skips the draft.
- `replace` keeps the Gallery item, links and file type: replacing an SVG item with raster content keeps an SVG file with the WebP inside (`Output: raster-in-SVG because ...`); `undo` with the id from the result puts the previous render back.

```json draw_custom expect=Draft+render
{"scene": {"width": 640, "height": 360, "elements": [{"type": "circle", "x": 80, "y": 180, "r": 20, "animate": {"x": [[0, 80], [2, 560]]}}], "effects": ["film"]}}
```

```json draw_custom expect=WEBP
{"scene": {"width": 640, "height": 360, "elements": [{"type": "circle", "x": 80, "y": 180, "r": 20, "animate": {"x": [[0, 80], [2, 560]]}}], "effects": ["film"]}, "quality": "final", "replace": "<id>"}
```

## L4 Lottie, MP4 and exports

- SVG plays natively in chat cards, the Gallery, wiki pages and documents; it carries a title and description for screen readers and pauses under reduced motion.
- Lottie: the Gallery item menu Export Lottie (or `/api/visuals/<id>/export?fmt=lottie`), for an SVG visual drawn from shapes and text: effects Lottie players cannot draw (blur, glow, grain, blends, frame effects) are left out and named in the export's note; pictures, clips and a z order that changes over time refuse it. `format: "lottie"` in draw_custom is refused and says so.
- WebP of an SVG visual (phones, chat apps): export with `fmt=webp`; PNG: `fmt=png`.
- MP4: put the visual in an edit_video animation clip and render; an SVG clip is drawn to frames at the video's size ([[Manual/Agent/Guides/Editing videos]]). `inspect_media` sees an SVG as frames.

```json edit_video
{"action": "validate", "spec": {"title": "Dot", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"src": "gallery:<id>", "duration": 2}]}]}}
```

## When to escalate

- auto to `svg`: the user wants it sharp at any size, editable or as Lottie, and the result said raster.
- auto to `webp` / `png`: the user names that file type, or the SVG is too heavy (many moving parts) for the place it goes.
- Draft to final: motion and timing are right on the draft.

## Errors and repairs

- `format must be one of: auto, webp, png, svg (got 'gif'); auto = SVG when every part is vector, else WebP.`: use webp.
- `format lottie: Lottie is an export of an SVG visual (Gallery item menu, or /api/visuals/<id>/export?fmt=lottie); use format svg or auto here.`
- `Lottie export needs an animation drawn only from shapes and text: <reasons>` (pictures, clips, a changing z order): drop the parts named, or keep the SVG.
- `generate: pictures are generated only in a chat turn`: give a Gallery image id in automations.
- Sharp output came out WebP: call again with `format: "svg"`, read the reason, swap the part (for example `film` -> `grain`).

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Effects and style guide]]: which effects stay vector.
- [[Manual/Agent/Scenes and layers guide]]: scenes, pictures and z order.
- [[Manual/Agent/Lottie and SVG animation]]: SVG and Lottie by hand.
- [[Manual/Agent/Guides/Editing videos]]: MP4 from an edit list.
- [[Manual/Agent/Guides/Looks and saved templates]]: restyling without changing the format.
