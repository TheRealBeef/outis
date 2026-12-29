---
area: visuals
title: Making interiors
summary: "Agent guide to room sets in Outis: an interior (back and side walls, floor, ceiling, materials) with fixtures and furniture in named slots, as data the cutout scenery takes; using and changing a set, building one with its missing fixtures, checking it on the review sheet; the reusable set prompt."
aliases: [Interiors guide, Room sets, Rooms guide, Making rooms, Set prompt]
---
# Making interiors

Agent guide to room sets in Outis: an interior (back and side walls, floor, ceiling, materials) with fixtures and furniture in named slots, as data the cutout scenery takes; using and changing a set, building one with its missing fixtures, checking it on the review sheet; the reusable set prompt.

## Using a set

`scenery {"room": "<set>"}` draws the room behind the cast: the back wall, two side walls in perspective, floor, ceiling line, and every slot's item at its real size on its plane. The cast walks on the floor and sorts with floor items on the one ground-line order (in front of a table when nearer, behind it when further back). Sets: `animate_puppets about=rooms` lists them, with every key.

```json animate_puppets expect=room+Kitchen
{"recipe": "cutout", "still": 1.5, "scenery": {"room": "kitchen"}, "characters": [{"id": "ann", "rig": "person", "at": "left"}], "beats": [{"who": "ann", "do": "walk", "to": "right"}]}
```

Change any part over a set: `walls` / `floor` `{material, colour}`, `ceiling {colour}`, `size` (a room kind with its real size, e.g. `"kitchen"`, `"classroom"`, `"station_hall"`, or `{kind, width, height, depth}` in metres; depth = the back wall behind the cast's ground line, and about 1.5 m more floor shows in front of it), and `slots`: a slot given replaces that slot's entry, `null` empties it.

```json animate_puppets expect=room+Kitchen
{"recipe": "cutout", "still": 0.5, "scenery": {"room": {"set": "kitchen", "walls": {"material": "wallpaper", "colour": "yellow"}, "floor": {"material": "tiles", "colour": "grey"}, "slots": {"floor_front_right": null, "floor_middle_right": {"item": "potted_plant"}}}}, "characters": [{"id": "ann", "rig": "person", "at": "centre"}], "beats": [{"who": "ann", "do": "wave"}]}
```

A room from parts is the same object without `set` (unfilled parts take the defaults: white paint, brown boards, no items).

- Wall materials: paint, wallpaper, tiles, brick, wood. Floor: boards, tiles, carpet, stone. Colours: the colour words or `#rrggbb`. Each art style draws them its own way (style sheet `room` block).
- Slots: `wall_left` / `wall_centre` / `wall_right` (back wall), `side_left` / `side_right` (side walls, foreshortened, facing into the room; a long room also has `_back` and `_front` of each, e.g. `side_left_front`), `ceiling`, `floor_<back|middle|front>_<left|centre|right>`. The back row stands against the back wall, the middle row 0.4 of the depth back, the front row 0.9 m in front of the cast's ground line. Columns follow the width a 16:9 frame shows at that row (about 4.4 m at the front, 5.5 m at the back wall), not the room's full width. Side-wall items are projected with their wall; the ceiling item hangs in the middle of the room, `shift_cm` moves it (over a table).
- A slot entry: `item` (any library item), `state`, `variant`, `facing`, `size_cm` (its drawn height, `h`, or `{h, w, d}`), `mount_cm` (wall: its bottom above the floor; ceiling: how far its top hangs below the ceiling), `shift_cm` `[right, nearer]` (back wall `[right, 0]`, side walls `[0, nearer]`).
- Lamps: `state: "on"` shows the lamp's own glow; it does not light the room.
- An item's place comes from its items row `room {place, mount_cm, through, clear_cm}` (window and cupboards: wall; ceiling lamp: ceiling); no row = a floor item. A wall item in a floor slot, or the reverse, is an error naming the right slots.
- Slot items are scenery: beats cannot address them. A prop the cast uses (a mug, a pan) is a character.
- Perspective: a room sets `perspective` 1 unless the call gives one; under 0.3 is an error (the walls would not recede). The ground line defaults to 0.8 of the height.
- Scale: px per metre comes from the cast's real sizes, so a door stays taller than the person and a table reaches their hip.
- Buildings link to their sets: items row `interiors` (house: kitchen). Cut from an outside scene (`scenery "park"` with a `house` character) to `{"room": "kitchen"}` for outside then inside; `about=rooms` lists the links. Naming a building as a set is an error naming its rooms.
- Storyboards take the same `scenery {"room": ...}` per panel; an animation draws one backdrop (its first panel's).

## Checks

The engine never moves what a call placed. It refuses or reports:

- Errors: an unknown slot or key, an item that is not in the library, a wall item in a floor slot (or the reverse), an item off its plane (floating or sunk), an item whose top passes the ceiling or that reaches through a side wall or into the back wall, slot neighbours overlapping more than 8 cm, a floor item inside a working face's clear floor (items row `clear_cm`: counter, cooker, fridge 80 cm) or hiding more than half of it, a perspective under 0.3.
- Notes: a door lower than the tallest cast member plus headroom; a cast member behind the back wall, outside a side wall or standing inside a footprint (when); the room line: floor seen, area free to walk, back wall y, eye level, materials, slots.

- `room-check` also reports what the picture hides (16:9, every style): an item more than 25 % outside the frame, one more than 60 % behind others, a ceiling item in front of a wall item.

## Composition

A set reads as the room it is only when it is full like a real one:

- Real size: start from the room kind's `size` (a kitchen about 4 x 4.3 m of floor, a classroom 8 m wide); never a hall for a small room.
- Fill three places: the back wall run (the fixtures that say what the room is), the middle row (the furniture people use: a table, desks, a bed), and at least one side wall (a door, a shelf, a board). The front row is for one or two near things (a plant, a chair back).
- Keep one walking lane from the front to the back row, and the clear floor in front of every working face (counter, cooker, fridge, a blackboard).
- Nothing important hidden: put the middle-row furniture in front of tall fixtures (a fridge, a wardrobe) or of a part of the run, not over the low working face.
- Both side walls: bare walls read as unfinished in a long narrow room (carriage, cabin); repeat a window in the `_back`, middle and `_front` slots.
- Vary the standard things between sets: plants (`potted_plant`, its white pot, `snake_plant`, `indoor_tree`), windows (`window`, `curtained_window`, `arched_window`, `office_window`), doors (`door`, `glazed_door`, `entrance_doors`), lamps (`ceiling_lamp`, `globe_lamp`, `strip_light`, `chandelier`). A room without a plant is fine.

## Building a set

One builder, one set, alone:

1. `python scripts/dev/assets/asset_tool.py room-prompt <set> --about "..." --building <item>` prints the prompt below, filled (slots, materials, the fixtures there are, which items still lack packs).
2. List the room's items. Library items (chair, table, bed, toilet ...) are reused; every missing fixture is made with the fixture kit `scripts/dev/assets/items/_fixture.py` (worked fixture `kitchen_counter.py`: one SKELETON, PROPS and colours per style, `run()` gives check sheets and `--save`). Fixtures are front-view `object_rigid` items. Give each an items row: `asset_tool.py row <item> '{"name": ..., "kind": "object", "group": "objects", "drawn": "front", "views": ["front"], "room": {"place": "wall", "mount_cm": 90}}'`.
3. Write `<set>.json` (`id`, `name`, `about`, `size`, `walls`, `floor`, `ceiling`, `slots`; example: `resources/assets/interiors/kitchen.json`).
4. `asset_tool.py room-check <set>.json` until clear: every slot's item in every style, places, planes, overlaps, door height against a 180 cm person, building links.
5. `asset_tool.py room-sheet <set>.json -o sheet.png` and look at it: per style the set with a person walking in front of then behind the furniture, the dark theme, the empty shell.
6. `asset_tool.py room-save <set>.json`, then add the set id to its building's row: `asset_tool.py row house '{"interiors": ["<set>"]}' --append` (`--append` adds to the row's lists; without it a list is replaced).

## Prompt

The reusable set prompt; `asset_tool.py room-prompt` fills `{set}`, `{about}`, `{building}`, `{state}`, `{slots}`, `{places}`, `{materials}`, `{size}`, `{rows}`, `{style_rooms}`, `{fixtures}`, `{example}`.

```text
Build the room set "{set}" for Outis's cutout engine: {about}. It is inside: {building}. State: {state}.

A set is data: resources/assets/interiors/{set}.json. The engine draws the shell (back wall, two side walls in perspective, floor, ceiling) in each art style and places each slot's library item at its real size on its plane. Every item must exist in all three styles (rounded, simple, professional).

Slots: {slots}. Columns follow the width the 16:9 frame shows, the ceiling item hangs in the middle of the room. Back row floor items stand against the back wall, the middle row half way back, the front row {rows} m in front of the cast's ground line.
Places: {places}.
Materials: {materials}.
Size: {size}.
Composition: fill the back wall run, the middle row and at least one side wall; keep one walking lane and the clear floor in front of every working face; nothing important hidden behind furniture.
How each style draws a room:
{style_rooms}
Fixtures there are: {fixtures}.

Steps:
1. Choose what the room holds: 8-12 items, the ones that say what room it is first (a classroom's blackboard and desks), the room kind's real size, and the composition rule: the back wall run, the middle row and at least one side wall filled, one walking lane, the clear floor in front of every working face, nothing important hidden. Reuse library items (find_visual action=list kind=rig); a missing item is a new fixture.
2. Each new fixture: copy scripts/dev/assets/items/kitchen_counter.py, keep its structure (SKELETON, PROPS per style, COLOURS per style, build), draw it front-on with the kit (_fixture.py: slab, door, drawer, handle, top_band, plinth, poly). size_cm h is the full drawn height (tap, legs, lamp cord included). Run it until every style's self-check is clear; look at the sheets; --save. Then its items row (name, kind object, group objects, drawn front, views [front], room place and mount_cm for wall and ceiling items, through true for a door or gate people walk through, clear_cm for a working face people stand at).
3. Write the set file like the example; shift_cm only to pair items (chairs at a table); never to hide an overlap error: pick another slot or a smaller size_cm.
4. room-check until clear, room-sheet and look at every frame: items on their planes, nothing cut by a wall, the person in front of and behind the furniture, the door taller than the person, light and dark readable. Plants, doors, windows and lamps differ from the neighbouring sets where the room allows.
5. room-save; add the set to its building's interiors row (row ... --append).

Example (kitchen):
{example}

Report: the set file, new fixtures and their sheets, the review sheet path, anything the checks reported that you left (say why).
```
