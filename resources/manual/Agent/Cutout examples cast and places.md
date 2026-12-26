---
area: visuals
title: Cutout examples cast and places
summary: "Verified animate_puppets recipe cutout examples, one feature per section, each a ladder L1 names -> L2 numbers -> L3 shape over time: a chase, places and exits, the cast (rigs, sizes, facing), props and vehicles, scenery and the ground line, entrances."
aliases: [Cutout cast examples, Cutout places examples, Chase examples]
---
# Cutout examples cast and places

Verified animate_puppets recipe cutout examples, one feature per section, each a ladder L1 names -> L2 numbers -> L3 shape over time: a chase, places and exits, the cast (rigs, sizes, facing), props and vehicles, scenery and the ground line, entrances.

Each block is a whole `animate_puppets` call: copy it, change the names. Every call was rendered through the real tool and its frames looked at; a test runs them all. Each rung raises one part of the call, the rest stays L1 (escalate the part, not the call). `Shows:` says what it renders, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Cutout examples cast and places#<Section>`. More: [[Manual/Agent/Cutout examples beats and timing]], [[Manual/Agent/Faces examples characters]], [[Manual/Agent/Camera and sound examples framing and moves]]. The rules: [[Manual/Agent/Cutout animation guide]] (`about=guide_cutout`), the contract box `about=cutout`.

## A chase

Request: "a fox chases a rabbit across a meadow and pounces".

**L1** Shows: the fox looks round, gallops after the rabbit (it flees), then pounces and lands nose to nose; the camera follows both.
Gotcha: `to` a character id is a chase that aims where the target will be; `flee: true` belongs on the chaser's beat, not on the rabbit.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}, {"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch"}]}
```

**L2** Shows: the same chase with numbers: a gap of 120 px, the fox at 1.3x pace with a longer stride, the rabbit bolting off screen when the pounce lands.
Gotcha: stride and bounce go inside `params`, never on the beat; `react` (flinch | flee | none) only acts on a pounce that lands (`gap: "touch"`); a chaser already a gap away is skipped (noted), so start them far enough apart (a fox is big).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "gallop", "to": "rabbit", "gap": 120, "speed": 1.3, "params": {"stride": 1.2}}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch", "react": "flee"}]}
```

**L3** Shows: the fox stalks in low along a curved path (eased), freezes with a keyed crouch, then pounces.
Gotcha: `path` replaces `to` (never both); `stalk` is a layer that plays in place, so a sneaking walk is `walk` + `speed: "slow"` or a path.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "rabbit", "do": "graze", "length": "very_long"}, {"who": "fox", "do": "walk", "speed": "slow", "start": "with_previous", "path": [["left", "78%"], ["32%", "82%"], ["45%", "78%"]], "speed_curve": "ease_out"}, {"who": "fox", "do": "pose", "length": 0.8, "keys": [{"t": 0, "pose": {"head": 5}}, {"t": 0.5, "pose": {"head": 15, "tail_1": -20}, "root": {"y": 0.1}}]}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch"}]}
```

## Places and exits

Request: "a man walks in from the left, stops in the middle, then walks off to the right".

**L1** Shows: he walks in from off screen, stops at the centre, then leaves by the right edge.
Gotcha: a `to` is never walked past; travel WITHOUT `to` keeps going (2 cycles) and may leave the frame (noted), so name the exit `offscreen_right`.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "sam", "rig": "office_worker", "at": "offscreen_left"}], "beats": [{"who": "sam", "do": "walk", "to": "centre"}, {"who": "sam", "do": "look_around"}, {"who": "sam", "do": "walk", "to": "offscreen_right"}]}
```

**L2** Shows: he stops at x 700 px, then walks to 85 % of the width, a little faster.
Gotcha: a number is px of the 1920 x 1080 frame, `"85%"` is percent of the width; `speed` 1.4 is a multiplier, not px per second.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "sam", "rig": "office_worker", "at": "offscreen_left"}], "beats": [{"who": "sam", "do": "walk", "to": 700}, {"who": "sam", "do": "look_around", "length": 0.8}, {"who": "sam", "do": "walk", "to": "85%", "speed": 1.4}]}
```

**L3** Shows: he crosses the park on a curve that dips toward the camera (lower on screen = nearer, drawn in front of the scenery) and back.
Gotcha: path points are `[x, y]` with y the feet (ground line); a y lower on screen brings him forward, so keep it near the ground line or he floats into the grass.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "sam", "rig": "office_worker", "at": "left"}], "beats": [{"who": "sam", "do": "walk", "path": [["left", "78%"], ["centre", "88%"], ["right", "78%"]], "speed_curve": "ease_in_out"}]}
```

## Cast, sizes and facing

Request: "a grandmother, a child and a small dog in a park; the grandmother waves".

**L1** Shows: three library rigs at their real height ratio, the child and the dog facing the grandmother.
Gotcha: every rig is drawn facing right; give `facing: "left"` on the ones on the right; a standing character faces the one whose beat goes `to` it by itself.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "gran", "rig": "older_person", "at": "left"}, {"id": "kid", "rig": "child", "at": "centre", "facing": "left"}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left", "scale": "small"}], "beats": [{"who": "gran", "do": "wave"}, {"who": "dog", "do": "tail_wag", "start": "with_previous", "length": "long"}]}
```

**L2** Shows: the same cast with numbers: scale multipliers, the child placed nearer the camera with `at [x, y]`.
Gotcha: `scale` multiplies the fitted real size (0.1-10), it is not a height in px; `at [x, y]` sets that character's own ground line, so it stands lower and in front.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "gran", "rig": "older_person", "at": 420, "scale": 1.1}, {"id": "kid", "rig": "child", "at": [960, 900], "scale": 0.9, "facing": "left"}, {"id": "dog", "rig": "dog", "at": "70%", "scale": 0.7, "facing": "left"}], "beats": [{"who": "gran", "do": "wave"}, {"who": "dog", "do": "tail_wag", "start": "with_previous", "length": 2}]}
```

**L3** Shows: the child turns to face the grandmother while the dog looks round, then the child hops to her and she waves.
Gotcha: `hop` travels; without `to` it keeps going and can run off screen, so give it a target.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "gran", "rig": "older_person", "at": "left"}, {"id": "kid", "rig": "child", "at": "centre"}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left"}], "beats": [{"who": "kid", "do": "idle", "facing": "turn", "length": "short"}, {"who": "dog", "do": "look_around", "start": "with_previous"}, {"who": "kid", "do": "hop", "to": "gran", "gap": "near"}, {"who": "gran", "do": "wave"}]}
```

## Props and vehicles

Request: "a car drives past, a balloon floats up".

**L1** Shows: a car drives in from the left and off to the right while a balloon floats over the meadow.
Gotcha: objects are characters too (`rig` = an item name from find_visual action=list kind=rig); a vehicle sent `offscreen_right` leaves the frame (noted); a beat shorter than the clip stops early (noted), so give the float a length.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "car", "rig": "automobile", "at": "offscreen_left"}, {"id": "balloon", "rig": "balloon", "at": "right", "scale": "small"}], "beats": [{"who": "car", "do": "drive", "to": "offscreen_right", "speed": "fast"}, {"who": "balloon", "do": "float", "start": "with_previous", "length": 6}]}
```

**L2** Shows: the car drives to x 1300 px and stops; the balloon floats for exactly 3 s.
Gotcha: a prop motion the item does not suit (a spinning house) plays with a note; buildings stay put by default.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "house", "rig": "house", "at": "right_edge", "scale": "large"}, {"id": "car", "rig": "automobile", "at": "offscreen_left"}, {"id": "balloon", "rig": "balloon", "at": "centre", "scale": "small"}], "beats": [{"who": "car", "do": "drive", "to": 1300}, {"who": "balloon", "do": "float", "start": "with_previous", "length": 3}]}
```

## Scenery and the ground line

Request: "a deer grazing in a windy meadow".

**L1** Shows: the meadow preset (sky, hills, grass) behind a grazing deer.
Gotcha: presets are `meadow`, `park`, `forest`, `night`, `plain`, `studio`, `none`; a picture or own drawing goes in `elements_back`, not in `scenery`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "deer", "rig": "deer", "at": "centre"}], "beats": [{"who": "deer", "do": "graze", "length": "long"}]}
```

**L2** Shows: the same meadow with lots of grass, flowers, three trees far across it (`distance: far`: small with distance), two rows of front grass, wind, and a low ground line.
Gotcha: a scenery dict needs `preset`; `ground` is top level (low 86 %, middle 78 %, high 68 % of the height), not inside `scenery`.

```json animate_puppets
{"recipe": "cutout", "scenery": {"preset": "meadow", "grass": "lots", "flowers": true, "trees": {"amount": 3, "distance": "far"}, "front_rows": 2, "clouds": true, "sun": true, "wind": "windy"}, "ground": "low", "characters": [{"id": "deer", "rig": "deer", "at": "centre"}], "beats": [{"who": "deer", "do": "graze", "length": "long"}]}
```

**L2** Shows: a forest; the fox walks in through lots of grass, partly hidden on the way, and greets the person on open ground: a clearing (`areas`, open ground where the person stands) keeps the meeting spot clear, tufts lean and mirror at random (`vary`).
Gotcha: the cast is real size at any depth (`perspective` 1 shrinks what stands further back); trees stand at their `distance` (forest default `near`, sized so the crowns stay in view; `far` = a distant treeline); one tuft at a time is the L3 way (placement guide).

```json animate_puppets
{"recipe": "cutout", "scenery": {"preset": "forest", "grass": {"amount": "lots", "vary": {"rotate": 8, "flip": true}}, "areas": [{"at": "pip", "plants": "open"}]}, "characters": [{"id": "fox", "rig": "fox", "at": "offscreen_left"}, {"id": "pip", "rig": "person", "at": "right", "facing": "left"}], "beats": [{"who": "fox", "do": "walk", "to": "pip", "gap": "close"}, {"who": "fox", "do": "idle", "say": "Hello!"}]}
```

**L2** Shows: the fox walks off up the meadow into the distance, getting smaller step by step; the person stays at full size in front.
Gotcha: size changes with depth only under top-level `perspective` (0-1, default 0 = real size anywhere); the report line gives the size on the way (`drawn 1.00x -> 0.47x`).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "perspective": 1, "characters": [{"id": "fox", "rig": "fox", "at": "left"}, {"id": "pip", "rig": "person", "at": "right", "facing": "left"}], "beats": [{"who": "fox", "do": "walk", "to": ["60%", "58%"]}]}
```

**L3** Shows: an own pond drawn behind the deer (`elements_back`) on the plain preset.
Gotcha: elements_back / elements_front are scene elements in frame px (y down; no ellipse type: a circle with `scale_y`); give them ids if anything must go `above` / `below` them.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "elements_back": [{"type": "circle", "id": "pond", "x": 1300, "y": 905, "r": 300, "scale_y": 0.18, "fill": "#5fa8d3", "anchor": "centre"}], "characters": [{"id": "deer", "rig": "deer", "at": "left"}], "beats": [{"who": "deer", "do": "walk", "to": "centre"}, {"who": "deer", "do": "graze", "length": "long"}]}
```

## Entrances and emphasis

Request: "the singer appears on stage, then takes a bow of attention".

**L1** Shows: the singer rises up from below the ground line, then waves.
Gotcha: `enter` is a character key (rise | drop | fade), not a beat motion; without it everyone is on screen from frame 0.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "star", "rig": "singer", "at": "centre", "enter": "rise"}], "beats": [{"who": "star", "do": "wave", "length": "long"}]}
```

**L2** Shows: the singer rises at 0.3 s over 0.8 s, then grows about 12 % from the feet at 1.6 s and settles.
Gotcha: `emphasis` is `{start, length}` on the character; a beat starting before the entrance ends plays half hidden.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "star", "rig": "singer", "at": "centre", "enter": {"effect": "rise", "start": 0.3, "length": 0.8}, "emphasis": {"start": 1.6, "length": 0.6}}], "beats": [{"who": "star", "do": "wave", "start": 1.2, "length": "long"}]}
```

## Related

- [[Manual/Agent/Cutout animation guide]]: procedure, reading the result, finishing.
- [[Manual/Agent/Cutout examples beats and timing]]: start, wait, length, speed, jumps, layers, clip length.
- [[Manual/Agent/Character and board placement guide]]: the placement convention.
- [[Manual/Agent/Faces examples characters]], [[Manual/Agent/Camera and sound examples framing and moves]].
