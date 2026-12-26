---
area: visuals
title: IK and physics guide
summary: "Agent guide: physics touches (jump arcs with squash and stretch, landings with dust, bounces, settle / overshoot), look-at, attaching things to a part (riders, held props, jumping on and off), two-bone and chain IK, foot planting, on cutout beats and any scene element, level by level; every call runs as written."
aliases: [Physics guide, IK guide, Jump and land guide, Attach guide]
---
# IK and physics guide

Agent guide: physics touches (jump arcs with squash and stretch, landings with dust, bounces, settle / overshoot), look-at, attaching things to a part (riders, held props, jumping on and off), two-bone and chain IK, foot planting, on cutout beats and any scene element, level by level; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/IK and physics guide#<Section>`. Field lists: `animate_puppets` `about=physics`, `about=attach`. Joints and pivots in scenes: `about=scene` (engine guide).

## Procedure

1. Cutout characters: put `jump` / `land` on beats by name (L1, [[#L1 jumps on cutout beats]]). Feet are planted for you on every walk / run / gallop / hop (no sliding); you never set IK on a cutout.
2. Scene elements (shapes, groups, pictures): add `jump`, `land`, `bounce`, `settle` or `look_at` to the element by name (L1, [[#L1 touches on scene elements]]). They turn into ordinary keys, so they mix with your own `animate`.
3. Only if the name is not enough: L2 numbers (`height`, `air`, `hang`, `squash`, `dust`, `times`, `decay`, `amount`), then L3 times and targets (`at`, `to`).
4. One thing riding on, held by or stuck to another (a fox on a boat, a phone in a hand, a hat on a head): `attach` ([[#L3 attach]]).
5. Limbs you drew yourself as nested joint groups: `ik` puts the end of a chain on a target, `plant` holds a foot still while it is down ([[#L3 IK on joint chains]], [[#L3 foot planting]]).
6. Read the result line `Scene touches level Lx` and its notes (caps, clamps, landings it found).

Feet = the bottom centre of an element's box; squash and stretch happen about the feet (`origin: "bottom"`, `scale_x` / `scale_y`) and keep the area.

## L1 jumps on cutout beats

`jump`: `true` | `hop` 0.15 | `small` 0.3 | `jump` 0.5 | `big` 0.8 | `leap` 1.2 (rise x the character's height) at the start of the beat (crouch, gravity arc with hang, stretch in the air, squash and dust on landing). `land: true` adds squash + dust where the beat ends on the ground (after a fall or a pounce).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "pip", "rig": "person", "at": "left", "scale": "small"}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left"}], "beats": [{"who": "pip", "do": "idle", "jump": "big"}, {"who": "dog", "do": "idle", "jump": "hop", "start": "with_previous", "wait": "short"}, {"who": "dog", "do": "run", "to": "centre", "jump": "leap", "land": true}]}
```

![[Manual/Attachments/Agent/IK and physics guide/cutout-jumps.webp]]
*Pip in the air on the big jump; the dog hops, then leaps in a run to the centre and lands.*

A jump too high for the frame is capped with a note (`give the character scale small (or a taller frame)`); that is why the jumper here is `scale: small`. With a camera close on the jumper, the camera eases out round the jump (its framing's own zoom only, never a zoom you give; to 0.55x at most, `camera: eases out ...` in the notes) and stays on the ground line; for a jump still higher it then rises with it (noted). The camera never lowers a jump: with a camera `y` you fix, the head may pass the frame top and `Report notes` names that key.

Arm and body swing scale with jump height (`params {"amp": n}` sets it); dust takes the ground colour, sized by the drop.

## L1 reach, point and give

`do: "reach" | "point" | "give"`, `to`: `{"id", "part", "point"?}` (no point: the nearest outline), a character id or `[x, y]`. Per frame: arm (two-bone; `hand: near | far | both`, unset: far if near hides the face), chest bend, crouch with feet planted, head look; a quadruped or bird uses its muzzle or beak. Cycles, grip, throws, verbs: [[Manual/Agent/Guides/Making actions]]. `give` needs `what` (a prop in the giver's hand), passed to the target's hand at the beat's end; give and take meet at arm's reach. Out of reach = error with distance, reach and fix; walk first with `gap: "reach"`.

```json animate_puppets
{"recipe": "cutout", "characters": [{"id": "kid", "rig": "person", "at": "left"}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left"}], "beats": [{"who": "kid", "do": "walk", "to": "dog", "gap": "reach"}, {"who": "kid", "do": "reach", "to": {"id": "dog", "part": "head"}, "then": "pat", "length": 2.5}]}
```

Short at the body's limits = NOT MET with the gap in px.

## L1 touches on scene elements

L1 names on any element:
- `jump`: as on beats; `land: true`: squash + dust wherever its `y` keys come down and stop.
- `bounce: true`: hops in place, each half as high; `settle: true` (alias `overshoot`): springs past each key and settles.
- `look_at: "<id>"`: turns the element toward another (rotate; on a face the pupils follow).

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "circle", "id": "ball", "x": 160, "y": 380, "r": 60, "fill": "#e8862f", "bounce": true, "anchor": "centre"}, {"type": "rect", "id": "crate", "x": 420, "y": 330, "w": 110, "h": 110, "radius": 10, "fill": "#88c0d0", "jump": "big"}, {"type": "rect", "id": "card", "x": 640, "y": 200, "w": 240, "h": 140, "radius": 14, "fill": "#a3be8c", "animate": {"x": [[0, 960], [0.8, 680]]}, "settle": true}]}}
```

![[Manual/Attachments/Agent/IK and physics guide/element-touches.webp]]
*The ball bounces, the crate jumps big, the card slides in and settles.*

## L2 and L3 numbers, times and targets

L2 numbers (`jump {height px, air s, hang 0-0.9, squash 0-0.6, stretch, dust true | false | count, anticipate}`, `bounce {floor y, times, decay, height, dx}`, `settle {amount 0-1, seconds}`) and L3 times / targets (`jump {at s, to [x, y] | "<id>" | dx, dy}`, a list = several jumps, each after the last landing; `land {at: [s, ...]}`):

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 5, "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "rect", "id": "rock", "x": 560, "y": 340, "w": 220, "h": 100, "radius": 30, "fill": "#4c566a"}, {"type": "rect", "id": "blob", "x": 120, "y": 360, "w": 80, "h": 80, "radius": 30, "fill": "#ebcb8b", "jump": [{"at": 0.5, "to": "rock", "height": 220, "hang": 0.3, "squash": 0.4}, {"at": 2.4, "dx": 170, "dy": 100, "height": 120, "dust": 8}]}]}}
```

![[Manual/Attachments/Agent/IK and physics guide/jump-onto.webp]]
*The blob jumps onto the rock (squash, hang), then hops off to the right and lands.*

`look_at` with a moving target: the eye-stalk keeps pointing at the fly (`rest` = the angle the drawing points at rotate 0; `limit [min, max]` clamps the turn).

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "elements": [{"type": "rect", "id": "stalk", "x": 480, "y": 400, "w": 160, "h": 16, "radius": 8, "fill": "#a3be8c", "origin": "left", "look_at": {"target": "fly", "rest": 0, "limit": [-170, -10]}}, {"type": "circle", "id": "fly", "x": 200, "y": 120, "r": 12, "fill": "#bf616a", "animate": {"x": [[0, 160], [2, 800], [4, 300]], "y": [[0, 140], [1, 60], [2, 200], [3, 90], [4, 160]]}, "anchor": "centre"}]}}
```

## L3 attach

`attach` connects a character, prop or scene element to another one's part, so it moves (and turns) with it: a fox on a boat's deck, a phone in a hand, a lid on a box. One spec everywhere:
- L1: `"attach": {"to": "<id>", "part": "<part>"}` on the character (a plain `"attach": "<id>"` = its top). The rider's feet (its ground point) sit on the part.
- L2: `point` `top` (default for a character: stands on the part's top line) | `joint` (the part's pivot: a held thing) | `centre` (default for an element) | `bottom` | `back` (the part's back edge at mid height); `at [dx, dy]` scene px from that point; `follow` `position` (default on a hand: stays upright) | `position_rotation` (default) | `position_rotation_scale` (`all`).
- L3: `from` / `until` seconds, or a list of events (on, off, on again). After `until` it keeps its world place; a living character let go eases back upright (objects keep their tilt). Chains go 8 deep (a cup on a tray in a hand on a rider on a boat).
- Beats: `to {"id": "<character>", "part": "<part>"}` aims any motion at a moving part; `attach: true` connects at the beat's end, `detach: true` lets go at its start: a jump onto or off anything.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "boat", "rig": "outis_boat", "at": "centre"}, {"id": "fox", "rig": "fox", "attach": {"to": "boat", "part": "deck"}, "scale": "small"}], "beats": [{"who": "boat", "do": "sail", "to": "right"}]}
```

Held, then dropped at 1.5 s (L3 `until`); the phone keeps its place when let go:

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left"}, {"id": "phone", "rig": "mobile_phone", "attach": {"to": "ann", "part": "hand_r", "point": "joint", "at": [6, 0], "follow": "position_rotation", "until": 1.5}}], "beats": [{"who": "ann", "do": "walk", "to": "right"}]}
```

Jump onto a sailing boat, ride it, jump off:

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "boat", "rig": "outis_boat", "at": "left"}, {"id": "fox", "rig": "fox", "at": "left_edge", "scale": "small"}], "beats": [{"who": "boat", "do": "sail", "to": "right", "length": "long"}, {"who": "fox", "do": "jump", "to": {"id": "boat", "part": "deck"}, "attach": true, "start": "with_previous"}, {"who": "fox", "do": "jump", "to": "right_edge", "detach": true}]}
```

Scene elements: `"attach": {"to": "<element id>", "point": "centre"}` instead of x, y (point top / centre / bottom of a circle, rect, image or text box; `joint` = its x, y); the element rides along. Part names: `show_rig name=<item>` (the error lists them too).

## L3 IK on joint chains

Draw the limb as nested joint groups (group `x`, `y` = the joint in its parent's coordinates, `origin: "xy"`, the bone drawn from (0, 0)); the chain lists the group ids from the root to the end. Scene key `ik [{chain, target: "<id>" | [x, y] | [[t, x, y], ...], bend: 1 | -1}]` turns the joints so the end sits on the target (two joints exact, longer chains FABRIK); out of reach, the chain points straight at it. `bend` picks the elbow side. List the target before the arm so the hand draws over it.

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 4, "ik": [{"chain": ["shoulder", "elbow", "hand"], "target": "apple", "bend": -1}], "elements": [{"type": "circle", "id": "apple", "x": 320, "y": 180, "r": 22, "fill": "#bf616a", "animate": {"x": [[0, 320], [2, 700], [4, 340]], "y": [[0, 180], [2, 230], [4, 170]]}, "anchor": "centre"}, {"type": "rect", "x": 400, "y": 380, "w": 160, "h": 160, "radius": 16, "fill": "#4c566a"}, {"type": "group", "id": "shoulder", "x": 480, "y": 380, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": 0, "y2": -150, "stroke": "#d8dee9", "stroke_width": 22}, {"type": "group", "id": "elbow", "x": 0, "y": -150, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 16, "fill": "#e5e9f0", "anchor": "centre"}, {"type": "line", "x": 0, "y": 0, "x2": 0, "y2": -130, "stroke": "#d8dee9", "stroke_width": 16}, {"type": "group", "id": "hand", "x": 0, "y": -130, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 12, "fill": "#ebcb8b", "anchor": "centre"}]}]}]}]}}
```

![[Manual/Attachments/Agent/IK and physics guide/ik-arm.webp]]
*The hand stays on the moving apple; the elbow bends one way throughout.*

Errors name the fix: a chain out of order (`... is not nested inside ...`) or an unknown target (the error lists the ids).

## L3 foot planting

`plant [{chain, contacts: [[t0, t1], ...] | "auto", ground: y}]` keeps the chain's end still while it is down, so a leg on a moving body does not slide. `"auto"` finds the contacts from the ground line. Here the body glides 50 px and the foot stays put for the first 1.6 s, then steps back under the hip. Keep the move within the leg's reach (a straight leg cannot hold the foot any further):

```json draw_custom
{"scene": {"width": 960, "height": 540, "background": "#1f2430", "duration": 2, "plant": [{"chain": ["thigh", "shin", "toe"], "contacts": [[0, 1.6]], "ground": 440}], "elements": [{"type": "rect", "x": 0, "y": 440, "w": 960, "h": 100, "fill": "#3b4252"}, {"type": "group", "id": "body", "x": 400, "y": 320, "animate": {"x": [[0, 400], [2, 450, "linear"]]}, "children": [{"type": "rect", "x": -70, "y": -50, "w": 140, "h": 60, "radius": 24, "fill": "#e8862f"}, {"type": "group", "id": "thigh", "x": 30, "y": 0, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": 24, "y2": 52, "stroke": "#c96b1d", "stroke_width": 14}, {"type": "group", "id": "shin", "x": 24, "y": 52, "origin": "xy", "children": [{"type": "line", "x": 0, "y": 0, "x2": -24, "y2": 68, "stroke": "#c96b1d", "stroke_width": 12}, {"type": "group", "id": "toe", "x": -24, "y": 68, "origin": "xy", "children": [{"type": "circle", "x": 0, "y": 0, "r": 9, "fill": "#5e3a1a", "anchor": "centre"}]}]}]}]}]}}
```

![[Manual/Attachments/Agent/IK and physics guide/foot-plant.webp]]
*Close up, start and end of the contact: the body has moved right, the planted toe has not.*

Cutout rigs do this by themselves from each clip's `contacts` (a saved motion should list them: [[Manual/Agent/Building rigs and motions guide#L4 write a motion clip]]).

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| a jump, landing, bounce, settle, turn-to | L1 | `jump`, `land`, `bounce`, `settle`, `look_at` |
| higher, longer hang, more squash or dust | L2 | `jump {height, air, hang, squash, dust}` |
| a jump at a time or onto something | L3 | `jump {at, to}`, a list of jumps |
| riding, holding, sticking to a part | L1-L3 | `attach` (+ `point`, `at`, `follow`, `from`, `until`) |
| a drawn limb reaching a target | L3 | scene `ik` |
| a drawn foot that must not slide | L3 | scene `plant` |

## Errors and stepping down

Real messages, with the fix in them:

```json draw_custom error
{"scene": {"width": 640, "height": 360, "elements": [{"type": "rect", "id": "a", "x": 10, "y": 10, "w": 20, "h": 20, "jump": {"to": "nowhere"}}]}}
```

> Invalid scene: elements[0].jump.to: no element with id 'nowhere'; ids: a

```json animate_puppets error
{"recipe": "cutout", "characters": [{"id": "boat", "rig": "outis_boat"}, {"id": "fox", "rig": "fox", "attach": {"to": "ship", "part": "deck"}}], "beats": [{"who": "boat", "do": "sail"}]}
```

> characters[1].attach.to: what to attach to: one of boat

- `characters[1].attach.point: one of top, joint, centre, bottom, back`; `characters[1].attach.part: boat has parts body, hull, deck, prop, wave` (pick one listed).
- `ik[0].chain[1]: 'a' is not inside 'b'; a chain is nested joint groups, each inside the previous` (list from the root).
- An unknown jump word on a cutout beat is refused (`beats[0].jump: unknown jump 'huge'; one of hop, small, jump, big, leap, true, or {...}`).
- Step down from L3 keys to L1 names when the timing does not matter.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Cutout animation guide]]: beats and levels.
- [[Manual/Agent/Rigs and motion guide]], [[Manual/Agent/Building rigs and motions guide]]: clips, `contacts`, own rigs.
- [[Manual/Agent/Guides/Using library assets]]: props to attach, part names.
- [[Manual/Agent/Faces and lip sync guide]]: a face attached to an element.
- [[Manual/Agent/Camera and sound guide]]: follow cameras for riders.
- [[Manual/Agent/Rigs examples physics and IK]], [[Manual/Agent/Rigs examples attach and layers]]: verified ladders to copy.
