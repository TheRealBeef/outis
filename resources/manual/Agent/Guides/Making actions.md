---
area: visuals
title: Making actions
summary: "Agent guide to cutout actions in Outis: the primitives (reach with a hand, paw, foot or mouth; contact cycles like stroke, pat, peck; grip, carry, put down, throw and catch; two-body meets), verbs as data in one table with per-body-plan steps, the review strip and checks, and the reusable verb prompt."
size_goal_exceeded: "bodies and plans joined the page its prompt block is read from; a verb builder needs both whole."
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
- `tip` (reach, point, give with a held thing): its working end lands on the target instead of the hand. `true` = its part named `tip`, `work`, `blade`, `bristles`, `head`, `rose`, `spout` or `nib` (the first there is), else its far end; `"<part>"`; or `{"part", "point", "angle"}` (from the grip to the tip: 0 straight ahead, 90 straight down, `"drawn"` as it is held). Every tool verb needs it; a `gap: "reach"` walk before it leaves room for the tool. `{"do": "reach", "what": "brush", "to": "wall", "tip": true, "then": "stroke"}`
- `tilt`: turns the held thing by degrees while the hand works (+ = front down; a number, keys, or an expression in `p`; one hand only). `{"do": "reach", "to": {"id": "cup"}, "tip": true, "tilt": [[0, 0], [0.4, 45], [1, 0]]}`
- `then.swing` (0-180 degrees): the tool swings back on each lift; a `tap` with `tip` does about 60 by itself. `then.alternate`: with `hand: "both"`, the hands take turns. `{"then": {"path": "tap", "swing": 90}}`, `{"hand": "both", "then": {"path": "tap", "alternate": true}}`
- `plays`: a state or clip of the held thing while the hand is there. `{"do": "reach", "what": "can", "to": "plant", "tip": true, "plays": "pouring"}`
- `to` a thing its own other hand holds works too (a pen on a held pad). A held thing mirrors with its holder when it turns.
- `release`: `place` (stays where it is), `drop` (falls to its ground), or `{to, height, spin}`: a throw on a gravity arc; `to` a hand = caught there (its own other hand too: `{"to": {"id": "$actor", "part": "hand_l"}}`, a toss from hand to hand), `{"ahead": n}` = lands n of the thrower's heights ahead on its ground (a kick, a toss).
- `meet`: `low` (hand-off, handshake), `chest`, `high` (high five, at the lower of the two raises): two reaching for each other's hands meet at one point (a paw to a hand too: from the lower shoulder, each limb its own reach). `embrace`: arms round the other, chest to chest (stands torso to torso; no chest bend). `high` keeps both hands beside both faces (they stand wider if their reach allows); with no room it meets at chest and the report says so (fix).
- `to: {"raise": "up" | "back"}`: the rig's own raised arm, straight, the most upright angle with the hand beside the head and the face clear (`back` = a wind-up behind). Proportions decide: a big-headed rig (the rounded person: arm 60 px, shoulder to crown 81 px) leans its raise back to show the hand beside its head; a raise that cannot read is reported.

Cycles must read: an end that travels under 0.2 of the actor's head height does not. Engine defaults are lifted to that (at most 4x); an amplitude you give is kept, and under the minimum it is reported (not met), as is a body that cannot follow. A default still short after the 4x: give `then` a cycle of its own.

Through a run of reach / point / give beats (and the hold after them) every foot, paw or tail end on the ground stays where it stood as the run began; the reach comes from the arm, chest (only as far as the standing legs still reach), neck and a crouch (a cane or paw on the reaching limb is free), and a leg with no stated joint limit folds no further than the plant fold cap. A give of a held thing (not hand to hand) stops the thing's length short: a hand's thing touches the receiver, a muzzle / beak giving to any part of the other's head passes it mouth to mouth (at the other's mouth height) with the thing's length between the two snouts (the walk with `gap: "reach"` stands that much further back). A reach that misses because it stands too near (a beak already past a rim under its neck) while standing further back would land gets a note naming the stand: a walk never backs off, so start it further back.

A prop on a hand (`attach {to, part: "hand_r"}`) sits in the palm (point `grip`); a point you give is kept. `self: "grip"` puts the thing's own grip in the palm (an item's attach hint can say so for every call): `{"to": "ann", "part": "hand_r", "self": "grip"}`. `part: "hand" | "mouth" | "grip"` = the near hand, the mouth's grip point, or whichever the body has (hand, else mouth). Out of reach is an error with the distance and the fix; nothing steps in by itself: walk first with `gap: "reach"`.

```json animate_puppets
{"recipe": "cutout", "characters": [{"id": "ann", "rig": "person", "at": 160}, {"id": "box", "rig": "package", "at": 420, "scale": 0.16}], "beats": [{"who": "ann", "do": "walk", "to": "box", "gap": "reach"}, {"who": "ann", "do": "reach", "to": {"id": "box"}, "grip": true}, {"who": "ann", "do": "walk", "to": 520}, {"who": "ann", "do": "reach", "to": {"ahead": 0.6, "up": -0.3}, "release": "drop"}]}
```

## Verbs

A verb is one entry in `resources/actions/verbs.json`, never engine code. Calls use it like a motion: `{"who": "kid", "do": "pet", "to": "dog"}`; `animate_puppets about=motion` and `list_motions` list every verb.

```json animate_puppets
{"recipe": "cutout", "characters": [{"id": "kid", "rig": "person", "at": 120}, {"id": "dog", "rig": "dog", "at": 330, "facing": "left"}], "beats": [{"who": "kid", "do": "walk", "to": "dog", "gap": "reach"}, {"who": "kid", "do": "pet", "to": "dog", "repeats": 2}]}
```

An entry:

- `description`, `needs` (`none`, `target`, `partner`: both act, `prop`: the call names `what`), `target_part` (a part, a list of names = the first the target has (`["spoon", "ladle"]`), or `{body plan: either, "*": either}` by the target's body), `params` (call-tunable defaults: `repeats`, `pace`, `hand`, `height`, `times`), `aliases`, `demo` (review cast: `target`, `prop`; everyone at real size from the packs, never scaled to pass).
- `bodies`: per body plan (`biped` with free hands, `quadruped`, `bird`, `fish`, `snake`, `hand` glyphs) its `steps`: ordinary beats with placeholders `$target`, `$part`, `$what`, `$actor` and every param. A step `who: "$target"` is the partner's beat; `main: true` marks the step that takes the call's `length` and `say`. A body can override `target_part` and `demo` (a bird's prop at its own scale: a strawberry, not a cart). `demo.holds`: `actor` | `target`: the review prop starts in that one's hand / mouth (throw, put down). `demo.on`: the item the target stands on (`"table"`); `demo.view`: a view per thing (`{"target": "three_quarter"}`; keys `target`, `prop`, `on`). A step with `fetch: true` (walk + grip) is skipped when the actor already holds `$what`. A state step `{"who": "$what" | "$target", "state": "open", "start"?, "length"?}` plays that drawn state (open, close); a thing without it is a note, the verb plays on (`$what` in a verb with a target too: skipped when the call names none). `do` can be a clip of the step's own (`{"name", "kind", "length", "channels" ...}`), checked like a clip verb's; its channel `"$part"` moves the part the verb is at, whatever the target calls it.
- `hide` on a step: the body is behind `$target` / `$what` on purpose (peek): `{"hidden": [[0.08, 0.12], [0.84, 1]], "shown": [[0.32, 0.68]]}`, shares of the step's time, one or both. That step or one before it has `below: "$target"`. No overlap line for the pair then; the checks and the render report look whether it is out of sight / in sight at those times.
- or `clip`: a self pose with no target (sit, kneel, bow), a motion clip (`kind`, `length`, `hold`, `channels`, `by_kind`, `by_plan`), played by name. A hand or foot can be placed instead of turned: `{"hand_r": {"to": "eye_r", "ahead": 0.04, "up": -0.06}}` (`to` one of its own parts, else its shoulder / hip; `ahead` / `up` shares of its height; `"to": "brow"` or `"ear"` = that spot of the head on every body: the fingertips reach the brow, the palm the ear, and `ahead` / `up` are then shares of the arm: `{"hand_l": {"to": "ear"}}`; `reach` 0 = its keyed turns .. 1 = there, to ease in and out; keys or expressions), so a hand to the face lands there on long arms and short. A hand the clip puts on its own face this way is no face fault. Planted feet (`contacts`) stay put: where the keyed body is lower or more tipped than its legs reach or fold, the body goes only as far as they hold (a render note says how far).

- `for_plans` / `not_plans` (in a clip; `not_plans` also on a body with `steps`): plans added to, or left out of, the bodies listed: `"for": ["biped", "quadruped"], "for_plans": ["flipper"], "not_plans": ["hoofed", "quadruped/hopping"]`. Here and in `by_plan` a plan is a bare name or one body's (`quadruped/hopping` wins over `hopping`). Never one item: a verb that fails on a single animal is changed for its plan, or the plan is left out. Added plans get their own review row and matrix packs, left-out ones none; a call that plays it on one anyway gets a note. `not_plans` also takes one item: `ghost`, or `rounded/ghost` for one style.
- `covers_eyes`: `true`, or a list of bodies: a limb over its own eyes is the act (hiding the face, wiping tears): no eyes line.
- `known`: failing rows accepted at the save, with the reason; written by `verb-save --allow` only.
- `with` belongs to `reach`, `point` and `give`; on a clip step it is an error (key the joints, or add a reach step).

A body the verb does not list is an error naming the ones it suits; an item with its own drawn state of that name (a chicken's `peck`) plays its state; a call key the verb does not take is an error at its beat (`beats[3] (pet step 1: reach)`).

### Bodies and plans

A clip's `by_kind` is per rig kind, `by_plan` per body plan, on top of it.

- `upright`, `hopping`, `hovering` (no feet, floats: no step reads, move the root and arms), `leaning` (level trunk over two legs, tail behind: it lies down and tips like a bird, not like a person).
- `paw`, `hoofed`, `hopping`, `long_neck`, `heavy`, `crawling` (six or eight legs: key `leg_mid_*` too, or the middle legs stay behind).
- `perching`, `waddling`, `insect` (wide wings, thin legs: a small root move, wings part of the pose). Fish: `finned`, `flipper` (lies on its belly ashore). Snake: `slithering`, `creeping` (snail, caterpillar: short, no coils).

What the engine does by itself:

- Ground: a lying, sitting, rolling or falling body is set on the ground at its real lowest part. Key the turn and the limbs, never a root `y` per figure. `air: true` = nothing under it (climbs, hangs, swims), `air: [[u0, u1]]` = off the ground in those phases (a leap, a toss); left out: wherever root `y` is keyed above rest.
- Soft parts (tail, skirt, ears, hair) drape on the ground and trail: key them only for expression.
- Wing, tail and ear rest at other angles on every drawing: to point one somewhere key `aim` instead of `rotate` (`"wing_r": {"aim": [[0, "rest"], [0.4, 60], [1, "rest"]]}`; clock seen from the side: 0 up, 90 ahead, 180 down, 270 behind; as seen, also on a leaning or turned-over body).
- A key past a joint's limit stops at that limit, on the side it was keyed: a leg that does not fold needs the other sign.
- Joints stop at their limits. A pose that folds the wrong way or stops short may need the other sign of angle: read the `joint limit:` range, legs and front legs fold opposite ways, birds' legs fold back.
- An open mouth (`mouth` swap `open`, `scale_y` for how wide): a head with its own jaw drops it, one without gets a lower lip. Key `jaw` too (swap `open`) for beaks; `jaw` `rotate` takes over the angle.
- A tongue: part `tongue` (swap `out`, `rotate`, `scale_y` for its length) on any head with a mouth, built from the mouth's place and colours; as a face `tongue_out`, as a beat `do: tongue_out` / `tongue_in`.
- `edge` on a part (constant or keyed): 1 = its outline shows over its own body (loops lying on each other), open at its joints; 2 = all round.

Before you save, run the verb with `--cast` (below): the stock actors hide most faults.

### What goes wrong most

- Contact at other sizes: it lands between the stock pair, and stops short or goes through when one is much bigger or smaller. Aim at a part and point, never at a distance that fits the dog.
- Paw or muzzle: a `paw` reach whose muzzle ends in the thing reads as a bite or a nudge. Look at which end touches.
- Arm over the face: a hand to the mouth, nose or head crosses the eyes on short arms and big heads. Go lower, or bring the thing to the face from below.
- A held pose drifts: it is right at its key and has toppled or sunk two seconds later. Look at the last still too.
- Tail, snout or belly under the ground: long bodies turned about the hips dip at the far end.
- "Clear" is not proof: most verbs that did not read had no line at all.

## Checks

`python scripts/dev/assets/asset_tool.py verbs <verb> -o out/` plays the verb for every body plan it lists (a stock actor per plan; `--body` some plans) and writes one review strip, a row per body plan, with every finding: stills of the verb's own time only, its peak and end among them, each a different phase of a loop; the far end of a short tilt of a held or used thing too; the whole cast in frame, or, where the actor is small, one still of the whole cast and then the acting bodies close up. Exit 1 = a row to look at, or nothing played.

- `--file entry.json`: plays that entry instead of the saved one; nothing is saved. Without it the strip shows the table's entry, also after a refused save.
- `--cast`: the library's short-legged, long-bodied, long-tailed, big-headed and very small bodies of every body plan the verb suits, by measured proportions; the partner and the prop come in the actor's style where the library has them (so for `--item style/item`). Works with `--file`.
- `--item X` (or `style/item`): only the row of its own body; one the verb does not suit is a line, no picture. `--partner` swaps the target.
- `--full`: the verb's own clips on every pack, as the save does; it says so when that adds nothing (no clip of its own, or `--cast` / `--item`).
- `--jobs N`: rows and packs checked at once (default: half the cores; lower it when others use the machine). No verb name = every verb; one exit code.

The target or prop starts at least the actor's reach off, so every body can walk up to it (further for a rush; a thing to bring back lies on the far side from who gets it): a small prop that only fits by being swapped is a fault to report, not to hide. A row `fish, flipper` = a plan the verb adds.

Clear does not mean the action reads, it means nothing measured is wrong: look at the strip, light and dark, and say what you see without the title. Lying, rolling, falling: look at the ground shadow too (a gap under the body = it floats; balanced on a tail or a wing = wrong).

- contact: arrives off the target, or drifts off it over the hold (px, at most 6 x scale).
- cycle: a stroke / pat / peck that moves too little to read (the strip shows contact and farthest alternately).
- stand: a reach that stands too near to land (the stand that would; a walk never backs off).
- grip: a held thing's outline off the holder's palm / mouth, frame by frame.
- placed: a thing let go in mid-air (put it lower, or `release drop`), or drawn under its ground.
- feet: a planted foot / paw slides (action beats, and the clip's own `contacts`); the end that reaches is free.
- pose: limbs over the face, legs as one, joints past their limits.
- face: any character's arm or paw, or any held or thrown thing (or one it let go, still in front of it), drawn over a face's eye or mouth (a thing carried in, or handed to, that body's mouth counts over its eyes only; mouths carry a thing hanging from the jaw). What is drawn behind the head (`below`, a lower `z`) does not cover it.
- overlap: two bodies drawn over each other (two hand glyphs stacked): stop them touching. A thing and the body that holds it never count, nor a held tool on the thing its holder works on, nor a pair with `hide`.
- hide: a body still shows (over 5%) while `hidden`, or stays out of sight (under 10%) while `shown`: a solid thing its size, or steps that take it further in / out.
- arrive: a hand or foot the clip places at one of the body's own parts ends over 0.15 of its height away, that part is missing, or an aimed wing points over 30 degrees off.
- behind: every hand, foot or wing the clip places is hidden behind the body (under 15% shows past the outline): use the near one, or place it further out.
- edge: the touch is on the rim of a part inside a thing (a door in its frame), not on the part.
- height: the verb is at a part of the target, no step reaches for it, and the mouth stays over 0.15 of the target's height above or below it (a rabbit whispering to a dog's knee).
- heads: two heads share over 25% of the smaller for over 20% of the verb (an embrace and a carried body aside).
- tool: the target meets the hand's end of a tool, not its working end: give the reach `tip`.
- layer: a looping clip layered over a held reach plays one round and stops: give it a length or `times`.
- matrix (clip verbs and clips in a step's `do`): the clip on a pack of every style, kind and body plan it plays on (the motion matrix; `--full` and the save: every pack). A held pose must balance on what touches the ground, unless the next step brings a hand or paw to the target: that carries the weight.
- eyes (a fact, exit 0): its own arm, paw or wing over its eyes for most of the verb: turn the limb or the head, or `covers_eyes`.
- `body:` lines are facts, not faults: the body cannot do it at touching distance (a dog's muzzle on a person's head); the line names the parts it reaches. Pick another part per body plan, never hide it; the row still counts (exit 1).

A body with no arm, paw, leg or head (a hand glyph) cannot reach, point or give: an error; move all of it (walk, gap touch).

The agent's own renders report grip, placed and hide too (render report, not met).

## Building a verb

One builder, one verb, alone:

1. `asset_tool.py verb-prompt <verb> --about "..." [--bodies biped,quadruped]` prints the prompt below, filled.
2. Write `<verb>.json` as `{"<verb>": {entry}}`; the worked example is `pet` in `resources/actions/verbs.json`.
3. `asset_tool.py verbs <verb> --file <verb>.json -o out/` and look at every frame, then the same with `--cast`; change the entry, repeat until it reads and is clear.
4. `asset_tool.py verb-save <verb>.json`: checks every row of the strip and its own clips (a step's `do` too) on every pack of their plans; saved only when all is clear. A verb with steps is also played by the person in the other styles (rows `biped, professional` and `biped, simple`; look at one with `verbs <verb> --file <verb>.json --item professional/person`): they hold the save back like any row. The `--cast` rows are printed with their count, for information. A row that has to fail: `--allow "biped=<why>"` (or a pack, `"simple/crocodile=<why>"`); the reason is stored and that row prints as known from then on. Never allow what you can fix.

## Prompt

The reusable verb prompt; `asset_tool.py verb-prompt` fills `{verb}`, `{about}`, `{bodies}`, `{state}`, `{plans}`, `{cycles}`, `{paces}`, `{meets}`, `{uses}`, `{needs}`, `{params}`, `{verbs}`, `{example}`.

```text
Build the verb "{verb}" for Outis's cutout engine: {about}. Body plans: {bodies}. State: {state}.

A verb is DATA: one entry in resources/actions/verbs.json, never engine code. If the primitives cannot express it, stop and report what is missing.

Primitives (beat keys): do reach | point | give; to {{id, part, point}} | [x, y] | {{ahead, up}}; with {uses}; then {cycles}; repeats; pace {paces}; grip true | "slide"; release place | drop | {{to, height, spin}} (to {{ahead}} = lands ahead); meet {meets}; to {{ahead, ground: true}} (on the ground); to {{own: part}} (its own part: a cup to its mouth); state steps {{who, state}}; fetch true (skipped when held); hide {{hidden, shown}} (behind the target on purpose); tip true (a held tool's working end lands on the target, not the hand); plus any motion or walk beat (gap "reach" stops at arm's length).
Entry keys: description, needs ({needs}), target_part, params ({params}), bodies {{plan: {{steps, target_part?, demo?}}}} or clip (a self pose), demo {{target, prop, holds, on, view}}, aliases, covers_eyes (meant). Clip keys: for, for_plans, not_plans, by_kind, by_plan, air.
Tip: give each body a demo prop at its own scale (bodies.bird.demo.prop a strawberry): real-size props dwarf small bodies.
Body plans and review actors: {plans}.
Verbs there are: {verbs}.

Steps:
1. Decide what the verb looks like on each body plan it suits (a person strokes a head; a dog nuzzles; a bird pecks). A plan where it makes no sense is left out (the engine says so), never faked.
2. Write the entry like the example: placeholders $target $part $what $actor and params; a partner's step has who "$target". A plan it does not suit: not_plans. Never a root y to put a body on the ground (the engine does).
3. verbs <verb> --file <verb>.json -o out/ (nothing saved): look at every row, does it read without the title? (lying, rolling: the ground shadow too). Then the same with --cast (odd-shaped bodies). Every line but body: and eyes: is a fault (contact, grip, feet, hide, arrive, behind, heads, tool, matrix, pose ...): change the steps (another part, point, then, meet) until clear. A body: line is the body's limit: choose a part that body reaches. Then verb-save <verb>.json: refused while a row, a pack or the person in another style fails; --allow "<row>=<why>" only for what the data cannot fix, and report it.
4. Never change engine code or constants; report anything the primitives lack.

Example:
{example}

Report: the entry, the strip path, every check line left and why, and the wall time (run date at the start and at the end).
```

## Related

- [[Manual/Agent/IK and physics guide]]: reach, give, attach and jumps by level.
- [[Manual/Agent/Guides/Making assets]]: the asset prompt and review sheets.
