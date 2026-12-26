#!/usr/bin/env python3
""""wrench" (a combination spanner) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one piece of forged steel: nothing moves);
- ``PROPS``: per style the head radii, centre distance, handle waist, ring hole and jaw slot;
- ``draw_<style>(r, F, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/wrench.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/wrench.py --style simple --save

Side view of a combination wrench leaning on its ring end (ring at the lower left on the ground, the open jaw at
the upper right, its slot opening up and out). The whole tool is one poly: outer contour, then a zero-width
bridge into the ring hole, the hole traced the other way round and back (a real see-through hole).
Rounded = a chunky toy spanner, big round heads, thick waist, round hole, soft jaw tips, flat silver;
simple = cut-card spanner, faceted heads, straight-sided handle, hexagon hole, flat slot floor, one straight chord
shade along the lower side; professional = real-ratio spanner, slim waisted handle, 12-point ring, a hard shade
along the lower-right edge, a dark inner wall in the ring, a white gloss streak down the handle.

Rig coords: y down, ground at y 0, x 0 under the wrench centre; light from the top left. Wrench frame: u along
the axis from the ring centre (u 0) to the jaw centre (u L), v across it (v > 0 = the upper-left side).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="wrench", name="wrench", emoji="1F527", group="objects", subgroup="tool",
            tags=["wrench", "spanner", "tool", "fix", "repair", "settings", "maintenance", "mechanic", "workshop"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=1,
            aliases=["spanner", "combination wrench"])
LENGTH_CM = 20.0

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"Rr": 31, "Rj": 35, "L": 142, "pr": 62, "pj": 62, "k": 16, "hr": 13.5, "hj": 13.5, "hole": 14.5, "sw": 13.5,
                "phi": 14, "b0": -1.0, "tip": 6.0, "tilt": 44},
    "simple": {"Rr": 27, "Rj": 31, "L": 168, "hm": 11.0, "hole": 13.5, "sw": 12, "phi": 14, "b0": 1.0,
               "tip": 1.8, "tilt": 44, "facet": 30},
    "professional": {"Rr": 21.5, "Rj": 25, "L": 196, "pr": 58, "pj": 58, "k": 14, "hr": 7.0, "hj": 8.4, "hole": 11.0, "sw": 10.2,
                     "phi": 15, "b0": 0.5, "tip": 1.4, "tilt": 44},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "line": "#28313d"},
    "simple": {"metal": "#b8c4d2", "line": "#465264"},
    "professional": {"metal": "#c4cad1", "line": "#4c5158", "gloss": "#ffffff"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def at(c, R, a):
    return (c[0] + R * math.cos(math.radians(a)), c[1] + R * math.sin(math.radians(a)))


def arc(c, R, a0, a1, step=7.0, snap=None):
    """Points on a circle from a0 to a1 (degrees, CCW positive). snap: facet corners at multiples of snap (the
    simple style's faceted heads), else evenly spaced."""
    if snap:
        lo, hi = sorted((a0, a1))
        mids = [m * snap for m in range(math.floor(lo / snap) + 1, math.ceil(hi / snap)) if lo < m * snap < hi]
        if a1 < a0:
            mids.reverse()
        return [at(c, R, a) for a in [a0] + mids + [a1]]
    n = max(2, int(abs(a1 - a0) / step))
    return [at(c, R, a0 + (a1 - a0) * i / n) for i in range(n + 1)]


def bez(p0, p1, p2, p3, n=12):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def fillet(pts, i, r, n=4):
    """Corner i of a point list rounded (quadratic curve between r back and r on)."""
    p, a, b = pts[i], pts[i - 1], pts[(i + 1) % len(pts)]
    da, db = math.hypot(a[0] - p[0], a[1] - p[1]) or 1, math.hypot(b[0] - p[0], b[1] - p[1]) or 1
    r = min(r, da * 0.45, db * 0.45)
    s = (p[0] + (a[0] - p[0]) / da * r, p[1] + (a[1] - p[1]) / da * r)
    e = (p[0] + (b[0] - p[0]) / db * r, p[1] + (b[1] - p[1]) / db * r)
    q = []
    for j in range(n + 1):
        t = j / n
        q.append(((1 - t) ** 2 * s[0] + 2 * t * (1 - t) * p[0] + t * t * e[0],
                  (1 - t) ** 2 * s[1] + 2 * t * (1 - t) * p[1] + t * t * e[1]))
    return pts[:i] + q + pts[i + 1:]


def handle_edge(P, side, style):
    """The handle edge on one side (side 1 = +v), from the ring head to the jaw head."""
    Rr, Rj, L = P["Rr"], P["Rj"], P["L"]
    if style == "simple":
        ar, aj = 60.0, 120.0
        pr, pj = at((0, 0), Rr, side * ar), at((L, 0), Rj, side * aj)
        hm = side * P["hm"]
        return [pr, (Rr + 14, hm), (L - Rj - 16, hm), pj]
    pr = at((0, 0), Rr, side * P["pr"])
    pj = at((L, 0), Rj, side * (180 - P["pj"]))
    tr = (math.sin(math.radians(P["pr"])), -side * math.cos(math.radians(P["pr"])))
    tj = (math.sin(math.radians(P["pj"])), side * math.cos(math.radians(P["pj"])))
    f = P["k"]
    a = (pr[0] + f * 1.15, side * P["hr"])
    b = (pj[0] - f * 1.15, side * P["hj"])
    k = f * 0.55
    first = bez(pr, (pr[0] + k * tr[0], pr[1] + k * tr[1]), (a[0] - k, a[1]), a, 8)
    last = bez(b, (b[0] + k, b[1]), (pj[0] - k * tj[0], pj[1] - k * tj[1]), pj, 8)
    return first + last


def slot(P, style):
    """The jaw slot from the upper lip tip, in to the floor and out to the lower lip tip."""
    Rj, L, sw, phi = P["Rj"], P["L"], P["sw"], math.radians(P["phi"])
    d, n = (math.cos(phi), math.sin(phi)), (-math.sin(phi), math.cos(phi))
    amax = math.sqrt(Rj * Rj - sw * sw)

    def pt(a, b):
        return (L + a * d[0] + b * n[0], L * 0 + a * d[1] + b * n[1])
    b0 = P["b0"] * 1.0
    if style == "simple":
        c = 3.0
        return [pt(amax, sw), pt(b0 + c, sw), pt(b0, sw - c), pt(b0, -sw + c), pt(b0 + c, -sw), pt(amax, -sw)]
    out = [pt(amax, sw)]
    for i in range(13):
        t = math.radians(90 + 180 * i / 12)
        out.append(pt(b0 + sw * math.cos(t), sw * math.sin(t)))
    return out + [pt(amax, -sw)]


def lip_angles(P):
    Rj, sw, phi = P["Rj"], P["sw"], P["phi"]
    amax = math.sqrt(Rj * Rj - sw * sw)
    da = math.degrees(math.atan2(sw, amax))
    return phi + da, phi - da


def hole(P, style, start=None):
    """The ring hole outline (CCW from the bridge angle round to it again)."""
    R = P["hole"]
    if start is None:
        start = 60.0 if style == "simple" else P["pr"]
    if style == "rounded":
        return [at((0, 0), R, start + 360 * i / 28) for i in range(29)]
    if style == "simple":
        return [at((0, 0), R, start + 60 * i) for i in range(7)]
    pts = []
    for i in range(25):
        rad = R if i % 2 == 0 else R * 0.86
        pts.append(at((0, 0), rad, start + 15 * i))
    return pts


def contour(P, style):
    """Outer contour, clockwise (v up) from the ring's top handle junction, without the hole."""
    Rr, Rj, L = P["Rr"], P["Rj"], P["L"]
    snap = P.get("facet")
    au, al = lip_angles(P)
    top = handle_edge(P, 1, style)
    bot = handle_edge(P, -1, style)
    aj = 120.0 if style == "simple" else 180 - P["pj"]
    ar = 60.0 if style == "simple" else P["pr"]
    pts = list(top)
    pts += arc((L, 0), Rj, aj, au, snap=snap)[1:]
    i_up = len(pts) - 1
    sl = slot(P, style)
    pts += sl[1:-1]
    pts.append(sl[-1])
    i_lo = len(pts) - 1
    pts += arc((L, 0), Rj, al, -aj, snap=snap)[1:]
    pts += list(reversed(bot))[1:]
    pts += arc((0, 0), Rr, -ar, ar - 360, snap=snap)[1:-1]
    pts = fillet(pts, i_lo, P["tip"])
    pts = fillet(pts, i_up, P["tip"])
    return pts


def body_uv(P, style, bridge=None):
    """The whole tool: contour, bridge into the hole, the hole the other way round, back out. bridge = the ring
    angle (deg) the bridge runs along (default: the handle's top junction)."""
    out = contour(P, style)
    h = hole(P, style, bridge)
    if bridge is not None:
        j = min(range(len(out)), key=lambda i: math.hypot(out[i][0] - at((0, 0), P["Rr"], bridge)[0],
                                                           out[i][1] - at((0, 0), P["Rr"], bridge)[1]))
        out = out[j:] + out[:j]
        h = hole(P, style, math.degrees(math.atan2(out[0][1], out[0][0])))
    return out + [out[0]] + h


def _run(loop, keep, cut):
    """The one kept run of a closed loop: from the entry crossing through the kept points to the exit crossing."""
    n = len(loop)
    j = next(i for i in range(n) if keep(loop[i]) and not keep(loop[i - 1]))
    out = [cut(loop[j - 1], loop[j])]
    i = j
    while keep(loop[i % n]):
        out.append(loop[i % n])
        i += 1
    out.append(cut(loop[(i - 1) % n], loop[i % n]))
    return out


def densify(pts, step=3.5):
    """Extra points on long edges (closed), so Catmull-Rom smoothing stays on straight runs."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        k = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / step))
        out += [(p[0] + (q[0] - p[0]) * t / k, p[1] + (q[1] - p[1]) * t / k) for t in range(k)]
    return out


def halves(P, style, e=3.0):
    """The tool as two simple polys (no bridge, so each may be smoothed): the side above v = -e and the side
    below v = +e (they overlap 2e along the axis, so smoothed corners at the cut hide under the other half). Each
    = its run of the contour + the cut line + its run of the hole (CCW)."""
    con = contour(P, style)
    ho = hole(P, style)[:-1]
    out = []
    for sign in (1, -1):
        lv = -sign * e

        def keep(p, sign=sign, lv=lv):
            return sign * (p[1] - lv) >= 0

        def cut(p, q, lv=lv):
            t = (lv - p[1]) / (q[1] - p[1])
            return (p[0] + (q[0] - p[0]) * t, lv)
        out.append(densify(_run(con, keep, cut) + _run(ho, keep, cut)))
    return out


class Frame:
    """Wrench frame (u, v) -> rig px: tilted up to the right, lowest point on y 0, x centred."""

    def __init__(self, P, style):
        a = math.radians(P["tilt"])
        self.c, self.s = math.cos(a), math.sin(a)
        self.dx = self.dy = 0.0
        pts = [self.raw(*p) for p in body_uv(P, style)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.dx, self.dy = -(min(xs) + max(xs)) / 2, -max(ys)
        self.w, self.h = max(xs) - min(xs), max(ys) - min(ys)

    def raw(self, u, v):
        return (u * self.c - v * self.s, -u * self.s - v * self.c)

    def __call__(self, u, v):
        x, y = self.raw(u, v)
        return (round(x + self.dx, 2), round(y + self.dy, 2))

    def pts(self, uv):
        return [self(u, v) for u, v in uv]

    def angle(self, a):
        """A wrench-frame angle (deg, CCW, v up) -> a rig angle (deg, 0 right, 90 down)."""
        return -(a + math.degrees(math.atan2(self.s, self.c)))


def part(r):
    return r.part("body", [0, 0], parent=None, std="body", z=0)


def offset_strip(edge, width, side):
    """A strip inside an edge polyline: the edge plus the edge pulled ``width`` in along its normal (side 1 =
    towards +v), tapering at both ends."""
    inner = []
    n = len(edge) - 1
    for i, p in enumerate(edge):
        a, b = edge[max(0, i - 1)], edge[min(n, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1
        k = width * min(1.0, 3.0 * min(i, n - i) / n)
        inner.append((p[0] - dy / d * k * side, p[1] + dx / d * k * side))
    return list(edge) + inner[::-1][1:-1]


def draw_rounded(r, F, P):
    part(r)
    for half in halves(P, "rounded"):
        r.poly(F.pts(half), "$metal", smooth=True)
    bot = handle_edge(P, -1, "rounded")
    band = offset_strip(bot[2:-2], 6.0, 1)
    r.poly(F.pts(band), "$metal.shade", stroke="none", smooth=True)


def draw_simple(r, F, P):
    part(r)
    body = F.pts(body_uv(P, "simple"))
    r.poly(body, "$metal")
    a, b = F(-P["Rr"] * 2, -P["hm"] * 0.25), F(P["L"] + P["Rj"] * 2, -P["hm"] * 0.25)
    lit, dark = chord_split(body, a, b, least=0)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")


def draw_professional(r, F, P):
    part(r)
    br = 200.0
    r.poly(F.pts(body_uv(P, "professional", br)), "$metal")
    hr0 = P["hole"]
    c, s = math.cos(math.radians(br)), math.sin(math.radians(br))
    a0, a1 = hr0 - 0.6, P["Rr"] - 0.9
    r.poly(F.pts([(a0 * c - 1.6 * s, a0 * s + 1.6 * c), (a1 * c - 1.6 * s, a1 * s + 1.6 * c),
                  (a1 * c + 1.6 * s, a1 * s - 1.6 * c), (a0 * c + 1.6 * s, a0 * s - 1.6 * c)]), "$metal",
           stroke="none")
    Rr, Rj, L = P["Rr"], P["Rj"], P["L"]
    bot = handle_edge(P, -1, "professional")
    r.poly(F.pts(offset_strip(bot, 3.2, 1)), "$metal.shade", stroke="none")
    cr = F(0, 0)
    r.poly(crescent(cr[0], cr[1], Rr - 1.2, Rr - 1.2, F.angle(-P["pr"]) + 6, 170, 4.2), "$metal.shade",
           stroke="none")
    cj = F(L, 0)
    au, al = lip_angles(P)
    r.poly(crescent(cj[0], cj[1], Rj - 1.2, Rj - 1.2, F.angle(al) + 8, F.angle(-(180 - P["pj"])) - 4, 4.6),
           "$metal.shade", stroke="none")
    hr = P["hole"]
    r.poly(crescent(cr[0], cr[1], hr + 0.3, hr + 0.3, 165, 305, -3.0), "$metal.shade", stroke="none")
    top = handle_edge(P, 1, "professional")
    a, b = top[8], top[9]

    def on(t, dv):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t - dv)
    streak = [on(0.06, 2.6), on(0.3, 2.0), on(0.58, 2.6), on(0.3, 4.4)]
    r.poly(F.pts(streak), "$gloss", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    F = Frame(P, style)
    r = Rig("Wrench", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, F, P)
    length = P["Rr"] + P["L"] + P["Rj"]
    k = LENGTH_CM / length
    meta = dict(META)
    meta["size_cm"] = {"h": round(F.h * k, 1), "w": round(F.w * k, 1), "d": 1.0}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky toy spanner with big round heads", "simple": "cut-card spanner with faceted heads",
            "professional": "slim real-ratio combination spanner with a 12-point ring"}[style]
    r.data["description"] = (f"{style.capitalize()} silver wrench leaning on its ring end, side view: {look}, "
                             "open jaw at the top right.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "wrench"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wrench-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
