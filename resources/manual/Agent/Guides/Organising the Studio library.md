---
area: visuals
title: Organising the Studio library
summary: "Agent guide to the Studio library in Outis: list every reusable item by ref, file items into folders, tag them and gather them in collections, find them again and reuse them by name in make_graphic and edit_video; calls to copy."
aliases: [Studio library guide, Animation library guide, Library organisation guide]
---
# Organising the Studio library

Agent guide to the Studio library in Outis: list every reusable item by ref, file items into folders, tag them and gather them in collections, find them again and reuse them by name in make_graphic and edit_video; calls to copy.

The Studio window's Animation library lists, per user: saved looks, templates, cards, effect stacks, rigs, motion clips, expressions, faces, the library assets (rigs in each art style) and built-in motions, storyboards and video edit lists of the user's chats and projects, and sound effects. The user organises it there too; your changes show at once. Every call below runs as written.

## Procedure

1. Before making a look, card, rig or motion, list the library (`find_visual` `action=list` with a `query` or `kind`): reuse or extend what is there (L1).
2. Save new items with their own action (`save_look`, `save_rig`, `save_motion` ...); same name = a new version.
3. Right after saving, file the item: `find_visual` `action=organise` with a folder, tags and the current work's collection (L2).
4. Reuse by name in later calls, never by copying JSON ([[#L1 find and reuse by name]]).
5. Library assets (built-in rigs) live in `Packs/<Style>/<Group>`; tag them and add them to collections like your own items; `delete_*` is for your own items (the user turns packs off instead). Using them: [[Manual/Agent/Guides/Using library assets]].

## Refs

Each item has a ref `kind:name`: `look:Harbour Night`, `template:Episode title`, `card:Price tile`, `effect:<name>`, `rig:<name>`, `motion:<name>`, `expression:<name>`, `face:<name>`; built-ins `rig:builtin/rounded/fox` (library assets, `<style>/<item>`), `motion:builtin/walk`; scoped items `storyboard:chat/<id>/<board>`, `video:project/<id>/<video>`; sounds `sfx:<name>`. `find_visual action=list` with no kind (or with `query`, `folder`, `tag`, `collection`) prints them; with a `kind` alone it lists that kind by name.

## L1 find and reuse by name

Save items with their own actions (they land in the library), then list and reuse them by name:

```json draw_custom expect=Saved+look
{"save_look": {"name": "Harbour Night", "parts": {"base": "editorial", "colour": {"kind": "duotone", "hue": 210, "hue2": 30}}}}
```

```json make_graphic expect=Saved+card
{"action": "save_card", "card": {"name": "Price tile", "method": "figure", "variant": "banner", "map": {"name": "label", "price": "value"}}}
```

```json find_visual expect=Harbour+Night
{"action": "list", "kind": "look"}
```

```json find_visual expect=card:Price+tile
{"action": "search", "query": "price"}
```

- Filters: `query` (words in name, folder, tags, collections), `kind`, `folder` (sub folders included; `""` = top level only), `tag`, `collection`.
- Reuse by name, never by copying the JSON: `look: "Harbour Night"`, `template: "Price tile"`, `saved: "<template>"`, `effects: ["<stack>"]`, rig / motion names in a cutout, `sfx:<name>` in edit_video, a storyboard id in `storyboard`.

```json make_graphic expect=Price
{"template": "Price tile", "name": "Trail Runner", "price": 129, "look": "Harbour Night"}
```

## L2 folders, tags, collections

- `folder`: a path up to 3 levels (`Shows/Signal`); `""` moves to the top.
- `tags` replaces the tags; `add_tags` / `remove_tags` change some.
- `collection` adds the items to a collection (a set across kinds, for one project or film); `remove_collection` takes them out.
- `ref` for one item, `refs` for several in one call.

```json find_visual expect=Organised
{"action": "organise", "refs": ["look:Harbour Night", "card:Price tile"], "folder": "Shows/Signal", "add_tags": ["episode"], "collection": "Signal and Noise"}
```

```json find_visual expect=Signal+and+Noise
{"action": "list", "collection": "Signal and Noise"}
```

```json find_visual expect=fur
{"action": "organise", "ref": "rig:builtin/rounded/fox", "add_tags": ["fur"]}
```

## L3 a tidy library

- Organise as you save: right after a `save_*` call, put the item in a folder and the current film's collection so the user finds it.
- One collection per piece of work (film, report, series); folders by kind of thing (`Characters/Animals`, `Brand`, `Shows/<name>`); tags for traits (`hero`, `dark`, `draft`).
- Before making a new look, card or rig, list the library: reuse or extend what is there (save under the same name = a new version, history kept).
- Deleting: each kind's `delete_*` action (`delete_look`, `delete_card`, `delete_rig` ...) moves it to the Trash; `restore_*` brings it back with its folder, tags and collections.

```json find_visual expect=Trash
{"action": "delete", "kind": "card", "name": "Price tile"}
```

```json find_visual expect=Restored
{"action": "restore", "kind": "card", "name": "Price tile"}
```

```json find_visual expect=Shows/Signal
{"action": "list", "collection": "Signal and Noise", "kind": "card"}
```

## Errors and repairs

- `no such item`: take the exact ref from `find_visual action=list` (names match case-insensitively).
- `at most 3 levels`: shorten the folder path.
- `nothing to change`: give `folder`, tags or a collection.
- A ref needs the form `<kind>:<name>`; the error lists the kinds.

## When to escalate

| You need | Level | Field |
| --- | --- | --- |
| find an item and use it | L1 | `find_visual` `action=list` `query` / `kind`, then its name |
| file items, tag them, group a project's items | L2 | `find_visual` `action=organise` `folder`, `tags`, `add_tags`, `collection` |
| tidy, remove, bring back | L3 | `delete_*` / `restore_*` |

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Guides/Using library assets]]: library items, styles, packs.
- [[Manual/Agent/Rigs and motion guide]], [[Manual/Agent/Building rigs and motions guide]]: saving rigs and motions.
- [[Manual/Agent/Guides/Looks and saved templates]], [[Manual/Agent/Guides/Making cards]].
