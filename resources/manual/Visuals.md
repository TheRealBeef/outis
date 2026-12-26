---
area: visuals
title: Visuals
summary: "Charts, diagrams, cards, drawings and concept animations rendered on the server as WebP by the visual tools (saved to the Gallery), plus Mermaid diagrams, math and runnable code blocks in chat."
size_goal_exceeded: "the Manim route, codes and the annotate recipe joined a page already at the goal; every visual route reads best on one page (2026-11-28)."
---
# Visuals

Charts, diagrams, cards, drawings and concept animations rendered on the server as WebP by the visual tools (saved to the Gallery), plus Mermaid diagrams, math and runnable code blocks in chat.

## What it is

- Visual tools (agent): `make_graphic` renders a typed template (charts, diagrams, cards, codes), Mermaid or a ready recipe; `draw_custom` a scene (the agent's own drawing, still or animated), storyboard, raw SVG or frames from the workspace; `animate_puppets` characters acting (cutout); `find_visual` lists, searches and organises saved items and Gallery visuals. Each renders to a WebP image on the server (PNG when asked). No image model, no paid API. Image saved into the wiki media folder (default `Attachments/`; the Gallery lists it) with its form beside it (`<file>.visual.json`), so Studio > Create or Edit with agent can change it ([[Manual/Studio create]]).
- Templates in 3 groups:
  - Cards: ways of presenting information. `template: "card"` lets your data pick the method and its layout; or name one: `figure`, `figures`, `compare`, `ranking`, `steps`, `timeline`, `breakdown`, `trend`, `change`, `tradeoff`, `definition`, `quote`, `callout`, `profile`, `matrix`, `outline`, `relations`, `checklist`, `digest`, `cover`; plus `code` (QR, Data Matrix, barcodes). Each method has structural variants (layout, emphasis, orientation, chart or not); colours, fonts and motion come from the style or look.
  - Diagrams: `flowchart`, `sequence`, `mindmap`, `tree` (org chart), `network`.
  - Charts: `bar`, `line`, `pie`, `scatter`, `table`.
- Charts and tables can read their numbers from a file or document (`data`): the server reads them, the model never copies them.
- Scenes: rectangles, circles, lines, arrows, paths, text, app icons, Gallery images and groups, in theme colours; animated with keyframes (move, fade, scale, turn, recolour, draw a line on, type text out) into an animated WebP that loops.
- Raw SVG: for strong models; checked and refused when unsafe, frames joined into an animation.
- Chat Markdown also draws: ` ```mermaid ` fences (Mermaid, dark theme, loaded on first use) and math (KaTeX: `$...$`, `$$...$$`, `\(...\)`, `\[...\]`).

## Where in the UI

- Chat: tool row with bar-chart icon; result shows image inline. Tool icon links "Open image" (Gallery).
- Gallery: every visual stored there, tags `visual,<template>` (plus `animation` when it moves), model `make_visual:<template>` (`make_visual:scene`, `make_visual:svg`). Create tab makes and edits templates without the agent: [[Manual/Studio create]]. A scene or SVG has no form: its Edit opens Edit with agent.
- Wiki: the file is in the wiki media folder; with `wiki_page` it is also embedded as `![[file]]` at end of that page.
- Code blocks in chat: Run button (play icon) on `html`, `javascript`/`js`, `python`/`py`, `bash`/`sh`; Copy button on all.

## What you can do

### Ask for a visual

- Ask in chat: "bar chart of these numbers", "flowchart of the login flow", "org chart", "KPI card for Q3". Agent uses `make_graphic` for any chart, diagram, flowchart, timeline or KPI card, picks template, fills fields.
- The image works everywhere: documents, wiki pages, phone. Mermaid only renders where Markdown is drawn in the browser.
- Ask for a PNG when another program needs one: the agent passes `format: "png"` (an animation becomes an animated PNG).
- Font and colours follow your app theme by default (Work Sans text with Figtree headings, light or dark like the app); change the defaults under Visuals in the Image role options, or ask for a font or `dark` / `light` for one visual.
- Ask to put it on a wiki page: agent passes `wiki_page`.
- Result gives Markdown snippet `![alt](url)` to paste into a document.

### Templates in short

| Template | Shows | Main fields |
|---|---|---|
| `figure` | one key figure | label, value, delta, caption, trend, target; variants stacked, split, banner, chart, meter |
| `figures` | a set of key figures | items (2-12); tiles, strip, list, lead |
| `compare` | options on the same criteria | options (2-6), criteria (1-16); table, transposed, cards, versus |
| `ranking` | ordered list | items (2-20); bars, list, podium |
| `steps` | a process | steps (2-12); row, column, chevrons, loop |
| `timeline` | dated events | events (1-30); axis, vertical, alternate |
| `breakdown` | parts of a whole | parts (2-12), total; bar, donut, waffle, list |
| `trend` | a series with its headline | values, x, notes; headline, chart, side |
| `change` | before and after | before, after, change; columns, stacked, delta |
| `tradeoff` | pros, cons, verdict | pros, cons (1-10 each); columns, ledger, verdict, stacked |
| `definition` | a term or a glossary | term + definition or terms; entry, split, glossary |
| `quote` | pull quote | quote, author, role; mark, centred, bar, profile |
| `callout` | one key message | text, label, detail, icon; banner, icon, headline |
| `profile` | a person, team or thing | name, role, about, facts (`tone: bad` colours a value red; 0 is red too, and a stock-like count of 5 or less is amber, in digests and comparisons as well; `unit: "£"` adds the currency to price and cost facts), tags, avatar (initials, none or an icon; initials by default only when there is a role); card, side, badge |
| `matrix` | 2x2 | quadrants or items with x, y; quadrants, plot |
| `outline` | a hierarchy | root; indent, columns |
| `relations` | one thing and its links | centre, links; hub, list |
| `checklist` | agenda or checklist | items (text, done, time, owner); checks, agenda, columns |
| `digest` | a table boiled down | columns, rows, key (only counts, stock, revenue and the like are totalled; prices and ratings get an average); top, cards, summary |
| `cover` | title card 1200x630 | title, subtitle, kicker, author, date; left, centred, split |
| `flowchart` | boxes and arrows, auto layers | nodes (max 60), edges (max 120) as `"A -> B: label"` |
| `sequence` | participants and messages | participants (max 12), messages (max 60) |
| `mindmap` | central topic, branches, 3 levels | root / branches |
| `tree` | top-down hierarchy | root (max 60 nodes) |
| `network` | force-directed graph | nodes (max 60), edges `"A - B"` (max 200) |
| `bar` | grouped or stacked bars | categories (max 40), series (max 12) or values |
| `line` | line over ordered x | x (2-200), series or values |
| `pie` | parts of a whole | slices (max 30), donut |
| `scatter` | x/y points | points (max 1000), x_label, y_label |
| `table` | data table, numeric columns right-aligned | columns (max 24), rows (max 200; lists, `{column: value}` or `"a \| b"` lines), first_column, zebra |
| `code` | QR code, Data Matrix, Aztec, PDF417 or barcode | format, data, kind `url` / `wifi` / `vcard` / `text`, Wi-Fi and contact fields or entity_id, label, hrt, ec |

Card extras: `variant` picks a layout (`auto` = from the data, `all` = one contact sheet of every variant); `density` compact / regular / airy, `emphasis` (an item to stress), `order`, `per_row`, `flip`. `batch` makes one card per row of a list or a workspace table (`group_by` folds rows into one card per group). Saved cards (`action: save_card`: a method + variant + settings, optionally renaming your data's fields) appear as extra variants in Studio > Create. The Studio card form has "Present as" (switch the method; same-name fields carry over), variant chips that keep your data, "All variants" (the contact sheet) and effects with settings.

![[Manual/Attachments/Visuals/card-variants.webp]]

*`template: "profile"`, `variant: "all"`: one contact sheet of the method's variants (card, side, badge) from the same data.*

Your own card methods: when no method fits, the agent (or you, in the Studio library's card editor) can build one: the fields it takes and one or more layouts of blocks (text in a role such as hero, label or chip, rows, panels, a list as a grid, rows, columns or chips, bars, sparklines). It is checked as a whole, saved by name and used like a built-in method: its layouts are its variants, it gets its own Studio > Create form, and `animate` (with entrances and exits: an entrance starts from an empty card, the finished card is the thumbnail), effects, Adjust and batches work as on any card.

![[Manual/Attachments/Visuals/card-built-method.webp]]

*A built "Render budgets" method from real render timings, `variant: "all"`: its three layouts (bars, tiles, strip).*

- Common fields: `title`, `subtitle`, `kicker`, `note`, `theme` (`dark`|`light`), `width`, `font` (`theme` = your app font, `worksans`, `figtree`, `sans` = Inter, `opendyslexic`, `serif`, `mono` = Fira Code; default the Visuals setting), `style`.
- Styles: `classic` (default; accent rule, bordered cards), `minimal` (no rule, soft borderless cards), `outline` (accent outlines, square corners), `bold` (thick rule, tinted title band, big corners), `ocean` (blue page, teal accent), `ember` (warm page, amber accent). Text keeps its contrast in every style and theme.
- Full field list per template: `make_graphic` with `template="help"` (optionally `about="bar"`).

### Drawings and animations (scene)

- Ask "animate how a message goes from me to the server to a friend" or "draw the three steps as icons with arrows": the agent sends `scene` = `{width, height, background, elements, duration, fps, loop}`.
- Elements: `rect`, `circle`, `line`, `arrow`, `path` (SVG path data or points), `text` (a `value` shows a live number, e.g. a counter), `icon` (the app's own icons by name), `image` (a Gallery image id or wiki image path, your own only), `sprite` (a sprite sheet sliced by `cols` / `rows` or cell size, played at its own `fps` or by an animated `frame`; `flip_x`, `smooth: false` for pixel art), `group` (moves, fades or turns its children together; `stagger` starts each child later), `repeat` (`count` copies of an element; its numbers can use `i`, the copy number). Later elements draw on top.
- Colours: theme tokens (`bg`, `surface`, `text`, `muted`, `accent`, `good`, `bad`, `s1`..`s8`, ...) follow dark / light; or `#rrggbb`.
- Animation: an element's `animate` = `{x: [[0, 40], [2, 300]], opacity: [[0, 0], [0.5, 1]]}` (time in seconds, value), or scene `keyframes` `[{t, id, x: ...}]`. Props: position, size, opacity, scale, scale_x / scale_y, rotate, z, reveal (draws a line or path on, types text out), fill / stroke / colour. Easing `in_out` by default; also linear, in, out, step, back, bounce, expo.
- Maths in numbers: `"x": "80 + 400*t/dur"` (t = seconds, dur = length, i / n = copy number / count in a repeat; + - * / ^ %, sin, cos, min, max, lerp, clamp, round, sqrt, pi, ...). Read by the server's own parser: nothing is run as code.
- `along`: an element follows a path (`d` or `points`), optionally turning with it (`rotate: true`).
- Pivots and joints: `origin` sets the point an element turns and scales about: `bottom`, `top`, `left`, `right`, a corner, `xy` (its own x, y), `start` / `end` of a line, a fixed point `[x, y]` in the frame (px, `"NN%"` or position words) or `{"anchor": "bottom", "dx": 0, "dy": -4}` (default its centre). Grass and flags sway from their root, limbs bend at the joint. A group's parts follow everything the group does (move, turn, size, fade); a group inside a group adds its own bend, so a shin follows the thigh. `scale_x` / `scale_y` stretch on one axis (squash on landing; `-1` mirrors, so a character faces the other way) and `z` puts parts in front or behind (changeable over time).
- Drafts: while trying ideas the agent renders quick drafts (480p, 12 fps); the last render is full size and frame rate, in place of the draft ("Animation render quality" below). A draft shows a **Draft** badge on its chat card and Gallery tile with a **Render final** button (one click: full size and frame rate in place, the draft kept in the Trash; **Undo final** puts it back). If the agent ends its answer with only drafts, it is reminded once to render the final.
- Vector output: an animation drawn only from shapes, text and icons (no pictures or sprite sheets; film grain and effects such as glow, bloom, blur, colour grades and ink stay vector too) is saved as an **animated SVG**: sharp at any size, usually far smaller than the WebP at full HD, and it plays in the Gallery, chat and wiki pages. Still cards, card batches and variant sheets are saved as SVG as well. Anything with picture parts, or an effect such as line boil or cel shading, is saved as WebP. Gallery item menu > **Export Lottie** gives the same animation as Lottie JSON (for apps and sites with a Lottie player; text uses the font's name, blur / blend / clip stay SVG only). When an SVG visual is used in a video, or the agent looks at it, it is drawn to frames first.
- Storyboard: `states` = `[{t, elements}, ...]`; an element with the same `id` in the next state glides there (position, size, colour), new ones fade in, missing ones fade out.
- The first frame is the still the Gallery and phone show before it plays: the agent keeps it readable.
- For help pages and explainers: concept animations, never made-up screenshots of this app.
- Errors name the exact element and field (`elements[2].animate.x[1]: ...`) so the agent can fix and resend.

### Cutout animation (characters that act)

- Ask "a fox chases a rabbit across a meadow" or "the dog walks over and wags its tail": the agent uses the `cutout` recipe. Characters are rigs (jointed cutout puppets) from the asset library: fox, rabbit, dog, cat, cow, person, bird, objects (a car, a mug, a laptop ...) and plants (grass, flower, tree) that sway from the base, each drawn in three art styles (Rounded, Simple, Professional). A name alone uses the Visuals setting "Default art style" (Rounded unless changed); "draw it in the professional style" or a name like simple/fox picks another. Scenery grass, flowers and trees follow the cast's style. Motions play on them by joint name: walk, run, gallop, hop, idle, look around, crouch, crouch and pounce, jump, wave, nod, tail wag, sway, blink, ear flick.
- One system, four depths. The agent always starts with names only (who does what, to where, then / with the previous beat, short / medium / long, slow / normal / fast) and the engine places and times everything; it adds numbers (seconds, positions, stride, bounce), poses and paths, or its own rigs and motions only for the part that names cannot say. The result says which depth it used and what the next one adds.
- Chases: "the fox chases the rabbit, which runs off" gives the chased one a head start a moment after the chaser sets off, its own gait (a rabbit hops) and a run to the edge, where the chaser catches up. A pounce that lands makes its target jump back and cower ("the rabbit escapes" makes it bolt out of the picture instead). Characters are sized to the frame (with no camera, the biggest unsized one is about half its height; small, large and huge scale that) and keep their sizes against each other. A walker that gets to its spot well before the others finish keeps walking rather than standing still: the main character (the first or biggest) stays in the picture and a smaller one that is still walking speeds up to finish with it, while others walk out of the picture; add `hold: true` to the beat to keep it at its spot. With a camera in the call, the camera framing sets the sizes. Hops, jumps and pounces squash and stretch the body.
- Characters never move identically unless asked: each gets small differences in pace and timing, blinks at its own times, and tails, ears and stems spring after every move. Feet stay planted while walking or galloping.
- Studio > Create > "Cutout animation": rows of characters (rig, place, facing, size, face, effects) and beats (motion, target, start, wait, length, speed, gap, flee, say, expression, look at, jump, land) with a live preview; optional camera (framing on a character or a follow camera, shake) and camera moves (from a time: framing, subject, zoom, centre, ease or cut), whole-frame effects with their settings (`strength=0.6, radius=12`; the cell shows the chosen effect's settings) and character effects (`glow(strength=0.8)`), captions, a music file (its beats as `{"beat": 4}` in start / wait / length), marker rows and sound rows. The same keys the agent uses. Adjust layout... on the saved animation opens the storyboard editor.
- Still pictures of rigs: `still: true` on a cutout renders one picture at the end of its beats (a held `do: "pose"` shows posed); `still: <seconds>` picks another moment. Studio > Animation library > a rig > Still picture... does the same with sliders.
- Storyboard: add a Character block, drag the dots on it to pose it (each dot turns its part about its joint; zoomed out, dots too close together are hidden: zoom in or type the angle in Joint angles), pick what it does until the next panel; the same character in the next panel moved or posed = keyframes. See [[Manual/Storyboard]].
- Reusable pieces: the agent can build its own rigs (from shapes, from a picture cut into parts, from a sprite sheet) and motions (keys or maths per joint), save them as pages under `Templates/Rigs` and `Templates/Motions` (history kept; deleting goes to the Trash), and any later call uses them by name; a motion made for one rig plays on any rig with the same joints, scaled to its leg length.

![[Manual/Attachments/Visuals/fox-chase-l1-vs-l3.webp]]

*The same fox-and-rabbit chase twice. Top: names only (graze, look around, gallop to the rabbit, pounce). Bottom: the agent added keyed poses (the fox lowers its head, the rabbit startles), a hop path and its own timing.*

![[Manual/Attachments/Visuals/fox-chase-l3.webp]]

*The second chase as it plays (small preview; the real render is 1920x1080).*

### Faces, lip sync and physics in animations

- Ask "make the fox say hello to the rabbit, surprised then smug" or "the ball jumps onto the box and lands with a bump": the agent adds these to a scene (also inside cutout characters).
- A cutout character's `say` line moves its mouth but has no voice in an animation, so it also shows as a caption timed to the line (`captions: false` hides them). To hear it, make a video with a narration clip and give the beat that clip's `line`.
- Characters' faces are their own drawn parts: a cutout character's expressions, blinks, lip sync and glances change the drawings of its own eyes, brows and mouth (a fox seen from the side keeps its side-view eye and muzzle; seen from the front, its front face), never a face pasted over the head. Built-in rigs and the asset library's people and animals have every expression in every view; a rig that lacks some drawings uses what it has and the result says what is missing. Each asset's check sheet shows a Face row (every expression per view) and a lip-sync strip.
- Faces on things without a rig: a `face` element (`x`, `y` = the face centre, `size`) with an expression by name: neutral, happy, joy, laugh, sad, angry, surprised, scared, smug, sleepy, determined, worried, cheeky, grin. It blinks on its own (seeded, so a re-render looks the same). `expressions` changes it over time; `look` / `look_at` moves the eyes (toward another element by its id); `style` cartoon or simple.
- Lip sync: `lipsync` with the words (`{"text": "Hello!", "start": 1}`) moves the mouth through the standard cutout mouth shapes (rest, A, E, O, U, M B P, F V, L, W Q and the rest). In a video (`edit_video`), `lipsync: "<narration clip id>"` on an animation clip's face follows that narration line: word times from the server voice when it gives them (local Kokoro), otherwise the text spread over the spoken audio. An uploaded recording works too (`{"audio": "<Gallery id or wiki path>"}`): speech to text times the words when it is on, else the loudness opens and closes the mouth.
- Physics touches on any element: `jump` (a name: hop, small, jump, big, leap; or where to land, an element to land on, height, hang time), `land` (squash and a puff of dust where it comes down), `bounce`, `settle` (springs past its target and settles), `look_at` (turns toward something). Squash and stretch keep the shape's area.
- Jointed limbs: nested joint groups can reach for a target (`ik`, the elbow or knee bends the way it already bends) and keep a foot still while the body moves (`plant`).
- Levels: names only work for any model; numbers, timed keys and your own pieces are there when needed. The agent can save its own expressions and face drawings (`action=save_expression`, `save_face`) as pages under `Templates/Expressions` and `Templates/Faces` (with history; deleting goes to the Trash) and use them by name later.

![[Manual/Attachments/Visuals/faces-and-jumps.webp]]

*Top: two characters talking, with their faces close up under each frame (each line a caption naming its speaker; Ben answers angry, Ann nods cheeky). Bottom: a person in the air on a big jump, then the dog leaps to the centre and lands.*

### Raw SVG

- A strong model may write SVG itself: `svg` (one document) or `frames` (one document per frame, `fps`, `loop`). The server rasterises it with `rsvg-convert`.
- Refused, not cleaned: scripts, `foreignObject`, HTML and media elements, `on...` attributes, links or `url()` outside the drawing (only `#id`; embedded PNG / JPEG / WebP data allowed), DOCTYPE / entities. SMIL / CSS animation does not play: frames do.

### From the workspace and Python

- Ask "turn the frames in shots/ into an animation" or "make a GIF of clip.mp4": the agent passes `from_workspace` with the path and the server reads the file itself, so nothing is copied through the chat.
- `from_workspace` takes: a saved spec `.json` (a scene, storyboard, recipe or template the agent wrote to a file), a folder of frames (PNG / WebP / JPEG in name order, `fps` sets the speed), a `.gif`, `.webp` or `.apng` (converted to WebP with its timings), or a video (`.mp4`, `.webm`, `.mov`, `.mkv`, `.m4v`: frames are extracted with ffmpeg in the sandbox container; without a sandbox the agent is told so). For edited videos with clips, music and narration the agent uses `edit_video`.
- Python animations (computed frames, simulations, sprite walks): the agent writes a script that uses the sandbox helper `outis_anim` (`Frames` writes the frames with their fps, `SpriteSheet` cuts a sprite sheet, easing and colour scales), runs it with the python tool (reviewed like any code), then calls `draw_custom` with the `.frames` folder or the script. draw_custom never runs code itself.
- Maths, morphs, function graphs and 3D: the agent writes a Manim scene (ManimCE with LaTeX, in the sandbox) and renders it with `outis_anim.manim_render`: a `.frames` folder for `draw_custom` and a video (transparent `.mov` or `.mp4`) for a video clip in `edit_video`. The agent picks it whenever maths is shown on screen; `about=manim` gives it working scenes.
- The image keeps where it came from: for an outis_anim folder also the script that made it. Re-exporting reads the folder again.
- Only the chat's own workspace; admin users only (like reading files).

### How the agent picks a route

- Simplest first: template (optionally animated: build, flow, highlight, grow), recipe, Mermaid source, storyboard, scene, raw SVG, Python. Forms for the first three: [[Manual/Studio create]].
- The app remembers per model which routes worked and which kept failing; `template="help"` and error messages start with that. After two failed tries on one route in a turn, the error names the next simpler route with an example. Deleting an agent-made visual soon after counts as a failure for that route.
- Models that see images get a sheet of the first, middle and last frame back with the result to check their work; others get a short summary (size, frames, length, where things move).

### Values over time and colour scales

- Recipe `field`: a row or grid of cells coloured by value, still or moving. The numbers come from one of: your data (`values`, frames with optional `times`; the frames in between are worked out from the numbers), a maths formula of `x`, `y` (position across the row / grid, 0 to 1 unless `x_range` / `y_range` say otherwise), `t` (seconds), `i`, `j` (column, row), `n`, `m`, `dur` (`cols`, `rows` set the size), or a workspace file (`source`, or `from_workspace` with recipe field: a `.csv` / `.tsv` with one row per frame (blank lines split grids; `t` and `label` columns are read), or a `.json` of frames). The field draws what it is given; it has no built-in physics. Small cells touch; big cells get thin gaps (`grid`: `lines` or `none` to choose).
- Computed in code: the agent runs a Python script with `outis_anim.simulate(state, step, steps, every)` (any state, any step function) and `export` (or `export_field`), which writes `<name>.field.json`; `make_graphic` with that file draws it (recipe field). Simulation times become the frame labels; playback spreads the frames over the duration. Grids up to 256 x 256 cells. `outis_anim.help()` lists the helper's API. Re-exporting reads the file again.
- Colour scales are shared by the field, bar and scatter charts (`scale`, one bar series or each point's `value`) and drawings (a fill `{scale, value}`; the value may move with `t`, and storyboard states or animate keys with such fills move through the scale): palettes viridis, magma, inferno, plasma, cividis, turbo, blues, greens, greys, and two-sided coolwarm, rdbu, brbg, piyg, spectral, or your own stops. Range: fixed, frame (each frame its own range; the legend's numbers update), log, symmetric (around `centre`, 0 by default), percentile (ignores the extreme few per cent), auto (fixed, or per frame when the values shrink a lot).

### Charts from a file

- Ask "chart revenue by region from sales.csv": the agent passes `data` instead of numbers: `{source: "/workspace/sales.csv", x: "Region", y: "Revenue"}`. Works for `bar`, `line`, `pie`, `scatter` and `table`.
- `source`: a workspace file (`.csv`, `.tsv`, `.txt`, `.xlsx` / `.xlsm` (`sheet` = name or number), `.json` list of objects, `.md` pipe table) or `document_id` (a document's first pipe table, `sheet` = table number; csv documents too). Only the chat's own workspace and your own documents.
- `x` = category column, `y` = one column or a list (one series each), `series` = a column that splits one `y` into series, `agg` = `sum` (default) / `mean` / `count` (no `y` needed) / `min` / `max` per x, `filter` = `{column: value}`, a list of values or `{">": 100}` (`>=`, `<`, `<=`, `=`, `!=`), `top` = the n largest x (a pie folds the rest into "Other (n)"; a line keeps the last n). Columns by header (any case) or 1-based number; a wrong name lists the columns.
- Line charts sort x when every value is a number or an ISO date. Cells that are not numbers are skipped and counted in the tool result. Footnote "Data: <file>" unless a note is given.
- The image's form (`.visual.json`) keeps the `data` reference, not the numbers: editing in Studio > Create or re-exporting reads the file again (moved or deleted file = error). The form shows `data` as JSON in a text box.

### QR codes and barcodes

- `code` with `format`: 2-D `qr` (default), `datamatrix` (square), `aztec`, `pdf417`; linear `code128`, `code39`, `ean13` (12 digits, check digit added), `ean8` (7), `upca` (11), `itf` (even number of digits). A wrong `data` names what the format takes.
- `kind` (2-D formats): `url` (`https://` added when missing), `wifi` (ssid, password, `security` WPA / WEP / nopass, hidden), `vcard` (name, phones, emails, org, job_title, address, website; or `entity_id` of a person entity, typed fields win), `text`.
- Drawn as shapes (sharp at any size), dark on a white panel in every theme, with each format's quiet zone; linear codes print their digits under the bars (`hrt: false` hides them). The Wi-Fi password is never on the card or in the alt text, but it is in the code and in the form file beside the image.
- Reading codes: the agent's `extract_text` with `mode: codes` finds QR, Data Matrix, Aztec, PDF417 and barcodes in an image or PDF (format, text, position). What a code says is treated as outside content.

### Pictures with callouts (annotate)

- Ask "show the bike and point at each part with a card": recipe `annotate` with `image` (a Gallery image id or wiki path) and `hotspots` (`x`, `y` on the picture as px, percent ("30%") or words, `label`, `text`, `fields` such as a price, `code` drawn in the card; `code_format` sets the default, e.g. `datamatrix`).
- `mode`, any mix: `sequence` (cards one by one), `arrow` (an arrow draws from card to part), `expand` (cards grow to show fields and code), `highlight` (the part pulses). Cards sit in columns beside the picture and never overlap; the picture grows taller when grown cards need the room (with a set `height` the codes get smaller instead); `layout: given` places them yourself.

### Title cards, name straps and end cards

- Ask "make a title card for the video": recipe `title_card` (also `lower_third` name strap, `end_card` outro with `next` (the call to action, larger), `items` (links) and `credits` (small, never below about 3.7 % of the frame's short side, so they stay readable on phone-shaped video too) - up to 5 lines, `bumper` section with a number) with `title`, `subtitle`, `kicker`, `logo` (Gallery id or wiki path; `logo_shape: circle` crops round).
- `look` is a starting preset (minimal, kinetic, cinematic, glitch, editorial, grunge) or your own mix of parts: colour system, layout (centred, split, giant type, vertical, diagonal, circular, ticker, cards, grid ...), background (gradient, mesh, dots, waves, flow lines, voronoi, halftone ...), graphics, text motion per line (rise, wipe, split flap, scramble, typewriter, colour sweep, counter ... by character, word or line, in order, reverse, random or from the centre), camera, transitions, finish and name-strap plate. `seed` gives controlled variants of the same mix. The agent's `about=parts` lists every part and setting.
- Design checks keep it readable: text contrast, safe margins, a readable hold and fitting long lines (wrap, shrink, then "…"). Turn any off when you want exact values: `checks: "off"` or `{"contrast": false}`; the result says which were off.
- Studio > Create > Video blocks has a form for each (preset, lines, logo or background picture from the Gallery). `palette: theme` uses your app colours; `transparent: true` (a name strap's default) leaves the background clear for edit_video; a transparent title card becomes a lower band with a soft shade behind the words, so it stays clear of the action. Over a cutout animation in edit_video it goes to the corner where it covers the characters least (it knows where they are while the title shows). The Gallery tile shows the finished card, not the empty first frame.
- Backgrounds can be a picture (with duotone, halftone, grade, Ken Burns ...); `{"generate": "a misty valley at dawn"}` asks the image model for one (only when image generation is on; the same prompt reuses the picture).

![[Manual/Attachments/Visuals/title-blocks.webp]]

*The four recipes at their hold, default look: title card, name strap (its clear background shown grey), end card, section bumper.*

### Adjust a visual in the chat

- Every visual card the agent shows in a chat (title cards, name straps, charts, cards, scenes, saved-template renders, early drafts) has **Adjust** (also on the card's right-click menu). A pop-up opens beside the chat (a sheet at the bottom on a phone) with the right editor: the look's parts for title cards and other blocks, the template's fields for a saved-template render, or the visual's text, colours and numbers with a look picker. The pop-up is the same editor as the storyboard's: when the visual has parts to lay out (title cards, scenes, recipes), they sit on a small canvas on top where you can move, resize and reorder them; see [[Manual/Storyboard]].
- The card itself previews your changes: the finished frame while you edit; Play shows the motion. Cancel (or Escape) puts the card back.
- Apply re-renders the same Gallery item in place (links and embeds keep working); the old render goes to the Trash and Undo adjust on the card puts it back. A short note ("I adjusted the visual ...") goes into the chat so the agent continues from your version.
- Save as look / Save as template keep what you made for later. Imported frames (no form) offer Open in storyboard instead.

### Your own looks and templates

- A look is your own style: a mix of parts (as above) plus colours, fonts and a logo. Make and edit looks in Studio > Create > Looks ([[Manual/Studio create#Your own looks]]); the agent saves one with `save_look` on any make tool (same name = a new version) and uses it with `look: "<name>"` on any visual: its colours and fonts restyle templates, recipes and scenes, and blocks take the whole mix and the logo. "Use as my default look" in the look editor (or Settings > Roles > Image > Options > Visuals > Default look) applies it whenever a call names none (`look: "none"` skips it).
- Saved templates keep a visual with a few fields left open (text, pictures, colours ...): Save as template on a Gallery visual, or the agent's `save_template`; use them from Create > My templates or with `saved: "<name>"` and the open fields.
- Looks and templates are wiki pages (`Templates/Looks/`, `Templates/Visuals/`) with history; deleting moves them to the Trash.

### Mermaid and math

- Mermaid: write or ask for a ` ```mermaid ` code block; rendered in chat and in document previews (the wiki and Send to wiki keep it as source). Agent writes Mermaid only when asked for Mermaid or editable diagram source; otherwise it makes a `make_graphic` image.
- Math: KaTeX inline and display; `$5 to $10` stays text (currency rule).

### Run HTML or JS

- Run on an `html` block opens it in a new popup window (allow popups). `js` runs in browser, output panel below. Python/bash Run goes to the server (see [[Manual/Files and shell]]).

## Agent tools

- `make_graphic`: [[Manual/Reference/Tools#make_graphic]]; `draw_custom`: [[Manual/Reference/Tools#draw_custom]]; `animate_puppets`: [[Manual/Reference/Tools#animate_puppets]]; `find_visual`: [[Manual/Reference/Tools#find_visual]]
  - Guided: `template` + `fields` (typed; errors name the wrong field and list valid ones).
  - DSL: `spec={type: <template>, ...fields}` (object or JSON string).
  - `template="help"` or `about` alone: reference, no render.
  - `replace=<image id>`: a fix of a visual made in this chat renders into the same Gallery image (same file and links, no duplicate), also from a workspace file (`from_workspace`); the previous render goes to the Trash and Undo on the call (or `undo=<id>`) puts it back. A replace that cannot happen is an error, never a new image; the result says `replaced: true`.
  - Clean-up: `manage_gallery action=trash image_ids=[...]` moves the agent's test renders or duplicates to the Trash (restorable; Undo on the call restores them).
  - Scene: `scene={...}` (or `template="scene"` + `fields`); `template="help"`, `about="scene"` lists every field.
  - Raw SVG: `svg` or `frames` + `fps`.
  - Cutout animation: `recipe="cutout"` (characters + beats; `about="cutout"`, `about="rig"`, `about="motion"`); `action=save_rig` | `save_motion` | `list_rigs` | `list_motions` | `show_rig` | `show_motion` | `delete_rig` | `delete_motion` | `restore_rig` | `restore_motion` | `split_image` (a cut-out picture's pieces for rig parts).
  - Faces and physics touches: `about="face"` / `about="physics"`; `action=save_expression` | `save_face` | `list_expressions` | `list_faces` | `show_*` | `delete_*` | `restore_*`.
  - Workspace: `from_workspace` (spec `.json`, frames folder + `fps`, `.gif` / `.webp` / `.apng`, video, a `.py` script's frames).
  - `format` (`webp` default, `png`), `theme`, `style`, `wiki_page` (also `page`), `about`.
  - Returns `image_url`, image id, alt text, Markdown snippet, format, frame count; notes on ignored unknown fields.
  - Labels: Writes in app. Works in automations (family "Charts and diagrams").

## Settings

- Visuals group (Roles > Image > Options; per-call `font` / `theme` / `fps` / `format` always win):
  - `image_visual_font` ("Font"): Theme font (default: your app theme's face, headings in its heading face), Work Sans, Figtree, Inter, OpenDyslexic, Serif, Monospace.
  - `image_visual_theme` ("Colours"): Match app theme (default), Dark, Light.
  - `image_visual_fps` ("Animation frame rate"): animations without their own fps (1-60, default 15).
  - `image_visual_format` ("File format"): Auto (default: animated SVG when every part is vector, else WebP), WebP, PNG, or SVG (vector when possible, with a note naming what kept it raster).
  - `image_visual_anim_quality` ("Animation render quality"): the agent's animations, Draft (default: drawings 480p 12 fps, Manim 640x360 8 fps, fast) while it tries ideas, or Final (full size and frame rate; Manim 1080p 60 fps). The agent renders one final at the end (`quality: final` with `replace`); Gallery re-renders and animations laid over a video are always full quality.
  - `image_visual_max_mb` (Advanced, "Max visual size (MB)"): largest file the visual tools save (1-500, default 50).
  - `visual_canvas` (Advanced, "Diagram canvas"): fit the content (default) or template width.
  - `visual_art_style` ("Default art style"): the art style of animation characters, props and scenery plants named without one: Rounded (default), Simple, Professional. A call's `style`, or a name like `simple/fox`, wins.
  - Manage packs (under Default art style; also Studio > Animation library > Packs): turn a whole art-style pack or single items on or off for you (search, select several, Turn on / off). Off items are not offered to the agent, in Create or in the library; a request for one is drawn from a pack that is on, with a note; if the default style is off, the first pack that is on is used. Nothing is deleted.
  - `visual_shadow` (Advanced, "Ground shadow"): the shadow under animation characters and library items: Each style's own (default), Soft ellipse, Long cast shadow, None. Floating items (sky & weather props, water craft) cast none; a scene, character or the Studio Create form's `shadow` (true / false / ellipse / long / none or {on, kind, opacity, size, softness}) wins.
- `research_diagrams` (Settings > Research & Web, Research card, "Research report diagrams"): `classic` (default) or `visuals` = Research report diagrams drawn by this renderer, light and dark. [[Manual/Reference/Settings#Web & research]]

## Automations

- Prompt automations can use the visual tools: tick "Charts, diagrams and animations" under "What it can use" (tool family `visuals`). Images land in Gallery; e.g. weekly chart into a wiki page via `wiki_page`. See [[Manual/Automations and wizards#New automation form]].

## Tips & limits

- Width 600-2000 px (diagrams may grow to 2400 for wide layouts); templates at 2x scale, lossless WebP (about a third of the PNG).
- Scenes: 64-1920 px a side, up to 1920x1080; up to 120 s, 60 fps, 3000 frames, any number of elements, 16 images / sprite sheets; rendering stops after 5 minutes. The file up to **Max visual size** (default 50 MB, up to 500; Roles > Image > Options > Advanced): animations past 8 MB lossless are re-encoded as lossy WebP first. Raw SVG: 512 KB a frame, 60 frames.
- Data colours: 8-colour CVD-safe order; extra series fold into "Other".
- Text fields are clipped to their max length; too many nodes = error naming the limit.
- Typed numbers come from the model: check them against the source, or use `data` so the server reads the file.
- Gallery delete moves the file to the Trash (wiki `.trash/`, Undo / restore); pages that embed it show a missing image meanwhile.
- No interactive charts: output is an image (still or looping animation).

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Media and gallery]]: Gallery, image generation
- [[Manual/Wiki]]: pages, attachments
- [[Manual/Research]]: report diagrams
- [[Manual/Documents and library]]: pasting the Markdown snippet
