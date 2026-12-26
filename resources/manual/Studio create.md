---
area: studio_create
title: Studio create
summary: "Studio's Create tab: a picture from a prompt with the image model, or a chart, diagram or card from a form (no model needed), with a template gallery, styles, live preview and Fill with LLM."
---
# Studio create

Studio's Create tab: a picture from a prompt with the image model, or a chart, diagram or card from a form (no model needed), with a template gallery, styles, live preview and Fill with LLM.

## What it is

- Two ways to make an image, side by side at the top of the tab:
  - Image from a prompt: the Image role's model draws it (OpenAI image models, DALL-E, local diffusion).
  - Chart, diagram or card: the same templates as the `make_graphic` tool ([[Manual/Visuals]]), rendered on the server. No AI model, no network.
- Template gallery: every template with a live preview, grouped Cards, Diagrams, Charts. Variants (stacked bars, vertical timeline, left-to-right flowchart, pie instead of donut...) sit as small sub-cards under their template.
- Styles: Classic (default), Minimal, Outline, Bold, Ocean, Ember. Each works in dark and light.
- Saved images are files in the wiki media folder (default `Attachments/`, Settings > Library & Wiki > Wiki upkeep (Advanced) > Wiki media folder); the Gallery lists them. A visual keeps its form next to the file (`<file>.visual.json`) so it can be edited later.

## Where in the UI

- Studio > Create tab (Studio stripe icon, `/open studio`). Saved results land in the Gallery (Library > Gallery).
- Template gallery controls: All / Cards / Diagrams / Charts, Dark / Light / Both, style chips. Above them: My templates and Looks (your own; see below).
- Form: Templates (back), variant chips, "Describe it" box with Fill with LLM, the fields, Width and font, Edit as JSON. Right side (top on a phone): Dark / Light / Both, style chips, live preview, save buttons.
- Photo detail > Edit on a saved chart or card (also Edit on the tile's right-click menu): reopens it in the form. Right-click also: Edit with agent (agent changes the fields; Replace re-renders in place, Undo on the toast), Edit pixels (image editor; also in Actions).

![[Manual/Attachments/Studio create/studio-create.webp]]

*Studio > Create: the two ways to make an image at the top, then My templates, Looks and the template gallery with its filters and style chips.*

## What you can do

### Make a chart, diagram or card

- Click a template (or one of its variant sub-cards). The form opens with example values; replace them.
- Every field has a short help line; required fields have a `*`. Lists:
  - one item per line (categories, pros, columns, participants);
  - rows with Add and x (KPI tiles, events, steps, series, slices, points); numbers as `12, 18, 15`, lists inside a row as `a; b; c`;
  - arrows one per line for flowchart / network / sequence: `A -> B: label` (`-->` dashed or reply, `->>` async, `A - B` undirected);
  - mind map and org chart as an indented outline, two spaces per level, `Label | detail`.
- The preview updates as you type. A wrong field shows the reason under the preview (for example "categories: required").
- Pick Dark, Light or Both to compare; pick a style. Saving uses the theme shown (Both saves dark).
- Edit as JSON: the fields as JSON, Apply JSON loads them back. Keys the form has no field for (a layout from Adjust, JSON-only settings) are kept and listed as "Kept from Adjust or JSON", each with an x to drop it.
- Cards: "Present as" switches the card method (fields with the same name carry over, the rest start from the new method's example). The variant chips keep your data: Auto lets the data pick, "All variants" previews every variant that fits side by side (saving then saves that sheet), your saved cards follow. Only the settings that method uses are shown. Effects: Add a row, pick an effect, type its settings as `strength=0.6, radius=12` (the box shows that effect's settings; hover for their ranges; empty = defaults).
- Adjust (after the first save): the same Adjust editor as a chat card: move and resize parts, timing and camera on the storyboard canvas, or change the look; Apply updates this visual and the form, Undo adjust puts the previous render back. Laying out parts needs an open chat (the board is kept in that chat): with one the button reads "Adjust layout...", without one it reads "Adjust..." (fields and look only) and says so next to it.
- Notes under the preview: what the render noticed, the same notes the agent gets (a line longer than its beat, a character out of frame, sounds that only play in a video, a sound name not in your library). A bad effect setting turns that effect's settings box red and the message lists that effect's settings.

### Animate a template

- Templates that can move show an Animate select under their fields: build (parts appear in order), flow (dots run along the arrows), highlight (each step lights up in turn), grow (bars and lines rise). Only the modes that template supports are listed. Step (seconds per step), Duration (seconds in all) and Loop appear once a mode is picked.
- The preview then plays the animation (an animated WebP); Pause freezes the current frame, Play goes on. Saving keeps the animate choice, and Edit on the saved image reopens it with the same settings.
- Diagrams also have Canvas: fit (the picture shrinks to the drawing), template (full template width) or fixed (Width x Canvas height); empty uses the Diagram canvas setting.

### Mermaid and ready animations

- Mermaid diagram (Diagrams): paste Mermaid source (flowchart / graph, stateDiagram, sequenceDiagram, timeline, mindmap, pie); it is drawn like the matching template and can be animated too. A kind it cannot draw gives an error naming the template to use instead.
- Animations group: Transfer, Cycle, Before and after, Counter, Progress bar, Field / heat map (incl. heat spreading from a start state), Particles. These always move. Fields that take a list or an object (items, before / after, initial, diffusion, values) are JSON text boxes, e.g. initial `{"shape": "spike", "n": 40, "value": 100}` and diffusion `{"steps": 400, "rate": 0.4}`.
- Cutout animation (Animations group): rows of characters and beats (what each does, to where, when), camera (with shake) and camera moves (a move's subject takes over from the camera's follow until a later move follows again; the subject, follow and other boxes suggest your characters' ids), effects with settings, markers and sound effects as rows, with a live preview; what the parts mean: [[Manual/Visuals#Cutout animation (characters that act)]].
- Ground shadow (cutout form): Shadow for the whole scene and per character row: auto (the item's or style's own: sun, clouds, rain and boats cast none), ellipse, long or none; the Ground shadow setting in the Visuals group is the app default.

![[Manual/Attachments/Studio create/cutout-form.webp]]

*The cutout form: beats (here a crouch and pounce onto the rabbit with a small jump), a follow camera and a vignette effect; the preview plays on the right.*

### Your own looks

- Create > Looks lists your saved looks and a New look card. The built-in looks (minimal, kinetic, cinematic, glitch, editorial, grunge) are only starting points: a look is your own mix of parts.
- The look editor: name, Start from (a preset, Blank, or keep the current mix), Surprise me (a random mix inside sensible limits; ticked colours stay), colours (tick a colour to fix it), then the parts by slot: colour system, layout, background, picture treatment, graphics, text motion per role, camera, transitions in and out, finish layers, name strap plate, type per role, timing and readability. Each slot opens to its parts: Pick (a searchable list) or change a part, Add a layer to list slots (graphics, finish), move layers up or down, x removes one (the preset's own comes back). Every part shows its own settings (sliders, lists, switches). "Find a part" filters the slots.
- The parts sit in collapsible sections (Colour and type, Layout and backdrop, Motion, Finish and name strap, Readability); each section's line names the parts chosen. A part you have not changed says "Same as preset ..." with the preset's own part.
- The right side shows the finished frame of a title card and of a name strap over a sample photo as you change things; Play the motion shows them moving. History (top bar) lists the look's saved versions; Restore brings one back (also for saved templates). Show variations: the same mix with another seed or one part swapped; click one to take it.
- Font, heading font and weight, logo (Choose from the Gallery) and "Use as my default look" sit below the parts. Save look / Save changes / Save as new; Move to Trash (Undo on the toast, or the Trash window: "Wiki pages and notes").
- Looks are wiki pages in `Templates/Looks/`, one per look: every save is a version (the page's History), and they move with backups.
- The agent can use a saved look with a change for one picture only (for example your look plus film grain): the look itself stays as saved.

### Saved templates

- Library > Gallery > a visual's photo > More actions > Save as template (also on the tile's right-click menu): name it and tick the fields you want to fill in each time (text and pictures are ticked for you; Other fields has colours, numbers and lists). The rest stays as it is.
- Create > My templates: click one for a form with just those fields, pick a look and Dark / Light, watch the preview, Save to Gallery. Move template to Trash removes it (Undo on the toast).
- Templates are wiki pages in `Templates/Visuals/`.

### Fill with LLM

- Type a description ("sales per quarter: Q1 12k, Q2 18k ...") and press Fill with LLM. The utility model fills the template's fields; they are checked before they reach the form (one retry when they do not fit). Check the values.
- No utility model: the message links to Settings > Roles.

### Save

- Save to Gallery: into `<media folder>/<title>.webp`; the result shows Open in Gallery, Insert into wiki page..., Attach to document..., Export SVG, Export PNG.
- Save and insert into wiki page...: pick a page; a copy goes into its attachments folder ([[Manual/Wiki structure#Attachments]]) and `![[path]]` is added at its end.
- Save and attach to document...: pick a Markdown or text document in the Library; `![alt](link)` is added at its end.
- After a save, Save changes updates the same image (same file, same Gallery entry); Save as new makes another.
- Export SVG / PNG renders again from the saved form (fonts embedded in the SVG); `/api/visuals/<id>/export?fmt=webp` gives WebP.

### Image from a prompt

- Prompt box, then the options this model takes: Size (all models; free size on local diffusion), Quality (OpenAI image models, local diffusion), Style vivid / natural (DALL-E 3 only), Seed (local diffusion only; same seed and prompt give the same picture).
- The line under the title names the model (Image role) with a Change link.
- No image model, or image generation off: the tab says so and has Open Settings > Roles (the Image row: model and "Allow image generation").
- The picture lands in the wiki media folder named after the prompt, with the same Open / wiki / document actions.

## Agent tools
- The agent saves, lists and uses looks and templates with the visual tools too (`save_look` on any make tool, `make_graphic` templates, `find_visual` lists) ([[Manual/Visuals#Your own looks and templates]]).

- None of its own. The agent makes the same visuals with `make_graphic` / `draw_custom` / `animate_puppets` (`style` picks the look): [[Manual/Visuals#Agent tools]].

## Settings

- Image role (model, On, Quality) and Utility role: Settings > Roles. [[Manual/Media and gallery#Where in the UI]]
- `vault_media_folder` (Wiki media folder, default `Attachments`): where saves land. Changing it moves the saved files there too: [[Manual/Media and gallery#Settings]].

## Automations

- None here. An automation makes visuals with the visual tools (tool family "Charts, diagrams and animations"): [[Manual/Visuals#Automations]].

## Tips & limits

- Previews and saves need no model; only Fill with LLM and Image from a prompt do.
- Moving a visual inside the wiki keeps its form if the app sees the move (same file content). Renaming it in Obsidian without the `.visual.json` file loses the form Edit; the image stays.
- Deleted images go to the wiki's `.trash/`; restoring puts the form back too.
- Gallery videos (uploads) also live in the media folder; max 100 MB each.

## See also

- [[Manual/Visuals]]: templates, fields, `make_graphic`
- [[Manual/Media and gallery]]: Gallery, image editor
- [[Manual/Wiki]]: pages, attachments
