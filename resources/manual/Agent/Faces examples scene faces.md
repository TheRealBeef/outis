---
area: visuals
title: Faces examples scene faces
summary: "Verified examples of the scene face element (a face for a thing without a rig), one feature per section, each a ladder L1 names -> L2 numbers -> L3 keys -> L4 own: a talking face, a face riding a moving thing, blinks, gaze and colours, keyed expressions and hand-timed visemes, own part sets, a face on a cutout prop, the voice from edit_video."
aliases: [Face element examples, Scene face examples, Viseme examples]
---
# Faces examples scene faces

Verified examples of the scene face element (a face for a thing without a rig), one feature per section, each a ladder L1 names -> L2 numbers -> L3 keys -> L4 own: a talking face, a face riding a moving thing, blinks, gaze and colours, keyed expressions and hand-timed visemes, own part sets, a face on a cutout prop, the voice from edit_video.

Each block is a whole call: copy it, change the words. Every call was rendered through the real tool and its frames looked at; a test runs them all. A face element is drawn over a shape you draw (or a library item with no face); a cutout character uses its own rig face instead ([[Manual/Agent/Faces examples characters]]). `Shows:` says what it renders, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Faces examples scene faces#<Section>`. The rules: [[Manual/Agent/Faces and lip sync guide]], `about=face`.

## A talking face

Request: "a friendly sun that says good morning".

**L1** Shows: a drawn sun disc with a happy face whose mouth shapes the words from 0.4 s.
Gotcha: `x`, `y` is the face CENTRE and `size` its width; draw the head first in the list so the face sits on top.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#8fd0f5", "duration": 4, "elements": [{"type": "circle", "x": 640, "y": 340, "r": 190, "fill": "#ffcc33", "anchor": "centre"}, {"type": "face", "x": 640, "y": 350, "size": 240, "expression": "happy", "lipsync": {"text": "Good morning, everyone!", "start": 0.4}}]}}
```

**L2** Shows: the simple style, its own colours and a slower blink.
Gotcha: `colours` keys are ink, eye, pupil, mouth, tongue, teeth, brow; `style` is cartoon | simple.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#8fd0f5", "duration": 4, "elements": [{"type": "circle", "x": 640, "y": 340, "r": 190, "fill": "#ffcc33", "anchor": "centre"}, {"type": "face", "x": 640, "y": 350, "size": 240, "style": "simple", "expression": "joy", "blink": {"every": [2, 3.5], "seed": 2}, "colours": {"ink": "#7a3b00", "mouth": "#c0392b"}, "lipsync": {"text": "Good morning, everyone!", "start": 0.4}}]}}
```

## A face on a moving thing

Request: "a cloud drifts across and says hello".

**L1** Shows: the face rides the cloud's centre as it drifts (`attach`), talking.
Gotcha: with `attach` leave out x, y; give the carrier an `id`; `point` is top | centre | bottom of its box, `at [dx, dy]` nudges.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#f2efe8", "duration": 4, "elements": [{"type": "circle", "id": "cloud", "x": 260, "y": 330, "r": 120, "fill": "#ffffff", "stroke": "#556677", "stroke_width": 5, "animate": {"x": [[0, 260], [4, 1020]]}, "anchor": "centre"}, {"type": "face", "size": 150, "attach": {"to": "cloud", "point": "centre", "at": [0, 10]}, "expression": "happy", "lipsync": {"text": "Hello down there!", "start": 0.3}}]}}
```

**L1** Shows: the same on a cutout: a library `cloud` item (no face of its own) carries a face element from `elements_front`.
Gotcha: never put a face element on a character that has its own face (person, fox ...): use `face` on the character there; a lone item is fitted large, so give it a `scale` and size the face to it.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "cloud", "rig": "cloud", "at": "left", "y": "40%", "scale": "small"}], "elements_front": [{"type": "face", "size": 220, "attach": {"to": "cloud", "point": "centre"}, "expression": "sleepy"}], "beats": [{"who": "cloud", "do": "drift", "to": "right", "length": 4}]}
```

## Gaze

Request: "the sun looks at the bird as it passes".

**L2** Shows: a fixed gaze up and to the left (`look [dx, dy]`, each -1..1).
Gotcha: look values are a share of the eye's room, not px; the face holds that gaze (only its blinks move).

```json draw_custom held
{"scene": {"width": 1280, "height": 720, "background": "#8fd0f5", "duration": 3, "elements": [{"type": "circle", "x": 640, "y": 360, "r": 170, "fill": "#ffcc33", "anchor": "centre"}, {"type": "face", "x": 640, "y": 370, "size": 220, "expression": "neutral", "look": [-0.7, -0.4]}]}}
```

**L3** Shows: `look_at` an element id: the pupils follow a dot flying across.
Gotcha: `look_at` on a face element takes an element id in the same scene (not a character id).

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#8fd0f5", "duration": 4, "elements": [{"type": "circle", "x": 640, "y": 420, "r": 170, "fill": "#ffcc33", "anchor": "centre"}, {"type": "face", "x": 640, "y": 430, "size": 220, "expression": "surprised", "look_at": "bug"}, {"type": "circle", "id": "bug", "x": 100, "y": 120, "r": 18, "fill": "#333333", "animate": {"x": [[0, 100], [4, 1180]], "y": [[0, 120], [2, 60], [4, 140]]}, "anchor": "centre"}]}}
```

## Keyed expressions and visemes

Request: "the robot head is neutral, then surprised, then laughs".

**L3** Shows: `expressions` keys switch the face at 1.2 s and 2.6 s, `slots` turns the brows angry at 3.4 s on their own.
Gotcha: keys are `[t, name]` lists in seconds; slots set one feature (eyes, brows, mouth) with the scene-face states (brows neutral up angry sad raised none).

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#20242c", "duration": 4, "elements": [{"type": "circle", "x": 640, "y": 360, "r": 200, "fill": "#f2c48d", "anchor": "centre"}, {"type": "face", "x": 640, "y": 370, "size": 280, "expressions": [[0, "neutral"], [1.2, "surprised"], [2.6, "laugh"]], "slots": {"brows": [[3.4, "angry"]]}}]}}
```

**L3** Shows: hand-timed mouth shapes (`lipsync.visemes`) for a sung "la la loo".
Gotcha: visemes are rest, A, E, O, U, MBP, FV, L, WQ, etc (capitals); end on `rest` or the mouth stays open.

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#20242c", "duration": 3, "elements": [{"type": "circle", "x": 640, "y": 360, "r": 200, "fill": "#f2c48d", "anchor": "centre"}, {"type": "face", "x": 640, "y": 370, "size": 280, "expression": "joy", "lipsync": {"visemes": [[0.2, "L"], [0.35, "A"], [0.8, "rest"], [1.0, "L"], [1.15, "A"], [1.6, "rest"], [1.8, "L"], [1.95, "U"], [2.6, "rest"]]}}]}}
```

## Own part sets

Request: "a robot with square LED eyes and mouth".

**L4** Shows: `save_face` saves a part set (shapes drawn round 0, 0 at `size` px per state), then a face element uses it with `parts`.
Gotcha: the default expression (neutral) needs mouth `flat` and eyes `open` (a missing one is an error naming the states the set has); blinking needs eyes `closed` and `half`; visemes you leave out keep the expression's mouth (noted); `brows: {"neutral": []}` hides the brows.

```json animate_puppets
{"action": "save_face", "face": {"name": "Panel", "size": 100, "eyes": {"open": [{"type": "rect", "x": -34, "y": -22, "w": 22, "h": 14, "fill": "#7fe3ff"}, {"type": "rect", "x": 12, "y": -22, "w": 22, "h": 14, "fill": "#7fe3ff"}], "half": [{"type": "rect", "x": -34, "y": -18, "w": 22, "h": 7, "fill": "#7fe3ff"}, {"type": "rect", "x": 12, "y": -18, "w": 22, "h": 7, "fill": "#7fe3ff"}], "closed": [{"type": "rect", "x": -34, "y": -16, "w": 22, "h": 3, "fill": "#7fe3ff"}, {"type": "rect", "x": 12, "y": -16, "w": 22, "h": 3, "fill": "#7fe3ff"}]}, "brows": {"neutral": []}, "mouth": {"flat": [{"type": "rect", "x": -20, "y": 18, "w": 40, "h": 4, "fill": "#7fe3ff"}], "rest": [{"type": "rect", "x": -20, "y": 18, "w": 40, "h": 4, "fill": "#7fe3ff"}], "A": [{"type": "rect", "x": -20, "y": 12, "w": 40, "h": 16, "fill": "#7fe3ff"}], "O": [{"type": "rect", "x": -10, "y": 12, "w": 20, "h": 16, "fill": "#7fe3ff"}]}}}
```

```json draw_custom
{"scene": {"width": 1280, "height": 720, "background": "#1b1f27", "duration": 3, "elements": [{"type": "rect", "x": 440, "y": 160, "w": 400, "h": 400, "fill": "#59606e", "r": 40}, {"type": "face", "x": 640, "y": 360, "size": 340, "parts": "Panel", "lipsync": {"text": "System ready. Hello.", "start": 0.3}}]}}
```

## The voice from edit_video

Request: "the sun says good morning out loud in the video".

**L3** Shows: an edit_video narration clip `n1` speaks; the face element's `lipsync: "n1"` times its mouth to that voice.
Gotcha: the face element names the narration clip id (a string), not the text; the clip must be in the same edit list.

```json edit_video
{"action": "save", "spec": {"title": "Morning sun", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"width": 1280, "height": 720, "background": "#8fd0f5", "duration": 4, "elements": [{"type": "circle", "x": 640, "y": 340, "r": 190, "fill": "#ffcc33", "anchor": "centre"}, {"type": "face", "x": 640, "y": 350, "size": 240, "expression": "happy", "lipsync": "n1"}]}}, "duration": 4}]}, {"kind": "audio", "clips": [{"id": "n1", "narration": "Good morning, everyone!", "start": 0.3}]}]}}
```

## Related

- [[Manual/Agent/Faces and lip sync guide]]: the face contract, errors, when to escalate.
- [[Manual/Agent/Faces examples characters]]: faces on cutout characters.
- [[Manual/Agent/Scenes and layers guide]]: drawing the shapes a face sits on.
