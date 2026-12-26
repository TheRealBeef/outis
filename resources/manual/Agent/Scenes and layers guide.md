---
area: visuals
title: Scenes and layers guide
summary: "Agent guide: drawing your own scene (draw_custom scene): canvas keys, every element type and its keys, keys and easing, maths of t, paths, states, groups and repeats, draw order and named layers, own spec files, level by level; every call runs as written."
aliases: [Scene guide, Scene elements guide, Own drawing guide]
---
# Scenes and layers guide

Agent guide: drawing your own scene (draw_custom scene): canvas keys, every element type and its keys, keys and easing, maths of t, paths, states, groups and repeats, draw order and named layers, own spec files, level by level; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Scenes and layers guide#<Section>`. Field lists: `draw_custom` `about=scene` (engine guide with worked joints and easing), `about=layers`.

## Procedure

1. Pick the route first. Known layout or data: a template; a ready motion (A to B, counter, loop): a recipe ([[Manual/Agent/Recipes and templates guide]]). Characters acting: recipe cutout ([[Manual/Agent/Cutout animation guide]]). A scene is for your own drawing.
2. L1: elements with positions and colours; no `animate` = a still.
3. L2: numbers that move: `animate {prop: [[t, value], ...]}`, `ease`, `origin`, `duration`, `fps`, `loop`.
4. L3: motion written as rules: maths strings of `t`, `along` a path, `states`, scene `keyframes`, groups as joints, `repeat` with `i`.
5. L4: your own data: a spec file written in the workspace and passed as `from_workspace`, raw `svg`, or python frames.
6. Draw order: layers first, then `z` (absolute depth inside the layer; `"ground"` = by the bottom edge), then list order (`layer`, `above`, `below`, `front`, `back`, a `layers` list) ([[Manual/Agent/Layers and stacking guide]]).
7. Animations come back as an animated SVG when every part is shapes and text, else a WebP draft; finals: [[Manual/Agent/Guides/Choosing the output format]].

## L1 a still drawing

Canvas keys: `width`, `height` (px, default 1920x1080, 64-1920; positions take px, `"NN%"` and words: [[Manual/Agent/Coordinates and placement guide#The convention]]), `background` (colour, `none` = transparent, or a picture: Gallery id, wiki path, `{image, fit, dim 0-1, blur, zoom}`, `{"generate": "<prompt>"}` when image generation is on), `font` (`theme`, `mono`, `sans`, `worksans`, `figtree`, `opendyslexic`, `serif`), `title`, `alt` (always describe it), `theme`, `style`. Colours: theme tokens (`bg`, `surface`, `surface_alt`, `border`, `grid`, `text`, `text2`, `muted`, `accent`, `accent2`, `good`, `bad`, `warn`, `s1`-`s8`), `#rrggbb`, `none`, plain names (`white`, `black`, `blue`, `orange`, `green`, `yellow`, `pink`, `purple`, `red`, `grey`) or a scale `{scale: "viridis", value, min, max, range}`.

| type | x, y is (default `anchor`) | needs | also |
|---|---|---|---|
| `rect` | top-left (any `anchor`) | `w`, `h` | `r` (corner), `fill`, `stroke`, `stroke_width` |
| `circle` | top-left of its box (`"anchor": "centre"` for the centre) | `r` | `fill`, `stroke`, `stroke_width` |
| `line` / `arrow` | start | `x2`, `y2` | `stroke`, `stroke_width`, `dash [6, 4]`, `reveal`; arrow `heads` end / start / both, `head` (size) |
| `path` | offset | `d` or `points` | `fill`, `stroke`, `stroke_width`, `reveal` |
| `text` | top-left of the words' block (`baseline_left` etc. for the baseline) | `text` | `size`, `weight`, `colour`, `font` (or `heading`), `w` (wrap), `reveal`, `tracking`, `leading`, `value` + `decimals` (shown at `{}`) |
| `icon` | top-left | `name` (app icon) | `size`, `colour`, `stroke_width` |
| `image` | top-left | `ref`, `w`, `h` | `fit` cover / contain / stretch, `r` |
| `sprite` | top-left | `ref` | `cols` + `rows` or `frame_w` + `frame_h` (none: an animated Gallery item plays its own frames), `count`, `frames`, `fps`, `loop`, `frame`, `flip_x`, `flip_y`, `smooth` |
| `gradient` | top-left | `w`, `h`, `stops` | `shape` linear / radial, `direction` (degrees the colours run, + clockwise, 90 = top to bottom), `centre` (radial; as `origin`), `spread`, `r` |
| `noise` | top-left | `w`, `h` | `amount`, `grain`, `fps`, `colour`, `mono`, `seed` |
| `group` | origin of children | `children` | `stagger`, `start` |
| `repeat` | - | `count`, `element` | `stagger` (copies get `i`, `n`; nested: `j`, `m`) |

Every element also takes `id`, `opacity`, `scale`, `scale_x`, `scale_y` (-1 mirrors), `rotate`, `origin`, `z`, `blur`, `blend` (`normal`, `add`, `screen`, `multiply`, `soft_light`), `clip [x, y, w, h]`, `effects` ([[Manual/Agent/Effects and style guide]]), and on top-level elements `depth` ([[Manual/Agent/Camera and sound guide#Depth and parallax]]) and the layer keys. Common misspellings are mapped (`color`, `radius`, `rotation`, `font_size`, `ellipse`, `box`, `label` ...).

```json draw_custom
{"scene": {"width": 640, "height": 360, "title": "Morning", "alt": "A yellow sun over two green hills under a pale sky", "elements": [{"type": "gradient", "x": 0, "y": 0, "w": 640, "h": 360, "stops": ["#9fd3f0", "#e8f4fb"]}, {"type": "circle", "x": 470, "y": 110, "r": 46, "fill": "#f2c14e", "anchor": "centre"}, {"type": "circle", "x": 180, "y": 420, "r": 220, "fill": "#8cbf86", "anchor": "centre"}, {"type": "circle", "x": 520, "y": 440, "r": 200, "fill": "#6fa46a", "anchor": "centre"}, {"type": "text", "text": "Morning", "x": 40, "y": 70, "size": 40, "weight": 700, "colour": "#1b2a38", "anchor": "baseline_left"}]}}
```

## L2 keys and easing

`animate {prop: [[t, value], [t, value, ease], ...]}`: values are numbers or colours (never maths strings); before the first key the first value holds, after the last the last. Props: `x`, `y`, `x2`, `y2`, `w`, `h`, `r`, `size`, `opacity`, `scale`, `scale_x`, `scale_y`, `rotate`, `z`, `reveal`, `stroke_width`, `frame`, `value`, `blur`, `tracking`, `clip_x`, `clip_y`, `clip_w`, `clip_h`, `fill`, `stroke`, `colour`. `ease`: `in_out` (default), `linear`, `in`, `out`, `step`, `back`, `bounce`, `expo`, per element or per key (the ease on key k shapes k to k+1). `origin` = the pivot of rotate / scale: `centre`, `top`, `bottom`, `left`, `right`, `top_left` ..., `baseline_left` ... (a text's first-line baseline), `xy` (its own x, y), `start` / `end` (line ends), `[x, y]` (a fixed point in the parent: px, `"NN%"` of the frame or words), `{anchor, dx, dy}` (dx, dy: px or `"NN%"`). Clip: `duration` (s, max 120), `fps` (15, max 60, at most 3000 frames), `loop` (true, false or a play count), `poster` (s: the Gallery thumbnail frame).

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "fps": 24, "loop": false, "poster": 2.5, "elements": [{"type": "rect", "id": "card", "x": 170, "y": 120, "w": 300, "h": 120, "r": 16, "fill": "surface", "animate": {"y": [[0, 400], [0.8, 120, "back"]], "opacity": [[0, 0], [0.5, 1]]}}, {"type": "text", "text": "Saved", "x": 320, "y": 192, "size": 36, "anchor": "baseline", "animate": {"opacity": [[0.6, 0], [1, 1]], "tracking": [[0.6, 0.4], [1.4, 0]]}}, {"type": "line", "x": 200, "y": 220, "x2": 440, "y2": 220, "stroke": "accent", "stroke_width": 4, "ease": "out", "animate": {"reveal": [[1, 0], [1.8, 1]]}}]}}
```

## L3 maths, paths, states and joints

- Maths: any number may be a string of `t` (the element's own seconds), `dur`, `i`, `n`, `j`, `m` with `+ - * / ^ %`, `sin cos tan asin acos atan atan2 abs min max lerp clamp floor ceil round sqrt exp log sign`, `rand(x)` (repeatable 0-1), `noise(x)` (smooth -1..1), `pi`, `tau`. Keys for beats at set times, maths for cycles (sway, bob, orbit, flicker).
- `along {d | points, start, end, ease, from, to, rotate, loop}`: the centre follows the path (or `animate {along: [[t, 0-1]]}`).
- `group`: children use its coordinates; x, y, rotate, scale, opacity carry down 12 levels. Joint idiom: the group sits at the joint with `origin` `xy`, parts drawn around 0, 0.
- `repeat`: copies with `i` in their maths; `stagger` delays copy i by i*s.
- `start` (group): its clock starts that many seconds in; its keys and its children's `t` count from there (a scene within the scene, e.g. one shot after another).

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 4, "background": "#102030", "elements": [{"type": "repeat", "count": 8, "stagger": 0.2, "element": {"type": "circle", "x": "60 + 75*i", "y": "300 - 30*abs(sin(2*pi*t/1.2 + i*0.4))", "r": 10, "fill": {"scale": "viridis", "value": "i/n"}, "anchor": "centre"}}, {"type": "path", "d": "M 60 200 C 200 40 440 40 580 200", "stroke": "muted", "stroke_width": 2}, {"type": "icon", "name": "star", "size": 28, "colour": "warn", "along": {"d": "M 60 200 C 200 40 440 40 580 200", "start": 0.5, "end": 3.5, "rotate": true}}, {"type": "group", "x": 320, "y": 330, "origin": "xy", "rotate": "10*sin(2*pi*t/2)", "children": [{"type": "rect", "x": -4, "y": -80, "w": 8, "h": 80, "fill": "#c8b07a"}, {"type": "circle", "x": 0, "y": -86, "r": 12, "fill": "accent2", "anchor": "centre"}]}]}}
```

States instead of tracks: `states [{t, elements, transition}]` (+ scene `elements` always shown, `step` s between states without `t`, `transition`, `hold` at the end, `ease`): an id in consecutive states tweens its numbers and colours; new ids fade in, gone ones fade out; a changed type, text, icon or path cross-fades. Scene `keyframes [{t, id, prop: value}]` are the same keys written per time instead of per element.

```json draw_custom
{"scene": {"width": 640, "height": 360, "hold": 1, "states": [{"t": 0, "elements": [{"type": "circle", "id": "a", "x": 120, "y": 180, "r": 30, "fill": "accent", "anchor": "centre"}, {"type": "text", "id": "label", "text": "Start", "x": 120, "y": 250, "anchor": "baseline"}]}, {"t": 1.5, "elements": [{"type": "circle", "id": "a", "x": 520, "y": 180, "r": 60, "fill": "good", "anchor": "centre"}, {"type": "text", "id": "label", "text": "Done", "x": 520, "y": 280, "anchor": "baseline"}]}]}}
```

## L4 own data and files

Big or computed specs: write the JSON in the workspace and pass the path (never hand-copy big JSON). The file holds `{"scene": {...}}` (or a recipe / template spec).

```python
import json, math
pts = [[40 + 14 * k, 180 - 120 * math.sin(k / 6)] for k in range(41)]
els = [{"type": "path", "points": pts, "stroke": "accent", "stroke_width": 3, "animate": {"reveal": [[0, 0], [2, 1]]}}]
json.dump({"scene": {"width": 640, "height": 360, "duration": 2.5, "elements": els}}, open("wave.json", "w"))
```

```json draw_custom
{"from_workspace": "wave.json"}
```

Raw SVG (`svg`, `frames` + `fps`) and frames drawn in python (`from_workspace` = `<name>.frames`): `about=svg`, `about=python`, [[Manual/Agent/Pillow]].

## Named layers and stacking

Order inside a layer: `z` is the absolute depth (higher in front, whatever the list order; `"ground"` sorts by the bottom edge); equal z: `above` / `below`, then list order (later on top). Animate `z` with `step` keys to swap. Layers group whole elements: built-ins `background`, `midground` (no `layer`), `foreground`, `top` work undeclared. On a top-level element: `layer`, or one of `above` / `below` (an id), `front` / `back`; `layers [{name, depth, opacity, blend, blur, effects, hidden, locked, elements}]` declares your own, back to front. The same keys work on cutout pieces; storyboard blocks and video tracks have their own layers. Every key, route and error: [[Manual/Agent/Layers and stacking guide]].

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#9fd3f0", "layers": [{"name": "sky"}, {"name": "mist", "opacity": 0.5, "blur": 6}], "elements": [{"type": "text", "text": "Layers", "x": 30, "y": 50, "size": 32, "colour": "#1b2a38", "layer": "top", "anchor": "baseline_left"}, {"type": "circle", "id": "cloud", "x": 430, "y": 120, "r": 50, "fill": "#ffffff", "layer": "sky", "anchor": "centre"}, {"type": "circle", "id": "sun", "x": 470, "y": 110, "r": 40, "fill": "#f2c14e", "above": "cloud", "anchor": "centre"}, {"type": "rect", "x": 0, "y": 230, "w": 640, "h": 130, "fill": "#6fa46a"}, {"type": "rect", "x": 0, "y": 200, "w": 640, "h": 60, "fill": "#ffffff", "layer": "mist"}]}}
```

## When to escalate

- L1 to L2: it has to move, fade or change colour at set times.
- L2 to L3: the motion repeats (cycles, sway), follows a curve, or many copies move alike; or two layouts tween (states).
- L3 to L4: the numbers come from data or code, or the call would be thousands of characters.
- Stay at the lowest level that says it; a template or recipe beats a hand-built scene for the same content.

## Errors and stepping down

Errors list every bad field with its path, the allowed values and a close match, then the reference. Fix only the named field.

```json draw_custom error
{"scene": {"width": 320, "height": 180, "elements": [{"type": "circl", "x": 160, "y": 90, "r": 30}]}}
```

> elements[0].type: unknown element type 'circl': one of rect, circle, line, arrow, path, text, icon, image, sprite, gradient, noise, group, repeat; did you mean 'circle'?

Others: `elements[0].w: required for rect`; `elements[0].opacity: 2 is out of range (0 to 1)`; `elements[0].r: must be >= 0`; `too many keys (...)` on one track (max 3600): use maths or `along` for smooth motion; `elements[0].effects[0]...` ([[Manual/Agent/Effects and style guide#Errors and stepping down]]); layer and stacking errors: [[Manual/Agent/Layers and stacking guide#Errors and stepping down]]. An unknown key anywhere (top level, element, state) is an error, with a did-you-mean when a field is close (`elements[0].colr: unknown key`; on a circle the colour is `fill`); nothing is saved. After repeated errors the message names the next simpler route: take it (a template or recipe) rather than patching a long scene.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Scene examples shapes and text]], [[Manual/Agent/Scene examples motion and keys]], [[Manual/Agent/Scene examples groups states and layers]]: verified example ladders (six pages).
- [[Manual/Agent/Recipes and templates guide]]: templates, animated templates, recipes before a scene.
- [[Manual/Agent/Layers and stacking guide]]: draw order and named layers on every route.
- [[Manual/Agent/Camera and sound guide]]: camera, depth and parallax, beats and sound.
- [[Manual/Agent/Effects and style guide]]: effects on the frame, an element or a layer.
- [[Manual/Agent/Cutout animation guide]]: characters (recipe cutout).
- [[Manual/Agent/Storyboard and Adjust guide]]: boards, block layers, rendering a panel.
- [[Manual/Agent/Guides/Choosing the output format]]: SVG or WebP, drafts and finals.
- [[Manual/Agent/Lottie and SVG animation]]: SVG and Lottie by hand.
