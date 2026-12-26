---
area: visuals
title: Storyboard examples seed and render
summary: "Verified manage_storyboard examples to copy, one feature each, by level: seed a cutout plan and render it, read one panel and the user's changes, join Gallery items on a board, seed from a script, your own scene on a panel, the board's draft edit list, copies, restoring an earlier version, and a board from a video."
aliases: [Storyboard examples, Board examples, manage_storyboard examples]
---
# Storyboard examples seed and render

Verified manage_storyboard examples to copy, one feature each, by level: seed a cutout plan and render it, read one panel and the user's changes, join Gallery items on a board, seed from a script, your own scene on a panel, the board's draft edit list, copies, restoring an earlier version, and a board from a video.

Each section is one request raised a level at a time (the level ladder: [[Manual/Agent/Animation guide#The level ladder]]); every call ran as written, in order, and its frames were looked at; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Copy `<version>` and `<gallery_id>` from the result before. Read one section: `find_wiki` action `read`, target `Manual/Agent/Storyboard examples seed and render#<Section>`. Ops, layers, attach and characters on a board: [[Manual/Agent/Storyboard examples blocks and ops]]. The guide: [[Manual/Agent/Storyboard and Adjust guide]].

## Seed a cutout plan and render it

Request: "Plan a short scene: a fox creeps up on a rabbit in a meadow, then pounces."

**L1** Shows: the draw_custom call you would make becomes a one-panel board (one block per character, its beats kept).
Gotcha: seed before rendering when the user wants to steer; render the board, not the cutout call again.

```json manage_storyboard
{"action": "seed", "storyboard": "chase", "title": "Fox and rabbit", "visual": {"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": "right", "facing": "left"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}, {"who": "rabbit", "do": "nod"}]}}
```

**L1** Shows: the board rendered as one animation (a seeded cutout panel replays its beats).
Gotcha: `storyboard` alone; no `recipe` or `characters` beside it.

```json draw_custom
{"storyboard": "chase"}
```

**L2** Shows: a second panel by numbers: `duplicate_panel` keeps the block ids, so the fox's new box is a move; panel lengths in seconds.
Gotcha: pass the `version` the last result gave; a move is `edit` with `dx`, never an op called `move`.

```json manage_storyboard
{"action": "update", "storyboard": "chase", "version": "<version>", "ops": [{"op": "duplicate_panel", "panel": 1}, {"op": "edit_panel", "panel": 1, "duration": 2}, {"op": "edit_panel", "panel": 2, "title": "Pounce", "duration": 2}, {"op": "edit", "panel": 2, "block": "fox", "dx": 700}]}
```

**L3** Shows: how the fox gets there: an `act` on panel 1 plays from panel 1 to panel 2 (a slow walk takes steps); the rabbit holds a cowering pose in panel 2.
Gotcha: an in-place motion (stalk, look_around, wave) as the act glides the character; use walk, run, hop or gallop to travel.

```json manage_storyboard
{"action": "update", "storyboard": "chase", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "fox", "act": {"do": "walk", "speed": "slow"}}, {"op": "edit", "panel": 2, "block": "rabbit", "pose": {"ear_l": 50, "ear_r": 55, "head": 15}, "act": "cower"}]}
```

```json draw_custom
{"storyboard": "chase"}
```

## Read one panel and the user's changes

Request: "I moved the rabbit on the board; have a look."

**L1** Shows: the whole board: one JSON line per panel with blocks (boxes `[x, y, w, h]` px), timing and the `version`.
Gotcha: read before every write; the board is the user's too.

```json manage_storyboard
{"action": "seed", "storyboard": "intro", "title": "Product intro", "visual": {"scene": {"duration": 3, "background": "#101820", "elements": [{"type": "text", "id": "head", "text": "Meet Outis", "x": "centre", "y": 300, "anchor": "centre", "size": 96, "colour": "#ebcb8b", "animate": {"opacity": [[0, 0], [0.8, 1]]}}, {"type": "rect", "id": "card", "x": 660, "y": 520, "w": 600, "h": 300, "fill": "#2e3440", "radius": 24}]}}}
```

```json manage_storyboard
{"action": "read", "storyboard": "intro"}
```

**L2** Shows: one panel by number with a wireframe picture for a model that sees images.
Gotcha: `"<id>#<n>"` picks the panel; `preview` adds the picture, not more text.

```json manage_storyboard
{"action": "read", "storyboard": "intro#1", "preview": true}
```

**L3** Shows: only what changed since your last read or write, one line per change.
Gotcha: `none` means nothing changed; do not re-read the whole board to diff it yourself.

```json manage_storyboard
{"action": "changes", "storyboard": "intro"}
```

## Join Gallery items on a board

Request: "Put the sales chart and then the closing card into one clip."

**L1** Shows: two finished Gallery items as panels in order; the board render plays them one after another.
Gotcha: each `seed` with `gallery_id` adds a panel at the end; the second seed passes the board's `version`.

```json make_graphic
{"template": "bar", "categories": ["Q1", "Q2", "Q3", "Q4"], "values": [12, 18, 15, 24], "y_label": "Sales (k)", "title": "Sales by quarter", "animate": "grow", "width": 1280}
```

```json manage_storyboard
{"action": "seed", "storyboard": "report", "title": "Quarterly report", "gallery_id": "<gallery_id>"}
```

```json make_graphic
{"recipe": "title_card", "title": "Thank you", "subtitle": "Questions welcome", "width": 1280, "height": 720}
```

```json manage_storyboard
{"action": "seed", "storyboard": "report", "gallery_id": "<gallery_id>", "version": "<version>"}
```

```json draw_custom
{"storyboard": "report"}
```

**L2** Shows: panel lengths set the clip's timing (the chart 4 s, the card 3 s).
Gotcha: an animated item shorter than its panel holds its last frame.

```json manage_storyboard
{"action": "update", "storyboard": "report", "version": "<version>", "ops": [{"op": "edit_panel", "panel": 1, "duration": 4}, {"op": "edit_panel", "panel": 2, "duration": 3}]}
```

```json draw_custom
{"storyboard": "report"}
```

## Seed from a script

Request: "Plan the Manim intro with me before rendering it."

**L1** Shows: a Manim script seeds one panel per `play()` beat, its mobjects as blocks.
Gotcha: write the script first; `from` is a file in this chat's folder and `scene` the class name.

```python
open("hello.py", "w").write('''from manim import *

class Hello(Scene):
    def construct(self):
        title = Text("Hello").to_edge(UP)
        ring = Circle(color=BLUE)
        self.play(Write(title))
        self.play(Create(ring))
        self.play(ring.animate.shift(RIGHT * 2))
        self.wait(1)
''')
```

```json manage_storyboard
{"action": "seed", "storyboard": "hello", "from": "hello.py", "scene": "Hello"}
```

**L2** Shows: the seeded panels read back as beats with the mobjects' boxes.
Gotcha: blocks a static read could not follow carry `guessed`; the result's dry-run line (python tool) measures them.

```json manage_storyboard
{"action": "read", "storyboard": "hello"}
```

## Your own scene on a panel

Request: "Use the board's layout, but draw the title my way."

**L1** Shows: a board of plain blocks rendered as is: each block a stand-in.
Gotcha: the board is a sketch; stand-ins are for timing and layout, not the finished look.

```json manage_storyboard
{"action": "new", "storyboard": "launch", "title": "Launch", "width": 1280, "height": 720, "panels": [{"title": "Hook", "duration": 3, "blocks": [{"id": "head", "kind": "text", "label": "Ship faster", "x": "centre", "y": 120, "anchor": "top", "w": 900, "h": 140, "style": {"emphasis": "high"}}, {"id": "box", "kind": "shape", "label": "Demo", "x": 340, "y": 330, "w": 600, "h": 300, "style": {"colour": "accent"}}]}]}
```

```json draw_custom
{"storyboard": "launch#1"}
```

**L4** Shows: your scene's element `head` takes the block's place and order; `storyboard_exact` puts it on the box.
Gotcha: blocks your scene leaves out are listed `not drawn yet`; give every block an element or accept the list.

```json draw_custom
{"storyboard": "launch#1", "storyboard_exact": true, "scene": {"width": 1280, "height": 720, "duration": 3, "background": "#101820", "elements": [{"id": "head", "type": "text", "text": "Ship faster", "x": 640, "y": 120, "anchor": "top", "size": 88, "colour": "#ebcb8b", "animate": {"opacity": [[0, 0], [0.6, 1]]}}, {"id": "box", "type": "rect", "x": 340, "y": 330, "w": 600, "h": 300, "fill": "#2e3440", "radius": 24}]}}
```

## The board's draft edit list

Request: "Check the timing as a video before we polish."

**L1** Shows: `edit_video` with `storyboard` drafts one clip per panel, each its panel's length.
Gotcha: `spec` and `storyboard` together are refused: draft first, then `get` and `save` your refined list.

```json manage_storyboard
{"action": "new", "storyboard": "steps", "title": "Three steps", "panels": [{"title": "Plan", "duration": 2, "blocks": [{"id": "t", "kind": "text", "label": "1. Plan", "x": "centre", "y": "middle", "anchor": "centre", "w": 900, "h": 160}]}, {"title": "Build", "duration": 2, "blocks": [{"id": "t", "kind": "text", "label": "2. Build", "x": "centre", "y": "middle", "anchor": "centre", "w": 900, "h": 160}]}, {"title": "Ship", "duration": 2, "blocks": [{"id": "t", "kind": "text", "label": "3. Ship", "x": "centre", "y": "middle", "anchor": "centre", "w": 900, "h": 160}]}]}
```

```json edit_video
{"action": "save", "video": "steps-draft", "storyboard": "steps"}
```

**L2** Shows: the draft rendered as a small preview and waited on once.
Gotcha: `status` with `wait` returns when the render ends; no sleep loops.

```json render_video
{"action": "render", "video": "steps-draft", "mode": "preview"}
```

```json render_video
{"action": "status", "video": "steps-draft", "wait": 120}
```

## Copies and history

Request: "Keep this version and try a bolder one."

**L1** Shows: `save_as` copies the whole board with its own history.
Gotcha: edit the copy by its new name; the original stays as it was.

```json manage_storyboard
{"action": "save_as", "storyboard": "steps", "name": "steps-bold"}
```

**L2** Shows: the copy changed; the original keeps its own history.
Gotcha: pass the copy's `version`; the last 40 versions of each board are kept.

```json manage_storyboard
{"action": "read", "storyboard": "steps-bold"}
```

```json manage_storyboard
{"action": "update", "storyboard": "steps-bold", "version": "<version>", "ops": [{"op": "edit", "panel": 1, "block": "t", "style": {"emphasis": "high", "colour": "accent"}}]}
```

## Restore an earlier version

Request: "The bold version was worse; go back."

**L1** Shows: `history` lists the earlier versions, newest first, with when and how big.
Gotcha: the user's edits are versions too; read the list before picking one.

```json manage_storyboard
{"action": "history", "storyboard": "steps-bold"}
```

**L2** Shows: `restore` brings an earlier version back; nothing is lost: `history` now lists the bold one too.
Gotcha: `to` is the version to bring back, `version` the current one (a stale current version is refused).

```json manage_storyboard
{"action": "restore", "storyboard": "steps-bold", "to": "<previous_version>", "version": "<version>"}
```

```json manage_storyboard
{"action": "history", "storyboard": "steps-bold"}
```

## A board from a video

Request: "Re-plan the edit we made as panels."

**L1** Shows: `seed` with `video` makes one panel per clip of the first picture track; text clips over it become linked blocks.
Gotcha: give the edit list id (`video`), not a Gallery id; a Gallery video is `gallery_id`.

```json edit_video
{"action": "save", "video": "promo", "spec": {"title": "Promo", "preset": "yt_1080p30", "tracks": [{"kind": "animation", "clips": [{"visual": {"tool": "make_graphic", "recipe": "title_card", "title": "New release", "width": 1920, "height": 1080}, "duration": 3}, {"visual": {"tool": "make_graphic", "recipe": "end_card", "title": "Out now"}, "duration": 3}]}, {"kind": "text", "clips": [{"text": "Version 2", "style": "caption", "start": 0.5, "duration": 2}]}]}}
```

```json manage_storyboard
{"action": "seed", "storyboard": "promo-plan", "video": "promo"}
```

## Related

- [[Manual/Agent/Storyboard examples blocks and ops]]: ops, layers, attach and characters by level.
- [[Manual/Agent/Storyboard and Adjust guide]], [[Manual/Agent/Storyboard to video guide]].
- [[Manual/Agent/Video examples timeline]]: the edit list after the board.
