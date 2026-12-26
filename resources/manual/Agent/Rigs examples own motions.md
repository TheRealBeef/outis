---
area: visuals
title: Rigs examples own motions
summary: "Verified examples to copy from L3 keys on one beat to L4 clips of your own: a keyed one-shot saved by name and retargeted, a travelling cycle with planted feet (travel, contacts), expressions with params of your own, follow-through down a tail, one clip with each body plan's own gait (by_plan), a held last pose."
aliases: [Own motion examples, save_motion examples, Motion clip examples]
---
# Rigs examples own motions

Verified examples to copy from L3 keys on one beat to L4 clips of your own: a keyed one-shot saved by name and retargeted, a travelling cycle with planted feet (travel, contacts), expressions with params of your own, follow-through down a tail, one clip with each body plan's own gait (by_plan), a held last pose.

Each section is one request: the nearest library clip or a keyed beat first, then the part the library lacks as a clip of your own. Every call ran through `animate_puppets` and its frames were checked (tests/gallery/visuals/test_rigs_examples.py). Read one section: `find_wiki` action `read`, target `Manual/Agent/Rigs examples own motions#<Section>`. Every clip key: [[Manual/Agent/Building rigs and motions guide#L4 write a motion clip]]. Own rigs: [[Manual/Agent/Rigs examples building your own]].

## A bow, keyed then saved

A presenter bows to the audience at the end of a talk.

L3. Shows: `do: "pose"` with `keys` (`t` in seconds, `pose {joint: degrees}`, `ease`) on one beat: no clip needed for a one-off move.
Gotcha: keyed poses are for this beat only; when the same move comes back in later scenes, save it as a clip (next call).

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "centre", "scale": "huge"}], "beats": [{"who": "ann", "do": "pose", "keys": [{"t": 0, "pose": {"chest": 0, "head": 0}}, {"t": 0.6, "pose": {"chest": 40, "head": 15}, "ease": "in_out"}, {"t": 1.4, "pose": {"chest": 40, "head": 15}}, {"t": 2, "pose": {"chest": 0, "head": 0}, "ease": "in_out"}]}]}
```

L4. Shows: the same move as a clip: `kind: "once"`, `length` = the whole move, keys `[[u, value, ease]]` with u = 0-1 of the length.
Gotcha: clip keys are in phase u (0-1), beat keys in seconds; copying beat times into a clip gives keys past u = 1 (an error).

```json animate_puppets
{"action": "save_motion", "motion": {"name": "Bow", "kind": "once", "length": 2, "description": "a polite bow: lean forward, hold, come back up", "channels": {"chest": {"rotate": [[0, 0], [0.3, 40, "in_out"], [0.7, 40], [1, 0, "in_out"]]}, "head": {"rotate": [[0, 0], [0.3, 15, "in_out"], [0.7, 15], [1, 0, "in_out"]]}}}}
```

L1. Shows: the saved Bow by name on two different rigs (a person and a dog: `chest` and `head` are standard joints on both), the dog slower with `speed`.
Gotcha: + rotate is clockwise in the rig's own right-facing coordinates; a character facing left is mirrored for you, so never flip the sign for it.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "ann", "rig": "person", "at": "left", "scale": "huge"}, {"id": "rex", "rig": "dog", "at": "right", "facing": "left"}], "beats": [{"who": "ann", "do": "Bow"}, {"who": "rex", "do": "Bow", "start": "with_previous", "speed": 0.7}]}
```

## A march with planted feet

A toy soldier marches stiffly across a shelf.

L1. Shows: the built-in walk with L2 params already gets close (`stride`, `bounce`, `amp` for the arms).
Gotcha: try params before writing a clip; build only for a rhythm the library has no clip for.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "sol", "rig": "person", "at": "left", "scale": "huge"}], "beats": [{"who": "sol", "do": "walk", "to": "right", "params": {"stride": 1.3, "bounce": 0.3, "amp": 1.6}}]}
```

L4. Shows: an inline cycle in the beat's `do` (try it before saving): expressions of `p` (phase), `travel` (rig units per cycle) and `contacts` (when each leg is down) so the feet stay planted.
Gotcha: a travelling cycle without `contacts` slides its feet; mark each foot's ground share of the cycle.

```json animate_puppets
{"recipe": "cutout", "scenery": "studio", "characters": [{"id": "sol", "rig": "person", "at": "left", "scale": "huge"}], "beats": [{"who": "sol", "do": {"name": "March", "kind": "cycle", "length": 0.8, "travel": 1.2, "channels": {"leg_upper_l": {"rotate": "-28*stride*sin(tau*p)"}, "leg_upper_r": {"rotate": "28*stride*sin(tau*p)"}, "leg_lower_l": {"rotate": "30*max(0, sin(tau*p))"}, "leg_lower_r": {"rotate": "30*max(0, -sin(tau*p))"}, "arm_upper_l": {"rotate": "40*amp*sin(tau*p)"}, "arm_upper_r": {"rotate": "-40*amp*sin(tau*p)"}, "chest": {"rotate": -3}, "root": {"y": "-0.03*bounce*abs(sin(tau*p))"}}, "contacts": {"foot_l": [[0.5, 1.0]], "foot_r": [[0.0, 0.5]]}}, "to": "right"}]}
```

## A tail lash with a param of your own

An angry cat lashes its tail, harder as it gets crosser.

L1. Shows: the library layer `tail_wag` with `amp`.
Gotcha: `tail_wag` is a friendly wag; a different feel needs a different curve, not just a bigger `amp`.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "cat", "rig": "cat", "at": "centre", "scale": "large"}], "beats": [{"who": "cat", "do": "tail_wag", "length": 2, "params": {"amp": 1.5}}]}
```

L4. Shows: `params {name: {default, min, max}}` used in the expression (`lash`), set per beat like any param, and `follow` that sends the swing down the tail chain with a delay.
Gotcha: a param name must be declared in the clip's `params`; an undeclared name in an expression is an error that lists the allowed names.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "cat", "rig": "cat", "at": "centre", "scale": "large"}], "beats": [{"who": "cat", "do": {"name": "Tail lash", "kind": "cycle", "length": 0.6, "params": {"lash": {"default": 30, "min": 0, "max": 60}}, "channels": {"tail_1": {"rotate": "lash*sin(tau*p)"}}, "follow": [{"chain": ["tail_1", "tail_2", "tail_3"], "delay": 0.08, "gain": 1.2}]}, "length": 1}, {"who": "cat", "do": {"name": "Tail lash", "kind": "cycle", "length": 0.6, "params": {"lash": {"default": 30, "min": 0, "max": 60}}, "channels": {"tail_1": {"rotate": "lash*sin(tau*p)"}}, "follow": [{"chain": ["tail_1", "tail_2", "tail_3"], "delay": 0.08, "gain": 1.2}]}, "length": 1.5, "params": {"lash": 55}}]}
```

## One clip, each body's own gait

A fox and a rabbit scamper off together with one motion name.

L4. Shows: a cycle with `by_plan {plan: {use: <clip>}}`: on a hopping animal the rabbit plays `hop`, everyone else the clip's own channels.
Gotcha: without `by_plan` a rabbit would swing its legs like a fox; plans are `paw`, `hoofed`, `hopping`, `long_neck`, `heavy`, `upright`, `perching`, `waddling` (`show_rig` gives an item's plan).

```json animate_puppets
{"action": "save_motion", "motion": {"name": "Scamper", "kind": "cycle", "length": 0.6, "travel": 1.8, "description": "a quick light run; hoppers hop", "channels": {"arm_upper_l": {"rotate": "30*stride*sin(tau*p)"}, "arm_upper_r": {"rotate": "-30*stride*sin(tau*p)"}, "leg_upper_l": {"rotate": "-30*stride*sin(tau*p)"}, "leg_upper_r": {"rotate": "30*stride*sin(tau*p)"}, "root": {"y": "-0.05*bounce*abs(sin(tau*p))"}}, "by_plan": {"hopping": {"use": "hop"}}}}
```

L1. Shows: the saved Scamper by name on both.
Gotcha: two animals crossing on one ground line run into each other (noted); give each its own `y` (lower on screen = nearer, drawn in front).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox", "at": "left", "y": "72%"}, {"id": "bun", "rig": "rabbit", "at": "left", "y": "88%"}], "beats": [{"who": "fox", "do": "Scamper", "to": "right"}, {"who": "bun", "do": "Scamper", "to": "centre", "start": "with_previous"}]}
```

## A held last pose

A dog sits down and stays sitting.

L4. Shows: `hold: true` on a one-shot clip keeps its last pose after the beat; a layer (`tail_wag`, `"layer": "add"`) plays on top while it sits.
Gotcha: without `hold` a one-shot eases back to the rest pose when the beat ends; a later main beat (a `nod`) replaces the held pose, so add moves on top with `"layer": "add"`.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "rex", "rig": "dog", "at": "centre", "scale": "large"}], "beats": [{"who": "rex", "do": {"name": "Sit", "kind": "once", "length": 1, "hold": true, "channels": {"hips": {"rotate": [[0, 0], [1, -28, "out"]]}, "leg_upper_l": {"rotate": [[0, 0], [1, 60, "out"]]}, "leg_upper_r": {"rotate": [[0, 0], [1, 60, "out"]]}, "leg_lower_l": {"rotate": [[0, 0], [1, -70, "out"]]}, "leg_lower_r": {"rotate": [[0, 0], [1, -70, "out"]]}, "arm_upper_l": {"rotate": [[0, 0], [1, 28, "out"]]}, "arm_upper_r": {"rotate": [[0, 0], [1, 28, "out"]]}, "root": {"y": [[0, 0], [1, 0.25, "out"]]}}}}, {"who": "rex", "do": "tail_wag", "layer": "add", "length": 2}]}
```

## Related

- [[Manual/Agent/Building rigs and motions guide]]: every clip key, eases, python.
- [[Manual/Agent/Rigs examples building your own]]: own rigs, emitters, swaps, python.
- [[Manual/Agent/Rigs examples library and motions]]: library clips and params first.
