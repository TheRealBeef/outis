"""Inverse kinematics for cutout rigs: two-bone, chains (FABRIK), look-at, foot planting.

Screen coordinates (y down); angles in degrees, clockwise positive (the scene engine's ``rotate``).

    two_bone(root, target, l1, l2, bend=1) -> (a1, a2)
        World angle of the first bone and the second bone's angle relative to the first. ``bend`` +1 / -1
        picks the knee side. Out of reach -> the chain points straight at the target.
    fabrik(points, target, *, iterations, tolerance) -> points
        Chain of joint positions (root first) moved so the end reaches the target, root fixed.
    look_at(origin, target, *, rest=0, limit=None) -> degrees
        Rotation that turns a part whose rest direction is ``rest`` degrees toward ``target``, clamped.
    Skeleton(joints)
        joints = [{name, parent, x, y}]: rest pivot positions (world px). ``fk(rot, root=(dx, dy))`` -> world
        pivots for per-joint rotations (degrees, relative to rest, parent rotation carried to children).
        ``solve(chain, target, rot, root)`` -> rotations for the chain joints so its end pivot reaches ``target``.
    plant(skel, chain, rot_keys, root_keys, contacts, *, ground=None, fps) -> {joint: keys}
        Feet stay put while in contact: during each [t0, t1] the chain end is held at where it was at t0 (on
        ``ground`` when given) and the chain is re-solved every frame; blended in / out over CUTOUT_PLANT_BLEND.
    contacts_from(skel, chain_end, rot_keys, root_keys, *, ground, fps, tolerance) -> [[t0, t1], ...]
        Contact intervals found from a clip: frames where the end pivot is on the ground line.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

Point = Tuple[float, float]


def _deg(a: float) -> float:
    return math.degrees(a)


def _wrap(d: float) -> float:
    """Degrees into (-180, 180]."""
    d = (d + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


def two_bone(root: Sequence[float], target: Sequence[float], l1: float, l2: float, bend: int = 1
             ) -> Tuple[float, float]:
    rx, ry = float(root[0]), float(root[1])
    dx, dy = float(target[0]) - rx, float(target[1]) - ry
    d = math.hypot(dx, dy)
    base = math.atan2(dy, dx)
    l1, l2 = max(1e-6, float(l1)), max(1e-6, float(l2))
    reach = l1 + l2
    if d >= reach - 1e-9:
        return _deg(base), 0.0
    d = max(d, abs(l1 - l2) + 1e-6)
    cos_a = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
    a = math.acos(max(-1.0, min(1.0, cos_a)))
    cos_b = (l1 * l1 + l2 * l2 - d * d) / (2 * l1 * l2)
    b = math.acos(max(-1.0, min(1.0, cos_b)))
    s = 1 if bend >= 0 else -1
    a1 = base - s * a
    a2 = s * (math.pi - b)
    return _deg(a1), _deg(a2)


def fabrik(points: Sequence[Sequence[float]], target: Sequence[float], *, iterations: Optional[int] = None,
           tolerance: Optional[float] = None) -> List[Point]:
    from src.constants import CUTOUT_IK_ITERATIONS, CUTOUT_IK_TOLERANCE
    iterations = CUTOUT_IK_ITERATIONS if iterations is None else iterations
    tolerance = CUTOUT_IK_TOLERANCE if tolerance is None else tolerance
    p = [(float(a), float(b)) for a, b in points]
    if len(p) < 2:
        return p
    lens = [math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) for i in range(len(p) - 1)]
    root = p[0]
    tx, ty = float(target[0]), float(target[1])
    if math.hypot(tx - root[0], ty - root[1]) >= sum(lens):
        ang = math.atan2(ty - root[1], tx - root[0])
        out = [root]
        for ln in lens:
            x, y = out[-1]
            out.append((x + ln * math.cos(ang), y + ln * math.sin(ang)))
        return out
    ax, ay = p[-1][0] - root[0], p[-1][1] - root[1]
    if len(p) > 2 and all(abs(ax * (q[1] - root[1]) - ay * (q[0] - root[0])) < 1e-6 * (1.0 + ax * ax + ay * ay)
                          for q in p[1:-1]):
        n = math.hypot(ax, ay) or 1.0
        for i in range(1, len(p) - 1):
            p[i] = (p[i][0] - ay / n * 0.05 * lens[i - 1], p[i][1] + ax / n * 0.05 * lens[i - 1])
    for _ in range(max(1, iterations)):
        p[-1] = (tx, ty)
        for i in range(len(p) - 2, -1, -1):
            x, y = p[i]
            nx, ny = p[i + 1]
            dd = math.hypot(x - nx, y - ny) or 1e-9
            k = lens[i] / dd
            p[i] = (nx + (x - nx) * k, ny + (y - ny) * k)
        p[0] = root
        for i in range(len(p) - 1):
            x, y = p[i]
            nx, ny = p[i + 1]
            dd = math.hypot(nx - x, ny - y) or 1e-9
            k = lens[i] / dd
            p[i + 1] = (x + (nx - x) * k, y + (ny - y) * k)
        if math.hypot(p[-1][0] - tx, p[-1][1] - ty) <= tolerance:
            break
    return p


def look_at(origin: Sequence[float], target: Sequence[float], *, rest: float = 0.0,
            limit: Optional[Sequence[float]] = None) -> float:
    ang = _deg(math.atan2(float(target[1]) - float(origin[1]), float(target[0]) - float(origin[0])))
    rot = _wrap(ang - float(rest))
    if limit is not None:
        lo, hi = float(limit[0]), float(limit[1])
        rot = max(lo, min(hi, rot))
    return rot


class IKError(ValueError):
    pass


class Skeleton:
    def __init__(self, joints: Sequence[Dict[str, Any]]):
        self.names: List[str] = []
        self.parent: Dict[str, Optional[str]] = {}
        self.rest: Dict[str, Point] = {}
        for j in joints:
            name = str(j.get("name") or "")
            if not name:
                raise IKError("joint needs a name")
            if name in self.rest:
                raise IKError(f"joint {name!r} given twice")
            par = j.get("parent") or None
            self.names.append(name)
            self.parent[name] = str(par) if par else None
            self.rest[name] = (float(j.get("x", 0.0)), float(j.get("y", 0.0)))
        for n, par in self.parent.items():
            if par is not None and par not in self.rest:
                raise IKError(f"joint {n!r}: parent {par!r} is not a joint; joints: {', '.join(self.names)}")
        self.order = self._topo()

    def _topo(self) -> List[str]:
        out: List[str] = []
        seen: Dict[str, int] = {}

        def visit(n: str):
            if seen.get(n) == 2:
                return
            if seen.get(n) == 1:
                raise IKError(f"joint {n!r} is its own ancestor")
            seen[n] = 1
            if self.parent[n]:
                visit(self.parent[n])
            seen[n] = 2
            out.append(n)
        for n in self.names:
            visit(n)
        return out

    def chain_of(self, end: str, length: int) -> List[str]:
        """``length`` joints ending at ``end`` (root-most first)."""
        out = [end]
        while len(out) < length:
            par = self.parent.get(out[0])
            if not par:
                raise IKError(f"chain from {end!r} has only {len(out)} joints")
            out.insert(0, par)
        return out

    def world_rot(self, rot: Dict[str, float], name: str) -> float:
        s = 0.0
        n: Optional[str] = name
        while n:
            s += float(rot.get(n, 0.0))
            n = self.parent[n]
        return s

    def fk(self, rot: Dict[str, float], root: Sequence[float] = (0.0, 0.0)) -> Dict[str, Point]:
        """World pivots. A joint's own rotation turns its children about its pivot."""
        out: Dict[str, Point] = {}
        acc: Dict[str, float] = {}
        for n in self.order:
            par = self.parent[n]
            if par is None:
                rx, ry = self.rest[n]
                out[n] = (rx + float(root[0]), ry + float(root[1]))
                acc[n] = float(rot.get(n, 0.0))
                continue
            a = math.radians(acc[par])
            ox = self.rest[n][0] - self.rest[par][0]
            oy = self.rest[n][1] - self.rest[par][1]
            px, py = out[par]
            out[n] = (px + ox * math.cos(a) - oy * math.sin(a), py + ox * math.sin(a) + oy * math.cos(a))
            acc[n] = acc[par] + float(rot.get(n, 0.0))
        return out

    def _bone_rest_angle(self, a: str, b: str) -> float:
        return _deg(math.atan2(self.rest[b][1] - self.rest[a][1], self.rest[b][0] - self.rest[a][0]))

    def solve(self, chain: Sequence[str], target: Sequence[float], rot: Dict[str, float],
              root: Sequence[float] = (0.0, 0.0), bend: Optional[int] = None) -> Dict[str, float]:
        """New rotations (copy of ``rot``) with chain[:-1] turned so chain[-1]'s pivot reaches target.
        Two bones (3 joints): analytic, keeping the current knee side unless ``bend`` is given; longer: FABRIK."""
        chain = list(chain)
        for n in chain:
            if n not in self.rest:
                raise IKError(f"unknown joint {n!r}; joints: {', '.join(self.names)}")
        for a, b in zip(chain, chain[1:]):
            if self.parent[b] != a:
                raise IKError(f"{b!r} is not a child of {a!r}: a chain runs parent -> child")
        if len(chain) < 2:
            raise IKError("a chain needs at least 2 joints (pivot and end)")
        out = dict(rot)
        pos = self.fk(rot, root)
        pts = [pos[n] for n in chain]
        if len(chain) == 3:
            l1 = math.dist(self.rest[chain[0]], self.rest[chain[1]])
            l2 = math.dist(self.rest[chain[1]], self.rest[chain[2]])
            if bend is None:
                ax, ay = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
                bx, by = pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]
                cross = ax * by - ay * bx
                from src.constants import IK_STRAIGHT_SIN
                if abs(cross) < IK_STRAIGHT_SIN * math.hypot(ax, ay) * math.hypot(bx, by) + 1e-9:
                    r = self.rest
                    ax, ay = r[chain[1]][0] - r[chain[0]][0], r[chain[1]][1] - r[chain[0]][1]
                    bx, by = r[chain[2]][0] - r[chain[1]][0], r[chain[2]][1] - r[chain[1]][1]
                    cross = ax * by - ay * bx
                bend = 1 if cross >= 0 else -1
            a1, a2 = two_bone(pts[0], target, l1, l2, bend)
            new_pts = [pts[0]]
            x, y = pts[0]
            x1, y1 = x + l1 * math.cos(math.radians(a1)), y + l1 * math.sin(math.radians(a1))
            new_pts.append((x1, y1))
            w = math.radians(a1 + a2)
            new_pts.append((x1 + l2 * math.cos(w), y1 + l2 * math.sin(w)))
        else:
            new_pts = fabrik(pts, target)
        parent_world = self.world_rot(rot, self.parent[chain[0]]) if self.parent[chain[0]] else 0.0
        for i in range(len(chain) - 1):
            a, b = chain[i], chain[i + 1]
            want = _deg(math.atan2(new_pts[i + 1][1] - new_pts[i][1], new_pts[i + 1][0] - new_pts[i][0]))
            world = want - self._bone_rest_angle(a, b)
            out[a] = _wrap(world - parent_world)
            parent_world = parent_world + out[a]
        return out


def _sample(keys: Sequence[Sequence[Any]], t: float) -> float:
    """Linear-in-ease sample of raw [[t, v, ease?], ...] keys (scene easing)."""
    from src.gallery.visuals.scene import ease
    ks = [k for k in keys if isinstance(k[1], (int, float))]
    if not ks:
        return 0.0
    if t <= ks[0][0]:
        return float(ks[0][1])
    if t >= ks[-1][0]:
        return float(ks[-1][1])
    for i in range(1, len(ks)):
        if t <= ks[i][0]:
            t0, v0 = float(ks[i - 1][0]), float(ks[i - 1][1])
            t1, v1 = float(ks[i][0]), float(ks[i][1])
            e = (ks[i - 1][2] if len(ks[i - 1]) > 2 else "") or "in_out"
            u = ease(e, (t - t0) / (t1 - t0) if t1 > t0 else 1.0)
            return v0 + (v1 - v0) * u
    return float(ks[-1][1])


def pose_at(rot_keys: Dict[str, Sequence], root_keys: Dict[str, Sequence], t: float
            ) -> Tuple[Dict[str, float], Tuple[float, float]]:
    rot = {j: _sample(k, t) for j, k in rot_keys.items() if k}
    root = (_sample(root_keys.get("x") or [[0, 0]], t), _sample(root_keys.get("y") or [[0, 0]], t))
    return rot, root


def _span(rot_keys, root_keys) -> float:
    ts = [float(k[0]) for ks in list(rot_keys.values()) + list(root_keys.values()) for k in ks or []]
    return max(ts) if ts else 0.0


def contacts_from(skel: Skeleton, chain_end: str, rot_keys: Dict[str, Sequence], root_keys: Dict[str, Sequence],
                  *, ground: float, fps: float = 30.0, tolerance: float = 2.0, duration: Optional[float] = None
                  ) -> List[List[float]]:
    dur = duration if duration is not None else _span(rot_keys, root_keys)
    n = max(1, int(math.ceil(dur * fps)))
    out: List[List[float]] = []
    start: Optional[float] = None
    for i in range(n + 1):
        t = i / fps
        rot, root = pose_at(rot_keys, root_keys, t)
        y = skel.fk(rot, root)[chain_end][1]
        on = y >= float(ground) - tolerance
        if on and start is None:
            start = t
        elif not on and start is not None:
            out.append([round(start, 3), round(t - 1 / fps, 3)])
            start = None
    if start is not None:
        out.append([round(start, 3), round(n / fps, 3)])
    return [c for c in out if c[1] > c[0]]


def plant(skel: Skeleton, chain: Sequence[str], rot_keys: Dict[str, Sequence], root_keys: Dict[str, Sequence],
          contacts: Sequence[Sequence[float]], *, ground: Optional[float] = None, fps: float = 30.0,
          blend: Optional[float] = None, duration: Optional[float] = None) -> Dict[str, List[List[Any]]]:
    """Rotation keys for chain[:-1] that keep chain[-1] planted during each contact; other joints untouched."""
    from src.constants import CUTOUT_FX_MAX_SAMPLES, CUTOUT_PLANT_BLEND
    blend = CUTOUT_PLANT_BLEND if blend is None else max(0.0, float(blend))
    chain = list(chain)
    movers = chain[:-1]
    dur = duration if duration is not None else _span(rot_keys, root_keys)
    n = int(min(CUTOUT_FX_MAX_SAMPLES, max(1, math.ceil(dur * fps))))
    spans = sorted([float(a), float(b)] for a, b in contacts if float(b) > float(a))
    holds: List[Tuple[float, float, Point]] = []
    for a, b in spans:
        rot, root = pose_at(rot_keys, root_keys, a)
        p = skel.fk(rot, root)[chain[-1]]
        holds.append((a, b, (p[0], float(ground) if ground is not None else p[1])))
    out: Dict[str, List[List[Any]]] = {m: [] for m in movers}
    for i in range(n + 1):
        t = min(dur, i / fps)
        rot, root = pose_at(rot_keys, root_keys, t)
        w, target = 0.0, None
        for a, b, p in holds:
            if a - blend <= t <= b + blend:
                target = p
                if t < a:
                    w = (t - (a - blend)) / blend if blend > 0 else 1.0
                elif t > b:
                    w = ((b + blend) - t) / blend if blend > 0 else 1.0
                else:
                    w = 1.0
                break
        if target is not None and w > 0:
            solved = skel.solve(chain, target, rot, root)
            for m in movers:
                base = rot.get(m, 0.0)
                rot[m] = base + _wrap(solved[m] - base) * w
        for m in movers:
            out[m].append([round(t, 3), round(rot.get(m, 0.0), 2), "linear"])
    return out
