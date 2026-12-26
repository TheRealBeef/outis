---
area: visuals
title: Character and board placement guide
summary: "Agent guide: the one placement convention on the cutout, attach, storyboard and video routes: ground line, at / to / gap, y, scale and real sizes, facing, z and beat z, rig frames, attach offsets, storyboard boxes and how they become clips, video clip boxes, crop and text clips; every call runs as written."
aliases: [Placement on the cutout route, Character placement, Board placement, Video clip placement, Cutout positions]
---
# Character and board placement guide

Agent guide: the one placement convention on the cutout, attach, storyboard and video routes: ground line, at / to / gap, y, scale and real sizes, facing, z and beat z, rig frames, attach offsets, storyboard boxes and how they become clips, video clip boxes, crop and text clips; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Character and board placement guide#<Section>`. The convention itself (frame, units, anchor, rotate, pivot, z, time): [[Manual/Agent/Coordinates and placement guide#The convention]] (`animate_puppets` `about=coordinates`).

## Procedure

1. Every route takes the same values: a number = px of a 1920 x 1080 frame, `"NN%"` = percent of it, position words (`left_edge`, `left`, `centre`, `right`, `right_edge`; `top_edge`, `top`, `middle`, `bottom`, `bottom_edge`), size words for w / h.
2. Cutout: place by words (`at`, `to`, `gap`, `facing`, `scale`); characters stand on their feet (anchor `bottom`), the ground line and real sizes are worked out for you ([[#at, to and gap]]).
3. Depth: `z` on a character (higher = in front in its layer) or `"ground"`; a beat's `z` changes it from the beat start ([[#Depth on the cutout]]).
4. Something on a character: `attach` with `to` and `part`; `at [dx, dy]` nudges it in px ([[#Attach points]]).
5. Storyboard: block `x`, `y`, `w`, `h` + `anchor` in the board frame ([[#Storyboard boxes]]). Video: clip `x`, `y`, `w`, `h` + `anchor` in the authoring frame ([[#Video clips]]).
6. Read `Notes:` and the stacking line: clamps (`... moved in 40 px at right to stay whole in the frame`), camera pans, real-size problems, the draw order per layer.

## Frame and ground

- Stage: 1920 x 1080 by default (`width`, `height` change it); (0, 0) top-left, +y down.
- Ground line (where feet touch; lower = nearer, in front): contract box in `about=cutout`, [[Manual/Agent/Placement details guide#Vertical placement and depth]]. The scene's: `ground` `low` 86 %, `middle` 78 % (default), `high` 68 %, or a y like any other (px, `"NN%"` of the height, `top` ... `bottom_edge`), from 30 % to 98 % of the height. `scenery: "plain"` (or none) stands the cast at 80 % (74 % in a portrait frame).
- Sky items (`cloud`, `cloud_with_rain`, `sun`, `moon`, `star`) stand on a sky line at 42 % of the height unless they get `y`, `at [x, y]`, `at` another character, or `attach`.
- Character `y`: that character's own ground line (px, `"NN%"` or y words), where its feet go; smaller = higher; `at [x, y]` sets it the same way. Moves keep it, except a beat `to [x, y]` (that y) and `to: "<id>"` (it ends beside that character, on its ground line, changing over the beat); the report notes each change. Characters take `anchor` `bottom` only (their height changes as they move).
- An auto camera may pan so the cast ends mid-frame; the result notes it, `"camera": false` keeps the frame still.
- Stand point vs report: `at` / `to` / `y` place the rig's stand point (rig x 0, under the body; a storyboard character box's bottom centre). The result's Measured `feet` is the bottom centre of the drawn outline (tail, snout and all) on screen, so it can sit 10-40 px off the `at` x on a long animal, and moves with the camera.

## at, to and gap

- `at` (where a character starts) and a beat's `to`: the x words (`left_edge` 6 %, `left` 20 %, `centre`, `right` 80 %, `right_edge` 94 %), `offscreen_left` / `offscreen_right` (outside, to walk in), `"NN%"`, a number (px), `[x, y]` or `[x, y, z]`, or a character id.
- Edge words keep the outline inside the safe margin; other words move in so the whole outline stays in the frame (a note says how far). `left` / `right` never lie further out than `left_edge` / `right_edge`: on a wide rig they can be the same spot (a walk between them is skipped, noted).
- `at: "<id>"` puts the character beside that one, behind it on its own facing side.
- A beat `to: "<id>"` stops short of the target's outline by `gap`: distance words `touch` 0, `close` 0.3 (default), `near` 0.8, `far` 1.8 body lengths of the mover; a number or `"NNpx"` = px, `"NN%"` = percent of the frame width. `to: {"id": "<id>", "part": "<part>"}` aims at a moving part.
- Beat `path [[x, y], ...]`: points in the same units (px, `"NN%"`, position words).

Pip at `left` wears a hat; the fox starts at `right` facing left and walks to Pip, stopping `near`; the pine stands on its own line at `"70%"` of the height (higher than the ground at 80 %), `small`, drawn behind because it stands further back (ground line); the sun takes the sky line:

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "camera": false, "characters": [{"id": "pine", "rig": "pine_tree", "at": "47%", "y": "70%", "scale": "small"}, {"id": "pip", "rig": "person", "at": "left"}, {"id": "hat", "rig": "top_hat", "attach": {"to": "pip"}}, {"id": "fox", "rig": "fox", "at": "right", "facing": "left"}, {"id": "sun", "rig": "sun", "at": "right_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "pip", "gap": "near"}]}
```

## Sizes

- Library items have a real size (`size_cm` in their asset data): with two or more such characters and no `scale`, they keep their real height ratio (a fox is knee-high to a person). The result notes a character that comes out tiny beside the others.
- `scale`: `tiny` 0.5, `small` 0.75, `medium` 1, `large` 1.3, `huge` 1.7, or a number 0.1-10: a multiplier on top of the fit (the same scale words as every surface).
- Fit: rig px are scaled to stage px so the biggest character fills a share of the frame height, then the cast shrinks together so heads (and jumps) stay inside the frame.
- Scales on this route: stage px (`at`, `to`, `y`, `path`, `gap` numbers, attach `at`), rig px (a rig's own drawing and joints), rig units (everything that moves in rig space: motion, pose, state and view `x` / `y`, travel: multiples of the rig's `unit`, its hip height; `"NNpx"` there means rig px).

## Depth on the cutout

- Every piece (character, prop, plant, `elements_back` / `elements_front` element) takes `layer`, `above` / `below`, `front` / `back` and `z`: a number, absolute inside its layer (higher = in front, whatever the cast order), or `"ground"` (lower feet = in front, sorted every frame).
- A beat's `z` (a number, or the third number of `to [x, y, z]`) holds from that beat's start: walk behind a tree, then pass in front. A character is one piece: z (and `"ground"`, by its feet) moves all of it.
- Without z: the ground line (who stands lower is in front, re-checked over the clip), plants and scenery included; level ones in cast order (later on top), a chased character over its chaser, attached pieces over their carrier, `behind` riders under it ([[Manual/Agent/Layers and stacking guide#Cutout planes]]). A z, layer or above / below that puts someone further back in front gets a report note naming the fix.
- Scenery follows the same line: front grass rows stand below the nearest feet (a close framing leaves out tufts that would cover the cast, noted), back grass, flowers and trees at or above the furthest.

The fox sniffs behind the pine (z 1 against the pine's z 5), then its walk sets z 9 and it leaves in front; the result's stacking line reads `fox (z 1; 9 from 1 s), pine (z 5)`:

```json animate_puppets expect=fox+(z+1;+9+from+1+s),+pine+(z+5)
{"recipe": "cutout", "scenery": "plain", "camera": false, "characters": [{"id": "pine", "rig": "pine_tree", "at": "centre", "scale": 1, "z": 5}, {"id": "fox", "rig": "fox", "at": "centre", "scale": 1, "z": 1}], "beats": [{"who": "fox", "do": "look_around", "length": 1}, {"who": "fox", "do": "walk", "to": "right", "length": 2, "z": 9}]}
```

## Facing and mirroring

- `facing`: `right` (default; every rig is drawn facing right) or `left` on a character; a beat's `facing` also takes `auto` (the way it travels) and `turn`.
- Facing left mirrors the drawing (x negated) and flips the sign of its part angles, so a pose written for facing right reads the same either way. Do not use `scale_x: -1` on a cutout character; use `facing`.

## Rig frames and motion units

- Rig coordinates: px, facing right, y down, ground at y = 0, x = 0 under the body (so a head is at a negative y).
- A part's `joint [x, y]` (rig px) is its pivot; a part turns about its joint and carries its children (parent chain).
- Angles in poses, keys and motions: degrees, + = clockwise on screen (facing right); `pose {joint: degrees from rest}`.
- Motion `root`, prop, state and view `x`, `y`: rig units (1 = hip height; `"NNpx"` = rig px), y down; L3 beat `keys[].t`: seconds from the beat's start; inside a clip, key times are a phase 0-1.
- Show a rig's parts and joints: `find_visual` `action=show` `kind=rig` `name=<rig>`; formats: `about=rig`, `about=motion`.

## Attach points

- `attach {to, part, point, at, follow, from, until}`: the rider's anchor (a character's feet, an element's `x`, `y`) sits on `point` of `part` of `to`. `point`: `top`, `joint`, `centre`, `bottom`, `back`, measured on that part's drawing; default `top` for a character, `centre` for an element on a character (`elements_back` / `elements_front`, storyboard blocks), `joint` for a scene element on another element.
- `at [dx, dy]` (or `[dx, dy, z]`: z is the rider's depth): offset from that point (+y down; px, `"NNpx"` or `"NN%"` of the frame), turned with the target when `follow` includes rotation (default `position_rotation`); dx mirrors with a cutout carrier's facing.
- Rider keys: `self` (its own part that lands on the point; default its wear or grip part), `fit` (its width / the part's width, 0.05-10, or `held`, `real`), `behind: true` (drawn under the carrier). `from` / `until`: seconds or `{"beat": n}` / `{"marker": "label"}`.
- A hat from a pack needs only `{"to": "<person>"}`; a held prop names the hand part.

A cap pushed 6 px up off Pip's head and a bag worn `behind` him:

```json animate_puppets
{"recipe": "cutout", "width": 640, "height": 360, "scenery": "plain", "characters": [{"id": "pip", "rig": "person", "at": "centre"}, {"id": "hat", "rig": "top_hat", "attach": {"to": "pip", "at": [0, -6]}}, {"id": "bag", "rig": "backpack", "attach": {"to": "pip", "behind": true}}], "beats": [{"who": "pip", "do": "wave", "length": "short"}]}
```

## Storyboard boxes

- Board frame: `width` x `height` px (default 1920 x 1080, 160-3840 a side). Block `x`, `y`, `w`, `h` and path points take the shared units; `anchor` names which point of the box x, y are (default `top_left`; a character block `bottom`, its feet); `box [x, y, w, h]` is the same; `edit` `dx`, `dy` are distances (px, `"NNpx"`, `"NN%"`; not position words). The board stores the top-left box in px.
- `rotate`: degrees, + clockwise, kept as given (720 = two turns), about the box centre; `origin` moves the pivot (anchor word, `"xy"` = the point this op's x, y name, `[x, y]`, `{anchor, dx, dy}`). Characters stand upright (turn them with `pose`).
- Rendered: a shape or picture block = that box; a text block follows the text rule: its words sit with the block's `anchor` on that point of the box (a baseline word: the first line's baseline on the box bottom), wrapped to its width, lines to the anchor's side (`style.align` is refused); an arrow or line runs through the box centre, `w` long, at the rotation; a character block stands on its box's bottom centre with `h` = its height.
- Depth: layers, then `z` inside a layer (`"ground"` = the bottom edge in px, as the scene sorts), then list order; `front` / `back` / `forward` / `backward` are list moves that z wins over; `above` / `below` against a z that says otherwise is refused. The render names blocks by id in its stacking line.
- Draft edit list (`edit_video` `storyboard=<id>`): a video-linked block keeps its box (`x`, `y`, `w`, `h` scaled to the video frame), its `rotate`, `origin` and `z`; a block covering the frame fills it.

A shape block 480 x 180 px centred on the frame's middle, turned 15 degrees clockwise:

```json manage_storyboard
{"action": "seed", "storyboard": "axes", "visual": {"scene": {"elements": [{"type": "text", "id": "title", "text": "Axes", "x": 120, "y": 120, "size": 96}]}}}
```

```json manage_storyboard
{"action": "update", "storyboard": "axes", "version": "<version>", "ops": [{"op": "add", "panel": 1, "block": {"id": "plank", "kind": "shape", "x": "centre", "y": "middle", "anchor": "centre", "w": 480, "h": 180, "rotate": 15}}, {"op": "edit", "panel": 1, "block": "title", "dx": "5%"}]}
```

## Video clips

- Authoring frame: 1920 x 1080 (portrait presets 1080 x 1920); `preset` only scales it on export (`4k30` = x2).
- Picture clips: `x`, `y` (a missing one centres that axis), `w`, `h` (one alone keeps the source aspect, also under `ken_burns`; both = that box, filled by `fit`, default `cover`), `anchor` (default `top_left`; all 12 words), `scale` / `scale_x` / `scale_y` (multipliers or `tiny` ... `huge`, negative mirrors), `rotate` (+ clockwise about the box centre; `origin` too), `opacity`. None of them: the clip fills the frame by `fit`.
- `crop {x, y, w, h}`: about the clip's own picture: a number = its px (a video's or image's source px; an animation's own frame, an inline scene's `width` x `height`), `"NN%"` = percent of it; the same at every preset. `ken_burns {from, to: {zoom, x, y}}`: x, y = the look-at point in the picture.
- Depth: tracks are the layers (later tracks over earlier ones); inside a track `z` (higher in front), then `above` / `below` a clip id, then list order; `front` / `back`; a z that contradicts them is refused. The result's `stacking (back to front)` line gives each track's order.
- Text clips: `x`, `y` = the anchor point of the words' block, `anchor`, `w` (wrap: title, lower_third plate, caption; a caption shows 2 lines and the result says when it cut more), `size`, `scale`, `rotate`, `origin` (pivot default the block centre; `baseline_left` = the first line's baseline), `z`; `align` / `valign` are refused (the anchor's side aligns the lines). Style defaults: title (`centre`, `28%`, anchor `centre`), lower_third (`6%`, `76%`, `top_left`), caption (`centre`, `86%`, `centre`).
- Times: seconds or `{"beat": n}` / `{"marker": "label"}` on `start`, chapters `t` and the spec `duration`; a clip `duration` given as a reference is where the clip ends; `volume_keys` t count from the clip start; `in`, `out` and fades are lengths in seconds.

A picture in picture: the right half of the source, 30 % of the frame wide, top-left at 65 % across and 5 % down:

```json edit_video
{"action": "validate", "spec": {"title": "Placement", "tracks": [{"kind": "text", "clips": [{"text": "Main", "style": "title", "duration": 3}]}, {"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"width": 640, "height": 360, "background": "#5e81ac", "elements": [{"type": "circle", "x": 480, "y": 180, "r": 80, "anchor": "centre", "fill": "#ebcb8b"}]}}, "duration": 3, "x": "65%", "y": "5%", "w": "30%", "crop": {"x": "50%", "y": 0, "w": "50%", "h": "100%"}}]}]}}
```

## Common mistakes

- `y` as height above the ground: it is the line the feet stand on (y down); smaller = higher.
- `gap: 50` thinking body lengths: a number is px; words are body lengths.
- `ground: 0.7` for 70 %: a number is px; write `"70%"`.
- `scale_x: -1` or a negative `scale` on a character: use `facing`.
- Motion or state `x`, `y` in px: they are rig units (hip heights); write `"40px"` for drawing px.
- Video `x: 0.5` for the middle: a number is px; write `"50%"` or `"centre"` (and say `"anchor": "centre"` to centre the clip).

## Related

- [[Manual/Agent/Coordinates and placement guide]]: the convention, rotation, pivots, groups, depth, camera, time.
- [[Manual/Agent/Cutout animation guide]], [[Manual/Agent/IK and physics guide#L3 attach]], [[Manual/Agent/Storyboard blocks and ops guide]], [[Manual/Agent/Guides/Editing videos]].
