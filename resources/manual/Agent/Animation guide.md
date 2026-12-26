---
area: visuals
title: Animation guide
summary: "Agent guide: hub for every animation and video job: pick a route (template, recipe, scene, cutout characters, storyboard, code, cards, video timeline), climb the L1 to L4 ladder, find each guide by route and level, and chain idea, board, render, timeline and final video; every call runs as written."
aliases: [Animation hub, Making an animation, Animation levels, Animation routes, Idea to video]
---
# Animation guide

Agent guide: hub for every animation and video job: pick a route (template, recipe, scene, cutout characters, storyboard, code, cards, video timeline), climb the L1 to L4 ladder, find each guide by route and level, and chain idea, board, render, timeline and final video; every call runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/<Page>#<Section>`; by topic: `draw_custom` `about=guides`; field lists: `about=<topic>` (`scene`, `cutout`, `rig` ...).

## Procedure

1. Pick the route from what moves ([[#Pick a route]]). Several shots, two or more characters or beats, or a user who wants to steer: plan on a storyboard first ([[#The chain]]).
2. Write the L1 call of that route: names and words only, no numbers ([[#The level ladder]]).
3. Call once and read the result: Measured lines, `Report notes:`, `Notes:`, the level line (`... level Lx ... L2 adds ...`) and the preview (alt text is the call, not proof). Right: stop.
4. Wrong in one part: step up only that part, one level, in the same call; edit its `Spec file:`, then `from_workspace=<file> replace=<id>`.
5. Vector (SVG) is final. A raster render is a draft: when right, do what its `Draft render` line says (`"quality": "final"` with `replace`, or WITHOUT it when the draft is raster only because of effects) ([[Manual/Agent/Guides/Choosing the output format#L3 drafts and finals]]).
6. Into a video: the Gallery item as an `edit_video` clip, then preview and final ([[#The chain]]).
7. Built something at L4 worth keeping (rig, motion, look, effect stack, card): save it; the next call uses its name at L1.

Unsure what a field does: add it to the tiny probe call in `about=cutout`'s contract box (2 s, 6 fps) and read its Measured lines. Never edit or parse a generated file: change the call and render again.

## Pick a route

Simplest route first; each stays vector, takes looks and lets the user Adjust it.

| What moves | Route | Start at |
| --- | --- | --- |
| a diagram, chart, table or code building up | template + `animate` | [[Manual/Agent/Recipes and templates guide]] |
| a ready motion: A to B, a cycle, before / after, a counter, progress, a field of values, particles, hotspots on a picture | recipe | [[Manual/Agent/Recipes and templates guide]] |
| one figure, a set of figures, a comparison, steps, a timeline as a card | `template: "card"` | [[Manual/Agent/Guides/Making cards]] |
| a title, name strap, end card or bumper | recipe `title_card` ... | [[Manual/Agent/Guides/Title cards and blocks]] |
| characters, animals, plants or props acting (walk, chase, talk, jump) | recipe `cutout` + library assets | [[Manual/Agent/Cutout animation guide]] |
| your own drawing moving (shapes, text, icons, pictures) | `scene` | [[Manual/Agent/Scenes and layers guide]] |
| maths on screen, a simulation, a scientific plot, picture work, a Lottie or SVG file | code (python tool, then `from_workspace`) | [[Manual/Agent/Guides/Code routes]] |
| several shots planned with the user | storyboard | [[Manual/Agent/Storyboard and Adjust guide]] |
| clips, titles, music and voice in one film | video timeline (`edit_video`) | [[Manual/Agent/Guides/Editing videos]] |

Asked for "an animated SVG", "a file" or "in this chat folder"? Same table; only format and place change: the cutout or scene route with `"format": "svg"` and `"save_copy": "<name>.svg"` (one call: card + file). Hand-written SMIL / CSS only for web assets these routes cannot draw; show it with `"from_workspace": "<file>.svg"` ([[Manual/Agent/Animated SVG#Show a file in chat]]).

Two fit? The higher row. Routes nest: a cutout or scene as a board panel, any visual as a video clip, a Gallery item as a scene `{"type": "image"}`.

## The level ladder

Every route climbs the same four steps.

- L1 names: library words and defaults (`rig: "fox"`, `do: "walk"`, `to: "rabbit"`, `animate: "build"`, `effects: ["paper"]`, `look: "<name>"`). No coordinates, no seconds. Most requests end here.
- L2 numbers: px, seconds, multipliers and settings in the same fields (`at: 300`, `length: 2`, `params {stride}`, `{"kind": "glow", "radius": 20}`).
- L3 shape over time: poses, keys, paths, maths of `t`, states, layers, attach, camera keys, markers, a board's acts and motion picks.
- L4 your own: a rig, motion clip, scene spec file, card method, effect stack, look, python script or whole board. Save it, and it becomes an L1 name.

## Route by level

Each line: the page for that route, then its section for each level.

- Cutout characters: L1 [[Manual/Agent/Cutout animation guide#L1 names only]]; L2 [[Manual/Agent/Cutout animation guide#L2 numbers]]; L3 [[Manual/Agent/Cutout animation guide#L3 poses, keys and paths]]; L4 [[Manual/Agent/Cutout animation guide#L4 own rig and motion]]; mixing [[Manual/Agent/Cutout animation guide#Mixing levels]].
- Library assets (styles, variants, props, shadow): L1 [[Manual/Agent/Guides/Using library assets#L1 find items]]; L2 [[Manual/Agent/Guides/Using library assets#L2 ground shadow and numbers]]; L3 [[Manual/Agent/Guides/Using library assets#L3 attach props]]; L4 [[Manual/Agent/Guides/Using library assets#L4 change or add items]], new items [[Manual/Agent/Guides/Making assets]].
- Actions and rooms: reach, give, grip, carry, throw, stroke [[Manual/Agent/Guides/Making actions#Primitives]], verbs by name [[Manual/Agent/Guides/Making actions#Verbs]], new verbs [[Manual/Agent/Guides/Making actions#Building a verb]]; room sets [[Manual/Agent/Guides/Making interiors#Using a set]], new sets [[Manual/Agent/Guides/Making interiors#Building a set]].
- Rigs and motions: L1 [[Manual/Agent/Rigs and motion guide#L1 library rigs and motions]]; L2 [[Manual/Agent/Rigs and motion guide#L2 params and numbers]]; L3 [[Manual/Agent/Rigs and motion guide#L3 recolour a library asset]]; L4 [[Manual/Agent/Building rigs and motions guide#L4 build a rig]], [[Manual/Agent/Building rigs and motions guide#L4 write a motion clip]]; from a picture or video [[Manual/Agent/Auto-rig and motion from video guide]].
- Templates and recipes: L1 [[Manual/Agent/Recipes and templates guide#L1 recipes by name]]; L2 [[Manual/Agent/Recipes and templates guide#L2 numbers and timing]]; L3 [[Manual/Agent/Recipes and templates guide#L3 paths, formulas and pictures]]; L4 [[Manual/Agent/Recipes and templates guide#L4 your own data]].
- Cards: L1 [[Manual/Agent/Guides/Making cards#L1 data only]]; L2 [[Manual/Agent/Guides/Making cards#L2 variant and params]]; L3 [[Manual/Agent/Guides/Making cards#L3 layout and motion]]; L4 [[Manual/Agent/Guides/Making cards#L4 saved cards]], [[Manual/Agent/Guides/Card methods of your own]].
- Titles: L1 [[Manual/Agent/Guides/Title cards and blocks#L1 one call by name]]; L2 [[Manual/Agent/Guides/Title cards and blocks#L2 look, palette, logo, timing]]; L3 [[Manual/Agent/Guides/Title cards and blocks#L3 layers for a video]]; L4 [[Manual/Agent/Guides/Title cards and blocks#L4 a series from one template]].
- Scene: L1 [[Manual/Agent/Scenes and layers guide#L1 a still drawing]]; L2 [[Manual/Agent/Scenes and layers guide#L2 keys and easing]]; L3 [[Manual/Agent/Scenes and layers guide#L3 maths, paths, states and joints]]; L4 [[Manual/Agent/Scenes and layers guide#L4 own data and files]].
- Storyboard: L1 [[Manual/Agent/Storyboard and Adjust guide#L1 seed, read and render]]; L2 [[Manual/Agent/Storyboard blocks and ops guide#L2 add, edit and arrange blocks]]; L3 [[Manual/Agent/Storyboard and Adjust guide#L3 poses, acts, motion, layers, attach]]; L4 [[Manual/Agent/Storyboard blocks and ops guide#L4 a whole board]].
- Board to video: L1 [[Manual/Agent/Storyboard to video guide#L1 the board's draft]]; L2 [[Manual/Agent/Storyboard to video guide#L2 rendered panels as clips]]; L3 [[Manual/Agent/Storyboard to video guide#L3 titles, voice and timing on top]]; L4 [[Manual/Agent/Storyboard to video guide#L4 your own scenes per clip]].
- Video timeline: L1 [[Manual/Agent/Guides/Editing videos#L1 save, preview, final]]; L2 [[Manual/Agent/Guides/Editing videos#L2 edit beside the user]]; L3 [[Manual/Agent/Guides/Editing videos#L3 several videos, from a storyboard, back from the Gallery]]; L4 [[Manual/Agent/Guides/Editing videos#L4 effects, inline visuals, helpers, hand-off]].
- Video sound: L1 [[Manual/Agent/Video sound and captions guide#L1 music, narration, sound effects]]; L2 [[Manual/Agent/Video sound and captions guide#L2 volume, fades, ducking, trims, loudness]]; L3 [[Manual/Agent/Video sound and captions guide#L3 beats, markers, time references]]; L4 [[Manual/Agent/Video sound and captions guide#L4 volume keys, voices, captions, scene sounds]].
- Code: L1 [[Manual/Agent/Guides/Code routes#L1 frames from a few lines]]; L2 [[Manual/Agent/Guides/Code routes#L2 numbers]]; L3 [[Manual/Agent/Guides/Code routes#L3 values over time]]; L4 [[Manual/Agent/Guides/Code routes#L4 your own pipeline]]; maths [[Manual/Agent/Guides/Manim route]]; libraries [[Manual/Agent/Manim]], [[Manual/Agent/Manim objects]], [[Manual/Agent/Manim graphs and 3D]], [[Manual/Agent/Matplotlib animation]], [[Manual/Agent/NumPy simulation]], [[Manual/Agent/Pillow]], [[Manual/Agent/outis_anim helpers]]; files [[Manual/Agent/Animated SVG]], [[Manual/Agent/Lottie and SVG animation]].

On any route (add to the call; same ladder):

- Layers and draw order: L1 [[Manual/Agent/Layers and stacking guide#L1 names and neighbours in a scene]]; L2 [[Manual/Agent/Layers and stacking guide#L2 declared layers and their numbers]]; L3 [[Manual/Agent/Layers and stacking guide#L3 effects, hidden layers and groups]]; cutout depth planes [[Manual/Agent/Layers and stacking guide#Cutout planes]]; boards and tracks [[Manual/Agent/Layers and stacking guide#Storyboard and video]].
- Positions, units and turns: the one convention (frame, units, anchor, rotation, depth, time) [[Manual/Agent/Coordinates and placement guide]]; cutout, board and clip boxes [[Manual/Agent/Character and board placement guide]]; gradients, backgrounds, text, old documents [[Manual/Agent/Placement details guide]].
- Effects and drawing styles: L1 [[Manual/Agent/Effects and style guide#L1 names on the frame]]; L2 [[Manual/Agent/Effects and style guide#L2 every effect and its settings]]; L3 [[Manual/Agent/Effects and style guide#L3 keys and rack focus]]; L4 [[Manual/Agent/Effects and style guide#L4 saved stacks]].
- Camera and sound sync: L1 [[Manual/Agent/Camera and sound guide#L1 follow and framing]]; L2 [[Manual/Agent/Camera and sound guide#L2 camera numbers]]; L3 [[Manual/Agent/Camera and sound guide#L3 camera keys and cuts]], [[Manual/Agent/Camera and sound guide#Times on the beat]].
- Faces and talking: L1 [[Manual/Agent/Faces and lip sync guide#L1 talking characters]]; L2 [[Manual/Agent/Faces and lip sync guide#L2 blinks, gaze and colours]]; L3 [[Manual/Agent/Faces and lip sync guide#L3 keyed changes]]; L4 [[Manual/Agent/Faces and lip sync guide#L4 your own expressions and faces]].
- Jumps, attach and IK: L1 [[Manual/Agent/IK and physics guide#L1 jumps on cutout beats]]; L2 [[Manual/Agent/IK and physics guide#L2 and L3 numbers, times and targets]]; L3 [[Manual/Agent/IK and physics guide#L3 attach]], [[Manual/Agent/IK and physics guide#L3 IK on joint chains]].
- Looks: L1 [[Manual/Agent/Guides/Looks and saved templates#L1 by name]]; L2 [[Manual/Agent/Guides/Looks and saved templates#L2 a mix of parts]]; L3 [[Manual/Agent/Guides/Looks and saved templates#L3 save a look]]; L4 [[Manual/Agent/Guides/Looks and saved templates#L4 saved templates]].
- Output format: L1 [[Manual/Agent/Guides/Choosing the output format#L1 auto]]; L2 [[Manual/Agent/Guides/Choosing the output format#L2 asking for a format]]; L3 [[Manual/Agent/Guides/Choosing the output format#L3 drafts and finals]]; L4 [[Manual/Agent/Guides/Choosing the output format#L4 Lottie, MP4 and exports]].
- Saved items: [[Manual/Agent/Guides/Organising the Studio library]].

## The chain

Each step leaves a chat card the user can open; the calls run in order.

1. Idea to board: seed it with the draw_custom call you plan (L1 words); the storyboard card shows its panels.

```json manage_storyboard
{"action": "seed", "storyboard": "chase", "title": "Fox and rabbit", "visual": {"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}]}}
```

2. Steer it: the user drags and poses on the board; you read their edits (`changes`, `read`) and change it with ops, passing the board `version` (panel 1 `act` = how the fox gets to its panel 2 box).

```json manage_storyboard
{"action": "update", "storyboard": "chase", "version": "<version>", "ops": [{"op": "duplicate_panel", "panel": 1}, {"op": "edit", "panel": 2, "block": "fox", "dx": 280}, {"op": "edit", "panel": 1, "block": "fox", "act": {"do": "gallop"}}]}
```

3. Render: the whole board as one animation (`"chase#2"` = one panel). The result is a Gallery item and a visual card (Adjust, Open).

```json draw_custom
{"storyboard": "chase"}
```

4. Timeline: the render as a clip, with a name strap on a track above it (later tracks draw on top).

```json edit_video
{"action": "save", "video": "chase", "spec": {"title": "Fox and rabbit", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "name": "Story", "clips": [{"src": "gallery:<gallery_id>", "duration": 6}]}, {"kind": "animation", "name": "Titles", "clips": [{"visual": {"tool": "make_graphic", "recipe": "lower_third", "title": "The fox"}, "start": 1, "duration": 3}]}]}}
```

5. Preview, `status` `wait=60` (returns when it ends; no sleep loops), then final:

```json render_video
{"action": "render", "video": "chase", "mode": "preview"}
```

`mode=final` renders full size into the Gallery's Videos album (edit list beside it) and names its Gallery id, to post in chat or embed in a wiki page. Sound, voice and captions go on their own tracks ([[Manual/Agent/Video sound and captions guide]]). Later changes: the board again (seed it from the video) or `open` the final on a timeline ([[Manual/Agent/Storyboard to video guide#Round trips]]).

Short cuts: one shot needs no board (step 3 with the route's own call); a still or a loop for chat stops at step 3; `edit_video` `storyboard="chase"` (the board's draft) checks timing before rendering.

## When to escalate

- Step up when the result is wrong in a way the current level cannot say: a place in words is too coarse (L2), a pose or route over time (L3), something the library lacks (L4).
- Step up one part only, the rest at L1 (one L3 beat in an L1 call is normal; the result names the highest level).
- Change route instead of level when the route itself is wrong: shapes drawn by hand inside a cutout (a scene element), a character inside a scene (a cutout), maths in a scene (Manim), a timeline crammed into one visual (`edit_video`).
- Ask the user (or seed a board) before unasked L4 work.
- Spoken lines: plan their display as a point ("lines as bubbles on the speaker", the default). Ask how they show only when it matters: several speakers plus narration, or the request hints at a style (subtitles, comic). Never ask the obvious.

## Errors and stepping down

- Errors name the field, the allowed values and the level that can say it: copy the fix.
- A failing L2 to L4 call: go back to L1 names and keep the higher-level field only on the one part that needs it; cutout errors add `Simpler: return to L1 ... L1 example: ...`.
- `Unknown template '<x>'`: wrong route word; this page picks the route.
- A version conflict on a board or edit list: `read` / `get`, redo the change, save with that version.
- A clip fails in a video: render it alone with `draw_custom`, fix it, then the video.

## Related

- [[Manual/Agent/Cutout animation guide]]: characters acting, beats by level, finishing.
- User side: [[Manual/Storyboard]], [[Manual/Video timeline]].
