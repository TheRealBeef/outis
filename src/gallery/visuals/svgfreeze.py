"""An animated SVG drawn at a time t as a static SVG.

    Frozen(svg).at(t) -> str     the file as it plays at t seconds: animated values written as plain values
    Frozen.duration              one play of the file (s); ``plays`` = its play count (math.inf = loops)
    Frozen.inexact               what is not drawn exactly, named (empty = exact)
    freeze(svg, t) -> str
    raster_inside(svg) -> (bytes, fmt) | None   the WebP / PNG an SVG item carries (vector.wrap_raster)

Rasterisers without CSS animation or SMIL (rsvg-convert, thumbnails) draw the file's static state. This module
evaluates the file's own CSS (@keyframes with the cascade: selectors, specificity, shorthand and longhands,
per-keyframe timing functions, from / to taken from the element's base value, transform-origin and
transform-box) and SMIL (<animate>, <set>, <animateTransform>, <animateMotion>, calcMode, keySplines) at t, so
any renderer draws the delivered file as it shows at t; no re-render of the spec.
"""
from __future__ import annotations

import base64
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK = "{http://www.w3.org/1999/xlink}href"
_NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")

_PAINT = ("opacity", "fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "visibility",
          "stroke-dashoffset", "stroke-dasharray", "display", "color", "stop-color", "stop-opacity")
_GEOMETRY = ("r", "cx", "cy", "x", "y", "width", "height", "rx", "ry", "d")
_TF_PROPS = ("translate", "rotate", "scale", "transform")
_SPACE = ("transform-origin", "transform-box")
_INITIAL = {"opacity": "1", "fill-opacity": "1", "stroke-opacity": "1", "stroke-width": "1", "stroke-dashoffset": "0",
            "stroke-dasharray": "none", "fill": "#000000", "stroke": "none", "visibility": "visible",
            "display": "inline", "stop-opacity": "1", "stop-color": "#000000", "color": "#000000",
            "transform": "none", "translate": "none", "rotate": "none", "scale": "none",
            "r": "0", "cx": "0", "cy": "0", "x": "0", "y": "0", "rx": "auto", "ry": "auto"}
_DYNAMIC = {"hover", "focus", "active", "visited", "link", "focus-within", "focus-visible", "target", "checked",
            "any-link", "focus-ring", "playing", "paused"}


def _f(v: float, nd: int = 4) -> str:
    s = f"{float(v):.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


# ── CSS text ──────────────────────────────────────────────────────────────

def _blocks(css: str, at: str) -> List[Tuple[int, int, str, str]]:
    """(start, end, prelude, body) of each ``at`` block (balanced braces)."""
    out, i = [], 0
    while True:
        i = css.find(at, i)
        if i < 0:
            return out
        j = css.find("{", i)
        if j < 0:
            return out
        depth, k = 1, j + 1
        while k < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        out.append((i, k, css[i + len(at):j].strip(), css[j + 1:k - 1]))
        i = k


def _split_top(text: str, sep: str) -> List[str]:
    """``text`` split at ``sep`` outside brackets and quotes."""
    out, depth, cur, quote = [], 0, [], ""
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    out.append("".join(cur))
    return out


def _decls(body: str) -> List[Tuple[str, str]]:
    """Declarations in order, ``!important`` dropped."""
    out = []
    for part in _split_top(re.sub(r"/\*.*?\*/", "", body, flags=re.S), ";"):
        if ":" in part:
            k, v = part.split(":", 1)
            v = re.sub(r"\s*!\s*important\s*$", "", v.strip(), flags=re.I)
            if k.strip():
                out.append((k.strip().lower(), v))
    return out


def _secs(v: str) -> Optional[float]:
    m = re.fullmatch(r"\s*(-?(?:\d+\.?\d*|\.\d+))(ms|s)\s*", v or "")
    if not m:
        return None
    return float(m.group(1)) / (1000.0 if m.group(2) == "ms" else 1.0)


# ── easing ────────────────────────────────────────────────────────────────

_BEZIERS = {"ease": (0.25, 0.1, 0.25, 1.0), "ease-in": (0.42, 0.0, 1.0, 1.0), "ease-out": (0.0, 0.0, 0.58, 1.0),
            "ease-in-out": (0.42, 0.0, 0.58, 1.0)}


def _bezier(x1: float, y1: float, x2: float, y2: float, u: float) -> float:
    """y at x = u of the cubic Bezier (0,0) (1,1) (CSS cubic-bezier)."""
    if u <= 0 or u >= 1:
        return u

    def bx(s):
        return 3 * x1 * s * (1 - s) ** 2 + 3 * x2 * s * s * (1 - s) + s ** 3

    lo, hi, s = 0.0, 1.0, u
    for _ in range(40):
        s = (lo + hi) / 2
        if bx(s) < u:
            lo = s
        else:
            hi = s
    return 3 * y1 * s * (1 - s) ** 2 + 3 * y2 * s * s * (1 - s) + s ** 3


def _steps(n: int, pos: str, u: float, end: bool) -> float:
    """CSS steps(n, pos) at u (``end`` = the segment's own end reached)."""
    pos = pos.replace("jump-", "") if pos.startswith("jump-") else pos
    jumps = n + (1 if pos == "both" else -1 if pos == "none" else 0)
    jumps = max(1, jumps)
    step = math.floor(u * n + 1e-9)
    if pos in ("start", "both"):
        step += 1
    if end and u >= 1:
        step = n + (1 if pos in ("start", "both") else 0)
    step = max(0, min(step, jumps))
    return step / jumps


class _Ease:
    """A CSS timing function; ``exact`` False for forms read as linear (CSS linear() stops)."""

    def __init__(self, text: str):
        t = (text or "ease").strip().lower()
        self.text, self.exact = t, True
        self.kind, self.args = "linear", ()
        if t in _BEZIERS:
            self.kind, self.args = "bezier", _BEZIERS[t]
        elif t.startswith("cubic-bezier("):
            nums = [float(x) for x in _NUM.findall(t)]
            if len(nums) == 4:
                self.kind, self.args = "bezier", tuple(nums)
        elif t in ("step-start", "step-end"):
            self.kind, self.args = "steps", (1, "start" if t == "step-start" else "end")
        elif t.startswith("steps("):
            inner = t[6:].rstrip(")").split(",")
            try:
                n = max(1, int(float(inner[0])))
            except ValueError:
                n = 1
            self.kind, self.args = "steps", (n, inner[1].strip() if len(inner) > 1 else "end")
        elif t != "linear":
            self.exact = False

    @property
    def discrete(self) -> bool:
        return self.kind == "steps"

    def __call__(self, u: float) -> float:
        if self.kind == "bezier":
            return _bezier(*self.args, u)
        if self.kind == "steps":
            return _steps(self.args[0], self.args[1], u, False)
        return u


# ── values ────────────────────────────────────────────────────────────────

def _rgba(c: str) -> Optional[Tuple[float, float, float, float]]:
    c = (c or "").strip().lower()
    if not c or c in ("none", "currentcolor", "inherit", "transparent") or c.startswith("url("):
        return (0.0, 0.0, 0.0, 0.0) if c == "transparent" else None
    m = re.fullmatch(r"rgba?\(([^)]*)\)", c)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(1).strip()) if p]
        try:
            vals = [float(p[:-1]) * 2.55 if p.endswith("%") else float(p) for p in parts[:3]]
            a = parts[3] if len(parts) > 3 else "1"
            alpha = float(a[:-1]) / 100 if a.endswith("%") else float(a)
            return vals[0], vals[1], vals[2], alpha
        except (ValueError, IndexError):
            return None
    try:
        from PIL import ImageColor
        got = ImageColor.getrgb(c)
    except (ValueError, ImportError):
        return None
    return float(got[0]), float(got[1]), float(got[2]), (got[3] / 255.0 if len(got) > 3 else 1.0)


def _colour_text(rgba: Sequence[float]) -> str:
    r, g, b = (int(max(0, min(255, round(v)))) for v in rgba[:3])
    a = rgba[3]
    if a >= 0.9995:
        return "#" + "".join(f"{int(v):02x}" for v in (r, g, b))
    return f"rgba({int(r)},{int(g)},{int(b)},{_f(a, 3)})"


def _mix(a: str, b: str, u: float) -> str:
    """CSS-like interpolation of two declared values: numbers in the same shape, colours, transforms, else discrete
    (switch at the half). An easing that overshoots (cubic-bezier y outside 0..1) carries numbers and
    transforms past the ends, as browsers do; colours stay between them."""
    if a == b or u == 0:
        return a
    if u == 1:
        return b
    ca, cb = _rgba(a), _rgba(b)
    if ca and cb:
        w = min(1.0, max(0.0, u))
        return _colour_text([x + (y - x) * w for x, y in zip(ca, cb)])
    if _NUM.sub("#", a) == _NUM.sub("#", b):
        nb = iter(float(x) for x in _NUM.findall(b))
        return _NUM.sub(lambda m: _f(float(m.group(0)) + (next(nb) - float(m.group(0))) * u), a)
    ta, tb = _tf_list(a), _tf_list(b)
    if ta is not None and tb is not None:
        ta, tb = _tf_pair(ta, tb)
        if ta is not None:
            return " ".join(f"{fa}({', '.join(_f(x + (y - x) * u) + un for (x, un), (y, _u) in zip(na, nb))})"
                            for (fa, na), (_fb, nb) in zip(ta, tb))
    na, nbv = _NUM.findall(a), _NUM.findall(b)
    if a.strip() in ("0", "none") and len(nbv) and _NUM.sub("#", b).replace("#", "").strip() in ("", "px"):
        return _mix(re.sub(_NUM, "0", b), b, u)
    if b.strip() in ("0", "none") and len(na) and _NUM.sub("#", a).replace("#", "").strip() in ("", "px"):
        return _mix(a, re.sub(_NUM, "0", a), u)
    return a if u < 0.5 else b


_TF_FN = re.compile(r"([a-zA-Z0-9]+)\s*\(([^)]*)\)")
_IDENTITY = {"translate": 0.0, "translatex": 0.0, "translatey": 0.0, "rotate": 0.0, "scale": 1.0, "scalex": 1.0,
             "scaley": 1.0, "skewx": 0.0, "skewy": 0.0, "skew": 0.0}


def _tf_list(text: str) -> Optional[List[Tuple[str, List[Tuple[float, str]]]]]:
    """CSS / SVG transform list -> [(fn, [(number, unit)])]; [] for none; None when it is not one."""
    t = (text or "").strip()
    if t in ("", "none"):
        return []
    out, pos = [], 0
    for m in _TF_FN.finditer(t):
        if t[pos:m.start()].strip(" ,"):
            return None
        pos = m.end()
        args = []
        for tok in re.split(r"[\s,]+", m.group(2).strip()):
            if not tok:
                continue
            mm = re.fullmatch(r"(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)([a-z%]*)", tok.lower())
            if not mm:
                return None
            args.append((float(mm.group(1)), mm.group(2)))
        out.append((m.group(1).lower(), args))
    return out if not t[pos:].strip() else None


def _tf_pair(a, b):
    """Two transform lists made the same shape (``none`` = the other's identity), else (None, None)."""
    if not a and b:
        a = [(fn, [(_IDENTITY.get(fn, 0.0) if fn != "matrix" else (1.0 if i in (0, 3) else 0.0), un)
                   for i, (_v, un) in enumerate(args)]) for fn, args in b]
    if not b and a:
        b = [(fn, [(_IDENTITY.get(fn, 0.0) if fn != "matrix" else (1.0 if i in (0, 3) else 0.0), un)
                   for i, (_v, un) in enumerate(args)]) for fn, args in a]
    if len(a) != len(b) or any(fa != fb or len(na) != len(nb) for (fa, na), (fb, nb) in zip(a, b)):
        return None, None
    return a, b


def _angle(v: float, unit: str) -> float:
    return {"rad": math.degrees(v), "turn": v * 360.0, "grad": v * 0.9}.get(unit, v)


def _svg_tf(fns, box: Optional[Tuple[float, float, float, float]] = None) -> Tuple[str, bool]:
    """(SVG transform attribute text, exact) of a parsed CSS transform list (``%`` translate needs the box)."""
    parts, exact = [], True
    for fn, args in fns:
        vals = []
        for i, (v, unit) in enumerate(args):
            if unit == "%":
                if box is None:
                    exact = False
                    v = 0.0
                else:
                    v = v / 100.0 * (box[2] if (i == 0 and fn != "translatey") else box[3])
            elif unit in ("rad", "turn", "grad", "deg"):
                v = _angle(v, unit)
            elif unit not in ("", "px"):
                exact = False
            vals.append(v)
        if fn in ("translatex",):
            parts.append(f"translate({_f(vals[0])} 0)")
        elif fn == "translatey":
            parts.append(f"translate(0 {_f(vals[0])})")
        elif fn == "scalex":
            parts.append(f"scale({_f(vals[0])} 1)")
        elif fn == "scaley":
            parts.append(f"scale(1 {_f(vals[0])})")
        elif fn == "skew":
            parts.append(f"skewX({_f(vals[0])})")
            if len(vals) > 1:
                parts.append(f"skewY({_f(vals[1])})")
        elif fn in ("translate", "rotate", "scale", "skewx", "skewy", "matrix"):
            name = {"skewx": "skewX", "skewy": "skewY"}.get(fn, fn)
            parts.append(f"{name}({' '.join(_f(v) for v in vals)})")
        else:
            exact = False
    return " ".join(parts), exact


def _css_tf(svg_text: str) -> str:
    """An SVG transform attribute as CSS ``transform`` (units added)."""
    out = []
    for fn, args in _tf_list(svg_text) or []:
        nums = [a for a, _u in args]
        if fn == "translate":
            out.append(f"translate({_f(nums[0])}px, {_f(nums[1] if len(nums) > 1 else 0)}px)")
        elif fn == "rotate":
            if len(nums) == 3:
                out.append(f"translate({_f(nums[1])}px, {_f(nums[2])}px) rotate({_f(nums[0])}deg) "
                           f"translate({_f(-nums[1])}px, {_f(-nums[2])}px)")
            else:
                out.append(f"rotate({_f(nums[0])}deg)")
        elif fn == "scale":
            out.append(f"scale({_f(nums[0])}, {_f(nums[1] if len(nums) > 1 else nums[0])})")
        elif fn in ("skewx", "skewy"):
            out.append(f"{'skewX' if fn == 'skewx' else 'skewY'}({_f(nums[0])}deg)")
        elif fn == "matrix":
            out.append(f"matrix({', '.join(_f(n) for n in nums)})")
    return " ".join(out) or "none"


# ── geometry (fill-box, motion paths) ─────────────────────────────────────

def _mat(fns) -> Tuple[float, ...]:
    """Affine matrix (a, b, c, d, e, f) of an SVG transform attribute's parsed list."""
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for fn, args in fns:
        v = [a for a, _u in args]
        if fn == "translate":
            n = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif fn == "scale":
            n = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif fn == "rotate":
            a = math.radians(v[0])
            cx, cy = (v[1], v[2]) if len(v) == 3 else (0, 0)
            ca, sa = math.cos(a), math.sin(a)
            n = (ca, sa, -sa, ca, cx - ca * cx + sa * cy, cy - sa * cx - ca * cy)
        elif fn == "skewx":
            n = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif fn == "skewy":
            n = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        elif fn == "matrix" and len(v) == 6:
            n = tuple(v)
        else:
            continue
        a, b, c, d, e, f = m
        m = (a * n[0] + c * n[1], b * n[0] + d * n[1], a * n[2] + c * n[3], b * n[2] + d * n[3],
             a * n[4] + c * n[5] + e, b * n[4] + d * n[5] + f)
    return m


def _apply(m, pts):
    return [(m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x, y in pts]


def path_points(d: str, per_curve: int = 16) -> List[List[Tuple[float, float]]]:
    """Subpaths of an SVG path ``d`` as point lists (curves sampled, arcs by their end points and centre arc)."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|" + _NUM.pattern, d or "")
    subs: List[List[Tuple[float, float]]] = []
    cur: List[Tuple[float, float]] = []
    x = y = sx = sy = 0.0
    last_c = None
    cmd, i = "", 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def bez(p0, ps):
        out = []
        n = len(ps)
        for k in range(1, per_curve + 1):
            s = k / per_curve
            if n == 2:
                (x1, y1), (x2, y2) = ps
                out.append(((1 - s) ** 2 * p0[0] + 2 * (1 - s) * s * x1 + s * s * x2,
                            (1 - s) ** 2 * p0[1] + 2 * (1 - s) * s * y1 + s * s * y2))
            else:
                (x1, y1), (x2, y2), (x3, y3) = ps
                out.append(((1 - s) ** 3 * p0[0] + 3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3 * x3,
                            (1 - s) ** 3 * p0[1] + 3 * (1 - s) ** 2 * s * y1 + 3 * (1 - s) * s * s * y2 + s ** 3 * y3))
        return out

    while i < len(toks):
        if re.fullmatch(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    cur.append((sx, sy))
                x, y = sx, sy
                last_c = None
                continue
        if not cmd or cmd in "Zz":
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        try:
            if c == "M":
                x, y = num() + ox, num() + oy
                if cur:
                    subs.append(cur)
                cur = [(x, y)]
                sx, sy = x, y
                cmd = "l" if rel else "L"
                last_c = None
            elif c == "L":
                x, y = num() + ox, num() + oy
                cur.append((x, y))
                last_c = None
            elif c == "H":
                x = num() + (ox if rel else 0.0)
                cur.append((x, y))
                last_c = None
            elif c == "V":
                y = num() + (oy if rel else 0.0)
                cur.append((x, y))
                last_c = None
            elif c in "CS":
                if c == "C":
                    p1 = (num() + ox, num() + oy)
                else:
                    p1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
                p2 = (num() + ox, num() + oy)
                p3 = (num() + ox, num() + oy)
                cur += bez((x, y), [p1, p2, p3])
                last_c = p2
                x, y = p3
            elif c in "QT":
                if c == "Q":
                    p1 = (num() + ox, num() + oy)
                else:
                    p1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
                p2 = (num() + ox, num() + oy)
                cur += bez((x, y), [p1, p2])
                last_c = p1
                x, y = p2
            elif c == "A":
                rx, ry, rot, large, sweep = num(), num(), num(), num(), num()
                ex, ey = num() + ox, num() + oy
                cur += _arc_points((x, y), (ex, ey), rx, ry, rot, bool(large), bool(sweep), per_curve)
                x, y = ex, ey
                last_c = None
            else:
                i += 1
        except (IndexError, ValueError):
            break
        if not cur:
            cur = [(x, y)]
    if cur:
        subs.append(cur)
    return subs


def _arc_points(p0, p1, rx, ry, rot, large, sweep, n):
    """Points along an SVG elliptical arc (endpoint parameterisation, SVG 1.1 F.6.5)."""
    (x1, y1), (x2, y2) = p0, p1
    if rx == 0 or ry == 0 or (x1, y1) == (x2, y2):
        return [p1]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(rot)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    out = []
    for k in range(1, n + 1):
        t = t1 + dt * k / n
        out.append((cx + rx * math.cos(t) * cp - ry * math.sin(t) * sp, cy + rx * math.cos(t) * sp + ry * math.sin(t) * cp))
    return out


def _fnum(el, name: str, default: float = 0.0) -> float:
    v = el.get(name)
    m = _NUM.match((v or "").strip())
    return float(m.group(0)) if m else default


def _shape_points(el) -> Optional[List[Tuple[float, float]]]:
    """Outline points of a basic shape in its own user space (None: not a shape this reads)."""
    tag = _local(el.tag)
    if tag == "rect":
        x, y, w, h = _fnum(el, "x"), _fnum(el, "y"), _fnum(el, "width"), _fnum(el, "height")
        return [(x, y), (x + w, y + h)]
    if tag in ("circle", "ellipse"):
        cx, cy = _fnum(el, "cx"), _fnum(el, "cy")
        rx = _fnum(el, "r") if tag == "circle" else _fnum(el, "rx")
        ry = _fnum(el, "r") if tag == "circle" else _fnum(el, "ry")
        return [(cx - rx, cy - ry), (cx + rx, cy + ry)]
    if tag == "line":
        return [(_fnum(el, "x1"), _fnum(el, "y1")), (_fnum(el, "x2"), _fnum(el, "y2"))]
    if tag in ("polyline", "polygon"):
        nums = [float(v) for v in _NUM.findall(el.get("points") or "")]
        return list(zip(nums[0::2], nums[1::2])) or None
    if tag == "path":
        pts = [p for sub in path_points(el.get("d") or "") for p in sub]
        return pts or None
    if tag == "image":
        x, y = _fnum(el, "x"), _fnum(el, "y")
        return [(x, y), (x + _fnum(el, "width"), y + _fnum(el, "height"))]
    return None


def fill_box(el, ids: Dict[str, Any], depth: int = 0) -> Optional[Tuple[float, float, float, float]]:
    """(x, y, w, h) object bounding box of ``el`` in its own user space; None when it cannot be read here
    (text, an empty group)."""
    tag = _local(el.tag)
    pts = _shape_points(el)
    if pts is None and tag in ("g", "a", "switch", "svg") and depth < 32:
        pts = []
        for kid in el:
            if not isinstance(kid.tag, str) or _local(kid.tag) in ("defs", "style", "title", "desc", "clipPath",
                                                                     "mask", "linearGradient", "radialGradient"):
                continue
            box = fill_box(kid, ids, depth + 1)
            if box is None:
                if _local(kid.tag) in ("text", "use"):
                    return None
                continue
            corners = [(box[0], box[1]), (box[0] + box[2], box[1]), (box[0], box[1] + box[3]),
                       (box[0] + box[2], box[1] + box[3])]
            pts += _apply(_mat(_tf_list(kid.get("transform") or "") or []), corners)
    elif pts is None and tag == "use" and depth < 32:
        ref = (el.get("href") or el.get(_XLINK) or "").lstrip("#")
        target = ids.get(ref)
        if target is None:
            return None
        box = fill_box(target, ids, depth + 1)
        if box is None:
            return None
        dx, dy = _fnum(el, "x"), _fnum(el, "y")
        return box[0] + dx, box[1] + dy, box[2], box[3]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def length(el) -> Optional[float]:
    """Drawn length of a shape's outline in its user space (pathLength scaling), None when not a shape."""
    tag = _local(el.tag)
    if tag == "circle":
        return 2 * math.pi * _fnum(el, "r")
    if tag == "ellipse":
        a, b = _fnum(el, "rx"), _fnum(el, "ry")
        return math.pi * (3 * (a + b) - math.sqrt(max(0.0, (3 * a + b) * (a + 3 * b))))
    if tag == "rect":
        return 2 * (_fnum(el, "width") + _fnum(el, "height"))
    if tag == "line":
        return math.dist((_fnum(el, "x1"), _fnum(el, "y1")), (_fnum(el, "x2"), _fnum(el, "y2")))
    if tag in ("polyline", "polygon"):
        pts = _shape_points(el) or []
        if tag == "polygon" and pts:
            pts = pts + [pts[0]]
        return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
    if tag == "path":
        return sum(math.dist(sub[i], sub[i + 1]) for sub in path_points(el.get("d") or "", 48)
                   for i in range(len(sub) - 1))
    return None


# ── selectors ─────────────────────────────────────────────────────────────

class _Unsupported(Exception):
    pass


def _nth(arg: str) -> Tuple[int, int]:
    a = arg.strip().lower().replace(" ", "")
    if a == "odd":
        return 2, 1
    if a == "even":
        return 2, 0
    m = re.fullmatch(r"([+-]?\d*)n([+-]\d+)?", a)
    if m:
        k = m.group(1)
        return (int(k) if k not in ("", "+", "-") else (-1 if k == "-" else 1)), int(m.group(2) or 0)
    if re.fullmatch(r"[+-]?\d+", a):
        return 0, int(a)
    raise _Unsupported(arg)


def _nth_ok(a: int, b: int, pos: int) -> bool:
    if a == 0:
        return pos == b
    k = (pos - b) / a
    return k >= 0 and abs(k - round(k)) < 1e-9


_COMPOUND = re.compile(r"(\*|[A-Za-z_][\w-]*)|#([\w-]+)|\.([\w-]+)|\[\s*([\w:-]+)\s*(?:([~|^$*]?=)\s*(\"[^\"]*\"|'[^']*'|[^\]\s]+)\s*)?\]"
                       r"|::?([\w-]+)(\((?:[^()]|\([^()]*\))*\))?")


class _Selector:
    """One complex selector: compounds joined by combinators (descendant, >, +, ~)."""

    def __init__(self, text: str):
        self.text = text.strip()
        self.parts: List[Tuple[str, List[Tuple]]] = []
        s, pos, comb = self.text, 0, ""
        self.spec = [0, 0, 0]
        while pos < len(s):
            m = re.match(r"\s*([>+~])\s*|\s+", s[pos:])
            if m and self.parts:
                comb = m.group(1) or " "
                pos += m.end()
                continue
            comp, pos = self._compound(s, pos)
            if not comp:
                raise _Unsupported(self.text)
            self.parts.append((comb, comp))
            comb = ""
        if not self.parts:
            raise _Unsupported(self.text)
        self.spec = tuple(self.spec)
        last = self.parts[-1][1]
        self.key = next((("id", x[1]) for x in last if x[0] == "id"), None) or \
            next((("class", x[1]) for x in last if x[0] == "class"), None) or \
            next((("tag", x[1]) for x in last if x[0] == "tag"), None) or ("any", "")

    def _compound(self, s: str, pos: int):
        out = []
        while pos < len(s):
            m = _COMPOUND.match(s, pos)
            if not m or m.start() != pos:
                break
            pos = m.end()
            if m.group(1):
                if m.group(1) != "*":
                    out.append(("tag", m.group(1).lower()))
                    self.spec[2] += 1
            elif m.group(2):
                out.append(("id", m.group(2)))
                self.spec[0] += 1
            elif m.group(3):
                out.append(("class", m.group(3)))
                self.spec[1] += 1
            elif m.group(4):
                val = m.group(6)
                if val and val[0] in "\"'":
                    val = val[1:-1]
                out.append(("attr", m.group(4), m.group(5), val))
                self.spec[1] += 1
            else:
                name, arg = m.group(7).lower(), (m.group(8) or "")[1:-1]
                if m.group(0).startswith("::"):
                    raise _Unsupported(m.group(0))
                if name in ("not", "is", "where", "matches"):
                    subs = [_Selector(x) for x in _split_top(arg, ",")]
                    if name != "where":
                        best = max((x.spec for x in subs), default=(0, 0, 0))
                        self.spec = [self.spec[0] + best[0], self.spec[1] + best[1], self.spec[2] + best[2]]
                    out.append(("not" if name == "not" else "is", subs))
                    continue
                self.spec[1] += 1
                if name in _DYNAMIC:
                    out.append(("never",))
                elif name in ("first-child", "last-child", "only-child", "first-of-type", "last-of-type",
                              "only-of-type", "root", "empty"):
                    out.append(("pseudo", name))
                elif name in ("nth-child", "nth-last-child", "nth-of-type", "nth-last-of-type"):
                    out.append(("nth", name, *_nth(arg)))
                else:
                    raise _Unsupported(m.group(0))
        return out, pos

    def matches(self, el, ctx: "_Doc") -> bool:
        return self._match_at(el, len(self.parts) - 1, ctx)

    def _match_at(self, el, idx: int, ctx: "_Doc") -> bool:
        comb, comp = self.parts[idx]
        if not _compound_ok(el, comp, ctx):
            return False
        if idx == 0:
            return True
        how = self.parts[idx][0]
        if how == ">":
            p = ctx.parent.get(el)
            return p is not None and self._match_at(p, idx - 1, ctx)
        if how == " ":
            p = ctx.parent.get(el)
            while p is not None:
                if self._match_at(p, idx - 1, ctx):
                    return True
                p = ctx.parent.get(p)
            return False
        sibs = ctx.siblings(el)
        i = sibs.index(el)
        if how == "+":
            return i > 0 and self._match_at(sibs[i - 1], idx - 1, ctx)
        return any(self._match_at(x, idx - 1, ctx) for x in sibs[:i])


def _compound_ok(el, comp, ctx: "_Doc") -> bool:
    for part in comp:
        kind = part[0]
        if kind == "tag":
            if _local(el.tag).lower() != part[1]:
                return False
        elif kind == "id":
            if el.get("id") != part[1]:
                return False
        elif kind == "class":
            if part[1] not in (el.get("class") or "").split():
                return False
        elif kind == "attr":
            _k, name, op, val = part
            have = el.get(name)
            if have is None:
                return False
            if op and not {"=": have == val, "~=": val in have.split(), "|=": have == val or have.startswith(val + "-"),
                           "^=": have.startswith(val), "$=": have.endswith(val), "*=": val in have}[op]:
                return False
        elif kind == "never":
            return False
        elif kind == "not":
            if any(sub.matches(el, ctx) for sub in part[1]):
                return False
        elif kind == "is":
            if not any(sub.matches(el, ctx) for sub in part[1]):
                return False
        elif kind == "pseudo":
            name = part[1]
            if name == "root":
                if ctx.parent.get(el) is not None:
                    return False
                continue
            if name == "empty":
                if len(el) or (el.text or "").strip():
                    return False
                continue
            sibs = ctx.siblings(el)
            if name.endswith("of-type"):
                sibs = [x for x in sibs if x.tag == el.tag]
            if (name.startswith("first") and sibs[0] is not el) or (name.startswith("last") and sibs[-1] is not el) \
                    or (name.startswith("only") and len(sibs) != 1):
                return False
        elif kind == "nth":
            _k, name, a, b = part
            sibs = ctx.siblings(el)
            if name.endswith("of-type"):
                sibs = [x for x in sibs if x.tag == el.tag]
            i = sibs.index(el)
            pos = (len(sibs) - i) if "last" in name else (i + 1)
            if not _nth_ok(a, b, pos):
                return False
    return True


class _Doc:
    def __init__(self, root):
        self.root = root
        self.parent = {c: p for p in root.iter() for c in p}
        self._sibs: Dict[int, List[Any]] = {}

    def siblings(self, el) -> List[Any]:
        p = self.parent.get(el)
        if p is None:
            return [el]
        got = self._sibs.get(id(p))
        if got is None:
            got = [c for c in p if isinstance(c.tag, str)]
            self._sibs[id(p)] = got
        return got


# ── animation timing ──────────────────────────────────────────────────────

def _progress(t: float, dur: float, iters: float, fill: str, delay: float = 0.0, direction: str = "normal",
              start: float = 0.0) -> Optional[Tuple[float, int, bool]]:
    """(progress 0..1 in the current iteration, iteration, at the active end) at document time t; None = no
    effect (fill none outside the active interval). ``start`` = where the first iteration starts (0..1)."""
    t -= delay
    if dur <= 0:
        if fill in ("forwards", "both") or t >= 0 and fill == "freeze":
            return 1.0, max(0, int(iters) - 1) if iters != math.inf else 0, True
        return None
    if t < 0:
        if fill not in ("backwards", "both"):
            return None
        n, frac, ended = 0, start, False
    else:
        total = iters * dur
        if t >= total:
            if fill not in ("forwards", "both", "freeze"):
                return None
            whole = iters + start
            frac = whole - math.floor(whole) if iters != math.inf else 0.0
            n, frac = (int(math.ceil(whole)) - 1, 1.0) if frac < 1e-9 else (int(math.floor(whole)), frac)
            ended = True
        else:
            pos = t / dur + start
            n, frac, ended = int(math.floor(pos)), pos - math.floor(pos), False
    if direction == "reverse" or (direction == "alternate" and n % 2) or (direction == "alternate-reverse"
                                                                          and not n % 2):
        frac = 1.0 - frac
    return frac, n, ended


def _keyframe_value(stops: List[Tuple[float, str, Optional[str]]], p: float, ease: "_Ease") -> str:
    """Value at progress p of one property's keyframes [(offset, value, own timing function)]."""
    before = [s for s in stops if s[0] <= p + 1e-9]
    after = [s for s in stops if s[0] > p + 1e-9]
    if not before:
        return stops[0][1]
    if not after:
        return before[-1][1]
    (q0, v0, own), (q1, v1, _own) = before[-1], after[0]
    fn = _Ease(own) if own else ease
    u = fn((p - q0) / max(1e-9, q1 - q0))
    if fn.discrete:
        return v0 if u < 1 - 1e-9 else v1
    return _mix(v0, v1, u)


# ── Frozen ────────────────────────────────────────────────────────────────

class Frozen:
    """An SVG parsed once, drawn at any time t (``at``). ``outis`` = written by Outis's vector writer;
    ``inexact`` = what is not drawn exactly (named; empty = every animation in the file is evaluated)."""

    def __init__(self, svg: Any):
        import xml.etree.ElementTree as ET
        from src.constants import VISUAL_VECTOR_HEADER
        text = svg.decode("utf-8", "replace") if isinstance(svg, (bytes, bytearray)) else str(svg)
        self.outis = VISUAL_VECTOR_HEADER in text[:2000]
        ET.register_namespace("", _SVG_NS)
        ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
        self.root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text).strip())
        self._inexact: Dict[str, None] = {}
        self.duration = 0.0
        self.plays: float = 1.0
        doc = _Doc(self.root)
        self._doc = doc
        self.ids = {el.get("id"): el for el in self.root.iter() if isinstance(el.tag, str) and el.get("id")}
        styles = [el for el in self.root.iter() if _local(el.tag) == "style"]
        css = re.sub(r"/\*.*?\*/", "", "".join(el.text or "" for el in styles), flags=re.S)
        self.keyframes: Dict[str, Dict[str, List[Tuple[float, str, Optional[str]]]]] = {}
        for _s, _e, name, body in _blocks(css, "@keyframes"):
            props: Dict[str, List[Tuple[float, str, Optional[str]]]] = {}
            for sel, decl in re.findall(r"([^{}]+)\{([^{}]*)\}", body):
                dl = _decls(decl)
                own = next((v for k, v in dl if k == "animation-timing-function"), None)
                for one in sel.split(","):
                    one = one.strip().lower()
                    q = 0.0 if one == "from" else 1.0 if one == "to" else (
                        float(one[:-1]) / 100.0 if one.endswith("%") and _NUM.fullmatch(one[:-1]) else None)
                    if q is None:
                        continue
                    for k, v in dl:
                        if k != "animation-timing-function":
                            props.setdefault(k, []).append((q, v, own))
            self.keyframes[name.strip().strip("\"'")] = {k: sorted(v, key=lambda s: s[0]) for k, v in props.items()}
        rules = self._rules(css)
        index: Dict[Tuple[str, str], List[int]] = {}
        for i, (sel, _d) in enumerate(rules):
            index.setdefault(sel.key, []).append(i)
        self.els: List[Tuple[Any, List[Dict[str, Any]], Dict[str, Any]]] = []
        self.smil: List[Tuple[Any, Any]] = []
        for el in list(self.root.iter()):
            tag = _local(el.tag)
            if not tag:
                continue
            if tag in ("animate", "set", "animateTransform", "animateMotion", "animateColor"):
                self.smil.append((el, doc.parent.get(el)))
                continue
            cand = set(index.get(("any", ""), ()))
            cand.update(index.get(("tag", tag.lower()), ()))
            if el.get("id"):
                cand.update(index.get(("id", el.get("id")), ()))
            for c in (el.get("class") or "").split():
                cand.update(index.get(("class", c), ()))
            hits = sorted((i for i in cand if rules[i][0].matches(el, doc)),
                          key=lambda i: (rules[i][0].spec, i))
            decls = [kv for i in hits for kv in rules[i][1]] + _decls(el.get("style") or "")
            info = self._element(el, decls)
            if info is not None:
                self.els.append((el, *info))
        self._smil_setup()
        if self.outis:
            m = re.search(r"\[class\]\)?\{animation-duration:([\d.]+)s;[^}]*animation-iteration-count:(\w+)", css)
            if m:
                self.duration = float(m.group(1))
                self.plays = math.inf if m.group(2) == "infinite" else float(m.group(2))
        self.base_attrs = {id(el): dict(el.attrib) for el, _a, _i in self.els}
        self.base_attrs.update({id(p): dict(p.attrib) for _a, p in self.smil if p is not None})
        for anim, parent in self.smil:
            if parent is not None:
                parent.remove(anim)
        for el in styles:
            t = el.text or ""
            for at in ("@keyframes", "@supports", "@media"):
                for s, e, prelude, _body in reversed(_blocks(t, at)):
                    if at == "@media" and "reduced-motion" not in prelude:
                        continue
                    if at == "@supports" and not self.outis:
                        continue
                    t = t[:s] + t[e:]
            el.text = re.sub(r"animation[-\w]*\s*:[^;{}]*;?", "", t)
        if self.root.get("data-outis-animated") is not None:
            del self.root.attrib["data-outis-animated"]
        self._glyphs = [el for el in self.root.iter() if _local(el.tag) in ("text", "tspan") and not len(el)
                        and el.text and (len(_NUM.findall(el.get("x") or "")) > 1
                                         or len(_NUM.findall(el.get("y") or "")) > 1
                                         or any(p is not None and p is el for _a, p in self.smil))]

    # -- what cannot be exact --
    def _miss(self, what: str) -> None:
        self._inexact[what] = None

    @property
    def inexact(self) -> List[str]:
        return list(self._inexact)

    @property
    def skipped(self) -> int:
        return len(self._inexact)

    def _rules(self, css: str) -> List[Tuple[_Selector, List[Tuple[str, str]]]]:
        flat = css
        for at in ("@keyframes", "@font-face", "@media", "@import", "@page", "@layer", "@container"):
            for s, e, prelude, body in reversed(_blocks(flat, at)):
                if at in ("@media", "@layer", "@container") and "reduced-motion" not in prelude \
                        and "animation" in body:
                    self._miss(f"animations inside {at} {prelude} (not read)")
                flat = flat[:s] + flat[e:]
        for s, e, _prelude, body in reversed(_blocks(flat, "@supports")):
            flat = flat[:s] + ("" if self.outis else body) + flat[e:]
        out = []
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", flat):
            decls = _decls(body)
            if not decls:
                continue
            for one in _split_top(sel, ","):
                if not one.strip():
                    continue
                try:
                    out.append((_Selector(one), decls))
                except _Unsupported:
                    if any(k.startswith("animation") for k, _v in decls):
                        self._miss(f"selector {one.strip()} (its animation is not read)")
        return out

    def _element(self, el, decls: List[Tuple[str, str]]):
        """(animations, static info) of one element from its cascaded declarations, None when nothing moves."""
        lists: Dict[str, List[str]] = {}
        static: Dict[str, str] = {}
        for k, v in decls:
            if k == "animation":
                entries = [_shorthand(e) for e in _split_top(v, ",")]
                for key in ("name", "duration", "timing-function", "delay", "iteration-count", "direction",
                            "fill-mode", "play-state"):
                    lists[key] = [e.get(key, "") for e in entries]
            elif k.startswith("animation-"):
                lists[k[len("animation-"):]] = [x.strip() for x in _split_top(v, ",")]
            else:
                static[k] = v
        names = [n.strip().strip("\"'") for n in lists.get("name", [])]
        anims = []

        def nth(key: str, i: int, dflt: str) -> str:
            vals = lists.get(key) or []
            v = vals[i % len(vals)] if vals else ""
            return v or dflt
        for i, name in enumerate(names):
            if not name or name == "none":
                continue
            if name not in self.keyframes:
                continue
            it = nth("iteration-count", i, "1")
            iters = math.inf if it == "infinite" else (float(it) if _NUM.fullmatch(it) else 1.0)
            ease = _Ease(nth("timing-function", i, "ease"))
            if not ease.exact:
                self._miss(f"timing {ease.text} (read as linear)")
            a = {"name": name, "dur": _secs(nth("duration", i, "0s")) or 0.0, "iters": iters, "ease": ease,
                 "fill": nth("fill-mode", i, "none"), "delay": _secs(nth("delay", i, "0s")) or 0.0,
                 "dir": nth("direction", i, "normal"), "paused": nth("play-state", i, "running") == "paused"}
            anims.append(a)
            if a["dur"] > 0:
                self.duration = max(self.duration, max(0.0, a["delay"]) + (a["dur"] if iters == math.inf
                                                                           else a["dur"] * iters))
        origin = static.get("transform-origin", "").strip()
        box = static.get("transform-box", "").strip().lower()
        has_tf = "transform" in static or el.get("transform") or any(
            p in _TF_PROPS for a in anims for p in self.keyframes[a["name"]])
        moved_origin = bool(origin) and origin.replace("px", "").split() not in (["0", "0"], ["0"], ["left", "top"],
                                                                                    ["top", "left"])
        plen = None
        if el.get("pathLength") and any(k in static or el.get(k) is not None or any(
                k in self.keyframes[a["name"]] for a in anims) for k in ("stroke-dasharray", "stroke-dashoffset")):
            try:
                want = float(el.get("pathLength"))
            except ValueError:
                want = 0.0
            real = length(el)
            if want > 0 and real:
                plen = real / want
        if not anims and plen is None and not (has_tf and moved_origin and ("transform" in static
                                                                              or el.get("transform"))):
            return None
        for a in anims:
            for prop in self.keyframes[a["name"]]:
                if prop not in _PAINT + _GEOMETRY + _TF_PROPS:
                    self._miss(f"animated {prop} (written as declared; rsvg may not draw it)")
        return anims, {"static": static, "origin": origin if moved_origin else "", "box": box or "view-box",
                       "tf_rule": "transform" in static, "plen": plen}

    def _base(self, el, info, prop: str) -> str:
        if prop in info["static"]:
            return info["static"][prop]
        attr = el.get(prop)
        if attr is not None:
            return attr if prop != "d" else f'path("{attr}")'
        return _INITIAL.get(prop, "")

    def values(self, el, anims: List[Dict[str, Any]], info, t: float) -> Dict[str, str]:
        vals: Dict[str, str] = {}
        for a in anims:
            tt = a["delay"] if a["paused"] else t
            got = _progress(tt, a["dur"], a["iters"], a["fill"], a["delay"], a["dir"])
            if got is None:
                continue
            p = got[0]
            for prop, stops in self.keyframes[a["name"]].items():
                if stops[0][0] > 1e-9 or stops[-1][0] < 1 - 1e-9:
                    base = self._base(el, info, prop)
                    stops = ([(0.0, base, None)] if stops[0][0] > 1e-9 else []) + stops + \
                        ([(1.0, base, None)] if stops[-1][0] < 1 - 1e-9 else [])
                vals[prop] = _keyframe_value(stops, p, a["ease"])
        return vals

    def _origin(self, el, info) -> Tuple[float, float]:
        o = info["origin"]
        if not o:
            return 0.0, 0.0
        if info["box"] == "fill-box":
            box = fill_box(el, self.ids)
            if box is None:
                self._miss(f"transform-box fill-box on <{_local(el.tag)}> (turned round its own origin)")
                return 0.0, 0.0
        else:
            vb = [float(v) for v in _NUM.findall(self.root.get("viewBox") or "")]
            box = (vb[0], vb[1], vb[2], vb[3]) if len(vb) == 4 else (0.0, 0.0, _fnum(self.root, "width"),
                                                                    _fnum(self.root, "height"))
        words = o.lower().split()
        if len(words) == 1:
            words = words + ["center"]
        if words[0] in ("top", "bottom") or words[1] in ("left", "right"):
            words = [words[1], words[0]]
        out = []
        for i, w in enumerate(words[:2]):
            span, start = (box[2], box[0]) if i == 0 else (box[3], box[1])
            frac = {"left": 0.0, "top": 0.0, "center": 0.5, "right": 1.0, "bottom": 1.0}.get(w)
            if frac is None and w.endswith("%"):
                frac = float(w[:-1]) / 100.0
            if frac is not None:
                out.append(start + frac * span)
            else:
                m = _NUM.match(w)
                out.append((start if info["box"] == "fill-box" else 0.0) + (float(m.group(0)) if m else 0.0))
        return out[0], out[1]

    def at(self, t: float) -> str:
        """The SVG as it shows at ``t`` seconds (plain values, no animation)."""
        import xml.etree.ElementTree as ET
        for el, _anims, _info in self.els:
            el.attrib.clear()
            el.attrib.update(self.base_attrs[id(el)])
        for _anim, parent in self.smil:
            if parent is not None:
                parent.attrib.clear()
                parent.attrib.update(self.base_attrs[id(parent)])
        for el, anims, info in self.els:
            vals = self.values(el, anims, info, t)
            self._write(el, info, vals)
        motion: Dict[int, List[str]] = {}
        for anim, parent in self.smil:
            if parent is None:
                continue
            tag = _local(anim.tag)
            if tag == "animateMotion":
                got = self._motion_at(anim, parent, t)
                if got:
                    motion.setdefault(id(parent), []).append(got)
                continue
            val = self._smil_at(anim, t)
            if val is None:
                continue
            name = anim.get("attributeName") or ""
            if tag == "animateTransform":
                kind = (anim.get("type") or "translate").strip()
                tf = f"{kind}({' '.join(_NUM.findall(val))})"
                if (anim.get("additive") or "replace") == "sum":
                    tf = ((parent.get(name) or "") + " " + tf).strip()
                parent.set(name or "transform", tf)
            else:
                if (anim.get("additive") or "replace") == "sum":
                    self._miss(f"additive SMIL on {name} (drawn as replace)")
                parent.set(name, val)
                st = _decls(parent.get("style") or "")
                if any(k == name for k, _v in st):  # an inline style would hide the attribute
                    parent.set("style", ";".join(f"{k}:{v}" for k, v in st if k != name))
        for anim, parent in self.smil:
            if parent is not None and id(parent) in motion:
                parent.set("transform", " ".join(motion.pop(id(parent)) + [parent.get("transform") or ""]).strip())
        split = []
        for el in self._glyphs:
            xs, ys = _NUM.findall(el.get("x") or ""), _NUM.findall(el.get("y") or "")
            if len(xs) < 2 and len(ys) < 2:
                continue
            chars = list(el.text or "")
            n = max(len(xs), len(ys))
            saved = (el.text, el.get("x"), el.get("y"))
            el.text = None
            for k, ch in enumerate(chars[:n]):
                kid = ET.SubElement(el, f"{{{_SVG_NS}}}tspan")
                if k < len(xs):
                    kid.set("x", xs[k])
                if k < len(ys):
                    kid.set("y", ys[k])
                kid.text = ch
            if len(chars) > n:
                kid.text = (kid.text or "") + "".join(chars[n:])
            split.append((el, saved))
        try:
            return ET.tostring(self.root, encoding="unicode")
        finally:
            for el, (text, x, y) in split:
                for kid in list(el):
                    el.remove(kid)
                el.text = text
                for k, v in (("x", x), ("y", y)):
                    if v is not None:
                        el.set(k, v)

    def _write(self, el, info, vals: Dict[str, str]) -> None:
        tf_vals = {k: vals[k] for k in _TF_PROPS if k in vals}
        styled = dict(_decls(el.get("style") or ""))
        fresh: Dict[str, str] = {}
        if tf_vals or info["origin"]:
            parts, exact = [], True
            tr = tf_vals.get("translate")
            if tr and tr != "none":
                xy = (_NUM.findall(tr) + ["0"])[:2]
                parts.append(f"translate({_f(float(xy[0]))} {_f(float(xy[1]))})")
            ro = tf_vals.get("rotate")
            if ro and ro != "none":
                m = re.search(r"(-?[\d.]+(?:e-?\d+)?)\s*(deg|rad|turn|grad)?", ro)
                if m:
                    parts.append(f"rotate({_f(_angle(float(m.group(1)), m.group(2) or 'deg'))})")
            sc = tf_vals.get("scale")
            if sc and sc != "none":
                nums = _NUM.findall(sc)
                parts.append(f"scale({' '.join(_f(float(n)) for n in nums[:2])})")
            tf = tf_vals.get("transform")
            if tf is None and info["origin"]:
                tf = info["static"].get("transform")
                if tf is None and el.get("transform"):
                    parts.append(el.get("transform"))
            if tf and tf != "none":
                fns = _tf_list(tf)
                if fns is None:
                    self._miss(f"transform {tf[:40]} (not read)")
                else:
                    text, exact = _svg_tf(fns, fill_box(el, self.ids))
                    if not exact:
                        self._miss(f"transform {tf[:40]} (3D or relative units read as 2D px)")
                    if text:
                        parts.append(text)
            if parts and info["origin"]:
                ox, oy = self._origin(el, info)
                if ox or oy:
                    parts = [f"translate({_f(ox)} {_f(oy)})"] + parts + [f"translate({_f(-ox)} {_f(-oy)})"]
            if parts:
                el.set("transform", " ".join(parts))
            elif "transform" in el.attrib:
                del el.attrib["transform"]
            if not self.outis and (info["tf_rule"] or "transform" in styled or info["origin"]):
                fresh["transform"] = _css_tf(el.get("transform") or "")
                fresh["transform-origin"] = "0px 0px"
                fresh["transform-box"] = "view-box"
        if info.get("plen"):
            vals = dict(vals)
            for k in ("stroke-dasharray", "stroke-dashoffset"):
                v = vals.get(k, info["static"].get(k, el.get(k)))
                if v is not None and v.strip() != "none":
                    vals[k] = _NUM.sub(lambda m: _f(float(m.group(0)) * info["plen"]), v.replace("px", ""))
            del el.attrib["pathLength"]
        for k, v in vals.items():
            if k in _TF_PROPS:
                continue
            if k == "d":
                m = re.search(r"path\(\s*[\"']([^\"']*)[\"']\s*\)", v)
                if m:
                    el.set("d", m.group(1))
                if not self.outis:
                    fresh["d"] = v
                continue
            el.set(k, v.replace("px", "") if k in ("stroke-width", "stroke-dashoffset", "stroke-dasharray")
                   or k in _GEOMETRY else v)
            if not self.outis and (k in info["static"] or k in styled or k in _GEOMETRY):
                fresh[k] = v  # a stylesheet / inline value would win over the attribute
        if fresh:
            merged = {**styled, **fresh}
            el.set("style", ";".join(f"{k}:{v}" for k, v in merged.items()))
        if "class" in el.attrib and self.outis:
            del el.attrib["class"]

    def _smil_setup(self) -> None:
        for anim, parent in self.smil:
            tag = _local(anim.tag)
            begins, exact = self._begins(anim)
            if not exact:
                self._miss(f"SMIL begin=\"{anim.get('begin')}\" (timed from its number only)")
            anim.set("_begin", ";".join(_f(b, 6) for b in begins))
            dur = _secs(anim.get("dur") or "") or 0.0
            rep = (anim.get("repeatCount") or "").strip()
            iters = math.inf if rep == "indefinite" else (float(rep) if _NUM.fullmatch(rep) else 1.0)
            rdur = (anim.get("repeatDur") or "").strip()
            if rdur:
                if rdur == "indefinite":
                    iters = math.inf
                elif _secs(rdur) and dur:
                    iters = _secs(rdur) / dur
            if not rep and not rdur:
                iters = 1.0
            anim.set("_iters", "inf" if iters == math.inf else _f(iters, 6))
            if anim.get("end"):
                self._miss(f"SMIL end=\"{anim.get('end')}\" (not read)")
            mode = anim.get("calcMode") or ("paced" if tag == "animateMotion" else "linear")
            if mode == "paced" and tag != "animateMotion":
                vals = [v for v in (anim.get("values") or "").split(";") if v.strip()]
                if len(vals) > 2:
                    self._miss(f"SMIL calcMode paced on {anim.get('attributeName')} (read as linear)")
            if tag != "set" and dur > 0:
                span = (dur if iters == math.inf else dur * iters) + max(begins or [0.0])
                self.duration = max(self.duration, span if iters != math.inf else dur + max(begins or [0.0]))

    def _begins(self, anim) -> Tuple[List[float], bool]:
        raw = (anim.get("begin") or "0s").strip()
        out, exact = [], True
        for part in raw.split(";"):
            part = part.strip()
            sec = _secs(part) if part else 0.0
            if sec is None and re.fullmatch(r"-?[\d.]+", part):
                sec = float(part)
            if sec is None:
                exact = False
                m = re.search(r"([+-]\s*[\d.]+(?:ms|s)?)\s*$", part)
                sec = (_secs(m.group(1).replace(" ", "")) or 0.0) if m else 0.0
                if part.endswith("indefinite") or part.startswith(("click", "mouse", "focus", "accessKey")):
                    continue  # never starts on its own
            out.append(sec)
        return out, exact

    def _timing(self, anim, t: float) -> Optional[Tuple[float, bool]]:
        """(simple progress 0..1, frozen at the end) of a SMIL animation at t, None = no effect."""
        begins = [float(b) for b in (anim.get("_begin") or "").split(";") if b]
        started = [b for b in begins if b <= t + 1e-9]
        if not started:
            return None
        begin = max(started)
        dur = _secs(anim.get("dur") or "") or 0.0
        it = anim.get("_iters") or "1"
        iters = math.inf if it == "inf" else float(it)
        fill = "freeze" if anim.get("fill") == "freeze" else "none"
        if _local(anim.tag) == "set":
            if dur <= 0:
                return 1.0, True
            return (1.0, False) if t - begin < dur * iters or fill == "freeze" else None
        got = _progress(t, dur, iters, fill, begin)
        if got is None:
            return None
        return got[0], got[2]

    def _smil_at(self, anim, t: float) -> Optional[str]:
        tag = _local(anim.tag)
        timing = self._timing(anim, t)
        if timing is None:
            return None
        if tag == "set":
            return anim.get("to")
        p, _ended = timing
        vals = [v.strip() for v in (anim.get("values") or "").split(";") if v.strip()]
        if not vals:
            frm, to, by = anim.get("from"), anim.get("to"), anim.get("by")
            if frm is None:
                owner = self._doc.parent.get(anim)
                frm = self.base_attrs.get(id(owner), {}).get(anim.get("attributeName") or "") if owner is not None \
                    else None
            if to is None and by is not None and frm is not None:
                nb = [float(x) for x in _NUM.findall(by)]
                it = iter(nb)
                to = _NUM.sub(lambda m: _f(float(m.group(0)) + next(it, 0.0)), frm)
            vals = [v for v in (frm, to) if v is not None]
        if not vals:
            return None
        mode = anim.get("calcMode") or "linear"
        keys = [float(k) for k in (anim.get("keyTimes") or "").split(";") if k.strip()]
        if keys and mode != "discrete" and (len(keys) != len(vals) or keys[0] != 0 or abs(keys[-1] - 1) > 1e-9):
            return None
        if len(keys) != len(vals):
            keys = [i / len(vals) for i in range(len(vals))] if mode == "discrete" else \
                [i / max(1, len(vals) - 1) for i in range(len(vals))]
        i = max([j for j, k in enumerate(keys) if k <= p + 1e-9] or [0])
        if mode == "discrete" or i + 1 >= len(vals):
            return vals[i]
        u = (p - keys[i]) / max(1e-9, keys[i + 1] - keys[i])
        if mode == "spline":
            splines = [s for s in (anim.get("keySplines") or "").split(";") if s.strip()]
            if i < len(splines):
                nums = [float(x) for x in _NUM.findall(splines[i])]
                if len(nums) == 4:
                    u = _bezier(*nums, u)
        return _mix(vals[i], vals[i + 1], u)

    def _motion_at(self, anim, parent, t: float) -> Optional[str]:
        """``translate(x y) rotate(a)`` of an <animateMotion> at t."""
        timing = self._timing(anim, t)
        if timing is None:
            return None
        p, _ended = timing
        d = anim.get("path")
        if d is None:
            for kid in anim:
                if _local(kid.tag) == "mpath":
                    ref = self.ids.get((kid.get("href") or kid.get(_XLINK) or "").lstrip("#"))
                    if ref is not None and _local(ref.tag) == "path":
                        d = ref.get("d")
        if d is None:
            vals = [v for v in (anim.get("values") or "").split(";") if v.strip()]
            if not vals:
                vals = [v for v in (anim.get("from"), anim.get("to")) if v]
            if not vals:
                return None
            d = "M" + " L".join(vals)
        pts = [q for sub in path_points(d, 32) for q in sub]
        if not pts:
            return None
        seg = [math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1)]
        total = sum(seg)
        key_pts = [float(k) for k in (anim.get("keyPoints") or "").split(";") if k.strip()]
        mode = anim.get("calcMode") or "paced"
        if key_pts:
            keys = [float(k) for k in (anim.get("keyTimes") or "").split(";") if k.strip()]
            if len(keys) == len(key_pts):
                j = max([k for k, kt in enumerate(keys) if kt <= p + 1e-9] or [0])
                if j + 1 < len(key_pts):
                    u = (p - keys[j]) / max(1e-9, keys[j + 1] - keys[j])
                    if mode == "spline":
                        sp = [s for s in (anim.get("keySplines") or "").split(";") if s.strip()]
                        nums = [float(x) for x in _NUM.findall(sp[j])] if j < len(sp) else []
                        if len(nums) == 4:
                            u = _bezier(*nums, u)
                    p = key_pts[j] + (key_pts[j + 1] - key_pts[j]) * u
                else:
                    p = key_pts[j]
        elif mode == "spline":
            sp = [s for s in (anim.get("keySplines") or "").split(";") if s.strip()]
            nums = [float(x) for x in _NUM.findall(sp[0])] if sp else []
            if len(nums) == 4:
                p = _bezier(*nums, p)
        elif mode not in ("paced", "linear"):
            self._miss(f"animateMotion calcMode {mode} (read as paced)")
        want = max(0.0, min(1.0, p)) * total
        acc, k = 0.0, 0
        while k < len(seg) and acc + seg[k] < want:
            acc += seg[k]
            k += 1
        if k >= len(seg):
            x, y = pts[-1]
            k = max(0, len(seg) - 1)
            u = 1.0
        else:
            u = (want - acc) / seg[k] if seg[k] else 0.0
            x = pts[k][0] + (pts[k + 1][0] - pts[k][0]) * u
            y = pts[k][1] + (pts[k + 1][1] - pts[k][1]) * u
        out = f"translate({_f(x)} {_f(y)})"
        rot = (anim.get("rotate") or "0").strip()
        if rot in ("auto", "auto-reverse") and len(pts) > 1:
            a, b = pts[min(k, len(pts) - 2)], pts[min(k, len(pts) - 2) + 1]
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + (180.0 if rot == "auto-reverse" else 0.0)
            out += f" rotate({_f(ang)})"
        elif _NUM.fullmatch(rot) and float(rot):
            out += f" rotate({_f(float(rot))})"
        return out


def _shorthand(entry: str) -> Dict[str, str]:
    """One ``animation`` shorthand entry -> longhand values (empty = initial)."""
    out: Dict[str, str] = {}
    times: List[str] = []
    for tok in re.findall(r"[\w.%-]+(?:\([^)]*\))?|\"[^\"]*\"|'[^']*'", entry):
        low = tok.lower()
        if _secs(low) is not None:
            times.append(low)
        elif low in _BEZIERS or low in ("linear", "step-start", "step-end") or low.startswith(
                ("steps(", "cubic-bezier(", "linear(")):
            out["timing-function"] = low
        elif low in ("none", "forwards", "backwards", "both") and "fill-mode" not in out and (
                low != "none" or "name" in out):
            out["fill-mode"] = low
        elif low == "infinite" or (_NUM.fullmatch(low) and not low.startswith("-")):
            out["iteration-count"] = low
        elif low in ("normal", "reverse", "alternate", "alternate-reverse"):
            out["direction"] = low
        elif low in ("running", "paused"):
            out["play-state"] = low
        elif "name" not in out:
            out["name"] = tok.strip("\"'")
    if times:
        out["duration"] = times[0]
    if len(times) > 1:
        out["delay"] = times[1]
    return out


def freeze(svg: Any, t: float) -> str:
    """Static SVG of the file ``svg`` (text, bytes or a ``Frozen``) as it plays at ``t`` seconds."""
    return (svg if isinstance(svg, Frozen) else Frozen(svg)).at(float(t))


def raster_inside(svg: Any) -> Optional[Tuple[bytes, str]]:
    """(bytes, fmt) of the WebP / PNG an SVG item carries inside (``vector.wrap_raster``), else None."""
    text = svg.decode("utf-8", "replace") if isinstance(svg, (bytes, bytearray)) else str(svg)
    m = re.search(r'<image [^>]*href="data:image/(webp|png);base64,([A-Za-z0-9+/=]+)"', text)
    if not m or "(raster inside)" not in text[:2000]:
        return None
    return base64.b64decode(m.group(2)), m.group(1)
