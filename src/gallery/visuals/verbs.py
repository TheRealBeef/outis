"""verbs = DATA over the action primitives, one table (``resources/actions/verbs.json``).

A verb is never engine code. Each entry names what it needs from the call and, per body plan it suits, the
primitive beats it plays (ordinary cutout beats with ``$`` placeholders), or one motion clip (a self pose: sit,
bow ...; the motions.py clip format, played by name like any built-in)::

    "pet": {"description": "...", "needs": "target", "target_part": {"quadruped": "head", "*": "head"},
            "params": {"repeats": 3, "pace": "normal", "hand": "near"},
            "bodies": {"biped": {"steps": [{"do": "reach", "to": {"id": "$target", "part": "$part", "point": "top"},
                                            "then": "stroke", "repeats": "$repeats", "pace": "$pace",
                                            "hand": "$hand"}]},
                       "quadruped": {"steps": [...]}, "bird": {"steps": [...]}},
            "demo": {"target": "dog", "bodies": {"quadruped": {"target": "person"}}}}
    "sit": {"description": "...", "needs": "none", "clip": {<motion clip: kind, length, hold, channels, by_kind,
            by_plan ...>}, "demo": {}}

Primitives the steps use (aim.py / attach.py, engine): ``reach | point | give`` with ``to`` (a part, a point, or
``{"ahead", "up"}`` on itself), ``with`` hand | paw | foot | mouth, ``then`` a cycle (stroke, pat, scratch, rub,
tap, shake, nuzzle, peck, wave or {path ...}) with ``repeats`` / ``pace``, ``grip`` (holds what it touched),
``release`` place | drop | {to, height, spin} (a throw; to a part = caught), ``meet`` low | chest | high (two hands
reaching for each other), and any motion / walk beat. A step ``who`` "$target" is the partner's beat (pairs).

``for_plans`` / ``not_plans`` (a clip; ``not_plans`` on a body of steps too) add or leave out body plans; a call that
plays it on one left out gets a note. Everywhere a plan is a bare name or one kind's ("quadruped/hopping").
``not_plans`` also takes one library item ("ghost" in every style, "rounded/ghost").
``known`` {review row or pack: reason}: failing rows accepted at the save (``verb-save --allow``). ``covers_eyes`` true | [bodies]: a limb over its own eyes is meant.

``target_part`` may be a list of names: the first the target has. A clip channel ``$part`` moves the part the verb is at.

A step ``hide`` {"hidden": [[a, b], ...], "shown": [[a, b], ...]} (shares of the step's time) = the body is behind
``$target`` / ``$what`` on purpose (a step up to there has ``below`` that thing): no overlap line, the checks look
whether it really is out of sight / in sight then.

Body plans (``body_of``): biped (free hands), quadruped, bird, fish, snake, hand (a hand glyph item). A body the
verb does not list = an error naming the bodies it suits (never a stand-in). Placeholders: $target, $part, $what,
$actor and every param name. ``expand`` turns a call's verb beat into those beats before the cutout reads them.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "table": {}, "problems": []}
ENTRY_KEYS = {"description", "needs", "target_part", "params", "bodies", "clip", "demo", "aliases", "covers_eyes",
              "known"}
BODY_KEYS = {"steps", "demo", "target_part", "not_plans"}
DEMO_KEYS = {"target", "prop", "bodies", "holds", "on", "view"}  # review cast at real sizes (pack size_cm), never hand-scaled
DEMO_HOLDS = ("actor", "target")
DEMO_VIEWED = ("target", "prop", "on")
STEP_EXTRA = {"main", "fetch", "hide"}
HIDE_KEYS = ("hidden", "shown")
STATE_STEP_KEYS = {"who", "state", "start", "wait", "length"}


class StepWhere(str):
    """A verb step's place in messages ("beats[0] (peek step 3: peeking)"); its beat (Seg.where) keeps what the
    checks need: ``verb``, ``main``, ``hide`` ({"behind": id, "hidden", "shown"} or None), ``free`` (the call named no
    place on the target)."""
    verb: str = ""
    main: bool = False
    hide: Optional[Dict[str, Any]] = None
    free: bool = False


def _step_where(where: str, name: str, k: int, do: Any, main: bool = False,
                hide: Optional[Dict[str, Any]] = None) -> StepWhere:
    what = (do.get("name") or "own clip") if isinstance(do, dict) else do
    out = StepWhere(f"{where} ({name} step {k + 1}: {what})")
    out.verb, out.main, out.hide = name, main, hide
    return out


# ── body plans ────────────────────────────────────────────────────────────

def body_of(rig: Dict[str, Any]) -> str:
    """The rig's body plan for verbs: a hand glyph item, else biped (only with free hands), quadruped, bird,
    fish, snake; "" for objects, plants, vehicles."""
    meta = rig.get("asset") or {}
    if str(meta.get("subgroup") or "").startswith(C.VERB_HAND_SUBGROUP):
        return "hand"
    kind = rig.get("kind") or ""
    if kind == "biped":
        from src.gallery.visuals import aim as AIM
        return "biped" if AIM.arms(rig) else ""
    return kind if kind in C.VERB_BODIES else ""


def _noun(rig: Dict[str, Any]) -> str:
    b = body_of(rig)
    return C.VERB_BODY_LABELS.get(b) or f"{rig.get('kind') or 'thing'} (no body plan for verbs)"


def instead(entry: Dict[str, Any], rig: Dict[str, Any]) -> str:
    """"; verbs that work for it: a, b, c" - the verbs for this body nearest to ``entry`` (the same needs first, then shared words)."""
    from src.gallery.visuals import motions as M
    body = body_of(rig)

    def words(e: Dict[str, Any]) -> set:
        return set(re.findall(r"[a-z]{4,}", " ".join([e["name"].replace("_", " "), e["description"]]).lower()))
    said: Dict[str, int] = {}
    for e in table().values():
        for w in words(e):
            said[w] = said.get(w, 0) + 1
    mine, got = words(entry), []
    for e in table().values():
        spec = (e.get("bodies") or {}).get(body) or (e.get("clip") if body in plans_for(e) else None)
        if e["name"] == entry["name"] or not spec or M.left_out(spec, rig):
            continue
        got.append((e["needs"] != entry["needs"], -sum(1.0 / said.get(w, 1) for w in mine & words(e)), e["name"]))
    return (f"; verbs that work for it: {', '.join(g[2] for g in sorted(got)[:3])}" if got else
            "; pick a verb made for it (list_motions lists each verb's bodies)")


# ── the table ─────────────────────────────────────────────────────────────

def _path() -> str:
    return C.VERBS_FILE


def _read(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("verbs") or {} if isinstance(data, dict) else {}


def load(path: Optional[str] = None) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """({verb: clean entry}, problems). Entries with errors are left out (named in problems): bad data never
    breaks a render. Cached on the file's mtime."""
    path = path or _path()
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        key = (path, None)
    with _LOCK:
        if _CACHE["key"] == key:
            return _CACHE["table"], _CACHE["problems"]
    try:
        raw = _read(path)
    except (OSError, ValueError) as exc:
        raw, bad = {}, [f"{path}: not readable JSON ({exc})"]
    else:
        bad = []
    table: Dict[str, Dict[str, Any]] = {}
    for name, entry in sorted(raw.items()):
        clean, errs = validate(name, entry, table, set(map(_snake, raw)))
        if errs:
            bad += [f"{name}: {e}" for e in errs]
        else:
            table[clean["name"]] = clean
    with _LOCK:
        _CACHE.update(key=key, table=table, problems=bad)
    return table, bad


def table() -> Dict[str, Dict[str, Any]]:
    return load()[0]


def problems() -> List[str]:
    return load()[1]


def names() -> List[str]:
    return list(table())


def find(name: Any) -> Optional[Dict[str, Any]]:
    """A verb by name or alias (clip verbs too)."""
    k = _snake(name) if isinstance(name, str) else ""
    t = table()
    if k in t:
        return t[k]
    return next((e for e in t.values() if k in e["aliases"]), None)


def step_verbs() -> List[str]:
    """Verbs played as beats over the primitives (the clip verbs are motion names)."""
    return [n for n, e in table().items() if e.get("bodies")]


def clip_raws() -> Dict[str, Dict[str, Any]]:
    """{verb: motion clip raw} for the clip verbs (motions.py adds them to the built-ins)."""
    return {n: {**copy.deepcopy(e["clip"]), "description": e["description"]} for n, e in table().items()
            if e.get("clip") and not e.get("bodies")}


def _placeholders(v: Any, allowed: set, where: str, errs: List[str]) -> None:
    if isinstance(v, str) and v.startswith("$"):
        if v[1:] not in allowed:
            errs.append(f"{where}: unknown placeholder {v}; use ${', $'.join(sorted(allowed))}")
    elif isinstance(v, dict):
        for k, x in v.items():
            _placeholders(x, allowed, f"{where}.{k}", errs)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _placeholders(x, allowed, f"{where}[{i}]", errs)


def validate(name: Any, raw: Any, others: Optional[Dict[str, Any]] = None, known: Optional[set] = None
             ) -> Tuple[Dict[str, Any], List[str]]:
    """One table entry -> (clean entry, errors). Clear errors name the key and the choices. ``others`` = verbs
    already in (aliases taken), ``known`` = every verb name in the table (a step may play a clip verb)."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import motions as M
    errs: List[str] = []
    key = _snake(name)
    if not key or not key.replace("_", "").isalnum():
        return {}, [f"verb name {name!r}: lower-case words joined by _"]
    if not isinstance(raw, dict):
        return {}, ['an object {"description", "needs", "bodies" | "clip", ...}']
    engine = set(M.engine_names()) | set(M.ALIASES) | {"pose"}
    if key in engine:
        errs.append(f"{key} is an engine motion already (do {key}); pick another verb name")
    for k in raw:
        if k not in ENTRY_KEYS:
            errs.append(f"{k}: unknown key; use {', '.join(sorted(ENTRY_KEYS))}" + _close(k, ENTRY_KEYS))
    desc = raw.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errs.append("description: what the verb looks like, one line (the agent reads it in the catalogue)")
    needs = _snake(raw.get("needs") or "none")
    if needs not in C.VERB_NEEDS:
        errs.append(f"needs: one of {', '.join(C.VERB_NEEDS)} (what the call names: to = a target character, "
                    "what = a prop, to = a partner who acts too, none)")
        needs = "none"
    params: Dict[str, Any] = {}
    for p, d in (raw.get("params") or {}).items():
        pk = _snake(p)
        if pk not in C.VERB_PARAMS:
            errs.append(f"params.{p}: one of {', '.join(C.VERB_PARAMS)}" + _close(pk, C.VERB_PARAMS))
            continue
        params[pk] = d
    tp = raw.get("target_part")
    if tp is not None and not _part_ok(tp):
        errs.append("target_part: a part name, a list of names (the first the target has), or {body: either} with "
                    f'bodies {", ".join(C.VERB_BODIES)} or "*"')
    aliases = [_snake(a) for a in raw.get("aliases") or [] if isinstance(a, str)]
    for a in aliases:
        if a in engine or a in (others or {}) or any(a in e.get("aliases", ()) for e in (others or {}).values()):
            errs.append(f"aliases: {a} is taken (an engine motion or another verb)")
    bodies: Dict[str, Any] = {}
    allowed = {"target", "part", "what", "actor"} | set(params) | set(C.VERB_PARAMS)
    for b, spec in (raw.get("bodies") or {}).items():
        bk = _snake(b)
        w = f"bodies.{b}"
        if bk not in C.VERB_BODIES:
            errs.append(f"{w}: body plan one of {', '.join(C.VERB_BODIES)}" + _close(bk, C.VERB_BODIES))
            continue
        if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list) or not spec["steps"]:
            errs.append(f'{w}: {{"steps": [beat, ...]}} (at least one step)')
            continue
        for k in spec:
            if k not in BODY_KEYS:
                errs.append(f"{w}.{k}: unknown key; use {', '.join(sorted(BODY_KEYS))}")
        steps = []
        for i, st in enumerate(spec["steps"]):
            sw = f"{w}.steps[{i}]"
            if isinstance(st, dict) and "state" in st:
                _state_step(st, sw, needs, errs)
                steps.append(st)
                continue
            if not isinstance(st, dict) or not st.get("do"):
                errs.append(f'{sw}: a beat {{"do": "<motion>", ...}}')
                continue
            for k in st:
                kk = _snake(k)
                if kk not in CU._BEAT_KEYS and kk not in STEP_EXTRA:
                    errs.append(f"{sw}.{k}: not a beat key" + _close(kk, CU._BEAT_KEYS))
            who = st.get("who")
            if who not in (None, "$actor", "$target"):
                errs.append(f"{sw}.who: $actor (default) or $target (the partner acts)")
            if who == "$target" and needs not in ("partner", "target"):
                errs.append(f"{sw}.who: $target acts only when needs is partner / target")
            do = st.get("do")
            if isinstance(do, str) and not do.startswith("$") and _snake(do) not in engine \
                    and _snake(do) not in (known or ()) and _snake(do) != key:
                errs.append(f"{sw}.do: {do} is not a motion ({', '.join(M.engine_names()[:12])} ...)"
                            + _close(_snake(do), M.engine_names()))
            if _snake(do) == key:
                errs.append(f"{sw}.do: a verb's step cannot play the verb itself")
            _placeholders(st, allowed, sw, errs)
            if isinstance(do, dict):
                _inline_clip(do, bk, who == "$target", params, f"{sw}.do", errs, part_names(raw, bk))
            if st.get("with") not in (None, "") and (isinstance(do, dict) or (
                    isinstance(do, str) and not do.startswith("$") and _snake(do) not in C.CUTOUT_AIM_CLIPS)):
                errs.append(f"{sw}.with: only {', '.join(C.CUTOUT_AIM_CLIPS)} touch with a hand, paw, foot or mouth; a "
                            "clip moves its own joints: key them, or make it a reach step")
            if "hide" in st:
                _hide(st, spec["steps"][:i + 1], sw, needs, errs)
            steps.append(st)
        if not any(s.get("who") in (None, "$actor") for s in steps if isinstance(s, dict)):
            errs.append(f"{w}: at least one step of the actor (who left out)")
        btp = spec.get("target_part")
        if btp is not None and not _part_ok(btp):
            errs.append(f"{w}.target_part: a part name, a list of names, or {{target body: either}}")
        demo_b = spec.get("demo") or {}
        if not isinstance(demo_b, dict) or any(k not in DEMO_KEYS for k in demo_b):
            errs.append(f"{w}.demo: {{{', '.join(sorted(DEMO_KEYS - {'bodies'}))}}}")
            demo_b = {}
        _demo_holds(demo_b, f"{w}.demo", errs)
        out, bad = M.leave_refs(spec.get("not_plans") or [])
        own = C.ASSET_PLANS.get(bk, ())
        plans = [x for x in out if x not in M.item_refs(out)]
        if bad or any(x.split("/")[-1] not in own for x in plans):
            errs.append(f"{w}.not_plans: " + (f"body plans of a {bk}: {', '.join(own)}" if own else
                                              f"a {bk} has no body plans to leave out")
                        + "; or a library item (ghost, rounded/ghost)")
        elif own and len(plans) >= len(own):
            errs.append(f"{w}.not_plans: leaves out every {bk}: drop bodies.{b} instead")
        bodies[bk] = {"steps": steps, "demo": dict(demo_b), "target_part": btp, "not_plans": out}
    clip = raw.get("clip")
    if clip is not None:
        if bodies:
            errs.append("clip or bodies, not both (a clip verb plays on every body its clip's for lists)")
        got, cerrs = M.validate_clip({"name": key, **clip}) if isinstance(clip, dict) else (None, ["an object"])
        errs += [f"clip: {e}" for e in cerrs[:6]]
        if needs != "none":
            errs.append("clip: a clip verb needs nothing (needs none); a verb at a target uses bodies + steps")
    elif not bodies:
        errs.append('bodies {"biped": {"steps": [...]}, ...} (or clip for a self pose)')
    if needs in ("target", "partner", "prop") and bodies:
        for b, spec in bodies.items():
            flat = json.dumps(spec["steps"])
            want = "$what" if needs == "prop" else "$target"
            if want not in flat:
                errs.append(f"bodies.{b}: needs {needs} but no step uses {want}")
    eyes = raw.get("covers_eyes") or False
    if eyes is not True and eyes is not False and not (isinstance(eyes, list) and all(
            _snake(b) in C.VERB_BODIES for b in eyes)):
        errs.append(f"covers_eyes: true, or a list of body plans ({', '.join(C.VERB_BODIES)}): a limb over its own "
                    "eyes is meant")
        eyes = False
    known = raw.get("known") or {}
    if not isinstance(known, dict) or not all(isinstance(x, str) and x.strip() for x in known.values()):
        errs.append('known: {"<review row or style/item>": "<why it may fail>"}')
        known = {}
    demo = raw.get("demo") or {}
    if not isinstance(demo, dict) or any(k not in DEMO_KEYS for k in demo):
        errs.append(f"demo: {{{', '.join(sorted(DEMO_KEYS))}}} (the review strip's cast)")
        demo = {}
    _demo_holds(demo, "demo", errs)
    for b, d in (demo.get("bodies") or {}).items() if isinstance(demo.get("bodies"), dict) else ():
        if isinstance(d, dict):
            _demo_holds(d, f"demo.bodies.{b}", errs)
    if needs == "target" and bodies and not demo.get("target") and not all(
            (b.get("demo") or {}).get("target") for b in bodies.values()):
        errs.append("demo.target: the library item the review strip uses as the target (e.g. dog)")
    if needs == "prop" and not demo.get("prop"):
        errs.append("demo.prop: the library item the review strip hands it (e.g. package)")
    clean = {"name": key, "description": (desc or "").strip(), "needs": needs, "params": params,
             "target_part": tp, "bodies": bodies, "clip": clip if clip is not None and not bodies else None,
             "demo": demo, "aliases": aliases, "known": dict(known),
             "covers_eyes": eyes if isinstance(eyes, bool) else [_snake(b) for b in eyes]}
    return clean, errs


def _inline_clip(do: Dict[str, Any], body: str, partner: bool, params: Dict[str, Any], where: str,
                 errs: List[str], parts: Sequence[str] = ()) -> None:
    """A step's own clip gets the same validation as a clip verb's; an actor's clip fits the body plan."""
    from src.gallery.visuals import motions as M
    clip, cerrs = M.validate_clip(clip_with(do, params, parts))
    errs += [f"{where}: {e}" for e in cerrs[:6]]
    kind = "object" if body == "hand" else body
    if not cerrs and not partner and clip["for"] and kind not in clip["for"]:
        errs.append(f"{where}.for: {', '.join(clip['for'])}, but this is the {body} plan's step: name {kind}, or "
                    "leave for out")


def clip_with(do: Dict[str, Any], params: Dict[str, Any], parts: Sequence[str] = ()) -> Dict[str, Any]:
    """An inline clip with the verb's param defaults in place of its placeholders, a ``$part`` channel on each of
    ``parts``."""
    return _part_channel(_sub(copy.deepcopy(do), {**C.VERB_PARAMS, **params}), parts)


def _part_channel(do: Any, parts: Sequence[str]) -> Any:
    """A clip whose channel ``$part`` moves these parts (a part it also names keeps its own channel)."""
    if not isinstance(do, dict) or not isinstance(do.get("channels"), dict) or "$part" not in do["channels"]:
        return do
    ch = {k: x for k, x in do["channels"].items() if k != "$part"}
    return {**do, "channels": {**{p: copy.deepcopy(do["channels"]["$part"]) for p in parts if p}, **ch}}


def _part_ok(tp: Any) -> bool:
    def name(x: Any) -> bool:
        return isinstance(x, str) or (isinstance(x, list) and bool(x) and all(isinstance(y, str) and y for y in x))
    return name(tp) or (isinstance(tp, dict) and all(
        name(x) and (_snake(b) in C.VERB_BODIES or b == "*") for b, x in tp.items()))


def part_names(entry: Dict[str, Any], body: str = "") -> List[str]:
    """Every part name the target_part of the verb (this body's own first) can give."""
    own = ((entry.get("bodies") or {}).get(body) or {}).get("target_part")
    tp = own if own is not None else entry.get("target_part")
    out: List[str] = []
    for x in (tp.values() if isinstance(tp, dict) else [tp]):
        out += [y for y in (x if isinstance(x, list) else [x]) if isinstance(y, str) and y]
    return list(dict.fromkeys(out))


def _hide(st: Dict[str, Any], upto: List[Any], where: str, needs: str, errs: List[str]) -> None:
    h = st["hide"]
    thing = "$what" if needs == "prop" else "$target"
    if not isinstance(h, dict) or not h or any(k not in HIDE_KEYS for k in h):
        errs.append(f'{where}.hide: {{"hidden": [[from, to], ...], "shown": [[from, to], ...]}} (one or both; shares '
                    "of the step's time, 0-1)")
        return
    for k, spans in h.items():
        if not isinstance(spans, list) or not spans or not all(
                isinstance(s, list) and len(s) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                            for x in s) and 0 <= s[0] < s[1] <= 1 for s in spans):
            errs.append(f"{where}.hide.{k}: [[from, to], ...], shares of the step's time with 0 <= from < to <= 1")
    if needs == "none":
        errs.append(f"{where}.hide: the verb needs a target or prop to be behind (needs none)")
    elif st.get("who") not in (None, "$actor"):
        errs.append(f"{where}.hide: the actor's steps only")
    elif not any(isinstance(s, dict) and s.get("below") == thing and s.get("who") in (None, "$actor") for s in upto):
        errs.append(f'{where}.hide: nothing puts the actor behind it: give this step or one before "below": "{thing}"')


def _state_step(st: Dict[str, Any], where: str, needs: str, errs: List[str]) -> None:
    for k in st:
        if k not in STATE_STEP_KEYS:
            errs.append(f"{where}.{k}: a state step takes {', '.join(sorted(STATE_STEP_KEYS))}")
    if not isinstance(st.get("state"), str) or not _snake(st["state"]):
        errs.append(f"{where}.state: the thing's drawn state name (open, closed ...)")
    who = st.get("who")
    want = ("$what",) if needs == "prop" else ("$target", "$what")
    if who not in want:
        errs.append(f"{where}.who: {' or '.join(want)} (the thing whose state it is: needs {needs})")


def _demo_holds(demo: Dict[str, Any], where: str, errs: List[str]) -> None:
    h = demo.get("holds")
    if h is not None and h not in DEMO_HOLDS:
        errs.append(f"{where}.holds: {' or '.join(DEMO_HOLDS)} (who starts out holding the demo prop)")
    on, view = demo.get("on"), demo.get("view")
    if on is not None and not (isinstance(on, str) and on.strip()):
        errs.append(f"{where}.on: the library item the demo target stands on (e.g. table)")
    if view is not None and not (isinstance(view, dict) and view and all(
            k in DEMO_VIEWED and isinstance(x, str) and x.strip() for k, x in view.items())):
        errs.append(f"{where}.view: {{{' | '.join(DEMO_VIEWED)}: a view of that item (e.g. three_quarter)}}")


def holding(who: str, what: str, beats: List[Any], chars: Dict[str, Any]) -> bool:
    """``who`` holds ``what`` after ``beats`` (the call's beats before this one): it starts out attached to who (an
    attach from 0 with no until), or who's last grip / release of it was a grip."""
    ch = chars.get(what)
    held = any(e.get("to") == who and e.get("t0", 0.0) <= 1e-6 and e.get("t1") == float("inf")
               for e in getattr(ch, "attach_events", None) or [])
    for b in beats:
        if not isinstance(b, dict) or _snake(b.get("who")) != who:
            continue
        to = b.get("to")
        tid = _snake(to.get("id") if isinstance(to, dict) else to) if to not in (None, "") else ""
        if b.get("grip") not in (None, False, "") and tid == what:
            held = True
        elif b.get("release") not in (None, False, "") and (not b.get("what") or _snake(b.get("what")) == what):
            held = False
    return held


def inline_clips(entry: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The clips written inside the steps' ``do``, each once: [{"name", "clip", "bodies": [plan], "partner",
    "carried" (this step or one before brings it to a point of the target / attaches it: not on its own ground
    line), "held_up" (the next step brings a limb to the target, which then carries weight: its end pose does not
    balance on its own feet), "not_plans" (what those bodies leave out)}]."""
    out: List[Dict[str, Any]] = []
    for b, spec in (entry.get("bodies") or {}).items():
        up = {}
        for i, st in enumerate(spec["steps"]):
            partner = st.get("who") == "$target"
            up[partner] = carried = not st.get("detach") and (up.get(partner, False) or bool(st.get("attach")))
            if not isinstance(st.get("do"), dict):
                continue
            clip = clip_with(st["do"], entry["params"], part_names(entry, b))
            carried = carried or isinstance(st.get("to"), dict)
            held_up = _limb_next(spec["steps"][i + 1:], st.get("who"))
            leaves = [] if partner else list(spec.get("not_plans") or ())
            same = next((x for x in out if x["clip"] == clip and x["partner"] == partner and x["carried"] == carried
                         and x["held_up"] == held_up and x["not_plans"] == leaves), None)
            if same is not None:
                same["bodies"] += [b] if b not in same["bodies"] else []
                continue
            out.append({"name": _snake(clip.get("name") or "own_clip"), "clip": clip, "bodies": [b],
                        "partner": partner, "carried": carried, "held_up": held_up, "not_plans": leaves})
    return out


def _limb_next(after: List[Dict[str, Any]], who: Any) -> bool:
    """The same body's next step (layers aside) is a limb's reach to a part of the target."""
    st = next((s for s in after if (s.get("who") or "$actor") == (who or "$actor") and "state" not in s
               and s.get("layer") != "add"), None)
    to = (st or {}).get("to")
    return bool(st) and st.get("do") == "reach" and st.get("with") != "mouth" and isinstance(to, dict) \
        and to.get("id") in ("$target", "$what") and not st.get("grip")


def _in_body(refs: Any, body: str) -> List[str]:
    """The plans of ``body`` among ``refs`` ("hoofed", "quadruped/hopping")."""
    return [p for p in C.ASSET_PLANS.get(body, ()) if p in (refs or ()) or f"{body}/{p}" in (refs or ())]


def plans_for(entry: Dict[str, Any]) -> Dict[str, Tuple[str, ...]]:
    """{body: the plans of it the verb is made for}: every plan of the bodies it lists (a clip verb: its clip's
    ``for``) plus ``for_plans``, less ``not_plans``; (""): a body with no plans."""
    out: Dict[str, Tuple[str, ...]] = {}
    clip = entry.get("clip") or {}
    kinds = list(entry["bodies"]) if entry.get("bodies") else clip.get("for") or (
        [] if clip.get("for_plans") else list(C.VERB_BODIES))
    for b in C.VERB_BODIES:
        full = C.ASSET_PLANS.get(b, ())
        spec = (entry.get("bodies") or {}).get(b) or clip
        listed = b in kinds or (b == "hand" and "object" in kinds and not entry.get("bodies"))
        less = _in_body(spec.get("not_plans"), b)
        got = tuple(p for p in (full if listed else _in_body(clip.get("for_plans"), b)) if p not in less)
        if got or (listed and not full):
            out[b] = got or ("",)
    return out


def bodies_of(entry: Dict[str, Any]) -> List[str]:
    """The bodies the verb suits, some or all of their plans (``plans_for``)."""
    return list(plans_for(entry))


def _bodies_text(entry: Dict[str, Any]) -> str:
    from src.gallery.visuals import motions as M
    out = []
    for b, plans in plans_for(entry).items():
        less = [p for p in C.ASSET_PLANS.get(b, ()) if p not in plans]
        items = M.item_refs(((entry.get("bodies") or {}).get(b) or entry.get("clip") or {}).get("not_plans"))
        out.append(b + (f" ({', '.join(plans)} only)" if less and len(plans) <= len(less) else
                        f" (not {', '.join(less + items)})" if less or items else ""))
    return "/".join(out)


# ── expansion (cutout) ────────────────────────────────────────────────────

def _part_for(entry: Dict[str, Any], rig: Dict[str, Any], body: str = "") -> str:
    """The target's part when the call names only its id: the actor body's own target_part, else the verb's (a
    word, a list of words = the first the target has, or keyed by the target's body plan; "*" = any). A verb that
    gets on the target takes the part marked to stand / sit on where none of the names is there."""
    own = ((entry.get("bodies") or {}).get(body) or {}).get("target_part")
    tp = own if own is not None else entry.get("target_part")
    if isinstance(tp, dict):
        tp = tp.get(body_of(rig)) or tp.get("*")
    from src.gallery.visuals import attach as AT
    of = tp if isinstance(tp, list) else [tp or ""]
    got = next((x for x in of if AT.find_part(rig, x) is not None), None)
    if got is None and any(st.get("attach") for st in ((entry.get("bodies") or {}).get(body) or {}).get("steps") or ()):
        got = next((p["id"] for p in rig["parts"] if p.get("use") in ("stand", "astride", "sit")), None)
    return of[0] if got is None else got


def _sub(x: Any, env: Dict[str, Any]) -> Any:
    if isinstance(x, str) and x.startswith("$"):
        return env.get(x[1:])
    if isinstance(x, dict):
        out = {k: _sub(y, env) for k, y in x.items()}
        return {k: y for k, y in out.items() if y is not None and not (k == "part" and y == "")}
    if isinstance(x, list):
        return [_sub(y, env) for y in x]
    return x


def expand(v, raw: List[Any], chars: Dict[str, Any]) -> List[Any]:
    """The call's beats with every verb beat (``do`` a step verb) replaced by its body plan's steps. Errors go to
    ``v`` (the verb's body plans, a missing target / prop, a key the verb does not take). Each step carries
    ``_verb_where`` = "beats[i] (verb step k)" for the cutout's messages."""
    if not any(isinstance(b, dict) and isinstance(b.get("do"), str) and find(b["do"]) is not None
               and find(b["do"]).get("bodies") for b in raw or []):
        return raw
    out: List[Any] = []
    for i, b in enumerate(raw):
        entry = find(b.get("do")) if isinstance(b, dict) and isinstance(b.get("do"), str) else None
        if entry is None or not entry.get("bodies"):
            out.append(b)
            continue
        got = _expand_one(v, f"beats[{i}]", b, entry, chars, out)
        out.extend(got)
    return out


def _expand_one(v, where: str, b: Dict[str, Any], entry: Dict[str, Any], chars: Dict[str, Any],
                before: Optional[List[Any]] = None) -> List[Any]:
    from src.gallery.visuals.cutout import _BEAT_ALIASES
    bl = {_BEAT_ALIASES.get(_snake(k), _snake(k)): x for k, x in b.items()}
    name = entry["name"]
    who = _snake(bl.get("who"))
    ch = chars.get(who)
    if ch is None:
        return [b]
    if {name, _snake(b.get("do"))} & set(ch.rig.get("states") or {}):
        return [b]  # the item's own drawn state of that name wins (a chicken's peck), an alias too (charging)
    body = body_of(ch.rig)
    if body not in entry["bodies"]:
        v.err(where + ".do", f"{name} suits {', '.join(C.VERB_BODY_LABELS[x] for x in entry['bodies'])}; {who} is "
                             f"a {_noun(ch.rig)}{instead(entry, ch.rig)}")
        return []
    from src.gallery.visuals import motions as M
    plan = M.left_out(entry["bodies"][body], ch.rig)
    if plan:
        kind = f"a {plan}" if plan not in C.ASSET_PLANS.get(body, ()) else f"a {plan} {body}"
        v.err(where + ".do", f"{name} does not work for {who} ({kind}): its body cannot do it"
                             + instead(entry, ch.rig))
        return []
    call_keys = set(C.VERB_CALL_KEYS) | set(entry["params"]) | set(C.VERB_PARAMS)
    for k in bl:
        if k not in call_keys:
            v.err(f"{where}.{k}", f"{name} takes {', '.join(sorted(call_keys))}" + _close(k, call_keys))
    env: Dict[str, Any] = {"actor": who}
    for p, d in {**{k: C.VERB_PARAMS[k] for k in C.VERB_PARAMS}, **entry["params"]}.items():
        env[p] = bl.get(p, d)
    needs = entry["needs"]
    to = bl.get("to")
    if needs in ("target", "partner"):
        tid = _snake(to.get("id") if isinstance(to, dict) else to) if to not in (None, "") else ""
        if tid not in chars or tid == who:
            opts = [c for c in chars if c != who]
            v.err(where + ".to", f"{name} needs a {'partner' if needs == 'partner' else 'target'}: a character id "
                                 f"({', '.join(opts) or 'none here'}) or {{\"id\", \"part\"}}" + _close(tid, opts))
            return []
        env["target"] = tid
        part = _snake(to.get("part")) if isinstance(to, dict) and to.get("part") else _part_for(entry, chars[tid].rig, body)
        env["part"] = part
        if isinstance(to, dict) and to.get("point"):
            env["point"] = _snake(to["point"])
    elif to not in (None, ""):
        v.err(where + ".to", f"{name} takes no to (needs {needs})")
    if needs == "prop":
        what = _snake(bl.get("what"))
        if what not in chars or what == who:
            opts = [c for c in chars if c != who]
            v.err(where + ".what", f"{name} needs what = the prop's id ({', '.join(opts) or 'none here'})"
                  + _close(what, opts))
            return []
        env["what"] = what
    elif bl.get("what") not in (None, ""):
        env["what"] = _snake(bl["what"])
    steps = entry["bodies"][body]["steps"]
    if env.get("what") and holding(who, env["what"], before or [], chars):
        steps = [s for s in steps if not s.get("fetch")] or steps
    behind = env.get("what") if needs == "prop" else env.get("target")
    actor_steps = [k for k, s in enumerate(steps) if s.get("who") in (None, "$actor")]
    main = next((k for k, s in enumerate(steps) if s.get("main")), actor_steps[-1])
    out = []
    for k, st in enumerate(steps):
        if "state" in st:
            tid = env.get("what") if st.get("who") == "$what" else env.get("target")
            if tid not in chars:
                continue
            rig = chars[tid].rig
            state = _snake(st["state"])
            if state not in (rig.get("states") or {}):
                have = [x for x in rig.get("states") or {} if "@" not in x]
                v.notes.append(f"{where} ({name}): {tid} has no drawn {state} state"
                               + (f" (its states: {', '.join(have)})" if have else "")
                               + f"; the {name} plays without it changing")
                continue
            beat = {"who": tid, "do": state}
            for kk in ("start", "wait", "length"):
                if st.get(kk) not in (None, ""):
                    beat[kk] = st[kk]
            beat["_verb_where"] = _step_where(where, name, k, state)
            out.append(beat)
            continue
        beat = {kk: vv for kk, vv in _sub(copy.deepcopy(st), env).items() if kk not in STEP_EXTRA}
        if isinstance(st.get("to"), dict) and env.get("point") and "point" not in st["to"] and \
                isinstance(beat.get("to"), dict):
            beat["to"]["point"] = env["point"]  # the call's point wins where the step leaves it open
        beat["do"] = _part_channel(beat.get("do"), [env.get("part") or ""])
        beat["who"] = env["target"] if st.get("who") == "$target" else who
        if k == 0:
            for kk in ("start", "wait"):
                if bl.get(kk) not in (None, ""):
                    beat[kk] = bl[kk]
        elif st.get("who") == "$target" and "start" not in beat:
            beat["start"] = "with_previous"
        if k == main:
            for kk in ("length", "say", "expression", "speed", "caption"):
                if bl.get(kk) not in (None, ""):
                    beat[kk] = bl[kk]
        if k == 0 and bl.get("facing") not in (None, ""):
            beat["facing"] = bl["facing"]
        beat = {kk: vv for kk, vv in beat.items() if vv is not None}
        beat["_verb_where"] = _step_where(where, name, k, beat.get("do"), k == main,
                                          {**st["hide"], "behind": behind} if st.get("hide") else None)
        beat["_verb_where"].free = not (isinstance(to, dict) and (to.get("part") or to.get("point"))) \
            and needs in ("target", "prop") and beat["who"] == who
        out.append(beat)
    return out


# ── catalogue ─────────────────────────────────────────────────────────────

def line(entry: Dict[str, Any]) -> str:
    """Dense one-line catalogue entry."""
    bits = [_bodies_text(entry)]
    if entry["needs"] == "target":
        tp = entry.get("target_part")
        part = tp if isinstance(tp, (str, list)) else (tp or {}).get("*") if isinstance(tp, dict) else ""
        part = " / ".join(part) if isinstance(part, list) else part
        bits.append("to <id>" + (f" [part {part}]" if part else ""))
    elif entry["needs"] == "partner":
        bits.append("to <partner> (both act)")
    elif entry["needs"] == "prop":
        bits.append("what <prop>")
    ps = [f"{k} {v}" for k, v in entry["params"].items()]
    if ps:
        bits.append(", ".join(ps))
    return f"{entry['name']} ({'; '.join(bits)}): {entry['description']}"


def describe() -> str:
    """The verbs for the cutout catalogue / list_motions (dense)."""
    t = table()
    if not t:
        return ""
    return ("Verbs (do <verb>; built over reach / contact / grip / pairs; a body it does not list = an error, "
            "out of reach = an error with the fix): " + "; ".join(line(e) for e in t.values()) + ".")


# ── writing (builders) ────────────────────────────────────────────────────

def set_verb(name: str, entry: Optional[Dict[str, Any]], path: Optional[str] = None) -> Dict[str, Any]:
    """Add / replace (or with None remove) one verb, validated first (ValueError lists the errors). Parallel
    builders: the read-change-write runs under an exclusive lock and lands by an atomic replace."""
    import fcntl
    import tempfile
    path = path or _path()
    key = _snake(name)
    if entry is not None:
        tab = load(path)[0]
        others = {k: x for k, x in tab.items() if k != key}
        _clean, errs = validate(key, entry, others, set(tab) | {key})
        if errs:
            raise ValueError("; ".join(errs))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(_lock_path(path), "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            data = {"verbs": {}}
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
            verbs = data.setdefault("verbs", {})
            if entry is None:
                verbs.pop(key, None)
            else:
                verbs[key] = entry
            data["verbs"] = dict(sorted(verbs.items()))
            fd, tmp = tempfile.mkstemp(prefix=".verbs-", suffix=".json", dir=os.path.dirname(path) or ".")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
            os.replace(tmp, path)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)
    with _LOCK:
        _CACHE["key"] = None
    from src.gallery.visuals import motions as M
    M.forget(key)
    return entry or {}


def _lock_path(path: str) -> str:
    """The table's write lock lives in the temp dir (keyed by the table's path), never beside the table in the
    source tree."""
    import hashlib
    import tempfile
    tag = hashlib.sha1(os.path.abspath(path).encode("utf-8")).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), f"outis-verbs-{tag}.lock")
