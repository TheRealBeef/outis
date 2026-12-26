---
area: visuals
title: Camera and sound guide
summary: "Agent guide: staging an animation (follow camera, shot framings, camera numbers, keys and cuts, letterbox, safe lines, depth and parallax) and syncing it to sound (music beats, markers, snapping, sound effects, find_cuts beats and sfx), level by level; every call runs as written."
aliases: [Camera guide, Staging guide, Sound sync guide, Beat sync guide, Parallax guide]
---
# Camera and sound guide

Agent guide: staging an animation (follow camera, shot framings, camera numbers, keys and cuts, letterbox, safe lines, depth and parallax) and syncing it to sound (music beats, markers, snapping, sound effects, find_cuts beats and sfx), level by level; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Camera and sound guide#<Section>`. Field lists: `animate_puppets` `about=camera`, `about=sound`. These keys work on any scene (top level of `scene`) and on recipe cutout.

## Procedure

Camera and staging:
1. A chase already gets a follow camera (the result notes it; `"camera": false` turns it off). For anything else start with a name: `"camera": {"follow": "<id>"}` or `{"framing": "medium", "subject": "<id>"}` (L1). A framing name alone needs a `subject`, except on a cutout: `wide` / `full` alone (`"camera": "wide"`) frame the whole acting cast.
2. Smoother, tighter, wobblier: L2 numbers ([[#L2 camera numbers]]).
3. A planned shot list (wide, then close on the rabbit, then a cut): L3 `keys` ([[#L3 camera keys and cuts]]).
4. Depth: far things at `depth` 3-9, near things below 0, so they slide at different speeds as the camera moves ([[#Depth and parallax]]).
5. `letterbox` inside `camera` for a film frame; `safe: true` draws safe-area lines on drafts.

Sound:
1. Music: `"audio": "<file in this chat's folder>"` finds the beats (cached); then any time can be `{"beat": n}` / `{"downbeat": n}` / `{"bar": n, "beat": k}` (L1, [[#Times on the beat]]).
2. Your own cue points: `markers [{t, kind, label}]` and times `{"marker": "label"}`; or `"markers": "video"` = this chat's video timeline markers (L3).
3. `snap: "beat"` pulls the keys of your `animate` tracks onto the nearest beat (L2 with a window).
4. Sound effects: `sounds [{t, sfx, volume}]` in the scene; heard when the animation is an edit_video clip ([[#Sound effects]]).

## L1 follow and framing

Framings: `wide` (on a cutout: the whole acting cast on the canvas inside the frame too; one starting off screen walks in), `full`, `medium`, `close` (head and shoulders on a rig), `extreme_close`, `over_the_shoulder`, `two_shot` (the last two need `subject` and `other`). Short names work: `ws` / `long` / `establishing`, `fs`, `ms` / `mid`, `cu` / `close_up` / `closeup`, `ecu` / `extreme_close_up`, `ots` / `over_shoulder`, `two` / `twoshot`; `shot` = `framing`. `follow` + `other` with no framing keeps a pair in frame (a chase).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"framing": "medium", "subject": "fox", "letterbox": true}, "characters": [{"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "right"}, {"who": "fox", "do": "look_around"}]}
```

![[Manual/Attachments/Agent/Camera and sound guide/framing-medium.webp]]
*Medium framing on the walking fox, letterbox bars top and bottom.*

## L2 camera numbers

- `lag` s (0-3; default 0.35 when following): smoothing. `lead` s (0-2): looks ahead along the motion. `lead_room` (px or `"NN%"` of the width, default `"12%"`, at most 40 %): space in front of a moving subject. `deadzone` px (0-2000): how far the subject moves before the camera does.
- `zoom` (0.1-12; numbers may also be numeric text, `"1.5"`), `x`, `y` (a fixed look-at point), `rotate` (roll, degrees), `ease` (between keys, default in_out).
- `bounds [x0, y0, x1, y1]`: the world area the camera may show (default: never past the drawing; `"none"` frees it). When it had to, the result says how far: `camera: zoom held at 1.00 0.0-1.2s (the framing asked down to 0.91) ...` or `camera: framing held inside the drawing's edges 6.2-9.9s, up to 180 px ...`.
- `shake`: px, `true` (6 px) or `{amount, speed}` (speed 0.1-60, default 9).
- `letterbox`: `true` (2.39:1), a ratio (1-4) or `{ratio, colour, at, duration}` (bars slide in at `at` s over `duration`, default 0.6). `safe: true`: action-safe (5 %) and title-safe (10 %) lines. Both stay SVG (a timed slide-in too).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"follow": "dog", "lag": 0.6, "lead_room": "25%", "zoom": 1.4, "deadzone": 20, "shake": {"amount": 3, "speed": 6}, "letterbox": {"ratio": 2, "at": 0.5}}, "characters": [{"id": "dog", "rig": "dog", "at": "left_edge"}], "beats": [{"who": "dog", "do": "run", "to": "right_edge"}]}
```

![[Manual/Attachments/Agent/Camera and sound guide/follow-numbers.webp]]
*Zoomed follow with lag and lead room: the running dog keeps space ahead of it.*

## L3 camera keys and cuts

`keys [{t, length, framing | x | y | zoom | rotate | follow, subject, other, ease, cut}]` (up to 120). `t` starts the move, `length` (default 1.5 s) to arrive, then it holds; both are clip seconds (`fit` scales only the beats: last 2 s of 8 = `t` 6); moves set off from where the camera is; a key at `t` 0 without `length` is the opening shot; `cut: true` jumps at `t`; `"follow": false` stops following. `t` may be `{"beat": 8}` (music) or, on a cutout, `{"at_beat": 2, "at": "end"}` (a beats[] entry). Carry rules, clip length: `about=camera`. The report lists keys as start -> arrival (`8s->9.5s two_shot fox person`) and the measured zoom / pan moves. Push in, cut, then follow:

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "camera": {"keys": [{"t": 0, "framing": "wide", "subject": "rabbit"}, {"t": 0.5, "length": 1, "framing": "close", "subject": "rabbit", "ease": "in_out"}, {"t": 2.6, "cut": true, "framing": "medium", "subject": "fox"}, {"t": 3.4, "follow": "fox"}]}, "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "rabbit", "do": "graze"}, {"who": "rabbit", "do": "ear_flick"}, {"who": "fox", "do": "look_around", "start": 2.6}, {"who": "fox", "do": "run", "to": "rabbit", "gap": "near", "flee": true}]}
```

![[Manual/Attachments/Agent/Camera and sound guide/keys-cuts.webp]]
*Wide on the rabbit, push in 0.5-1.5 s, cut to the fox (medium) as it sets off.*

Notes such as `fox is mostly out of frame 0.4-2.5s` are expected while a planned close-up shows someone else; act on them only when the miss was not planned.

## Depth and parallax

`depth` on a top-level element, or on a named layer (`layers [{name, depth}]`, elements with `"layer": "<name>"` or nested in it; [[Manual/Agent/Scenes and layers guide#Named layers and stacking]]). 0 moves with the camera, 1 half as much, 9 a tenth (sky), negative = nearer and faster (-0.8 to 50), `"screen"` (or `"fixed"`, `"hud"`) = fixed to the frame (titles). Make the backdrop wider than the frame when the camera travels. Cutout scenery already has depths: sky 9, hills 3, characters 0, front grass -0.15.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "duration": 5, "background": "#9fd3f0", "camera": {"follow": "car", "lag": 0.4}, "elements": [{"type": "repeat", "depth": 6, "count": 10, "element": {"type": "circle", "x": "150 + 420*i", "y": 600, "r": 170, "fill": "#8cbf86", "anchor": "centre"}}, {"type": "rect", "x": 0, "y": 590, "w": 5200, "h": 130, "fill": "#5c5c5c"}, {"type": "rect", "x": 0, "y": 646, "w": 5200, "h": 8, "fill": "#e8e8e8"}, {"type": "group", "id": "car", "x": 200, "y": 600, "animate": {"x": [[0, 200], [5, 3600]]}, "children": [{"type": "rect", "x": -90, "y": -62, "w": 180, "h": 56, "radius": 16, "fill": "#d9534f"}, {"type": "rect", "x": -40, "y": -92, "w": 90, "h": 34, "radius": 10, "fill": "#d9534f"}, {"type": "circle", "x": -50, "y": -6, "r": 20, "fill": "#222222", "anchor": "centre"}, {"type": "circle", "x": 50, "y": -6, "r": 20, "fill": "#222222", "anchor": "centre"}]}, {"type": "repeat", "depth": -0.4, "count": 40, "element": {"type": "rect", "x": "40 + 150*i", "y": 670, "w": 18, "h": 50, "fill": "#3f6b3a"}}, {"type": "text", "text": "Road trip", "x": 60, "y": 90, "size": 56, "colour": "#1b2a38", "depth": "screen", "anchor": "baseline_left"}]}}
```

![[Manual/Attachments/Agent/Camera and sound guide/parallax.webp]]
*The camera follows the car; the far hills (depth 6) slide slower than the road.*

The same with named layers and a keyed pan (the depth sits on the layer):

```json draw_custom
{"scene": {"width": 640, "height": 360, "duration": 3, "background": "#9fd3f0", "camera": {"bounds": "none", "keys": [{"t": 0, "x": 320, "y": 180}, {"t": 0.5, "length": 2, "x": 700, "y": 180}]}, "layers": [{"name": "hills", "depth": 6}, {"name": "top", "depth": "screen"}], "elements": [{"type": "text", "text": "Named layers", "x": 30, "y": 50, "size": 32, "colour": "#1b2a38", "layer": "top", "anchor": "baseline_left"}, {"type": "circle", "id": "hill", "x": 420, "y": 380, "r": 170, "fill": "#8cbf86", "layer": "hills", "anchor": "centre"}, {"type": "circle", "x": 470, "y": 210, "r": 40, "fill": "#f2c14e", "below": "hill", "anchor": "centre"}, {"type": "rect", "x": 0, "y": 300, "w": 1600, "h": 60, "fill": "#5c5c5c"}]}}
```

## Times on the beat

`audio` = a music file in this chat's folder (WAV always; MP3, OGG, FLAC, M4A ... through the sandbox's ffmpeg; up to 200 MB and 20 min), or `{"src": "<file>", "meter": 3}` for three beats to a bar (default 4). The result names the tempo and how many beats it found (`audio: 120 BPM, 16 beats (8s)`). Times may then be `{"beat": n}` (1-based), `{"downbeat": n}` (first beat of bar n), `{"bar": n, "beat": k}`, `{"onset": n}` or `{"marker": "label"}`, each with an optional `offset` (s).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "audio": "song.wav", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around", "start": {"beat": 3}}, {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch", "start": {"downbeat": 3}}]}
```

![[Manual/Attachments/Agent/Camera and sound guide/on-the-beat.webp]]
*The fox looks round on beat 3 and pounces on downbeat 3 of song.wav.*

`snap` moves the keys of a scene's `animate` tracks and `keyframes` onto the nearest marker: `"beat"` (or `true`), or `{"to": "beat" | "downbeat" | "onset" | "marker" | "any", "within": 0.15}` (s). The result says `snap: 4 key time(s) moved onto the nearest beat`.

```json draw_custom
{"scene": {"width": 960, "height": 540, "duration": 4, "background": "#1f2430", "audio": "song.wav", "snap": {"to": "beat", "within": 0.2}, "elements": [{"type": "circle", "x": 480, "y": 270, "r": 60, "fill": "#ebcb8b", "animate": {"scale": [[0.1, 1], [0.45, 1.4], [0.6, 1], [0.95, 1.4], [1.1, 1]]}, "anchor": "centre"}]}}
```

## Markers

L3: name your own cue points and time things by name. `markers [{t, kind, label, n}]`: `kind` beat, downbeat, onset, sfx, cue (default), viseme; `label` up to 60 characters; a plain number is a cue at that second. `"markers": "video"` (or `"video:<video id>"`) takes them from this chat's video timeline (the user's markers, detected beats, one sfx marker per sound clip).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "markers": [{"t": 0.8, "kind": "cue", "label": "door"}, {"t": 2.2, "kind": "sfx", "label": "crash"}], "characters": [{"id": "pip", "rig": "person", "at": "left", "face": "neutral"}], "beats": [{"who": "pip", "do": "walk", "to": "centre", "start": {"marker": "door"}}, {"who": "pip", "do": "flinch", "start": {"marker": "crash"}, "expression": "surprised"}]}
```

![[Manual/Attachments/Agent/Camera and sound guide/markers.webp]]
*Pip walks in at the door marker, then flinches, surprised, at the crash marker.*

## Sound effects

`sounds [{t, sfx, volume}]` (t may be a beat or marker time) are silent in animate_puppets (`Sounds are silent here`) and play when the animation is an edit_video clip. Bundled CC0 names: whoosh, swish, pop, click, tick, tap, thud, impact, boing, spring, chime, ding, footstep_soft, footstep_hard, paws, rustle, dust_puff, zap, rise, drop, slide_up, bubble, squeak, sparkle, kick, snare, hihat, clap, wood_block, plus the user's own. List and search with find_cuts:

```json find_cuts
{"action": "sfx", "query": "impact"}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "sounds": [{"t": 0.4, "sfx": "whoosh"}, {"t": 1.6, "sfx": "thud", "volume": 0.8}, {"t": 1.7, "sfx": "dust_puff"}], "characters": [{"id": "pip", "rig": "person", "at": "centre", "scale": "small"}], "beats": [{"who": "pip", "do": "idle", "jump": "big", "land": true}]}
```

In edit_video: put the animation in an animation clip (its sounds join an automatic audio track), or place effects yourself as audio clips `{"src": "sfx:<name>", "start": s}`. Beats of a music clip become timeline markers with find_cuts `action=beats` (`src` = the music file, or the timeline's music clip); animation clips with `"markers": "video"` then follow them, in the clip's own time.

```json edit_video
{"action": "save", "spec": {"title": "Jump", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "animate_puppets", "recipe": "cutout", "scenery": "meadow", "sounds": [{"t": 1.6, "sfx": "thud"}], "characters": [{"id": "pip", "rig": "person", "at": "centre", "scale": "small"}], "beats": [{"who": "pip", "do": "idle", "jump": "big", "land": true}]}, "duration": 3}]}, {"kind": "audio", "clips": [{"src": "song.wav", "start": 0, "volume": 0.5}, {"src": "sfx:whoosh", "start": 0.4}]}]}}
```

```json find_cuts
{"action": "beats"}
```

## When to escalate

- L1 to L2: the camera is right but too jumpy, too slow or too tight; the bars should arrive later; snapping catches keys it should not (`within`).
- L2 to L3: the shot changes during the clip (a push in, a cut, a new subject) or times come from your own cue list.
- Stay with `{"beat": n}` names before hand-typed seconds: they move with the music.

## Errors and stepping down

Errors name the camera key or time slot and list what exists. Fix that field only; when a key list keeps failing, go back to one framing name.

```json draw_custom error
{"scene": {"width": 320, "height": 180, "camera": {"follow": "fox"}, "elements": [{"type": "circle", "id": "dot", "x": 60, "y": 90, "r": 20}]}}
```

> camera.follow: no element with id 'fox'; ids: dot

```json draw_custom error
{"scene": {"width": 320, "height": 180, "elements": [{"type": "circle", "x": 60, "y": 90, "r": 20, "animate": {"x": [[{"beat": 2}, 60], [2, 260]]}}]}}
```

> elements[0].animate.x[0][0]: no beat markers here (a {"beat": n} time counts music beats from "audio" or a "markers" list, not beats[] entries); give one of those, or seconds

Others: `camera: an object, not a list; moves go in its keys: {"keys": [...]}`; `camera.zoomm: not a camera setting; use framing, shot, subject, ...; did you mean 'zoom'?`; `camera: two_shot needs subject (or follow) and other (the second element id)`; `markers: no video timeline in this chat to read markers from (edit_video makes one)`; `audio: ... only WAV is read without the sandbox` (convert or use WAV). An unknown `sfx` name fails animate_puppets with the names (`sounds[1].sfx: no sound 'whooshh'; did you mean 'whoosh'? Sounds: whoosh, swish, ...`); the Studio preview only notes it.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- Verified examples: [[Manual/Agent/Camera and sound examples framing and moves]], [[Manual/Agent/Camera and sound examples music and sound]] (`about=camera_examples`).
- [[Manual/Agent/Scenes and layers guide]]: layers, `depth` on layers, draw order.
- [[Manual/Agent/Cutout animation guide]]: the cutout recipe the camera follows.
- [[Manual/Agent/Effects and style guide]]: rack focus by depth, frame effects.
- [[Manual/Agent/Faces and lip sync guide]]: viseme markers and voiced lip sync.
- [[Manual/Agent/Guides/Editing videos]]: timelines, markers, music and sound clips.
- [[Manual/Agent/Storyboard and Adjust guide]]: planning shots on a board.
