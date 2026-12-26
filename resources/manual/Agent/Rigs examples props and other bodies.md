---
area: visuals
title: Rigs examples props and other bodies
summary: "Verified cutout examples to copy, one feature each, L1 then the part raised to L2: prop motions (drift, rain, spin, pulse, flicker, shake), two motions at once on one prop, vehicles driving in and out, birds flying, snakes and fish, plants swaying."
aliases: [Prop motion examples, Vehicle examples, Bird and fish examples]
---
# Rigs examples props and other bodies

Verified cutout examples to copy, one feature each, L1 then the part raised to L2: prop motions (drift, rain, spin, pulse, flicker, shake), two motions at once on one prop, vehicles driving in and out, birds flying, snakes and fish, plants swaying.

Each section is one request: the L1 call, then the same call with one part raised a level. Every call ran through `animate_puppets` and its frames were checked (tests/gallery/visuals/test_rigs_examples.py). Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples props and other bodies#<Section>`. Library items and their usual motions: [[Manual/Agent/Guides/Using library assets#L1 prop motions]]. Characters and params: [[Manual/Agent/Rigs examples library and motions]].

## A cloud that drifts and rains

A rain cloud drifts over the meadow while it rains.

L1. Shows: a prop clip by name in a beat (`rain` on an item with an emitter part), placed high with `y`.
Gotcha: props never move by themselves: name the motion in a beat, with a `length` (rain, drift and spin are long cycles).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "cloud", "rig": "cloud_with_rain", "at": "left", "y": "35%", "scale": "large"}], "beats": [{"who": "cloud", "do": "rain", "length": 4}]}
```

L2. Shows: two motions at once on one prop: `drift` plus `rain` with `"start": "with_previous", "layer": "add"`.
Gotcha: without `"layer": "add"` two beats of one item starting together do not mix: one replaces the other (`replaced` in the report).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "cloud", "rig": "cloud_with_rain", "at": "left", "y": "35%", "scale": "large"}], "beats": [{"who": "cloud", "do": "drift", "length": 4}, {"who": "cloud", "do": "rain", "start": "with_previous", "layer": "add", "length": 4}]}
```

L1. Shows: the note when the item has nothing to emit (a plain `cloud` cannot rain).
Gotcha: `rain needs a part that emits ... nothing falls` is a note, not an error: the render succeeds and shows no rain; pick `cloud_with_rain`.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "cloud", "rig": "cloud", "at": "centre", "y": "30%"}], "beats": [{"who": "cloud", "do": "rain", "length": 2}]}
```

## Spin and pulse

A gear turns, a die spins fast and a heart beats on a studio floor.

L1. Shows: `spin` (one turn per cycle about the drawing's centre) and `pulse` (grows and shrinks) side by side.
Gotcha: give every prop beat after the first `"start": "with_previous"`, or they play one after another.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "gear", "rig": "gear", "at": "left", "scale": "large"}, {"id": "die", "rig": "game_die", "at": "centre", "scale": "large"}, {"id": "heart", "rig": "anatomical_heart", "at": "right", "scale": "large"}], "beats": [{"who": "gear", "do": "spin", "length": 3}, {"who": "die", "do": "spin", "start": "with_previous", "length": 3}, {"who": "heart", "do": "pulse", "start": "with_previous", "length": 3}]}
```

L2. Shows: `speed` 2 doubles the die's turns, `params` `amp` 1.6 makes the heart beat bigger.
Gotcha: `speed` on a cycle with a `length` changes how many cycles fit, not how long the beat lasts.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "gear", "rig": "gear", "at": "left", "scale": "large"}, {"id": "die", "rig": "game_die", "at": "centre", "scale": "large"}, {"id": "heart", "rig": "anatomical_heart", "at": "right", "scale": "large"}], "beats": [{"who": "gear", "do": "spin", "length": 3}, {"who": "die", "do": "spin", "start": "with_previous", "length": 3, "speed": 2}, {"who": "heart", "do": "pulse", "start": "with_previous", "length": 3, "params": {"amp": 1.6}}]}
```

## Flicker and shake

A candle burns at night while an alarm clock rings.

L1. Shows: `flicker` waves an item's glow parts (the candle in its `lit` state), `shake` rattles the clock.
Gotcha: a candle or bulb only glows in its lit state: `"state": "lit"` on the character, else `flicker` has no glow to move.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "candle", "rig": "candle", "at": "left", "state": "lit", "scale": "large"}, {"id": "clock", "rig": "alarm_clock", "at": "right", "scale": "large"}], "beats": [{"who": "candle", "do": "flicker", "length": 3}, {"who": "clock", "do": "shake", "start": "with_previous", "length": 1}]}
```

L2. Shows: the clock rings twice: `times` 2 on the one-shot `shake`, then the second ring after a `wait`.
Gotcha: `times` and `length` on one beat: `length` wins; give `times` alone for repeats.

```json animate_puppets
{"recipe": "cutout", "scenery": "night", "characters": [{"id": "candle", "rig": "candle", "at": "left", "state": "lit", "scale": "large"}, {"id": "clock", "rig": "alarm_clock", "at": "right", "scale": "large"}], "beats": [{"who": "candle", "do": "flicker", "length": 3}, {"who": "clock", "do": "shake", "start": "with_previous", "times": 2}, {"who": "clock", "do": "shake", "wait": 0.8}]}
```

## A car drives through

A car drives across the park from one side out of the other.

L1. Shows: `drive` (wheels turn, body bobs) from `offscreen_left` to `offscreen_right`: it enters and leaves the frame.
Gotcha: `at: "left"` / `to: "right"` keep a vehicle whole in the frame (noted as moved in); use the `offscreen_*` words to pass through.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "car", "rig": "automobile", "at": "offscreen_left"}], "beats": [{"who": "car", "do": "drive", "to": "offscreen_right"}]}
```

L2. Shows: `speed` 1.8 for a quicker pass, `"camera": false` so the frame stays still while it crosses.
Gotcha: a car takes 8 s to cross at its own pace; raise `speed`, never cut the beat with a short `length` (it would stop in the frame).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "camera": false, "characters": [{"id": "car", "rig": "automobile", "at": "offscreen_left"}], "beats": [{"who": "car", "do": "drive", "to": "offscreen_right", "speed": 1.8}]}
```

## Birds, snakes and fish

A bird flies over a snake sliding through the grass; a fish swims through water.

L1. Shows: each body's travelling clip: `fly` (bird), `slither` (snake) at the same time.
Gotcha: a snake slithers slowly (25 s across the frame at its own pace); read the `stands ... at the end` note and give it `speed`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "bird", "rig": "bird", "at": "left", "y": "40%"}, {"id": "snake", "rig": "snake", "at": "left"}], "beats": [{"who": "bird", "do": "fly", "to": "right"}, {"who": "snake", "do": "slither", "to": "right", "start": "with_previous"}]}
```

L2. Shows: `speed` 3 on the snake so both arrive together.
Gotcha: a flier keeps its own `y` as its line (it rises and comes back to it); `to` as `[x, y]` moves it onto another line (noted).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "bird", "rig": "bird", "at": "left", "y": "40%"}, {"id": "snake", "rig": "snake", "at": "left"}], "beats": [{"who": "bird", "do": "fly", "to": "right"}, {"who": "snake", "do": "slither", "to": "right", "start": "with_previous", "speed": 3}]}
```

L1. Shows: `swim` on a fish, in mid-water with `y`, on `scenery` plain with a sea-blue `background`.
Gotcha: water is a background colour (or your own `elements_back`), not a scenery preset; `meadow` / `park` / `night` paint sky and grass over it.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "background": "#1d4e79", "characters": [{"id": "fish", "rig": "tropical_fish", "at": "left", "y": "55%"}], "beats": [{"who": "fish", "do": "swim", "to": "right"}]}
```

## Plants sway

A flower and a herb in the wind beside a resting fox.

L1. Shows: a plant in the cast sways by itself (its rest motion is `sway`), no beat needed.
Gotcha: plants in the cast are drawn by their ground line like everyone (higher on screen = behind); give `z` to place one yourself.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "herb", "rig": "herb", "at": "right"}, {"id": "bloom", "rig": "blossom", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left"}], "beats": [{"who": "fox", "do": "look_around", "length": 3}]}
```

L2. Shows: a beat on the plant: `sway` with `params` `amp` 2.5 for a gust.
Gotcha: a plant has no walk; plants take `sway`, `tremble` or a `state`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "herb", "rig": "herb", "at": "right"}, {"id": "bloom", "rig": "blossom", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left"}], "beats": [{"who": "fox", "do": "look_around", "length": 3}, {"who": "bloom", "do": "sway", "start": "with_previous", "length": 3, "params": {"amp": 2.5}}]}
```

## Related

- [[Manual/Agent/Guides/Using library assets]]: every prop's usual motion, states, shadow.
- [[Manual/Agent/Rigs and motion guide]]: motion families, params.
- [[Manual/Agent/Rigs examples looks and joints]]: colours, variants, states, map.
