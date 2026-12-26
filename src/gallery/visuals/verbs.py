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

Body plans (``body_of``): biped (free hands), quadruped, bird, fish, snake, hand (a hand glyph item). A body the
verb does not list = an error naming the bodies it suits (never a stand-in). Placeholders: $target, $part, $what,
$actor and every param name. ``expand`` turns a call's verb beat into those beats before the cutout reads them.
"""
from __future__ import annotations

import copy
import json
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "table": {}, "problems": []}
ENTRY_KEYS = {"description", "needs", "target_part", "params", "bodies", "clip", "demo", "aliases"}
BODY_KEYS = {"steps", "demo", "target_part"}
DEMO_KEYS = {"target", "prop", "bodies", "holds"}  # review cast at real sizes (pack size_cm), never hand-scaled
DEMO_HOLDS = ("actor", "target")
STEP_EXTRA = {"main", "fetch"}
STATE_STEP_KEYS = {"who", "state", "start", "wait", "length"}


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
    if tp is not None and not (isinstance(tp, str) or (isinstance(tp, dict) and all(
            isinstance(x, str) and (_snake(b) in C.VERB_BODIES or b == "*") for b, x in tp.items()))):
        errs.append(f'target_part: a part name, or {{body: part}} with bodies {", ".join(C.VERB_BODIES)} or "*"')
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
                errs.append(f"{w}.{k}: unknown key; use steps, demo, target_part")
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
            steps.append(st)
        if not any(s.get("who") in (None, "$actor") for s in steps if isinstance(s, dict)):
            errs.append(f"{w}: at least one step of the actor (who left out)")
        btp = spec.get("target_part")
        if btp is not None and not (isinstance(btp, str) or (isinstance(btp, dict) and all(
                isinstance(x, str) and (_snake(b2) in C.VERB_BODIES or b2 == "*") for b2, x in btp.items()))):
            errs.append(f"{w}.target_part: a part name, or {{target body: part}}")
        demo_b = spec.get("demo") or {}
        if not isinstance(demo_b, dict) or any(k not in DEMO_KEYS for k in demo_b):
            errs.append(f"{w}.demo: {{{', '.join(sorted(DEMO_KEYS - {'bodies'}))}}}")
            demo_b = {}
        _demo_holds(demo_b, f"{w}.demo", errs)
        bodies[bk] = {"steps": steps, "demo": dict(demo_b), "target_part": btp}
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
             "demo": demo, "aliases": aliases}
    return clean, errs


def _state_step(st: Dict[str, Any], where: str, needs: str, errs: List[str]) -> None:
    for k in st:
        if k not in STATE_STEP_KEYS:
            errs.append(f"{where}.{k}: a state step takes {', '.join(sorted(STATE_STEP_KEYS))}")
    if not isinstance(st.get("state"), str) or not _snake(st["state"]):
        errs.append(f"{where}.state: the thing's drawn state name (open, closed ...)")
    who = st.get("who")
    want = "$what" if needs == "prop" else "$target"
    if who != want:
        errs.append(f"{where}.who: {want} (the thing whose state it is: needs {needs})")


def _demo_holds(demo: Dict[str, Any], where: str, errs: List[str]) -> None:
    h = demo.get("holds")
    if h is not None and h not in DEMO_HOLDS:
        errs.append(f"{where}.holds: {' or '.join(DEMO_HOLDS)} (who starts out holding the demo prop)")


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


def bodies_of(entry: Dict[str, Any]) -> List[str]:
    """The body plans the verb suits (a clip verb: from its clip's for)."""
    if entry.get("bodies"):
        return list(entry["bodies"])
    kinds = (entry.get("clip") or {}).get("for") or list(C.VERB_BODIES)
    return [b for b in C.VERB_BODIES if b in kinds or (b == "hand" and "object" in kinds)]


# ── expansion (cutout) ────────────────────────────────────────────────────

def _part_for(entry: Dict[str, Any], rig: Dict[str, Any], body: str = "") -> str:
    """The target's part when the call names only its id: the actor body's own target_part, else the verb's (a
    word, or keyed by the target's body plan; "*" = any)."""
    own = ((entry.get("bodies") or {}).get(body) or {}).get("target_part")
    tp = own if own is not None else entry.get("target_part")
    if isinstance(tp, str):
        return tp
    if isinstance(tp, dict):
        return tp.get(body_of(rig)) or tp.get("*") or ""
    return ""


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
    if name in (ch.rig.get("states") or {}):
        return [b]  # the item's own drawn state of that name wins (a chicken's peck)
    body = body_of(ch.rig)
    if body not in entry["bodies"]:
        v.err(where + ".do", f"{name} suits {', '.join(C.VERB_BODY_LABELS[x] for x in entry['bodies'])}; {who} is "
                             f"a {_noun(ch.rig)}: pick a verb made for it (list_motions lists each verb's bodies)")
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
    actor_steps = [k for k, s in enumerate(steps) if s.get("who") in (None, "$actor")]
    main = next((k for k, s in enumerate(steps) if s.get("main")), actor_steps[-1])
    out = []
    for k, st in enumerate(steps):
        if "state" in st:
            tid = env.get("what") if st.get("who") == "$what" else env.get("target")
            rig = chars[tid].rig if tid in chars else {}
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
            beat["_verb_where"] = f"{where} ({name} step {k + 1}: {state})"
            out.append(beat)
            continue
        beat = {kk: vv for kk, vv in _sub(copy.deepcopy(st), env).items() if kk not in STEP_EXTRA}
        if isinstance(st.get("to"), dict) and env.get("point") and "point" not in st["to"] and \
                isinstance(beat.get("to"), dict):
            beat["to"]["point"] = env["point"]  # the call's point wins where the step leaves it open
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
        beat["_verb_where"] = f"{where} ({name} step {k + 1}: {beat.get('do')})"
        out.append(beat)
    return out


# ── catalogue ─────────────────────────────────────────────────────────────

def line(entry: Dict[str, Any]) -> str:
    """Dense one-line catalogue entry."""
    bits = ["/".join(bodies_of(entry))]
    if entry["needs"] == "target":
        tp = entry.get("target_part")
        part = tp if isinstance(tp, str) else (tp or {}).get("*") if isinstance(tp, dict) else ""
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
