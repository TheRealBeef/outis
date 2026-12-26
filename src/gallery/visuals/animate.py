"""``animate`` option for templates. Renderers tag canvas shapes with parts; the finished canvas compiles to a
scene spec (build, flow, highlight, grow) that the scene engine renders.

Parts: ``with part(canvas, kind, key, step=..., **meta):`` tags every shape drawn inside; ``tag(shape, pid)`` tags
a shape built outside (cards inserted under their content). Kinds: node / item / bar / slice / series / point
(focus: highlight lights them), edge (link: flow runs a dot along it), message (both).
"""
from __future__ import annotations

import copy
import math
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals import units as U
from src.gallery.visuals.schema import VisualError
from src.gallery.visuals.words import snake as _snake

MODES = ("build", "flow", "highlight", "grow")
_MODE_ALIASES = {"appear": "build", "reveal": "build", "spotlight": "highlight", "steps": "highlight",
                 "focus": "highlight", "rise": "grow", "dots": "flow", "signal": "flow"}
MODE_HELP = {
    "build": "parts appear in order (nodes by layer, steps, bars, slices)",
    "flow": "dots run along the arrows / links in order",
    "highlight": "each node / step / bar lights up in turn",
    "grow": "bars and lines rise from the axis, slices open",
}
_DIAGRAMS = ("flowchart", "sequence", "mindmap", "tree", "network", "timeline", "steps", "relations")
_CARD_PARTS = ("figures", "compare", "ranking", "breakdown", "change", "tradeoff", "profile", "matrix",
               "outline", "checklist", "digest",
               "figure", "quote", "callout", "definition", "cover")
SUPPORT: Dict[str, Tuple[str, ...]] = {
    "build": _DIAGRAMS + _CARD_PARTS + ("trend", "bar", "line", "pie", "scatter"),
    "flow": _DIAGRAMS + ("change",),
    "highlight": _DIAGRAMS + _CARD_PARTS + ("bar", "line", "pie"),
    "grow": ("bar", "line", "pie", "scatter", "ranking", "trend"),
}
_OPTS = ("mode", "step", "duration", "hold", "fps", "loop", "order", "colour",
         "enter", "exit", "keys")
ENTERS = ("fade", "rise", "drop", "slide", "pop")
EXITS = ("none", "fade", "rise", "drop", "slide", "pop")
KEY_PROPS = ("x", "y", "scale", "scale_x", "scale_y", "rotate", "opacity", "blur")
_OPT_ALIASES = {"type": "mode", "kind": "mode", "speed": "step", "slot": "step", "color": "colour",
                "pause": "hold", "end_hold": "hold"}
_FOCUS = {"node", "item", "bar", "slice", "series", "message", "row"}
_LINK = {"edge", "message"}
EXAMPLE = '"animate": "build" (or {"mode": "flow", "step": 0.8, "hold": 2})'


def modes_for(template: str) -> List[str]:
    return [m for m in MODES if template in SUPPORT[m]]


def describe_line(template: Optional[str] = None) -> str:
    """Reference line for template help."""
    if template:
        modes = modes_for(template)
        if not modes:
            return "  animate: not for this template (draw a scene instead)"
        return ("  animate: " + " | ".join(f"{m} ({MODE_HELP[m]})" for m in modes)
                + "; or {mode, step (s per step), duration (s, fits the steps), hold (s at the end), fps, loop, "
                  "order steps|together, colour}. First frame = the finished picture. Output: an animated SVG (format auto / svg), or WebP with format webp.")
    return ("Animate a template: fields.animate = build | flow | highlight | grow (or {mode, step, duration, hold, "
            "fps, loop}); build/flow/highlight on diagrams, timeline, steps, relations; build/highlight on "
            "every card method; grow on bar, line, pie, scatter, ranking, trend.")


# ── part tags ─────────────────────────────────────────────────────────────

@dataclass
class Part:
    pid: str
    kind: str
    step: float
    order: int
    meta: Dict[str, Any] = field(default_factory=dict)

    @property
    def focus(self) -> bool:
        return self.kind in _FOCUS

    @property
    def link(self) -> bool:
        return self.kind in _LINK


def parts_of(canvas) -> Dict[str, Part]:
    parts = getattr(canvas, "anim_parts", None)
    if parts is None:
        parts = {}
        canvas.anim_parts = parts
    return parts


def register(canvas, kind: str, key: Any, step: float = 0.0, **meta) -> str:
    """Part id without drawing (for shapes built outside a ``part`` block)."""
    parts = parts_of(canvas)
    pid = f"{kind}:{key}"
    if pid not in parts:
        parts[pid] = Part(pid, kind, float(step), len(parts), dict(meta))
    return pid


@contextmanager
def part(canvas, kind: str, key: Any, step: float = 0.0, **meta) -> Iterator[str]:
    """Tag shapes drawn inside with part ``kind:key`` (first tag wins; nested parts keep theirs)."""
    pid = register(canvas, kind, key, step, **meta)
    before = {id(s) for s in canvas.shapes}
    try:
        yield pid
    finally:
        for s in canvas.shapes:
            if id(s) not in before and "_part" not in s.data:
                s.data["_part"] = pid


def tag(shape, pid: str):
    """Tag a shape made outside a ``part`` block (returns it)."""
    if shape is not None and "_part" not in shape.data:
        shape.data["_part"] = pid
    return shape


# ── options ───────────────────────────────────────────────────────────────


def wanted(raw: Any) -> bool:
    """``animate`` value asks for motion."""
    if raw is None or raw is False:
        return False
    if isinstance(raw, str) and _snake(raw) in ("", "none", "off", "false", "no", "still"):
        return False
    return True


def options(raw: Any, template: str, modes: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Clean animate options or VisualError (repair-friendly). ``modes`` : the modes a built card method takes (it
    is not in SUPPORT)."""
    from src import constants as c
    modes = list(modes) if modes else modes_for(template)
    if not modes:
        raise VisualError(f"animate does not work on {template}: it works on "
                          f"{', '.join(sorted(set(SUPPORT['build'])))}. For your own motion use a scene or a recipe.")
    if raw is True:
        raw = {"mode": modes[0]}
    if isinstance(raw, str):
        raw = {"mode": raw}
    if not isinstance(raw, dict):
        raise VisualError(f"animate must be a mode name or an object, e.g. {EXAMPLE}.")
    low = {_OPT_ALIASES.get(_snake(k), _snake(k)): v for k, v in raw.items()}
    errs = []
    unknown = [k for k in low if k not in _OPTS]
    if unknown:
        errs.append(f"unknown animate option(s) {', '.join(unknown)}: use {', '.join(_OPTS)}")
    mode = _snake(low.get("mode") or modes[0])
    mode = _MODE_ALIASES.get(mode, mode)
    if mode not in MODES:
        errs.append(f"unknown animate mode {low.get('mode')!r}: one of {', '.join(MODES)}")
    elif mode not in modes:
        errs.append(f"animate={mode} does not fit {template} (it works on {', '.join(SUPPORT[mode])}); "
                    f"{template} takes {', '.join(modes)}")
    out: Dict[str, Any] = {"mode": mode}

    def num(key, lo, hi):
        v = low.get(key)
        if v in (None, ""):
            return None
        try:
            n = float(v)
        except (TypeError, ValueError):
            errs.append(f"animate.{key}: expected a number of seconds, got {v!r}")
            return None
        if not lo <= n <= hi or math.isnan(n):
            errs.append(f"animate.{key}: {n:g} is out of range ({lo:g} to {hi:g})")
            return None
        return n

    out["step"] = num("step", 0.05, 10)
    out["duration"] = num("duration", 0.5, float(c.VISUAL_SCENE_MAX_DURATION))
    out["hold"] = num("hold", 0, 10)
    out["fps"] = num("fps", 1, float(c.VISUAL_SCENE_MAX_FPS))
    loop = low.get("loop", True)
    if not isinstance(loop, bool):
        try:
            loop = max(0, int(loop))
        except (TypeError, ValueError):
            errs.append("animate.loop: true, false or a play count")
            loop = True
    out["loop"] = loop
    order = _snake(low.get("order") or "steps")
    if order not in ("steps", "together"):
        errs.append("animate.order: steps (default, one after another) or together")
    out["order"] = order
    colour = str(low.get("colour") or "accent").strip()
    out["colour"] = colour
    _motion_opts(low, out, mode, errs)
    if errs:
        raise VisualError("Invalid animate:\n- " + "\n- ".join(errs) + f"\n\nExample: {EXAMPLE}. "
                          f"Modes for {template}: " + "; ".join(f"{m} = {MODE_HELP[m]}" for m in modes) + ".")
    return out


def _motion_opts(low: Dict[str, Any], out: Dict[str, Any], mode: str, errs: List[str]) -> None:
    """``enter`` (build: how each part arrives), ``exit`` (build: parts leave in order at the end), ``keys`` ({part
    id: {prop: [[t, v, ease], ...]}}: hand keys on a part group, any mode)."""
    enter = _snake(low.get("enter") or "fade")
    if enter not in ENTERS:
        errs.append(f"animate.enter: {low.get('enter')!r}: one of {', '.join(ENTERS)}")
    elif enter != "fade" and mode != "build":
        errs.append(f"animate.enter works with mode build (this is {mode})")
    out["enter"] = enter
    ex = low.get("exit")
    ex = "none" if ex in (None, False, "") else _snake(ex) if ex is not True else "fade"
    if ex not in EXITS:
        errs.append(f"animate.exit: {low.get('exit')!r}: one of {', '.join(EXITS)}")
    elif ex != "none" and mode != "build":
        errs.append(f"animate.exit works with mode build (this is {mode})")
    out["exit"] = ex
    keys = low.get("keys")
    if keys in (None, "", {}):
        out["keys"] = {}
        return
    if not isinstance(keys, dict):
        errs.append('animate.keys: {"<part id>": {"y": [[0, 40], [0.6, 0, "back"]]}} (part ids: the card\'s '
                    "group ids, e.g. item-b1, item-2)")
        out["keys"] = {}
        return
    clean: Dict[str, Dict[str, Any]] = {}
    for pid, props in list(keys.items())[:60]:
        if not isinstance(props, dict) or not props:
            errs.append(f"animate.keys.{pid}: {{prop: [[t, value], ...]}} with props {', '.join(KEY_PROPS)}")
            continue
        for prop, track in props.items():
            if prop not in KEY_PROPS:
                errs.append(f"animate.keys.{pid}.{prop}: one of {', '.join(KEY_PROPS)}")
            elif not (isinstance(track, list) and track and all(isinstance(k_, list) and len(k_) in (2, 3)
                                                                and isinstance(k_[0], (int, float)) for k_ in track)):
                errs.append(f"animate.keys.{pid}.{prop}: [[t, value], [t, value, ease], ...]")
            else:
                clean.setdefault(str(pid).lstrip("#"), {})[prop] = [list(k_) for k_ in track]
    out["keys"] = clean


def _motion(plan: "_Plan", opts: Dict[str, Any], shapes_by_pid, k: float, parts_map) -> None:
    """Entrance styles, staggered exit and hand keys on the planned part groups."""
    d_in, off = 0.45, 22 * k
    enter, ex = opts.get("enter") or "fade", opts.get("exit") or "none"

    def centre(pid):
        b = _union([shape_bbox(s_) for s_ in shapes_by_pid.get(pid, [])])
        return (_r((b[0] + b[2]) / 2 * k), _r((b[1] + b[3]) / 2 * k)) if b else None
    hide = plan.hide
    if enter != "fade":
        for pid, t0 in plan.starts.items():
            g = plan.group.get(pid)
            if g is None:
                continue
            if enter in ("rise", "drop", "slide"):
                axis = "x" if enter == "slide" else "y"
                o = -off if enter in ("drop", "slide") else off
                g[axis] = ([[0, _r(o)]] if not hide else [[0, 0], [hide, 0], [hide + 0.01, _r(o)]]) + \
                    [[round(t0, 3), _r(o)], [round(t0 + d_in, 3), 0, "expo"]]
            else:
                c_ = centre(pid)
                if c_:
                    plan.origin[pid] = c_
                g["scale"] = ([[0, 0.82]] if not hide else [[0, 1], [hide, 1], [hide + 0.01, 0.82]]) + \
                    [[round(t0, 3), 0.82], [round(t0 + d_in, 3), 1, "back"]]
    if ex != "none" and plan.starts:
        order = sorted(plan.starts, key=lambda p_: plan.starts[p_])
        end = plan.duration
        stag = min(0.08, 0.8 / max(1, len(order)))
        d_out = 0.35
        for i, pid in enumerate(order):
            g = plan.group.get(pid)
            if g is None:
                continue
            te = round(end + i * stag, 3)
            g["opacity"] = [k_ for k_ in g.get("opacity", [[0, 1]]) if k_[0] < te] + [[te, 1], [round(te + d_out, 3), 0, "in"]]
            if ex in ("rise", "drop", "slide"):
                axis = "x" if ex == "slide" else "y"
                o = off if ex in ("drop", "slide") else -off
                track = [k_ for k_ in g.get(axis, [[0, 0]]) if k_[0] < te]
                g[axis] = track + [[te, 0], [round(te + d_out, 3), _r(o), "in"]]
            elif ex == "pop":
                c_ = centre(pid)
                if c_:
                    plan.origin.setdefault(pid, c_)
                track = [k_ for k_ in g.get("scale", [[0, 1]]) if k_[0] < te]
                g["scale"] = track + [[te, 1], [round(te + d_out, 3), 0.85, "in"]]
        plan.duration = end + stag * (len(order) - 1) + d_out + 0.25
    keys = opts.get("keys") or {}
    if keys:
        ids = {part_id(p_): p_ for p_ in plan.group}
        missing = [i for i in keys if i not in ids]
        if missing:
            raise VisualError(f"animate.keys: no part {', '.join(missing[:4])} in this card; part ids: "
                              + ", ".join(list(ids)[:30]))
        last = plan.duration
        for gid, props in keys.items():
            pid = ids[gid]
            plan.group[pid].update(copy.deepcopy(props))
            if any(p_ in props for p_ in ("scale", "scale_x", "scale_y", "rotate")) and pid not in plan.origin:
                c_ = centre(pid)
                if c_:
                    plan.origin[pid] = c_
            last = max([last] + [float(k_[0]) for tr in props.values() for k_ in tr])
        plan.duration = max(plan.duration, last + 0.3)


# ── canvas shape -> scene elements ────────────────────────────────────────

def _r(v: float) -> float:
    return round(float(v), 2)


def _d_points(pts: Sequence[Tuple[float, float]], k: float, closed: bool = False) -> str:
    d = "M" + " L".join(f"{_r(x * k)} {_r(y * k)}" for x, y in pts)
    return d + (" Z" if closed else "")


def _d_runs(runs: Sequence[Sequence[Tuple[float, float]]], k: float) -> str:
    return " ".join(_d_points(r, k) for r in runs if len(r) >= 2)


def _wedge_d(d: Dict, k: float) -> str:
    from src.gallery.visuals.canvas import _polar
    cx, cy, ro, ri, a0, a1 = d["cx"], d["cy"], d["ro"], d["ri"], d["a0"], d["a1"]
    if a1 - a0 >= 2 * math.pi - 1e-6:
        a1 = a0 + 2 * math.pi - 1e-4
    large = 1 if a1 - a0 > math.pi else 0
    p0, p1 = _polar(cx, cy, ro, a0), _polar(cx, cy, ro, a1)
    s = (f"M{_r(p0[0] * k)} {_r(p0[1] * k)} A{_r(ro * k)} {_r(ro * k)} 0 {large} 1 "
         f"{_r(p1[0] * k)} {_r(p1[1] * k)}")
    if ri > 0:
        q1, q0 = _polar(cx, cy, ri, a1), _polar(cx, cy, ri, a0)
        s += (f" L{_r(q1[0] * k)} {_r(q1[1] * k)} A{_r(ri * k)} {_r(ri * k)} 0 {large} 0 "
              f"{_r(q0[0] * k)} {_r(q0[1] * k)} Z")
    else:
        s += f" L{_r(cx * k)} {_r(cy * k)} Z"
    return s


def stroke_points(shape) -> List[Tuple[float, float]]:
    """Centre line of a stroke shape (polyline / bezier), canvas coords; [] otherwise."""
    from src.gallery.visuals.canvas import _bezier_points
    if shape.kind == "polyline":
        return list(shape.data["points"])
    if shape.kind == "bezier":
        return _bezier_points(shape.data["segs"], 12)
    return []


def _paint(v: Optional[str]) -> str:
    return v if v else "none"


def elements(shape, k: float, split_lines: bool = False) -> List[Dict[str, Any]]:
    """Scene elements drawing ``shape`` (scaled by ``k``). ``split_lines``: polylines as line segments and
    part-rounded rects as two rects (so they can grow)."""
    from src.gallery.visuals.canvas import _dash_segments, _rounded_path
    d, kind = shape.data, shape.kind
    sw = _r((d.get("sw") or 1) * k)
    if kind == "rect":
        x, y, w, h, r = d["x"], d["y"], d["w"], d["h"], d.get("r") or 0
        out = []
        dash = d.get("dash") if d.get("stroke") else None
        partial = bool(d.get("corners")) and r > 0 and not all(d["corners"])
        if partial and split_lines and not d.get("stroke"):
            tl, tr, br, bl = d["corners"]
            out.append({"type": "rect", "x": _r(x * k), "y": _r(y * k), "w": _r(w * k), "h": _r(h * k),
                        "r": _r(r * k), "fill": _paint(d.get("fill")), "_grow": (x, y, w, h)})
            if tl and tr:
                sq = (x, y + r, w, h - r)
            elif bl and br:
                sq = (x, y, w, h - r)
            elif tr and br:
                sq = (x, y, w - r, h)
            else:
                sq = (x + r, y, w - r, h)
            if sq[2] > 0 and sq[3] > 0:
                out.append({"type": "rect", "x": _r(sq[0] * k), "y": _r(sq[1] * k), "w": _r(sq[2] * k),
                            "h": _r(sq[3] * k), "fill": _paint(d.get("fill")), "_grow": sq})
            return out
        if partial:
            out.append({"type": "path", "d": _rounded_path(x * k, y * k, w * k, h * k, r * k, d["corners"]),
                        "fill": _paint(d.get("fill")), "stroke": _paint(None if dash else d.get("stroke")),
                        "stroke_width": sw})
        else:
            el = {"type": "rect", "x": _r(x * k), "y": _r(y * k), "w": _r(w * k), "h": _r(h * k), "r": _r(r * k),
                  "fill": _paint(d.get("fill")), "_grow": (x, y, w, h)}
            if d.get("stroke") and not dash:
                el.update(stroke=d["stroke"], stroke_width=sw)
            out.append(el)
        if dash:
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
            out.append({"type": "path", "d": _d_runs(_dash_segments(pts, dash), k), "stroke": d["stroke"],
                        "stroke_width": sw})
        return out
    if kind in ("polyline", "bezier"):
        pts = stroke_points(shape)
        if d.get("dash"):
            return [{"type": "path", "d": _d_runs(_dash_segments(pts, d["dash"]), k), "stroke": d["stroke"],
                     "stroke_width": sw, "_link": True}]
        if split_lines and len(pts) >= 2:
            return [{"type": "line", "x": _r(a[0] * k), "y": _r(a[1] * k), "x2": _r(b[0] * k), "y2": _r(b[1] * k),
                     "stroke": d["stroke"], "stroke_width": sw, "_seg": (a, b)} for a, b in zip(pts, pts[1:])]
        if kind == "bezier":
            segs = d["segs"]
            s = f"M{_r(segs[0][0][0] * k)} {_r(segs[0][0][1] * k)}"
            for _p1, c1, c2, p2 in segs:
                s += (f" C{_r(c1[0] * k)} {_r(c1[1] * k)} {_r(c2[0] * k)} {_r(c2[1] * k)} "
                      f"{_r(p2[0] * k)} {_r(p2[1] * k)}")
            return [{"type": "path", "d": s, "stroke": d["stroke"], "stroke_width": sw, "_link": True}]
        return [{"type": "path", "d": _d_points(pts, k), "stroke": d["stroke"], "stroke_width": sw, "_link": True}]
    if kind == "polygon":
        el = {"type": "path", "d": _d_points(d["points"], k, True), "fill": _paint(d.get("fill"))}
        if d.get("stroke"):
            el.update(stroke=d["stroke"], stroke_width=sw)
        return [el]
    if kind == "circle":
        el = {"type": "circle", "anchor": "centre", "x": _r(d["cx"] * k), "y": _r(d["cy"] * k), "r": _r(d["r"] * k),
              "fill": _paint(d.get("fill")), "_c": (d["cx"], d["cy"])}
        if d.get("stroke"):
            el.update(stroke=d["stroke"], stroke_width=sw)
        return [el]
    if kind == "wedge":
        return [{"type": "path", "d": _wedge_d(d, k), "fill": _paint(d.get("fill"))}]
    if kind == "text":
        return [{"type": "text", "x": _r(d["x"] * k), "y": _r(d["y"] * k), "text": d["s"], "size": _r(d["size"] * k),
                 "weight": int(d["weight"]), "anchor": U.word_for_text(d["anchor"], "baseline"), "colour": d["fill"], "font": d["family"]}]
    return []


def shape_bbox(shape) -> Optional[Tuple[float, float, float, float]]:
    d, kind = shape.data, shape.kind
    if kind == "rect":
        return d["x"], d["y"], d["x"] + d["w"], d["y"] + d["h"]
    if kind == "circle":
        return d["cx"] - d["r"], d["cy"] - d["r"], d["cx"] + d["r"], d["cy"] + d["r"]
    if kind in ("polyline", "polygon", "bezier"):
        pts = d["points"] if kind != "bezier" else stroke_points(shape)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)
    if kind == "wedge":
        return d["cx"] - d["ro"], d["cy"] - d["ro"], d["cx"] + d["ro"], d["cy"] + d["ro"]
    if kind == "text":
        w = T.measure(d["s"], d["size"], d["weight"], d["family"])
        x0 = d["x"] - (w if d["anchor"] == "end" else w / 2 if d["anchor"] == "middle" else 0)
        return x0, d["y"] - d["size"], x0 + w, d["y"] + d["size"] * 0.3
    return None


def _union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _resample(pts: Sequence[Tuple[float, float]], n: int) -> List[Tuple[float, float]]:
    """``n`` points evenly spaced by arc length."""
    pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
    if len(pts) < 2:
        return list(pts) * n if pts else []
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    total = sum(seg) or 1.0
    out, j, acc = [], 0, 0.0
    for i in range(n):
        target = total * i / (n - 1)
        while j < len(seg) - 1 and acc + seg[j] < target:
            acc += seg[j]
            j += 1
        u = (target - acc) / seg[j] if seg[j] else 0.0
        u = max(0.0, min(1.0, u))
        a, b = pts[j], pts[j + 1]
        out.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    return out


def _keys(pairs: Sequence[Tuple[float, Any]], ease: str = "") -> List[List[Any]]:
    """Sorted keys, same-time duplicates dropped (last wins), negative times clipped."""
    by_t: Dict[float, Any] = {}
    for t, v in pairs:
        by_t[round(max(0.0, t), 3)] = v
    out = []
    for t in sorted(by_t):
        out.append([t, by_t[t], ease] if ease else [t, by_t[t]])
    return out


# ── compile ───────────────────────────────────────────────────────────────

def _scale_for(w: float, h: float, want: float = 1.0) -> float:
    """Canvas -> scene scale: ``want``  within the scene limits."""
    from src import constants as c
    k = min(max(1.0, want), c.VISUAL_SCENE_MAX_SIDE / w, c.VISUAL_SCENE_MAX_SIDE / h,
            math.sqrt(c.VISUAL_SCENE_MAX_PIXELS / (w * h)))
    while k > 0.1 and round(w * k) * round(h * k) > c.VISUAL_SCENE_MAX_PIXELS:
        k -= 0.5 / max(w, h)
    return max(0.1, k)


@dataclass
class _Plan:
    duration: float
    group: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    origin: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    extra: List[Dict[str, Any]] = field(default_factory=list)
    fps: Optional[float] = None
    starts: Dict[str, float] = field(default_factory=dict)
    hide: float = 1.25
    poster: Optional[float] = None


def _ranks(parts: List[Part], together: bool) -> Dict[str, int]:
    steps = sorted({p.step for p in parts})
    idx = {s: i for i, s in enumerate(steps)}
    return {p.pid: 0 if together else idx[p.step] for p in parts}


def _fit_slot(slot: float, fixed: float, n: int, opts) -> float:
    from src import constants as c
    if opts.get("duration"):
        slot = max(0.05, (opts["duration"] - fixed) / max(1, n))
    cap = float(c.VISUAL_SCENE_MAX_DURATION) - 0.05
    if fixed + slot * n > cap:
        slot = max(0.05, (cap - fixed) / max(1, n))
    return slot


def _plan_build(parts: List[Part], opts, elems_by_pid) -> _Plan:
    lead, out, gap = 0.9, 0.35, 0.3
    bare = (opts.get("enter") or "fade") != "fade" or (opts.get("exit") or "none") != "none"
    if bare:
        lead, out, gap = 0.0, 0.0, 0.15
    start = lead + out + gap
    hold = opts["hold"] if opts["hold"] is not None else 1.6
    ranks = _ranks(parts, opts["order"] == "together")
    n = max(ranks.values(), default=0) + 1
    slot = _fit_slot(opts["step"] or 0.55, start + hold + 0.4, n, opts)
    fade = min(0.4, slot * 0.9)
    plan = _Plan(duration=0)
    last = start
    for p in parts:
        t0 = start + ranks[p.pid] * slot
        plan.starts[p.pid] = t0
        draw = fade * (2.2 if p.link else 1)
        first = [(0, 0)] if bare else [(0, 1), (lead, 1), (lead + out, 0)]
        plan.group[p.pid] = {"opacity": _keys(first + [(t0, 0), (t0 + (0.12 if p.link else fade), 1)])}
        if p.link:
            for el in elems_by_pid.get(p.pid, []):
                if el.get("_link") or el["type"] == "line":
                    el["animate"] = {"reveal": _keys(([(0, 0)] if bare else [(0, 1), (lead + out, 1), (lead + out + 0.01, 0)])
                                                     + [(t0, 0), (t0 + draw, 1)])}
                elif el["type"] in ("path", "text", "rect"):
                    el["animate"] = {"opacity": _keys(([(0, 0)] if bare else [(0, 1), (lead + out, 1), (lead + out + 0.01, 0)])
                                                      + [(t0 + draw * 0.8, 0), (t0 + draw, 1)])}
        last = max(last, t0 + draw)
    plan.duration = last + hold
    if bare:
        plan.hide, plan.poster = 0.0, round(last + min(hold, 0.6) * 0.5, 3)
    return plan


def _plan_flow(parts: List[Part], opts, elems_by_pid, shapes_by_pid, k, colour) -> _Plan:
    links = [p for p in parts if p.link]
    ranks = _ranks(links, opts["order"] == "together")
    n = max(ranks.values(), default=0) + 1
    hold = opts["hold"] if opts["hold"] is not None else 0.6
    travel = _fit_slot(opts["step"] or 0.9, 0.4 + hold, n, opts)
    gap = travel * (1.0 if opts["step"] or opts["duration"] else 0.8)
    plan = _Plan(duration=0)
    last = 0.4
    for p in links:
        path = []
        for s in shapes_by_pid.get(p.pid, []):
            pts = stroke_points(s)
            if len(pts) >= 2 and _length(pts) > _length(path):
                path = pts
        if len(path) < 2:
            continue
        t0 = 0.4 + ranks[p.pid] * gap
        t1 = t0 + travel
        m = max(2, min(24, int(_length(path) / 12) + 2))
        pts = _resample(path, m)
        times = [t0 + travel * i / (m - 1) for i in range(m)]
        fade = min(0.12, travel / 4)
        plan.extra.append({"type": "circle", "anchor": "centre", "x": _r(pts[0][0] * k), "y": _r(pts[0][1] * k), "r": _r(5 * k),
                           "fill": colour, "stroke": "bg", "stroke_width": _r(1.5 * k), "animate": {
                               "x": _keys([(t, _r(q[0] * k)) for t, q in zip(times, pts)], "linear"),
                               "y": _keys([(t, _r(q[1] * k)) for t, q in zip(times, pts)], "linear"),
                               "opacity": _keys([(0, 0), (t0, 0), (t0 + fade, 1), (t1 - fade, 1), (t1, 0)])}})
        for el in elems_by_pid.get(p.pid, []):
            prop = "stroke" if el.get("stroke") not in (None, "none") else "fill" if el["type"] == "path" else ""
            if prop and el.get(prop) not in (None, "none"):
                base = el[prop]
                el["animate"] = {prop: _keys([(0, base), (t0, base), (t0 + fade, colour), (t1, colour),
                                              (t1 + 0.3, base)])}
        last = max(last, t1 + 0.3)
    plan.duration = last + hold
    return plan


def _length(pts) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])) if len(pts) > 1 else 0.0


def _plan_highlight(parts: List[Part], opts, shapes_by_pid, k, colour) -> _Plan:
    focus = sorted([p for p in parts if p.focus], key=lambda p: (p.step, p.order))
    n = len(focus)
    lead, fade, dim = 0.7, 0.2, 0.3
    hold = opts["hold"] if opts["hold"] is not None else 1.0
    slot = _fit_slot(opts["step"] or 1.0, lead + fade + hold, n, opts)
    end = lead + n * slot
    plan = _Plan(duration=end + fade + hold)
    for j, p in enumerate(focus):
        a, b = lead + j * slot, lead + (j + 1) * slot
        keys = [(0, 1), (lead, 1)]
        if j == 0:
            keys += [(b, 1), (b + fade, dim)]
        else:
            keys += [(lead + fade, dim), (a, dim), (a + fade, 1), (b, 1)]
            if j < n - 1:
                keys += [(b + fade, dim)]
        if j < n - 1:
            keys += [(end, dim), (end + fade, 1)]
        plan.group[p.pid] = {"opacity": _keys(keys)}
        box = _union([shape_bbox(s) for s in shapes_by_pid.get(p.pid, [])])
        if box:
            pad = 5
            plan.extra.append({"type": "rect", "x": _r((box[0] - pad) * k), "y": _r((box[1] - pad) * k),
                               "w": _r((box[2] - box[0] + 2 * pad) * k), "h": _r((box[3] - box[1] + 2 * pad) * k),
                               "r": _r(8 * k), "fill": "none", "stroke": colour, "stroke_width": _r(2.5 * k),
                               "animate": {"opacity": _keys([(0, 0), (a, 0), (a + fade, 1), (b, 1),
                                                             (b + fade, 0)])}})
    return plan


def _plan_grow(parts: List[Part], opts, elems_by_pid, k) -> _Plan:
    lead, out, gap = 0.9, 0.3, 0.25
    start = lead + out + gap
    hold = opts["hold"] if opts["hold"] is not None else 1.6
    growers = [p for p in parts if p.meta.get("grow")]
    ranks = _ranks(growers, opts["order"] == "together")
    n = max(ranks.values(), default=0) + 1
    grow = opts["step"] or 1.1
    stagger = min(0.12, 1.0 / max(1, n))
    if opts["duration"]:
        grow = max(0.2, opts["duration"] - start - hold - stagger * (n - 1))
    plan = _Plan(duration=0)
    last = start
    for p in growers:
        t0 = start + ranks[p.pid] * stagger
        t1 = t0 + grow
        u = [(0, 1.0), (lead, 1.0), (lead + out, 0.0), (t0, 0.0), (t1, 1.0)]
        axis = p.meta["grow"]
        base = p.meta.get("base", 0.0)
        if axis == "radial":
            cx, cy = p.meta["centre"]
            plan.group[p.pid] = {"scale": _keys([(t, v) for t, v in u])}
            plan.origin[p.pid] = (_r(cx * k), _r(cy * k))
        for el in elems_by_pid.get(p.pid, []):
            if axis == "radial":
                break
            if el["type"] == "rect" and "_grow" in el:
                x, y, w, h = el["_grow"]
                if axis == "y":
                    el["animate"] = {"scale_y": _keys([(t, v) for t, v in u])}
                    el["origin"] = [_r((x + w / 2) * k), _r(base * k)]
                else:
                    el["animate"] = {"scale_x": _keys([(t, v) for t, v in u])}
                    el["origin"] = [_r(base * k), _r((y + h / 2) * k)]
            elif el["type"] == "line" and "_seg" in el and axis == "y":
                (_, ya), (_, yb) = el["_seg"]
                el["animate"] = {"y": _keys([(t, _r((base + (ya - base) * v) * k)) for t, v in u]),
                                 "y2": _keys([(t, _r((base + (yb - base) * v) * k)) for t, v in u])}
            elif el["type"] == "circle" and "_c" in el and axis == "y":
                cy = el["_c"][1]
                el["animate"] = {"y": _keys([(t, _r((base + (cy - base) * v) * k)) for t, v in u]),
                                 "opacity": _keys([(0, 1), (lead, 1), (lead + out, 0), (t0, 0), (t0 + 0.15, 1)])}
            else:
                el["animate"] = {"opacity": _keys([(0, 1), (lead, 1), (lead + out, 0), (t1 - 0.2, 0), (t1, 1)])}
        last = max(last, t1)
    plan.duration = last + hold
    return plan


def _strip(el: Dict[str, Any]) -> Dict[str, Any]:
    return {k_: v for k_, v in el.items() if not k_.startswith("_")}


def compile_scene(canvas, opts: Dict[str, Any], template: str, palette, title: str = "",
                  alt: str = "", scale: float = 1.0) -> Dict[str, Any]:
    """Finished template canvas -> scene spec dict (absolute coords, hex colours)."""
    from src import constants as c
    from src.gallery.visuals.scene import TOKENS, resolve_colour
    mode = opts["mode"]
    parts_map = parts_of(canvas)
    k = _scale_for(canvas.width, canvas.height, scale)
    colour = opts.get("colour") or "accent"
    if not re.match(r"^#[0-9a-fA-F]{6}$", colour):
        colour = resolve_colour(palette, colour) if colour in TOKENS else None
        if colour is None:
            raise VisualError(f"animate.colour {opts.get('colour')!r}: a theme token (accent, accent2, good, bad, "
                              "warn, s1-s8) or #rrggbb")
    split = mode == "grow"
    runs: List[Tuple[Optional[str], List[Dict[str, Any]]]] = []
    elems_by_pid: Dict[str, List[Dict[str, Any]]] = {}
    shapes_by_pid: Dict[str, List[Any]] = {}
    for s in canvas.shapes:
        pid = s.data.get("_part")
        if pid not in parts_map:
            pid = None
        els = elements(s, k, split_lines=split and pid is not None and bool(parts_map[pid].meta.get("grow")))
        els = [e for e in els if e["type"] != "path" or e.get("d")]
        if pid:
            elems_by_pid.setdefault(pid, []).extend(els)
            shapes_by_pid.setdefault(pid, []).append(s)
        if runs and runs[-1][0] == pid:
            runs[-1][1].extend(els)
        else:
            runs.append((pid, list(els)))
    used = [p for p in parts_map.values() if p.pid in shapes_by_pid]
    if mode == "flow":
        used_links = [p for p in used if p.link]
        if not used_links:
            raise VisualError(f"animate=flow needs arrows or links; this {template} has none. Use build or highlight.")
        plan = _plan_flow(used, opts, elems_by_pid, shapes_by_pid, k, colour)
    elif mode == "highlight":
        if not [p for p in used if p.focus]:
            raise VisualError(f"animate=highlight found nothing to light up in this {template}. Use build.")
        plan = _plan_highlight(used, opts, shapes_by_pid, k, colour)
    elif mode == "grow":
        if not [p for p in used if p.meta.get("grow")]:
            raise VisualError(f"animate=grow found no bars, lines or slices in this {template}. Use build.")
        plan = _plan_grow(used, opts, elems_by_pid, k)
    else:
        if not used:
            raise VisualError(f"animate=build found no parts in this {template}.")
        plan = _plan_build(used, opts, elems_by_pid)
    _motion(plan, opts, shapes_by_pid, k, parts_map)
    out_els: List[Dict[str, Any]] = []
    seen: Dict[str, int] = {}
    for pid, els in runs:
        item = _item_name(pid, parts_map)
        if pid and pid in plan.group:
            n = seen[pid] = seen.get(pid, 0) + 1
            g = {"type": "group", "id": part_id(pid) + (f"-{n}" if n > 1 else ""),
                 "children": [_strip(e) for e in els], "animate": plan.group[pid], "_item": item}
            if pid in plan.origin:
                g["origin"] = list(plan.origin[pid])
            out_els.append(g)
        else:
            out_els.extend({**_strip(e), "_item": item} if item else _strip(e) for e in els)
    out_els.extend(plan.extra)
    w, h = int(round(canvas.width * k)), int(round(canvas.height * k))
    out_els = ground(canvas, w, h) + out_els
    duration = min(float(c.VISUAL_SCENE_MAX_DURATION), round(plan.duration, 2))
    fps = opts.get("fps") or c.VISUAL_SCENE_DEFAULT_FPS
    fps = min(fps, c.VISUAL_SCENE_MAX_FRAMES / max(duration, 0.1))
    work = getattr(c, "VISUAL_SCENE_MAX_WORK_PIXELS", None)
    if work:
        fps = min(fps, work / (w * h * max(duration, 0.1)))
    fps = max(1, math.floor(fps))
    return {"width": max(c.VISUAL_SCENE_MIN_SIDE, w), "height": max(c.VISUAL_SCENE_MIN_SIDE, h),
            "background": canvas.background, "font": canvas.family, "fps": fps, "duration": duration,
            "loop": opts["loop"], "title": title, "alt": alt, "elements": out_els,
            "_compiled": True,
            **({"poster": min(plan.poster, duration)} if plan.poster is not None else {})}


def _item_name(pid: Optional[str], parts_map: Dict[str, "Part"]) -> str:
    """SVG tag of a part: ``<kind>:<name>`` (series / category / slice as the call named it), else the part id; ""
    for untagged shapes."""
    if not pid:
        return ""
    p = parts_map.get(pid)
    if p is None:
        return part_id(pid)
    name = str(p.meta.get("name") or "")[:80]
    if name:
        return f"{p.kind}:{name}"
    key = pid.split(":", 1)[1] if ":" in pid else ""
    return pid[:80] if key and not (key.isdigit() and len(key) > 6) else p.kind


def ground(canvas, w: int, h: int) -> List[Dict[str, Any]]:
    """A look's gradient / radial page ground (``Canvas.gradient``) as a scene element."""
    g = getattr(canvas, "gradient", None)
    if not g:
        return []
    el = {"type": "gradient", "x": 0, "y": 0, "w": w, "h": h, "stops": list(g["stops"]),
          "shape": "radial" if g.get("kind") == "radial" else "linear"}
    if g.get("angle") is not None:
        el["direction"] = float(g["angle"])
    if g.get("cx") is not None or g.get("cy") is not None:
        el["centre"] = {"anchor": "top_left", "dx": float(g.get("cx", 0.5)) * w, "dy": float(g.get("cy", 0.5)) * h}
    if g.get("spread") is not None:
        el["spread"] = float(g["spread"])
    return [el]


def part_id(pid: str) -> str:
    """Scene element id of a part (``item:b2`` -> ``item-b2``): the key a storyboard placement keeps."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(pid))[:60]


def compile_still(canvas, title: str = "", alt: str = "", scale: float = 1.0) -> Dict[str, Any]:
    """Finished template canvas -> still scene spec (same drawing, no motion): each tagged part one group (id =
    ``part_id``; ``stagger: 0`` keeps it whole on the Adjust board), the rest as drawn. For frame effects
    and storyboard layouts on cards."""
    from src import constants as c
    parts_map = parts_of(canvas)
    k = _scale_for(canvas.width, canvas.height, scale)
    runs: List[Tuple[Optional[str], List[Dict[str, Any]]]] = []
    for s in canvas.shapes:
        pid = s.data.get("_part")
        pid = pid if pid in parts_map else None
        els = [e for e in elements(s, k) if e["type"] != "path" or e.get("d")]
        if runs and runs[-1][0] == pid:
            runs[-1][1].extend(els)
        else:
            runs.append((pid, list(els)))
    out_els: List[Dict[str, Any]] = []
    seen: Dict[str, int] = {}
    for pid, els in runs:
        if pid and els:
            n = seen[pid] = seen.get(pid, 0) + 1
            gid = part_id(pid) + (f"-{n}" if n > 1 else "")
            out_els.append({"type": "group", "id": gid, "stagger": 0, "children": [_strip(e) for e in els]})
        else:
            out_els.extend(_strip(e) for e in els)
    w, h = int(round(canvas.width * k)), int(round(canvas.height * k))
    return {"width": max(c.VISUAL_SCENE_MIN_SIDE, w), "height": max(c.VISUAL_SCENE_MIN_SIDE, h),
            "background": canvas.background, "font": canvas.family, "title": title, "alt": alt,
            "elements": ground(canvas, w, h) + out_els, "_compiled": True}


def render_canvas(canvas, opts, template: str, palette, *, theme: str, style: str, fmt: str, title: str,
                  alt: str):
    """Compile and render through the scene engine; -> Visual (template name kept)."""
    from src.gallery.visuals import render as _render
    spec = compile_scene(canvas, opts, template, palette, title=title, alt=alt)
    try:
        v = _render("scene", spec, theme=theme, fmt=fmt, style=style)
    except VisualError as exc:
        msg = str(exc).split("\n\nExpected:")[0]
        raise VisualError(f"animate={opts['mode']} could not render this {template}: {msg[:1200]}\n"
                          "Fix: fewer items, a shorter step / duration, lower fps, or drop animate for a still.")
    v.template = template
    v.ignored = []
    v.notes = [n for n in v.notes if "duration raised" not in n]
    return v
