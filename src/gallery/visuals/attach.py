"""attach = one connect constraint for anything in a visual.

Any character, prop or scene element can attach to another one's part (or point) from a time and detach later:
a character on a moving carrier's part, a hat on a head, a cup in a hand, a lid on a box, a picture on a wall, an
element on a moving group. One spec everywhere::

    "attach": {"to": "<id>", "part": "<part id / std joint>", "point": "top | joint | centre | bottom | back",
               "at": [dx, dy], "follow": "position | position_rotation (default) | position_rotation_scale",
               "from": t0, "until": t1, "self": "<own part>", "fit": 1.1, "behind": true}

or a list of those (keyed attach / detach events). While attached, the thing's own anchor (a character's ground
point, an element's x, y) sits on the target point plus ``at`` (scene px, turned with the target when it follows
rotation); after ``until`` it keeps its world place (detach keeps world position). Cutout motions reach a moving
part with ``to: {"id": ..., "part": ...}`` and attach / detach at the beat's end / start (``attach: true``,
``detach: true``), so a jump can land on (or leave from) anything. Plain scenes: ``to`` is another element's id
(scene.world_transform). This module holds the shared parsing and part-point maths; cutout.py / scene.py use it.

"ground" = the ground point), ``fit`` = the rider's drawn width as a share of the target part's drawn width
(hats on a big cartoon head; ``fit_to`` measures another part: glasses on the eyes, as wide as the head) or
"held", ``behind`` = drawn just under the target (a backpack). A pack's ``asset.wear`` {part, point, self,
fit, behind, at, follow} fills every key the attach leaves out, so a wearable needs only ``{"to":
"<person>"}``.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

KEYS = {"to", "part", "point", "at", "follow", "from", "until"}
RIDER_KEYS = {"self", "fit", "fit_to", "behind"}
HINT_KEYS = ("part", "point", "self", "fit", "fit_to", "behind", "at", "follow",
             "pair", "pair_state")
_KEY_ALIASES = {"who": "to", "id": "to", "target": "to", "onto": "to", "on": "to", "start": "from", "end": "until",
                "to_part": "part", "joint": "part", "offset": "at", "mode": "follow",
                "self_part": "self", "own_part": "self", "by": "self", "wear_fit": "fit", "under": "behind"}
INF = float("inf")


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def follow_key(raw: Any) -> Optional[str]:
    """The follow mode for a word ("position", "position+rotation", "+scale", "all"), None when unknown."""
    if raw in (None, ""):
        return C.ATTACH_DEFAULT_FOLLOW
    k = _snake(str(raw).replace("+", "_"))
    k = k.strip("_")
    if k in C.ATTACH_FOLLOWS:
        return k
    return C.ATTACH_FOLLOW_ALIASES.get(k)


def flags(follow: str) -> Tuple[bool, bool]:
    """(turns with the target, scales with it)."""
    return C.ATTACH_FOLLOWS.get(follow, C.ATTACH_FOLLOWS[C.ATTACH_DEFAULT_FOLLOW])


def held(part: Optional[Dict[str, Any]], e: Dict[str, Any]) -> bool:
    """A thing in a hand with no follow given keeps its world orientation (upright, its own facing): a hand's
    swing, reach or hand-over never tilts or flips it; the thing's own motion (a pour) and a follow the call
    gives still turn it."""
    if e.get("follow_given"):
        return False
    # gripped (keep) or hanging from a mouth / beak too: a bowing head never swings it
    return (part is not None and str(part.get("std") or "").startswith("hand")) or bool(e.get("keep") or e.get("hang"))


def turns_with(part: Optional[Dict[str, Any]], e: Dict[str, Any]) -> bool:
    """A thing in a hand, mouth or beak faces its holder's way (mirrored when that turns round), unless the call's
    own follow is "position"."""
    if e.get("flight") or (e.get("follow_given") and e.get("follow") == "position"):
        return False
    return bool(e.get("keep") or e.get("hang")) or (grips(part) and point_for(part, e) in ("grip", "centre", "joint"))


POINT_DEFAULTS = (("anything on a hand (held)", "grip"), ("a character rider", "top"), ("an element on a character part (cutout elements_back / "
                  "elements_front, storyboard blocks)", "centre"), ("a scene element on another element", "joint"))


def _px(v: Any, axis: str = "x", frame: Optional[Tuple[float, float]] = None) -> Optional[float]:
    """An offset (units.offset): a number or "NNpx" = px, "NN%" = percent of the frame (width for dx, height for
    dy). Position words name places, not offsets."""
    from src.gallery.visuals import units as U
    if U.is_offset(v):
        return U.offset(v, axis, frame or U.frame_for())
    return _num(v)


def parse(raw: Any, where: str, ids: Optional[Iterable[str]], me: str = "", timed: bool = True,
          point_default: str = "top", rider: bool = False, hint: Optional[Dict[str, Any]] = None,
          frame: Optional[Tuple[float, float]] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Attach events from a spec (dict, list of dicts, or a plain target id): ([{to, part, point, at, follow, t0,
    t1, self, fit, behind}], errors). ``ids`` = what may be attached to; ``timed`` False refuses from / until (a
    beat's attach); ``rider`` True takes self / fit / behind (a character); ``hint`` = the rider's asset.wear, filling
    the keys the spec leaves out; ``frame`` = the surface's (width, height) for "NN%" offsets; ``point_default`` per
    surface (``POINT_DEFAULTS``). from / until are seconds here: callers resolve {beat} / {marker} first
    (soundsync.resolve_times)."""
    errors: List[str] = []
    cast = ids if isinstance(ids, dict) else None
    ids = list(ids) if ids is not None else None
    items = raw if isinstance(raw, list) else [raw]
    out: List[Dict[str, Any]] = []
    for i, it in enumerate(items):
        w = f"{where}[{i}]" if isinstance(raw, list) else where
        if isinstance(it, str):
            it = {"to": it}
        if not isinstance(it, dict):
            errors.append(f'{w}: {{"to": "<id>", "part": "<part>", "at": [dx, dy], "follow": "position_rotation"}}')
            continue
        low = {_KEY_ALIASES.get(_snake(k), _snake(k)): x for k, x in it.items()}
        keys = KEYS | (RIDER_KEYS if rider else set())
        bad = [k for k in low if k not in keys or (not timed and k in ("from", "until"))]
        for k in bad:
            ok = keys - ({"from", "until"} if not timed else set())
            errors.append(f"{w}.{k}: unknown key; use {', '.join(sorted(ok))}" + _close(k, ok)
                          + (" (self / fit / behind: a character's attach only)" if k in RIDER_KEYS else ""))
        for k, x in ((hint or {}) if rider else {}).items():
            if k in ("pair", "pair_state"):
                continue
            if not (k == "fit_to" and "fit" in low):
                low.setdefault(k, "grip" if k == "point" and hint.get("self") == "grip" else x)  # in the palm
        to = _snake(low.get("to") or "") if ids is not None else str(low.get("to") or "").strip()
        if not to or (ids is not None and to not in ids) or to == me:
            opts = [x for x in ids or () if x != me]
            errors.append(f"{w}.to: what to attach to: one of {', '.join(opts) or '(nothing else here)'}"
                          + (" (not itself)" if to and to == me else "") + _close(to, opts))
            continue
        fol = follow_key(low.get("follow"))
        if fol is None:
            errors.append(f"{w}.follow: one of {', '.join(C.ATTACH_FOLLOWS)} (or position+rotation / all)")
            fol = C.ATTACH_DEFAULT_FOLLOW
        pt = _snake(low.get("point") or point_default)
        if pt not in C.ATTACH_POINTS:
            errors.append(f"{w}.point: one of {', '.join(C.ATTACH_POINTS)}" + _close(pt, C.ATTACH_POINTS))
            pt = point_default
        at = low.get("at")
        z = None
        if at in (None, ""):
            dx = dy = 0.0
        elif isinstance(at, (list, tuple)) and len(at) in (2, 3) and all(
                _px(a, ax, frame) is not None for a, ax in zip(at[:2], ("x", "y"))):
            dx, dy = _px(at[0], "x", frame), _px(at[1], "y", frame)
            if len(at) == 3:
                z = _num(at[2])
                if z is None:
                    errors.append(f"{w}.at[2]: z, a number (higher = in front in the layer)")
        else:
            errors.append(f"{w}.at: [dx, dy] or [dx, dy, z]: offsets from the attach point (px, \"NNpx\" or "
                          "\"NN%\" of the frame: width for dx, height for dy; +y down)")
            dx = dy = 0.0
        t0 = _num(low.get("from")) if low.get("from") not in (None, "") else 0.0
        t1 = _num(low.get("until")) if low.get("until") not in (None, "") else INF
        if t0 is None or t1 is None or t1 <= t0:
            errors.append(f"{w}: from / until are seconds (or {{\"beat\": n}}, {{\"marker\": \"label\"}}), until "
                          "after from")
            t0, t1 = 0.0, INF
        part = low.get("part")
        ev = {"to": to, "part": _snake(part) if part not in (None, "") else "", "point": pt, "at": (dx, dy),
              "follow": fol, "t0": max(0.0, t0), "t1": t1, "where": w,
              "follow_given": low.get("follow") not in (None, ""),
              "point_given": low.get("point") not in (None, "")}
        if z is not None:
            ev["z"] = z
        _hold_word(ev, cast)
        mark_hang(ev, cast)
        if rider:
            ev["self"] = _snake(low["self"]) if low.get("self") not in (None, "") else None
            fit = low.get("fit")
            ev["fit"] = None
            if fit not in (None, "", False):
                f = _num(fit)
                lo, hi = C.ATTACH_FIT_RANGE
                word = C.ATTACH_FIT_WORDS.get(_snake(fit)) if isinstance(fit, str) else None
                if word:
                    ev["fit"] = word
                elif f is None or not lo <= f <= hi:
                    errors.append(f"{w}.fit: the rider's width as a share of the part's width, {lo:g}-{hi:g} "
                                  "(1.1 = a hat a little wider than the head), or \"held\" (a held thing at its "
                                  "real size against the holder, small things kept readable)")
                else:
                    ev["fit"] = f
            ev["fit_to"] = _snake(low["fit_to"]) if low.get("fit_to") not in (None, "") else ""
            own = {_KEY_ALIASES.get(_snake(k), _snake(k)) for k in it}
            if ev["self"] in (None, "grip") and "self" not in own and _stands_on(ev, cast):
                ev["self"], ev["stands"] = None, True
                if ev["fit"] == "held" and "fit" not in own:
                    ev["fit"] = None
            b = low.get("behind")
            ev["behind"] = b is True or _snake(b) in ("true", "yes", "on")
        out.append(ev)
    out.sort(key=lambda e: e["t0"])
    for a, b in zip(out, out[1:]):
        if b["t0"] < a["t1"]:
            errors.append(f"{b['where']}: overlaps the attach before it (give that one until <= {b['t0']:g})")
    return out, errors


def clean_hint(raw: Any, where: str = "asset.wear") -> Tuple[Dict[str, Any], List[str]]:
    if not isinstance(raw, dict):
        return {}, [f'{where}: {{"part": "head", "point": "top", "self": "wear", "fit": 1.1, "behind": false}} '
                    "(how the item is worn or held)"]
    errors: List[str] = []
    low = {_KEY_ALIASES.get(_snake(k), _snake(k)): x for k, x in raw.items()}
    for k in low:
        if k not in HINT_KEYS:
            errors.append(f"{where}.{k}: unknown key; use {', '.join(HINT_KEYS)}" + _close(k, HINT_KEYS))
    probe = {k: x for k, x in low.items() if k in HINT_KEYS and k not in ("pair", "pair_state")}
    _evs, errs = parse({"to": "wearer", **probe}, where, ["wearer"], rider=True)
    out = {}
    if low.get("pair") not in (None, "", []):
        pr = low["pair"]
        if isinstance(pr, (list, tuple)) and len(pr) == 2 and all(isinstance(x, str) and x for x in pr):
            out["pair"] = [_snake(x) for x in pr]
        else:
            errors.append(f'{where}.pair: two parts, e.g. ["foot_r", "foot_l"] (one copy on each)')
    if low.get("pair_state") not in (None, ""):
        out["pair_state"] = _snake(low["pair_state"])
    errors += errs
    for k, x in probe.items():
        if k in ("part", "self", "point", "follow", "fit_to"):
            out[k] = _snake(x) if x not in (None, "") else ""
        elif k == "fit":
            out[k] = (C.ATTACH_FIT_WORDS.get(_snake(x)) if isinstance(x, str) else None) or _num(x)
        elif k == "behind":
            out[k] = x is True or _snake(x) in ("true", "yes", "on")
        else:
            out[k] = [float(a) for a in x] if isinstance(x, (list, tuple)) and len(x) == 2 else x
    return out, errors


def hint_of(rig: Dict[str, Any]) -> Dict[str, Any]:
    """The rider's own attach defaults (asset.wear), {} when none."""
    return dict(((rig or {}).get("asset") or {}).get("wear") or {})


def self_part(rig: Dict[str, Any], ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The rider part whose pivot lands on the attach point: ``self`` by id / std joint, else the rider's ``wear``
    part, else its ``grip`` part (not on a thing it ``stands`` on); None = its ground point ("ground" asks for that)."""
    name = ev.get("self")
    if name in ("ground", "feet", "base", "anchor"):
        return None
    if name:
        return find_part(rig, name)
    parts = {p["id"]: p for p in rig.get("parts") or []}
    return parts.get("wear") or (None if ev.get("stands") else parts.get("grip"))


def _cm(rig: Dict[str, Any], longest: bool) -> Optional[float]:
    sz = ((rig or {}).get("asset") or {}).get("size_cm")
    if isinstance(sz, dict):
        vals = [_num(sz.get(k)) for k in (("w", "h") if longest else ("h",))]
        vals = [v for v in vals if v]
        return max(vals) if vals else None
    return _num(sz)


def held_share(rider: Dict[str, Any], carrier: Dict[str, Any]) -> Optional[float]:
    """+ floor^2), at most max (``C.ATTACH_HELD``). None when either has no real size."""
    lr, hc = _cm(rider, True), _cm(carrier, False)
    if not lr or not hc:
        return None
    h = C.ATTACH_HELD
    return min(h["max"], math.hypot(lr / hc * h["boost"], h["floor"]))


def longest(rig: Dict[str, Any]) -> float:
    """Longest side of the rig's fit box (rig px)."""
    from src.gallery.visuals import assets as AS
    x0, y0, x1, y1 = AS.fit_box(rig)
    return max(0.0, x1 - x0, y1 - y0)


def height(rig: Dict[str, Any]) -> float:
    from src.gallery.visuals import assets as AS
    _x0, y0, _x1, y1 = AS.fit_box(rig)
    return max(0.0, y1 - y0)


def width(rig: Dict[str, Any], part: Optional[Dict[str, Any]] = None) -> float:
    """Drawn width of one part (or the whole rig's fit box), rig px."""
    from src.gallery.visuals import rigs as R
    if part is None:
        from src.gallery.visuals import assets as AS
        x0, _y0, x1, _y1 = AS.fit_box(rig)
        return max(0.0, x1 - x0)
    pts = [q for pts, _c in R._all_points(part["drawing"]) for q in pts]
    return (max(q[0] for q in pts) - min(q[0] for q in pts)) if pts else 0.0


def active(events: List[Dict[str, Any]], t: float) -> Optional[Dict[str, Any]]:
    for e in events:
        if e["t0"] <= t + 1e-9 < e["t1"]:
            return e
    return None


def last_ended(events: List[Dict[str, Any]], t: float) -> Optional[Dict[str, Any]]:
    """The latest event that ended by t (its detach), when nothing is attached at t."""
    done = [e for e in events if e["t1"] <= t + 1e-9]
    return max(done, key=lambda e: e["t1"]) if done else None


# ── rig parts ─────────────────────────────────────────────────────────────

def find_part(rig: Dict[str, Any], name: str) -> Optional[Dict[str, Any]]:
    """A rig part by id, then standard joint name; "" = the root."""
    if not name:
        return next((p for p in rig["parts"] if p["id"] == rig.get("root")), rig["parts"][0] if rig["parts"] else None)
    k = _snake(name)
    return next((p for p in rig["parts"] if p["id"] == k), None) or \
        next((p for p in rig["parts"] if p.get("std") == k), None)


def part_names(rig: Dict[str, Any]) -> List[str]:
    return [p["id"] for p in rig["parts"]]


def grips(part: Optional[Dict[str, Any]]) -> bool:
    """A hand part (ATTACH_GRIP_PARTS): what rides on it is held at its grip point."""
    if part is None:
        return False
    names = (str(part.get("std") or ""), str(part.get("id") or ""))
    return any(n.startswith(C.ATTACH_GRIP_PARTS) for n in names if n)


def in_hand(rig: Dict[str, Any], hand: str) -> List[str]:
    """What the rig's own drawing holds in its ``near`` / ``far`` hand (a staff, a club): the topmost parts."""
    from src.gallery.visuals import aim as AIM
    ends = {c[2] for c in AIM.arms(rig, hand)}
    return [p["id"] for p in rig["parts"] if p.get("parent") in ends]


def near_hand_free(rig: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The rig with what its drawing holds in the near hand (a staff, a club) in the far one instead, behind the
    body; None where the near hand is empty already or the far one is full too."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import assets as AS
    own, far = in_hand(rig, "near"), AIM.arms(rig, "far")
    if not own or not far or in_hand(rig, "far"):
        return None
    out = {k: x for k, x in rig.items() if not k.startswith("_") or k in ("_view", "_state", "_plan", "_tongue")}
    out["parts"] = [dict(p) for p in rig["parts"]]
    by_id = {p["id"]: p for p in out["parts"]}
    to = by_id[far[0][2]]
    for pid in own:
        was = by_id[by_id[pid]["parent"]]
        dz = float(to["z"]) - float(was["z"])
        AS._shift_part(out, pid, to["joint"][0] - was["joint"][0], to["joint"][1] - was["joint"][1])
        by_id[pid]["parent"] = to["id"]
        moved = [pid]
        for p in out["parts"]:
            if p["parent"] in moved:
                moved.append(p["id"])
        for q in moved:
            by_id[q]["z"] = float(by_id[q]["z"]) + dz
        rest = [p for p in out["parts"] if p["id"] not in moved]
        at = next(i for i, p in enumerate(rest) if p["id"] == to["id"]) + 1
        out["parts"] = rest[:at] + [by_id[q] for q in moved] + rest[at:]
    return out


def hold_part(rig: Dict[str, Any], word: str) -> str:
    """The part a hold word names on ``rig`` (ATTACH_HOLD_WORDS): hand = its near hand, mouth = its muzzle / beak's
    part, grip = the hand when it has free hands, else the mouth; "" when it has none."""
    from src.gallery.visuals import aim as AIM
    word = _snake(word)
    if word in ("hand", "grip"):
        got = AIM.arms(rig, "near")
        if got:
            return got[0][2]
        if word == "hand":
            return ""
    std = {str(p.get("std") or ""): p for p in rig.get("parts") or []}
    return AIM.muzzle_tip(rig)[0] if "head" in std else ""


def _stands_on(ev: Dict[str, Any], cast: Optional[Dict[str, Any]]) -> bool:
    """On top of a thing's body (a table, a box): it stands there on its own base, not hung by its grip."""
    rig = getattr((cast or {}).get(ev["to"]), "rig", None) or {}
    part = find_part(rig, ev["part"]) if rig.get("kind") in C.VERB_THING_KINDS else None
    return part is not None and not part.get("parent") and point_for(part, ev) == "top"


def _hold_word(ev: Dict[str, Any], chars: Any) -> None:
    """A hold word as the part (no part of that id / name on the carrier): the carrier's own hand / mouth, held at
    its grip point (a thing a character starts out holding)."""
    word = ev.get("part") or ""
    car = (chars or {}).get(ev.get("to")) if isinstance(chars, dict) else None
    rig = getattr(car, "rig", None) or (car.get("rig") if isinstance(car, dict) else None)
    if word not in C.ATTACH_HOLD_WORDS or not isinstance(rig, dict) or find_part(rig, word) is not None:
        return
    pid = hold_part(rig, word)
    if pid:
        ev["part"] = pid
        if not ev.get("point_given"):
            ev["point"], ev["point_given"] = "grip", True


def mark_hang(ev: Dict[str, Any], chars: Any) -> None:
    """A thing gripped by a mouth / beak hangs from it (its top at the grip point, ``ev["hang"]``), never stands on
    the jaw over the eye."""
    car = (chars or {}).get(ev.get("to")) if isinstance(chars, dict) else None
    rig = getattr(car, "rig", None) or (car.get("rig") if isinstance(car, dict) else None)
    part = find_part(rig, ev.get("part") or "") if isinstance(rig, dict) and ev.get("part") else None
    ev["hang"] = bool(part is not None and not grips(part) and point_for(part, ev) == "grip")


def point_for(part: Optional[Dict[str, Any]], e: Dict[str, Any]) -> str:
    """The point an event uses on ``part``: the one given, else grip on a hand (a held thing sits in the palm),
    else the surface default."""
    if not e.get("point_given") and grips(part):
        return "grip"
    return e.get("point") or "top"


def grip_point(rig: Dict[str, Any], part: Dict[str, Any]) -> Tuple[float, float]:
    """The palm (drawing coordinates): from the joint toward the far tip along the bone (parent joint -> joint)
    ``ATTACH_GRIP_SHARE`` of the way; a head: its drawn mouth / jaw / beak's middle, else (and a jaw / beak
    itself) toward its foremost point (the rig faces right) ``ATTACH_GRIP_MOUTH_SHARE``. Inside the drawing
    wherever the part is turned."""
    from src.gallery.visuals import rigs as R
    pts = [q for pts, _c in R._all_points(part["drawing"]) for q in pts]
    jx, jy = float(part["joint"][0]), float(part["joint"][1])
    if not pts:
        return jx, jy
    names = (str(part.get("std") or ""), str(part.get("id") or ""))
    if any(n.startswith(("head", "jaw", "mouth", "nose", "beak")) for n in names if n):
        mouth = [q for p in rig["parts"] if p.get("parent") == part["id"]
                 and str(p.get("std") or p["id"]).startswith(("mouth", "jaw", "beak"))
                 for pp, _c in R._all_points(p["drawing"]) for q in pp]
        if mouth and names[0].startswith("head"):
            return ((min(q[0] for q in mouth) + max(q[0] for q in mouth)) / 2,
                    (min(q[1] for q in mouth) + max(q[1] for q in mouth)) / 2)
        tip = max(pts, key=lambda q: q[0])
        k = C.ATTACH_GRIP_MOUTH_SHARE
    else:
        par = next((p for p in rig["parts"] if p["id"] == part.get("parent")), None)
        dx, dy = (jx - par["joint"][0], jy - par["joint"][1]) if par is not None else (0.0, 1.0)
        if math.hypot(dx, dy) < 1e-6:
            dx, dy = 0.0, 1.0
        tip = max(pts, key=lambda q: (q[0] - jx) * dx + (q[1] - jy) * dy)
        k = C.ATTACH_GRIP_SHARE
    return jx + (tip[0] - jx) * k, jy + (tip[1] - jy) * k


def work_point(rig: Dict[str, Any], name: str, point: str, grip: Tuple[float, float],
               pose: Optional[Dict[str, Any]] = None) -> Optional[Tuple[float, float]]:
    """Where a held thing works (its rig at rest, or in ``pose``): the part named (``point`` on it, else its drawn point farthest from
    ``grip``), else its first ATTACH_WORK_PARTS part, else the end farthest from the grip (the front one of
    two about as far). None: no such part."""
    from src.gallery.visuals import rigs as R
    part = find_part(rig, name) if name else next((p for w in C.ATTACH_WORK_PARTS for p in rig["parts"]
                                                   if p["id"] == w or p.get("std") == w), None)
    if name and part is None:
        return None
    T0 = R.pose_transforms(rig, pose or {})
    if part is not None and point:
        return R.apply(T0[part["id"]], *part_point(rig, part, point))
    pts = [R.apply(T0[p["id"]], *q) for p in ([part] if part is not None else rig["parts"])
           for pp, _c in R._all_points(p["drawing"]) for q in pp]
    if not pts:
        return R.apply(T0[part["id"]], *part["joint"]) if part is not None else None
    end = max(pts, key=lambda q: math.dist(q, grip))
    front = max(pts, key=lambda q: q[0])  # held about its middle (a pot by its belly): the end in front
    return front if math.dist(front, grip) >= C.ATTACH_WORK_FRONT_SHARE * math.dist(end, grip) else end


def part_point(rig: Dict[str, Any], part: Dict[str, Any], point: str) -> Tuple[float, float]:
    """The attach point in the part's drawing coordinates (before its pose): top = its top line over the middle
    (what stands on it stands there), centre / bottom of the drawing box, back = the box's back (left) edge at mid
    height (the centre in a front view), joint = its pivot. A part without a
    drawing (a mount marker) is its joint."""
    from src.gallery.visuals import rigs as R
    if point == "grip":
        return grip_point(rig, part)
    pts = [q for pts, _c in R._all_points(part["drawing"]) for q in pts]
    if point == "joint" or not pts:
        return float(part["joint"][0]), float(part["joint"][1])
    if point == "_front":
        return max(pts, key=lambda q: q[0])
    x0 = min(q[0] for q in pts)
    x1 = max(q[0] for q in pts)
    y0 = min(q[1] for q in pts)
    y1 = max(q[1] for q in pts)
    cx = (x0 + x1) / 2
    if point == "back" and rig.get("_view") != "front":
        return x0, (y0 + y1) / 2
    if point in ("centre", "back"):
        return cx, (y0 + y1) / 2
    band = max(1e-6, (x1 - x0) * C.ATTACH_TOP_BAND)
    near = [q for q in pts if abs(q[0] - cx) <= band] or pts
    for seq, closed in R._all_points(part["drawing"]):
        for i in range(len(seq) - (0 if closed else 1)):
            (ax, ay), (bx, by) = seq[i], seq[(i + 1) % len(seq)]
            if (ax - cx) * (bx - cx) <= 0 and ax != bx:
                near.append((cx, ay + (by - ay) * (cx - ax) / (bx - ax)))
    if point == "bottom":
        return cx, max(q[1] for q in near)
    return cx, min(q[1] for q in near)


def turn(a_deg: float, x: float, y: float) -> Tuple[float, float]:
    r = math.radians(a_deg)
    c, s = math.cos(r), math.sin(r)
    return x * c - y * s, x * s + y * c


def describe() -> str:
    return ("attach (any character, prop or element; one constraint): {\"to\": \"<id>\", \"part\": \"<part>\", "
            "\"point\": \"" + " | ".join(C.ATTACH_POINTS) + "\" (default: "
            + "; ".join(f"{d} for {who}" for who, d in POINT_DEFAULTS) + "), \"at\": [dx, dy] or [dx, dy, z] "
            "(from the point: px, \"NNpx\" or \"NN%\" of the frame, +y down; turns with the target, dx mirrors with "
            "a cutout carrier's facing; z = the rider's depth in its layer), \"follow\": \"position | "
            "position_rotation (default) | position_rotation_scale\", \"from\": t0, \"until\": t1} or a list "
            "(attach / detach events). Attached, its anchor (a character's feet, an element's x, y) sits on the "
            "point and moves (and turns) with it; after until it keeps its world place (from / until: seconds or "
            "{\"beat\": n} / {\"marker\": \"label\"}). Cutout beats: "
            "to {\"id\": \"<character>\", \"part\": \"<part>\"} aims any motion at a moving part; attach true "
            "connects at the beat's end, detach true lets go at its start (a jump onto / off anything). A character's "
            "attach also takes self (its own part that lands on the point; default its wear / grip part), fit (its "
            "width as a share of the part's width; fit_to measures another part) and behind (drawn under the target); a pack's asset.wear fills "
            "what the attach leaves out, so a hat needs only {\"to\": \"<person>\"}.")
