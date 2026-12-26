---
area: studio_library
title: Animation library
summary: "Studio's Animation library: every reusable animation item (rigs, motion clips, expressions, faces, looks, templates, card methods, effect stacks, storyboards, edit lists, sounds) with previews, folders, tags and collections, and the item window: live preview, motions to try, settings, how it is drawn, Use and Send to chat."
---
# Animation library

Studio's Animation library: every reusable animation item (rigs, motion clips, expressions, faces, looks, templates, card methods, effect stacks, storyboards, edit lists, sounds) with previews, folders, tags and collections, and the item window: live preview, motions to try, settings, how it is drawn, Use and Send to chat.

## What it is

- One list of every reusable animation item: rigs, motion clips, face expressions and part sets, looks, saved templates, card methods, effect stacks, storyboards and video edit lists (of your chats and projects), sound effects. Built-ins (the asset library's rigs in each art style, motions, sounds) show too (Built-in box): read only, duplicate to change.
- Each item stays in its own store (your wiki's Templates folders, the chat or project, the sound folder); the library only lists and files them.
- The item window: everything about one item in one place, and the way to hand exactly that item (with your settings) to a chat.

## Where in the UI

- Studio > Animation library tab (Studio stripe icon, `/open studio`).
- Every card has a preview, loaded as it scrolls into view: a rig's picture (Bones: its joints), a motion clip looping on a matching library character (still with reduced motion), an expression on a face, a look / template / card / effect sample, a storyboard's first panel, a sound's waveform. The style picker keeps one art style (Rounded, Simple, Professional); clips and faces play in it. Packs: turn packs or items off ([[Manual/Visuals]]).
- Left: Folders (Everything, Not in a folder, your folders as a/b, Packs/<style>/<group>), Collections (one film or project), Tags. Phone: one picker above the list. Search covers names, descriptions, folders, tags and collections; the kind picker narrows to one kind.
- Card click (or Enter): the item window. Card menu (right-click too): Details (the item window), Edit JSON / View JSON (looks and templates: their Create editor; storyboards and edit lists: their windows; sounds: Play), Still picture... (rigs), Duplicate, Move to folder, Tags, collections, Move to Trash (Undo). Drag a card onto a folder or collection to file it (desktop).
- Trash button: deleted items with Restore (folders, tags, collections kept).

![[Manual/Attachments/Media and gallery/studio-library.webp]]

*The Animation library: folders and tags left, rigs and motion clips right.*

## What you can do

### The item window

- A pop-up window like any tool window: its header menu docks it beside the chat, floats it or puts it over the chat; fullscreen; Ctrl+K lists it. One window: opening another item replaces it. Phone: a full-height sheet.
- Header: name, kind, source (Built-in pack, Built-in or Yours), art style and pack group, folder, collections, tags. Pack items: In use (turns that pack item on or off for your renders).
- Preview (left; on a phone on top): the item drawn live by the animation engine. Play / Pause (a picked motion), Dark / Light (the page it is drawn on), Bones (joints and bones at rest), Next to a person (its real size beside a person of the same style), View (side, three-quarter, front where drawn), State (open, closed, off ... where the item has them), Expression (faces), Try on (motion clips and expressions: any rig they suit).
- Motions tab: every motion that suits the item (by its kind and body plan, and its own states); pick one to play it, again to stop.
- Settings tab: colour slots (rigs) and variants (gender, hair style, skin tone ...), motion settings (speed, stride, bounce ...), and the fields of other items (a look's palette and fonts, an effect's strength ...). The preview follows as you change them. Save keeps a new version of your item; built-ins say Duplicate to edit (your own copy with those colours). Variants and motion settings go with Send to chat and Use; they are not stored in the item.
- How it's drawn tab: template, body plan, drawn view, real size, units, ground, shadow, outline, the base it was made from, the pack file and its builder script; Checks (the same self-check the asset tools run; Check again); the parts tree (each part's joint, pivot, z order and drawings); views and states (what each changes); variants; face parts and their drawings; colour slots; the art style's sheet rules; version history (your items). Motion clips: length, travel, which rigs it is for, each joint's keys.
- Use tab: how the agent uses it by name, the make tool call with your settings (Copy call, Copy ref), Open in Create (the form filled with it), Insert into storyboard (a character block in the chat's storyboard, with the motion; no chat open: pick one; a chat with no storyboard: one click on Create a storyboard for <chat> and insert).
- JSON tab: the item as stored; read only for built-ins, Save JSON for yours.
- Still picture... (rigs, header): set the facing and joint angles; Save to Gallery renders one picture (recipe `cutout` with `still: true`).

![[Manual/Attachments/Animation library/item-overview.webp]]

*The item window: a rig's header, live preview with its switches, and the motions that suit it.*

### Send to chat

- Send to chat... (header): pick a chat (this chat first, open chats, recent ones, search, or New chat). That chat opens with a Studio item chip in its message box: the item plus the view, state, motion, colours, variant and motion settings you picked. With a preview (on by default) also attaches the picture as drawn now (a short loop when a motion plays), so you and the agent see it.
- With your next message the agent gets the item's ref, your settings and the exact make tool call (`animate_puppets`, `make_graphic` or `draw_custom`) that draws it that way, so it uses precisely this. The chip can be pinned to the chat or removed like any other attached item.

## Agent tools

- `find_visual` `action: "list"` (`query`, `kind`, `folder`, `tag`, `collection`) lists the library by ref (`rig:Grey fox`, `rig:builtin/rounded/fox`, `storyboard:chat/<id>/<board>`); `action: "organise"` (`ref` | `refs`, `folder`, `tags` | `add_tags` / `remove_tags`, `collection` / `remove_collection`) files them. Listing needs no approval ([[Manual/Visuals]]).
- `show_rig` / `show_motion` with a name: the full JSON the item window shows.

## Settings

- Settings > Roles > Image > Options > Visuals: Default art style (the style previews and plain rig names use) and Manage packs (also the library's Packs button: built-in packs and items on or off).

## Automations

- None of its own; automations that call the visual tools use the same items by name.

## Tips & limits

- Previews and the item window need no model; they render on the server and are kept until the item changes.
- Every change previews live before you save it (a look's colours, a card's params, an effect stack's settings, a face's size).
- The chip carries the settings; the attached preview is only a picture of them, the agent renders the item itself.

## See also

- [[Manual/Media and gallery]]: Studio, Gallery, image editor
- [[Manual/Studio create]]: the Create tab and its forms
- [[Manual/Visuals]]: the visual tools (`make_graphic`, `draw_custom`, `animate_puppets`, `find_visual`), rigs, motions, packs
- [[Manual/Storyboard]]: storyboards and character blocks
