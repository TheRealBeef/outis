"""The face contract: expressions, blinks, lip sync and look_at on the rig's OWN parts.

A character's face is its rig's face parts (standard names): ``eye_r`` (the near eye, the one visible eye in a
side view; a front view may draw both eyes in it) and ``eye_l``, ``brow_r`` / ``brow_l``, ``mouth`` (a bird's beak
may be its ``jaw``), optional ``pupil_r`` / ``pupil_l`` (children of the eyes), ``lid_*``, ``cheek_*``. Each part
has named alternate drawings (swaps), per view "<name>@<view>" (validated: "<name>_<view>"):

    eyes   open (the plain drawing), closed, half, happy, wide, angry, sad
    brows  neutral (the plain drawing; may be empty), raised, frown, sad
    mouth  neutral (the plain drawing), smile, grin, frown, open, o; visemes a, e, u, mbp, fv, l, wq, etc
           (lipsync.VISEMES; a missing one maps onto the mouth drawings: FACE_VISEME_MOUTH + FACE_FALLBACK)

Expressions are data (``C.FACE_EXPRESSIONS``: a drawing per slot / part + small offsets). ``Track`` turns a
character's expression timeline, blinks, visemes and gaze into per-frame pose props (``swap`` + x / y / rotate /
scale) on those parts; the cutout's part variants then show them. Nothing is drawn on top of the rig. A rig that
lacks drawings uses what it has (``coverage`` / ``note`` say what is missing and what it can do). Pure.
"""
from __future__ import annotations

import math
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C

SLOTS = ("eyes", "brows", "mouth")
SLOT_STD = {"eyes": ("eye_r", "eye_l"), "brows": ("brow_r", "brow_l"), "mouth": ("mouth",)}
PUPIL_STD = ("pupil_r", "pupil_l")
EXTRA_STD = ("lid_r", "lid_l", "cheek_r", "cheek_l")
DRAWINGS = {"eyes": C.FACE_EYE_DRAWINGS, "brows": C.FACE_BROW_DRAWINGS,
            "mouth": C.FACE_MOUTH_DRAWINGS + C.FACE_VISEME_DRAWINGS}
EXPRESSIONS = C.FACE_EXPRESSIONS
BEAT_KEYS = ("expression", "say", "line", "look_at")
FACE_KEYS = ("expression", "expressions", "blink", "look", "look_at", "define", "lipsync", "slots")


class FaceError(ValueError):
    pass


def _key(v: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").strip().lower()).strip("_")


def _views() -> Tuple[str, ...]:
    return tuple(C.ASSET_VIEWS)


# ── which parts, which drawings ───────────────────────────────────────────

def _base_names(part: Dict[str, Any]) -> set:
    return {k.rsplit("_" + v, 1)[0] if k.endswith("_" + v) else k for k in part.get("swaps") or {} for v in
            ("",) + _views()} - {""}


def face_parts(rig: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """{eyes, brows, mouth, pupils: [parts]} by standard name; a ``jaw`` with mouth drawings (a beak) is the mouth
    when there is no ``mouth`` part."""
    out: Dict[str, List[Dict[str, Any]]] = {"eyes": [], "brows": [], "mouth": [], "pupils": []}
    jaw = None
    for p in rig.get("parts") or []:
        s = p.get("std") or p.get("id")
        for slot, stds in SLOT_STD.items():
            if s in stds:
                out[slot].append(p)
        if s in PUPIL_STD:
            out["pupils"].append(p)
        if s == "jaw" and _base_names(p) & set(DRAWINGS["mouth"]):
            jaw = p
    if not out["mouth"] and jaw is not None:
        out["mouth"].append(jaw)
    return out


def names(part: Dict[str, Any], view: str = "") -> Dict[str, str]:
    """Drawing name -> swap key of a part as seen in ``view`` ("" = the drawn view). A part redrawn for that view
    (baked view_swap) only has its "<name>_<view>" drawings there; one the view leaves alone keeps its own."""
    swaps = part.get("swaps") or {}
    views = _views()
    redrawn = bool((part.get("baked") or {}).get("view_swap"))
    out: Dict[str, str] = {}
    if view:
        for k in swaps:
            if k.endswith("_" + view) and len(k) > len(view) + 1:
                out[k[:-len(view) - 1]] = k
    if not (view and redrawn):
        for k in swaps:
            if k in views or any(k.endswith("_" + v) for v in views):
                continue
            out.setdefault(k, k)
    return out


def _empty(drawing: Dict[str, Any]) -> bool:
    return not (drawing.get("shapes") or drawing.get("image") or drawing.get("sprite"))


def resolve(part: Dict[str, Any], slot: str, name: str, view: str = "",
            avail: Optional[Dict[str, str]] = None) -> Tuple[str, str]:
    """(swap key, drawing shown) for drawing ``name`` of a face part: "" = its plain drawing. Falls back along
    FACE_FALLBACK to the plain drawing."""
    avail = names(part, view) if avail is None else avail
    plain = C.FACE_PLAIN[slot]
    chain = [name] + [n for n in C.FACE_FALLBACK.get(slot, {}).get(name, ()) if n != name]
    seen = set()
    while chain:
        n = chain.pop(0)
        if n in seen:
            continue
        seen.add(n)
        if n == plain:
            return "", plain
        if n in avail:
            return avail[n], n
        chain += [m for m in C.FACE_FALLBACK.get(slot, {}).get(n, ()) if m not in seen]
    return "", plain


def have(rig: Dict[str, Any], view: Optional[str] = None) -> Dict[str, set]:
    """{slot: drawings every visible part of the slot has (plain included)} in the rig's view."""
    view = (rig.get("_view") or "") if view is None else view
    out: Dict[str, set] = {}
    for slot, parts in face_parts(rig).items():
        if slot == "pupils":
            continue
        sets = []
        for p in parts:
            if _empty(p.get("drawing") or {}) and not names(p, view):
                continue
            got = set(names(p, view)) & set(DRAWINGS[slot])
            sets.append(got | {C.FACE_PLAIN[slot]})
        out[slot] = set.intersection(*sets) if sets else set()
    return out


def _slots_of(spec: Dict[str, Any]) -> Dict[str, str]:
    return {s: spec[s] for s in SLOTS if spec.get(s)}


def coverage(rig: Dict[str, Any]) -> Dict[str, Any]:
    """What the rig's face can do in its view: {"have", "missing" {slot: [drawings]}, "can" (expressions drawn in
    full), "blink", "lipsync" own|mapped|none, "look" pupils|eyes|none}."""
    got = have(rig)
    fp = face_parts(rig)
    missing = {s: [d for d in DRAWINGS[s] if d not in got.get(s, set())] for s in SLOTS if fp[s]}
    can = []
    for name, ex in EXPRESSIONS.items():
        need = {s: d for s, d in _slots_of(ex).items() if fp[s] and got.get(s)}
        if fp["eyes"] or fp["mouth"]:
            if all(d in got.get(s, set()) for s, d in need.items()):
                can.append(name)
    visemes = [d for d in C.FACE_VISEME_DRAWINGS if d in got.get("mouth", set())]
    return {"have": got, "missing": missing, "can": can,
            "blink": "closed" in got.get("eyes", set()),
            "lipsync": "none" if not fp["mouth"] else "own" if len(visemes) >= 4 else "mapped"
            if {"open"} & got.get("mouth", set()) or {"o"} & got.get("mouth", set()) else "none",
            "look": "pupils" if fp["pupils"] else "eyes" if fp["eyes"] else "none",
            "parts": {s: [p["id"] for p in ps] for s, ps in fp.items() if ps}}


def note(rig: Dict[str, Any], who: str, *, used: Sequence[str] = (), talks: bool = False) -> str:
    """One line on what a character's face lacks for what the call asks (''= nothing missing)."""
    cv = coverage(rig)
    fp = cv["parts"]
    view = rig.get("_view") or (rig.get("asset") or {}).get("drawn") or ""
    where = f"{who} ({rig.get('name') or 'rig'}{', ' + view + ' view' if view else ''})"
    if not fp.get("eyes") and not fp.get("mouth"):
        return (f"{where}: the rig has no face parts (eye_r / mouth drawings), so expressions, blinks and lip sync "
                "do nothing; draw them on the rig (about=face)")
    want = set()
    for n in used:
        ex = EXPRESSIONS.get(_key(n))
        if ex:
            want |= {(s, d) for s, d in _slots_of(ex).items()}
    lack = sorted({(s, d) for s, d in want if fp.get(s) and d not in cv["have"].get(s, set())})
    bits = []
    if lack:
        by: Dict[str, List[str]] = {}
        for s, d in lack:
            by.setdefault(s, []).append(d)
        bits.append("no " + "; no ".join(f"{s} {', '.join(ds)}" for s, ds in by.items()) + " drawing")
    if talks and not fp.get("mouth"):
        bits.append("no mouth part, so say lines move no mouth (captions only)")
    elif talks and cv["lipsync"] == "none":
        bits.append("the mouth has no open / o drawing, so lip sync shows nothing")
    if not bits:
        return ""
    can = ", ".join(cv["can"]) or ("blink only" if cv["blink"] else "none")
    return (f"{where}: {'; '.join(bits)} (uses what it has; can do: {can}"
            f"; draw the rest as \"<name>@<view>\" swaps, about=face)")


# ── expressions ───────────────────────────────────────────────────────────

def clean_expression(raw: Any, path: str = "expression") -> Dict[str, Any]:
    """A defined / saved expression -> contract form {eyes, brows, mouth, <std part>: drawing, offsets, look}.
    Old face-element state names (up, flat, smirk, wink_l ...) map onto the contract drawings."""
    if not isinstance(raw, dict):
        raise FaceError(f"{path}: expected {{\"eyes\": drawing, \"brows\": drawing, \"mouth\": drawing}}")
    out: Dict[str, Any] = {}
    errs = []
    for slot in SLOTS:
        v = raw.get(slot)
        if v in (None, ""):
            continue
        d = _drawing(slot, v)
        if d not in DRAWINGS[slot]:
            errs.append(f"{path}.{slot}: {v!r}; one of {', '.join(DRAWINGS[slot])}")
            continue
        out[slot] = d
        if slot == "eyes" and _key(v) in ("wink_l", "wink_r"):
            out["eye_" + _key(v)[-1]] = "closed"
        if slot == "mouth" and _key(v) == "smirk":
            out.setdefault("offsets", {})["mouth"] = {"rotate": -10, "x": "15%"}
    for std in SLOT_STD["eyes"] + SLOT_STD["brows"]:
        if raw.get(std):
            slot = "eyes" if std.startswith("eye") else "brows"
            d = _drawing(slot, raw[std])
            if d in DRAWINGS[slot]:
                out[std] = d
    offs = raw.get("offsets")
    if isinstance(offs, dict):
        clean = {}
        for k, o in offs.items():
            if _key(k) in SLOTS + SLOT_STD["eyes"] + SLOT_STD["brows"] and isinstance(o, dict):
                got = {}
                for p in ("x", "y", "rotate", "scale"):
                    if o.get(p) in (None, ""):
                        continue
                    if p in ("x", "y"):
                        val = offset_value(o[p])
                        if val is None:
                            errs.append(f"{path}.offsets.{k}.{p}: {OFFSET_HELP}, got {o[p]!r}")
                            continue
                        got[p] = val
                    elif isinstance(o[p], (int, float)) and not isinstance(o[p], bool):
                        got[p] = max(-45.0, min(45.0, float(o[p]))) if p == "rotate" else max(-2.0, min(2.0, float(o[p])))
                    else:
                        errs.append(f"{path}.offsets.{k}.{p}: a number")
                clean[_key(k)] = got
        out["offsets"] = {**out.get("offsets", {}), **clean}
    if raw.get("tongue") not in (None, "", False):
        if raw["tongue"] is True or _key(raw["tongue"]) == "out":
            out["tongue"] = "out"
        elif _key(raw["tongue"]) != "in":
            errs.append(f"{path}.tongue: out or in")
    if raw.get("look") is not None:
        try:
            out["look"] = [max(-1.0, min(1.0, float(raw["look"][0]))), max(-1.0, min(1.0, float(raw["look"][1])))]
        except (TypeError, ValueError, IndexError):
            errs.append(f"{path}.look: [dx, dy] each -1..1")
    if errs:
        raise FaceError("; ".join(errs))
    return out


OFFSET_HELP = ('x, y: rig units (1 = hip height, like every motion / state offset; -2 to 2), "NNpx" = rig px, or '
               '"NN%" of the part\'s own drawn size')


def offset_value(raw: Any) -> Any:
    """An expression offset kept as given when valid (number = rig units, "NNpx", "NN%" of the part's own size),
    None when not; ``offset_px`` turns it into rig units for a part."""
    from src.gallery.visuals import units as U
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return max(-2.0, min(2.0, float(raw)))
    if isinstance(raw, str) and (U.percent(raw) is not None or U._PX.match(raw)):
        return raw.strip()
    return None


def offset_units(raw: Any, part_size: float, unit: float) -> float:
    """An offset (``offset_value``) in rig units for a part ``part_size`` rig px tall, rig ``unit`` px."""
    from src.gallery.visuals import units as U
    if isinstance(raw, (int, float)):
        return float(raw)
    p = U.percent(raw)
    if p is not None:
        return p * part_size / unit
    m = U._PX.match(str(raw))
    return float(m.group(1)) / unit if m else 0.0


def _drawing(slot: str, v: Any) -> str:
    from src.gallery.visuals.lipsync import viseme_name
    k = _key(v)
    if slot == "mouth":
        vis = viseme_name(v)
        if vis and vis != "rest" and k not in DRAWINGS["mouth"]:
            return _key(C.FACE_VISEME_MOUTH.get(vis, vis))
    return C.FACE_STATE_ALIASES.get(slot, {}).get(k, k)


def expression(name: Any, defined: Optional[Dict[str, Dict[str, Any]]] = None, path: str = "expression"
               ) -> Dict[str, Any]:
    key = _key(name)
    if defined and key in defined:
        return defined[key]
    if key in EXPRESSIONS:
        return EXPRESSIONS[key]
    from src.gallery.visuals.words import matches
    known = list(EXPRESSIONS) + [k for k in (defined or {}) if k not in EXPRESSIONS]
    close = matches(key, known, 1, 0.6)
    raise FaceError(f"{path}: unknown expression {name!r}" + (f" (did you mean {close[0]!r}?)" if close else "")
                    + f"; one of {', '.join(known)}, a saved expression, or face.define {{\"{key or 'name'}\": "
                      "{\"eyes\": \"half\", \"brows\": \"raised\", \"mouth\": \"smile\"}}")


# ── timelines ─────────────────────────────────────────────────────────────

def blink_times(duration: float, *, every: Sequence[float], seed: int, start: float = 0.4) -> List[float]:
    rnd = random.Random(int(seed) * 104729 + 17)
    lo, hi = float(every[0]), float(every[1])
    lo, hi = max(0.3, min(lo, hi)), max(0.3, max(lo, hi))
    out, t = [], start + rnd.uniform(0, lo * 0.6)
    while t < duration - 0.1:
        out.append(round(t, 3))
        t += rnd.uniform(lo, hi)
    return out


def place_blinks(blinks: Sequence[float], quiet: Sequence[Tuple[float, float]], turns: Sequence[float],
                 blink_len: float = C.CUTOUT_BLINK_SECONDS, move: float = C.CUTOUT_BLINK_MOVE) -> List[float]:
    """Automatic blinks out of gesture windows ``quiet`` [(t0, t1)]: each one inside a window goes to the nearest
    head-turn start in ``turns`` within ``move`` s that is clear (where cartoons blink), else just after the
    window; never two on top of each other."""
    def clear(t: float) -> bool:
        return all(t + blink_len <= a - 1e-9 or t >= b - 1e-9 for a, b in quiet)
    out: List[float] = []
    for b in blinks:
        if not clear(b):
            near = sorted((abs(tt - b), tt) for tt in turns if abs(tt - b) <= move and clear(tt))
            if near:
                b = near[0][1]
            else:
                ends = sorted(e for a, e in quiet if a - blink_len <= b <= e)
                b = ends[-1] + 0.05 if ends else b
                while not clear(b):
                    b = min((e for a, e in quiet if a - blink_len <= b < e), default=b) + 0.05
        if all(abs(b - o) >= blink_len * 2 for o in out):
            out.append(round(b, 3))
    return sorted(out)


def _at(tl: Sequence[Tuple[float, Any]], t: float, default: Any) -> Any:
    v = default
    for tt, val in tl:
        if tt <= t + 1e-9:
            v = val
        else:
            break
    return v


def _size(part: Dict[str, Any]) -> float:
    from src.gallery.visuals import rigs as R
    pts = [q for pts, _c in R._all_points(part.get("drawing") or {}) for q in pts]
    if not pts:
        return 4.0
    ys = [q[1] for q in pts]
    xs = [q[0] for q in pts]
    return max(2.0, min(max(ys) - min(ys), max(xs) - min(xs)))


class Track:
    """A character's face over time on its own parts. ``state(t, look)`` -> {part id: pose props}."""

    def __init__(self, rig: Dict[str, Any], *, expressions: List[Tuple[float, Dict[str, Any]]],
                 blinks: Sequence[float] = (), blink_len: float = C.CUTOUT_BLINK_SECONDS,
                 visemes: Sequence[Sequence[Any]] = (), slots: Optional[Dict[str, List[Tuple[float, str]]]] = None):
        self.rig = rig
        self.view = rig.get("_view") or ""
        self.unit = float(rig.get("unit") or 1.0)
        self.parts = face_parts(rig)
        self.avail = {p["id"]: names(p, self.view) for ps in self.parts.values() for p in ps}
        self.size = {p["id"]: _size(p) for ps in self.parts.values() for p in ps}
        self.exprs = sorted(expressions, key=lambda k: k[0]) or [(0.0, EXPRESSIONS["neutral"])]
        self.blinks = sorted(float(b) for b in blinks)
        self.blink_len = max(0.04, float(blink_len))
        self.visemes = [(float(k[0]), str(k[1])) for k in sorted(visemes, key=lambda k: float(k[0]))]
        self.slots = slots or {}
        self.shown: Dict[str, set] = {}
        self.half = True
        self.px = 0.0

    def _open_gain(self, part: Dict[str, Any], key: str, shown: str) -> float:
        """Scale that opens an open viseme's mouth drawing to FACE_MOUTH_OPEN_MIN_PX on the stage (``px`` stage px per
        rig px), at most FACE_MOUTH_OPEN_MAX_GAIN; 1 for closed shapes."""
        if shown not in C.FACE_OPEN_MOUTHS:
            return 1.0
        cache = self.__dict__.setdefault("_gain", {})
        if (part["id"], key) not in cache:
            from src.gallery.visuals import rigs as R
            drawing = (part.get("swaps") or {}).get(key) if key else part.get("drawing")
            pts = [q for pts, _c in R._all_points(drawing or {}) for q in pts]
            h = (max(q[1] for q in pts) - min(q[1] for q in pts)) if pts else 0.0
            cache[(part["id"], key)] = (min(C.FACE_MOUTH_OPEN_MAX_GAIN, C.FACE_MOUTH_OPEN_MIN_PX / (h * self.px))
                                        if h > 0 and h * self.px < C.FACE_MOUTH_OPEN_MIN_PX else 1.0)
        return cache[(part["id"], key)]

    def _blink(self, t: float) -> Optional[str]:
        for b in self.blinks:
            if b - 1e-9 <= t < b + self.blink_len:
                u = (t - b) / self.blink_len
                return "half" if (u < 0.3 or u >= 0.7) and self.half else "closed"
            if b > t:
                break
        return None

    def state(self, t: float, look: Optional[Tuple[float, float]] = None) -> Dict[str, Dict[str, Any]]:
        ex = _at(self.exprs, t, self.exprs[0][1])
        want = {s: ex.get(s) or C.FACE_PLAIN[s] for s in SLOTS}
        blink = self._blink(t)
        if blink and want["eyes"] not in C.FACE_NO_BLINK:
            want["eyes"] = blink
        vis = _at(self.visemes, t, "rest")
        if vis != "rest":
            want["mouth"] = C.FACE_VISEME_MOUTH.get(vis, _key(vis))
        for slot, tl in self.slots.items():
            if tl and tl[0][0] <= t + 1e-9:
                want[slot] = _at(tl, t, want[slot])
        offs = ex.get("offsets") or {}
        out: Dict[str, Dict[str, Any]] = {}
        for slot in SLOTS:
            for p in self.parts[slot]:
                std = p.get("std") or p["id"]
                name = want[slot]
                forced = bool(self.slots.get(slot)) and self.slots[slot][0][0] <= t + 1e-9
                if slot != "mouth" and ex.get(std) and not forced:
                    name = ex[std]
                    if slot == "eyes" and blink and name not in C.FACE_NO_BLINK:
                        name = blink
                key, shown = resolve(p, slot, name, self.view, self.avail[p["id"]])
                self.shown.setdefault(p["id"], set()).add(shown)
                props: Dict[str, Any] = {"swap": key}
                if slot == "mouth" and vis != "rest" and self.px > 0:
                    g = self._open_gain(p, key, shown)
                    if g > 1.0:
                        props["scale"] = g
                o = offs.get(std) or offs.get(slot) or {}
                if o:
                    h = self.size[p["id"]]
                    if o.get("x"):
                        props["x"] = offset_units(o["x"], h, self.unit)
                    if o.get("y"):
                        props["y"] = offset_units(o["y"], h, self.unit)
                    if o.get("rotate"):
                        props["rotate"] = float(o["rotate"])
                    if o.get("scale"):
                        props["scale"] = float(o["scale"])
                out[p["id"]] = props
        if ex.get("tongue") == "out" and vis == "rest":
            out["tongue"] = {"swap": "out"}
        gaze = look if look is not None else tuple(ex.get("look") or (0.0, 0.0))
        if gaze and (abs(gaze[0]) > 1e-3 or abs(gaze[1]) > 1e-3):
            movers = self.parts["pupils"] or self.parts["eyes"]
            reach = C.FACE_LOOK_PUPIL_REACH if self.parts["pupils"] else C.FACE_LOOK_EYE_REACH
            eye_h = max([self.size[p["id"]] for p in self.parts["eyes"]] or [4.0])
            for p in movers:
                h = self.size.get(p["id"], eye_h) if self.parts["pupils"] else eye_h
                if not self.parts["pupils"] and len(self.parts["eyes"]) == 1:
                    h = min(h, eye_h)
                pr = out.setdefault(p["id"], {})
                pr["x"] = pr.get("x", 0.0) + max(-1.0, min(1.0, gaze[0])) * reach * min(h, eye_h) / self.unit
                pr["y"] = pr.get("y", 0.0) + max(-1.0, min(1.0, gaze[1])) * reach * min(h, eye_h) / self.unit
        return out


def apply(pose: Dict[str, Dict[str, Any]], face: Dict[str, Dict[str, Any]]) -> None:
    """Merge face props into a frame pose: the face owns its parts' drawings (a clip's blink swap gives way);
    offsets add to the clip's."""
    for pid, props in face.items():
        cur = pose.setdefault(pid, {})
        for k, v in props.items():
            if k == "swap":
                cur["swap"] = v
            elif k == "scale":
                cur["scale"] = cur.get("scale", 1.0) * v
            else:
                cur[k] = cur.get(k, 0.0) + v


def _profile(part: Dict[str, Any]) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """(front corner, back corner) of a mouth drawn from the side: its joint is one end of its line; else None."""
    from src.gallery.visuals import rigs as R
    pts = [q for pp, _c in R._all_points(part.get("drawing") or {}) for q in pp]
    if len(pts) < 2:
        return None
    a, b = min(pts), max(pts)
    jx, w = part["joint"][0], b[0] - a[0]
    if w <= 0 or min(abs(jx - a[0]), abs(jx - b[0])) > 0.15 * w:
        return None
    return (a, b) if abs(jx - a[0]) < abs(jx - b[0]) else (b, a)


def _inside(x: float, y: float, polys: Sequence[Sequence[Tuple[float, float]]]) -> bool:
    from src.gallery.visuals import motion_matrix as MM
    return any(MM._inside(x, y, q) for q in polys)


def _with_lip(drawing: Dict[str, Any], polys: Sequence[Any], fill: str, back: Tuple[float, float], size: float
              ) -> Optional[Dict[str, Any]]:
    """An opening along the mouth's line (``size`` long) that leaves the head, with a lower lip under it (None: it
    stays within the head, or is a ring at its front)."""
    from src.gallery.visuals import rigs as R
    first = (R._all_points({"shapes": (drawing.get("shapes") or [])[:1]}) or [([], False)])[0]
    pts, closed = first
    if not closed or len(pts) < 3 or \
            sum(not _inside(x, y, polys) for x, y in pts) < C.FACE_LIP_OUT_SHARE * len(pts):
        return None
    top, low = min(q[1] for q in pts), max(q[1] for q in pts)
    x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
    t, w = C.FACE_LIP_SHARE * (low - top), x1 - x0
    if t <= 0 or w < 0.6 * size:
        return None
    n, ends = 8, []
    for k in range(n + 1):  # the opening's lower edge, front to back
        x = x0 + w * (0.02 + 0.96 * k / n)
        ys = [p[1] + (x - p[0]) * (q[1] - p[1]) / (q[0] - p[0]) for p, q in zip(pts, list(pts[1:]) + [pts[0]])
              if (p[0] <= x) != (q[0] <= x)]
        if ys:
            ends.append((x, max(ys)))
    if len(ends) < 3:
        return None
    if abs(ends[0][0] - back[0]) < abs(ends[-1][0] - back[0]):
        ends.reverse()
    m = len(ends) - 1
    under = [(x, y + t * (1.0 - 0.6 * k / m)) for k, (x, y) in enumerate(ends)]
    lip = {"shape": "poly", "points": [[_r(x), _r(y)] for x, y in ends + under[::-1]], "fill": fill, "smooth": False}
    return {**drawing, "shapes": [lip] + list(drawing.get("shapes") or [])}


def fit_mouth(rig: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Prepare a side-view rig's open mouth drawings (once per rig, in place). A jaw drawn behind the head: every
    opening becomes the gap between head and jaw, sized per frame by ``drop_jaw``; {"mouth", "jaw", "dir", "keys"}.
    No such jaw: an opening that leaves the head gets a lower lip; None."""
    from src.gallery.visuals import rigs as R
    if "_mouth_fit" in rig:
        return rig["_mouth_fit"]
    rig["_mouth_fit"] = None
    by_id = {p["id"]: p for p in rig.get("parts") or []}
    std = {(p.get("std") or p["id"]): p for p in reversed(rig.get("parts") or [])}
    mouth, head, jaw = std.get("mouth"), std.get("head"), std.get("jaw")
    if mouth is None or head is None or (mouth.get("baked") or {}).get("view_swap"):
        return None
    ends = _profile(mouth)
    if ends is None:
        return None
    front, back = ends
    keys = [k for k in mouth.get("swaps") or {} if k in C.FACE_JAW_OPEN and not _empty(mouth["swaps"][k])]
    s = 1.0 if front[0] > back[0] else -1.0
    if jaw is not None and jaw["z"] < head["z"] and (front[0] - jaw["joint"][0]) * s > 0:
        up = mouth["parent"]
        while up and up not in (jaw["id"], head["id"]):
            up = by_id[up]["parent"]
        side = -1.0 if up == jaw["id"] else 1.0
        x0, y0 = min(jaw["joint"][0] * s, back[0] * s) * s, mouth["joint"][1]
        L = abs(front[0] - x0) * 0.94
        D = L * math.tan(math.radians(C.FACE_JAW_OPEN["open"])) * side
        gap = {"shape": "poly", "points": [[_r(x0), _r(y0)], [_r(x0 + s * L), _r(y0)], [_r(x0 + s * L * 0.97), _r(y0 + D)]],
               "fill": "$line", "stroke": "none", "smooth": False}
        for k in keys:
            mouth["swaps"][k] = {"shapes": [gap]}
        rig["_mouth_fit"] = {"mouth": mouth["id"], "jaw": jaw["id"], "dir": s, "keys": keys, "z": jaw["z"] - 0.5}
        return rig["_mouth_fit"]
    kin = {head["id"]}
    for p in rig["parts"]:
        if p["parent"] in kin:
            kin.add(p["id"])
    shapes = [sh for p in sorted((by_id[i] for i in kin), key=lambda p: p["z"]) if p is not mouth and
              not str(p.get("std") or p["id"]).startswith(("eye", "brow", "pupil", "lid", "ear", "hair"))
              for sh in p["drawing"].get("shapes") or [] if sh.get("fill") not in (None, "none")]
    polys = [(sh, pp) for sh in shapes for pp, closed in R.shape_points(sh) if closed and len(pp) > 2]
    if not polys:
        return None
    mx, my = (front[0] + back[0]) / 2, min(front[1], back[1])
    size = abs(front[0] - back[0])
    fill = next((sh["fill"] for sh, pp in reversed(polys) if sh.get("stroke") != "none"
                 and _inside(mx, my - 0.1 * size, [pp])), polys[0][0]["fill"])
    for k in keys:
        got = _with_lip(mouth["swaps"][k], [pp for _s, pp in polys], fill, back, size)
        if got:
            mouth["swaps"][k] = got
    return None


def _turn_jaw(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]]) -> None:
    """The jaw of a frame's open mouth (``fit_mouth``): turned down by the drawing shown and its height scale (a
    jaw the pose turns itself is kept), the gap drawn behind head and jaw at that angle."""
    fit = fit_mouth(rig)
    m = pose.get(fit["mouth"]) if fit else None
    if not m or m.get("swap") not in fit["keys"]:
        return
    own = float((pose.get(fit["jaw"]) or {}).get("rotate") or 0.0)
    deg = own * fit["dir"]
    if abs(own) < 0.5:
        deg = min(C.FACE_JAW_OPEN_MAX, C.FACE_JAW_OPEN[m["swap"]] * abs(float(m.get("scale", 1.0))
                                                                         * float(m.get("scale_y", 1.0))))
        pose.setdefault(fit["jaw"], {})["rotate"] = deg * fit["dir"]
    for k in ("scale", "scale_x"):
        m.pop(k, None)
    m["scale_y"] = math.tan(math.radians(max(0.0, min(60.0, deg)))) / math.tan(math.radians(C.FACE_JAW_OPEN["open"]))
    m["z"] = fit["z"]


# ── tongue ────────────────────────────────────────────────────────────────

def _head_shapes(rig: Dict[str, Any], mouth: Dict[str, Any]) -> List[Tuple[Any, List[Tuple[float, float]]]]:
    """(fill, outline) of the closed shapes round the mouth (what it is drawn on and its siblings), back to front."""
    from src.gallery.visuals import rigs as R
    near = [p for p in rig["parts"] if p is not mouth and mouth["parent"] in (p["id"], p["parent"])
            and not str(p.get("std") or p["id"]).startswith(("eye", "brow", "pupil", "lid", "ear", "hair"))]
    return [(sh.get("fill"), pp) for p in sorted(near, key=lambda p: p["z"]) for sh in p["drawing"].get("shapes") or []
            if sh.get("fill") not in (None, "none") for pp, closed in R.shape_points(sh) if closed and len(pp) > 2]


def _tongue_colour(rig: Dict[str, Any], under: Any) -> str:
    """The pack's own tongue slot, else its first pink (inner ear, muzzle, nose), else the default; darkened until
    it stands off what it lies on."""
    import colorsys
    from src.gallery.visuals import rig_render as RR
    cols = rig.get("colours") or {}
    pinks = []
    for slot, c in cols.items():
        if RR._hex(c):
            h, light, sat = colorsys.rgb_to_hls(*[x / 255.0 for x in RR.hex_rgb(c)])
            if (h > C.FACE_TONGUE_HUE[0] or h < C.FACE_TONGUE_HUE[1]) and sat > 0.4 and 0.6 < light < 0.83 \
                    and not slot.startswith(C.FACE_TONGUE_NOT_SLOTS):
                pinks.append(c)
    got = cols.get("tongue") if RR._hex(cols.get("tongue")) else (pinks + [C.FACE_TONGUE_COLOUR])[0]
    ground = RR.resolve(rig, under)
    for _ in range(8):
        if not RR._hex(ground) or math.dist(RR._lab(RR.hex_rgb(got)), RR._lab(RR.hex_rgb(ground))) >= C.FACE_TONGUE_DE:
            break
        got = RR.mix(got, C.FACE_TONGUE_DEEP, 0.15)
    return got


def _outline_box(drawing: Dict[str, Any], opening: bool = False) -> Optional[Tuple[float, float, float, float]]:
    """Bounds of a drawing, or of its first closed shape (the opening of an open mouth)."""
    from src.gallery.visuals import rigs as R
    rows = R._all_points(drawing)
    if opening:
        rows = [r for r in rows if r[1]][:1]
    pts = [q for pp, _c in rows for q in pp]
    if not pts:
        return None
    return min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)


def with_tongue(rig: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of the rig with a ``tongue`` part made from its own mouth (as seen in the rig's view): nothing at rest,
    drawing "out" = out of the mouth. It hangs down from its root at the lips (seen from the side: forward and
    down); ``rotate`` points it, ``scale_y`` is how far it is out. Plus the states tongue_out / tongue_in. A rig
    that draws its own (a tongue part, a head drawing "tongue"), or has no mouth of that sort, keeps its own."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    parts = rig.get("parts") or []
    if rig.get("kind") not in C.FACE_TONGUE_KINDS or any(p["id"] == "tongue" for p in parts):
        return rig
    std = {(p.get("std") or p["id"]): p for p in reversed(parts)}
    mouth, head = std.get("mouth"), std.get("head")
    if mouth is None or head is None or not mouth.get("parent") or AS.plan_of(rig) in C.FACE_TONGUE_NOT_PLANS:
        return rig
    part = {"id": "tongue", "parent": mouth["parent"], "joint": tuple(mouth["joint"]), "z": mouth["z"] + 0.5, "lag": 0.0,
            "std": "", "rest": 0.0, "drawing": {"shapes": []}, "swaps": {"out": {"shapes": []}}, "length": 1.0}
    own = "tongue" if "tongue" in (head.get("swaps") or {}) else ""
    fit: Dict[str, Any] = {"mouth": mouth["id"], "head": head["id"], "own": own}
    if not own:
        box, hb = _outline_box(mouth["drawing"]), _outline_box(head["drawing"])
        if box is None or hb is None:
            return rig
        size, wide = min(hb[2] - hb[0], hb[3] - hb[1]), max(box[2] - box[0], 1.0)
        cx, off = (box[0] + box[2]) / 2, (box[0] + box[2]) / 2 - (hb[0] + hb[2]) / 2
        view = rig.get("_view") or (rig.get("asset") or {}).get("drawn") or ""
        front = view == "front" if view in ("front", "side") else \
            abs(off) < C.FACE_TONGUE_FRONT_SHARE * (hb[2] - hb[0])
        side = 0.0 if front else 1.0 if view == "side" else math.copysign(1.0, off)
        least, most = min(C.FACE_TONGUE_WIDTH[1] * size, 0.8 * wide), C.FACE_TONGUE_WIDTH[2] * size
        w = max(least, min(most, C.FACE_TONGUE_WIDTH[0] * wide))
        long = C.FACE_TONGUE_LENGTH[0] * size
        shapes = _head_shapes(rig, mouth)
        if side:
            root = cx + side * wide * (0.5 - C.FACE_TONGUE_ROOT)
            tip = max((side * q[0] for _f, pp in shapes for q in pp), default=side * root)
            long = max(long, min(C.FACE_TONGUE_LENGTH[1] * size, tip - side * root + C.FACE_TONGUE_PAST * size))
            part["rest"] = -side * C.FACE_TONGUE_LEAN
        long = min(long, C.FACE_TONGUE_LENGTH[2 if side else 3] * w)
        sw = mouth.get("swaps") or {}
        gap = _outline_box(sw.get(f"open_{view}") or sw.get("open") or {}, opening=True)
        if gap:
            long = max(long, (1.0 - C.FACE_TONGUE_DEPTH) * (gap[3] - gap[1]) + C.FACE_TONGUE_OVER * w)
        low = box[3] + 0.2 * w
        under = next((f for f, pp in reversed(shapes) if _inside(cx, low, [pp])), None)
        fill = _tongue_colour(rig, under)
        lw = max([sh.get("width") or 0.0 for sh in mouth["drawing"].get("shapes") or []] + [0.02 * size])
        lw = min(lw * C.FACE_TONGUE_EDGE, 0.2 * w)
        ink = "$line" if "line" in (rig.get("colours") or {}) else (rig.get("line") or {}).get("colour") or C.FACE_TONGUE_DEEP
        jx, jy = part["joint"]

        def body(grow: float) -> List[List[float]]:
            h = w / 2 + grow
            rows = [(-0.7 * h, -grow), (-0.92 * h, 0.3 * long), (-h, 0.62 * long), (-0.8 * h, 0.88 * long + grow * 0.6),
                    (0.0, long + grow), (0.8 * h, 0.88 * long + grow * 0.6), (h, 0.62 * long), (0.92 * h, 0.3 * long),
                    (0.7 * h, -grow)]
            return [[_r(jx + x), _r(jy + y)] for x, y in rows]
        from src.gallery.visuals import rig_render as RR
        part["swaps"]["out"]["shapes"] = [
            {"shape": "poly", "points": body(lw), "fill": ink, "stroke": "none", "smooth": True},
            {"shape": "poly", "points": body(0.0), "fill": fill, "stroke": "none", "smooth": True},
            {"shape": "line", "points": [[_r(jx), _r(jy + 0.12 * long)], [_r(jx), _r(jy + 0.6 * long)]],
             "stroke": RR.mix(fill, C.FACE_TONGUE_DEEP, 0.4), "width": _r(max(0.12 * w, 0.5 * lw)), "smooth": False}]
        fit.update(side=side, w=w)
    out = {**rig, "parts": list(parts) + [part], "_tongue": fit}
    states = dict(rig.get("states") or {})
    if states and not {"tongue_in", "tongue_out"} & set(states):
        out["states"] = {**states, **_TONGUE_STATES}
    elif not states:
        out["states"] = dict(_TONGUE_STATES)
    return out


_TONGUE_STATES = {"tongue_in": {"tongue": {"swap": "plain"}, "mouth": {"swap": "plain"}},
                  "tongue_out": {"tongue": {"swap": "out"}, "mouth": {"swap": "open"}}}


def _place_tongue(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]]) -> None:
    """The root of a tongue that is out sits in the mouth drawing shown (inside the opening, on the line of a shut
    mouth) and moves with it."""
    fit = rig.get("_tongue")
    pr = pose.get("tongue") if fit else None
    if not pr or pr.get("swap") != "out":
        return
    if fit["own"]:
        pose.setdefault(fit["head"], {})["swap"] = fit["own"]
        return
    from src.gallery.visuals import rigs as R
    by_id = {p["id"]: p for p in rig["parts"]}
    mouth, part, m = by_id[fit["mouth"]], by_id["tongue"], pose.get(fit["mouth"]) or {}
    view, key = rig.get("_view") or "", str(m.get("swap") or "")
    key = f"{key}_{view}" if view and f"{key}_{view}" in mouth["swaps"] else key
    cache = fit.setdefault("roots", {})
    if key not in cache:
        drawing = mouth["swaps"].get(key) or mouth["drawing"]
        box = _outline_box(drawing, opening=True)
        gap = box is not None
        box = box or _outline_box(drawing) or _outline_box(mouth["drawing"])
        x = (box[0] + box[2]) / 2 + fit["side"] * (box[2] - box[0]) * (0.5 - C.FACE_TONGUE_ROOT)
        y = box[1] + (box[3] - box[1]) * (C.FACE_TONGUE_DEPTH if gap else 0.5)
        cache[key] = (x, y)
    x, y = cache[key]
    jx, jy = mouth["joint"]
    x, y = jx + (x - jx) * float(m.get("scale_x", 1.0)), jy + (y - jy) * float(m.get("scale_y", 1.0))
    T = R.about(jx, jy, float(m.get("scale", 1.0)), mouth["rest"] + float(m.get("rotate", 0.0)),
                float(m.get("x", 0.0)) * rig["unit"], float(m.get("y", 0.0)) * rig["unit"])
    x, y = R.apply(T, x, y)
    pr["x"] = float(pr.get("x", 0.0)) + (x - part["joint"][0]) / rig["unit"]
    pr["y"] = float(pr.get("y", 0.0)) + (y - part["joint"][1]) / rig["unit"]
    jaw = rig.get("_mouth_fit")
    if jaw and "z" in m:
        pr["z"] = (by_id[jaw["jaw"]]["z"] + by_id[fit["head"]]["z"]) / 2


def ease_tongue(rig: Dict[str, Any], frames: Sequence[Dict[str, Any]], times: Sequence[float]) -> None:
    """A tongue slides out and back in (FACE_TONGUE_SLIDE_SECONDS); one that is out at the start or the end of the
    scene stays out."""
    fit = rig.get("_tongue")
    if not fit or fit["own"]:
        return
    n, i, slide = len(frames), 0, C.FACE_TONGUE_SLIDE_SECONDS

    def is_out(k: int) -> bool:
        return (frames[k]["pose"].get("tongue") or {}).get("swap") == "out"
    while i < n:
        if not is_out(i):
            i += 1
            continue
        j = i
        while j + 1 < n and is_out(j + 1):
            j += 1
        for k in range(i, j + 1):
            a = 1.0 if i == 0 else (times[k] - times[i - 1]) / slide
            b = 1.0 if j == n - 1 else (times[j + 1] - times[k]) / slide
            u = max(0.0, min(1.0, a, b))
            if u < 1.0:
                pr = frames[k]["pose"]["tongue"]
                pr["scale_y"] = float(pr.get("scale_y", 1.0)) * max(C.FACE_TONGUE_LEAST, u * (2.0 - u))
        i = j + 1



def drop_jaw(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]]) -> None:
    """The frame's mouth set on the head: the jaw of an open one, the root of a tongue that is out."""
    _turn_jaw(rig, pose)
    _place_tongue(rig, pose)


def gaze(dx: float, dy: float, head_h: float) -> Tuple[float, float]:
    """Stage offset to a target (rig x already toward the face's front) -> look (-1..1): full reach past
    FACE_LOOK_NEAR head heights, less when nearer."""
    d = math.hypot(dx, dy)
    if d < 1e-6:
        return 0.0, 0.0
    k = min(1.0, d / max(1.0, head_h * C.FACE_LOOK_NEAR))
    return round(dx / d * k, 3), round(dy / d * k, 3)


# ── self-check (asset contract) ───────────────────────────────────────────

def contract_issues(rig: Dict[str, Any]) -> List[str]:
    """A character / creature asset's face against the contract, in every required view: the face parts exist and
    each visible one has the template's minimum drawings (FACE_MINIMUM)."""
    from src.gallery.visuals import assets as AS
    tpl = AS.template_of(rig)
    need = C.FACE_MINIMUM.get(tpl, C.FACE_MINIMUM["default"])
    fp = face_parts(rig)
    out = []
    if not fp["eyes"]:
        out.append("face: no eye part (std eye_r: the visible eye; drawings open, closed, half, happy, wide, angry, "
                   "sad per view)")
    if not fp["mouth"]:
        out.append("face: no mouth part (std mouth, or a beak as jaw; drawings neutral, smile, grin, frown, open, o "
                   "+ visemes or the mapping, per view)")
    if out:
        return out
    drawn, views = AS.required_views(rig)
    from src.gallery.visuals import rigs as R
    b = R.bounds(rig)
    size = max(b[2] - b[0], b[3] - b[1], 1.0)
    for view in views:
        if view == drawn:
            r = rig
        else:
            if view not in (rig.get("views") or {}):
                continue
            r, _e, _n = AS.prepare(rig, {"view": view}, "face")
        got = have(r, "" if view == drawn else view)
        out += mouth_size_issues(r, view, "" if view == drawn else view, size=size)
        for slot in ("eyes", "mouth"):
            lack = [d for d in need.get(slot, ()) if d not in got.get(slot, set())]
            if lack:
                sfx = "" if view == drawn else f"@{view}"
                out.append(f"face ({view}): {slot} lacks {', '.join(lack)} (draw "
                           + ", ".join(f'"{d}{sfx}"' for d in lack) + " on "
                           + "/".join(p["id"] for p in face_parts(r)[slot]) + ")")
    return out


def mouth_min(rig: Dict[str, Any]) -> Dict[str, float]:
    """The style sheet's ``proportions.mouth_min`` for the rig's asset style (FACE_MOUTH_MIN_DEFAULT when the style
    has none or the rig is not a pack asset)."""
    style = ((rig.get("asset") or {}).get("style") or "")
    got: Dict[str, Any] = {}
    if style:
        from src.gallery.visuals import asset_styles as ST
        sheet = ST.load(style) or {}
        got = (sheet.get("proportions") or {}).get("mouth_min") or {}
    out = dict(C.FACE_MOUTH_MIN_DEFAULT)
    out.update({k: float(v) for k, v in got.items() if isinstance(v, (int, float)) and not isinstance(v, bool)})
    return out


def mouth_size_issues(rig: Dict[str, Any], label: str, view: str = "", *, size: float = 0.0) -> List[str]:
    """The smile drawing reads at sheet size: wide enough (a share of the asset's size; a person's of the head
    height), a line thick enough and dark enough (lightness at most ink_lightness), in the view the rig is
    prepared in (``view`` "" = the drawn view)."""
    import colorsys
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    mins = mouth_min(rig)
    person = AS.template_of(rig) == "biped"
    head = next((p for p in rig.get("parts") or [] if (p.get("std") or p.get("id")) == "head"), None)
    if not size:
        b = R.bounds(rig)
        size = max(b[2] - b[0], b[3] - b[1], 1.0)
    base, what = size, "the asset size"
    if person and head is not None:
        pts = [q for pp, _c in R._all_points(head.get("drawing") or {}) for q in pp]
        if pts:
            base, what = max(1.0, max(q[1] for q in pts) - min(q[1] for q in pts)), "the head height"
    k_w, k_l = ("width_head", "line_head") if what == "the head height" else ("width", "line")
    out: List[str] = []
    for p in face_parts(rig)["mouth"]:
        if (p.get("std") or p.get("id")) == "jaw":
            continue
        key = names(p, view).get("smile")
        d = (p.get("swaps") or {}).get(key) if key else None
        if not d or _empty(d):
            continue
        pts = [q for pp, _c in R._all_points(d) for q in pp]
        if not pts:
            continue
        w = (max(q[0] for q in pts) - min(q[0] for q in pts)) / base
        if w < mins[k_w] - 1e-6:
            out.append(f"face ({label}): mouth smile {w:.3f} of {what} < {mins[k_w]:g} (style mouth_min.{k_w}): "
                       "draw the mouth drawings wider so they read at sheet size")
        lines = [sh for sh in d.get("shapes") or [] if sh.get("shape") == "line"]
        if lines:
            lw = max(float(sh.get("width") or 0) for sh in lines) / base
            if lw < mins[k_l] - 1e-6:
                out.append(f"face ({label}): mouth line {lw:.4f} of {what} < {mins[k_l]:g} (style mouth_min.{k_l}): "
                           "draw the mouth lines thicker")
            for el in R.drawing_elements(rig, {"shapes": lines}):
                col = el.get("stroke")
                if isinstance(col, str) and re.match(r"^#[0-9a-fA-F]{6}$", col):
                    lt = colorsys.rgb_to_hls(*[int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)])[1]
                    if lt > mins["ink_lightness"] + 1e-6:
                        out.append(f"face ({label}): mouth ink {col} too light (lightness {lt:.2f} > "
                                   f"{mins['ink_lightness']:g}): draw the mouth lines in the dark ink ($line / $eye)")
                        break
    return out


def sheet_expressions(rig: Dict[str, Any]) -> List[str]:
    return [e for e in C.FACE_SHEET_EXPRESSIONS if e in EXPRESSIONS]


def describe() -> str:
    eyes, brows, mouth = (", ".join(DRAWINGS[s]) for s in SLOTS)
    return "\n".join([
        "faces (cutout characters): the rig's OWN face parts change drawings; nothing is drawn over the rig.",
        "  L1: characters[].face true | an expression name (" + "|".join(EXPRESSIONS) + "); beats: expression, say "
        "\"text\" (the mouth part lip-syncs), line \"<edit_video narration clip id>\", look_at \"<character id>\" "
        "(pupils, else the eyes, move toward it). Characters blink by themselves.",
        "  L2: face {expression, blink: false | {every: [min, max] s, seed}, look: [dx, dy] -1..1}.",
        "  L3: face {expressions: [[t, name], ...], look: [[t, dx, dy], ...], slots: {eyes|brows|mouth: [[t, "
        "drawing]]}, lipsync: {visemes: [[t, viseme]]} | {text, start}}.",
        "  L4: face.define {name: {eyes, brows, mouth, tongue: out, eye_l / brow_l ..., offsets: {mouth: {x, y, rotate, scale}}, "
        "look}} (or save_expression); offsets " + OFFSET_HELP + "; rotate degrees + clockwise, scale a multiplier; "
        "draw the parts on your rig (below).",
        "  contract (rig parts, std names): eye_r (near / only visible eye; a front view may draw both eyes in it), "
        "eye_l, brow_r / brow_l (plain may be empty), mouth (a beak: jaw), optional pupil_r / pupil_l (children of "
        "the eyes: look moves them), lid_*, cheek_*.",
        f"  drawings (swaps; per view \"<name>@<view>\"): eyes {eyes}; brows {brows}; mouth {mouth} (plain = open / "
        "neutral / neutral). Missing visemes map onto the mouth drawings (A->open, E->grin, O/U/WQ->o, MBP/FV->"
        "neutral); a missing drawing falls back (the result notes what is missing and what the rig can do).",
        "  asset packs: characters and creatures carry the contract in every required view (check sheet Face row).",
        "  The type: \"face\" scene element is a separate drawn face for scenes without a rig; never put it on a "
        "character.",
    ])


def _r(v: float) -> float:
    return round(float(v), 2)


def _poly_of(sh: Dict[str, Any]) -> Optional[List[Tuple[float, float]]]:
    from src.gallery.visuals import rigs as R
    if sh.get("shape") == "line":
        return None
    try:
        got = R.shape_points(_full(sh))
    except (KeyError, TypeError, ValueError):
        return None
    return [tuple(q) for q in got[0][0]] if got and got[0][1] else None


def _full(sh: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(sh)
    out.setdefault("rotate", 0.0)
    return out


def _clip(pts: List[Tuple[float, float]], keep) -> List[Tuple[float, float]]:
    """Sutherland-Hodgman against one half-plane: keep(x, y) -> signed distance (>= 0 kept)."""
    out: List[Tuple[float, float]] = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        da, db = keep(*a), keep(*b)
        if da >= 0:
            out.append(a)
        if (da >= 0) != (db >= 0):
            u = da / (da - db)
            out.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    return out


def _bbox(shapes: Sequence[Dict[str, Any]]) -> Tuple[float, float, float, float]:
    from src.gallery.visuals import rigs as R
    pts = [q for sh in shapes for pp, _c in R.shape_points(_full(sh)) for q in pp]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return min(xs), min(ys), max(xs), max(ys)


def eye_clusters(shapes: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group an open-eye drawing's shapes into eyes (a front drawing holds two): [{cx, cy, rx, ry, shapes}],
    left to right. A shape joins the eye whose box holds its centre."""
    from src.gallery.visuals import rigs as R
    items = []
    for sh in shapes:
        pts = [q for pp, _c in R.shape_points(_full(sh)) for q in pp]
        if not pts:
            continue
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        items.append(((max(xs) - min(xs)) * (max(ys) - min(ys)), sh, (min(xs), min(ys), max(xs), max(ys))))
    groups: List[Dict[str, Any]] = []
    for _a, sh, (x0, y0, x1, y1) in sorted(items, key=lambda k: -k[0]):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for g in groups:
            gx0, gy0, gx1, gy1 = g["box"]
            if gx0 - 0.5 <= cx <= gx1 + 0.5 and gy0 - 0.5 <= cy <= gy1 + 0.5:
                g["shapes"].append(sh)
                break
        else:
            groups.append({"box": (x0, y0, x1, y1), "shapes": [sh]})
    out = []
    for g in groups:
        x0, y0, x1, y1 = g["box"]
        out.append({"cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2, "rx": max(0.5, (x1 - x0) / 2),
                    "ry": max(0.5, (y1 - y0) / 2), "shapes": [s for s in shapes if any(s is q for q in g["shapes"])]})
    return sorted(out, key=lambda e: e["cx"])


def _ink_of(shapes: Sequence[Dict[str, Any]], default: str) -> str:
    for sh in shapes:
        f = sh.get("fill")
        if isinstance(f, str) and f not in ("none", "#ffffff", "#fff"):
            return f
    return default


def _cut(e: Dict[str, Any], keep, ink: str, lw: float, chord: Sequence[Tuple[float, float]]
         ) -> List[Dict[str, Any]]:
    """An eye with part of it under a lid: each shape clipped, then the lid line along the cut."""
    out = []
    for sh in e["shapes"]:
        pts = _poly_of(sh)
        if pts is None:
            continue
        got = _clip(pts, keep)
        if len(got) >= 3:
            out.append({"shape": "poly", "points": [[_r(x), _r(y)] for x, y in got], "fill": sh.get("fill"),
                        "stroke": "none", "smooth": False})
    out.append({"shape": "line", "points": [[_r(x), _r(y)] for x, y in chord], "stroke": ink, "width": _r(lw),
                "smooth": len(chord) > 2})
    return out


def _scaled(sh: Dict[str, Any], cx: float, cy: float, k: float) -> Dict[str, Any]:
    out = dict(sh)
    if sh.get("shape") in ("ellipse", "circle"):
        out["cx"], out["cy"] = _r(cx + (sh["cx"] - cx) * k), _r(cy + (sh["cy"] - cy) * k)
        for key in ("rx", "ry", "r"):
            if key in sh:
                out[key] = _r(sh[key] * k)
    elif isinstance(sh.get("points"), list):
        out["points"] = [[_r(cx + (x - cx) * k), _r(cy + (y - cy) * k)] for x, y in sh["points"]]
    return out


def eye_drawings(open_shapes: Sequence[Dict[str, Any]], *, ink: str = "", width: float = 0.0,
                 inner: Optional[Sequence[int]] = None, closed: Optional[List[Dict[str, Any]]] = None
                 ) -> Dict[str, List[Dict[str, Any]]]:
    """closed / half / happy / wide / angry / sad drawings from a part's own open-eye drawing (its look kept:
    the same shapes clipped by a lid or scaled). ``inner``: per eye (left to right) the side of the inner corner
    (+1 = +x; side view: toward the snout); default: toward the eyes' middle, +1 for one eye. ``closed``: the
    rig's own closed drawing (kept)."""
    eyes = eye_clusters(open_shapes)
    if not eyes:
        return {}
    ink = ink or _ink_of(open_shapes, "$line")
    ry0 = max(e["ry"] for e in eyes)
    lw = width or max(1.0, ry0 * 0.42)
    mid = sum(e["cx"] for e in eyes) / len(eyes)
    if inner is None:
        inner = [1 if len(eyes) == 1 else (1 if mid > e["cx"] else -1) for e in eyes]
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in ("closed", "half", "happy", "wide", "angry", "sad")}
    for e, d in zip(eyes, inner):
        cx, cy, rx, ry = e["cx"], e["cy"], e["rx"], e["ry"]
        w = rx * 1.15
        out["closed"].append({"shape": "line", "points": [[_r(cx - w), _r(cy)], [_r(cx), _r(cy + ry * 0.45)],
                                                          [_r(cx + w), _r(cy)]], "stroke": ink, "width": _r(lw),
                              "smooth": True})
        out["happy"].append({"shape": "line", "points": [[_r(cx - w), _r(cy + ry * 0.25)], [_r(cx), _r(cy - ry * 0.5)],
                                                         [_r(cx + w), _r(cy + ry * 0.25)]], "stroke": ink,
                             "width": _r(lw), "smooth": True})
        def lid(x, cx=cx, cy=cy, rx=rx, ry=ry):
            u = max(-1.0, min(1.0, (x - cx) / max(1e-6, rx)))
            return cy - ry * C.FACE_HALF_LID[0] + ry * C.FACE_HALF_LID[1] * u * u
        out["half"] += _cut(e, lambda x, y, lid=lid: y - lid(x), ink, lw * 0.8,
                            [(cx + w * k / 6, lid(cx + w * k / 6)) for k in range(-6, 7)])
        for name, s in (("angry", d), ("sad", -d)):
            y_hi, y_lo = cy - ry * 1.05, cy - ry * 0.05
            slope = (y_lo - y_hi) / (2 * rx) * s

            def keep(x, y, cx=cx, slope=slope, base=(y_hi + y_lo) / 2):
                return y - (base + (x - cx) * slope)
            base = (y_hi + y_lo) / 2
            out[name] += _cut(e, keep, ink, lw * 0.8, ((cx - w, base - w * slope), (cx + w, base + w * slope)))
        out["wide"] += [_scaled(sh, cx, cy, 1.25) for sh in e["shapes"]]
    if closed:
        out["closed"] = closed
    return out


def brow_drawings(open_shapes: Sequence[Dict[str, Any]], *, ink: str, width: float = 0.0,
                  inner: Optional[Sequence[int]] = None, lift: float = 1.0) -> Dict[str, List[Dict[str, Any]]]:
    """raised / frown / sad brows over each eye of an open-eye drawing (neutral = none: the plain brow drawing is
    empty, so the rest look stays as drawn). ``lift`` x the eye height above the eye."""
    eyes = eye_clusters(open_shapes)
    if not eyes:
        return {}
    ry0 = max(e["ry"] for e in eyes)
    lw = width or max(1.0, ry0 * 0.5)
    mid = sum(e["cx"] for e in eyes) / len(eyes)
    if inner is None:
        inner = [1 if len(eyes) == 1 else (1 if mid > e["cx"] else -1) for e in eyes]
    out: Dict[str, List[Dict[str, Any]]] = {"raised": [], "frown": [], "sad": []}
    for e, d in zip(eyes, inner):
        cx, rx, ry = e["cx"], e["rx"], e["ry"]
        by = e["cy"] - ry * (1.0 + 0.9 * lift)
        w = rx * 1.3
        xin, xout = cx + d * w, cx - d * w
        for name, (yin, ymid, yout) in (("raised", (by - ry * 0.35, by - ry * 0.85, by - ry * 0.3)),
                                        ("frown", (by + ry * 0.55, by + ry * 0.05, by - ry * 0.35)),
                                        ("sad", (by - ry * 0.5, by - ry * 0.25, by + ry * 0.35))):
            out[name].append({"shape": "line", "points": [[_r(xout), _r(yout)], [_r(cx), _r(ymid)], [_r(xin), _r(yin)]],
                              "stroke": ink, "width": _r(lw), "smooth": True})
    return out


def mouth_drawings(cx: float, cy: float, hw: float, *, ink: str, width: float, inside: str = "$line",
                   profile: int = 0, tongue: str = "", round_max: float = 0.0) -> Dict[str, List[Dict[str, Any]]]:
    """smile / grin / frown / open / o + visemes e, u, mbp around a mouth at (cx, cy), half-width ``hw``.
    ``profile`` 0: seen from the front (curves about the centre); +1 / -1: a side-view mouth whose front
    corner is (cx, cy), running back to -profile (an animal's muzzle line). ``round_max``: the profile o / u
    ring's largest half-height (a long snout's mouth line is long: its o sat past the snout tip)."""
    lw = width

    def line(pts, k=1.0):
        return {"shape": "line", "points": [[_r(x), _r(y)] for x, y in pts], "stroke": ink, "width": _r(lw * k),
                "smooth": True}

    def fill(pts, col=inside, smooth=True):
        return {"shape": "poly", "points": [[_r(x), _r(y)] for x, y in pts], "fill": col, "stroke": "none",
                "smooth": smooth}

    def ell(x, y, rx, ry, col=inside):
        return {"shape": "ellipse", "cx": _r(x), "cy": _r(y), "rx": _r(max(0.4, rx)), "ry": _r(max(0.4, ry)),
                "rotate": 0, "fill": col, "stroke": "none"}
    if not profile:
        out = {
            "neutral": [line([(cx - hw * 0.8, cy), (cx, cy + hw * 0.08), (cx + hw * 0.8, cy)])],
            "smile": [line([(cx - hw, cy - hw * 0.28), (cx, cy + hw * 0.42), (cx + hw, cy - hw * 0.28)])],
            "frown": [line([(cx - hw * 0.85, cy + hw * 0.3), (cx, cy - hw * 0.25), (cx + hw * 0.85, cy + hw * 0.3)])],
            "grin": [fill([(cx - hw * 1.05, cy - hw * 0.25), (cx, cy - hw * 0.12), (cx + hw * 1.05, cy - hw * 0.25),
                           (cx + hw * 0.6, cy + hw * 0.45), (cx, cy + hw * 0.7), (cx - hw * 0.6, cy + hw * 0.45)])],
            "open": [ell(cx, cy + hw * 0.15, hw * 0.62, hw * 0.55)],
            "o": [ell(cx, cy + hw * 0.1, hw * 0.36, hw * 0.46)],
            "e": [ell(cx, cy + hw * 0.05, hw * 0.85, hw * 0.28)],
            "u": [ell(cx, cy + hw * 0.08, hw * 0.24, hw * 0.3)],
            "mbp": [line([(cx - hw * 0.7, cy + hw * 0.05), (cx + hw * 0.7, cy + hw * 0.05)], 1.35)],
        }
        if tongue:
            out["open"].append(ell(cx, cy + hw * 0.42, hw * 0.34, hw * 0.18, tongue))
            out["grin"].append(ell(cx, cy + hw * 0.42, hw * 0.3, hw * 0.14, tongue))
        return out
    s = profile
    back = -s

    def P(dx, dy):
        return (cx + back * dx * hw * 2, cy + dy * hw * 2)

    def ring(kx, ky):
        """o / u: a ring just behind the front corner, at most ``round_max`` high (half)."""
        rx, ry = hw * kx, hw * ky
        if round_max and ry > round_max:
            rx, ry = rx * round_max / ry, round_max
        return ell(cx + back * rx * 1.05, cy + ry * 0.5, rx, ry)
    out = {
        "neutral": [line([P(0, 0), P(0.5, 0.06), P(1, 0.04)])],
        "smile": [line([P(0, 0), P(0.55, 0.12), P(1, -0.16)])],
        "frown": [line([P(0, 0.02), P(0.5, -0.05), P(1, 0.18)])],
        "grin": [fill([P(-0.02, -0.03), P(1, -0.16), P(0.75, 0.24), P(0.2, 0.26)])],
        "open": [fill([P(-0.02, -0.04), P(1, 0.0), P(0.45, 0.5), P(0.05, 0.36)])],
        "o": [ring(0.42, 0.5)],
        "e": [fill([P(-0.02, -0.03), P(0.9, 0.0), P(0.4, 0.2), P(0.05, 0.16)])],
        "u": [ring(0.28, 0.32)],
        "mbp": [line([P(0, 0.02), P(0.9, 0.04)], 1.35)],
    }
    if tongue:
        out["open"].append(ell(*P(0.35, 0.3), hw * 0.3, hw * 0.14, tongue))
    return out


def beak_drawings(shapes: Sequence[Dict[str, Any]], hinge: Tuple[float, float], *, profile: int = 1
                  ) -> Dict[str, List[Dict[str, Any]]]:
    """Open / o / e drawings of a beak (a bird's mouth): the lower half of each beak shape turned down about the
    hinge (the beak's base); smile: a little open with both halves turned up (the tip lifts, the gape reads
    as a grin)."""
    hx, hy = hinge
    out: Dict[str, List[Dict[str, Any]]] = {}
    for name, deg, lift in (("open", 24.0, 0.0), ("o", 14.0, 0.0), ("e", 8.0, 0.0),
                          ("smile", C.FACE_BEAK_SMILE[0], C.FACE_BEAK_SMILE[1])):
        a = math.radians(deg - lift) * profile
        ca, sa = math.cos(a), math.sin(a)
        u = -math.radians(lift) * profile
        cu, su = math.cos(u), math.sin(u)
        got = []
        for sh in shapes:
            pts = _poly_of(sh)
            if pts is None:
                got.append(sh)
                continue
            ys = [q[1] for q in pts]
            mid = (min(ys) + max(ys)) / 2
            up = _clip(pts, lambda x, y, m=mid: m - y)
            lo = _clip(pts, lambda x, y, m=mid: y - m)
            lo = [(hx + (x - hx) * ca - (y - hy) * sa, hy + (x - hx) * sa + (y - hy) * ca) for x, y in lo]
            if lift:
                up = [(hx + (x - hx) * cu - (y - hy) * su, hy + (x - hx) * su + (y - hy) * cu) for x, y in up]
            for part_pts in (lo, up):
                if len(part_pts) >= 3:
                    got.append({"shape": "poly", "points": [[_r(x), _r(y)] for x, y in part_pts],
                                "fill": sh.get("fill"), "smooth": False,
                                **({"stroke": sh["stroke"]} if sh.get("stroke") else {})})
        out[name] = got
    return out


# ── cutout characters: config, beats, the track ───────────────────────────

def config(raw: Any, path: str = "face") -> Dict[str, Any]:
    """A character's ``face`` value -> {expressions [[t, name]], define, blink, look, lipsync [...], slots}.
    true | an expression name | {expression | expressions, blink, look, define, lipsync, slots}. Overlay keys
    (x, y, size, style, colours, parts) are refused: the face is the rig's own parts."""
    if raw is True:
        raw = {}
    if isinstance(raw, str):
        raw = {"expression": raw}
    if not isinstance(raw, dict):
        raise FaceError(f"{path}: true, an expression name or {{expression, blink, look, define, lipsync}}")
    low = {_key(k): v for k, v in raw.items()}
    bad = [k for k in low if k not in FACE_KEYS]
    if bad:
        raise FaceError(f"{path}: {', '.join(bad)} not a face key here: a character's face is its rig's own eye / "
                        "brow / mouth parts (nothing is drawn over it); keys: " + ", ".join(FACE_KEYS)
                        + " (about=face)")
    out: Dict[str, Any] = {}
    defined = {}
    if isinstance(low.get("define"), dict):
        for name, spec in low["define"].items():
            defined[_key(name)] = clean_expression(spec, f"{path}.define.{name}")
    out["define"] = defined
    if low.get("expressions") is not None:
        tl = low["expressions"]
        if isinstance(tl, dict):
            tl = [[k, v] for k, v in tl.items()]
        if not isinstance(tl, list):
            raise FaceError(f"{path}.expressions: [[t, name], ...]")
        rows = []
        for i, k in enumerate(tl):
            if not (isinstance(k, (list, tuple)) and len(k) >= 2):
                raise FaceError(f"{path}.expressions[{i}]: [t, name]")
            try:
                rows.append([max(0.0, float(k[0])), k[1]])
            except (TypeError, ValueError):
                raise FaceError(f"{path}.expressions[{i}]: time in seconds")
        out["expressions"] = sorted(rows, key=lambda k: k[0])
    else:
        out["expressions"] = [[0.0, low.get("expression") or "neutral"]]
    for _t, n in out["expressions"]:
        expression(n, defined, f"{path}.expression")
    from src.gallery.visuals import rig_face as RF
    try:
        RF.clean_blink(low.get("blink", True), f"{path}.blink")
    except RF.FaceError as exc:
        raise FaceError(str(exc))
    out["blink"] = low.get("blink", True)
    if low.get("look") is not None:
        out["look"] = low["look"]
    if low.get("lipsync") is not None:
        out["lipsync"] = low["lipsync"] if isinstance(low["lipsync"], list) else [low["lipsync"]]
    if isinstance(low.get("slots"), dict):
        out["slots"] = low["slots"]
    out["look_at"] = [(0.0, low["look_at"])] if low.get("look_at") not in (None, "", False) else []
    return out


def apply_beat(face: Dict[str, Any], t: float, beat: Dict[str, Any], *, length: Optional[float] = None) -> None:
    """A beat's face keys onto a character's face config: ``expression`` from t until another beat sets one (like
    facing); ``temporary`` true = only for the beat's ``length``, a number = that many seconds, then back to the
    expression in force before; ``say`` text spoken from t, ``line`` (edit_video narration clip id), ``look_at``
    from t."""
    if beat.get("expression"):
        exprs = face.setdefault("expressions", [[0.0, "neutral"]])
        t = round(float(t), 3)
        exprs.append([t, beat["expression"]])
        tmp = beat.get("temporary")
        span = (float(length or 0.0) if tmp is True else float(tmp)
                if isinstance(tmp, (int, float)) and not isinstance(tmp, bool) else 0.0)
        if span > 0:
            exprs.append([round(t + span, 3), {"revert": t}])
        exprs.sort(key=lambda k: (k[0], 0 if isinstance(k[1], dict) else 1))
    adds: List[Any] = []
    if beat.get("say") not in (None, ""):
        adds.append({"text": str(beat["say"]), "start": round(float(t), 3)})
    if beat.get("line") not in (None, ""):
        adds.append(str(beat["line"]))
    if adds:
        face["lipsync"] = list(face.get("lipsync") or []) + adds
    if beat.get("look_at") not in (None, ""):
        face.setdefault("look_at", []).append((round(float(t), 3), beat["look_at"]))


def timeline(face: Dict[str, Any]) -> List[Tuple[float, Any]]:
    """The face's expression keys as [(t, name)], temporary ends resolved as a stack: an expression without an end
    replaces everything in force; a temporary one goes on top, and its end takes it off (back to whatever is
    then under it: nested temporaries unwind in turn). An end whose expression a later lasting one already
    replaced is dropped."""
    rows = sorted(face.get("expressions") or [[0.0, "neutral"]],
                  key=lambda k: (float(k[0]), 0 if isinstance(k[1], dict) else 1))
    ends = {float(n["revert"]) for _t, n in rows if isinstance(n, dict) and n.get("revert") is not None}
    out: List[Tuple[float, Any]] = []
    stack: List[Tuple[float, Any]] = [(-1.0, "neutral")]
    for t, name in rows:
        t = float(t)
        if isinstance(name, dict):
            src = float(name.get("revert", -1.0))
            hit = next((i for i in range(len(stack) - 1, 0, -1) if abs(stack[i][0] - src) < 1e-6), None)
            if hit is None:
                continue
            top = stack[-1]
            del stack[hit]
            if stack[-1] is not top:
                out.append((t, stack[-1][1]))
            continue
        if any(abs(t - e) < 1e-6 for e in ends):
            stack.append((t, name))
        else:
            stack = [(t, name)]
        out.append((t, name))
    return out


def track(rig: Dict[str, Any], face: Dict[str, Any], *, duration: float, seed: str, blink: bool = True,
          visemes: Sequence[Sequence[Any]] = (), quiet: Sequence[Tuple[float, float]] = (),
          turns: Sequence[float] = ()) -> Track:
    """The Track of a character's face config (lip sync already timed into ``visemes``). Automatic blinks leave
    the gesture windows ``quiet`` for head turns ``turns`` (place_blinks); blink times the call gave stay."""
    defined = face.get("define") or {}
    exprs = [(t, expression(n, defined)) for t, n in timeline(face)]
    blinks: List[float] = []
    blen = C.CUTOUT_BLINK_SECONDS
    b = face.get("blink", True)
    if blink and b not in (False, None, 0, "off", "none", "false"):
        every, sd = C.CUTOUT_BLINK_EVERY, sum(ord(ch) for ch in seed)
        if isinstance(b, dict):
            bb = {_key(k): v for k, v in b.items()}
            if bb.get("every") is not None:
                from src.gallery.visuals import rig_face as RF
                every = RF.blink_every(bb["every"], "face.blink")
            sd = int(bb.get("seed") or sd)
            blen = float(bb.get("duration") or blen)
        if isinstance(b, list):
            blinks = sorted(float(x) for x in b)
        else:
            blinks = blink_times(max(duration, 0.0), every=every, seed=sd)
            if quiet:
                blinks = place_blinks(blinks, quiet, turns, blen)
    slots: Dict[str, List[Tuple[float, str]]] = {}
    for slot, keys in (face.get("slots") or {}).items():
        s = _key(slot)
        if s not in SLOTS:
            raise FaceError(f"face.slots.{slot}: one of {', '.join(SLOTS)}")
        rows = [[k, v] for k, v in keys.items()] if isinstance(keys, dict) else keys
        if not isinstance(rows, list):
            raise FaceError(f"face.slots.{slot}: [[t, drawing], ...]")
        tl = []
        for i, k in enumerate(rows):
            if not (isinstance(k, (list, tuple)) and len(k) >= 2):
                raise FaceError(f"face.slots.{slot}[{i}]: [t, drawing]")
            d = _drawing(s, k[1])
            if d not in DRAWINGS[s]:
                raise FaceError(f"face.slots.{slot}[{i}]: {k[1]!r}; one of {', '.join(DRAWINGS[s])}")
            tl.append((max(0.0, float(k[0])), d))
        slots[s] = sorted(tl)
    return Track(rig, expressions=exprs, blinks=blinks, blink_len=blen, visemes=visemes, slots=slots)


def look_keys(raw: Any, path: str = "face.look") -> List[Tuple[float, float, float]]:
    """face.look: [dx, dy] | [[t, dx, dy], ...] -> [(t, dx, dy)]."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)) and len(raw) == 2 and all(isinstance(v, (int, float)) for v in raw):
        return [(0.0, max(-1.0, min(1.0, float(raw[0]))), max(-1.0, min(1.0, float(raw[1]))))]
    if isinstance(raw, list) and all(isinstance(k, (list, tuple)) and len(k) == 3 for k in raw):
        return sorted((max(0.0, float(k[0])), max(-1.0, min(1.0, float(k[1]))), max(-1.0, min(1.0, float(k[2]))))
                      for k in raw)
    raise FaceError(f"{path}: [dx, dy] (-1..1) or [[t, dx, dy], ...]")


def used_expressions(face: Dict[str, Any]) -> List[str]:
    return [str(n) for _t, n in face.get("expressions") or [] if not isinstance(n, dict)]
