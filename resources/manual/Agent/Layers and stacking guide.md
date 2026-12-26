---
area: visuals
title: Layers and stacking guide
summary: "Agent guide: draw order and named layers on every route: z as the absolute depth inside a layer, z ground, the stacking readout, list order, layer, above, below, front and back, declared layers with depth, opacity, blend, blur, effects and hidden, order inside a group, cutout planes (characters, scenery pieces, beats), storyboard block layers and video tracks, level by level; every call runs as written."
aliases: [Layers guide, Stacking guide, Draw order guide, Named layers guide, Z order guide]
---
# Layers and stacking guide

Agent guide: draw order and named layers on every route: z as the absolute depth inside a layer, z ground, the stacking readout, list order, layer, above, below, front and back, declared layers with depth, opacity, blend, blur, effects and hidden, order inside a group, cutout planes (characters, scenery pieces, beats), storyboard block layers and video tracks, level by level; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Layers and stacking guide#<Section>`. Field lists: `draw_custom` `about=layers` (scenes), `about=cutout_layers` (cutout).

## Procedure

**How draw order is decided: 1. layer; 2. `z` (higher = in front); 3. `above` / `below`; 4. list order: later in the list draws on top. List order is only the tie-breaker: give every item that may overlap another in the same layer its own `z`.**

One rule on every route: built-in layers `background`, `midground`, `foreground`, `top` work without declaring them; anything without a layer is in `midground`; layers draw back to front; inside a layer `z` is the absolute depth (higher = in front, whatever the list order; `"ground"` = by the bottom edge), then `above` / `below`, then list order.

1. Depth inside a layer: number the overlapping things with `z` (1, 2, 3 back to front) and read the result's `stacking (back to front)` line ([[#z: depth inside a layer]]).
2. L1: name the layer (`"layer": "top"` for a title over everything, `"background"` for a backdrop) or say who it sits next to (`"above": "<id>"`, `"below": "<id>"`, `"front": true`, `"back": true`). A fixed z that contradicts them is refused, naming both (no z counts as 0).
3. L2: declare your own layers in order with numbers: `layers [{name, depth, opacity, blend, blur}]`.
4. L3: per-layer `effects`, `hidden` layers, restacking during a cutout (a beat's `layer` / `above` / `z`), order inside a group.
5. L4: the plan lives elsewhere: a storyboard's block layers and z, or video tracks as layers (z orders clips inside a track).

## z: depth inside a layer

`z` on any element, cutout piece, storyboard block or video clip: a number, absolute inside its layer, so the list order stops mattering; equal z falls back to `above` / `below`, then list order. `z: "ground"` sorts by the bottom edge every frame (lower on screen = in front; the readout says `(z ground)`). Group children compare z inside their group. `depth` is camera parallax, not order: a higher z on another depth is still in front, and a z that moves (keys, maths, `"ground"`) among elements at different depths in one layer is refused (give them one depth, or a layer each). Animated z (`step` keys) passes in front at a time. The tree (z 1) is listed last but drawn behind the fox (z 2):

```json draw_custom expect=tree+(z+1),+fox+(z+2)
{"scene": {"width": 640, "height": 360, "background": "#cfe8f5", "elements": [{"type": "rect", "id": "fox", "x": 220, "y": 220, "w": 200, "h": 60, "r": 30, "fill": "#e07a1f", "z": 2}, {"type": "rect", "id": "tree", "x": 290, "y": 80, "w": 60, "h": 200, "fill": "#3f7d20", "z": 1}]}}
```

Ties: two items that overlap in one layer with the same z (or none) and no `above` / `below` between them are put in order by the list, and the result says so: `fox and tree overlap in midground with no z on either; list order put tree in front. Give them different z values.` (scene, cutout cast, storyboard read `same_z_overlaps`, edit_video clips in a track).

`z: "ground"` in plain words: whoever stands lower on the screen (feet nearer the bottom) is in front; the bottom is what is drawn (a picture's transparent margin, a hidden part, a gradient or noise fill do not count); it is re-checked every frame, so a character walking down past a tree moves in front of it. Use it for characters and props standing on a floor, seen from a slight top-down view (cutout characters do this by default, by their ground line; the SVG stays vector). Before: the fox's feet (y 150) are above the tree's foot (y 280), so the tree covers it; after 2 s its feet are at y 320, lower than the tree's, and it is in front:

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#cfe8f5", "duration": 2, "elements": [{"type": "rect", "id": "tree", "x": 290, "y": 80, "w": 60, "h": 200, "fill": "#3f7d20", "z": "ground"}, {"type": "rect", "id": "fox", "x": 220, "y": 90, "w": 200, "h": 60, "r": 30, "fill": "#e07a1f", "z": "ground", "animate": {"y": [[0, 90], [2, 260]]}}]}}
```

## L1 names and neighbours in a scene

On a top-level element: `layer: "<name>"`, or one of `above: "<id>"` / `below: "<id>"` (right over / under that element; it joins that element's layer) / `front: true` / `back: true` (top / bottom of its layer). The title stays on top wherever it is listed; the red ball sits under the ground (`back`); the sun is drawn right above the cloud:

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#9fd3f0", "elements": [{"type": "text", "text": "Layers", "x": 30, "y": 50, "size": 32, "colour": "#1b2a38", "layer": "top", "anchor": "baseline_left"}, {"type": "circle", "id": "cloud", "x": 430, "y": 120, "r": 50, "fill": "#ffffff", "anchor": "centre"}, {"type": "circle", "id": "sun", "x": 470, "y": 110, "r": 40, "fill": "#f2c14e", "above": "cloud", "anchor": "centre"}, {"type": "rect", "id": "ground", "x": 0, "y": 230, "w": 640, "h": 130, "fill": "#6fa46a"}, {"type": "circle", "x": 120, "y": 250, "r": 30, "fill": "#d9534f", "back": true, "anchor": "centre"}]}}
```

## L2 declared layers and their numbers

`layers [{name, depth, opacity, blend, blur, effects, hidden, locked, elements}]` sets the order back to front (up to 24; names up to 40 characters). A built-in may be listed to move it. Undeclared built-ins keep their place: `background` at the back, each other one just under the next built-in present, else on top (so declaring `top` alone keeps it on top). `elements` nested in a layer = `layer: <name>` on each. `opacity` 0-1, `blend` (normal, add, screen, multiply, soft_light), `blur` px act on the whole layer; `depth` is parallax under a camera ([[Manual/Agent/Camera and sound guide#Depth and parallax]]).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#9fd3f0", "layers": [{"name": "sky"}, {"name": "mist", "opacity": 0.5, "blur": 6}], "elements": [{"type": "circle", "x": 470, "y": 110, "r": 40, "fill": "#f2c14e", "layer": "sky", "anchor": "centre"}, {"type": "rect", "x": 0, "y": 230, "w": 640, "h": 130, "fill": "#6fa46a"}, {"type": "rect", "x": 0, "y": 200, "w": 640, "h": 60, "fill": "#ffffff", "layer": "mist"}]}}
```

## L3 effects, hidden layers and groups

- `effects` (alias `fx`) on a layer run on that layer's picture ([[Manual/Agent/Effects and style guide]]); a draft with layer effects is a quick WebP.
- `hidden: true` leaves the layer out; the result notes `hidden layer(s) guides not drawn (1 element(s))`. `locked` is the storyboard's lock and changes nothing in a render; the result notes `locked layer(s) guides: locked is an editor lock ...`.
- Inside a group: a child takes `above` / `below` (a sibling's id), `front` or `back`; a child's `layer` is refused, since a group draws as one piece (put `layer` on the top-level group).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#1f2430", "layers": [{"name": "titles", "effects": ["glow"]}, {"name": "guides", "hidden": true}], "elements": [{"type": "text", "text": "Level up", "x": 320, "y": 120, "size": 56, "anchor": "baseline", "colour": "#ebcb8b", "layer": "titles"}, {"type": "rect", "x": 0, "y": 300, "w": 640, "h": 60, "fill": "#ff0000", "layer": "guides"}, {"type": "group", "x": 320, "y": 240, "children": [{"type": "circle", "id": "a", "x": 0, "y": 0, "r": 40, "fill": "#d9534f", "anchor": "centre"}, {"type": "circle", "x": 30, "y": 0, "r": 40, "fill": "#5e81ac", "below": "a", "anchor": "centre"}]}]}}
```

## Cutout planes

The cutout recipe takes the same keys on every piece: a character, prop or plant takes `layer`, `above` / `below` (a character, scenery piece or element id) or `front` / `back`; top-level `layers` declares more planes (with `depth`, `opacity`, `blur`, `blend`, `effects`, `hidden`; no `elements` list there: put `layer` on the pieces). Captions sit in `top`. `scenery.layer` is one name for all of it or `{backdrop | trees | back_grass | flowers | front_grass | front_grass_2 | front_grass_3: name}` (default: front grass in foreground, the plants ordered with the cast by ground line; a piece named here, or by above / below, is placed whole; piece names work as ids for above / below); `scenery.front_rows` (1-3) adds rows of front grass below the cast's nearest feet, each lower and nearer. Without z the cast is ordered by its ground line (lower on screen = in front: [[Manual/Agent/Placement details guide#Vertical placement and depth]]); plants (in the cast or scenery) are ordered by it too; pairs set by `above` / `below` or `attach` get no tie note. `elements_back` / `elements_front` take the keys too; attached pieces follow what carries them. A beat's `layer` / `above` / `below` / `front` / `back` restacks its character from that beat's start (`layer: "add"` on a motion stays an additive blend). Props and plants on a plane of their own (oaks on `far`) are scenery: they keep their real size against the cast but never shrink it.

Four planes: the meadow backdrop; three oaks and the back grass on a far plane (parallax `depth` 1); the fox, Pip and two grass tufts in midground (the fox under Pip, the tufts over the fox where they overlap); two rows of front grass in foreground. Pip faces the fox that walks up to him and waves:

```json animate_puppets
{"recipe": "cutout", "layers": [{"name": "far", "depth": 1}], "scenery": {"preset": "meadow", "grass": "lots", "front_rows": 2, "layer": {"backdrop": "background", "back_grass": "far", "front_grass": "foreground", "front_grass_2": "foreground"}}, "characters": [{"id": "oak1", "rig": "deciduous_tree", "at": "left_edge", "layer": "far"}, {"id": "oak2", "rig": "deciduous_tree", "at": "centre", "layer": "far"}, {"id": "oak3", "rig": "deciduous_tree", "at": "right_edge", "layer": "far"}, {"id": "pip", "rig": "person", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left", "below": "pip"}, {"id": "tuft1", "rig": "grass", "at": "left", "above": "fox"}, {"id": "tuft2", "rig": "grass", "at": "centre", "above": "fox"}], "beats": [{"who": "fox", "do": "walk", "to": "pip", "gap": "close"}, {"who": "pip", "do": "wave", "length": "long"}]}
```

Without any of these keys a cutout keeps its own order (cast order, attached pieces over their carrier).

## Storyboard and video

A storyboard block takes `layer` (or `above` / `below` a block id); the board's `layer` op adds or changes a layer (`to` 1 = the back, `hidden`, `locked` so the user cannot pick its blocks, `opacity` / `blend` as on a scene layer, `rename`, `remove` sends its blocks to midground; built-ins stay). Rendering a panel skips hidden-layer blocks and draws a layer with a look as one group. More: [[Manual/Agent/Storyboard blocks and ops guide#L3 layers]].

```json manage_storyboard
{"action": "seed", "visual": {"scene": {"width": 640, "height": 360, "elements": [{"type": "rect", "id": "ground", "x": 0, "y": 280, "w": 640, "h": 80, "fill": "#6fa46a"}, {"type": "text", "id": "title", "text": "Hello", "x": 40, "y": 60, "size": 40}]}}}
```

```json manage_storyboard
{"action": "update", "version": "<version>", "ops": [{"op": "layer", "name": "guides", "hidden": true}, {"op": "layer", "name": "top", "opacity": 0.8, "blend": "screen"}, {"op": "edit", "panel": 1, "block": "title", "layer": "top"}]}
```

In edit_video the tracks are the layers: a later visual track draws over an earlier one (restack by moving a track in `tracks`); track `hidden: true` leaves its picture out (its sound still plays), `locked: true` stops edits in the timeline window. Inside a track clips that overlap order by `z` (higher in front), then `above` / `below` a clip id, then list order; `front` / `back` work too, a contradicting z is refused, and the result's `stacking (back to front)` line gives each track's order. Title blocks with `transparent: true` sit on a later track over the footage ([[Manual/Agent/Guides/Title cards and blocks]]).

```json edit_video
{"action": "validate", "spec": {"title": "Layers", "tracks": [{"kind": "text", "name": "guides", "hidden": true, "locked": true, "clips": [{"text": "Keep clear", "style": "caption", "duration": 3}]}, {"kind": "text", "clips": [{"text": "On top", "style": "title", "duration": 3}]}]}}
```

## When to escalate

- List order to L1: something must stay on top or behind whatever is added later, or sit right next to one element.
- L1 to L2: a whole plane needs its own opacity, blur, blend or parallax.
- L2 to L3: a plane needs its own effect, a draft guide layer, or the order changes during a cutout.
- Order that changes many times over a clip: animate `z` with `step` on siblings rather than many layers.

## Errors and stepping down

Errors name the element path and list the valid layer names or ids.

```json draw_custom error
{"scene": {"width": 320, "height": 180, "layers": [{"name": "sky"}], "elements": [{"type": "circle", "x": 160, "y": 90, "r": 30, "layer": "skyy"}]}}
```

> elements[0].layer: no layer 'skyy'; layers: background, sky, midground, foreground, top; did you mean 'sky'? (declare new ones in layers)

```json draw_custom error
{"scene": {"width": 320, "height": 180, "elements": [{"type": "group", "children": [{"type": "circle", "x": 0, "y": 0, "r": 40, "layer": "top"}]}]}}
```

> elements[0].children[0].layer: layer works on top-level elements only (a group draws as one piece); put layer on the top-level group (at elements[0]), or order children with above / below (a sibling's id), front or back

Others: `elements[0].above: no top-level element has id 'b'; ids: a` (give the target an `id`); `elements[0]: above / below go round in a loop (a -> b); anchor one of them with front, back or plain list order`; `elements[0]: one of above, below, front, back (got front, back)`; `elements[1]: above 'a' is in layer 'top' but this says layer 'sky'; drop one of them`; `layers[0].opacityy: not a layer key; keys: name, depth, elements, effects, fx, opacity, blend, blur, hidden, locked`; `layers: 30 layers; at most 24`. When stacking keeps failing, drop the keys and use list order.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Scenes and layers guide]]: elements, keys and paths.
- [[Manual/Agent/Camera and sound guide]]: depth on layers, parallax.
- [[Manual/Agent/Effects and style guide]]: effects on a layer.
- [[Manual/Agent/Cutout animation guide]]: the cutout recipe.
- [[Manual/Agent/Storyboard blocks and ops guide]]: board layers and ops.
- [[Manual/Agent/Guides/Editing videos]]: tracks, hidden and locked.
- [[Manual/Agent/Rigs examples attach and layers]]: verified cutout planes and scene draw order ladders.
