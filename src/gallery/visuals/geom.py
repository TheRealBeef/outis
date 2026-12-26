"""SVG path data -> flattened polylines (scene paths, icons)."""
from __future__ import annotations

import math
import re
from typing import List, Tuple

Point = Tuple[float, float]
SubPath = Tuple[List[Point], bool]

_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
_STEPS = 16
MAX_POINTS = 20000


class PathError(ValueError):
    pass


def _tokens(d: str) -> List[str]:
    out: List[str] = []
    for m in _TOKEN.finditer(str(d or "")):
        out.append(m.group(0))
    rest = _TOKEN.sub(" ", str(d or "")).replace(",", " ").strip()
    if rest:
        raise PathError(f"unexpected characters in path data: {rest[:20]!r}")
    return out


def _arc(p0: Point, rx: float, ry: float, phi_deg: float, large: bool, sweep: bool, p1: Point) -> List[Point]:
    """SVG endpoint arc -> points (excl. start)."""
    if p0 == p1:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return [p1]
    phi = math.radians(phi_deg % 360)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1 = cp * dx + sp * dy
    y1 = -sp * dx + cp * dy
    lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cx1, cy1 = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = cp * cx1 - sp * cy1 + (p0[0] + p1[0]) / 2
    cy = sp * cx1 + cp * cy1 + (p0[1] + p1[1]) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    steps = max(4, int(abs(dt) / (math.pi / 16)))
    pts = []
    for i in range(1, steps + 1):
        t = t1 + dt * i / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cp * x - sp * y + cx, sp * x + cp * y + cy))
    pts[-1] = p1
    return pts


def _cubic(p0, c1, c2, p1) -> List[Point]:
    out = []
    for i in range(1, _STEPS + 1):
        t = i / _STEPS
        m = 1 - t
        out.append((m ** 3 * p0[0] + 3 * m * m * t * c1[0] + 3 * m * t * t * c2[0] + t ** 3 * p1[0],
                    m ** 3 * p0[1] + 3 * m * m * t * c1[1] + 3 * m * t * t * c2[1] + t ** 3 * p1[1]))
    return out


def _quad(p0, c, p1) -> List[Point]:
    out = []
    for i in range(1, _STEPS + 1):
        t = i / _STEPS
        m = 1 - t
        out.append((m * m * p0[0] + 2 * m * t * c[0] + t * t * p1[0], m * m * p0[1] + 2 * m * t * c[1] + t * t * p1[1]))
    return out


def _split_arc_flags(tokens: List[str]) -> List[str]:
    """``a2 2 0 011 1``: flags may touch the next number."""
    out: List[str] = []
    i, cmd, argn = 0, "", 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd, argn = tok.upper(), 0
            out.append(tok)
            i += 1
            continue
        if cmd == "A" and argn % 7 in (3, 4) and len(tok) > 1 and tok[0] in "01" and tok[1] in "01.":
            out.append(tok[0])
            tokens = tokens[:i] + [tok[1:]] + tokens[i + 1:]
            argn += 1
            continue
        out.append(tok)
        argn += 1
        i += 1
    return out


def parse(d: str) -> List[SubPath]:
    """Flatten path data (M L H V C S Q T A Z, upper = absolute, lower = relative)."""
    toks = _split_arc_flags(_tokens(d))
    subs: List[SubPath] = []
    cur: List[Point] = []
    x = y = 0.0
    sx = sy = 0.0
    last_c = None
    last_q = None
    cmd = ""
    i = 0
    total = 0

    def num() -> float:
        nonlocal i
        if i >= len(toks) or toks[i].isalpha():
            raise PathError(f"command {cmd} needs {_ARGS[cmd.upper()]} numbers")
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
        elif not cmd:
            raise PathError("path data must start with M (move to), e.g. \"M10 10 L90 10\"")
        up = cmd.upper()
        rel = cmd != up
        if up == "Z":
            if cur:
                subs.append((cur, True))
            cur = []
            x, y = sx, sy
            last_c = last_q = None
            if i < len(toks) and not toks[i].isalpha():
                raise PathError("Z takes no numbers")
            continue
        if up == "M":
            nx, ny = num(), num()
            if rel:
                nx, ny = x + nx, y + ny
            if len(cur) > 1:
                subs.append((cur, False))
            x, y = nx, ny
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"
            last_c = last_q = None
            continue
        if not cur:
            cur = [(x, y)]
        if up == "L":
            nx, ny = num(), num()
            if rel:
                nx, ny = x + nx, y + ny
            pts = [(nx, ny)]
            last_c = last_q = None
        elif up == "H":
            nx = num()
            nx = x + nx if rel else nx
            ny = y
            pts = [(nx, ny)]
            last_c = last_q = None
        elif up == "V":
            ny = num()
            ny = y + ny if rel else ny
            nx = x
            pts = [(nx, ny)]
            last_c = last_q = None
        elif up in ("C", "S"):
            if up == "C":
                c1 = (num(), num())
                if rel:
                    c1 = (x + c1[0], y + c1[1])
            else:
                c1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
            c2 = (num(), num())
            nx, ny = num(), num()
            if rel:
                c2 = (x + c2[0], y + c2[1])
                nx, ny = x + nx, y + ny
            pts = _cubic((x, y), c1, c2, (nx, ny))
            last_c, last_q = c2, None
        elif up in ("Q", "T"):
            if up == "Q":
                c = (num(), num())
                if rel:
                    c = (x + c[0], y + c[1])
            else:
                c = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
            nx, ny = num(), num()
            if rel:
                nx, ny = x + nx, y + ny
            pts = _quad((x, y), c, (nx, ny))
            last_q, last_c = c, None
        elif up == "A":
            rx, ry, rot = num(), num(), num()
            large, sweep = num() != 0, num() != 0
            nx, ny = num(), num()
            if rel:
                nx, ny = x + nx, y + ny
            pts = _arc((x, y), rx, ry, rot, large, sweep, (nx, ny))
            last_c = last_q = None
        else:
            raise PathError(f"unknown path command {cmd!r}")
        cur.extend(pts)
        total += len(pts)
        if total > MAX_POINTS:
            raise PathError(f"path too detailed (over {MAX_POINTS} points)")
        x, y = nx, ny
    if len(cur) > 1:
        subs.append((cur, False))
    return subs


def length(points: List[Point]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))


def cut(subs: List[SubPath], fraction: float) -> List[List[Point]]:
    """Polylines covering the first ``fraction`` of the total length (draw-on reveal)."""
    lines = [list(p) + ([p[0]] if closed and p else []) for p, closed in subs]
    if fraction >= 1:
        return lines
    total = sum(length(p) for p in lines)
    left = total * max(0.0, fraction)
    out: List[List[Point]] = []
    for pts in lines:
        if left <= 0:
            break
        run = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            seg = math.hypot(b[0] - a[0], b[1] - a[1])
            if seg <= left:
                run.append(b)
                left -= seg
            else:
                t = left / seg if seg else 0
                run.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                left = 0
                break
        if len(run) > 1:
            out.append(run)
    return out


def bounds(points) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


class Sampler:
    """Point + heading at a fraction of a path's length (``along`` motion); subpaths joined end to start."""

    def __init__(self, subs: List[SubPath]):
        pts: List[Point] = []
        for p, closed in subs:
            run = list(p) + ([p[0]] if closed and p else [])
            pts += run if not pts or run[:1] != pts[-1:] else run[1:]
        self.pts = pts or [(0.0, 0.0)]
        self.acc = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            self.acc.append(self.acc[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.total = self.acc[-1]

    def at(self, u: float) -> Tuple[float, float, float]:
        """(x, y, heading degrees clockwise from +x) at fraction ``u`` (clamped 0-1)."""
        import bisect
        pts, acc = self.pts, self.acc
        if len(pts) == 1 or self.total <= 0:
            return pts[0][0], pts[0][1], 0.0
        d = max(0.0, min(1.0, u)) * self.total
        k = max(1, min(len(acc) - 1, bisect.bisect_left(acc, d)))
        while k < len(acc) - 1 and acc[k] - acc[k - 1] <= 0:
            k += 1
        a, b = pts[k - 1], pts[k]
        seg = acc[k] - acc[k - 1]
        f = (d - acc[k - 1]) / seg if seg > 0 else 0.0
        return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f,
                math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))
