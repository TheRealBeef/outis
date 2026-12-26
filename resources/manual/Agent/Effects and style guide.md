---
area: visuals
title: Effects and style guide
summary: "Agent guide: post effects and drawing styles on animations: effect names on the frame, a character, an element, a group or a layer, every effect and its settings, keyed and rack-focus effects, saved effect stacks, hand-drawn style passes, theme and style, vector or raster output, effects on edit_video clips; every call runs as written."
aliases: [Effects guide, Post effects guide, Style passes guide, Finish guide]
---
# Effects and style guide

Agent guide: post effects and drawing styles on animations: effect names on the frame, a character, an element, a group or a layer, every effect and its settings, keyed and rack-focus effects, saved effect stacks, hand-drawn style passes, theme and style, vector or raster output, effects on edit_video clips; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Effects and style guide#<Section>`. Catalogue: `animate_puppets` `about=effects` (groups), `about=effects_<group>` (e.g. `effects_light`), `about=<effect>` (e.g. `about=bloom`: ranges, defaults, vector, edit_video).

Example render (12 effects on one fox walk, to show the user): `![[Manual/Attachments/Camera, sound and style/effects-sheet.webp]]`.

## Procedure

1. Decide where the effect belongs: the whole frame (scene / recipe `effects`; `finish` is the same list), one character (character `effects`), one element or group (element `effects`), or a layer (`layers [{name, effects}]`).
2. L1: a list of names, run in order: `"effects": ["bloom", "grain"]`. Look at the result first; most looks need nothing more.
3. L2: one effect with settings `{"kind": "glow", "radius": 20}` ([[#L2 every effect and its settings]]).
4. L3: animate a setting with keys `[[t, value], ...]` or a maths string of `t`; a rack focus by names.
5. L4: a stack you will reuse: `save_effects={name, effects}` once (any make tool), then its name goes in any `effects` list.
6. Format: frame and layer effects make a draft call a quick raster (480 px, 12 fps; heavy ones like `bloom` left out, the note says so). When it is right, follow its `Draft render` line: all effects vector-safe (`raster only because drafts with effects are raster`): `"quality": "final"` WITHOUT `replace` (a new SVG item), then trash the draft; else `"quality": "final", "replace": "<gallery_id>"`. Or skip the draft: `"format": "svg"` ([[#Vector or raster]]).

## L1 names on the frame

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "effects": ["bloom", "vignette"], "characters": [{"id": "cat", "rig": "cat", "at": "left"}], "beats": [{"who": "cat", "do": "walk", "to": "centre"}, {"who": "cat", "do": "look_around"}]}
```

![[Manual/Attachments/Agent/Effects and style guide/frame-bloom-vignette.webp]]
*Bloom and vignette on the whole frame (raster draft).*

`bloom` and `vignette` are both vector-safe: add `"format": "svg"` and the call renders the SVG straight away (full size, no final call). A final with `replace` keeps the draft's WebP item instead.

```json animate_puppets
{"recipe": "cutout", "format": "svg", "scenery": "night", "effects": ["bloom", "vignette"], "characters": [{"id": "cat", "rig": "cat", "at": "left"}], "beats": [{"who": "cat", "do": "walk", "to": "centre"}, {"who": "cat", "do": "look_around"}]}
```

Many plain words map to an effect: `shadow` = drop_shadow, `outline` / `edges` = ink, `toon` = cel, `wobble` / `boil` = line_boil, `cinema` / `bars` = letterbox, `tv` = crt, `dof` / `focus` = depth_of_field, `wave` / `ripple` / `swirl` = warp in that mode, `noise` = grain.

## L1 hand-drawn style passes

Drawing styles are effects too: `ink` (outline), `line_boil` (wobbly redrawn lines), `cel` (flat light bands), `form_shade` (shadow edge round the outline), `rim` (lit edge), `paper` / `film` (texture), `grade` (colour look), `pixel_art` (low-res grid, small palette). Lettering stays crisp: `ink`, `line_boil`, `cel`, `rim` and `warp` skip text unless `"text": "include"`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "effects": ["line_boil", "paper", {"kind": "grade", "preset": "warm"}], "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}]}
```

`line_boil` and `paper` have no SVG filter, so the final stays raster: the same call with `"quality": "final", "replace": "<gallery_id>"`.

```json animate_puppets
{"recipe": "cutout", "quality": "final", "replace": "<gallery_id>", "scenery": "meadow", "effects": ["line_boil", "paper", {"kind": "grade", "preset": "warm"}], "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}]}
```

![[Manual/Attachments/Agent/Effects and style guide/style-passes-final.webp]]
*Line boil, paper and a warm grade over the chase (the final).*

Colours and shapes of the drawing itself come from `theme` (dark / light) and `style` (`classic`, `minimal`, `outline`, `bold`, `ocean`, `ember`) on any call, or a `look` ([[Manual/Agent/Guides/Looks and saved templates]]); rigs keep their own colours (recolour with `colours`).

## L1 on one character, element or layer

A character's own stack (a glow on the ghostly cat only), and stacks on elements and a layer in a scene (a drop shadow under a card, a glow on the title's layer):

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "ghost", "rig": "cat", "at": "right", "colours": {"fur": "#dfe8ff"}, "effects": [{"kind": "glow", "radius": 24}]}, {"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "centre"}, {"who": "dog", "do": "cower"}]}
```

![[Manual/Attachments/Agent/Effects and style guide/character-glow.webp]]
*Only the pale cat glows; the dog walks in and cowers.*

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 3, "layers": [{"name": "titles", "effects": ["glow"]}], "elements": [{"type": "rect", "x": 280, "y": 170, "w": 400, "h": 200, "radius": 18, "fill": "#eceff4", "effects": [{"kind": "drop_shadow", "dx": 0, "dy": 14, "blur": 18}], "animate": {"y": [[0, 220], [0.8, 170]], "opacity": [[0, 0], [0.8, 1]]}}, {"type": "text", "text": "Level up", "x": 480, "y": 120, "size": 64, "anchor": "baseline", "colour": "#ebcb8b", "layer": "titles"}]}}
```

![[Manual/Attachments/Agent/Effects and style guide/element-stacks.webp]]
*The card rises in with a drop shadow under it; the title glows.*

## L2 every effect and its settings

`{"kind": "<effect>", <setting>: value}`; ranges and defaults: `about=<effect>`. Where: F frame, G group or layer, E element or character, C edit_video clip. SVG: kept in vector output.

| effect | settings | where | SVG |
|---|---|---|---|
| `blur` | radius | FGEC | yes |
| `motion_blur` | mode motion / direction, shutter, samples, angle, length | FGEC | no |
| `zoom_blur` | amount, x, y, samples | FGE | no |
| `tilt_shift` | focus, band, radius, feather | FGE | no |
| `depth_of_field` | focus (depth, id or keys), strength, max | F | yes |
| `bloom` | threshold, radius, strength | FGE | yes |
| `glow` | radius, strength, colour | FGE | yes |
| `chromatic` | amount, mode radial / shift | FGEC | yes |
| `lens_flare` | x, y, strength, size, colour, ghosts | FG | no |
| `halation` | threshold, radius, strength, colour | FGE | no |
| `light_leak` | strength, colour | FGE | frame |
| `god_rays` | source auto / point, x, y, strength, length, threshold | FG | no |
| `vignette` | strength | FGEC | yes |
| `grain` | strength, size, fps | FGEC | yes |
| `sharpen` | amount, radius | FGEC | yes |
| `grade` | preset (none, warm, cool, teal_orange, bleach, noir, sepia, pastel, night, golden), strength, exposure, contrast, saturation, temperature, tint, lift, gamma, gain | FGEC | yes |
| `curves` | master, red, green, blue: [[in, out], ...] | FGEC | yes |
| `levels` | in_black, in_white, gamma, out_black, out_white | FGEC | yes |
| `hue_sat` | hue, saturation, lightness | FGEC | yes |
| `lut` | cube (the .cube text), strength | FGE | no |
| `pixelate` | size | FGEC | no |
| `pixel_art` | size, colours, alpha cut / keep / step, ink | FGE | no |
| `posterise` | levels | FGEC | yes |
| `ink` | width, colour, from shapes / edges / both, wobble, text | FGEC | yes |
| `line_boil` | amount, rate, size, text | FGE | no |
| `cel` | bands, shadow, width, light, text | FGE | no |
| `form_shade` | light, width, strength, bands, softness, colour, highlight, highlight_colour, inset | FGE | yes |
| `rim` | width, strength, colour, light, text | FGE | no |
| `paper` | strength, grain, colour, fibres | FGE | no |
| `drop_shadow` | dx, dy, blur, colour, opacity | FGE | yes |
| `warp` | mode noise / wave / ripple / swirl, amount, size, speed, x, y, text | FGE | speed 0 |
| `crt` | strength, curvature, spacing | FGE | no |
| `scanlines` | strength, spacing | FGEC | yes |
| `glitch` | strength, rate, slices, split | FGE | no |
| `letterbox` | height | FGEC | yes |
| `scratches`, `flicker`, `dust` | strength (dust: count) | FGE (flicker C) | frame |
| `film` | grain, flicker, weave, scratches, vignette, fps | FGEC | no |

`light` is degrees (0 = right, 90 = below, 270 = above, default 315). x, y (zoom_blur, warp, lens_flare, god_rays) and tilt_shift `focus` are points like any position: px, `"NN%"` or position words (`"x": "80%", "y": "top"`); `band` is a height (px or `"NN%"`). On an element or group they are points in its parent's coordinates (the frame for a top-level element).

## L3 keys and rack focus

Any number setting takes keys `[[t, value], ...]` (with an ease per key) or a maths string of `t`; key times may be `{"beat": n}`. A blur that clears as the title arrives, and a heat-haze warp:

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#2e3440", "duration": 3, "effects": [{"kind": "blur", "radius": [[0, 14], [1.2, 0]]}], "elements": [{"type": "text", "text": "Morning", "x": 480, "y": 230, "size": 96, "anchor": "baseline", "colour": "#eceff4"}, {"type": "circle", "x": 480, "y": 380, "r": 90, "fill": "#d08770", "effects": [{"kind": "warp", "amount": "4 + 3*sin(t)"}], "anchor": "centre"}]}}
```

![[Manual/Attachments/Agent/Effects and style guide/keyed-blur.webp]]
*The frame starts blurred and is sharp by 1.2 s; the circle's edge warps.*

Rack focus: `depth_of_field` `focus` keys naming characters, scenery parts or element ids (`"characters"` = depth 0), or depth numbers (cutout scenery: sky 9, hills 3, characters 0, front grass -0.15). Focus starts on the hills, pulls to the fox:

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "effects": [{"kind": "depth_of_field", "focus": [[0, "hills"], [1.5, "fox"]]}], "characters": [{"id": "fox", "rig": "fox", "at": "centre"}], "beats": [{"who": "fox", "do": "idle", "length": "medium"}, {"who": "fox", "do": "look_around"}]}
```

![[Manual/Attachments/Agent/Effects and style guide/rack-focus.webp]]
*Focus racks from the hills to the fox by 1.5 s.*

## L4 saved stacks

Save a stack once (`name`, `effects`, `description`, `scope` frame / group / element, default frame); its name then works in any `effects` list (yours or a smaller model's call), alone or mixed with other names. Built-in names only inside a stack (no stacks in stacks); the name cannot be an effect name.

```json draw_custom
{"save_effects": {"name": "Dreamy", "effects": [{"kind": "bloom", "strength": 0.8}, {"kind": "grade", "preset": "pastel"}, "vignette"], "description": "soft glow, pastel colours, dark corners"}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "effects": ["Dreamy"], "characters": [{"id": "pip", "rig": "person", "at": "centre", "face": "happy"}], "beats": [{"who": "pip", "do": "wave"}]}
```

![[Manual/Attachments/Agent/Effects and style guide/saved-stack.webp]]
*The saved stack Dreamy (bloom, pastel grade, vignette) on a waving Pip.*

`list_effects`, `show_effects`, `delete_effects` (Trash), `restore_effects` (with `name`) manage them.

## Vector or raster

`"format": "svg"` asks for vector; the SVG column above says what it keeps (`depth_of_field` too, rack focus included; `warp` only with `speed` 0; `light_leak`, `dust`, `scratches`, `flicker` only on the frame). Keyed or maths settings (other than a focus), `motion_blur` and the "no" rows make the whole output a WebP with a note naming the effect (`frame effects with no SVG filter (paper)`). A draft call with a frame or layer stack (`effects`, `fx`, `finish`, layer `effects`) is a quick WebP even when it could be SVG (`a draft with effects is a quick raster draft ...`): use `format: "svg"` to get the SVG at once, since a final with `replace` keeps the WebP. Element and character stacks do not do this. Raster = drafts while iterating, then the final the `Draft render` line names; a final with `replace` keeps the file type of the item it replaces. Details: [[Manual/Agent/Guides/Choosing the output format]].

## Effects in edit_video

Video, image and animation clips take `effects` too (ffmpeg filters: the C rows above). Others are left out of that clip with a note (`no video filter; left out of this clip`); keyed settings use their first value. An animation clip's own scene effects come along with it.

```json edit_video
{"action": "save", "spec": {"title": "Night walk", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "animate_puppets", "recipe": "cutout", "scenery": "night", "characters": [{"id": "cat", "rig": "cat", "at": "left"}], "beats": [{"who": "cat", "do": "walk", "to": "right"}]}, "duration": 5, "effects": [{"kind": "grade", "preset": "cool"}, "vignette"]}]}]}}
```

## When to escalate

- L1 to L2: the effect is right but too strong, too wide or the wrong colour.
- L2 to L3: it must change during the clip (focus pull, a blur that clears, a pulse on the beat).
- L3 to L4: the user wants the same finish on several visuals, or a smaller model will apply it.

## Errors and stepping down

Errors name the effect slot, the allowed names or settings and a close match; fix only that.

```json draw_custom error
{"scene": {"width": 320, "height": 180, "elements": [{"type": "circle", "x": 160, "y": 90, "r": 30, "effects": [{"kind": "lens_flare"}]}]}}
```

> elements[0].effects[0]: lens_flare works on frame, group, not on a element

Put it on a group around the element, or on the frame. Others: `effects[0].kind: 'bloomm' is not an effect: one of blur, motion_blur, ...` (a misspelt saved stack gets the same message: check `list_effects`); `effects[0].radiuss: glow takes radius, strength, colour; did you mean 'radius'?`; `effects.depth_of_field.focus: no element 'zz'; use an element / character id (a), the depth label "characters" (0), or a depth number -1 to 50`; `name: 'bloom' is a built-in effect; pick another name`; `effects: built-in effect names only inside a saved stack (no stacks in stacks)`. When keyed settings keep failing, drop back to one plain setting.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Effects examples finish and style]], [[Manual/Agent/Effects examples layers keys and stacks]]: verified examples.
- [[Manual/Agent/Guides/Choosing the output format]]: SVG or WebP, drafts and finals, Lottie.
- [[Manual/Agent/Guides/Looks and saved templates]]: a look's finish slot, theme and style.
- [[Manual/Agent/Scenes and layers guide]]: layers that carry `effects`.
- [[Manual/Agent/Camera and sound guide]]: depth for rack focus, beat times.
- [[Manual/Agent/Cutout animation guide#Finishing]]: draft and final for cutout.
- [[Manual/Agent/Guides/Editing videos]]: clip effects in an edit list.
