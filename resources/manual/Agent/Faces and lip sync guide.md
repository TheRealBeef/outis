---
area: visuals
title: Faces and lip sync guide
summary: "Agent guide: faces on cutout characters and in scenes: expressions by name, talking with say, blinks and gaze, keyed expression changes, visemes, saved expressions and face part sets, voiced lip sync through edit_video narration; every call runs as written."
aliases: [Face guide, Lip sync guide, Expressions guide]
---
# Faces and lip sync guide

Agent guide: faces on cutout characters and in scenes: expressions by name, talking with say, blinks and gaze, keyed expression changes, visemes, saved expressions and face part sets, voiced lip sync through edit_video narration; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Faces and lip sync guide#<Section>`. Field list: `animate_puppets` `about=face`. Characters and beats: [[Manual/Agent/Cutout animation guide]].

## Procedure

1. A character that talks or reacts: give it `face` (true or an expression name) and put `say` / `expression` on its beats (L1, [[#L1 talking characters]]). The mouth follows the words; each line is a speech bubble on the speaker.
2. A face on something without a rig (a sun, a sign, an emoji-style head you draw as plain shapes): a scene element `{"type": "face", ...}` ([[#L1 a face in a scene]]). Never put it on a cutout character: characters act with their own rigged face parts ([[#Rig faces (the contract)]]).
3. Want it heard, not just read? Make the clip in edit_video with a narration clip and point the beat's `line` (or the face's `lipsync`) at that clip id ([[#Voiced lip sync]]).
4. Numbers only where names fall short: blink rhythm, gaze, colours (L2); exact change times, visemes (L3).
5. A look the 14 expressions lack: `save_expression` once, then use its name like a built-in. A different drawing style: `save_face` (a part set) ([[#L4 your own expressions and faces]]).

Expressions: `neutral`, `happy`, `joy`, `laugh`, `sad`, `angry`, `surprised`, `scared`, `smug`, `sleepy`, `determined`, `worried`, `cheeky`, `grin` (+ saved). Faces blink by themselves (seeded, so the same call blinks the same way).

## L1 talking characters

`face` on the character, `say` on a beat (the beat stretches to fit the line and the result says so), `expression` on a beat (from the beat start until another beat sets one, like `facing`; `"temporary": true` = only that beat, `"temporary": 2` = 2 s, then back to the one before; `face` = the starting face). The rig's own eyes, brows and mouth change drawings: a side-view fox keeps its side-view eye and muzzle mouth, a front view its front face; nothing is drawn over the head. `say` / `expression` work without `face` too (the rig's own face starts neutral).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left", "face": "happy"}, {"id": "ben", "rig": "person", "at": "right", "facing": "left", "face": "neutral", "colours": {"shirt": "#c8553d", "hair": "#d9a441"}}], "beats": [{"who": "ann", "do": "talk", "say": "I took the last biscuit."}, {"who": "ben", "do": "idle", "expression": "angry", "say": "You did what?"}, {"who": "ann", "do": "nod", "expression": "cheeky"}]}
```

![[Manual/Attachments/Agent/Faces and lip sync guide/talking.webp]]
*Ann (yellow shirt) says her line, then Ben (red shirt) answers angry, each line a bubble on its speaker; then Ann nods cheeky.*

- `"captions"` (top level): `"bubble"` (default), `"subtitle"` or `false` (none; the alt text still quotes the lines); `"caption"` on a say beat: that line only. A say beat with no `who` is narration (a subtitle).
- `look_at` on a beat (`"look_at": "ben"`) moves the pupils (or the eyes in their sockets) toward another character; a rig without eyes turns toward it instead.
- A rig missing some drawings uses what it has; the result names what is missing and what it can do (e.g. blink only).
- No voice in a animate_puppets animation; the result note says how to hear it ([[#Voiced lip sync]]).

## Rig faces (the contract)

A rig's face is its parts, by standard name, each with named drawings (swaps; per view `"<name>@<view>"`):

- `eye_r` (the near eye; the one visible eye in a side view; a front view may draw both eyes in it), `eye_l`: open (plain), closed, half, happy, wide, angry, sad.
- `brow_r` / `brow_l`: neutral (plain, may be empty), raised, frown, sad.
- `mouth` (a bird's beak: its `jaw`): neutral (plain), smile, grin, frown, open, o, visemes a, e, u, mbp, fv, l, wq, etc (missing visemes map onto open / o / grin / neutral).
- optional `pupil_r` / `pupil_l` (children of the eyes; look and look_at move them), `lid_*`, `cheek_*`.

Expressions are data: each names a drawing per feature (and per part: `cheeky` closes `eye_l`) plus small offsets (`smug` tilts the mouth). The asset library's people and animals carry the whole set in every view; your own rig (`save_rig`, the asset prompt) draws them the same way. `face.define {name: {eyes, brows, mouth, eye_l, offsets: {mouth: {x, y, rotate, scale}}}}` adds an expression for one call; offset `x`, `y` are rig units (1 = hip height, like motion offsets), `"NNpx"` (rig px) or `"NN%"` of that part's own drawn size (`"y": "15%"` lowers a mouth by a sixth of its height).

## L1 a face in a scene

`{"type": "face", x, y (face centre), size (width px, default 80), style cartoon | simple, expression, blink, lipsync, look_at, attach}`: a drawn face for a thing with no face parts. Draw the head yourself and put the face on it, or attach it to a library item that has none (a `cloud` in a cutout: the face in `elements_front` with `"attach": {"to": "<character id>", "point": "centre"}`); never on a character with its own face (use `face` there).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#20242c", "duration": 4, "elements": [{"type": "circle", "x": 320, "y": 180, "r": 120, "fill": "#f2c48d", "anchor": "centre"}, {"type": "face", "x": 320, "y": 185, "size": 170, "expression": "happy", "lipsync": {"text": "Hello there, nice to meet you.", "start": 0.4}}]}}
```

![[Manual/Attachments/Agent/Faces and lip sync guide/face-element.webp]]
*A face element on a drawn head: happy, the mouth shaping the lipsync text.*

On something that moves (a drifting cloud, a coin, an emoji glyph, a text block): `"attach": {"to": "<element id>", "point": "centre"}` instead of x, y, and the face rides along (point top / centre / bottom of its box, `at` [dx, dy] to nudge). The same 14 expression names as rig faces; `define` / `slots` also take the rig drawing names (mouth neutral / open, brows frown).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#f2efe8", "duration": 3, "elements": [{"type": "circle", "id": "cloud", "x": 120, "y": 200, "r": 70, "fill": "#ffffff", "stroke": "#556677", "stroke_width": 4, "animate": {"x": [[0, 120], [3, 520]]}, "anchor": "centre"}, {"type": "face", "size": 90, "attach": {"to": "cloud", "point": "centre"}, "expression": "happy", "lipsync": {"text": "Hello there, I am a cloud.", "start": 0.2}}]}}
```

`lipsync {text, start}` times the mouth from the words (letter rules, natural pace); `lipsync: "<narration clip id>"` takes the timing from an edit_video narration line.

## L2 blinks, gaze and colours

- `blink`: true (default) | false | `{every: [min, max] s, seed, duration}` | a list of times.
- `look [dx, dy]`: pupils, -1..1 each way. `look_at: "<element id>"`: follows that element.
- `colours {ink, eye, pupil, mouth, tongue, teeth, brow}` (face elements).
- On a cutout character the same numbers go in its `face` dict: `{expression, blink, look, look_at}` (keys there: expression, expressions, blink, look, look_at, define, lipsync, slots).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#20242c", "duration": 4, "elements": [{"type": "circle", "x": 320, "y": 180, "r": 120, "fill": "#f2c48d", "anchor": "centre"}, {"type": "face", "x": 320, "y": 185, "size": 170, "expression": "neutral", "blink": {"every": [1.5, 3], "seed": 4}, "look": [0.6, -0.2], "colours": {"pupil": "#22aa66"}}]}}
```

## L3 keyed changes

- `expressions [[t, name], ...]`: the face changes at those seconds (mouths and eyes switch, brows follow).
- `look [[t, dx, dy], ...]`: gaze keys.
- `slots {eyes | brows | mouth: [[t, state]]}`: one feature on its own (states: eyes `open half closed wide happy angry sad wink_l wink_r`; brows `neutral up angry sad raised none`; mouth `smile frown open_smile flat smirk o grin wobble` + visemes).
- `lipsync {visemes: [[t, viseme], ...]}`: hand-timed mouth shapes (visemes `rest`, `A`, `E`, `O`, `U`, `MBP`, `FV`, `L`, `WQ`, `etc`).

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#20242c", "duration": 4, "elements": [{"type": "circle", "x": 320, "y": 180, "r": 120, "fill": "#f2c48d", "anchor": "centre"}, {"type": "face", "x": 320, "y": 185, "size": 170, "expressions": [[0, "neutral"], [1.2, "surprised"], [2.6, "laugh"]], "look": [[0, 0, 0], [1.2, -0.7, 0], [2.6, 0, 0.3]], "slots": {"brows": [[3.4, "angry"]]}}]}}
```

![[Manual/Attachments/Agent/Faces and lip sync guide/keyed-face.webp]]
*Neutral, then surprised looking left, then laughing.*

On a cutout character the timing keys go in the character's `face` dict (`"face": {"expression": "happy", "blink": {"every": [2, 4]}, "expressions": [[0, "happy"], [2, "sad"]], "slots": {"mouth": [[1, "o"]]}}`; slot drawings are the contract names); beat keys stay names. Size, style, colours and part sets are face-element keys only: a character's face is drawn on its rig.

## L4 your own expressions and faces

A named expression = `{eyes, brows, mouth, look}` states. Save once, then it is a name on characters, beats and face elements:

```json animate_puppets
{"action": "save_expression", "expression": {"name": "Sly", "eyes": "wink_l", "brows": "raised", "mouth": "smirk", "look": [0.4, 0]}}
```

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "centre", "face": "Sly"}], "beats": [{"who": "ann", "do": "talk", "say": "Nobody saw a thing."}, {"who": "ann", "do": "nod", "expression": "happy"}]}
```

![[Manual/Attachments/Agent/Faces and lip sync guide/saved-expression.webp]]
*Ann talks with the saved Sly face (wink, raised brow, smirk), then nods happy.*

For one call only: `"define": {"sly": {...}}` on the face. A part set (face elements only) draws the features in another style: elements around (0, 0) at `size` px per state; slots you leave out keep the cartoon drawing (`brows: {"neutral": []}` hides them). Blinking needs eyes `closed` and `half`; visemes you leave out keep the expression's mouth (the result notes both).

```json animate_puppets
{"action": "save_face", "face": {"name": "Robot", "size": 100, "eyes": {"open": [{"type": "rect", "x": -34, "y": -22, "w": 22, "h": 14, "fill": "#7fe3ff"}, {"type": "rect", "x": 12, "y": -22, "w": 22, "h": 14, "fill": "#7fe3ff"}], "half": [{"type": "rect", "x": -34, "y": -18, "w": 22, "h": 7, "fill": "#7fe3ff"}, {"type": "rect", "x": 12, "y": -18, "w": 22, "h": 7, "fill": "#7fe3ff"}], "closed": [{"type": "rect", "x": -34, "y": -16, "w": 22, "h": 3, "fill": "#7fe3ff"}, {"type": "rect", "x": 12, "y": -16, "w": 22, "h": 3, "fill": "#7fe3ff"}]}, "brows": {"neutral": []}, "mouth": {"flat": [{"type": "rect", "x": -20, "y": 18, "w": 40, "h": 4, "fill": "#7fe3ff"}], "rest": [{"type": "rect", "x": -20, "y": 18, "w": 40, "h": 4, "fill": "#7fe3ff"}], "A": [{"type": "rect", "x": -20, "y": 12, "w": 40, "h": 16, "fill": "#7fe3ff"}], "O": [{"type": "rect", "x": -10, "y": 12, "w": 20, "h": 16, "fill": "#7fe3ff"}]}}}
```

```json draw_custom
{"scene": {"width": 640, "height": 360, "background": "#1b1f27", "duration": 3, "elements": [{"type": "rect", "x": 220, "y": 80, "w": 200, "h": 200, "fill": "#59606e", "radius": 24}, {"type": "face", "x": 320, "y": 180, "size": 170, "parts": "Robot", "lipsync": {"text": "Beep. Hello, human.", "start": 0.3}}]}}
```

![[Manual/Attachments/Agent/Faces and lip sync guide/part-set.webp]]
*The Robot part set on a square head: mouth at rest, then the O and A shapes as the line is spoken.*

`list_expressions` / `list_faces`, `show_*`, `delete_*` (Trash) and `restore_*` manage them.

## Voiced lip sync

The voice comes from edit_video: an audio track with a narration clip (`id` + `narration` text, spoken by the text-to-speech voice) and an animation clip whose character beat names that clip with `line`. At render the speech is timed (word times from the voice, else aligned to the audio) and the mouth follows it.

```json edit_video
{"action": "save", "spec": {"title": "Pip says hello", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "animate_puppets", "recipe": "cutout", "scenery": "park", "characters": [{"id": "pip", "rig": "person", "at": "centre", "face": "happy"}], "beats": [{"who": "pip", "do": "wave", "line": "n1"}]}, "duration": 4}]}, {"kind": "audio", "clips": [{"id": "n1", "narration": "Hello! Welcome to the park.", "start": 0.5}]}]}}
```

Then `{"action": "render", "mode": "preview"}` (the user watches it in the timeline window), and `mode: "final"` when it is right. Clip fields are flat (`{"visual": {...}, "duration": 4}`), never wrapped in `{"animation": ...}`. In a scene, the face element takes `"lipsync": "n1"` the same way. An uploaded recording instead of a voice: `lipsync {"audio": "<Gallery id or wiki path>", "text": "<what is said>"}` (speech-to-text times the words).

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| a character talking, reacting, looking at another | L1 | `face`, beat `say`, `expression`, `look_at` |
| a face on a thing without face parts | L1 | scene element `type: face` (`attach` to ride along) |
| blink rhythm, fixed gaze, face colours | L2 | `blink {every, seed}`, `look`, `colours` |
| a change at an exact second, hand-timed mouths | L3 | `expressions`, `look` keys, `slots`, `lipsync.visemes` |
| a look the 14 names lack, another drawing style | L4 | `save_expression`, `define`, `save_face` |
| the line heard, not just read | edit_video | narration clip + beat `line` |

## Errors and stepping down

Real messages:

```json animate_puppets error
{"recipe": "cutout", "characters": [{"id": "ann", "rig": "person", "face": "giddy"}], "beats": [{"who": "ann", "do": "nod"}]}
```

> characters[0].face.expression: unknown expression 'giddy'; one of neutral, happy, joy, laugh, sad, angry, surprised, scared, smug, sleepy, determined, worried, cheeky, grin, a saved expression, or face.define {"giddy": {"eyes": "half", "brows": "raised", "mouth": "smile"}}

```json animate_puppets error
{"recipe": "cutout", "characters": [{"id": "ann", "rig": "person", "face": {"expression": "happy", "size": 40}}], "beats": [{"who": "ann", "do": "nod"}]}
```

> characters[0].face: size not a face key here: a character's face is its rig's own eye / brow / mouth parts (nothing is drawn over it); keys: expression, expressions, blink, look, look_at, define, lipsync, slots (about=face)

- A rig without some drawings is a note, not an error (it blinks only, or keeps one mouth): accept it, or use a library rig with the full face.
- Step down: a keyed face that looks busy usually reads better as one beat `expression` per beat (L1).

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- Verified examples: [[Manual/Agent/Faces examples characters]], [[Manual/Agent/Faces examples scene faces]] (`about=faces_examples`).
- [[Manual/Agent/Cutout animation guide]]: beats, `say`, levels.
- [[Manual/Agent/Rigs and motion guide]], [[Manual/Agent/Building rigs and motions guide]]: the face parts a rig needs.
- [[Manual/Agent/IK and physics guide#L3 attach]]: attaching a face element to a moving thing.
- [[Manual/Agent/Guides/Using library assets]]: library people and animals (full faces in every view).
- [[Manual/Agent/Guides/Editing videos]]: narration clips for voiced lip sync.
