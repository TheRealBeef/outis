---
area: visuals
title: Coordinates and placement guide
summary: "Agent guide: the one placement convention of every visual surface: 1920 x 1080 frame, px / percent / words, anchor, rotate + clockwise, pivot, scale, z depth in a layer and the stacking readout, time, old documents; every call runs as written."
aliases: [Coordinates guide, Placement guide, Axes and units, Rotation and pivots, Positioning guide, Placement convention, Units guide]
---
# Coordinates and placement guide

Agent guide: the one placement convention of every visual surface: 1920 x 1080 frame, px / percent / words, anchor, rotate + clockwise, pivot, scale, z depth in a layer and the stacking readout, time, old documents; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Coordinates and placement guide#<Section>`. Characters, rigs, attach, storyboard boxes and video clips: [[Manual/Agent/Character and board placement guide]] (`draw_custom` `about=placement`).

## The convention

One set of rules on every Outis surface: scene, cutout, attach, storyboard, video timeline, camera. Only the third-party code routes differ ([[#Time, old documents and code routes]]).

| What | Rule (the same everywhere) |
| --- | --- |
| Frame | (0, 0) = top-left, +x right, +y down. Default frame 1920 x 1080 (portrait 1080 x 1920) on scene, cutout, storyboard and video. Drafts, previews and export presets only scale the picture; the coordinates stay. |
| A number | px of that surface's frame (`"x": 960` is the middle of a 1920 frame). `"120px"` is the same. |
| `"NN%"` | percent of the frame: of the width for x, x2, w, dx; of the height for y, y2, h, dy, r and font `size`. `"50%"` is the middle. |
| Position words | x: `left_edge` 6 %, `left` 20 %, `centre` 50 %, `right` 80 %, `right_edge` 94 %. y: `top_edge` 6 %, `top` 20 %, `middle` 50 %, `bottom` 80 %, `bottom_edge` 94 % (`centre` and `middle` are 50 % on either axis). `offscreen_left`, `offscreen_right`, `offscreen_top`, `offscreen_bottom`: the whole box just outside. Cutout characters stay whole inside the frame (`at, to and gap`, placement guide). |
| Size words (w, h) | `full` 100 %, `three_quarters`, `two_thirds`, `half`, `third`, `quarter`, `fifth`, `tenth` of the frame side. |
| No fractions | 0.5 is half a pixel, never half the frame: write `"50%"`. The result notes a value that looks like a fraction. |
| `anchor` | which point of the element's box x, y name: `top_left` (default), `top`, `top_right`, `left`, `centre`, `right`, `bottom_left`, `bottom`, `bottom_right`, `baseline_left`, `baseline`, `baseline_right`. Baseline = the first text line's baseline (the bottom on anything without text). Characters stand on their feet: anchor `bottom`. Lines, arrows, paths and groups are placed by their own points. |
| Text | x, y = the anchor point of the words' block on every surface (a storyboard text block: its box's anchor point); lines align to the anchor's side (left, centre, right); `align` / `valign` are refused. `w` wraps. |
| `rotate` | degrees, + = clockwise on screen, on every surface including the camera roll. |
| Pivot | rotate and scale turn about the box centre (a group: the box round its children). `origin` moves it: an anchor word (that point of the element's own box), `xy` (the placed x, y point), `start` / `end` (line ends), `[x, y]` (a point in the parent, same units), `{"anchor": "bottom", "dx": 0, "dy": -4}`. |
| Scale | `scale`, `scale_x`, `scale_y`: multipliers about the pivot; negative mirrors; words `tiny` 0.5, `small` 0.75, `medium` 1, `large` 1.3, `huge` 1.7. Size itself is `w` / `h` in the units above. |
| Depth | Ground line and cutout depth: the contract box in `about=cutout`; definition [[Manual/Agent/Placement details guide#Vertical placement and depth]]. Scene draw order: 1. layer; 2. `z` (higher = in front); 3. `above` / `below`; 4. list order (later on top), only a tie-breaker: give items that may overlap in a layer their own `z`. `z: "ground"`: lower on screen = in front, every frame. Not `depth` (camera parallax). |
| Time | seconds; any time may be `{"beat": n}`, `{"downbeat": n}`, `{"bar": n, "beat": k}` or `{"marker": "label"}`. |
| Rig space | drawing and joints: rig px; motion, pose, state, view `x`, `y`: rig units (1 = hip height); `"NNpx"` = rig px. |
| `[x, y, z]` | wherever a position list is taken (cutout `at`, beat `to`, attach `at`, storyboard boxes), a third number is z. |

## Procedure

1. Every surface follows [[#The convention]] above. Place with words or percent first (`"x": "centre"`, `"y": "bottom"`, `"w": "half"`); px only where words cannot say it.
2. Say which point you mean with `anchor` (a title centred on the frame: `"x": "centre", "y": "top", "anchor": "top"`).
3. Turning: `rotate` + = clockwise about the box centre; a door, flag or limb takes `origin` ([[#Rotation, pivots and scale]]).
4. Depth: give each overlapping thing in a layer its own `z` (1, 2, 3 ... back to front); check the result's `stacking (back to front)` line ([[#Depth: layers and z]]).
5. Parts that move together: a `group` whose children are drawn round (0, 0); the group at the joint with `"origin": "xy"` ([[#Groups and joints]]).
6. Read `Notes:`: clamps, held cameras, hidden layers, fraction-looking numbers.

## Every surface at a glance

Every row takes the same values, anchor words, rotate sign, pivot rule and z; what differs is what the surface places.

| Surface | Places | Default frame | Default anchor | Notes |
| --- | --- | --- | --- | --- |
| scene (`draw_custom` `scene`) | elements (`x`, `y`, `w`, `h`, `r`, `size`) | 1920 x 1080 (64-1920 a side), 15 fps | top_left | groups, camera, layers |
| cutout recipe | characters, props, scenery (`at`, `y`, `to`, `path`) | 1920 x 1080 | bottom (feet on the ground line) | `gap` words are distances in body lengths |
| attach | a rider on a point (`at [dx, dy]`: px, `"NN%"`) | its scene | the rider's own | `[dx, dy, z]` sets its z |
| storyboard block | boxes `x`, `y`, `w`, `h` | 1920 x 1080 | top_left (character blocks: bottom) | [[Manual/Agent/Character and board placement guide#Storyboard boxes]] |
| edit_video clip | `x`, `y`, `w`, `h`, `scale`, `rotate`, `crop` (px or % of the clip's own picture); text clips turn and scale too | 1920 x 1080 authoring frame (portrait 1080 x 1920); the preset scales it on export | top_left | [[Manual/Agent/Character and board placement guide#Video clips]] |
| camera (scene, cutout) | the look-at point `x`, `y` | the scene's | the frame centre | `zoom`, `rotate` + clockwise |
| layout recipes, annotate | particle `path`, hotspots (on the picture) | 1920 x 1080 | - | drawn at a design size; lengths you give are frame px |

## Positions in a scene

- `x`, `y` name the `anchor` point of the element's box: rect, circle, text, icon, image, sprite, gradient and noise all take `anchor` (default `top_left`). A circle centred on a point: `"anchor": "centre"`.
- Lines and arrows run from `x`, `y` to `x2`, `y2`; a path's points are offset by `x`, `y`; a group's children are drawn from its `x`, `y`.
- Off-canvas values are fine (things enter from outside); `offscreen_left` puts the whole box just left of the frame.
- Numbers may be maths of `t` (seconds): `"x": "100 + 300*t/dur"` slides right; `"y": "200 - 40*abs(sin(3*t))"` hops up (minus is up). Unit strings (`"50%"`, words) are fixed values, also in `animate` keys.

The same 300 x 120 box three times: by px, by percent and by words, each anchored at its centre on the middle line; then a circle and a text anchored at their centre:

```json draw_custom
{"scene": {"width": 1920, "height": 1080, "background": "#f4f1ea", "alt": "Three equal boxes across the middle, a circle and a word centred under them", "elements": [{"type": "rect", "x": 384, "y": 540, "w": 300, "h": 120, "anchor": "centre", "fill": "#5e81ac"}, {"type": "rect", "x": "50%", "y": "50%", "w": 300, "h": 120, "anchor": "centre", "fill": "#d08770"}, {"type": "rect", "x": "right", "y": "middle", "w": 300, "h": 120, "anchor": "centre", "fill": "#a3be8c"}, {"type": "circle", "x": "centre", "y": "bottom", "r": 60, "anchor": "centre", "fill": "#bf616a"}, {"type": "text", "text": "left, centre, right", "x": "centre", "y": "top", "size": "6%", "anchor": "centre", "colour": "#2e3440"}]}}
```

## Rotation, pivots and scale

- `rotate`: degrees, + clockwise on screen (y points down), any size (720 = two turns). Aliases `rotation`, `angle` (on a gradient say `direction` for the colours or `rotate` for the box: [[Manual/Agent/Placement details guide#Gradients and look backgrounds]]).
- The turn and the scale happen about the box centre unless `origin` (alias `pivot`) says otherwise: an anchor word (`bottom`, `top_left` ... of the element's own box, moves with it), `xy` (the placed point: the anchor), `start` / `end` (line ends), `[x, y]` (a fixed point in the parent's coordinates, px / `"NN%"` / words), `{"anchor": "bottom", "dx": 0, "dy": -4}`.
- `origin` is not animatable; `rotate`, `scale`, `scale_x`, `scale_y` are.
- `scale` (both axes), `scale_x`, `scale_y` (one axis): -20 to 20 or a scale word; negative mirrors about the pivot. Scale goes before the turn.

The left bar turns 30 degrees clockwise about its centre; the right one about its bottom end, so its top swings right and its foot stays put (the red dot):

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#f4f1ea", "alt": "Two bars turned 30 degrees clockwise, one about its centre, one about its bottom end", "elements": [{"type": "rect", "x": 150, "y": 80, "w": 24, "h": 200, "fill": "#cfcfcf"}, {"type": "rect", "x": 150, "y": 80, "w": 24, "h": 200, "fill": "#5e81ac", "rotate": 30, "opacity": 0.8}, {"type": "rect", "x": 430, "y": 80, "w": 24, "h": 200, "fill": "#cfcfcf"}, {"type": "rect", "x": 430, "y": 80, "w": 24, "h": 200, "fill": "#d08770", "rotate": 30, "origin": "bottom", "opacity": 0.8}, {"type": "circle", "x": 442, "y": 280, "r": 6, "anchor": "centre", "fill": "#bf616a"}, {"type": "text", "text": "+30 = clockwise", "x": 320, "y": 340, "size": 22, "anchor": "bottom", "colour": "#2e3440"}]}}
```

## Groups and joints

- A group's children are drawn in its coordinates: child `x`, `y` are relative to the group's `x`, `y`; the group's `rotate`, `scale`, `scale_x`, `scale_y` and `opacity` carry to everything inside, and nested groups compose.
- A group turns about the box round its children, like every element; at a joint say so: the group's `x`, `y` = the joint, `"origin": "xy"`, the part drawn hanging from (0, 0).
- Children order inside a group: their own `z` (compared inside the group only: a group draws as one piece), `above` / `below` / `front` / `back` naming siblings; a child cannot take `layer`.

## Depth: layers and z

**How draw order is decided: 1. layer; 2. `z` (higher = in front); 3. `above` / `below`; 4. list order: later in the list draws on top. List order is only the tie-breaker: give every item that may overlap another in the same layer its own `z`.**

- Layers draw back to front: `background`, `midground` (default), `foreground`, `top`, then declared `layers` in order ([[Manual/Agent/Layers and stacking guide]]). z never leaves its layer; a group's children compare z inside the group.
- No z counts as 0. `front` / `back` = top / bottom of the layer; a z that contradicts `above` / `below` / `front` / `back` is refused. Two items that overlap with the same z and nothing between them get a note: `fox and tuft overlap in midground with no z on either; list order put tuft in front. Give them different z values.`
- `z: "ground"`: whoever stands lower on the screen (feet nearer the bottom) is in front; it is re-checked every frame, so a character walking down past a tree moves in front of it. Cutout characters do this by default. Keep plain z numbers out of that layer. The SVG stays vector.
- The result's `Notes:` (and the alt text) give the final order per layer: `stacking (back to front): background: ground; midground: fox (z 2), tuft (z 5)`. Check it there.
- Moving through: animate `z` with `step` keys (`[[0, 1, "step"], [2, 9]]` passes in front at 2 s), or use `"ground"`, which re-sorts every frame. `depth` is something else: camera parallax, never the drawing order.

The fox (z 2) stands behind the grass tuft (z 5) although it is listed last; the result's stacking line ends with the tuft:

```json draw_custom expect=fox+(z+2),+tuft+(z+5)
{"scene": {"width": 640, "height": 360, "background": "#cfe8f5", "elements": [{"type": "rect", "id": "ground", "x": 0, "y": 260, "w": 640, "h": 100, "fill": "#7fb069", "layer": "background"}, {"type": "rect", "id": "tuft", "x": 280, "y": 200, "w": 80, "h": 80, "r": 20, "fill": "#3f7d20", "z": 5}, {"type": "rect", "id": "fox", "x": 240, "y": 210, "w": 160, "h": 60, "r": 30, "fill": "#e07a1f", "z": 2}]}}
```

The same with `z: "ground"`: the tuft's bottom (y 280) is lower than the fox's (y 270), so it is in front; the fox walks down-screen and passes in front once its feet are lower:

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#cfe8f5", "duration": 2, "elements": [{"type": "rect", "id": "tuft", "x": 280, "y": 200, "w": 80, "h": 80, "r": 20, "fill": "#3f7d20", "z": "ground"}, {"type": "rect", "id": "fox", "x": 240, "y": 210, "w": 160, "h": 60, "r": 30, "fill": "#e07a1f", "z": "ground", "animate": {"y": [[0, 210], [2, 260]]}}]}}
```

## Camera

- `x`, `y`: the scene point put at the frame centre (px, `"NN%"` or words); default the frame centre. `zoom`: 1 = as drawn, 2 = twice as close (0.1-12). `rotate` (aliases `rotation`, `angle`, `roll`): roll in degrees, + turns the picture clockwise, like every rotate.
- Framings (`wide`, `full`, `medium`, `close`, `extreme_close`, `over_the_shoulder`, `two_shot`) + `subject` / `follow` work out `x`, `y`, `zoom`; numbers in the same state override them.
- The camera never shows past the drawing (`bounds [x0, y0, x1, y1]`, any units); a frame-sized drawing cannot pan at zoom 1 (noted; `"bounds": "none"` lifts it).
- `keys [{t, x | y | zoom | rotate | framing ...}]`: seconds, eased between keys (`cut: true` jumps).

A 1600 px strip under a 640 x 360 frame: the camera looks at the left, pans to x 1280, pushes in and rolls 5 degrees clockwise:

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#1f2430", "duration": 3, "camera": {"keys": [{"t": 0, "x": 320, "y": "middle"}, {"t": 0, "length": 3, "x": 1280, "y": "middle", "zoom": 1.5, "rotate": 5}]}, "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 1600, "h": 360, "stops": ["#88c0d0", "#5e81ac"], "direction": 0}, {"type": "text", "text": "x 320", "x": 320, "y": 180, "size": 40, "anchor": "centre", "colour": "#ffffff"}, {"type": "text", "text": "x 1280", "x": 1280, "y": 180, "size": 40, "anchor": "centre", "colour": "#ffffff"}, {"type": "text", "text": "Title stays put", "x": 20, "y": 20, "size": 24, "colour": "#ebcb8b", "depth": "screen"}]}}
```

## Time, old documents and code routes

Times are seconds everywhere (`fps` only sets how many frames are drawn), or `{"beat": n}` / `{"marker": "label"}`: [[Manual/Agent/Placement details guide#Time]]. Documents stored before this convention are converted once when opened, to the same picture; third-party code routes (Pillow, matplotlib, Manim, SVG, Lottie) keep their own axes: [[Manual/Agent/Placement details guide#Old documents]], [[Manual/Agent/Placement details guide#Code routes]].

## Common mistakes

- `0.5` for the middle: write `"50%"` or `"centre"`.
- A circle placed by its centre without `"anchor": "centre"`: x, y is its box's top-left like every element.
- Text on its baseline: `"anchor": "baseline_left"`; the default is the block's top-left.
- A limb turning about its middle: give `"origin": "bottom"` or `"xy"` (group at the joint).
- `z` sorts only inside a layer (use `layer` to cross); `depth` never changes what is in front.

## Related

- [[Manual/Agent/Character and board placement guide]]: cutout at / to / gap / y, real sizes, facing, rig frames, attach points, storyboard boxes, video clips.
- [[Manual/Agent/Placement details guide]]: gradient direction and centre, look backgrounds, recipe lengths, text on every surface, old documents, code routes.
- [[Manual/Agent/Scenes and layers guide]], [[Manual/Agent/Layers and stacking guide]], [[Manual/Agent/Camera and sound guide]].
- [[Manual/Agent/Animation guide]]: the hub.
