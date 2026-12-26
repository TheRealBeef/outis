---
area: visuals
title: Rigs examples library and motions
summary: "Verified cutout examples to copy, one feature each, L1 then the part raised to L2: looking up rigs and motions, one walk in each body's own gait, params on a beat and on a character, repeats and pace, standing and one-shot moves, layer motions on top, what a character does between beats."
aliases: [Rig examples, Motion examples, Library rig examples]
---
# Rigs examples library and motions

Verified cutout examples to copy, one feature each, L1 then the part raised to L2: looking up rigs and motions, one walk in each body's own gait, params on a beat and on a character, repeats and pace, standing and one-shot moves, layer motions on top, what a character does between beats.

Each section is one request: the L1 call first, then the same call with one part raised a level (escalate the part, not the call). Every call ran through `animate_puppets` and its frames were checked; a test runs them all (tests/gallery/visuals/test_rigs_examples.py). `Shows:` says what it demonstrates, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples library and motions#<Section>`. More: [[Manual/Agent/Rigs examples props and other bodies]], [[Manual/Agent/Rigs examples looks and joints]], [[Manual/Agent/Rigs examples building your own]], [[Manual/Agent/Rigs examples auto-rig and video]], [[Manual/Agent/Rigs examples physics and IK]], [[Manual/Agent/Rigs examples attach and layers]]. The guide: [[Manual/Agent/Rigs and motion guide]].

## Look up rigs and motions

Find the names before writing a call: the library rigs, the built-in motions, and the full JSON of one.

L1. Shows: every rig name (your saved ones first, then the library in the default art style).
Gotcha: guessing a name (`"rig": "puppy"`) is an error; copy it from this list.

```json find_visual
{"action": "list", "kind": "rig"}
```

L1. Shows: every motion with its kind (cycle / once / additive), length and the joints it drives.
Gotcha: `stalk` and `talk_hands` are layers that play in place; travelling motions are the gaits, `crouch_pounce`, `roll`, `drive`, `slither`, `swim`, `sail`, `fly`.

```json find_visual
{"action": "list", "kind": "motion"}
```

L1. Shows: a library rig in full: parts, joints, colour slots (`fur`, `belly` ...), states and views.
Gotcha: colour slot and part names differ per rig; read them here before `colours` or `map`.

```json find_visual
{"action": "show", "kind": "rig", "name": "fox"}
```

L1. Shows: a built-in clip in full (channels, keys, contacts): the template to copy for your own.
Gotcha: a clip you save under a built-in's name (`wave`) replaces it in every call of this account; save yours under a new name.

```json find_visual
{"action": "show", "kind": "motion", "name": "wave"}
```

## One walk in each body's own gait

A dog and a horse cross the meadow together on the same word.

L1. Shows: `walk` plays each animal's own gait (dog paw walk, horse four-beat hoofed walk) from one name.
Gotcha: there is no `trot` or `amble` to pick per animal; `walk`, `run` and `gallop` adapt to the body plan.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left_edge"}, {"id": "horse", "rig": "horse", "at": "centre"}], "beats": [{"who": "dog", "do": "walk", "to": "left"}, {"who": "horse", "do": "walk", "to": "right_edge", "start": "with_previous"}]}
```

L2. Shows: `speed` as a number: the dog at 1.8 x its pace keeps up with the horse.
Gotcha: a small animal beside a big one is drawn at real size and covers ground at its own pace (at L1 the dog takes 7.8 s, the horse 3.9 s); read the `stands ... at the end` note and speed up the slow one or slow the fast one.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left_edge"}, {"id": "horse", "rig": "horse", "at": "centre"}], "beats": [{"who": "dog", "do": "walk", "to": "left", "speed": 1.8}, {"who": "horse", "do": "walk", "to": "right_edge", "start": "with_previous"}]}
```

## Params on one beat

A dog walks across the meadow, then with a longer, flatter, leaning stride.

L1. Shows: the built-in walk by name, placed by words.
Gotcha: a word place (`left`) on a wide rig is moved in to keep it whole (noted); use `offscreen_left` to enter from outside.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "right"}]}
```

L2. Shows: `params` on the beat: `stride` 1.4 (longer steps), `bounce` 0.5 (flatter), `lean` 6 (degrees forward).
Gotcha: motion params go inside `params`; `"stride": 1.4` straight on the beat is an error (next call).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "right", "params": {"stride": 1.4, "bounce": 0.5, "lean": 6}}]}
```

L2. Shows: the error a param outside `params` gives, with the fix.
Gotcha: copy the fix from the message instead of guessing another key.

```json animate_puppets error
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "right", "stride": 1.4}]}
```

## Params on a character

Two dogs of one breed: a heavy old dog plods, a puppy bounds.

L1. Shows: two characters on one rig already differ a little (timing and swing vary per id).
Gotcha: identical twins need `"vary": false` on the character; without it they never move in perfect step.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "old", "rig": "dog", "at": "left"}, {"id": "pup", "rig": "dog", "at": "left_edge", "y": "86%", "scale": "small"}], "beats": [{"who": "old", "do": "walk", "to": "centre"}, {"who": "pup", "do": "run", "to": "right", "start": "with_previous"}]}
```

L2. Shows: `params` on the character apply to all its beats: the old dog's short, low steps, the pup's extra bounce and energy.
Gotcha: params on the character and on a beat merge, the beat's win; set the character's once rather than repeating them per beat.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "old", "rig": "dog", "at": "left", "params": {"stride": 0.7, "bounce": 0.4, "energy": 0.6}}, {"id": "pup", "rig": "dog", "at": "left_edge", "y": "86%", "scale": "small", "params": {"bounce": 1.8, "energy": 1.5}}], "beats": [{"who": "old", "do": "walk", "to": "centre"}, {"who": "pup", "do": "run", "to": "right", "start": "with_previous"}]}
```

## Repeats and pace

A presenter nods three times, then waves for a while.

L1. Shows: a standing move by name plays once at its own pace.
Gotcha: one nod lasts under a second; ask for repeats with `times`, not by listing three nod beats.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "centre", "scale": "huge"}], "beats": [{"who": "ann", "do": "nod"}, {"who": "ann", "do": "wave"}]}
```

L2. Shows: `times` 3 repeats the nod (one-shots and cycles alike), `speed` 0.7 slows it, `length` 3 makes the wave last 3 s.
Gotcha: `length` wins over `times` on the same beat; give one of them.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "centre", "scale": "huge"}], "beats": [{"who": "ann", "do": "nod", "times": 3, "speed": 0.7}, {"who": "ann", "do": "wave", "length": 3}]}
```

## Standing and one-shot moves

A fox spots a cat, crouches and pounces; the cat cowers, then flinches.

L1. Shows: one-shots by name (`crouch`, `crouch_pounce` travelling to a place, `cower`, `flinch`), two characters acting together with `start: with_previous`.
Gotcha: `fall` and `drop` are object clips (a thing dropping in from above); on an animal they play with a note and it starts off screen.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox", "at": "left"}, {"id": "cat", "rig": "cat", "at": "right", "facing": "left"}], "beats": [{"who": "fox", "do": "crouch"}, {"who": "fox", "do": "crouch_pounce", "to": "centre"}, {"who": "cat", "do": "cower", "start": "with_previous"}, {"who": "cat", "do": "flinch"}]}
```

L2. Shows: `wait` (seconds before a beat) builds suspense, `speed` 0.6 makes the crouch slow and deliberate.
Gotcha: a long wait is filled by the rest motion and noted; keep it under 2 s or give the character something to do.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox", "at": "left"}, {"id": "cat", "rig": "cat", "at": "right", "facing": "left"}], "beats": [{"who": "fox", "do": "crouch", "speed": 0.6}, {"who": "fox", "do": "crouch_pounce", "to": "centre", "wait": 0.8}, {"who": "cat", "do": "cower", "start": "with_previous"}, {"who": "cat", "do": "flinch"}]}
```

## Layer motions on top

A dog wags its tail while it walks; a cow grazes and flicks an ear.

L1. Shows: a layer clip (`tail_wag`, `ear_flick`, `talk_hands`, `blink`, `tremble` ...) on top of a running beat with `"start": "with_previous", "layer": "add"`.
Gotcha: without `"layer": "add"` two beats of one character do not mix: the later one replaces the earlier from its start.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "right"}, {"who": "dog", "do": "tail_wag", "start": "with_previous", "layer": "add", "length": 3}]}
```

L2. Shows: the layer's own `length` (seconds) over a 3 s graze, so the ear keeps flicking.
Gotcha: a layer without `length` plays one cycle (an ear flick is 0.4 s) and stops.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "cow", "rig": "cow", "at": "centre"}], "beats": [{"who": "cow", "do": "graze", "length": 3}, {"who": "cow", "do": "ear_flick", "start": "with_previous", "layer": "add", "length": 3}]}
```

L1. Shows: `stalk` (weight shifts, tail flicks, a rear-leg wiggle) is a layer over a held `crouch`: the fox gets ready to pounce.
Gotcha: `stalk` does not crouch or travel by itself; to creep across the frame use `walk` with `"speed": "slow"`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox", "at": "centre"}], "beats": [{"who": "fox", "do": "crouch", "length": 2}, {"who": "fox", "do": "stalk", "start": "with_previous", "layer": "add", "length": 2}]}
```

## Between beats

A presenter waves, looks round while she waits, then nods.

L1. Shows: between and after beats a character plays its rest motion (`idle`: breathing; plants `sway`).
Gotcha: the wait is noted (`waits 2.0s ... between beats`): a long idle reads as a pause in the action.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "centre", "scale": "huge"}], "beats": [{"who": "ann", "do": "wave"}, {"who": "ann", "do": "nod", "wait": 2}]}
```

L2. Shows: `rest` on the character sets what it does between beats (here `look_around`), named in the wait note.
Gotcha: a long cycle as `rest` (drift, spin) runs whole cycles; put long cycles in beats with a `length` instead.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "centre", "scale": "huge", "rest": "look_around"}], "beats": [{"who": "ann", "do": "wave"}, {"who": "ann", "do": "nod", "wait": 2}]}
```

## Related

- [[Manual/Agent/Rigs and motion guide]]: the procedure by level.
- [[Manual/Agent/Cutout animation guide]]: beats, places, timing.
- [[Manual/Agent/Rigs examples props and other bodies]]: props, vehicles, birds, fish, snakes.
