"""The ``face`` scene element: part sets, named expressions, blinking, gaze, lip-sync mouths.

A drawn face for scenes WITHOUT a rig (a sun, a sign). Cutout characters never get this element: their
expressions, blinks, lip sync and look_at drive the rig's own parts (``face_rig``). The same expression
names as rig faces (``FACE_EXPRESSIONS`` names), the rig contract's drawing names in ``define`` / ``slots``
(``FACE_ELEMENT_ALIASES``: mouth neutral / open, brows frown), blinks and lip sync; ``attach`` {"to":
<element id>, "point": "centre"} sits it on any element (a cloud, a coin, an emoji glyph, a text block) and
moves with it.

A ``face`` scene element (``motion_fx`` expands it) becomes a group: one child group per slot state (eyes,
brows, mouth), shown one at a time by ``step`` opacity keys, so swaps are instant like a cutout part swap.

    {"type": "face", "id", "x", "y" (face centre), "size" (face width px), "style" cartoon|simple,
     "expression" name | "expressions" [[t, name], ...],
     "blink" true (default) | false | {"every": [min, max] s, "seed", "duration"},
     "lipsync" line id | {"text", "start", "voice"} | {"audio": Gallery id / wiki path, "text"?, "start"} |
               {"visemes": [[t, viseme], ...]} | a list of these,
     "look" [dx, dy] (-1..1) | [[t, dx, dy], ...], "look_at" element id | [x, y],
     "slots" {"eyes" | "brows" | "mouth": [[t, state], ...]} (explicit swaps, override the rest),
     "parts" face part-set name (library) | {"size", "eyes": {state: [elements]}, "brows": {...}, "mouth": {...}},
     "define" {name: {"eyes", "brows", "mouth", "look"}} (expressions of this call), "colours" {ink, eye, pupil,
     mouth, tongue, teeth, brow}}

Pure: saved part sets / expressions are inlined before render (``motion_fx.resolve_refs``).
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals.lipsync import VISEME_HELP, VISEMES, viseme_name

SLOTS = ("eyes", "brows", "mouth")
STYLES = ("cartoon", "simple")
EYE_STATES = ("open", "half", "closed", "wide", "happy", "angry", "sad", "wink_l", "wink_r")
BROW_STATES = ("neutral", "up", "angry", "sad", "raised", "none")
MOUTH_SHAPES = ("smile", "frown", "open_smile", "flat", "smirk", "o", "grin", "wobble")
MOUTH_STATES = MOUTH_SHAPES + tuple(v for v in VISEMES if v != "rest")

EXPRESSIONS: Dict[str, Dict[str, Any]] = {
    "neutral": {"eyes": "open", "brows": "neutral", "mouth": "flat"},
    "happy": {"eyes": "open", "brows": "up", "mouth": "smile"},
    "joy": {"eyes": "happy", "brows": "up", "mouth": "open_smile"},
    "laugh": {"eyes": "happy", "brows": "up", "mouth": "open_smile"},
    "sad": {"eyes": "sad", "brows": "sad", "mouth": "frown"},
    "angry": {"eyes": "angry", "brows": "angry", "mouth": "frown"},
    "surprised": {"eyes": "wide", "brows": "up", "mouth": "o"},
    "scared": {"eyes": "wide", "brows": "sad", "mouth": "wobble"},
    "smug": {"eyes": "half", "brows": "raised", "mouth": "smirk"},
    "sleepy": {"eyes": "half", "brows": "neutral", "mouth": "flat"},
    "determined": {"eyes": "angry", "brows": "angry", "mouth": "flat"},
    "worried": {"eyes": "open", "brows": "sad", "mouth": "wobble"},
    "cheeky": {"eyes": "wink_l", "brows": "raised", "mouth": "grin"},
    "grin": {"eyes": "open", "brows": "up", "mouth": "grin"},
}
_NO_BLINK = ("closed", "happy", "wink_l", "wink_r")
_DEFAULT_COLOURS = {"ink": "#1d1a1a", "eye": "#ffffff", "pupil": "#1d1a1a", "mouth": "#5a1f24",
                    "tongue": "#e07a86", "teeth": "#ffffff", "brow": "#1d1a1a"}

class FaceError(ValueError):
    pass


def _r(v: float, nd: int = 2) -> float:
    return round(float(v), nd)


def _ellipse(cx: float, cy: float, rx: float, ry: float) -> str:
    return (f"M {_r(cx - rx)} {_r(cy)} A {_r(rx)} {_r(ry)} 0 1 0 {_r(cx + rx)} {_r(cy)} "
            f"A {_r(rx)} {_r(ry)} 0 1 0 {_r(cx - rx)} {_r(cy)} Z")


def _lower_half(cx: float, cy: float, rx: float, ry: float) -> str:
    return f"M {_r(cx - rx)} {_r(cy)} A {_r(rx)} {_r(ry)} 0 0 0 {_r(cx + rx)} {_r(cy)} Z"


def _upper_half(cx: float, cy: float, rx: float, ry: float) -> str:
    return f"M {_r(cx - rx)} {_r(cy)} A {_r(rx)} {_r(ry)} 0 0 1 {_r(cx + rx)} {_r(cy)} Z"


def _curve(x0: float, y0: float, cx: float, cy: float, x1: float, y1: float) -> str:
    return f"M {_r(x0)} {_r(y0)} Q {_r(cx)} {_r(cy)} {_r(x1)} {_r(y1)}"


# ── built-in part sets ────────────────────────────────────────────────────

def builtin_parts(style: str, size: float, colours: Dict[str, str]) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """{slot: {state: [elements]}} in face coordinates (centre 0, 0; width ``size``)."""
    S = float(size)
    ink, eye, pupil = colours["ink"], colours["eye"], colours["pupil"]
    lw = max(1.0, S * 0.035)
    ex, ey = S * 0.22, -S * 0.06
    simple = style == "simple"
    er = S * (0.075 if simple else 0.13)
    pr = er * (0.85 if simple else 0.45)
    eyes: Dict[str, List[Dict[str, Any]]] = {}

    def eye_open(cx: float, rr: float = er, pp: float = pr, pupils: bool = True) -> List[Dict[str, Any]]:
        if simple:
            return [{"type": "circle", "anchor": "centre", "x": _r(cx), "y": _r(ey), "r": _r(rr * 0.9), "fill": pupil,
                     "_pupil": True}]
        out = [{"type": "circle", "anchor": "centre", "x": _r(cx), "y": _r(ey), "r": _r(rr), "fill": eye, "stroke": ink,
                "stroke_width": _r(lw)}]
        if pupils:
            out.append({"type": "circle", "anchor": "centre", "x": _r(cx), "y": _r(ey + rr * 0.1), "r": _r(pp), "fill": pupil,
                        "_pupil": True})
        return out

    def eye_half(cx: float) -> List[Dict[str, Any]]:
        if simple:
            return [{"type": "path", "d": _lower_half(cx, ey, er, er * 0.8), "fill": pupil}]
        return [{"type": "path", "d": _lower_half(cx, ey, er, er), "fill": eye, "stroke": ink,
                 "stroke_width": _r(lw)},
                {"type": "path", "d": _lower_half(cx, ey, pr, pr), "fill": pupil, "_pupil": True},
                {"type": "line", "x": _r(cx - er * 1.1), "y": _r(ey), "x2": _r(cx + er * 1.1), "y2": _r(ey),
                 "stroke": ink, "stroke_width": _r(lw * 1.4)}]

    def eye_closed(cx: float) -> List[Dict[str, Any]]:
        return [{"type": "path", "d": _curve(cx - er, ey, cx, ey + er * 0.55, cx + er, ey), "stroke": ink,
                 "stroke_width": _r(lw * 1.3)}]

    def eye_happy(cx: float) -> List[Dict[str, Any]]:
        return [{"type": "path", "d": _curve(cx - er, ey + er * 0.25, cx, ey - er * 0.9, cx + er, ey + er * 0.25),
                 "stroke": ink, "stroke_width": _r(lw * 1.3)}]

    def eye_lid(cx: float, side: int, inner_down: bool) -> List[Dict[str, Any]]:
        """Open eye with a slanted lid line (angry: inner end low; sad: outer end low)."""
        base = eye_open(cx)
        inner_x, outer_x = cx - side * er * 1.15, cx + side * er * 1.15
        lo, hi = ey - er * 0.15, ey - er * 0.85
        y_in, y_out = (lo, hi) if inner_down else (hi, lo)
        return base + [{"type": "line", "x": _r(inner_x), "y": _r(y_in), "x2": _r(outer_x), "y2": _r(y_out),
                        "stroke": ink, "stroke_width": _r(lw * 1.6)}]

    for state in EYE_STATES:
        els: List[Dict[str, Any]] = []
        for side, cx in ((-1, -ex), (1, ex)):
            if state == "open":
                els += eye_open(cx)
            elif state == "wide":
                els += eye_open(cx, er * 1.18, pr * 0.7)
            elif state == "half":
                els += eye_half(cx)
            elif state == "closed":
                els += eye_closed(cx)
            elif state == "happy":
                els += eye_happy(cx)
            elif state == "angry":
                els += eye_lid(cx, -side, True) if not simple else eye_half(cx)
            elif state == "sad":
                els += eye_lid(cx, -side, False) if not simple else eye_half(cx)
            elif state == "wink_l":
                els += eye_closed(cx) if side < 0 else eye_open(cx)
            elif state == "wink_r":
                els += eye_closed(cx) if side > 0 else eye_open(cx)
        eyes[state] = els
    by, bw = ey - er * 1.75 - S * 0.02, er * 1.3
    brows: Dict[str, List[Dict[str, Any]]] = {"none": []}
    bc, bl = colours["brow"], _r(lw * 1.5)
    for state in BROW_STATES:
        if state == "none":
            continue
        els = []
        for side, cx in ((-1, -ex), (1, ex)):
            inner, outer = cx - side * bw * 0.8, cx + side * bw * 0.8
            if state == "neutral":
                d = _curve(inner, by, cx, by - bw * 0.25, outer, by + bw * 0.05)
            elif state == "up":
                d = _curve(inner, by - bw * 0.35, cx, by - bw * 0.75, outer, by - bw * 0.25)
            elif state == "angry":
                d = _curve(inner, by + bw * 0.45, cx, by + bw * 0.1, outer, by - bw * 0.3)
            elif state == "sad":
                d = _curve(inner, by - bw * 0.45, cx, by - bw * 0.25, outer, by + bw * 0.25)
            else:
                d = (_curve(inner, by - bw * 0.4, cx, by - bw * 0.85, outer, by - bw * 0.3) if side < 0
                     else _curve(inner, by + bw * 0.1, cx, by - bw * 0.05, outer, by + bw * 0.1))
            els.append({"type": "path", "d": d, "stroke": bc, "stroke_width": bl})
        brows[state] = els
    mouth = _mouths(S, colours, lw)
    return {"eyes": eyes, "brows": brows, "mouth": mouth}


def _mouths(S: float, c: Dict[str, str], lw: float) -> Dict[str, List[Dict[str, Any]]]:
    ink, inside, tongue, teeth = c["ink"], c["mouth"], c["tongue"], c["teeth"]
    my, W = S * 0.24, S * 0.18
    sw = _r(lw * 1.3)

    def hole(rx: float, ry: float, *, tongue_r: float = 0.0, teeth_h: float = 0.0, cy: float = my):
        out = [{"type": "path", "d": _ellipse(0, cy, rx, ry), "fill": inside, "stroke": ink, "stroke_width": sw}]
        if teeth_h > 0:
            out.append({"type": "path", "d": _upper_half(0, cy - ry * 0.35, rx * 0.8, teeth_h), "fill": teeth})
        if tongue_r > 0:
            out.append({"type": "path", "d": _lower_half(0, cy + ry * 0.35, rx * 0.6, tongue_r), "fill": tongue})
        return out
    m: Dict[str, List[Dict[str, Any]]] = {
        "smile": [{"type": "path", "d": _curve(-W, my - S * 0.03, 0, my + S * 0.1, W, my - S * 0.03), "stroke": ink,
                   "stroke_width": sw}],
        "frown": [{"type": "path", "d": _curve(-W * 0.9, my + S * 0.05, 0, my - S * 0.06, W * 0.9, my + S * 0.05),
                   "stroke": ink, "stroke_width": sw}],
        "flat": [{"type": "line", "x": _r(-W * 0.7), "y": _r(my), "x2": _r(W * 0.7), "y2": _r(my), "stroke": ink,
                  "stroke_width": sw}],
        "smirk": [{"type": "path", "d": _curve(-W * 0.7, my + S * 0.01, W * 0.2, my + S * 0.04, W * 0.9,
                                               my - S * 0.06), "stroke": ink, "stroke_width": sw}],
        "open_smile": [{"type": "path", "d": f"M {_r(-W)} {_r(my - S * 0.04)} Q 0 {_r(my - S * 0.01)} {_r(W)} "
                                             f"{_r(my - S * 0.04)} Q 0 {_r(my + S * 0.22)} {_r(-W)} "
                                             f"{_r(my - S * 0.04)} Z",
                        "fill": inside, "stroke": ink, "stroke_width": sw},
                       {"type": "path", "d": _lower_half(0, my + S * 0.07, W * 0.45, S * 0.045), "fill": tongue}],
        "o": hole(S * 0.07, S * 0.09),
        "grin": [{"type": "path", "d": f"M {_r(-W * 1.1)} {_r(my - S * 0.04)} Q 0 {_r(my - S * 0.01)} "
                                       f"{_r(W * 1.1)} {_r(my - S * 0.04)} Q 0 {_r(my + S * 0.22)} {_r(-W * 1.1)} "
                                       f"{_r(my - S * 0.04)} Z",
                  "fill": teeth, "stroke": ink, "stroke_width": _r(lw)},
                 {"type": "line", "x": _r(-W * 0.8), "y": _r(my + S * 0.025), "x2": _r(W * 0.8),
                  "y2": _r(my + S * 0.025), "stroke": ink, "stroke_width": _r(lw * 0.6)}],
        "wobble": [{"type": "path", "d": f"M {_r(-W * 0.8)} {_r(my)} Q {_r(-W * 0.4)} {_r(my - S * 0.04)} 0 "
                                         f"{_r(my)} Q {_r(W * 0.4)} {_r(my + S * 0.04)} {_r(W * 0.8)} {_r(my)}",
                    "stroke": ink, "stroke_width": sw}],
        "A": hole(S * 0.13, S * 0.11, tongue_r=S * 0.04),
        "E": hole(S * 0.16, S * 0.05, teeth_h=S * 0.025),
        "O": hole(S * 0.085, S * 0.095),
        "U": hole(S * 0.05, S * 0.055),
        "MBP": [{"type": "line", "x": _r(-W * 0.6), "y": _r(my), "x2": _r(W * 0.6), "y2": _r(my), "stroke": ink,
                 "stroke_width": _r(lw * 2.0)}],
        "FV": [{"type": "path", "d": _curve(-W * 0.65, my, 0, my - S * 0.03, W * 0.65, my), "stroke": ink,
                "stroke_width": sw},
               {"type": "rect", "x": _r(-W * 0.35), "y": _r(my - S * 0.035), "w": _r(W * 0.7), "h": _r(S * 0.03),
                "fill": teeth}],
        "L": hole(S * 0.11, S * 0.075, tongue_r=S * 0.035, cy=my) + [
            {"type": "circle", "anchor": "centre", "x": 0, "y": _r(my - S * 0.04), "r": _r(S * 0.03), "fill": tongue}],
        "WQ": [{"type": "path", "d": _ellipse(0, my, S * 0.04, S * 0.05), "fill": inside, "stroke": ink,
                "stroke_width": _r(lw * 1.8)}],
        "etc": hole(S * 0.12, S * 0.04, teeth_h=S * 0.018),
    }
    return m


# ── resolution ────────────────────────────────────────────────────────────

def blink_every(ev: Any, path: str) -> Tuple[float, float]:
    """Blink ``every``: seconds (n -> [n, 1.6 n]) or [min, max] with 0 < min <= max; FaceError else (an inverted
    range was swapped silently)."""
    if isinstance(ev, (int, float)) and not isinstance(ev, bool) and ev > 0:
        return float(ev), float(ev) * 1.6
    if isinstance(ev, (list, tuple)) and len(ev) == 2 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in ev):
        lo, hi = float(ev[0]), float(ev[1])
        if 0 < lo <= hi:
            return lo, hi
        raise FaceError(f"{path}.every: [min, max] seconds with min <= max (got {ev[0]:g}, {ev[1]:g}; "
                        f"did you mean [{min(lo, hi):g}, {max(lo, hi):g}]?)")
    raise FaceError(f"{path}.every: seconds between blinks (> 0) or [min, max]")


def clean_blink(blink: Any, path: str) -> None:
    """True | false | [times s] | {every, seed, duration}; FaceError naming the bad part."""
    if blink in (True, False, None, 0, "off", "none", "false"):
        return
    if isinstance(blink, list):
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in blink):
            raise FaceError(f"{path}: blink times in seconds, e.g. [1.2, 3.5]")
        return
    if not isinstance(blink, dict):
        raise FaceError(f"{path}: true, false, [times s] or {{every: [min, max] s, seed, duration}}")
    b = {_key(k): v for k, v in blink.items()}
    bad = [k for k in b if k not in ("every", "seed", "duration")]
    if bad:
        raise FaceError(f"{path}.{bad[0]}: unknown key; blink keys: every, seed, duration")
    if b.get("every") is not None:
        blink_every(b["every"], path)
    d = b.get("duration")
    if d is not None and not (isinstance(d, (int, float)) and not isinstance(d, bool) and 0 < d <= 2):
        raise FaceError(f"{path}.duration: one blink in seconds (0-2)")


def _key(v: Any) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").strip().lower()).strip("_")


def expression_names(defined: Optional[Dict[str, Any]] = None) -> List[str]:
    return list(EXPRESSIONS) + [k for k in (defined or {}) if k not in EXPRESSIONS]


def resolve_expression(name: Any, defined: Dict[str, Dict[str, Any]], path: str) -> Dict[str, Any]:
    key = _key(name)
    if key in defined:
        return defined[key]
    if key in EXPRESSIONS:
        return EXPRESSIONS[key]
    from src.gallery.visuals.words import matches
    names = expression_names(defined)
    close = matches(key, names, 1, 0.6)
    raise FaceError(f"{path}: unknown expression {name!r}" + (f" (did you mean {close[0]!r}?)" if close else "")
                    + f"; one of {', '.join(names)}, a saved expression, or define it: \"define\": {{\"{key or 'name'}\": "
                      "{\"eyes\": \"half\", \"brows\": \"raised\", \"mouth\": \"smirk\"}}")


def clean_expression(raw: Any, path: str = "expression", parts: Optional[Dict[str, Dict[str, Any]]] = None
                     ) -> Tuple[Dict[str, Any], List[str]]:
    """{eyes, brows, mouth, look} with states checked against the part set (built-in states by default)."""
    if not isinstance(raw, dict):
        raise FaceError(f"{path}: expected {{\"eyes\": state, \"brows\": state, \"mouth\": state, \"look\": [dx, dy]}}")
    allowed = {"eyes": EYE_STATES, "brows": BROW_STATES, "mouth": MOUTH_STATES}
    if parts:
        allowed = {s: tuple(parts.get(s) or ()) or allowed[s] for s in SLOTS}
    out: Dict[str, Any] = {}
    errs: List[str] = []
    for slot in SLOTS:
        v = raw.get(slot)
        if v in (None, ""):
            continue
        st = _state(slot, v)
        if st not in allowed[slot]:
            errs.append(f"{path}.{slot}: {v!r} is not a {slot} state; one of {', '.join(allowed[slot])}")
            continue
        out[slot] = st
    look = raw.get("look")
    if look is not None:
        try:
            out["look"] = [max(-1.0, min(1.0, float(look[0]))), max(-1.0, min(1.0, float(look[1])))]
        except (TypeError, ValueError, IndexError):
            errs.append(f"{path}.look: expected [dx, dy] each -1..1")
    if errs:
        raise FaceError("; ".join(errs))
    for k in ("name", "description"):
        if raw.get(k):
            out[k] = str(raw[k])[:200]
    return out, []


def _state(slot: str, v: Any) -> str:
    from src import constants as C
    k = _key(v)
    if k in C.FACE_ELEMENT_ALIASES.get(slot, {}):
        return C.FACE_ELEMENT_ALIASES[slot][k]
    if slot == "mouth":
        vis = viseme_name(v)
        if vis and vis != "rest":
            return vis
    return _key(v)


def clean_parts(raw: Any, path: str = "parts") -> Dict[str, Any]:
    """A custom part set: {size?, eyes: {state: [elements]}, brows: {...}, mouth: {...}}; every slot optional
    (missing slots use the built-in drawings); a mouth set should cover the visemes for lip sync."""
    if not isinstance(raw, dict):
        raise FaceError(f"{path}: expected {{\"size\": 80, \"eyes\": {{\"open\": [elements], \"closed\": [...]}}, "
                        "\"mouth\": {\"rest\": [...], \"A\": [...], ...}}} (face coordinates: centre 0, 0)")
    out: Dict[str, Any] = {}
    if raw.get("size") is not None:
        try:
            out["size"] = max(4.0, float(raw["size"]))
        except (TypeError, ValueError):
            raise FaceError(f"{path}.size: a number (the width the parts were drawn at)")
    for slot in SLOTS:
        states = raw.get(slot)
        if states is None:
            continue
        if not isinstance(states, dict) or not states:
            raise FaceError(f"{path}.{slot}: expected {{state: [elements], ...}}")
        clean: Dict[str, List[Dict[str, Any]]] = {}
        for st, els in states.items():
            if isinstance(els, dict):
                els = [els]
            if not isinstance(els, list):
                raise FaceError(f"{path}.{slot}.{st}: a list of scene elements")
            name = _state(slot, st) if slot == "mouth" and _key(st) != "rest" else _key(st)
            clean[name] = els
        out[slot] = clean
    for k in ("name", "description"):
        if raw.get(k):
            out[k] = str(raw[k])[:200]
    return out


# ── timelines ─────────────────────────────────────────────────────────────

def _timeline(raw: Any, path: str, *, label: str) -> List[Tuple[float, Any]]:
    """[[t, value], ...] or {"t": value} -> sorted [(t, value)]."""
    if isinstance(raw, dict):
        raw = [[k, v] for k, v in raw.items()]
    if not isinstance(raw, list):
        raise FaceError(f"{path}: expected [[t, {label}], ...]")
    out = []
    for i, k in enumerate(raw):
        if isinstance(k, dict):
            t, v = k.get("t", k.get("at")), k.get(label, k.get("v", k.get("value")))
        elif isinstance(k, (list, tuple)) and len(k) >= 2:
            t, v = k[0], k[1]
        else:
            raise FaceError(f"{path}[{i}]: expected [t, {label}]")
        try:
            out.append((max(0.0, float(t)), v))
        except (TypeError, ValueError):
            raise FaceError(f"{path}[{i}]: time must be seconds")
    return sorted(out, key=lambda k: k[0])


def blink_times(duration: float, *, every: Sequence[float], seed: int, start: float = 0.4) -> List[float]:
    rnd = random.Random(int(seed) * 104729 + 17)
    lo, hi = float(every[0]), float(every[1])
    lo, hi = max(0.3, min(lo, hi)), max(0.3, max(lo, hi))
    out, t = [], start + rnd.uniform(0, lo * 0.6)
    while t < duration - 0.1:
        out.append(round(t, 3))
        t += rnd.uniform(lo, hi)
    return out


def _value_at(tl: List[Tuple[float, Any]], t: float, default: Any) -> Any:
    v = default
    for tt, val in tl:
        if tt <= t + 1e-9:
            v = val
        else:
            break
    return v


def slot_timelines(*, expressions: List[Tuple[float, Dict[str, Any]]], blinks: List[float], blink_len: float,
                   visemes: List[List[Any]], explicit: Dict[str, List[Tuple[float, str]]], duration: float,
                   mouth_states: Sequence[str]) -> Dict[str, List[Tuple[float, str]]]:
    """Per slot [(t, state)] change points: expression base, blinks over the eyes, visemes over the mouth,
    explicit slot keys over everything."""
    base = expressions or [(0.0, EXPRESSIONS["neutral"])]
    times = sorted({0.0} | {t for t, _ in base} | {float(k[0]) for k in visemes}
                   | {b for x in blinks for b in (x, x + blink_len * 0.3, x + blink_len * 0.7, x + blink_len)}
                   | {t for tl in explicit.values() for t, _ in tl})
    out: Dict[str, List[Tuple[float, str]]] = {s: [] for s in SLOTS}
    vis_tl = [(float(k[0]), k[1]) for k in visemes]
    for t in times:
        if t > duration + 1e-6 and duration > 0:
            continue
        ex = _value_at(base, t, base[0][1])
        eyes = ex.get("eyes", "open")
        if eyes not in _NO_BLINK:
            for b in blinks:
                if b - 1e-9 <= t < b + blink_len:
                    u = (t - b) / blink_len
                    eyes = "half" if u < 0.3 or u >= 0.7 else "closed"
                    break
        mouth = ex.get("mouth", "flat")
        vis = _value_at(vis_tl, t, "rest")
        if vis != "rest" and vis in mouth_states:
            mouth = vis
        state = {"eyes": eyes, "brows": ex.get("brows", "neutral"), "mouth": mouth}
        for slot, tl in explicit.items():
            if tl and tl[0][0] <= t + 1e-9:
                state[slot] = _value_at(tl, t, state[slot])
        for slot in SLOTS:
            if not out[slot] or out[slot][-1][1] != state[slot]:
                out[slot].append((round(t, 3), state[slot]))
    return out


def gaze_timeline(expressions: List[Tuple[float, Dict[str, Any]]], look: Any, path: str
                  ) -> List[Tuple[float, float, float]]:
    """[(t, dx, dy)] pupil offsets -1..1 (look keys win over expression looks)."""
    if look is not None:
        if isinstance(look, (list, tuple)) and len(look) == 2 and all(isinstance(v, (int, float)) for v in look):
            return [(0.0, max(-1.0, min(1.0, float(look[0]))), max(-1.0, min(1.0, float(look[1]))))]
        if isinstance(look, list):
            out = []
            for i, k in enumerate(look):
                if not (isinstance(k, (list, tuple)) and len(k) == 3):
                    raise FaceError(f"{path}[{i}]: expected [t, dx, dy] (dx, dy -1..1) or a static [dx, dy]")
                out.append((max(0.0, float(k[0])), max(-1.0, min(1.0, float(k[1]))),
                            max(-1.0, min(1.0, float(k[2])))))
            return sorted(out)
        raise FaceError(f"{path}: expected [dx, dy] or [[t, dx, dy], ...]")
    out = []
    for t, ex in expressions:
        lk = ex.get("look") or [0.0, 0.0]
        if not out or (out[-1][1], out[-1][2]) != (lk[0], lk[1]):
            out.append((t, float(lk[0]), float(lk[1])))
    return out or [(0.0, 0.0, 0.0)]


# ── build ─────────────────────────────────────────────────────────────────

def build(el: Dict[str, Any], *, duration: float, path: str, visemes: Optional[List[List[Any]]] = None
          ) -> Tuple[Dict[str, Any], List[str]]:
    """Face element -> a scene group (+ notes). ``visemes`` = resolved lip-sync keys (motion_fx resolves the
    sources)."""
    from src import constants as C
    notes: List[str] = []
    low = {_key(k): v for k, v in el.items()}
    size = low.get("size", low.get("w", C.CUTOUT_FACE_SIZE))
    try:
        size = max(8.0, float(size))
    except (TypeError, ValueError):
        raise FaceError(f"{path}.size: a number (face width px)")
    style = _key(low.get("style") or "cartoon")
    if style not in STYLES:
        raise FaceError(f"{path}.style: one of {', '.join(STYLES)}")
    colours = dict(_DEFAULT_COLOURS)
    if isinstance(low.get("colours", low.get("colors")), dict):
        for k, v in low.get("colours", low.get("colors")).items():
            if _key(k) in colours and v:
                colours[_key(k)] = str(v)
    elif low.get("ink"):
        colours["ink"] = colours["brow"] = colours["pupil"] = str(low["ink"])
    parts = builtin_parts(style, size, colours)
    scale = 1.0
    custom = low.get("parts")
    if isinstance(custom, str) and custom.strip():
        raise FaceError(f"{path}.parts: no saved face part set {custom!r}; give the parts inline "
                        "({\"eyes\": {...}, \"mouth\": {...}}) or save one first (animate_puppets action=save_face)")
    if isinstance(custom, dict):
        cp = clean_parts(custom, path + ".parts")
        if cp.get("size"):
            scale = size / cp["size"]
        for slot in SLOTS:
            if cp.get(slot):
                parts[slot] = cp[slot] if scale == 1.0 else {
                    st: [{"type": "group", "x": 0, "y": 0, "scale": _r(scale, 4), "origin": [0, 0], "children": els}]
                    for st, els in cp[slot].items()}
    defined: Dict[str, Dict[str, Any]] = {}
    if isinstance(low.get("define"), dict):
        for name, spec in low["define"].items():
            defined[_key(name)] = clean_expression(spec, f"{path}.define.{name}", parts)[0]
    if low.get("expressions") is not None:
        tl = _timeline(low["expressions"], path + ".expressions", label="expression")
        exprs = [(t, resolve_expression(n, defined, f"{path}.expressions")) for t, n in tl]
    else:
        exprs = [(0.0, resolve_expression(low.get("expression") or "neutral", defined, f"{path}.expression"))]
    for t, ex in exprs:
        for slot in SLOTS:
            if ex.get(slot) and ex[slot] not in parts[slot]:
                raise FaceError(f"{path}: expression {slot} {ex[slot]!r} has no drawing in this part set; "
                                f"{slot} states: {', '.join(parts[slot])}")
    blink = low.get("blink", True)
    clean_blink(blink, f"{path}.blink")
    blinks: List[float] = []
    blen = C.CUTOUT_BLINK_SECONDS
    if blink not in (False, None, 0, "off", "none", "false"):
        every, seed = C.CUTOUT_BLINK_EVERY, 0
        if isinstance(blink, dict):
            b = {_key(k): v for k, v in blink.items()}
            if b.get("every") is not None:
                every = blink_every(b["every"], f"{path}.blink")
            seed = int(b.get("seed") or 0)
            blen = float(b.get("duration") or blen)
        else:
            seed = sum(ord(ch) for ch in str(low.get("id") or "face"))
        if isinstance(blink, list):
            blinks = sorted(float(x) for x in blink)
        elif "closed" in parts["eyes"] and "half" in parts["eyes"]:
            blinks = blink_times(max(duration, 0.0), every=every, seed=seed)
        else:
            notes.append(f"{path}: no blink (blinking needs eyes closed and half in the part set)")
    explicit: Dict[str, List[Tuple[float, str]]] = {}
    if isinstance(low.get("slots"), dict):
        for slot, keys in low["slots"].items():
            s = _key(slot)
            if s not in SLOTS:
                raise FaceError(f"{path}.slots.{slot}: one of {', '.join(SLOTS)}")
            tl = [(t, _state(s, v)) for t, v in _timeline(keys, f"{path}.slots.{slot}", label="state")]
            for t, v in tl:
                if v not in parts[s]:
                    raise FaceError(f"{path}.slots.{slot}: {v!r} not in the part set; {s} states: "
                                    f"{', '.join(parts[s])}")
            explicit[s] = tl
    vis = visemes or []
    missing = sorted({k[1] for k in vis if k[1] != "rest" and k[1] not in parts["mouth"]})
    if missing:
        notes.append(f"{path}: mouth part set has no {', '.join(missing)}; those sounds keep the expression mouth")
    tls = slot_timelines(expressions=exprs, blinks=blinks, blink_len=blen, visemes=vis, explicit=explicit,
                         duration=duration, mouth_states=tuple(parts["mouth"]))
    gaze = gaze_timeline(exprs, low.get("look"), path + ".look")
    children: List[Dict[str, Any]] = []
    fid = str(low.get("id") or "face")
    eye_r = size * (0.075 if style == "simple" else 0.13)
    reach = eye_r * (0.25 if style == "simple" else 0.5)
    for slot in SLOTS:
        used = {s for _, s in tls[slot]}
        for state in parts[slot]:
            if state not in used:
                continue
            keys = _opacity_keys(tls[slot], state)
            els = [dict(e) for e in parts[slot][state]]
            pupil_els = [e for e in els if e.pop("_pupil", False)]
            rest_els = [e for e in els if e not in pupil_els]
            kids = rest_els
            if pupil_els:
                pg: Dict[str, Any] = {"type": "group", "id": f"{fid}-{slot}-{state}-pupils", "x": 0, "y": 0,
                                      "children": pupil_els}
                pk = _gaze_keys(gaze, reach)
                if pk:
                    pg["animate"] = pk
                else:
                    pg["x"], pg["y"] = _r(gaze[0][1] * reach), _r(gaze[0][2] * reach)
                kids = rest_els + [pg]
            g: Dict[str, Any] = {"type": "group", "id": f"{fid}-{slot}-{state}", "x": 0, "y": 0, "children": kids}
            if keys is not None:
                g["opacity"] = keys[0][1]
                if len(keys) > 1:
                    g["animate"] = {"opacity": keys}
            children.append(g)
    out = {k: v for k, v in el.items() if _key(k) not in _FACE_KEYS}
    out.update({"type": "group", "id": fid, "x": low.get("x", 0), "y": low.get("y", 0), "children": children})
    return out, notes


_FACE_KEYS = {"type", "size", "w", "style", "colours", "colors", "ink", "parts", "define", "expressions",
              "expression", "blink", "slots", "look", "look_at", "lipsync", "x", "y", "id", "visemes"}


def _opacity_keys(tl: List[Tuple[float, str]], state: str) -> Optional[List[List[Any]]]:
    """Step opacity keys showing ``state`` while it is the slot's state; None = always shown."""
    on = [(t, 1.0 if s == state else 0.0) for t, s in tl]
    merged: List[Tuple[float, float]] = []
    for t, v in on:
        if not merged or merged[-1][1] != v:
            merged.append((t, v))
    if len(merged) == 1 and merged[0][1] == 1.0:
        return None
    return [[t, v, "step"] for t, v in merged]


def _gaze_keys(gaze: List[Tuple[float, float, float]], reach: float) -> Optional[Dict[str, List[List[Any]]]]:
    if len(gaze) <= 1:
        return None
    return {"x": [[t, _r(dx * reach), "in_out"] for t, dx, _dy in gaze],
            "y": [[t, _r(dy * reach), "in_out"] for t, _dx, dy in gaze]}


def describe() -> str:
    return "\n".join([
        "face (scene element, for a thing without a rig; cutout characters use their own face parts, above): x, y "
        "= face centre, size (width px, default 80), style cartoon|simple; attach {\"to\": \"<element id>\", "
        "\"point\": \"centre\"} puts it on any element (a cloud, a coin, an emoji glyph, a text block) and moves "
        "with it.",
        "  L1 names: expression " + "|".join(EXPRESSIONS) + " (or a saved one); blink true (default); "
        "lipsync \"<edit_video narration clip id>\" or {\"text\": \"...\", \"start\": s}; look_at \"<element id>\".",
        "  L2 params: blink {every: [min, max] s, seed, duration}; look [dx, dy] -1..1; colours {ink, eye, pupil, "
        "mouth, tongue, teeth, brow}; lipsync {audio: Gallery id / wiki path, text?, start} (speech to text "
        "times it).",
        "  L3 keys: expressions [[t, name], ...]; look [[t, dx, dy], ...]; slots {eyes|brows|mouth: [[t, state]]}; "
        "lipsync {visemes: [[t, viseme], ...]}.",
        "  L4 build: define {name: {eyes, brows, mouth, look}} (this call) or save_expression; parts {size, eyes: "
        "{state: [elements]}, brows: {...}, mouth: {rest, A, E, ...}} drawn around 0, 0 (save_face to reuse).",
        "  states: eyes " + "|".join(EYE_STATES) + "; brows " + "|".join(BROW_STATES) + "; mouth "
        + "|".join(MOUTH_SHAPES) + " + visemes.",
        "  visemes: " + VISEME_HELP,
    ])
