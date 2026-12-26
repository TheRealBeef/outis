---
area: visuals
title: Storyboard to video guide
summary: "Agent guide: take a scene from a storyboard to a finished video, by level (L1 the board's draft edit list, L2 rendered panels as clips, L3 titles, voice and timing on top, L4 your own scenes per clip), with the chat cards each step shows, round trips back to the board and the errors; every call runs as written."
aliases: [Storyboard to video, Board to timeline, Animation to video, Scene to final video]
---
# Storyboard to video guide

Agent guide: take a scene from a storyboard to a finished video, by level (L1 the board's draft edit list, L2 rendered panels as clips, L3 titles, voice and timing on top, L4 your own scenes per clip), with the chat cards each step shows, round trips back to the board and the errors; every call runs as written.

The chain: plan, board (manage_storyboard), animation (draw_custom), timeline (edit_video), preview, final. Board keys: [[Manual/Agent/Storyboard blocks and ops guide]]; timeline fields: [[Manual/Agent/Guides/Editing videos]]. Read one section: `find_wiki` action `read`, target `Manual/Agent/Storyboard to video guide#<Section>`.

## Procedure

1. Seed a board from the plan and let the user steer it (L1 of [[Manual/Agent/Storyboard and Adjust guide]]).
2. Render the animation from the board: `draw_custom` `storyboard="<id>"` (all panels as one animation: blocks or characters they share move between panels; panels that share nothing, such as a Manim render then a card, play one after another, each its panel's length with a cut between, an animated Gallery item playing its own frames) or `"<id>#<panel>"` (one beat). Each render is a Gallery item.
3. Put it on a timeline: L1 `edit_video` `storyboard="<id>"` drafts an edit list (one clip per panel); L2 build the edit list from your rendered Gallery items instead.
4. Add titles, narration, music and sound effects on their own tracks (L3).
5. `render` `mode=preview`, check it once with `status`, then `mode=final` (the Gallery's Videos album, edit list kept beside it).
6. Changes later: back to the board (seed it from the video) or `open` the final's edit list on a timeline again.

Chat cards: every storyboard call (and every draw_custom / edit_video call with `storyboard`) shows the storyboard card (panel thumbnails, Open, the board's name; it follows later edits and says when it is newer than what you showed). Every edit_video save, get or open and every render_video render shows the timeline card (a sketch of the tracks, length, Open timeline). The user steers from those cards; you read their edits with `changes` and `get`.

## L1 the board's draft

Seed the board (here a cutout plan) and add a second beat:

```json manage_storyboard
{"action": "seed", "storyboard": "film", "title": "Fox and rabbit", "visual": {"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}]}}
```

```json manage_storyboard
{"action": "update", "storyboard": "film", "version": "<version>", "ops": [{"op": "duplicate_panel", "panel": 1}, {"op": "edit_panel", "panel": 2, "duration": 3}, {"op": "edit", "panel": 1, "block": "fox", "act": {"do": "walk", "speed": "slow"}}, {"op": "edit", "panel": 2, "block": "fox", "dx": 280}]}
```

A seeded cutout keeps its beats with its panel: that panel rendered alone (`storyboard="film#1"`, or a one-panel board) replays them, a moved character block starting where the board puts it. Across several panels each panel is a keyframe instead. Render the whole board as one animation (poses and places are keyframes, acts play between panels):

```json draw_custom
{"storyboard": "film"}
```

The board's own draft edit list (one animation clip per panel in order, each its panel's length; blocks linked to video files become video clips under it, at their boxes: `x`, `y` (top-left), `w`, `h` in px of the video's 1920 x 1080 frame (scaled from the board's frame when it differs), the block's rotation as `rotate` (+ = clockwise), a block covering the board filling the frame; a portrait board gets the shorts preset and a 1080 x 1920 frame):

```json edit_video
{"action": "save", "video": "film-draft", "storyboard": "film"}
```

The draft draws each panel's blocks as rough stand-ins (character panels too), so it is a timing check, not the film. `validate` / `render` take `storyboard` the same way (render saves the draft first). Notes and groups are reported as `guidance, not drawn`.

## L2 rendered panels as clips

Joining separate visuals (a Manim plot, then a card): seed the board from each Gallery item in order (`gallery_id`; python frames and Manim come in as one picture block), let the user steer, then render the board (`draw_custom` `storyboard="<id>"` plays them in order) or put the items (or each panel's render) on one track in that order. A card for a video takes `"width": 1920, "height": 1080` (its own default is a wide strip).

Use the render from L1 (or one render per panel: `draw_custom` `storyboard="film#2"`) as clips. A new video id makes another timeline beside the draft:

```json edit_video
{"action": "save", "video": "film", "spec": {"title": "Fox and rabbit", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "name": "Story", "clips": [{"src": "gallery:<gallery_id>", "duration": 8, "fade_in": 0.5}]}]}}
```

- `media` lists every Gallery item and folder file of this chat or project with the id to use as `src`.
- A clip's `duration` sets its length; an animated Gallery item shorter than that holds its last frame (`loop: true` repeats it).
- Panel renders in a row: one clip each on the same track, `transition {type: "crossfade", duration: 0.5}` on the later one (leave its `start` out and it overlaps for you).

## L3 titles, voice and timing on top

Tracks are layers: a later track draws over an earlier one. Get the version, then save the timeline with a name strap over the action, a narration line and a sound effect (title blocks: [[Manual/Agent/Guides/Title cards and blocks]]; sound: [[Manual/Agent/Video sound and captions guide]]):

```json edit_video
{"action": "get", "video": "film"}
```

```json edit_video
{"action": "save", "video": "film", "version": "<version>", "spec": {"title": "Fox and rabbit", "preset": "yt_1080p30", "markers": [{"t": 3.5, "kind": "cue", "label": "pounce"}], "tracks": [{"kind": "animation", "name": "Story", "clips": [{"src": "gallery:<gallery_id>", "duration": 8, "fade_in": 0.5}]}, {"kind": "animation", "name": "Titles", "clips": [{"visual": {"tool": "make_graphic", "recipe": "lower_third", "title": "The fox", "subtitle": "Always hungry"}, "start": 1, "duration": 4}]}, {"kind": "audio", "clips": [{"narration": "The fox has spotted its lunch.", "start": 0.5}, {"src": "sfx:whoosh", "start": {"marker": "pounce"}}]}]}}
```

Then preview, check with `status` `wait=60` (it returns when the render ends; no sleep loops), and render the final:

```json render_video
{"action": "render", "video": "film", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "film", "wait": 60}
```

The status line reads `job <id> preview: running; ...` (progress, fps, time left) or `done; preview ready in the timeline window`. `mode=final` renders full size into the Gallery's Videos album and names its Gallery id; `cancel` stops a render.

## L4 your own scenes per clip

- An animation clip takes draw_custom arguments under `visual` (flat: `{"visual": {...}, "duration": 6}`); a scene there hears the timeline's markers (`{"beat": n}` counts from the clip's start) and its `sounds [{t, sfx}]` become an `Animation sounds` track.
- A panel drawn with your own scene first: `draw_custom` with `storyboard="film#2"` and `scene` (elements named like blocks follow the board), then that item as the clip.
- Manim: render with the python tool (`outis_anim.manim_render(..., transparent=True)`) and use the `.mov` as a video clip `src` ([[Manual/Agent/Guides/Manim route]]).

```json edit_video
{"action": "save", "video": "teaser", "spec": {"title": "Teaser", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "draw_custom", "scene": {"duration": 3, "background": "#1f2430", "elements": [{"type": "text", "id": "t", "text": "Coming soon", "x": "centre", "y": "middle", "anchor": "centre", "size": 108, "colour": "#ebcb8b", "animate": {"opacity": [[0, 0], [0.6, 1]]}}], "sounds": [{"t": 0.2, "sfx": "whoosh"}]}}, "duration": 3}]}]}}
```

## Round trips

- Back to the board: seed a board from a timeline (one panel per clip of the first picture track; text and upper clips that overlap it become blocks linked `clip:<id>`), re-plan, then draft or rebuild the timeline.

```json manage_storyboard
{"action": "seed", "storyboard": "film-cut", "video": "film"}
```

- A final render back on a timeline: `{"action": "open", "gallery_id": "<the final's Gallery id>"}` (same video id, or `<id>-2` when that timeline now holds something else).
- One panel re-planned from a new render: `seed` with `panel` and `gallery_id` (or `visual`) replaces that panel and keeps its id.

## When to escalate

- L1 draft is enough to check order and lengths with the user. Step to L2 as soon as the animation itself should be in the video.
- L3 when the video needs words, voice, music or cues; keep the animation untouched and layer them on tracks.
- L4 only for a clip no board or recipe can draw; everything else stays on the board, where the user can steer it.

## Errors and stepping down

- `give spec or storyboard, not both: storyboard makes a draft edit list; then get + save your refined one`: draft first, then edit.
- `storyboard 'film': none in this chat (manage_storyboard action=list)`: wrong id, or the board lives in the project (`project`).
- `This edit list changed since you read it (now version <v>)`: `get`, redo your change on that, save with its version.
- `No length for clip c2; set duration: 5 on clip c2 (seconds), ...` (at render): a clip whose length the render cannot measure needs `duration`.
- `tracks[0].clips[0]: clip fields are flat: {"visual": {...draw_custom args}, "duration": 8}, not {"animation": {"visual": ...}}`.
- A clip render fails: render that panel alone with `draw_custom` (its error names the block), fix it on the board, render again; or drop back to the L1 draft for that panel.

```json edit_video error
{"action": "save", "video": "film", "storyboard": "film", "spec": {"tracks": []}}
```

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Storyboard and Adjust guide]], [[Manual/Agent/Storyboard blocks and ops guide]].
- [[Manual/Agent/Guides/Editing videos]], [[Manual/Agent/Video sound and captions guide]], [[Manual/Agent/Guides/Title cards and blocks]].
- [[Manual/Agent/Cutout animation guide]] (cutout), [[Manual/Agent/Camera and sound guide]] (beats and markers inside a scene).
- User side: [[Manual/Storyboard]], [[Manual/Video timeline]].
- [[Manual/Agent/Storyboard examples seed and render]], [[Manual/Agent/Storyboard examples blocks and ops]]: verified examples, one feature each, by level.
- [[Manual/Agent/Video examples timeline]], [[Manual/Agent/Video examples layers and delivery]], [[Manual/Agent/Video examples sound and captions]]: verified examples, one feature each, by level.
