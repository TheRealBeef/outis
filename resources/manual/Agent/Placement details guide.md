---
area: visuals
title: Placement details guide
summary: "Agent guide: the placement convention key by key where a key could be read two ways: vertical placement and depth (the ground line), gradient direction and centre, look backgrounds and turns, recipe lengths in frame px, text on every surface, time, old documents and the code routes; every call runs as written."
aliases: [Placement details, Gradient direction, Gradient centre, Recipe lengths, Old placement documents, Code route axes]
---
# Placement details guide

Agent guide: the placement convention key by key where a key could be read two ways: vertical placement and depth (the ground line), gradient direction and centre, look backgrounds and turns, recipe lengths in frame px, text on every surface, time, old documents and the code routes; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Placement details guide#<Section>`. The convention itself: [[Manual/Agent/Coordinates and placement guide#The convention]] (`draw_custom` `about=coordinates`).

## Procedure

1. Every key follows [[Manual/Agent/Coordinates and placement guide#The convention]]: a number is px of the frame, `"NN%"` a percent of it, words name places; no key takes a 0-1 share.
2. One name, one meaning: `rotate` (aliases `rotation`, `angle`; `roll` on the camera) always turns the thing; the way colours or a pattern run is `direction` ([[#Gradients and look backgrounds]]).
3. A length you give a ready-made recipe is px of your frame, even though the recipe draws at a design size ([[#Lengths in recipes]]).
4. Text: x, y = the anchor point of the words' block on every surface; `align` / `valign` are refused ([[#Text on every surface]]).
5. Up and down on a cutout is the ground line; it also decides who is in front ([[#Vertical placement and depth]]).
6. Read `Notes:`: a refused key names its replacement.

## Vertical placement and depth

One definition on every route. **Ground line**: the height on screen where a thing's feet (or base) touch the ground; lower on screen = nearer the camera.

- `ground` (cutout): the scene's ground line: `low` 86 %, `middle` 78 % (default), `high` 68 %, px or `"NN%"` of the height. Everyone stands on it unless they have their own.
- `y` or `at [x, y]` on a character: its own ground line (where its feet go), scene px; smaller = higher on screen = further back. Rig `y` and a scene element's `y` are something else: a point in the rig, or the element's `anchor` point. Size: real sizes set the starting proportions (a fox knee-high to a person); `scale`, `tree_size`, `grass_size` and `speed` give the scene its look, and a given value is kept as given. The cast and props keep their size at any depth unless `perspective` is set (below).
- `perspective` (top level, 0-1, default 0): how much size changes with depth. 0 = a flat stage: real size on every ground line. 1 = full perspective: times its depth, 1 on the scene's ground line, smaller towards the horizon (40 % of the height from the top), bigger below the line (nearer); a character at y 62 % beside one on the 78 % line is drawn about 0.6x. In between = that share of the change. Use it for a deep scene (someone walking off into the distance, a crowd at several depths); leave it off for a stage-like scene where everyone should read at full size.
- Under `perspective` a walk or move to another ground line changes size frame by frame on the way, its steps shrinking or growing with it (planted feet stay put); a rider follows its carrier; a jump keeps its ground-line size. The render report says so: `fox moves onto another ground line (420 -> 300 px scene y, further back, drawn 0.94x -> 0.39x its size on the scene's ground line)`.
- A beat `to [x, y]` walks the feet onto that line, gradually over the beat. `to: "<id>"` ends beside that character on its ground line. The render report notes every change: `fox moves onto person's ground line (900 -> 939 px scene y, nearer the camera) in beats[0] 0.00-6.44s`.
- Draw order follows the ground line: in a layer, whoever stands lower is drawn in front, re-checked over the clip, so a walk down past someone passes in front of them. Every grounded thing (cast, props, scenery grass, flowers and trees, plants in the cast) is drawn by its ground line, lower = in front; level ones keep the cast order. A number `z`, `layer`, `above` / `below`, a beat `z` or `attach` overrides it. When that puts something further back in front, the report says so: `dog drawn in front of fox but stands further back (base 200 vs 250 px on screen) while they overlap 0.00-2.50s; fix: ...`.
- `z: "ground"`: a scene element sorts by its visible bottom every frame: the lowest drawn part (a picture's transparent margin, a hidden part and a gradient or noise fill in a group do not count); a cutout character sorts by its ground line (a jump never moves it back). Either stays vector SVG.
- Scenery: front grass rows (`front_rows` 1-3) stand below the cast's nearest feet, so they frame the cast and never cover it from further back. Back grass and flowers stand at or above the furthest feet. Trees are backdrop, drawn like the hills: the only pieces that shrink with distance, whatever the scene's `perspective`. `trees: {"distance": ...}` says how far back the nearest row stands: `near` (right behind the cast's feet), `middle` (default, 10 m), `far` (60 m: a distant treeline), or metres 0-500; the `forest` preset's own default is `near` with 3 rows of mixed trees, and a call's distance replaces it. Without `tree_size` they keep real size (an oak about 8 m, a fir 12 m) unless the nearest row's crowns would leave the frame; then they are drawn as big as keeps the crowns mostly in view, so a forest stands clearly over a person in front of it. `tree_size` (0.05-5) is exact: `tree_size: 1` + `near` = real size, crowns cut off. Rows (`tree_rows` 1-4) stand 5 m apart: a further row is higher on screen, smaller and drawn first; a nearer row is never above a further one.
- Scattered scenery (`grass`, `flowers`, `trees`): a count, `few` | `some` | `lots`, or `{"amount": "lots", "only": [x0, x1] or "except": [x0, x1], "vary": {...}, "seed": 3}`. `only` / `except` take px, `"NN%"` of the width or position words (one piece only).
- Areas (`scenery.areas`): `[{"at": "40%" | a character id, "width": "25%", "plants": "open" | "sparse" | "thick" | {"grass": "lots", "trees": "none"}, "depth": "all" | "back" | "front"}]` changes every scenery plant standing in that strip (grass, flowers, trees, front rows), so the pieces agree. A clearing where two meet: `{"at": "pip", "plants": "open"}`. A path: `{"at": "50%", "width": "8%", "plants": "open"}`. The edge of a wood: `{"at": "85%", "width": "30%", "plants": {"trees": "lots", "grass": "few"}}`. Without `width`: 3x the body of the character it is at, else 20% of the frame. The report notes each area: how many plants it left out or added; `vary` / `seed` on an area shape what `thick` adds. `vary` sets the most each item may differ: `x` (px or `"NN%"`, either way along the ground; default a quarter of the spacing), `y` (px further from the cast; default grass 4 back / 10 front, flowers 6, trees 14, at 720; a tree never passes into the next row), `size` (a share, default grass 0.25, flowers 0.15, trees 0.22), `rotate` (degrees of lean, default 0), `flip` (random mirroring; default true); 0 / false = none, `"vary": false` = none at all (evenly spaced, one size). By default everything stands unevenly (clumps and clearings; a given `vary.x` spaces it evenly with that jitter), and trees mix every species the style pack has (broadleaf and fir). Same call = same scatter; `seed` gives another.
- One tuft at a time (L3): `grass: "none"` and plants as characters, `{"rig": "grass", "at": ["20%", "83%"], "layer": "foreground"}` (a `y` lower than the cast's feet = nearer, drawn in front). `grass_size` sets the grass height: a character id (tufts about its height) or `{"like": "fox", "times": 0.5}`; by default grass is real size (a cat can vanish in it; the report's Covered line says how much of each character is hidden).
- Partly hidden on purpose: a character's `cover`: `{"by": "grass", "share": 0.5}` (or `"part": "feet" | "legs" | "body" | "head"`, `"from"` / `"until"` seconds). The engine places grass (or `flowers`, or a plant / prop rig) just nearer than it along its path, sized from its drawn height, then measures the painted share hidden: met within 15 %, else the report says NOT MET and the plan cannot tick it. The pieces stay where they are for the whole clip (world-fixed) and are scattered like the scenery: uneven clumps, mixed sizes, some mirrored. `vary` / `seed` work as for grass (`"vary": false` = an even row of one size; another `seed` = another arrangement): `{"by": "grass", "share": 0.5, "vary": {"size": 0.4}, "seed": 2}`.
- Parallax `depth` (camera) only sets how fast a layer moves when the camera moves: front rows a little faster than the cast (nearer), hills and sky slower. It never changes what is drawn in front.

## Gradients and look backgrounds

- `direction`: the way a linear gradient's colours run, degrees, + clockwise like `rotate`: 0 = left to right, 90 = top to bottom (default), 180 = right to left. `rotate` still turns the whole box.
- `centre`: a radial gradient's centre, in the forms `origin` takes: an anchor word of the gradient's own box (`centre` default, `top`, `bottom_left` ...), `xy`, `[x, y]` (a point in the parent: px, `"NN%"` of the frame, words) or `{"anchor": "top", "dy": 40}`.
- `angle` on a gradient is refused: it could mean either; say `direction` or `rotate`. `cx`, `cy` name the box centre, as on a circle and every box.
- Look backgrounds: `radial` and `rings` take `cx`, `cy` as places (px, `"NN%"`, `left` / `centre` / `right`, `top` / `middle` / `bottom`); `gradient` takes `direction`; `stripes`, `light_leak` (graphics) and the `diagonal` layout turn by `rotate`.

A sky running top to bottom, a sideways sheen turned with the box, and a glow centred on the sun's box corner:

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#1f2430", "alt": "A sky gradient, a turned sheen and a radial glow", "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 360, "stops": ["#5e81ac", "#d8dee9"]}, {"type": "gradient", "x": 60, "y": 60, "w": 240, "h": 120, "stops": ["#ffffff", "#88c0d0"], "direction": 0, "rotate": 20}, {"type": "gradient", "x": 360, "y": 40, "w": 240, "h": 240, "shape": "radial", "centre": "top_right", "stops": [[0, "#ebcb8b", 1], [1, "#ebcb8b", 0]]}]}}
```

A title card on a radial glow left of centre (`cx` a percent of the width):

```json make_graphic
{"recipe": "title_card", "title": "Signal", "look": {"base": "minimal", "background": {"kind": "radial", "cx": "30%", "cy": "middle"}}}
```

## Lengths in recipes

Layout recipes (transfer, cycle, before_after, field, particles, counter, progress, annotate) draw at an 800 x 450 design size and scale to your frame, so they look the same at any size. Numbers you give are still px of your frame: particles `r` and `spread`, transfer `arc`, path points; `"NNpx"` and `"NN%"` (of the frame height) work too, and the range in an error is in your px.

Dots 12 px across on a 1920 x 1080 frame, spread 20 px round the path:

```json make_graphic
{"recipe": "particles", "path": [[200, 600], ["50%", 400], [1720, 600]], "n": 20, "r": 6, "spread": 20}
```

## Text on every surface

- Scene text, video text clips and storyboard text blocks: x, y = the anchor point of the words' block; lines align to the anchor's side; `w` wraps; `baseline_*` = the first line's baseline. `align`, `valign` and `text_anchor` are refused everywhere with the anchor words.
- Turning and scaling text works like any box: `rotate`, `scale`, `origin` (default the block's centre).

Two lines ending at the right edge's safe line, turned 4 degrees about their own baseline start:

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#f4f1ea", "elements": [{"type": "text", "text": "Right side\nlines align right", "x": "right_edge", "y": "middle", "anchor": "right", "size": 28, "colour": "#2e3440"}, {"type": "text", "text": "Tilted", "x": 40, "y": 300, "anchor": "baseline_left", "origin": "baseline_left", "rotate": -4, "size": 40, "colour": "#bf616a"}]}}
```

## Time

- Seconds on every route (scene `t`, `duration` max 120, `animate` keys, `keyframes`, camera `keys`, cutout beats, storyboard panels, video clips); `fps` only sets how many frames are drawn. Before the first key the first value holds, after the last the last; the ease on key k shapes the move to key k+1.
- Any time may be `{"beat": n}`, `{"downbeat": n}`, `{"bar": n, "beat": k}` or `{"marker": "label"}` ([[Manual/Agent/Camera and sound guide#Times on the beat]]). On a video clip a reference `duration` is where the clip ends and `volume_keys` count from the clip start; `in`, `out` and fades are lengths and refuse references.

## Old documents

Boards, edit lists and saved templates stored before this convention (no `units` key) are converted once when they are opened, to the same picture, and saved with `"units": 2`: the old default frame is written out (scene 800 x 450, cutout and storyboard 1280 x 720), circles get `"anchor": "centre"`, text `anchor` + `valign` become one anchor word, camera roll changes sign, video fractions become `"NN%"`, effect shares become `"NN%"`, a gradient's `angle` becomes `direction` and its 0-1 `cx` / `cy` a `centre` in px of its box. A scene you send with `"units": 1` is converted the same way. Saved looks are not converted: a look with an old share (`cx: 0.4`) or `angle` is refused naming the new form.

## Code routes

Third-party libraries keep their own rules: Pillow `im.rotate(+a)` is anticlockwise ([[Manual/Agent/Pillow]]); matplotlib has y up unless `imshow` ([[Manual/Agent/Matplotlib animation]]); Manim is centred, y up, radians anticlockwise ([[Manual/Agent/Manim]]); SVG `rotate()` turns about the SVG origin ([[Manual/Agent/Animated SVG]]); Lottie times are frames ([[Manual/Agent/Lottie and SVG animation]]).

## Common mistakes

- `"angle": 0` on a gradient to run it left to right: write `"direction": 0`.
- A radial gradient centred by `"cx": 0.3`: `cx` is the box centre in px; use `"centre": ["30%", "50%"]` or an anchor word.
- `"r": 3` on particles expecting the old design size: it is 3 px of your frame now.
- `"align": "right"` on text: use `"anchor": "right"` (x, y become the right end of the lines).
- A cutout character given a higher `z` to stand "in front" of one lower on screen: the ground line already does that; a z that contradicts it gets a report note.

## Related

- [[Manual/Agent/Coordinates and placement guide]]: the convention.
- [[Manual/Agent/Character and board placement guide]]: cutout, attach, storyboard boxes, video clips.
- [[Manual/Agent/Effects and style guide]], [[Manual/Agent/Recipes and templates guide]], [[Manual/Agent/Animation guide]]: the hub.
