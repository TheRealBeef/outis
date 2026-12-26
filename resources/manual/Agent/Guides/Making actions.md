---
area: visuals
title: Making actions
summary: "Agent guide to cutout actions in Outis: the primitives (reach with a hand, paw, foot or mouth; contact cycles like stroke, pat, peck; grip, carry, put down, throw and catch; two-body meets), verbs as data in one table with per-body-plan steps, the review strip and checks, and the reusable verb prompt."
aliases: [Actions guide, Verbs guide, Making verbs, Verb prompt, Action primitives]
---
# Making actions

Agent guide to cutout actions in Outis: the primitives (reach with a hand, paw, foot or mouth; contact cycles like stroke, pat, peck; grip, carry, put down, throw and catch; two-body meets), verbs as data in one table with per-body-plan steps, the review strip and checks, and the reusable verb prompt.

## Primitives

Every action is a `reach`, `point` or `give` beat with keys on top; the solver poses each frame (two-bone arm or leg, chest bend, crouch with feet planted, muzzle / beak bend, head look).

- `to`: `{"id", "part", "point"?}`, a character id, `[x, y]`, or `{"ahead", "up"}` (shares of the reacher's own height from its shoulder: a spot in front of itself). `{"ahead", "ground": true}`: on its ground (what the end holds lands there; a person goes down on a knee). `{"ahead"}` alone keeps the height it is at (a slid thing stays on the ground). A target below the knees is reached kneeling, not folded over. `{"own": "mouth"}`: one of the actor's own parts (a hand brings a cup to its lips, food to its mouth): the palm goes where the held thing's back top corner meets the part's front, on long arms and short, and that arm and thing over its own face are no face fault (the eyes still count); a tap there pulls away ahead.
- `with`: `hand` (default), `paw` (a quadruped's front paw), `foot`, `mouth` (muzzle or beak; a quadruped or bird uses it by itself).
- `then`: a contact cycle over the target part's outline: `stroke`, `pat`, `scratch`, `rub`, `tap`, `shake`, `nuzzle`, `peck`, `wave`, `still`; `repeats` (sets the length when no `length`) and `pace` `slow | normal | fast`.
- `grip: true`: holds what it touched at the end of the beat (pick up); it then follows the hand (carry). The grip point is the palm, or the mouth's grip point (a muzzle's or beak's own `grip`, not its tip); a mouth-held thing stays upright. `grip: "slide"`: holds it on its ground and slides it (push, pull). A hold is kept through walks and later reaches (each reach starts where the last ended).
- `release`: `place` (stays where it is), `drop` (falls to its ground), or `{to, height, spin}`: a throw on a gravity arc; `to` a hand = caught there, `{"ahead": n}` = lands n of the thrower's heights ahead on its ground (a kick, a toss).
- `meet`: `low` (hand-off, handshake), `chest`, `high` (high five, at the lower of the two raises): two reaching for each other's hands meet at one point (a paw to a hand too: from the lower shoulder, each limb its own reach). `embrace`: arms round the other, chest to chest (stands torso to torso; no chest bend). `high` keeps both hands beside both faces (they stand wider if their reach allows); with no room it meets at chest and the report says so (fix).
- `to: {"raise": "up" | "back"}`: the rig's own raised arm, straight, the most upright angle with the hand beside the head and the face clear (`back` = a wind-up behind). Proportions decide: a big-headed rig (the rounded person: arm 60 px, shoulder to crown 81 px) leans its raise back to show the hand beside its head; a raise that cannot read is reported.

Cycles must read: an end that travels under 0.2 of the actor's head height does not. Engine defaults are lifted to that (at most 4x); an amplitude you give is kept, and under the minimum it is reported (not met), as is a body that cannot follow. A default still short after the 4x (a big head, a short arm) is said as that, not as the body: give `then` a cycle of its own.

Through a run of reach / point / give beats (and the hold after them) every foot, paw or tail end on the ground stays where it stood as the run began; the reach comes from the arm, chest (only as far as the standing legs still reach), neck and a crouch (a cane or paw on the reaching limb is free), and a leg with no stated joint limit folds no further than the plant fold cap. A give of a held thing (not hand to hand) stops the thing's length short: a hand's thing touches the receiver, a muzzle / beak giving to any part of the other's head passes it mouth to mouth (at the other's mouth height) with the thing's length between the two snouts (the walk with `gap: "reach"` stands that much further back). A reach that misses because it stands too near (a beak already past a rim under its neck) while standing further back would land gets a note naming the stand: a walk never backs off, so start it further back.

A prop on a hand (`attach {to, part: "hand_r"}`) sits in the palm (point `grip`); a point you give is kept. `part: "hand" | "mouth" | "grip"` = the near hand, the mouth's grip point, or whichever the body has (hand, else mouth). Out of reach is an error with the distance and the fix; nothing steps in by itself: walk first with `gap: "reach"`.

```json animate_puppets
{"recipe": "cutout", "characters": [{"id": "ann", "rig": "person", "at": 160}, {"id": "box", "rig": "package", "at": 420, "scale": 0.16}], "beats": [{"who": "ann", "do": "walk", "to": "box", "gap": "reach"}, {"who": "ann", "do": "reach", "to": {"id": "box"}, "grip": true}, {"who": "ann", "do": "walk", "to": 520}, {"who": "ann", "do": "reach", "to": {"ahead": 0.6, "up": -0.3}, "release": "drop"}]}
```

## Verbs

A verb is one entry in `resources/actions/verbs.json`, never engine code. Calls use it like a motion: `{"who": "kid", "do": "pet", "to": "dog"}`; `animate_puppets about=motion` and `list_motions` list every verb.

```json animate_puppets
{"recipe": "cutout", "characters": [{"id": "kid", "rig": "person", "at": 120}, {"id": "dog", "rig": "dog", "at": 330, "facing": "left"}], "beats": [{"who": "kid", "do": "walk", "to": "dog", "gap": "reach"}, {"who": "kid", "do": "pet", "to": "dog", "repeats": 2}]}
```

An entry:

- `description`, `needs` (`none`, `target`, `partner`: both act, `prop`: the call names `what`), `target_part` (a part, or `{body plan: part, "*": part}` by the target's body), `params` (call-tunable defaults: `repeats`, `pace`, `hand`, `height`, `times`), `aliases`, `demo` (review cast: `target`, `prop`; everyone at real size from the packs, never scaled to pass).
- `bodies`: per body plan (`biped` with free hands, `quadruped`, `bird`, `fish`, `snake`, `hand` glyphs) its `steps`: ordinary beats with placeholders `$target`, `$part`, `$what`, `$actor` and every param. A step `who: "$target"` is the partner's beat; `main: true` marks the step that takes the call's `length` and `say`. A body can override `target_part` and `demo` (a bird's prop at its own scale: a strawberry, not a cart). `demo.holds`: `actor` | `target`: the review prop starts in that one's hand / mouth (throw, put down). A step with `fetch: true` (walk + grip) is skipped when the actor already holds `$what`. A state step `{"who": "$what" | "$target", "state": "open", "start"?, "length"?}` plays that drawn state (open, close); a thing without it is a note, the verb plays on.
- or `clip`: a self pose with no target (sit, kneel, bow), a motion clip (`kind`, `length`, `hold`, `channels`, `by_kind`, `by_plan`), played by name. A hand or foot can be placed instead of turned: `{"hand_r": {"to": "eye_r", "ahead": 0.04, "up": -0.06}}` (`to` one of its own parts, else its shoulder / hip; `ahead` / `up` shares of its height; `reach` 0 = its keyed turns .. 1 = there, to ease in and out; keys or expressions), so a hand to the face lands there on long arms and short. A hand the clip puts on its own face this way is no face fault. Planted feet (`contacts`) stay put: where the keyed body is lower or more tipped than its legs reach or fold, the body goes only as far as they hold (a render note says how far).

A body plan the verb does not list is an error naming the ones it suits; an item with its own drawn state of that name (a chicken's `peck`) plays its state; a call key the verb does not take is an error at its beat (`beats[3] (pet step 1: reach)`).

## Checks

`python scripts/dev/assets/asset_tool.py verbs <verb> -o out/` plays the verb for every body plan it lists (a stock actor per plan; `--item` another; `--body` some plans) and writes one review strip, a row per body plan, with every finding. Exit 1 = a row to look at.

- contact: arrives off the target, or drifts off it over the hold (px, at most 6 x scale).
- cycle: a stroke / pat / peck that moves too little to read (the strip shows contact and farthest alternately).
- stand: a reach that stands too near to land (the stand that would; a walk never backs off).
- grip: a held thing's outline off the holder's palm / mouth, frame by frame.
- placed: a thing let go in mid-air (put it lower, or `release drop`), or drawn under its ground.
- feet: a planted foot / paw slides; the end that reaches is free.
- pose: limbs over the face, legs as one, joints past their limits.
- face: one rule for every body: any character's arm or paw, or any held or thrown thing (or one it let go, still in front of it), drawn over a face's eye or mouth (a thing carried in, or handed to, that body's mouth counts over its eyes only; mouths carry a thing hanging from the jaw). The render report, verb checks and motion matrix all say it.
- overlap: two bodies drawn over each other (two hand glyphs stacked): stop them touching. A thing and the body that holds it never count.
- matrix (clip verbs): the clip on a pack of every style, kind and body plan it plays on (the motion matrix).
- `body:` lines are facts, not faults: the body cannot do it at touching distance (a dog's muzzle on a person's head); the line names the parts it reaches. Pick another part per body plan, never hide it; the row still counts (exit 1).

A body with no arm, paw, leg or head (a hand glyph) cannot reach, point or give: an error; move all of it (walk, gap touch). `--item` swaps the actor, `--partner` the target.

The agent's own renders report grip and placed too (render report, not met).

## Building a verb

One builder, one verb, alone:

1. `asset_tool.py verb-prompt <verb> --about "..." [--bodies biped,quadruped]` prints the prompt below, filled.
2. Write `<verb>.json` as `{"<verb>": {entry}}`; the worked example is `pet` in `resources/actions/verbs.json`.
3. `asset_tool.py verb-save <verb>.json` (validated; a clip verb first plays on the motion matrix of its kinds, one pack per style, kind and body plan, `--full` every pack, and is not saved while a pack fails; a locked write, parallel builders never drop each other's verbs).
4. `asset_tool.py verbs <verb> -o out/` and look at every frame; change the entry, save, repeat until clear.

## Prompt

The reusable verb prompt; `asset_tool.py verb-prompt` fills `{verb}`, `{about}`, `{bodies}`, `{state}`, `{plans}`, `{cycles}`, `{paces}`, `{meets}`, `{uses}`, `{needs}`, `{params}`, `{verbs}`, `{example}`.

```text
Build the verb "{verb}" for Outis's cutout engine: {about}. Body plans: {bodies}. State: {state}.

A verb is DATA: one entry in resources/actions/verbs.json, never engine code. If the primitives cannot express it, stop and report what is missing.

Primitives (beat keys): do reach | point | give; to {{id, part, point}} | [x, y] | {{ahead, up}}; with {uses}; then {cycles}; repeats; pace {paces}; grip true | "slide"; release place | drop | {{to, height, spin}} (to {{ahead}} = lands ahead); meet {meets}; to {{ahead, ground: true}} (on the ground); to {{own: part}} (its own part: a cup to its mouth); state steps {{who, state}}; fetch true (skipped when held); plus any motion or walk beat (gap "reach" stops at arm's length).
Entry keys: description, needs ({needs}), target_part, params ({params}), bodies {{plan: {{steps, target_part?, demo?}}}} or clip (a self pose), demo {{target, prop, holds}}, aliases.
Tip: give each body a demo prop at its own scale (bodies.bird.demo.prop a strawberry): real-size props dwarf small bodies.
Body plans and review actors: {plans}.
Verbs there are: {verbs}.

Steps:
1. Decide what the verb looks like on each body plan it suits (a person strokes a head; a dog nuzzles; a bird pecks). A plan where it makes no sense is left out (the engine says so), never faked.
2. Write the entry like the example: placeholders $target $part $what $actor and params; a partner's step has who "$target".
3. verb-save, then verbs <verb> -o out/: look at every row. Contact, grip, feet and pose lines are faults: change the steps (another part, point, then, meet) until clear. A body: line is the body's limit: choose a part that body reaches.
4. Never change engine code or constants; report anything the primitives lack.

Example:
{example}

Report: the entry, the strip path, every check line left and why, and the wall time (run date at the start and at the end).
```

## Related

- [[Manual/Agent/IK and physics guide]]: reach, give, attach and jumps by level.
- [[Manual/Agent/Guides/Making assets]]: the asset prompt and review sheets.
