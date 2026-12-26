---
area: visuals
title: Cutout examples beats and timing
summary: "Verified animate_puppets recipe cutout examples, one feature per section, each a ladder L1 names -> L2 numbers -> L3 shape over time (-> L4 own motion): who moves when (start), wait / length / speed, motions on top (layers), jumps and landings, clip length (fit, end_hold, duration, still), held and keyed poses."
aliases: [Cutout timing examples, Beats examples, Cutout beats examples]
---
# Cutout examples beats and timing

Verified animate_puppets recipe cutout examples, one feature per section, each a ladder L1 names -> L2 numbers -> L3 shape over time (-> L4 own motion): who moves when (start), wait / length / speed, motions on top (layers), jumps and landings, clip length (fit, end_hold, duration, still), held and keyed poses.

Each block is a whole `animate_puppets` call: copy it, change the names. Every call was rendered through the real tool and its frames looked at; a test runs them all. Each rung raises one part, the rest stays L1. `Shows:` says what it renders, `Gotcha:` the mistake it avoids. Read the beat table in the result (`Beats: b0 ... applied | lengthened | shortened | cut`) to see the timing the engine used. Read one section: `find_wiki` action `read`, target `Manual/Agent/Cutout examples beats and timing#<Section>`. More: [[Manual/Agent/Cutout examples cast and places]], [[Manual/Agent/Faces examples characters]]. The rules: [[Manual/Agent/Cutout animation guide]], contract box `about=cutout`.

## Who moves when

Request: "Ann waves, then Ben waves back while the dog runs to Ann".

**L1** Shows: Ann waves; when she finishes Ben waves and, at the same moment, the dog runs to Ann.
Gotcha: the list is the story: a beat with no `start` begins when the beat above ends (with whatever started with it); `with_previous` starts with the beat above.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left_edge"}, {"id": "ben", "rig": "person", "at": "right_edge", "facing": "left", "colours": {"shirt": "#c8553d"}}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left"}], "beats": [{"who": "ann", "do": "wave"}, {"who": "ben", "do": "wave"}, {"who": "dog", "do": "run", "to": "ann", "gap": "close", "start": "with_previous"}]}
```

**L2** Shows: the same cue sheet in seconds: Ben waves at 1.5 s, the dog sets off 0.4 s after him (`wait`), Ann nods at 4 s.
Gotcha: numeric `start` is seconds from the clip start; beats run in start order whatever their list order; a beat starting inside the same character's running beat cuts that one there (report: cut by).

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "ann", "rig": "person", "at": "left_edge"}, {"id": "ben", "rig": "person", "at": "right_edge", "facing": "left", "colours": {"shirt": "#c8553d"}}, {"id": "dog", "rig": "dog", "at": "right", "facing": "left"}], "beats": [{"who": "ann", "do": "wave"}, {"who": "ben", "do": "wave", "start": 1.5}, {"who": "dog", "do": "run", "to": "ann", "gap": "close", "start": "with_previous", "wait": 0.4}, {"who": "ann", "do": "nod", "start": 4}]}
```

**L2** Shows: the fox walks past Pip to the right, then turns back to face him and nods.
Gotcha: `facing: "<character id>"` faces that character, turning first only when it faces away (`turn` always turns round).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "pip", "rig": "person", "at": "centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "right"}, {"who": "fox", "do": "nod", "facing": "pip"}]}
```

## Wait, length and speed

Request: "the dog trots to the ball slowly, pauses, then wags its tail a long time".

**L1** Shows: a slow walk to the right, a short pause, a long tail wag.
Gotcha: `wait` is a pause BEFORE the beat (after its start point); `length` is how long the beat lasts; a travelling beat with `to` takes as long as the distance needs at that `speed`.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "dog", "rig": "dog", "at": "left"}, {"id": "ball", "rig": "soccer_ball", "at": "right", "scale": "small"}], "beats": [{"who": "dog", "do": "walk", "to": "ball", "gap": "near", "speed": "slow"}, {"who": "dog", "do": "tail_wag", "wait": "short", "length": "long"}]}
```

**L2** Shows: speed 0.6 with a longer stride and more bounce, a 0.7 s pause, a wag for 2.5 s, then 3 nods counted with `times`.
Gotcha: a `length` on a travelling beat with `to` sets the time to get there (the pace follows), it does not stop it part way; `times` counts cycles of a cycle motion.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "dog", "rig": "dog", "at": "left"}, {"id": "ball", "rig": "soccer_ball", "at": "right", "scale": "small"}], "beats": [{"who": "dog", "do": "walk", "to": "ball", "gap": "near", "speed": 0.6, "params": {"stride": 1.2, "bounce": 1.5}}, {"who": "dog", "do": "tail_wag", "wait": 0.7, "length": 2.5}, {"who": "dog", "do": "nod", "times": 3}]}
```

## Motions on top

Request: "the dog wags its tail while it walks".

**L1** Shows: the dog walks across; a separate tail-wag beat follows when it stops.
Gotcha: layer motions (`tail_wag`, `ear_flick`, `talk_hands`, `blink`, `stalk`, `tremble`, `hold_breathe`) play IN PLACE; sent with `to` they glide the character (noted), so a moving sneak is `walk` + `speed: "slow"`, not `stalk`.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "right"}, {"who": "dog", "do": "tail_wag", "length": "medium"}]}
```

**L2** Shows: the wag plays over the walk (`layer: "add"`, starting with it) for 3 s, then an ear flick on its own.
Gotcha: without `layer: "add"` a second beat of the same character starting during the walk cuts the walk short (or replaces it from the same instant).

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "dog", "rig": "dog", "at": "left"}], "beats": [{"who": "dog", "do": "walk", "to": "right"}, {"who": "dog", "do": "tail_wag", "layer": "add", "start": "with_previous", "length": 3}, {"who": "dog", "do": "ear_flick"}]}
```

## Jumps and landings

Request: "the girl jumps for joy".

**L1** Shows: she crouches, jumps (squash, stretch, dust), lands with a knee bend, then waves.
Gotcha: `jump` is a key on a beat (any `do`, usually `idle`), not a motion name; `land: true` adds the squash and dust at the beat end.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "mia", "rig": "child", "at": "centre"}], "beats": [{"who": "mia", "do": "idle", "jump": true, "land": true}, {"who": "mia", "do": "wave"}]}
```

**L2** Shows: a big jump (0.8 x her height, capped to fit the frame, noted) as she sets off walking to the centre, then a 150 px jump in place.
Gotcha: jump words hop 0.15 | small 0.3 | jump 0.5 | big 0.8 | leap 1.2 x the height; exact px go in `{"height": 150}` (a bare number is an error); a jump is never lowered for the camera: it eases out or rises round it (noted); a camera `y` you fix holds the frame and the report says so.

```json animate_puppets
{"recipe": "cutout", "scenery": "park", "characters": [{"id": "mia", "rig": "child", "at": "left"}], "beats": [{"who": "mia", "do": "walk", "to": "centre", "jump": "big", "land": true}, {"who": "mia", "do": "idle", "jump": {"height": 150}, "land": true}]}
```

## Clip length

Request: "make it exactly 6 seconds".

**L1** Shows: no length given: the clip ends 0.6 s after the last beat (noted).
Gotcha: without `fit` / `duration` the length follows the beats; the result's `ends 0.6s after the last beat` note says how to change it.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "centre"}, {"who": "fox", "do": "look_around"}]}
```

**L2** Shows: `fit: 6` with `end_hold: 1.5`: the beats are scaled to end at 4.5 s, then 1.5 s held.
Gotcha: `fit` scales the beats (0.33x-3x; beats that cannot reach the length even at 3x are an error); `duration` keeps their pace and cuts what runs past it (beats needing up to 3 s more lengthen the clip, noted); `duration` with `fit` or `end_hold` is an error. A stated length ("8 seconds") is a target with leeway unless the user says exact or gives a bound ("8 s max" = a ceiling): keep the beats readable, never squeezed.

```json animate_puppets
{"recipe": "cutout", "scenery": "meadow", "fit": 6, "end_hold": 1.5, "characters": [{"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "centre"}, {"who": "fox", "do": "look_around"}]}
```

**L2** Shows: one still frame at 2 s (a poster or thumbnail of the same call).
Gotcha: `still: true` takes the moment the beats end; `still: <seconds>` that time; the output is one frame, not an animation.

```json animate_puppets still
{"recipe": "cutout", "scenery": "meadow", "still": 2, "characters": [{"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "walk", "to": "centre"}, {"who": "fox", "do": "look_around"}]}
```

## Held and keyed poses

Request: "the cat stops, raises its head proudly and holds it".

**L1** Shows: the cat walks to the centre and sits idle (library motions only).
Gotcha: start at L1; raise only the beat that needs a pose.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "cat", "rig": "cat", "at": "left"}], "beats": [{"who": "cat", "do": "walk", "to": "centre"}, {"who": "cat", "do": "idle", "length": "long"}]}
```

**L3** Shows: `do: "pose"` holds head up and tail raised for 1.5 s, then `hold: false` returns to rest.
Gotcha: angles in degrees, + = clockwise; on a right-facing animal head + is nose DOWN, so proud is negative; a pose holds until the next beat unless `hold: false`.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "cat", "rig": "cat", "at": "left"}], "beats": [{"who": "cat", "do": "walk", "to": "centre"}, {"who": "cat", "do": "pose", "length": 1.5, "pose": {"head": -20, "tail_1": -35}, "hold": false}, {"who": "cat", "do": "idle", "length": "medium"}]}
```

**L3** Shows: `keys` change the pose within one beat: head down, a sniff, head up with the body lifted.
Gotcha: key `t` is seconds from the beat start; `root` x / y are body units (1 = hip height), not px.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "cat", "rig": "cat", "at": "centre"}], "beats": [{"who": "cat", "do": "pose", "length": 2, "keys": [{"t": 0, "pose": {"head": 25}}, {"t": 0.8, "pose": {"head": 30}, "ease": "in_out"}, {"t": 1.6, "pose": {"head": -15, "tail_1": -30}, "root": {"y": -0.1}}]}]}
```

**L4** Shows: an own one-off motion (a bouncy rock side to side) as an inline `do`, played 3 s.
Gotcha: inline motion dicts are for what the library lacks; keep the last key equal to the first on a cycle, and save it (`action=save_motion`) to use its name later.

```json animate_puppets
{"recipe": "cutout", "scenery": "plain", "characters": [{"id": "cat", "rig": "cat", "at": "centre"}], "beats": [{"who": "cat", "do": {"name": "rock", "kind": "cycle", "length": 1, "channels": {"root": {"rotate": "6*sin(tau*p)", "y": "-0.05*abs(sin(tau*p))"}, "tail_1": {"rotate": "-20*sin(tau*p)"}}}, "length": 3}]}
```

## Related

- [[Manual/Agent/Cutout animation guide]]: procedure, reading the result, finishing.
- [[Manual/Agent/Cutout examples cast and places]]: chases, places, the cast, props, scenery, entrances.
- [[Manual/Agent/Building rigs and motions guide]]: L4 motions and rigs in full.
- [[Manual/Agent/Camera and sound examples music and sound]]: beat times from music, markers.
