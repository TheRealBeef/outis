---
area: visuals
title: Effects examples layers keys and stacks
summary: "Verified draw_custom effect examples to copy, L1 to L4: effects on one element or layer, settings over time, rack focus, saved stacks, vector or raster, effects on a video clip."
aliases: [Keyed effect examples, Saved effect stack examples]
---
# Effects examples layers keys and stacks

Verified draw_custom effect examples to copy, L1 to L4: effects on one element or layer, settings over time, rack focus, saved stacks, vector or raster, effects on a video clip.

Effects go on any route (`effects` on a scene, recipe, card or cutout; on a character, element or layer; on a video clip). Each section is one request as a ladder: L1 (names), L2 (one effect with settings), L3 (settings that change over time) and L4 (a saved stack used by name). Every call is whole, was rendered through `draw_custom` (or `edit_video`) and looked at; a test runs them all in order. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Effects examples layers keys and stacks#<Section>`. More: [[Manual/Agent/Effects examples finish and style]]. The guide and the table of every effect: [[Manual/Agent/Effects and style guide]]; ranges: `draw_custom` `about=<effect>`.

## On one element or layer

A card with a drop shadow and a glowing title, and a blurred background layer.

**L1** Shows: `effects` on an element (a drop shadow under the card) and on a declared layer (a glow on everything in `titles`).
Gotcha: element and character stacks do not turn a draft raster; only frame and layer stacks do.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#1f2430", "duration": 3, "layers": [{"name": "titles", "effects": ["glow"]}], "alt": "A light card rises in with a soft shadow under it while the title above glows", "elements": [{"type": "rect", "x": 170, "y": 130, "w": 300, "h": 160, "r": 18, "fill": "#eceff4", "effects": [{"kind": "drop_shadow", "dx": 0, "dy": 14, "blur": 18}], "animate": {"y": [[0, 180], [0.8, 130]], "opacity": [[0, 0], [0.8, 1]]}}, {"type": "text", "text": "Level up", "x": 320, "y": 90, "size": 48, "anchor": "baseline", "colour": "#ebcb8b", "layer": "titles"}]}}
```

**L2** Shows: a layer with `blur` and lower `opacity` as depth of field by hand: the far hills soft, the near tree sharp.
Gotcha: layer `blur` (a key) is cheaper and stays vector; the `blur` effect is the same look as a raster pass.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#cde7f0", "duration": 2, "layers": [{"name": "far", "blur": 6, "opacity": 0.8}, {"name": "near"}], "alt": "Soft blurred hills behind a sharp tree that sways", "elements": [{"type": "circle", "x": 160, "y": 420, "r": 220, "anchor": "centre", "fill": "#8cbf86", "layer": "far"}, {"type": "circle", "x": 500, "y": 440, "r": 220, "anchor": "centre", "fill": "#6fa46a", "layer": "far"}, {"type": "group", "x": 420, "y": 360, "origin": "xy", "rotate": "3*sin(2*pi*t/dur)", "layer": "near", "children": [{"type": "rect", "x": -10, "y": -150, "w": 20, "h": 150, "fill": "#6b4f3a"}, {"type": "circle", "x": 0, "y": -170, "r": 60, "anchor": "centre", "fill": "#2f7d4a"}]}]}}
```

## Settings over time

A title that comes into focus, and a pulse on a beat.

**L3** Shows: a setting as keys `[[t, value], ...]`: the frame `blur` clears from 14 to 0 by 1.2 s.
Gotcha: keyed or maths settings make the output raster (except a focus pull); use them for the moment that needs it.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#2e3440", "duration": 3, "loop": false, "alt": "The word Morning starts blurred and comes into focus", "effects": [{"kind": "blur", "radius": [[0, 14], [1.2, 0]]}], "elements": [{"type": "text", "text": "Morning", "x": "centre", "y": "middle", "anchor": "centre", "size": 80, "colour": "#eceff4"}]}}
```

**L3** Shows: a setting as maths of `t`: a glow whose `strength` pulses twice a second.
Gotcha: write the pulse into the effect's setting, not into the element's `opacity`, so the shape stays solid while the glow breathes.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#10131a", "duration": 2, "alt": "A red record button whose glow pulses", "elements": [{"type": "circle", "x": 320, "y": 180, "r": 50, "anchor": "centre", "fill": "#e5484d", "effects": [{"kind": "glow", "radius": 30, "strength": "0.6 + 0.4*sin(4*pi*t)"}]}, {"type": "text", "text": "REC", "x": 320, "y": 270, "anchor": "top", "size": 24, "weight": 700, "colour": "#e5484d"}]}}
```

## Rack focus

The camera's focus moves from the far hills to the fox.

**L3** Shows: `depth_of_field` with `focus` keys naming scenery parts and characters on a cutout (sky 9, hills 3, characters 0).
Gotcha: focus names must exist in the call (a character id, a scenery part or `characters`); an unknown one is an error listing them.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "width": 640, "height": 360, "effects": [{"kind": "depth_of_field", "focus": [[0, "hills"], [1.5, "fox"]]}], "characters": [{"id": "fox", "rig": "fox", "at": "centre"}], "beats": [{"who": "fox", "do": "idle", "length": "medium"}, {"who": "fox", "do": "look_around"}]}
```

## Saved stacks

The user's "Dreamy" finish, kept for every later visual.

**L4** Shows: `save_effects` once: `name`, `effects`, `description`; the name cannot be an effect name.
Gotcha: built-in effect names only inside a stack; a stack inside a stack is an error.

```json draw_custom
{"save_effects": {"name": "Dreamy", "effects": [{"kind": "bloom", "strength": 0.8}, {"kind": "grade", "preset": "pastel"}, "vignette"], "description": "soft glow, pastel colours, dark corners"}}
```

**L1** Shows: the saved name in any `effects` list, alone or with other names (here on a counter recipe).
Gotcha: a misspelt stack name gets the "not an effect" error; `list_effects` shows the saved names.

```json make_graphic
{"recipe": "counter", "to": 1000, "label": "Followers", "effects": ["Dreamy"]}
```

## Vector or raster

A glowing neon word, first as a quick draft, then as SVG at once.

**L1** Shows: a frame `glow` on a draft: a quick raster WebP draft, whose result names the final call.
Gotcha: a `quality: final` with `replace` keeps the draft's file type (WebP); for SVG skip the draft and ask `"format": "svg"`.

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#0d0f18", "duration": 2, "alt": "The word Neon in pink, glowing", "effects": ["glow"], "elements": [{"type": "text", "text": "Neon", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ff4fa3", "opacity": "0.55 + 0.45*sin(2*pi*t/dur)"}]}}
```

**L2** Shows: the same call with `"format": "svg"`: vector-safe effects (`glow`, `bloom`, `vignette`, `grade` ...) render as SVG filters straight away.
Gotcha: effects with no SVG form (`paper`, `line_boil`, `glitch`, moving `warp`) make the output raster whatever the format; the result names them.

```json draw_custom
{"format": "svg", "scene": {"width": 640, "height": 360, "background": "#0d0f18", "duration": 2, "alt": "The word Neon in pink, glowing", "effects": ["glow"], "elements": [{"type": "text", "text": "Neon", "x": "centre", "y": "middle", "anchor": "centre", "size": 110, "weight": 800, "colour": "#ff4fa3", "opacity": "0.55 + 0.45*sin(2*pi*t/dur)"}]}}
```

## On a video clip

A cool grade and vignette on one clip of an edit.

**L2** Shows: `effects` on an `edit_video` clip (ffmpeg filters: blur, grade, curves, levels, hue_sat, vignette, grain, sharpen, chromatic, scanlines, letterbox, film ...).
Gotcha: an effect with no video filter is left out of that clip with a note; keyed settings use their first value.

```json edit_video
{"action": "save", "spec": {"title": "Night walk", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"duration": 4, "background": "#0d1424", "elements": [{"type": "circle", "x": "384 + 1152*t/dur", "y": "60%", "r": 60, "anchor": "centre", "fill": "#f6c85f"}]}}, "duration": 4, "effects": [{"kind": "grade", "preset": "cool"}, "vignette"]}]}]}}
```
